"""A bank statement whose amounts have a decimal comma (docs/WANTED.md, the ``de``, ``fr``, ``es`` and ``it`` row).

Every table was read with the point as the decimal mark, so 1.234,56 was 1.23 and 45,50 was 4,550. The figures of the
money columns now settle one mark for the whole statement. What was read rightly before must not move: thousands with
a comma, and three decimals after a point, as banks in Kuwait, Bahrain, Oman and Jordan write them. The expected figures
are written by hand, and where a file has a running balance the movement of the balance is the second opinion.
"""

from __future__ import annotations

import io
import unittest
from pathlib import Path
from typing import Any

from openpyxl import Workbook

from desk_engine.analysis.reconcile import detect_columns, mark_of, statement_lines
from desk_engine.close.statement import read_statement, reconcile
from desk_engine.data.importer import read_workbook, shape

from .helpers import Harness
from .test_close import ledger_xlsx

CORPUS = Path(__file__).resolve().parents[2] / "fixtures" / "statements"

#: The books open at 5,000.00. 5,000.00 + 1,234.56 - 850.00 - 45.50 = 5,339.06.
FILE = ("Fecha;Concepto;Importe;Saldo\n02/11/2026;Cobro;1.234,56;6.234,56\n05/11/2026;Alquiler;-850,00;5.384,56\n"
        "30/11/2026;Comision;-45,50;5.339,06\n")


def table(*amounts: str, delimiter: str = ",", heading: str = "Amount") -> str:
    """One line for each amount; an amount may be several cells, written with a bar between them."""
    rows = [heading.split("|"), *(a.split("|") for a in amounts)]
    first = [["Date", "Description"], *([f"{n:02d}/11/2026", f"Line {n}"] for n in range(2, len(rows) + 1))]
    return "\n".join(delimiter.join(f'"{c}"' if delimiter in c else c for c in a + b)
                     for a, b in zip(first, rows, strict=True)) + "\n"


def read(text: str) -> dict[str, Any]:
    return read_statement(text.encode(), "statement.csv")


def amounts(text: str) -> list[float]:
    got = read(text)
    assert got["unread"]["count"] == 0, got["unread"]
    return [x["amount"] for x in got["lines"]]


def unread(text: str) -> list[tuple]:
    return [(r["row"], r["reason"], r["cell"]) for r in read(text)["unread"]["rows"]]


def assistant(text: str) -> list[tuple]:
    """The same file through the dataset import and the assistant's reader."""
    t = shape(read_workbook(text.encode(), "statement.csv")[0])
    columns = [{"name": c.name, "type": c.type} for c in t.columns]
    cols = detect_columns(columns)
    lines, left_out = statement_lines(t.rows, cols, mark_of(columns, t.rows, cols))
    assert left_out == 0
    return [(round(x["in"] - x["out"], 2), x["balance"]) for x in lines]


class TheWholeFile(unittest.TestCase):
    def test_the_month_reconciles(self) -> None:
        ledger = [{"row": 1, "date": "2026-11-02", "debit": 1234.56, "credit": 0, "entry": "J1"},
                  {"row": 2, "date": "2026-11-05", "debit": 0, "credit": 850.0, "entry": "J2"}]
        rec = reconcile(read(FILE), ledger, month="2026-11", month_end="2026-11-30",
                        account={"code": "1000", "name": "Bank"}, book_balance=5384.56, closing_balance=None)
        self.assertEqual((rec["statement_in"], rec["statement_out"], rec["closing_balance"], rec["matched"],
                          rec["difference"]), (1234.56, 895.5, 5339.06, 2, 0.0))

    def test_the_fixtures_line_by_line_and_against_their_balances(self) -> None:
        for folder, opening, newest_first, want in (
            ("es/decimal-comma", 8450.00, False, [1234.56, -1150.00, -12.50, -45.90, 12500.00, -7820.35, 0.87]),
            ("fr/decimal-comma-two-columns", 3100.00, True, [-8.40, -5900.00, 815.60, -37.25, -980.00, 2640.00])):
            with self.subTest(fixture=folder):
                data = (CORPUS / folder / "statement.csv").read_bytes()
                lines = read_statement(data, "statement.csv")["lines"]
                self.assertEqual([x["amount"] for x in lines], want)
                self.assertEqual(assistant(data.decode()), [(x["amount"], x["balance"]) for x in lines])
                balance = opening
                for line in reversed(lines) if newest_first else lines:
                    self.assertAlmostEqual(line["balance"] - balance, line["amount"], places=2)
                    balance = line["balance"]

    def test_the_text_cells_of_a_workbook(self) -> None:
        wb = Workbook()
        for row in (("Fecha", "Concepto", "Importe", "Saldo"), ("02/11/2026", "Cobro", "1.234,56", 6234.56),
                    ("05/11/2026", "Alquiler", "-850,00", 5384.56)):
            wb.active.append(row)
        out = io.BytesIO()
        wb.save(out)
        lines = read_statement(out.getvalue(), "statement.xlsx")["lines"]
        self.assertEqual([(x["amount"], x["balance"]) for x in lines], [(1234.56, 6234.56), (-850.0, 5384.56)])


class TheMark(unittest.TestCase):
    def test_every_way_the_sign_is_written(self) -> None:
        for d in ",;\t":
            for minus in ("-1.234,56", "1.234,56-", "(1.234,56)", "1.234,56 DR", "-1 234,56", "-1234,56", "-1.234,56 €"):
                with self.subTest(delimiter=d, minus=minus):
                    self.assertEqual(amounts(table("45,50", minus, delimiter=d)), [45.5, -1234.56])

    def test_marks_in_a_column_of_their_own(self) -> None:
        text = table("1.234,56|CR", "45,50|DR", heading="Amount|Dr/Cr", delimiter=";")
        self.assertEqual(amounts(text), [1234.56, -45.5])
        # an amount with a sign keeps it: the mark says the same and does not turn it
        text = table("2.000.000,50|CR", "-1.234.567,00|DR", "-|CR", heading="Amount|Dr/Cr", delimiter=";")
        self.assertEqual(amounts(text), [2000000.5, -1234567.0])
        self.assertEqual([x for x, _ in assistant(text)], [2000000.5, -1234567.0, 0.0])

    def test_one_figure_settles_it_for_the_others(self) -> None:
        self.assertEqual(amounts(table("12.500", "8,75")), [12500.0, 8.75])
        self.assertEqual(amounts(table("12,500", "0,750")), [12.5, 0.75])
        # the balance is one of the money columns
        self.assertEqual(amounts(table("1.000|9.250,75", heading="Amount|Balance")), [1000.0])
        # and what is written in the description, or in a row without a date, is not asked
        self.assertEqual(amounts("Date,Description,Amount\n,,\"1,5\"\n02/11/2026,\"12,5\",\"12,500\"\n"), [12500.0])

    def test_the_total_under_the_table_is_not_a_line_that_was_lost(self) -> None:
        text = "Date;Description;Amount\n02/11/2026;Receipt;1.234,56\n05/11/2026;Rent;-850,00\n;Total;384,56\n"
        self.assertEqual((amounts(text), unread(text)), ([1234.56, -850.0], []))


class WhatMustNotChange(unittest.TestCase):
    def test_thousands_with_a_comma(self) -> None:
        for d in ",;\t":                    # semicolons alone show nothing here: each of these was read rightly
            with self.subTest(delimiter=d):
                self.assertEqual(amounts(table("12,500", "-8,000", delimiter=d)), [12500.0, -8000.0])
                self.assertEqual(amounts(table("12,500", "8,000", "9,000", "8,000.50", delimiter=d)),
                                 [12500.0, 8000.0, 9000.0, 8000.5])
        self.assertEqual(amounts(table("1,234.50", "45.50", "12,500", delimiter=";")), [1234.5, 45.5, 12500.0])
        self.assertEqual(amounts(table("1,23,456.00", "12,500", "1,23,000")), [123456.0, 12500.0, 123000.0])  # lakh

    def test_three_decimals_after_a_point(self) -> None:
        for d in ",;\t":
            with self.subTest(delimiter=d):
                self.assertEqual(amounts(table("12.500", "-8.250", delimiter=d)), [12.5, -8.25])
                self.assertEqual(amounts(table("12.500", "-8.250", "100.250", "1500.250", delimiter=d)),
                                 [12.5, -8.25, 100.25, 1500.25])
                self.assertEqual(amounts(table("0.750", "1,250.500", "12.500", delimiter=d)), [0.75, 1250.5, 12.5])


class WhenNothingSettlesIt(unittest.TestCase):
    """As before, but no longer in silence: the first figure that reads two ways, as written and as read."""

    def test_the_first_such_figure_is_kept(self) -> None:
        for rows, want in ((("850", "-12,500", "8,000"), ("-12,500", -12500.0)), (("12.500", "8.250"), ("12.500", 12.5)),
                           (("(12,500)", "850"), ("(12,500)", -12500.0)), (("12,500 DR", "850 CR"), ("12,500 DR", -12500.0))):
            with self.subTest(rows=rows):
                got = read(table(*rows, delimiter=";"))["assumed_figure"]
                self.assertEqual((got["written"], got["read"]), want)

    def test_nothing_is_said_when_a_figure_settles_it_or_none_reads_two_ways(self) -> None:
        for rows in (("12,500", "45.50"), ("12.500", "45,50"), ("12.500", "0.750"), ("850", "45.50"), ("850", "900"),
                     ("1,250,000", "12,500"), ("١٢٬٥٠٠", "٨٥٠")):
            with self.subTest(rows=rows):
                self.assertIsNone(read(table(*rows))["assumed_figure"])

    def test_the_close_screen_is_told(self) -> None:
        h = Harness()
        self.addCleanup(h.close)
        ws = h.setup_workspace()
        h.api("POST", f"/api/w/{ws}/cost-centres/ledger/upload", files={"file": ("GL.xlsx", ledger_xlsx())})
        run = h.api("POST", f"/api/w/{ws}/close", json={"month": "2026-09"})
        for amount, want in (("12,500", {"written": "12,500", "read": 12500.0}), ("12,500.00", None)):
            data = f'Date,Description,Amount\n2026-09-07,Receipt,"{amount}"\n'.encode()
            got = h.api("POST", f"/api/w/{ws}/close/{run['id']}/statement", files={"file": ("s.csv", data)})
            self.assertEqual(got["statement"]["assumed_figure"], want)


class TheOtherMark(unittest.TestCase):
    """A figure that contradicts the rest of its statement is shown, not read a hundred times too large."""

    def test_a_point_in_a_statement_with_a_decimal_comma(self) -> None:
        for odd in ("10.50", "-10.5", "1,234.56", "1234.5678"):
            text = table("1.234,56", odd, "45,50", delimiter=";")
            self.assertEqual(([x["amount"] for x in read(text)["lines"]], unread(text)),
                             ([1234.56, 45.5], [(3, "amount", odd)]))

    def test_a_comma_in_a_statement_with_a_decimal_point(self) -> None:
        for odd in ("45,50", "-45,5", "1.234,567"):
            text = table("1,234.56", odd, "45.50", "3.25")
            self.assertEqual(([x["amount"] for x in read(text)["lines"]], unread(text)),
                             ([1234.56, 45.5, 3.25], [(3, "amount", odd)]))

    def test_a_balance_written_the_other_way_is_not_the_closing_balance(self) -> None:
        got = read(table("1.234,56|6.234,56", "-45,50|6189.06", heading="Amount|Balance", delimiter=";"))
        self.assertEqual([x["balance"] for x in got["lines"]], [6234.56, None])
        self.assertEqual(got["closing"]["amount"], 6234.56)


class TheAssistantsReader(unittest.TestCase):
    def test_a_dash_in_the_empty_cells_leaves_the_columns_as_text(self) -> None:
        text = ("Fecha;Concepto;Debe;Haber;Saldo\n02/11/2026;Cobro;-;1.234,56;6.234,56\n"
                "05/11/2026;Alquiler;850,00;-;5.384,56\n30/11/2026;Comision;45,50;-;5.339,06\n")
        self.assertEqual(assistant(text), [(1234.56, 6234.56), (-850.0, 5384.56), (-45.5, 5339.06)])
        text = ("Date,Description,Debit,Credit,Balance\n02/11/2026,Receipt,-,\"1,234.56\",\"6,234.56\"\n"
                "05/11/2026,Rent,850.00,-,\"5,384.56\"\n")
        self.assertEqual(assistant(text), [(1234.56, 6234.56), (-850.0, 5384.56)])

    def test_an_amount_column_that_is_text(self) -> None:
        text = ("Date;Description;Amount;Dr/Cr\n02/11/2026;Receipt;1.234,56;CR\n05/11/2026;Rent;850,00;DR\n"
                "06/11/2026;Note;-;CR\n")
        self.assertEqual([a for a, _ in assistant(text)], [1234.56, -850.0, 0.0])

    def test_a_balance_printed_once_a_day(self) -> None:
        text = table("1.234,56|-", "-850,00|5.384,56", heading="Amount|Balance", delimiter=";")
        self.assertEqual(assistant(text), [(1234.56, None), (-850.0, 5384.56)])


if __name__ == "__main__":
    unittest.main()
