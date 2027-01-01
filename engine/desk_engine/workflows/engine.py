"""Durable workflows: a trigger and an ordered list of steps; every run is stored, pauses at
approvals and resumes where it stopped (also after a restart)."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator

from .. import token_budget
from ..agent.tools import ToolContext
from ..conversations import PRIVATE, TEST as TEST_CONVERSATION, WORKSPACE
from ..db import dumps, loads, new_id, now
from ..errors import AppError, Invalid, NotFound
from .cron import Cron
from .template import render

if TYPE_CHECKING:
    from ..app import Engine

log = logging.getLogger("desk.workflows")


# --- definition ----------------------------------------------------------------------------------


class ManualTrigger(BaseModel):
    type: Literal["manual"] = "manual"


class ScheduleTrigger(BaseModel):
    type: Literal["schedule"]
    cron: str
    timezone: str | None = None

    @field_validator("cron")
    @classmethod
    def _cron(cls, v: str) -> str:
        Cron(v)
        return v


class EmailTrigger(BaseModel):
    type: Literal["email"]
    query: str = Field(min_length=1, max_length=500, description="Gmail search, e.g. 'from:bank.com has:attachment'")
    connection_id: str | None = None


class ChannelTrigger(BaseModel):
    type: Literal["channel_command"]
    keyword: str = Field(pattern=r"^/?[a-zA-Z][a-zA-Z0-9_]{1,30}$")


class WebhookTrigger(BaseModel):
    """Started by another system: POST /api/hooks/workflows/{id} with the workflow's secret."""
    type: Literal["webhook"]


Trigger = Annotated[ManualTrigger | ScheduleTrigger | EmailTrigger | ChannelTrigger | WebhookTrigger,
                    Field(discriminator="type")]


class StepBase(BaseModel):
    """Drafts may be saved with empty fields; ``problems()`` lists what must be filled in before the workflow can
    be switched on or run."""
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,30}$")
    name: str = Field(default="", max_length=120)
    retries: int = Field(default=0, ge=0, le=5, description="tries again after a failure (tool, file, notify steps)")
    retry_delay: float = Field(default=30, ge=0, le=3600, description="seconds before the first retry; doubles each time")
    on_error: Literal["fail", "continue"] = "fail"


class AgentStep(StepBase):
    type: Literal["agent"]
    prompt: str = Field(default="", max_length=8000)
    skills: list[str] = Field(default_factory=list)
    provider_id: str | None = None
    model: str | None = None


class ToolStep(StepBase):
    type: Literal["tool"]
    tool: str = ""
    arguments: dict[str, Any] = Field(default_factory=dict)


class ApprovalStep(StepBase):
    type: Literal["approval"]
    message: str = Field(default="", max_length=4000)


class ConditionStep(StepBase):
    type: Literal["condition"]
    left: str = ""
    op: Literal["gt", "gte", "lt", "lte", "eq", "ne", "contains", "empty", "not_empty"]
    right: str = ""
    on_false: Literal["stop", "skip_next"] = "stop"


class NotifyStep(StepBase):
    type: Literal["notify"]
    channels: list[Literal["in_app", "email", "telegram", "whatsapp"]] = Field(default_factory=lambda: ["in_app"])
    recipients: Literal["me", "admins", "editors", "everyone"] = "me"
    message: str = Field(default="", max_length=4000)


class FileStep(StepBase):
    """Refresh an evidence-linked file with the latest data, or apply edits to the user's own Excel/Word file."""
    type: Literal["file"]
    file_id: str = ""
    action: Literal["refresh", "edit"] = "refresh"
    edits: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    note: str = Field(default="", max_length=300)


class LoopStep(StepBase):
    """Repeat the steps that follow, once for each item of a list.

    ``body`` says how many of the following steps belong to the loop; inside them the item is
    ``{{loop.item}}`` (``{{loop.number}}`` is 1, 2, 3 …). The loop's own output is the number of items and,
    per item, what each step inside it produced."""
    type: Literal["loop"]
    over: str = Field(default="", max_length=500, description="a list, e.g. {{steps.step1.data.rows}}")
    body: int = Field(default=1, ge=1, le=20, description="how many of the following steps repeat")
    max_items: int = Field(default=50, ge=1, le=500, description="a longer list is cut to this many items")


class ParallelStep(StepBase):
    """Run the steps that follow at the same time instead of one after another.

    Only steps that neither pause nor branch may run this way (tool, file and notify), and a tool that needs an
    approval is not one of them: an approval pauses the whole run, which is the opposite of running beside
    something else."""
    type: Literal["parallel"]
    body: int = Field(default=2, ge=2, le=10, description="how many of the following steps run together")


class TeamWork(StepBase):
    """The plan of a team of Agent Studio, as the first step of the team's own run. The engine carries nothing of it
    out itself: ``desk_engine.studio.teams`` does, by having each step's agent run as its own owner. A workflow a
    person writes cannot hold one (``Workflows.save``), and a run that is not a team's stops at one."""
    type: Literal["team"]
    plan: dict[str, Any] = Field(default_factory=dict)


Step = Annotated[AgentStep | ToolStep | ApprovalStep | ConditionStep | NotifyStep | FileStep | LoopStep
                 | ParallelStep | TeamWork, Field(discriminator="type")]

BLOCKS = ("loop", "parallel")
BESIDE = ("tool", "file", "notify")   # the step types a parallel block may hold
LOOP_MAX_RUNS = 1000                  # items x steps inside: a run's log and context are rewritten at every step
LOOP_RESULT_CHARS = 300               # of each step's output, kept per item in the loop's own result


def loop_items(value: Any) -> tuple[list[Any], str | None]:
    """The list a loop repeats over, and what is wrong with the value when it is not one. A list is taken as it
    is; text that is a JSON list (what the assistant writes when asked for one) is read; nothing at all is an
    empty list. Anything else is not guessed at: one pass over a whole object would look like success."""
    if isinstance(value, list):
        return value, None
    if value in (None, "", {}):
        return [], None
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            parsed = json.loads(value)
        except ValueError:
            parsed = None
        if isinstance(parsed, list):
            return parsed, None
    kind = "text" if isinstance(value, str) else "an object" if isinstance(value, dict) else "a single value"
    return [], f"what the loop repeats over is {kind}, not a list."


def problems(definition: "WorkflowDef") -> list[dict[str, str]]:
    """What still has to be filled in, as {field, message} items the app shows next to the steps."""
    out: list[dict[str, str]] = []
    for i, s in enumerate(definition.steps):
        label = f"Step {i + 1}" + (f" “{s.name.strip()}”" if s.name.strip() else "")
        field = f"steps.{i}"
        if not s.name.strip():
            out.append({"field": f"{field}.name", "message": f"{label}: give the step a name."})
        if isinstance(s, AgentStep) and not s.prompt.strip():
            out.append({"field": f"{field}.prompt", "message": f"{label}: write what the assistant should do."})
        elif isinstance(s, ToolStep) and not s.tool.strip():
            out.append({"field": f"{field}.tool", "message": f"{label}: choose a tool."})
        elif isinstance(s, (ApprovalStep, NotifyStep)) and not s.message.strip():
            what = "what the approver is asked to check" if isinstance(s, ApprovalStep) else "the message to send"
            out.append({"field": f"{field}.message", "message": f"{label}: write {what}."})
        elif isinstance(s, FileStep) and not s.file_id.strip():
            out.append({"field": f"{field}.file_id", "message": f"{label}: choose the file."})
        elif isinstance(s, FileStep) and s.action == "edit" and not s.edits:
            out.append({"field": f"{field}.edits", "message": f"{label}: add the edits to make."})
        elif isinstance(s, LoopStep) and not s.over.strip():
            out.append({"field": f"{field}.over", "message": f"{label}: say which list to repeat over, e.g. "
                                                             "{{steps.step1.data.rows}}."})
        elif isinstance(s, ConditionStep) and not s.left.strip():
            out.append({"field": f"{field}.left", "message": f"{label}: say which value to check, e.g. "
                                                               "{{steps.step1.data.total}}."})
    return out


def require_complete(definition: "WorkflowDef", action: str) -> None:
    issues = problems(definition)
    if issues:
        raise Invalid(f"Finish the workflow before you {action} it: " + " ".join(i["message"] for i in issues[:5]),
                      code="workflow_incomplete", details=issues)


class WorkflowDef(BaseModel):
    trigger: Trigger = Field(default_factory=ManualTrigger)
    steps: list[Step] = Field(min_length=1, max_length=30)

    @field_validator("steps")
    @classmethod
    def _unique(cls, steps: list[Any]) -> list[Any]:
        ids = [s.id for s in steps]
        if len(ids) != len(set(ids)):
            raise ValueError("step ids must be unique")
        return steps

    @field_validator("steps")
    @classmethod
    def _blocks(cls, steps: list[Any]) -> list[Any]:
        """A loop or a parallel block owns the steps right after it: they must exist, they may not be shared with
        another block, and a block may not hold a block (one level, so one place to look when a run is read)."""
        owner: dict[int, str] = {}
        for i, s in enumerate(steps):
            if s.type not in BLOCKS:
                continue
            if i in owner:
                raise ValueError(f"step '{s.id}' is inside '{owner[i]}'; a loop or parallel block cannot hold another")
            last = i + s.body
            if last >= len(steps):
                raise ValueError(f"step '{s.id}' takes the {s.body} step(s) after it, but only "
                                 f"{len(steps) - i - 1} follow it")
            for j in range(i + 1, last + 1):
                owner[j] = s.id
            if s.type == "loop" and s.max_items * s.body > LOOP_MAX_RUNS:
                raise ValueError(f"'{s.id}' could run {s.max_items * s.body} steps ({s.max_items} items x {s.body} "
                                 f"steps inside it); one loop runs at most {LOOP_MAX_RUNS}, so lower 'max_items'")
            if s.type == "parallel":
                wrong = [steps[j].id for j in range(i + 1, last + 1) if steps[j].type not in BESIDE]
                if wrong:
                    raise ValueError(f"'{s.id}' runs its steps at the same time, so they may only be tool, file or "
                                     f"notify steps; {', '.join(wrong)} is not")
        return steps


def compare(left: Any, op: str, right: Any) -> bool:
    def num(x: Any) -> float | None:
        try:
            return float(str(x).replace(",", ""))
        except (TypeError, ValueError):
            return None

    if op == "empty":
        return left in (None, "", [], {})
    if op == "not_empty":
        return left not in (None, "", [], {})
    if op == "contains":
        return str(right).lower() in str(left).lower()
    ln, rn = num(left), num(right)
    if op in {"gt", "gte", "lt", "lte"}:
        if ln is None or rn is None:
            return False
        return {"gt": ln > rn, "gte": ln >= rn, "lt": ln < rn, "lte": ln <= rn}[op]
    same = (ln == rn) if (ln is not None and rn is not None) else str(left).strip() == str(right).strip()
    return same if op == "eq" else not same


# --- runtime --------------------------------------------------------------------------------------


class Workflows:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.tasks: dict[str, asyncio.Task[None]] = {}

    def get(self, ws_id: str, wf_id: str, *, agents: bool = False) -> dict[str, Any]:
        """A workflow of this workspace. The row a Studio agent runs through (``agent_id``) is not a workflow
        anybody lists, reads, changes or starts: only the Studio asks for it, with ``agents``."""
        row = self.engine.db.one("SELECT * FROM workflows WHERE id = ? AND workspace_id = ?", (wf_id, ws_id))
        if row is None or (row.get("agent_id") and not agents):
            raise NotFound("Workflow not found.")
        row["definition"] = loads(row["definition"], {})
        row["webhook"] = bool(row.pop("webhook_hash", None))
        return row

    def next_run(self, definition: dict[str, Any], workspace: dict[str, Any]) -> float | None:
        trig = definition.get("trigger", {})
        if trig.get("type") != "schedule":
            return None
        tz = trig.get("timezone") or workspace.get("timezone") or "UTC"
        return Cron(trig["cron"]).next_after(datetime.now(UTC), tz).timestamp()

    def rezone(self, workspace: dict[str, Any]) -> int:
        """The workspace's time zone was changed. A schedule with no zone of its own follows the workspace's clock,
        so each one that is switched on is given its next run on the new clock now, and not after it has run once
        more at the old time. A schedule that names its own zone is left alone. Returns how many were moved."""
        moved = 0
        for wf in self.engine.db.all("SELECT id, definition FROM workflows WHERE workspace_id = ? AND enabled = 1",
                                     (workspace["id"],)):
            definition = loads(wf["definition"], {})
            trig = definition.get("trigger") or {}
            if trig.get("type") == "schedule" and not trig.get("timezone"):
                self.engine.db.execute("UPDATE workflows SET next_run_at = ? WHERE id = ? AND enabled = 1",
                                       (self.next_run(definition, workspace), wf["id"]))
                moved += 1
        return moved

    def save(self, workspace: dict[str, Any], user_id: str, name: str, description: str, definition: WorkflowDef,
             enabled: bool, wf_id: str | None = None) -> dict[str, Any]:
        self._validate_tools(definition)
        if enabled:
            require_complete(definition, "switch on")
        d = definition.model_dump()
        nxt = self.next_run(d, workspace) if enabled else None
        ts = now()
        if wf_id:
            if self.engine.db.one("SELECT 1 FROM workflows WHERE id = ? AND workspace_id = ? AND agent_id IS NOT NULL",
                                  (wf_id, workspace["id"])):
                raise NotFound("Workflow not found.")     # an agent's own row is changed by the Studio and nothing else
            n = self.engine.db.update("workflows", wf_id, {"name": name, "description": description, "definition": dumps(d),
                                                           "enabled": int(enabled), "next_run_at": nxt, "updated_at": ts},
                                      workspace_id=workspace["id"])
            if not n:
                raise NotFound("Workflow not found.")
        else:
            wf_id = new_id("wf_")
            self.engine.db.insert("workflows", {"id": wf_id, "workspace_id": workspace["id"], "name": name,
                                                "description": description, "definition": dumps(d),
                                                "enabled": int(enabled), "next_run_at": nxt, "created_by": user_id,
                                                "created_at": ts, "updated_at": ts})
        return self.get(workspace["id"], wf_id)

    def _validate_tools(self, definition: WorkflowDef) -> None:
        static = {t.name for t in self.engine.tools.static_tools()}
        for s in definition.steps:
            if isinstance(s, TeamWork):
                # a plan runs other people's agents as those people; only the Studio compiles one, from a team
                # whose every agent its owner may put to work
                raise Invalid(f"Step '{s.name}': a team's plan is made in Agent Studio, not in a workflow.")
            if isinstance(s, ToolStep) and s.tool and s.tool not in static and not s.tool.startswith("mcp_"):
                raise Invalid(f"Step '{s.name}': unknown tool '{s.tool}'.")

    # -- runs ------------------------------------------------------------------------------------
    def start(self, workspace: dict[str, Any], wf: dict[str, Any], trigger: dict[str, Any], started_by: str, *,
              mode: str = "real", slot: str | None = None, waiting: dict[str, Any] | None = None,
              advance: tuple[str, float | None] | None = None) -> str:
        # a run of a Studio agent starts from the version that is switched on and keeps its own copy of the steps;
        # the Studio refuses here when the agent is not switched on (see desk_engine.studio). A test starts from
        # the newest version saved and has one step: the agent's own.
        #
        # ``slot``, ``waiting`` and ``advance`` are an agent's alone (desk_engine.studio.schedule): the time of
        # its timetable this run is for, the row of a try that was waiting for its time and now becomes the run,
        # and the timetable's row with its next time, moved on in the transaction that writes the run.
        agent = self.engine.studio.run_header(workspace, wf["agent_id"], mode, trigger) if wf.get("agent_id") else None
        definition = agent["definition"] if agent else wf.get("definition")
        if isinstance(definition, dict):
            require_complete(WorkflowDef.model_validate(definition), "run")
        if token_budget.uses_model(definition) and not (agent and agent.get("team_run_id")):
            token_budget.check(self.engine, workspace)        # a step of a team's plan is part of a run under way
        run_id = waiting["id"] if waiting else new_id("wr_")
        context = {"trigger": trigger, "steps": {}, "workspace": {"name": workspace["name"],
                                                                  "currency": workspace.get("base_currency")},
                   "today": datetime.now(UTC).date().isoformat(), "workflow": {"name": wf["name"]}}
        if agent and agent.get("today"):
            # an agent's day is its workspace's, as the assistant's own is; a test stands on the day its data ends
            context["today"] = agent["today"]
        if agent and agent.get("team_run_id"):
            # A step of a team's plan. Its trigger says where it came from and nothing else, whatever it was
            # started with. What an agent's step is handed is kept once, with the run's own context, where the
            # step's placeholder for it is filled in when the step starts. A step the Desk does by itself is
            # handed nothing by whoever starts it (its header says ``work``, also when that is nothing): one that
            # tells people something has what it tells them written into the run as its result from the start,
            # by the Studio and from the team's own run, and its one step delivers it.
            came_from = {k: trigger[k] for k in ("type", "team_run_id", "team_id", "step") if k in trigger}
            context["trigger"] = dict(came_from)
            if agent.get("work") is not None:
                context["steps"]["work"] = agent["work"]
            elif "handed" in trigger and "work" not in agent:
                context["trigger"]["handed"] = trigger["handed"]
            trigger = came_from
        ts = now()
        values = {"id": run_id, "workflow_id": wf["id"], "workspace_id": workspace["id"], "trigger": dumps(trigger),
                  "status": "running", "step_index": 0, "context": dumps(context), "log": "[]",
                  "started_by": started_by, "started_at": ts}
        if agent:
            attempt = int(waiting["attempt"]) if waiting else 1
            values |= {"agent_id": agent["agent_id"], "agent_version": agent["agent_version"], "mode": agent["mode"],
                       "definition": dumps(agent["definition"]), "slot": slot, "attempt": attempt,
                       "retry_of": waiting["retry_of"] if waiting else None,
                       "deadline_at": ts + self.engine.studio.run_seconds(agent["mode"])}
            if agent.get("team_run_id"):
                # a step of a team's plan: the team's run it is part of, and which step of it
                values |= {"team_run_id": agent["team_run_id"], "team_step": agent.get("team_step")}
            # one run of an agent at a time, and a time of its timetable once: refused here, before anything starts
            self.engine.studio.admit(values, waiting=run_id if waiting else None, advance=advance)
            # a test is not a run of record: it is written down under a name of its own, so that nobody counting
            # an agent's runs counts its tests
            self.engine.audit(workspace["id"], started_by, "agent.test" if agent["mode"] == "test" else "agent.run",
                              agent["agent_id"], {"run_id": run_id, "trigger": trigger.get("type"),
                                                  "version": agent["agent_version"], "mode": agent["mode"]}
                              | ({"slot": slot, "attempt": attempt} if slot else {})
                              | ({"team_run_id": agent["team_run_id"], "step": agent.get("team_step")}
                                 if agent.get("team_run_id") else {})
                              | ({"data": (trigger.get("test") or {}).get("kind"),
                                  "to": (trigger.get("test") or {}).get("to")} if agent["mode"] == "test" else {}),
                              resource_type="agent")
        else:
            self.engine.db.insert("workflow_runs", values)
            self.engine.audit(workspace["id"], started_by, "workflow.run", wf["id"], {"run_id": run_id,
                                                                                      "trigger": trigger.get("type")})
        self._spawn(run_id)
        return run_id

    @staticmethod
    def _definition(run: dict[str, Any], wf: dict[str, Any] | None) -> WorkflowDef:
        """The steps of a run: its own copy when it has one (a run of an agent keeps the version it started
        with), otherwise the workflow's as they are now."""
        return WorkflowDef.model_validate(loads(run.get("definition") or (wf["definition"] if wf else None), {}))

    async def _tools(self, run: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        """The tools a step of this run may call: what its person may use, and for a run of an agent only the
        abilities of its version."""
        if run.get("mode") == "test":
            return {}           # a test has no step that calls a tool outright; were one ever stored, it gets nothing
        tools = await self.engine.tools.for_context(ctx)
        if run.get("agent_id"):
            tools = self.engine.studio.scope_for(run).apply(tools)
        return tools

    def _may_act(self, ws_id: str, user_id: str) -> bool:
        """The creator is still an active member with at least the editor role (the role workflows need to be
        created); checked before every step, so a demotion or removal stops a run in flight."""
        row = self.engine.db.one("SELECT m.role FROM members m JOIN users u ON u.id = m.user_id WHERE m.workspace_id = ? "
                                 "AND m.user_id = ? AND u.disabled = 0", (ws_id, user_id))
        return row is not None and row["role"] != "viewer"

    def _spawn(self, run_id: str) -> None:
        self.tasks[run_id] = asyncio.get_running_loop().create_task(self._advance_safely(run_id))

    def run_out(self, ws_id: str, run_id: str) -> dict[str, Any]:
        r = self.engine.db.one("SELECT * FROM workflow_runs WHERE id = ? AND workspace_id = ?", (run_id, ws_id))
        if r is None:
            raise NotFound("Run not found.")
        for k in ("trigger", "context", "log"):
            r[k] = loads(r[k], {} if k != "log" else [])
        wf = self.engine.db.one("SELECT definition FROM workflows WHERE id = ?", (r["workflow_id"],))
        r["definition"] = loads(r.get("definition"), None)
        r["timeline"] = timeline(r["definition"] or (loads(wf["definition"], {}) if wf else {}), r)
        return r

    def _log(self, run: dict[str, Any], step: str, message: str, status: str = "info", ms: float | None = None,
             **extra: Any) -> None:
        log_items = loads(run["log"], [])
        item = {"at": now(), "step": step, "status": status, "message": message[:4000]} | extra
        if ms is not None:
            item["ms"] = round(ms)
        log_items.append(item)
        run["log"] = dumps(log_items)
        self.engine.db.execute("UPDATE workflow_runs SET log = ? WHERE id = ?", (run["log"], run["id"]))

    def _finish(self, run: dict[str, Any], status: str, error: str | None = None, *, code: str | None = None,
                reason: str | None = None) -> bool:
        """Ends a run, once: a run that has ended already is left as it ended, and False is returned.

        ``code`` is why the assistant's step failed, where it has a code. ``reason`` is why the Studio ended an
        agent's run, as a code its interface has words for. For a run an agent's timetable started, the Studio is
        asked whether the run is tried again; the try is written in the transaction that ends this one, so a stop
        of the engine between the two cannot lose it."""
        agent_id = run.get("agent_id")
        test = bool(agent_id) and run.get("mode") == "test"
        again = self.engine.studio.retry_plan(run, status, code) if agent_id and not test else None
        ts = now()
        with self.engine.db.tx() as c:
            ended = c.execute("UPDATE workflow_runs SET status = ?, error = ?, reason = ?, finished_at = ? WHERE id = ? "
                              "AND finished_at IS NULL", (status, error, reason, ts, run["id"])).rowcount
            if ended and again:
                self.engine.studio.plan_retry(c, run, again, ts)
        if not ended:
            return False
        wf = self.engine.db.one("SELECT * FROM workflows WHERE id = ?", (run["workflow_id"],))
        if test:
            self.engine.studio.test_ended(run)      # the copy it read is thrown away, however the test ended
        if agent_id:
            self.engine.audit(run["workspace_id"], run.get("started_by"),
                              f"agent.test.{status}" if test else f"agent.run.{status}", agent_id,
                              {"run_id": run["id"], "version": run.get("agent_version"), "mode": run.get("mode"),
                               "error": error} | ({"reason": reason} if reason else {})
                              | ({"attempt": run.get("attempt")} if run.get("slot") else {})
                              | ({"retry": {"attempt": again["attempt"], "after": again["start_after"]}} if again else {}),
                              resource_type="agent")
        else:
            self.engine.audit(run["workspace_id"], run.get("started_by"), f"workflow.run.{status}", run["workflow_id"],
                              {"run_id": run["id"], "name": wf["name"] if wf else None, "error": error})
        if agent_id and not test:
            # a step of a team's plan has its team's plan looked at again; a team's run that ended stops its steps
            self.engine.studio.teams.run_ended(run)
        # a test's owner is looking at it, and a run that is tried again has not failed yet: nothing is sent. A
        # step of a team's plan is the team's to report on
        if wf and status in {"failed"} and not test and not again and not run.get("team_run_id"):
            if agent_id:
                tries = int(run.get("attempt") or 1)
                self.engine.notify(run["workspace_id"], wf["created_by"], "workflow",
                                   f"Agent '{wf['name']}' failed" + (f" after {tries} tries" if tries > 1 else "")
                                   + f": {error}", f"/agents/{agent_id}?run={run['id']}")
            else:
                self.engine.notify(run["workspace_id"], wf["created_by"], "workflow",
                                   f"Workflow '{wf['name']}' failed: {error}", f"/workflows/{wf['id']}?run={run['id']}")
        if status in {"done", "failed", "stopped", "rejected"}:
            asyncio.get_running_loop().create_task(self.engine.channels.on_workflow_finished(run["id"]))
        return True

    async def _advance_safely(self, run_id: str) -> None:
        try:
            await self._advance(run_id)
        except AppError as exc:
            run = self.engine.db.one("SELECT * FROM workflow_runs WHERE id = ?", (run_id,))
            if run:
                if not getattr(exc, "logged", False):
                    self._log(run, "-", exc.message, "error")
                self._finish(run, "failed", exc.message)
        except Exception as exc:  # pragma: no cover
            log.exception("workflow run %s failed", run_id)
            self.engine.background_failed("workflow")
            run = self.engine.db.one("SELECT * FROM workflow_runs WHERE id = ?", (run_id,))
            if run:
                self._finish(run, "failed", f"Unexpected error: {type(exc).__name__}")

    async def _advance(self, run_id: str) -> None:
        engine = self.engine
        run = engine.db.one("SELECT * FROM workflow_runs WHERE id = ?", (run_id,))
        if run is None or run["status"] != "running":
            return
        wf = engine.db.one("SELECT * FROM workflows WHERE id = ?", (run["workflow_id"],))
        workspace = engine.db.one("SELECT * FROM workspaces WHERE id = ?", (run["workspace_id"],))
        if wf is None or workspace is None:
            return
        definition = self._definition(run, wf)
        context = loads(run["context"], {})
        owner = wf["created_by"]
        # the run acts as the workflow's creator; a creator who left the workspace or whose account was disabled
        # can no longer act, so the run stops here rather than with that person's old rights
        if not self._may_act(workspace["id"], owner):
            if run.get("agent_id"):
                # for an agent this is not a failure of its work: it is stopped, and says in whose name it ran
                cause = engine.studio.stop_cause(workspace["id"], run["agent_id"], run.get("mode") or "real",
                                                 team_run=run.get("team_run_id"))
                reason, why = cause or ("owner_cannot_act", "The agent's owner can no longer act in this workspace, "
                                                             "so its run stopped.")
                self._log(run, "-", why, "error")
                self._finish(run, "stopped", why, reason=reason)
                return
            self._log(run, "-", "The workflow's creator is no longer an active member of this workspace; the run stops.", "error")
            self._finish(run, "failed", "The workflow's creator is no longer an active member of this workspace.")
            return
        index = run["step_index"]
        while True:
            # a loop's last step has just run: start the next item, or close the loop and carry on past it
            moved = self._loop_edge(run, definition, context, index)
            if moved != index:
                index = moved
                continue
            if index >= len(definition.steps):
                break
            if run.get("agent_id"):
                # an agent that was paused, archived or deleted while this run was under way goes no further
                cause = engine.studio.stop_cause(workspace["id"], run["agent_id"], run.get("mode") or "real",
                                                 team_run=run.get("team_run_id"))
                if cause:
                    engine.db.execute("UPDATE workflow_runs SET step_index = ?, context = ? WHERE id = ?",
                                      (index, dumps(context), run_id))
                    self._log(run, "-", cause[1], "error")
                    self._finish(run, "stopped", cause[1], reason=cause[0])
                    return
            step = definition.steps[index]
            jump: int | None = None
            test = bool(run.get("agent_id")) and run.get("mode") == "test"
            if test and step.type != "agent":
                # A test is made with the agent's own step and no other. Steps that ask for an approval, notify
                # people, write a file or call a tool are never part of one; if its stored steps ever held one,
                # the test stops here rather than do it.
                raise Invalid("A test run does the agent's own step and nothing else.", code="test_step")
            if step.type == "team":
                if not run.get("agent_id"):
                    raise Invalid("A team's plan runs only as a team of Agent Studio.")
                engine.db.execute("UPDATE workflow_runs SET status = 'waiting', step_index = ?, context = ? WHERE id = ?",
                                  (index, dumps(context), run_id))
                self._log(run, step.id, "The plan started.")
                engine.studio.teams.begin(engine.db.one("SELECT * FROM workflow_runs WHERE id = ?", (run_id,)), index)
                return
            if step.type == "agent":
                thread_id = new_id("t_")
                ts = now()
                engine.db.insert("threads", {"id": thread_id, "workspace_id": workspace["id"],
                                             "title": f"{wf['name']} · {step.name}"[:120], "created_by": owner,
                                             # a workflow's conversation is the workspace's; an agent's holds what
                                             # was read with its owner's rights and is that person's alone; a
                                             # test's is closed to the assistant's pages (desk_engine.conversations)
                                             "visibility": TEST_CONVERSATION if test else
                                             PRIVATE if run.get("agent_id") else WORKSPACE,
                                             "provider_id": step.provider_id,
                                             "model": step.model, "skills": dumps(step.skills),
                                             "channel": dumps({"type": "workflow", "run_id": run_id}),
                                             "created_at": ts, "updated_at": ts})
                engine.db.execute("UPDATE workflow_runs SET status = 'waiting', step_index = ? WHERE id = ?",
                                  (index, run_id))
                self._log(run, step.id, f"Agent started in conversation {thread_id}.")
                # a run of a Studio agent may call only the abilities of its version: the list goes into the turn's
                # stored state, where it holds across an approval's pause and across a restart
                scope = {"agent_scope": engine.studio.scope_for(run).to_state()} if run.get("agent_id") else None
                engine.agent.start_turn(workspace, owner, thread_id, str(render(step.prompt, context)),
                                        parent={"type": "workflow_run", "id": run_id, "step": index},
                                        source="agent_test" if test else "workflow", state_extra=scope)
                return
            if step.type == "approval":
                # An agent's result is read by those who oversee the agent, and the approval's own row holds none of
                # it: the card reads it from the run, for them (desk_engine.studio.review). A workflow's approval
                # says what its step says, to the workspace's editors, as it always has.
                of_agent = bool(run.get("agent_id"))
                approval_id = engine.approvals.request(
                    workspace_id=workspace["id"], source="workflow", source_id=run_id, tool="workflow.approval",
                    arguments={"step": index}, requested_by=owner, request_id=run_id,
                    summary=engine.studio.approval_summary(workspace["id"], run["agent_id"]) if of_agent
                    else f"{wf['name']}: {render(step.message, context)}")
                engine.db.execute("UPDATE workflow_runs SET status = 'waiting_approval', step_index = ? WHERE id = ?",
                                  (index, run_id))
                self._log(run, step.id, "Waiting for approval.")
                if of_agent:
                    void = engine.studio.asked(approval_id, {"type": "workflow_run", "id": run_id})
                    if void:
                        self._log(run, step.id, void[1], "error")
                        self._finish(run, "stopped", void[1], reason=void[0])
                    return
                engine.notify_role(workspace["id"], "editor", "approval", f"Approval needed: {wf['name']} – {step.name}",
                                   f"/inbox?approval={approval_id}")
                return
            if step.type == "tool":
                ctx = ToolContext(engine, workspace, owner, None, run_id, "workflow")
                tools = await self._tools(run, ctx)
                tool = tools.get(step.tool)
                if tool is None:
                    raise Invalid(f"Tool '{step.tool}' is not available (is the connection still set up?).")
                args = render(step.arguments, context)
                if tool.needs_approval():
                    approval_id = engine.approvals.request(workspace_id=workspace["id"], source="workflow", source_id=run_id,
                                                           tool=step.tool, arguments=args, summary=tool.describe_call(args),
                                                           requested_by=owner, request_id=run_id)
                    context.setdefault("pending_args", {})[str(index)] = args
                    engine.db.execute("UPDATE workflow_runs SET status = 'waiting_approval', step_index = ?, "
                                      "context = ? WHERE id = ?", (index, dumps(context), run_id))
                    engine.notify_role(workspace["id"], "editor", "approval",
                                       f"Approval needed: {tool.describe_call(args)[:200]}", f"/inbox?approval={approval_id}")
                    self._log(run, step.id, f"Waiting for approval to run {step.tool}.")
                    return


                async def call_tool(tool: Any = tool, args: Any = args, ctx: ToolContext = ctx) -> dict[str, Any]:
                    out = await tool.run(ctx, args)
                    if out.text.startswith("Error:"):
                        raise Invalid(f"Step '{step.name}': {out.text}")
                    return {"output": out.text, "data": out.data}

                await self._attempt(run, step, context, call_tool)
            elif step.type == "file":
                await self._attempt(run, step, context, lambda: self._file_step(workspace, owner, step, context))
            elif step.type == "condition":
                left = render(step.left, context)
                right = render(step.right, context)
                ok = compare(left, step.op, right)
                self._log(run, step.id, f"{left!r} {step.op} {right!r} → {ok}", "ok")
                context["steps"][step.id] = {"output": ok}
                if not ok:
                    if step.on_false == "stop":
                        engine.db.execute("UPDATE workflow_runs SET context = ? WHERE id = ?", (dumps(context), run_id))
                        self._finish(run, "stopped", None)
                        return
                    index += 1
            elif step.type == "notify":
                message = str(render(step.message, context))
                # what an agent's message ends with when it leaves the app: the figures the check found in nothing
                ends = engine.studio.figures_notice(run | {"context": context}) if run.get("agent_id") else None

                async def send(message: str = message, step: Any = step, ends: Any = ends) -> dict[str, Any]:
                    sent = await self._notify(workspace, wf, owner, step, message, ends=ends)
                    return {"output": message, "data": sent, "log": f"Notified: {', '.join(sent) or 'nobody'}"}

                await self._attempt(run, step, context, send)
            elif step.type == "loop":
                after = index + step.body + 1
                items, wrong = loop_items(render(step.over, context))
                if wrong and step.on_error == "fail":
                    raise Invalid(f"Step '{step.name}': {wrong}")
                if len(items) > step.max_items:
                    self._log(run, step.id, f"{len(items)} items; only the first {step.max_items} are used.")
                    items = items[: step.max_items]
                if not items:
                    context["steps"][step.id] = {"output": "0 items", "data": {"count": 0, "results": []}} | (
                        {"error": wrong} if wrong else {})
                    self._log(run, step.id, wrong or "Nothing to repeat over; the steps inside it are skipped.",
                              "error" if wrong else "ok")
                    jump = after
                else:
                    context["loop"] = {"id": step.id, "at": index, "after": after, "i": 0, "number": 1,
                                       "item": items[0], "items": items, "count": len(items), "results": []}
                    self._log(run, step.id, f"Item 1 of {len(items)}.")
            elif step.type == "parallel":
                body = definition.steps[index + 1: index + step.body + 1]
                ctx = ToolContext(engine, workspace, owner, None, run_id, "workflow")
                tools = await self._tools(run, ctx)
                self._log(run, step.id, f"Running {len(body)} steps at the same time.")
                started = time.monotonic()

                def beside(s: Any, ctx: ToolContext = ctx, tools: Any = tools) -> Any:
                    return lambda: self._plain(workspace, wf, owner, s, context, ctx, tools)

                outcomes = await asyncio.gather(*[self._attempt(run, s, context, beside(s)) for s in body],
                                                return_exceptions=True)
                ms = (time.monotonic() - started) * 1000
                failures = [o for o in outcomes if isinstance(o, BaseException)]
                ran = len(body) - len(failures)
                context["steps"][step.id] = {"output": f"{ran} of {len(body)} finished",
                                             "data": {"steps": [b.id for b in body], "failed": len(failures)}}
                if failures:
                    # a failure that is not one of ours (a bug, a cancelled task) is never continued past
                    first = next((f for f in failures if not isinstance(f, AppError)), failures[0])
                    context["steps"][step.id]["error"] = getattr(first, "message", None) or type(first).__name__
                    if step.on_error == "fail" or not isinstance(first, AppError):
                        # what the steps that did finish produced is kept, so the run can be read after it stops
                        engine.db.execute("UPDATE workflow_runs SET context = ? WHERE id = ?",
                                          (dumps(context), run_id))
                        self._log(run, step.id, f"{ran} of {len(body)} finished.", "error", ms)
                        raise first
                    self._log(run, step.id, f"{ran} of {len(body)} finished; continuing.", "error", ms)
                else:
                    self._log(run, step.id, f"{ran} of {len(body)} finished.", "ok", ms)
                jump = index + step.body + 1
            index = jump if jump is not None else index + 1
            engine.db.execute("UPDATE workflow_runs SET step_index = ?, context = ? WHERE id = ?",
                              (index, dumps(context), run_id))
        if run.get("agent_id") and run.get("mode") == "test":
            # what only the copy can tell (how firm the figures are) is worked out before the copy is thrown away
            context["test"] = await engine.studio.test_closing(run)
            engine.db.execute("UPDATE workflow_runs SET context = ? WHERE id = ?", (dumps(context), run_id))
        self._finish(run, "done")

    def _loop_edge(self, run: dict[str, Any], definition: "WorkflowDef", context: dict[str, Any],
                   index: int) -> int:
        """Where to go when the step at ``index`` is the one just past an open loop's body: back to the first step
        inside it for the next item, or on past the loop once every item has been through. Anything else is left
        where it is. The run's row is written here, so a loop that closes on the workflow's last step still has
        its result stored."""
        state = context.get("loop")
        if not isinstance(state, dict) or index < state["after"]:
            return index
        step = definition.steps[state["at"]] if state["at"] < len(definition.steps) else None
        if step is None or step.type != "loop" or step.id != state.get("id") or \
                state["at"] + step.body + 1 != state["after"]:
            # the run paused inside a loop (an approval, the assistant) and the workflow was edited meanwhile
            raise Invalid("The workflow's steps were changed while this run was inside a loop, so it cannot go on.")
        inside = [definition.steps[j].id for j in range(state["at"] + 1, state["after"])]
        state["results"].append({sid: str(context["steps"].get(sid, {}).get("output", ""))[:LOOP_RESULT_CHARS]
                                 for sid in inside})
        state["i"] += 1
        state["number"] = state["i"] + 1
        if state["i"] < len(state["items"]):
            state["item"] = state["items"][state["i"]]
            for sid in inside:          # a step skipped for this item must not show what it produced for the last
                context["steps"].pop(sid, None)
            self._log(run, step.id, f"Item {state['number']} of {state['count']}.")
            index = state["at"] + 1
        else:
            context["steps"][step.id] = {"output": f"{state['count']} items",
                                         "data": {"count": state["count"], "results": state["results"]}}
            self._log(run, step.id, f"Finished {state['count']} items.", "ok")
            context.pop("loop", None)
        self.engine.db.execute("UPDATE workflow_runs SET step_index = ?, context = ? WHERE id = ?",
                               (index, dumps(context), run["id"]))
        return index

    async def _plain(self, workspace: dict[str, Any], wf: dict[str, Any], owner: str, step: Any,
                     context: dict[str, Any], ctx: ToolContext, tools: dict[str, Any]) -> dict[str, Any]:
        """One step that neither pauses nor branches, so it can run beside others: tool, file or notify."""
        if step.type == "tool":
            tool = tools.get(step.tool)
            if tool is None:
                raise Invalid(f"Tool '{step.tool}' is not available (is the connection still set up?).")
            if tool.needs_approval():
                raise Invalid(f"Step '{step.name}': '{step.tool}' needs an approval, and an approval stops the whole "
                              "run, so it cannot run beside other steps.")
            out = await tool.run(ctx, render(step.arguments, context))
            if out.text.startswith("Error:"):
                raise Invalid(f"Step '{step.name}': {out.text}")
            return {"output": out.text, "data": out.data}
        if step.type == "file":
            return await self._file_step(workspace, owner, step, context)
        message = str(render(step.message, context))
        sent = await self._notify(workspace, wf, owner, step, message)
        return {"output": message, "data": sent, "log": f"Notified: {', '.join(sent) or 'nobody'}"}

    async def _attempt(self, run: dict[str, Any], step: Any, context: dict[str, Any], fn: Any) -> None:
        """Run one step with its retry policy; record the output and how long it took."""
        delay = step.retry_delay
        for attempt in range(step.retries + 1):
            started = time.monotonic()
            try:
                result = await fn()
            except AppError as exc:
                ms = (time.monotonic() - started) * 1000
                if attempt < step.retries:
                    self._log(run, step.id, f"Attempt {attempt + 1} failed: {exc.message} Trying again in "
                                            f"{delay:g} s.", "retry", ms)
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 3600)
                    continue
                if step.on_error == "continue":
                    context["steps"][step.id] = {"output": "", "error": exc.message}
                    self._log(run, step.id, f"Failed, continuing: {exc.message}", "error", ms)
                    return
                self._log(run, step.id, exc.message, "error", ms)
                exc.logged = True  # type: ignore[attr-defined]
                raise
            ms = (time.monotonic() - started) * 1000
            note = result.pop("log", None)
            context["steps"][step.id] = result
            self._log(run, step.id, (note or str(result.get("output") or ""))[:500], "ok", ms,
                      **({"attempt": attempt + 1} if attempt else {}))
            return

    async def _file_step(self, workspace: dict[str, Any], owner: str, step: FileStep,
                         context: dict[str, Any]) -> dict[str, Any]:
        files = self.engine.files
        file_id = str(render(step.file_id, context)).strip()
        if step.action == "refresh":
            out = await files.refresh(workspace, owner, file_id)
        else:
            out = await files.edit_upload(workspace, owner, file_id, render(step.edits, context), thread_id=None,
                                          note=str(render(step.note, context)) or None)
        f, s = out["file"], out["model"].get("summary", {})
        unverified = s.get("cells_unverified", s.get("unverified", 0))
        text = f"Saved “{f['name']}” version {out['version']}" + (f"; {unverified} figure(s) without a source"
                                                                  if unverified else "") + "."
        return {"output": text, "data": {"file_id": f["id"], "version": out["version"], "name": f["name"],
                                         "link": files.app_url(workspace["id"])(f"files/{f['id']}"),
                                         "unverified": unverified}}

    async def _notify(self, workspace: dict[str, Any], wf: dict[str, Any], owner: str, step: NotifyStep,
                      message: str, *, ends: Any = None) -> list[str]:
        """Notifications go only to members of the workspace (their app inbox, their own e-mail
        address via the connected Gmail, or their linked Telegram/WhatsApp chat). ``ends`` gives, for a reader's
        language, a sentence the message ends with where it is read outside the app."""
        engine = self.engine
        members = audience(engine, workspace["id"], owner, step.recipients)
        sent: list[str] = []
        title = f"{wf['name']}: {message[:180]}"
        whole = message
        for u in members:
            last = ends(u.get("language")) if ends else ""
            message = f"{whole}\n\n{last}" if last else whole
            if "in_app" in step.channels:
                engine.notify(workspace["id"], u["id"], "workflow", title,
                              f"/agents/{wf['agent_id']}" if wf.get("agent_id") else f"/workflows/{wf['id']}")
                sent.append(f"app:{u['email']}")
            if "email" in step.channels and not u["is_local"]:
                try:
                    from ..connectors.google import GoogleClient, build_raw_email
                    from ..connectors.oauth import get_connection

                    g = GoogleClient(engine, get_connection(engine, workspace["id"], None, "google"))
                    await g.send(build_raw_email(sender=None, to=u["email"], subject=f"[OfinTech Desk] {wf['name']}",
                                                 body=message))
                    sent.append(f"email:{u['email']}")
                except AppError as exc:
                    log.warning("workflow e-mail failed: %s", exc.message)
            for channel in ("telegram", "whatsapp"):
                if channel in step.channels:
                    n = await engine.channels.send_to_member(workspace["id"], u["id"], channel, message)
                    if n:
                        sent.append(f"{channel}:{u['email']}")
        return sent

    # -- callbacks -------------------------------------------------------------------------------
    async def on_agent_done(self, agent_run: dict[str, Any], parent: dict[str, Any]) -> None:
        run = self.engine.db.one("SELECT * FROM workflow_runs WHERE id = ?", (parent["id"],))
        if run is None or run["status"] not in {"waiting", "waiting_approval"}:
            return      # a run that has ended is not ended a second time by an assistant that reports late
        wf = self.engine.db.one("SELECT * FROM workflows WHERE id = ?", (run["workflow_id"],))
        definition = self._definition(run, wf) if wf else None
        if definition is None:
            return
        step = definition.steps[parent["step"]]
        if agent_run["status"] == "waiting_approval":
            self.engine.db.execute("UPDATE workflow_runs SET status = 'waiting_approval' WHERE id = ?", (run["id"],))
            self._log(run, step.id, "The agent is waiting for an approval.")
            return
        if agent_run["status"] == "error":
            self._log(run, step.id, agent_run.get("error") or "Agent failed.", "error")
            code = loads(agent_run["state"], {}).get("error_code")
            if code == "agent_stopped":
                # its agent was paused, archived or deleted, or its owner can no longer act: stopped, which is not
                # a failure of its work
                cause = self.engine.studio.stop_cause(run["workspace_id"], run.get("agent_id"), run.get("mode") or "real",
                                                      team_run=run.get("team_run_id"))
                self._finish(run, "stopped", agent_run.get("error"), reason=cause[0] if cause else None)
                return
            if run.get("agent_id") and self.engine.studio.void_code(code):
                # the approval it had just asked for could not stand (its agent was changed while it worked): the
                # run ends with that reason, and whatever else it had open is closed
                self.engine.studio.end_void(run, self.engine.studio.void_code(code))
                return
            if code == "stopped_by_user" and run.get("agent_id"):
                # its owner stopped the conversation the agent was working in, or deleted it: that person stopped
                # the run, which is not a failure of its work (a workflow's run fails here, as it always has)
                self._finish(run, "stopped", agent_run.get("error"), reason="cancelled")
                return
            if step.on_error == "continue":
                context = loads(run["context"], {})
                context["steps"][step.id] = {"output": "", "error": agent_run.get("error")}
                self.engine.db.execute("UPDATE workflow_runs SET status = 'running', step_index = ?, context = ? "
                                       "WHERE id = ?", (parent["step"] + 1, dumps(context), run["id"]))
                self._spawn(run["id"])
                return
            self._finish(run, "failed", agent_run.get("error"), code=code)
            return
        if agent_run["status"] != "done":
            return
        state = loads(agent_run["state"], {})
        context = loads(run["context"], {})
        context["steps"][step.id] = {"output": state.get("final_text", ""), "thread_id": agent_run["thread_id"]}
        self._log(run, step.id, (state.get("final_text") or "")[:500], "ok")
        # An agent's result that holds a figure found in nothing it read is not delivered to others unread, also
        # where its agent delivers without a reading: the reading is written into this run's own steps
        # (desk_engine.studio.figures). A workflow's run is as it always was.
        held = self.engine.studio.reading_needed(run, parent["step"], agent_run["thread_id"]) if run.get("agent_id") else None
        if held:
            context["held"] = held["why"]
            self._log(run, held["step"], held["words"])
            self.engine.db.execute("UPDATE workflow_runs SET status = 'running', step_index = ?, context = ?, "
                                   "definition = ? WHERE id = ?",
                                   (parent["step"] + 1, dumps(context), dumps(held["definition"]), run["id"]))
        else:
            self.engine.db.execute("UPDATE workflow_runs SET status = 'running', step_index = ?, context = ? WHERE id = ?",
                                   (parent["step"] + 1, dumps(context), run["id"]))
        self._spawn(run["id"])

    def on_team_done(self, run_id: str, index: int, report: str, found: dict[str, Any] | None) -> None:
        """Every step of a team's plan has ended. The report put together from them is the run's result, and the
        run goes on as an agent's does: read first where the team says so, or where a step's figures ask for it,
        then delivered."""
        run = self.engine.db.one("SELECT * FROM workflow_runs WHERE id = ?", (run_id,))
        if run is None or run["finished_at"] is not None or run["status"] not in {"waiting", "waiting_approval"}:
            return
        context = loads(run["context"], {})
        context["steps"]["work"] = {"output": report, "figures": found, "checked": True}
        self._log(run, "work", "Every step of the plan has ended.", "ok")
        held = self.engine.studio.reading_needed(run | {"context": dumps(context)}, index, None)
        if held:
            context["held"] = held["why"]
            self._log(run, held["step"], held["words"])
            self.engine.db.execute("UPDATE workflow_runs SET status = 'running', step_index = ?, context = ?, "
                                   "definition = ? WHERE id = ?",
                                   (index + 1, dumps(context), dumps(held["definition"]), run_id))
        else:
            self.engine.db.execute("UPDATE workflow_runs SET status = 'running', step_index = ?, context = ? WHERE id = ?",
                                   (index + 1, dumps(context), run_id))
        self._spawn(run_id)

    async def on_approval(self, approval: dict[str, Any], approved: bool, *, changes: str | None = None,
                          by: str | None = None) -> None:
        run = self.engine.db.one("SELECT * FROM workflow_runs WHERE id = ?", (approval["source_id"],))
        if run is None or run["status"] != "waiting_approval":
            return
        if approval["tool"] == "workflow.approval" and run.get("agent_id") and \
                (loads(approval["arguments"], {}) or {}).get("checkpoint"):
            # a reading in the middle of a team's plan: the plan goes on or the run ends; nothing is delivered here
            self.engine.studio.teams.decided(run, approval, approved)
            return
        index = int(loads(approval["arguments"], {}).get("step", run["step_index"])) \
            if approval["tool"] == "workflow.approval" else run["step_index"]
        wf = self.engine.db.one("SELECT * FROM workflows WHERE id = ?", (run["workflow_id"],))
        definition = self._definition(run, wf)
        step = definition.steps[index]
        if not approved:
            if changes and run.get("agent_id") and approval["tool"] == "workflow.approval" and \
                    self._work_again(run, wf, definition, index, changes, by):
                return
            self._log(run, step.id, "Rejected.", "error")
            self._finish(run, "rejected", "An approver rejected this step.")
            return
        if run.get("agent_id"):
            # an agent that was paused, archived or deleted while its run waited, or whose owner can no longer act,
            # goes no further whatever was decided: the approval is closed unused and the run stops
            cause = self.engine.studio.stop_cause(run["workspace_id"], run["agent_id"], run.get("mode") or "real",
                                           team_run=run.get("team_run_id"))
            if cause:
                self.engine.db.execute("UPDATE approvals SET status = 'expired' WHERE id = ? AND status = 'approved'",
                                       (approval["id"],))
                self._log(run, step.id, cause[1], "error")
                self._finish(run, "stopped", cause[1], reason=cause[0])
                return
        context = loads(run["context"], {})
        if approval["tool"] != "workflow.approval":
            workspace = self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (run["workspace_id"],))
            if not self._may_act(run["workspace_id"], wf["created_by"]):
                self._finish(run, "failed", "The workflow's creator is no longer an active member of this workspace.")
                return
            ctx = ToolContext(self.engine, workspace, wf["created_by"], None, run["id"], "workflow")
            tools = await self._tools(run, ctx)
            tool = tools.get(approval["tool"])
            if tool is None:
                self._finish(run, "failed", f"Tool {approval['tool']} is no longer available.")
                return
            args = loads(approval["arguments"], {})
            refused = self.engine.approvals.claim(approval_id=approval["id"], workspace_id=run["workspace_id"],
                                                  tool=approval["tool"], requested_by=wf["created_by"], arguments=args,
                                                  executor=approval.get("decided_by"))
            if refused:
                self._finish(run, "failed", f"The approval for {approval['tool']} is {refused} and cannot be used.")
                return
            out = await tool.run(ctx, args)
            self.engine.approvals.finish(approval["id"], ok=not out.text.startswith("Error:"), text=out.text)
            self.engine.audit(run["workspace_id"], approval.get("decided_by"), "tool.run", approval["tool"],
                              {"source": "workflow", "effect": "write"}, resource_type="tool", decision="approved",
                              approval_id=approval["id"], result="error" if out.text.startswith("Error:") else "ok",
                              request_id=run["id"])
            context["steps"][step.id] = {"output": out.text, "data": out.data}
            self._log(run, step.id, out.text[:500], "ok")
        else:
            refused = self.engine.approvals.claim(approval_id=approval["id"], workspace_id=run["workspace_id"],
                                                  tool="workflow.approval", requested_by=wf["created_by"],
                                                  arguments={"step": index}, executor=approval.get("decided_by"))
            if refused:
                self._finish(run, "failed", f"The approval for this step is {refused} and cannot be used.")
                return
            self.engine.approvals.finish(approval["id"], ok=True, text="approved")
            self._log(run, step.id, "Approved.", "ok")
        self.engine.db.execute("UPDATE workflow_runs SET status = 'running', step_index = ?, context = ? WHERE id = ?",
                               (index + 1, dumps(context), run["id"]))
        self._spawn(run["id"])

    def _work_again(self, run: dict[str, Any], wf: dict[str, Any], definition: WorkflowDef, review: int,
                    words: str, by: str | None) -> bool:
        """A person who read an agent's result asked for changes. The agent does its work again, in the
        conversation it worked in and with that person's words; the result is then read again before anything is
        delivered. False when the run has no step of the agent's own before this one, or no conversation left."""
        engine = self.engine
        work = next((i for i in range(review - 1, -1, -1) if definition.steps[i].type == "agent"), None)
        context = loads(run["context"], {})
        thread_id = ((context.get("steps") or {}).get(definition.steps[work].id) or {}).get("thread_id") if work is not None else None
        workspace = engine.db.one("SELECT * FROM workspaces WHERE id = ?", (run["workspace_id"],))
        if work is None or not thread_id or workspace is None or \
                engine.db.one("SELECT 1 FROM threads WHERE id = ? AND workspace_id = ?", (thread_id, run["workspace_id"])) is None:
            return False
        cause = engine.studio.stop_cause(run["workspace_id"], run["agent_id"], run.get("mode") or "real",
                                           team_run=run.get("team_run_id"))
        if cause:
            self._log(run, definition.steps[review].id, cause[1], "error")
            self._finish(run, "stopped", cause[1], reason=cause[0])
            return True
        who = engine.db.one("SELECT name FROM users WHERE id = ?", (by,)) if by else None
        self._log(run, definition.steps[review].id, "Changes were asked for.", "again")
        self._log(run, definition.steps[work].id, "Doing the work again with the changes that were asked for.")
        engine.db.execute("UPDATE workflow_runs SET status = 'waiting', step_index = ? WHERE id = ?", (work, run["id"]))
        try:
            engine.agent.start_turn(
                workspace, wf["created_by"], thread_id,
                f"{(who or {}).get('name') or 'A person'} read the result before it was delivered and asked for "
                f"changes:\n\n{words}\n\nDo the work again with this in mind, with the tools you have been given, and "
                "end with the whole result as the people it is for should read it.",
                parent={"type": "workflow_run", "id": run["id"], "step": work}, source="workflow",
                state_extra={"agent_scope": engine.studio.scope_for(run).to_state()})
        except AppError as exc:
            # the conversation cannot take another turn: the run does not wait for one that will never come
            self._log(run, definition.steps[work].id, exc.message, "error")
            self._finish(run, "failed", exc.message)
        return True

    async def resume_interrupted(self) -> None:
        """After a restart, continue runs that were executing plain steps, and tell the runs whose assistant was
        cut short that it will not answer: such a run ends the way it does when its assistant fails (it goes on
        only where its step says ``on_error: continue``). A run that waits for a person's approval is left as it
        is; the decision finds it."""
        for r in self.engine.db.all("SELECT id FROM workflow_runs WHERE status = 'running'"):
            self._spawn(r["id"])
        cut, self.engine.cut_short = self.engine.cut_short, []
        for agent_run_id in cut:
            turn = self.engine.db.one("SELECT * FROM agent_runs WHERE id = ?", (agent_run_id,))
            if turn is not None and turn["status"] == "error":
                await self.engine.on_agent_run_update(turn)

    # -- triggers --------------------------------------------------------------------------------
    async def tick(self) -> None:
        ts = now()
        # an agent's runs that have run out of time are ended first (desk_engine.studio.schedule)
        await self.engine.studio.out_of_time(ts)
        # the scheduler asks this every fifteen seconds; off the event loop, like the Telegram poller's read
        due = await self.engine.read(self.engine.db.all, "SELECT * FROM workflows WHERE enabled = 1 AND next_run_at "
                                     "IS NOT NULL AND next_run_at <= ?", (ts,))
        for wf in due:
            workspace = self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (wf["workspace_id"],))
            if workspace is None:
                continue
            definition = loads(wf["definition"], {})
            if wf.get("agent_id"):
                # an agent's timetable has rules of its own: a time runs once, one run at a time, and a time that
                # does not start is written down with the reason. The Studio moves the timetable on.
                try:
                    self.engine.studio.due(workspace, {**wf, "definition": definition}, ts)
                except Exception:  # noqa: BLE001 -- one agent that cannot be started must not keep the others waiting
                    log.exception("scheduled start of agent %s failed", wf["agent_id"])
                    self.engine.background_failed("agent_schedule")
                    self.engine.db.execute("UPDATE workflows SET next_run_at = ? WHERE id = ? AND enabled = 1",
                                           (self.next_run(definition, workspace), wf["id"]))
                continue
            self.engine.db.execute("UPDATE workflows SET next_run_at = ? WHERE id = ?",
                                   (self.next_run(definition, workspace), wf["id"]))
            try:
                self.start(workspace, {**wf, "definition": definition}, {"type": "schedule", "at": ts}, wf["created_by"])
            except AppError as exc:
                # one workflow or agent that cannot start must not keep the others that are due from starting
                log.warning("scheduled start of %s refused: %s", wf["id"], exc.message)
        # and last an agent's tries whose time has come: a time of its timetable that came just now is the newer run
        await self.engine.studio.tries(ts)
        await self.engine.studio.teams.round()  # plans that wait for an agent that was busy, or have reached a limit
        await self.engine.studio.old_runs(ts)   # and what is older than the workspace keeps an agent's runs

    async def poll_email(self) -> None:
        from ..connectors.google import GoogleClient
        from ..connectors.oauth import get_connection

        # asked on the scheduler's first tick and every five minutes; off the event loop, as in tick()
        for wf in await self.engine.read(self.engine.db.all, "SELECT * FROM workflows WHERE enabled = 1"):
            definition = loads(wf["definition"], {})
            trig = definition.get("trigger", {})
            if trig.get("type") != "email":
                continue
            key = f"wf_email_cursor:{wf['id']}"
            cursor = loads(self.engine.db.scalar("SELECT value FROM settings WHERE key = ?", (key,)), None)
            started = int(now())
            if cursor is None:
                self._set(key, started)  # first poll: only mail that arrives from now on
                continue
            workspace = self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (wf["workspace_id"],))
            try:
                client = GoogleClient(self.engine, get_connection(self.engine, wf["workspace_id"],
                                                                  trig.get("connection_id"), "google"))
                messages = await client.search(f"({trig['query']}) after:{int(cursor)}", 10)
            except AppError as exc:
                log.warning("e-mail trigger for %s: %s", wf["id"], exc.message)
                continue
            if messages and token_budget.uses_model(definition) and token_budget.reached(self.engine, workspace):
                continue  # the cursor stays where it is, so this mail starts the workflow once the budget allows it
            self._set(key, started)
            for m in reversed(messages):
                payload = {"type": "email", "message_id": m["id"], "from": m["from"], "subject": m["subject"],
                           "snippet": m["snippet"], "attachments": m["attachments"],
                           "text": f"{m['subject']}\n{m['snippet']}"}
                self.start(workspace, {**wf, "definition": definition}, payload, wf["created_by"])

    def _set(self, key: str, value: Any) -> None:
        with self.engine.db.tx() as c:
            c.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                      (key, dumps(value)))

    def match_channel_command(self, ws_id: str, text: str) -> dict[str, Any] | None:
        word = re.split(r"\s+", text.strip(), maxsplit=1)[0].lstrip("/").lower() if text.strip() else ""
        if not word:
            return None
        for wf in self.engine.db.all("SELECT * FROM workflows WHERE workspace_id = ? AND enabled = 1 AND agent_id IS NULL",
                                     (ws_id,)):
            trig = loads(wf["definition"], {}).get("trigger", {})
            if trig.get("type") == "channel_command" and trig["keyword"].lstrip("/").lower() == word:
                return wf
        return None


def audience(engine: Engine, ws_id: str, owner: str, recipients: str) -> list[dict[str, Any]]:
    """The people a ``notify`` step reaches at this moment: the run's own person, or the workspace's active members
    at or above a role. Written once, so that what an approval says a delivery would reach is what it reaches."""
    from ..web import ROLES

    if recipients == "me":
        return engine.db.all("SELECT u.* FROM users u WHERE u.id = ?", (owner,))
    min_role = {"admins": "admin", "editors": "editor", "everyone": "viewer"}[recipients]
    allowed = ROLES[ROLES.index(min_role):]
    marks = ",".join("?" for _ in allowed)
    return engine.db.all(f"SELECT u.* FROM users u JOIN members m ON m.user_id = u.id WHERE m.workspace_id = ? "  # noqa: S608
                         f"AND m.role IN ({marks}) AND u.disabled = 0", (ws_id, *allowed))


def timeline(definition: dict[str, Any], run: dict[str, Any]) -> list[dict[str, Any]]:
    """One row per step: what happened, when, how long it took and what it produced."""
    log_items = run["log"] if isinstance(run["log"], list) else loads(run["log"], [])
    outputs = (run["context"] if isinstance(run["context"], dict) else loads(run["context"], {})).get("steps", {})
    rows = []
    all_steps = definition.get("steps", [])
    looped = {all_steps[j].get("id") for i, st in enumerate(all_steps) if st.get("type") == "loop"
              for j in range(i + 1, min(i + 1 + int(st.get("body") or 0), len(all_steps)))}
    for i, step in enumerate(all_steps):
        entries = [e for e in log_items if e.get("step") == step.get("id")]
        status = "pending"
        if entries:
            last = entries[-1]["status"]
            # "again": a person asked for changes at this step, so it will be come to again and is not under way
            status = {"ok": "done", "error": "failed", "retry": "running", "again": "pending"}.get(last, "running")
            if last == "info" and run["status"] == "waiting_approval":
                status = "waiting"
        elif i < run.get("step_index", 0) and run["status"] in {"done", "running", "waiting", "waiting_approval"}:
            status = "skipped"
        if run["status"] in {"stopped", "failed", "rejected"} and status == "pending" and i > run.get("step_index", 0):
            status = "not run"
        if run["status"] in {"stopped", "failed", "rejected"} and status in {"running", "waiting"}:
            # the run was ended from outside while this step was in flight (stopped by a person, out of time): the
            # step is not still running
            status = "stopped"
        started = entries[0]["at"] if entries else None
        finished = entries[-1]["at"] if entries and status in {"done", "failed"} else None
        ms = sum(e.get("ms", 0) for e in entries if "ms" in e) or (
            round((finished - started) * 1000) if started and finished and finished > started
            # timed, and done in under half a millisecond: 0, not "no time"
            else 0 if any("ms" in e for e in entries) else None)
        out = outputs.get(step.get("id"), {})
        tries = [e for e in entries if e["status"] in {"retry", "ok", "error"}]
        runs = None
        if step.get("id") in looped:
            # once per item is not a retry: count the passes, and the tries of the last pass only
            runs = sum(1 for e in tries if e["status"] != "retry") or None
            last_pass: list[dict[str, Any]] = []
            for e in reversed(tries):
                if last_pass and e["status"] != "retry":
                    break
                last_pass.append(e)
            tries = last_pass
        rows.append({"id": step.get("id"), "name": step.get("name") or step.get("id"), "type": step.get("type"),
                     "status": status, "started_at": started, "finished_at": finished, "ms": ms,
                     "attempts": len(tries) or None, "runs": runs,
                     "output": str(out.get("output", ""))[:1500] if out else "", "error": out.get("error"),
                     "thread_id": out.get("thread_id"), "data": out.get("data") if isinstance(out.get("data"), dict) else None})
    return rows


def upcoming(cron: str, tz: str, count: int = 5) -> list[str]:
    """The next few times a schedule fires, as ISO timestamps in its time zone."""
    from zoneinfo import ZoneInfo

    c = Cron(cron)
    at = datetime.now(UTC)
    out = []
    for _ in range(count):
        at = c.next_after(at, tz)
        out.append(at.astimezone(ZoneInfo(tz)).isoformat(timespec="minutes"))
    return out
