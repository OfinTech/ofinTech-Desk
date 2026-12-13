"""A workflow's run whose assistant will not answer: cut short by a restart, or stopped by a person.

When the engine stops while the assistant is working on a step, that turn is marked as interrupted the next time the
engine starts. The run that was waiting for it used to be told nothing: it stayed "waiting" for an answer that could
no longer come, for ever, and nobody was told. These tests stop the engine the way a stopped process does (the turn's
task dies and nothing is written), start it again, and read the run.

The model here is a stand-in that never answers, so the turn is in flight when the stop comes. Every name is invented.

The second half is the same for a person's own stop. Stopping a conversation while the assistant is working has
always ended the run that was waiting for it. Stopping it while the assistant waits for an approval, or deleting the
conversation, did not: there was no task left to tell the run, or no row left for the task to read.
"""

from __future__ import annotations

import asyncio
import time
import unittest
from typing import Any

import httpx2 as httpx

from tests.helpers import FakeLLM, Harness

AGENT = {"id": "look", "name": "Look", "type": "agent", "prompt": "Say what is overdue."}
TELL = {"id": "tell", "name": "Tell me", "type": "notify", "recipients": "me", "message": "Result: {{steps.look.output}}"}


class Case(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness(script=[])
        self.ws = self.h.setup_workspace()
        self.db = self.h.engine.db

    def tearDown(self) -> None:
        self.h.close()

    # -- helpers -----------------------------------------------------------------------------------------------
    def a_model_that_never_answers(self) -> None:
        async def never(request: httpx.Request) -> httpx.Response:
            await asyncio.Event().wait()
            raise AssertionError("unreachable")
        self.h.router.add("POST", f"{FakeLLM.BASE}/chat/completions", never)

    def the_model_answers_again(self) -> None:
        self.h.router.handlers.pop()

    def workflow(self, steps: list[dict[str, Any]]) -> dict[str, Any]:
        return self.h.api("POST", f"/api/w/{self.ws}/workflows", json={
            "name": "Weekly check", "definition": {"trigger": {"type": "manual"}, "steps": steps}, "enabled": True})

    def start(self, wf: dict[str, Any]) -> str:
        return self.h.api("POST", f"/api/w/{self.ws}/workflows/{wf['id']}/run", json={"input": ""})["run_id"]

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

    def turns(self) -> list[str]:
        return [r["status"] for r in self.db.all("SELECT status FROM agent_runs ORDER BY created_at")]

    def status(self, run_id: str) -> str:
        return self.db.scalar("SELECT status FROM workflow_runs WHERE id = ?", (run_id,))

    def stop_and_start_again(self) -> None:
        """What a stopped process leaves and what the next one does: the tasks die where they are and write
        nothing; then the engine starts (``bootstrap``) and its background does (``resume_interrupted``)."""
        async def stop() -> None:
            tasks = [t for t in self.h.engine.agent.tasks.values() if not t.done()]
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        self.h.client.portal.call(stop)
        self.h.engine.bootstrap()
        self.h.client.portal.call(self.h.engine.workflows.resume_interrupted)

    def notes(self) -> list[str]:
        return [n["title"] for n in self.h.api("GET", f"/api/w/{self.ws}/notifications")["items"]]


class CutShort(Case):
    """The engine stops while the assistant is working on a step, and starts again."""

    def test_the_run_ends_and_its_creator_is_told(self) -> None:
        self.a_model_that_never_answers()
        run_id = self.start(self.workflow([AGENT, TELL]))
        self.until(lambda: self.turns() == ["running"] and self.status(run_id) == "waiting")
        self.stop_and_start_again()
        run = self.h.wait_workflow(run_id, {"failed", "done", "stopped"})
        self.assertEqual((run["status"], run["error"]), ("failed", "Interrupted by a restart."))
        self.assertIsNotNone(run["finished_at"])
        self.assertEqual([(t["id"], t["status"]) for t in run["timeline"]], [("look", "failed"), ("tell", "not run")])
        self.assertEqual(self.notes(), ["Workflow 'Weekly check' failed: Interrupted by a restart."])
        self.assertEqual(self.turns(), ["error"])
        # starting once more ends nothing a second time and tells nobody again
        self.h.engine.bootstrap()
        self.h.client.portal.call(self.h.engine.workflows.resume_interrupted)
        self.assertEqual(self.notes(), ["Workflow 'Weekly check' failed: Interrupted by a restart."])
        self.assertEqual(len([e for e in run["log"] if e["status"] == "error"]), 1)
        # and the workflow runs again as before
        self.the_model_answers_again()
        self.h.llm.script = ["Two invoices are overdue."]
        again = self.h.wait_workflow(self.start(self.workflow([AGENT, TELL])))
        self.assertEqual(again["status"], "done", again)

    def test_a_step_that_says_to_carry_on_carries_on(self) -> None:
        self.a_model_that_never_answers()
        run_id = self.start(self.workflow([AGENT | {"on_error": "continue"}, TELL]))
        self.until(lambda: self.turns() == ["running"] and self.status(run_id) == "waiting")
        self.stop_and_start_again()
        run = self.h.wait_workflow(run_id, {"failed", "done", "stopped"})
        self.assertEqual(run["status"], "done", run)
        self.assertEqual(run["context"]["steps"]["look"], {"output": "", "error": "Interrupted by a restart."})
        self.assertEqual(self.notes(), ["Weekly check: Result: "])

    def test_a_run_that_waits_for_a_person_is_left_waiting(self) -> None:
        run_id = self.start(self.workflow([{"id": "ok", "name": "Sign off", "type": "approval", "message": "Send it?"},
                                           TELL | {"message": "sent"}]))
        self.until(lambda: self.status(run_id) == "waiting_approval")
        self.stop_and_start_again()
        self.assertEqual(self.status(run_id), "waiting_approval")
        approval = self.h.api("GET", f"/api/w/{self.ws}/approvals")[0]
        self.h.api("POST", f"/api/w/{self.ws}/approvals/{approval['id']}/decide", json={"approve": True})
        self.assertEqual(self.h.wait_workflow(run_id, {"done", "failed"})["status"], "done")

    def test_a_turn_that_was_carrying_out_an_approved_action_ends_its_run_too(self) -> None:
        # the assistant asks to tell a colleague, which waits for a person; once approved the turn goes on, and that
        # is when the stop comes
        me = self.h.api("GET", "/api/session")["user"]["email"]
        self.h.llm.script = [[("message_colleague", {"member": me, "message": "Two invoices are overdue."})]]
        run_id = self.start(self.workflow([AGENT, TELL]))
        self.until(lambda: self.status(run_id) == "waiting_approval")
        self.a_model_that_never_answers()
        approval = self.h.api("GET", f"/api/w/{self.ws}/approvals")[0]
        self.h.api("POST", f"/api/w/{self.ws}/approvals/{approval['id']}/decide", json={"approve": True})
        self.until(lambda: self.turns() == ["running"] and len(self.h.router.find(FakeLLM.BASE, "POST")) == 2)
        self.assertEqual(self.status(run_id), "waiting_approval")
        self.stop_and_start_again()
        run = self.h.wait_workflow(run_id, {"failed", "done", "stopped"})
        self.assertEqual((run["status"], run["error"]), ("failed", "Interrupted by a restart."))
        # what was approved was done once, before the stop, and is not done again
        self.assertEqual(sum(n.startswith("From ") and "Two invoices are overdue." in n for n in self.notes()), 1)
        self.assertIn("Workflow 'Weekly check' failed: Interrupted by a restart.", self.notes())


class StoppedByAPerson(Case):
    """The conversation of a workflow's step is stopped or deleted while the run waits for it."""

    def conversation(self) -> str:
        return self.db.scalar("SELECT thread_id FROM agent_runs ORDER BY created_at DESC LIMIT 1")

    def asks_to_tell_a_colleague(self) -> str:
        me = self.h.api("GET", "/api/session")["user"]["email"]
        self.h.llm.script = [[("message_colleague", {"member": me, "message": "Two invoices are overdue."})]]
        run_id = self.start(self.workflow([AGENT, TELL]))
        self.until(lambda: self.status(run_id) == "waiting_approval")
        return run_id

    def ended(self, run_id: str) -> dict[str, Any]:
        run = self.h.wait_workflow(run_id, {"failed", "done", "stopped"})
        self.assertEqual((run["status"], run["error"]), ("failed", "Stopped by the user."))
        self.assertEqual(self.notes().count("Workflow 'Weekly check' failed: Stopped by the user."), 1)
        return run

    def test_stopping_a_conversation_that_waits_for_an_approval_ends_the_run(self) -> None:
        run_id = self.asks_to_tell_a_colleague()
        approval = self.h.api("GET", f"/api/w/{self.ws}/approvals")[0]
        self.h.api("POST", f"/api/w/{self.ws}/threads/{self.conversation()}/stop", expect=None)
        self.ended(run_id)
        # what was asked for can no longer be approved, and it was never done
        r = self.h.api("POST", f"/api/w/{self.ws}/approvals/{approval['id']}/decide", json={"approve": True}, expect=409)
        self.assertEqual(r["error"], "approval_decided")
        self.assertFalse(any(n.startswith("From ") for n in self.notes()))
        # stopping it again changes nothing and tells nobody again
        self.h.api("POST", f"/api/w/{self.ws}/threads/{self.conversation()}/stop", expect=None)
        self.ended(run_id)

    def test_stopping_a_conversation_while_the_assistant_works_ends_the_run_once(self) -> None:
        self.a_model_that_never_answers()
        run_id = self.start(self.workflow([AGENT, TELL]))
        self.until(lambda: self.turns() == ["running"] and self.status(run_id) == "waiting")
        self.h.api("POST", f"/api/w/{self.ws}/threads/{self.conversation()}/stop", expect=None)
        run = self.ended(run_id)
        self.until(lambda: not [t for t in self.h.engine.agent.tasks.values() if not t.done()])
        self.assertEqual(len([e for e in self.h.api("GET", f"/api/w/{self.ws}/workflow-runs/{run_id}")["log"]
                              if e["status"] == "error"]), 1)
        self.assertEqual(run["timeline"][1]["status"], "not run")
        self.ended(run_id)

    def test_deleting_the_conversation_ends_the_run_whether_the_assistant_works_or_waits(self) -> None:
        waits = self.asks_to_tell_a_colleague()
        self.h.api("DELETE", f"/api/w/{self.ws}/threads/{self.conversation()}", expect=None)
        self.assertEqual(self.h.wait_workflow(waits, {"failed", "done", "stopped"})["error"], "Stopped by the user.")
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM threads"), 0)
        self.assertFalse(any(n.startswith("From ") for n in self.notes()))
        self.a_model_that_never_answers()
        works = self.start(self.workflow([AGENT, TELL]))
        self.until(lambda: self.turns() == ["running"] and self.status(works) == "waiting")
        self.h.api("DELETE", f"/api/w/{self.ws}/threads/{self.conversation()}", expect=None)
        self.assertEqual(self.h.wait_workflow(works, {"failed", "done", "stopped"})["error"], "Stopped by the user.")
        self.until(lambda: not [t for t in self.h.engine.agent.tasks.values() if not t.done()])
        self.assertEqual(self.notes().count("Workflow 'Weekly check' failed: Stopped by the user."), 2)      # one for each run

    def test_a_conversation_nothing_waits_for_is_stopped_as_before(self) -> None:
        self.a_model_that_never_answers()
        t = self.h.api("POST", f"/api/w/{self.ws}/threads", json={})
        self.h.api("POST", f"/api/w/{self.ws}/threads/{t['id']}/messages", json={"text": "What is overdue?"})
        self.until(lambda: self.turns() == ["running"])
        self.h.api("POST", f"/api/w/{self.ws}/threads/{t['id']}/stop", expect=None)
        self.until(lambda: not [x for x in self.h.engine.agent.tasks.values() if not x.done()])
        self.assertEqual(self.db.one("SELECT status, error FROM agent_runs"), {"status": "error", "error": "Stopped by the user."})
        self.assertEqual((self.notes(), self.db.scalar("SELECT COUNT(*) FROM workflow_runs")), ([], 0))


if __name__ == "__main__":
    unittest.main()
