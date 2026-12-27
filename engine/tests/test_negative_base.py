"""Ratios whose base is zero or negative (analysis/kpis.py, overview.py, agent/finance_tools.py).

What this guards. A company that owes more than it owns has negative equity, so its debt to equity is negative, and
negative is below every limit: the worst case was read as the best. The same happens to net debt over a yearly loss,
and a loss on negative equity reads as a gain. Such a ratio has no value; it says why, negative equity counts against
the health score, and the assistant gives the answer the page gives. A ratio on a positive base stays as it was.

Every company here is invented, and the expected figures are worked out by hand in the comments.
"""

from __future__ import annotations

import asyncio
import csv
import io
import unittest
from typing import Any

from desk_engine.agent.finance_tools import ratios
from desk_engine.agent.tools import ToolContext, registry
from desk_engine.analysis.kpis import Evaluator, definitions
from desk_engine.analysis.ledger import Ledger
from desk_engine.analysis.overview import Overview
from desk_engine.analysis.runway import add_months

from .helpers import Harness

GL_HEAD = ["Date", "Entry", "Type", "Account code", "Account", "Account class", "Debit", "Credit", "Description",
           "Party", "Cost centre tags"]
BANK, OWNERS = ("1000", "Bank current account", "Bank"), ("3000", "Share capital and past results", "Equity")
LOAN, SHORT = ("2500", "Long-term loan", "Liability"), ("2400", "Bank loan", "Liability")
DEPOSITS = ("2100", "Customer deposits held", "Liability")
SALES, RENT = ("4000", "Sales", "Income"), ("6100", "Rent", "Expense")
Posting = tuple[tuple[str, str, str], float]


def books(opening: list[Posting], results: list[tuple[float, float]], first: str = "2026-01") -> list[dict[str, Any]]:
    """An opening entry on the first day (a debit when positive; the owners take the difference), then the cash sales
    and the rent of each month."""
    entries = [(f"{first}-01", [*opening, (OWNERS, -sum(v for _, v in opening))])]
    for n, (sales, rent) in enumerate(results):
        m = add_months(first, n)
        entries += [(f"{m}-10", [(BANK, sales), (SALES, -sales)]), (f"{m}-25", [(RENT, rent), (BANK, -rent)])]
    return [{"date": day, "entry": f"JV-{n}", "account_code": code, "account": name, "account_class": cls, "party": None,
             "debit": max(v, 0.0), "credit": max(-v, 0.0), "row": n}
            for n, (day, postings) in enumerate(entries) for (code, name, cls), v in postings]


# Three months that each sell 10,000 and pay 8,000 rent: 6,000 of profit, all of it in the bank.
TRADE = [(10000.0, 8000.0)] * 3
# End of March: assets 100,000, loan 200,000, deposits 100,000. Equity -200,000; 200,000 / -200,000 = -1.0.
NEGATIVE = books([(BANK, 94000), (LOAN, -200000), (DEPOSITS, -100000)], TRADE)
# The same debts on assets of 500,000. Equity +200,000; debt to equity 1.0, just within the level for "good".
POSITIVE = books([(BANK, 494000), (LOAN, -200000), (DEPOSITS, -100000)], TRADE)
# The same debts on assets of 300,000. Equity exactly 0.
ZERO = books([(BANK, 294000), (LOAN, -200000), (DEPOSITS, -100000)], TRADE)
# Everything wrong at once: 2,000 in the bank, a loan of 100,000, and 2,000 lost each month.
DISTRESSED = books([(BANK, 8000), (SHORT, -100000)], [(1000.0, 3000.0)] * 3)


def year(bank: float, loan: float, result: float) -> list[dict[str, Any]]:
    """Thirteen months from January 2025; only June 2025 has a result, a profit or a loss."""
    months = [(0.0, 0.0)] * 13
    months[5] = (max(result, 0.0), max(-result, 0.0))
    return books([(BANK, bank), (LOAN, -loan)], months, "2025-01")


def cards(lines: list[dict[str, Any]], settings: dict[str, Any] | None = None, month: str | None = None) -> dict[str, Any]:
    return {c["id"]: c for c in Evaluator(Ledger(lines, {}), definitions(settings or {})).scorecard(month)}


def health(lines: list[dict[str, Any]], settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """The score as the overview works it out, without a server."""
    led = Ledger(lines, {})
    now = {k: {"value": led.value(k, led.months[-1])} for k in ("net_profit", "ocf")}
    by_id = cards(lines, settings)
    return Overview(None)._health(list(by_id.values()), now, by_id)              # type: ignore[arg-type]


def signal(h: dict[str, Any], kpi: str) -> dict[str, Any] | None:
    return next((s for s in h["signals"] if s["kpi"] == kpi), None)


class Values(unittest.TestCase):
    def test_debt_to_equity(self) -> None:
        for name, lines, value, missing in (("negative", NEGATIVE, None, "negative_base"), ("zero", ZERO, None, "zero"),
                                            ("positive", POSITIVE, 1.0, None)):
            with self.subTest(name):
                c = cards(lines)["debt_to_equity"]
                self.assertEqual((c["value"], c["missing"]), (value, missing))

    def test_a_rounding_error_below_zero_is_zero(self) -> None:
        # 0.30 in the bank, owed as 0.10 and 0.20: added up in binary, equity is not 0 but a hair below it
        lines = books([(BANK, 0.3), (LOAN, -0.1), (SHORT, -0.2)], [(0.0, 0.0)])
        self.assertLess(Ledger(lines, {}).value("equity", "2026-01"), 0)
        self.assertEqual(cards(lines)["debt_to_equity"]["missing"], "zero")
        self.assertIsNone(signal(health(lines), "debt_to_equity"))

    def test_net_debt_to_ebitda(self) -> None:
        target = {"net_debt_to_ebitda": {"target": 3.0}}
        for name, lines, value, status, missing in (
                # loan 600,000 - bank 100,000 = 500,000 of net debt, on a year that lost 100,000: was -5.0, "good"
                ("a loss", year(200000, 600000, -100000), None, None, "negative_base"),
                # bank 400,000 - loan 100,000 = 300,000 of net cash, on the same loss: was 3.0, "good"
                ("net cash and a loss", year(500000, 100000, -100000), None, None, "negative_base"),
                ("no result", year(200000, 600000, 0), None, None, "zero"),
                # loan 600,000 - bank 300,000 = 300,000 on a profit of 100,000
                ("a profit", year(200000, 600000, 100000), 3.0, "good", None),
                # bank 300,000 - loan 100,000 = 200,000 of net cash on a profit of 50,000
                ("net cash and a profit", year(250000, 100000, 50000), -4.0, "good", None)):
            with self.subTest(name):
                c = cards(lines, target)["net_debt_to_ebitda"]
                self.assertEqual((c["value"], c["status"], c["missing"]), (value, status, missing))

    def test_return_on_equity(self) -> None:
        for name, lines, value, missing in (
                # equity -75 in January 2025 and -125 a year later, -100 on average; a loss of 50 read as +50%
                ("a loss on negative equity", year(100, 175, -50), None, "negative_base"),
                # equity -50, then +50: 0 on average
                ("an average of zero", year(50, 100, 100), None, "zero"),
                # equity -50, then +150: 50 on average, which is positive. 200 / 50
                ("a positive average that began below zero", year(50, 100, 200), 4.0, None),
                # equity 125, then 75: 100 on average
                ("a loss on positive equity", year(225, 100, -50), -0.5, None)):
            with self.subTest(name):
                c = cards(lines)["roe"]
                self.assertEqual((c["value"], c["missing"]), (value, missing))
        early = cards(year(100, 175, -50), month="2025-12")["roe"]
        self.assertEqual((early["value"], early["missing"]), (None, "history"))   # the first reason stays the first

    def test_a_kpi_that_uses_such_a_ratio_gives_the_same_reason(self) -> None:
        own = {"half": {"name": "Half the leverage", "formula": "net_debt_to_ebitda / 2", "unit": "ratio"}}
        self.assertEqual(cards(year(200000, 600000, -100000), own)["half"]["missing"], "negative_base")
        self.assertEqual(cards(year(200000, 600000, 100000), own)["half"]["value"], 1.5)


class Score(unittest.TestCase):
    # Judged in March: net margin 20% good, operating cash +6,000 good, 380 days of cash good, the current ratio, and
    # debt to equity. The other signals need more months, invoices or customers.
    def test_negative_equity_counts_against_the_score(self) -> None:
        h = health(NEGATIVE)               # current ratio 100,000 / 100,000 = 1.0, watch: (3 + 0.5 + 0) / 5
        self.assertEqual((h["score"], h["label"], h["kpis_scored"], h["good"], h["watch"], h["act"]), (70, "stable", 5, 3, 1, 1))
        self.assertEqual(signal(h, "debt_to_equity"), {"kpi": "debt_to_equity", "status": "act", "basis": "reference", "value": None})
        self.assertEqual(h["reasons"], [{"kind": "negative_equity"}])             # and not a second time as off track

    def test_positive_and_zero_equity_score_as_before(self) -> None:
        h = health(POSITIVE)
        self.assertEqual((h["score"], h["kpis_scored"], h["good"], h["reasons"]), (100, 5, 5, []))
        self.assertEqual(signal(h, "debt_to_equity"), {"kpi": "debt_to_equity", "status": "good", "basis": "reference", "value": 1.0})
        h = health(ZERO)
        self.assertEqual((h["score"], h["kpis_scored"], h["good"], h["reasons"]), (100, 4, 4, []))

    def test_too_much_debt_on_positive_equity_is_off_track_as_before(self) -> None:
        # assets 350,000 less 300,000: equity 50,000 and debt to equity 4.0
        h = health(books([(BANK, 344000), (LOAN, -200000), (DEPOSITS, -100000)], TRADE))
        self.assertEqual((h["score"], h["reasons"]), (80, [{"kind": "kpi_act", "kpi": "debt_to_equity"}]))

    def test_with_a_target(self) -> None:
        h = health(NEGATIVE, {"debt_to_equity": {"target": 3.0}})
        self.assertEqual((h["score"], h["targets_set"], signal(h, "debt_to_equity")["basis"]), (70, 1, "target"))

    def test_the_reason_is_not_cut_off_by_the_others(self) -> None:
        h = health(DISTRESSED)
        self.assertEqual(len(h["reasons"]), 6)
        self.assertIn({"kind": "negative_equity"}, h["reasons"])

    def test_a_formula_the_workspace_changed_is_judged_as_before(self) -> None:
        h = health(NEGATIVE, {"debt_to_equity": {"formula": "debt / equity"}})
        self.assertEqual((h["score"], signal(h, "debt_to_equity")["value"]), (90, -1.0))
        own = health(NEGATIVE, {"debt_to_equity": {"formula": "debt / IFPOS(equity - 1)"}})
        self.assertEqual((own["kpis_scored"], own["reasons"]), (4, []))           # no value, so not scored
        off = health(NEGATIVE, {"debt_to_equity": {"enabled": False}})
        self.assertEqual((off["kpis_scored"], off["reasons"]), (4, []))


class Calculator(unittest.TestCase):
    def test_the_assistants_ratios(self) -> None:
        for equity, roe, leverage in ((-200000.0, None, None), (0.0, None, None), (200000.0, -0.25, 1.0)):
            with self.subTest(equity):
                got = {r["key"]: r["value"] for r in ratios({"net_income": -50000.0, "total_debt": 200000.0, "total_equity": equity})}
                self.assertEqual(got, {"roe": roe, "debt_to_equity": leverage})


class PageAndAssistant(unittest.TestCase):
    def open(self, lines: list[dict[str, Any]]) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)
        self.ws = self.h.setup_workspace(with_model=False)
        buf = io.StringIO()
        csv.writer(buf).writerows([GL_HEAD, *([ln["date"], ln["entry"], "Journal", ln["account_code"], ln["account"],
                                              ln["account_class"], ln["debit"], ln["credit"], "", "", ""] for ln in lines)])
        up = self.h.api("POST", f"/api/w/{self.ws}/imports", files={"file": ("gl.csv", buf.getvalue().encode())})
        self.h.api("POST", f"/api/w/{self.ws}/imports/{up['upload_id']}/commit",
                   json={"name": "General ledger", "sheet": None, "header_row": 0})
        workspace = dict(self.h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,)))
        user = self.h.engine.db.one("SELECT user_id FROM members WHERE workspace_id = ?", (self.ws,))["user_id"]
        self.ctx = ToolContext(self.h.engine, workspace, user)

    def call(self, name: str, args: dict[str, Any]) -> Any:
        async def go() -> Any:
            return await (await registry.for_context(self.ctx))[name].handler(self.ctx, args)
        return asyncio.run(go())

    def test_negative_equity(self) -> None:
        self.open(NEGATIVE)
        o = self.h.api("GET", f"/api/w/{self.ws}/overview")
        self.assertEqual((o["health"]["score"], o["health"]["reasons"]), (70, [{"kind": "negative_equity"}]))
        risk = next((r for r in o["risks"] if r.get("kpi") == "debt_to_equity"), None)
        self.assertIsNotNone(risk)
        self.assertEqual((risk["level"], risk["value"]), ("high", None))
        page = {k["id"]: k for k in self.h.api("GET", f"/api/w/{self.ws}/analysis")["kpis"]}["debt_to_equity"]
        self.assertEqual((page["value"], page["missing"]), (None, "negative_base"))
        told = self.call("financial_kpis", {"category": "leverage"})
        self.assertEqual({k["id"]: k for k in told.data["kpis"]}["debt_to_equity"], page)
        self.assertIn("divided by is negative, not because data is missing: Debt to equity.", told.for_model())
        worked = self.call("calc_financial_ratios", {"total_debt": 200000, "total_equity": -200000, "net_income": 6000})
        self.assertIn("Debt to equity: n/a (equity is negative)", worked.for_model())
        self.assertIn("Return on equity: n/a (equity is negative)", worked.for_model())

    def test_positive_equity_is_told_as_before(self) -> None:
        self.open(POSITIVE)
        o = self.h.api("GET", f"/api/w/{self.ws}/overview")
        self.assertEqual((o["health"]["score"], o["health"]["reasons"]), (100, []))
        self.assertNotIn("debt_to_equity", [r.get("kpi") for r in o["risks"]])
        told = self.call("financial_kpis", {"category": "leverage"})
        self.assertEqual({k["id"]: k for k in told.data["kpis"]}["debt_to_equity"]["value"], 1.0)
        self.assertNotIn("divided by", told.for_model())
        worked = self.call("calc_financial_ratios", {"total_debt": 200000, "total_equity": 200000, "net_income": 6000})
        self.assertEqual(worked.for_model().split("\n")[:2], ["Return on equity: 3.00%", "Debt to equity: 1.00x"])


if __name__ == "__main__":
    unittest.main()
