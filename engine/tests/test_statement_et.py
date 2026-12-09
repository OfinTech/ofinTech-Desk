"""Ethiopian statement shapes the corpus in fixtures/statements/et does not pin row by row.

A pair of columns headed "Debit Amount" and "Credit Amount" holds the word "amount" in both, and the reader used to
take the first as one signed amount column: every payment out was read as money in. Birr is written "Br" or "ብር"
as well as "ETB", before or after the figure. Amharic headings are read like the English ones.
"""

from __future__ import annotations

import unittest

from desk_engine.close.statement import read_statement
from desk_engine.data.importer import parse_number


def read(text: str) -> dict:
    return read_statement(text.encode("utf-8"), "statement.csv")


class DebitAmountCreditAmount(unittest.TestCase):
    def test_a_debit_amount_and_credit_amount_pair_is_two_sides_not_one_amount(self) -> None:
        got = read("Date,Details,Debit Amount,Credit Amount,Balance\n"
                   "2026-10-01,Fictional receipt,,100.00,600.00\n"
                   "2026-10-02,Fictional payment,40.00,,560.00\n")
        self.assertEqual([100.0, -40.0], [x["amount"] for x in got["lines"]])
        self.assertEqual({"date": "2026-10-02", "amount": 560.0}, got["closing"])

    def test_a_single_amount_column_still_reads_as_one_signed_amount(self) -> None:
        got = read("Date,Details,Amount\n2026-10-01,Fictional fee,-7.00\n2026-10-02,Fictional receipt,9.00\n")
        self.assertEqual([-7.0, 9.0], [x["amount"] for x in got["lines"]])


class Birr(unittest.TestCase):
    def test_birr_written_before_or_after_the_figure(self) -> None:
        for text, want in (("8,318.75 Br", 8318.75), ("Br 1,200.00", 1200.0), ("Br. 7.00", 7.0),
                           ("ብር 45.50", 45.5), ("45.50 ብር", 45.5), ("ETB 1,000.00", 1000.0)):
            with self.subTest(text=text):
                self.assertEqual(want, parse_number(text))


class AmharicHeadings(unittest.TestCase):
    def test_amharic_date_description_out_in_and_balance(self) -> None:
        got = read("ቀን,መግለጫ,ወጪ,ገቢ,ቀሪ ሂሳብ\n"
                   "01/10/2026,የሽያጭ ገቢ,,1000.00,1500.00\n"
                   "14/10/2026,የውሃ ክፍያ,250.00,,1250.00\n")
        self.assertEqual([("2026-10-01", 1000.0, "የሽያጭ ገቢ"), ("2026-10-14", -250.0, "የውሃ ክፍያ")],
                         [(x["date"], x["amount"], x["description"]) for x in got["lines"]])
        self.assertEqual(1250.0, got["closing"]["amount"])


if __name__ == "__main__":
    unittest.main()
