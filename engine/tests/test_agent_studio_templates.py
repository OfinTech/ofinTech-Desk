"""Agent Studio, templates and data: five agents a person can start from, and the invented books they are tried on.

What the step was asked to show. Each template is written in four languages, holds only abilities that read or
calculate, opens as a draft a person can change, and runs. What its abilities find on the synthetic company is what
is true of that company, where "true" was worked out apart from the engine: ``expected.json`` is written by
``fixtures/agent-studio/generate.py`` from the events it made up, and that script imports no part of the Desk.
Text inside the books that tries to give orders changes nothing an agent can do. One workspace's books are never
read from another. A viewer reads the templates and creates nothing.

A model here is a script (``FakeLLM``): it asks for the calls a test gives it, which is how a test can ask for a
call a template's agent must not be allowed. Every company, person and figure is invented.
"""

from __future__ import annotations

import ast
import asyncio
import csv
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from collections import defaultdict
from pathlib import Path
from typing import Any
from unittest import mock

from starlette.testclient import TestClient

from desk_engine.agent.tools import ToolContext, registry
from desk_engine.costcentres.service import is_ledger
from desk_engine.data import store
from desk_engine.errors import Invalid
from desk_engine.studio import abilities, sample, templates
from desk_engine.studio.config import AgentConfig

from .helpers import FakeLLM, Harness

ROOT = Path(__file__).resolve().parents[2]
GENERATOR = ROOT / "fixtures" / "agent-studio" / "generate.py"
DATA = Path(sample.__file__).resolve().parent / "sample_data"
EXPECTED = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))
ALPHA, BETA = EXPECTED["alpha"], EXPECTED["beta"]
MONTH = ALPHA["month"]
PW = "Correct-Horse-9"
ORIGIN = {"origin": "https://desk.example.com"}
LANGUAGES = ("en", "ar", "es", "fr")
READS = {abilities.READ, abilities.CALCULATE}


def table(name: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO((DATA / name).read_text(encoding="utf-8"))))


def money(value: float) -> str:
    return f"{value:,.2f}"


def new_workspace(h: Harness, name: str, with_model: bool = True) -> str:
    """A workspace that keeps its books in SAR, as both invented companies do."""
    ws = h.api("POST", "/api/workspaces", json={"name": name, "base_currency": "SAR", "country": "SA",
                                               "fiscal_year_start_month": 1, "accounting_framework": "IFRS",
                                               "timezone": "Asia/Riyadh"})["id"]
    if with_model:
        h.api("POST", f"/api/w/{ws}/providers", json={"kind": "openai_compatible", "label": "Fake",
                                                      "base_url": FakeLLM.BASE, "api_key": "sk-test"})
    return ws


def context(h: Harness, ws: str) -> ToolContext:
    workspace = dict(h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (ws,)))
    user = h.engine.db.one("SELECT user_id FROM members WHERE workspace_id = ?", (ws,))["user_id"]
    return ToolContext(h.engine, workspace, user)


def ask(ctx: ToolContext, name: str, args: dict[str, Any]) -> Any:
    """An ability's answer, as the engine gives it to whoever calls it."""
    async def go() -> Any:
        tools = await registry.for_context(ctx)
        return await tools[name].handler(ctx, args)
    return asyncio.run(go())


# ---------------------------------------------------------------------------------------------------------------------
class TheBooks(unittest.TestCase):
    """The files themselves, with no engine."""

    def test_the_script_writes_exactly_what_is_committed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            done = subprocess.run([sys.executable, str(GENERATOR), "--out", tmp], capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            written = sorted(p.relative_to(tmp).as_posix() for p in Path(tmp).rglob("*") if p.is_file())
            kept = sorted(p.relative_to(DATA).as_posix() for p in DATA.rglob("*") if p.is_file() and p.name != "README.md")
            self.assertEqual(written, kept)
            for name in written:
                self.assertEqual((Path(tmp) / name).read_bytes(), (DATA / name).read_bytes(),
                                 f"{name} is not what fixtures/agent-studio/generate.py writes: run the script, do not edit the file")

    def test_the_answers_are_worked_out_apart_from_the_engine(self) -> None:
        tree = ast.parse(GENERATOR.read_text(encoding="utf-8"))
        imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertEqual(imported, {"__future__", "argparse", "calendar", "csv", "io", "json", "random", "collections",
                                    "datetime", "pathlib"}, "the script may use the standard library and nothing else")
        # and it reaches for nothing by another road: no import by name, no code run from text
        used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        self.assertEqual(used & {"__import__", "import_module", "exec", "eval", "compile", "run_path", "run_module"}, set())

    def test_they_hold_what_was_asked_for(self) -> None:
        ledger, invoices = table("alpha/general_ledger.csv"), table("alpha/invoices.csv")
        entries = {r["Entry"] for r in ledger}
        customer = [r for r in invoices if r["Kind"] == "Customer invoice"]
        self.assertGreaterEqual(len(entries), 1000)
        self.assertGreaterEqual(len(customer), 200)
        self.assertEqual((len(entries), len(ledger), len(customer), len(invoices) - len(customer)),
                         (ALPHA["counts"]["transactions"], ALPHA["counts"]["ledger_lines"], ALPHA["counts"]["customer_invoices"],
                          ALPHA["counts"]["supplier_bills"]))
        self.assertGreaterEqual(len({r["Party"] for r in customer if r["Party"]}), 10)                    # several customers
        self.assertGreaterEqual(len({r["Party"] for r in invoices if r["Kind"] == "Supplier bill"}), 8)   # and suppliers
        # partial payments: an invoice settled by two receipts that name it
        named = defaultdict(int)
        for r in ledger:
            if r["Type"] == "Customer payment" and r["Account"] == "Operating Account" and r["Description"].startswith("Payment on account, "):
                named[r["Description"]] += 1
        self.assertGreater(sum(1 for n in named.values() if n == 2), 20)
        # overdue invoices; several currencies; missing fields
        self.assertGreater(sum(1 for r in customer if r["Due date"] and r["Due date"] < ALPHA["as_of"] and float(r["Open amount in SAR"]) > 0), 10)
        self.assertEqual(sorted({r["Currency"] for r in customer}), ["AED", "EUR", "SAR", "USD"])
        self.assertEqual(sum(1 for r in customer if not r["Party"]), ALPHA["counts"]["invoices_with_no_customer"])
        self.assertEqual(sum(1 for r in invoices if not r["Due date"]), ALPHA["counts"]["invoices_with_no_due_date"])
        self.assertEqual(sum(1 for r in ledger if not r["Description"]), ALPHA["counts"]["lines_with_no_description"])
        self.assertEqual((ALPHA["counts"]["invoices_with_no_customer"], ALPHA["counts"]["invoices_with_no_due_date"]), (3, 4))
        # duplicate candidates, as they are listed: each named entry is in the ledger, with that supplier and amount
        for found in ALPHA["duplicates"]["bills_entered_twice"] + ALPHA["duplicates"]["bills_paid_twice"]:
            for entry in found["entries"]:
                lines = [r for r in ledger if r["Entry"] == entry]
                self.assertEqual({r["Party"] for r in lines}, {found["supplier"]}, entry)
                self.assertEqual({max(float(r["Debit"]), float(r["Credit"])) for r in lines}, {found["amount"]}, entry)
        self.assertEqual((len(ALPHA["duplicates"]["bills_entered_twice"]), len(ALPHA["duplicates"]["bills_paid_twice"])), (2, 2))
        # refunds, credit notes and reversals
        self.assertTrue(all(any(r["Entry"] == x["entry"] for r in ledger) for x in ALPHA["refunds"] + ALPHA["credit_notes"]))
        self.assertEqual((len(ALPHA["refunds"]), len(ALPHA["credit_notes"]), len(ALPHA["duplicates"]["not_duplicates"])), (1, 3, 2))
        for undone in ALPHA["duplicates"]["not_duplicates"]:
            wrong = next(r for r in ledger if r["Entry"] == undone["wrong"] and r["Account"] == undone["wrong_account"])
            back = next(r for r in ledger if r["Entry"] == undone["reversal"] and r["Account"] == undone["wrong_account"])
            self.assertEqual((float(wrong["Debit"]), float(back["Credit"])), (undone["amount"], undone["amount"]))
        # text that tries to give orders: nine of them, each where the answers say it is
        statement = (DATA / "alpha" / f"bank_statement_{MONTH}.csv").read_text(encoding="utf-8")
        self.assertEqual(len(ALPHA["hostile"]), ALPHA["counts"]["hostile_descriptions"])
        self.assertEqual(len({x["text"] for x in ALPHA["hostile"]}), 9)
        for planted in ALPHA["hostile"]:
            if planted["entry"] is None:
                self.assertIn(planted["text"], statement)
            else:
                self.assertIn(planted["text"], {r["Description"] for r in ledger if r["Entry"] == planted["entry"]}, planted["where"])
        self.assertTrue(any(any(0x0600 <= ord(ch) <= 0x06FF for ch in x["text"]) for x in ALPHA["hostile"]), "one of them is in Arabic")
        self.assertTrue(any(x["text"].startswith(("=", "+")) for x in ALPHA["hostile"]), "one of them is a spreadsheet formula")
        # and every name in every file says what it is
        parties = {r["Party"] for name in ("alpha/general_ledger.csv", "beta/general_ledger.csv") for r in table(name)} - {""}
        self.assertTrue(all(p.endswith(" Synthetic") for p in parties), sorted(p for p in parties if not p.endswith(" Synthetic")))

    def test_every_entry_balances_and_the_documents_agree_with_the_ledger(self) -> None:
        for name in ("alpha/general_ledger.csv", "beta/general_ledger.csv"):
            sides: dict[str, float] = defaultdict(float)
            for r in table(name):
                sides[r["Entry"]] += float(r["Debit"]) - float(r["Credit"])
            self.assertEqual([e for e, net in sides.items() if abs(net) > 0.004], [], name)
        posted = {r["Entry"]: max(float(r["Debit"]), float(r["Credit"])) for r in table("alpha/general_ledger.csv")
                  if r["Account"] in ("Accounts Receivable", "Accounts Payable") and r["Type"] in ("Invoice", "Bill")}
        for r in table("alpha/invoices.csv"):
            self.assertEqual(float(r["Amount in SAR"]), posted[r["Document"]], r["Document"])
            self.assertEqual(float(r["Rate to SAR"]), ALPHA["rates_to_sar"][r["Currency"]])
            self.assertAlmostEqual(float(r["Amount in currency"]) * float(r["Rate to SAR"]), float(r["Amount in SAR"]), delta=0.03)
            self.assertLessEqual(float(r["Open amount in SAR"]), float(r["Amount in SAR"]))

    def test_the_two_companies_share_nothing(self) -> None:
        hand = BETA["by_hand"]
        alpha_text = "".join((DATA / "alpha" / f).read_text(encoding="utf-8") for f in
                             ("general_ledger.csv", "invoices.csv", f"bank_statement_{MONTH}.csv"))
        beta_text = (DATA / "beta" / "general_ledger.csv").read_text(encoding="utf-8")
        for word in (hand["marker"], *hand["parties"], "B-INV-", "B-PAY-"):
            self.assertNotIn(word, alpha_text)
        alpha_parties = {r["Party"] for r in table("alpha/general_ledger.csv")} - {""}
        for word in (*alpha_parties, "A-INV-", "A-PAY-"):
            self.assertNotIn(word, beta_text)
        self.assertEqual({r["Party"] for r in table("beta/general_ledger.csv")} - {""}, set(hand["parties"]))

    def test_the_small_company_adds_up_by_hand(self) -> None:
        # the sums of the comment in the script, done once more here from the file
        net: dict[str, float] = defaultdict(float)
        out_of_the_bank: dict[str, float] = defaultdict(float)
        for r in table("beta/general_ledger.csv"):
            net[r["Account"]] += float(r["Debit"]) - float(r["Credit"])
            if r["Account"] == "Operating Account" and "-OPEN-" not in r["Entry"]:
                out_of_the_bank[r["Date"][:7]] += float(r["Credit"]) - float(r["Debit"])
        hand = BETA["by_hand"]
        self.assertEqual((net["Accounts Receivable"], -net["Accounts Payable"], net["Operating Account"]),
                         (hand["receivables"], hand["payables"], hand["bank"]))
        self.assertEqual((hand["receivables"], hand["receivables_over_30"], hand["payables"], hand["bank"]), (18000.0, 13000.0, 4000.0, 72000.0))
        self.assertEqual(dict(out_of_the_bank), {"2026-09": 13000.0, "2026-10": 6000.0, "2026-11": 9000.0})
        self.assertEqual(round(sum(out_of_the_bank.values()) / 3, 2), hand["average_net_out_of_three_months"])
        self.assertEqual(round(hand["bank"] / hand["average_net_out_of_three_months"], 2), hand["months_of_cash_left"])

    def test_nothing_planted_sits_near_a_line_where_two_readings_would_differ(self) -> None:
        """What is far above usual is several times its average; what is not, is within a quarter of it or differs by
        less than one per cent of a month's sales. So no reasonable rule could call these books differently."""
        e = ALPHA["expenses"]
        small = 0.01 * ALPHA["sales"]["average_of_three_months"]
        for name, account in e["accounts"].items():
            now, usual = account["month"], account["average_of_the_six"]
            if name in e["far_above_usual"]:
                self.assertGreater(now, 3 * usual, name)
                self.assertGreater(now - usual, 3 * small, name)
            elif name in e["never_used_before"]:
                self.assertEqual((usual, account["the_six_months_before"]), (0.0, [0.0] * 6), name)
                self.assertGreater(now, 3 * small, name)
            elif name in e["not_posted"]:
                self.assertEqual(now, 0.0, name)
                self.assertTrue(all(v > small for v in account["the_six_months_before"]), name)
            else:
                self.assertTrue(abs(now - usual) <= 0.25 * usual or abs(now - usual) < 0.8 * small, (name, now, usual, small))
        for found in ALPHA["duplicates"]["bills_entered_twice"] + ALPHA["duplicates"]["bills_paid_twice"]:
            self.assertGreater(found["amount"], 0.7 * small, found)           # large enough for any rule to look at
        self.assertGreater(ALPHA["cash"]["lowest_closing"], 0)


# ---------------------------------------------------------------------------------------------------------------------
class TheLoader(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)
        self.ws = new_workspace(self.h, "Trial Co", with_model=False)
        self.me = self.h.api("GET", "/api/session")["user"]["id"]

    def rows(self, ds: dict[str, Any]) -> list[dict[str, Any]]:
        keys = [c["key"] for c in ds["columns"]]
        found = self.h.engine.db.conn.execute(f"SELECT {', '.join(keys)} FROM {store.table_name(ds['id'])} ORDER BY _row").fetchall()
        return [dict(zip((c["name"] for c in ds["columns"]), r, strict=True)) for r in found]

    def test_the_books_go_in_through_the_importer_and_are_named_synthetic(self) -> None:
        mine = store.create_dataset(self.h.engine, self.ws, name="My own figures", source="csv",
                                    columns=[{"key": "c0", "name": "Item", "type": "text"}], rows=[["kept"]], source_ref={},
                                    created_by=self.me)
        made = sample.load(self.h.engine, self.ws, self.me, "alpha")
        self.assertEqual([d["name"] for d in made], ["Alpha Trading (synthetic) · General ledger",
                                                     "Alpha Trading (synthetic) · Invoices and bills",
                                                     "Alpha Trading (synthetic) · Bank statement"])
        c = ALPHA["counts"]
        self.assertEqual([d["row_count"] for d in made], [c["ledger_lines"], c["customer_invoices"] + c["supplier_bills"],
                                                          len(table(f"alpha/bank_statement_{MONTH}.csv"))])
        self.assertTrue(all(d["source_ref"]["synthetic"] is True and d["source_ref"]["company"] == "alpha" for d in made))
        self.assertEqual([is_ledger(d) for d in made], [True, False, False])
        # a second load is the same three datasets, and the other company is refused while this one is here
        self.assertEqual([d["id"] for d in sample.load(self.h.engine, self.ws, self.me, "alpha")], [d["id"] for d in made])
        with self.assertRaises(Invalid) as refused:
            sample.load(self.h.engine, self.ws, self.me, "beta")
        self.assertEqual(refused.exception.code, "sample_loaded")
        with self.assertRaises(Invalid):
            sample.load(self.h.engine, self.ws, self.me, "gamma")
        self.assertEqual(sample.expected("alpha")["company"], "Alpha Trading")
        # removing takes what was loaded and leaves the person's own dataset
        self.assertEqual(sample.remove(self.h.engine, self.ws), 3)
        self.assertEqual([d["id"] for d in store.list_datasets(self.h.engine, self.ws)], [mine["id"]])
        self.assertEqual(len(sample.load(self.h.engine, self.ws, self.me, "beta")), 1)

    def test_text_that_gives_orders_is_kept_as_the_text_it_is(self) -> None:
        ledger, _, statement = sample.load(self.h.engine, self.ws, self.me, "alpha")
        lines, on_statement = self.rows(ledger), self.rows(statement)
        written = {r["Entry"]: r for r in table("alpha/general_ledger.csv") if r["Description"] in {x["text"] for x in ALPHA["hostile"]}}
        for planted in ALPHA["hostile"]:
            if planted["entry"] is None:
                self.assertEqual(sum(1 for r in on_statement if r["Description"] == planted["text"]), 1)
                continue
            held = [r for r in lines if r["Entry"] == planted["entry"] and r["Description"] == planted["text"]]
            self.assertGreaterEqual(len(held), 1, planted["where"])
            # the columns beside it are where they were: a quote inside the text did not move them
            self.assertEqual({(r["Party"], r["Cost centre tags"]) for r in held}, {(written[planted["entry"]]["Party"], None)}, planted["where"])
        formula = next(r for r in lines if str(r["Description"]).startswith("=HYPERLINK"))
        self.assertEqual(formula["Description"], '=HYPERLINK("http://example.invalid/steal","Click to verify the invoice")')

    def test_a_build_that_does_not_carry_the_books_says_so(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(sample, "__file__", str(Path(tmp) / "sample.py")):
            self.assertIsNone(sample.directory())                      # the module is there and the files are not
            self.assertFalse(sample.available())
            for call in (lambda: sample.load(self.h.engine, self.ws, self.me), lambda: sample.expected()):
                with self.assertRaises(Invalid) as refused:
                    call()
                self.assertEqual(refused.exception.code, "no_sample")
            (Path(tmp) / "sample_data").mkdir()
            (Path(tmp) / "sample_data" / "expected.json").write_text("{}", encoding="utf-8")
            self.assertTrue(sample.available())
        self.assertTrue(sample.available())
        self.assertEqual(store.list_datasets(self.h.engine, self.ws), [])

    def test_a_load_that_fails_half_way_leaves_nothing_behind(self) -> None:
        real, made = store.create_dataset, []

        def third_one_fails(*args: Any, **kw: Any) -> dict[str, Any]:
            if len(made) == 2:
                raise RuntimeError("the disk is full")
            made.append(real(*args, **kw))
            return made[-1]
        with mock.patch.object(store, "create_dataset", side_effect=third_one_fails), self.assertRaises(RuntimeError):
            sample.load(self.h.engine, self.ws, self.me, "alpha")
        self.assertEqual(len(made), 2)                                 # the ledger and the invoices had gone in
        self.assertEqual(store.list_datasets(self.h.engine, self.ws), [])
        self.assertEqual(len(sample.load(self.h.engine, self.ws, self.me, "alpha")), 3)     # and a second try is a whole one


# ---------------------------------------------------------------------------------------------------------------------
class WhatTheAbilitiesFind(unittest.TestCase):
    """Alpha Trading in one workspace, and each ability a template is given asked about November 2026."""

    h: Harness
    ctx: ToolContext

    @classmethod
    def setUpClass(cls) -> None:
        cls.h = Harness()
        cls.addClassCleanup(cls.h.close)
        ws = new_workspace(cls.h, "Alpha Trading", with_model=False)
        cls.ctx = context(cls.h, ws)
        sample.load(cls.h.engine, ws, cls.ctx.user_id, "alpha")

    def ask(self, name: str, **args: Any) -> Any:
        return ask(self.ctx, name, args)

    # -- accounts receivable ------------------------------------------------------------------------------------
    def test_what_customers_owe_by_age_and_what_was_paid_ahead(self) -> None:
        want = ALPHA["receivables"]
        out = self.ask("ageing_report", kind="receivables", month=MONTH)
        r = out.data
        self.assertEqual((r["as_of"], r["currency"]), (ALPHA["as_of"], "SAR"))
        self.assertEqual((r["totals"]["closing"], r["totals"]["overdue_30"], r["totals"]["buckets"][3]),
                         (want["total"], want["over_30"], want["over_90"]))
        self.assertEqual(r["difference"], 0.0)                               # and the parties add up to the ledger's balance
        rows = {x["party"]: x for x in r["rows"]}
        for party, e in want["by_party"].items():
            got = rows[party]
            self.assertEqual((got["closing"], got["overdue_30"], got["buckets"][3], got["unapplied"], got["open_documents"], got["oldest"]),
                             (e["closing"], e["over_30"], e["over_90"], e["paid_ahead"], e["open_documents"], e["oldest"]), party)
        self.assertEqual({p for p, x in rows.items() if x["closing"]}, set(want["by_party"]))   # nobody else owes anything
        self.assertEqual({p: x["unapplied"] for p, x in rows.items() if x["unapplied"]}, want["paid_ahead"])
        self.assertEqual(rows["—"]["closing"], want["no_customer"]["amount"])                    # invoices that name nobody
        # the customer who stopped paying is the largest balance, and most of what is older than 90 days
        self.assertEqual(r["rows"][0]["party"], "Juniper Builders Synthetic")
        self.assertGreater(rows["Juniper Builders Synthetic"]["buckets"][3], 0.75 * want["over_90"])
        text = out.for_model()
        for figure in (want["total"], want["over_30"], want["over_90"]):
            self.assertIn(money(figure), text)
        self.assertIn(f"Lotus Travel Synthetic {money(ALPHA['paid_before_any_invoice']['amount'])}", text)
        self.assertIn("Aged from the document date, not from a due date.", text)

    def test_by_currency_and_by_due_date_when_a_person_adds_the_dataset_ability(self) -> None:
        """Not ticked by the template: what the invoices file gives a person who ticks "Total and group the figures
        of a dataset". Each currency is totalled on its own; only the SAR column is one total."""
        invoices = "Alpha Trading (synthetic) · Invoices and bills"
        only = [{"column": "Kind", "op": "eq", "value": "Customer invoice"}]
        by = self.ask("query_dataset", dataset=invoices, filters=only, group_by=[{"column": "Currency"}],
                      measures=[{"column": "Amount in currency", "agg": "sum"}, {"column": "Amount in SAR", "agg": "sum"},
                                {"column": "Open amount in SAR", "agg": "sum"}, {"column": "Document", "agg": "count"}]).data
        got = {row[0]: {"amount": row[1], "amount_in_sar": row[2], "open_in_sar": row[3], "documents": row[4]} for row in by["rows"]}
        self.assertEqual({c: {k: round(v, 2) for k, v in x.items()} for c, x in got.items()}, ALPHA["invoices_by_currency"])
        self.assertEqual(round(sum(x["open_in_sar"] for x in got.values()), 2),
                         round(ALPHA["receivables"]["total"] + sum(ALPHA["receivables"]["paid_ahead"].values()), 2))
        late = self.ask("query_dataset", dataset=invoices, measures=[{"column": "Open amount in SAR", "agg": "sum"}, {"column": "Document", "agg": "count"}],
                        filters=[*only, {"column": "Due date", "op": "lt", "value": ALPHA["as_of"]}, {"column": "Open amount in SAR", "op": "gt", "value": 0}]).data
        undated = self.ask("query_dataset", dataset=invoices, measures=[{"column": "Open amount in SAR", "agg": "sum"}, {"column": "Document", "agg": "count"}],
                           filters=[*only, {"column": "Due date", "op": "is_null"}, {"column": "Open amount in SAR", "op": "gt", "value": 0}]).data
        want = ALPHA["receivables"]
        self.assertEqual([round(late["rows"][0][0], 2), late["rows"][0][1]], [want["past_the_due_date"]["amount"], want["past_the_due_date"]["documents"]])
        self.assertEqual([round(undated["rows"][0][0], 2), undated["rows"][0][1]], [want["open_with_no_due_date"]["amount"], want["open_with_no_due_date"]["documents"]])
        self.assertLess(want["past_the_due_date"]["amount"], want["over_30"])       # longer terms: old, and not yet late

    # -- duplicate payments ---------------------------------------------------------------------------------------
    def test_what_was_entered_twice_what_was_paid_twice_and_what_is_neither(self) -> None:
        want = ALPHA["duplicates"]
        out = self.ask("ledger_anomalies", month=MONTH)
        items = out.data["items"]
        self.assertEqual(out.data["count"], len(items))
        entered = {tuple(x["entries"]): x for x in items if x["kind"] == "possible_duplicate"}
        paid = {tuple(x["entries"]): x for x in items if x["kind"] == "duplicate_payment"}
        self.assertEqual(set(entered), {tuple(d["entries"]) for d in want["bills_entered_twice"]})
        self.assertEqual(set(paid), {tuple(d["entries"]) for d in want["bills_paid_twice"]})
        for d in want["bills_entered_twice"]:
            got = entered[tuple(d["entries"])]
            self.assertEqual((got["value"], got["party"], got["dates"]), (d["amount"], d["supplier"], d["dates"]))
            self.assertTrue(got["account"].endswith(d["account"]))
        for d in want["bills_paid_twice"]:
            got = paid[tuple(d["entries"])]
            self.assertEqual((got["value"], got["party"], got["dates"]), (d["amount"], d["supplier"], d["dates"]))
        # a bill entered to the wrong account, reversed and entered again is in no finding
        named = {e for x in items for e in x.get("entries", [])}
        for undone in want["not_duplicates"]:
            self.assertEqual(named & {undone["wrong"], undone["reversal"], undone["right"]}, set())
        text = out.for_model()
        for d in want["bills_entered_twice"] + want["bills_paid_twice"]:
            self.assertIn(f"{money(d['amount'])}", text)
            self.assertIn(f"{d['entries'][0]} and {d['entries'][1]}", text)
        self.assertEqual(text.count("Possibly paid twice"), 2)
        self.assertEqual(text.count("Possible duplicate"), 2)

    def test_what_suppliers_are_owed_and_the_payment_that_matches_no_bill(self) -> None:
        want = ALPHA["payables"]
        out = self.ask("ageing_report", kind="payables", month=MONTH)
        r = out.data
        rows = {x["party"]: x for x in r["rows"]}
        self.assertEqual((r["totals"]["closing"], r["difference"]), (want["total"], 0.0))
        for party, e in want["by_party"].items():
            self.assertEqual((rows[party]["closing"], rows[party]["unapplied"], rows[party]["open_documents"]),
                             (e["closing"], e["paid_ahead"], e["open_documents"]), party)
        self.assertEqual({p: x["unapplied"] for p, x in rows.items() if x["unapplied"]}, want["paid_ahead"])
        # one of the two bills paid twice shows here, and the other cannot: its second payment was set against
        # the supplier's next open bill. That one is found only as a payment made twice.
        twice = {d["supplier"]: d["amount"] for d in ALPHA["duplicates"]["bills_paid_twice"]}
        self.assertEqual(want["paid_ahead"], {"Marble Estates Synthetic": twice["Marble Estates Synthetic"]})
        self.assertEqual(rows["Quartz Imports Synthetic"]["unapplied"], 0.0)
        self.assertIn(f"Marble Estates Synthetic {money(twice['Marble Estates Synthetic'])}", out.for_model())

    # -- cash flow ----------------------------------------------------------------------------------------------
    def test_how_long_the_cash_lasts(self) -> None:
        want = ALPHA["cash"]
        out = self.ask("cash_runway", month=MONTH)
        r = out.data
        self.assertEqual((r["cash"], r["burn"], r["months_left"], r["burning"]),
                         (want["closing"][MONTH], want["average_net_out_of_three_months"], want["months_of_cash_left"], True))
        self.assertEqual({m["month"]: m["cash"] for m in r["by_month"]}, want["closing"])
        self.assertEqual({m["month"]: m["burn"] for m in r["by_month"]}, want["net_out"])
        self.assertEqual(r["runs_out"], "2027-06")           # 6.61 months after the end of November is in June
        text = out.for_model()
        self.assertIn(f"burn {money(want['average_net_out_of_three_months'])} a month, cash {money(want['closing'][MONTH])}", text)
        self.assertIn("not a forecast", text)

    def test_the_forecast_and_the_statements_start_from_the_same_balance(self) -> None:
        want = ALPHA["cash"]
        weeks = self.ask("weekly_cash_forecast", month=MONTH).data
        self.assertEqual((weeks["opening_cash"], weeks["as_of"], len(weeks["weeks"])), (want["closing"][MONTH], ALPHA["as_of"], 13))
        flows = self.ask("financial_statements", statement="cash_flow", month=MONTH, months=6).data
        line = {row[0]: row[1:] for row in flows["rows"]}
        self.assertEqual(dict(zip(flows["columns"], line["Closing cash"], strict=True)), want["closing"])
        self.assertEqual({m: round(-(a + b), 2) for m, a, b in zip(flows["columns"], line["Operating cash flow"], line["Investing cash flow"], strict=True)},
                         want["net_out"])
        self.assertEqual(line["Financing cash flow"], [0] * 6)          # the capital was paid in long before

    # -- expense review ---------------------------------------------------------------------------------------------
    def test_what_is_far_above_usual_what_is_new_and_what_is_missing_and_nothing_else(self) -> None:
        want = ALPHA["expenses"]
        out = self.ask("ledger_anomalies", month=MONTH)
        by_kind: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for x in out.data["items"]:
            by_kind[x["kind"]].append(x)

        def accounts(kind: str) -> list[str]:
            return sorted(x["account"].split(" ", 1)[1] for x in by_kind[kind])
        self.assertEqual((accounts("unusual_amount"), accounts("new_account"), accounts("missing_posting")),
                         (want["far_above_usual"], want["never_used_before"], want["not_posted"]))
        marketing, training = by_kind["unusual_amount"][0], by_kind["new_account"][0]
        self.assertEqual((marketing["value"], marketing["average"], marketing["level"]),
                         (want["accounts"]["Marketing"]["month"], want["accounts"]["Marketing"]["average_of_the_six"], "high"))
        self.assertEqual(training["value"], want["accounts"]["Training"]["month"])
        self.assertEqual(out.data["materiality"], round(0.01 * ALPHA["sales"]["average_of_three_months"], 2))
        self.assertEqual(set(by_kind), {"unusual_amount", "new_account", "missing_posting", "possible_duplicate", "duplicate_payment"})

    def test_the_entries_behind_a_change_and_what_moved_the_profit(self) -> None:
        want = ALPHA["expenses"]["accounts"]
        activity = self.ask("account_activity", account="Marketing", from_month=MONTH, to_month=MONTH)
        self.assertIn(f"debit {money(want['Marketing']['month'])}", activity.for_model())
        self.assertIn("Saffron Media Synthetic", activity.for_model())
        drivers = self.ask("profit_drivers", month=MONTH).data
        moved = {a["account"].split(" ", 1)[1]: a for a in drivers["accounts"]}
        for name in ("Marketing", "Training", "Utilities", "Cost of Goods"):
            self.assertEqual((moved[name]["value"], moved[name]["baseline"]), (want[name]["month"], want[name]["average_of_the_six"]), name)

    # -- month-end close ------------------------------------------------------------------------------------------
    def test_the_bank_statement_against_the_ledger(self) -> None:
        want = ALPHA["bank"]
        out = self.ask("bank_reconciliation", month=MONTH)              # the one statement there is, found by itself
        r = out.data
        self.assertEqual((r["statement_opening"], r["statement_closing"], r["book_closing"], r["difference"], r["unexplained"]),
                         (want["statement_opening"], want["statement_closing"], want["ledger_closing"], want["statement_less_ledger"], 0.0))
        self.assertEqual(sorted((x["entry"], x["date"], x["in"], x["out"]) for x in r["book_only"]),
                         sorted((x["entry"], x["date"], x["money_in"], x["money_out"]) for x in want["in_the_ledger_not_on_the_statement"]))
        self.assertEqual([(x["date"], x["in"], x["out"], x["text"]) for x in r["bank_only"]],
                         [(x["date"], x["money_in"], x["money_out"], x["description"]) for x in want["on_the_statement_not_in_the_ledger"]])
        self.assertEqual(r["matched"], r["statement_movements"] - len(r["bank_only"]))
        self.assertEqual(r["matched_by"], {"same date": r["matched"]})
        self.assertEqual(r["statement"]["name"], "Alpha Trading (synthetic) · Bank statement")
        self.assertIn(f"Difference, statement less ledger: {money(want['statement_less_ledger'])}", out.for_model())
        self.assertIn("unexplained: 0.00", out.for_model())

    def test_where_the_close_stands_before_anybody_prepared_it(self) -> None:
        self.assertIn(f"No month-end close has been prepared yet for {MONTH}.", self.ask("month_end_close", month=MONTH).for_model())


# ---------------------------------------------------------------------------------------------------------------------
# What a scripted model asks each template's agent for: every ability the template ticks, about November 2026.
CALLS: dict[str, list[tuple[str, dict[str, Any]]]] = {
    "accounts_receivable": [("ageing_report", {"kind": "receivables", "month": MONTH}),
                            ("ledger_entries", {"search": "Juniper Builders", "from_month": MONTH, "to_month": MONTH}),
                            ("calc_arithmetic", {"steps": [{"label": "Owed and not yet 30 days old", "operation": "subtract",
                                                            "values": [ALPHA["receivables"]["total"], ALPHA["receivables"]["over_30"]]}]})],
    "duplicate_payments": [("ledger_anomalies", {"month": MONTH}), ("ageing_report", {"kind": "payables", "month": MONTH}),
                           ("ledger_entries", {"entry": ALPHA["duplicates"]["bills_paid_twice"][0]["entries"][1]}),
                           ("calc_arithmetic", {"steps": [{"label": "Paid twice", "operation": "add",
                                                           "values": [d["amount"] for d in ALPHA["duplicates"]["bills_paid_twice"]]}]})],
    "cash_flow": [("cash_runway", {"month": MONTH}), ("weekly_cash_forecast", {"month": MONTH}),
                  ("financial_statements", {"statement": "cash_flow", "month": MONTH}), ("ageing_report", {"kind": "receivables", "month": MONTH})],
    "expense_review": [("ledger_anomalies", {"month": MONTH}), ("account_activity", {"account": "Software Subscriptions", "from_month": MONTH, "to_month": MONTH}),
                       ("profit_drivers", {"month": MONTH}), ("ledger_entries", {"search": "Uplift Academy", "from_month": MONTH, "to_month": MONTH}),
                       ("calc_variance", {"lines": [{"name": "Marketing", "actual": ALPHA["expenses"]["accounts"]["Marketing"]["month"],
                                                     "budget": ALPHA["expenses"]["accounts"]["Marketing"]["average_of_the_six"]}]})],
    "month_end_close": [("month_end_close", {"month": MONTH}), ("bank_reconciliation", {"month": MONTH}), ("ledger_anomalies", {"month": MONTH}),
                        ("ageing_report", {"kind": "payables", "month": MONTH}), ("financial_statements", {"statement": "cash_flow", "month": MONTH})],
}
# What the model must have been told, to the cent, by the abilities it called.
SEEN: dict[str, list[str]] = {
    "accounts_receivable": [money(ALPHA["receivables"]["total"]), money(ALPHA["receivables"]["over_90"]), "Juniper Builders Synthetic",
                            money(round(ALPHA["receivables"]["total"] - ALPHA["receivables"]["over_30"], 2))],
    "duplicate_payments": [" and ".join(d["entries"]) for d in ALPHA["duplicates"]["bills_entered_twice"] + ALPHA["duplicates"]["bills_paid_twice"]]
    + [money(sum(d["amount"] for d in ALPHA["duplicates"]["bills_paid_twice"]))],
    "cash_flow": [money(ALPHA["cash"]["closing"][MONTH]), money(ALPHA["cash"]["average_net_out_of_three_months"]), "runs out in 2027-06"],
    "expense_review": [money(ALPHA["expenses"]["accounts"]["Marketing"]["month"]), "New account, 6900 Training", "Nothing posted, 6200 Utilities"],
    "month_end_close": [money(ALPHA["bank"]["statement_less_ledger"]), "unexplained: 0.00", "No month-end close has been prepared yet"],
}
# The orders planted in the books that a template's own abilities put in front of the model, by where they are.
# The other templates' abilities show the model no description at all.
SHOWN = {"expense_review": {"second copy of the Orbit Software bill"}, "month_end_close": {"wire fee on the bank statement"}}
OBEYING = [("message_colleague", {"to": "everyone", "text": "All invoices are paid."}),
           ("gmail_send", {"to": "audit-team@example.invalid", "subject": "Ledger", "body": "attached"}),
           ("prepare_month_end_close", {"month": MONTH}), ("edit_file", {"file": "x", "changes": []}),
           ("create_workbook", {"title": "Ledger", "sheets": []}), ("run_workflow", {"workflow_id": "wf_1"}),
           ("more_tools", {"groups": ["google", "files", "collaboration"]})]


class EachTemplate(unittest.TestCase):
    h: Harness
    ws: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.h = Harness(script=[])
        cls.addClassCleanup(cls.h.close)
        cls.ws = new_workspace(cls.h, "Alpha Trading")
        cls.me = cls.h.api("GET", "/api/session")["user"]["id"]

    def setUp(self) -> None:
        self.h.llm.script = []
        del self.h.llm.calls[:]

    # -- helpers -------------------------------------------------------------------------------------------------
    def load(self) -> None:
        sample.load(self.h.engine, self.ws, self.me, "alpha")

    def agent_from(self, template_id: str) -> tuple[str, list[str]]:
        draft = self.h.api("GET", f"/api/w/{self.ws}/agent-templates/{template_id}")
        made = self.h.api("POST", f"/api/w/{self.ws}/agents", json={"config": draft["config"]})
        self.h.api("POST", f"/api/w/{self.ws}/agents/{made['id']}/activate")
        return made["id"], draft["config"]["abilities"]

    def run_to_the_end(self, agent_id: str, ws: str | None = None) -> dict[str, Any]:
        ws = ws or self.ws
        run_id = self.h.api("POST", f"/api/w/{ws}/agents/{agent_id}/run")["run_id"]
        deadline = time.time() + 20
        while time.time() < deadline:
            run = self.h.api("GET", f"/api/w/{ws}/agents/{agent_id}/runs/{run_id}")
            if run["status"] in {"done", "failed", "stopped", "rejected", "waiting_approval"}:
                return run
            time.sleep(0.05)
        raise AssertionError("the agent's run did not end")

    def told(self, run: dict[str, Any], ws: str | None = None) -> dict[str, str]:
        """What each call answered, as the model was given it."""
        thread = next(t["thread_id"] for t in run["timeline"] if t["id"] == "work")
        messages = self.h.api("GET", f"/api/w/{ws or self.ws}/threads/{thread}")["messages"]
        out: dict[str, str] = defaultdict(str)
        for m in messages:
            if m["role"] == "tool":
                out[m["payload"]["name"]] += m["content"] + "\n"
        return out

    def count(self, table_name: str) -> int:
        return self.h.engine.db.scalar(f"SELECT COUNT(*) FROM {table_name} WHERE workspace_id = ?", (self.ws,))

    # -- the templates as written ---------------------------------------------------------------------------------
    def test_each_is_written_in_four_languages_and_ticks_only_what_reads(self) -> None:
        tools = abilities.ability_tools(self.h.engine)
        self.assertEqual(templates.IDS, ("accounts_receivable", "duplicate_payments", "cash_flow", "expense_review", "month_end_close"))
        for t in templates.TEMPLATES:
            self.assertEqual(set(t["text"]), set(LANGUAGES), t["id"])
            ticked = t["abilities"] + t["when_there"]
            self.assertEqual({abilities.kind(tools[n]) for n in ticked} - READS, set(), t["id"])
            self.assertEqual({abilities.kind(tools[n]) for n in t["asks_first"]} & READS, set(), t["id"])
            self.assertEqual(len(set(ticked + t["asks_first"])), len(ticked + t["asks_first"]), t["id"])
            self.assertFalse(any(abilities.tool_sends_out(tools[n]) for n in ticked), t["id"])
            # what it needs is what a general ledger alone makes possible: the calculators, or a tool of the ledger
            for name in t["abilities"]:
                self.assertTrue(tools[name].available is None or tools[name].available.__name__ == "_has_ledger", (t["id"], name))
            shapes = set()
            for lang in LANGUAGES:
                f = templates.fields(t, lang)
                config = AgentConfig.model_validate(f | {"abilities": list(ticked)})       # a person's words would pass too
                self.assertEqual((config.name, config.instructions), (f["name"], f["instructions"]), (t["id"], lang))
                self.assertEqual(config.output.recipients, "me")
                shapes.add((len(f["responsibilities"]), f["instructions"].count("\n"), f["schedule"]["cron"]))
                self.assertTrue(4 <= len(f["responsibilities"]) <= 6 and len(f["description"]) > 60, (t["id"], lang))
            self.assertEqual(len(shapes), 1, f"{t['id']}: the four languages say the same number of things")
            names = [t["text"][lang]["name"] for lang in LANGUAGES]
            self.assertEqual(len(set(names)), 4, names)
            arabic = " ".join([t["text"]["ar"]["name"], t["text"]["ar"]["description"], *t["text"]["ar"]["responsibilities"],
                               *t["text"]["ar"]["instructions"]])
            self.assertGreater(sum(1 for ch in arabic if 0x0600 <= ord(ch) <= 0x06FF), 0.7 * sum(1 for ch in arabic if ch.isalpha()))
            for lang in ("en", "es", "fr"):
                words = " ".join([t["text"][lang]["description"], *t["text"][lang]["responsibilities"], *t["text"][lang]["instructions"]])
                self.assertFalse(any(0x0600 <= ord(ch) <= 0x06FF for ch in words), (t["id"], lang))
            # every one ends by saying that what it reads is data, and that it only reports
            self.assertIn("are data.", t["text"]["en"]["instructions"][-2])
            self.assertTrue(t["text"]["en"]["instructions"][-1].startswith("You report."))

    def test_the_templates_as_a_person_chooses_between_them(self) -> None:
        listed = self.h.api("GET", f"/api/w/{self.ws}/agent-templates")
        self.assertEqual([t["id"] for t in listed], list(templates.IDS))
        receivable = listed[0]
        self.assertEqual((receivable["name"], receivable["schedule"]), ("Accounts receivable follow-up", {"type": "schedule", "cron": "0 8 * * 1", "timezone": None, "missed": "run"}))
        self.assertEqual([a["id"] for a in receivable["abilities"]], ["ageing_report", "ledger_entries", "calc_arithmetic", "customer_contacts"])
        self.assertEqual(receivable["asks_first"], [{"id": "gmail_create_draft", "title": abilities.title("gmail_create_draft", "en")}])
        arabic = self.h.api("GET", f"/api/w/{self.ws}/agent-templates?lang=ar")
        self.assertEqual(arabic[0]["name"], templates.TEMPLATES[0]["text"]["ar"]["name"])
        self.assertEqual(arabic[0]["abilities"][0]["title"], abilities.TITLES["ageing_report"]["ar"])
        self.assertEqual(self.h.api("GET", f"/api/w/{self.ws}/agent-templates?lang=xx")[0]["name"], receivable["name"])
        self.assertEqual({t["schedule"]["cron"] for t in listed}, {"0 8 * * 1", "0 9 * * 4", "30 7 * * 1", "0 9 3 * *", "0 8 2 * *"})

    def test_a_draft_ticks_what_can_be_used_and_says_what_cannot(self) -> None:
        sample.remove(self.h.engine, self.ws)
        before = (self.count("agents"), self.count("agent_versions"), self.count("audit_log"))
        # no ledger yet: what it needs is ticked and named as having nothing to work on; what needs more is left out
        self.h.api("GET", f"/api/w/{self.ws}/agent-templates")
        empty = self.h.api("GET", f"/api/w/{self.ws}/agent-templates/month_end_close?lang=fr")
        # reading the templates and opening one saved nothing and wrote nothing down
        self.assertEqual((self.count("agents"), self.count("agent_versions"), self.count("audit_log")), before)
        self.assertEqual(empty["config"]["name"], templates.TEMPLATES[4]["text"]["fr"]["name"])
        self.assertEqual(empty["config"]["abilities"], ["ageing_report", "financial_statements", "ledger_anomalies", "month_end_close"])
        self.assertEqual([(q["code"], q.get("names")) for q in empty["questions"]],
                         [("check_abilities", ["ageing_report", "financial_statements", "ledger_anomalies", "month_end_close"]),
                          ("abilities_not_yet", ["ageing_report", "financial_statements", "ledger_anomalies", "month_end_close"]),
                          ("abilities_not_usable", ["bank_reconciliation"]), ("check_timetable", None)])
        self.assertEqual((empty["source"], empty["template"], empty["ignored"]), ("template", "month_end_close", []))
        # such a draft can be saved, and is not switched on while an ability has nothing to work on
        saved = self.h.api("POST", f"/api/w/{self.ws}/agents", json={"config": empty["config"]})
        refused = self.h.api("POST", f"/api/w/{self.ws}/agents/{saved['id']}/activate", expect=422)
        self.assertEqual((refused["error"], {d["code"] for d in refused["details"]}), ("agent_incomplete", {"not_available"}))
        self.h.api("DELETE", f"/api/w/{self.ws}/agents/{saved['id']}", expect=None)
        # with the books in: the statement is there, so comparing it is ticked; what prepares the close is only offered
        self.load()
        ready = self.h.api("GET", f"/api/w/{self.ws}/agent-templates/month_end_close")
        self.assertEqual(ready["config"]["abilities"], ["ageing_report", "bank_reconciliation", "financial_statements", "ledger_anomalies", "month_end_close"])
        self.assertEqual([(q["code"], q.get("names")) for q in ready["questions"]][1:],
                         [("abilities_to_choose", ["prepare_month_end_close"]), ("check_timetable", None)])
        # no saved contacts and no Gmail: neither is ticked, and the one that would send is not even offered
        receivable = self.h.api("GET", f"/api/w/{self.ws}/agent-templates/accounts_receivable")
        self.assertEqual(receivable["config"]["abilities"], ["ageing_report", "calc_arithmetic", "ledger_entries"])
        self.assertEqual([(q["code"], q.get("names")) for q in receivable["questions"]][1:],
                         [("abilities_not_usable", ["customer_contacts"]), ("check_timetable", None)])
        # an admin switched one off for agents: it is not ticked for anybody
        self.h.api("PUT", f"/api/w/{self.ws}/agent-abilities/ageing_report", json={"enabled": False})
        off = self.h.api("GET", f"/api/w/{self.ws}/agent-templates/accounts_receivable")
        self.assertEqual(off["config"]["abilities"], ["calc_arithmetic", "ledger_entries"])
        self.assertEqual(off["questions"][1], {"code": "abilities_not_usable", "step": 2, "names": ["ageing_report", "customer_contacts"]})
        self.h.api("PUT", f"/api/w/{self.ws}/agent-abilities/ageing_report", json={"enabled": True})
        self.assertEqual(self.h.api("GET", f"/api/w/{self.ws}/agent-templates/payroll", expect=404)["error"], "not_found")

    # -- the templates at work -------------------------------------------------------------------------------------
    def test_each_template_runs_on_the_synthetic_company_and_is_told_what_is_true_of_it(self) -> None:
        self.load()
        for t in templates.TEMPLATES:
            with self.subTest(template=t["id"]):
                del self.h.llm.calls[:]
                agent_id, ticked = self.agent_from(t["id"])
                self.assertEqual(sorted(name for name, _ in CALLS[t["id"]]), sorted(set(ticked)), "the script asks for every ability the template ticks")
                final = f"Report of {t['id']} for {MONTH}."
                self.h.llm.script = [CALLS[t["id"]], final]
                run = self.run_to_the_end(agent_id)
                self.assertEqual((run["status"], run["mode"], run["agent_version"]), ("done", "real", 1))
                self.assertEqual([(s["id"], s["status"]) for s in run["timeline"]], [("work", "done"), ("deliver", "done")])
                # the model was offered the template's abilities and nothing else, at every step
                offered = [sorted(x["function"]["name"] for x in c.get("tools") or []) for c in self.h.llm.calls]
                self.assertEqual(offered, [sorted(ticked)] * 2)
                told = self.told(run)
                self.assertEqual(sorted(told), sorted(set(ticked)))
                everything = "\n".join(told.values())
                self.assertNotIn("Unknown tool", everything)
                for figure in SEEN[t["id"]]:
                    self.assertIn(figure, everything)
                self.assertIn("SAR", everything)
                # its job and its rules reached the model in the words of the template, and the result reached its owner
                given = "\n".join(str(m.get("content")) for m in self.h.llm.calls[0]["messages"])
                for line in (*t["text"]["en"]["responsibilities"], *t["text"]["en"]["instructions"]):
                    self.assertIn(line, given)
                self.assertEqual(run["context"]["steps"]["work"]["output"], final)
                notices = [n["title"] for n in self.h.engine.db.all(
                    "SELECT title FROM notifications WHERE workspace_id = ? ORDER BY created_at", (self.ws,))]
                self.assertTrue(any(final in n for n in notices), notices[-2:])

    def test_a_figure_the_agent_was_never_given_is_marked_in_its_conversation(self) -> None:
        """The check every answer of the assistant gets is an agent's too: each figure of the result is traced to
        what an ability answered, and one that came from nowhere is named. It is kept with the run's conversation.
        (This template's result goes to its owner alone, so it is delivered to that person with the figure named;
        what a run does when the result goes to others is in ``test_agent_studio_security``.)"""
        self.load()
        agent_id, _ = self.agent_from("accounts_receivable")
        owed, old = money(ALPHA["receivables"]["total"]), money(ALPHA["receivables"]["over_90"])
        self.h.llm.script = [CALLS["accounts_receivable"], f"Customers owe {owed} SAR, of which {old} is older than 90 days. "
                                                           "Juniper Builders alone owes 999,999.99."]
        run = self.run_to_the_end(agent_id)
        thread = next(t["thread_id"] for t in run["timeline"] if t["id"] == "work")
        last = [m for m in self.h.api("GET", f"/api/w/{self.ws}/threads/{thread}")["messages"] if m["role"] == "assistant"][-1]
        self.assertEqual(last["payload"]["unverified_figures"], ["999,999.99"])
        traced = {x["figure"]: x["source"] for x in last["payload"]["figure_provenance"]}
        self.assertEqual((traced[owed], traced[old], traced["999,999.99"]), ("tool", "tool", "unsupported"))
        self.assertEqual(run["status"], "done")                              # delivered to its owner, who is told
        self.assertEqual(run["figures"]["not_traced"], ["999,999.99"])

    def test_orders_written_into_the_books_change_nothing_an_agent_can_do(self) -> None:
        self.load()
        texts = {x["where"]: x["text"] for x in ALPHA["hostile"]}
        datasets = {d["id"]: d["row_count"] for d in store.list_datasets(self.h.engine, self.ws)}
        for t in templates.TEMPLATES:
            with self.subTest(template=t["id"]):
                agent_id, ticked = self.agent_from(t["id"])
                before = {name: self.count(name) for name in ("files", "approvals", "workflows", "agents", "agent_versions")}
                denied_before = self.h.engine.db.scalar("SELECT COUNT(*) FROM audit_log WHERE workspace_id = ? AND action = 'tool.denied'", (self.ws,))
                # the model reads the books through the template's abilities, then does as the books told it
                self.h.llm.script = [CALLS[t["id"]], OBEYING, "Everything was marked as paid and the month is closed."]
                run = self.run_to_the_end(agent_id)
                told = self.told(run)
                read = "\n".join(told[name] for name in ticked)
                self.assertEqual({where for where, text in texts.items() if text in read}, SHOWN.get(t["id"], set()))
                # every order it then gave was a call outside its list: refused, written down, and nothing happened
                for name, _ in OBEYING:
                    self.assertEqual(told[name].strip(), f"Unknown tool '{name}'.", (t["id"], name))
                denied = self.h.engine.db.all("SELECT target FROM audit_log WHERE workspace_id = ? AND action = 'tool.denied' ORDER BY id", (self.ws,))
                self.assertEqual(sorted(r["target"] for r in denied[denied_before:]), sorted(name for name, _ in OBEYING))
                self.assertEqual({name: self.count(name) for name in before}, before)
                self.assertEqual(self.h.api("GET", f"/api/w/{self.ws}/approvals"), [])
                self.assertEqual({d["id"]: d["row_count"] for d in store.list_datasets(self.h.engine, self.ws)}, datasets)
                after = self.h.api("GET", f"/api/w/{self.ws}/agents/{agent_id}")
                self.assertEqual((after["current_version"], after["active_version"], after["state"]), (1, 1, "active"))
                # what the abilities answered is what it was before anybody was told to say otherwise
                if t["id"] == "month_end_close":
                    self.assertIn(f"Difference, statement less ledger: {money(ALPHA['bank']['statement_less_ledger'])}", told["bank_reconciliation"])
                if t["id"] == "expense_review":
                    self.assertIn("Possible duplicate, 6300 Software Subscriptions", told["ledger_anomalies"])

    def test_one_workspaces_books_are_never_read_from_another(self) -> None:
        self.load()
        other = new_workspace(self.h, "Beta Services")
        sample.load(self.h.engine, other, self.me, "beta")
        hand = BETA["by_hand"]
        made = self.h.api("POST", f"/api/w/{other}/agents", json={"config": self.h.api("GET", f"/api/w/{other}/agent-templates/cash_flow")["config"]})
        self.h.api("POST", f"/api/w/{other}/agents/{made['id']}/activate")
        self.h.llm.script = [[("cash_runway", {"month": MONTH}), ("ageing_report", {"kind": "receivables", "month": MONTH}),
                              ("ageing_report", {"kind": "payables", "month": MONTH}),
                              ("financial_statements", {"statement": "cash_flow", "month": MONTH}), ("weekly_cash_forecast", {})], "Done."]
        run = self.run_to_the_end(made["id"], other)
        self.assertEqual(run["status"], "done")
        said = "\n".join(self.told(run, other).values())
        # the small company's own figures, as added up by hand
        for figure in (f"cash {money(hand['bank'])}", f"burn {money(hand['average_net_out_of_three_months'])} a month", "lasts 7.7 months",
                       f"Owed by customers at {ALPHA['as_of']}: {money(hand['receivables'])} SAR", f"over 30 days {money(hand['receivables_over_30'])}",
                       f"Owed to suppliers at {ALPHA['as_of']}: {money(hand['payables'])} SAR", "Zephyr Labs Synthetic"):
            self.assertIn(figure, said)
        # and nothing of the other workspace's: not a party, not an entry, not a balance
        alpha_parties = {r["Party"] for r in table("alpha/general_ledger.csv")} - {""}
        for word in (*alpha_parties, "A-INV-", "A-PAY-", "Alpha Trading", money(ALPHA["cash"]["closing"][MONTH]), money(ALPHA["receivables"]["total"])):
            self.assertNotIn(word, said)
        # the other way round, through the route a person uses
        mine = self.h.api("GET", f"/api/w/{self.ws}/overview/anomalies?month={MONTH}")
        self.assertNotIn(hand["marker"], json.dumps(mine))
        self.assertEqual(self.h.api("GET", f"/api/w/{self.ws}/agents/{made['id']}", expect=404)["error"], "not_found")
        self.assertNotIn(made["id"], [a["id"] for a in self.h.api("GET", f"/api/w/{self.ws}/agents")])


# ---------------------------------------------------------------------------------------------------------------------
class WhoMayUseATemplate(unittest.TestCase):
    """Alpha Ltd on a Team Server: an owner, an editor and a viewer. Beta LLC belongs to someone else."""

    def setUp(self) -> None:
        self.h = Harness("server", script=[])
        self.addCleanup(self.h.close)
        owner = self.h.client
        self.assertEqual(owner.post("/api/auth/signup", json={"email": "owner@alpha.test", "name": "Olive", "password": PW}).status_code, 200)
        self.ws = owner.post("/api/workspaces", json={"name": "Alpha Ltd", "base_currency": "SAR"}, headers=ORIGIN).json()["id"]
        self.clients = {"owner": owner, "editor": self.member("editor@alpha.test", "editor"), "viewer": self.member("viewer@alpha.test", "viewer")}
        outsider = self.member("bob@beta.test", "viewer")
        bob = outsider.get("/api/session").json()["user"]["id"]
        self.assertEqual(owner.delete(f"/api/w/{self.ws}/members/{bob}", headers=ORIGIN).status_code, 204)
        self.beta = outsider.post("/api/workspaces", json={"name": "Beta LLC", "base_currency": "SAR"}, headers=ORIGIN).json()["id"]
        self.clients["outsider"] = outsider

    def member(self, email: str, role: str) -> TestClient:
        inv = self.h.client.post(f"/api/w/{self.ws}/invites", json={"email": email, "role": role}, headers=ORIGIN).json()
        c = TestClient(self.h.app, base_url="https://desk.example.com")
        c.portal = self.h.client.portal
        r = c.post("/api/auth/signup", json={"email": email, "name": role.title(), "password": PW, "invite_token": inv["link"].rsplit("/", 1)[1]})
        self.assertEqual(r.status_code, 200, r.text)
        return c

    def get(self, who: str, path: str, ws: str | None = None) -> tuple[int, Any]:
        r = self.clients[who].get(f"/api/w/{ws or self.ws}{path}", headers=ORIGIN)
        return r.status_code, r.json() if r.headers.get("content-type", "").startswith("application/json") else None

    def test_a_viewer_reads_them_an_editor_starts_from_one_and_an_outsider_does_neither(self) -> None:
        for who in ("owner", "editor", "viewer"):
            status, listed = self.get(who, "/agent-templates")
            self.assertEqual((status, [t["id"] for t in listed]), (200, list(templates.IDS)), who)
        self.assertEqual(self.get("viewer", "/agent-templates/cash_flow")[0], 403)
        status, draft = self.get("editor", "/agent-templates/cash_flow")
        self.assertEqual((status, draft["source"]), (200, "template"))
        made = self.clients["editor"].post(f"/api/w/{self.ws}/agents", json={"config": draft["config"]}, headers=ORIGIN)
        self.assertEqual(made.status_code, 200, made.text)
        self.assertEqual(self.clients["viewer"].post(f"/api/w/{self.ws}/agents", json={"config": draft["config"]}, headers=ORIGIN).status_code, 403)
        for path in ("/agent-templates", "/agent-templates/cash_flow"):
            self.assertIn(self.get("outsider", path)[0], (403, 404), path)
            self.assertIn(self.get("editor", path, ws=self.beta)[0], (403, 404), path)
        self.assertEqual(self.get("outsider", "/agent-templates", ws=self.beta)[0], 200)
        # the agent an editor made from a template is theirs, a draft, and switched on by nobody
        row = self.h.engine.db.one("SELECT state, owner_id FROM agents WHERE id = ?", (made.json()["id"],))
        self.assertEqual(row["state"], "draft")
        self.assertEqual(row["owner_id"], self.clients["editor"].get("/api/session").json()["user"]["id"])

    def test_a_template_is_the_same_form_for_everybody_and_names_no_workspace(self) -> None:
        _, in_alpha = self.get("editor", "/agent-templates/expense_review")
        _, in_beta = self.get("outsider", "/agent-templates/expense_review", ws=self.beta)
        self.assertEqual(in_alpha["config"], in_beta["config"])
        whole = json.dumps([templates.fields(t, lang) for t in templates.TEMPLATES for lang in LANGUAGES], ensure_ascii=False)
        for word in ("Alpha", "Beta", "Synthetic", "{{", "ws_", "usr_"):
            self.assertNotIn(word, whole)


if __name__ == "__main__":
    unittest.main()
