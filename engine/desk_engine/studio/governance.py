"""Agent Studio: what a workspace decides for all of its agents, and the stops.

Four things, each small on purpose.

**The stop.** An admin stops every agent of the workspace at once, and lifts the stop again. The operator of a
server stops every agent of every workspace with a setting outside the product (``DESK_AGENTS_STOPPED``), which no
screen and no route can lift. While either holds:

- nothing starts: a run by hand, a time of a timetable, a try, a test, a team and each step of its plan are all
  refused where every run begins (``Studio.run_header``), and a time that comes is written down as passed over;
- what was waiting is ended when the stop is made: a run that waits for a person's decision, a turn of the
  assistant that is under way and a try that waits for its time, with the approvals of those runs closed. The
  operator's stop is a setting, so there is no moment at which it is made: the scheduler ends what it finds under
  way the next time it comes round (``held``);
- what is in the middle of a step goes no further than the step: the question every step, every turn of the
  assistant and every decision asks before it acts (``Studio.stop_cause``) is answered with the stop;
- nothing leaves: an approval that was given before the stop cannot be taken for execution (``review.before_claim``).

A stop changes no agent. Each stays switched on as it was, and runs again from the next time of its timetable once
the stop is lifted; the times that came meanwhile are not made up for.

**A second person.** A workspace may decide that nobody acts alone on an agent of their own: a version is switched
on only after an admin who is not the agent's owner has reviewed it, and what an agent asks approval for is not
approved by the agent's owner. It can be decided only where there are two people who could do the second part.

**How long runs are kept.** For ever, or for a number of days an admin sets. The rule and the deleting are
``retention``'s; here is who sets it.

**The history.** What the audit log holds about one agent, for those who oversee it. The log itself is written
by every act of the Studio and is not changed here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..db import loads, now
from ..errors import Conflict, Forbidden, Invalid
from ..web import role_at_least
from . import retention, schedule

if TYPE_CHECKING:
    from ..app import Engine

NOTE_CHARS = 200
HISTORY_PAGE, HISTORY_PAGE_MAX = 50, 100
# the codes a person meets; the interface has a sentence for each in its four languages (ui/src/lib/studio.ts)
STOPPED, NEEDS_TWO, NOT_REVIEWED, OWN_VERSION, NEEDS_ANOTHER = (
    "agents_stopped", "agent_governance_needs_two", "agent_version_not_reviewed", "agent_review_own",
    "approval_needs_another")
RUN_DAYS = "agent_run_days"           # a number of days no run can be kept for
REFUSALS = (STOPPED, NEEDS_TWO, NOT_REVIEWED, OWN_VERSION, NEEDS_ANOTHER, RUN_DAYS)
# what the owner of an agent is told when a stop ended runs of theirs, by whose stop it was
NOTICES = {schedule.WORKSPACE_STOPPED: "Every agent of this workspace was stopped. Runs of your agents that were ended: {n}.",
           schedule.SERVER_STOPPED: "The operator of this server stopped every agent. Runs of your agents that were ended: {n}."}
# What of the audit log an agent's history shows: what was done to the agent itself. Its runs have their own list.
HISTORY_ACTIONS = ("agent.create", "agent.update", "agent.restore", "agent.activate", "agent.pause", "agent.resume",
                   "agent.archive", "agent.unarchive", "agent.run.stop", "agent.test.stop", "agent.export",
                   "agent.version.review", "agent.run.keep", "agent.run.unkeep")


def row(engine: Engine, ws_id: str) -> dict[str, Any]:
    """What the workspace has decided, or what holds where it has decided nothing: no stop, and no second person."""
    return engine.db.one("SELECT * FROM agent_governance WHERE workspace_id = ?", (ws_id,)) or {
        "workspace_id": ws_id, "stopped": 0, "stopped_by": None, "stopped_at": None, "stop_note": "", "second_person": 0,
        "run_days": None}


def stopped(engine: Engine, ws_id: str) -> str | None:
    """Why no agent of this workspace may run now, as one of the reasons a run ends for, or None. The operator's
    stop is asked first: it holds whatever a workspace has decided."""
    if engine.settings.agents_stopped:
        return schedule.SERVER_STOPPED
    return schedule.WORKSPACE_STOPPED if row(engine, ws_id)["stopped"] else None


def second_person(engine: Engine, ws_id: str) -> bool:
    return bool(row(engine, ws_id)["second_person"])


def deciders(engine: Engine, ws_id: str) -> int:
    """How many people could be the second person: the active members who are admins or above."""
    members = engine.db.all("SELECT m.role FROM members m JOIN users u ON u.id = m.user_id WHERE m.workspace_id = ? AND "
                            "u.disabled = 0", (ws_id,))
    return sum(1 for m in members if role_at_least(m["role"], "admin"))


def view(engine: Engine, ws_id: str, role: str) -> dict[str, Any]:
    """The stops and the rule, as every member may read them, and whether this member may change them."""
    kept = row(engine, ws_id)
    who = engine.db.one("SELECT name FROM users WHERE id = ?", (kept["stopped_by"],)) if kept["stopped_by"] else None
    admin = role_at_least(role, "admin")
    # lifting a stop clears who made it, when and its note (``lift``), so what is kept is what is said
    return {"stopped": bool(kept["stopped"]), "stopped_by": (who or {}).get("name"), "stopped_at": kept["stopped_at"],
            "note": kept["stop_note"],
            "server_stopped": bool(engine.settings.agents_stopped), "second_person": bool(kept["second_person"]),
            "run_days": kept["run_days"],
            "deciders": deciders(engine, ws_id), "can": {"stop": admin, "decide": admin}}


def _admin(role: str) -> None:
    if not role_at_least(role, "admin"):
        raise Forbidden("This needs the admin role or higher.")


def _keep(engine: Engine, ws_id: str, user_id: str, **values: Any) -> None:
    kept = row(engine, ws_id) | values | {"updated_by": user_id, "updated_at": now()}
    engine.db.execute(
        "INSERT INTO agent_governance (workspace_id, stopped, stopped_by, stopped_at, stop_note, second_person, run_days, "
        "updated_by, updated_at) VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(workspace_id) DO UPDATE SET stopped = excluded.stopped, "
        "stopped_by = excluded.stopped_by, stopped_at = excluded.stopped_at, stop_note = excluded.stop_note, "
        "second_person = excluded.second_person, run_days = excluded.run_days, "
        "updated_by = excluded.updated_by, updated_at = excluded.updated_at",
        (ws_id, int(kept["stopped"]), kept["stopped_by"], kept["stopped_at"], kept["stop_note"], int(kept["second_person"]),
         kept["run_days"], kept["updated_by"], kept["updated_at"]))


def end_what_waits(engine: Engine, ws_id: str, reason: str) -> dict[str, int]:
    """What the agents of the workspace have under way, ended for the stop: a try that waits for its time is not
    made, and a run that waits for a person is ended with its approvals closed. A run in the middle of a step is
    not cut in half here; it goes no further than that step, because every step asks before it acts. The owner of
    each agent that had something ended is told once."""
    marks = ", ".join("?" for _ in schedule.OPEN)
    runs = engine.db.all(f"SELECT * FROM workflow_runs WHERE workspace_id = ? AND agent_id IS NOT NULL AND finished_at IS NULL "  # noqa: S608
                         f"AND status IN ({marks})", (ws_id, *schedule.OPEN))
    ended = {"stopped": 0, "not_made": 0, "at_next_step": 0}
    owners: dict[str, int] = {}
    for run in runs:
        if run["status"] == schedule.SCHEDULED:
            if engine.db.execute("UPDATE workflow_runs SET status = ?, reason = ?, error = ?, finished_at = ? WHERE id = ? "
                                 "AND status = ?", (schedule.SKIPPED, reason, schedule.WORDS[reason], now(), run["id"],
                                                    schedule.SCHEDULED)):
                ended["not_made"] += 1
        elif run["status"] == "running" or schedule.executing(engine, run):
            ended["at_next_step"] += 1
        elif schedule.halt(engine, run, "stopped", reason, schedule.WORDS[reason]):
            ended["stopped"] += 1
            if not run.get("team_run_id") and (run.get("mode") or "real") == "real":
                owner = engine.db.scalar("SELECT owner_id FROM agents WHERE id = ? AND workspace_id = ?", (run["agent_id"], ws_id))
                if owner:
                    owners[owner] = owners.get(owner, 0) + 1
    for owner, count in owners.items():
        engine.notify(ws_id, owner, "workflow", NOTICES[reason].format(n=count), "/agents")
    return ended


async def held(engine: Engine, ts: float) -> None:
    """Asked each time the scheduler comes round, before anything else of the Studio. While the operator's stop is
    set, what the agents of any workspace still have under way is ended as a workspace's own stop ends it: this is
    where a stop that nobody makes at a moment the engine sees reaches the runs that were waiting when the server
    came up. It is written down for a workspace when something of that workspace was ended, and not otherwise."""
    if not engine.settings.agents_stopped:
        return
    marks = ", ".join("?" for _ in schedule.OPEN)
    open_in = await engine.read(
        engine.db.all, f"SELECT DISTINCT workspace_id FROM workflow_runs INDEXED BY ix_runs_open WHERE finished_at IS NULL "  # noqa: S608
                       f"AND status IN ({marks}) AND agent_id IS NOT NULL", schedule.OPEN)
    for found in open_in:
        ended = end_what_waits(engine, found["workspace_id"], schedule.SERVER_STOPPED)
        if ended["stopped"] or ended["not_made"]:
            engine.audit(found["workspace_id"], None, "agent.stop.server", None, ended, resource_type="agent")


def stop(engine: Engine, ws_id: str, user_id: str, role: str, note: str) -> dict[str, Any]:
    """An admin stops every agent of the workspace. Asking twice changes nothing the second time."""
    _admin(role)
    if not row(engine, ws_id)["stopped"]:
        _keep(engine, ws_id, user_id, stopped=1, stopped_by=user_id, stopped_at=now(), stop_note=note[:NOTE_CHARS])
        ended = end_what_waits(engine, ws_id, schedule.WORKSPACE_STOPPED)
        engine.audit(ws_id, user_id, "agent.stop.workspace", None, ended, resource_type="agent")
    return view(engine, ws_id, role)


def lift(engine: Engine, ws_id: str, user_id: str, role: str) -> dict[str, Any]:
    """An admin lifts the workspace's stop. The operator's is not lifted from here."""
    _admin(role)
    if row(engine, ws_id)["stopped"]:
        _keep(engine, ws_id, user_id, stopped=0, stopped_by=None, stopped_at=None, stop_note="")
        engine.audit(ws_id, user_id, "agent.stop.lifted", None, {"server_stopped": bool(engine.settings.agents_stopped)},
                     resource_type="agent")
    return view(engine, ws_id, role)


def decide(engine: Engine, ws_id: str, user_id: str, role: str, second: bool) -> dict[str, Any]:
    """An admin decides whether a second person is needed. It needs two people who could be one."""
    _admin(role)
    if second and deciders(engine, ws_id) < 2:
        raise Conflict("A second person needs two admins in the workspace: make another member an admin first.",
                       code=NEEDS_TWO)
    if bool(row(engine, ws_id)["second_person"]) != second:
        _keep(engine, ws_id, user_id, second_person=int(second))
        engine.audit(ws_id, user_id, "agent.governance.second_person", None, {"on": second}, resource_type="agent")
    return view(engine, ws_id, role)


def _days(days: int) -> int:
    if not retention.valid(days):
        raise Invalid(f"Runs are kept for ever, or for {retention.DAYS_MIN} to {retention.DAYS_MAX} days.", code=RUN_DAYS)
    return days


def would_delete(engine: Engine, ws_id: str, role: str, days: int | None) -> dict[str, Any]:
    """What an admin is told before a number of days is saved: how many runs are older than that now."""
    _admin(role)
    return {"days": days, "runs": retention.count(engine, ws_id, _days(days)) if days is not None else 0}


def keep_runs_for(engine: Engine, ws_id: str, user_id: str, role: str, days: int | None) -> dict[str, Any]:
    """An admin decides how long the workspace keeps its agents' runs: so many days, or for ever (None). Nothing is
    deleted here: the scheduler does it when it next comes round."""
    _admin(role)
    was = row(engine, ws_id)["run_days"]
    if days is not None:
        _days(days)
    if was != days:
        _keep(engine, ws_id, user_id, run_days=days)
        engine.audit(ws_id, user_id, "agent.governance.run_days", None, {"days": days, "was": was}, resource_type="agent")
    return view(engine, ws_id, role)


def refuse_while_stopped(engine: Engine, ws_id: str) -> None:
    """Asked where every run begins."""
    why = stopped(engine, ws_id)
    if why:
        raise Conflict(schedule.WORDS[why], code=STOPPED)


# -- a second person: the review of a version -----------------------------------------------------------------------------
def reviewed(engine: Engine, ws_id: str, agent_id: str, version: int | None) -> dict[str, Any] | None:
    """Who reviewed this version and when, or None."""
    found = engine.db.one("SELECT v.reviewed_by, v.reviewed_at, u.name FROM agent_versions v LEFT JOIN users u ON "
                          "u.id = v.reviewed_by WHERE v.workspace_id = ? AND v.agent_id = ? AND v.version = ?",
                          (ws_id, agent_id, version))
    return {"by": found["name"], "by_id": found["reviewed_by"], "at": found["reviewed_at"]} if found and found["reviewed_by"] else None


def review_of(engine: Engine, ws_id: str, agent: dict[str, Any], user_id: str, role: str) -> dict[str, Any]:
    """What an agent's page says of the review of its newest version: whether one is needed, whether it was given,
    and whether this person may give it."""
    needed = second_person(engine, ws_id)
    done = reviewed(engine, ws_id, agent["id"], agent["current_version"])
    return {"needed": needed, "reviewed": done is not None, "by": (done or {}).get("by"), "at": (done or {}).get("at"),
            "can": needed and done is None and role_at_least(role, "admin") and agent["owner_id"] != user_id
                   and agent["state"] != "archived"}


def must_be_reviewed(engine: Engine, ws_id: str, agent: dict[str, Any], version: int | None) -> None:
    """Asked before a version is switched on."""
    if second_person(engine, ws_id) and reviewed(engine, ws_id, agent["id"], version) is None:
        raise Conflict("This version has not been reviewed. An admin other than the agent's owner reviews it first.",
                       code=NOT_REVIEWED)


def review(engine: Engine, ws_id: str, agent: dict[str, Any], user_id: str, role: str, version: int) -> None:
    """An admin who is not the agent's owner says they have read this version. It is that version's review and no
    other's: the next version saved needs its own."""
    _admin(role)
    if agent["owner_id"] == user_id:
        raise Forbidden("A version is reviewed by an admin other than the agent's owner.", code=OWN_VERSION)
    if engine.db.execute("UPDATE agent_versions SET reviewed_by = ?, reviewed_at = ? WHERE workspace_id = ? AND agent_id = ? "
                         "AND version = ? AND reviewed_by IS NULL", (user_id, now(), ws_id, agent["id"], version)):
        engine.audit(ws_id, user_id, "agent.version.review", agent["id"], {"version": version}, resource_type="agent")


def owner_may_not_approve(engine: Engine, ws_id: str, agent: dict[str, Any] | None, user_id: str) -> bool:
    """Whether this person is kept from approving what this agent asked for: its owner, where a second person is needed."""
    return agent is not None and agent["owner_id"] == user_id and second_person(engine, ws_id)


# -- the history --------------------------------------------------------------------------------------------------------
def history(engine: Engine, ws_id: str, agent_id: str, *, before: float | None = None, limit: int = HISTORY_PAGE) -> dict[str, Any]:
    """What the audit log holds about one agent, newest first: what was done, by whom and when, with the entry's own
    details. The log keeps none of an agent's words, so neither does this."""
    limit = max(1, min(int(limit), HISTORY_PAGE_MAX))
    rows = engine.db.all(
        "SELECT a.id, a.action, a.user_id, a.detail, a.created_at, u.name FROM audit_log a LEFT JOIN users u ON u.id = a.user_id "
        "WHERE a.workspace_id = ? AND a.resource_type = 'agent' AND a.target = ? AND a.created_at < ? AND a.action IN "
        f"({', '.join('?' for _ in HISTORY_ACTIONS)}) ORDER BY a.created_at DESC, a.id DESC LIMIT ?",       # noqa: S608
        (ws_id, agent_id, before if before is not None else now() + 1, *HISTORY_ACTIONS, limit + 1))
    items = [{"at": r["created_at"], "action": r["action"], "by": {"id": r["user_id"], "name": r["name"]} if r["user_id"] else None,
              "detail": loads(r["detail"], None) if r["detail"] else None} for r in rows[:limit]]
    return {"items": items, "next_before": rows[limit - 1]["created_at"] if len(rows) > limit else None}
