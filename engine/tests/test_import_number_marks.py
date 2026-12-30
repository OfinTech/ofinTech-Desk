"""Which mark is the decimal one in an imported file.

"12,500" is twelve thousand five hundred in one country and twelve and a half in another. The import took it for twelve
and a half whenever it was all a file had, so a budget in whole amounts was a thousand times too small. The expected
figures here are written by hand, as a person in that country reads the file.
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


class Imports(unittest.TestCase):
    BUDGET = b'Department,Budget,Actual\nSales,"12,500","11,900"\nMarketing,"8,000","8,450"\n'

    def setUp(self) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)
        self.ws = self.h.setup_workspace(with_model=False)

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


if __name__ == "__main__":
    unittest.main()
