"""A workspace's second model (issue #246): an agent run moves to it when the first provider is out or rate-limited
after its retries, and only then.

The first provider is scripted to fail in each way; the second is the usual fake model. Each case checks which
provider was asked, what the run and the conversation say, and where the usage was recorded.
"""

from __future__ import annotations

import dataclasses
import os
import unittest
from unittest import mock

import httpx2 as httpx

from desk_engine.llm.registry import fallback_choice

from .helpers import FakeLLM, Harness

FIRST = "https://first.test/v1"


class SecondModel(unittest.TestCase):
    def setUp(self) -> None:
        env = mock.patch.dict(os.environ, {"DESK_LLM_RETRY_BASE_S": "0", "DESK_LLM_RETRY_MAX_WAIT_S": "0.05"})
        env.start()
        self.addCleanup(env.stop)
        self.h = Harness()
        self.addCleanup(self.h.close)
        ws = self.h.setup_workspace(with_model=False)
        self.first = self.h.api("POST", f"/api/w/{ws}/providers", json={
            "kind": "openai_compatible", "label": "First", "base_url": FIRST, "api_key": "sk-first",
            "models": ["first-model"]})["id"]
        self.second = self.h.api("POST", f"/api/w/{ws}/providers", json={
            "kind": "openai_compatible", "label": "Second", "base_url": FakeLLM.BASE, "api_key": "sk-second"})["id"]
        self.h.api("PUT", f"/api/w/{ws}/default-model", json={"provider_id": self.first, "model": "first-model"})
        self.first_calls = 0

    def name_second(self) -> None:
        self.h.api("PUT", f"/api/w/{self.h.ws}/fallback-model", json={"provider_id": self.second, "model": "fake-large"})

    def fail_first(self, failure) -> None:
        def handler(request):
            self.first_calls += 1
            if isinstance(failure, Exception):
                raise failure
            return failure
        self.h.router.add("POST", f"{FIRST}/chat/completions", handler)

    def turn(self, text: str = "How did October go?") -> dict:
        t = self.h.api("POST", f"/api/w/{self.h.ws}/threads", json={})["id"]
        self.h.api("POST", f"/api/w/{self.h.ws}/threads/{t}/messages", json={"text": text})
        return self.h.wait_run(t)

    def events(self, d: dict, kind: str) -> list[dict]:
        return [m for m in d["messages"] if m["role"] == "event" and (m["payload"] or {}).get("kind") == kind]

    def usage(self) -> list[tuple[str, str]]:
        rows = self.h.engine.db.all("SELECT provider_id, model FROM usage WHERE workspace_id = ? AND source = 'chat'",
                                    (self.h.ws,))
        return [(r["provider_id"], r["model"]) for r in rows]

    # -- an outage moves the run ------------------------------------------------------------------------------------
    def test_each_outage_moves_the_run_to_the_second_model(self) -> None:
        self.name_second()
        cases = {"llm_unavailable": httpx.Response(503, text="overloaded"),
                 "llm_rate_limited": httpx.Response(429, json={"error": "slow down"}, headers={"retry-after": "0"}),
                 "llm_timeout": httpx.ReadTimeout("read timed out"),
                 "llm_network": httpx.ConnectError("connection refused")}
        for code, failure in cases.items():
            with self.subTest(code):
                self.first_calls = 0
                self.h.llm.calls.clear()
                self.h.engine.db.execute("DELETE FROM usage")
                self.fail_first(failure)
                self.h.llm.script = ["October revenue was 120,450.00."]
                d = self.turn()
                self.assertEqual(d["run"]["status"], "done")
                self.assertEqual(self.first_calls, 3)        # its retries (DESK_LLM_RETRIES, 2) were used up first
                self.assertEqual(len(self.h.llm.calls), 1)
                self.assertEqual(self.h.llm.calls[0]["model"], "fake-large")
                answer = [m for m in d["messages"] if m["role"] == "assistant"][-1]
                self.assertEqual(answer["payload"]["model"], "fake-large")
                self.assertEqual(answer["payload"]["provider_id"], self.second)
                self.assertEqual(answer["payload"]["switched_from"], "first-model")
                switch = self.events(d, "model_switch")
                self.assertEqual(len(switch), 1)
                self.assertEqual(switch[0]["payload"]["code"], code)
                self.assertIn("first-model (First)", switch[0]["content"])
                self.assertIn("fake-large (Second)", switch[0]["content"])
                self.assertEqual(self.usage(), [(self.second, "fake-large")])   # under the model that answered
                self.assertEqual(self.events(d, "error"), [])

    def test_the_rest_of_the_run_stays_on_the_second_model(self) -> None:
        self.name_second()
        self.fail_first(httpx.Response(503, text="overloaded"))
        self.h.llm.script = [[("list_datasets", {})], "There are no datasets yet."]
        d = self.turn("Which datasets do we have?")
        self.assertEqual(d["run"]["status"], "done")
        self.assertEqual(self.first_calls, 3)                # asked at the first step only, not after the tool call
        self.assertEqual(len(self.h.llm.calls), 2)
        self.assertEqual(self.usage(), [(self.second, "fake-large")] * 2)
        self.assertEqual(len(self.events(d, "model_switch")), 1)

    def test_a_run_that_waited_for_an_approval_goes_on_with_the_second_model(self) -> None:
        self.name_second()
        self.fail_first(httpx.Response(503, text="overloaded"))
        self.h.llm.script = [[("message_colleague", {"member": "me@this-computer.local", "message": "Post the accruals."})],
                             "Sent."]
        t = self.h.api("POST", f"/api/w/{self.h.ws}/threads", json={})["id"]
        self.h.api("POST", f"/api/w/{self.h.ws}/threads/{t}/messages", json={"text": "remind the team"})
        d = self.h.wait_run(t)
        self.assertEqual(d["run"]["status"], "waiting_approval")
        approval = self.h.api("GET", f"/api/w/{self.h.ws}/approvals")[0]
        self.h.api("POST", f"/api/w/{self.h.ws}/approvals/{approval['id']}/decide", json={"approve": True})
        d = self.h.wait_run(t)
        self.assertEqual(d["run"]["status"], "done")
        self.assertEqual(self.first_calls, 3)                # not asked again after the pause
        self.assertEqual(len(self.h.llm.calls), 2)
        self.assertEqual(len(self.events(d, "model_switch")), 1)

    # -- and nothing else does --------------------------------------------------------------------------------------
    def test_an_error_about_the_request_never_moves_to_another_provider(self) -> None:
        self.name_second()
        for status, code in ((400, "llm_error"), (401, "llm_auth"), (404, "llm_not_found")):
            with self.subTest(status):
                self.first_calls = 0
                self.h.llm.calls.clear()
                self.fail_first(httpx.Response(status, text="no"))
                d = self.turn()
                self.assertEqual(d["run"]["status"], "error")
                self.assertEqual(d["run"]["error_code"], code)
                self.assertEqual(self.first_calls, 1)
                self.assertEqual(self.h.llm.calls, [])
                self.assertEqual(self.events(d, "model_switch"), [])

    def test_no_second_model_means_no_change(self) -> None:
        self.fail_first(httpx.Response(503, text="overloaded"))
        d = self.turn()
        self.assertEqual(d["run"]["status"], "error")
        self.assertEqual(d["run"]["error_code"], "llm_unavailable")
        self.assertEqual(self.first_calls, 3)
        self.assertEqual(self.h.llm.calls, [])
        self.assertEqual(self.events(d, "model_switch"), [])

    def test_an_answer_already_shown_is_not_written_again_by_another_model(self) -> None:
        self.name_second()

        async def body():
            yield b'data: {"choices": [{"delta": {"content": "Revenue for October was "}}]}\n\n'
            raise httpx.ReadTimeout("read timed out")
        self.fail_first(httpx.Response(200, content=body(), headers={"content-type": "text/event-stream"}))
        d = self.turn()
        self.assertEqual(d["run"]["status"], "error")
        self.assertEqual(d["run"]["error_code"], "llm_timeout")     # an outage, but after text was shown
        self.assertEqual(self.first_calls, 1)
        self.assertEqual(self.h.llm.calls, [])
        self.assertEqual(self.events(d, "model_switch"), [])

    def test_the_data_boundary_applies_to_the_second_model(self) -> None:
        # a sealed workspace may use the first model (on its own network here) but not a cloud second model: the run
        # fails with the first model's error, and nothing is sent to the second
        self.name_second()
        self.h.engine.db.execute("UPDATE workspaces SET egress_policy = 'sealed' WHERE id = ?", (self.h.ws,))
        self.fail_first(httpx.Response(503, text="overloaded"))
        own_network = dataclasses.replace(self.h.engine.settings, egress_allow=("first.test",))
        with mock.patch.object(self.h.engine, "settings", own_network):
            d = self.turn()
        self.assertEqual(d["run"]["status"], "error")
        self.assertEqual(d["run"]["error_code"], "llm_unavailable")
        self.assertEqual(self.first_calls, 3)
        self.assertEqual(self.h.llm.calls, [])
        self.assertEqual(self.events(d, "model_switch"), [])

    def test_the_provider_test_in_settings_never_falls_back(self) -> None:
        self.name_second()
        self.fail_first(httpx.Response(503, text="overloaded"))
        r = self.h.client.post(f"/api/w/{self.h.ws}/providers/{self.first}/test", json={"model": "first-model"})
        self.assertGreaterEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"], "llm_unavailable")
        self.assertEqual(self.h.llm.calls, [])

    # -- the setting --------------------------------------------------------------------------------------------------
    def test_the_setting(self) -> None:
        path = f"/api/w/{self.h.ws}/fallback-model"
        self.assertIsNone(self.h.api("GET", f"/api/w/{self.h.ws}/providers")["fallback_provider_id"])
        self.name_second()
        listed = self.h.api("GET", f"/api/w/{self.h.ws}/providers")
        self.assertEqual((listed["fallback_provider_id"], listed["fallback_model"]), (self.second, "fake-large"))
        self.assertEqual(self.h.client.put(path, json={"provider_id": "nope", "model": "x"}).status_code, 404)
        self.assertEqual(self.h.client.put(path, json={"provider_id": self.second, "model": " "}).status_code, 422)
        self.assertEqual(self.h.api("PUT", path, json={"provider_id": None}),
                         {"fallback_provider_id": None, "fallback_model": None})
        self.name_second()
        self.assertEqual(self.h.client.delete(f"/api/w/{self.h.ws}/providers/{self.second}").status_code, 204)
        listed = self.h.api("GET", f"/api/w/{self.h.ws}/providers")
        self.assertEqual((listed["fallback_provider_id"], listed["fallback_model"]), (None, None))

    def test_a_second_model_that_is_the_first_is_none(self) -> None:
        ws = {"fallback_provider_id": "p1", "fallback_model": "m"}
        self.assertIsNone(fallback_choice(ws, "p1", "m"))
        self.assertEqual(fallback_choice(ws, "p1", "other"), ("p1", "m"))
        self.assertIsNone(fallback_choice({"fallback_provider_id": "p1"}, "p2", "m"))
        self.assertIsNone(fallback_choice({}, "p2", "m"))


if __name__ == "__main__":
    unittest.main()
