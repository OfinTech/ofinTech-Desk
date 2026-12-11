"""Who may open a conversation.

A conversation belongs to the workspace, or to the one person who started it. Those are the two kinds the
assistant's pages, the search and comments serve, and they serve nothing else: a conversation of any other kind is
closed to all three, for everybody, and is reached only through the part of the Desk that made it and under that
part's own rules. The rule is written once, here, so that a kind added later is closed everywhere from its first day
and does not depend on every reader being taught about it.

One kind of private conversation is made by the engine and not by a person: the one in which a Studio agent did
the work of a run. It holds what the agent read with its owner's rights, so it is its owner's and nobody else's
(``desk_engine.workflows.engine``); what the run produced reaches other people through the run, by the rules in
``desk_engine.studio.service``.

The conversation of a Studio agent's **test** run is of a kind of its own (``TEST``) and so is closed here to
everybody, its owner included. What is in it was read from a copy, or from an invented company, and a person who
carried it on in the assistant would be mixing those figures with the workspace's own. It is read through the
test's report and nowhere else.
"""

from __future__ import annotations

from typing import Any

WORKSPACE, PRIVATE = "workspace", "private"
TEST = "test"

# For a query that calls the table ``t``; its one parameter is the reader's id.
OPEN_SQL = "(t.visibility = 'workspace' OR (t.visibility = 'private' AND t.created_by = ?))"


def may_open(thread: dict[str, Any], user_id: str | None) -> bool:
    """Whether this person may list, read, search, write in or comment on the conversation."""
    kind = thread["visibility"]
    return kind == WORKSPACE or (kind == PRIVATE and user_id is not None and thread["created_by"] == user_id)
