"""A workflow's run whose assistant was cut short by a restart.

When the engine stops while the assistant is working on a step, that turn is marked as interrupted the next time the
engine starts. The run that was waiting for it used to be told nothing: it stayed "waiting" for an answer that could
no longer come, for ever, and nobody was told. These tests stop the engine the way a stopped process does (the turn's
task dies and nothing is written), start it again, and read the run.

The model here is a stand-in that never answers, so the turn is in flight when the stop comes. Every name is invented.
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


class CutShort(unittest.TestCase):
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
        deadline = time.time() + timeout
        while time.time() < deadline:
            if what():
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

    # -- the tests ---------------------------------------------------------------------------------------------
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


if __name__ == "__main__":
    unittest.main()
