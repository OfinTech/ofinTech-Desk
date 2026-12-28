"""A provider's model list is kept whole when it is added, edited and refreshed, up to a limit that only a broken answer
reaches. Every request is answered by a mock."""

from __future__ import annotations

import unittest

from desk_engine.routes.providers import MAX_MODELS

from .helpers import Harness

BASE = "https://openrouter.ai/api/v1"


class LongModelLists(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)
        self.ws = self.h.setup_workspace()

    def _add(self, ids: list[str]) -> dict:
        self.h.router.add("GET", f"{BASE}/models", {"data": [{"id": i} for i in ids]})
        return self.h.api("POST", f"/api/w/{self.ws}/providers", json={"kind": "openrouter", "api_key": "router-key"})

    def test_every_model_of_a_long_list_is_kept(self) -> None:
        ids = [f"maker-{n:04}/model-{n:04}" for n in range(1200)]
        added = self._add(ids)
        self.assertEqual(added["models"], ids)
        # Settings sends the whole list back when a provider is edited: none may be lost there either
        url = f"/api/w/{self.ws}/providers/{added['id']}"
        self.assertEqual(self.h.api("PATCH", url, json={"label": "Router", "models": ids})["models"], ids)
        self.assertEqual(self.h.api("POST", f"{url}/models/refresh")["models"], ids)

    def test_a_list_without_end_is_cut(self) -> None:
        ids = [f"m-{n:05}" for n in range(MAX_MODELS + 10)]
        added = self._add(ids)
        self.assertEqual(added["models"], ids[:MAX_MODELS])
        url = f"/api/w/{self.ws}/providers/{added['id']}"
        self.assertEqual(self.h.api("PATCH", url, json={"models": ids})["models"], ids[:MAX_MODELS])
        self.assertEqual(self.h.api("POST", f"{url}/models/refresh")["models"], ids[:MAX_MODELS])


if __name__ == "__main__":
    unittest.main()
