"""A tab per account. The inputs are text so the corpus can also check each tab on its own."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import unittest
from datetime import date
from pathlib import Path

from openpyxl import Workbook, load_workbook

from desk_engine.agent import close_tools
from desk_engine.agent.tools import ToolContext
from desk_engine.close import statement
from desk_engine.connectors.accounting import GL_COLUMNS

from .helpers import Harness

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "statements" / "example"
TABS = {"Main": 100, "Reserve": 250, "Operations": 400}


def save(book: Workbook) -> bytes:
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def workbook() -> bytes:
    book = Workbook()
    book.active.title = "Summary"
    book.active.append(["Account", "Total"])
    for name, amount in TABS.items():
        book.active.append([name, amount - 5])
        sheet = book.create_sheet(name)
        path = FIXTURES / f"workbook-{name.lower()}" / "statement.csv"
        for row in csv.reader(path.read_text(encoding="utf-8").splitlines()):
            sheet.append(row)
        if name == "Reserve":
            # An exact "Amount" heading would win over the real debit and credit columns.
            for n, (label, total) in enumerate([("Row Labels", "Amount"), ("Sales", 900), ("Fees", 300),
                                                ("Grand Total", 1200)], start=1):
                sheet.cell(n, 7, label)
                sheet.cell(n, 8, total)
    return save(book)


def ledger() -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.append([col["name"] for col in GL_COLUMNS])
    for n, (name, amount) in enumerate(TABS.items()):
        row = [date(2026, 9, 8), f"Deposit-{n}", "Journal"]
        sheet.append([*row, str(1000 + n), name, "Bank", amount, None, "Deposit", None, None])
        sheet.append([*row, "4000", "Sales", "Income", None, amount, "Deposit", None, None])
    return save(book)


class StatementSheets(unittest.TestCase):
    def test_blank_columns_inside_a_statement_and_an_adjacent_pivot(self) -> None:
        book = Workbook()
        book.active.title = "Savings"
        book.active.append(["Date", None, "Description", "Amount"])
        book.active.append(["2026-09-08", None, "Deposit", 30])
        book.active.append(["2026-09-09", None, "Supplies", -2])
        book.create_sheet("Empty")
        sheet = book.create_sheet("Current")
        sheet.append(["Date", "Description", "Debit", "Credit", "Row Labels", "Amount"])
        sheet.append(["2026-09-08", "Deposit", None, 80, "Sales", 900])
        sheet.append(["2026-09-09", "Supplies", 20, None, "Grand Total", 900])
        sheet = book.create_sheet("Expenses")
        sheet.append(["Date", "Sum of Amount", None, "Date", "Description", "Amount"])
        sheet.append(["2026-09-08", 500, None, "2026-09-09", "Supplies", -10])
        sheet = book.create_sheet("Payroll")
        sheet.append(["Row Labels", "Amount", "Date", "Description", "Debit", "Credit"])
        sheet.append(["Sales", 700, "2026-09-08", "Payroll", 60, None])
        parts, skipped = statement.read_statements(save(book), "accounts.xlsx")
        self.assertEqual(skipped, ["Empty"])
        self.assertEqual({s["sheet"]: [line["amount"] for line in s["lines"]] for s in parts},
                         {"Savings": [30, -2], "Current": [80, -20], "Expenses": [-10], "Payroll": [-60]})

    def test_a_spacer_before_the_balance_does_not_split_a_single_statement(self) -> None:
        book = Workbook()
        book.active.append(["Date", "Description", "Amount", None, "Balance"])
        book.active.append(["2026-09-08", "Deposit", 80, None, 180])
        first = statement.read_statement(save(book), "single.xlsx")
        self.assertEqual(first["closing"]["amount"], 180)

    def test_read_all_accounts_but_not_the_summary_or_the_pivot(self) -> None:
        contents = workbook()
        statements, skipped = statement.read_statements(contents, "accounts.xlsx")
        self.assertEqual(skipped, ["Summary"])
        self.assertEqual([s["sheet"] for s in statements], list(TABS))
        self.assertEqual(statement.read_statement(contents, "accounts.xlsx"), statements[0])
        for part in statements:
            folder = FIXTURES / f"workbook-{part['sheet'].lower()}"
            expected = json.loads((folder / "expected.json").read_text(encoding="utf-8"))["expect"]
            self.assertEqual(len(part["lines"]), expected["lines"])
            self.assertEqual(sum(line["amount"] for line in part["lines"]), expected["total"])
            self.assertEqual(part["closing"], expected["closing"])
            self.assertEqual(part["unread"]["count"], 0)

    def _upload(self, data: bytes) -> tuple[Harness, str, dict[str, str], dict]:
        h = Harness()
        self.addCleanup(h.close)
        base = f"/api/w/{h.setup_workspace(with_model=False)}"
        up = h.api("POST", f"{base}/cost-centres/ledger/upload", files={"file": ("books.xlsx", ledger())})
        view = h.api("POST", f"{base}/close", json={"month": "2026-09", "dataset_id": up["dataset"]["id"]})
        url = f"{base}/close/{view['id']}"
        accounts = {a["name"]: a["key"] for a in view["cash_accounts"]}
        view = h.api("POST", url + "/statement", files={"file": ("accounts.xlsx", data)})
        return h, url, accounts, view

    def test_oversight_and_assistant_cover_each_bank(self) -> None:
        h, url, accounts, _ = self._upload(workbook())
        for name, balance in [("Main", 96), ("Reserve", 244), ("Operations", 395)]:
            h.api("PUT", url + "/statement", json={
                "sheet": name, "account_key": accounts[name], "closing_balance": balance})
        overview = h.api("GET", f"/api/w/{h.ws}/oversight")
        month = overview["reconciliation"][0]
        unmatched = overview["unmatched"]
        for row in (month, unmatched):
            self.assertEqual((row["matched"], row["statement_lines"], row["unexplained"]), (3, 6, 2))
        self.assertEqual((month["statement_only"], month["ledger_only"]), (3, 0))
        self.assertEqual(unmatched["statement_only_total"], -15)
        self.assertCountEqual([s["sheet"] for s in unmatched["statement_only"]], TABS)
        ctx = ToolContext(h.engine, {"id": h.ws}, "u")
        text = asyncio.run(close_tools._status(ctx, {})).text
        self.assertEqual(text.count("1 of 2 statement lines matched"), 3)
        for difference in ("1.00", "-1.00", "0.00"):
            self.assertIn(f"unexplained difference {difference}.", text)

    def test_excluded_fees_stay_out_of_the_journal_and_readiness(self) -> None:
        h, url, accounts, _ = self._upload(workbook())
        for name in TABS:
            view = h.api("PUT", url + "/statement", json={"sheet": name, "account_key": accounts[name]})
        for item in view["items"]:
            if item["kind"] == "bank_fee":
                h.api("PATCH", f"{url}/items/{item['id']}", json={"status": "approved"})
        view = h.api("PUT", url + "/statement", json={"sheet": "Main", "excluded": True})
        self.assertEqual(view["journal"], {"entries": 2, "total": 10})
        self.assertEqual(sum(t["bank"] is not None for t in view["statement_tabs"]), 2)
        h.api("PUT", url + "/statement", json={"sheet": "Main", "account_key": accounts["Main"]}, expect=422)
        h.api("PUT", url + "/statement", json={"sheet": "Main", "excluded": False})
        view = h.api("PUT", url + "/statement", json={"sheet": "Main", "account_key": accounts["Main"]})
        self.assertEqual(view["journal"], {"entries": 3, "total": 15})

    def test_leave_another_month_out_and_release_its_account(self) -> None:
        book = Workbook()
        book.remove(book.active)
        for month, name in ((8, "August"), (9, "September")):
            sheet = book.create_sheet(name)
            sheet.append(["Date", "Description", "Amount", "Balance"])
            sheet.append([date(2026, month, 8), "Deposit", 100, 100])
        h, url, accounts, _ = self._upload(save(book))
        path = url + "/statement"
        h.api("PUT", path, json={"sheet": "August", "account_key": accounts["Main"]})
        current = {"sheet": "September", "account_key": accounts["Main"]}
        h.api("PUT", path, json=current, expect=422)
        h.api("PUT", path, json=current | {"excluded": True}, expect=422)
        h.api("PUT", path, json={"sheet": "August", "excluded": True})
        view = h.api("PUT", path, json=current)
        check = next(c for c in view["readiness"]["checks"] if c["key"] == "bank")
        self.assertEqual((check["status"], check["data"]["total"]), ("ok", 1))
        august = view["statement_tabs"][0]
        self.assertTrue(august["excluded"])
        self.assertIsNone(august["bank"])
        self.assertIsNone(august["account_key"])
        month = h.api("GET", f"/api/w/{h.ws}/oversight")["reconciliation"][0]
        self.assertEqual((month["matched"], month["statement_lines"], month["unexplained"]), (1, 1, 0))
        pack = load_workbook(io.BytesIO(h.client.get(url + "/pack.xlsx").content))
        self.assertEqual([n for n in pack.sheetnames if n.startswith("Bank")], ["Bank reconciliation"])
        self.assertIn("September", pack["Bank reconciliation"]["B2"].value)
        h.api("PUT", path, json={"sheet": "September", "excluded": True}, expect=422)
        h.api("PUT", path, json={"sheet": "August", "excluded": "false"}, expect=422)
        view = h.api("PUT", path, json={"sheet": "August", "excluded": False})
        check = next(c for c in view["readiness"]["checks"] if c["key"] == "bank")
        self.assertEqual((check["status"], check["data"]["unassigned"]), ("todo", 1))
        h.api("PUT", path, json={"sheet": "August", "account_key": accounts["Main"]}, expect=422)
        month = h.api("GET", f"/api/w/{h.ws}/oversight")["reconciliation"][0]
        self.assertIsNone(month["unexplained"])

    def test_close_keeps_each_sheet_with_its_own_account_and_balance(self) -> None:
        h, url, accounts, view = self._upload(workbook())
        self.assertEqual(view["skipped_sheets"], ["Summary"])
        self.assertEqual([s["sheet"] for s in view["statement_tabs"]], list(TABS))
        self.assertTrue(all(s["bank"] is None for s in view["statement_tabs"]))
        self.assertEqual(next(c["status"] for c in view["readiness"]["checks"] if c["key"] == "bank"), "todo")
        h.api("PUT", url + "/statement", json={"account_key": accounts["Main"]}, expect=422)
        h.api("PUT", url + "/statement", json={"sheet": "Main", "account_key": "missing"}, expect=422)
        for name in TABS:
            h.api("PUT", url + "/statement", json={"sheet": name, "account_key": accounts[name]})
        h.api("PUT", url + "/statement", json={"sheet": "Main", "account_key": accounts["Reserve"]}, expect=422)
        h.api("PUT", url + "/statement", json={"sheet": "Summary"}, expect=422)
        view = h.api("GET", url)
        for tab in view["statement_tabs"]:
            bank = tab["bank"]
            self.assertEqual(bank["account"]["key"], accounts[tab["sheet"]])
            self.assertEqual((bank["matched"], bank["difference"]), (1, 0))
        fees = [i["data"] for i in view["items"] if i["kind"] == "bank_fee"]
        self.assertCountEqual([fee["sheet"] for fee in fees], TABS)
        pack = load_workbook(io.BytesIO(h.client.get(url + "/pack.xlsx").content))
        sheets = [pack[name] for name in pack.sheetnames if name.startswith("Bank")]
        self.assertEqual(len(sheets), 3)
        for name, ws in zip(TABS, sheets):
            self.assertIn(f"accounts.xlsx / {name}", ws["B2"].value)

        # Differences on separate accounts must never cancel each other out.
        for item in view["items"]:
            if item["kind"] == "bank_fee":
                h.api("PATCH", f"{url}/items/{item['id']}", json={"status": "rejected", "note": "Review separately"})
        for name, balance in [("Main", 96), ("Reserve", 244)]:
            view = h.api("PUT", url + "/statement", json={
                "sheet": name, "account_key": accounts[name], "closing_balance": balance})
        self.assertEqual([t["bank"]["difference"] for t in view["statement_tabs"]], [1, -1, 0])
        check = next(c for c in view["readiness"]["checks"] if c["key"] == "bank")
        self.assertEqual((check["status"], check["data"]["issues"]), ("warn", 2))

        # Replacing the workbook with one account keeps the old single-statement contract.
        book = load_workbook(io.BytesIO(workbook()))
        del book["Reserve"], book["Operations"]
        view = h.api("POST", url + "/statement", files={"file": ("main.xlsx", save(book))},
                     data={"account_key": accounts["Main"]})
        self.assertEqual(view["statement_tabs"], [])
        self.assertEqual(view["skipped_sheets"], ["Summary"])
        self.assertEqual(view["statement"]["sheet"], "Main")
        self.assertEqual(view["bank"]["difference"], 0)
        h.api("PUT", url + "/statement", json={"sheet": "Reserve"}, expect=422)
        h.api("PUT", url + "/statement", json={"excluded": True}, expect=422)
