"""Which mark is the decimal one in an imported file.

"12,500" is twelve thousand five hundred in one country and twelve and a half in another. The import took it for twelve
and a half whenever it was all a file had, so a budget in whole amounts was a thousand times too small. The expected
figures here are written by hand, as a person in that country reads the file.

"400.253" is the same question with a point. In a currency with three decimals it is an ordinary amount, and the import
took it for four hundred thousand. Every company and amount is invented.
"""

from __future__ import annotations

import asyncio
import io
import unittest
from typing import Any

from openpyxl import Workbook

from desk_engine.agent.connector_tools import _import_bytes
from desk_engine.agent.tools import ToolContext
from desk_engine.close.statement import read_statement
from desk_engine.costcentres.budget import parse_docx, parse_xlsx
from desk_engine.data import importer

from .helpers import Harness


def text_file(rows: list[tuple[str, ...]], delimiter: str = ",") -> bytes:
    lines = [("Name", "Value", "Other")[:len(rows[0]) + 1], *((f"line {n}", *r) for n, r in enumerate(rows, 1))]
    return "\n".join(delimiter.join(f'"{c}"' if delimiter in c else c for c in line) for line in lines).encode()


def workbook(rows: list[tuple[str, ...]]) -> bytes:
    wb = Workbook()
    wb.active.append(["Name", "Value", "Other"][:len(rows[0]) + 1])
    for n, r in enumerate(rows, 1):
        wb.active.append([f"line {n}", *r])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def values(data: bytes, name: str = "file.csv", **settings: Any) -> list[list[Any]]:
    return [r[1:] for r in importer.shape(importer.read_workbook(data, name)[0], **settings).rows]


class NumberMarks(unittest.TestCase):
    def reads(self, rows: list[tuple[str, ...]], expected: list[list[Any]], delimiters: str = ",;\t") -> None:
        for d in delimiters:
            with self.subTest(delimiter=d, rows=rows):
                self.assertEqual(values(text_file(rows, d)), expected)
        if "," in delimiters:
            with self.subTest(workbook=rows):
                self.assertEqual(values(workbook(rows), "file.xlsx"), expected)

    def test_whole_amounts_with_a_comma_between_the_thousands(self) -> None:
        self.reads([("12,500", "11,900"), ("8,000", "8,450")], [[12500.0, 11900.0], [8000.0, 8450.0]], ",\t")
        self.reads([("1,000",), ("-2,500",)], [[1000.0], [-2500.0]], ",\t")
        self.reads([("(12,500)",), ("8,000",)], [[-12500.0], [8000.0]], ",\t")

    def test_an_amount_over_a_million_no_longer_makes_the_column_text(self) -> None:
        self.reads([("1,250,000",), ("800,000",), ("640,000",)], [[1250000.0], [800000.0], [640000.0]], ",\t")
        self.reads([("1,25,000",), ("12,500",)], [[125000.0], [12500.0]], ",\t")   # as India writes 125 thousand

    def test_whole_amounts_with_a_point_between_the_thousands(self) -> None:
        self.reads([("1.000",), ("2.500",)], [[1000.0], [2500.0]])
        # "1.1" and "1.2" number the lines of a budget; they do not make its amounts a thousand times smaller
        self.reads([("12.500", "1.1"), ("8.000", "1.2"), ("7.000", "x")],
                   [[12500.0, "1.1"], [8000.0, "1.2"], [7000.0, "x"]])

    def test_three_decimals_after_a_comma_when_the_file_has_a_decimal_comma(self) -> None:
        for price, read in (("1,25", 1.25), ("1.250,50", 1250.5), ("1.250,50 €", 1250.5), ("12,5 %", 0.125),
                            ("1.250,50-", -1250.5), ("0,500", 0.5), ("1.250", 1250.0)):
            self.reads([("12,500", price), ("8,250", price)], [[12.5, read], [8.25, read]])
        # and the numbers of the lines do not outvote it
        for price in ("1,25", "1,25 €"):
            self.reads([("12,500", price), ("8,250", "1.1"), ("7,500", "x")],
                       [[12.5, price], [8.25, "1.1"], [7.5, "x"]])

    def test_semicolons_between_the_fields_mean_a_decimal_comma(self) -> None:
        self.reads([("12,500",), ("8,250",)], [[12.5], [8.25]], ";")

    def test_three_decimals_after_a_point(self) -> None:
        self.reads([("0.125",), ("0.250",)], [[0.125], [0.25]])
        self.reads([("0.750",), ("12.500",), ("7.250",)], [[0.75], [12.5], [7.25]])
        self.reads([("1,250.500",), ("12.500",), ("7.250",)], [[1250.5], [12.5], [7.25]])
        self.reads([("$0.750",), ("$3.459",)], [[0.75], [3.459]])
        # one such code in a file with decimal commas changes none of its amounts
        self.reads([("45,50", "0.100"), ("1.000", "x")], [[45.5, "0.100"], [1000.0, "x"]])

    def test_figures_with_a_currency_a_side_or_a_percent_sign(self) -> None:
        self.reads([("1.200,00 €",), ("45,50 €",)], [[1200.0], [45.5]])
        self.reads([("1 234,56",), ("2 345,60",)], [[1234.56], [2345.6]])
        self.reads([("1.200,00 DR",), ("45,50 CR",)], [[-1200.0], [45.5]])
        self.reads([("$12,500",), ("$8,000",)], [[12500.0], [8000.0]])
        self.reads([("45,50", "USD 10.50"), ("9,20", "x")], [[45.5, "USD 10.50"], [9.2, "x"]])

    def test_the_number_of_a_document_is_not_an_amount(self) -> None:
        for one, other in (("INV-1001", "INV-1002"), ("INV-0012", "INV-12"), ("INV 1001", "PAY 7"), ("INV1001", "REF1002")):
            self.reads([(one, "10.50"), (other, "9.20")], [[one, 10.5], [other, 9.2]])

    def test_a_currency_in_front_of_an_amount_is_still_read(self) -> None:
        self.reads([("SAR 1,200.50", "SAR -80"), ("KWD12.250", "SAR-80"), ("RMB 300", "SAR (80)")],
                   [[1200.5, -80.0], [12.25, -80.0], [300.0, -80.0]])

    def test_arabic_marks_say_which_they_are(self) -> None:
        self.reads([("١٢٬٥٠٠",), ("٨٬٠٠٠",)], [[12500.0], [8000.0]])
        self.reads([("١٢٣٤٫٥٠",), ("٨٬٠٠٠",)], [[1234.5], [8000.0]])

    def test_the_setting_wins_over_everything_in_the_file(self) -> None:
        whole, european = text_file([("12,500",)]), text_file([("1.234,50",), ("12,500",)], ";")
        self.assertEqual(values(whole, decimal_comma=True), [[12.5]])
        self.assertEqual(values(whole, decimal_comma=False), [[12500.0]])
        self.assertEqual(values(european, decimal_comma=False)[1], [12500.0])
        self.assertEqual(values(text_file([("0.750",), ("1.000",)]), decimal_comma=True), [[750.0], [1000.0]])

    def test_a_reading_that_nothing_settled_is_kept_with_the_table(self) -> None:
        def assumed(rows: list[tuple[str, ...]], d: str = ",", **settings: Any) -> Any:
            return importer.shape(importer.read_workbook(text_file(rows, d), "f.csv")[0], **settings).assumed

        self.assertEqual(assumed([("12,500",), ("8,000",)]), ("12,500", 12500.0))
        self.assertEqual(assumed([("1.000",), ("2.500",)]), ("1.000", 1000.0))
        self.assertEqual(assumed([("1.250", "12,500")]), ("1.250", 1250.0))
        self.assertIsNone(assumed([("12,500",), ("8,000.50",)]))
        self.assertIsNone(assumed([("12,500",)], ";"))
        self.assertIsNone(assumed([("0.750",), ("1.250",)]))
        self.assertIsNone(assumed([("100",), ("250",)]))
        self.assertIsNone(assumed([("12,500",)], decimal_comma=True))
        self.assertIsNone(assumed([("1.100", "Rent"), ("Cash", "Rent"), ("Bank", "Rent")]), "a code in a text column")

    def test_a_statement_of_whole_amounts_is_read_in_thousands_too(self) -> None:
        data = b'Date,Description,Amount\n2026-11-02,Receipt,"1,000"\n2026-11-19,Rent,"-2,500"\n'
        self.assertEqual([x["amount"] for x in read_statement(data, "s.csv")["lines"]], [1000.0, -2500.0])

    def test_what_a_statement_assumes_is_as_before(self) -> None:
        cells = ["1250.50", "99.10", "45,50", "0.100", "0.200", "400.253"]
        self.assertEqual(importer.money_decimal_comma(cells), (True, None))


DINARS, POUNDS = 3, 2                          # the decimals of the workspace's currency


class ThreeDecimals(unittest.TestCase):
    def reads(self, rows: list[tuple[str, ...]], places: int, expected: list[list[Any]], assumed: Any = None,
              kinds: str = ",;\tx", **settings: Any) -> None:
        """The rows in a file of each kind (what separates the fields, or x for a workbook of text cells), and the
        figure that was assumed."""
        for kind in kinds:
            with self.subTest(kind=kind, rows=rows, places=places):
                data, name = (workbook(rows), "f.xlsx") if kind == "x" else (text_file(rows, kind), "f.csv")
                table = importer.shape(importer.read_workbook(data, name)[0], places=places, **settings)
                self.assertEqual([r[1:] for r in table.rows], expected)
                self.assertEqual(table.assumed, assumed)

    def test_a_file_of_nothing_else(self) -> None:
        rows = [("400.253", "27.778"), ("1.500", "310.004")]
        self.reads(rows, DINARS, [[400.253, 27.778], [1.5, 310.004]], ("400.253", 400.253))
        self.reads(rows, POUNDS, [[400253.0, 27778.0], [1500.0, 310004.0]], ("400.253", 400253.0))

    def test_a_figure_that_can_only_have_a_decimal_point(self) -> None:
        rows = [("5000.004",), ("400.253",), ("27.778",)]
        self.reads(rows, DINARS, [[5000.004], [400.253], [27.778]])
        # the two others outvote it, as they always did, and now the page says so
        self.reads(rows, POUNDS, [[5000004.0], [400253.0], [27778.0]], ("400.253", 400253.0))
        self.reads(rows[:2], POUNDS, [[5000.004], [400.253]])

    def test_a_figure_with_a_decimal_comma(self) -> None:
        for places in (DINARS, POUNDS):
            self.reads([("1.250,50",), ("1.000",)], places, [[1250.5], [1000.0]])
            self.reads([("45,50",), ("1.000",), ("400.253",)], places, [[45.5], [1000.0], [400253.0]])
            self.reads([("45,50 €",), ("1.000",)], places, [[45.5], [1000.0]], ("1.000", 1000.0))

    def test_a_comma_before_three_digits_is_read_as_before(self) -> None:
        for places in (DINARS, POUNDS):
            self.reads([("12,500",), ("8,000",)], places, [[12500.0], [8000.0]], ("12,500", 12500.0), ",\tx")
            self.reads([("12,500",), ("8,250",)], places, [[12.5], [8.25]], None, ";")

    def test_semicolons_and_points_are_put_to_the_vote(self) -> None:
        # one code in a column of text does not make the amounts a thousand times larger
        self.reads([("12,500", "1.100"), ("8,250", "x"), ("7,125", "y")], DINARS,
                   [[12.5, "1.100"], [8.25, "x"], [7.125, "y"]], ("12,500", 12.5), ";")
        self.reads([("12,500", "0.750"), ("8,250", "x")], DINARS, [[12.5, "0.750"], [8.25, "x"]], ("12,500", 12.5), ";")
        # as many of one as of the other, or more points: the point
        for other in ("400.253", "KWD 400.253"):
            self.reads([("12,500", other)], DINARS, [[12500.0, 400.253]], ("12,500", 12500.0))
        self.reads([("12,500",), ("400.253",), ("(27.778)",)], DINARS, [[12500.0], [400.253], [-27.778]],
                   ("12,500", 12500.0))
        self.reads([("12,500",), ("1250.50",)], DINARS, [[12500.0], [1250.5]], ("12,500", 12500.0), ";")
        self.reads([("12,500",), ("1250.50",)], POUNDS, [[12500.0], [1250.5]], None, ";")

    def test_signs_and_brackets(self) -> None:
        rows = [("-400.253",), ("(27.778)",), ("310.004-",)]
        self.reads(rows, DINARS, [[-400.253], [-27.778], [-310.004]], ("-400.253", -400.253))
        self.reads(rows, POUNDS, [[-400253.0], [-27778.0], [-310004.0]], ("-400.253", -400253.0))
        self.reads([("(400.253)",), ("(27.778)",)], DINARS, [[-400.253], [-27.778]], ("(400.253)", -400.253))

    def test_an_arabic_mark_is_not_assumed(self) -> None:
        for places in (DINARS, POUNDS):
            self.reads([("٤٠٠٫٢٥٣",), ("٢٧٫٧٧٨",)], places, [[400.253], [27.778]])

    def test_the_setting_wins(self) -> None:
        for places in (DINARS, POUNDS):
            self.reads([("400.253",), ("5000.004",)], places, [[400253.0], [5000004.0]], decimal_comma=True)
            self.reads([("400.253",), ("27.778",)], places, [[400.253], [27.778]], decimal_comma=False)

    def test_a_budget_in_word_and_in_text_cells(self) -> None:
        from docx import Document

        def both(*amounts: str) -> list[tuple[str, bytes]]:
            table = [("Item", "Budget"), *zip(("Rent", "Paper", "Total"), amounts, strict=True)]
            book, doc, files = Workbook(), Document(), []
            cells = doc.add_table(rows=len(table), cols=2)
            for n, row in enumerate(table):
                book.active.append(row)
                for c, text in enumerate(row):
                    cells.cell(n, c).text = text
            for kind, file in (("word", doc), ("excel", book)):
                out = io.BytesIO()
                file.save(out)
                files.append((kind, out.getvalue()))
            return files

        for amounts, places, expected in ((("400.253", "KWD 27.778", "428.031"), DINARS, [400.253, 27.778]),
                                          (("400.253", "27.778", "428.031"), POUNDS, [400253.0, 27778.0]),
                                          (("1.250,50", "1.000", "2.250,50"), DINARS, [1250.5, 1000.0]),
                                          (("12,500", "8,000", "20,500"), DINARS, [12500.0, 8000.0])):
            for kind, data in both(*amounts):
                with self.subTest(kind=kind, amounts=amounts, places=places):
                    read = parse_docx(data, places) if kind == "word" else parse_xlsx(data, places=places)
                    self.assertEqual([x["amount"] for x in read["lines"]], expected)
                    self.assertIn("add up to the file's total", read["check"])


class Imports(unittest.TestCase):
    BUDGET = b'Department,Budget,Actual\nSales,"12,500","11,900"\nMarketing,"8,000","8,450"\n'

    def setUp(self) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)
        self.ws = self.h.setup_workspace(with_model=False)

    def currency(self, code: str) -> None:
        self.h.api("PATCH", f"/api/w/{self.ws}", json={"base_currency": code})

    def test_a_ledger_in_dinars_from_the_data_page_to_the_balance_sheet(self) -> None:
        # A sale of 400.253 on credit, 150.128 of it received, and a rent of 27.778.
        ledger = b"""Date,Entry,Type,Account code,Account,Account class,Debit,Credit,Description,Party,Cost centre tags
2026-10-05,S-1,Invoice,1200,Receivables,Receivable,400.253,0,Sale,Larkspur,
2026-10-05,S-1,Invoice,4000,Sales,Income,0,400.253,Sale,Larkspur,
2026-10-12,P-1,Receipt,1000,Bank current account,Bank,150.128,0,Receipt,Larkspur,
2026-10-12,P-1,Receipt,1200,Receivables,Receivable,0,150.128,Receipt,Larkspur,
2026-10-20,R-1,Payment,6100,Rent,Expense,27.778,0,Rent,Alder Estates,
2026-10-20,R-1,Payment,1000,Bank current account,Bank,0,27.778,Rent,Alder Estates,
"""
        path = f"/api/w/{self.ws}"
        for code, scale, owed, cash in (("KWD", 1, 250.125, 122.35), ("GBP", 1000, 250125.0, 122350.0)):
            with self.subTest(code):
                self.currency(code)
                amounts = [[round(a * scale, 3), round(b * scale, 3)] for a, b in (
                    (400.253, 0), (0, 400.253), (150.128, 0), (0, 150.128), (27.778, 0), (0, 27.778))]
                assumed = {"written": "400.253", "read": amounts[0][0]}
                up = self.h.api("POST", f"{path}/imports", files={"file": ("gl.csv", ledger)})
                at = f"{path}/imports/{up['upload_id']}"
                for shown in (up["sheets"][0], self.h.api("POST", f"{at}/preview", json={})):
                    self.assertEqual([r[6:8] for r in shown["rows"]], amounts)
                    self.assertEqual(shown["assumed_figure"], assumed)
                chosen = self.h.api("POST", f"{at}/preview", json={"decimal_comma": False})
                self.assertEqual((chosen["rows"][0][6], chosen["assumed_figure"]), (400.253, None))
                ds = self.h.api("POST", f"{at}/commit", json={"name": f"Ledger {code}"})
                stored = self.h.api("GET", f"{path}/datasets/{ds['id']}")["rows"]
                self.assertEqual([(list(r.values()) if isinstance(r, dict) else r)[6:8] for r in stored], amounts)
                page = self.h.api("GET", f"{path}/overview/statements?periods=1")
                sheet = {r["measure"]: r["values"] for s in page["balance_sheet"]["sections"] for r in s["rows"]}
                self.assertEqual((sheet["receivables"], sheet["cash"]), ([owed], [cash]))
                self.h.api("DELETE", f"{path}/datasets/{ds['id']}", expect=204)

    def test_an_invoice_of_an_imported_ledger_is_found_by_its_number(self) -> None:
        rows = ["Date,Entry,Type,Account code,Account,Account class,Debit,Credit,Description,Party,Cost centre tags"]
        for day, number, amount in (("05", "INV-0012", 700), ("19", "INV-12", 300)):      # two series of an invented company
            rows += [f"2026-10-{day},{number},Invoice,1100,Trade debtors,Receivable,{amount},0,Sale,Larkspur,",
                     f"2026-10-{day},{number},Invoice,4000,Sales,Income,0,{amount},Sale,Larkspur,"]
        up = self.h.api("POST", f"/api/w/{self.ws}/imports", files={"file": ("gl.csv", "\n".join(rows).encode())})
        self.h.api("POST", f"/api/w/{self.ws}/imports/{up['upload_id']}/commit",
                   json={"name": "General ledger", "sheet": None, "header_row": 0})
        workspace = dict(self.h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,)))
        for number, amount in (("INV-0012", 700.0), ("INV-12", 300.0)):
            found = self.h.engine.statements.ledger_entries(self.ws, workspace, entry=number)["entries"]
            self.assertEqual([(e["entry"], e["lines"][0]["debit"]) for e in found], [(number, amount)])

    def test_the_data_page_previews_it_and_its_setting_wins(self) -> None:
        up = self.h.api("POST", f"/api/w/{self.ws}/imports", files={"file": ("budget.csv", self.BUDGET)})
        self.assertEqual(up["sheets"][0]["rows"], [["Sales", 12500.0, 11900.0], ["Marketing", 8000.0, 8450.0]])
        again = self.h.api("POST", f"/api/w/{self.ws}/imports/{up['upload_id']}/preview", json={"decimal_comma": True})
        self.assertEqual(again["rows"], [["Sales", 12.5, 11.9], ["Marketing", 8.0, 8.45]])

    def assistant(self, data: bytes) -> tuple[str, list[list[Any]]]:
        """What the assistant is told after it imports an attachment or a Drive file, and what the dataset holds."""
        db = self.h.engine.db
        ctx = ToolContext(self.h.engine, db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,)),
                          db.scalar("SELECT user_id FROM members WHERE workspace_id = ?", (self.ws,)))
        out = asyncio.run(_import_bytes(ctx, data, "budget.csv", None, None, "gmail", {}))
        res = self.h.api("GET", f"/api/w/{self.ws}/datasets/{out.data['dataset_id']}")
        return out.text, res["rows"]

    def test_the_assistant_reads_it_the_same_and_says_it_was_assumed(self) -> None:
        said, rows = self.assistant(self.BUDGET)
        self.assertEqual([list(r.values()) if isinstance(r, dict) else r for r in rows],
                         [["Sales", 12500.0, 11900.0], ["Marketing", 8000.0, 8450.0]])
        self.assertIn("“12,500” was read as 12500", said)
        said, _ = self.assistant(self.BUDGET.replace(b"8,450", b"8,450.25"))
        self.assertNotIn("was read as", said)

    def test_the_assistant_reads_three_decimals_in_dinars(self) -> None:
        for code, rent, paper in (("KWD", 400.253, 27.778), ("GBP", 400253.0, 27778.0)):
            with self.subTest(code):
                self.currency(code)
                said, rows = self.assistant(b"Item,Budget\nRent,400.253\nPaper,27.778\n")
                self.assertEqual([list(r.values()) if isinstance(r, dict) else r for r in rows],
                                 [["Rent", rent], ["Paper", paper]])
                self.assertIn(f"“400.253” was read as {rent:g}", said)


if __name__ == "__main__":
    unittest.main()
