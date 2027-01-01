"""Agent Studio: an agent's timetable, and the rules for a run that it starts.

The workflow engine runs steps and knows nothing of these rules. It asks here, through the Studio, at four moments:
when a time of an agent's timetable has come (``due``), when a run is about to be written (``admit``), when a run has
failed (``retry_plan``), and every time its scheduler comes round (``tick``).

**A slot runs once.** A start made by a timetable carries its slot: the time the timetable's own clock showed, with
the zone, as in ``2026-10-25T01:30[Europe/London]``. The table has a unique index on the agent, the slot and the
attempt, so whatever asks twice (a scheduler that came round again before the row of the timetable was moved on, a
second process on the same database) gets one run. The slot is written in the same transaction that moves the
timetable on.

**One run of an agent at a time.** A run started by hand while another is under way is refused. A slot that comes
while the last run is still working is passed over, and the list of runs says so. A slot that comes while the last
run is only waiting for somebody's decision ends that run (nobody decided in time) and starts.

**A slot that could not start on time** (the Desk was off, or its scheduler was held up) is started once when the
Desk is back, late, and the later slots that had also passed by then are counted and not run. An agent's timetable
can say ``skip`` instead: then a slot that is five minutes late or more is passed over.

**A try that failed for a reason that may pass** is made again, twice at most, five minutes and then thirty minutes
after the failure unless the operator set other waits (``Settings.studio_retry_after``). Only for a run its
timetable started, only when the model could not be reached or the Desk restarted, and never when the run had done
anything a second try would do again (``carried_out``). A try that is waiting for its time is a row with the status
``scheduled``; it is dropped when a newer run starts first.

**A run does not stay open for ever.** A real run that has not finished a day after it started is ended; a test,
after an hour. Both are settings (``Settings.studio_run_seconds``, ``studio_test_seconds``).

**A run can be stopped by a person** while the assistant is working or while it waits for a decision. Not in the
moment an approved action is being carried out or the result is being delivered: that moment is short, and cutting
it could leave a thing half done.

Nothing here reads a session. A run acts as the agent's owner because the owner is written on the agent's row, and
what that person may do is read from the membership each time (``Studio.stop_cause``, the registry's own checks at
every call, and the approval's own check when it is used).
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from .. import token_budget
from ..agent.harness import TRANSIENT_MODEL_ERRORS
from ..db import dumps, loads, new_id, now
from ..errors import AppError, Conflict
from ..workflows.cron import Cron
from .abilities import CREATE, WRITE, ability_tools, kind
from .scope import REAL, TEST

if TYPE_CHECKING:
    from ..app import Engine

LATE = 300                     # a slot started this many seconds after its time, or more, is late
MAX_ATTEMPTS = 3               # the first try and two more, each after its wait (Settings.studio_retry_after)
PASSED_MAX = 1000              # how far the slots that passed while the Desk was away are counted

SCHEDULED, SKIPPED = "scheduled", "skipped"
UNDER_WAY = ("running", "waiting", "waiting_approval")
OPEN = (*UNDER_WAY, SCHEDULED)

RUN, SKIP = "run", "skip"      # what a timetable does with a slot it could not start on time (config.Timetable)

# How a turn of the assistant that the last stop of the engine cut short is marked (app.bootstrap).
INTERRUPTED = "interrupted"
RETRIABLE = frozenset(TRANSIENT_MODEL_ERRORS) | {INTERRUPTED}

MISSING_DATA = "agent_missing_data"     # the refusal of a run whose abilities have nothing to work with (service.run_header)
# Why the Studio passed a slot over or ended a run. The interface has words for each of them in the reader's
# language (ui/src/lib/studio.ts); a code added here without words there is caught by
# tests/test_agent_studio_interface.py. The sentences below are what the API, the audit log and an outgoing
# webhook carry.
BUSY, OWNER, MISSED, SUPERSEDED, NOT_ACTIVE, DELETED, DEADLINE, CANCELLED, UNDECIDED, CANNOT_START, NO_DATA, BUDGET = (
    "busy", "owner_cannot_act", "missed", "superseded", "not_active", "deleted", "deadline", "cancelled", "undecided",
    "cannot_start", "missing_data", token_budget.CODE)
# Why an approval the run was waiting for became void, which ends the run (desk_engine.studio.review).
AGENT_CHANGED, RECIPIENTS_CHANGED, DATA_CHANGED, CONTENT_CHANGED, UNVERIFIABLE = (
    "agent_changed", "recipients_changed", "data_changed", "content_changed", "unverifiable")
VOID = (AGENT_CHANGED, RECIPIENTS_CHANGED, DATA_CHANGED, CONTENT_CHANGED, UNVERIFIABLE)
# Why a run of a team ended, or a step's own run with it (desk_engine.studio.teams).
TEAM_ENDED, TEAM_STEP_FAILED, TEAM_LIMIT_CALLS, TEAM_LIMIT_BUDGET, TEAM_LIMIT_TIME, TEAM_PATH = (
    "team_ended", "team_step_failed", "team_limit_calls", "team_limit_budget", "team_limit_time", "team_path")
TEAM = (TEAM_ENDED, TEAM_STEP_FAILED, TEAM_LIMIT_CALLS, TEAM_LIMIT_BUDGET, TEAM_LIMIT_TIME, TEAM_PATH)
# Why nothing of a workspace's agents runs: an admin stopped them all, or the server's operator did (governance.py).
WORKSPACE_STOPPED, SERVER_STOPPED = "workspace_stopped", "server_stopped"
STOPS = (WORKSPACE_STOPPED, SERVER_STOPPED)
WORDS = {
    BUSY: "The agent's last run was still under way when this one was due, so it did not start.",
    OWNER: "The agent's owner can no longer act in this workspace, so its run stopped.",
    MISSED: "The Desk could not start this run on time, and the agent's timetable says to leave such a run out.",
    SUPERSEDED: "A newer run started before this try's time came, so it was not made.",
    NOT_ACTIVE: "The agent was no longer switched on, so its run stopped.",
    DELETED: "This agent was deleted, so its run stopped.",
    # the row's own sentence says how long the run had (``ran_out``)
    DEADLINE: "This run had not finished in the time it was given, so it was ended.",
    CANCELLED: "A person stopped this run.",
    UNDECIDED: "Nobody decided on this run in time, so it was ended.",
    # with this code the row's own sentence says what stood in the way (a version this Desk cannot read, say)
    CANNOT_START: "This run could not start.",
    # the row's own sentence names the abilities; the agent's page says what each of them is missing
    NO_DATA: "Something this agent reads or connects to was missing when its time came, so it did not run.",
    BUDGET: "The workspace had used its budget for language models for the month, so this run did not start.",
    AGENT_CHANGED: "The agent was changed while this run waited for approval, so the approval no longer stands and "
                   "the run was ended. Nothing was sent.",
    RECIPIENTS_CHANGED: "The people this would have reached changed while it waited for approval, so the approval no "
                        "longer stands and the run was ended. Nothing was sent.",
    DATA_CHANGED: "The workspace's data changed while this run waited for approval, so what it prepared may no longer "
                  "be right. The approval no longer stands and the run was ended. Nothing was sent.",
    CONTENT_CHANGED: "What this run would have done is no longer what the approval was asked for, so the approval no "
                     "longer stands and the run was ended. Nothing was sent.",
    UNVERIFIABLE: "What this approval was asked for can no longer be checked, so it was closed and the run was ended. "
                  "Nothing was sent.",
    TEAM_ENDED: "The team's run this step was part of ended, so it stopped.",
    TEAM_STEP_FAILED: "A step of the team's plan did not finish, so the run ended there.",
    TEAM_LIMIT_CALLS: "The run reached the number of calls its plan allows, so it was stopped.",
    TEAM_LIMIT_BUDGET: "The run reached the tokens its plan allows, so it was stopped.",
    TEAM_LIMIT_TIME: "The run reached the time its plan allows, so it was stopped.",
    TEAM_PATH: "An agent of the plan is gone or is no longer the team's owner's own, so the run stopped before that "
               "step. Nothing was handed on.",
    WORKSPACE_STOPPED: "An admin has stopped every agent of this workspace. Nothing runs until the stop is lifted.",
    SERVER_STOPPED: "The operator of this server has stopped every agent. Nothing runs until the operator lifts the "
                    "stop.",
}
REASONS = tuple(WORDS)


# -- the slot ------------------------------------------------------------------------------------------------
def zone(trigger: dict[str, Any], workspace: dict[str, Any]) -> str:
    return trigger.get("timezone") or workspace.get("timezone") or "UTC"


def slot_key(at: float, tz: str) -> str:
    """The slot a scheduled start is for: what the timetable's own clock showed at that moment, and whose clock.

    It is the clock's time and not the moment, so the two showings of an hour that a clock shows twice have one
    key; and the zone is part of it, so a timetable that is moved to another zone never meets a key it made in the
    old one."""
    return datetime.fromtimestamp(at, ZoneInfo(tz)).strftime("%Y-%m-%dT%H:%M") + f"[{tz}]"


def passed(cron: Cron, tz: str, at: float, until: float, limit: int = PASSED_MAX) -> int:
    """How many more times of the timetable came after the one at ``at`` and no later than ``until``. Counted as
    far as ``limit``: a timetable for every minute and a Desk that was off for a month is not walked to the end."""
    count, moment = 0, datetime.fromtimestamp(at, UTC)
    while count < limit:
        moment = cron.next_after(moment, tz)
        if moment.timestamp() > until:
            break
        count += 1
    return count


# -- what a run has in the engine ------------------------------------------------------------------------------
def conversations(engine: Engine, ws_id: str, run_id: str) -> list[str]:
    """The conversations the assistant worked in for this run."""
    return [t["id"] for t in engine.db.all("SELECT id FROM threads WHERE workspace_id = ? AND channel = ?",
                                           (ws_id, dumps({"type": "workflow", "run_id": run_id})))]


def turns(engine: Engine, ws_id: str, run_id: str) -> list[dict[str, Any]]:
    """The assistant's turns of this run, with where each stands."""
    threads = conversations(engine, ws_id, run_id)
    if not threads:
        return []
    marks = ", ".join("?" for _ in threads)
    return engine.db.all(f"SELECT id, thread_id, status FROM agent_runs WHERE workspace_id = ? AND thread_id IN "  # noqa: S608
                         f"({marks})", (ws_id, *threads))


def _approvals(engine: Engine, run: dict[str, Any], statuses: tuple[str, ...]) -> list[dict[str, Any]]:
    """The approvals asked for in this run, by its own steps or by the assistant inside one, in these states."""
    ids = [t["id"] for t in turns(engine, run["workspace_id"], run["id"])]
    by_turn = f" OR (source = 'agent' AND source_id IN ({', '.join('?' for _ in ids)}))" if ids else ""
    return engine.db.all(
        f"SELECT id, status, tool FROM approvals WHERE workspace_id = ? AND status IN "  # noqa: S608
        f"({', '.join('?' for _ in statuses)}) AND ((source = 'workflow' AND source_id = ?){by_turn})",
        (run["workspace_id"], *statuses, run["id"], *ids))


def executing(engine: Engine, run: dict[str, Any]) -> bool:
    """An approved action of this run is being carried out at this moment."""
    return bool(_approvals(engine, run, ("executing",)))


def waits_for_a_person(engine: Engine, run: dict[str, Any]) -> bool:
    """The run is doing nothing but wait for somebody's decision. The row alone does not say so: after an approval
    inside the assistant's step the row keeps saying ``waiting_approval`` while the assistant carries on."""
    if run["status"] != "waiting_approval":
        return False
    if any(t["status"] == "running" for t in turns(engine, run["workspace_id"], run["id"])):
        return False
    task = engine.workflows.tasks.get(run["id"])
    return (task is None or task.done()) and not executing(engine, run)


def carried_out(engine: Engine, run: dict[str, Any]) -> bool:
    """Whether this run did anything that a second try would do again: a person approved one of its actions
    (carried out or not, the approval was given for this run), or it called an ability that makes, changes or
    sends something and the call went through. Reading and calculating can be done twice; nothing else is."""
    if _approvals(engine, run, ("approved", "executing", "executed")):
        return True
    threads = conversations(engine, run["workspace_id"], run["id"])
    if not threads:
        return False
    known = ability_tools(engine)
    marks = ", ".join("?" for _ in threads)
    for m in engine.db.all(f"SELECT payload FROM messages WHERE role = 'tool' AND thread_id IN ({marks})",  # noqa: S608
                           tuple(threads)):
        payload = loads(m["payload"], {}) or {}
        if payload.get("status") != "ok":
            continue
        tool = known.get(str(payload.get("name")))
        if tool is None or kind(tool) in (CREATE, WRITE):
            return True         # an ability this Desk no longer knows is taken to have done something
    return False


# -- trying again ------------------------------------------------------------------------------------------------
def retry_plan(engine: Engine, run: dict[str, Any], status: str, code: str | None) -> dict[str, Any] | None:
    """The next try of a run that has just failed, or None when there is none. See the module's own words for
    when a try is made again."""
    if status != "failed" or run.get("mode") != REAL or not run.get("slot") or code not in RETRIABLE:
        return None
    attempt = int(run.get("attempt") or 1)
    if attempt >= MAX_ATTEMPTS:
        return None
    agent = engine.db.one("SELECT state FROM agents WHERE id = ? AND workspace_id = ?",
                          (run["agent_id"], run["workspace_id"]))
    if agent is None or agent["state"] != "active" or carried_out(engine, run):
        return None
    return {"attempt": attempt + 1, "retry_of": run.get("retry_of") or run["id"],
            "start_after": now() + engine.settings.studio_retry_after[attempt - 1]}


def retry_row(run: dict[str, Any], plan: dict[str, Any], ts: float) -> dict[str, Any]:
    """The row of a try that waits for its time. It holds no steps and no version: both are read when it starts,
    from the version that is switched on then."""
    trigger = loads(run["trigger"], {}) if isinstance(run.get("trigger"), str) else dict(run.get("trigger") or {})
    return {"id": new_id("wr_"), "workflow_id": run["workflow_id"], "workspace_id": run["workspace_id"],
            "trigger": dumps(trigger | {"attempt": plan["attempt"]}), "status": SCHEDULED, "step_index": 0,
            "context": "{}", "log": "[]", "started_by": run.get("started_by"), "started_at": ts,
            "agent_id": run["agent_id"], "agent_version": run.get("agent_version"), "mode": REAL,
            "slot": run["slot"], "attempt": plan["attempt"], "retry_of": plan["retry_of"],
            "start_after": plan["start_after"]}


# -- writing the row of a run ------------------------------------------------------------------------------------
def _insert(c: Any, values: dict[str, Any]) -> None:
    cols = list(values)
    c.execute(f"INSERT INTO workflow_runs ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",  # noqa: S608
              [values[k] for k in cols])


def _slot_taken(exc: sqlite3.IntegrityError) -> bool:
    return "workflow_runs.agent_id" in str(exc) and "workflow_runs.slot" in str(exc)


def admit(engine: Engine, values: dict[str, Any], *, waiting: str | None = None,
          advance: tuple[str, float | None] | None = None) -> None:
    """Writes the row of a run of an agent that is about to start, or refuses.

    One transaction: no other real run of the agent is under way; a try of it that was waiting for its time is
    dropped, because this run is newer; the row is written (for a try whose time has come, its own row becomes the
    run); and where a timetable started it, the timetable is moved on (``advance``: the workflow row and its next
    time). The slot's uniqueness is the table's own."""
    try:
        with engine.db.tx() as c:
            if values["mode"] == REAL:
                marks = ", ".join("?" for _ in OPEN)
                rows = c.execute(
                    f"SELECT id, status, team_run_id FROM workflow_runs INDEXED BY ix_runs_open WHERE finished_at IS NULL "  # noqa: S608
                    f"AND status IN ({marks}) AND agent_id = ? AND workspace_id = ? AND mode = ?",
                    (*OPEN, values["agent_id"], values["workspace_id"], REAL)).fetchall()
                # A step of a team's plan that the Desk does by itself is a run of the team, started while the
                # team's own run is under way: that run, and the other such steps of it, are not another run of the
                # team. Told by the run it names being one of this agent's own, which no step of an agent's is.
                part_of = values.get("team_run_id")
                own_step = bool(part_of) and any(r["id"] == part_of for r in rows)
                if any(r["status"] in UNDER_WAY and not (own_step and part_of in (r["id"], r["team_run_id"])) for r in rows):
                    raise Conflict("This agent is already running. Wait for that run to end, or stop it.",
                                   code="agent_running")
                for r in rows:
                    # a try that waits for its time gives way to a newer run of the agent's own work; a step of a
                    # team's plan is other work, and the try is left to its time
                    if r["id"] != waiting and not values.get("team_run_id"):
                        c.execute("UPDATE workflow_runs SET status = ?, reason = ?, error = ?, finished_at = ? WHERE "
                                  "id = ? AND status = ?", (SKIPPED, SUPERSEDED, WORDS[SUPERSEDED],
                                                           values["started_at"], r["id"], SCHEDULED))
            if waiting is not None:
                keep = ("trigger", "status", "context", "started_at", "agent_version", "definition", "deadline_at")
                done = c.execute(
                    f"UPDATE workflow_runs SET {', '.join(f'{k} = ?' for k in keep)}, start_after = NULL WHERE "  # noqa: S608
                    "id = ? AND status = ? AND finished_at IS NULL",
                    (*(values[k] for k in keep), waiting, SCHEDULED)).rowcount
                if not done:
                    raise Conflict("That try is no longer waiting for its time.", code="slot_taken")
            else:
                _insert(c, values)
            if advance is not None:
                c.execute("UPDATE workflows SET next_run_at = ? WHERE id = ? AND enabled = 1", (advance[1], advance[0]))
    except sqlite3.IntegrityError as exc:
        if not _slot_taken(exc):
            raise
        raise Conflict("This time of the timetable has already been started.", code="slot_taken") from exc


def run_seconds(engine: Engine, mode: str) -> int:
    """How long after it started a run that has not finished is ended."""
    return engine.settings.studio_test_seconds if mode == TEST else engine.settings.studio_run_seconds


def time_given(run: dict[str, Any]) -> int | None:
    """How many seconds the run had, from its start to the moment it is ended at. Read from its own row and not from
    the settings: a run keeps the last moment it was given when it started, whatever is set afterwards."""
    started, last = run.get("started_at"), run.get("deadline_at")
    return round(last - started) if started and last and last > started else None


def _length(seconds: int) -> str:
    """A length of time that was set, said exactly: in the largest unit it holds two or more whole ones of."""
    for unit, name in ((86400, "days"), (3600, "hours"), (60, "minutes")):
        if seconds >= 2 * unit and seconds % unit == 0:
            return f"{seconds // unit} {name}"
    return f"{seconds} seconds"


def ran_out(run: dict[str, Any]) -> str:
    """The sentence of a run that has run out of time, with the time it had."""
    given = time_given(run)
    if given is None:
        return WORDS[DEADLINE]
    return (f"This {'test' if run.get('mode') == TEST else 'run'} had not finished {_length(given)} after it started, "
            "so it was ended.")


# -- a slot that is passed over ------------------------------------------------------------------------------
def _streak(engine: Engine, ws_id: str, agent_id: str, reason: str) -> bool:
    """Whether the agent's last row was already passed over for this reason: people are told once, not at every
    slot."""
    last = engine.db.one("SELECT status, reason FROM workflow_runs WHERE agent_id = ? AND workspace_id = ? AND "
                         "mode = ? ORDER BY started_at DESC LIMIT 1", (agent_id, ws_id, REAL))
    return last is not None and last["status"] == SKIPPED and last["reason"] == reason


def _tell(engine: Engine, ws_id: str, wf: dict[str, Any], reason: str) -> None:
    link = f"/agents/{wf['agent_id']}"
    if reason == OWNER:
        engine.notify_role(ws_id, "admin", "workflow", f"Agent '{wf['name']}' did not run: its owner can no longer "
                                                       "act in this workspace.", link)
    elif reason == BUSY:
        engine.notify(ws_id, wf["created_by"], "workflow", f"Agent '{wf['name']}' did not run at its time: its last "
                                                           "run was still under way.", link)
    elif reason == CANNOT_START:
        engine.notify(ws_id, wf["created_by"], "workflow", f"Agent '{wf['name']}' could not start at its time. Open it "
                                                           "to see why.", link)
    elif reason == NO_DATA:
        engine.notify(ws_id, wf["created_by"], "workflow", f"Agent '{wf['name']}' did not run at its time: something "
                                                           "it reads or connects to is missing. Open it to see what.", link)


def skip(engine: Engine, workspace: dict[str, Any], wf: dict[str, Any], trigger: dict[str, Any], slot: str,
         reason: str, *, version: int | None, advance: tuple[str, float | None] | None = None,
         message: str | None = None) -> str | None:
    """Writes down that a slot did not run, and why. Nothing is started; the timetable is moved on in the same
    transaction. A slot that already has a row (it ran, or was passed over before) gets no second one."""
    ws_id, ts = workspace["id"], now()
    told = _streak(engine, ws_id, wf["agent_id"], reason)
    values = {"id": new_id("wr_"), "workflow_id": wf["id"], "workspace_id": ws_id, "trigger": dumps(trigger),
              "status": SKIPPED, "step_index": 0, "context": "{}", "log": "[]",
              "error": message or WORDS.get(reason), "reason": reason, "started_by": wf["created_by"],
              "started_at": ts, "finished_at": ts, "agent_id": wf["agent_id"], "agent_version": version, "mode": REAL,
              "slot": slot, "attempt": 1}
    try:
        with engine.db.tx() as c:
            _insert(c, values)
            if advance is not None:
                c.execute("UPDATE workflows SET next_run_at = ? WHERE id = ? AND enabled = 1", (advance[1], advance[0]))
    except sqlite3.IntegrityError as exc:
        if not _slot_taken(exc):
            raise
        _advance(engine, advance)
        return None
    engine.audit(ws_id, None, "agent.run.skipped", wf["agent_id"],
                 {"run_id": values["id"], "slot": slot, "reason": reason, "missed": trigger.get("missed")},
                 resource_type="agent")
    if not told:
        _tell(engine, ws_id, wf, reason)
    return str(values["id"])


def _advance(engine: Engine, advance: tuple[str, float | None] | None) -> None:
    if advance is not None:
        engine.db.execute("UPDATE workflows SET next_run_at = ? WHERE id = ? AND enabled = 1", (advance[1], advance[0]))


# -- ending a run from outside it ----------------------------------------------------------------------------
def halt(engine: Engine, run: dict[str, Any], status: str, reason: str, message: str) -> bool:
    """Ends a run that is under way, whatever it is doing. The run is marked first, so that nothing which reports
    after this can end it differently; then the assistant's turn and the engine's own step are cancelled, and every
    approval of the run that was still open is closed, so that none can be given afterwards for a run that is over.
    Returns False when the run had ended by itself meanwhile."""
    if not engine.workflows._finish(run, status, message, reason=reason):  # noqa: SLF001 -- the engine's one way to end a run
        return False
    ws_id, ts = run["workspace_id"], now()
    step = engine.workflows.tasks.get(run["id"])
    if step is not None and not step.done():
        step.cancel()
    for turn in turns(engine, ws_id, run["id"]):
        if turn["status"] not in ("running", "waiting_approval"):
            continue
        task = engine.agent.tasks.get(turn["thread_id"])
        if task is not None and not task.done():
            task.cancel()
        engine.db.execute("UPDATE agent_runs SET status = 'error', error = ?, updated_at = ? WHERE id = ? AND status "
                          "IN ('running', 'waiting_approval')", (message, ts, turn["id"]))
        engine.events.publish(turn["thread_id"], {"type": "run", "run": {"status": "error", "error": message}})
    open_ = [a["id"] for a in _approvals(engine, run, ("pending", "approved"))]
    if open_:
        marks = ", ".join("?" for _ in open_)
        engine.db.execute(f"UPDATE approvals SET status = 'expired' WHERE status IN ('pending', 'approved') AND "  # noqa: S608
                          f"id IN ({marks})", tuple(open_))
    return True


# -- a time of the timetable has come ------------------------------------------------------------------------
def due(engine: Engine, workspace: dict[str, Any], wf: dict[str, Any], ts: float) -> None:
    """One time of an agent's timetable has come: start its run, or write down why it did not start. ``wf`` is the
    agent's own row in ``workflows``, with its definition read."""
    studio, ws_id, agent_id = engine.studio, workspace["id"], wf["agent_id"]
    trigger_def = wf["definition"].get("trigger") or {}
    agent = engine.db.one("SELECT * FROM agents WHERE id = ? AND workspace_id = ?", (agent_id, ws_id))
    if agent is None or agent["state"] != "active" or trigger_def.get("type") != "schedule":
        # a row with a time to run at and no timetable switched on behind it: nothing is started for it, and the
        # time is taken away so that it is not asked about again
        engine.db.execute("UPDATE workflows SET next_run_at = NULL WHERE id = ?", (wf["id"],))
        return
    tz = zone(trigger_def, workspace)
    cron = Cron(trigger_def["cron"])
    at = float(wf["next_run_at"])
    slot = slot_key(at, tz)
    advance = (wf["id"], engine.workflows.next_run(wf["definition"], workspace))
    late, later = ts - at, passed(cron, tz, at, ts)
    trigger: dict[str, Any] = {"type": "schedule", "at": ts, "slot": slot, "due": at}
    if late >= LATE:
        trigger["late"] = round(late)
    if later:
        trigger["missed"] = later
    version = agent["active_version"]

    def passed_over(reason: str, message: str | None = None) -> None:
        skip(engine, workspace, wf, trigger, slot, reason, version=version, advance=advance, message=message)

    halted = studio.stopped(ws_id)
    if halted:
        # a time that comes during a stop is written down and not made up for when the stop is lifted
        return passed_over(halted)
    if late >= LATE and studio.missed_rule(ws_id, agent_id, version) == SKIP:
        return passed_over(MISSED)
    if not engine.workflows._may_act(ws_id, agent["owner_id"]):  # noqa: SLF001 -- the engine's own rule for who a run acts as
        return passed_over(OWNER)
    # asked before a run that waits for a person is ended to make room: nothing would start in its place
    spent = token_budget.reached(engine, workspace)
    if spent:
        return passed_over(BUDGET, spent)
    marks = ", ".join("?" for _ in UNDER_WAY)
    for other in engine.db.all(
            f"SELECT * FROM workflow_runs INDEXED BY ix_runs_open WHERE finished_at IS NULL AND status IN ({marks}) "  # noqa: S608
            "AND agent_id = ? AND workspace_id = ? AND mode = ?", (*UNDER_WAY, agent_id, ws_id, REAL)):
        # a run that only waits for a person gives way to the time that has come. A step of a team's plan does
        # not: it is part of another run, which is not ended for this agent's own timetable
        if other.get("team_run_id") or not waits_for_a_person(engine, other) or \
                not halt(engine, other, "stopped", UNDECIDED, WORDS[UNDECIDED]):
            return passed_over(BUSY)
        engine.notify(ws_id, agent["owner_id"], "workflow", f"Agent '{wf['name']}': nobody decided on its last run "
                                                            "before the next one was due, so that run was ended.",
                      f"/agents/{agent_id}?run={other['id']}")
    try:
        engine.workflows.start(workspace, wf, trigger, agent["owner_id"], slot=slot, advance=advance)
    except AppError as exc:
        if exc.code == "slot_taken":
            return _advance(engine, advance)       # it has its row already: the timetable is only moved on
        if exc.code == "agent_running":
            return passed_over(BUSY)
        # what its abilities work on is gone, or (for instance) a version this Desk can no longer read: the row says
        # why, and the next time is tried again
        passed_over(NO_DATA if exc.code == MISSING_DATA else CANNOT_START, exc.message)


def start_try(engine: Engine, row: dict[str, Any], ts: float) -> None:
    """The time of a try that was waiting has come. Everything is asked again as it is now: the agent is switched
    on, its owner can act; and the try starts from the version that is switched on now."""
    ws_id, agent_id = row["workspace_id"], row["agent_id"]

    def drop(reason: str, message: str | None = None) -> None:
        done = engine.db.execute("UPDATE workflow_runs SET status = ?, reason = ?, error = ?, finished_at = ? WHERE "
                                 "id = ? AND status = ?", (SKIPPED, reason, message or WORDS.get(reason), ts, row["id"],
                                                          SCHEDULED))
        if done:
            engine.audit(ws_id, None, "agent.run.skipped", agent_id,
                         {"run_id": row["id"], "slot": row["slot"], "reason": reason, "attempt": row["attempt"]},
                         resource_type="agent")

    workspace = engine.db.one("SELECT * FROM workspaces WHERE id = ?", (ws_id,))
    wf = engine.db.one("SELECT * FROM workflows WHERE id = ? AND workspace_id = ?", (row["workflow_id"], ws_id))
    agent = engine.db.one("SELECT * FROM agents WHERE id = ? AND workspace_id = ?", (agent_id, ws_id))
    if workspace is None or wf is None or agent is None or agent["state"] != "active":
        return drop(NOT_ACTIVE if agent is not None else DELETED)
    halted = engine.studio.stopped(ws_id)
    if halted:
        return drop(halted)                        # a try is not made during a stop, and not after it either
    if not engine.workflows._may_act(ws_id, agent["owner_id"]):  # noqa: SLF001
        return drop(OWNER)
    trigger = (loads(row["trigger"], {}) or {}) | {"at": ts, "attempt": row["attempt"]}
    try:
        engine.workflows.start(workspace, {**wf, "definition": loads(wf["definition"], {})}, trigger,
                               agent["owner_id"], slot=row["slot"], waiting=row)
    except AppError as exc:
        if exc.code == "agent_running":
            drop(BUSY)
        elif exc.code != "slot_taken":             # taken: another caller made this very try a moment ago
            drop({MISSING_DATA: NO_DATA, BUDGET: BUDGET}.get(exc.code, CANNOT_START), exc.message)


async def out_of_time(engine: Engine, ts: float) -> None:
    """Asked each time the scheduler comes round, before the timetables are read: end what has run out of time, so
    that an agent whose last run hung is free for the time that comes now."""
    marks = ", ".join("?" for _ in UNDER_WAY)
    late = await engine.read(
        engine.db.all, f"SELECT * FROM workflow_runs INDEXED BY ix_runs_open WHERE finished_at IS NULL AND status IN "  # noqa: S608
                       f"({marks}) AND deadline_at <= ?", (*UNDER_WAY, ts))
    for run in late:
        halt(engine, run, "stopped" if run.get("mode") == TEST else "failed", DEADLINE, ran_out(run))


async def tries(engine: Engine, ts: float) -> None:
    """Asked after the timetables: start the tries whose time has come. After, because a time of the timetable that
    comes at the same moment is the newer run, and a try that waited is dropped for it and not the other way."""
    waiting = await engine.read(
        engine.db.all, "SELECT * FROM workflow_runs INDEXED BY ix_runs_open WHERE finished_at IS NULL AND status = ? "
                       "AND start_after <= ?", (SCHEDULED, ts))
    for row in waiting:
        try:
            start_try(engine, row, ts)
        except Exception:  # noqa: BLE001 -- one try that cannot start must not keep the others from starting
            engine.background_failed("agent_retry")
