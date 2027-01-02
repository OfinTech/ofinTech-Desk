"""A monthly budget for what a workspace's model calls use, with a warning on the way and a stop at the limit.

An admin sets an amount in tokens, or in money at the rates the workspace entered itself (``pricing``). Every call
written to ``usage`` counts, whoever or whatever made it: a conversation, a scheduled workflow, an agent of the
Studio. What has been used is added up from those rows each time it is asked for and never kept as a running total,
so a rate that is corrected corrects what the month has used as well.

Four rules decide what the budget does.

**A run under way finishes.** The budget is asked when a run starts and not again. The assistant's turns inside a
workflow's run, and the steps of a team's plan, are parts of a run that started already. What the runs under way
still use can therefore take the month past the limit.

**Only what calls a model is refused.** A workflow without an assistant step uses no tokens, so it goes on.

**Nothing is converted and nothing is taken for free.** A budget in money counts the cost in its own currency.
Calls that no rate covers, and cost in another currency, cannot be added to it; they are reported beside it, because
a budget that quietly left them out would look safe while the bill grew.

**The month is the workspace's.** It begins at the first midnight of the month in the workspace's own time zone, as
its timetables do.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time
from typing import TYPE_CHECKING, Any

from . import pricing
from .audit_read import workspace_zone
from .db import now
from .errors import AppError

if TYPE_CHECKING:
    from .app import Engine

TOKENS, MONEY = "tokens", "money"
OK, WARNING, REACHED = "ok", "warning", "reached"
CODE = "budget_reached"                # of a refusal, and of a time of an agent's timetable that was passed over
LINK = "/settings/usage"


class BudgetReached(AppError):
    """A run was refused because the month's budget is used up. Not a ``Conflict``: callers take one of those to mean
    that the conversation is busy."""

    status = 409
    code = CODE


def month(workspace: Mapping[str, Any], at: float) -> tuple[float, float, date]:
    """The workspace's calendar month that ``at`` falls in: its first moment, the next month's, and that day."""
    zone = workspace_zone(workspace)
    first = datetime.fromtimestamp(at, zone).date().replace(day=1)
    following = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    return (datetime.combine(first, time.min, zone).timestamp(),
            datetime.combine(following, time.min, zone).timestamp(), following)


def status(db: Any, workspace: Mapping[str, Any], at: float | None = None) -> dict[str, Any] | None:
    """The budget and what the month has used of it, or None when the workspace has set none."""
    row = db.one("SELECT * FROM token_budgets WHERE workspace_id = ?", (workspace["id"],))
    if row is None:
        return None
    at = now() if at is None else at
    since, until, following = month(workspace, at)
    out: dict[str, Any] = {"unit": row["unit"], "amount": row["amount"], "currency": row["currency"],
                           "warn_percent": row["warn_percent"], "since": since, "resets_on": following.isoformat()}
    if row["unit"] == MONEY:
        priced = pricing.priced_usage(db, workspace["id"], since, until)
        used = priced["totals"].get(row["currency"], 0.0)
        out |= {"unpriced": priced["unpriced"],
                "other_currencies": {c: v for c, v in priced["totals"].items() if c != row["currency"]}}
    else:
        used = db.scalar("SELECT COALESCE(SUM(input_tokens + output_tokens), 0) FROM usage "
                         "WHERE workspace_id = ? AND created_at >= ? AND created_at < ?", (workspace["id"], since, until))
    level = REACHED if used >= row["amount"] else WARNING if used * 100 >= row["amount"] * row["warn_percent"] else OK
    # rounded down, so that 100% is only ever said of a limit that has been reached
    return out | {"used": used, "percent": int(used * 100 / row["amount"]), "level": level}


def uses_model(definition: Any) -> bool:
    """Whether a run of these steps can call a model: one of them is the assistant's, or a team's plan."""
    return any(s.get("type") in ("agent", "team") for s in (definition or {}).get("steps") or [])


def refusal(state: Mapping[str, Any]) -> str:
    return ("This workspace has used its budget for language models this month, so nothing new is started until "
            f"{state['resets_on']}. An admin of the workspace can raise it under Settings → Usage.")


def reached(engine: Engine, workspace: Mapping[str, Any]) -> str | None:
    """Why a run may not start now, or None when it may. People are told of the warning and of the stop here, once a
    month each: this is asked at every start, also at those nobody is looking at."""
    state = status(engine.db, workspace)
    if state is None or state["level"] == OK:
        return None
    _tell(engine, workspace, state)
    return refusal(state) if state["level"] == REACHED else None


def check(engine: Engine, workspace: Mapping[str, Any]) -> None:
    """Refuses a new run when the month's budget is used up."""
    why = reached(engine, workspace)
    if why:
        raise BudgetReached(why)


def _tell(engine: Engine, workspace: Mapping[str, Any], state: Mapping[str, Any]) -> None:
    told = f"{state['resets_on']}:{state['level']}"
    # one statement, so that of two starts at the same moment only one tells people
    if not engine.db.execute("UPDATE token_budgets SET told = ? WHERE workspace_id = ? AND told IS NOT ?",
                             (told, workspace["id"], told)):
        return
    if state["level"] == REACHED:
        # everyone who can have set up something that now does not start
        engine.notify_role(workspace["id"], "editor", "budget",
                           "The budget for language models is used up. New conversations, workflows and agents do not "
                           f"start until {state['resets_on']}, or until an admin raises it.", LINK)
    else:
        engine.notify_role(workspace["id"], "admin", "budget",
                           f"{state['percent']}% of this month's budget for language models is used. At 100% nothing "
                           "new is started.", LINK)
