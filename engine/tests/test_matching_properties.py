"""What holds for every bank match, tried on generated statements and ledgers (analysis/reconcile.py, close/statement.py).

What this guards. A wrong match is a wrong reconciliation, and matching has more ways to go wrong than a sum has.
Two pieces of code match a statement to the ledger: the month-end close, and the comparison the assistant's
``bank_reconciliation`` tool gives, which also looks for one movement that is several on the other side. Both are
held here to what is true of any match: a line is matched at most once, matched and unmatched lines add up to each
side's total, a pair agrees to the cent and within the days allowed, the difference between the two balances is
explained to the cent, and the order of the lines in either file changes nothing. Through the app, a match never
takes a line of another bank account. The groups the close proposes, one line for several, are held to the same,
before a person accepts them and after; their statements and ledgers have lines cut in parts, so that there are some.

The generated amounts are small and the dates close together, so that most lines have several others they could be
matched to. Every name and amount is invented.

Time and seeds are those of ``test_ledger_properties``: about 10 seconds, a fixed seed, and the same two variables
to look further. A case that breaks a property gets a test in ``KnownCounterExamples``.
"""

from __future__ import annotations

import csv
import io
import unittest
from collections import Counter
from collections.abc import Callable
from typing import Any

from desk_engine.analysis.reconcile import WINDOW_DAYS, reconcile
from desk_engine.close.compute import Accounts
from desk_engine.close.service import Close
from desk_engine.close.statement import MATCH_DAYS, propose_groups
from desk_engine.close.statement import reconcile as close_reconcile

from .helpers import Harness
from .test_ledger_properties import EXAMPLES, Lines, every, ledger_of, st

Line = dict[str, Any]
MONTH = "2026-01"
BANK, SAVINGS = "1000|Bank current account", "1010|Petty cash"
TEXTS = ["Card payment", "Transfer · Larkspur Fittings", "Transfer · Tern Carriers"]


def line(day: int, cents: int, text: str = TEXTS[0], at: int = 0) -> Line:
    """One movement, with what both matchers read of it: money in when ``cents`` is positive."""
    amount = cents / 100
    return {"id": f"s{at}", "row": at, "entry": f"JV-{at}", "date": f"{MONTH}-{day:02d}", "text": text, "description": text,
            "amount": amount, "balance": None, "in": max(amount, 0.0), "out": max(-amount, 0.0),
            "debit": max(amount, 0.0), "credit": max(-amount, 0.0)}


@st.composite
def sides(draw: Callable[..., Any]) -> tuple[list[Line], list[Line], list[Line], list[Line]]:
    """A statement and a ledger of up to seven lines each, and the same two in another order."""
    amounts = st.sampled_from([1, 2, 3, 5]) | st.integers(1, 100_000)
    made = st.lists(st.builds(line, st.integers(1, 12), st.builds(lambda c, s: c * s, amounts, st.sampled_from([1, -1])),
                              st.sampled_from(TEXTS)), max_size=7)
    statement, book = ([x | {"id": f"s{n}", "row": n, "entry": f"JV-{n}"} for n, x in enumerate(draw(made))] for _ in range(2))
    return statement, book, draw(st.permutations(statement)), draw(st.permutations(book))


@st.composite
def cut(draw: Callable[..., Any]) -> tuple[list[Line], list[Line], list[Line], list[Line], int]:
    """Movements that one side has whole and the other in two to four parts, a few loose lines, the same in another
    order, and the days to allow."""
    sides_: tuple[list[Line], list[Line]] = ([], [])
    cents = st.sampled_from([100, 200, 300]) | st.integers(1, 100_000)
    for _ in range(draw(st.integers(1, 3))):
        whole, sign = draw(st.integers(0, 1)), draw(st.sampled_from([1, -1]))
        parts, day, text = draw(st.lists(cents, min_size=2, max_size=4)), draw(st.integers(4, 9)), draw(st.sampled_from(TEXTS))
        sides_[whole].append(line(day, sign * sum(parts), text))
        sides_[1 - whole].extend(line(day + draw(st.integers(-3, 3)), sign * c, text) for c in parts)
    for side in sides_:
        side.extend(draw(st.lists(st.builds(line, st.integers(1, 12), cents, st.sampled_from(TEXTS)), max_size=2)))
    statement, book = ([x | {"id": f"s{n}", "row": n, "entry": f"JV-{n}"} for n, x in enumerate(side)] for side in sides_)
    return statement, book, draw(st.permutations(statement)), draw(st.permutations(book)), draw(st.integers(0, 6))


def net(lines: list[Line]) -> int:
    """Money in less money out, in cents."""
    return sum(round((x["in"] - x["out"]) * 100) for x in lines)


def compared(statement: list[Line], book: list[Line]) -> dict[str, Any]:
    """What the assistant's tool works out, both accounts starting from nothing."""
    return reconcile(statement, book, statement_opening=0.0, statement_closing=net(statement) / 100, book_opening=0.0,
                     book_closing=net(book) / 100)


def closed(statement: list[Line], book: list[Line], accepted: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """What the month-end close works out. A statement has no entry numbers."""
    lines = [{k: v for k, v in x.items() if k != "entry"} for x in statement]
    return close_reconcile({"lines": lines}, book, month=MONTH, month_end=f"{MONTH}-31", account={},
                           book_balance=net(book) / 100, closing_balance=net(statement) / 100, accepted=accepted or [])


def seen(lines: list[Line], *keys: str) -> Counter[tuple[Any, ...]]:
    """What a person sees of the lines, whatever their order: not their place in the file."""
    return Counter(tuple(x[k] for k in keys) for x in lines)


class EveryMatch(unittest.TestCase):
    @every(sides())
    def test_the_comparison_uses_each_line_once_and_adds_up(self, drawn: tuple[list[Line], ...]) -> None:
        statement, book, *_ = drawn
        r = compared(statement, book)
        groups = [(g["statement"], g["book"]) if isinstance(g["statement"], list) else ([g["statement"]], g["book"])
                  for g in r["grouped_matches"]]
        groups = [(s, b if isinstance(b, list) else [b]) for s, b in groups]
        for on_statement, in_book in groups:
            self.assertEqual(net(on_statement), net(in_book))
        # what is grouped or left over is on the file, once; with the pairs it is the whole of each side
        for side, given, left in ((0, statement, r["bank_only"]), (1, book, r["book_only"])):
            used = [x["id"] for g in groups for x in g[side]] + [x["id"] for x in left]
            self.assertEqual(len(used), len(set(used)))
            self.assertEqual(len(given), len(used) + r["matched"])
        in_pairs = [net(given) - net(left) - sum(net(g[side]) for g in groups)
                    for side, given, left in ((0, statement, r["bank_only"]), (1, book, r["book_only"]))]
        self.assertEqual(in_pairs[0], in_pairs[1])
        self.assertEqual(r["unexplained"], 0.0)
        for pair in r["amount_only"]:
            self.assertEqual(net([pair["statement"]]), net([pair["book"]]))
            self.assertGreater(pair["days"], WINDOW_DAYS)

    @every(sides())
    def test_the_close_uses_each_line_once_and_adds_up(self, drawn: tuple[list[Line], ...]) -> None:
        statement, book, *_ = drawn
        r = closed(statement, book)
        pairs = [(m["statement"], m["ledger"]) for m in r["matched_pairs"]]
        for s, b in pairs:
            self.assertEqual(round(s["amount"] * 100), round(b["amount"] * 100))
            self.assertLessEqual(abs(int(s["date"][-2:]) - int(b["date"][-2:])), MATCH_DAYS)
        self.assertEqual(sorted([s["id"] for s, _ in pairs] + [x["id"] for x in r["statement_only"]]),
                         sorted(x["id"] for x in statement))
        self.assertEqual(sorted([b["id"] for _, b in pairs] + [x["id"] for x in r["ledger_only"]]),
                         sorted(f"l{x['row']}" for x in book))
        self.assertEqual(r["matched"], len(pairs))
        self.assertEqual(r["difference"], 0.0)

    @every(sides())
    def test_the_order_of_the_lines_in_either_file_changes_nothing(self, drawn: tuple[list[Line], ...]) -> None:
        statement, book, statement_again, book_again = drawn
        one, other = compared(statement, book), compared(statement_again, book_again)
        for key in ("matched", "matched_by", "explained", "grouped_search_cut_short"):
            self.assertEqual(one[key], other[key], key)
        self.assertEqual(len(one["grouped_matches"]), len(other["grouped_matches"]))
        self.assertEqual(len(one["ambiguous_groups"]), len(other["ambiguous_groups"]))
        self.assertEqual(seen(one["bank_only"], "date", "amount", "text"), seen(other["bank_only"], "date", "amount", "text"))
        self.assertEqual(seen(one["book_only"], "date", "amount", "entry"), seen(other["book_only"], "date", "amount", "entry"))
        one, other = closed(statement, book), closed(statement_again, book_again)
        self.assertEqual(one["matched"], other["matched"])
        self.assertEqual(seen(one["statement_only"], "date", "amount", "description"),
                         seen(other["statement_only"], "date", "amount", "description"))
        self.assertEqual(seen(one["ledger_only"], "date", "amount", "entry"),
                         seen(other["ledger_only"], "date", "amount", "entry"))


class EveryGroup(unittest.TestCase):
    """What the close proposes as one line for several, and what it works out once a person has accepted it."""

    def hold(self, drawn: tuple[Any, ...]) -> tuple[int, int]:
        statement, book, statement_again, book_again, days = drawn
        before = closed(statement, book)
        groups, rest = propose_groups(before, days)
        self.assertEqual(before, closed(statement, book))           # a proposal changes nothing
        left = {"statement": {x["id"] for x in before["statement_only"]}, "ledger": {x["id"] for x in before["ledger_only"]}}
        for g in groups:
            one, many = sorted((g["statement"], g["ledger"]), key=len)
            self.assertEqual(len(one), 1)
            self.assertGreater(len(many), 1)
            self.assertEqual(round(one[0]["amount"] * 100), sum(round(x["amount"] * 100) for x in many))
            for x in many:
                self.assertLessEqual(abs(int(x["date"][-2:]) - int(one[0]["date"][-2:])), days)
                self.assertGreater(x["amount"] * one[0]["amount"], 0)
        unclear = [c for u in rest["unclear"] for c in u["combinations"]]
        for side in ("statement", "ledger"):
            used = [x["id"] for g in groups for x in g[side]]
            self.assertEqual(len(used), len(set(used)))             # a line is in one proposal at most
            self.assertLessEqual(set(used), left[side])             # and nothing else matched it
            self.assertFalse(set(used) & {x["id"] for c in unclear for x in c[side]})       # nor could it be another's
        # the order of either file changes nothing
        again, rest_again = propose_groups(closed(statement_again, book_again), days)
        self.assertEqual(sorted(g["key"] for g in groups), sorted(g["key"] for g in again))
        self.assertEqual([rest[k] for k in ("unclear_count", "unfinished")], [rest_again[k] for k in ("unclear_count", "unfinished")])
        # accepted, also with the lines in another order: every line once, the pairs and the difference as before
        for stmt, bk in ((statement, book), (statement_again, book_again)):
            after = closed(stmt, bk, groups)
            self.assertEqual(sorted(g["key"] for g in after["accepted_groups"]), sorted(g["key"] for g in groups))
            for side, given, name in (("statement", stmt, "statement_only"), ("ledger", bk, "ledger_only")):
                ids = [x["id"] for g in after["accepted_groups"] for x in g[side]] + [x["id"] for x in after[name]] + [
                    m[side]["id"] for m in after["matched_pairs"]]
                self.assertEqual((len(ids), len(set(ids))), (len(given), len(given)))
            self.assertEqual(len(after["matched_pairs"]), len(before["matched_pairs"]))
            self.assertEqual(after["matched"] + len(after["statement_only"]), len(statement))
            self.assertEqual(after["difference"], 0.0)
        return len(groups), len(unclear)

    def test_every_group(self) -> None:
        seen_: list[tuple[int, int]] = []

        @every(cut())
        def each(case: Any, drawn: tuple[Any, ...]) -> None:
            seen_.append(case.hold(drawn))

        each(self)
        # the cases have what they are for: some with a proposal, some with two combinations for a line
        self.assertGreater(sum(p > 0 for p, _ in seen_), len(seen_) // 10)
        self.assertGreater(sum(u > 0 for _, u in seen_), len(seen_) // 50)


class ThroughTheApp(unittest.TestCase):
    """A ledger with two bank accounts and a statement, imported as files."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.h = Harness()
        cls.addClassCleanup(cls.h.close)
        cls.ws = cls.h.setup_workspace(with_model=False)

    def close_on(self, book: Lines, statement: list[Line], account: str) -> dict[str, Any]:
        h, ws = self.h, self.ws
        up = h.api("POST", f"/api/w/{ws}/imports", files={"file": ("gl.csv", book.csv().encode())})
        ds = h.api("POST", f"/api/w/{ws}/imports/{up['upload_id']}/commit",
                   json={"name": "General ledger", "sheet": None, "header_row": 0})
        run = h.api("POST", f"/api/w/{ws}/close", json={"month": MONTH, "dataset_id": ds["id"]})
        buf = io.StringIO()
        csv.writer(buf).writerows([["Date", "Description", "Amount"], *([x["date"], x["text"], x["amount"]] for x in statement)])
        url = f"/api/w/{ws}/close/{run['id']}/statement"
        h.api("POST", url, files={"file": ("jan.csv", buf.getvalue().encode())})
        return h.api("PUT", url, json={"account_key": account, "closing_balance": net(statement) / 100})["bank"]

    @every(st.tuples(st.lists(st.tuples(st.integers(1, 12), st.sampled_from([100, 200, -100]), st.sampled_from(["1000", "1010"])),
                              min_size=1, max_size=6),
                     st.lists(st.tuples(st.integers(1, 12), st.sampled_from([100, 200, -100])), min_size=1, max_size=4),
                     st.sampled_from([BANK, SAVINGS])), examples=max(1, EXAMPLES // 15))
    def test_a_match_stays_on_its_own_bank_account(self, drawn: tuple[list[Any], list[Any], str]) -> None:
        entries, movements, account = drawn
        # both accounts are in the ledger, whatever is drawn
        entries = [*entries, (28, 777_00, "1000"), (28, 777_00, "1010")]
        book = ledger_of(*((f"{MONTH}-{d:02d}", [(code, cents, None), ("4000", -cents, None)]) for d, cents, code in entries))
        bank = self.close_on(book, [line(d, cents, at=n) for n, (d, cents) in enumerate(movements)], account)
        self.assertEqual(bank["account"]["key"], account)
        own = {x["entry"] for x in book if f"{x['account_code']}|{x['account']}" == account}
        used = [m["ledger"]["entry"] for m in bank["matched_pairs"]] + [x["entry"] for x in bank["ledger_only"]]
        self.assertEqual(sorted(used), sorted(own))
        self.assertEqual(bank["difference"], 0.0)


class KnownCounterExamples(unittest.TestCase):
    """The smallest case for each property found not to hold."""

    def test_a_statement_printed_newest_first_leaves_the_same_line(self) -> None:         # found by #218, fixed
        statement, book = [line(8, 300, at=0), line(11, 300, at=1)], [line(1, 300)]
        for lines in (statement, statement[::-1]):
            self.assertEqual([x["date"] for x in compared(lines, book)["bank_only"]], ["2026-01-11"])

    def test_two_lines_of_one_day_and_amount_leave_the_same_one(self) -> None:            # found by #218, fixed
        statement, book = [line(9, -100, "Monthly fee", 0), line(9, -100, "Card payment", 1)], [line(9, -100)]
        for lines in (statement, statement[::-1]):
            self.assertEqual([x["description"] for x in closed(lines, book)["statement_only"]], ["Monthly fee"])

    def test_two_accounts_with_as_many_lines_give_the_same_one(self) -> None:             # found by #218, fixed
        book = ledger_of((f"{MONTH}-05", [("1000", 100, None), ("1010", -100, None)]))
        for lines in (book, book.reordered([1, 0])):
            self.assertEqual(Close._default_cash(lines, Accounts(lines, {}), MONTH)["key"], BANK)


if __name__ == "__main__":
    unittest.main()
