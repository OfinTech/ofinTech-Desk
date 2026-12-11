"""Anomalies: what was entered twice, what was paid twice, and what is neither.

Two things this guards. Until 11 Dec 2026 a bill entered to the wrong account and reversed the next day was reported
as "posted twice", because the amounts were compared without their side; and a supplier paid the same amount twice
was reported nowhere unless the supplier happened to have nothing else open. Both were found by books written for
the purpose, with the answers worked out apart from the engine (``fixtures/agent-studio``).

One invented ledger holds every case, each under a party of its own so that no case can lean on another. Sales are
100,000.00 a month, so amounts under 1,000.00 are ignored by the page and a pair is looked at from 500.00.
"""

from __future__ import annotations

import asyncio
import csv
import io
import unittest
from typing import Any

from desk_engine.agent.tools import ToolContext, registry

from .helpers import Harness

GL_HEAD = ["Date", "Entry", "Type", "Account code", "Account", "Account class", "Debit", "Credit", "Description",
           "Party", "Cost centre tags"]
BANK, DEBTORS, CREDITORS = ("1000", "Bank current account", "Bank"), ("1100", "Trade debtors", "Receivable"), \
    ("2000", "Trade creditors", "Payable")
EQUITY, SALES, TRAVEL = ("3000", "Share capital", "Equity"), ("4000", "Sales", "Income"), ("6600", "Travel", "Expense")


def line(day: str, ref: str, account: tuple[str, str, str], debit: float, credit: float, party: str = "") -> list[Any]:
    return [f"2026-{day}", ref, "Journal", *account, debit, credit, ref, party, ""]


def bill(day: str, ref: str, amount: float, party: str) -> list[list[Any]]:
    return [line(day, ref, TRAVEL, amount, 0, party), line(day, ref, CREDITORS, 0, amount, party)]


def reversal(day: str, ref: str, amount: float, party: str) -> list[list[Any]]:
    return [line(day, ref, CREDITORS, amount, 0, party), line(day, ref, TRAVEL, 0, amount, party)]


def payment(day: str, ref: str, amount: float, party: str) -> list[list[Any]]:
    return [line(day, ref, CREDITORS, amount, 0, party), line(day, ref, BANK, 0, amount, party)]


def spent(day: str, ref: str, amount: float, party: str) -> list[list[Any]]:
    """An expense paid at once, with no bill in between."""
    return [line(day, ref, TRAVEL, amount, 0, party), line(day, ref, BANK, 0, amount, party)]


LEDGER = [
    GL_HEAD,
    line("06-01", "JV-1", BANK, 500000, 0), line("06-01", "JV-1", EQUITY, 0, 500000),
    *(row for m in ("06", "07", "08", "09", "10")
      for row in (line(f"{m}-05", f"INV-{m}", DEBTORS, 100000, 0, "Larkspur Fittings"),
                  line(f"{m}-05", f"INV-{m}", SALES, 0, 100000, "Larkspur Fittings"))),
    # -- entered twice, or not ------------------------------------------------------------------------------------
    *bill("10-05", "BIL-A1", 2400, "Aster Freight"), *bill("10-08", "BIL-A2", 2400, "Aster Freight"),      # twice
    *bill("10-10", "BIL-B1", 1800, "Birch Lettings"), *reversal("10-11", "REV-B1", 1800, "Birch Lettings"),  # and undone
    *bill("10-12", "BIL-C1", 1500, "Cobalt Travel"), *reversal("10-13", "REV-C1", 1500, "Cobalt Travel"),
    *bill("10-13", "BIL-C2", 1500, "Cobalt Travel"),                                                      # undone, entered again
    *bill("10-14", "BIL-D1", 1300, "Dahlia Print"), *bill("10-15", "BIL-D2", 1300, "Dahlia Print"),
    *reversal("10-16", "REV-D2", 1300, "Dahlia Print"),                                                   # twice, one undone
    *bill("10-17", "BIL-E1", 1100, "Elm Stationers"), *reversal("10-18", "REV-E1", 1100, "Elm Stationers"),
    *bill("10-19", "BIL-E2", 1100, "Elm Stationers"), *bill("10-20", "BIL-E3", 1100, "Elm Stationers"),    # undone, then twice
    *spent("10-21", "PAY-U1", 1250, "Umber Cabs"), *spent("10-23", "PAY-U2", 1250, "Umber Cabs"),          # paid at once, twice
    *bill("10-01", "BIL-V1", 1900, "Vetch Tools"), *bill("10-10", "BIL-V2", 1900, "Vetch Tools"),          # nine days apart, and
    *bill("10-12", "BIL-V3", 1900, "Vetch Tools"), *reversal("10-13", "REV-V3", 1900, "Vetch Tools"),      # the last one undone
    # -- paid twice, or not -----------------------------------------------------------------------------------------
    *payment("10-06", "PAY-F1", 3000, "Fir Estates"), *payment("10-09", "PAY-F2", 3000, "Fir Estates"),    # twice
    *payment("09-29", "PAY-G1", 2200, "Gorse Power"), *payment("10-02", "PAY-G2", 2200, "Gorse Power"),    # across the month end
    *payment("10-01", "PAY-H1", 900, "Hazel Software"), *payment("10-09", "PAY-H2", 900, "Hazel Software"),  # eight days apart
    *payment("10-01", "PAY-I1", 950, "Iris Media"), *payment("10-08", "PAY-I2", 950, "Iris Media"),        # seven
    *reversal("10-10", "REV-J1", 1700, "Juniper Advisers"), *payment("10-12", "PAY-J1", 1700, "Juniper Advisers"),  # no money left twice
    *payment("10-03", "PAY-K1", 1600, ""), *payment("10-04", "PAY-K2", 1600, ""),                          # no supplier named
    *payment("10-05", "PAY-L1", 499.99, "Larch Travel"), *payment("10-06", "PAY-L2", 499.99, "Larch Travel"),  # too small to look at
    *payment("10-05", "PAY-M1", 500, "Maple Travel"), *payment("10-06", "PAY-M2", 500, "Maple Travel"),    # just large enough
    line("10-20", "RUN-1", CREDITORS, 3300, 0, "Nettle Wholesale"), line("10-20", "RUN-1", CREDITORS, 1700, 0, "Oak Imports"),
    line("10-20", "RUN-1", BANK, 0, 5000), *payment("10-23", "PAY-N1", 3300, "Nettle Wholesale"),           # one of a run, paid again
    line("10-24", "RUN-2", CREDITORS, 2100, 0, "Pine Fittings"), line("10-24", "RUN-2", CREDITORS, 2100, 0, "Pine Fittings"),
    line("10-24", "RUN-2", BANK, 0, 4200),                                                                # two equal bills in one run
    *payment("10-10", "PAY-Q1", 2700, "Quince Foods"), *payment("10-11", "PAY-Q2", 2750, "Quince Foods"),  # another amount
    *payment("10-10", "PAY-R1", 2800, "Rowan Foods"), *payment("10-11", "PAY-S1", 2800, "Sorrel Foods"),   # another supplier
    *payment("09-26", "PAY-T1", 2600, "Thistle Foods"), *payment("09-28", "PAY-T2", 2600, "Thistle Foods"),  # both in September
    # set off against what the supplier owed, with the difference received: no money left the bank
    line("10-14", "CON-W1", CREDITORS, 700, 0, "Willow Paper"), line("10-14", "CON-W1", BANK, 300, 0, "Willow Paper"),
    line("10-14", "CON-W1", DEBTORS, 0, 1000, "Willow Paper"), *payment("10-16", "PAY-W1", 700, "Willow Paper"),
]
# An expense paid straight from the bank twice is on the expense account twice: it is "entered twice", once.
ENTERED_TWICE = {("BIL-A1", "BIL-A2"), ("BIL-E2", "BIL-E3"), ("PAY-U1", "PAY-U2")}
PAID_TWICE = {("PAY-F1", "PAY-F2"), ("PAY-G1", "PAY-G2"), ("PAY-I1", "PAY-I2"), ("PAY-M1", "PAY-M2"), ("RUN-1", "PAY-N1")}


class Twice(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.h = Harness()
        cls.addClassCleanup(cls.h.close)
        cls.ws = cls.h.setup_workspace(with_model=False)
        buf = io.StringIO()
        csv.writer(buf).writerows(LEDGER)
        up = cls.h.api("POST", f"/api/w/{cls.ws}/imports", files={"file": ("gl.csv", buf.getvalue().encode())})
        cls.h.api("POST", f"/api/w/{cls.ws}/imports/{up['upload_id']}/commit",
                  json={"name": "General ledger", "sheet": None, "header_row": 0})
        cls.october = cls.h.api("GET", f"/api/w/{cls.ws}/overview/anomalies?month=2026-10")

    def pairs(self, page: dict[str, Any], kind: str) -> set[tuple[str, str]]:
        return {tuple(x["entries"]) for x in page["items"] if x["kind"] == kind}

    def test_the_page_ignores_what_it_says_it_ignores(self) -> None:
        self.assertEqual(self.october["materiality"], 1000.0, "every amount below was chosen against this")
        self.assertEqual(self.october["count"], len(self.october["items"]), "nothing was cut off the list")

    def test_entered_twice_is_what_stands_twice_and_a_reversal_is_not_a_second_posting(self) -> None:
        self.assertEqual(self.pairs(self.october, "possible_duplicate"), ENTERED_TWICE)

    def test_paid_twice_is_money_that_left_the_bank_twice_for_one_supplier_and_one_amount(self) -> None:
        self.assertEqual(self.pairs(self.october, "duplicate_payment"), PAID_TWICE)

    def test_the_pair_across_the_month_end_belongs_to_the_month_of_the_second_payment(self) -> None:
        september = self.h.api("GET", f"/api/w/{self.ws}/overview/anomalies?month=2026-09")
        self.assertEqual(self.pairs(september, "duplicate_payment"), {("PAY-T1", "PAY-T2")},
                         "September's own pair, and not the one whose second payment is in October")
        self.assertNotIn(("PAY-T1", "PAY-T2"), self.pairs(self.october, "duplicate_payment"),
                         "a pair of the month before is not reported a second time")
        gorse = next(x for x in self.october["items"] if x["entries"] == ["PAY-G1", "PAY-G2"])
        self.assertEqual(gorse["dates"], ["2026-09-29", "2026-10-02"])

    def test_each_is_reported_with_the_supplier_as_written_and_what_a_reader_needs_to_find_it(self) -> None:
        paid = next(x for x in self.october["items"] if x["entries"] == ["PAY-F1", "PAY-F2"])
        self.assertEqual({k: paid[k] for k in ("kind", "measure", "account", "value", "party", "dates", "level")},
                         {"kind": "duplicate_payment", "measure": "payables", "account": "2000 Trade creditors",
                          "value": 3000.0, "party": "Fir Estates", "dates": ["2026-10-06", "2026-10-09"], "level": "high"})
        entered = next(x for x in self.october["items"] if x["entries"] == ["BIL-A1", "BIL-A2"])
        self.assertEqual({k: entered[k] for k in ("kind", "measure", "account", "value", "party", "level")},
                         {"kind": "possible_duplicate", "measure": "opex", "account": "6600 Travel", "value": 2400.0,
                          "party": "Aster Freight", "level": "high"})

    def test_the_assistant_is_told_in_the_same_words_as_the_page(self) -> None:
        workspace = dict(self.h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,)))
        user = self.h.engine.db.one("SELECT user_id FROM members WHERE workspace_id = ?", (self.ws,))["user_id"]
        ctx = ToolContext(self.h.engine, workspace, user)

        async def go() -> Any:
            tools = await registry.for_context(ctx)
            return await tools["ledger_anomalies"].handler(ctx, {"month": "2026-10"})
        text = asyncio.run(go()).for_model()
        self.assertIn("- Possibly paid twice, Fir Estates: 3,000.00 left the bank against 2000 Trade creditors in entries "
                      "PAY-F1 and PAY-F2 (2026-10-06, 2026-10-09).", text)
        self.assertIn("- Possible duplicate, 6600 Travel (Other operating expenses): 2,400.00 to Aster Freight in entries "
                      "BIL-A1 and BIL-A2 (2026-10-05, 2026-10-08).", text)
        for undone in ("REV-B1", "BIL-C2", "REV-D2", "PAY-J1", "PAY-K2", "PAY-L2", "RUN-2", "PAY-Q2", "PAY-S1", "PAY-H2",
                       "BIL-V2", "PAY-W1"):
            self.assertNotIn(undone, text)


if __name__ == "__main__":
    unittest.main()
