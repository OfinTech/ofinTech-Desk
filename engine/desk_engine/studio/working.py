"""Agent Studio: a working copy, which is what a person had in the builder and has not saved.

The builder keeps what is being typed with the Desk, a moment after each change, so that closing the window or
losing the connection loses nothing. That copy is scratch work and nothing else:

* **It is its author's alone.** It is kept under the workspace, the person and a slot (a new agent, a new team, or
  one record that person owns), and it is given back to that person and to nobody else, an admin included.
* **It is never a version and never runs.** Nothing here is validated as a configuration, compiled, switched on or
  shown to anybody. Saving in the builder goes through the record's own route, which is where every rule on what
  an agent may hold is applied; the working copy is then thrown away.
* **It holds no secret.** What a configuration would be refused for is refused here too, before it is kept: a text
  that looks like a credential, a card number or a bank identifier.
* **It is something a browser can read back.** A number that is not one (the "not a number" and the infinities a
  hand-written request can carry) is refused: kept, it could not be given back, and the builder would not open.

It is small (one JSON object, 64 KB), there are forty of them for one person in one workspace at most, and a
record that is deleted takes its working copies with it.
"""

from __future__ import annotations

import math
import re
from typing import TYPE_CHECKING, Any

from ..db import dumps, loads, now
from ..errors import Forbidden, Invalid, NotFound
from ..memory import secret_in

if TYPE_CHECKING:
    from ..app import Engine

NEW, NEW_TEAM = "new", "new-team"
SLOT = re.compile(r"^(?:new|new-team|ag_[0-9a-f]{20})$")
MAX_BYTES = 64_000
KEPT = 40                      # for one person in one workspace; the oldest gives way


def _slot(engine: Engine, ws_id: str, user_id: str, slot: str) -> str:
    """The slot as asked for, when it is one this person may keep a copy in: a new agent, a new team, or a record
    of this workspace that is theirs."""
    if not SLOT.fullmatch(slot):
        raise NotFound("No such working copy.")
    if slot not in (NEW, NEW_TEAM):
        agent = engine.db.one("SELECT owner_id FROM agents WHERE id = ? AND workspace_id = ?", (slot, ws_id))
        if agent is None:
            raise NotFound("Agent not found.")
        if agent["owner_id"] != user_id:
            raise Forbidden("Only its owner changes an agent, so only its owner keeps a working copy of it.",
                            code="not_agent_owner")
    return slot


def _numbers_are_numbers(value: Any) -> bool:
    """Whether every number in a JSON value is finite."""
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(_numbers_are_numbers(v) for v in value.values())
    if isinstance(value, list):
        return all(_numbers_are_numbers(v) for v in value)
    return True


def read(engine: Engine, ws_id: str, user_id: str, slot: str) -> dict[str, Any]:
    """What this person keeps in a slot. Nothing kept is an answer and not an error: the builder asks every time it
    opens, and most of the time there is nothing. ``config`` is then None."""
    slot = _slot(engine, ws_id, user_id, slot)
    row = engine.db.one("SELECT slot, config, base_version, updated_at FROM agent_working_copies WHERE workspace_id = ? AND "
                        "user_id = ? AND slot = ?", (ws_id, user_id, slot))
    if row is None:
        return {"slot": slot, "config": None, "base_version": None, "updated_at": None}
    return {"slot": row["slot"], "config": loads(row["config"], {}), "base_version": row["base_version"],
            "updated_at": row["updated_at"]}


def keep(engine: Engine, ws_id: str, user_id: str, slot: str, config: Any, base_version: int | None) -> dict[str, Any]:
    slot = _slot(engine, ws_id, user_id, slot)
    if not isinstance(config, dict):
        raise Invalid("A working copy is one object.", details=[{"field": "config", "message": "send the builder's draft"}])
    if not _numbers_are_numbers(config):
        raise Invalid("This is not kept: it holds a number that is not a number.",
                      details=[{"field": "config", "message": "every number must be finite"}])
    text = dumps(config)
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise Invalid("This is too large to keep as a working copy.",
                      details=[{"field": "config", "message": f"at most {MAX_BYTES:,} bytes"}])
    found = secret_in(text)
    if found:
        # said without repeating it, as a configuration's own refusal is
        raise Invalid(f"This is not kept: it looks like it holds {found}. An agent's definition never holds a secret.",
                      details=[{"field": "config", "message": f"looks like {found}"}])
    ts = now()
    with engine.db.tx() as c:
        c.execute("INSERT INTO agent_working_copies (workspace_id, user_id, slot, config, base_version, updated_at) VALUES "
                  "(?, ?, ?, ?, ?, ?) ON CONFLICT (workspace_id, user_id, slot) DO UPDATE SET config = excluded.config, "
                  "base_version = excluded.base_version, updated_at = excluded.updated_at",
                  (ws_id, user_id, slot, text, base_version, ts))
        c.execute("DELETE FROM agent_working_copies WHERE workspace_id = ? AND user_id = ? AND slot NOT IN (SELECT slot FROM "
                  "agent_working_copies WHERE workspace_id = ? AND user_id = ? ORDER BY updated_at DESC LIMIT ?)",
                  (ws_id, user_id, ws_id, user_id, KEPT))
    return {"slot": slot, "updated_at": ts}


def forget(engine: Engine, ws_id: str, user_id: str, slot: str) -> None:
    if not SLOT.fullmatch(slot):
        raise NotFound("No such working copy.")
    engine.db.execute("DELETE FROM agent_working_copies WHERE workspace_id = ? AND user_id = ? AND slot = ?",
                      (ws_id, user_id, slot))


def forget_all_of(cursor: Any, ws_id: str, agent_id: str) -> None:
    """A record that is deleted takes every working copy of it along, in the transaction that deletes it."""
    cursor.execute("DELETE FROM agent_working_copies WHERE workspace_id = ? AND slot = ?", (ws_id, agent_id))
