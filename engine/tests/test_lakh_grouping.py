"""Amounts grouped in lakh and crore, as India, Pakistan, Nepal and Bangladesh write them: 1,23,456.00 is 123,456.00.

The commas were always taken out, so such a figure alone was read rightly. What it did not do was show that the comma
groups: beside "12,500" the file was said to be undecided, and with semicolons between the fields the whole column was
imported as text. The expected figures are written by hand.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from desk_engine.close.statement import read_statement
from desk_engine.data.importer import guess_decimal_comma, parse_number, read_workbook, shape
from desk_engine.errors import Invalid

from .test_statement_decimal_comma import amounts, read, table

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "statements" / "in" / "lakh-crore-grouping"


def imported(text: str) -> tuple[str, list[Any], Any]:
    t = shape(read_workbook(text.encode(), "file.csv")[0])
    return t.columns[2].type, [r[2] for r in t.rows], t.assumed


class LakhAndCrore(unittest.TestCase):
    def both(self, written: tuple[str, ...], want: list[float]) -> None:
        for d in ",;\t":
            with self.subTest(delimiter=d, written=written):
                text = table(*written, delimiter=d)
                self.assertEqual(amounts(text), want)
                self.assertEqual(imported(text), ("number", want, None))
                self.assertIsNone(read(text)["assumed_figure"])

    def test_read_to_the_cent(self) -> None:
        self.both(("1,23,456.00", "12,34,56,789.50", "-1,00,000"), [123456.0, 123456789.5, -100000.0])
        self.both(("₹1,23,456.75", "(1,00,000.00)", "1,00,000.25 DR"), [123456.75, -100000.0, -100000.25])

    def test_a_lakh_figure_settles_the_ones_that_read_two_ways(self) -> None:
        self.both(("1,23,456.00", "12,500", "13,500", "14,500"), [123456.0, 12500.0, 13500.0, 14500.0])
        self.both(("1,00,000", "12.500", "13.500"), [100000.0, 12.5, 13.5])

    def test_the_other_groupings_are_read_as_before(self) -> None:
        self.both(("1,234,567.00", "12,500"), [1234567.0, 12500.0])
        self.both(("1.234.567,00", "12.500"), [1234567.0, 12500.0])

    def test_a_date_or_a_list_of_numbers_is_not_a_lakh_figure(self) -> None:
        for text in ("1,2,345", "123,45,678", "1,23,45", "1,23,4567"):
            with self.subTest(text=text):
                self.assertEqual(guess_decimal_comma([[text]]), (False, False))
        self.assertEqual(parse_number("1,23,456"), 123456.0)

    def test_the_fixture_against_its_balances(self) -> None:
        lines = read_statement((FIXTURE / "statement.csv").read_bytes(), "statement.csv")["lines"]
        self.assertEqual([x["amount"] for x in lines],
                         [10000000.0, -1234567.5, -85000.0, 123456.0, -205310.0, 9999.5, -590.0])
        balance = 250000.0
        for line in lines:
            self.assertAlmostEqual(line["balance"] - balance, line["amount"], places=2)
            balance = line["balance"]


class TwoGroupingsInOneColumn(unittest.TestCase):
    def test_the_file_is_refused_and_both_figures_are_named(self) -> None:
        for written in (("1,23,456.00", "1,234,567.00"), ("123,456.00", "12,500", "-1,00,000"),
                        ("₹1,23,456.00", "1,234,567.00 DR")):
            for d in ",;\t":
                for reader in (read, imported):
                    with self.subTest(written=written, delimiter=d, reader=reader.__name__):
                        with self.assertRaises(Invalid) as raised:
                            reader(table(*written, delimiter=d))
                        said = str(raised.exception)
                        self.assertIn("“Amount”", said)
                        self.assertIn(written[0], said)
                        self.assertIn(written[-1], said)

    def test_found_wherever_it_stands_in_the_file(self) -> None:
        rows = "".join('02/11/2026,Line,"1,23,456.00"\n' for _ in range(700))
        text = f'Date,Description,Amount\n{rows}03/11/2026,Line,"1,234,567.00"\n'
        self.assertRaises(Invalid, read, text)
        self.assertRaises(Invalid, imported, text)

    def test_figures_that_are_the_same_in_both_are_not_a_mix(self) -> None:
        self.assertEqual(amounts(table("1,23,456.00", "12,500.00", "1,000", "999.50")), [123456.0, 12500.0, 1000.0, 999.5])

    def test_each_column_is_asked_on_its_own_and_text_is_not_asked(self) -> None:
        got = read(table("1,23,456.00|1,234,567.00", heading="Amount|Balance"))
        self.assertEqual((got["lines"][0]["amount"], got["lines"][0]["balance"]), (123456.0, 1234567.0))
        text = 'Date,Description,Amount\n02/11/2026,"1,23,456.00",5.00\n03/11/2026,"1,234,567.00",6.00\n04/11/2026,a,7.00\n'
        self.assertEqual(amounts(text), [5.0, 6.0, 7.0])
        self.assertEqual(imported(text)[1], [5.0, 6.0, 7.0])


if __name__ == "__main__":
    unittest.main()
