"""Agent Studio: how an agent has done, measured.

Every number here is counted from rows the Desk kept: an agent's runs, the approvals asked for in them and what
people decided, the calls recorded in the conversations it worked in, the checks of its results' figures, and the
tokens the model's calls reported. Nothing is taken from what a model wrote about its own work, and no model is
asked anything to produce this.

What is measured over a period of 7, 30 or 90 days:

* **Runs.** How many started and how each ended, the ones the Desk ended because nobody decided in time among
  them. A time of the timetable that did not run is counted apart: it is not a run that failed.
* **What people decided.** Of the results a person read before delivery: approved as they were written, approved
  after changes were asked, rejected, closed without a decision. Of the actions the agent proposed: approved,
  rejected, sent back, closed. And how often a person asked for changes, which is what a correction by a person
  is here.
* **How long.** A run from its start to its end, the time it waited for a person included; and a decision from
  the moment it was asked to the moment a person made it.
* **Calls.** The calls of abilities, and the ones that failed or were refused.
* **Figures.** The results in which the Desk's check found every figure, the ones with a figure found in nothing,
  and the ones with a figure that rests on memory.
* **What it used.** The model's calls and tokens, as the provider reported them.
* **What it cost.** Worked out: those tokens at the rate the workspace entered for the model at the time. It is
  an estimate and not a bill, and it is stated only for the runs whose model had a rate.

**Acceptance is not accuracy.** That a person approved a result says that a person approved it. The Desk has
nothing independent to hold the result of a real run against, so it states no accuracy: ``accuracy`` is there,
empty, with the reason, and no other field is one.

**What is counted and what is worked out are told apart.** ``estimated`` names the groups that are worked out.
Today that is the cost alone.

**Suggestions change nothing.** They are observations made from the counts by fixed rules, each a code with its
facts, for a person to read. None carries a configuration or anything that could be applied, and nothing in this
module writes.
"""

from __future__ import annotations

import re
from statistics import median
from typing import TYPE_CHECKING, Any

from .. import pricing
from ..db import dumps, loads, now
from . import review, teams
from .schedule import SCHEDULED, SKIPPED, UNDECIDED, UNDER_WAY
from .scope import REAL
from .trial import priced_parts

if TYPE_CHECKING:
    from ..app import Engine

DAY = 86_400
PERIODS = (7, 30, 90)
USUAL = 30
RUNS_MAX = 2_000                # the newest runs of a period that are read; ``cut`` says when there were more
CHUNK = 400                     # ids in one query
ERRORS_SHOWN = 5
ERROR_CHARS = 120
NAMES_SHOWN = 5
NO_GROUND_TRUTH = "no_ground_truth"
ESTIMATED = ("cost",)           # the groups that are worked out and not counted

# What a suggestion is about, and its codes. The interface has a sentence for each (ui/src/lib/studio.ts).
SENT_BACK, SAME_ERROR, REFUSED_CALLS, FIGURES_NOT_FOUND, PASSED_OVER, NOBODY_DECIDED, SLOW_DECISIONS = (
    "sent_back", "same_error", "refused_calls", "figures_not_found", "passed_over", "nobody_decided", "slow_decisions")
ABOUT = ("instructions", "schedule", "review", "runs")           # where a person would look
SUGGESTIONS = {SENT_BACK: "instructions", SAME_ERROR: "runs", REFUSED_CALLS: "instructions", FIGURES_NOT_FOUND: "instructions",
               PASSED_OVER: "schedule", NOBODY_DECIDED: "review", SLOW_DECISIONS: "review"}
AT_LEAST = 2                    # how often something has to have happened before it is said to repeat
SENT_BACK_SHARE = 1 / 3         # of the results a person decided, the share sent back above which it is said
SLOW_SECONDS = DAY              # a median wait for a decision above which it is said

_NAME = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_APPROVED = ("approved", "executing", "executed")


def _chunks(ids: list[str]) -> list[list[str]]:
    return [ids[i:i + CHUNK] for i in range(0, len(ids), CHUNK)]


def _span(values: list[float]) -> dict[str, Any]:
    """How long something took over the times it happened: how many times, the median and the longest, in
    seconds. Nothing but the count when it never happened."""
    return {"count": len(values), "median": round(median(values), 1) if values else None,
            "longest": round(max(values), 1) if values else None}


def _runs(engine: Engine, ws_id: str, agent_id: str, since: float, until: float) -> list[dict[str, Any]]:
    return engine.db.all(
        "SELECT id, status, agent_version, trigger, error, reason, started_at, finished_at, attempt FROM workflow_runs "
        "WHERE workspace_id = ? AND agent_id = ? AND mode = ? AND started_at >= ? AND started_at < ? AND "
        f"{teams.not_an_own_step()} ORDER BY started_at DESC LIMIT ?",        # noqa: S608 -- a fixed fragment
        (ws_id, agent_id, REAL, since, until, RUNS_MAX + 1))


def _asked(engine: Engine, ws_id: str, agent_id: str, since: float, until: float) -> list[dict[str, Any]]:
    """The approvals the agent's runs asked for in the period, oldest first, each with how it stands."""
    rows = engine.db.all(
        "SELECT a.id, b.run_id, b.kind, b.version, a.status, a.created_at, a.decided_at, a.arguments, EXISTS(SELECT 1 "
        "FROM approval_notes n WHERE n.approval_id = a.id AND n.kind = 'changes') AS changes FROM agent_approvals b JOIN "
        "approvals a ON a.id = b.approval_id WHERE b.workspace_id = ? AND b.agent_id = ? AND a.created_at >= ? AND "
        "a.created_at < ? ORDER BY a.created_at, a.rowid", (ws_id, agent_id, since, until))
    for r in rows:
        # in a team's plan a person may read at more than one step: each such step is a reading of its own
        r["at_step"] = review.checkpoint(loads(r.pop("arguments"), {}) or {}) or ""
        if r["status"] in _APPROVED:
            r["outcome"] = "approved"
        elif r["status"] == "rejected":
            r["outcome"] = "changes" if r["changes"] else "rejected"
        elif r["status"] == "expired":
            r["outcome"] = "closed"
        else:
            r["outcome"] = "waiting"
    return rows


def _readings(asked: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each thing a person was asked to read before it went on (the result of a run, or what a team's plan had
    produced at one of its steps), with how that ended: approved as it was written, approved after changes were
    asked, rejected, sent back and not read again, closed, or still waiting. Asking again after changes is the
    same reading, not another."""
    by_reading: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for a in asked:
        if a["kind"] == "review":
            by_reading.setdefault((a["run_id"], a["at_step"]), []).append(a)
    out = []
    for (run_id, _), items in by_reading.items():
        last, changed = items[-1], any(i["outcome"] == "changes" for i in items)
        if last["outcome"] == "approved":
            how = "approved_after_changes" if changed else "approved_as_written"
        else:
            how = {"changes": "sent_back", "rejected": "rejected", "closed": "closed"}.get(last["outcome"], "waiting")
        out.append({"run_id": run_id, "how": how})
    return out


def _conversations(engine: Engine, ws_id: str, run_ids: list[str]) -> dict[str, str]:
    """The conversations the assistant worked in for these runs: each with the run it is of."""
    of: dict[str, str] = {}
    for part in _chunks(run_ids):
        channels = {dumps({"type": "workflow", "run_id": r}): r for r in part}
        marks = ", ".join("?" for _ in channels)
        for t in engine.db.all(f"SELECT id, channel FROM threads WHERE workspace_id = ? AND channel IN ({marks})",  # noqa: S608
                               (ws_id, *channels)):
            of[t["id"]] = channels[t["channel"]]
    return of


def _steps_of(engine: Engine, ws_id: str, run_ids: list[str]) -> dict[str, str]:
    """For a team: the runs of its steps, each with the team's run it is part of."""
    of: dict[str, str] = {}
    for part in _chunks(run_ids):
        marks = ", ".join("?" for _ in part)
        for r in engine.db.all(f"SELECT id, team_run_id FROM workflow_runs WHERE workspace_id = ? AND team_run_id IN ({marks})",  # noqa: S608
                               (ws_id, *part)):
            of[r["id"]] = r["team_run_id"]
    return of


def _work(engine: Engine, ws_id: str, run_of: dict[str, str]) -> dict[str, dict[str, Any]]:
    """What was kept of the work of each run, from the conversations it was done in (``run_of``: a conversation
    and the run it is counted under): the calls and how they went, what the check of the last result's figures
    found, the model's calls and tokens, and the model with the moment of its first turn."""
    per: dict[str, dict[str, Any]] = {}

    def of(thread_id: str) -> dict[str, Any]:
        return per.setdefault(run_of[thread_id], {
            "calls": 0, "failed": 0, "refused": 0, "refused_names": [], "figures": None, "model_calls": 0, "model": None,
            "at": None, "turns": [], "tokens": dict.fromkeys(("input_tokens", "output_tokens", "cache_read", "cache_write"), 0)})

    for part in _chunks(list(run_of)):
        marks = ", ".join("?" for _ in part)
        for m in engine.db.all("SELECT thread_id, role, content, payload FROM messages WHERE role IN ('assistant', 'tool') "  # noqa: S608
                               f"AND thread_id IN ({marks}) ORDER BY created_at, rowid", tuple(part)):
            p, kept = loads(m["payload"], {}) or {}, of(m["thread_id"])
            if m["role"] == "tool":
                kept["calls"] += 1
                if str(p.get("status") or "") == "error":
                    if str(m["content"]).startswith("Unknown tool "):
                        kept["refused"] += 1
                        kept["refused_names"].append(str(p.get("name") or ""))
                    else:
                        kept["failed"] += 1
                continue
            kept["model_calls"] += 1
            kept["model"] = kept["model"] or {"name": p.get("model"), "provider_id": p.get("provider_id")}
            if not p.get("tool_calls") and not p.get("incomplete"):
                traced = p.get("figure_provenance")
                # the last result of the run is the one that counts; one with no check kept beside it has none
                kept["figures"] = None if not isinstance(traced, list) else {
                    "in_result": len(traced), "not_found": len(p.get("unverified_figures") or []),
                    "from_memory": sum(1 for f in traced if isinstance(f, dict) and f.get("source") == "memory")}
                kept["result"] = True
        for t in engine.db.all(f"SELECT thread_id, usage, state, created_at FROM agent_runs WHERE thread_id IN ({marks}) "  # noqa: S608
                               "ORDER BY created_at", tuple(part)):
            kept, used = of(t["thread_id"]), loads(t["usage"], {}) or {}
            kept["turns"].append({"usage": t["usage"], "state": t["state"]})
            kept["at"] = kept["at"] if kept["at"] is not None else t["created_at"]
            for k in kept["tokens"]:
                kept["tokens"][k] += int(used.get(k) or 0)
    return per


def _counts(runs: list[dict[str, Any]]) -> dict[str, Any]:
    started = [r for r in runs if r["status"] not in (SKIPPED, SCHEDULED)]
    how = {"schedule": 0, "manual": 0, "team": 0}
    for r in started:
        kind = (loads(r["trigger"], {}) or {}).get("type")
        how[kind if kind in how else "manual"] += 1
    return {"started": len(started), "done": sum(1 for r in started if r["status"] == "done"),
            "failed": sum(1 for r in started if r["status"] == "failed"),
            "stopped": sum(1 for r in started if r["status"] == "stopped"),
            "rejected": sum(1 for r in started if r["status"] == "rejected"),
            "under_way": sum(1 for r in started if r["status"] in UNDER_WAY),
            # of the ones that were stopped: ended by the Desk because nobody decided in time what the run asked
            "undecided": sum(1 for r in started if r["status"] == "stopped" and r["reason"] == UNDECIDED),
            "passed_over": sum(1 for r in runs if r["status"] == SKIPPED),
            "waiting_to_try": sum(1 for r in runs if r["status"] == SCHEDULED),
            "tried_again": sum(1 for r in started if int(r["attempt"] or 1) > 1), "how": how}


def _errors(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What ended more than one run the same way: the Studio's own reason where it gave one, the error's first
    words otherwise. Most often first."""
    seen: dict[tuple[bool, str], int] = {}
    for r in runs:
        if r["status"] not in ("failed", "stopped", "rejected") or not (r["reason"] or r["error"]):
            continue
        key = (True, str(r["reason"])) if r["reason"] else (False, " ".join(str(r["error"]).split())[:ERROR_CHARS])
        seen[key] = seen.get(key, 0) + 1
    again = sorted(((n, key) for key, n in seen.items() if n >= AT_LEAST), key=lambda x: (-x[0], x[1][1]))
    return [{"what": what, "code": coded, "count": n} for n, (coded, what) in again[:ERRORS_SHOWN]]


DECIDED = ("approved_as_written", "approved_after_changes", "rejected", "sent_back")       # a person decided it


def _headline(runs: list[dict[str, Any]], readings: list[dict[str, Any]]) -> dict[str, int]:
    counted = _counts(runs)
    decided = [r for r in readings if r["how"] in DECIDED]
    return {"started": counted["started"], "done": counted["done"], "failed": counted["failed"], "readings": len(decided),
            "approved_as_written": sum(1 for r in decided if r["how"] == "approved_as_written")}


def _suggest(out: dict[str, Any]) -> list[dict[str, Any]]:
    """What the counts give a person reason to look at, by fixed rules. Each is a code, what it is about and the
    counts it rests on. None says to take a control away, and none can be applied: a person reads it and decides."""
    found: list[dict[str, Any]] = []

    def add(code: str, **facts: Any) -> None:
        found.append({"code": code, "about": SUGGESTIONS[code], "facts": facts})

    read = out["decisions"]["readings"]
    decided = sum(read[k] for k in DECIDED)
    back = decided - read["approved_as_written"]
    if back >= AT_LEAST and back >= decided * SENT_BACK_SHARE:
        add(SENT_BACK, n=back, of=decided)
    for e in out["errors"]:
        if e["code"] and e["what"] == UNDECIDED:
            continue                    # said below, as what it is: nobody decided
        add(SAME_ERROR, n=e["count"], what=e["what"], coded=e["code"])
        break                           # the one that repeated most
    if out["calls"]["refused"] >= AT_LEAST:
        add(REFUSED_CALLS, n=out["calls"]["refused"], names=out["calls"]["refused_names"])
    if out["figures"]["with_not_found"] >= AT_LEAST:
        add(FIGURES_NOT_FOUND, n=out["figures"]["with_not_found"], of=out["figures"]["results"])
    if out["runs"]["passed_over"] >= AT_LEAST:
        add(PASSED_OVER, n=out["runs"]["passed_over"])
    # an approval is closed for more than one reason (its run was stopped, or what it was asked for changed): what is
    # said here is counted from the runs the Desk ended because nobody decided in time, and from nothing else
    if out["runs"]["undecided"] >= AT_LEAST:
        add(NOBODY_DECIDED, n=out["runs"]["undecided"])
    waited = out["decisions"]["time_to_decide"]
    if waited["count"] >= AT_LEAST and (waited["median"] or 0) > SLOW_SECONDS:
        # whole hours, never rounded up: half of the decisions took at least this long
        add(SLOW_DECISIONS, hours=int(waited["median"] // 3600), n=waited["count"])
    return found


def of_agent(engine: Engine, ws_id: str, agent_id: str, *, team: bool = False, days: int = USUAL,
             at: float | None = None) -> dict[str, Any]:
    """How the agent did in the ``days`` up to ``at`` (now, when not given), and the headline counts of the same
    number of days before, to hold them against."""
    days = days if days in PERIODS else USUAL
    until = now() if at is None else at
    since = until - days * DAY
    rows = _runs(engine, ws_id, agent_id, since, until)
    cut, runs = len(rows) > RUNS_MAX, rows[:RUNS_MAX]
    asked = _asked(engine, ws_id, agent_id, since, until)
    readings = _readings(asked)
    ids = [r["id"] for r in runs if r["status"] not in (SKIPPED, SCHEDULED)]
    # a team asks no model: what its runs used is what the runs of their steps used
    counted_under = {r: r for r in ids} | (_steps_of(engine, ws_id, ids) if team else {})
    threads = _conversations(engine, ws_id, list(counted_under))
    work = _work(engine, ws_id, {t: counted_under[r] for t, r in threads.items()})

    counts = _counts(runs)
    actions = [a for a in asked if a["kind"] != "review"]
    how_read = [r["how"] for r in readings]
    decided_in = [a["decided_at"] - a["created_at"] for a in asked
                  if a["outcome"] in ("approved", "rejected", "changes") and a["decided_at"]]
    lasted = [r["finished_at"] - r["started_at"] for r in runs
              if r["status"] not in (SKIPPED, SCHEDULED) and r["finished_at"] and r["started_at"]]
    kept = list(work.values())
    refused = [n for w in kept for n in w["refused_names"]]
    names = sorted({n for n in refused if _NAME.match(n)}, key=lambda n: (-refused.count(n), n))[:NAMES_SHOWN]
    results = [w["figures"] for w in kept if w.get("result")]
    checked = [f for f in results if f is not None]
    tokens = {k: sum(w["tokens"][k] for w in kept) for k in ("input_tokens", "output_tokens", "cache_read", "cache_write")}

    rates = pricing.rates_for(engine.db, ws_id)
    money: dict[str, list[float]] = {}          # by currency: what the runs cost, and how many runs that is
    priced = unpriced = 0
    for w in kept:
        if not w["model_calls"] or not w["model"] or w["at"] is None:
            continue
        # a run that moved to the workspace's second model is priced at each model's rate, and is priced only when
        # each has one
        parts = [(m, used, m and pricing.in_force(rates, m.get("provider_id"), str(m.get("name")), w["at"]))
                 for m, used in priced_parts(w["model"], w["turns"])]
        if not parts or any(rate is None for _, _, rate in parts):
            unpriced += 1
            continue
        for _, used, rate in parts:
            money.setdefault(rate["currency"], [0.0, 0])[0] += pricing.cost_of(used, rate)
        for currency in {rate["currency"] for _, _, rate in parts}:
            money[currency][1] += 1             # a run priced in two currencies is in both, and is one priced run
        priced += 1

    versions: dict[int, dict[str, int]] = {}
    read_in: dict[str, list[dict[str, Any]]] = {}
    for read in readings:
        read_in.setdefault(read["run_id"], []).append(read)
    for r in runs:
        if r["status"] in (SKIPPED, SCHEDULED) or r["agent_version"] is None:
            continue
        v = versions.setdefault(int(r["agent_version"]), dict.fromkeys(
            ("started", "done", "failed", "readings", "approved_as_written", "sent_back"), 0))
        v["started"] += 1
        v["done"] += r["status"] == "done"
        v["failed"] += r["status"] == "failed"
        for read in read_in.get(r["id"], ()):
            if read["how"] in DECIDED:
                v["readings"] += 1
                v["approved_as_written"] += read["how"] == "approved_as_written"
                v["sent_back"] += read["how"] != "approved_as_written"

    before = _runs(engine, ws_id, agent_id, since - days * DAY, since)[:RUNS_MAX]
    out: dict[str, Any] = {
        "days": days, "from": since, "to": until, "kind": "team" if team else "agent", "cut": cut,
        "runs": counts,
        "decisions": {
            "readings": {"asked": len(readings)} | {k: how_read.count(k) for k in (
                "approved_as_written", "approved_after_changes", "rejected", "sent_back", "closed", "waiting")},
            # an action a person sent back is proposed again as another action, which is counted as it ends
            "actions": {"asked": len(actions)} | {k: sum(1 for a in actions if a["outcome"] == o) for k, o in (
                ("approved", "approved"), ("rejected", "rejected"), ("sent_back", "changes"), ("closed", "closed"),
                ("waiting", "waiting"))},
            "changes_asked": sum(1 for a in asked if a["outcome"] == "changes"),
            "time_to_decide": _span(decided_in)},
        "duration": _span(lasted),
        "calls": {"made": sum(w["calls"] for w in kept), "failed": sum(w["failed"] for w in kept), "refused": len(refused),
                  "refused_names": names, "runs_with": sum(1 for w in kept if w["calls"]),
                  "runs_with_exceptions": sum(1 for w in kept if w["failed"] or w["refused"])},
        "figures": {"results": len(results), "not_checked": len(results) - len(checked),
                    "all_found": sum(1 for f in checked if not f["not_found"]),
                    "with_not_found": sum(1 for f in checked if f["not_found"]),
                    "with_from_memory": sum(1 for f in checked if f["from_memory"])},
        "usage": {"model_calls": sum(w["model_calls"] for w in kept), "tokens": tokens},
        "cost": {"by_currency": [{"currency": c, "amount": round(money[c][0], 6), "runs": money[c][1]} for c in sorted(money)],
                 "priced_runs": priced, "unpriced_runs": unpriced},
        "errors": _errors(runs),
        # nothing independent says what a result should have been, so no accuracy is stated, whatever people decided
        "accuracy": None, "accuracy_why": NO_GROUND_TRUTH,
        "estimated": list(ESTIMATED),
        "by_version": [{"version": v} | versions[v] for v in sorted(versions, reverse=True)],
        "previous": _headline(before, _readings(_asked(engine, ws_id, agent_id, since - days * DAY, since))),
    }
    out["suggestions"] = _suggest(out)
    return out
