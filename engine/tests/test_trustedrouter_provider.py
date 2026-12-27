"""TrustedRouter as a named provider: its own address and key are used, and only OpenRouter and TrustedRouter are
told the app's name. Every request is answered by a mock."""

from __future__ import annotations

import asyncio
import unittest

from desk_engine.knowledge.embed import Embedder
from desk_engine.routes.providers import MAX_MODELS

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

    def test_every_model_of_a_long_list_is_kept(self) -> None:
        ids = [f"maker-{n:04}/model-{n:04}" for n in range(1200)]
        self.h.router.add("GET", f"{BASE}/models", {"data": [{"id": i} for i in ids]})
        added = self.h.api("POST", f"/api/w/{self.ws}/providers", json={"kind": "trustedrouter", "api_key": "tr-key"})
        self.assertEqual(added["models"], ids)
        # Settings sends the whole list back when a provider is edited: none may be lost there either
        url = f"/api/w/{self.ws}/providers/{added['id']}"
        self.assertEqual(self.h.api("PATCH", url, json={"label": "Router", "models": ids})["models"], ids)
        self.assertEqual(self.h.api("POST", f"{url}/models/refresh")["models"], ids)

    def test_a_list_without_end_is_cut(self) -> None:
        self.h.router.add("GET", f"{BASE}/models", {"data": [{"id": f"m-{n:05}"} for n in range(MAX_MODELS + 10)]})
        added = self.h.api("POST", f"/api/w/{self.ws}/providers", json={"kind": "trustedrouter", "api_key": "tr-key"})
        self.assertEqual(len(added["models"]), MAX_MODELS)

    def test_document_search_can_use_its_embedding_models(self) -> None:
        self.h.router.add("POST", f"{BASE}/embeddings", {"data": [{"index": 0, "embedding": [3.0, 4.0]}]})
        added = self.h.api("POST", f"/api/w/{self.ws}/providers", json={"kind": "trustedrouter", "api_key": "tr-key"})
        embedder = Embedder(self.h.engine, self.ws, added["id"], "qwen/qwen3-embedding-8b")
        vector = asyncio.run(embedder.embed(["rent"]))[0]
        self.assertAlmostEqual(float(vector[0]), 0.6, places=5)
        self.assertAlmostEqual(float(vector[1]), 0.8, places=5)
        sent = self.h.router.find(f"{BASE}/embeddings")[0]
        self.assertEqual((sent.headers["authorization"], sent.headers["x-title"]), ("Bearer tr-key", "OfinTech Desk"))

    def test_it_needs_a_key(self) -> None:
        self.h.api("POST", f"/api/w/{self.ws}/providers", json={"kind": "trustedrouter"}, expect=422)


if __name__ == "__main__":
    unittest.main()
