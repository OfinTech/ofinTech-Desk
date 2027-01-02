"""The files, the tracing of figures and the budget reader in a currency with three decimals.

A fils is a figure of its own in KWD, BHD, JOD and OMR: the files show it, a figure one fils away from its source has no
source, and a new version lists a change of one. In every other currency all of this works to two decimals, as before.
Every name and amount is invented.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import unittest
from pathlib import Path
from typing import Any

from docx import Document
from openpyxl import Workbook, load_workbook

from desk_engine.analysis.roles import accounts_with_roles
from desk_engine.costcentres.budget import parse_docx, parse_xlsx
from desk_engine.currency import THREE_DECIMALS
from desk_engine.db import dumps, loads
from desk_engine.files.editable import apply_docx, apply_xlsx
from desk_engine.files.evidence import Evidence, value_places, written_places
from desk_engine.files.resolve import fmt_value
from desk_engine.files.review import review_text
from desk_engine.files.service import changes
from desk_engine.files.spec import FileSpec

from .test_currency_decimals import LEDGER, Workspace, line

ROOT = Path(__file__).resolve().parents[2]
DINARS = ("KWD", "BHD", "JOD", "OMR")
TWO = ("GBP", "JPY", "IQD")


def evidence(*lines: str) -> Evidence:
    return Evidence.from_results([{"name": "financial_statements", "result": "\n".join(lines), "at": 1790000000.0}])


def document(*paragraphs: str, table: list[tuple[str, ...]] | None = None) -> bytes:
    doc, out = Document(), io.BytesIO()
    for text in paragraphs:
        doc.add_paragraph(text)
    if table:
        cells = doc.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, text in enumerate(row):
                cells.cell(r, c).text = text
    doc.save(out)
    return out.getvalue()


def workbook(rows: list[tuple[Any, ...]], title: str = "Pack") -> bytes:
    wb, out = Workbook(), io.BytesIO()
    wb.active.title = title
    for row in rows:
        wb.active.append(row)
    wb.save(out)
    return out.getvalue()


class TheListOfCurrencies(unittest.TestCase):
    def test_the_interface_and_the_sdk_have_the_same_list(self) -> None:
        for path in ("ui/src/lib/currency.ts", "sdk/embedded-agent/src/i18n.ts"):
            with self.subTest(path):
                found = re.search(r"THREE_DECIMALS = \[([^\]]*)\]", (ROOT / path).read_text(encoding="utf-8"))
                assert found
                self.assertEqual(set(re.findall(r'"([A-Z]{3})"', found[1])), THREE_DECIMALS)


class WhatAFigureLooksLike(unittest.TestCase):
    def test_every_format_in_both_kinds_of_currency(self) -> None:
        for value, f, three, two in (
                (400.253, "money", "400.253", "400.25"), (1250.5, "money", "1,250.500", "1,250.50"),
                (-1250.504, "money", "(1,250.504)", "(1,250.50)"), (0, "money", "0.000", "0.00"),
                (5.125, "number", "5.125", "5.12"), (5.12, "number", "5.12", "5.12"), (5, "number", "5.00", "5.00"),
                (-5.126, "number", "-5.126", "-5.13"), (1234.6, "integer", "1,235", "1,235"),
                (0.12345, "percent", "12.3%", "12.3%"), (-0.5, "percent", "(50.0%)", "(50.0%)"),
                ("2026-10-31", "date", "2026-10-31", "2026-10-31"), (None, "money", "", "")):
            with self.subTest(value=value, f=f):
                self.assertEqual((fmt_value(value, f, 3), fmt_value(value, f, 2), fmt_value(value, f)), (three, two, two))


ROWS = [["Rent", 400.253, 5.125, 12, 0.25], ["Sales", 1250.5, 5.1, 3, 0.5], ["Refund", -0.756, 2, 1, 0.1]]
LINES = ("Rent 400.253, rate 5.125, 25%", "Sales 1,250.500, rate 5.10, 50%", "Refund 0.756, rate 2.00, 10%",
         "Counts: 12, 3 and 1")


def spec(text: str = "Rent is {{[t:Rent:amount]}}, three months of it {{[t:Rent:amount] * 3 | money}} and its rate "
                     "{{[t:Rent:rate]}}; the rate of sales is {{[t:Sales:rate]}}.",
         rows: list[list[Any]] | None = None) -> FileSpec:
    return FileSpec.model_validate({
        "title": "October costs",
        "sheets": [{"name": "Costs", "blocks": [
            {"type": "table", "id": "t", "title": "Costs", "rows": rows or ROWS, "columns": [
                {"label": "Item"}, {"label": "Amount", "format": "money"}, {"label": "Rate", "format": "number"},
                {"label": "Count", "format": "integer"}, {"label": "Share", "format": "percent"},
                {"label": "Twice", "formula": "amount * 2", "format": "money"}]},
            {"type": "kpis", "items": [{"label": "Rent", "value": "[t:Rent:amount]", "format": "money"}]}]}],
        "sections": [{"heading": "Costs", "blocks": [{"type": "paragraph", "text": text}, {"type": "table", "table": "t"}]}]})


class TheFiles(Workspace):
    def build(self, currency: str, file: FileSpec | None = None, sources: Evidence | None = None,
              file_id: str | None = None) -> dict[str, Any]:
        if not file_id:
            self.open(currency)
        engine = self.h.engine
        self.workspace = engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
        self.user = engine.db.one("SELECT user_id FROM members WHERE workspace_id = ?", (self.ws,))["user_id"]
        out = asyncio.run(engine.files.create(self.workspace, self.user, file or spec(), thread_id=None, file_id=file_id,
                                              review=False, evidence=sources or evidence(*LINES)))
        self.fid = out["file"]["id"]
        return out

    def data(self, fmt: str) -> io.BytesIO:
        return io.BytesIO(asyncio.run(self.h.engine.files.download(self.ws, self.fid, fmt, None))[0])

    def paragraph(self, out: dict[str, Any]) -> list[dict[str, Any]]:
        return out["model"]["report"]["sections"][0]["blocks"][0]["runs"]

    def test_the_workbook(self) -> None:
        for currency, money, number, width in (("KWD", '#,##0.000;(#,##0.000);"–"', "#,##0.00#", 11),
                                               ("GBP", '#,##0.00;(#,##0.00);"–"', "#,##0.00", 10)):
            with self.subTest(currency):
                self.build(currency)
                wb = load_workbook(self.data("xlsx"))
                ws = wb["Costs"]
                rent = next(r for r in ws.iter_rows() if r[0].value == "Rent" and r[2].value == 5.125)
                self.assertEqual([c.value for c in rent[1:5]], [400.253, 5.125, 12, 0.25])
                self.assertEqual([c.number_format for c in rent[1:6]], [money, number, "#,##0", '0.0%;(0.0%);"–"', money])
                kpi = next(r for r in ws.iter_rows() if r[0].value == "Rent" and r[2].value is None)
                self.assertEqual(kpi[1].number_format, money)
                self.assertEqual(ws.column_dimensions["B"].width, width)        # "1,250.500" and two characters
                calculations = [c.number_format for r in wb["Sources"].iter_rows() for c in r
                                if c.column == 4 and isinstance(c.value, str) and c.value.startswith("=")]
                self.assertEqual(set(calculations), {money})

    def test_the_report_and_what_the_reviewer_reads(self) -> None:
        for currency, shown, text in (
                ("KWD", ("400.253", "1,250.500", "(0.756)", "5.125", "5.10", "800.506"),
                 "Rent is 400.253, three months of it 1,200.759 and its rate 5.125; the rate of sales is 5.10."),
                ("GBP", ("400.25", "1,250.50", "(0.76)", "5.12", "5.10", "800.51"),
                 "Rent is 400.25, three months of it 1,200.76 and its rate 5.12; the rate of sales is 5.10.")):
            with self.subTest(currency):
                out = self.build(currency)
                self.assertEqual("".join(r["t"] for r in self.paragraph(out)), text)
                doc = Document(self.data("docx"))
                cells = {c.text.split(" [")[0] for r in doc.tables[0].rows for c in r.cells}
                self.assertLessEqual(set(shown), cells)
                written = "\n".join(p.text for p in doc.paragraphs)
                quarter = text.split("three months of it ")[1].split(" ")[0]
                self.assertRegex(written, rf"\[C1\].* = {re.escape(quarter)}\.")
                seen = review_text(out["model"], [])
                for figure in (*shown, quarter):
                    self.assertIn(figure, seen)

    def test_a_cell_is_shown_in_the_currency_of_its_file(self) -> None:
        out = self.build("KWD")
        cell = next(c for b in out["model"]["sheets"][0]["blocks"] if b["type"] == "table" for c in b["rows"][0]
                    if c.get("v") == 400.253)
        shown = lambda: self.h.engine.files.cell(self.workspace, self.fid, cell["a"], None)["display"]  # noqa: E731
        self.assertEqual(shown(), "400.253")
        self.currency("GBP")                                          # the file is still in dinars
        self.workspace = self.h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
        self.assertEqual(shown(), "400.253")
        db = self.h.engine.db                                         # a file of before the currency was kept in it
        row = db.one("SELECT id, model FROM file_versions WHERE file_id = ?", (self.fid,))
        model = loads(row["model"], {})
        del model["currency"]
        db.execute("UPDATE file_versions SET model = ? WHERE id = ?", (dumps(model), row["id"]))
        self.assertEqual(shown(), "400.25")

    def test_a_new_version_lists_a_change_of_one_fils(self) -> None:
        rows = json.loads(json.dumps(ROWS))
        rows[0][1:5] = [400.254, 5.126, 12, 0.251]                    # a fils, a thousandth, nothing, a tenth of a point
        found = {("money", 400.253, 400.254), ("number", 5.125, 5.126), ("money", 800.506, 800.508),
                 ("money", 1649.997, 1649.998), ("number", 12.225, 12.226), ("money", 3299.994, 3299.996)}   # and the totals
        for currency, expected in (("KWD", found), ("GBP", set())):
            with self.subTest(currency):
                before = self.build(currency)["model"]
                after = self.build(currency, spec(rows=rows), file_id=self.fid)["model"]
                self.assertEqual({(c["f"], c["before"], c["after"]) for c in changes(before, after)}, expected)

    def status(self, currency: str, row: list[Any], *lines: str) -> list[str]:
        """Whether the amount, the rate, the count and the share of a row have a source."""
        out = self.build(currency, spec("No figures here.", [row]), evidence(*lines))
        table = next(b for b in out["model"]["sheets"][0]["blocks"] if b["type"] == "table")
        return [c["st"] for c in table["rows"][0][1:5]]

    def test_the_cells_of_a_table(self) -> None:
        yes, no = "sourced", "unverified"
        said = ("Amount 400.253, rate 5.125, count 1,234, share 12.52%",)
        for row, three, two in (
                (["Rent", 400.253, 5.125, 1234, 0.1252], [yes, yes, yes, yes], [yes, yes, yes, yes]),
                (["Rent", 400.25, 5.12, 1234, 0.1252], [no, yes, yes, yes], [yes, yes, yes, yes]),
                (["Rent", 400.254, 5.126, 1234.004, 0.128], [no, no, yes, yes], [yes, yes, yes, yes]),
                (["Rent", 400.26, 5.14, 1235, 0.14], [no, no, no, no], [no, no, no, no])):
            for currency, expected in (("KWD", three), ("GBP", two)):
                with self.subTest(row=row, currency=currency):
                    self.assertEqual(self.status(currency, row, *said), expected)

    def test_a_share_written_as_a_percentage_in_the_source(self) -> None:
        # 0.375 is found as 37.5, to two decimals in every currency
        for currency in ("KWD", "GBP"):
            self.assertEqual(self.status(currency, ["Rent", 1, 1, 1, 0.37503], "Counts: 1", "Share 37.5")[3], "sourced")

    def test_figures_written_in_the_text_of_a_report(self) -> None:
        text = "We paid 400.250 and 400.25, then 400.253, 12.5%, 1.25m and 3.4k."
        said = evidence("Rent 400.253", "Growth 12.5%", "Loan 1,250,000.004", "Fee 3,400.00")
        for currency, missing in (("KWD", ["400.250"]), ("GBP", [])):
            with self.subTest(currency):
                out = self.build(currency, spec(text, [["Rent", 1, 1, 1, 0.5]]), said)
                runs = [r for r in self.paragraph(out) if r.get("fig")]
                self.assertEqual(len(runs), 6)
                self.assertEqual([r["t"] for r in runs if r["fig"]["st"] == "unverified"], missing)


class Matching(unittest.TestCase):
    def test_a_fils_is_told_apart_at_any_size(self) -> None:
        for base in (400.0, 750_000.0, 1_500_000.0, 98_765_432.0):
            book = evidence(f"Amount {base + 0.253:,.3f}")
            self.assertTrue(book.match(base + 0.253, [], 3), base)
            self.assertIsNone(book.match(base + 0.252, [], 3), base)
            self.assertIsNone(book.match(base + 0.25, [], 3), base)
            self.assertTrue(book.match(-base - 0.253, [], 3), base)
            self.assertTrue(book.match(base + 0.25, []), base)                 # two decimals unless it is told

    def test_how_many_decimals_a_number_is_traced_to(self) -> None:
        for value, three in ((5.125, 3), (5.12, 2), (5.1, 2), (5.0, 2), (400.2501, 2), (1_250_000.001, 3)):
            self.assertEqual((value_places(value, 3), value_places(value, 2)), (three, 2), value)

    def test_how_many_decimals_a_written_figure_is_traced_to(self) -> None:
        for raw, three in (("400.250", 3), ("400.25", 2), ("400.2", 2), ("400", 2), ("-1,250.500", 3), ("0.1234", 4),
                           ("12.345%", 2), ("1.255k", 2), ("1.255 m", 2), ("1.255 million", 2), ("1.255bn", 2)):
            self.assertEqual((written_places(raw, 3), written_places(raw, 2)), (three, 2), raw)


class EditingTheirOwnFile(Workspace):
    SAID = ("Rent 400.253", "Paper 27.50", "Share 0.376")

    def test_a_number_written_into_their_workbook(self) -> None:
        wb = Workbook()
        wb.active.title = "Pack"
        for row in (("Item", "Amount"), ("Rent", None), ("Paper", None), ("Share", None)):
            wb.active.append(row)
        wb.active["B4"].number_format = "0.0%"
        out = io.BytesIO()
        wb.save(out)
        for cell, value, three in (("B2", 400.253, "sourced"), ("B2", 400.254, "unverified"), ("B2", 400.25, "sourced"),
                                   ("B2", 400.26, "unverified"), ("B3", 27.5, "sourced"), ("B3", 27.501, "unverified"),
                                   ("B4", 0.377, "sourced")):
            for places, expected in ((3, three), (2, "unverified" if value == 400.26 else "sourced")):
                with self.subTest(cell=cell, value=value, places=places):
                    _, log = apply_xlsx(out.getvalue(), [{"op": "set_cell", "sheet": "Pack", "cell": cell, "value": value}],
                                        evidence(*self.SAID), places)
                    self.assertEqual(log[0]["status"], expected)
        rows = [{"op": "append_row", "sheet": "Pack", "after_row": 2, "values": ["Rent", 400.254]},
                {"op": "add_sheet", "name": "New", "rows": [["Rent", 400.254]]}]
        for places, expected in ((3, {"text", "unverified", "structure"}), (2, {"text", "sourced", "structure"})):
            _, log = apply_xlsx(out.getvalue(), rows, evidence(*self.SAID), places)
            self.assertEqual({e["status"] for e in log}, expected)

    def test_a_figure_written_into_their_document(self) -> None:
        letter = document("Rent: {{rent}}", "Body", table=[("Item", "Amount"), ("Rent", "")])
        ops = [lambda t: {"op": "fill", "values": {"rent": t}}, lambda t: {"op": "set_paragraph", "index": 1, "text": t},
               lambda t: {"op": "insert_paragraph", "text": t},
               lambda t: {"op": "set_table_cell", "table": 0, "row": 1, "column": 1, "text": t},
               lambda t: {"op": "add_table_row", "table": 0, "values": ["Rent", t]}]
        for text, three, two in (("400.253", [], []), ("400.25", [], []), ("400.250", ["400.250"], []),
                                 ("400.26", ["400.26"], ["400.26"])):
            for places, missing in ((3, three), (2, two)):
                for n, op in enumerate(ops):
                    with self.subTest(text=text, places=places, op=n):
                        _, log = apply_docx(letter, [op(text)], evidence(*self.SAID), places)
                        self.assertEqual(log[0]["unverified"], missing)

    def test_the_decimals_are_those_of_the_workspace(self) -> None:
        said = evidence(*self.SAID)
        for currency, status in (("OMR", "unverified"), ("GBP", "sourced")):
            with self.subTest(currency):
                self.open(currency)
                engine = self.h.engine
                up = self.h.api("POST", f"{self.path}/files/upload",
                                files={"file": ("Pack.xlsx", workbook([("Item", "Amount"), ("Rent", None)]))})
                thread = self.h.api("POST", f"{self.path}/threads", json={})
                workspace = engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
                user = engine.db.one("SELECT user_id FROM members WHERE workspace_id = ?", (self.ws,))["user_id"]
                original, Evidence.for_thread = Evidence.for_thread, lambda *_: said          # type: ignore[method-assign]
                try:
                    out = asyncio.run(engine.files.edit_upload(
                        workspace, user, up["file"]["id"], [{"op": "set_cell", "sheet": "Pack", "cell": "B2", "value": 400.254}],
                        thread_id=thread["id"]))
                finally:
                    Evidence.for_thread = original                                            # type: ignore[method-assign]
                self.assertEqual(out["model"]["edits"][0]["status"], status)


class WhatTheAssistantReads(Workspace):
    def test_a_query_gives_amounts_to_the_fils(self) -> None:
        csv = b"Item,Amount\nRent,400.253\nPaper,1250.5\nPaper,0.004\n"
        for currency, rent, paper in (("KWD", "400.253", "1,250.504"), ("GBP", "400.25", "1,250.50")):
            with self.subTest(currency):
                self.open(currency)
                up = self.h.api("POST", f"{self.path}/imports", files={"file": ("costs.csv", csv)})
                self.h.api("POST", f"{self.path}/imports/{up['upload_id']}/commit", json={"name": "Costs", "decimal_comma": False})
                text = self.tool("query_dataset", dataset="Costs", group_by=[{"column": "Item"}],
                                 measures=[{"column": "Amount", "agg": "sum"}])
                self.assertRegex(text, rf"Rent \| {re.escape(rent)}(?!\d)")
                self.assertRegex(text, rf"Paper \| {re.escape(paper)}(?!\d)")

    def test_the_roles_page_adds_up_to_the_fils(self) -> None:
        for currency, bank in (("KWD", (1250.504, 400.25)), ("GBP", (1250.5, 400.25)), (None, (1250.5, 400.25))):
            found = next(a for a in accounts_with_roles(LEDGER, {}, currency) if a["code"] == "1000")
            self.assertEqual((found["debit"], found["credit"]), bank)
        # ten amounts of a fils and a half are fifteen fils, and no more digits than that
        many = [line(n, "J", "6100", "Rent", "Expense", 0.0015, 0.0) for n in range(10)]
        self.assertEqual(accounts_with_roles(many, {}, "KWD")[0]["debit"], 0.015)

    def test_the_roles_page_over_the_api(self) -> None:
        ledger = ("Date,Entry,Type,Account code,Account,Account class,Debit,Credit,Description,Party,Cost centre tags\n"
                  "2026-10-05,S-1,Invoice,1200,Receivables,Receivable,1250.504,0,Sale,Larkspur,\n"
                  "2026-10-05,S-1,Invoice,4000,Sales,Income,0,1250.504,Sale,Larkspur,\n")
        self.open("KWD")
        self.upload(ledger)
        for currency, debit in (("KWD", 1250.504), ("GBP", 1250.5)):
            self.currency(currency)
            accounts = self.h.api("GET", f"{self.path}/analysis/roles")["accounts"]
            self.assertEqual(next(a["debit"] for a in accounts if a["code"] == "1200"), debit)

    def test_the_parts_of_a_kpi_say_which_of_them_are_amounts(self) -> None:
        self.open("KWD")
        self.upload("Date,Entry,Type,Account code,Account,Account class,Debit,Credit,Description,Party,Cost centre tags\n"
                    "2026-10-05,S-1,Sale,1000,Bank current account,Bank,1250.504,0,Sale,Larkspur,\n"
                    "2026-10-05,S-1,Sale,4000,Sales,Income,0,1250.504,Sale,Larkspur,\n")
        parts = self.h.api("GET", f"{self.path}/analysis/kpis/dso")["parts"]
        self.assertEqual({p["name"]: p["unit"] for p in parts}, {"receivables": "money", "revenue": "money"})
        self.h.api("PUT", f"{self.path}/analysis/kpis/mixed", json={
            "name": "Mixed", "category": "liquidity", "formula": "top5_share + ar_overdue_pct + current_ratio",
            "unit": "ratio", "direction": "up"})
        parts = self.h.api("GET", f"{self.path}/analysis/kpis/mixed")["parts"]
        self.assertEqual({p["name"]: p["unit"] for p in parts},
                         {"top5_share": "percent", "ar_overdue_pct": "percent", "current_ratio": "ratio"})


class TheBudgetWarning(Workspace):
    @staticmethod
    def read(kind: str, places: int, *amounts: Any) -> dict[str, Any]:
        table = [("Item", "Budget"), *((f"Cost {n}", a) for n, a in enumerate(amounts, start=1))]
        return parse_docx(document(table=table), places) if kind == "word" else parse_xlsx(workbook(table, "Budget"), places=places)

    def test_an_amount_that_reads_both_ways_is_reported(self) -> None:
        for kind, cell in (("word", "Table 1, row 3, column 2"), ("excel", "Budget!B3")):
            with self.subTest(kind):
                # the first one of the file that can be read both ways, with what it was read as
                found = self.read(kind, 3, "500", "KWD 1.250", "2.750")
                self.assertEqual(found["assumed_figure"], {"written": "KWD 1.250", "read": found["lines"][1]["amount"], "cell": cell})
                found = self.read(kind, 3, "500", "12,500", "8,000")
                self.assertEqual(found["assumed_figure"], {"written": "12,500", "read": 12500.0, "cell": cell})

    def test_there_is_none_when_the_file_is_clear_or_the_currency_has_two_decimals(self) -> None:
        for kind in ("word", "excel"):
            with self.subTest(kind):
                self.assertIsNone(self.read(kind, 2, "500", "1.250", "2.750")["assumed_figure"])
                self.assertIsNone(self.read(kind, 3, "0.750", "1.250", "2.750")["assumed_figure"])
                self.assertIsNone(self.read(kind, 3, "1,250.500", "400.253")["assumed_figure"])
                self.assertIsNone(self.read(kind, 3, "500", "1250.5", "27.25")["assumed_figure"])
        self.assertIsNone(self.read("excel", 3, 500, 1.25, 400.253)["assumed_figure"])        # numbers, not text

    def test_the_page_is_told(self) -> None:
        for currency in ("KWD", "GBP"):
            with self.subTest(currency):
                self.open(currency)
                did = self.upload("Date,Entry,Type,Account code,Account,Account class,Debit,Credit,Description,Party,"
                                  "Cost centre tags\n2026-10-05,B-1,Bill,6100,Rent,Expense,400.253,0,Rent,Alder Estates,Project: Tower\n"
                                  "2026-10-05,B-1,Bill,1000,Bank current account,Bank,0,400.253,Rent,Alder Estates,\n")["dataset"]["id"]
                centre = self.h.api("POST", f"{self.path}/cost-centres", json={
                    "name": "Tower", "dataset_id": did, "rules": {"include": [{"tag": "Project: Tower"}]}})
                up = self.h.api("POST", f"{self.path}/files/upload", files={
                    "file": ("Budget.docx", document(table=[("Item", "Budget"), ("Rent", "1.250")]))})
                out = self.h.api("POST", f"{self.path}/cost-centres/{centre['id']}/budget/import", json={"file_id": up["file"]["id"]})
                figure = out["assumed_figure"]
                if currency == "GBP":
                    self.assertIsNone(figure)
                else:
                    self.assertEqual((figure["written"], figure["cell"]), ("1.250", "Table 1, row 2, column 2"))
                    self.assertEqual(figure["read"], out["lines"][0]["amount"])


if __name__ == "__main__":
    unittest.main()
