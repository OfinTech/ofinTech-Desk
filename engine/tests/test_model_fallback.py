"""A workspace's second model (issue #246): an agent run moves to it when the first provider is out or rate-limited
after its retries, and only then.

The first provider is scripted to fail in each way; the second is the usual fake model. Each case checks which
provider was asked, what the run and the conversation say, and where the usage was recorded.
"""

from __future__ import annotations

import dataclasses
import json
import os
import unittest
from unittest import mock

import httpx2 as httpx

from desk_engine.db import loads
from desk_engine.knowledge import ocr
from desk_engine.llm.registry import fallback_choice
from desk_engine.studio import trial

from .helpers import FakeLLM, Harness
from .test_vision_invoice_extraction import make_invoice_png, sse_text, sse_tool_call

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

    def first_answers_once(self, answer: httpx.Response) -> None:
        """The first provider answers its first call, and is out from then on."""
        def handler(request):
            self.first_calls += 1
            return answer if self.first_calls == 1 else httpx.Response(503, text="overloaded")
        self.h.router.add("POST", f"{FIRST}/chat/completions", handler)

    def turn(self, text: str = "How did October go?", **thread: object) -> dict:
        t = self.h.api("POST", f"/api/w/{self.h.ws}/threads", json=thread)["id"]
        self.h.api("POST", f"/api/w/{self.h.ws}/threads/{t}/messages", json={"text": text})
        return self.h.wait_run(t)

    def run_state(self, d: dict) -> dict:
        row = self.h.engine.db.one("SELECT state FROM agent_runs WHERE id = ?", (d["run"]["id"],))
        return loads(row["state"], {})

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
                # the notice names no provider and quotes nothing of its error: an embedded chat passes it on
                for told in ("First", "Second", "first.test", "overloaded", "slow down", "refused"):
                    self.assertNotIn(told, switch[0]["content"])
                self.assertIn("second model", switch[0]["content"])
                self.assertEqual((switch[0]["payload"]["from_model"], switch[0]["payload"]["model"]),
                                 ("first-model", "fake-large"))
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

    def test_a_run_whose_second_model_is_gone_on_resume_goes_back_to_its_own(self) -> None:
        # it waited for an approval on the second model; the approved action runs, and when the second model can no
        # longer be built the run still answers, with the first
        def deleted() -> None:
            self.assertEqual(self.h.client.delete(f"/api/w/{self.h.ws}/providers/{self.second}").status_code, 204)

        def sealed() -> None:
            self.h.engine.db.execute("UPDATE workspaces SET egress_policy = 'sealed' WHERE id = ?", (self.h.ws,))
        own_network = dataclasses.replace(self.h.engine.settings, egress_allow=("first.test",))
        for unusable in (deleted, sealed):
            with self.subTest(unusable.__name__), mock.patch.object(self.h.engine, "settings", own_network):
                self.h.engine.db.execute("UPDATE workspaces SET egress_policy = 'open' WHERE id = ?", (self.h.ws,))
                self.second = self.h.api("POST", f"/api/w/{self.h.ws}/providers", json={
                    "kind": "openai_compatible", "label": "Second", "base_url": FakeLLM.BASE, "api_key": "sk-second"})["id"]
                self.resumed_after(unusable)

    def resumed_after(self, unusable) -> None:
        self.name_second()
        self.fail_first(httpx.Response(503, text="overloaded"))
        self.h.llm.script = [[("message_colleague", {"member": "me@this-computer.local", "message": "Post the accruals."})]]
        t = self.h.api("POST", f"/api/w/{self.h.ws}/threads", json={})["id"]
        self.h.api("POST", f"/api/w/{self.h.ws}/threads/{t}/messages", json={"text": "remind the team"})
        self.assertEqual(self.h.wait_run(t)["run"]["status"], "waiting_approval")
        unusable()
        self.h.router.add("POST", f"{FIRST}/chat/completions", lambda request: sse_text("Sent."))
        approval = self.h.api("GET", f"/api/w/{self.h.ws}/approvals")[0]
        self.h.api("POST", f"/api/w/{self.h.ws}/approvals/{approval['id']}/decide", json={"approve": True})
        d = self.h.wait_run(t)
        self.assertEqual(d["run"]["status"], "done")
        tool = [m for m in d["messages"] if m["role"] == "tool"]
        # the approved call was carried out (a sealed workspace has no colleague messages: it says so, as it would)
        self.assertEqual([m["payload"]["status"] for m in tool], ["ok" if unusable.__name__ == "deleted" else "error"])
        answer = [m for m in d["messages"] if m["role"] == "assistant"][-1]
        self.assertEqual(answer["content"], "Sent.")
        self.assertEqual((answer["payload"]["provider_id"], answer["payload"]["model"]), (self.first, "first-model"))
        self.assertNotIn("switched_from", answer["payload"])
        self.assertNotIn("model_switch", self.run_state(d))

    def test_a_model_chosen_for_the_conversation_during_the_wait_goes_first(self) -> None:
        self.name_second()
        self.fail_first(httpx.Response(503, text="overloaded"))
        self.h.llm.script = [[("message_colleague", {"member": "me@this-computer.local", "message": "Post the accruals."})]]
        t = self.h.api("POST", f"/api/w/{self.h.ws}/threads", json={})["id"]
        self.h.api("POST", f"/api/w/{self.h.ws}/threads/{t}/messages", json={"text": "remind the team"})
        self.assertEqual(self.h.wait_run(t)["run"]["status"], "waiting_approval")
        self.h.api("PATCH", f"/api/w/{self.h.ws}/threads/{t}", json={"provider_id": self.first, "model": "first-model"})
        self.h.router.add("POST", f"{FIRST}/chat/completions", lambda request: sse_text("Sent."))
        approval = self.h.api("GET", f"/api/w/{self.h.ws}/approvals")[0]
        self.h.api("POST", f"/api/w/{self.h.ws}/approvals/{approval['id']}/decide", json={"approve": True})
        d = self.h.wait_run(t)
        self.assertEqual(d["run"]["status"], "done")
        self.assertEqual(len(self.h.llm.calls), 1)                # the second model was not asked after the wait
        answer = [m for m in d["messages"] if m["role"] == "assistant"][-1]
        self.assertEqual((answer["payload"]["provider_id"], answer["payload"]["model"]), (self.first, "first-model"))
        self.assertNotIn("switched_from", answer["payload"])
        self.assertNotIn("model_switch", self.run_state(d))

    def test_the_next_turn_back_on_the_first_provider_is_sent_ids_it_takes(self) -> None:
        # the first provider here takes only ids of nine letters or digits (Mistral's rule); the second model's calls
        # reach it on the next turn of the conversation, once it is back
        self.name_second()
        self.fail_first(httpx.Response(503, text="overloaded"))
        self.h.llm.script = [[("list_datasets", {})], "There are no datasets yet."]
        t = self.h.api("POST", f"/api/w/{self.h.ws}/threads", json={})["id"]
        self.h.api("POST", f"/api/w/{self.h.ws}/threads/{t}/messages", json={"text": "Which datasets do we have?"})
        self.assertEqual(self.h.wait_run(t)["run"]["status"], "done")
        refused: list[str] = []

        def strict(request):
            body = json.loads(request.content)
            ids = [c["id"] for m in body["messages"] for c in m.get("tool_calls") or []]
            ids += [m["tool_call_id"] for m in body["messages"] if m.get("tool_call_id")]
            refused.extend(i for i in ids if not (len(i) == 9 and i.isalnum()))
            if refused:
                return httpx.Response(400, json={"error": {"message": "Tool call id must be 9 letters or digits"}})
            return sse_text("Still none.")
        self.h.router.add("POST", f"{FIRST}/chat/completions", strict)
        self.h.api("POST", f"/api/w/{self.h.ws}/threads/{t}/messages", json={"text": "And now?"})
        d = self.h.wait_run(t)
        self.assertEqual(d["run"]["status"], "done", refused)
        answer = [m for m in d["messages"] if m["role"] == "assistant"][-1]
        self.assertEqual((answer["content"], answer["payload"]["provider_id"]), ("Still none.", self.first))
        # a turn wholly on the second model, then one on the first: each is priced at the model it ran on
        turns = self.h.engine.db.all("SELECT usage, state FROM agent_runs WHERE thread_id = ? ORDER BY created_at", (t,))
        parts = {(m["provider_id"], m["name"]): (u["input_tokens"], u["output_tokens"])
                 for m, u in trial.priced_parts({"name": "first-model", "provider_id": self.first}, turns)}
        self.assertEqual(parts, {(self.second, "fake-large"): (200, 40), (self.first, "first-model"): (30, 18)})

    def test_two_models_on_one_provider_entry_are_sent_ids_each_takes(self) -> None:
        # a gateway: the second model is on the same provider entry as the first. Its calls reach the first model on
        # the next turn, which here takes only ids of nine letters or digits
        self.h.api("PUT", f"/api/w/{self.h.ws}/fallback-model", json={"provider_id": self.first, "model": "other-model"})
        turn, refused = [1], []

        def gateway(request):
            body = json.loads(request.content)
            if body["model"] == "first-model":
                if turn[0] == 1:
                    return httpx.Response(503, text="overloaded")
                ids = [c["id"] for m in body["messages"] for c in m.get("tool_calls") or []]
                ids += [m["tool_call_id"] for m in body["messages"] if m.get("tool_call_id")]
                refused.extend(i for i in ids if not (len(i) == 9 and i.isalnum()))
                if refused:
                    return httpx.Response(400, json={"error": {"message": "Tool call id must be 9 letters or digits"}})
                return sse_text("Still none.")
            if not any(m["role"] == "tool" for m in body["messages"]):
                return sse_tool_call("call_gateway_1", "list_datasets", {})
            return sse_text("There are no datasets yet.")
        self.h.router.add("POST", f"{FIRST}/chat/completions", gateway)
        t = self.h.api("POST", f"/api/w/{self.h.ws}/threads", json={})["id"]
        self.h.api("POST", f"/api/w/{self.h.ws}/threads/{t}/messages", json={"text": "Which datasets do we have?"})
        d = self.h.wait_run(t)
        self.assertEqual(d["run"]["status"], "done")
        self.assertEqual(len(self.events(d, "model_switch")), 1)
        turn[0] = 2
        self.h.api("POST", f"/api/w/{self.h.ws}/threads/{t}/messages", json={"text": "And now?"})
        d = self.h.wait_run(t)
        self.assertEqual(d["run"]["status"], "done", refused)
        self.assertEqual([m for m in d["messages"] if m["role"] == "assistant"][-1]["content"], "Still none.")

    def test_each_turn_is_priced_at_the_model_it_ran_on(self) -> None:
        # a turn on the first model, and the next wholly on the second (a team's later step that starts in an outage)
        first = {"name": "first-model", "provider_id": "p1"}
        turns = [{"usage": json.dumps({"input_tokens": 20, "output_tokens": 12}), "state": json.dumps({"usage_by_model": [
                     {"provider_id": "p1", "model": "first-model", "input_tokens": 20, "output_tokens": 12}]})},
                 {"usage": json.dumps({"input_tokens": 100, "output_tokens": 20}), "state": json.dumps({"usage_by_model": [
                     {"provider_id": "p2", "model": "fake-large", "input_tokens": 100, "output_tokens": 20}]})},
                 {"usage": json.dumps({"input_tokens": 5, "output_tokens": 1}), "state": "{}"}]     # kept before the count
        parts = {(m["provider_id"], m["name"]): (t["input_tokens"], t["output_tokens"])
                 for m, t in trial.priced_parts(first, turns)}
        self.assertEqual(parts, {("p1", "first-model"): (25, 13), ("p2", "fake-large"): (100, 20)})

    def test_the_answer_keeps_the_message_the_failed_call_started(self) -> None:
        # the embedded chat (AG-UI) opens a message at its start: the second model's answer is that message
        self.name_second()
        self.fail_first(httpx.Response(503, text="overloaded"))
        self.h.llm.script = ["October revenue was 120,450.00."]
        published: list[dict] = []
        publish = self.h.engine.events.publish

        def record(channel, event):
            published.append(event)
            return publish(channel, event)
        with mock.patch.object(self.h.engine.events, "publish", record):
            d = self.turn()
        self.assertEqual(d["run"]["status"], "done")
        answer = [m for m in d["messages"] if m["role"] == "assistant"][-1]
        started = {e["message_id"] for e in published if e.get("type") == "assistant_start"}
        self.assertEqual(started, {answer["id"]})

    def test_a_run_that_used_both_models_is_priced_at_each_rate(self) -> None:
        self.name_second()
        self.first_answers_once(sse_tool_call("call_1", "list_datasets", {}))          # 20 in, 12 out
        self.h.llm.script = ["There are no datasets yet."]                              # 100 in, 20 out
        d = self.turn("Which datasets do we have?")
        self.assertEqual(d["run"]["status"], "done")
        by_model = {(r["provider_id"], r["model"]): (r["input_tokens"], r["output_tokens"])
                    for r in self.run_state(d)["usage_by_model"]}
        self.assertEqual(by_model, {(self.first, "first-model"): (20, 12), (self.second, "fake-large"): (100, 20)})
        self.assertEqual(sorted(self.usage()), sorted(by_model))                 # as Settings -> Usage has it
        # the first model's call reaches the second with an id every provider takes, its result with the same one
        sent = self.h.llm.calls[0]["messages"]
        asked = [c["id"] for m in sent if m["role"] == "assistant" for c in m.get("tool_calls") or []]
        answered = [m["tool_call_id"] for m in sent if m["role"] == "tool"]
        self.assertEqual(len(asked), 1)
        self.assertRegex(asked[0], r"^[a-zA-Z0-9]{9}$")
        self.assertEqual(answered, asked)
        tool = next(m for m in d["messages"] if m["role"] == "tool")
        self.assertEqual(tool["payload"]["tool_call_id"], "call_1")              # what is stored is as it was given

        turns = self.h.engine.db.all("SELECT usage, state, created_at FROM agent_runs WHERE id = ?", (d["run"]["id"],))
        parts = trial.priced_parts({"name": "first-model", "provider_id": self.first}, turns)
        self.assertEqual(trial.models_named(None, parts), "first-model, fake-large")
        at = turns[0]["created_at"]
        for model, rates in (("first-model", (1.0, 2.0)), ("fake-large", (3.0, 15.0))):
            self.h.api("POST", f"/api/w/{self.h.ws}/prices", json={
                "model": model, "currency": "USD", "input_per_m": rates[0], "output_per_m": rates[1],
                "effective_from": "2026-01-01"})
        cost = trial._cost(self.h.engine, self.h.ws, parts, at)
        expected = (20 * 1.0 + 12 * 2.0 + 100 * 3.0 + 20 * 15.0) / 1_000_000
        self.assertEqual(cost, {"amount": round(expected, 6), "currency": "USD"})
        self.h.engine.db.execute("DELETE FROM model_prices WHERE model = 'first-model'")
        self.assertIsNone(trial._cost(self.h.engine, self.h.ws, parts, at))        # half priced is not priced

    def test_images_the_first_model_could_not_be_sent_go_to_a_second_that_may_have_them(self) -> None:
        # cloud vision is off: the cloud first model is sent no image, a second model on the own network is
        self.name_second()
        local = dataclasses.replace(self.h.engine.settings, egress_allow=("llm.test",))
        env = mock.patch.dict(os.environ, {"DESK_OCR": "off"})
        env.start()
        self.addCleanup(env.stop)
        ocr.tesseract.cache_clear()
        self.addCleanup(ocr.tesseract.cache_clear)
        up = self.h.api("POST", f"/api/w/{self.h.ws}/documents", files=[("files", ("receipt.png", make_invoice_png()))])
        self.h.settle()
        doc = up["added"][0]["id"]
        self.first_answers_once(sse_tool_call("call_1", "read_document", {"document_id": doc}))
        sent: list[dict] = []

        def second(request):
            sent.append(json.loads(request.content))
            return sse_text("Total 459.99.")
        self.h.router.add("POST", f"{FakeLLM.BASE}/chat/completions", second)
        with mock.patch.object(self.h.engine, "settings", local):
            d = self.turn("Read this receipt.")
        self.assertEqual(d["run"]["status"], "done")
        self.assertEqual(len(sent), 1)
        last = sent[0]["messages"][-1]
        self.assertTrue(any(p.get("type") == "image_url" for p in last["content"]))
        self.assertFalse(any("cloud vision is disabled" in str(m["content"]) for m in sent[0]["messages"]))

    def test_images_a_first_model_could_not_read_go_to_a_second_that_can(self) -> None:
        # cloud vision is on; the first model answers that it takes no images, then is out: the second is sent them
        from desk_engine.llm import openai_compat
        openai_compat._REFUSES_VISION.clear()
        self.addCleanup(openai_compat._REFUSES_VISION.clear)
        self.name_second()
        self.h.api("PATCH", f"/api/w/{self.h.ws}", json={"cloud_vision": True})
        env = mock.patch.dict(os.environ, {"DESK_OCR": "off"})
        env.start()
        self.addCleanup(env.stop)
        ocr.tesseract.cache_clear()
        self.addCleanup(ocr.tesseract.cache_clear)
        up = self.h.api("POST", f"/api/w/{self.h.ws}/documents", files=[("files", ("receipt.png", make_invoice_png()))])
        self.h.settle()
        doc = up["added"][0]["id"]

        def first(request):
            self.first_calls += 1
            if self.first_calls == 1:
                return sse_tool_call("call_1", "read_document", {"document_id": doc})
            if self.first_calls == 2:
                return httpx.Response(400, json={"error": {"message": "This model does not support image input."}})
            return httpx.Response(503, text="overloaded")
        self.h.router.add("POST", f"{FIRST}/chat/completions", first)
        sent: list[dict] = []

        def second(request):
            sent.append(json.loads(request.content))
            return sse_text("Total 459.99.")
        self.h.router.add("POST", f"{FakeLLM.BASE}/chat/completions", second)
        d = self.turn("Read this receipt.")
        self.assertEqual(d["run"]["status"], "done")
        self.assertEqual(len(self.events(d, "model_switch")), 1)
        self.assertEqual(len(sent), 1)
        self.assertTrue(any(p.get("type") == "image_url" for p in sent[0]["messages"][-1]["content"]))
        self.assertFalse(any("does not support image input" in str(m["content"]) for m in sent[0]["messages"]))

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

    def test_a_conversation_with_its_own_model_keeps_it(self) -> None:
        # a model chosen for a conversation (to keep its content in house, say) is not stood in for
        self.name_second()
        self.fail_first(httpx.Response(503, text="overloaded"))
        for own in ({"provider_id": "first", "model": "first-model"}, {"provider_id": "first"}):
            with self.subTest(own):
                self.first_calls = 0
                d = self.turn(**{k: self.first if v == "first" else v for k, v in own.items()})
                self.assertEqual(d["run"]["status"], "error")
                self.assertEqual(d["run"]["error_code"], "llm_unavailable")
                self.assertEqual(self.first_calls, 3)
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
