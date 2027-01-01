"""What the readers of ISO 20022 and SWIFT statements share: a statement as the bank sent it, with the balance it
starts from and the balance it ends on, and the rules that turn one or several of them into what ``read_statement``
returns.

A file may hold a month as one statement, as one a day, or as the pages of one that was too long for a message. They
are joined only when it can be shown that nothing is missing between them: the same account, the same currency, and
each starting from the balance the one before it ended on. Money is kept in decimal, exactly as written, until every
sum has been checked.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from ..errors import Invalid


@dataclass
class Line:
    row: int = field(compare=False)       # its place in the file, counting every entry
    day: date
    amount: Decimal                       # money in positive
    description: str


@dataclass
class Part:
    """One statement, or one page of a statement."""
    account: str
    currency: str
    opening: Decimal | None
    closing: Decimal | None
    closing_day: date | None
    lines: list[Line] = field(default_factory=list)
    starts: bool = True          # False: a page before this one belongs to the same statement
    ends: bool = True            # False: the statement goes on after this one


def money(value: Decimal) -> str:
    """The figure with every decimal the bank wrote, and never fewer than two."""
    exact = f"{value:,f}"
    return exact if len(exact.partition(".")[2]) >= 2 else f"{value:,.2f}"


def describe(name: str, text: str) -> str:
    """The other party and what the payment was for, without saying the same thing twice."""
    name, text = " ".join(name.split()), " ".join(text.split())
    if text.casefold().startswith(name.casefold()):
        return text[:200]
    return (f"{name} - {text}" if text and text.casefold() not in name.casefold() else name)[:200]


def _one_account(parts: list[Part]) -> None:
    accounts = list(dict.fromkeys((p.account, p.currency) for p in parts))
    if len(accounts) > 1:
        named = ", ".join(f"…{a[-4:]} {c}".strip() for a, c in accounts[:10])
        raise Invalid(f"This file holds statements of {len(accounts)} accounts ({named}). The close reads one account "
                      "at a time: download the statement of one account and add that file.", code="several_accounts")


def _whole(parts: list[Part]) -> None:
    """Refuses a file in which a page or a statement is missing: before the first, after the last or between two."""
    if not parts[0].starts:
        raise Invalid("The first page of this statement is not in the file: it starts from an intermediate balance. "
                      "Download the whole statement as one file.", code="incomplete_statement")
    if not parts[-1].ends:
        raise Invalid("The last page of this statement is not in the file: it ends on an intermediate balance. "
                      "Download the whole statement as one file.", code="incomplete_statement")
    for before, after in zip(parts, parts[1:]):
        if before == after and before.lines:
            raise Invalid("The same statement is in this file twice.", code="incomplete_statement")
        if before.closing is None or after.opening is None:
            raise Invalid("This file holds several statements and one of them has no opening or closing balance, so "
                          "it cannot be shown that they follow each other. Add them one at a time.",
                          code="incomplete_statement")
        if before.closing != after.opening:
            raise Invalid(f"The statements in this file do not follow each other: one ends on {money(before.closing)} "
                          f"and the next starts from {money(after.opening)}. A statement or a page between them is "
                          "missing.", code="incomplete_statement")


def _adds_up(part: Part) -> None:
    if part.opening is None or part.closing is None:
        return
    reached = part.opening + sum((x.amount for x in part.lines), Decimal(0))
    if reached != part.closing:
        raise Invalid(f"This statement does not add up: the opening balance {money(part.opening)} and its lines come "
                      f"to {money(reached)}, but the closing balance in the file is {money(part.closing)}.",
                      code="does_not_add_up")


def to_places(value: Decimal, places: int) -> float:
    """A figure of the file with the decimals the close keeps, half a unit going away from zero."""
    return float(value.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)) + 0.0


def statement(parts: list[Part], sheet: str, places: int) -> dict[str, Any]:
    """What ``read_statement`` returns for a table, from the statements of one file in the order they were found."""
    _one_account(parts)
    days = [p.closing_day for p in parts if p.closing_day]
    if days and days[0] > days[-1]:
        parts = parts[::-1]                        # some banks put the newest day first
    for part in parts:
        _adds_up(part)
    _whole(parts)
    lines = []
    for line in (x for p in parts for x in p.lines):
        amount = to_places(line.amount, places)
        if amount:
            lines.append({"id": f"s{line.row}", "row": line.row, "date": line.day.isoformat(), "amount": amount,
                          "description": line.description, "balance": None})
    if not lines:
        raise Invalid("This statement has no transactions: the bank sent it with nothing on it.",
                      code="no_transactions")
    last = parts[-1]
    closing = ({"date": last.closing_day.isoformat(), "amount": to_places(last.closing, places)}
               if last.closing is not None and last.closing_day else None)
    return {"sheet": sheet, "header_row": None, "lines": lines, "closing": closing,
            "first_date": min(x["date"] for x in lines), "last_date": max(x["date"] for x in lines),
            "date_order": None}
