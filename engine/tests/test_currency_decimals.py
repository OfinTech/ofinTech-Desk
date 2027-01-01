"""The amounts of a currency whose smallest unit is a thousandth keep their third decimal.

Every name and amount is invented.
"""

from __future__ import annotations

import asyncio
import io
import unittest
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

from openpyxl import Workbook, load_workbook

from desk_engine.agent.figures import report
from desk_engine.agent.tools import ToolContext, registry
from desk_engine.analysis import forecast, operations, overview, statements
from desk_engine.analysis.activity import account_activity, find_entries, profit_drivers
from desk_engine.analysis.ledger import Ledger
from desk_engine.analysis.review import review
from desk_engine.analysis.runway import cash_runway
from desk_engine.analysis.weekly_cash import weekly_cash
from desk_engine.close import assets, compute
from desk_engine.currency import decimals, rounding
from desk_engine.db import dumps, loads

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


# --- the month-end close -------------------------------------------------------------------------------------------
HEAD = "Date,Entry,Type,Account code,Account,Account class,Debit,Credit,Description,Party,Cost centre tags\n"
BANK, SALES = "1000,Bank current account,Bank", "4000,Sales,Income"
PREPAID, EQUIPMENT = "1300,Prepaid insurance,Asset", "1500,Equipment,Asset"
YEAR = "Insurance 1 September 2026 to 31 August 2027"


def posted(day: str, entry: str, debit: str, credit: str, amount: str, text: str = "", party: str = "", *, less: str = "") -> str:
    """The two lines of one entry in a ledger file; ``less`` is the credit when it is not the debit."""
    return (f"{day},{entry},Journal,{debit},{amount},0,{text},{party},\n"
            f"{day},{entry},Journal,{credit},0,{less or amount},{text},{party},\n")


# September: no rent yet, a year of insurance paid ahead, an entry three fils out, one deposit that is three receipts.
CLOSE_LEDGER = (
    HEAD + posted("2026-06-01", "CAP", BANK, "3000,Share capital,Equity", "5000.004")
    + posted("2026-06-02", "EQ-1", EQUIPMENT, BANK, "1000.018", "Van")
    + "".join(posted(f"2026-{m}-05", f"RENT-{m}", "6100,Rent,Expense", BANK, "400.253", "Rent", "Alder Estates")
              for m in ("06", "07", "08"))
    + "".join(posted(f"2026-{m}-28", f"DEP-{m}", "6500,Depreciation,Expense", "1510,Accumulated depreciation,Asset", "27.778")
              for m in ("06", "07", "08", "09"))
    + posted("2026-09-01", "INS-1", PREPAID, BANK, "1000.000", YEAR, "Alder Insurance")
    + posted("2026-09-10", "S-9", BANK, SALES, "1250.504", "Sale", "Juniper Studio")
    + posted("2026-09-14", "R-1", BANK, SALES, "300.001", "Receipt", "Alder Joinery")
    + posted("2026-09-14", "R-2", BANK, SALES, "200.002", "Receipt", "Birch Books")
    + posted("2026-09-14", "R-3", BANK, SALES, "100.001", "Receipt", "Cedar Cafe")
    + posted("2026-09-20", "ODD-1", "6400,Supplies,Expense", BANK, "100.003", "Paper", less="100.000"))
# The bank in September, from 2,799.227 to 3,547.231. The charge is not in the ledger.
OPENED, CLOSED = "2799.227", "3547.231"
BANK_LINES = (("2026-09-01", "-1000.000", "ALDER INSURANCE"), ("2026-09-10", "1250.504", "JUNIPER STUDIO"),
              ("2026-09-15", "600.004", "PAYING IN 0042"), ("2026-09-20", "-100.000", "PAPER"), ("2026-09-30", "-2.504", "SERVICE CHARGE"))


def bank_files(lines: Any = BANK_LINES, opened: str = OPENED, closed: str = CLOSED) -> dict[str, bytes]:
    """The same statement as a table, in OFX, in camt.053 and in MT940."""
    def side(amount: str) -> tuple[str, str]:
        return ("D", amount[1:]) if amount.startswith("-") else ("C", amount)

    balance, table = Decimal(opened), ["Date,Description,Amount,Balance"]
    for day, amount, text in lines:
        balance += Decimal(amount)
        table.append(f"{day},{text},{amount},{balance}")
    ofx = "".join(f"<STMTTRN><DTPOSTED>{d.replace('-', '')}<TRNAMT>{a}<NAME>{n}</STMTTRN>" for d, a, n in lines)
    named = {"C": "CRDT", "D": "DBIT"}
    camt = "".join(f'<Ntry><Amt Ccy="KWD">{side(a)[1]}</Amt><CdtDbtInd>{named[side(a)[0]]}</CdtDbtInd><Sts><Cd>BOOK</Cd></Sts><BookgDt>'
                   f"<Dt>{d}</Dt></BookgDt><AddtlNtryInf>{n}</AddtlNtryInf></Ntry>" for d, a, n in lines)
    ends = "".join(f'<Bal><Tp><CdOrPrtry><Cd>{c}</Cd></CdOrPrtry></Tp><Amt Ccy="KWD">{a}</Amt><CdtDbtInd>CRDT</CdtDbtInd><Dt><Dt>{d}</Dt>'
                   "</Dt></Bal>" for c, a, d in (("OPBD", opened, "2026-09-01"), ("CLBD", closed, "2026-09-30")))
    mt = "\r\n".join([":20:P1", ":25:1", ":28C:9/1", f":60F:C260831KWD{opened.replace('.', ',')}",
                      *(f":61:{d.replace('-', '')[2:]}{side(a)[0]}{side(a)[1].replace('.', ',')}NTRFNONREF\r\n:86:{n}"
                        for d, a, n in lines),
                      f":62F:C260930KWD{closed.replace('.', ',')}", "-", ""])
    return {"sep.csv": "\n".join(table).encode(),
            "sep.ofx": (f"OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\n\n<OFX><STMTRS><CURDEF>KWD<BANKTRANLIST>{ofx}</BANKTRANLIST>"
                        f"<LEDGERBAL><BALAMT>{closed}<DTASOF>20260930</LEDGERBAL></STMTRS></OFX>").encode(),
            "sep.xml": ('<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08"><BkToCstmrStmt><Stmt><Acct><Id><Othr><Id>1</Id>'
                        f"</Othr></Id></Acct>{ends}{camt}</Stmt></BkToCstmrStmt></Document>").encode(),
            "sep.sta": mt.encode()}


class Workspace(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)

    def open(self, currency: str) -> None:
        self.ws = self.h.setup_workspace(with_model=False)
        self.path = f"/api/w/{self.ws}"
        self.currency(currency)

    def currency(self, code: str) -> None:
        self.h.api("PATCH", self.path, json={"base_currency": code})

    def upload(self, ledger: str, **data: Any) -> dict[str, Any]:
        return self.h.api("POST", f"{self.path}/cost-centres/ledger/upload", files={"file": ("gl.csv", ledger.encode())}, data=data)

    def tool(self, name: str, **args: Any) -> str:
        async def call() -> str:
            workspace = self.h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
            user = self.h.engine.db.one("SELECT user_id FROM members WHERE workspace_id = ?", (self.ws,))
            ctx = ToolContext(self.h.engine, workspace, user["user_id"])
            return (await (await registry.for_context(ctx))[name].handler(ctx, args)).for_model()
        return asyncio.run(call())

    def sheet(self, path: str, name: str) -> Any:
        return load_workbook(io.BytesIO(self.h.client.get(f"{self.path}{path}").content))[name]


class TheClose(Workspace):
    def prepare(self, currency: str, ledger: str = CLOSE_LEDGER) -> dict[str, Any]:
        self.open(currency)
        self.did = self.upload(ledger)["dataset"]["id"]
        view = self.h.api("POST", f"{self.path}/close", json={"month": "2026-09"})
        self.close = f"{self.path}/close/{view['id']}"
        return view

    def add(self, name: str, data: bytes) -> dict[str, Any]:
        return self.h.api("POST", f"{self.close}/statement", files={"file": (name, data)})

    def decide(self, view: dict[str, Any], kind: str, **body: Any) -> dict[str, Any]:
        return self.h.api("PATCH", f"{self.close}/items/{self.item(view, kind)['id']}", json=body)

    @staticmethod
    def item(view: dict[str, Any], kind: str) -> dict[str, Any]:
        return next(i for i in view["items"] if i["kind"] == kind)

    @staticmethod
    def check(view: dict[str, Any], key: str) -> dict[str, Any]:
        return next(c for c in view["readiness"]["checks"] if c["key"] == key)

    def test_a_whole_month(self) -> None:
        money = {"KWD": "#,##0.000;[Red]-#,##0.000", "GBP": "#,##0.00;[Red]-#,##0.00"}
        for currency, unbalanced, rent, share, van, edited, total in (
                ("KWD", [0.003], 400.253, 83.333, (27.778, 27.778, 0.0), 410.254, 493.587),
                ("GBP", [], 400.25, 83.33, (27.78, 27.78, 0.0), 410.25, 493.58)):
            with self.subTest(currency):
                view = self.prepare(currency)
                places = decimals(currency)
                self.assertEqual([x["difference"] for x in view["health"]["unbalanced"]], unbalanced)
                self.assertEqual(self.check(view, "balanced")["status"], "todo" if unbalanced else "ok")
                accrual, prepaid = self.item(view, "accrual")["data"], self.item(view, "prepayment")["data"]
                self.assertEqual((accrual["amount"], prepaid["amount"]), (rent, share))
                self.assertIn(f"({', '.join([f'{rent:.{places}f}'] * 3)})", accrual["reason"])
                self.assertIn(f"INS-1 of 2026-09-01, Alder Insurance: {1000:,.{places}f} on Prepaid insurance", prepaid["reason"])
                self.assertIn(f"share of 2026-09 is {share:.{places}f};", prepaid["reason"])
                view = self.h.api("PUT", f"{self.close}/assets", json={"classes": [
                    {"key": "1500|Equipment", "method": "straight_line", "life_months": 36, "residual_pct": 0, "starts": "month"}]})
                september = view["assets"]["checks"][0]["months"][-1]
                self.assertEqual((september["expected"], september["charged"], september["difference"]), van)
                self.assertEqual(september["state"], "agrees")

                self.decide(view, "accrual", amount=410.2541)
                self.decide(view, "accrual", status="approved")
                view = self.decide(view, "prepayment", status="approved")
                self.assertEqual(view["journal"], {"entries": 2, "total": total})
                rows = [r.split(",") for r in self.h.api("GET", f"{self.close}/journal.csv").splitlines()[1:]]
                self.assertEqual([(r[4], r[6], r[7]) for r in rows], [
                    ("Rent", str(edited), ""), ("Accrued expenses", "", str(edited)),
                    ("Other costs", str(share), ""), ("Prepaid insurance", "", str(share))])
                close = self.close.removeprefix(self.path)
                journal, entries = self.sheet(f"{close}/journal.xlsx", "Journal"), self.sheet(f"{close}/pack.xlsx", "Proposed entries")
                self.assertEqual((journal["G2"].value, journal["G2"].number_format), (edited, money[currency]))
                self.assertEqual(journal["G6"].number_format, money[currency].split(";")[0])
                self.assertEqual((entries["E2"].value, entries["E2"].number_format), (edited, money[currency]))
                text = self.tool("month_end_close", month="2026-09")
                self.assertIn(f"2 proposed entries, {total:.{places}f} in total", text)

    def test_a_statement_in_each_format(self) -> None:
        for currency, receipts, deposit, charge, closing, apart in (
                ("KWD", [300.001, 200.002, 100.001], 600.004, 2.504, 3547.231, 0.003),
                ("GBP", [300.0, 200.0, 100.0], 600.0, 2.5, 3547.23, 0.0)):
            self.prepare(currency)
            agrees, three_fils_more = bank_files(), bank_files(opened="2799.230", closed="3547.234")
            for name in agrees:
                with self.subTest(currency=currency, name=name):
                    view = self.add(name, agrees[name])
                    bank, group = view["bank"], self.item(view, "bank_group")
                    self.assertEqual((bank["matched"], bank["closing_balance"], bank["difference"]), (3, closing, 0.0))
                    self.assertEqual(self.item(view, "bank_fee")["data"]["amount"], charge)
                    self.assertEqual((group["data"]["amount"], [x["amount"] for x in group["data"]["ledger"]]), (deposit, receipts))
                    self.assertEqual(self.decide(view, "bank_group", status="accepted")["bank"]["matched"], 4)
                    view = self.add(name, three_fils_more[name])
                    self.assertEqual((view["bank"]["matched"], view["bank"]["difference"]), (4, apart))
                    self.assertEqual("Unexplained difference 0.003" in self.check(view, "bank")["detail"], currency == "KWD")
                    self.assertIn(f"unexplained difference {apart:.{decimals(currency)}f}.", self.tool("month_end_close", month="2026-09"))
                    self.decide(view, "bank_group", status="proposed")

    def test_receipts_three_fils_more_than_the_deposit_are_not_that_deposit(self) -> None:
        lines = tuple((d, "600.001" if n.startswith("PAYING") else a, n) for d, a, n in BANK_LINES)
        for currency, groups in (("KWD", 0), ("GBP", 1)):
            with self.subTest(currency):
                self.prepare(currency)
                view = self.add("sep.csv", bank_files(lines, closed="3547.228")["sep.csv"])
                self.assertEqual((sum(i["kind"] == "bank_group" for i in view["items"]), view["bank"]["difference"]), (groups, 0.0))

    def test_a_statement_read_with_two_decimals_still_agrees_until_it_is_added_again(self) -> None:
        self.prepare("GBP", CLOSE_LEDGER)
        self.currency("KWD")
        self.upload(CLOSE_LEDGER, dataset_id=self.did)         # the ledger has its third decimal
        self.currency("GBP")
        self.decide(self.add("sep.csv", bank_files()["sep.csv"]), "bank_group", status="accepted")
        self.currency("KWD")
        run = self.h.engine.db.one("SELECT id, statement FROM close_runs WHERE workspace_id = ?", (self.ws,))
        stored = loads(run["statement"], {})
        self.assertEqual(stored.pop("places"), 2)              # as a statement added before this was kept
        self.h.engine.db.update("close_runs", run["id"], {"statement": dumps(stored)})
        bank = self.h.api("POST", f"{self.close}/refresh", json={})["bank"]
        self.assertEqual((bank["matched"], bank["closing_balance"], bank["difference"]), (4, 3547.23, 0.0))
        bank = self.add("sep.csv", bank_files()["sep.csv"])["bank"]
        self.assertEqual((bank["matched"], bank["closing_balance"], bank["difference"]), (3, 3547.231, 0.0))
        # and the other way: read in dinars, in a workspace that is in pounds now
        self.currency("GBP")
        bank = self.h.api("POST", f"{self.close}/refresh", json={})["bank"]
        self.assertEqual((bank["matched"], bank["closing_balance"], bank["statement_only"][-1]["amount"]), (3, 3547.23, -2.5))

    def test_an_import_after_the_close_that_moves_three_fils(self) -> None:
        for currency, expected in (("KWD", [(0.003, 0.003)]), ("GBP", [])):
            with self.subTest(currency):
                self.prepare(currency)
                self.h.api("POST", f"{self.close}/status", json={"status": "closed"})
                found = self.upload(CLOSE_LEDGER.replace("1250.504", "1250.501"), dataset_id=self.did)["closed_months"]
                self.assertEqual([(-x["revenue"], -x["cash"]) for x in found], expected)


def paid_ahead(amount: float, ref: str = "INS-1", text: str = "Insurance 1 January 2026 to 31 December 2026") -> list[dict[str, Any]]:
    return [line(1, ref, "1300", "Prepaid insurance", "Asset", amount, 0.0) | {"date": "2026-01-01", "description": text},
            line(2, ref, "1000", "Bank current account", "Bank", 0.0, amount) | {"date": "2026-01-01"}]


def charged(month: int, amount: float) -> list[dict[str, Any]]:
    return [line(3, f"J-{month}-{amount}", "6200", "Insurance", "Expense", amount, 0.0) | {"date": f"2026-{month:02d}-28"},
            line(4, f"J-{month}-{amount}", "1300", "Prepaid insurance", "Asset", 0.0, amount) | {"date": f"2026-{month:02d}-28"}]


class WhatWasDecidedBefore(unittest.TestCase):
    """Decisions and entries from when the close worked in cents, in dinars too."""

    def proposed(self, lines: list[dict[str, Any]], month: str, currency: str = "KWD") -> list[tuple[Any, ...]]:
        return [(p["prepaid"]["entry"], p["amount"], p["prepaid"]["needs"], p["prepaid"]["earlier"])
                for p in compute.prepare(lines, {}, month, currency=currency)["proposals"] if p["kind"] == "prepayment"]

    def test_the_keys_of_items_and_asset_lines_stay_in_cents(self) -> None:
        van = [line(5, "EQ-1", "1500", "Equipment", "Asset", 1000.014, 0.0),
               line(6, "EQ-1", "1000", "Bank current account", "Bank", 0.0, 1000.014)]
        lines = paid_ahead(1000.014) + van
        for currency in ("KWD", "GBP"):
            with self.subTest(currency):
                item = compute.prepare(lines, {}, "2026-10", currency=currency)["proposals"][0]
                self.assertEqual(item["key"], "prepayment:INS-1|1300|Prepaid insurance|100001")
                accts = compute.Accounts(lines, {"1300|Prepaid insurance": "other_current_assets"}, currency)
                register = assets.register(lines, accts, "2026-10")
                assert register is not None
                self.assertEqual(register["rows"][0]["key"], "EQ-1|1500|Equipment|100001")

    def test_a_share_posted_with_two_decimals_is_posted(self) -> None:
        lines = paid_ahead(1000.0) + [x for m in (1, 2, 3) for x in charged(m, 83.33)]
        self.assertEqual(self.proposed(lines, "2026-03"), [])
        self.assertEqual(self.proposed(lines, "2026-04"), [("INS-1", 83.333, None, [])])
        self.assertEqual(self.proposed(lines, "2026-04", "GBP"), [("INS-1", 83.33, None, [])])
        self.assertEqual(self.proposed(lines + charged(4, 83.3), "2026-04"), [("INS-1", 0.0, "posted", [])])

    def test_the_last_share_as_it_was_and_rounded(self) -> None:
        lines = paid_ahead(1000.0) + [x for m in range(1, 12) for x in charged(m, 83.33)]
        self.assertEqual(self.proposed(lines, "2026-12"), [("INS-1", 83.337, None, [])])
        for amount in (83.337, 83.37, 83.34):       # to the fils, what was left in cents, and this share rounded
            with self.subTest(amount):
                self.assertEqual(self.proposed(lines + charged(12, amount), "2026-12"), [])

    def test_the_exact_amount_comes_first(self) -> None:
        both = paid_ahead(1000.0) + paid_ahead(999.96, "INS-2")         # 83.333 and 83.330 a month
        self.assertEqual(self.proposed(both + charged(1, 83.33), "2026-01"), [("INS-1", 83.333, None, [])])

    def test_the_fils_not_posted_do_not_bring_a_question_back(self) -> None:
        used_up = paid_ahead(60.0, "OLD-1", "Paid in advance") + charged(1, 60.0)
        shares = [x for m in (1, 2, 3) for x in charged(m, 83.33)]
        self.assertEqual(self.proposed(used_up + paid_ahead(1000.0) + shares, "2026-04"), [("INS-1", 83.333, None, [])])


class TheBankInTheAssistant(Workspace):
    def test_the_statement_against_the_ledger(self) -> None:
        for currency, closing, less, deposit, apart in (("KWD", "3,547.231", "-2.504", "600.004", "they differ by 0.003"),
                                                        ("GBP", "3,547.23", "-2.50", "600.00", "they agree")):
            with self.subTest(currency):
                self.open(currency)
                self.upload(CLOSE_LEDGER.replace("Birch Books", "Alder Joinery").replace("Cedar Cafe", "Alder Joinery"))
                for name, data in (("agrees", bank_files()), ("apart", bank_files(opened="2799.230", closed="3547.234"))):
                    up = self.h.api("POST", f"{self.path}/imports", files={"file": (f"{name}.csv", data["sep.csv"])})
                    self.h.api("POST", f"{self.path}/imports/{up['upload_id']}/commit", json={"name": name})
                text = self.tool("bank_reconciliation", statement="agrees")
                for words in (f"Statement closing balance at 2026-09-30: {closing}", f"statement less ledger: {less}.", "(they agree)",
                              f"- row 5, 2026-09-30, paid {less[1:]}, SERVICE CHARGE", f"matched to 3 ledger lines for Alder Joinery ({deposit})",
                              f"explain {less} of the difference; unexplained: {0:.{decimals(currency)}f}."):
                    self.assertIn(words, text)
                self.assertIn(apart, self.tool("bank_reconciliation", statement="apart"))

    def test_the_differences_of_several_accounts(self) -> None:
        bank = {"matched": 1, "statement_lines": 1, "statement_only": [], "ledger_only": [],
                "statement_only_total": 0.004, "ledger_only_total": 0.0}
        for currency, expected in (("KWD", (0.004, 0.008)), ("GBP", (0.0, 0.01))):
            with self.subTest(currency):
                figures = operations._bank_figures({"banks": {"A": bank | {"difference": 0.003}, "B": bank | {"difference": -0.001}}},
                                                   rounding(currency))
                self.assertEqual((figures["difference"], figures["statement_only_total"]), expected)


# --- cost centres --------------------------------------------------------------------------------------------------
PAYABLE = "2000,Accounts payable,Payable"
COSTS = (HEAD + posted("2026-08-05", "BILL-1", "5100,Subcontractors,Cost of sales", PAYABLE, "1250.504", "Steel", "Alder Steel")
         + posted("2026-08-20", "PAY-1", PAYABLE, BANK, "1000.001", "Part of BILL-1", "Alder Steel")
         + posted("2026-09-10", "RENT-1", "6100,Site rent,Expense", BANK, "400.253", "Site", "Alder Estates")
         + posted("2026-09-12", "ODD-1", "6400,Supplies,Expense", BANK, "50.003", "Paper", less="50.000"))


def budget_file(total: float) -> bytes:
    book = Workbook()
    for row in (["Code", "Item", "Budget"], ["5100", "Subcontractors", 3000.004], ["6100", "Site rent", 1000.001], [None, "Total", total]):
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


class ACostCentre(Workspace):
    def create(self, currency: str) -> dict[str, Any]:
        self.open(currency)
        up = self.upload(COSTS)
        cc = self.h.api("POST", f"{self.path}/cost-centres", json={
            "name": "Harbour site", "dataset_id": up["dataset"]["id"], "rules": {"include": [{"accounts": ["5100", "6100"]}]}})
        self.centre = f"{self.path}/cost-centres/{cc['id']}"
        return up

    def read_budget(self, total: float) -> dict[str, Any]:
        up = self.h.client.post(f"{self.path}/files/upload", files={"file": ("Budget.xlsx", budget_file(total))}).json()
        return self.h.api("POST", f"{self.centre}/budget/import", json={"file_id": up["file"]["id"]})

    def test_ledger_budget_report_and_assistant(self) -> None:
        for currency, cost, cash, unpaid, budget, unbalanced in (("KWD", 1650.757, 1400.254, 250.503, 4000.005, ["ODD-1"]),
                                                                 ("GBP", 1650.75, 1400.25, 250.5, 4000.0, [])):
            with self.subTest(currency):
                places = decimals(currency)
                self.assertEqual(self.create(currency)["unbalanced_entries"], unbalanced)
                self.assertIn(f"add up to the file's total in Sheet!C4 ({4000.005:,.{places}f})",
                              self.read_budget(4000.005)["check"])
                off = self.read_budget(4000.008)            # three fils more than its lines
                self.assertEqual([w.split(";")[0] for w in off["warnings"]], [] if currency == "GBP" else [
                    "The lines add up to 4,000.005 but the file's total in Sheet!C4 is 4,000.008"])
                report = self.h.api("GET", f"{self.centre}/report")
                self.assertEqual((report["totals"]["cost"], report["totals"]["budget"]), (cost, budget))
                self.assertEqual((report["cash"]["cash_paid"], report["cash"]["unpaid"]), (cash, unpaid))
                self.assertEqual(report["totals"]["used_pct"], 41.3)
                self.assertIn(f", {cost:,.{places}f}), applied", report["runout"]["method"])
                text = self.tool("cost_centre_report", cost_centre="Harbour site")
                self.assertIn(f"Cost {cost:,.{places}f}, revenue {0:.{places}f}", text)
                self.assertIn(f"Subcontractors | {3000.004:,.{places}f} | {1250.504 if places == 3 else 1250.5:,.{places}f}", text)
                self.assertIn(f"Harbour site | {cost:,.{places}f}", self.tool("list_cost_centres"))
                self.assertIn(f"6100 Site rent | {400.253 if places == 3 else 400.25:.{places}f}",
                              self.tool("cost_centre_lines", cost_centre="Harbour site"))

    def test_a_budget_typed_by_hand(self) -> None:
        for currency, amount, typed in (("KWD", 3000.007, True), ("GBP", 3000.0, False)):
            with self.subTest(currency):
                self.create(currency)
                first, second = self.read_budget(4000.005)["lines"]
                lines = [{k: b[k] for k in ("id", "label", "amount", "accounts")} for b in (first, second)]
                lines[0]["amount"] += 0.003
                got = self.h.api("PUT", f"{self.centre}/budget/lines", json={"lines": lines})["budget_lines"]
                self.assertEqual([got[0]["amount"], *("entered_by" in b["source"] for b in got)], [amount, typed, False])

    def test_another_currency_is_not_answered_from_the_cache(self) -> None:
        self.create("KWD")
        self.assertEqual(self.h.api("GET", f"{self.centre}/report")["totals"]["cost"], 1650.757)
        self.currency("GBP")
        self.assertEqual(self.h.api("GET", f"{self.centre}/report")["totals"]["cost"], 1650.76)

    def test_the_templates(self) -> None:
        for currency, money in (("KWD", "#,##0.000"), ("GBP", "#,##0.00")):
            with self.subTest(currency):
                self.open(currency)
                budget = self.sheet("/cost-centres/templates/budget", "Budget")
                ledger = self.sheet("/cost-centres/templates/ledger", "General ledger")
                self.assertEqual({x.number_format for x in (budget["C2"], budget["C13"], ledger["G2"], ledger["H2"])}, {money})


if __name__ == "__main__":
    unittest.main()
