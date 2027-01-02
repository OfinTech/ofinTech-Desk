"""The workspace's monthly budget for model calls (see ``desk_engine.token_budget``).

Every member may read how far the month has come, because it is their run that is refused. The amounts are for
admins, as the usage page is.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from .. import token_budget
from ..db import now
from ..errors import Invalid, NotFound
from ..web import Ctx, Router, role_at_least

router = Router()
FOR_MEMBERS = ("level", "percent", "warn_percent", "resets_on")
SET = ("unit", "amount", "currency", "warn_percent")


class BudgetIn(BaseModel):
    unit: Literal["tokens", "money"]
    amount: float = Field(gt=0, le=1e12)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    warn_percent: int = Field(default=80, ge=1, le=99)


@router.get("/api/w/{ws}/token-budget", role="viewer")
async def get_budget(ctx: Ctx) -> dict[str, Any]:
    state = token_budget.status(ctx.engine.db, ctx.workspace)
    if state is not None and not role_at_least(ctx.role or "viewer", "admin"):
        state = {k: state[k] for k in FOR_MEMBERS}
    return {"budget": state}


@router.put("/api/w/{ws}/token-budget", role="admin", body=BudgetIn)
async def put_budget(ctx: Ctx) -> dict[str, Any]:
    b: BudgetIn = ctx.body
    db = ctx.engine.db
    currency = (b.currency or "").strip().upper() or None
    if b.unit == token_budget.TOKENS:
        currency = None
        if b.amount != int(b.amount):
            raise Invalid("Write the tokens as a whole number.", code="bad_amount")
    elif currency is None:
        raise Invalid("Choose the currency of the budget.", code="no_currency")
    elif not db.one("SELECT 1 FROM model_prices WHERE workspace_id = ? AND currency = ?", (ctx.ws_id, currency)):
        # nothing would ever count towards it, so it would never stop anything
        raise Invalid(f"No token rate has been entered in {currency}, so nothing would count towards this budget. Add "
                      "the rate first, or set the budget in tokens.", code="no_rate")
    values = {"unit": b.unit, "amount": b.amount, "currency": currency, "warn_percent": b.warn_percent}
    before = db.one("SELECT * FROM token_budgets WHERE workspace_id = ?", (ctx.ws_id,))
    # a changed budget is a new one to be warned about, so what people were told is forgotten
    row = values | {"told": None, "updated_by": ctx.user_id, "updated_at": now()}
    if before is None:
        db.insert("token_budgets", {"workspace_id": ctx.ws_id, **row})
        ctx.audit("token_budget.set", ctx.ws_id, values)
    elif any(before[k] != values[k] for k in SET):
        db.update("token_budgets", ctx.ws_id, row, key="workspace_id")
        ctx.audit("token_budget.change", ctx.ws_id, {"was": {k: before[k] for k in SET}, "now": values})
    return {"budget": token_budget.status(db, ctx.workspace)}


@router.delete("/api/w/{ws}/token-budget", role="admin", fresh=True)
async def delete_budget(ctx: Ctx) -> dict[str, Any]:
    db = ctx.engine.db
    before = db.one("SELECT * FROM token_budgets WHERE workspace_id = ?", (ctx.ws_id,))
    if before is None:
        raise NotFound("This workspace has no budget.")
    db.execute("DELETE FROM token_budgets WHERE workspace_id = ?", (ctx.ws_id,))
    ctx.audit("token_budget.remove", ctx.ws_id, {k: before[k] for k in SET})
    return {"ok": True}
