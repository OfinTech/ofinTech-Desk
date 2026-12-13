import asyncio
import json
import unittest
from unittest import mock

import httpx2 as httpx

from tests.helpers import FakeLLM, Harness

RERANK_URL = f"{FakeLLM.BASE}/rerank"
DOCUMENTS = {
    "rent.md": b"# Rent\nThe lease term is five years and the rent is due monthly.",
    "deposit.md": b"# Deposit\nThe deposit is returned after move-out, with the lease closing statement.",
    "notes.md": b"# Notes\nThe lease was discussed at the board meeting in November.",
}


class Reranking(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness()
        self.ws = self.h.setup_workspace()
        self.provider = self.h.api("GET", f"/api/w/{self.ws}/providers")["providers"][0]["id"]
        self.calls: list[dict] = []
        self.fail_with: httpx.Response | Exception | None = None
        self.h.router.add("POST", RERANK_URL, self.reranker)
        self.h.api("POST", f"/api/w/{self.ws}/documents", files=[("files", (n, b)) for n, b in DOCUMENTS.items()])
        self.h.settle()

    def tearDown(self) -> None:
        self.h.close()

    def reranker(self, req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        self.calls.append(body)
        if isinstance(self.fail_with, Exception):
            raise self.fail_with
        if self.fail_with is not None:
            return self.fail_with
        # a stand-in model that prefers passages about the deposit, whatever the keyword order was
        scores = [0.9 if "deposit" in doc.lower() else 0.1 for doc in body["documents"]]
        return httpx.Response(200, json={"results": [{"index": i, "relevance_score": s} for i, s in enumerate(scores)]})

    def search(self, query: str = "lease") -> list[dict]:
        return self.h.api("POST", f"/api/w/{self.ws}/documents/search", json={"query": query, "top_k": 3})

    def enable(self) -> None:
        self.h.api("PUT", f"/api/w/{self.ws}/knowledge/reranker", json={"provider_id": self.provider, "model": "fake-rerank"})
        self.calls.clear()  # the check call made when it was saved is not part of any search

    def search_logged(self, query: str = "lease") -> tuple[list[dict], str]:
        with self.assertLogs("desk.knowledge", "INFO") as logs:
            hits = self.search(query)
        return hits, "\n".join(logs.output)

    def search_log(self, query: str = "lease") -> str:
        return self.search_logged(query)[1]

    def test_without_a_reranker_no_request_is_made(self) -> None:
        names = [h["name"] for h in self.search()]
        self.assertEqual(len(names), 3)
        self.assertEqual(self.calls, [])
        self.assertIsNone(self.h.api("GET", f"/api/w/{self.ws}/knowledge/settings")["rerank_model"])
        self.assertIn("rerank=off", self.search_log())

    def test_a_configured_reranker_orders_the_candidates(self) -> None:
        self.enable()
        hits = self.search()
        self.assertEqual(hits[0]["name"], "deposit.md")
        self.assertEqual(len(hits), 3)
        self.assertEqual(self.calls[-1]["query"], "lease")
        self.assertEqual(self.calls[-1]["model"], "fake-rerank")
        self.assertIn("rerank=ok", self.search_log())

    def test_a_failing_reranker_keeps_the_fused_order_and_the_log_says_so(self) -> None:
        baseline = [h["name"] for h in self.search()]
        self.enable()
        self.fail_with = httpx.Response(500, json={"error": "overloaded"})
        hits, log = self.search_logged()
        self.assertEqual([h["name"] for h in hits], baseline)
        self.assertIn("rerank=fallback:UpstreamError", log)

    def test_a_timeout_keeps_the_fused_order_and_the_log_says_so(self) -> None:
        baseline = [h["name"] for h in self.search()]
        self.enable()
        self.fail_with = httpx.TimeoutException("the rerank server is slow")
        hits, log = self.search_logged()
        self.assertEqual([h["name"] for h in hits], baseline)
        self.assertIn("rerank=fallback:TimeoutException", log)

    def test_a_sealed_workspace_sends_no_passage_to_a_cloud_reranker(self) -> None:
        baseline = [h["name"] for h in self.search()]
        self.enable()
        self.h.engine.db.execute("UPDATE workspaces SET egress_policy = 'sealed' WHERE id = ?", (self.ws,))
        self.assertEqual([h["name"] for h in self.search()], baseline)
        self.assertEqual(self.calls, [])
        self.assertIn("rerank=fallback:Forbidden", self.search_log())

    def test_a_reranker_is_checked_when_saved_and_can_be_removed(self) -> None:
        resp = self.h.client.put(f"/api/w/{self.ws}/knowledge/reranker",
                                 json={"provider_id": "prov_missing", "model": "fake-rerank"})
        self.assertGreaterEqual(resp.status_code, 400)
        self.enable()
        self.assertEqual(self.h.api("GET", f"/api/w/{self.ws}/knowledge/settings")["rerank_model"], "fake-rerank")
        self.h.api("PUT", f"/api/w/{self.ws}/knowledge/reranker", json={"provider_id": None, "model": None})
        self.assertIsNone(self.h.api("GET", f"/api/w/{self.ws}/knowledge/settings")["rerank_model"])
        self.search()
        self.assertEqual(self.calls, [])

    def test_a_reranked_hit_carries_the_reranker_score_and_keeps_the_fused_score(self) -> None:
        fused = {h["name"]: h["score"] for h in self.search()}
        self.enable()
        hits = self.search()
        self.assertEqual(hits[0]["name"], "deposit.md")
        self.assertEqual(hits[0]["rerank_score"], 0.9)
        scores = [h["rerank_score"] for h in hits]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual({h["name"]: h["score"] for h in hits}, fused)

    def test_without_a_reranker_a_hit_has_no_rerank_score(self) -> None:
        self.assertTrue(all(h["rerank_score"] is None for h in self.search()))

    def test_deleting_the_reranker_provider_clears_the_reranker(self) -> None:
        self.enable()
        self.h.api("DELETE", f"/api/w/{self.ws}/providers/{self.provider}", expect=204)
        self.assertIsNone(self.h.api("GET", f"/api/w/{self.ws}/knowledge/settings")["rerank_model"])
        self.assertIn("rerank=off", self.search_log())
        self.assertEqual(self.calls, [])

    def test_after_a_failure_the_reranker_is_skipped_for_a_while(self) -> None:
        baseline = [h["name"] for h in self.search()]
        self.enable()
        self.fail_with = httpx.Response(500, json={"error": "overloaded"})
        self.search()   # the first failure pauses the reranker for this workspace
        self.fail_with = None
        calls_after_failure = len(self.calls)
        self.assertEqual([h["name"] for h in self.search()], baseline)
        self.assertEqual(len(self.calls), calls_after_failure)
        self.assertIn("rerank=paused", self.search_log())

    def test_a_reranker_slower_than_the_deadline_is_cut_off(self) -> None:
        baseline = [h["name"] for h in self.search()]
        self.enable()

        async def never_answers(_self: object, query: str, passages: list[str]) -> list[float]:
            await asyncio.sleep(60)
            return []

        with mock.patch("desk_engine.knowledge.base.RERANK_DEADLINE_SECONDS", 0.05), \
                mock.patch("desk_engine.knowledge.rerank.Reranker.rerank", never_answers):
            log = self.search_log()
        self.assertIn("rerank=fallback:TimeoutException", log)
        self.assertEqual([h["name"] for h in self.search()], baseline)

    def test_the_search_log_never_carries_the_query(self) -> None:
        self.enable()
        self.assertNotIn("lease", self.search_log())


if __name__ == "__main__":
    unittest.main()
