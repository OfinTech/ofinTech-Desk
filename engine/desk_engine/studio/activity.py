"""Agent Studio: what an agent did, as a person can read it.

Everything here is put together from what the engine kept: the run's own row and log, the calls recorded in the
conversation the agent worked in, the memories the engine told it (kept with each result, as they read then), the
approvals asked for in the run and what people did with them, and the audit log's entries about the agent itself.
Each event is a code with its facts (which ability, how it went, who decided), and the interface says it in the
reader's language.

Nothing is taken from a model's own account of its work. The words a model wrote between its calls are not read
here at all; its result is the one thing of its writing a person is shown, and it is served by the run itself. No
instruction of the assistant's, no key and no address of a connection is part of any of this: a call is described
by the sentence the ability itself makes of its arguments, and by those arguments, cut short.

Who reads what is the rule of the run (``Studio.run``): every member sees that an agent ran, when and how it went;
what it called, what was decided, what went wrong and what it cost are for those who oversee the agent.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..db import dumps, loads, now
from . import abilities, schedule
from .abilities import ability_tools
from .compile import DELIVER, REVIEW, WORK
from .figures import WORDS as HELD, from_memory
from .scope import REAL
from .teams import not_an_own_step
from .trial import _cost, models_named, priced_parts

if TYPE_CHECKING:
    from ..app import Engine

PAGE, PAGE_MAX = 50, 100
CALLS_MAX = 500                    # of one run; a run is stopped by the assistant's own limits long before
ARGUMENT_CHARS = 200
TOLD_MAX = 40                      # memories named in one run's account; a result is told fourteen at most
MEMORY_CHARS = 500                 # as long as a memory may be

# What the audit log says was done to an agent, as the feed tells it.
LIFECYCLE = {"agent.create": "created", "agent.update": "changed", "agent.restore": "restored",
             "agent.activate": "switched_on", "agent.pause": "paused", "agent.resume": "resumed",
             "agent.archive": "archived", "agent.unarchive": "unarchived", "agent.delete": "deleted",
             "agent.version.review": "reviewed", "agent.run.stop": "run_stopped"}
# What the audit log says was done to every agent of the workspace at once (governance.py): a stop an admin made or
# lifted, a stop of the operator's that ended something here, and the decision to ask for a second person.
FOR_ALL = {"agent.stop.workspace": "stopped", "agent.stop.lifted": "lifted", "agent.stop.server": "stopped_by_operator",
           "agent.governance.second_person": "second_person"}
WORKSPACE = ("stopped", "lifted", "stopped_by_operator", "second_person_on", "second_person_off")   # as the feed tells them

# A time that was passed over and a try that waits for its time have a row and never ran: their account does not
# say that they started.
NEVER_RAN = (schedule.SKIPPED, schedule.SCHEDULED)
EVENTS = ("started", "called", "asked", "approved", "rejected", "changes", "closed", "result", "held", "delivered", "retry",
          "ended")
# What an approval was asked for, as an event tells it: a result read before it is delivered, a reading in the
# middle of a team's plan (after which the plan goes on and nothing is delivered), or an action the agent proposed.
ASKED = ("review", "reading", "go_ahead", "sending", "action")
# what a decision in the middle of a team's plan is, by the kind of the step that asked for it
_IN_A_PLAN = {"review": "reading", "approval": "go_ahead", "message": "sending"}


def asked_for(kind: str, arguments: Any) -> str:
    """Which of them an approval is, from what is written beside it and what it was asked with: a result before
    it is delivered, a call that writes or sends, or, in the middle of a team's plan, a reading, an agreement to
    go on, or a communication before it is sent."""
    asked_with = arguments if isinstance(arguments, dict) else loads(arguments, {}) or {}
    if kind == "review" and asked_with.get("checkpoint"):
        return _IN_A_PLAN.get(str(asked_with.get("as") or "review"), "reading")
    return kind


def _short(value: Any, limit: int = ARGUMENT_CHARS) -> Any:
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    text = value if isinstance(value, str) else dumps(value)
    return text if len(text) <= limit else text[:limit] + "…"


def _names(engine: Engine, ids: set[str | None]) -> dict[str, str]:
    wanted = sorted(i for i in ids if i)
    if not wanted:
        return {}
    marks = ", ".join("?" for _ in wanted)
    return {u["id"]: u["name"] for u in engine.db.all(f"SELECT id, name FROM users WHERE id IN ({marks})", tuple(wanted))}  # noqa: S608


def _how(run: dict[str, Any]) -> str:
    """How a run came to start: on its timetable, as another try of a time of its timetable, by a person, or as a
    step of a team's plan."""
    trigger = run["trigger"] if isinstance(run.get("trigger"), dict) else loads(run.get("trigger"), {}) or {}
    if trigger.get("type") == "team":
        return "team"
    if int(run.get("attempt") or 1) > 1:
        return "try"
    return "timetable" if run.get("slot") or trigger.get("type") == "schedule" else "hand"


def approvals_of(engine: Engine, run: dict[str, Any]) -> list[dict[str, Any]]:
    """The approvals asked for in this run, oldest first, each with what was written on it."""
    rows = engine.db.all(
        "SELECT a.id, a.tool, a.status, a.created_at, a.decided_at, a.decided_by, a.expires_at, a.result, a.arguments, "
        "b.kind, b.void, b.round FROM approvals a JOIN agent_approvals b ON b.approval_id = a.id WHERE b.run_id = ? AND "
        "a.workspace_id = ? ORDER BY a.created_at, a.rowid", (run["id"], run["workspace_id"]))
    notes = engine.db.all(
        "SELECT n.approval_id, n.kind, n.text, n.created_at, n.user_id FROM approval_notes n JOIN agent_approvals b ON "
        "b.approval_id = n.approval_id WHERE b.run_id = ? AND n.workspace_id = ? ORDER BY n.created_at, n.rowid",
        (run["id"], run["workspace_id"]))
    for r in rows:
        r["result"] = loads(r["result"], None)
        r["notes"] = [n for n in notes if n["approval_id"] == r["id"]]
        r["what"] = asked_for(r["kind"], r.pop("arguments"))       # what it was asked with is not part of the account
    return rows


def of_run(engine: Engine, run: dict[str, Any], lang: str | None, *, until: float | None = None) -> dict[str, Any]:
    """Everything kept of one run, for those who oversee its agent: the events in the order they happened, the
    calls, the decisions, what went wrong, how long it took and what the model's calls came to. ``until`` cuts it
    at a moment (what an approval's card shows is what had happened when the approval was asked for)."""
    ws_id = run["workspace_id"]
    context = run["context"] if isinstance(run.get("context"), dict) else loads(run.get("context"), {}) or {}
    log = run["log"] if isinstance(run.get("log"), list) else loads(run.get("log"), []) or []
    known = ability_tools(engine)
    threads = schedule.conversations(engine, ws_id, run["id"])
    marks = ", ".join("?" for _ in threads)
    messages = engine.db.all(f"SELECT role, content, payload, created_at FROM messages WHERE thread_id IN ({marks}) "  # noqa: S608
                             "ORDER BY created_at, rowid", tuple(threads)) if threads else []
    cut = until if until is not None else float("inf")
    events: list[dict[str, Any]] = []
    calls: list[dict[str, Any]] = []
    model: dict[str, Any] | None = None
    model_calls, figures = 0, None
    remembered: dict[str, str] = {}             # what the run was told from memory, as each read at that moment
    for m in messages:
        if m["created_at"] > cut:
            break
        p = loads(m["payload"], {}) or {}
        if m["role"] == "assistant":
            model_calls += 1
            model = model or {"name": p.get("model"), "provider_id": p.get("provider_id")}
            if not p.get("tool_calls") and not p.get("incomplete"):
                figures = {"in_result": len(p.get("figure_provenance") or []),
                           "not_traced": [_short(f, 60) for f in list(p.get("unverified_figures") or [])[:50]]} \
                    | from_memory(p.get("figure_provenance"))
            for told in p.get("memories") or []:
                if isinstance(told, dict) and told.get("id") and len(remembered) < TOLD_MAX:
                    remembered.setdefault(str(told["id"]), str(told.get("content") or "")[:MEMORY_CHARS])
        elif m["role"] == "tool" and len(calls) < CALLS_MAX:
            name = str(p.get("name") or "")
            tool = known.get(name)
            args = p.get("arguments") if isinstance(p.get("arguments"), dict) else {}
            status = str(p.get("status") or "")
            if status == "error" and str(m["content"]).startswith("Unknown tool "):
                status = "refused"                    # it asked for something it was not given; nothing ran
            call = {"at": m["created_at"], "name": name, "title": abilities.title(name, lang),
                    "kind": abilities.kind(tool) if tool is not None else None, "status": status,
                    "what": tool.describe_call(args)[:400] if tool is not None and tool.summarize and status != "refused"
                    else None,
                    "arguments": {str(k)[:60]: _short(v) for k, v in list(args.items())[:12]},
                    "error": _short(m["content"], 300) if status == "error" else None, "ms": p.get("ms"),
                    "approval_id": p.get("approval_id")}
            calls.append(call)
            events.append({"at": call["at"], "kind": "called", "name": name, "title": call["title"], "status": status,
                           "ms": call["ms"]})
    asked = [a for a in approvals_of(engine, run) if a["created_at"] <= cut]
    names = _names(engine, {run.get("started_by")} | {a["decided_by"] for a in asked}
                   | {n["user_id"] for a in asked for n in a["notes"]})
    trigger = run["trigger"] if isinstance(run.get("trigger"), dict) else loads(run.get("trigger"), {}) or {}
    if run["status"] not in NEVER_RAN:
        events.append({"at": run["started_at"], "kind": "started", "how": _how(run), "attempt": int(run.get("attempt") or 1),
                       "late": trigger.get("late"), "by": names.get(run.get("started_by") or "")})
    decisions = []
    for a in asked:
        what = {"approval_id": a["id"], "what": a["what"],
                "title": None if a["kind"] == "review" else abilities.title(a["tool"], lang)}
        events.append({"at": a["created_at"], "kind": "asked"} | what)
        # what was written with the decision is one of the notes (``result`` is written over at execution)
        said = next((n["text"] for n in a["notes"] if n["kind"] in ("approved", "rejected", "changes")), None)
        changes = any(n["kind"] == "changes" for n in a["notes"])
        outcome = None
        if a["status"] in ("approved", "executing", "executed"):
            outcome = "approved"
        elif a["status"] == "rejected":
            outcome = "changes" if changes else "rejected"
        elif a["status"] == "expired":
            outcome = "closed"
        if outcome and outcome != "closed" and (a["decided_at"] or 0) <= cut:
            events.append({"at": a["decided_at"], "kind": outcome, "by": names.get(a["decided_by"] or "")} | what)
        elif outcome == "closed" and until is None:
            # an approval that was closed has no moment of its own: it is told at the end of its run, or now
            events.append({"at": run.get("finished_at") or now(), "kind": "closed",
                           "reason": a["void"] or (schedule.UNDECIDED if a["expires_at"] and a["expires_at"] < now() else None)}
                          | what)
        decisions.append(what | {"status": a["status"], "outcome": outcome, "asked_at": a["created_at"],
                                 "decided_at": a["decided_at"], "by": names.get(a["decided_by"] or ""), "note": said,
                                 "void": a["void"], "round": a["round"],
                                 "comments": [{"at": n["created_at"], "by": names.get(n["user_id"] or ""), "text": n["text"]}
                                              for n in a["notes"] if n["kind"] == "comment"]})
    for e in log:
        if e.get("at", 0) > cut:
            break
        if e.get("step") == WORK and e.get("status") == "ok":
            events.append({"at": e["at"], "kind": "result"})
        elif e.get("step") == REVIEW and context.get("held") and e.get("message") == HELD.get(context["held"]):
            # the reading the run was given because of its figures, although its agent delivers without one
            events.append({"at": e["at"], "kind": "held", "reason": context["held"]})
        elif e.get("step") == DELIVER and e.get("status") == "ok":
            sent = ((context.get("steps") or {}).get(DELIVER) or {}).get("data")
            sent = [str(s) for s in sent] if isinstance(sent, list) else []
            events.append({"at": e["at"], "kind": "delivered", "count": len({s.split(":", 1)[-1] for s in sent}),
                           "ways": sorted({s.split(":", 1)[0] for s in sent if ":" in s})})
    again = engine.db.one("SELECT id, start_after, status FROM workflow_runs WHERE retry_of = ? AND workspace_id = ? "
                          "ORDER BY started_at LIMIT 1", (run["id"], ws_id)) if until is None else None
    if run.get("finished_at") and until is None:
        events.append({"at": run["finished_at"], "kind": "ended", "status": run["status"], "reason": run.get("reason")})
        if again is not None:
            events.append({"at": run["finished_at"], "kind": "retry", "run_id": again["id"], "start_after": again["start_after"]})
    order = {kind: i for i, kind in enumerate(EVENTS)}
    events.sort(key=lambda e: (e["at"] or 0, order.get(e["kind"], 0)))
    turns = engine.db.all(f"SELECT usage, state, created_at FROM agent_runs WHERE thread_id IN ({marks}) ORDER BY created_at",  # noqa: S608
                          tuple(threads)) if threads else []
    tokens = {k: sum(int((loads(t["usage"], {}) or {}).get(k) or 0) for t in turns)
              for k in ("input_tokens", "output_tokens", "cache_read", "cache_write")}
    parts = priced_parts(model, turns)
    ended = run.get("finished_at")
    use = engine.studio.memory_use(ws_id, run.get("agent_id"), run.get("agent_version"))
    return {
        "hidden": False, "events": events, "calls": calls, "decisions": decisions, "figures": figures,
        "inputs": {"version": run.get("agent_version"), "today": context.get("today"),
                   "abilities": [{"name": n, "title": abilities.title(n, lang)}
                                 for n in engine.studio.abilities_of(ws_id, run.get("agent_id"), run.get("agent_version"))],
                   # what its version says it may be told from memory (nothing where the version says so, cannot
                   # be read or is a team's), and what the results it wrote were told, as kept with each of them
                   "memory": {"use": bool(use and use.use), "max_age_days": use.max_age_days if use else None,
                              "told": [{"id": k, "content": v} for k, v in remembered.items()]}},
        "exceptions": [c for c in calls if c["status"] in ("error", "refused")],
        "error": run.get("error"), "reason": run.get("reason"),
        "duration": round(ended - run["started_at"], 3) if ended and run.get("started_at") else None,
        "usage": {"model": models_named(model, parts), "model_calls": model_calls, "tokens": tokens,
                  "money": _cost(engine, ws_id, parts, turns[0]["created_at"]) if turns else None},
    }


def outline(run: dict[str, Any]) -> dict[str, Any]:
    """The same run for a member who does not oversee its agent: that it started and how, and how it ended."""
    events: list[dict[str, Any]] = [] if run["status"] in NEVER_RAN else [
        {"at": run["started_at"], "kind": "started", "how": _how(run), "attempt": int(run.get("attempt") or 1),
         "late": None, "by": None}]
    if run.get("finished_at"):
        events.append({"at": run["finished_at"], "kind": "ended", "status": run["status"], "reason": run.get("reason")})
    return {"hidden": True, "events": events}


def feed(engine: Engine, ws_id: str, lang: str | None, *, before: float | None = None, limit: int = PAGE) -> dict[str, Any]:
    """What the workspace's agents did and what was done to them, newest first: each run, each approval an agent
    asked for, each change to an agent, and what was decided for all of them at once (a stop, a second person).
    Every member reads it; it holds no words of a run or of an approval, and none of the note left with a stop."""
    limit = max(1, min(limit, PAGE_MAX))
    top = before if before is not None else now() + 1
    items: list[dict[str, Any]] = []
    agents = {a["id"]: a["name"] for a in engine.db.all("SELECT id, name FROM agents WHERE workspace_id = ?", (ws_id,))}

    def agent(agent_id: str | None) -> dict[str, Any]:
        return {"id": agent_id, "name": agents.get(agent_id or ""), "deleted": agent_id not in agents}

    # a step a team's plan has the Desk do by itself is told by the team's own run, not as a run of its own
    runs = engine.db.all("SELECT id, agent_id, status, reason, trigger, slot, attempt, started_at, finished_at, deadline_at, "
                         "started_by FROM workflow_runs WHERE workspace_id = ? AND agent_id IS NOT NULL AND mode = ? AND "
                         f"started_at < ? AND {not_an_own_step()} ORDER BY started_at DESC LIMIT ?",      # noqa: S608
                         (ws_id, REAL, top, limit + 1))
    asked = engine.db.all("SELECT a.id, a.tool, a.status, a.created_at, a.decided_by, a.result, a.arguments, b.kind, b.void, "
                          "b.agent_id, b.run_id FROM approvals a JOIN agent_approvals b ON b.approval_id = a.id WHERE "
                          "a.workspace_id = ? AND a.created_at < ? ORDER BY a.created_at DESC LIMIT ?", (ws_id, top, limit + 1))
    told = (*LIFECYCLE, *FOR_ALL)
    marks = ", ".join("?" for _ in told)
    done = engine.db.all(f"SELECT action, target, user_id, detail, created_at FROM audit_log WHERE workspace_id = ? AND action IN "  # noqa: S608
                         f"({marks}) AND created_at < ? ORDER BY id DESC LIMIT ?", (ws_id, *told, top, limit + 1))
    names = _names(engine, {r["started_by"] for r in runs} | {a["decided_by"] for a in asked} | {d["user_id"] for d in done})
    for r in runs:
        trigger = loads(r["trigger"], {}) or {}
        items.append({"at": r["started_at"], "kind": "run", "agent": agent(r["agent_id"]), "run_id": r["id"],
                      "status": r["status"], "reason": r["reason"], "how": _how(r), "attempt": int(r["attempt"] or 1),
                      "late": trigger.get("late"), "finished_at": r["finished_at"], "time_given": schedule.time_given(r),
                      "by": names.get(r["started_by"] or "")})
    for a in asked:
        result = loads(a["result"], None)
        changes = isinstance(result, dict) and bool(result.get("changes"))
        items.append({"at": a["created_at"], "kind": "approval", "agent": agent(a["agent_id"]), "run_id": a["run_id"],
                      "approval_id": a["id"], "what": asked_for(a["kind"], a["arguments"]),
                      "title": None if a["kind"] == "review" else abilities.title(a["tool"], lang),
                      "status": "changes" if a["status"] == "rejected" and changes else a["status"], "void": a["void"],
                      "by": names.get(a["decided_by"] or "")})
    for d in done:
        if d["action"] in FOR_ALL:
            did = FOR_ALL[d["action"]]
            if did == "second_person":
                did += "_on" if (loads(d["detail"], {}) or {}).get("on") else "_off"
            items.append({"at": d["created_at"], "kind": "workspace", "agent": None, "did": did,
                          "by": names.get(d["user_id"] or "")})
            continue
        items.append({"at": d["created_at"], "kind": "agent", "agent": agent(d["target"]), "did": LIFECYCLE[d["action"]],
                      "by": names.get(d["user_id"] or "")})
    items.sort(key=lambda i: i["at"], reverse=True)
    return {"items": items[:limit], "next_before": items[limit - 1]["at"] if len(items) > limit else None}
