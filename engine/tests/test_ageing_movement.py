"""What changed in receivables and payables since the month end before (Statements.parties, ``ageing_report``).

What this guards. The ageing gives a balance at one date; a collections meeting asks what happened since the last
one. The answer is only of use if it ties: opening plus invoiced less settled is closing for every party, to the
cent; the change in the age groups is the difference between what the page shows at the two dates; and a document
is said to have moved only when its group at the one date is not its group at the other.

The figures of the named cases are worked out by hand in the comments. The generated ledgers are held against a
second working of the open items below, made from the lines alone and once for each date. Every name and amount is
invented.
"""

from __future__ import annotations

import asyncio
import random
import unittest
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest import mock

from desk_engine.agent.tools import ToolContext, registry
from desk_engine.analysis import statements
from desk_engine.analysis.ledger import Ledger
from desk_engine.analysis.review import review
from desk_engine.analysis.weekly_cash import open_items
from desk_engine.connectors.accounting import GL_COLUMNS
from desk_engine.data import store

from .helpers import Harness

KINDS = ("receivables", "payables")
Item = tuple[str, str, "str | None", float]       # date, entry, party, amount: what raises the balance is positive


def lines(kind: str, items: list[Item], same_side: bool = False) -> list[dict[str, Any]]:
    """The lines on the receivables or payables account. ``same_side``: what lowers the balance is posted as a minus
    on the side that raises it, as some systems post a reversal."""
    up, down = ("debit", "credit") if kind == "receivables" else ("credit", "debit")
    code, name, cls = ("1100", "Trade debtors", "Receivable") if kind == "receivables" else ("2000", "Trade creditors", "Payable")
    return [{"date": day, "entry": entry, "party": party, "account_code": code, "account": name, "account_class": cls,
             "row": n, up: amount if amount > 0 or same_side else 0.0, down: -amount if amount < 0 and not same_side else 0.0}
            for n, (day, entry, party, amount) in enumerate(items)]


def report(kind: str, ledger: list[dict[str, Any]], month: str, limit: int = 60) -> dict[str, Any]:
    engine: Any = SimpleNamespace(
        analysis=SimpleNamespace(evaluator=lambda ws: (SimpleNamespace(ledger=Ledger(ledger, {})), {})),
        overview=SimpleNamespace(_provenance=lambda meta: {"kind": "actual"}))
    return statements.Statements(engine).parties("w", {"base_currency": "GBP"}, kind, month, limit)


def cents(v: float) -> int:
    whole = round(v * 100)
    assert abs(v * 100 - whole) < 1e-6, f"{v} is not a figure in cents"
    return whole


def ties(case: unittest.TestCase, r: dict[str, Any]) -> None:
    """What must hold for every party and in total, on the figures as they are shown."""
    c = r["changes"]
    for x in [*r["rows"], *c["rows"], *([c["totals"]] if c["totals"] else [])]:
        case.assertEqual(cents(x["opening"]) + cents(x["raised"]) - cents(x["settled"]), cents(x["closing"]), x)
    for x in [*r["rows"], r["totals"]]:
        case.assertEqual(sum(map(cents, x["buckets"])) - cents(x["unapplied"]), cents(x["closing"]), x)
    for x in [*c["rows"], *([c["totals"]] if c["totals"] else [])]:
        case.assertEqual(sum(map(cents, x["buckets"])) - cents(x["unapplied"]), cents(x["closing"]) - cents(x["opening"]), x)


def changed(r: dict[str, Any]) -> dict[str, tuple[Any, ...]]:
    return {x["party"]: (x["opening"], x["raised"], x["settled"], x["closing"], x["buckets"], x["unapplied"])
            for x in r["changes"]["rows"]}


def moved(r: dict[str, Any]) -> list[tuple[Any, ...]]:
    return [(d["party"], d["entry"], d["date"], d["amount"], d["from"], d["to"]) for d in r["changes"]["moved"]]


# At 28 February: INV-1 has 700 left and is 49 days old, INV-2 13 days, INV-4 25 days.
# At 31 March: INV-1 has 300 left and is 80 days old, INV-2 44 days, INV-3 19 days, INV-5 23 days.
MARCH: list[Item] = [
    ("2026-01-10", "INV-1", "Alder Joinery", 1000.0), ("2026-02-03", "INV-4", "Birch Cafe", 800.0),
    ("2026-02-15", "INV-2", "Alder Joinery", 500.0), ("2026-02-20", "PAY-1", "Alder Joinery", -300.0),
    ("2026-03-05", "PAY-2", "Alder Joinery", -400.0), ("2026-03-08", "INV-5", "Cedar Press", 90.0),
    ("2026-03-12", "INV-3", "Alder Joinery", 250.0), ("2026-03-20", "PAY-3", "Birch Cafe", -800.0)]


class ByHand(unittest.TestCase):
    maxDiff = None

    def test_new_part_paid_paid_and_moved(self) -> None:
        for kind in KINDS:
            with self.subTest(kind):
                r = report(kind, lines(kind, MARCH), "2026-03")
                self.assertEqual((r["changes"]["since"], r["as_of"]), ("2026-02-28", "2026-03-31"))
                self.assertEqual(changed(r), {
                    "Birch Cafe": (800.0, 0.0, 800.0, 0.0, [-800.0, 0.0, 0.0, 0.0], 0.0),            # paid in full, and listed
                    "Alder Joinery": (1200.0, 250.0, 400.0, 1050.0, [-250.0, -200.0, 300.0, 0.0], 0.0),
                    "Cedar Press": (0.0, 90.0, 0.0, 90.0, [90.0, 0.0, 0.0, 0.0], 0.0)})
                self.assertEqual(r["changes"]["totals"], {"opening": 2000.0, "raised": 340.0, "settled": 1200.0,
                                 "closing": 1140.0, "buckets": [-960.0, -200.0, 300.0, 0.0], "unapplied": 0.0})
                self.assertEqual(moved(r), [("Alder Joinery", "INV-2", "2026-02-15", 500.0, 0, 1),
                                            ("Alder Joinery", "INV-1", "2026-01-10", 300.0, 1, 2)])   # what is still open
                self.assertEqual((r["changes"]["moved_count"], r["changes"]["moved_total"]), (2, 800.0))
                ties(self, r)

    def edge(self, month: str, documents: dict[str, tuple[int, int] | None]) -> None:
        items: list[Item] = [(day, f"D {day}", "Alder Joinery", 10.0) for day in sorted(documents)]
        items.append(("2026-04-01", "LATER", "Birch Cafe", 1.0))            # so that the month asked for is in the ledger
        got = {day: (was, now) for _, _, day, _, was, now in moved(report("receivables", lines("receivables", items), month))}
        self.assertEqual(got, {day: step for day, step in documents.items() if step})

    def test_the_edges_over_a_month_of_28_days(self) -> None:
        self.edge("2026-02", {                    # age at 31 January -> age at 28 February
            "2026-01-29": None, "2026-01-28": (0, 1),          # 2 -> 30, 3 -> 31
            "2025-12-31": None,                                # 31 -> 59: a month older, and in the same group
            "2025-12-30": None, "2025-12-29": (1, 2),          # 32 -> 60, 33 -> 61
            "2025-11-30": None, "2025-11-29": (2, 3),          # 62 -> 90, 63 -> 91
            "2025-11-01": None})                               # 91 -> 119

    def test_the_edges_over_a_month_of_31_days(self) -> None:
        self.edge("2026-03", {                    # age at 28 February -> age at 31 March
            "2026-03-01": None, "2026-02-28": (0, 1),          # new -> 30, 0 -> 31
            "2026-01-30": (0, 1), "2026-01-29": (0, 2),        # 29 -> 60, 30 -> 61: past a whole group
            "2025-12-31": (1, 2), "2025-12-30": (1, 3),        # 59 -> 90, 60 -> 91
            "2025-11-30": (2, 3), "2025-11-29": None})         # 90 -> 121, 91 -> 122

    def test_a_payment_in_advance_stays_unapplied_and_the_later_invoice_ages(self) -> None:
        items: list[Item] = [("2026-01-20", "PAY-1", "Alder Joinery", -500.0), ("2026-02-10", "INV-1", "Alder Joinery", 300.0),
                             ("2026-03-02", "PAY-2", "Birch Cafe", -100.0)]
        for kind in KINDS:
            with self.subTest(kind):
                feb = report(kind, lines(kind, items), "2026-02")
                self.assertEqual(changed(feb), {"Alder Joinery": (-500.0, 300.0, 0.0, -200.0, [300.0, 0.0, 0.0, 0.0], 0.0)})
                self.assertEqual(moved(feb), [])
                mar = report(kind, lines(kind, items), "2026-03")
                self.assertEqual(changed(mar), {"Alder Joinery": (-200.0, 0.0, 0.0, -200.0, [-300.0, 300.0, 0.0, 0.0], 0.0),
                                                "Birch Cafe": (0.0, 0.0, 100.0, -100.0, [0.0, 0.0, 0.0, 0.0], 100.0)})
                self.assertEqual(moved(mar), [("Alder Joinery", "INV-1", "2026-02-10", 300.0, 0, 1)])
                ties(self, feb)
                ties(self, mar)

    def test_a_party_whose_advance_equals_its_invoice_does_not_disappear(self) -> None:
        items: list[Item] = [("2026-01-20", "PAY-1", "Alder Joinery", -300.0), ("2026-02-10", "INV-1", "Alder Joinery", 300.0),
                             ("2026-03-02", "INV-2", "Birch Cafe", 50.0)]
        r = report("receivables", lines("receivables", items), "2026-03")
        self.assertEqual((r["totals"]["unapplied"], r["totals"]["buckets"]), (300.0, [50.0, 300.0, 0.0, 0.0]))
        self.assertEqual(changed(r)["Alder Joinery"], (0.0, 0.0, 0.0, 0.0, [-300.0, 300.0, 0.0, 0.0], 0.0))

    # INV-8 400, less a credit note of 150. INV-9 200 is raised and reversed: the reversal goes to the oldest document
    # too, so INV-8 has 50 left (49 days old at 31 March) and INV-9 its 200 (26 days).
    CREDITED: list[Item] = [("2026-02-10", "INV-8", "Alder Joinery", 400.0), ("2026-03-04", "CN-1", "Alder Joinery", -150.0),
                            ("2026-03-05", "INV-9", "Alder Joinery", 200.0), ("2026-03-06", "REV-9", "Alder Joinery", -200.0)]

    def test_a_credit_note_and_a_reversal(self) -> None:
        for kind in KINDS:
            with self.subTest(kind):
                r = report(kind, lines(kind, self.CREDITED), "2026-03")
                self.assertEqual(changed(r), {"Alder Joinery": (400.0, 200.0, 350.0, 250.0, [-200.0, 50.0, 0.0, 0.0], 0.0)})
                self.assertEqual(moved(r), [("Alder Joinery", "INV-8", "2026-02-10", 50.0, 0, 1)])
                ties(self, r)

    def test_a_reversal_posted_as_a_minus_on_the_same_side(self) -> None:
        for kind in KINDS:
            with self.subTest(kind):
                r = report(kind, lines(kind, self.CREDITED, same_side=True), "2026-03")
                row = r["rows"][0]
                self.assertEqual((row["opening"], row["raised"], row["settled"], row["closing"]), (400.0, -150.0, 0.0, 250.0))
                self.assertEqual((row["buckets"], r["difference"]), ([200.0, 50.0, 0.0, 0.0], 0.0))
                ties(self, r)

    def test_a_payment_taken_back_as_a_minus_is_owed_again(self) -> None:
        ledger = lines("receivables", [("2026-02-10", "INV-1", "Alder Joinery", 400.0), ("2026-02-12", "PAY-1", "Alder Joinery", -400.0)])
        ledger.append({**ledger[1], "date": "2026-03-10", "entry": "PAY-1 returned", "credit": -400.0, "row": 2})
        r = report("receivables", ledger, "2026-03")
        self.assertEqual(changed(r), {"Alder Joinery": (0.0, 0.0, -400.0, 400.0, [400.0, 0.0, 0.0, 0.0], 0.0)})
        self.assertEqual(r["rows"][0]["oldest"], "2026-03-10")
        ties(self, r)

    def test_lines_without_a_party_are_one_group_and_one_entry_is_one_document(self) -> None:
        r = report("receivables", lines("receivables", [
            ("2026-02-10", "INV-1", None, 40.0), ("2026-02-10", "INV-1", "  ", 2.0), ("2026-03-02", "PAY-1", "", -10.0)]), "2026-03")
        self.assertEqual(changed(r), {"—": (42.0, 0.0, 10.0, 32.0, [-42.0, 32.0, 0.0, 0.0], 0.0)})
        self.assertEqual(moved(r), [("—", "INV-1", "2026-02-10", 32.0, 0, 1)])

    def test_the_first_month_has_nothing_before_it(self) -> None:
        r = report("receivables", lines("receivables", MARCH), "2026-01")
        self.assertEqual(r["changes"], {"since": None, "rows": [], "count": 0, "totals": None, "moved": [], "moved_count": 0,
                                        "moved_total": 0})
        self.assertEqual([(x["party"], x["opening"], x["raised"], x["closing"]) for x in r["rows"]], [("Alder Joinery", 0.0, 1000.0, 1000.0)])
        ties(self, r)

    def test_a_month_without_a_line_still_moves_documents(self) -> None:
        items: list[Item] = [("2026-01-20", "INV-1", "Alder Joinery", 70.0), ("2026-03-02", "INV-2", "Birch Cafe", 5.0)]
        r = report("receivables", lines("receivables", items), "2026-02")
        self.assertEqual(changed(r), {"Alder Joinery": (70.0, 0.0, 0.0, 70.0, [-70.0, 70.0, 0.0, 0.0], 0.0)})
        self.assertEqual(moved(r), [("Alder Joinery", "INV-1", "2026-01-20", 70.0, 0, 1)])

    def test_more_parties_than_are_listed(self) -> None:
        # 70 customers with one invoice of 100 to 169, 9,415.00 together, all 49 days old at 31 March, and one that
        # paid its 5,000.00: nothing left to be sorted by, and the largest movement of the month
        items: list[Item] = [("2026-02-10", f"INV-{n}", f"Customer {n:02}", 100.0 + n) for n in range(70)]
        items += [("2026-02-11", "INV-Z", "Zelkova Tools", 5000.0), ("2026-03-11", "PAY-Z", "Zelkova Tools", -5000.0)]
        r = report("receivables", lines("receivables", items), "2026-03")
        c = r["changes"]
        self.assertEqual((len(r["rows"]), r["count"], len(c["rows"]), c["count"]), (60, 71, 60, 71))
        self.assertNotIn("Zelkova Tools", {x["party"] for x in r["rows"]})
        self.assertEqual(c["rows"][0]["party"], "Zelkova Tools")
        self.assertEqual(c["totals"], {"opening": 14415.0, "raised": 0.0, "settled": 5000.0, "closing": 9415.0,
                                       "buckets": [-14415.0, 9415.0, 0.0, 0.0], "unapplied": 0.0})
        self.assertEqual((len(c["moved"]), c["moved_count"], c["moved_total"]), (60, 70, 9415.0))
        self.assertEqual((c["moved"][0]["entry"], c["moved"][-1]["entry"]), ("INV-69", "INV-10"))


class ThirdDecimal(unittest.TestCase):
    """Dinars have three decimals and the page shows two. Rounded one by one, the figures of a row need not add up."""

    def test_opening_and_invoiced_both_round_down_and_closing_rounds_up(self) -> None:
        # 100.004 + 100.004 = 200.008: 100.00 and 100.00 would stand beside 200.01
        r = report("receivables", lines("receivables", [("2026-02-10", "INV-1", "Alder Joinery", 100.004),
                                                        ("2026-03-10", "INV-2", "Alder Joinery", 100.004)]), "2026-03")
        row = r["rows"][0]
        self.assertEqual((row["opening"], row["raised"], row["settled"], row["closing"]), (100.0, 100.01, 0.0, 200.01))
        ties(self, r)

    def test_the_age_groups_add_up_to_the_balance(self) -> None:
        # three invoices of 10.004 in three groups are 30.012: 10.00 three times would stand beside 30.01
        r = report("receivables", lines("receivables", [(day, f"INV {day}", "Alder Joinery", 10.004) for day in (
            "2026-01-10", "2026-02-10", "2026-03-10")]), "2026-03")
        self.assertEqual((sorted(r["rows"][0]["buckets"]), r["rows"][0]["closing"]), ([0.0, 10.0, 10.0, 10.01], 30.01))
        ties(self, r)

    def test_what_is_left_of_many_payments_is_not_lost(self) -> None:
        # twenty invoices of 10.000, each paid with 10.004: 0.080 paid too much, never more than 0.004 at a time
        items: list[Item] = [("2026-02-01", "INV-0", "Birch Cafe", 1.0)]
        for n in range(1, 21):
            items += [(f"2026-03-{n:02}", f"INV-{n}", "Alder Joinery", 10.0), (f"2026-03-{n:02}", f"PAY-{n}", "Alder Joinery", -10.004)]
        r = report("receivables", lines("receivables", items), "2026-03")
        row = next(x for x in r["rows"] if x["party"] == "Alder Joinery")
        self.assertEqual((row["raised"], row["settled"], row["closing"], row["unapplied"]), (200.0, 200.08, -0.08, 0.08))
        self.assertEqual(r["difference"], 0.0)
        ties(self, r)


class PaidOnItsDay(unittest.TestCase):
    """An invoice of 100 raised and paid on 15 January, and one of 50 raised on 20 June and paid 10 days later. In a
    ledger exported newest first the payment of 15 January stands above its invoice, and nothing else is different."""

    ITEMS: list[Item] = [("2026-01-15", "INV-1", "Alder Joinery", 100.0), ("2026-01-15", "PAY-1", "Alder Joinery", -100.0),
                         ("2026-06-20", "INV-2", "Alder Joinery", 50.0), ("2026-06-30", "PAY-2", "Alder Joinery", -50.0)]

    def orders(self) -> list[list[Item]]:
        return [self.ITEMS, self.ITEMS[::-1]]

    def test_nothing_is_left_open_or_unapplied(self) -> None:
        for items in self.orders():
            for kind in KINDS:
                r = report(kind, lines(kind, items), "2026-06")
                row = r["rows"][0] if r["rows"] else {"buckets": [0.0] * 4, "unapplied": 0.0}
                self.assertEqual((row["buckets"], row["unapplied"], moved(r)), ([0.0] * 4, 0.0, []), (kind, items[0]))

    def test_the_days_customers_took_to_pay(self) -> None:
        for items in self.orders():
            card = next(c for c in review(Ledger(lines("receivables", items), {}), 2026)["cards"] if c["id"] == "collection")
            self.assertEqual((card["days"], card["settled"], card["receipts"]), (3, 150.0, 2))      # 50 × 10 / 150

    def test_the_payment_history_behind_the_thirteen_weeks(self) -> None:
        for items in self.orders():
            led = Ledger(lines("receivables", items), {})
            party = open_items(led, "receivables", date(2026, 6, 30), {("PAY-1", ""): 100.0, ("PAY-2", ""): 50.0})["Alder Joinery"]
            self.assertEqual([(x["raised"], x["paid"]) for x in party["paid"]],
                             [("2026-01-15", "2026-01-15"), ("2026-06-20", "2026-06-30")])


def open_at(items: list[Item], end: str) -> tuple[dict[tuple[str, str], Decimal], dict[str, Decimal]]:
    """A second working of what is open at a date: (party, entry) -> what is left, and party -> paid in advance."""
    left: dict[tuple[str, str], Decimal] = {}
    ahead: dict[str, Decimal] = {}
    # of one day, the documents before the payments, and by entry
    for day, entry, party, amount in sorted(items, key=lambda x: (x[0], x[3] < 0, x[1])):
        if day > end:
            continue
        rest = Decimal(str(amount))
        if rest > 0:
            left[str(party), entry] = rest
            continue
        for key in [k for k in left if k[0] == party]:
            part = min(left[key], -rest)
            left[key] -= part
            rest += part
        ahead[str(party)] = ahead.get(str(party), Decimal(0)) - rest
    return {k: v for k, v in left.items() if v}, ahead


class Generated(unittest.TestCase):
    MONTHS = ["2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04"]

    def ledgers(self, decimals: int) -> Any:
        rnd = random.Random(258 + decimals)
        for _ in range(60):
            days = sorted(f"{rnd.choice(self.MONTHS)}-{rnd.choice((1, 2, 15, 28, 29, 30)):02}" for _ in range(rnd.randint(2, 40)))
            days = [d if d[5:7] != "02" or d[8:] <= "28" else d[:8] + "28" for d in days]
            yield [(d, f"E{n}", f"Party {rnd.randint(1, 4)}", rnd.choice((1, 1, -1)) * rnd.randint(1, 10 ** rnd.randint(1, 6)) / 10 ** decimals)
                   for n, d in enumerate(sorted(days))]

    def test_the_month_before_is_what_the_report_of_that_month_says(self) -> None:
        for decimals in (2, 3):
            for items in self.ledgers(decimals):
                for kind in KINDS:
                    ledger = lines(kind, items, same_side=len(items) % 3 == 0)
                    reports = [report(kind, ledger, m, 10 ** 6) for m in Ledger(ledger, {}).months]
                    for before, r in zip(reports, reports[1:]):
                        ties(self, r)
                        self.assertEqual(r["changes"]["since"], before["as_of"])
                        then, now = ({x["party"]: x for x in y["rows"]} for y in (before, r))
                        nothing = {"closing": 0.0, "buckets": [0.0] * 4, "unapplied": 0.0}
                        for x in r["changes"]["rows"]:
                            was, is_now = then.get(x["party"], nothing), now[x["party"]]
                            self.assertEqual(cents(x["opening"]), cents(was["closing"]))
                            self.assertEqual([cents(b) for b in x["buckets"]],
                                             [cents(b) - cents(a) for a, b in zip(was["buckets"], is_now["buckets"])])
                            self.assertEqual(cents(x["unapplied"]), cents(is_now["unapplied"]) - cents(was["unapplied"]))
                        if decimals == 2:
                            for key in ("closing", "unapplied"):
                                step = r["changes"]["totals"][key] if key == "unapplied" else r["totals"][key] - r["changes"]["totals"]["opening"]
                                self.assertAlmostEqual(before["totals"][key] + step, r["totals"][key], places=6)
                            self.assertEqual([cents(b) for b in r["changes"]["totals"]["buckets"]],
                                             [cents(b) - cents(a) for a, b in zip(before["totals"]["buckets"], r["totals"]["buckets"])])

    def test_the_documents_that_moved_are_those_of_a_second_working(self) -> None:
        found = 0
        for items in self.ledgers(2):
            dates = {entry: day for day, entry, _, _ in items}
            ledger = lines("receivables", items)
            for m in Ledger(ledger, {}).months[1:]:
                r = report("receivables", ledger, m, 10 ** 6)
                left, ahead = open_at(items, r["as_of"])
                before, _ = open_at(items, r["changes"]["since"])

                def group(entry: str, at: str) -> int:
                    age = (date.fromisoformat(at) - date.fromisoformat(dates[entry])).days
                    return 0 if age < 31 else 1 if age < 61 else 2 if age < 91 else 3
                want = {(p, e, dates[e], float(v), group(e, r["changes"]["since"]), group(e, r["as_of"]))
                        for (p, e), v in left.items() if (p, e) in before and group(e, r["changes"]["since"]) != group(e, r["as_of"])}
                self.assertEqual(set(moved(r)), want)
                self.assertEqual(len(moved(r)), len(want))
                self.assertEqual(cents(r["totals"]["unapplied"]), int(sum(ahead.values()) * 100))
                found += len(want)
        self.assertGreater(found, 200, "the ledgers should move documents, or this proves nothing")

    def test_both_dates_come_from_one_replay(self) -> None:
        with mock.patch.object(statements, "_open_items", wraps=statements._open_items) as replay:
            report("receivables", lines("receivables", MARCH), "2026-03")
        self.assertEqual(replay.call_count, 1)


class ToolAndPage(unittest.TestCase):
    """The assistant's tool says the figures the page's own route returns."""

    def books(self, items: list[Item]) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)
        self.ws = self.h.setup_workspace(with_model=False)
        user = self.h.engine.db.one("SELECT user_id FROM members WHERE workspace_id = ?", (self.ws,))["user_id"]
        rows = [[ln["date"], ln["entry"], None, ln["account_code"], ln["account"], ln["account_class"], ln["debit"], ln["credit"],
                 None, ln["party"], None] for kind in KINDS for ln in lines(kind, items)]
        store.create_dataset(self.h.engine, self.ws, name="General ledger", source="excel", columns=GL_COLUMNS, rows=rows,
                             source_ref={"kind": "general_ledger"}, created_by=user)
        self.ctx = ToolContext(self.h.engine, dict(self.h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))), user)

    def ask(self, **args: Any) -> Any:
        async def go() -> Any:
            return await (await registry.for_context(self.ctx))["ageing_report"].handler(self.ctx, args)
        return asyncio.run(go())

    def page(self, kind: str, month: str) -> dict[str, Any]:
        return self.h.api("GET", f"/api/w/{self.ws}/overview/parties/{kind}?month={month}")

    @staticmethod
    def row(*cells: Any) -> str:
        return " | ".join(c if isinstance(c, str) else "0" if c == 0 else f"{c:,.2f}" for c in cells)

    def test_the_tool_gives_the_figures_of_the_page(self) -> None:
        self.books(MARCH)
        ages = ["0-30 days", "31-60 days", "61-90 days", "Over 90 days"]
        for kind, who in (("receivables", "Customer"), ("payables", "Supplier")):
            with self.subTest(kind):
                page = self.page(kind, "2026-03")["changes"]
                text = self.ask(kind=kind, month="2026-03", changes=True).for_model().splitlines()
                self.assertEqual(len(page["rows"]), 3)
                for x in page["rows"]:
                    self.assertIn(self.row(x["party"], x["opening"], x["raised"], x["settled"], x["closing"], *x["buckets"], x["unapplied"]), text)
                t = page["totals"]
                self.assertIn(self.row("Total", t["opening"], t["raised"], t["settled"], t["closing"], *t["buckets"], t["unapplied"]), text)
                self.assertEqual(len(page["moved"]), 2)
                for d in page["moved"]:
                    self.assertIn(self.row(d["party"], d["entry"], d["date"], d["amount"], ages[d["from"]], ages[d["to"]]), text)
                self.assertIn(f"{who} | Entry | Document date | Still open | Age at 2026-02-28 | Age at 2026-03-31", text)
                note = text[1]
                self.assertIn(f"opening {t['opening']:,.2f} + {'invoiced' if kind == 'receivables' else 'billed'} {t['raised']:,.2f} "
                              f"- settled {t['settled']:,.2f} = closing {t['closing']:,.2f}.", note)
                self.assertIn("0-30 days -960.00; 31-60 days -200.00; 61-90 days +300.00; over 90 days +0.00", note)
                self.assertIn(f"2 open {'invoices' if kind == 'receivables' else 'bills'}, 800.00 still open, moved", note)
                self.assertNotIn("Not listed below", note)

    def test_without_the_option_the_answer_is_the_ageing_alone(self) -> None:
        self.books(MARCH)
        plain, asked = self.ask(kind="receivables", month="2026-03"), self.ask(kind="receivables", month="2026-03", changes=True)
        self.assertEqual(plain.text.splitlines()[:2], [
            "Owed by customers at 2026-03-31: 1,140.00 GBP across 3 parties; over 30 days 800.00; over 90 days 0.00. Agrees with "
            "the ledger balance of 1,140.00. Aged from the document date, not from a due date. No unapplied payments. The account "
            "roles are not confirmed by finance yet, so the figures are unverified.",
            "Customer | Opening | Invoiced in month | Settled in month | Closing balance | 0-30 days | 31-60 days | 61-90 days | "
            "Over 90 days | Over 30 days | Unapplied payments | Oldest open"])
        self.assertEqual(len(plain.text.splitlines()), 7)                  # the two above, a rule, three parties and the total
        self.assertEqual(asked.text.splitlines()[0], plain.text.splitlines()[0])
        self.assertEqual(asked.data, plain.data)

    def test_what_is_left_out_is_said_and_the_totals_are_whole(self) -> None:
        self.books([*[(f"2026-02-{1 + n % 28:02}", f"INV-{n}", f"Customer with a rather long name {n:02}", 1_000_000.0 + n) for n in range(75)],
                    ("2026-03-02", "PAY-1", "Customer with a rather long name 03", -1_000_003.0)])
        out = self.ask(kind="receivables", month="2026-03", changes=True)
        text = out.for_model()
        self.assertNotIn("truncated", text)
        t = self.page("receivables", "2026-03")["changes"]["totals"]
        self.assertEqual((t["opening"], t["settled"], t["closing"]), (75_002_775.0, 1_000_003.0, 74_002_772.0))
        self.assertIn("opening 75,002,775.00 + invoiced 0.00 - settled 1,000,003.00 = closing 74,002,772.00.", text)
        self.assertIn("Not listed below, but counted in the totals: 44 of 74 moved invoices (the smallest amounts); "
                      "35 of 75 parties (the least movement).", text)
        self.assertIn("\nCustomer with a rather long name 03 | 1,000,003.00 | 0 | 1,000,003.00 | 0 |", text)
        self.assertIn("\nTotal | 75,002,775.00 |", text)

    def test_the_first_month_is_said_to_be_the_first(self) -> None:
        self.books(MARCH)
        text = self.ask(kind="payables", month="2026-01", changes=True).text
        self.assertIn("2026-01 is the first month of the ledger, so there is no month before it to compare with and no change is given.", text)
        self.assertNotIn("What changed", text)


if __name__ == "__main__":
    unittest.main()
