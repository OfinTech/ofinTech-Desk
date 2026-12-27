"""TrustedRouter as a named provider: its own address and key are used, and only OpenRouter and TrustedRouter are
told the app's name. Every request is answered by a mock."""

from __future__ import annotations

import unittest

from .helpers import FakeLLM, Harness, sse

BASE = "https://api.trustedrouter.com/v1"


class TrustedRouter(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)
        # two rows of the public list, cut down to the fields a reader might look at
        self.h.router.add("GET", f"{BASE}/models", {"data": [
            {"id": "openai/gpt-6-luna", "context_length": 400000, "architecture": {"output_modalities": ["text"]}},
            {"id": "deepseek/deepseek-v4-flash", "context_length": 1048576,
             "architecture": {"output_modalities": ["text"]}}]})
        self.h.router.add("POST", f"{BASE}/chat/completions", lambda _req: sse([
            {"choices": [{"delta": {"content": "OK"}}]}, {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            {"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 1}}]))
        self.ws = self.h.setup_workspace()

    def test_models_are_listed_and_asked_with_its_own_key_and_the_app_s_name(self) -> None:
        added = self.h.api("POST", f"/api/w/{self.ws}/providers", json={"kind": "trustedrouter", "api_key": "tr-key"})
        self.assertIsNone(added["warning"])
        self.assertEqual((added["label"], added["base_url"]), ("TrustedRouter", BASE))
        self.assertEqual(added["models"], ["deepseek/deepseek-v4-flash", "openai/gpt-6-luna"])
        reply = self.h.api("POST", f"/api/w/{self.ws}/providers/{added['id']}/test",
                           json={"model": "deepseek/deepseek-v4-flash"})
        self.assertEqual(reply["reply"], "OK")
        sent = self.h.router.find(BASE)
        self.assertEqual([r.method for r in sent], ["GET", "POST"])
        for request in sent:
            self.assertEqual(request.headers["authorization"], "Bearer tr-key")
            self.assertEqual(request.headers["x-title"], "OfinTech Desk")
        for request in self.h.router.find(FakeLLM.BASE):
            self.assertNotIn("x-title", request.headers)

    def test_it_needs_a_key(self) -> None:
        self.h.api("POST", f"/api/w/{self.ws}/providers", json={"kind": "trustedrouter"}, expect=422)


if __name__ == "__main__":
    unittest.main()
