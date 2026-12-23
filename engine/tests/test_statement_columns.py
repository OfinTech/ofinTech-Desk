"""Which column of a bank statement is the amount, and which is the description.

"Debit Amount" and "Credit Amount" are the two sides of the money, and the reader used to take the first of them for
one signed amount column: every payment became money in and every receipt was dropped. The description was found the
same loose way, so a column headed "Transaction Date" or "Details" (which holds only DEBIT or CREDIT in some
exports) stood in for it and a bank fee was not recognised. Issue #47.

The corpus test holds the totals of each fixture; it does not look at the descriptions, so they are held here.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from desk_engine.analysis.reconcile import detect_columns
from desk_engine.close.statement import read_statement, reconcile, statement_proposals

CORPUS = Path(__file__).resolve().parents[2] / "fixtures" / "statements"


def read(text: str) -> dict[str, Any]:
    return read_statement(text.encode(), "statement.csv")


def amounts(text: str) -> list[float]:
    return [x["amount"] for x in read(text)["lines"]]


def texts(text: str) -> list[str]:
    return [x["description"] for x in read(text)["lines"]]


class Chart:
    """A ledger with neither account, so a proposal names the one it would use."""

    def find(self, *_: Any, **__: Any) -> None:
        return None


class Fixtures(unittest.TestCase):
    def lines(self, folder: str) -> list[dict[str, Any]]:
        return read_statement((CORPUS / folder / "statement.csv").read_bytes(), "statement.csv")["lines"]

    def proposed(self, folder: str, closing: float) -> list[tuple[str, float, str]]:
        st = {"lines": self.lines(folder), "closing": None}
        rec = reconcile(st, [], month="2026-11", month_end="2026-11-30", account={"code": "1000", "name": "Bank"},
                        book_balance=0.0, closing_balance=closing)
        return [(e["kind"], e["amount"], e["description"]) for e in statement_proposals(rec, Chart(), "2026-11-30")[0]]

    def test_debit_amount_and_credit_amount_are_the_two_sides(self) -> None:
        folder = "gb/debit-amount-credit-amount"
        self.assertEqual([(x["amount"], x["description"]) for x in self.lines(folder)],
                         [(1450.00, "ALDER JOINERY INV 2041"), (-62.40, "THISTLE STATIONERS"),
                          (-1100.00, "QUAY STREET LETTINGS RENT"), (-8.50, "SERVICE CHARGES"),
                          (2315.75, "BRACKEN HOMES INV 2038"), (-640.25, "TERN TIMBER SUPPLIES"),
                          (-1980.00, "NOVEMBER WAGES"), (500.00, "ALDER JOINERY DEPOSIT")])
        self.assertEqual(self.proposed(folder, 3674.60), [("bank_fee", 8.50, "SERVICE CHARGES")])

    def test_the_description_is_read_before_the_details(self) -> None:
        folder = "us/details-before-description"
        self.assertEqual([x["description"] for x in self.lines(folder)],
                         ["LARCH DENTAL GROUP PAYMENT", "CORNER OFFICE SUPPLY", "MILL ROAD PROPERTIES RENT",
                          "PINE HOLLOW CLINIC PAYMENT", "CITY WATER AND POWER", "NOVEMBER PAYROLL",
                          "LARCH DENTAL GROUP PAYMENT", "MONTHLY SERVICE FEE"])
        self.assertEqual(self.proposed(folder, 8743.65), [("bank_fee", 15.00, "MONTHLY SERVICE FEE")])


class Amounts(unittest.TestCase):
    ROWS = "\n2026-11-02,Receipt,,1200.00\n2026-11-03,Payment,12.50,\n"

    def test_a_pair_whose_headings_also_say_amount(self) -> None:
        for out, into in (("Debit Amount", "Credit Amount"), ("Amount Debit", "Amount Credit"),
                          ("Amount (Debit)", "Amount (Credit)"), ("Withdrawal Amount (INR)", "Deposit Amount (INR)"),
                          ("Debit Amount", "Credit"), ("Importe cargo", "Importe abono"),
                          ("Montant débit", "Montant crédit")):
            with self.subTest(out=out, into=into):
                self.assertEqual(amounts(f"Date,Description,{out},{into}" + self.ROWS), [1200.0, -12.5])

    def test_the_two_sides_in_the_other_order(self) -> None:
        self.assertEqual(amounts("Date,Description,Credit Amount,Debit Amount\n"
                                 "2026-11-02,Receipt,1200.00,\n2026-11-03,Payment,,12.50\n"), [1200.0, -12.5])

    def test_a_balance_that_says_amount_is_not_the_amount(self) -> None:
        got = read("Date,Description,Balance Amount,Debit Amount,Credit Amount\n"
                   "2026-11-02,Receipt,5200.00,,1200.00\n2026-11-03,Payment,5187.50,12.50,\n")
        self.assertEqual([x["amount"] for x in got["lines"]], [1200.0, -12.5])
        self.assertEqual(got["closing"], {"date": "2026-11-03", "amount": 5187.5})

    def test_an_account_column_is_not_a_side_of_the_money(self) -> None:
        # "Debit Account" and "Credit Account" name accounts: the signed amount beside them is the money
        self.assertEqual(amounts("Date,Description,Debit Account,Credit Account,Transaction Amount\n"
                                 "2026-11-02,Receipt,1000,4000,1200.00\n2026-11-03,Payment,6000,1000,-12.50\n"),
                         [1200.0, -12.5])

    def test_one_joined_column_stays_one_signed_column(self) -> None:
        rows = "\n2026-11-02,Receipt,1200.00\n2026-11-03,Payment,12.50-\n"
        for heading in ("Debit/Credit", "Debit / Credit", "Debit/Credit Amount", "Debit / Credit Amount",
                        "Amount (Debit/Credit)", "مدين / دائن", "Debe/Haber"):
            with self.subTest(heading=heading):
                self.assertEqual(amounts(f"Date,Description,{heading}" + rows), [1200.0, -12.5])

    def test_a_signed_amount_beside_an_indicator_is_read_as_written(self) -> None:
        for amount, indicator in (("Amount", "Debit/Credit"), ("Amount", "Credit Debit Indicator"),
                                  ("Transaction Amount", "Credit Debit Indicator")):
            with self.subTest(amount=amount, indicator=indicator):
                self.assertEqual(amounts(f"Date,Description,{amount},{indicator}\n"
                                         "2026-11-02,Receipt,1200.00,CREDIT\n2026-11-03,Payment,-12.50,DEBIT\n"),
                                 [1200.0, -12.5])

    def test_a_column_headed_amount_wins_over_a_pair(self) -> None:
        # the two sides here are in another currency, so the two readings differ
        self.assertEqual(amounts("Date,Description,Debit Amount,Credit Amount,Amount\n"
                                 "2026-11-02,Receipt,,1500.00,1200.00\n2026-11-03,Payment,15.60,,-12.50\n"),
                         [1200.0, -12.5])


class Descriptions(unittest.TestCase):
    def test_description_comes_before_the_other_names_for_it(self) -> None:
        for head, row in (("Date,Details,Description,Amount", "2026-11-03,DEBIT,Monthly fee,-15.00"),
                          ("Date,Reference,Description,Amount", "2026-11-03,00417,Monthly fee,-15.00"),
                          ("Date,Transaction Type,Transaction Description,Amount",
                           "2026-11-03,PAY,Monthly fee,-15.00")):
            with self.subTest(head=head):
                self.assertEqual(texts(f"{head}\n{row}\n"), ["Monthly fee"])

    def test_without_a_description_the_first_of_the_other_names_is_read_as_before(self) -> None:
        for head, row in (("Date,Particulars,Reference,Amount", "2026-11-03,Monthly fee,00417,-15.00"),
                          ("Date,Narrative,Type Description,Amount", "2026-11-03,Monthly fee,PAY,-15.00"),
                          ("Date,البيان,المرجع,المبلغ", "2026-11-03,Monthly fee,00417,-15.00")):
            with self.subTest(head=head):
                self.assertEqual(texts(f"{head}\n{row}\n"), ["Monthly fee"])

    def test_a_column_with_another_job_is_never_the_description(self) -> None:
        for head, row in (("Transaction Date,Amount", "2026-11-03,-15.00"),
                          ("Posting Date,Transaction Date,Amount", "2026-11-03,2026-11-02,-15.00"),
                          ("Date,Transaction Amount", "2026-11-03,-15.00"),
                          ("Date,Amount,Transaction Balance", "2026-11-03,-15.00,85.00")):
            with self.subTest(head=head):
                self.assertEqual(texts(f"{head}\n{row}\n"), [""])


class TheAssistantsReader(unittest.TestCase):
    def test_it_reads_the_description_before_the_details(self) -> None:
        def found(*names: str) -> int:
            return detect_columns([{"name": n, "type": "text"} for n in names])["description"]
        self.assertEqual(found("Details", "Posting Date", "Description", "Amount", "Type", "Balance",
                               "Check or Slip #"), 2)
        self.assertEqual(found("Date", "Details", "Reference", "Amount"), 1)


if __name__ == "__main__":
    unittest.main()
