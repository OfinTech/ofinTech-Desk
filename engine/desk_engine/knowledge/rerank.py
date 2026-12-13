"""Optional reranking of search candidates through the workspace's rerank endpoint.

The endpoint takes a query and passages and answers with a relevance score for each (Cohere, Jina, vLLM and
similar servers: ``POST <base>/rerank``). Nothing is reranked unless a workspace chooses a provider and a model.
A sealed workspace sends passages only to a model on its own network, as embeddings do. A call that fails or is
slow leaves the fused order in place, and the search log says so."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import httpx2 as httpx

from ..errors import UpstreamError
from ..llm.catalog import get_kind
from ..llm.openai_compat import upstream_error
from ..llm.registry import provider_row

if TYPE_CHECKING:
    from ..app import Engine

RERANK_TIMEOUT_SECONDS = 10.0


class Reranker:
    def __init__(self, engine: Engine, ws_id: str, provider_id: str, model: str) -> None:
        from ..egress import check_model_endpoint

        row = provider_row(engine, ws_id, provider_id)
        check_model_endpoint(engine, ws_id, row["base_url"])   # passages are not sent to a cloud model when sealed
        self.label = row["label"]
        self.base_url = row["base_url"].rstrip("/")
        self.model = model
        self.auth_header = get_kind(row["kind"]).auth_header
        self.api_key = None
        if row["secret_id"]:
            self.api_key = engine.secrets.get(row["secret_id"], workspace_id=ws_id).get("api_key")
        self.transport = engine.http_transport

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            return {}
        if self.auth_header == "api-key":
            return {"api-key": self.api_key}
        return {"Authorization": f"Bearer {self.api_key}"}

    async def rerank(self, query: str, passages: list[str]) -> list[float]:
        """A relevance score for each passage, in the order given. Higher is more relevant."""
        async with httpx.AsyncClient(timeout=RERANK_TIMEOUT_SECONDS, transport=self.transport) as client:
            resp = await client.post(f"{self.base_url}/rerank", headers=self._headers(), json={
                "model": self.model, "query": query, "documents": [p[:8000] for p in passages],
                "top_n": len(passages)})
        if resp.status_code >= 400:
            raise upstream_error(self.label, resp.status_code, resp.text)
        scores: list[float | None] = [None] * len(passages)
        try:
            for item in resp.json().get("results", []):
                index = int(item["index"])
                if 0 <= index < len(passages):
                    scores[index] = float(item["relevance_score"])
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise UpstreamError(f"{self.label} returned a reranking that could not be read.") from exc
        if any(score is None for score in scores):
            raise UpstreamError(f"{self.label} did not score every passage.")
        return [float(score) for score in scores]


def workspace_reranker(engine: Engine, workspace: dict[str, Any]) -> Reranker | None:
    if not workspace.get("rerank_provider_id") or not workspace.get("rerank_model"):
        return None
    return Reranker(engine, workspace["id"], workspace["rerank_provider_id"], workspace["rerank_model"])
