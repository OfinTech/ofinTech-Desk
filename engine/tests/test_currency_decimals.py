"""The amounts of a currency whose smallest unit is a thousandth keep their third decimal.

Every name and amount is invented.
"""

from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from typing import Any

from desk_engine.agent.figures import report
from desk_engine.agent.tools import ToolContext, registry
from desk_engine.analysis import forecast, operations, overview, statements
from desk_engine.analysis.activity import account_activity, find_entries, profit_drivers
from desk_engine.analysis.ledger import Ledger
from desk_engine.analysis.review import review
from desk_engine.analysis.runway import cash_runway
from desk_engine.analysis.weekly_cash import weekly_cash
from desk_engine.currency import decimals

from .helpers import Harness


def line(row: int, entry: str, code: str, account: str, cls: str, debit: float, credit: float) -> dict[str, Any]:
    return {"date": "2026-10-15", "entry": entry, "party": "Alder Joinery", "account_code": code, "account": account,
            "account_class": cls, "debit": debit, "credit": credit, "row": row}


# A sale of 1,250.504 and a rent of 400.250, both through the bank: 850.254 is left.
LEDGER = [line(1, "S-1", "1000", "Bank current account", "Bank", 1250.504, 0.0),
          line(2, "S-1", "4000", "Sales", "Income", 0.0, 1250.504),
          line(3, "R-1", "6100", "Rent", "Expense", 400.25, 0.0),
          line(4, "R-1", "1000", "Bank current account", "Bank", 0.0, 400.25)]


def reports(plan: dict[str, Any] | None = None, ledger: list[dict[str, Any]] | None = None) -> statements.Statements:
    engine: Any = SimpleNamespace(
        analysis=SimpleNamespace(evaluator=lambda ws: (SimpleNamespace(ledger=Ledger(ledger or LEDGER, {})), {"ledger": {"name": "Invented ledger"}})),
        overview=SimpleNamespace(_provenance=lambda meta: {}, _plan_lines=lambda ws, meta: plan or {}))
    return statements.Statements(engine)


def shown(currency: str) -> tuple[float, float, float]:
    """Revenue, the bank balance and the closing cash, as the statements give them."""
    r = reports().statements("w", {"base_currency": currency}, "2026-10")
    revenue = next(x for x in r["profit_and_loss"]["lines"] if x["measure"] == "revenue")
    bank = next(x for s in r["balance_sheet"]["sections"] for x in s["rows"] if x["measure"] == "cash")
    return revenue["values"][-1], bank["values"][-1], r["cash_flow"][-1]["closing"]


def against_plan(currency: str) -> tuple[float, float, float]:
    """Revenue, its plan and the variance, as the budget report gives them."""
    r = reports({"revenue": {"2026-10": 1000.25}}).budget("w", {"base_currency": currency}, "2026-10")
    revenue = next(x for x in r["lines"] if x["measure"] == "revenue")
    return revenue["actual"], revenue["plan"], revenue["variance"]["amount"]


# Two bills of one supplier, three fils apart: two bills in dinars, and one amount posted twice in pounds.
BILLS = [line(1, "B-1", "6100", "Rent", "Expense", 1250.501, 0.0),
         line(2, "B-1", "1000", "Bank current account", "Bank", 0.0, 1250.501),
         line(3, "B-2", "6100", "Rent", "Expense", 1250.504, 0.0),
         line(4, "B-2", "1000", "Bank current account", "Bank", 0.0, 1250.504)]


def posted_twice(currency: str) -> list[float]:
    r = reports(ledger=BILLS).anomalies("w", {"base_currency": currency}, "2026-10")
    return [x["value"] for x in r["items"] if x["kind"] == "possible_duplicate"]


def drill_down(currency: str) -> tuple[float, float, float]:
    """Revenue on the profit and loss, the account behind it and the ledger line behind that."""
    engine: Any = SimpleNamespace(analysis=SimpleNamespace(
        evaluator=lambda ws, dataset=None: (SimpleNamespace(ledger=Ledger(LEDGER, {})), {"ledger": {"name": "Invented ledger"}})))
    pages, workspace = overview.Overview(engine), {"base_currency": currency}
    revenue = next(x for x in pages.profitability("w", workspace, "2026-10")["lines"] if x["measure"] == "revenue")
    account = pages.breakdown("w", workspace, "revenue", "2026-10")["items"][0]
    posted = pages.transactions("w", workspace, "revenue", account["key"], "2026-10")["rows"][0]
    return revenue["value"], account["value"], posted["amount"]


def quarter(currency: str) -> Ledger:
    """Capital of 5,000.005, then three months that each have a sale of 1,250.504 on credit, a receipt of 100.001 and a
    rent of 400.253. October ends with 3,451.509 owed by the customer and 4,099.249 in the bank."""
    lines = [line(1, "C-1", "1000", "Bank current account", "Bank", 5000.005, 0.0) | {"date": "2026-08-01"},
             line(2, "C-1", "3000", "Share capital", "Equity", 0.0, 5000.005) | {"date": "2026-08-01"}]
    for month in ("2026-08", "2026-09", "2026-10"):
        for day, ref, debit, credit, amount in (
                ("05", "S", ("1100", "Accounts receivable", "Receivable"), ("4000", "Sales", "Income"), 1250.504),
                ("10", "P", ("1000", "Bank current account", "Bank"), ("1100", "Accounts receivable", "Receivable"), 100.001),
                ("15", "R", ("6100", "Rent", "Expense"), ("1000", "Bank current account", "Bank"), 400.253)):
            for account, dr, cr in ((debit, amount, 0.0), (credit, 0.0, amount)):
                lines.append(line(len(lines) + 1, f"{ref}-{month}", *account, dr, cr) | {"date": f"{month}-{day}"})
    return Ledger(lines, {}, currency=currency)


def ageing(led: Ledger, currency: str) -> dict[str, Any]:
    engine: Any = SimpleNamespace(analysis=SimpleNamespace(evaluator=lambda ws: (SimpleNamespace(ledger=led), {})),
                                  overview=SimpleNamespace(_provenance=lambda meta: {}))
    return statements.Statements(engine).parties("w", {"base_currency": currency}, "receivables", "2026-10")


class Decimals(unittest.TestCase):
    def test_three_where_the_smallest_unit_is_a_thousandth(self) -> None:
        for code in ("KWD", "BHD", "JOD", "OMR", "kwd"):
            with self.subTest(code):
                self.assertEqual(decimals(code), 3)

    def test_two_for_every_other(self) -> None:
        for code in ("USD", "GBP", "SAR", "JPY", "IQD", "LYD", "TND", "", None):
            with self.subTest(code):
                self.assertEqual(decimals(code), 2)


class TheStatements(unittest.TestCase):
    def test_a_dinar_keeps_its_fils(self) -> None:
        self.assertEqual(shown("KWD"), (1250.504, 850.254, 850.254))

    def test_a_pound_is_shown_to_the_penny_as_before(self) -> None:
        self.assertEqual(shown("GBP"), (1250.5, 850.25, 850.25))


class TheBudget(unittest.TestCase):
    def test_a_dinar_keeps_its_fils(self) -> None:
        self.assertEqual(against_plan("KWD"), (1250.504, 1000.25, 250.254))

    def test_a_pound_is_shown_to_the_penny_as_before(self) -> None:
        self.assertEqual(against_plan("GBP"), (1250.5, 1000.25, 250.25))


class TheAnomalies(unittest.TestCase):
    def test_bills_a_few_fils_apart_are_two_bills(self) -> None:
        self.assertEqual(posted_twice("KWD"), [])

    def test_in_pounds_they_are_one_amount_posted_twice_as_before(self) -> None:
        self.assertEqual(posted_twice("GBP"), [1250.5])


class TheOverview(unittest.TestCase):
    def test_a_dinar_keeps_its_fils_down_to_the_line(self) -> None:
        self.assertEqual(drill_down("KWD"), (1250.504, 1250.504, 1250.504))

    def test_a_pound_is_shown_to_the_penny_as_before(self) -> None:
        self.assertEqual(drill_down("GBP"), (1250.5, 1250.5, 1250.5))


class EveryReport(unittest.TestCase):
    """The same quarter in dinars, to the fils, and in pounds, to the penny."""

    def check(self, figures: Any, dinars: Any, pounds: Any) -> None:
        for currency, expected in (("KWD", dinars), ("GBP", pounds)):
            with self.subTest(currency):
                self.assertEqual(figures(quarter(currency)), expected)

    def test_receivables_by_party(self) -> None:
        def figures(led: Ledger) -> tuple[Any, ...]:
            r = ageing(led, led.currency or "")
            row, change = r["rows"][0], r["changes"]["totals"]
            return row["opening"], row["raised"], row["settled"], row["closing"], r["difference"], change["buckets"]
        self.check(figures, (2301.006, 1250.504, 100.001, 3451.509, 0.0, [0.0, 200.002, 950.501, 0.0]),
                   (2301.01, 1250.5, 100.0, 3451.51, 0.0, [0.0, 200.0, 950.5, 0.0]))

    def test_three_fils_left_on_an_invoice_keep_it_open_only_in_dinars(self) -> None:
        for currency, expected in (("KWD", (1, 0.003)), ("GBP", (0, 0.0))):
            with self.subTest(currency):
                led = Ledger([line(1, "S-1", "1100", "Accounts receivable", "Receivable", 1250.504, 0.0),
                              line(2, "S-1", "4000", "Sales", "Income", 0.0, 1250.504),
                              line(3, "P-1", "1000", "Bank current account", "Bank", 1250.501, 0.0),
                              line(4, "P-1", "1100", "Accounts receivable", "Receivable", 0.0, 1250.501)], {}, currency=currency)
                row = ageing(led, currency)["rows"][0]
                self.assertEqual((row["open_documents"], row["closing"]), expected)

    def test_activity(self) -> None:
        def figures(led: Ledger) -> tuple[Any, ...]:
            rent = account_activity(led, "6100|Rent", "2026-08", "2026-10")
            entry = find_entries(led, "2026-10", "2026-10", entry="S-2026-10")["entries"][0]
            return (rent["debit"], rent["paid_from_bank"], rent["lines"][0]["with"][0]["credit"], entry["lines"][0]["debit"],
                    profit_drivers(led, "2026-10")["net_profit"]["value"])
        self.check(figures, (1200.759, 1200.759, 400.253, 1250.504, 850.251), (1200.75, 1200.76, 400.25, 1250.5, 850.25))

    def test_forecast(self) -> None:
        def figures(led: Ledger) -> tuple[Any, ...]:
            r = forecast.project(led, forecast.defaults(led, {}), "2026-11", 1)
            return r["lines"]["revenue"], r["net_profit"], r["opening"]["cash"], r["summary"]["revenue"]
        self.check(figures, ([1250.504], [850.251], 4099.249, 1250.504), ([1250.5], [850.25], 4099.25, 1250.5))

    def test_the_ledger_browser(self) -> None:
        def figures(led: Ledger) -> tuple[Any, ...]:
            engine: Any = SimpleNamespace(analysis=SimpleNamespace(evaluator=lambda ws: (SimpleNamespace(ledger=led), {})),
                                          overview=SimpleNamespace(_provenance=lambda meta: {}))
            led.lines[-1]["credit"] += 0.003                       # October's rent is three fils out of balance
            r = operations.Operations(engine).entries("w", {"base_currency": led.currency}, month="2026-10")
            return r["total_debit"], r["rows"][0]["credit"], r["unbalanced"]
        self.check(figures, (1750.758, 400.256, 1), (1750.75, 400.26, 0))

    def test_the_year_in_review(self) -> None:
        def figures(led: Ledger) -> tuple[Any, ...]:
            cards = {c["id"]: c for c in review(led, 2026)["cards"]}
            return (cards["revenue"]["total"], cards["profit"]["net_profit"], cards["profit"]["margin"], cards["collection"]["settled"],
                    cards["costs"]["total"], cards["cash"]["closing"], cards["books"]["largest_entry"]["amount"])
        self.check(figures, (3751.512, 2550.753, 0.6799, 300.003, 1200.759, 4099.249, 5000.005),
                   (3751.51, 2550.75, 0.6799, 300.0, 1200.76, 4099.25, 5000.01))

    def test_the_runway(self) -> None:
        def figures(led: Ledger) -> tuple[Any, ...]:
            r = cash_runway(led, "2026-10", changes=[{"kind": "cost_added", "amount": 0.004}])
            return r["cash"], r["burn"], r["months_left"], r["scenario"]["burn"], r["scenario"]["changes"][0]["amount"]
        self.check(figures, (4099.249, 300.252, 13.65, 300.256, 0.004), (4099.25, 300.25, 13.65, 300.26, 0.0))

    def test_thirteen_weeks_of_cash(self) -> None:
        def figures(led: Ledger) -> tuple[Any, ...]:
            r = weekly_cash(led, "2026-10")
            return r["opening_cash"], r["receipts"]["ledger_balance"], r["standing"]["found"][0]["amount"], r["totals"]["standing"]
        self.check(figures, (4099.249, 3451.509, 400.253, 1200.759), (4099.25, 3451.51, 400.25, 1200.75))

    def test_the_accounts_behind_a_measure(self) -> None:
        self.check(lambda led: (led.accounts("opex", "2026-10")[0]["amount"], led.balance_check()["difference"]),
                   (400.253, 0.0), (400.25, 0.0))


class ImportedLedger(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)
        self.ws = self.h.setup_workspace(with_model=False)
        self.path = f"/api/w/{self.ws}"
        self.h.api("PATCH", self.path, json={"base_currency": "KWD"})
        # A sale, then a receipt five fils short. The bank, the open invoice and revenue must tie.
        ledger = b"""Date,Entry,Type,Account code,Account,Account class,Debit,Credit,Description,Party,Cost centre tags
2026-09-15,S-1,Invoice,1200,Receivables,Receivable,"1,250.505",0,Sale,Juniper Studio,
2026-09-15,S-1,Invoice,4000,Sales,Income,0,"1,250.505",Sale,Juniper Studio,
2026-09-20,P-1,Receipt,1000,Bank current account,Bank,"1,250.500",0,Receipt,Juniper Studio,
2026-09-20,P-1,Receipt,1200,Receivables,Receivable,0,"1,250.500",Receipt,Juniper Studio,
2026-10-15,S-2,Invoice,1200,Receivables,Receivable,0.001,0,Sale,Juniper Studio,
2026-10-15,S-2,Invoice,4000,Sales,Income,0,0.001,Sale,Juniper Studio,
"""
        upload = self.h.api("POST", f"{self.path}/imports", files={"file": ("gl.csv", ledger)})
        self.h.api("POST", f"{self.path}/imports/{upload['upload_id']}/commit",
                   json={"name": "Invented ledger", "sheet": None, "header_row": 0})

    def tool(self, name: str, **args: Any) -> str:
        async def call() -> str:
            workspace = self.h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
            user = self.h.engine.db.one("SELECT user_id FROM members WHERE workspace_id = ?", (self.ws,))
            ctx = ToolContext(self.h.engine, workspace, user["user_id"])
            tools = await registry.for_context(ctx)
            return (await tools[name].handler(ctx, args)).for_model()
        return asyncio.run(call())

    def test_five_fils_survive_import_statements_ageing_and_the_figure_check(self) -> None:
        page = self.h.api("GET", f"{self.path}/overview/statements?periods=2")
        rows = {r["measure"]: r["values"] for s in page["balance_sheet"]["sections"] for r in s["rows"]}
        self.assertEqual(rows["receivables"], [0.005, 0.006])
        self.assertEqual(rows["cash"], [1250.5, 1250.5])
        text = self.tool("financial_statements", statement="balance_sheet", months=2)
        self.assertIn("Bank and cash | 1,250.500 | 1,250.500", text)
        self.assertIn("Receivables | 0.005 | 0.006", text)
        self.assertIn("Invented ledger", text)
        self.assertIn("0.005", self.tool("ageing_report", kind="receivables", month="2026-09"))
        self.assertIn("0.001", self.tool("account_activity", account="Sales"))
        self.assertIn("receivables (Receivables): 0.006", self.tool("kpi_detail", kpi="dso"))
        checked = report("Cash 1,250.500, receivables 0.005, profit 1,250.501.", [text], [], [])
        self.assertEqual(checked["unverified_figures"], ["1,250.501"])

    def test_the_history_beside_a_forecast(self) -> None:
        for currency, expected in (("KWD", [1250.505, 0.001]), ("GBP", [1250.51, 0.0])):
            with self.subTest(currency):
                self.h.api("PATCH", self.path, json={"base_currency": currency})
                user = self.h.engine.db.one("SELECT user_id FROM members WHERE workspace_id = ?", (self.ws,))["user_id"]
                fid = self.h.engine.analysis.create_forecast(self.ws, user, {"name": currency})["id"]
                view = asyncio.run(self.h.engine.analysis.forecast_view(self.ws, fid))
                self.assertEqual(view["actual"]["revenue"], expected)

    def test_the_assistant_writes_amounts_to_the_currency_and_shares_as_before(self) -> None:
        user = self.h.engine.db.one("SELECT user_id FROM members WHERE workspace_id = ?", (self.ws,))["user_id"]
        for kid, formula in (("bank_money", "cash"), ("bank_again", "bank_money")):
            self.h.engine.analysis.set_kpi(self.ws, user, kid, {"name": kid, "formula": formula, "unit": "money"})
        for currency, bank, sale, owed in (("KWD", "1,250.500", "1,250.505", "0.006"), ("GBP", "1,250.50", "1,250.51", "0.01")):
            with self.subTest(currency):
                self.h.api("PATCH", self.path, json={"base_currency": currency})
                self.assertIn(f"Owed by customers at 2026-10-31: {owed} {currency}", self.tool("ageing_report", kind="receivables"))
                self.assertIn(f"debit {sale};", self.tool("ledger_entries", entry="S-1") + ";")
                self.assertIn(f"cash of {bank} runs out", self.tool("cash_runway"))
                self.assertIn(f"Cash at that date: {bank}.", self.tool("weekly_cash_forecast"))
                self.assertIn(f"bank_money (bank_money): {bank}\n", self.tool("kpi_detail", kpi="bank_again") + "\n")
                share = self.tool("kpi_detail", kpi="customer_concentration")
                self.assertRegex(share, r"top5_share \(.*\): (1\.00|—)(\n|$)")

    def test_switching_currency_reloads_the_ledger_and_keeps_the_penny_default(self) -> None:
        self.assertIn("0.001", self.tool("financial_statements", statement="profit_and_loss"))
        led, _ = self.h.engine.analysis.load(self.ws)
        self.assertEqual(led.accounts("revenue", "2026-10")[0]["amount"], 0.001)
        self.h.api("PATCH", self.path, json={"base_currency": "GBP"})
        text = self.tool("financial_statements", statement="profit_and_loss")
        self.assertIn("Revenue | 1,250.51 | 0 | 1,250.51", text)
        self.assertNotIn("0.001", text)
        led, _ = self.h.engine.analysis.load(self.ws)
        self.assertEqual(led.places, 2)
        self.assertEqual(led.accounts("revenue", "2026-10"), [])


if __name__ == "__main__":
    unittest.main()
