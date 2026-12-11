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

This step keeps the record only. Nothing here starts a run: the engine is connected in the step that also enforces
an agent's abilities at run time, so that an agent never runs before that list is enforced.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from ..agent.tools import Tool, ToolContext
from ..db import dumps, loads, new_id, now
from ..egress import tool_sends_out, workspace_sealed
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..skills.loader import enabled_index, list_skills
from ..web import role_at_least
from .compile import compile_agent
from .config import NAME_CHARS, AgentConfig

if TYPE_CHECKING:
    from ..app import Engine

# Stored states. "ready" is not stored: it is a draft with nothing left to fill in, worked out when it is read, so
# it cannot go stale when a skill is switched off or a connection is removed.
DRAFT, ACTIVE, PAUSED, ARCHIVED = "draft", "active", "paused", "archived"
READY = "ready"

# Tools that are never offered as an ability. They are the assistant's own plumbing (loading tool groups, reading
# a skill), or they reach past the agent's own task (starting other automation, the people's memory). The catalog
# of abilities is where this list is widened or narrowed; until it exists the cut is the conservative one.
NOT_ABILITY_CATEGORIES = frozenset({"meta", "skills", "memory", "workflows"})

OWNER, OWNER_OR_ADMIN = "owner", "owner_or_admin"
VERSIONS_PAGE, VERSIONS_PAGE_MAX = 50, 100
COPY_SUFFIX = " (copy)"


def ability_tools(engine: Engine) -> dict[str, Tool]:
    """The tools an agent may be given, by name: built-in tools of the registry, never one from an outside server."""
    return {t.name: t for t in engine.tools.static_tools() if t.category not in NOT_ABILITY_CATEGORIES}


@dataclass(frozen=True)
class Live:
    """What is true in the workspace at this moment for one owner; read once and used for every check."""
    owner_acts: bool
    abilities: dict[str, str | None]      # name -> None when usable now, or the reason it is not
    skills: frozenset[str]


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

    # -- what is true now ----------------------------------------------------------------------------------
    def live(self, workspace: dict[str, Any], owner_id: str) -> Live:
        engine = self.engine
        ctx = ToolContext(engine, workspace, owner_id)
        member = engine.db.one("SELECT m.role FROM members m JOIN users u ON u.id = m.user_id WHERE m.workspace_id = ? "
                               "AND m.user_id = ? AND u.disabled = 0", (workspace["id"], owner_id))
        role = member["role"] if member else "viewer"
        sealed = workspace_sealed(engine, workspace)
        abilities: dict[str, str | None] = {}
        for name, tool in ability_tools(engine).items():
            if not role_at_least(role, tool.min_role):
                abilities[name] = "role_too_low"
            elif sealed and tool_sends_out(tool):
                abilities[name] = "sealed"
            elif tool.available is not None and not tool.available(ctx):
                abilities[name] = "not_available"
            else:
                abilities[name] = None
        skills = frozenset(s["name"] for s in enabled_index(engine, workspace["id"]))
        # an agent needs what a workflow needs of its creator: an active member with the editor role or higher
        return Live(owner_acts=member is not None and role != "viewer", abilities=abilities, skills=skills)

    # -- reading ----------------------------------------------------------------------------------------
    def _row(self, ws_id: str, agent_id: str) -> dict[str, Any]:
        row = self.engine.db.one("SELECT a.*, u.name AS owner_name FROM agents a LEFT JOIN users u ON u.id = a.owner_id "
                                 "WHERE a.id = ? AND a.workspace_id = ?", (agent_id, ws_id))
        if row is None:
            raise NotFound("Agent not found.")
        return row

    def _version_row(self, ws_id: str, agent_id: str, version: Any) -> dict[str, Any]:
        text = str(version)
        number = int(text) if text.isascii() and text.isdigit() and len(text) <= 9 else 0
        row = self.engine.db.one(
            "SELECT v.*, u.name AS created_by_name FROM agent_versions v LEFT JOIN users u ON u.id = v.created_by "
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
                "duplicate": editor}

    @staticmethod
    def _summary(row: dict[str, Any], stored: Any, issues: list[dict[str, str]]) -> dict[str, Any]:
        state = READY if row["state"] == DRAFT and not issues else row["state"]
        return {"id": row["id"], "name": row["name"], "description": row["description"], "state": state,
                "owner": {"id": row["owner_id"], "name": row.get("owner_name")},
                "current_version": row["current_version"], "active_version": row["active_version"],
                "pending_changes": row["state"] in (ACTIVE, PAUSED) and row["active_version"] != row["current_version"],
                "schedule": stored.get("schedule") if isinstance(stored, dict) else None,
                "created_at": row["created_at"], "updated_at": row["updated_at"]}

    def agents(self, workspace: dict[str, Any]) -> list[dict[str, Any]]:
        rows = self.engine.db.all(
            "SELECT a.*, u.name AS owner_name, v.config FROM agents a JOIN agent_versions v ON v.agent_id = a.id AND "
            "v.version = a.current_version LEFT JOIN users u ON u.id = a.owner_id WHERE a.workspace_id = ? "
            "ORDER BY a.name COLLATE NOCASE, a.created_at", (workspace["id"],))
        live: dict[str, Live] = {}
        out = []
        for row in rows:
            try:
                stored = loads(row.pop("config"), None)
            except ValueError:
                stored = None
            if row["owner_id"] not in live:
                live[row["owner_id"]] = self.live(workspace, row["owner_id"])
            out.append(self._summary(row, stored, problems(stored, live[row["owner_id"]])))
        return out

    def get(self, workspace: dict[str, Any], agent_id: str, user_id: str, role: str) -> dict[str, Any]:
        row = self._row(workspace["id"], agent_id)
        stored = self._stored(workspace["id"], agent_id, row["current_version"])
        issues = problems(stored, self.live(workspace, row["owner_id"]))
        return self._summary(row, stored, issues) | {"config": stored, "problems": issues,
                                                     "can": self._can(row, user_id, role)}

    def versions(self, ws_id: str, agent_id: str, *, before: int | None = None,
                 limit: int = VERSIONS_PAGE) -> dict[str, Any]:
        """The history, newest first and without the documents, a page at a time: ``before`` is the number the
        previous page ended on."""
        row = self._row(ws_id, agent_id)
        limit = max(1, min(limit, VERSIONS_PAGE_MAX))
        rows = self.engine.db.all(
            "SELECT v.version, v.note, v.restored_from, v.created_by, u.name AS created_by_name, v.created_at, "
            "v.activated_at, v.activated_by FROM agent_versions v LEFT JOIN users u ON u.id = v.created_by "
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
            if newest is not None and newest["config"] == dumps(stored):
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

    def _switch_on_checks(self, workspace: dict[str, Any], row: dict[str, Any], version: int | None) -> None:
        config = self._config(workspace["id"], row["id"], version)
        issues = problems(config.stored(), self.live(workspace, row["owner_id"]))
        if issues:
            raise Invalid("Finish the agent before you switch it on: " + " ".join(i["message"] for i in issues[:5]),
                          code="agent_incomplete", details=issues)
        compile_agent(config)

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
        self._switch_on_checks(workspace, row, number)
        ts = now()
        with self.engine.db.tx() as c:
            # the version that was checked is the one switched on: a save that landed in between is not
            done = c.execute("UPDATE agents SET state = ?, active_version = ?, updated_at = ? WHERE id = ? AND "
                             "workspace_id = ? AND current_version = ? AND state != ?",
                             (ACTIVE, number, ts, agent_id, ws_id, number, ARCHIVED)).rowcount
            if not done:
                raise Conflict("The agent was changed while it was being switched on. Read it again and try again.",
                               code="agent_changed")
            c.execute("UPDATE agent_versions SET activated_at = ?, activated_by = ? WHERE agent_id = ? AND "
                      "workspace_id = ? AND version = ? AND activated_at IS NULL", (ts, user_id, agent_id, ws_id, number))
        self._audit(ws_id, user_id, "agent.activate", agent_id, {"version": number, "from": row["state"]})
        return self.get(workspace, agent_id, user_id, role)

    def pause(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str) -> dict[str, Any]:
        ws_id = workspace["id"]
        row = self._row(ws_id, agent_id)
        self._must(row, user_id, role, OWNER_OR_ADMIN)
        if not self.engine.db.execute("UPDATE agents SET state = ?, updated_at = ? WHERE id = ? AND workspace_id = ? "
                                      "AND state = ?", (PAUSED, now(), agent_id, ws_id, ACTIVE)):
            raise Conflict("Only an agent that is switched on can be paused.", code="agent_not_active")
        self._audit(ws_id, user_id, "agent.pause", agent_id, {"version": row["active_version"]})
        return self.get(workspace, agent_id, user_id, role)

    def resume(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str) -> dict[str, Any]:
        """Back on with the version that was on. It is checked again: the workspace may have changed meanwhile."""
        ws_id = workspace["id"]
        row = self._row(ws_id, agent_id)
        self._must(row, user_id, role, OWNER)
        if row["state"] != PAUSED or row["active_version"] is None:
            raise Conflict("Only a paused agent can be resumed.", code="agent_not_paused")
        self._switch_on_checks(workspace, row, row["active_version"])
        if not self.engine.db.execute("UPDATE agents SET state = ?, updated_at = ? WHERE id = ? AND workspace_id = ? "
                                      "AND state = ? AND active_version = ?",
                                      (ACTIVE, now(), agent_id, ws_id, PAUSED, row["active_version"])):
            raise Conflict("The agent was changed while it was being resumed. Read it again and try again.",
                           code="agent_changed")
        self._audit(ws_id, user_id, "agent.resume", agent_id, {"version": row["active_version"]})
        return self.get(workspace, agent_id, user_id, role)

    def archive(self, workspace: dict[str, Any], user_id: str, role: str, agent_id: str) -> dict[str, Any]:
        ws_id = workspace["id"]
        row = self._row(ws_id, agent_id)
        self._must(row, user_id, role, OWNER_OR_ADMIN)
        if not self.engine.db.execute("UPDATE agents SET state = ?, updated_at = ? WHERE id = ? AND workspace_id = ? "
                                      "AND state != ?", (ARCHIVED, now(), agent_id, ws_id, ARCHIVED)):
            raise Conflict("This agent is already in the archive.", code="agent_archived")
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
        """Removes the agent and its versions. What was written to the audit log about it stays there."""
        ws_id = workspace["id"]
        row = self._row(ws_id, agent_id)
        self._must(row, user_id, role, OWNER_OR_ADMIN)
        versions = self.engine.db.scalar("SELECT COUNT(*) FROM agent_versions WHERE agent_id = ? AND workspace_id = ?",
                                         (agent_id, ws_id))
        if not self.engine.db.execute("DELETE FROM agents WHERE id = ? AND workspace_id = ?", (agent_id, ws_id)):
            raise NotFound("Agent not found.")
        self._audit(ws_id, user_id, "agent.delete", agent_id, {"name": row["name"], "state": row["state"],
                                                               "versions": versions})
