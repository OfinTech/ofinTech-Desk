"""Agent Studio: how long a workspace keeps its agents' runs.

A run is kept for as long as the workspace exists, unless an admin set a number of days (``agent_governance.run_days``;
nothing there means for ever). Then the scheduler deletes the runs that ended longer ago than that, with everything
they kept. Nothing brings a deleted run back, so this module leaves a run alone wherever there is a doubt.

**Its age** is counted from the moment it ended, in days of 24 hours, so no time zone and no change of the clocks comes
into it. The limit moves once an hour, at the full hour: a run goes up to an hour late and never early, and the audit
log gets an entry an hour at most, unless there is more to delete than one round takes.

**What is not deleted:**

- a run that has not ended, however old: it works, it waits for a person, or it is a try that waits for its time;
- a run that a person marked to keep (``workflow_runs.kept_at``);
- a run whose conversation is in use: the agent's owner went on in it, and the assistant is at work there or waits for
  their approval;
- a test. It is its owner's scratch work and has a limit of its own (``Settings.studio_tests_kept``);
- a run of a workflow, which is not an agent's.

**What goes together.** A team's run and the runs of its steps are one account, counted from the end of the team's
run. The tries of one time of a timetable are another, counted from the end of the last. Where one of them is kept,
all of them are.

**What a run kept** is its row (its result, its steps, its log), the conversations its agent worked in with every
figure that was read there, its approvals with the notes on them, the comments on any of these, and the notices that
lead to them. What it made for the workspace stays, a file for instance, and so does what was already delivered.

A batch is one transaction, and the audit entry that counts it is written in the same one. A Desk that stops halfway
has deleted all of a batch or none of it, and nothing is deleted without being written down. What is due is chosen
inside the transaction too, so a second scheduler, or somebody who marks a run at that moment, is met by the rows as
they are.
"""

from __future__ import annotations

import logging
import math
from typing import TYPE_CHECKING, Any

from ..db import dumps, loads, now
from .scope import REAL

if TYPE_CHECKING:
    from ..app import Engine

log = logging.getLogger("desk.studio.retention")

# at least 30, so that a slip of the hand (1 for 100) is refused; at most a hundred years: longer is for ever
DAYS_MIN, DAYS_MAX = 30, 36_500
DAY, HOUR = 86_400, 3_600
BATCH = 50                           # runs of one workspace in one transaction (a team's run counts as one)
ROUND = 200                          # runs in one round of the scheduler, over all workspaces
DELETED = "agent.runs.deleted"

# The runs of a workspace that are over and older than the limit, with what goes together looked at as one.
# Parameters: the workspace, the limit, and the limit three times more.
_DUE = f"""
    FROM workflow_runs r WHERE r.workspace_id = ? AND r.agent_id IS NOT NULL AND r.mode = '{REAL}' AND r.kept_at IS NULL
    AND r.finished_at < ?
    AND NOT EXISTS (SELECT 1 FROM workflow_runs t WHERE t.id = r.team_run_id AND t.workspace_id = r.workspace_id)
    AND NOT EXISTS (SELECT 1 FROM workflow_runs s WHERE s.team_run_id = r.id AND s.workspace_id = r.workspace_id
                    AND (s.finished_at IS NULL OR s.finished_at >= ? OR s.kept_at IS NOT NULL))
    AND NOT EXISTS (SELECT 1 FROM workflow_runs a WHERE a.agent_id = r.agent_id AND a.slot = r.slot
                    AND a.workspace_id = r.workspace_id
                    AND (a.finished_at IS NULL OR a.finished_at >= ? OR a.kept_at IS NOT NULL))
"""  # noqa: S608 -- a fixed fragment


def valid(days: Any) -> bool:
    return type(days) is int and DAYS_MIN <= days <= DAYS_MAX


def limit(days: int, ts: float) -> float:
    """The moment a run must have ended before to be deleted now: so many days ago, at the last full hour."""
    return math.floor((ts - days * DAY) / HOUR) * HOUR


def _marks(values: Any) -> str:
    return ", ".join("?" for _ in values)


def _channel(run_id: str) -> str:
    """How a conversation says which run it was made for (``Workflows._advance``)."""
    return dumps({"type": "workflow", "run_id": run_id})


def _in_use(c: Any, ws_id: str, ts: float) -> list[str]:
    """The runs of the workspace, ended or not, that something still goes on in: the assistant is at work in their
    conversation, or an approval asked for there or by the run itself can still be decided."""
    waits = "SELECT source_id FROM approvals WHERE workspace_id = ? AND status = 'pending' AND (expires_at IS NULL OR " \
            "expires_at >= ?) AND source = "
    found = {r["source_id"] for r in c.execute(waits + "'workflow'", (ws_id, ts))}
    for t in c.execute("SELECT t.channel FROM agent_runs a JOIN threads t ON t.id = a.thread_id WHERE a.workspace_id = ? "  # noqa: S608
                       f"AND t.workspace_id = ? AND (a.status = 'running' OR a.id IN ({waits}'agent'))",
                       (ws_id, ws_id, ws_id, ts)):
        channel = loads(t["channel"], None)
        if isinstance(channel, dict) and channel.get("type") == "workflow" and channel.get("run_id"):
            found.add(str(channel["run_id"]))
    if not found:
        return []
    # a step's run holds the whole of its team's run back
    teams = c.execute(f"SELECT team_run_id FROM workflow_runs WHERE workspace_id = ? AND team_run_id IS NOT NULL AND id IN "  # noqa: S608
                      f"({_marks(found)})", (ws_id, *found)).fetchall()
    found |= {t["team_run_id"] for t in teams}
    # and a try holds back the other tries of its time
    tries = c.execute("SELECT o.id FROM workflow_runs r JOIN workflow_runs o ON o.agent_id = r.agent_id AND o.slot = r.slot AND "  # noqa: S608
                      f"o.workspace_id = r.workspace_id WHERE r.workspace_id = ? AND r.id IN ({_marks(found)})", (ws_id, *found))
    return sorted(found | {t["id"] for t in tries})


def _due(c: Any, ws_id: str, days: int, ts: float, what: str, tail: str = "") -> Any:
    before, busy = limit(days, ts), _in_use(c, ws_id, ts)
    apart = f" AND r.id NOT IN ({_marks(busy)})" if busy else ""
    return c.execute(f"SELECT {what} {_DUE}{apart}{tail}", (ws_id, before, before, before, *busy))  # noqa: S608


def count(engine: Engine, ws_id: str, days: int) -> int:
    """How many runs the scheduler would delete now if they were kept for so many days. A team's run is one."""
    return int(_due(engine.db.conn, ws_id, days, now(), "COUNT(*)").fetchone()[0])


def _delete(c: Any, ws_id: str, due: list[Any]) -> dict[str, int]:
    """Deletes these runs with the runs of their steps and everything all of them kept, and counts it. Every
    statement names the workspace."""
    top = [r["id"] for r in due]
    steps = [r["id"] for r in c.execute(f"SELECT id FROM workflow_runs WHERE workspace_id = ? AND team_run_id IN ({_marks(top)})",  # noqa: S608
                                        (ws_id, *top))]
    runs = [*top, *steps]
    agent_of = {r["id"]: r["agent_id"] for r in c.execute(f"SELECT id, agent_id FROM workflow_runs WHERE workspace_id = ? AND "  # noqa: S608
                                                          f"id IN ({_marks(runs)})", (ws_id, *runs))}
    agents = sorted(set(agent_of.values()))
    threads = [t["id"] for t in c.execute(f"SELECT id FROM threads WHERE workspace_id = ? AND channel IN ({_marks(runs)})",  # noqa: S608
                                          (ws_id, *map(_channel, runs)))]
    turns = [t["id"] for t in c.execute(f"SELECT id FROM agent_runs WHERE workspace_id = ? AND thread_id IN ({_marks(threads)})",  # noqa: S608
                                        (ws_id, *threads))]
    approvals = [a["id"] for a in c.execute(
        f"SELECT id FROM approvals WHERE workspace_id = ? AND ((source = 'workflow' AND source_id IN ({_marks(runs)})) OR "  # noqa: S608
        f"(source = 'agent' AND source_id IN ({_marks(turns)})))", (ws_id, *runs, *turns))]

    def gone(sql: str, *values: Any) -> int:
        return int(c.execute(sql, (ws_id, *values)).rowcount)

    comments = gone(f"DELETE FROM comments WHERE workspace_id = ? AND ((target_type = 'workflow_run' AND target_id IN "  # noqa: S608
                    f"({_marks(runs)})) OR (target_type = 'thread' AND target_id IN ({_marks(threads)})))", *runs, *threads)
    # a notice that leads to one of them leads nowhere now, and can quote what went wrong in it. A message that was
    # delivered to somebody is theirs and stays, also where it leads to the conversation it was sent from
    links = [*(f"/agents/{a}?run={r}" for r, a in agent_of.items()), *(f"/workflows?run={r}" for r in runs),
             *(f"{page}?approval={a}" for page in ("/agents/approvals", "/inbox") for a in approvals)]
    gone(f"DELETE FROM notifications WHERE workspace_id = ? AND (link IN (SELECT value FROM json_each(?)) OR (kind = 'mention' "  # noqa: S608
         f"AND link IN ({_marks(threads)})))", dumps(links), *(f"/chat/{t}" for t in threads))
    # the notes on an approval, and what it was asked for, go with it; the messages and turns go with a conversation
    gone(f"DELETE FROM approvals WHERE workspace_id = ? AND id IN ({_marks(approvals)})", *approvals)  # noqa: S608
    gone(f"UPDATE files SET thread_id = NULL WHERE workspace_id = ? AND thread_id IN ({_marks(threads)})", *threads)  # noqa: S608
    gone(f"DELETE FROM threads WHERE workspace_id = ? AND id IN ({_marks(threads)})", *threads)  # noqa: S608
    gone(f"DELETE FROM workflow_runs WHERE workspace_id = ? AND id IN ({_marks(runs)})", *runs)  # noqa: S608
    # An agent that was deleted left its emptied row in ``workflows`` for its runs to hang on (``Studio.delete``).
    # It goes with the last of them, and never before: deleting it would delete every run that still hangs on it.
    gone(f"DELETE FROM workflows WHERE workspace_id = ? AND agent_id IN ({_marks(agents)}) AND NOT EXISTS (SELECT 1 FROM "  # noqa: S608
         "agents a WHERE a.id = workflows.agent_id) AND NOT EXISTS (SELECT 1 FROM workflow_runs r WHERE r.workflow_id = "
         "workflows.id)", *agents)
    return {"runs": len(top), "steps": len(steps), "conversations": len(threads), "approvals": len(approvals),
            "comments": comments}


def delete_due(engine: Engine, ws_id: str, ts: float, most: int = BATCH) -> int:
    """One batch of one workspace, oldest first, with its entry in the audit log. Returns how many runs went."""
    with engine.db.tx() as c:
        kept_for = c.execute("SELECT run_days FROM agent_governance WHERE workspace_id = ?", (ws_id,)).fetchone()
        days = kept_for["run_days"] if kept_for else None
        if not valid(days):
            return 0                 # for ever, or a number this Desk would not have saved
        due = _due(c, ws_id, days, ts, "r.id", f" ORDER BY r.finished_at, r.id LIMIT {int(most)}").fetchall()
        if not due:
            return 0
        detail = {"days": days} | _delete(c, ws_id, due)
        engine.audit(ws_id, None, DELETED, None, detail, resource_type="agent", within=c)
    engine.tell_webhooks(ws_id, None, DELETED, None, detail)
    return len(due)


async def sweep(engine: Engine, ts: float) -> None:
    """Asked last each time the scheduler comes round. A stop of the agents does not hold it: nothing runs here."""
    left = ROUND
    for found in await engine.read(engine.db.all, "SELECT workspace_id, run_days FROM agent_governance WHERE run_days IS NOT "
                                                  "NULL ORDER BY workspace_id"):
        if left <= 0:
            return                   # the rest is met when the scheduler comes round again
        ws_id = found["workspace_id"]
        try:
            # asked off the event loop first, so that a round with nothing to delete takes no write lock
            if valid(found["run_days"]) and await engine.read(_any, engine, ws_id, found["run_days"], ts):
                left -= delete_due(engine, ws_id, ts, min(BATCH, left))
        except Exception:  # noqa: BLE001 -- one workspace that cannot be read must not keep the others waiting
            log.exception("old runs of workspace %s could not be deleted", ws_id)
            engine.background_failed("agent_retention")


def _any(engine: Engine, ws_id: str, days: int, ts: float) -> bool:
    return _due(engine.db.conn, ws_id, days, ts, "1", " LIMIT 1").fetchone() is not None
