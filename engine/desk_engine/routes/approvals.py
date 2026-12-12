"""The approvals inbox: actions proposed by the agent or by workflows."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ..conversations import may_open
from ..db import loads
from ..studio import review
from ..web import Ctx, Router

router = Router()


@router.get("/api/w/{ws}/approvals", role="viewer")
async def list_approvals(ctx: Ctx) -> list[dict[str, Any]]:
    status = ctx.request.query_params.get("status", "pending")
    params: list[Any] = [ctx.ws_id]
    sql = ("SELECT a.*, u.name AS requested_by_name, d.name AS decided_by_name FROM approvals a "
           "LEFT JOIN users u ON u.id = a.requested_by LEFT JOIN users d ON d.id = a.decided_by WHERE a.workspace_id = ?")
    if status != "all":
        sql += " AND a.status = ?"
        params.append(status)
    rows = ctx.engine.db.all(sql + " ORDER BY a.created_at DESC LIMIT 200", params)
    for r in rows:
        r["arguments"] = loads(r["arguments"], {})
        r["result"] = loads(r["result"], None)
    # who may decide each one; and an approval a Studio agent asked for keeps its words for those who oversee the
    # agent (desk_engine.studio.review): any other member sees that it waits, and not what it says
    review.shade(ctx.engine, rows, ctx.user_id, ctx.role or "viewer")
    for r in rows:
        if r["source"] == "agent":
            # the link to the conversation is for a reader who may open it; the action itself is on the card
            t = ctx.engine.db.one("SELECT t.id, t.visibility, t.created_by FROM agent_runs r JOIN threads t ON "
                                  "t.id = r.thread_id WHERE r.id = ?", (r["source_id"],))
            r["thread_id"] = t["id"] if t and may_open(t, ctx.user_id) else None
        else:
            run = ctx.engine.db.one("SELECT workflow_id, agent_id FROM workflow_runs WHERE id = ?", (r["source_id"],))
            r["workflow_id"] = run["workflow_id"] if run else None
            r["agent_id"] = run["agent_id"] if run else None        # a Studio agent's run: its page is the agent's
            r.setdefault("run_id", r["source_id"])
    return rows


class DecideIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=1000)


@router.post("/api/w/{ws}/approvals/{aid}/decide", role="viewer", body=DecideIn)
async def decide(ctx: Ctx) -> dict[str, Any]:
    from ..approvals import INTERNAL_TOOLS

    appr = ctx.engine.db.one("SELECT tool FROM approvals WHERE id = ? AND workspace_id = ?",
                             (ctx.request.path_params["aid"], ctx.ws_id))
    if appr and ctx.body.approve and appr["tool"] not in INTERNAL_TOOLS:
        ctx.require_fresh()   # approving an action that leaves the workspace is a high-risk action of its own
    return await ctx.engine.agent.decide(ctx.workspace, ctx.request.path_params["aid"], ctx.user_id, ctx.role or "viewer",
                                         ctx.body.approve, ctx.body.note)
