"""Who may open a conversation: the one rule (``desk_engine.conversations``) and the places that ask it.

A conversation is the workspace's or one person's. A kind this code does not know is nobody's: not listed, not
read, not found by searching, not commented on and not written in, by anybody, the person who started it included.
That is what lets a part of the Desk keep a conversation of its own kind without teaching every reader about it.
"""

from __future__ import annotations

import unittest

from desk_engine.conversations import may_open

from .helpers import Harness

U, V = "u_one", "u_two"


class TheRule(unittest.TestCase):
    def test_the_workspaces_or_ones_own_and_nothing_else(self) -> None:
        def opens(kind: str, by: str, reader: str | None) -> bool:
            return may_open({"visibility": kind, "created_by": by}, reader)
        self.assertEqual([opens("workspace", U, U), opens("workspace", U, V), opens("workspace", U, None)], [True] * 3)
        self.assertEqual([opens("private", U, U), opens("private", U, V), opens("private", U, None)], [True, False, False])
        for kind in ("test", "", "Workspace", "PRIVATE", "public", "workspace "):
            self.assertEqual([opens(kind, U, U), opens(kind, U, V)], [False, False], kind)


class AKindNobodyKnows(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness(script=["The rent is 4,100.00."])
        self.ws = self.h.setup_workspace()

    def tearDown(self) -> None:
        self.h.close()

    def test_it_is_closed_to_the_person_who_started_it_too(self) -> None:
        h, ws = self.h, self.ws
        tid = h.api("POST", f"/api/w/{ws}/threads", json={"title": "Rent"})["id"]
        h.api("POST", f"/api/w/{ws}/threads/{tid}/messages", json={"text": "What is the rent?"})
        h.wait_run(tid)

        def reach() -> tuple[bool, list[str], int, int]:
            listed = tid in [t["id"] for t in h.api("GET", f"/api/w/{ws}/threads")]
            found = h.api("POST", f"/api/w/{ws}/search", json={"query": "rent", "sources": ["conversations"]})
            read = h.client.get(f"/api/w/{ws}/threads/{tid}").status_code
            comments = h.client.get(f"/api/w/{ws}/comments", params={"target_type": "thread", "target_id": tid}).status_code
            return listed, [c["id"] for c in found["results"]["conversations"]], read, comments

        self.assertEqual(reach(), (True, [tid], 200, 200))
        for kind in ("private", "workspace"):               # the two kinds there are: its own person opens both
            h.engine.db.execute("UPDATE threads SET visibility = ? WHERE id = ?", (kind, tid))
            self.assertEqual(reach(), (True, [tid], 200, 200), kind)
        h.engine.db.execute("UPDATE threads SET visibility = 'a_kind_added_later' WHERE id = ?", (tid,))
        self.assertEqual(reach(), (False, [], 404, 404))
        for method, path, body in (("GET", f"/threads/{tid}/trace", None), ("GET", f"/threads/{tid}/events", None),
                                   ("POST", "/comments", {"target_type": "thread", "target_id": tid, "body": "Seen."}),
                                   ("PATCH", f"/threads/{tid}", {"visibility": "workspace"}),
                                   ("POST", f"/threads/{tid}/messages", {"text": "And the rest?"}),
                                   ("POST", f"/threads/{tid}/stop", None), ("DELETE", f"/threads/{tid}", None)):
            h.api(method, f"/api/w/{ws}{path}", expect=404, **({"json": body} if body else {}))
        self.assertEqual(h.engine.db.scalar("SELECT COUNT(*) FROM messages WHERE thread_id = ?", (tid,)), 2)


if __name__ == "__main__":
    unittest.main()
