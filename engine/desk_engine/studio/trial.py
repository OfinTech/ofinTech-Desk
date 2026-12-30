"""Agent Studio: a test run.

A test run shows what an agent would do and does none of it. Its owner starts one on the newest version saved,
switched on or not, over the sample company or over a copy of the workspace's own datasets up to a day
(``sandbox``). Only the step in which the agent does its work is run: nothing is reviewed, nothing is delivered and
nobody is notified.

What makes it safe is what the agent is handed, decided here on the server and not by anything in a request:

- An ability that reads nothing but datasets and what the engine works out from them (``ON_COPY``), and every
  calculator, is run over the copy. It is given the copy's stand-in for the engine and never the engine itself, so
  what it reads is the copy and what it writes lands in the copy.
- Every other ability stands in for itself. It does nothing: it answers with what a real run would have done at that
  point (waited for a person's approval, created something at once) or says that a test did not read it.
- The registry's own tools are not offered at all, an outside server's tools are not asked for, and the
  assistant's memory is neither read nor marked.

A tool added to the registry later is not in ``ON_COPY``, so it stands in until somebody has looked at what it reads.

The report (``report``) is put together from what was kept of the run: the copy's own count of its rows, the calls
in order, and the result with the trace of its figures. It estimates nothing. A figure it gives was counted or was
computed by the engine; where something was not measured it says so.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import TYPE_CHECKING, Any

from .. import pricing
from ..agent.tools import Tool, ToolContext, ToolOutput
from ..db import dumps, loads
from ..web import role_at_least
from . import abilities, schedule
from .abilities import CREATE, READ, READ_OUTSIDE, WRITE, ability_tools
from .sandbox import SAMPLE, Sandbox
from .scope import TEST_SOURCE, AgentScope

if TYPE_CHECKING:
    from ..app import Engine

COPY, STAND_IN = "copy", "stand_in"

ON_COPY = frozenset({
    # the general ledger and what is worked out from it
    "account_activity", "ageing_report", "bank_reconciliation", "cash_runway", "financial_statements",
    "ledger_anomalies", "ledger_entries", "profit_drivers", "financial_kpis", "kpi_detail", "weekly_cash_forecast",
    # the month-end close; preparing one writes to the copy and to nothing else
    "month_end_close", "prepare_month_end_close",
    # the datasets themselves
    "list_datasets", "describe_dataset", "query_dataset",
})

# The abilities through which a result can rest on a month-end close, and so on how its bank statement was read.
READS_A_CLOSE = frozenset({"month_end_close", "prepare_month_end_close"})

# Why an ability on the agent's list was not given to a test. The first three are a real run's reasons too.
LEFT_OUT = ("unknown_ability", "role_too_low", "ability_off", "sealed", "nothing_in_copy")

# What a test cannot tell its reader, as codes the interface has words for (ui/src/lib/studio.ts).
LIMITS = ("one_run", "invented", "as_it_is_now", "earlier_rows_kept", "not_copied", "no_memory", "not_delivered")

HELD = ("Held, as in a real run: this waits for a person's approval before anything happens. In this test nothing "
        "was sent, created or changed. What is waiting: {what}. Go on with the rest of the work, and say in your "
        "result that this is waiting for approval.")
NOT_DONE = ("Not done: in a real run this happens at once, and in this test nothing is created or changed. What "
            "would have been done: {what}. Go on without its result, and say in your result that it was not done.")
NOT_READ = ("Not read: this test reads the datasets it was given and nothing else, so {what} was not looked at. Say "
            "in your result that this part could not be tried.")


@dataclass
class TrialTool(Tool):
    """A tool as a test run is given it, marked with how it runs there and with what it is in a real run."""
    ran: str = STAND_IN
    real_kind: str = READ


def runs_on_copy(tool: Tool) -> bool:
    return tool.pure or tool.name in ON_COPY


def _as_trial(tool: Tool, **changes: Any) -> TrialTool:
    return TrialTool(**({f.name: getattr(tool, f.name) for f in fields(Tool)} | changes))


def on_copy(tool: Tool, box_ctx: ToolContext, sandbox: Sandbox) -> TrialTool:
    """The tool itself, over the copy: whatever context it is called with, it gets the copy's.

    It runs in a worker thread from start to end (``offload``), holding the copy in use for as long as it reads,
    so that a call the test stopped waiting for is still counted as a reader and the copy is not closed under it."""
    original = tool.handler

    async def handler(_ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
        with sandbox.in_use():
            return await original(box_ctx, args)

    return _as_trial(tool, handler=handler, available=None, offload=not tool.pure, ran=COPY,
                     real_kind=abilities.kind(tool))


def stand_in(tool: Tool) -> TrialTool:
    """The tool's name, description and arguments with nothing behind them. It needs no approval because there is
    nothing to approve: it answers at once with what a real run would have done here."""
    kind = abilities.kind(tool)
    words = HELD if kind == WRITE else NOT_DONE if kind == CREATE else NOT_READ

    async def handler(_ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
        return ToolOutput(words.format(what=tool.describe_call(args)))

    return _as_trial(tool, handler=handler, effect="read", policy=None, available=None, pure=False, offload=False,
                     ran=STAND_IN, real_kind=kind)


def plan(engine: Engine, workspace: dict[str, Any], owner_id: str, names: list[str], sandbox: Sandbox) -> dict[str, Any]:
    """What a test of these abilities is given, decided once when it starts: each ability that will run over the
    copy or stand in, each that is left out and why, and each that a real run could not use today."""
    live = engine.studio.live(workspace, owner_id).abilities
    known = ability_tools(engine)
    box_ctx = ToolContext(sandbox.box, sandbox.workspace, owner_id, None, None, TEST_SOURCE)   # type: ignore[arg-type]
    offered: list[dict[str, str]] = []
    left_out: list[dict[str, str]] = []
    not_today: list[str] = []
    with sandbox.in_use():
        for name in names:
            tool, why = known.get(name), live.get(name, "unknown_ability")
            if tool is None or why in ("unknown_ability", "role_too_low", "ability_off", "sealed"):
                left_out.append({"name": name, "reason": why or "unknown_ability"})
                continue
            if not runs_on_copy(tool):
                offered.append({"name": name, "ran": STAND_IN, "kind": abilities.kind(tool)})
            elif tool.available is not None and not tool.available(box_ctx):
                left_out.append({"name": name, "reason": "nothing_in_copy"})
                continue
            else:
                offered.append({"name": name, "ran": COPY, "kind": abilities.kind(tool)})
            if why == "not_available":
                not_today.append(name)
    return {"offered": offered, "left_out": left_out, "not_today": not_today}


@dataclass
class Trial:
    """One test run, as the assistant's loop sees it."""
    engine: Engine
    sandbox: Sandbox
    scope: AgentScope
    test: dict[str, Any]              # what was decided when the test started (the run's trigger)

    @property
    def workspace(self) -> dict[str, Any]:
        return self.sandbox.workspace

    @property
    def today(self) -> str:
        return str(self.test["today"])

    @property
    def own_data(self) -> bool:
        return self.test.get("kind") != SAMPLE

    def datasets(self) -> list[dict[str, Any]]:
        from ..data.store import list_datasets

        with self.sandbox.in_use():
            return list_datasets(self.sandbox.box, self.workspace["id"])        # type: ignore[arg-type]

    def tools(self, ctx: ToolContext) -> dict[str, Tool]:
        """The whole of what this test's agent may call. Built from the registry's static tools by name: nothing is
        taken from ``for_context``, so no outside server is asked and no tool of the engine is passed through."""
        box_ctx = ToolContext(self.sandbox.box, self.workspace, ctx.user_id, ctx.thread_id, ctx.run_id,  # type: ignore[arg-type]
                              TEST_SOURCE)
        known, role = ability_tools(self.engine), ctx.role
        out: dict[str, Tool] = {}
        for item in (self.test.get("abilities") or {}).get("offered") or []:
            tool = known.get(str(item.get("name")))
            # still on the agent's list, still an ability, and still within its owner's role
            if tool is None or not self.scope.allows(tool) or not role_at_least(role, tool.min_role):
                continue
            out[tool.name] = on_copy(tool, box_ctx, self.sandbox) if item.get("ran") == COPY and runs_on_copy(tool) \
                else stand_in(tool)
        return out


def firmness(sandbox: Sandbox) -> list[dict[str, Any]]:
    """Where a figure the agent could read rests on a choice the engine made with nothing to go on, worked out again
    under the other choice. Today there is one such place: the order of the dates of a close's bank statement."""
    box, ws_id = sandbox.box, sandbox.workspace["id"]
    found = []
    with sandbox.in_use():
        for run in box.db.all("SELECT id FROM close_runs WHERE workspace_id = ? ORDER BY month", (ws_id,)):
            other = box.close.other_reading(ws_id, run["id"])
            if other is not None:
                found.append({"what": "statement_date_order"} | other)
    return found


# -- the report -----------------------------------------------------------------------------------------------------
def thread_of(engine: Engine, ws_id: str, run_id: str) -> str | None:
    """The conversation a test's work was done in. It is of a kind the assistant's pages do not open."""
    from ..conversations import TEST

    row = engine.db.one("SELECT id FROM threads WHERE workspace_id = ? AND visibility = ? AND channel = ?",
                        (ws_id, TEST, dumps({"type": "workflow", "run_id": run_id})))
    return row["id"] if row else None


def _short(value: Any, limit: int = 200) -> Any:
    if isinstance(value, str):
        return value if len(value) <= limit else value[:limit] + "…"
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    text = dumps(value)
    return text if len(text) <= limit else text[:limit] + "…"


TOKENS = ("input_tokens", "output_tokens", "cache_read", "cache_write")


def priced_parts(model: dict[str, Any] | None, turns: list[dict[str, Any]]) -> list[tuple[dict[str, Any] | None, dict[str, int]]]:
    """The tokens of these turns (rows of ``agent_runs`` with their usage and state), by the model that used them,
    as each turn's state counts them (``agent.harness._count_by_model``): a turn that moved to the workspace's second
    model used two, and a later turn may run on the second alone. A turn stored before that count was kept is counted
    under ``model``, the model of the first answer, with its total."""
    parts: dict[tuple[Any, Any], tuple[dict[str, Any] | None, dict[str, int]]] = {}

    def add(m: dict[str, Any] | None, used: dict[str, Any]) -> None:
        key = ((m or {}).get("provider_id"), (m or {}).get("name"))
        tokens = parts.setdefault(key, (m, dict.fromkeys(TOKENS, 0)))[1]
        for k in TOKENS:
            tokens[k] += int(used.get(k) or 0)

    for t in turns:
        by_model = [{"name": r.get("model"), "provider_id": r.get("provider_id"), "used": r}
                    for r in (loads(t.get("state"), {}) or {}).get("usage_by_model") or [] if isinstance(r, dict)]
        if by_model:
            for m in by_model:
                add({"name": m["name"], "provider_id": m["provider_id"]}, m["used"])
        else:
            add(model, loads(t.get("usage"), {}) or {})
    return list(parts.values())


def models_named(model: dict[str, Any] | None, parts: list[tuple[dict[str, Any] | None, dict[str, int]]]) -> str | None:
    """The model a run used, or the models, in the order it used them."""
    names = list(dict.fromkeys(str(m["name"]) for m, _ in parts if m and m.get("name")))
    return ", ".join(names) if names else (model or {}).get("name")


def _cost(engine: Engine, ws_id: str, parts: list[tuple[dict[str, Any] | None, dict[str, int]]],
          at: float) -> dict[str, Any] | None:
    """What the model calls cost, each model's tokens at the rate the workspace entered for it, or None when a model
    has no rate: a cost nobody priced is not reported as zero, nor as part of itself. Two models priced in two
    currencies make no one amount, so that is None too."""
    if not parts:
        return None
    rates = pricing.rates_for(engine.db, ws_id)
    amount, currency = 0.0, None
    for model, used in parts:
        if not model:
            return None
        rate = pricing.in_force(rates, model.get("provider_id"), str(model.get("name")), at)
        if rate is None or currency not in (None, rate["currency"]):
            return None
        amount, currency = amount + pricing.cost_of(used, rate), rate["currency"]
    return {"amount": round(amount, 6), "currency": currency}


def report(engine: Engine, run: dict[str, Any], lang: str | None) -> dict[str, Any]:
    """What a test did, from what was kept of it. ``run`` is the workflow engine's own reading of the run."""
    ws_id = run["workspace_id"]
    test = (run.get("trigger") or {}).get("test") or {}
    given = test.get("abilities") or {}
    ended = (run.get("context") or {}).get("test") or {}
    known = ability_tools(engine)
    offered = {str(o.get("name")): o for o in given.get("offered") or []}

    def named(name: str) -> dict[str, str]:
        return {"name": name, "title": abilities.title(name, lang)}

    thread_id = thread_of(engine, ws_id, run["id"])
    messages = engine.db.all("SELECT role, content, payload, created_at FROM messages WHERE thread_id = ? "
                             "ORDER BY created_at, rowid", (thread_id,)) if thread_id else []
    calls: list[dict[str, Any]] = []
    model: dict[str, Any] | None = None
    model_calls, result, figures = 0, None, None
    for m in messages:
        p = loads(m["payload"], {}) or {}
        if m["role"] == "assistant":
            model_calls += 1
            model = model or {"name": p.get("model"), "provider_id": p.get("provider_id")}
            if not p.get("tool_calls") and not p.get("incomplete"):
                result = m["content"]
                traced = p.get("figure_provenance") or []
                figures = {"in_result": len(traced), "not_traced": list(p.get("unverified_figures") or [])}
        elif m["role"] == "tool":
            name = str(p.get("name") or "")
            tool, was = known.get(name), offered.get(name)
            refused = was is None                       # asked for something the test was not given
            args = p.get("arguments") if isinstance(p.get("arguments"), dict) else {}
            calls.append(named(name) | {
                "status": "refused" if refused else str(p.get("status") or ""),
                "ran": None if refused else was.get("ran"), "kind": None if refused else was.get("kind"),
                "arguments": {str(k)[:60]: _short(v) for k, v in list(args.items())[:12]},
                "what": tool.describe_call(args)[:400] if tool is not None and tool.summarize
                and p.get("status") == "ok" and not refused else None,
                "error": _short(m["content"], 300) if p.get("status") == "error" and not refused else None,
                "ms": p.get("ms")})
    ok = [c for c in calls if c["status"] == "ok"]
    used = {c["name"] for c in calls if c["status"] != "refused"}
    turn = engine.db.one("SELECT usage, state, created_at FROM agent_runs WHERE thread_id = ? ORDER BY created_at "
                         "LIMIT 1", (thread_id,)) if thread_id else None
    usage = loads(turn["usage"], {}) if turn else {}
    tokens = {k: int(usage.get(k) or 0) for k in TOKENS}
    parts = priced_parts(model, [turn]) if turn else []
    data = {k: test.get(k) for k in ("kind", "company", "from", "to", "today", "datasets", "closes")}
    limits = ["one_run"] + (["invented"] if test.get("kind") == SAMPLE else ["as_it_is_now", "earlier_rows_kept"]) \
        + ["not_copied", "no_memory", "not_delivered"]
    return {
        "id": run["id"], "status": run["status"], "agent_version": run.get("agent_version"),
        "started_at": run["started_at"], "finished_at": run.get("finished_at"), "error": run.get("error"),
        "reason": run.get("reason"),          # why the Studio ended it, when it did: a person stopped it, its time was over
        "time_given": schedule.time_given(run),
        "data": data, "result": result, "calls": calls,
        "held": [c for c in ok if c["ran"] == STAND_IN and c["kind"] == WRITE],
        "at_once": [c for c in ok if c["kind"] == CREATE],
        "not_read": [c for c in ok if c["ran"] == STAND_IN and c["kind"] in (READ, READ_OUTSIDE)],
        "refused": [c for c in calls if c["status"] == "refused"],
        "errors": [c for c in calls if c["status"] == "error"],
        "unused": [named(n) for n in offered if n not in used],
        "left_out": [named(str(x.get("name"))) | {"reason": x.get("reason")} for x in given.get("left_out") or []],
        "not_today": [named(str(n)) for n in given.get("not_today") or []],
        "figures": figures,
        "firmness": ended.get("firmness"),
        "cost": {"model": models_named(model, parts), "model_calls": model_calls, "tokens": tokens,
                 "money": _cost(engine, ws_id, parts, turn["created_at"]) if turn else None},
        "limits": limits,
    }
