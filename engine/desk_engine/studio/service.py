"""Agent Studio: the agent record.

An agent is a row that says who owns it and what state it is in, and a list of versions of its configuration.
Every save is a new version and no version is ever changed, so "what did this agent say last month" has one
answer. Two numbers point into that list: ``current_version`` is the newest one saved, ``active_version`` is the one
its owner switched on. Saving never moves the second; only switching on does, so what an agent is allowed to do
changes by a person's explicit act and by nothing else.

Who may do what is decided here, on the server, from the membership as it is at that moment:

- every member reads the agents of their workspace, as every member reads its workflows;
- an editor creates an agent and becomes its owner; an editor may copy any agent, and the copy is theirs;
- only the owner changes an agent, restores a version, switches it on, resumes it or takes it out of the archive,
  because the agent is to act as that person and nobody else may decide what is done in their name;
- the owner or an admin may pause, archive or delete it.

An agent that is switched on has one row in ``workflows`` that belongs to it: that is what the workflow engine
schedules and runs, and it is the only thing the engine needs to know about agents. The row is never listed, read,
changed or started as a workflow. A run acts as the agent's owner, starts from the version that is switched on,
keeps that version until it ends, and may call nothing but the abilities of that version (``scope_for``). Before
every step the engine asks ``stop_cause``: an agent that was paused, archived or deleted meanwhile goes no further,
and neither does one whose owner can no longer act in the workspace.

When an agent runs is decided in ``schedule``: a time of its timetable runs once, one run at a time, a run that
failed for a reason that may pass is tried again, a run does not stay open for ever, and a person can stop one.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from ..agent.harness import MAX_STEPS
from ..agent.tools import ToolContext
from ..conversations import TEST as TEST_CONVERSATION
from ..db import dumps, loads, new_id, now
from ..egress import tool_sends_out, workspace_sealed
from ..errors import AppError, Conflict, Forbidden, Invalid, NotFound
from ..skills.loader import enabled_index, list_skills
from ..web import role_at_least
from ..workflows.engine import WorkflowDef
from . import (activity, estimate, figures, governance, memory as agent_memory, performance, portable, retention, review,
               sandbox as sandboxes, schedule, trial)
from .abilities import NOT_ABILITY_CATEGORIES, ability_tools, kind as abilities_kind, switched_off, title as abilities_title
from .compile import DELIVER, DELIVER_MESSAGE, WORK, compile_agent
from .config import NAME_CHARS, TELLING_KINDS, AgentConfig, MemoryUse, Timetable
from .schedule import SCHEDULED, SKIPPED, UNDER_WAY
from .scope import REAL, TEST, AgentScope
from . import teams, working
from .teams import Teams

if TYPE_CHECKING:
    from ..app import Engine

# Stored states. "ready" is not stored: it is a draft with nothing left to fill in, worked out when it is read, so
# it cannot go stale when a skill is switched off or a connection is removed.
DRAFT, ACTIVE, PAUSED, ARCHIVED = "draft", "active", "paused", "archived"
READY = "ready"
AGENT, TEAM = "agent", "team"          # what a record is: an agent that does work, or a team whose plan its agents do

OWNER, OWNER_OR_ADMIN = "owner", "owner_or_admin"
VERSIONS_PAGE, VERSIONS_PAGE_MAX = 50, 100
RUNS_PAGE, RUNS_PAGE_MAX = 30, 100
CONVERSATION_ID = re.compile(r"\bt_[0-9a-f]{20}\b")      # as ``new_id("t_")`` writes one
COPY_SUFFIX = " (copy)"

# Tests. A test is its owner's scratch work and not a record: the newest few are kept, and an agent that is deleted
# takes its tests with it. Each test holds a copy of data on disk while it runs, so only so many run at once. How
# many of each is the operator's to set (Settings.studio_tests_kept, studio_tests_at_once).
TEST_DAYS = (7, 30, 90)
PERIOD = "The period to look at is {first} to {last}."
RESTARTED = "The Desk restarted while this test was under way. Start it again."

# What is left of an agent's row in ``workflows`` once the agent is deleted and its runs are kept: nothing of the
# agent's words. The runs carry their own copy of what they ran.
DELETED_DEFINITION = {"trigger": {"type": "manual"},
                      "steps": [{"id": "work", "type": "agent", "name": "Deleted agent", "prompt": ""}]}
# The row of an agent that was tested before it was ever switched on: a run needs a row to hang on, and this one
# says nothing and starts nothing. Switching the agent on writes the real one over it (``_anchor_on``).
IDLE_DEFINITION = {"trigger": {"type": "manual"},
                   "steps": [{"id": "work", "type": "agent", "name": "Not switched on", "prompt": ""}]}

__all__ = ["NOT_ABILITY_CATEGORIES", "PROBLEM_CODES", "Live", "Studio", "ability_tools", "problems"]

# Every code ``problems`` can give. The interface has words for each in the reader's language
# (ui/src/lib/studio.ts); a code added here without words there is caught by tests/test_agent_studio_interface.py.
PROBLEM_CODES = ("unreadable", "owner_cannot_act", "no_work", "no_abilities", "unknown_ability", "role_too_low",
                 "ability_off", "sealed", "not_available", "skill_off")


@dataclass(frozen=True)
class Live:
    """What is true in the workspace at this moment for one owner; read once and used for every check."""
    owner_acts: bool
    abilities: dict[str, str | None]      # name -> None when usable now, or the reason it is not
    skills: frozenset[str]
    team: Any = None                      # for a team: its plan -> what stands in the plan's way now (``teams``)


def problems(stored: Any, live: Live) -> list[dict[str, str]]:
    """What stands between this version and being switched on, as items the app can show next to the field."""
    out: list[dict[str, str]] = []

    def add(field: str, code: str, message: str, name: str | None = None) -> None:
        out.append({"field": field, "code": code, "message": message} | ({"name": name} if name else {}))

    try:
        config = AgentConfig.model_validate(stored)
    except ValidationError:
        add("config", "unreadable", "This version cannot be read by this Desk. Save the agent again.")
        return out
    if not live.owner_acts:
        add("owner", "owner_cannot_act", "The agent's owner can no longer act in this workspace.")
    if config.team is not None:
        # a team does no work of its own: what can be wrong with it is wrong with its plan
        out.extend(live.team(config.team) if live.team is not None else [])
        return out
    if not config.responsibilities and not config.instructions:
        add("responsibilities", "no_work", "Say what the agent is responsible for.")
    if not config.abilities:
        add("abilities", "no_abilities", "Choose at least one thing the agent may read or do.")
    for name in config.abilities:
        why = live.abilities.get(name, "unknown_ability")
        if why == "unknown_ability":
            add("abilities", why, f"“{name}” is not an ability of this Desk.", name)
        elif why == "role_too_low":
            add("abilities", why, f"“{name}” needs a role the agent's owner does not hold.", name)
        elif why == "ability_off":
            add("abilities", why, f"An admin has switched “{name}” off for the agents of this workspace.", name)
        elif why == "sealed":
            add("abilities", why, f"“{name}” sends data out of the workspace, and this workspace is sealed.", name)
        elif why == "not_available":
            add("abilities", why, f"“{name}” has nothing to work with here yet: a connection or the data it reads "
                                  "is missing.", name)
    for name in config.knowledge:
        if name not in live.skills:
            add("knowledge", "skill_off", f"The skill “{name}” is not switched on in this workspace.", name)
    return out


class Studio:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.teams = Teams(engine)                               # a team's plan, and the carrying out of it
        self._sandboxes: dict[str, sandboxes.Sandbox] = {}       # the copy each test under way reads, by its id
        self._starting: set[str] = set()                         # the agents whose test is being set up right now

    # -- what is true now ----------------------------------------------------------------------------------
    def live(self, workspace: dict[str, Any], owner_id: str) -> Live:
        engine = self.engine
        ctx = ToolContext(engine, workspace, owner_id)
        member = engine.db.one("SELECT m.role FROM members m JOIN users u ON u.id = m.user_id WHERE m.workspace_id = ? "
                               "AND m.user_id = ? AND u.disabled = 0", (workspace["id"], owner_id))
        role = member["role"] if member else "viewer"
        sealed = workspace_sealed(engine, workspace)
        off = switched_off(engine, workspace["id"])
        abilities: dict[str, str | None] = {}
        for name, tool in ability_tools(engine).items():
            if not role_at_least(role, tool.min_role):
                abilities[name] = "role_too_low"
            elif name in off:
                abilities[name] = "ability_off"
            elif sealed and tool_sends_out(tool):
                abilities[name] = "sealed"
            elif tool.available is not None and not tool.available(ctx):
                abilities[name] = "not_available"
            else:
                abilities[name] = None
        skills = frozenset(s["name"] for s in enabled_index(engine, workspace["id"]))
        # an agent needs what a workflow needs of its creator: an active member with the editor role or higher
        return Live(owner_acts=member is not None and role != "viewer", abilities=abilities, skills=skills,
                    team=lambda plan: self.teams.problems(workspace["id"], owner_id, plan, abilities))

    # -- reading ----------------------------------------------------------------------------------------
    def _row(self, ws_id: str, agent_id: str) -> dict[str, Any]:
        row = self.engine.db.one(
            "SELECT a.*, u.name AS owner_name, w.next_run_at FROM agents a LEFT JOIN users u ON u.id = a.owner_id "
            "LEFT JOIN workflows w ON w.id = a.workflow_id AND w.agent_id = a.id AND w.workspace_id = a.workspace_id "
            "WHERE a.id = ? AND a.workspace_id = ?", (agent_id, ws_id))
        if row is None:
            raise NotFound("Agent not found.")
        return row

    def _last_runs(self, ws_id: str, agent_id: str | None = None) -> dict[str, dict[str, Any]]:
        """The newest real run of each agent of the workspace (or of one), for the lists that say how it went.
        One look-up per agent in the index on an agent's runs, however many runs there are."""
        rows = self.engine.db.all(
            "SELECT r.agent_id, r.id, r.status, r.started_at, r.finished_at FROM agents a JOIN workflow_runs r ON r.id = "
            "(SELECT x.id FROM workflow_runs x WHERE x.agent_id = a.id AND x.workspace_id = a.workspace_id AND "
            f"x.mode = ? AND {teams.not_an_own_step('x')} ORDER BY x.started_at DESC LIMIT 1) "       # noqa: S608
            "WHERE a.workspace_id = ? AND (? IS NULL OR a.id = ?)",
            (REAL, ws_id, agent_id, agent_id))
        return {r["agent_id"]: {"id": r["id"], "status": r["status"], "started_at": r["started_at"],
                                "finished_at": r["finished_at"]} for r in rows}

    def _version_row(self, ws_id: str, agent_id: str, version: Any) -> dict[str, Any]:
        text = str(version)
        number = int(text) if text.isascii() and text.isdigit() and len(text) <= 9 else 0
        row = self.engine.db.one(
            "SELECT v.*, u.name AS created_by_name, r.name AS reviewed_by_name FROM agent_versions v "
            "LEFT JOIN users u ON u.id = v.created_by LEFT JOIN users r ON r.id = v.reviewed_by "
            "WHERE v.agent_id = ? AND v.workspace_id = ? AND v.version = ?", (agent_id, ws_id, number)
        ) if number > 0 else None
        if row is None:
            raise NotFound("Version not found.")
        return row

    def _stored(self, ws_id: str, agent_id: str, version: int | None) -> Any:
        """The configuration document of one version as it is kept, or None when there is none to read."""
        if version is None:
            return None
        row = self.engine.db.one("SELECT config FROM agent_versions WHERE agent_id = ? AND workspace_id = ? AND "
                                 "version = ?", (agent_id, ws_id, version))
        try:
            return loads(row["config"], None) if row else None
        except ValueError:
            return None

    def _readable(self, ws_id: str, agent_id: str, version: int | None) -> tuple[dict[str, Any], AgentConfig]:
        """One version as it is kept and as it is read today, or ``Invalid`` when this Desk cannot read it."""
        stored = self._stored(ws_id, agent_id, version)
        try:
            return stored, AgentConfig.model_validate(stored)
        except ValidationError:
            raise Invalid("This version cannot be read by this Desk. Save the agent again.",
                          code="agent_unreadable") from None

    def _config(self, ws_id: str, agent_id: str, version: int | None) -> AgentConfig:
        return self._readable(ws_id, agent_id, version)[1]

    @staticmethod
    def _can(row: dict[str, Any], user_id: str, role: str) -> dict[str, bool]:
        editor = role_at_least(role, "editor")
        mine = editor and row["owner_id"] == user_id
        may_stop = editor and (row["owner_id"] == user_id or role_at_least(role, "admin"))
        state = row["state"]
        return {"edit": mine and state != ARCHIVED,
                "activate": mine and (state in (DRAFT, PAUSED) or (state == ACTIVE and
                                                                    row["active_version"] != row["current_version"])),
                "pause": may_stop and state == ACTIVE,
                "resume": mine and state == PAUSED,
                "archive": may_stop and state != ARCHIVED,
                "unarchive": mine and state == ARCHIVED,
                "delete": may_stop,
                "duplicate": editor,
                # taken out as a file by those who can make a copy of it here; a team is not (``get``)
                "export": editor,
                "run": mine and state == ACTIVE,
                # a run or a test that is under way is stopped by those who may pause the agent
                "stop": may_stop,
                # a test is the owner's own trial of the newest version; its report is read by those who oversee
                "test": mine and state != ARCHIVED,
                "tests": row["owner_id"] == user_id or role_at_least(role, "admin"),
                # what the audit log holds of the agent is read by the same people
                "history": row["owner_id"] == user_id or role_at_least(role, "admin")}

    @staticmethod
    def _summary(row: dict[str, Any], stored: Any, issues: list[dict[str, str]],
                 last_run: dict[str, Any] | None = None) -> dict[str, Any]:
        state = READY if row["state"] == DRAFT and not issues else row["state"]
        return {"id": row["id"], "name": row["name"], "description": row["description"], "state": state,
                "kind": TEAM if isinstance(stored, dict) and stored.get("team") else AGENT,
                "owner": {"id": row["owner_id"], "name": row.get("owner_name")},
                "current_version": row["current_version"], "active_version": row["active_version"],
                "pending_changes": row["state"] in (ACTIVE, PAUSED) and row["active_version"] != row["current_version"],
                "schedule": stored.get("schedule") if isinstance(stored, dict) else None,
                # when its timetable next starts it; nothing while it is not switched on
                "next_run_at": row.get("next_run_at") if row["state"] == ACTIVE else None,
                "last_run": last_run, "problems_count": len(issues),
                "created_at": row["created_at"], "updated_at": row["updated_at"]}

    def agents(self, workspace: dict[str, Any]) -> list[dict[str, Any]]:
        rows = self.engine.db.all(
            "SELECT a.*, u.name AS owner_name, v.config, w.next_run_at FROM agents a JOIN agent_versions v ON "
            "v.agent_id = a.id AND v.version = a.current_version LEFT JOIN users u ON u.id = a.owner_id LEFT JOIN "
            "workflows w ON w.id = a.workflow_id AND w.agent_id = a.id AND w.workspace_id = a.workspace_id "
            "WHERE a.workspace_id = ? ORDER BY a.name COLLATE NOCASE, a.created_at", (workspace["id"],))
        last = self._last_runs(workspace["id"]) if rows else {}
        live: dict[str, Live] = {}
        out = []
        for row in rows:
            try:
                stored = loads(row.pop("config"), None)
            except ValueError:
                stored = None
            if row["owner_id"] not in live:
                live[row["owner_id"]] = self.live(workspace, row["owner_id"])
            out.append(self._summary(row, stored, problems(stored, live[row["owner_id"]]), last.get(row["id"])))
        return out

    def get(self, workspace: dict[str, Any], agent_id: str, user_id: str, role: str) -> dict[str, Any]:
        row = self._row(workspace["id"], agent_id)
        stored = self._stored(workspace["id"], agent_id, row["current_version"])
        issues = problems(stored, self.live(workspace, row["owner_id"]))
        last = self._last_runs(workspace["id"], agent_id).get(agent_id)
        can = self._can(row, user_id, role)
        if isinstance(stored, dict) and stored.get("team"):
            can["test"] = False             # a team has no test of its own: each of its agents has
            can["export"] = False           # nor a file: its plan names agents of this workspace
        return self._summary(row, stored, issues, last) | {
            "config": stored, "problems": issues, "can": can, "in_teams": self.teams.naming(workspace["id"], agent_id),
            # the review of its newest version, where the workspace asks for a second person, and what stops it now
            "review": governance.review_of(self.engine, workspace["id"], row, user_id, role),
            "stopped": governance.stopped(self.engine, workspace["id"])}

    def versions(self, ws_id: str, agent_id: str, *, before: int | None = None,
                 limit: int = VERSIONS_PAGE) -> dict[str, Any]:
        """The history, newest first and without the documents, a page at a time: ``before`` is the number the
        previous page ended on."""
        row = self._row(ws_id, agent_id)
        limit = max(1, min(limit, VERSIONS_PAGE_MAX))
        rows = self.engine.db.all(
            "SELECT v.version, v.note, v.restored_from, v.created_by, u.name AS created_by_name, v.created_at, "
            "v.activated_at, v.activated_by, v.reviewed_by, v.reviewed_at, r.name AS reviewed_by_name "
            "FROM agent_versions v LEFT JOIN users u ON u.id = v.created_by LEFT JOIN users r ON r.id = v.reviewed_by "
            "WHERE v.agent_id = ? AND v.workspace_id = ? AND v.version < ? ORDER BY v.version DESC LIMIT ?",
            (agent_id, ws_id, before if before is not None else row["current_version"] + 1, limit + 1))
        more = len(rows) > limit
        page = rows[:limit]
        return {"versions": [self._version_out(v, row) for v in page], "total": row["current_version"],
                "next_before": page[-1]["version"] if more else None}

    @staticmethod
    def _version_out(v: dict[str, Any], agent: dict[str, Any]) -> dict[str, Any]:
        return {"version": v["version"], "note": v["note"], "restored_from": v["restored_from"],
                "created_by": {"id": v["created_by"], "name": v.get("created_by_name")}, "created_at": v["created_at"],
                "activated_at": v["activated_at"], "activated_by": v["activated_by"],
                # who read it as the second person, and when (governance.review); None where nobody has
                "reviewed": {"by": v.get("reviewed_by_name"), "at": v.get("reviewed_at")} if v.get("reviewed_by") else None,
                "current": v["version"] == agent["current_version"],
                "active": agent["state"] in (ACTIVE, PAUSED) and v["version"] == agent["active_version"]}

    def version(self, ws_id: str, agent_id: str, version: Any) -> dict[str, Any]:
        row = self._row(ws_id, agent_id)
        v = self._version_row(ws_id, agent_id, version)
        try:
            stored = loads(v["config"], None)
        except ValueError:
            stored = None
        return self._version_out(v, row) | {"config": stored}

    def compiled(self, workspace: dict[str, Any], agent_id: str) -> dict[str, Any]:
        """The workflow definition the newest version compiles to, with what still stops it being switched on."""
        row = self._row(workspace["id"], agent_id)
        config = self._config(workspace["id"], agent_id, row["current_version"])
        return {"version": row["current_version"], "definition": compile_agent(config).model_dump(mode="json"),
                "problems": problems(config.stored(), self.live(workspace, row["owner_id"]))}

    # -- who may --------------------------------------------------------------------------------------------
    @staticmethod
    def _editor(role: str) -> None:
        """Every change needs the editor role. The routes ask for it first; it is asked again here so that the rule
        does not depend on who calls the service."""
        if not role_at_least(role, "editor"):
            raise Forbidden("This needs the editor role or higher.")

    @classmethod
    def _must(cls, row: dict[str, Any], user_id: str, role: str, who: str) -> None:
        """The part of the rule that depends on the agent: whose it is."""
        cls._editor(role)
        if row["owner_id"] == user_id:
            return
        if who == OWNER_OR_ADMIN and role_at_least(role, "admin"):
            return
        raise Forbidden("Only the agent's owner can do this." if who == OWNER else
                        "Only the agent's owner or an admin can do this.", code="not_agent_owner")

    def _known_names(self, ws_id: str, config: AgentConfig) -> None:
        """A new document may only name what exists: an ability of this Desk, a skill of this workspace. Whether
        each can be used right now is a different question, answered by ``problems`` when it is switched on."""
        abilities = ability_tools(self.engine)
        skills = {s["name"] for s in list_skills(self.engine, ws_id)}
        issues = [{"field": "config.abilities", "code": "unknown_ability", "name": name,
                   "message": f"“{name}” is not an ability of this Desk."}
                  for name in config.abilities if name not in abilities]
        issues += [{"field": "config.knowledge", "code": "unknown_skill", "name": name,
                    "message": f"There is no skill called “{name}” in this workspace."}
                   for name in config.knowledge if name not in skills]
        if issues:
            raise Invalid("Some of what this agent names does not exist here.", code="agent_unknown_names",
                          details=issues)

    # -- writing --------------------------------------------------------------------------------------------
    def _audit(self, ws_id: str, user_id: str, action: str, agent_id: str, detail: dict[str, Any] | None = None) -> None:
        self.engine.audit(ws_id, user_id, action, agent_id, detail, resource_type="agent")

    def _insert(self, workspace: dict[str, Any], user_id: str, config: AgentConfig, note: str,
                detail: dict[str, Any] | None = None) -> str:
        agent_id, ts = new_id("ag_"), now()
        with self.engine.db.tx() as c:
            c.execute("INSERT INTO agents (id, workspace_id, owner_id, name, description, state, current_version, "
                      "active_version, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,1,NULL,?,?,?)",
                      (agent_id, workspace["id"], user_id, config.name, config.description, DRAFT, user_id, ts, ts))
            c.execute("INSERT INTO agent_versions (id, agent_id, workspace_id, version, config, note, restored_from, "
                      "created_by, created_at) VALUES (?,?,?,1,?,?,NULL,?,?)",
                      (new_id("agv_"), agent_id, workspace["id"], dumps(config.stored()), note, user_id, ts))
        self._audit(workspace["id"], user_id, "agent.create", agent_id, {"version": 1} | (detail or {}))
        return agent_id

    def create(self, workspace: dict[str, Any], user_id: str, role: str, config: AgentConfig,
               note: str = "") -> dict[str, Any]:
        self._editor(role)
        self._known_names(workspace["id"], config)
        return self.get(workspace, self._insert(workspace, user_id, config, note), user_id, role)

    def _new_version(self, ws_id: str, user_id: str, agent_id: str, stored: dict[str, Any], note: str, *,
                     restored_from: int | None, action: str) -> int | None:
        """Adds ``stored`` as the newest version and returns its number; None when it is what the newest already
        says, so saving the same thing twice does not grow the history."""
        ts = now()
        with self.engine.db.tx() as c:
            agent = c.execute("SELECT state, current_version FROM agents WHERE id = ? AND workspace_id = ?",
                              (agent_id, ws_id)).fetchone()
            if agent is None:
                raise NotFound("Agent not found.")
            if agent["state"] == ARCHIVED:
                raise Conflict("An archived agent cannot be changed. Take it out of the archive first.",
                               code="agent_archived")
            newest = c.execute("SELECT config FROM agent_versions WHERE agent_id = ? AND workspace_id = ? AND "
                               "version = ?", (agent_id, ws_id, agent["current_version"])).fetchone()
            if newest is not None and (newest["config"] == dumps(stored) or self._says_the_same(newest["config"], stored)):
                return None
            number = agent["current_version"] + 1
            c.execute("INSERT INTO agent_versions (id, agent_id, workspace_id, version, config, note, restored_from, "
                      "created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                      (new_id("agv_"), agent_id, ws_id, number, dumps(stored), note, restored_from, user_id, ts))
            c.execute("UPDATE agents SET name = ?, description = ?, current_version = ?, updated_at = ? WHERE id = ? "
                      "AND workspace_id = ?", (stored["name"], stored.get("description", ""), number, ts, agent_id, ws_id))
        self._audit(ws_id, user_id, action, agent_id,
                    {"version": number} | ({"restored_from": restored_from} if restored_from else {}))
        return number

    @staticmethod
    def _says_the_same(kept: str, stored: dict[str, Any]) -> bool:
        """Whether a version as it was kept says what ``stored`` says, read as this Desk reads it today. A version
        kept before a choice existed (what a timetable does with a time it could not start on) says what the
        choice's default says, so saving it again unchanged is still not a new version."""
        try:
            return AgentConfig.model_validate(loads(kept, None)).stored() == stored
        except (ValidationError, ValueError):
            return False

    def save(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str, config: AgentConfig,
             note: str = "") -> dict[str, Any]:
        row = self._row(workspace["id"], agent_id)
        self._must(row, user_id, role, OWNER)
        self._known_names(workspace["id"], config)
        self._new_version(workspace["id"], user_id, agent_id, config.stored(), note, restored_from=None,
                          action="agent.update")
        return self.get(workspace, agent_id, user_id, role)

    def restore(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str, version: Any) -> dict[str, Any]:
        row = self._row(workspace["id"], agent_id)
        self._must(row, user_id, role, OWNER)
        earlier = self._version_row(workspace["id"], agent_id, version)
        # the document is copied as it was kept, not written again from today's reading of it: restoring gives back
        # exactly the earlier version. It must still be one this Desk can read.
        stored, _ = self._readable(workspace["id"], agent_id, earlier["version"])
        self._new_version(workspace["id"], user_id, agent_id, stored, "", restored_from=earlier["version"],
                          action="agent.restore")
        return self.get(workspace, agent_id, user_id, role)

    def duplicate(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str,
                  name: str | None = None) -> dict[str, Any]:
        """A copy of the newest version as a new draft that belongs to the person who asked. Nothing else comes
        with it: not the owner, not the state, not the history, not what was switched on."""
        self._editor(role)
        row = self._row(workspace["id"], agent_id)
        source = self._config(workspace["id"], agent_id, row["current_version"]).stored()
        # a name that is given is checked as any name is; without one the copy says that it is a copy
        source["name"] = source["name"][: NAME_CHARS - len(COPY_SUFFIX)] + COPY_SUFFIX if name is None else name
        try:
            config = AgentConfig.model_validate(source)
        except ValidationError as exc:
            raise Invalid("That name cannot be used.", code="invalid", details=[
                {"field": ".".join(str(p) for p in err["loc"]), "message": err["msg"]}
                for err in exc.errors(include_url=False)]) from exc
        return self.get(workspace, self._insert(workspace, user_id, config, "", {"copied_from": agent_id}),
                        user_id, role)

    # -- what a workspace decides for all of its agents (``governance``) ------------------------------------------
    def stopped(self, ws_id: str) -> str | None:
        """Why no agent of this workspace may run now, or None."""
        return governance.stopped(self.engine, ws_id)

    def review_version(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str, version: Any) -> dict[str, Any]:
        """An admin who is not the agent's owner says they have read this version."""
        row = self._row(workspace["id"], agent_id)
        found = self._version_row(workspace["id"], agent_id, version)
        governance.review(self.engine, workspace["id"], row, user_id, role, found["version"])
        return self.get(workspace, agent_id, user_id, role)

    def history(self, ws_id: str, agent_id: str, user_id: str, role: str, *, before: float | None = None,
                limit: int = governance.HISTORY_PAGE) -> dict[str, Any]:
        """What the audit log holds about this agent, for those who oversee it."""
        row = self._row(ws_id, agent_id)
        if not self._oversees(row, user_id, role):
            raise Forbidden("Only the agent's owner or an admin reads its history.", code="not_agent_owner")
        return governance.history(self.engine, ws_id, agent_id, before=before, limit=limit)

    def permissions(self, workspace: dict[str, Any], agent_id: str, user_id: str, role: str, lang: str | None) -> dict[str, Any]:
        """What this agent may do as things stand now, in one place: who it works as, each ability it was given and
        whether that ability can be used at this moment, what it is told, who hears, who decides what it asks for,
        the limits it runs under and what stops it. It is worked out from the version that is switched on, or from
        the newest one where none is, and from the workspace as it is: nothing here is kept, so nothing here can
        say something that stopped being true."""
        ws_id = workspace["id"]
        row = self._row(ws_id, agent_id)
        running = row["state"] in (ACTIVE, PAUSED) and row["active_version"] is not None
        version = row["active_version"] if running else row["current_version"]
        config = self._config(ws_id, agent_id, version)
        live = self.live(workspace, row["owner_id"])
        tools = ability_tools(self.engine)
        owner = self.engine.db.one("SELECT u.name, m.role FROM users u LEFT JOIN members m ON m.user_id = u.id AND "
                                   "m.workspace_id = ? WHERE u.id = ?", (ws_id, row["owner_id"])) or {}
        given = []
        for name in config.abilities:
            tool = tools.get(name)
            given.append({"id": name, "title": abilities_title(name, lang), "kind": abilities_kind(tool) if tool else None,
                          "state": live.abilities.get(name, "unknown_ability"),
                          "needs_approval": bool(tool and tool.needs_approval()),
                          "sends_out": bool(tool and tool_sends_out(tool))})
        return {
            "version": version, "of": "active" if running else "newest",
            "runs_as": {"id": row["owner_id"], "name": owner.get("name"), "role": owner.get("role"), "can_act": live.owner_acts},
            "abilities": given,
            "knowledge": [{"name": name, "on": name in live.skills} for name in config.knowledge],
            "memory": None if config.team is not None else config.memory.model_dump(mode="json"),
            "hears": {"recipients": config.output.recipients, "channels": list(config.output.channels),
                      "read_first": bool(config.review.before_delivery)},
            "decides": "another_admin" if governance.second_person(self.engine, ws_id) else "owner_or_admin",
            "limits": {"steps_a_turn": MAX_STEPS, "run_seconds": self.run_seconds(REAL), "test_seconds": self.run_seconds(TEST),
                       "team": config.team.limits.model_dump(mode="json") if config.team is not None else None},
            # what holds it back now: it is not switched on, an admin stopped the workspace's agents, the operator stopped all
            "stops": {"agent": row["state"] != ACTIVE, "workspace": bool(governance.row(self.engine, ws_id)["stopped"]),
                      "server": bool(self.engine.settings.agents_stopped)},
            "review": governance.review_of(self.engine, ws_id, row, user_id, role)}

    # -- an agent as a file ---------------------------------------------------------------------------------
    def export(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str) -> dict[str, Any]:
        """The newest version of an agent as a file (``portable.py``), what the file is called, and what of the
        agent it does not carry. For those who can make a copy of the agent here. Written to the audit record
        with the file's fingerprint and none of its words."""
        self._editor(role)
        row = self._row(workspace["id"], agent_id)
        config = self._config(workspace["id"], agent_id, row["current_version"])
        document, left = portable.as_file(config)
        self._audit(workspace["id"], user_id, "agent.export", agent_id,
                    {"version": row["current_version"], "sha256": portable.digest(document)})
        return {"file": document, "name": portable.file_name(config.name), "left_out": left}

    def from_file(self, workspace: dict[str, Any], user_id: str, role: str, document: Any,
                  lang: str | None = None) -> dict[str, Any]:
        """A file as a draft for this person (``portable.draft``). Nothing is saved and no agent exists yet; that a
        file was read is written to the audit record, with its fingerprint and none of its words."""
        self._editor(role)
        out = portable.draft(self.engine, workspace, user_id, document, lang)
        self.engine.audit(workspace["id"], user_id, "agent.file_read", None,
                          {"sha256": portable.digest(document), "questions": [q["code"] for q in out["questions"]]},
                          resource_type="agent")
        return out

    def _switch_on_checks(self, workspace: dict[str, Any], row: dict[str, Any],
                          version: int | None) -> tuple[AgentConfig, WorkflowDef]:
        config = self._config(workspace["id"], row["id"], version)
        issues = problems(config.stored(), self.live(workspace, row["owner_id"]))
        if issues:
            raise Invalid("Finish the agent before you switch it on: " + " ".join(i["message"] for i in issues[:5]),
                          code="agent_incomplete", details=issues)
        governance.must_be_reviewed(self.engine, workspace["id"], row, version)
        return config, compile_agent(config)

    def _anchor_on(self, c: Any, workspace: dict[str, Any], row: dict[str, Any], config: AgentConfig,
                   compiled: WorkflowDef, ts: float) -> None:
        """The agent's own row in ``workflows``, switched on: what the engine schedules and runs. It is written in
        the same transaction as the agent's state, and its creator is the agent's owner, because the engine runs a
        workflow as its creator."""
        ws_id, definition = workspace["id"], compiled.model_dump(mode="json")
        next_run = self.engine.workflows.next_run(definition, workspace)
        if row["workflow_id"] and c.execute(
                "UPDATE workflows SET name = ?, description = ?, definition = ?, enabled = 1, next_run_at = ?, "
                "created_by = ?, updated_at = ? WHERE id = ? AND workspace_id = ? AND agent_id = ?",
                (config.name, config.description, dumps(definition), next_run, row["owner_id"], ts, row["workflow_id"],
                 ws_id, row["id"])).rowcount:
            return
        wf_id = new_id("wf_")
        c.execute("INSERT INTO workflows (id, workspace_id, name, description, definition, enabled, next_run_at, "
                  "created_by, created_at, updated_at, agent_id) VALUES (?,?,?,?,?,1,?,?,?,?,?)",
                  (wf_id, ws_id, config.name, config.description, dumps(definition), next_run, row["owner_id"], ts, ts,
                   row["id"]))
        c.execute("UPDATE agents SET workflow_id = ? WHERE id = ? AND workspace_id = ?", (wf_id, row["id"], ws_id))

    @staticmethod
    def _anchor_off(c: Any, ws_id: str, agent_id: str, ts: float) -> None:
        """Nothing schedules or starts the agent any more. Its row stays, because its runs hang on it. A try that
        was waiting for its time is not made."""
        c.execute("UPDATE workflows SET enabled = 0, next_run_at = NULL, updated_at = ? WHERE workspace_id = ? AND "
                  "agent_id = ?", (ts, ws_id, agent_id))
        c.execute("UPDATE workflow_runs SET status = ?, reason = ?, error = ?, finished_at = ? WHERE workspace_id = ? "
                  "AND agent_id = ? AND status = ? AND finished_at IS NULL",
                  (SKIPPED, schedule.NOT_ACTIVE, schedule.WORDS[schedule.NOT_ACTIVE], ts, ws_id, agent_id, SCHEDULED))

    def activate(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str) -> dict[str, Any]:
        """The owner switches on the newest version. It is checked against the workspace as it is now, and it must
        compile to steps the workflow engine accepts."""
        ws_id = workspace["id"]
        row = self._row(ws_id, agent_id)
        self._must(row, user_id, role, OWNER)
        if row["state"] == ARCHIVED:
            raise Conflict("An archived agent cannot be switched on. Take it out of the archive first.",
                           code="agent_archived")
        number = row["current_version"]
        if row["state"] == ACTIVE and row["active_version"] == number:
            return self.get(workspace, agent_id, user_id, role)          # already on, with this version
        config, compiled = self._switch_on_checks(workspace, row, number)
        ts = now()
        with self.engine.db.tx() as c:
            # the version that was checked is the one switched on: a save that landed in between is not
            done = c.execute("UPDATE agents SET state = ?, active_version = ?, updated_at = ? WHERE id = ? AND "
                             "workspace_id = ? AND current_version = ? AND state != ?",
                             (ACTIVE, number, ts, agent_id, ws_id, number, ARCHIVED)).rowcount
            if not done:
                raise Conflict("The agent was changed while it was being switched on. Read it again and try again.",
                               code="agent_changed")
            self._anchor_on(c, workspace, row, config, compiled, ts)
            c.execute("UPDATE agent_versions SET activated_at = ?, activated_by = ? WHERE agent_id = ? AND "
                      "workspace_id = ? AND version = ? AND activated_at IS NULL", (ts, user_id, agent_id, ws_id, number))
        self._audit(ws_id, user_id, "agent.activate", agent_id, {"version": number, "from": row["state"]})
        return self.get(workspace, agent_id, user_id, role)

    def pause(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str) -> dict[str, Any]:
        ws_id = workspace["id"]
        row = self._row(ws_id, agent_id)
        self._must(row, user_id, role, OWNER_OR_ADMIN)
        ts = now()
        with self.engine.db.tx() as c:
            if not c.execute("UPDATE agents SET state = ?, updated_at = ? WHERE id = ? AND workspace_id = ? AND "
                             "state = ?", (PAUSED, ts, agent_id, ws_id, ACTIVE)).rowcount:
                raise Conflict("Only an agent that is switched on can be paused.", code="agent_not_active")
            self._anchor_off(c, ws_id, agent_id, ts)
        self._audit(ws_id, user_id, "agent.pause", agent_id, {"version": row["active_version"]})
        return self.get(workspace, agent_id, user_id, role)

    def resume(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str) -> dict[str, Any]:
        """Back on with the version that was on. It is checked again: the workspace may have changed meanwhile."""
        ws_id = workspace["id"]
        row = self._row(ws_id, agent_id)
        self._must(row, user_id, role, OWNER)
        if row["state"] != PAUSED or row["active_version"] is None:
            raise Conflict("Only a paused agent can be resumed.", code="agent_not_paused")
        config, compiled = self._switch_on_checks(workspace, row, row["active_version"])
        ts = now()
        with self.engine.db.tx() as c:
            if not c.execute("UPDATE agents SET state = ?, updated_at = ? WHERE id = ? AND workspace_id = ? AND "
                             "state = ? AND active_version = ?",
                             (ACTIVE, ts, agent_id, ws_id, PAUSED, row["active_version"])).rowcount:
                raise Conflict("The agent was changed while it was being resumed. Read it again and try again.",
                               code="agent_changed")
            self._anchor_on(c, workspace, row, config, compiled, ts)
        self._audit(ws_id, user_id, "agent.resume", agent_id, {"version": row["active_version"]})
        return self.get(workspace, agent_id, user_id, role)

    def archive(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str) -> dict[str, Any]:
        ws_id = workspace["id"]
        row = self._row(ws_id, agent_id)
        self._must(row, user_id, role, OWNER_OR_ADMIN)
        ts = now()
        with self.engine.db.tx() as c:
            if not c.execute("UPDATE agents SET state = ?, updated_at = ? WHERE id = ? AND workspace_id = ? AND "
                             "state != ?", (ARCHIVED, ts, agent_id, ws_id, ARCHIVED)).rowcount:
                raise Conflict("This agent is already in the archive.", code="agent_archived")
            self._anchor_off(c, ws_id, agent_id, ts)
        self._audit(ws_id, user_id, "agent.archive", agent_id, {"from": row["state"]})
        return self.get(workspace, agent_id, user_id, role)

    def unarchive(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str) -> dict[str, Any]:
        """Out of the archive as a draft. It is not switched on again by this: that stays its owner's own act."""
        ws_id = workspace["id"]
        row = self._row(ws_id, agent_id)
        self._must(row, user_id, role, OWNER)
        if not self.engine.db.execute("UPDATE agents SET state = ?, active_version = NULL, updated_at = ? WHERE id = ? "
                                      "AND workspace_id = ? AND state = ?", (DRAFT, now(), agent_id, ws_id, ARCHIVED)):
            raise Conflict("This agent is not in the archive.", code="agent_not_archived")
        self._audit(ws_id, user_id, "agent.unarchive", agent_id)
        return self.get(workspace, agent_id, user_id, role)

    def delete(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str) -> None:
        """Removes the agent and its versions. Its runs stay for as long as the workspace keeps runs (``retention``),
        and so does what the audit log says about it.

        A run hangs on a row of ``workflows`` and is deleted with it, so an agent that has run keeps that row:
        switched off, emptied of the agent's words, and still not reachable as a workflow. A run that is under way
        stops at its next step (``stop_reason``)."""
        ws_id = workspace["id"]
        row = self._row(ws_id, agent_id)
        self._must(row, user_id, role, OWNER_OR_ADMIN)
        ts = now()
        with self.engine.db.tx() as c:
            versions = c.execute("SELECT COUNT(*) FROM agent_versions WHERE agent_id = ? AND workspace_id = ?",
                                 (agent_id, ws_id)).fetchone()[0]
            # its tests go with it: they are scratch work, and nothing would serve them once the agent is gone.
            # One that is under way is left to stop by itself at its next step, like a run.
            for t in c.execute(f"SELECT id FROM workflow_runs WHERE agent_id = ? AND workspace_id = ? AND mode = ? "  # noqa: S608
                               f"AND status NOT IN ({', '.join('?' for _ in UNDER_WAY)})",
                               (agent_id, ws_id, TEST, *UNDER_WAY)).fetchall():
                self._forget_test(c, ws_id, t["id"])
            runs = c.execute("SELECT COUNT(*) FROM workflow_runs WHERE agent_id = ? AND workspace_id = ?",
                             (agent_id, ws_id)).fetchone()[0]
            if not c.execute("DELETE FROM agents WHERE id = ? AND workspace_id = ?", (agent_id, ws_id)).rowcount:
                raise NotFound("Agent not found.")
            working.forget_all_of(c, ws_id, agent_id)       # what anybody had typed and not saved goes with it
            if runs:
                c.execute("UPDATE workflows SET enabled = 0, next_run_at = NULL, description = '', definition = ?, "
                          "updated_at = ? WHERE workspace_id = ? AND agent_id = ?",
                          (dumps(DELETED_DEFINITION), ts, ws_id, agent_id))
            else:
                c.execute("DELETE FROM workflows WHERE workspace_id = ? AND agent_id = ?", (ws_id, agent_id))
        self._audit(ws_id, user_id, "agent.delete", agent_id, {"name": row["name"], "state": row["state"],
                                                               "versions": versions, "runs_kept": runs})

    # -- running ------------------------------------------------------------------------------------------
    def run_header(self, workspace: dict[str, Any], agent_id: str | None, mode: str = REAL,
                   trigger: dict[str, Any] | None = None) -> dict[str, Any]:
        """What a run of this agent starts with: the agent, the version, and the definition compiled from that
        version as it is kept. The agent's row in ``workflows`` is where the engine finds the agent; it is not
        where a run takes its steps from.

        A test starts with the newest version saved, switched on or not, and with one step of it: the one in which
        the agent does the work. The steps that have a person read the result and that deliver it are left out, so
        a test asks nobody and tells nobody. It stands on the day its data ends."""
        ws_id = workspace["id"]
        row = self.engine.db.one("SELECT * FROM agents WHERE id = ? AND workspace_id = ?", (agent_id, ws_id))
        if row is None:
            raise Conflict("This agent was deleted.", code="agent_deleted")
        # nothing begins during a stop: a run by hand, a time of a timetable, a try, a test, a team, a step of a plan
        governance.refuse_while_stopped(self.engine, ws_id)
        if mode == TEST:
            test = (trigger or {}).get("test") or {}
            steps = compile_agent(self._config(ws_id, row["id"], row["current_version"])).model_dump(mode="json")["steps"]
            work = [dict(s) for s in steps if s["id"] == WORK]
            if test.get("from"):
                work[0]["prompt"] += "\n\n" + PERIOD.format(first=test["from"], last=test["to"])
            return {"agent_id": row["id"], "agent_version": row["current_version"], "mode": TEST,
                    "definition": {"trigger": {"type": "manual"}, "steps": work}, "today": test.get("today")}
        if row["state"] != ACTIVE or row["active_version"] is None:
            raise Conflict("This agent is not switched on.", code="agent_not_active")
        config = self._config(ws_id, row["id"], row["active_version"])
        step_of = trigger if (trigger or {}).get("type") == "team" else None
        if config.team is not None:
            if step_of is not None:
                return self._own_step(workspace, row, step_of, mode)
            # a team runs only while every step of its plan could run: the same question as at switching on,
            # asked of the workspace as it is now
            wrong = self.teams.problems(ws_id, row["owner_id"], config.team, self.live(workspace, row["owner_id"]).abilities)
            if wrong and all(p["code"] == "not_available" for p in wrong):
                # what a step reads is gone: said as for an agent, so that a time of the timetable is passed over
                # with the same reason and its owner is told once
                raise Conflict("This team cannot run now. What these steps read or connect to is missing: "
                               + ", ".join(p["name"] for p in wrong[:10]) + ".", code="agent_missing_data", details=wrong)
            if wrong:
                raise Conflict("This team cannot run now. " + " ".join(p["message"] for p in wrong[:3]),
                               code="team_not_ready", details=wrong)
        # An agent runs only while what its abilities work on is there. One of them that has nothing to work with
        # now (the ledger was removed, a connection was taken away) is not offered to the model at all, so the run
        # could only end in a model's account of why it did nothing. The engine says it instead, and nothing starts:
        # a time of the timetable is passed over with these words, and a person who starts it by hand is told.
        missing = [p for p in problems(config.stored(), self.live(workspace, row["owner_id"])) if p["code"] == "not_available"]
        if missing:
            raise Conflict("This agent cannot run now. What these abilities read or connect to is missing: "
                           + ", ".join(p["name"] for p in missing[:10]) + ".", code="agent_missing_data", details=missing)
        # "today" in what the agent is asked is the workspace's day, the same day the assistant is told in its own
        # instructions; the engine's default is the day in UTC, which is another day for part of every night
        definition = compile_agent(config).model_dump(mode="json")
        header = {"agent_id": row["id"], "agent_version": row["active_version"], "mode": mode,
                  "today": self._today(workspace).isoformat()}
        if step_of is not None:
            # A step of a team's plan: the agent does its own work and nothing else. What it produces is the
            # team's to put into its report, so the agent's own reading and delivery are not part of this run.
            # What the steps before it produced is added to what it is asked, as data: the place for it is
            # written here, and the engine fills it in once, when the step starts, from the run's own context.
            # What is filled in is not read again for placeholders, so none in another agent's words is followed.
            work = [dict(step) for step in definition["steps"] if step["id"] == WORK]
            if step_of.get("handed"):
                work[0]["prompt"] += "\n\n" + teams.HANDED_HERE
            return header | {"definition": {"trigger": {"type": "manual"}, "steps": work},
                             "team_run_id": step_of.get("team_run_id"), "team_step": step_of.get("step")}
        return header | {"definition": definition}

    def _own_step(self, workspace: dict[str, Any], row: dict[str, Any], step_of: dict[str, Any], mode: str) -> dict[str, Any]:
        """What a step of a team's plan that the Desk does by itself starts with: a run of the team with one step.

        The step is read from the plan the team's run started with, by its id, and from nothing the caller hands
        over: one call of the ability it names, with the arguments its data source has and no others; or one
        telling of people, of a sentence the plan holds or of the communication a person approved. A run that is
        not this team's own, or a step that is not of these kinds, is refused: a team is not a step of a team.

        This is the last door before such a step does anything, so what must be true is asked here again, of the
        team's run as it stands: a communication is sent only if it was approved in this run, as it was approved;
        and a step that makes or changes something starts only if a person read or approved before it in this run
        (``teams.may_start``). Whoever asks for the step to start decides neither."""
        ws_id = workspace["id"]
        parent = self.engine.db.one("SELECT * FROM workflow_runs WHERE id = ? AND workspace_id = ?",
                                    (step_of.get("team_run_id"), ws_id))
        if parent is None or parent["agent_id"] != row["id"] or parent["finished_at"] is not None:
            raise Conflict("A team is not a step of a team.", code="team_in_team")
        config = self._config(ws_id, row["id"], parent["agent_version"])
        step = next((s for s in (config.team.steps if config.team is not None else []) if s.id == step_of.get("step")), None)
        call = self.teams.called(step) if step is not None else None
        work = None
        # where a person must have agreed first, that is asked here of the team's run as it stands
        refused = self.teams.may_start(parent, step) if step is not None else None
        if refused:
            raise Conflict(refused, code="team_not_approved")
        if step is not None and call is not None:
            if call[0] not in self.teams.direct():
                raise Conflict(f"“{call[0]}” cannot be a step by itself.", code="team_ability_not_direct")
            steps = [{"id": WORK, "type": "tool", "name": self.teams.title(step)[:120], "tool": call[0],
                      "arguments": call[1], "retries": step.retries}]
        elif step is not None and step.kind in TELLING_KINDS:
            # A communication is what a person approved, as it was read, with what the check of its figures
            # found; a notification is the sentence its plan holds. Either is written into the run as the result
            # its one step delivers, to members of the workspace only.
            sends = step.kind == "message"
            content, found = self.teams.approved_content(parent, step) if sends else (step.text, None)
            work = {"output": content, "checked": True,
                    "figures": found if sends else {"in_result": 0, "not_traced": [], "not_traced_count": 0}}
            steps = [{"id": DELIVER, "type": "notify", "name": self.teams.title(step)[:120], "recipients": step.to,
                      "channels": list(config.output.channels) if sends else ["in_app"], "message": DELIVER_MESSAGE,
                      "retries": step.retries}]
        else:
            raise Conflict("A team is not a step of a team.", code="team_in_team")
        return {"agent_id": row["id"], "agent_version": parent["agent_version"], "mode": mode,
                "today": self._today(workspace).isoformat(), "definition": {"trigger": {"type": "manual"}, "steps": steps},
                "team_run_id": step_of.get("team_run_id"), "team_step": step.id, "work": work}

    def scope_for(self, run: dict[str, Any]) -> AgentScope:
        """What this run may call: the abilities of the version it started with, as long as each is still an
        ability of this Desk and the workspace's admin has not switched it off. A team has no list of its own:
        what a run of it may call by itself is what the steps of its plan name. A version that cannot be read
        allows nothing."""
        ws_id = run["workspace_id"]
        try:
            config = self._config(ws_id, run["agent_id"], run["agent_version"])
        except Invalid:
            return AgentScope.nothing()
        known, off = ability_tools(self.engine), switched_off(self.engine, ws_id)
        named = self.teams.allowed(config.team) if config.team is not None else config.abilities
        return AgentScope(run["agent_id"], run["agent_version"],
                          frozenset(n for n in named if n in known and n not in off),
                          TEST if run.get("mode") == TEST else REAL, run.get("team_run_id") or None)

    def narrowed(self, ws_id: str, scope: AgentScope) -> AgentScope:
        """A scope taken from a run's stored state, less what has been switched off since it was stored."""
        known, off = ability_tools(self.engine), switched_off(self.engine, ws_id)
        return AgentScope(scope.agent_id, scope.agent_version,
                          frozenset(n for n in scope.allow if n in known and n not in off), scope.mode, scope.team_run)

    def stop_cause(self, ws_id: str, agent_id: str | None, mode: str = REAL, *,
                   team_run: str | None = None) -> tuple[str, str] | None:
        """Why a run of this agent may go no further, as a code and a sentence, or None. Asked before every step,
        before the assistant does anything in a turn and before a decision on the run is acted on, so pausing an
        agent stops what it has under way and not only what it would start.

        The owner is asked about each time too. A run acts as that person; when that person is disabled, removed
        from the workspace or made a viewer, there is nobody for it to act as, and reading with the role of
        somebody who has left is not something a run goes on doing until it happens to end."""
        row = self.engine.db.one("SELECT state, owner_id FROM agents WHERE id = ? AND workspace_id = ?",
                                 (agent_id, ws_id))
        if row is None:
            return schedule.DELETED, schedule.WORDS[schedule.DELETED]
        halted = governance.stopped(self.engine, ws_id)
        if halted:
            # the workspace's stop or the operator's: asked here, so that it is asked before every step, before
            # every turn of the assistant and before a decision is acted on, whatever the run is
            return halted, schedule.WORDS[halted]
        if mode == REAL and row["state"] != ACTIVE:
            what = {PAUSED: "paused", ARCHIVED: "put in the archive"}.get(row["state"], "switched off")
            return schedule.NOT_ACTIVE, f"This agent was {what}, so its run stopped."
        if not self.engine.workflows._may_act(ws_id, row["owner_id"]):  # noqa: SLF001 -- the engine's rule for who a run acts as
            return schedule.OWNER, schedule.WORDS[schedule.OWNER]
        if team_run:
            # a step of a team's plan goes no further once the team's run has ended or reached a limit of its plan
            return self.teams.child_stop_cause(ws_id, team_run)
        return None

    def stop_reason(self, ws_id: str, agent_id: str | None, mode: str = REAL, *, team_run: str | None = None) -> str | None:
        """The sentence of ``stop_cause``, for the assistant's loop, which only needs the words."""
        cause = self.stop_cause(ws_id, agent_id, mode, team_run=team_run)
        return cause[1] if cause else None

    def run_now(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str) -> dict[str, Any]:
        """The owner starts a run by hand. The agent must be switched on: what runs is what was switched on."""
        ws_id = workspace["id"]
        row = self._row(ws_id, agent_id)
        self._must(row, user_id, role, OWNER)
        if row["state"] != ACTIVE or not row["workflow_id"]:
            raise Conflict("Switch the agent on before you run it.", code="agent_not_active")
        wf = self.engine.workflows.get(ws_id, row["workflow_id"], agents=True)
        return {"run_id": self.engine.workflows.start(workspace, wf, {"type": "manual"}, user_id)}

    # -- the timetable --------------------------------------------------------------------------------------
    # The rules are in ``schedule``. These are the doors the workflow engine and the routes come through.
    async def out_of_time(self, ts: float) -> None:
        await governance.held(self.engine, ts)  # the operator's stop, for what was under way when the server came up
        await schedule.out_of_time(self.engine, ts)
        await review.sweep(self.engine, ts)     # approvals nobody decided in time, and those that no longer stand

    async def tries(self, ts: float) -> None:
        await schedule.tries(self.engine, ts)

    async def old_runs(self, ts: float) -> None:
        await retention.sweep(self.engine, ts)

    def due(self, workspace: dict[str, Any], wf: dict[str, Any], ts: float) -> None:
        schedule.due(self.engine, workspace, wf, ts)

    def admit(self, values: dict[str, Any], *, waiting: str | None = None,
              advance: tuple[str, float | None] | None = None) -> None:
        schedule.admit(self.engine, values, waiting=waiting, advance=advance)

    def run_seconds(self, mode: str) -> int:
        return schedule.run_seconds(self.engine, mode)

    def retry_plan(self, run: dict[str, Any], status: str, code: str | None) -> dict[str, Any] | None:
        return schedule.retry_plan(self.engine, run, status, code)

    @staticmethod
    def plan_retry(c: Any, run: dict[str, Any], plan: dict[str, Any], ts: float) -> None:
        """Writes the try that waits for its time, inside the transaction that ends the try before it."""
        values = schedule.retry_row(run, plan, ts)
        cols = list(values)
        c.execute(f"INSERT INTO workflow_runs ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",  # noqa: S608
                  [values[k] for k in cols])

    def missed_rule(self, ws_id: str, agent_id: str, version: int | None) -> str:
        """What this version's timetable does with a time it could not start on: ``run`` or ``skip``."""
        try:
            config = self._config(ws_id, agent_id, version)
        except Invalid:
            return schedule.RUN          # a version that cannot be read does not start at all; the start says so
        return config.schedule.missed if isinstance(config.schedule, Timetable) else schedule.RUN

    def owner_gone(self, ws_id: str, user_id: str) -> int:
        """A member was removed from the workspace or made a viewer. What their agents have under way stops now,
        and a try that was waiting for its time is not made: a run acts as its owner, and there is no longer
        anybody for these to act as. (An account that is disabled is met at the run's next step, and at the next
        time of the timetable: ``stop_cause``.) Returns how many runs were stopped."""
        marks = ", ".join("?" for _ in UNDER_WAY)
        rows = self.engine.db.all(
            f"SELECT r.* FROM workflow_runs r JOIN agents a ON a.id = r.agent_id AND a.workspace_id = r.workspace_id "  # noqa: S608
            f"WHERE r.workspace_id = ? AND a.owner_id = ? AND r.finished_at IS NULL AND r.status IN ({marks}, ?)",
            (ws_id, user_id, *UNDER_WAY, SCHEDULED))
        stopped = 0
        for run in rows:
            if run["status"] == SCHEDULED:
                if self.engine.db.execute(
                        "UPDATE workflow_runs SET status = ?, reason = ?, error = ?, finished_at = ? WHERE id = ? AND "
                        "status = ?", (SKIPPED, schedule.OWNER, schedule.WORDS[schedule.OWNER], now(), run["id"], SCHEDULED)):
                    self.engine.audit(ws_id, None, "agent.run.skipped", run["agent_id"],
                                      {"run_id": run["id"], "slot": run["slot"], "reason": schedule.OWNER,
                                       "attempt": run["attempt"]}, resource_type="agent")
            elif schedule.halt(self.engine, run, "stopped", schedule.OWNER, schedule.WORDS[schedule.OWNER]):
                stopped += 1
        return stopped

    def _stop(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str, run_id: str,
              mode: str, *, own: bool = False) -> dict[str, Any]:
        """A person stops a run or a test that is under way, or a try that is waiting for its time. Those who may
        pause the agent may: its owner and the workspace's admins. With ``own``, the one who started it stops it
        and nobody else's (an embedded integration, its own test)."""
        ws_id = workspace["id"]
        agent = self._row(ws_id, agent_id)
        if not own:
            self._must(agent, user_id, role, OWNER_OR_ADMIN)
        run = self.engine.db.one("SELECT * FROM workflow_runs WHERE id = ? AND workspace_id = ? AND agent_id = ? AND "
                                 "mode = ?", (run_id, ws_id, agent_id, mode))
        what = "test" if mode == TEST else "run"
        if run is not None and own and run["started_by"] != user_id:
            run = None
        if run is None:
            raise NotFound("Test not found." if mode == TEST else "Run not found.")
        if run["status"] == SCHEDULED:
            # a try that has not started: there is nothing to interrupt, the row is closed
            if not self.engine.db.execute(
                    "UPDATE workflow_runs SET status = ?, reason = ?, error = ?, finished_at = ? WHERE id = ? AND "
                    "status = ?", (SKIPPED, schedule.CANCELLED, schedule.WORDS[schedule.CANCELLED], now(), run_id,
                                   SCHEDULED)):
                raise Conflict(f"This {what} has already ended.", code="run_ended")
        elif run["status"] not in UNDER_WAY:
            raise Conflict(f"This {what} has already ended.", code="run_ended")
        elif run["status"] == "running" or schedule.executing(self.engine, run):
            # delivering its result, or carrying out what a person approved: a moment that is not cut in half
            raise Conflict(f"This {what} is in the middle of a step that cannot be interrupted. Try again in a moment.",
                           code="run_busy")
        elif not schedule.halt(self.engine, run, "stopped", schedule.CANCELLED, schedule.WORDS[schedule.CANCELLED]):
            raise Conflict(f"This {what} has already ended.", code="run_ended")
        # the mode is what keeps a test's entry from an outgoing webhook (``webhooks.of_a_test``)
        self._audit(ws_id, user_id, "agent.test.stop" if mode == TEST else "agent.run.stop", agent_id,
                    {"run_id": run_id, "was": run["status"], "mode": mode})
        if mode == REAL and user_id != agent["owner_id"]:
            who = self.engine.db.one("SELECT name FROM users WHERE id = ?", (user_id,))
            self.engine.notify(ws_id, agent["owner_id"], "workflow",
                               f"{(who or {}).get('name') or 'An admin'} stopped a run of agent '{agent['name']}'.",
                               f"/agents/{agent_id}?run={run_id}")
        return {"id": run_id, "status": self.engine.db.scalar("SELECT status FROM workflow_runs WHERE id = ?", (run_id,))}

    def stop_run(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str, run_id: str) -> dict[str, Any]:
        return self._stop(workspace, user_id, role, agent_id, run_id, REAL)

    def stop_test(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str, run_id: str) -> dict[str, Any]:
        return self._stop(workspace, user_id, role, agent_id, run_id, TEST)

    def stop_integration_test(self, workspace: dict[str, Any], service_user_id: str, agent_id: str,
                              run_id: str) -> dict[str, Any]:
        """An embedded integration stops a test it started, and no other."""
        return self._stop(workspace, service_user_id, "viewer", agent_id, run_id, TEST, own=True)

    def keep_run(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str, run_id: str, keep: bool) -> dict[str, Any]:
        """A person marks a run to keep, or takes the mark away. A run that is marked is not deleted for its age
        (``retention``). Those who may stop a run may: the agent's owner and the workspace's admins."""
        ws_id = workspace["id"]
        self._must(self._row(ws_id, agent_id), user_id, role, OWNER_OR_ADMIN)
        with self.engine.db.tx() as c:
            run = c.execute("SELECT kept_at FROM workflow_runs WHERE id = ? AND workspace_id = ? AND agent_id = ? AND mode = ?",
                            (run_id, ws_id, agent_id, REAL)).fetchone()
            if run is None:
                raise NotFound("Run not found.")
            changed = (run["kept_at"] is not None) != keep
            if changed:
                c.execute("UPDATE workflow_runs SET kept_at = ?, kept_by = ? WHERE id = ? AND workspace_id = ?",
                          (now() if keep else None, user_id if keep else None, run_id, ws_id))
        if changed:
            self._audit(ws_id, user_id, "agent.run.keep" if keep else "agent.run.unkeep", agent_id, {"run_id": run_id})
        return {"id": run_id, "kept": keep}

    # -- an approval an agent asked for (review.py) ---------------------------------------------------------
    # The approval is a row of ``desk_engine.approvals`` and is decided through its one route. These are the doors
    # the engine comes through when one is asked for, decided or used, and those the Studio's own pages read from.
    def asked(self, approval_id: str, parent: Any, *, tool: str | None = None, arguments: Any = None
              ) -> tuple[str, str] | None:
        """An approval was just made in a run of an agent: by a step of the run (``tool`` is None: the result waits
        to be read) or by the assistant inside one. What it was asked for is written beside it. Returns None, or
        the code and the sentence of why it cannot stand from the start; the caller then ends the run."""
        run = self.engine.db.one("SELECT * FROM workflow_runs WHERE id = ?", (parent.get("id"),)) \
            if isinstance(parent, dict) and parent.get("type") == "workflow_run" else None
        if run is None or not run.get("agent_id"):
            why: str | None = schedule.UNVERIFIABLE      # an agent's turn with no run behind it: nothing to hold it to
            self.engine.db.execute("UPDATE approvals SET status = 'expired' WHERE id = ? AND status = 'pending'",
                                   (approval_id,))
        else:
            if tool is None and arguments is None:
                # what the step itself asked with: a reading in the middle of a team's plan says which
                asked_with = self.engine.db.one("SELECT arguments FROM approvals WHERE id = ?", (approval_id,))
                arguments = loads((asked_with or {}).get("arguments"), None)
            why = review.bind(self.engine, approval_id, run, review.REVIEW if tool is None else review.ACTION,
                              tool=tool or review.REVIEW_TOOL, arguments=arguments)
        return (why, schedule.WORDS[why]) if why else None

    def approval_summary(self, ws_id: str, agent_id: str, tool: str | None = None) -> str:
        """What the approval's own row says of an agent's request: that it waits, and nothing of what it holds."""
        agent = self.engine.db.one("SELECT name FROM agents WHERE id = ? AND workspace_id = ?", (agent_id, ws_id))
        return review.summary((agent or {}).get("name"), tool)

    def before_decision(self, appr: dict[str, Any], user_id: str, role: str, approve: bool) -> None:
        review.before_decision(self.engine, appr, user_id, role, approve)

    def before_claim(self, appr: dict[str, Any]) -> str | None:
        return review.before_claim(self.engine, appr)

    def decided(self, appr: dict[str, Any], user_id: str, status: str, note: str | None, changes: bool) -> None:
        review.decided(self.engine, appr, user_id, status, note, changes)

    def lapsed(self, appr: dict[str, Any]) -> None:
        """An approval was found to have run out of time when somebody tried to decide it."""
        review.lapse(self.engine, appr, written=True)

    @staticmethod
    def changes_asked(appr: dict[str, Any] | None) -> str | None:
        return review.changes_words(appr)

    @staticmethod
    def void_code(code: Any) -> str | None:
        """The reason inside the code of a turn that ended because its approval could not stand, or None."""
        why = code[len("approval_"):] if isinstance(code, str) and code.startswith("approval_") else None
        return why if why in schedule.VOID else None

    def end_void(self, run: dict[str, Any], why: str) -> None:
        schedule.halt(self.engine, run, "stopped", why, schedule.WORDS[why])

    def agent_of_conversation(self, ws_id: str, thread_id: str | None) -> dict[str, Any] | None:
        """The agent whose run a conversation belongs to, as its id and name, or None for any other conversation."""
        row = self.engine.db.one("SELECT channel FROM threads WHERE id = ? AND workspace_id = ?", (thread_id, ws_id)) if thread_id else None
        channel = loads(row["channel"], {}) if row else {}
        if not isinstance(channel, dict) or channel.get("type") != "workflow" or not channel.get("run_id"):
            return None
        return self.engine.db.one("SELECT a.id, a.name FROM workflow_runs r JOIN agents a ON a.id = r.agent_id AND "
                                  "a.workspace_id = r.workspace_id WHERE r.id = ? AND r.workspace_id = ?",
                                  (channel["run_id"], ws_id))

    def memories_an_agent_may_find(self, ws_id: str, thread_id: str | None) -> set[str] | None:
        """For the conversation in which an agent does its work: the ids of the memories its search may find, which
        are the ones a run of its version may be told (the workspace's, none that looks like a secret, none older
        than its setting allows, and none at all where it runs without memory or its version cannot be read). None
        for any other conversation: a person's own, or a workflow's. A run whose agent has been deleted is still
        an agent's run."""
        row = self.engine.db.one("SELECT channel FROM threads WHERE id = ? AND workspace_id = ?", (thread_id, ws_id)) if thread_id else None
        channel = loads(row["channel"], {}) if row else {}
        if not isinstance(channel, dict) or channel.get("type") != "workflow" or not channel.get("run_id"):
            return None
        run = self.engine.db.one("SELECT agent_id, agent_version FROM workflow_runs WHERE id = ? AND workspace_id = ? AND "
                                 "agent_id IS NOT NULL", (channel["run_id"], ws_id))
        if run is None:
            return None
        use = self.memory_use(ws_id, run["agent_id"], run["agent_version"]) if run["agent_version"] is not None else None
        if use is None or not use.use:
            return set()
        return {m["id"] for m in agent_memory.usable(agent_memory.saved(self.engine, ws_id), use, now())[0]}

    # -- a figure nothing supports (``figures``) ------------------------------------------------------------------
    def reading_needed(self, run: dict[str, Any], index: int, thread_id: str | None) -> dict[str, Any] | None:
        """The agent's own step has just ended. When its result holds a figure the check found in nothing, or no
        check is kept with it, and the next step would deliver it to anybody but the agent's owner without a
        reading: this run's steps with the reading put in, and why. None when nothing has to change."""
        if (run.get("mode") or REAL) != REAL:
            return None
        # a team's report carries what the checks of its steps found; an agent's result has its own conversation
        why = figures.why_read(figures.of_run(self.engine, run) if thread_id is None
                               else figures.of_thread(self.engine, thread_id))
        if why is None:
            return None
        stored = loads(run.get("definition"), None)
        if not isinstance(stored, dict):
            wf = self.engine.db.one("SELECT definition FROM workflows WHERE id = ?", (run["workflow_id"],))
            stored = loads(wf["definition"], None) if wf else None
        if not isinstance(stored, dict) or not isinstance(stored.get("steps"), list):
            return None
        steps = figures.with_a_reading(stored["steps"], index)
        if steps is None:
            return None
        return {"why": why, "words": figures.WORDS[why], "step": figures.REVIEW, "definition": stored | {"steps": steps}}

    def figures_notice(self, run: dict[str, Any]) -> Any:
        """For a reader's language, the sentence a delivered message of this run ends with outside the app."""
        found = figures.of_run(self.engine, run)
        return lambda lang: figures.notice(found, lang)

    def approvals(self, workspace: dict[str, Any], user_id: str, role: str, lang: str | None, *, status: str = "waiting",
                  before: float | None = None, limit: int = review.PAGE) -> dict[str, Any]:
        return review.cards(self.engine, workspace, user_id, role, lang, status=status, before=before, limit=limit)

    def approval(self, workspace: dict[str, Any], approval_id: str, user_id: str, role: str, lang: str | None) -> dict[str, Any]:
        return review.one(self.engine, workspace, approval_id, user_id, role, lang)

    async def ask_changes(self, workspace: dict[str, Any], approval_id: str, user_id: str, role: str, text: str) -> dict[str, Any]:
        return await review.ask_changes(self.engine, workspace, approval_id, user_id, role, text)

    def comment(self, workspace: dict[str, Any], approval_id: str, user_id: str, role: str, text: str) -> dict[str, Any]:
        return review.comment(self.engine, workspace, approval_id, user_id, role, text)

    def section(self, ws_id: str, user_id: str, role: str) -> dict[str, Any]:
        return review.section(self.engine, ws_id, user_id, role)

    # -- what an agent did (activity.py) ---------------------------------------------------------------------
    def abilities_of(self, ws_id: str, agent_id: str | None, version: Any) -> list[str]:
        """The abilities a version names, as it was saved; none for a version that cannot be read."""
        try:
            return sorted(self._config(ws_id, agent_id or "", version).abilities)
        except (Invalid, NotFound):
            return []

    def memory_use(self, ws_id: str, agent_id: str | None, version: Any) -> MemoryUse | None:
        """What the runs of one version are told from the workspace's memory, as it was saved. None for a version
        that cannot be read and for a team, which asks no model: a run of either is told nothing."""
        try:
            config = self._config(ws_id, agent_id or "", version)
        except (Invalid, NotFound):
            return None
        return None if config.team is not None else config.memory

    def memory_view(self, ws_id: str, agent_id: str) -> dict[str, Any]:
        """What a run of this agent would be told from memory if it started now (``memory.view``): of the version
        that is at work where the agent is switched on or paused, of the newest one otherwise. Every member reads
        it, as every member reads the agent and the workspace's memory."""
        row = self._row(ws_id, agent_id)
        at_work = row["active_version"] if row["state"] in (ACTIVE, PAUSED) and row["active_version"] else None
        version = at_work or row["current_version"]
        return agent_memory.view(self.engine, ws_id, self._config(ws_id, agent_id, version), version)

    def performance(self, ws_id: str, agent_id: str, user_id: str, role: str, days: int | None) -> dict[str, Any]:
        """How the agent has done over the last 7, 30 or 90 days, counted from what the Desk kept
        (``performance``). It holds what its runs cost and why they failed, so it is for those who oversee the
        agent: its owner and the workspace's admins."""
        agent = self._row(ws_id, agent_id)
        if not self._oversees(agent, user_id, role):
            raise Forbidden("Only the agent's owner or an admin reads how it has done.", code="not_agent_owner")
        if days is not None and days not in performance.PERIODS:
            raise Invalid("Choose the last 7, 30 or 90 days.", code="agent_performance_days")
        stored = self._stored(ws_id, agent_id, agent["current_version"])
        return performance.of_agent(self.engine, ws_id, agent_id, team=isinstance(stored, dict) and bool(stored.get("team")),
                                    days=days or performance.USUAL)

    def run_activity(self, ws_id: str, agent_id: str, run_id: str, user_id: str, role: str, lang: str | None) -> dict[str, Any]:
        """What one run did, in the order it happened. Those who oversee the agent read all of it; any other member
        reads that it started and how it ended."""
        agent = self._row(ws_id, agent_id)
        out = self.engine.workflows.run_out(ws_id, run_id)
        if out.get("agent_id") != agent_id or out.get("mode") == TEST:
            raise NotFound("Run not found.")
        return activity.of_run(self.engine, out, lang) if self._oversees(agent, user_id, role) else activity.outline(out)

    def activity(self, ws_id: str, lang: str | None, *, before: float | None = None, limit: int = activity.PAGE) -> dict[str, Any]:
        return activity.feed(self.engine, ws_id, lang, before=before, limit=limit)

    # -- who reads what a run produced -------------------------------------------------------------------
    # Every member sees that an agent ran, when, with which version and how it went. What it produced is another
    # matter: it was read with its owner's rights, so it is shown to its owner, to the workspace's admins, and to
    # the people its owner had it delivered to, once it has been delivered (and so after a person read it first,
    # where the version asks for that). Nobody else gets the words, the errors or the conversation.
    @staticmethod
    def _oversees(row: dict[str, Any], user_id: str, role: str) -> bool:
        return row["owner_id"] == user_id or role_at_least(role, "admin")

    @classmethod
    def _reads_result(cls, row: dict[str, Any], run: dict[str, Any], user_id: str, role: str) -> bool:
        if cls._oversees(row, user_id, role):
            return True
        delivered = any(s["id"] == DELIVER and s["status"] == "done" for s in run.get("timeline") or [])
        steps = (run.get("definition") or {}).get("steps") or []
        audience = next((s.get("recipients") for s in steps if s.get("id") == DELIVER), None)
        return delivered and (audience == "everyone" or (audience == "editors" and role_at_least(role, "editor")))

    @staticmethod
    def _timing(run: dict[str, Any], trigger: dict[str, Any]) -> dict[str, Any]:
        """What a run's row says about its place on the timetable, for the list and for the run itself: the time it
        was for, which try it is and of how many, when a try that waits will start, how late it started, how many
        later times had passed by then, how long it may take, and why the Studio ended it or passed it over. No words
        of the run."""
        slot = run.get("slot")
        return {"slot": slot, "attempt": int(run.get("attempt") or 1), "tries": schedule.MAX_ATTEMPTS if slot else None,
                "retry_of": run.get("retry_of"), "start_after": run.get("start_after"),
                "due": trigger.get("due"), "late": trigger.get("late"), "missed": trigger.get("missed"),
                "time_given": schedule.time_given(run), "reason": run.get("reason")}

    @classmethod
    def _without_result(cls, run: dict[str, Any]) -> dict[str, Any]:
        """The run as anybody in the workspace may see it: that it happened and how each step went, and no words."""
        shown = {k: run.get(k) for k in ("id", "status", "agent_id", "agent_version", "mode", "started_by", "started_at",
                                         "finished_at")}
        shown["trigger"] = {"type": (run.get("trigger") or {}).get("type")}
        shown["timeline"] = [{k: s.get(k) for k in ("id", "name", "type", "status", "started_at", "finished_at", "ms")}
                             for s in run.get("timeline") or []]
        return shown | cls._timing(run, run.get("trigger") or {}) | {"error": None, "result_hidden": True}

    @classmethod
    def _for_a_reader(cls, run: dict[str, Any]) -> dict[str, Any]:
        """The run as somebody it was delivered to sees it, who does not oversee the agent: what anybody sees, and
        the result as it was delivered. Not the run's log, which holds the start of every result the agent wrote,
        also of one a person sent back; not where the conversation is; not what went wrong on the way."""
        steps = (run.get("context") or {}).get("steps") or {}
        delivered = (steps.get(DELIVER) or {}).get("output") or (steps.get(WORK) or {}).get("output") or ""
        return cls._without_result(run) | {"context": {"steps": {WORK: {"output": delivered}}}, "result_hidden": False}

    @staticmethod
    def _without_the_conversation(run: dict[str, Any]) -> dict[str, Any]:
        """The run for an admin who is not the agent's owner: all of it, except where the conversation is. The
        conversation is its owner's alone, and nobody is handed the address of something they cannot open."""
        context = dict(run.get("context") or {})
        context["steps"] = {name: {k: v for k, v in step.items() if k != "thread_id"} if isinstance(step, dict) else step
                            for name, step in (context.get("steps") or {}).items()}
        return run | {
            "context": context,
            "timeline": [{k: v for k, v in s.items() if k != "thread_id"} for s in run.get("timeline") or []],
            "log": [e | {"message": CONVERSATION_ID.sub("…", str(e.get("message") or ""))} if isinstance(e, dict) else e
                    for e in run.get("log") or []]}

    def runs(self, ws_id: str, agent_id: str, user_id: str, role: str, *, before: float | None = None,
             limit: int = RUNS_PAGE) -> dict[str, Any]:
        agent = self._row(ws_id, agent_id)
        limit = max(1, min(limit, RUNS_PAGE_MAX))
        rows = self.engine.db.all(
            "SELECT id, status, mode, agent_version, trigger, error, started_by, started_at, finished_at, slot, attempt, "
            "retry_of, start_after, deadline_at, reason, team_run_id FROM workflow_runs WHERE agent_id = ? AND workspace_id = ? AND mode = ? AND "
            f"started_at < ? AND {teams.not_an_own_step()} ORDER BY started_at DESC LIMIT ?",       # noqa: S608
            (agent_id, ws_id, REAL, before if before is not None else now() + 1, limit + 1))
        overseen = self._oversees(agent, user_id, role)
        for r in rows:
            trigger = loads(r["trigger"], {}) or {}
            r |= self._timing(r, trigger)
            del r["deadline_at"]
            r["trigger"] = trigger.get("type")
            if not overseen:
                r["error"] = None          # an error can quote what the run was reading
        more = len(rows) > limit
        return {"runs": rows[:limit], "next_before": rows[limit - 1]["started_at"] if more else None}

    def run(self, ws_id: str, agent_id: str, run_id: str, user_id: str, role: str) -> dict[str, Any]:
        agent = self._row(ws_id, agent_id)
        out = self.engine.workflows.run_out(ws_id, run_id)
        if out.get("agent_id") != agent_id or out.get("mode") == TEST:      # a test is read through its report
            raise NotFound("Run not found.")
        if out["status"] in (SKIPPED, SCHEDULED):
            out["timeline"] = []            # nothing of it has run: there are no steps to show
        # how a team's plan stands, step by step, and for a step's own run which team's run it is part of: no word
        # of any result, so every member is given it. What the plan has used is for those who oversee, like a cost
        overseen = self._oversees(agent, user_id, role)
        plan: dict[str, Any] = {"team": self.teams.progress(out, used=overseen), "part_of": None}
        if out.get("team_run_id"):
            plan["part_of"] = {"run_id": out["team_run_id"], "step": out.get("team_step"), "team": self.engine.db.one(
                "SELECT a.id, a.name FROM workflow_runs r JOIN agents a ON a.id = r.agent_id AND a.workspace_id = "
                "r.workspace_id WHERE r.id = ? AND r.workspace_id = ?", (out["team_run_id"], ws_id))}
        if not self._reads_result(agent, out, user_id, role):
            return self._without_result(out) | plan
        # whoever is given the result is given what the check of its figures found, with it (None beside a result
        # says that no check is kept with it)
        produced = WORK in ((out.get("context") or {}).get("steps") or {})
        found = {"figures": figures.of_run(self.engine, out) if produced else None}
        if overseen:
            whole = out if agent["owner_id"] == user_id else self._without_the_conversation(out)
            return whole | self._timing(out, out.get("trigger") or {}) | {"result_hidden": False} | found | plan
        return self._for_a_reader(out) | found | plan

    # -- tests ------------------------------------------------------------------------------------------------
    # What a test may read and do is decided in ``trial`` and ``sandbox``. Here: who may start one, on what, and
    # who reads what it reported. Only the owner starts one, because it works as that person. It is read by the
    # owner and by the workspace's admins, and by nobody else: it is not delivered to anyone.
    @staticmethod
    def _today(workspace: dict[str, Any]) -> date:
        try:
            return datetime.now(ZoneInfo(workspace.get("timezone") or "UTC")).date()
        except Exception:  # noqa: BLE001 -- an unknown zone name falls back to UTC, as the scheduler does
            return datetime.now(ZoneInfo("UTC")).date()

    def _period(self, workspace: dict[str, Any], days: int | None, first: date | None,
                last: date | None) -> tuple[str, str]:
        """The days a test of the workspace's own data covers, as two dates in the workspace's own calendar."""
        today = self._today(workspace)
        if days is not None:
            if days not in TEST_DAYS or first is not None or last is not None:
                raise Invalid("Choose the last 7, 30 or 90 days, or a first and a last day.", code="test_period")
            return (today - timedelta(days=days - 1)).isoformat(), today.isoformat()
        if first is None or last is None or first > last:
            raise Invalid("Choose the last 7, 30 or 90 days, or a first and a last day.", code="test_period")
        if last > today:
            raise Invalid("A test cannot end after today.", code="test_period")
        if first.year < 1900:
            raise Invalid("Choose a first day in this century or the last.", code="test_period")
        return first.isoformat(), last.isoformat()

    def _anchor(self, workspace: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
        """The agent's row in ``workflows``, made switched off if the agent never had one. A run hangs on it, and a
        test is a run to the engine; nothing lists the row, and nothing starts it but the Studio."""
        ws_id = workspace["id"]
        if row["workflow_id"]:
            wf = self.engine.db.one("SELECT * FROM workflows WHERE id = ? AND workspace_id = ? AND agent_id = ?",
                                    (row["workflow_id"], ws_id, row["id"]))
            if wf is not None:
                return wf
        wf_id, ts = new_id("wf_"), now()
        with self.engine.db.tx() as c:
            c.execute("INSERT INTO workflows (id, workspace_id, name, description, definition, enabled, next_run_at, "
                      "created_by, created_at, updated_at, agent_id) VALUES (?,?,?,?,?,0,NULL,?,?,?,?)",
                      (wf_id, ws_id, row["name"], "", dumps(IDLE_DEFINITION), row["owner_id"], ts, ts, row["id"]))
            c.execute("UPDATE agents SET workflow_id = ? WHERE id = ? AND workspace_id = ?", (wf_id, row["id"], ws_id))
        return self.engine.db.one("SELECT * FROM workflows WHERE id = ?", (wf_id,)) or {}

    async def test(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str, *, data: str,
                   days: int | None = None, first: date | None = None, last: date | None = None) -> dict[str, Any]:
        """The owner tries the newest version: on the sample company, or on a copy of the workspace's own datasets
        that holds nothing dated after the last day asked for."""
        row = self._row(workspace["id"], agent_id)
        self._must(row, user_id, role, OWNER)
        return await self._test(workspace, row, user_id, data=data, days=days, first=first, last=last)

    async def test_for_integration(self, workspace: dict[str, Any], service_user_id: str, agent_id: str) -> dict[str, Any]:
        """An embedded integration tries the newest version on the sample company, and on nothing else: never a copy
        of the workspace's own data. Which integration may test which agent is decided by the gateway
        (``embedded/studio.py``: the agents an admin named for it, and the capability); everything else a test asks
        is asked here as for the owner's own test, and the test is the integration's, started by its service user."""
        row = self._row(workspace["id"], agent_id)
        return await self._test(workspace, row, service_user_id, data=sandboxes.SAMPLE)

    async def _test(self, workspace: dict[str, Any], row: dict[str, Any], user_id: str, *, data: str,
                    days: int | None = None, first: date | None = None, last: date | None = None) -> dict[str, Any]:
        ws_id = workspace["id"]
        agent_id = row["id"]
        if row["state"] == ARCHIVED:
            raise Conflict("An archived agent cannot be tested. Take it out of the archive first.", code="agent_archived")
        config = self._config(ws_id, agent_id, row["current_version"])
        if config.team is not None:
            raise Conflict("A team has no test of its own. Test each of its agents.", code="test_team")
        # a test of an agent with nothing to do or nothing to do it with would show nothing
        missing = [p for p in problems(config.stored(), self.live(workspace, row["owner_id"]))
                   if p["code"] in ("no_work", "no_abilities", "unknown_ability")]
        if missing:
            raise Invalid("Finish the agent before you test it: " + " ".join(i["message"] for i in missing[:5]),
                          code="agent_incomplete", details=missing)
        compile_agent(config)
        marks = ", ".join("?" for _ in UNDER_WAY)
        if agent_id in self._starting or self.engine.db.one(
                f"SELECT 1 FROM workflow_runs WHERE agent_id = ? AND workspace_id = ? AND mode = ? "  # noqa: S608
                f"AND status IN ({marks})", (agent_id, ws_id, TEST, *UNDER_WAY)):
            raise Conflict("A test of this agent is still under way.", code="test_running")
        if len(self._sandboxes) + len(self._starting) >= self.engine.settings.studio_tests_at_once:
            raise Conflict("Too many tests are under way on this Desk. Try again in a moment.", code="tests_busy")
        span = None
        if data != sandboxes.SAMPLE:
            span = self._period(workspace, days, first, last)
        elif days is not None or first is not None or last is not None:
            raise Invalid("The sample company has its own dates.", code="test_period")
        # From here the copy is being made and other requests are served meanwhile: the agent is marked, so that a
        # second request for it is refused, and counted, so that the Desk never holds more copies than it allows.
        self._starting.add(agent_id)
        box = None
        try:
            if span is None:
                box = await asyncio.to_thread(sandboxes.of_sample, self.engine, user_id)
            else:
                box = await asyncio.to_thread(sandboxes.of_workspace, self.engine, workspace, *span)
            given = await asyncio.to_thread(trial.plan, self.engine, workspace, row["owner_id"], config.abilities, box)
            trigger = {"type": "test", "test": box.manifest | {"sandbox": box.id, "abilities": given}}
            wf = self._anchor(workspace, row)
            self._sandboxes[box.id] = box
            run_id = self.engine.workflows.start(workspace, wf, trigger, user_id, mode=TEST)
        except BaseException:
            if box is not None:
                self._sandboxes.pop(box.id, None)
                box.discard()
            raise
        finally:
            self._starting.discard(agent_id)
        self._prune_tests(ws_id, agent_id)
        return {"run_id": run_id}

    def _sandbox_of(self, run: dict[str, Any]) -> sandboxes.Sandbox | None:
        trigger = run["trigger"] if isinstance(run.get("trigger"), dict) else loads(run.get("trigger"), {})
        return self._sandboxes.get(str(((trigger or {}).get("test") or {}).get("sandbox")))

    def trial_of(self, workspace: dict[str, Any], state: dict[str, Any], scope: AgentScope) -> trial.Trial:
        """The test a turn of the assistant belongs to, with the copy it reads. Asked by the assistant's loop each
        time it enters a turn whose stored list says it is a test; a test whose copy is gone goes no further."""
        parent = state.get("parent") or {}
        run = self.engine.db.one("SELECT id, trigger FROM workflow_runs WHERE id = ? AND workspace_id = ? AND "
                                 "agent_id = ? AND mode = ?", (parent.get("id"), workspace["id"], scope.agent_id, TEST)
                                 ) if parent.get("type") == "workflow_run" else None
        box = self._sandbox_of(run) if run else None
        if run is None or box is None:
            raise AppError("The copy this test was reading is gone. Start the test again.", code="test_lost")
        return trial.Trial(self.engine, box, scope, (loads(run["trigger"], {}) or {}).get("test") or {})

    async def test_closing(self, run: dict[str, Any]) -> dict[str, Any]:
        """What only the copy can tell, worked out before the copy is thrown away: where a figure the agent read
        rests on a reading the engine had to assume, the same figures under the other reading. It is looked for
        only when the agent read a month-end close, because that is the one place such a reading is."""
        box = self._sandbox_of(run)
        if box is None:
            return {"firmness": None}
        thread_id = trial.thread_of(self.engine, run["workspace_id"], run["id"])
        called = {(loads(m["payload"], {}) or {}).get("name") for m in self.engine.db.all(
            "SELECT payload FROM messages WHERE thread_id = ? AND role = 'tool'", (thread_id,))} if thread_id else set()
        if not (called & trial.READS_A_CLOSE):
            return {"firmness": []}
        try:
            return {"firmness": await asyncio.to_thread(trial.firmness, box)}
        except AppError:
            return {"firmness": None}          # the copy went first: not worked out, and reported as such

    def test_ended(self, run: dict[str, Any]) -> None:
        """The copy a test read is thrown away, whichever way the test ended. Asked for twice, it does nothing."""
        trigger = run["trigger"] if isinstance(run.get("trigger"), dict) else loads(run.get("trigger"), {})
        box = self._sandboxes.pop(str(((trigger or {}).get("test") or {}).get("sandbox")), None)
        if box is not None:
            box.discard()

    def forget_tests(self) -> None:
        """When the engine starts: no copy outlives the process that made it, and a test that was under way when
        the engine stopped is ended and says why."""
        sandboxes.clear(self.engine)
        marks = ", ".join("?" for _ in UNDER_WAY)
        self.engine.db.execute(f"UPDATE workflow_runs SET status = 'stopped', error = ?, finished_at = ? WHERE mode = ? "  # noqa: S608
                               f"AND status IN ({marks})", (RESTARTED, now(), TEST, *UNDER_WAY))

    @staticmethod
    def _forget_test(c: Any, ws_id: str, run_id: str) -> None:
        """A test and the conversation it worked in. The messages and the turn go with the conversation."""
        c.execute("DELETE FROM threads WHERE workspace_id = ? AND visibility = ? AND channel = ?",
                  (ws_id, TEST_CONVERSATION, dumps({"type": "workflow", "run_id": run_id})))
        c.execute("DELETE FROM workflow_runs WHERE id = ? AND workspace_id = ? AND mode = ?", (run_id, ws_id, TEST))

    def _prune_tests(self, ws_id: str, agent_id: str) -> None:
        old = self.engine.db.all("SELECT id FROM workflow_runs WHERE agent_id = ? AND workspace_id = ? AND mode = ? "
                                 "ORDER BY started_at DESC LIMIT -1 OFFSET ?",
                                 (agent_id, ws_id, TEST, self.engine.settings.studio_tests_kept))
        if old:
            with self.engine.db.tx() as c:
                for r in old:
                    self._forget_test(c, ws_id, r["id"])

    def _reads_tests(self, row: dict[str, Any], user_id: str, role: str) -> None:
        if not self._oversees(row, user_id, role):
            raise Forbidden("Only the agent's owner or an admin reads its tests.", code="not_agent_owner")

    def tests(self, ws_id: str, agent_id: str, user_id: str, role: str) -> dict[str, Any]:
        """The tests that are kept, newest first: what each was tried on and how it ended. And how many are kept."""
        agent = self._row(ws_id, agent_id)
        self._reads_tests(agent, user_id, role)
        rows = self.engine.db.all(
            "SELECT id, status, agent_version, trigger, error, reason, started_at, finished_at FROM workflow_runs WHERE "
            "agent_id = ? AND workspace_id = ? AND mode = ? ORDER BY started_at DESC LIMIT ?",
            (agent_id, ws_id, TEST, self.engine.settings.studio_tests_kept))
        for r in rows:
            test = (loads(r.pop("trigger"), {}) or {}).get("test") or {}
            r["data"] = {k: test.get(k) for k in ("kind", "company", "from", "to")}
        return {"tests": rows, "kept": self.engine.settings.studio_tests_kept}

    def estimate(self, workspace: dict[str, Any], agent_id: str, user_id: str, role: str) -> dict[str, Any]:
        """What the next month of the newest version would cost and how long a run takes, worked out from its tests
        (``estimate``). It is read by whoever reads the tests."""
        agent = self._row(workspace["id"], agent_id)
        self._reads_tests(agent, user_id, role)
        version = agent["current_version"]
        return estimate.of_agent(self.engine, workspace, agent_id, version, self._config(workspace["id"], agent_id, version))

    def test_report(self, ws_id: str, agent_id: str, run_id: str, user_id: str, role: str,
                    lang: str | None, *, own: bool = False) -> dict[str, Any]:
        """What a test did. Its agent's owner and admins read every test; with ``own``, the one who started a test
        reads that test and no other (an embedded integration, its own test)."""
        agent = self._row(ws_id, agent_id)
        if not own:
            self._reads_tests(agent, user_id, role)
        out = self.engine.workflows.run_out(ws_id, run_id)
        if out.get("agent_id") != agent_id or out.get("mode") != TEST or (own and out.get("started_by") != user_id):
            raise NotFound("Test not found.")
        return trial.report(self.engine, out, lang)
