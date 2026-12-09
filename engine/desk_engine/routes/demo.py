"""Loading and removing the Harbor Line demo company (``demo.py``).

Editor, not admin: putting invented figures into a workspace and taking them out again is ordinary data work, and
asking for an administrator would put the first useful thing a new person can do behind the one role a trial
workspace often has only one of.

Reading the files and reshaping the ledger's rows is CPU work, so it runs off the event loop exactly as an
uploaded file does.
"""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel, Field

from .. import demo
from ..web import Ctx, Router

router = Router()


def _dataset(ds: dict[str, Any]) -> dict[str, Any]:
    return {"id": ds["id"], "name": ds["name"], "row_count": ds.get("row_count"), "source": ds.get("source")}


def _company(c: dict[str, Any]) -> dict[str, Any]:
    return {k: c.get(k) for k in ("key", "name", "sector", "about", "currency", "fiscal_year_start_month")}


@router.get("/api/w/{ws}/demo", role="viewer")
async def state(ctx: Ctx) -> dict[str, Any]:
    """Whether this build carries the demo, and what of it is already in this workspace."""
    datasets = await asyncio.to_thread(demo.loaded, ctx.engine, ctx.ws_id)
    every = await asyncio.to_thread(demo.companies)
    current = (datasets[0].get("source_ref") or {}).get("company") if datasets else None
    return {"available": demo.available(), "company": current or demo.COMPANY,
            "companies": [_company(c) for c in every],
            "loaded": [_dataset(d) for d in datasets]}


class LoadIn(BaseModel):
    #: Which demo company (``demo.companies()``); none means Harbor Line, as before.
    company: str | None = Field(default=None, max_length=64)


@router.post("/api/w/{ws}/demo", role="editor", body=LoadIn)
async def load(ctx: Ctx) -> dict[str, Any]:
    b: LoadIn = ctx.body
    key = b.company or demo.DEFAULT
    datasets = await asyncio.to_thread(demo.load, ctx.engine, ctx.ws_id, ctx.user_id, key)
    company = (datasets[0].get("source_ref") or {}).get("company") if datasets else demo.COMPANY
    return {"company": company, "loaded": [_dataset(d) for d in datasets]}


@router.delete("/api/w/{ws}/demo", role="editor", fresh=True)
async def remove(ctx: Ctx) -> dict[str, Any]:
    removed = await asyncio.to_thread(demo.remove, ctx.engine, ctx.ws_id)
    return {"removed": removed}
