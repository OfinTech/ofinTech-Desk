"""Retrieval benchmark over the invented finance documents in fixtures/retrieval.

Each question names the document, the heading or table row that holds its answer, and a phrase copied from
that passage. A search finds the answer when a hit from that document contains the phrase. recall@k is the
share of questions answered within the top k; MRR is the mean of 1/rank of the first answer, 0 when none is
in the top TOP_K.

Keyword-only runs need no network and are deterministic, so the build runs them (tests/test_retrieval_benchmark.py).
Hybrid runs need a real embedding model and are run by hand:

    python -m tests.retrieval_bench --embed-base-url http://localhost:11434/v1 --embed-model nomic-embed-text
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "retrieval"
TOP_K = 10
KS = (1, 3, 5, 10)
LANGUAGES = ("en", "es", "fr", "ar")
KINDS = ("keyword", "paraphrase", "table_row", "cross_language")


def load_questions(root: Path = ROOT) -> list[dict[str, Any]]:
    return json.loads((root / "questions.json").read_text(encoding="utf-8"))["questions"]


def document_paths(root: Path = ROOT) -> list[Path]:
    return sorted((root / "documents").iterdir())


def answered_rank(hits: list[dict[str, Any]], question: dict[str, Any]) -> int | None:
    phrase = question["answer"].lower()
    for rank, hit in enumerate(hits, start=1):
        if hit["name"] == question["document"] and phrase in hit["text"].lower():
            return rank
    return None


def summarise(ranks: list[int | None]) -> dict[str, float]:
    summary: dict[str, float] = {"n": len(ranks)}
    for k in KS:
        summary[f"recall@{k}"] = sum(1 for r in ranks if r is not None and r <= k) / len(ranks)
    summary["mrr"] = sum(1 / r for r in ranks if r is not None) / len(ranks)
    return summary


def score(questions: list[dict[str, Any]], ranks: dict[str, int | None]) -> dict[str, dict[str, float]]:
    """All questions, then each language and each kind of question, as one summary per group."""
    groups: dict[str, list[int | None]] = {"all": [ranks[q["id"]] for q in questions]}
    for lang in LANGUAGES:
        groups[f"language {lang}"] = [ranks[q["id"]] for q in questions if q["language"] == lang]
    for kind in KINDS:
        groups[f"kind {kind}"] = [ranks[q["id"]] for q in questions if q["kind"] == kind]
    return {name: summarise(values) for name, values in groups.items() if values}


def format_table(scores: dict[str, dict[str, float]]) -> str:
    head = "| Group | n | " + " | ".join(f"recall@{k}" for k in KS) + " | MRR |"
    rule = "|---|---:|" + "---:|" * (len(KS) + 1)
    lines = [head, rule]
    for name, s in scores.items():
        cells = [f"{s[f'recall@{k}']:.3f}" for k in KS] + [f"{s['mrr']:.3f}"]
        lines.append(f"| {name} | {int(s['n'])} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def index(h: Any, ws: str) -> None:
    files = [("files", (p.name, p.read_bytes())) for p in document_paths()]
    result = h.api("POST", f"/api/w/{ws}/documents", files=files)
    if result["failed"]:
        raise RuntimeError(f"documents were not added: {result['failed']}")
    h.settle()


def search_ranks(h: Any, ws_id: str, questions: list[dict[str, Any]]) -> dict[str, int | None]:
    workspace = h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (ws_id,))
    ranks: dict[str, int | None] = {}
    for q in questions:
        hits = h.client.portal.call(functools.partial(h.engine.knowledge.search, workspace, q["question"], top_k=TOP_K))
        ranks[q["id"]] = answered_rank(hits, q)
    return ranks


def main(argv: list[str] | None = None) -> None:
    from desk_engine.app import Engine, create_app
    from starlette.testclient import TestClient

    from tests.helpers import settings

    parser = argparse.ArgumentParser(description="Keyword and hybrid retrieval scores over fixtures/retrieval.")
    parser.add_argument("--embed-base-url", required=True, help="OpenAI-compatible base URL that serves /embeddings")
    parser.add_argument("--embed-model", required=True, help="embedding model name at that endpoint")
    parser.add_argument("--api-key-env", default="DESK_EMBED_API_KEY", help="environment variable holding the key")
    args = parser.parse_args(argv)

    with tempfile.TemporaryDirectory() as tmp:
        # Same engine as tests/helpers.Harness, but with the real network, so the embedding endpoint is reached.
        cfg = settings(Path(tmp), "desktop")
        engine = Engine(cfg)
        app = create_app(cfg, engine=engine)
        client = TestClient(app, base_url="http://localhost")
        client.__enter__()
        client.headers["authorization"] = f"Bearer {cfg.local_token}"

        class Live:
            def __init__(self) -> None:
                self.client, self.engine = client, engine

            def api(self, method: str, path: str, expect: int | None = 200, **kw: Any) -> Any:
                resp = self.client.request(method, path, **kw)
                if expect is not None and resp.status_code != expect:
                    raise RuntimeError(f"{method} {path} -> {resp.status_code}: {resp.text[:300]}")
                return resp.json() if resp.content else None

            def settle(self) -> None:
                import asyncio

                async def run() -> None:
                    await asyncio.wait_for(engine.knowledge.wait_idle(), 600)

                self.client.portal.call(run)

        h = Live()
        try:
            keyword_ws = h.api("POST", "/api/workspaces", json={
                "name": "Benchmark keyword", "base_currency": "GBP", "country": "GB", "fiscal_year_start_month": 4,
                "accounting_framework": "IFRS", "timezone": "Europe/London"})["id"]
            hybrid_ws = h.api("POST", "/api/workspaces", json={
                "name": "Benchmark hybrid", "base_currency": "GBP", "country": "GB", "fiscal_year_start_month": 4,
                "accounting_framework": "IFRS", "timezone": "Europe/London"})["id"]
            index(h, keyword_ws)
            index(h, hybrid_ws)
            provider = h.api("POST", f"/api/w/{hybrid_ws}/providers", json={
                "kind": "openai_compatible", "label": "Benchmark embeddings", "base_url": args.embed_base_url,
                "api_key": os.environ.get(args.api_key_env, "none")})
            h.api("PUT", f"/api/w/{hybrid_ws}/knowledge/embeddings",
                  json={"provider_id": provider["id"], "model": args.embed_model})
            h.settle()

            questions = load_questions()
            print(f"Keyword only (no embeddings), {len(questions)} questions:")
            print(format_table(score(questions, search_ranks(h, keyword_ws, questions))))
            print()
            print(f"Hybrid, model {args.embed_model} at {args.embed_base_url}:")
            print(format_table(score(questions, search_ranks(h, hybrid_ws, questions))))
        finally:
            client.__exit__(None, None, None)
            engine.db.close()



if __name__ == "__main__":
    main()
