"""Agent Studio, approvals and activity: who decides what an agent asked for, what the decision is held to, and how
what an agent did is told.

What the step was asked to prove, each with its own test below: an approval cannot be bypassed; it cannot be reused
after it expires; it is not kept after the recipient changes. And around them: what is written beside an agent's
approval and that the approval's own digest is what it always was, an agent or the workspace's data changed while
a result waited, asking for changes, a comment, an approval nobody decided, what each person reads on the card,
and the activity of a run and of the workspace.

There are five people on a Team Server: the workspace's owner Olive (an admin of it), the editor whose agents these
are, a second editor, an admin and a viewer. The model is a script (``FakeLLM``). Every person, company and figure
is invented.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import socket
import time
import unittest
from typing import Any
from unittest import mock

from starlette.testclient import TestClient

from desk_engine.approvals import canonical_digest
from desk_engine.data import store
from desk_engine.studio import activity, review, schedule

from .helpers import FakeLLM, Harness

PW = "Correct-Horse-9"
ORIGIN = {"origin": "https://desk.example.com"}
MODEL = f"{FakeLLM.BASE}/chat/completions"
SUM = ("calc_arithmetic", {"steps": [{"label": "Total owed", "operation": "add", "values": [1200, 300]}]})
RESULT = "Northwind owes 48,211.07 and Juniper Builders 404,011.47; 452,222.54 is overdue."
TELL = ("message_colleague", {"member": "second@alpha.test", "message": "Northwind owes 48,211.07."})


def cfg(**over: Any) -> dict[str, Any]:
    return {"name": "Overdue invoices", "description": "Reviews what customers owe.",
            "responsibilities": ["Add up what is overdue."], "instructions": "Use exact arithmetic.",
            "abilities": ["calc_arithmetic", "search_workspace"], "output": {"recipients": "everyone"}} | over


class Team(unittest.TestCase):
    def setUp(self) -> None:
        env = mock.patch.dict(os.environ, {"DESK_LLM_RETRIES": "0"})
        env.start()
        self.addCleanup(env.stop)
        public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]      # the fake model has a public address
        for target in ("desk_engine.security.socket.getaddrinfo", "desk_engine.egress.socket.getaddrinfo"):
            patcher = mock.patch(target, return_value=public)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.h = Harness("server", script=[])
        self.addCleanup(self.h.close)
        self.engine = self.h.engine
        self.db = self.engine.db
        owner = self.h.client
        self.assertEqual(owner.post("/api/auth/signup", json={"email": "owner@alpha.test", "name": "Olive", "password": PW}).status_code, 200)
        self.ws = owner.post("/api/workspaces", json={"name": "Alpha Ltd", "base_currency": "SAR", "timezone": "Asia/Riyadh"},
                             headers=ORIGIN).json()["id"]
        self.h.ws = self.ws
        self.clients = {"owner": owner}
        for key, role in (("editor", "editor"), ("second", "editor"), ("admin", "admin"), ("viewer", "viewer")):
            self.join(key, role)
        self.ids = {k: c.get("/api/session").json()["user"]["id"] for k, c in self.clients.items()}
        self.call("owner", "POST", "/providers", 200, json={"kind": "openai_compatible", "label": "Fake",
                                                            "base_url": "https://llm.test/v1", "api_key": "sk-test"})

        async def stop() -> None:           # the scheduler comes round when a test says so
            task = self.engine._background[0]
            task.cancel()
            with contextlib.suppress(BaseException):
                await task
        self.h.client.portal.call(stop)

    # -- people ------------------------------------------------------------------------------------------------
    def join(self, key: str, role: str) -> None:
        inv = self.clients["owner"].post(f"/api/w/{self.ws}/invites", json={"email": f"{key}@alpha.test", "role": role},
                                         headers=ORIGIN).json()
        c = TestClient(self.h.app, base_url="https://desk.example.com")
        c.portal = self.h.client.portal
        self.assertEqual(c.post("/api/auth/signup", json={"email": f"{key}@alpha.test", "name": key.title(), "password": PW,
                                                           "invite_token": inv["link"].rsplit("/", 1)[1]}).status_code, 200)
        self.clients[key] = c

    def call(self, who: str, method: str, path: str, expect: int, **kw: Any) -> Any:
        r = self.clients[who].request(method, f"/api/w/{self.ws}{path}", headers=ORIGIN, **kw)
        self.assertEqual(r.status_code, expect, (who, method, path, r.text[:400]))
        return r.json() if r.content else None

    def told(self, who: str) -> list[str]:
        return [n["title"] for n in self.db.all("SELECT title FROM notifications WHERE workspace_id = ? AND user_id = ? "
                                                "ORDER BY created_at, rowid", (self.ws, self.ids[who]))]

    def everything_told(self) -> str:
        return " | ".join(n["title"] for n in self.db.all("SELECT title FROM notifications WHERE workspace_id = ?", (self.ws,)))

    # -- agents and their runs ---------------------------------------------------------------------------------
    def agent(self, who: str = "editor", **over: Any) -> str:
        aid = self.call(who, "POST", "/agents", 200, json={"config": cfg(**over)})["id"]
        self.call(who, "POST", f"/agents/{aid}/activate", 200)
        return aid

    def start(self, aid: str, who: str = "editor") -> str:
        return self.call(who, "POST", f"/agents/{aid}/run", 200)["run_id"]

    def status(self, run_id: str) -> str:
        return self.db.scalar("SELECT status FROM workflow_runs WHERE id = ?", (run_id,))

    def row(self, run_id: str) -> dict[str, Any]:
        return self.db.one("SELECT * FROM workflow_runs WHERE id = ?", (run_id,)) or {}

    def until(self, what: Any, timeout: float = 10) -> None:
        """Waits for something the engine does on its own loop, which is another thread than the test's. Once it
        holds, the loop is let come round once more before the test goes on: what made it hold was written in the
        middle of a function of the engine, and that function, with what it left to be done a moment later, has
        then run to its end. A test that next reads what the same function writes after it reads it then, and not
        in the moment before, which a busy machine makes long enough to fall into."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if what():
                self.h.client.portal.call(asyncio.sleep, 0)
                return
            time.sleep(0.02)
        raise AssertionError("it did not happen in time")

    def waits(self, aid: str, script: list[Any] | None = None, who: str = "editor") -> tuple[str, dict[str, Any]]:
        """A run of the agent, up to the moment it waits for somebody's decision. The run, and what it waits for."""
        self.h.llm.script = list(script if script is not None else [RESULT])
        run_id = self.start(aid, who)
        self.until(lambda: self.status(run_id) == "waiting_approval" and self.pending(run_id))
        return run_id, self.pending(run_id)[0]

    def pending(self, run_id: str) -> list[dict[str, Any]]:
        return self.db.all("SELECT a.* FROM approvals a JOIN agent_approvals b ON b.approval_id = a.id WHERE b.run_id = ? AND "
                           "a.status = 'pending' ORDER BY a.created_at", (run_id,))

    def approval(self, approval_id: str) -> dict[str, Any]:
        return self.db.one("SELECT * FROM approvals WHERE id = ?", (approval_id,)) or {}

    def bound(self, approval_id: str) -> dict[str, Any]:
        return self.db.one("SELECT * FROM agent_approvals WHERE approval_id = ?", (approval_id,)) or {}

    def decide(self, who: str, approval_id: str, expect: int = 200, approve: bool = True, **more: Any) -> Any:
        return self.call(who, "POST", f"/approvals/{approval_id}/decide", expect, json={"approve": approve} | more)

    def card(self, who: str, approval_id: str, expect: int = 200) -> dict[str, Any]:
        return self.call(who, "GET", f"/agent-approvals/{approval_id}", expect)

    def ended(self, run_id: str, *statuses: str) -> dict[str, Any]:
        wanted = set(statuses) or {"done", "failed", "stopped", "rejected"}
        self.until(lambda: self.status(run_id) in wanted)
        return self.row(run_id)

    def tick(self) -> None:
        self.h.client.portal.call(self.engine.workflows.tick)

    def in_the_loop(self, what: Any) -> Any:
        """Something done where the engine does it, on its own loop."""
        async def do() -> Any:
            return what()
        return self.h.client.portal.call(do)

    def audited(self, action: str) -> list[dict[str, Any]]:
        rows = self.db.all("SELECT user_id, target, detail, approval_id FROM audit_log WHERE workspace_id = ? AND action = ? "
                           "ORDER BY id", (self.ws, action))
        return [{"by": r["user_id"], "target": r["target"], "approval_id": r["approval_id"]}
                | (json.loads(r["detail"]) if r["detail"] else {}) for r in rows]

    def delivered(self) -> list[str]:
        """What the delivery step of any run told anybody: the app's own notices that carry a result."""
        return [n["title"] for n in self.db.all("SELECT title FROM notifications WHERE workspace_id = ? AND kind = 'workflow' "
                                                "AND title LIKE 'Overdue invoices: %' ORDER BY created_at, rowid", (self.ws,))]

    def messages_sent(self) -> list[str]:
        return [n["title"] for n in self.db.all("SELECT title FROM notifications WHERE workspace_id = ? AND kind = 'message' "
                                                "ORDER BY created_at, rowid", (self.ws,))]


# ---------------------------------------------------------------------------------------------------------------------
class TheStatements(Team):
    """The three things the step was asked to prove."""

    def test_an_approval_cannot_be_bypassed(self) -> None:
        aid = self.agent()
        run_id, asked = self.waits(aid)
        self.assertEqual((asked["tool"], asked["requested_by"]), ("workflow.approval", self.ids["editor"]))
        self.assertEqual(self.delivered(), [])                                 # nothing goes out while it waits
        # nobody but the agent's owner and the workspace's admins decides it, whatever their role says elsewhere
        self.assertEqual(self.decide("viewer", asked["id"], 403)["error"], "forbidden")
        self.assertEqual(self.decide("second", asked["id"], 403)["error"], "approval_not_yours")
        self.assertEqual(self.decide("second", asked["id"], 403, approve=False)["error"], "approval_not_yours")
        self.assertEqual([(a["by"], a["reason"]) for a in self.audited("approval.denied")],
                         [(self.ids["viewer"], "needs_editor"), (self.ids["second"], "not_the_owner_or_an_admin"),
                          (self.ids["second"], "not_the_owner_or_an_admin")])
        self.assertEqual(self.call("second", "POST", f"/agent-approvals/{asked['id']}/changes", 403, json={"text": "Shorter."})["error"],
                         "approval_not_yours")
        self.assertEqual((self.status(run_id), self.approval(asked["id"])["status"]), ("waiting_approval", "pending"))
        # a decision on another run's approval releases that run and no other
        other = self.agent(name="Second agent")
        other_run, other_asked = self.waits(other, ["Nothing is overdue."])
        self.decide("editor", other_asked["id"])
        self.ended(other_run, "done")
        self.assertEqual((self.status(run_id), self.approval(asked["id"])["status"]), ("waiting_approval", "pending"))
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM notifications WHERE title LIKE 'Second agent: Nothing is overdue.%'"), 5)
        # the owner cannot start another run past it, and the engine itself does not go on without the decision:
        # told that the approval was given when it was not, it takes nothing and delivers nothing
        self.assertEqual(self.call("editor", "POST", f"/agents/{aid}/run", 409)["error"], "agent_running")

        async def forged() -> None:
            await self.engine.workflows.on_approval(self.approval(asked["id"]), True)
        self.h.client.portal.call(forged)
        self.assertEqual(self.delivered(), [])
        self.assertEqual((self.status(run_id), self.audited("approval.replayed")[-1]["approval_id"]), ("failed", asked["id"]))
        # an action the agent proposes inside its work waits the same way: nothing is sent until it is approved
        teller = self.agent(name="Teller", abilities=["calc_arithmetic", "message_colleague"], output={"recipients": "me"})
        tell_run, tell = self.waits(teller, [[TELL], "I told them."])
        self.assertEqual((tell["tool"], self.messages_sent()), ("message_colleague", []))
        self.assertEqual(self.decide("second", tell["id"], 403)["error"], "approval_not_yours")
        self.decide("admin", tell["id"])
        self.ended(tell_run, "done")
        self.assertEqual(self.messages_sent(), ["From Teller, an agent of Editor: Northwind owes 48,211.07."])
        self.assertEqual(self.approval(tell["id"])["status"], "executed")
        # used once: it cannot be decided again, and it cannot be taken again
        self.assertEqual(self.decide("admin", tell["id"], 409)["error"], "approval_decided")
        self.assertEqual(self.in_the_loop(lambda: self.engine.approvals.claim(
            approval_id=tell["id"], workspace_id=self.ws, tool="message_colleague", requested_by=self.ids["editor"],
            arguments=TELL[1], executor=self.ids["admin"])), "replayed")
        self.assertEqual(self.messages_sent(), ["From Teller, an agent of Editor: Northwind owes 48,211.07."])

    def test_an_approval_cannot_be_reused_after_it_expires(self) -> None:
        aid = self.agent()
        run_id, asked = self.waits(aid)
        self.assertAlmostEqual(asked["expires_at"], asked["created_at"] + 24 * 3600, delta=1)
        self.db.execute("UPDATE approvals SET expires_at = ? WHERE id = ?", (time.time() - 1, asked["id"]))
        # its time is over: the card says so and offers no decision, and a decision is refused
        seen = self.card("editor", asked["id"])
        self.assertEqual((seen["expired"], seen["can"]["decide"], seen["can"]["changes"]), (True, False, False))
        self.assertEqual(self.decide("editor", asked["id"], 409)["error"], "approval_expired")
        self.assertEqual((self.approval(asked["id"])["status"], self.delivered()), ("expired", []))
        # it is closed now, for a request for changes as for a second decision
        self.assertEqual(self.call("editor", "POST", f"/agent-approvals/{asked['id']}/changes", 409, json={"text": "Shorter."})["error"],
                         "approval_decided")
        self.assertEqual(self.decide("editor", asked["id"], 409, approve=False)["error"], "approval_decided")
        # and its run does not go on waiting for a decision nobody can give any more
        run = self.row(run_id)
        self.assertEqual((run["status"], run["reason"], run["error"]), ("stopped", "undecided", schedule.WORDS["undecided"]))
        told = "Agent 'Overdue invoices': nobody decided in time, so its run was ended."
        self.assertEqual([t for t in self.told("editor") if "nobody decided" in t], [told])
        # the same when nobody even tried: the scheduler closes it at its expiry and tells the owner once
        run_id, asked = self.waits(aid)
        self.tick()
        self.assertEqual((self.status(run_id), self.approval(asked["id"])["status"]), ("waiting_approval", "pending"))   # not yet
        self.db.execute("UPDATE approvals SET expires_at = ? WHERE id = ?", (time.time() - 1, asked["id"]))
        self.tick()
        self.tick()
        self.assertEqual((self.row(run_id)["status"], self.row(run_id)["reason"], self.approval(asked["id"])["status"]),
                         ("stopped", "undecided", "expired"))
        self.assertEqual([t for t in self.told("editor") if "nobody decided" in t], [told, told])     # once for each run
        self.assertEqual([(a["reason"], a["run_id"]) for a in self.audited("approval.expired") if a.get("reason") == "undecided"],
                         [("undecided", run_id)])
        self.assertEqual(self.decide("editor", asked["id"], 409)["error"], "approval_decided")
        # an approval that was given and not yet used when its time ran out is not used either
        teller = self.agent(name="Teller", abilities=["calc_arithmetic", "message_colleague"], output={"recipients": "me"})
        tell_run, tell = self.waits(teller, [[TELL], "I told them."])
        self.db.execute("UPDATE approvals SET status = 'approved', decided_by = ?, decided_at = ?, expires_at = ? WHERE id = ?",
                        (self.ids["editor"], time.time(), time.time() - 1, tell["id"]))
        self.assertEqual(self.in_the_loop(lambda: self.engine.approvals.claim(
            approval_id=tell["id"], workspace_id=self.ws, tool="message_colleague", requested_by=self.ids["editor"],
            arguments=TELL[1], executor=self.ids["editor"])), "expired")
        self.assertEqual((self.approval(tell["id"])["status"], self.messages_sent()), ("expired", []))
        self.assertEqual(self.delivered(), [])

    def test_an_approval_is_not_kept_after_the_recipient_changes(self) -> None:
        # 1. a result for the workspace's editors, and one of them is made a viewer while it waits
        aid = self.agent(output={"recipients": "editors"})
        run_id, asked = self.waits(aid)
        shown = self.card("editor", asked["id"])
        self.assertEqual(sorted((p["name"], p["role"], tuple(p["how"])) for p in shown["recipients"]),
                         [("Admin", "admin", ("in_app",)), ("Editor", "editor", ("in_app",)), ("Olive", "owner", ("in_app",)),
                          ("Second", "editor", ("in_app",))])
        self.assertIsNone(shown["still"])
        self.clients["owner"].patch(f"/api/w/{self.ws}/members/{self.ids['second']}", json={"role": "viewer"}, headers=ORIGIN)
        self.assertEqual(self.card("editor", asked["id"])["still"], "recipients_changed")     # said before anybody presses
        refused = self.decide("editor", asked["id"], 409)
        self.assertEqual((refused["error"], refused["message"]), ("approval_recipients_changed", schedule.WORDS["recipients_changed"]))
        run = self.row(run_id)
        self.assertEqual((run["status"], run["reason"]), ("stopped", "recipients_changed"))
        self.assertEqual((self.approval(asked["id"])["status"], self.bound(asked["id"])["void"], self.delivered()),
                         ("expired", "recipients_changed", []))
        self.assertEqual([(a["reason"], a["by"], a["agent_id"]) for a in self.audited("approval.expired")],
                         [("recipients_changed", self.ids["editor"], aid)])
        closed = self.card("editor", asked["id"])
        self.assertEqual((closed["status"], closed["void"], closed["can"]["decide"], closed["history"][-1]["reason"]),
                         ("expired", "recipients_changed", False, "recipients_changed"))
        # 1b. it is who they are that counts, not how many: one editor fewer and one more is not the same four
        run_id, asked = self.waits(aid)
        named = sorted(p["name"] for p in json.loads(self.bound(asked["id"])["recipients"]))
        self.clients["owner"].patch(f"/api/w/{self.ws}/members/{self.ids['viewer']}", json={"role": "editor"}, headers=ORIGIN)
        self.clients["owner"].patch(f"/api/w/{self.ws}/members/{self.ids['admin']}", json={"role": "viewer"}, headers=ORIGIN)
        now = sorted(p["name"] for p in review.reach(self.engine, self.row(run_id), "review", "workflow.approval", {}))
        self.assertEqual((named, now), (["Admin", "Editor", "Olive"], ["Editor", "Olive", "Viewer"]))
        self.assertEqual(self.decide("editor", asked["id"], 409)["error"], "approval_recipients_changed")
        self.clients["owner"].patch(f"/api/w/{self.ws}/members/{self.ids['admin']}", json={"role": "admin"}, headers=ORIGIN)
        self.clients["owner"].patch(f"/api/w/{self.ws}/members/{self.ids['viewer']}", json={"role": "viewer"}, headers=ORIGIN)
        # 2. a result for everyone, and somebody joins the workspace while it waits
        everyone = self.agent(name="For everyone")
        run_id, asked = self.waits(everyone)
        self.join("newcomer", "viewer")
        self.assertEqual(self.decide("admin", asked["id"], 409)["error"], "approval_recipients_changed")
        self.assertEqual((self.row(run_id)["status"], self.row(run_id)["reason"]), ("stopped", "recipients_changed"))
        # 3. a message to a colleague, and the colleague leaves the workspace while it waits
        teller = self.agent(name="Teller", abilities=["calc_arithmetic", "message_colleague"], output={"recipients": "me"})
        tell_run, tell = self.waits(teller, [[TELL], "I told them."])
        self.assertEqual([(p["name"], p["how"]) for p in self.card("editor", tell["id"])["recipients"]], [("Second", ["in_app"])])
        self.clients["owner"].delete(f"/api/w/{self.ws}/members/{self.ids['second']}", headers=ORIGIN)
        self.assertEqual(self.decide("editor", tell["id"], 409)["error"], "approval_recipients_changed")
        self.assertEqual((self.row(tell_run)["status"], self.row(tell_run)["reason"], self.messages_sent()),
                         ("stopped", "recipients_changed", []))
        self.assertEqual(self.asked_of_the_model(), 4)                         # one answer for each run, and not a word more
        # 4. nobody changed: it is approved, and it reaches the people the card named and nobody else
        run_id, asked = self.waits(everyone)
        named = sorted(p["id"] for p in self.card("admin", asked["id"])["recipients"])
        self.decide("admin", asked["id"])
        self.ended(run_id, "done")
        reached = sorted(n["user_id"] for n in self.db.all("SELECT user_id FROM notifications WHERE title LIKE 'For everyone: %'"))
        self.assertEqual((reached, len(reached)), (named, 5))                  # Second has left; the newcomer is one of them
        # 5. the same is asked at the moment an approval is used, not only when it is given: one that was approved
        #    and whose people changed before it was taken is not taken
        run_id, asked = self.waits(everyone)
        self.db.execute("UPDATE approvals SET status = 'approved', decided_by = ?, decided_at = ? WHERE id = ?",
                        (self.ids["admin"], time.time(), asked["id"]))
        self.clients["owner"].delete(f"/api/w/{self.ws}/members/{self.ids['viewer']}", headers=ORIGIN)
        self.assertEqual(self.in_the_loop(lambda: self.engine.approvals.claim(
            approval_id=asked["id"], workspace_id=self.ws, tool="workflow.approval", requested_by=self.ids["editor"],
            arguments={"step": 1}, executor=self.ids["admin"])), "changed")
        self.assertEqual((self.row(run_id)["status"], self.row(run_id)["reason"], self.bound(asked["id"])["void"]),
                         ("stopped", "recipients_changed", "recipients_changed"))
        self.assertEqual(len(self.delivered()), 0)

    def asked_of_the_model(self) -> int:
        return len(self.h.router.find(MODEL, "POST"))


# ---------------------------------------------------------------------------------------------------------------------
class WhatItIsHeldTo(Team):
    """What is written beside an agent's approval, and what makes it void."""

    def test_what_it_was_asked_for_is_written_beside_it_and_its_own_digest_is_what_it_always_was(self) -> None:
        # the digest of an approval: these two values were worked out with the function as it was before this step
        self.assertEqual(canonical_digest("ws_1", "u_1", "gmail_send", {"to": "a@b.test", "subject": "s", "body": "b"}),
                         "81290741bc04e065aa6d609674eb5fa660fdd45e3c292540ec88b12ae1040a4a")
        self.assertEqual(canonical_digest("ws_1", None, "workflow.approval", {"step": 2}),
                         "75f81e1c045d5c70d02a9a6dfc95ec63b0b9be04aa6f4950c9a5948057a539dc")
        aid = self.agent()
        run_id, asked = self.waits(aid)
        self.assertEqual(asked["args_digest"], canonical_digest(self.ws, self.ids["editor"], "workflow.approval", {"step": 1}))
        # the approval's own row says that something waits, and holds nothing of the result
        self.assertEqual(asked["summary"], "Agent 'Overdue invoices': its result waits to be read before it is delivered.")
        self.assertNotIn("48,211.07", json.dumps(asked))
        beside = self.bound(asked["id"])
        self.assertEqual((beside["agent_id"], beside["run_id"], beside["version"], beside["kind"], beside["round"], beside["void"]),
                         (aid, run_id, 1, "review", 0, None))
        self.assertEqual(beside["data_mark"], review.data_mark(self.engine, self.ws))
        self.assertEqual(sorted(p["name"] for p in json.loads(beside["recipients"])), ["Admin", "Editor", "Olive", "Second", "Viewer"])
        # the people who decide it are told, with nothing of what it says, and nobody else is
        asks = "Approval needed: agent 'Overdue invoices' – its result waits to be read"
        self.assertEqual({who: asks in self.told(who) for who in self.clients},
                         {"owner": True, "editor": True, "admin": True, "second": False, "viewer": False})
        self.assertNotIn("48,211.07", self.everything_told())
        # an approval that is not an agent's has nothing beside it and is decided as it always was: by any editor
        thread = self.call("second", "POST", "/threads", 200, json={})["id"]
        self.h.llm.script = [[("message_colleague", {"member": "viewer@alpha.test", "message": "Lunch at one."})], "Sent."]
        self.call("second", "POST", f"/threads/{thread}/messages", 200, json={"text": "Tell the viewer about lunch."})
        self.until(lambda: self.db.one("SELECT 1 FROM approvals WHERE tool = 'message_colleague' AND status = 'pending'"))
        plain = self.db.one("SELECT * FROM approvals WHERE tool = 'message_colleague'") or {}
        self.assertEqual((self.bound(plain["id"]), review.belongs(self.engine, plain)), ({}, None))
        self.assertIn("Lunch at one.", plain["summary"])
        listed = {a["id"]: a for a in self.call("editor", "GET", "/approvals", 200)}
        self.assertEqual((listed[plain["id"]]["can_decide"], listed[plain["id"]]["arguments"]["message"], "hidden" in listed[plain["id"]]),
                         (True, "Lunch at one.", False))
        self.assertEqual(self.call("editor", "GET", f"/agent-approvals/{plain['id']}", 404)["error"], "not_found")
        self.assertEqual(self.call("editor", "POST", f"/agent-approvals/{plain['id']}/changes", 404, json={"text": "Later."})["error"],
                         "not_found")
        self.decide("editor", plain["id"])
        self.until(lambda: self.approval(plain["id"])["status"] == "executed")
        self.assertEqual(self.messages_sent(), ["From Second: Lunch at one."])
        # the same for the approval step of a workflow, which is a run of the same engine with no agent behind it
        flow = self.call("editor", "POST", "/workflows", 200, json={"name": "Weekly check", "enabled": True, "definition": {
            "trigger": {"type": "manual"}, "steps": [
                {"id": "ok", "name": "Sign-off", "type": "approval", "message": "Close the week?"},
                {"id": "tell", "name": "Tell", "type": "notify", "message": "The week is closed.", "recipients": "me"}]}})
        flow_run = self.call("editor", "POST", f"/workflows/{flow['id']}/run", 200, json={"input": ""})["run_id"]
        self.until(lambda: self.db.one("SELECT 1 FROM approvals WHERE source_id = ? AND status = 'pending'", (flow_run,)))
        step = self.db.one("SELECT * FROM approvals WHERE source_id = ?", (flow_run,)) or {}
        self.assertEqual((review.belongs(self.engine, step), self.bound(step["id"]), step["summary"]),
                         (None, {}, "Weekly check: Close the week?"))
        self.assertEqual({a["id"]: a for a in self.call("viewer", "GET", "/approvals", 200)}[step["id"]]["summary"],
                         "Weekly check: Close the week?")
        self.assertIn("Approval needed: Weekly check – Sign-off", self.told("second"))      # every editor is told, as before
        self.decide("second", step["id"])
        self.until(lambda: self.status(flow_run) == "done")
        # and the agent's own approval is still there to be decided
        self.decide("editor", asked["id"])
        self.ended(run_id, "done")
        self.assertEqual(len(self.delivered()), 5)

    def test_the_agent_was_changed_while_its_result_waited(self) -> None:
        aid = self.agent()
        # 1. only its timetable is changed: it does the same work for the same people, and the approval stands
        run_id, asked = self.waits(aid)
        self.call("editor", "PUT", f"/agents/{aid}", 200, json={"config": cfg(schedule={"type": "schedule", "cron": "0 8 * * 1"})})
        self.assertEqual(self.call("editor", "POST", f"/agents/{aid}/activate", 200)["active_version"], 2)
        self.assertIsNone(self.card("editor", asked["id"])["still"])
        self.decide("editor", asked["id"])
        self.assertEqual((self.ended(run_id, "done")["agent_version"], len(self.delivered())), (1, 5))
        # 2. what it is told to do is changed: what waits was made by an agent that is no longer the one at work
        run_id, asked = self.waits(aid)
        self.assertEqual(self.bound(asked["id"])["version"], 2)
        self.call("editor", "PUT", f"/agents/{aid}", 200, json={"config": cfg(
            schedule={"type": "schedule", "cron": "0 8 * * 1"}, instructions="Round to thousands.")})
        self.assertIsNone(self.card("editor", asked["id"])["still"])           # saved, not switched on: nothing has changed
        self.call("editor", "POST", f"/agents/{aid}/activate", 200)
        self.assertEqual(self.card("editor", asked["id"])["still"], "agent_changed")
        refused = self.decide("editor", asked["id"], 409)
        self.assertEqual((refused["error"], refused["message"]), ("approval_agent_changed", schedule.WORDS["agent_changed"]))
        self.assertEqual((self.row(run_id)["status"], self.row(run_id)["reason"], len(self.delivered())),
                         ("stopped", "agent_changed", 5))
        # 2b. the same when all that differs is what it can use: an ability more is another agent
        run_id, asked = self.waits(aid)
        self.call("editor", "PUT", f"/agents/{aid}", 200, json={"config": cfg(
            schedule={"type": "schedule", "cron": "0 8 * * 1"}, instructions="Round to thousands.",
            abilities=["calc_arithmetic", "search_workspace", "list_datasets"])})
        self.call("editor", "POST", f"/agents/{aid}/activate", 200)
        self.assertEqual(self.decide("admin", asked["id"], 409)["error"], "approval_agent_changed")
        self.assertEqual(self.row(run_id)["reason"], "agent_changed")
        # 3. who it is for is changed, and nobody tries to decide: the scheduler closes it when it comes round
        run_id, asked = self.waits(aid)
        self.call("editor", "PUT", f"/agents/{aid}", 200, json={"config": cfg(
            schedule={"type": "schedule", "cron": "0 8 * * 1"}, instructions="Round to thousands.",
            abilities=["calc_arithmetic", "search_workspace", "list_datasets"], output={"recipients": "admins"})})
        self.call("editor", "POST", f"/agents/{aid}/activate", 200)
        self.tick()
        self.assertEqual((self.row(run_id)["status"], self.row(run_id)["reason"], self.approval(asked["id"])["status"]),
                         ("stopped", "agent_changed", "expired"))
        self.assertIn(f"Agent 'Overdue invoices': {schedule.WORDS['agent_changed']}", self.told("editor"))
        # 4. a run that was still at work when its agent was changed never gets as far as asking
        gate_run = self.gated(aid)
        self.call("editor", "PUT", f"/agents/{aid}", 200, json={"config": cfg(instructions="Round to millions.")})
        self.call("editor", "POST", f"/agents/{aid}/activate", 200)
        self.open_the_gate()
        run = self.ended(gate_run, "stopped")
        self.assertEqual((run["reason"], run["error"]), ("agent_changed", schedule.WORDS["agent_changed"]))
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM approvals a JOIN agent_approvals b ON b.approval_id = a.id "
                                        "WHERE b.run_id = ? AND a.status = 'pending'", (gate_run,)), 0)
        self.assertEqual(len(self.delivered()), 5)
        # 5. the same for an action it proposes while it works
        teller = self.agent(name="Teller", abilities=["calc_arithmetic", "message_colleague"], output={"recipients": "me"})
        gate_run = self.gated(teller, [[TELL], "I told them."])
        self.call("editor", "PUT", f"/agents/{teller}", 200, json={"config": cfg(
            name="Teller", abilities=["calc_arithmetic", "message_colleague"], output={"recipients": "me"},
            responsibilities=["Tell nobody."])})
        self.call("editor", "POST", f"/agents/{teller}/activate", 200)
        self.open_the_gate()
        run = self.ended(gate_run, "stopped")
        self.assertEqual((run["reason"], self.messages_sent()), ("agent_changed", []))
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM approvals WHERE status = 'pending'"), 0)

    def gated(self, aid: str, script: list[Any] | None = None) -> str:
        """A run whose model answers when the test opens the gate."""

        import httpx2 as httpx

        self.gate = asyncio.Event()

        async def held(request: httpx.Request) -> httpx.Response:
            await self.gate.wait()
            return self.h.llm.handle(request)
        self.h.router.add("POST", MODEL, held)
        self.h.llm.script = list(script or [RESULT])
        run_id = self.start(aid)
        self.until(lambda: self.status(run_id) == "waiting" and self.h.router.find(MODEL, "POST"))
        return run_id

    def open_the_gate(self) -> None:
        self.h.client.portal.call(self.gate.set)
        self.h.router.handlers.pop()

    def test_the_workspaces_data_changed_while_its_result_waited(self) -> None:
        columns = [{"key": "c0", "name": "Customer", "type": "text"}, {"key": "c1", "name": "Owed", "type": "number"}]
        ledger = store.create_dataset(self.engine, self.ws, name="Open invoices", source="upload", columns=columns,
                                      rows=[["Northwind", 48211.07], ["Juniper Builders", 404011.47]])
        aid = self.agent()
        # 1. nothing changed: the card says what the result was worked out from, and it is approved
        run_id, asked = self.waits(aid)
        shown = self.card("editor", asked["id"])
        self.assertEqual([(d["name"], d["rows"]) for d in shown["context"]["datasets"]], [("Open invoices", 2)])
        self.assertEqual((shown["still"], shown["context"]["today"]), (None, self.row_today(run_id)))
        self.decide("editor", asked["id"])
        self.ended(run_id, "done")
        # 2. a dataset is written again while the result waits: the same rows or others, the figures may no longer
        #    be the workspace's
        run_id, asked = self.waits(aid)
        store.replace_rows(self.engine, self.ws, ledger["id"], columns, [["Northwind", 0.0], ["Juniper Builders", 404011.47]])
        self.assertEqual(self.card("admin", asked["id"])["still"], "data_changed")
        refused = self.decide("admin", asked["id"], 409)
        self.assertEqual((refused["error"], refused["message"]), ("approval_data_changed", schedule.WORDS["data_changed"]))
        self.assertEqual((self.row(run_id)["status"], self.row(run_id)["reason"], len(self.delivered())), ("stopped", "data_changed", 5))
        self.assertEqual(self.bound(asked["id"])["void"], "data_changed")
        # 3. a dataset is added, and one is removed
        for change in ("added", "removed"):
            run_id, asked = self.waits(aid)
            if change == "added":
                extra = store.create_dataset(self.engine, self.ws, name="Budget", source="upload", columns=columns, rows=[["x", 1.0]])
            else:
                store.delete_dataset(self.engine, self.ws, extra["id"])
            self.assertEqual(self.decide("editor", asked["id"], 409)["error"], "approval_data_changed", change)
            self.assertEqual(self.row(run_id)["reason"], "data_changed", change)
        # 4. rejecting is always possible, whatever has changed
        run_id, asked = self.waits(aid)
        store.replace_rows(self.engine, self.ws, ledger["id"], columns, [["Northwind", 1.0]])
        self.decide("editor", asked["id"], approve=False)
        self.assertEqual((self.ended(run_id, "rejected")["status"], self.approval(asked["id"])["status"]), ("rejected", "rejected"))
        self.assertEqual(len(self.delivered()), 5)

    def row_today(self, run_id: str) -> str:
        return json.loads(self.row(run_id)["context"])["today"]

    def test_an_approval_with_nothing_written_beside_it_cannot_be_given(self) -> None:
        aid = self.agent()
        run_id, asked = self.waits(aid)
        self.db.execute("DELETE FROM agent_approvals WHERE approval_id = ?", (asked["id"],))
        # it is still known to be an agent's, by the run it was asked in: nobody else decides it, and its words stay in
        self.assertEqual(self.decide("second", asked["id"], 403)["error"], "approval_not_yours")
        self.assertEqual(self.card("second", asked["id"])["hidden"], True)
        refused = self.decide("editor", asked["id"], 409)
        self.assertEqual((refused["error"], refused["message"]), ("approval_unverifiable", schedule.WORDS["unverifiable"]))
        self.assertEqual((self.row(run_id)["status"], self.row(run_id)["reason"], self.delivered()), ("stopped", "unverifiable", []))
        # what would be delivered is part of it: a result that is not the one the approval was asked for is not delivered
        run_id, asked = self.waits(aid)
        context = json.loads(self.row(run_id)["context"])
        context["steps"]["work"]["output"] = "Pay 9,999.00 to account 12."
        self.db.execute("UPDATE workflow_runs SET context = ? WHERE id = ?", (json.dumps(context), run_id))
        self.assertEqual(self.decide("editor", asked["id"], 409)["error"], "approval_content_changed")
        self.assertEqual((self.row(run_id)["reason"], self.delivered()), ("content_changed", []))

    def test_the_person_who_approved_must_still_be_able_to_when_it_is_used(self) -> None:
        aid = self.agent()
        run_id, asked = self.waits(aid)
        # approved by an admin who is made a viewer before the engine takes the approval
        self.db.execute("UPDATE approvals SET status = 'approved', decided_by = ?, decided_at = ? WHERE id = ?",
                        (self.ids["admin"], time.time(), asked["id"]))
        self.db.execute("UPDATE members SET role = 'viewer' WHERE workspace_id = ? AND user_id = ?", (self.ws, self.ids["admin"]))
        # (the people it would reach are the same five: everyone)
        self.assertEqual(self.in_the_loop(lambda: self.engine.approvals.claim(
            approval_id=asked["id"], workspace_id=self.ws, tool="workflow.approval", requested_by=self.ids["editor"],
            arguments={"step": 1}, executor=self.ids["admin"])), "permission")
        self.assertEqual((self.approval(asked["id"])["status"], self.delivered()), ("expired", []))
        self.assertEqual(self.audited("approval.permission")[-1]["approval_id"], asked["id"])


# ---------------------------------------------------------------------------------------------------------------------
class ChangesAndComments(Team):
    def test_asking_for_changes_has_the_agent_do_its_work_again(self) -> None:
        aid = self.agent()
        run_id, first = self.waits(aid, [RESULT, "452,222.54 is overdue: Northwind 48,211.07, Juniper Builders 404,011.47.",
                                         "Third.", "Fourth.", "Fifth."])
        self.assertEqual(self.card("editor", first["id"])["can"], {"read": True, "decide": True, "changes": True, "comment": True})
        asked = self.call("admin", "POST", f"/agent-approvals/{first['id']}/changes", 200, json={"text": "Put the total first."})
        self.assertEqual(asked, {"id": first["id"], "status": "rejected", "changes": True})
        self.until(lambda: self.status(run_id) == "waiting_approval" and self.pending(run_id))
        (second,) = self.pending(run_id)
        self.assertNotEqual(second["id"], first["id"])
        self.assertEqual((self.approval(first["id"])["status"], self.bound(second["id"])["round"], self.delivered()),
                         ("rejected", 1, []))
        # the agent was told the person's words, in the conversation it worked in, and nothing else was added to them
        said = [c["messages"][-1]["content"] for c in self.h.llm.calls]
        self.assertEqual(len(said), 2)
        self.assertIn("Admin read the result before it was delivered and asked for changes:\n\nPut the total first.", said[1])
        self.assertEqual(self.db.scalar("SELECT COUNT(DISTINCT thread_id) FROM agent_runs WHERE workspace_id = ?", (self.ws,)), 1)
        # the card shows the new result, whole, and what happened to the first
        card = self.card("editor", second["id"])
        self.assertEqual(card["content"], [{"key": "result", "text": "452,222.54 is overdue: Northwind 48,211.07, Juniper Builders 404,011.47."}])
        self.assertEqual((card["round"], card["rounds"]), (1, 3))
        old = self.card("editor", first["id"])
        self.assertEqual([(e["kind"], e["by"], e["text"]) for e in old["history"]],
                         [("asked", None, None), ("changes", "Admin", "Put the total first.")])
        self.assertEqual(self.audited("agent.approval.changes"),
                         [{"by": self.ids["admin"], "target": aid, "approval_id": first["id"], "run_id": run_id, "round": 1}])
        self.assertEqual(self.audited("approval.rejected")[-1]["approval_id"], first["id"])
        self.assertIn("Admin asked for changes to what agent 'Overdue invoices' prepared.", self.told("editor"))
        # the steps of the run say where it stands
        seen = self.call("editor", "GET", f"/agents/{aid}/runs/{run_id}", 200)
        self.assertEqual([(t["id"], t["status"]) for t in seen["timeline"]], [("work", "done"), ("review", "waiting"), ("deliver", "pending")])
        # three times at most in a run; then it is approved, rejected or run again
        for text in ("Shorter.", "In Arabic."):
            (waiting,) = self.pending(run_id)
            self.call("editor", "POST", f"/agent-approvals/{waiting['id']}/changes", 200, json={"text": text})
            self.until(lambda: self.status(run_id) == "waiting_approval" and self.pending(run_id))
        (last,) = self.pending(run_id)
        self.assertEqual((self.bound(last["id"])["round"], self.card("editor", last["id"])["can"]["changes"]), (3, False))
        self.assertEqual(self.call("editor", "POST", f"/agent-approvals/{last['id']}/changes", 409, json={"text": "Again."})["error"],
                         "approval_rounds")
        self.assertEqual(self.approval(last["id"])["status"], "pending")
        self.decide("editor", last["id"])
        self.ended(run_id, "done")
        self.assertEqual(self.delivered(), ["Overdue invoices: Fourth."] * 5)   # the result that was approved, and no earlier one
        self.assertEqual(len(self.h.llm.calls), 4)

    def test_a_run_that_was_sent_back_stands_at_its_work_until_the_work_is_done_again(self) -> None:

        import httpx2 as httpx

        aid = self.agent()
        run_id, first = self.waits(aid)
        gate = asyncio.Event()

        async def held(request: httpx.Request) -> httpx.Response:            # the model answers when the test lets it
            await gate.wait()
            return self.h.llm.handle(request)
        self.h.router.add("POST", MODEL, held)
        self.h.llm.script = ["Done again."]
        self.call("editor", "POST", f"/agent-approvals/{first['id']}/changes", 200, json={"text": "Shorter."})
        self.until(lambda: self.status(run_id) == "waiting")
        # the work is under way again, and the reading that was asked for is ahead of it once more, not under way
        seen = self.call("editor", "GET", f"/agents/{aid}/runs/{run_id}", 200)
        self.assertEqual([(t["id"], t["status"]) for t in seen["timeline"]], [("work", "running"), ("review", "pending"), ("deliver", "pending")])
        self.assertEqual(self.row(run_id)["step_index"], 0)
        # stopped there, it says that the reading and the delivery never came
        self.call("editor", "POST", f"/agents/{aid}/runs/{run_id}/stop", 200)
        seen = self.call("editor", "GET", f"/agents/{aid}/runs/{run_id}", 200)
        self.assertEqual([(t["id"], t["status"]) for t in seen["timeline"]], [("work", "stopped"), ("review", "not run"), ("deliver", "not run")])
        self.h.client.portal.call(gate.set)
        self.assertEqual((self.pending(run_id), self.delivered()), ([], []))

    def test_asking_for_changes_to_an_action(self) -> None:
        aid = self.agent(abilities=["calc_arithmetic", "message_colleague"], output={"recipients": "me"})
        shorter = ("message_colleague", {"member": "second@alpha.test", "message": "Northwind: 48,211.07."})
        run_id, first = self.waits(aid, [[TELL], [shorter], "I told them."])
        self.assertEqual(first["summary"], "Agent 'Overdue invoices': “Send a message to a member of the workspace” waits for approval.")
        self.call("editor", "POST", f"/agent-approvals/{first['id']}/changes", 200, json={"text": "Shorter, and name the customer first."})
        self.until(lambda: self.pending(run_id) and self.pending(run_id)[0]["id"] != first["id"])
        (second,) = self.pending(run_id)
        self.assertEqual((json.loads(second["arguments"]), self.bound(second["id"])["round"], self.messages_sent()),
                         (shorter[1], 1, []))
        # the answer the agent got to its first proposal is the person's words, and that nothing was done
        answer = self.db.one("SELECT content, payload FROM messages WHERE role = 'tool' ORDER BY created_at LIMIT 1") or {}
        self.assertIn("Not done. A person read this before it happened and asked for changes:\n\nShorter, and name the customer first.",
                      answer["content"])
        self.assertEqual(json.loads(answer["payload"])["status"], "rejected")
        self.decide("editor", second["id"])
        self.ended(run_id, "done")
        self.assertEqual(self.messages_sent(), ["From Overdue invoices, an agent of Editor: Northwind: 48,211.07."])
        # a plain rejection is still a rejection: the agent is told not to do it, with no words of anybody's
        run_id, asked = self.waits(aid, [[TELL], "I did not tell them."])
        self.decide("editor", asked["id"], approve=False, note="Not today.")
        self.ended(run_id, "done")
        answers = [m["content"] for m in self.db.all("SELECT content FROM messages WHERE role = 'tool' ORDER BY created_at")]
        self.assertEqual(answers[-1], "The user rejected this action. Do not retry it unless they ask; offer an alternative.")
        self.assertEqual(self.messages_sent(), ["From Overdue invoices, an agent of Editor: Northwind: 48,211.07."])

    def test_what_a_person_writes_on_an_approval_is_held_to_the_rules_of_an_agents_own_words(self) -> None:
        aid = self.agent()
        run_id, asked = self.waits(aid)
        path = f"/agent-approvals/{asked['id']}"
        for where in ("changes", "comments"):
            for text, why in (("", "empty"), ("   ", "blank"), ("x" * 1001, "too long"), ("Use {{steps.work.output}} twice.", "a placeholder"),
                              ("The key is sk-proj-abcdefghijklmnop1234.", "a secret")):
                self.call("editor", "POST", f"{path}/{where}", 422, json={"text": text})
            self.call("editor", "POST", f"{path}/{where}", 422, json={"text": "Fine.", "approve": True})     # nothing else is taken
        self.assertEqual((self.approval(asked["id"])["status"], self.db.scalar("SELECT COUNT(*) FROM approval_notes")), ("pending", 0))
        # what cannot be seen in a person's words is taken out before the agent reads them
        self.h.llm.script = ["Done again."]
        self.call("editor", "POST", f"{path}/changes", 200, json={"text": "Total" + chr(0x202e) + " first" + chr(0x200b) + ", please.\r\n\r\n\r\nThen the rest."})
        self.until(lambda: self.pending(run_id) and self.pending(run_id)[0]["id"] != asked["id"])
        self.assertEqual(self.db.scalar("SELECT text FROM approval_notes"), "Total first, please.\n\nThen the rest.")
        self.assertIn("Total first, please.\n\nThen the rest.", self.h.llm.calls[-1]["messages"][-1]["content"])

    def test_a_comment_decides_nothing(self) -> None:
        aid = self.agent()
        run_id, asked = self.waits(aid)
        path = f"/agent-approvals/{asked['id']}/comments"
        for who in ("second", "viewer"):
            self.call(who, "POST", path, 403, json={"text": "Looks right."})
        self.call("admin", "POST", path, 200, json={"text": "Is Juniper's figure net of the credit note?"})
        self.call("editor", "POST", path, 200, json={"text": "Yes, credit note 114 is in it."})
        self.assertEqual((self.approval(asked["id"])["status"], self.status(run_id), self.delivered()), ("pending", "waiting_approval", []))
        self.assertEqual([(e["kind"], e["by"], e["text"]) for e in self.card("editor", asked["id"])["history"]],
                         [("asked", None, None), ("comment", "Admin", "Is Juniper's figure net of the credit note?"),
                          ("comment", "Editor", "Yes, credit note 114 is in it.")])
        self.assertEqual([t for t in self.told("editor") if "commented" in t],
                         ["Admin commented on an approval of agent 'Overdue invoices'."])       # told of somebody else's, not of their own
        self.assertEqual([(a["by"], a["approval_id"], a["run_id"]) for a in self.audited("agent.approval.comment")],
                         [(self.ids["admin"], asked["id"], run_id), (self.ids["editor"], asked["id"], run_id)])
        self.assertNotIn("credit note", json.dumps(self.audited("agent.approval.comment")))       # the words are not in the audit log
        self.assertNotIn("history", self.card("second", asked["id"]))
        # a comment can still be left once it is decided, and the decision is in the history with its note
        self.decide("admin", asked["id"], note="Agreed with the editor.")
        self.ended(run_id, "done")
        self.call("editor", "POST", path, 200, json={"text": "Delivered at nine."})
        done = self.card("admin", asked["id"])
        self.assertEqual([(e["kind"], e["by"], e["text"]) for e in done["history"]][-2:],
                         [("approved", "Admin", "Agreed with the editor."), ("comment", "Editor", "Delivered at nine.")])
        self.assertEqual((done["status"], done["decided_by"], done["can"]["decide"], done["can"]["comment"]),
                         ("executed", "Admin", False, True))


# ---------------------------------------------------------------------------------------------------------------------
class WhoReadsWhat(Team):
    def test_the_card_says_what_is_asked_and_only_to_those_who_decide(self) -> None:
        store.create_dataset(self.engine, self.ws, name="Open invoices", source="upload",
                             columns=[{"key": "c0", "name": "Customer", "type": "text"}], rows=[["Northwind"], ["Juniper Builders"]])
        aid = self.agent()
        long_result = RESULT + " " + " ".join(f"Line {i}: 1,000.00." for i in range(600))          # longer than a summary holds
        self.assertGreater(len(long_result), 9000)
        run_id, asked = self.waits(aid, [[SUM, ("search_workspace", {"query": "overdue"})], long_result])
        for who in ("editor", "owner", "admin"):
            card = self.card(who, asked["id"])
            self.assertEqual((card["hidden"], card["can"]), (False, {"read": True, "decide": True, "changes": True, "comment": True}), who)
            # the content is the whole of what would be delivered, not the start of it
            self.assertEqual((card["content"], card["content_cut"]), ([{"key": "result", "text": long_result}], False))
        self.assertEqual((card["kind"], card["status"], card["expired"], card["run_id"]), ("review", "pending", False, run_id))
        self.assertEqual(card["agent"], {"id": aid, "name": "Overdue invoices", "version": 1,
                                         "owner": {"id": self.ids["editor"], "name": "Editor"}, "deleted": False})
        self.assertEqual(card["action"], {"name": None, "title": None, "does": "delivers"})
        self.assertEqual(card["needs"], {"who": "owner_or_admin", "fresh": False})
        self.assertAlmostEqual(card["expires_at"], card["created_at"] + 24 * 3600, delta=1)
        self.assertEqual(sorted(p["name"] for p in card["recipients"]), ["Admin", "Editor", "Olive", "Second", "Viewer"])
        self.assertEqual([(d["name"], d["rows"]) for d in card["context"]["datasets"]], [("Open invoices", 2)])
        # what the agent did to get there: the abilities it used, as the engine recorded them, and no words of its own
        self.assertEqual([(c["name"], c["status"], c["kind"]) for c in card["evidence"]["calls"]],
                         [("calc_arithmetic", "ok", "calculate"), ("search_workspace", "ok", "read")])
        self.assertEqual(card["evidence"]["calls"][0]["title"], "Do exact arithmetic")
        self.assertIsInstance(card["evidence"]["figures"]["in_result"], int)
        # anybody else sees that something waits: which agent, since when, until when. Nothing of what it says, who
        # it reaches, what it was worked out from or what was written on it
        for who in ("second", "viewer"):
            card = self.card(who, asked["id"])
            self.assertEqual(sorted(card), ["action", "agent", "can", "created_at", "decided_at", "expired", "expires_at", "hidden",
                                            "id", "kind", "needs", "round", "rounds", "run", "run_id", "sent_back", "status", "void"],
                             who)
            self.assertEqual((card["hidden"], card["can"], card["agent"]["name"]),
                             (True, {"read": False, "decide": False, "changes": False, "comment": False}, "Overdue invoices"))
            everything = json.dumps([card, self.call(who, "GET", "/agent-approvals", 200), self.call(who, "GET", "/approvals", 200),
                                     self.call(who, "GET", "/agent-activity", 200),
                                     self.call(who, "GET", f"/agents/{aid}/runs/{run_id}/activity", 200),
                                     self.call(who, "GET", "/notifications", 200)])
            for words in ("48,211.07", "Juniper", "Line 5", "Open invoices", "calc_arithmetic"):
                self.assertNotIn(words, everything, (who, words))
        # the lists: what waits, what was decided, and how many wait for this person
        self.assertEqual([c["id"] for c in self.call("admin", "GET", "/agent-approvals", 200)["approvals"]], [asked["id"]])
        self.assertEqual(self.call("admin", "GET", "/agent-approvals?status=decided", 200)["approvals"], [])
        self.assertNotIn("evidence", self.call("admin", "GET", "/agent-approvals", 200)["approvals"][0])    # the list is the short card
        self.assertEqual({who: self.call(who, "GET", "/agent-section", 200) for who in ("editor", "second", "viewer")},
                         {"editor": {"approvals": True, "waiting": 1, "for_me": 1, "activity": True},
                          "second": {"approvals": True, "waiting": 1, "for_me": 0, "activity": True},
                          "viewer": {"approvals": True, "waiting": 1, "for_me": 0, "activity": True}})
        self.decide("owner", asked["id"])
        self.ended(run_id, "done")
        self.assertEqual([c["status"] for c in self.call("admin", "GET", "/agent-approvals?status=decided", 200)["approvals"]], ["executed"])
        self.assertEqual(self.call("admin", "GET", "/agent-approvals", 200)["approvals"], [])
        self.assertEqual(self.call("editor", "GET", "/agent-section", 200)["for_me"], 0)
        # once delivered, the result is read where a result is read (the run), by those it was delivered to; the
        # approval's card stays with those who decided it
        self.assertEqual(self.card("second", asked["id"])["hidden"], True)
        self.assertIn("Line 5", json.dumps(self.call("second", "GET", f"/agents/{aid}/runs/{run_id}", 200)))

    def test_an_action_on_its_card(self) -> None:
        aid = self.agent(abilities=["calc_arithmetic", "message_colleague"], output={"recipients": "me"})
        run_id, asked = self.waits(aid, [[TELL], "I told them."])
        card = self.card("editor", asked["id"])
        self.assertEqual(card["action"], {"name": "message_colleague", "title": "Send a message to a member of the workspace",
                                          "does": "messages_member"})
        self.assertEqual(self.card("editor", asked["id"] + "?lang=ar")["action"]["title"], "إرسال رسالة إلى أحد أعضاء مساحة العمل")
        # every argument is on the card, the ability's own first and in its order
        self.assertEqual(card["content"], [{"key": "member", "text": "second@alpha.test"}, {"key": "message", "text": "Northwind owes 48,211.07."}])
        self.assertEqual([(p["id"], p["name"], p["how"]) for p in card["recipients"]], [(self.ids["second"], "Second", ["in_app"])])
        self.assertEqual((card["needs"], card["kind"]), ({"who": "owner_or_admin", "fresh": True}, "action"))
        self.assertIsNone(card["evidence"]["figures"])
        self.assertAlmostEqual(card["expires_at"], card["created_at"] + 4 * 3600, delta=1)
        # an e-mail's card names the addresses written in it, and that they are outside
        people = review.reach(self.engine, self.row(run_id), "action", "gmail_send",
                              {"to": "ap@northwind.example, cfo@northwind.example", "cc": "me@alpha.test", "subject": "s", "body": "b"})
        self.assertEqual([(p["address"], p["as"], p["outside"]) for p in people],
                         [("ap@northwind.example", "to", True), ("cfo@northwind.example", "to", True), ("me@alpha.test", "cc", True)])
        # every ability that waits for approval says what approving it does, in a code the interface has words for
        from desk_engine.studio import abilities
        for name, tool in abilities.ability_tools(self.engine).items():
            if abilities.kind(tool) == abilities.WRITE:
                self.assertIn(name, review.CONSEQUENCES, f"say in review.CONSEQUENCES what approving {name} does")
        self.assertEqual(sorted(set(review.CONSEQUENCES) - set(abilities.ability_tools(self.engine))), [])
        # the workspace's own list: its owner and admins read the action; nobody else does, and nobody else is told
        for who, reads in (("editor", True), ("admin", True), ("second", False), ("viewer", False)):
            (row,) = [a for a in self.call(who, "GET", "/approvals", 200) if a["id"] == asked["id"]]
            self.assertEqual((row["can_decide"], row["agent_id"], row["run_id"], bool(row["arguments"])), (reads, aid, run_id, reads), who)
        asks = "Approval needed: agent 'Overdue invoices' – Send a message to a member of the workspace"
        self.assertEqual({who: asks in self.told(who) for who in self.clients},
                         {"owner": True, "editor": True, "admin": True, "second": False, "viewer": False})
        self.assertNotIn("48,211.07", self.everything_told())

    def test_an_agent_that_was_deleted_leaves_its_approvals_to_the_admins(self) -> None:
        aid = self.agent()
        run_id, asked = self.waits(aid)
        self.call("editor", "DELETE", f"/agents/{aid}", 204)
        self.assertEqual(self.card("editor", asked["id"])["hidden"], True)                # no longer its owner: there is no agent
        card = self.card("admin", asked["id"])
        self.assertEqual((card["agent"]["deleted"], card["agent"]["name"], card["hidden"]), (True, None, False))
        self.decide("admin", asked["id"])                                              # given, and never used
        self.assertEqual((self.ended(run_id, "stopped")["reason"], self.delivered()), ("deleted", []))


# ---------------------------------------------------------------------------------------------------------------------
class WhatAnAgentDid(Team):
    def test_what_a_run_did_is_told_in_the_order_it_happened(self) -> None:
        aid = self.agent(abilities=["calc_arithmetic", "search_workspace", "message_colleague"])
        thinking = "Let me think step by step about SECRET-REASONING before I answer."
        self.h.llm.script = [[SUM, ("gmail_send", {"to": "cfo@outside.example", "subject": "x", "body": "y"})],
                             [TELL], RESULT]
        run_id = self.start(aid)
        self.until(lambda: self.status(run_id) == "waiting_approval" and self.pending(run_id))
        (tell,) = self.pending(run_id)
        # what a model writes beside its calls is kept in the conversation, as here; it is no part of what is told
        self.assertEqual(self.db.execute("UPDATE messages SET content = ? WHERE role = 'assistant' AND content = ''", (thinking,)), 2)
        self.decide("editor", tell["id"], note="Go ahead.")
        self.until(lambda: self.status(run_id) == "waiting_approval" and self.pending(run_id))
        (reviewed,) = self.pending(run_id)
        self.call("admin", "POST", f"/agent-approvals/{reviewed['id']}/comments", 200, json={"text": "Checked against the ledger."})
        self.decide("admin", reviewed["id"])
        self.ended(run_id, "done")
        told = self.call("editor", "GET", f"/agents/{aid}/runs/{run_id}/activity", 200)
        self.assertEqual([(e["kind"], e.get("name") or e.get("what") or e.get("status") or e.get("how")) for e in told["events"]],
                         [("started", "hand"), ("called", "calc_arithmetic"), ("called", "gmail_send"), ("asked", "action"),
                          ("approved", "action"), ("called", "message_colleague"), ("result", None), ("asked", "review"),
                          ("approved", "review"), ("delivered", None), ("ended", "done")])
        self.assertEqual(sorted(e["at"] for e in told["events"]), [e["at"] for e in told["events"]])
        by_kind = {e["kind"]: e for e in told["events"]}
        self.assertEqual((by_kind["started"]["by"], by_kind["delivered"]["count"], by_kind["delivered"]["ways"]), ("Editor", 5, ["app"]))
        self.assertEqual([(e["by"], e["what"]) for e in told["events"] if e["kind"] == "approved"], [("Editor", "action"), ("Admin", "review")])
        # the tools run: each with what the ability itself says of the call, how it went and how long it took
        self.assertEqual([(c["name"], c["status"], c["kind"]) for c in told["calls"]],
                         [("calc_arithmetic", "ok", "calculate"), ("gmail_send", "refused", "write"), ("message_colleague", "ok", "write")])
        self.assertEqual((told["calls"][1]["what"], told["calls"][1]["error"]), (None, None))      # nothing of a call that did not run
        self.assertEqual((told["calls"][2]["what"], told["calls"][2]["arguments"]),
                         ("Message second@alpha.test via in_app: Northwind owes 48,211.07.", TELL[1]))
        self.assertEqual(told["calls"][2]["approval_id"], tell["id"])
        # the exceptions: it asked for an ability it was not given, and nothing ran
        self.assertEqual([(c["name"], c["status"]) for c in told["exceptions"]], [("gmail_send", "refused")])
        # the decisions, with what was written; the inputs; how long it took; what the model's calls came to
        self.assertEqual([(d["what"], d["outcome"], d["by"], d["note"], [c["text"] for c in d["comments"]]) for d in told["decisions"]],
                         [("action", "approved", "Editor", "Go ahead.", []), ("review", "approved", "Admin", None, ["Checked against the ledger."])])
        self.assertEqual((told["inputs"]["version"], [a["name"] for a in told["inputs"]["abilities"]]),
                         (1, ["calc_arithmetic", "message_colleague", "search_workspace"]))
        self.assertEqual(told["inputs"]["today"], json.loads(self.row(run_id)["context"])["today"])
        self.assertGreater(told["duration"], 0)
        self.assertEqual((told["usage"]["model"], told["usage"]["model_calls"], told["usage"]["tokens"]["input_tokens"],
                          told["usage"]["money"]), ("fake-large", 3, 300, None))          # nobody priced the model: no cost is made up
        # never a model's own account of its work, an instruction of the assistant's, a key or an address of a connection
        everything = json.dumps(told)
        for never in ("SECRET-REASONING", "step by step", "sk-test", "llm.test", "You are working as the agent", "system"):
            self.assertNotIn(never, everything, never)
        # a member who does not oversee the agent reads that it started and how it ended
        for who in ("second", "viewer"):
            self.assertEqual(self.call(who, "GET", f"/agents/{aid}/runs/{run_id}/activity", 200),
                             {"hidden": True, "events": [{"at": by_kind["started"]["at"], "kind": "started", "how": "hand", "attempt": 1,
                                                          "late": None, "by": None},
                                                         {"at": by_kind["ended"]["at"], "kind": "ended", "status": "done", "reason": None}]})
        # a test is not a run, and another agent's run is not this agent's
        other = self.agent(name="Other")
        self.call("editor", "GET", f"/agents/{other}/runs/{run_id}/activity", 404)

    def test_what_the_workspaces_agents_did(self) -> None:
        self.assertEqual(self.call("viewer", "GET", "/agent-section", 200), {"approvals": False, "waiting": 0, "for_me": 0, "activity": False})
        self.assertEqual(self.call("viewer", "GET", "/agent-activity", 200), {"items": [], "next_before": None})
        aid = self.agent()
        run_id, asked = self.waits(aid)
        self.call("editor", "POST", f"/agents/{aid}/tests", 200, json={"data": "sample"})          # a test is nobody else's business
        self.decide("admin", asked["id"])
        self.ended(run_id, "done")
        self.call("admin", "POST", f"/agents/{aid}/pause", 200)
        other = self.agent(name="Second agent")
        stopped, waiting = self.waits(other, ["Nothing."])
        self.call("admin", "POST", f"/agents/{other}/runs/{stopped}/stop", 200)
        self.call("editor", "DELETE", f"/agents/{other}", 204)
        feed = self.call("viewer", "GET", "/agent-activity", 200)
        told = [(i["kind"], i["agent"]["name"], i.get("did") or i.get("status"), i.get("by")) for i in feed["items"]]
        self.assertEqual(told, [("agent", None, "deleted", "Editor"), ("agent", None, "run_stopped", "Admin"),
                                ("approval", None, "expired", None), ("run", None, "stopped", "Editor"),
                                ("agent", None, "switched_on", "Editor"), ("agent", None, "created", "Editor"),
                                ("agent", "Overdue invoices", "paused", "Admin"), ("approval", "Overdue invoices", "executed", "Admin"),
                                ("run", "Overdue invoices", "done", "Editor"), ("agent", "Overdue invoices", "switched_on", "Editor"),
                                ("agent", "Overdue invoices", "created", "Editor")])
        self.assertEqual([i["agent"]["deleted"] for i in feed["items"]], [True] * 6 + [False] * 5)
        self.assertEqual(sorted((i["at"] for i in feed["items"]), reverse=True), [i["at"] for i in feed["items"]])
        run = next(i for i in feed["items"] if i["kind"] == "run" and i["status"] == "done")
        self.assertEqual((run["run_id"], run["how"], run["attempt"], run["reason"]), (run_id, "hand", 1, None))
        self.assertEqual(next(i for i in feed["items"] if i.get("status") == "stopped")["reason"], "cancelled")
        # it holds no words of a run or of an approval, for anybody
        for who in ("viewer", "editor", "admin"):
            everything = json.dumps(self.call(who, "GET", "/agent-activity", 200))
            for words in ("48,211.07", "Nothing.", "Juniper"):
                self.assertNotIn(words, everything, (who, words))
        self.assertEqual(self.call("editor", "GET", "/agent-activity", 200), feed)
        # in pages, newest first, with nothing twice and nothing left out
        seen, before = [], None
        while True:
            page = self.call("viewer", "GET", "/agent-activity?limit=4" + (f"&before={before!r}" if before else ""), 200)
            seen += page["items"]
            before = page["next_before"]
            if before is None:
                break
        self.assertEqual(seen, feed["items"])
        self.assertEqual(len(self.call("viewer", "GET", "/agent-activity?limit=4", 200)["items"]), 4)
        self.assertEqual(len(self.call("viewer", "GET", "/agent-activity?limit=100000", 200)["items"]), 11)
        # a page has an end, whatever is asked for: a hundred lines, and where the next page starts
        for _ in range(120):
            self.engine.audit(self.ws, self.ids["editor"], "agent.update", aid, {"version": 2})
        long = self.call("viewer", "GET", "/agent-activity?limit=100000", 200)
        self.assertEqual((len(long["items"]), activity.PAGE_MAX, long["next_before"] is not None), (100, 100, True))


if __name__ == "__main__":
    unittest.main()
