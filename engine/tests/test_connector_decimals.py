"""What a sync or a push brings in is kept to the decimals of the workspace's currency.

One small set of books is answered in the form of each accounting system, by the router that stands in for the network,
and read in dinars and in pounds. A sale of 1,250.504 is paid into the bank, a rent of 400.253 is paid out of it, and
0.003 is owed for a bank charge. So the profit is 850.248 and the bank holds 850.251.

Every name and amount is invented.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import unittest
from datetime import date, timedelta
from typing import Any
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import httpx2 as httpx

from desk_engine.connectors import daftra
from desk_engine.connectors.accounting import (add_months, add_net_profit, debit_credit, gl_rows, month_start, sync_connection,
                                               workspace_places)
from desk_engine.connectors.odoo import OdooClient
from desk_engine.data import store
from desk_engine.db import dumps, loads, now

from .test_currency_decimals import Workspace
from .test_odoo_open import _match

FIRST = add_months(month_start(date.today()), -1)           # the last whole month: a sync reads the last 24
LAST = month_start(date.today()) - timedelta(days=1)
MONTH = FIRST.isoformat()[:7]
SALE_DAY, RENT_DAY, FEE_DAY = f"{MONTH}-05", f"{MONTH}-10", f"{MONTH}-20"

ACCOUNTS = {"1000": ("Bank account", "Bank"), "2100": ("Accrued charges", "Liability"), "4000": ("Sales", "Income"),
            "6100": ("Rent", "Expense"), "6900": ("Bank charges", "Expense")}
JOURNAL = [("S-1", SALE_DAY, "1000", 1250.504), ("S-1", SALE_DAY, "4000", -1250.504),
           ("R-1", RENT_DAY, "6100", 400.253), ("R-1", RENT_DAY, "1000", -400.253),
           ("F-1", FEE_DAY, "6900", 0.003), ("F-1", FEE_DAY, "2100", -0.003)]
INCOME, COSTS = {"4000": 1250.504}, {"6100": 400.253, "6900": 0.003}
ASSETS, LIABILITIES = {"1000": 850.251}, {"2100": 0.003}
TOTAL, PAID, OPEN = 1250.504, 850.251, 400.253              # of the one invoice, and of the one bill


def name(code: str) -> str:
    return ACCOUNTS[code][0]


def answer(body: Any) -> httpx.Response:
    return httpx.Response(200, json=body)


def asked(request: httpx.Request) -> tuple[str, dict[str, str]]:
    parts = urlsplit(str(request.url))
    return parts.path, {k: v[0] for k, v in parse_qs(parts.query).items()}


# --- the accounting systems ---------------------------------------------------------------------------------------
def quickbooks(request: httpx.Request) -> httpx.Response:
    path, query = asked(request)

    def row(*cells: Any) -> dict[str, Any]:
        return {"type": "Data", "ColData": [{"value": str(c)} for c in cells]}

    def section(title: str, rows: list[Any], group: str = "") -> dict[str, Any]:
        return {"type": "Section", "group": group, "Header": {"ColData": [{"value": title}]}, "Rows": {"Row": rows}}

    if path.endswith("ProfitAndLoss"):
        return answer({"Columns": {"Column": [{"ColType": "Account"}, {"ColType": "Money", "ColTitle": "Month", "MetaData": [
            {"Name": "StartDate", "Value": FIRST.isoformat()}]}]}, "Rows": {"Row": [
                section("Income", [row(name(a), v) for a, v in INCOME.items()], "Income"),
                section("Expenses", [row(name(a), v) for a, v in COSTS.items()], "Expenses")]}})
    if path.endswith("BalanceSheet"):
        return answer({"Columns": {"Column": [{"ColType": "Account"}, {"ColType": "Money"}]}, "Rows": {"Row": [
            section("Assets", [row(name(a), v) for a, v in ASSETS.items()]),
            section("Liabilities", [row(name(a), v) for a, v in LIABILITIES.items()])]}})
    if path.endswith("GeneralLedger"):
        lines = [x for x in JOURNAL if query["start_date"] <= x[1] <= query["end_date"]]
        keys = ("tx_date", "txn_type", "doc_num", "subt_nat_amount")
        return answer({"Columns": {"Column": [{"MetaData": [{"Name": "ColKey", "Value": k}]} for k in keys]}, "Rows": {"Row": [
            section(name(a), [row(d, "Journal", e, v) for e, d, x, v in lines if x == a]) for a in ACCOUNTS]}})
    kind = query["query"].split()[3]
    if kind == "Account":
        classes = {"Liability": "Other Current Liability"}
        return answer({"QueryResponse": {"Account": [{"Id": a, "AcctNum": a, "Name": n, "AccountType": classes.get(c, c)}
                                                     for a, (n, c) in ACCOUNTS.items()]}})
    return answer({"QueryResponse": {kind: [{"DocNumber": "D-1", "TxnDate": SALE_DAY, "TotalAmt": TOTAL, "Balance": OPEN}]}})


def xero(request: httpx.Request) -> httpx.Response:
    path, query = asked(request)

    def report(*sections: tuple[str, dict[str, float]]) -> httpx.Response:
        return answer({"Reports": [{"Rows": [{"RowType": "Header", "Cells": [{"Value": ""}, {"Value": f"{LAST:%d %b %Y}"}]}] + [
            {"RowType": "Section", "Title": title, "Rows": [
                {"RowType": "Row", "Cells": [{"Value": name(a)}, {"Value": str(v)}]} for a, v in rows.items()]}
            for title, rows in sections]}]})

    if path.endswith("ProfitAndLoss"):          # asked for twelve months at a time: the books are in the newest ones
        return report(("Income", INCOME), ("Less Operating Expenses", COSTS)) if query["fromDate"] >= FIRST.isoformat() else report()
    if path.endswith("BalanceSheet"):
        return report(("Bank", ASSETS), ("Current Liabilities", LIABILITIES))
    if path.endswith("Accounts"):
        types = {"Bank": "BANK", "Liability": "CURRLIAB", "Income": "REVENUE", "Expense": "EXPENSE"}
        return answer({"Accounts": [{"AccountID": f"id-{a}", "Type": types[c]} for a, (_, c) in ACCOUNTS.items()]})
    if path.endswith("Journals"):
        return answer({"Journals": [{"JournalNumber": n, "JournalDate": next(x[1] for x in JOURNAL if x[0] == e), "JournalLines": [
            {"AccountID": f"id-{a}", "AccountCode": a, "AccountName": name(a), "NetAmount": v} for x, _, a, v in JOURNAL if x == e]}
            for n, e in enumerate(dict.fromkeys(x[0] for x in JOURNAL), 1)]})
    return answer({"Invoices": [{"InvoiceNumber": "D-1", "Status": "AUTHORISED", "DateString": SALE_DAY, "Total": TOTAL,
                                 "AmountDue": OPEN}]})


def zoho(request: httpx.Request) -> httpx.Response:
    path, query = asked(request)

    def group(title: str, rows: dict[str, float]) -> dict[str, Any]:
        return {"name": title, "account_transactions": [{"name": name(a), "total": v} for a, v in rows.items()]}

    if path.endswith("profitandloss"):          # asked for month by month
        found = [group("Operating Income", INCOME), group("Operating Expense", COSTS)]
        return answer({"profit_and_loss": found if query["from_date"] == FIRST.isoformat() else []})
    if path.endswith("balancesheet"):
        return answer({"balance_sheet": [group("Assets", ASSETS), group("Liabilities", LIABILITIES)]})
    kind = path.rsplit("/", 1)[1]
    return answer({kind: [{f"{kind[:-1]}_number": "D-1", "date": SALE_DAY, "total": TOTAL, "balance": OPEN}]})


def daftra_api(request: httpx.Request) -> httpx.Response:
    path, _ = asked(request)

    def account(code: str, **values: Any) -> dict[str, Any]:
        return {"id": code, "code": code, "name": name(code), **values}

    if path.endswith("accounts_profit_accrual"):
        return answer({"data": {
            "columns": [{"key": "m", "year": FIRST.year, "month": FIRST.month}],
            "income": [account(a, multiplier=1, periods={"m": v}) for a, v in INCOME.items()],
            "expenses": [account(a, multiplier=-1, periods={"m": -v}) for a, v in COSTS.items()]}})
    if path.endswith("balance_sheet"):
        return answer({"data": {"groups": [
            {"key": "assets", "total": 1, "accounts": [account(a, value=v) for a, v in ASSETS.items()]},
            {"key": "liabilities", "total": -1, "accounts": [account(a, value=-v) for a, v in LIABILITIES.items()]}]}})
    if path.endswith("journal_accounts.json"):
        return answer({"data": [{"JournalAccount": account(a)} for a in ACCOUNTS]})
    if path.endswith("journals.json"):
        return answer({"data": [{"Journal": {"number": e, "date": d, "JournalTransaction": [
            {"journal_account_id": a, "debit": max(v, 0), "credit": max(-v, 0)}]}} for e, d, a, v in JOURNAL]})
    wrapper = "PurchaseOrder" if "purchase" in path else "Invoice"      # the open amount is left out, so it is worked out
    return answer({"data": [{wrapper: {"no": "D-1", "date": SALE_DAY, "summary_total": TOTAL, "summary_paid": PAID}}]})


def odoo(request: httpx.Request) -> httpx.Response:
    model, method = urlsplit(str(request.url)).path.split("/")[-2:]
    body = json.loads(request.content)
    lines = [x for x in ({"id": n, "date": d, "account_id": int(a), "balance": v, "move_name": e, "parent_state": "posted"}
                         for n, (e, d, a, v) in enumerate(JOURNAL)) if _match(x, body.get("domain", []))]
    if method == "formatted_read_group":
        return answer([{"account_id": [a, ""], "balance:sum": sum(x["balance"] for x in lines if x["account_id"] == a)}
                       for a in sorted({x["account_id"] for x in lines})])
    if model == "account.account":
        types = {"Bank": "asset_cash", "Liability": "liability_current", "Income": "income", "Expense": "expense"}
        return answer([{"id": int(a), "code": "", "name": n, "account_type": types[c]} for a, (n, c) in ACCOUNTS.items()])
    if model == "account.move.line":
        return answer([x | {"account_id": [x["account_id"], ""], "debit": max(x["balance"], 0), "credit": max(-x["balance"], 0)}
                       for x in lines])
    if model == "account.move":
        return answer([{"name": "D-1", "invoice_date": SALE_DAY, "amount_total": TOTAL, "amount_residual": OPEN,
                        "payment_state": "partial", "move_type": body["domain"][0][2][0]}])
    return answer([])


PUSHED: dict[str, dict[str, Any]] = {
    "profit-and-loss": {"lines": [{"period": FIRST.isoformat(), "section": s, "account": name(a), "amount": v}
                                  for s, rows in (("Income", INCOME), ("Expenses", COSTS)) for a, v in rows.items()]},
    "balance-sheet": {"lines": [{"as_of": LAST.isoformat(), "section": s, "account": name(a), "amount": v}
                                for s, rows in (("Assets", ASSETS), ("Liabilities", LIABILITIES)) for a, v in rows.items()]},
    "invoices": {"documents": [{"number": "D-1", "issue_date": SALE_DAY, "total": TOTAL, "balance": OPEN}]},
    "bills": {"documents": [{"number": "D-1", "issue_date": SALE_DAY, "total": TOTAL, "balance": OPEN}]}}


def journal_lines(journal: list[tuple[str, str, str, float]]) -> list[dict[str, Any]]:
    """Journal lines in the format of the Open Accounting Connector."""
    return [{"date": d, "entry": e, "account_code": a, "account": name(a), "account_class": ACCOUNTS[a][1],
             "debit": max(v, 0), "credit": max(-v, 0)} for e, d, a, v in journal]


SYSTEMS: dict[str, tuple[str, str, Any, dict[str, Any]]] = {
    "quickbooks": ("GET", "https://quickbooks.api.intuit.com/v3/company/77/", quickbooks, {"realm_id": "77"}),
    "xero": ("GET", "https://api.xero.com/api.xro/2.0/", xero, {"tenant_id": "T1"}),
    "zoho_books": ("GET", "https://www.zohoapis.com/books/v3/", zoho, {"organization_id": "5"}),
    "daftra": ("GET", "https://harbor-test.daftra.com/api2/", daftra_api, {"site": "harbor-test.daftra.com"}),
    "odoo": ("POST", "https://books.example.com/json/2/", odoo, {"base_url": "https://books.example.com", "api": "json2"})}
ERP = "https://erp.example.com"


class Connected(Workspace):
    """A workspace with one connection to an accounting system."""

    def connect(self, provider: str, config: dict[str, Any] | None = None) -> None:
        if config is None:
            method, address, handler, config = SYSTEMS[provider]
            self.h.router.add(method, address, handler)
        secret = self.h.engine.secrets.put("connection", {"api_key": "test-key", "tokens": {
            "access_token": "test-token", "expires_in": 3600, "obtained_at": 4102444800}}, workspace_id=self.ws)
        self.cid = f"cn_{provider}_{self.ws}"
        self.h.engine.db.insert("connections", {
            "id": self.cid, "workspace_id": self.ws, "provider": provider, "label": "Books", "status": "connected",
            "config": dumps(config), "secret_id": secret, "created_by": None, "created_at": now()})

    def pull(self) -> None:
        """A connection to an adapter that answers with ``PUSHED`` and with the lines of ``self.journal``."""
        self.journal = list(JOURNAL)

        def adapter(request: httpx.Request) -> httpx.Response:
            kind = asked(request)[0].rsplit("/", 1)[1]
            return answer({"lines": journal_lines(self.journal)} if kind == "journal-lines" else PUSHED[kind])

        self.h.router.add("GET", f"{ERP}/v1/", adapter)
        self.connect("custom", {"mode": "pull", "base_url": ERP})

    def sync(self) -> dict[str, Any]:
        connection = self.h.engine.db.one("SELECT * FROM connections WHERE id = ?", (self.cid,))
        return asyncio.run(sync_connection(self.h.engine, connection))

    def push_connection(self) -> None:
        self.journal = list(JOURNAL)
        made = self.h.api("POST", f"{self.path}/connections/custom", json={"label": "Books", "mode": "push"})
        self.cid, self.key = made["id"], made["ingest_key"]

    def push(self, kind: str, body: dict[str, Any]) -> None:
        self.h.api("POST", f"/api/ingest/v1/accounting/{kind}", json=body, headers={"authorization": f"Bearer {self.key}"})

    def dataset(self, title: str) -> dict[str, Any]:
        return store.find_dataset(self.h.engine, self.ws, f"Books · {title}")

    def rows(self, title: str) -> list[list[Any]]:
        return store.sample_rows(self.h.engine, self.ws, self.dataset(title)["id"])

    def ledger(self) -> dict[tuple[str, str], float]:
        """Debit less credit by day and account."""
        return {(r[0], r[4]): r[6] or -r[7] for r in self.rows("General ledger")}

    def statements(self) -> tuple[dict[str, float], dict[str, float]]:
        """The amounts of the profit and loss and of the balance sheet, by account; Daftra's come with the code."""
        return ({r[2].lstrip("0123456789 "): r[3] for r in self.rows("Profit and loss")},
                {r[3].lstrip("0123456789 "): r[4] for r in self.rows("Balance sheet")})


def ledger(sale: float, rent: float, fee: float | None) -> dict[tuple[str, str], float]:
    out = {(SALE_DAY, "Bank account"): sale, (SALE_DAY, "Sales"): -sale, (RENT_DAY, "Rent"): rent, (RENT_DAY, "Bank account"): -rent}
    return out if fee is None else out | {(FEE_DAY, "Bank charges"): fee, (FEE_DAY, "Accrued charges"): -fee}


DINARS, POUNDS = ledger(1250.504, 400.253, 0.003), ledger(1250.5, 400.25, 0.0)
SENT = ({"Sales": 1250.504, "Rent": 400.253, "Bank charges": 0.003}, {"Bank account": 850.251, "Accrued charges": 0.003})


class EveryConnector(Connected):
    def check(self, provider: str, currency: str, profit_and_loss: dict[str, float], balance_sheet: dict[str, float],
              lines: dict[tuple[str, str], float] | None, balance: float = OPEN) -> None:
        with self.subTest(provider=provider, currency=currency):
            self.open(currency)
            self.connect(provider)
            self.assertEqual(self.sync()["errors"], {})
            self.assertEqual(self.statements(), (profit_and_loss, balance_sheet))
            for title in ("Invoices", "Bills"):
                self.assertEqual([tuple(r[5:7]) for r in self.rows(title)], [(TOTAL, balance)])
            if lines is not None:
                self.assertEqual(self.ledger(), lines)
                ref = {"connection_id": self.cid, "provider": provider, "kind": "general_ledger"}
                self.assertEqual(self.dataset("General ledger")["source_ref"], ref | ({"places": 3} if currency == "KWD" else {}))
            self.assertNotIn("places", self.dataset("Profit and loss")["source_ref"])

    def test_the_reports_that_are_kept_as_they_are_sent(self) -> None:
        for provider in ("quickbooks", "xero", "zoho_books"):
            for currency, profit, lines in (("KWD", 850.248, DINARS), ("GBP", 850.25, POUNDS)):
                if provider == "quickbooks" and currency == "GBP":
                    lines = ledger(1250.5, 400.25, None)        # a line of less than a penny is left out, as before
                self.check(provider, currency, SENT[0] | {"Net profit": profit}, SENT[1], None if provider == "zoho_books" else lines)

    def test_daftra(self) -> None:
        self.check("daftra", "KWD", SENT[0] | {"Net profit": 850.248}, SENT[1], DINARS)
        self.check("daftra", "GBP", {"Sales": 1250.5, "Rent": 400.25, "Bank charges": 0.0, "Net profit": 850.25},
                   {"Bank account": 850.25, "Accrued charges": 0.0}, POUNDS, balance=400.25)

    def test_odoo_keeps_an_account_of_three_fils_and_leaves_it_out_in_pounds(self) -> None:
        unallocated = "Unallocated earnings (P&L to date)"
        self.check("odoo", "KWD", SENT[0] | {"Net profit": 850.248}, SENT[1] | {unallocated: 850.248}, DINARS)
        self.check("odoo", "GBP", {"Sales": 1250.5, "Rent": 400.25, "Net profit": 850.25},
                   {"Bank account": 850.25, unallocated: 850.25}, POUNDS)

    def test_odoo_keeps_a_profit_of_three_fils(self) -> None:
        for currency, expected in (("KWD", -0.003), ("GBP", None)):
            with self.subTest(currency), mock.patch(f"{__name__}.JOURNAL", JOURNAL[4:]):
                self.open(currency)
                self.connect("odoo")
                self.sync()
                self.assertEqual(self.statements()[1].get("Unallocated earnings (P&L to date)"), expected)

    def test_the_open_connector_both_ways(self) -> None:
        for currency, profit, lines in (("KWD", 850.248, DINARS), ("GBP", 850.25, POUNDS)):
            for way in ("pull", "push"):
                with self.subTest(currency=currency, way=way):
                    self.open(currency)
                    if way == "pull":
                        self.pull()
                        self.assertEqual(self.sync()["errors"], {})
                    else:
                        self.push_connection()
                        for kind, body in (PUSHED | {"journal-lines": {"lines": journal_lines(JOURNAL)}}).items():
                            self.push(kind, body)
                    self.assertEqual(self.statements(), (SENT[0] | {"Net profit": profit}, SENT[1]))
                    self.assertEqual(self.ledger(), lines)
                    for title in ("Invoices", "Bills"):
                        self.assertEqual([tuple(r[5:7]) for r in self.rows(title)], [(TOTAL, OPEN)])
                    ref = self.dataset("General ledger")["source_ref"]
                    self.assertEqual("pushed_at" in ref, way == "push")
                    ref.pop("pushed_at", None)
                    self.assertEqual(ref, {"connection_id": self.cid, "provider": "custom", "kind": "general_ledger"}
                                     | ({"places": 3} if currency == "KWD" else {}))


class TheRounding(Connected):
    def test_a_daftra_balance_goes_by_the_currency_of_the_document(self) -> None:
        for currency, places, expected in (("KWD", 2, 400.253), ("USD", 3, 400.25), (None, 3, 400.253), ("", 2, 400.25)):
            with self.subTest(currency=currency, places=places):
                found = daftra._doc({"currency_code": currency, "summary_total": TOTAL, "summary_paid": PAID}, "", places)
                self.assertEqual(found["balance"], expected)
        sent = daftra._doc({"currency_code": "USD", "summary_total": TOTAL, "summary_unpaid": OPEN}, "", 3)
        self.assertEqual(sent["balance"], OPEN)             # the one Daftra sends is not touched

    def test_two_decimals_when_nothing_is_said(self) -> None:
        self.assertEqual(debit_credit(-0.126), (0.0, 0.13))
        self.assertEqual(gl_rows([{"debit": 400.253}])[0][6:8], [400.25, 0.0])
        line = {"period": "2026-01-01", "section": "Income", "account": "Sales", "amount": 400.253}
        self.assertEqual(add_net_profit([line])[-1]["amount"], 400.25)
        self.assertEqual(OdooClient(self.h.engine, base_url="https://books.example.com", api_key="test-key").places, 2)

    def test_the_currencies_with_three(self) -> None:
        self.open("GBP")
        for code, places in (("KWD", 3), ("BHD", 3), ("JOD", 3), ("OMR", 3), ("GBP", 2), ("JPY", 2)):
            with self.subTest(code):
                self.currency(code)
                self.assertEqual(workspace_places(self.h.engine, self.ws), places)


class FromTheSyncToTheClose(Connected):
    def test_the_fils_of_a_sync_reach_the_statements_and_the_bank(self) -> None:
        for currency, sales, rent, bank in (("KWD", 1250.504, 400.253, 850.251), ("GBP", 1250.5, 400.25, 850.25)):
            with self.subTest(currency):
                self.open(currency)
                self.connect("odoo")
                did = self.sync()["datasets"]["general_ledger"]
                page = self.h.api("GET", f"{self.path}/overview/statements?month={MONTH}&periods=1")
                lines = {x["measure"]: x["values"][-1] for x in page["profit_and_loss"]["lines"]}
                sheet = {r["measure"]: r["values"][-1] for s in page["balance_sheet"]["sections"] for r in s["rows"]}
                self.assertEqual((lines["revenue"], sheet["cash"]), (sales, bank))

                run = self.h.api("POST", f"{self.path}/close", json={"month": MONTH, "dataset_id": did})["id"]
                statement = (f"Date,Description,Amount,Balance\n{SALE_DAY},JUNIPER STUDIO,1250.504,1250.504\n"
                             f"{RENT_DAY},ALDER ESTATES,-400.253,850.251\n")
                found = self.h.api("POST", f"{self.path}/close/{run}/statement", files={"file": ("bank.csv", statement.encode())})["bank"]
                self.assertEqual((found["matched"], found["closing_balance"], found["difference"]), (2, bank, 0.0))
                self.assertEqual((found["statement_only"], found["ledger_only"]), ([], []))
                posted = next(r for r in self.rows("General ledger") if r[0] == RENT_DAY and r[4] == "Bank account")
                self.assertEqual(posted[7], rent)


class TheAssistant(Connected):
    def test_reports_and_invoices(self) -> None:
        for currency, sales, rent, fee, bank, owed, balance, total in (
                ("KWD", "1,250.504", "400.253", "Bank charges | 0.003", "850.251", "0.003", "400.253", "1,250.504"),
                ("GBP", "1,250.50", "400.25", None, "850.25", None, "400.25", "1,250.50")):
            with self.subTest(currency):
                self.open(currency)
                self.connect("odoo")
                period = {"report": "profit_and_loss", "start_date": FIRST.isoformat(), "end_date": LAST.isoformat()}
                for by_month in (False, True):
                    text = self.tool("accounting_report", **period, by_month=by_month)
                    self.assertIn(f"Income | Sales | {sales}\n", text)
                    self.assertIn(f"Expenses | Rent | {rent}", text)
                    self.assertEqual("Bank charges" in text, fee is not None)
                    self.assertIn(fee or "", text)
                text = self.tool("accounting_report", report="balance_sheet")
                self.assertIn(f"Assets {bank}", text.splitlines()[0])
                self.assertIn(f"Bank account | {bank}", text)
                self.assertEqual(f"Liabilities {owed}" in text.splitlines()[0], owed is not None)
                text = self.tool("list_invoices", kind="receivable")
                self.assertIn(f"1 documents, balance {balance} (", text)
                self.assertIn(f"| {balance} |", text)


RENT_UP = [(e, d, a, v + (0.003 if v > 0 else -0.003) if e == "R-1" else v) for e, d, a, v in JOURNAL]
REPAIR = [("B-1", f"{MONTH}-25", "6100", 75.5), ("B-1", f"{MONTH}-25", "1000", -75.5)]


class ClosedMonths(Connected):
    """A month closed on a ledger that was saved with two decimals, when the next one comes with three; and the reverse."""

    def each_way(self, currency: str) -> Any:
        for way in ("pull", "push"):
            with self.subTest(way=way):
                self.open(currency)
                (self.pull if way == "pull" else self.push_connection)()
                self.way = way
                self.send()
                yield way

    def send(self, journal: list[tuple[str, str, str, float]] | None = None) -> None:
        self.journal = self.journal if journal is None else journal
        if self.way == "pull":
            self.sync()
        else:
            self.push("journal-lines", {"lines": journal_lines(self.journal)})

    def close_month(self) -> None:
        self.run = self.h.api("POST", f"{self.path}/close", json={"month": MONTH, "dataset_id": self.dataset("General ledger")["id"]})["id"]
        self.h.api("POST", f"{self.path}/close/{self.run}/status", json={"status": "closed"})
        self.h.api("POST", f"{self.path}/webhooks", json={"direction": "out", "name": "ERP", "events": ["close"],
                                                          "url": "https://erp.example.com/hooks/desk"})

    def notices(self) -> list[dict[str, Any]]:
        """What the close says, newest first; the audit log and the webhook have as many."""
        found = (self.h.api("GET", f"{self.path}/close/{self.run}").get("ledger_changes") or {}).get("imports", [])
        db = self.h.engine.db
        audited = db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'close.ledger_changed' AND workspace_id = ?", (self.ws,))
        told = db.scalar("SELECT COUNT(*) FROM webhook_deliveries WHERE event = 'close.ledger_changed' AND workspace_id = ?", (self.ws,))
        self.assertEqual((audited, told), (len(found), len(found)))
        return found

    def places(self) -> int | None:
        return self.dataset("General ledger")["source_ref"].get("places")

    def saved_before(self) -> Any:
        """A ledger in dinars as it was saved before this: two decimals, and nothing in its ``source_ref`` about them."""
        for way in self.each_way("GBP"):
            self.currency("KWD")
            self.assertEqual((self.ledger(), self.places()), (POUNDS, None))
            self.close_month()
            yield way

    def test_the_third_decimal_alone_is_no_change(self) -> None:
        for _ in self.saved_before():
            self.send()
            self.assertEqual((self.ledger(), self.places(), self.notices()), (DINARS, 3, []))
            self.send(RENT_UP)                              # from then on three fils are a change
            self.assertEqual([(x["changed"], x["added"], x["profit"], x["cash"]) for x in self.notices()], [(1, 0, -0.003, -0.003)])

    def test_an_entry_that_came_with_the_third_decimal_is_told_by_itself(self) -> None:
        for _ in self.saved_before():
            self.send(JOURNAL + REPAIR)
            found = self.notices()
            self.assertEqual([(x["added"], x["changed"], x["removed"], x["profit"]) for x in found], [(1, 0, 0, -75.5)])
            self.assertEqual([e["entry"] for e in found[0]["entries"]], ["B-1"])
            self.send(RENT_UP + REPAIR)
            found = self.notices()
            self.assertEqual(len(found), 2)
            self.assertEqual([(e["entry"], e["change"], e["profit"]) for e in found[0]["entries"]], [("R-1", "changed", -0.003)])

    def test_from_dinars_to_pounds(self) -> None:
        for _ in self.each_way("KWD"):
            self.assertEqual(self.places(), 3)
            self.close_month()
            self.currency("GBP")
            self.send()
            self.assertEqual((self.ledger(), self.places(), self.notices()), (POUNDS, None, []))
            self.send(JOURNAL + REPAIR)
            self.assertEqual([(x["added"], x["changed"], x["profit"]) for x in self.notices()], [(1, 0, -75.5)])

    def test_a_replacement_that_fails_leaves_the_lines_and_what_is_said_of_them(self) -> None:
        for _ in self.saved_before():
            before = self.dataset("General ledger")
            with mock.patch("desk_engine.data.store._insert_rows", side_effect=RuntimeError("disk")), contextlib.suppress(RuntimeError):
                self.send()
            self.assertEqual((self.dataset("General ledger"), self.ledger(), self.notices()), (before, POUNDS, []))
            self.send()                                     # still known to have two decimals, so still no change
            self.assertEqual((self.ledger(), self.places(), self.notices()), (DINARS, 3, []))

    def test_a_line_with_both_sides_and_one_of_less_than_a_cent(self) -> None:
        def sent(places: int) -> list[list[Any]]:
            lines = journal_lines(JOURNAL) + [{"date": RENT_DAY, "entry": "N-1", "account": "Rent", "account_class": "Expense",
                                               "debit": 400.256, "credit": 100.002}]
            rows = gl_rows(lines, places)
            return rows if places == 3 else [r for r in rows if r[6] or r[7]]       # as QuickBooks leaves the last out

        for before, after in ((2, 3), (3, 2)):
            with self.subTest(before=before):
                self.open("KWD")
                self.pull()
                self.sync()
                did, columns = self.dataset("General ledger")["id"], self.dataset("General ledger")["columns"]
                refs = {2: {"kind": "general_ledger"}, 3: {"kind": "general_ledger", "places": 3}}
                store.replace_rows(self.h.engine, self.ws, did, columns, sent(before), source_ref=refs[before])
                self.close_month()
                store.replace_rows(self.h.engine, self.ws, did, columns, sent(after), source_ref=refs[after])
                self.assertEqual(self.notices(), [])

    def test_a_ledger_file_is_compared_as_before(self) -> None:
        self.open("KWD")
        text = "Date,Entry,Type,Account code,Account,Account class,Debit,Credit,Description,Party,Cost centre tags\n"
        lines = "".join(f"{d},{e},,{a},{name(a)},{ACCOUNTS[a][1]},{max(v, 0):.3f},{max(-v, 0):.3f},,,\n" for e, d, a, v in JOURNAL)
        did = self.upload(text + lines)["dataset"]["id"]
        ref = loads(self.h.engine.db.scalar("SELECT source_ref FROM datasets WHERE id = ?", (did,)), {})
        self.assertEqual(ref, {"filename": "gl.csv", "sheet": ref["sheet"], "kind": "general_ledger"})
        run = self.h.api("POST", f"{self.path}/close", json={"month": MONTH, "dataset_id": did})["id"]
        self.h.api("POST", f"{self.path}/close/{run}/status", json={"status": "closed"})
        found = self.upload(text + lines.replace("400.253", "400.256"), dataset_id=did)["closed_months"]
        self.assertEqual([(x["changed"], x["profit"]) for x in found], [(1, -0.003)])


if __name__ == "__main__":
    unittest.main()
