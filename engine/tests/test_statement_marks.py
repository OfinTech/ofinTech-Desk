"""A bank statement whose debit or credit mark is in a column of its own (docs/WANTED.md, the ``ae`` row; issue #47).

The amount has no sign, and "DR" or "CR" stands beside it. The mark was not read, so every payment was money in. The
column is known by what its cells say; a sign the amount already has is never turned; a row whose direction nothing
settles is shown as one that could not be read. The expected figures are worked out by hand, and where a file has a
running balance the movement of the balance is the second opinion.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from desk_engine.analysis.reconcile import detect_columns, mark_of, statement_lines
from desk_engine.close.statement import read_statement, reconcile, statement_proposals
from desk_engine.data.importer import read_workbook, shape
from desk_engine.errors import Invalid

from .helpers import Harness
from .test_assistant_reconciles_and_stops import Base

CORPUS = Path(__file__).resolve().parents[2] / "fixtures" / "statements"

#: The books open at 5,000.00. 5,000.00 + 1,234.56 - 400.00 - 25.00 - 10.00 = 5,799.56.
FILE = ("Date,Description,Amount,Dr/Cr,Balance\n02/11/2026,Receipt,1234.56,CR,6234.56\n"
        "19/11/2026,Rent,400.00,DR,5834.56\n30/11/2026,Overdraft interest,25.00,DR,5809.56\n30/11/2026,Service fee,10.00,DR,5799.56\n")


def read(text: str) -> dict[str, Any]:
    return read_statement(text.encode(), "statement.csv")


def amounts(text: str) -> list[float]:
    return [x["amount"] for x in read(text)["lines"]]


def unread(text: str) -> list[tuple]:
    got = read(text)["unread"]
    assert got["count"] == len(got["rows"])
    return [(r["row"], r["reason"], r["cell"], r["amount"]) for r in got["rows"]]


def assistant(text: str, given: dict[str, str] | None = None) -> tuple[list[float], int]:
    """The same file through the dataset import and the assistant's reader."""
    table = shape(read_workbook(text.encode(), "statement.csv")[0])
    columns = [{"name": c.name, "type": c.type} for c in table.columns]
    cols = detect_columns(columns, given)
    lines, left_out = statement_lines(table.rows, cols, mark_of(columns, table.rows, cols))
    return [round(x["in"] - x["out"], 2) for x in lines], left_out


def table(heading: str, *rows: tuple[str, str]) -> str:
    return f"Date,Description,Amount,{heading}\n" + "".join(
        f"{n:02d}/11/2026,Line {n},{amount},{mark}\n" for n, (amount, mark) in enumerate(rows, start=2))


class Chart:
    def find(self, *_: Any, **__: Any) -> None:
        return None


class TheWholeFile(unittest.TestCase):
    def test_the_month_reconciles(self) -> None:
        ledger = [{"row": 1, "date": "2026-11-02", "debit": 1234.56, "credit": 0, "entry": "J1"},
                  {"row": 2, "date": "2026-11-19", "debit": 0, "credit": 400.0, "entry": "J2"}]
        rec = reconcile(read(FILE), ledger, month="2026-11", month_end="2026-11-30",
                        account={"code": "1000", "name": "Bank"}, book_balance=5834.56, closing_balance=None)
        self.assertEqual((rec["statement_in"], rec["statement_out"], rec["matched"], rec["difference"]),
                         (1234.56, 435.0, 2, 0.0))
        entries, review = statement_proposals(rec, Chart(), "2026-11-30")
        self.assertEqual([(e["kind"], e["amount"]) for e in entries], [("bank_fee", 10.0)])
        self.assertEqual(len(review), 1)                    # interest paid: for a person, never proposed as income
        self.assertIn("-25.00", review[0]["title"])

    def test_the_assistants_reader(self) -> None:
        self.assertEqual(assistant(FILE), ([1234.56, -400.0, -25.0, -10.0], 0))

    def test_the_fixtures_line_by_line_and_against_their_balances(self) -> None:
        for folder, opening, want in (
            ("ae/dr-cr-column", 12000.00, [-25.00, -8200.00, 3150.50, -640.25, 15480.00, -6500.00, -75.25, 850.00]),
            ("us/transaction-type-column", 9000.00, [1.35, -2840.00, 1965.50, -318.45, 742.70, -1500.00, -20.00])):
            with self.subTest(fixture=folder):
                got = read_statement((CORPUS / folder / "statement.csv").read_bytes(), "statement.csv")
                self.assertEqual([x["amount"] for x in got["lines"]], want)
                balance = opening
                for line in reversed(got["lines"]):
                    self.assertAlmostEqual(line["balance"] - balance, line["amount"], places=2)
                    balance = line["balance"]

    def test_the_fixtures_through_the_assistants_reader(self) -> None:
        text = (CORPUS / "us/transaction-type-column/statement.csv").read_text(encoding="utf-8")
        self.assertEqual(assistant(text, {"amount": "Transaction Amount", "date": "Transaction Date"}),
                         ([1.35, -2840.0, 1965.5, -318.45, 742.7, -1500.0, -20.0], 0))


class TheColumn(unittest.TestCase):
    def test_it_is_known_by_its_cells_whatever_its_heading(self) -> None:
        for heading in ("Dr/Cr", "CR/DR", "Type", "Transaction Type", "Indicator", "Debit/Credit", "مدين/دائن", ""):
            for out, into in (("DR", "CR"), ("Dr.", "Cr."), ("D/R", "C/R"), ("debit", "CREDIT"), ("Débit", "Crédit"),
                              ("مدين", "دائن"), ("Debe", "Haber"), ("DBIT", "CRDT")):
                with self.subTest(heading=heading, out=out):
                    text = table(heading, ("1000.00", into), ("400.00", out))
                    self.assertEqual((amounts(text), unread(text)), ([1000.0, -400.0], []))
                    if heading:         # the dataset import takes a row with an empty heading for no header
                        self.assertEqual(assistant(text), ([1000.0, -400.0], 0))

    def test_before_the_amount(self) -> None:
        for heading in ("Debit/Credit", "Dr/Cr", "Credit / Debit", "Debit/Credit Amount", "Amount Type"):
            with self.subTest(heading=heading):
                text = (f"Date,Description,{heading},Amount\n02/11/2026,Receipt,CR,1000.00\n"
                        "19/11/2026,Rent,DR,400.00\n")
                self.assertEqual(amounts(text), [1000.0, -400.0])
                self.assertEqual(assistant(text), ([1000.0, -400.0], 0))

    def test_one_letter_only_under_a_heading_that_names_both_sides(self) -> None:
        for heading in ("Dr/Cr", "D/C", "Debit/Credit"):
            text = table(heading, ("1000.00", "C"), ("400.00", "D"))
            self.assertEqual(amounts(text), [1000.0, -400.0], heading)
            self.assertEqual(assistant(text), ([1000.0, -400.0], 0), heading)
        # under "Type" a C can be a cheque and a D a deposit
        self.assertEqual(amounts(table("Type", ("1000.00", "D"), ("400.00", "C"))), [1000.0, 400.0])

    def test_the_mark_of_the_balance_is_not_the_mark_of_the_amount(self) -> None:
        # overdrawn throughout: -500.00 + 200.00 = -300.00, - 50.00 = -350.00. Kotak writes both columns.
        text = ("Date,Description,Amount,Dr / Cr,Balance,Dr / Cr\n02/11/2026,Receipt,200.00,CR,300.00,DR\n"
                "03/11/2026,Fee,50.00,DR,350.00,DR\n")
        self.assertEqual((amounts(text), assistant(text)), ([200.0, -50.0], ([200.0, -50.0], 0)))
        # the amounts have their signs, and the only mark is the balance's
        text = ("Date,Description,Amount,Balance,Dr/Cr\n02/11/2026,Receipt,200.00,100.00,DR\n"
                "03/11/2026,Receipt,150.00,50.00,CR\n04/11/2026,Fee,-10.00,40.00,CR\n")
        self.assertEqual((amounts(text), unread(text)), ([200.0, 150.0, -10.0], []))
        self.assertEqual(assistant(text), ([200.0, 150.0, -10.0], 0))
        # the balance's own heading says so
        text = "Date,Description,Amount,Balance Dr/Cr,Balance\n02/11/2026,Receipt,200.00,DR,300.00\n"
        self.assertEqual((amounts(text), assistant(text)), ([200.0], ([200.0], 0)))

    def test_two_columns_for_the_two_sides_need_no_mark(self) -> None:
        text = ("Date,Description,Withdrawals,Deposits,Balance,Dr/Cr\n02/11/2026,Receipt,,200.00,300.00,DR\n"
                "03/11/2026,Fee,50.00,,350.00,DR\n")
        self.assertEqual((amounts(text), assistant(text)), ([200.0, -50.0], ([200.0, -50.0], 0)))

    def test_words_that_are_not_marks_change_nothing(self) -> None:
        text = table("Type", ("1000.00", "Transfer"), ("400.00", "Debit"))
        self.assertEqual((amounts(text), unread(text)), ([1000.0, 400.0], []))

    def test_the_column_is_not_shown_as_the_description(self) -> None:
        got = read("Date,Details,Payee,Amount\n02/11/2026,CREDIT,Acme,1000.00\n19/11/2026,DEBIT,Landlord,400.00\n")
        self.assertEqual([(x["amount"], x["description"]) for x in got["lines"]], [(1000.0, ""), (-400.0, "")])

    def test_only_rows_with_a_date_say_what_the_column_is(self) -> None:
        text = (FILE + "Date,Description,Amount,Dr/Cr,Balance\n30/11/2026,Card,1.00,DR,5798.56\n"
                       ",Page 1 of 1,,printed,\n").replace("Dr/Cr", "Type")
        self.assertEqual((amounts(text), unread(text)), ([1234.56, -400.0, -25.0, -10.0, -1.0], []))


class ASignIsNeverTurned(unittest.TestCase):
    def test_signs_and_marks_that_agree(self) -> None:
        for minus in ("-400.00", "400.00-", "(400.00)", "400.00 DR"):
            with self.subTest(minus=minus):
                self.assertEqual(amounts(table("Type", ("1000.00", "Credit"), (minus, "Debit"))), [1000.0, -400.0])
        self.assertEqual(assistant(table("Type", ("1000.00", "Credit"), ("-400.00", "Debit"))), ([1000.0, -400.0], 0))

    def test_signs_and_marks_that_disagree_are_shown_and_not_settled(self) -> None:
        text = table("Type", ("1000.00", "Credit"), ("-400.00", "Debit"), ("20.00", "Debit"), ("-30.00", "Credit"))
        self.assertEqual(amounts(text), [1000.0, -400.0])
        self.assertEqual(unread(text), [(4, "direction", "20.00", None), (5, "direction", "-30.00", None)])
        self.assertEqual(assistant(text), ([1000.0, -400.0], 2))

    def test_one_minus_does_not_make_the_other_payments_money_in(self) -> None:
        text = table("Dr/Cr", ("1000.00", "CR"), ("400.00", "DR"), ("-50.00", "DR"))
        self.assertNotIn(400.0, amounts(text))
        self.assertEqual(unread(text), [(3, "direction", "400.00", None)])

    def test_a_column_that_says_the_same_on_every_row_is_not_held_against_the_signs(self) -> None:
        # the kind of account, say: with "Credit" beside every line, the signs are all there is
        for word in ("Credit", "Debit"):
            text = table("Account Type", ("1000.00", word), ("-400.00", word))
            self.assertEqual((amounts(text), unread(text)), ([1000.0, -400.0], []))
            self.assertEqual(assistant(text), ([1000.0, -400.0], 0))

    def test_a_signed_amount_without_a_mark_is_read_as_written(self) -> None:
        text = table("Type", ("1000.00", "Credit"), ("-400.00", "Debit"), ("-5.00", ""), ("7.00", ""))
        self.assertEqual((amounts(text), unread(text)), ([1000.0, -400.0, -5.0, 7.0], []))


class ADirectionNothingSettles(unittest.TestCase):
    def test_a_blank_or_unknown_mark(self) -> None:
        text = table("Dr/Cr", ("1000.00", "CR"), ("400.00", "DR"), ("75.00", ""), ("60.00", "XX"), ("0.00", ""))
        self.assertEqual(amounts(text), [1000.0, -400.0])
        self.assertEqual(unread(text), [(4, "direction", "75.00", None), (5, "direction", "60.00", None)])
        self.assertEqual(assistant(text)[1], 2)

    def test_the_date_is_the_first_thing_said_about_a_row(self) -> None:
        got = unread(FILE + "31/11/2026,Card,4.00,DR,\n31/11/2026,Card,5.00,,\n,Card,6.00,,\n")
        self.assertEqual(got, [(6, "date", "31/11/2026", -4.0), (7, "date", "31/11/2026", None),
                               (8, "no_date", "", None)])

    def test_a_file_whose_marks_all_contradict_the_signs_is_refused_with_the_reason(self) -> None:
        with self.assertRaises(Invalid) as refused:
            read(table("Type", ("400.00", "Debit"), ("-1000.00", "Credit")))
        self.assertIn("money in or money out", refused.exception.message)


class OnTheCloseScreen(unittest.TestCase):
    def test_the_bank_check_stays_a_warning(self) -> None:
        from .test_close import ledger_xlsx

        h = Harness()
        self.addCleanup(h.close)
        ws = h.setup_workspace()
        h.api("POST", f"/api/w/{ws}/cost-centres/ledger/upload", files={"file": ("GL.xlsx", ledger_xlsx())})
        run = h.api("POST", f"/api/w/{ws}/close", json={"month": "2026-09"})["id"]
        # the ledger of test_close: 143,000.00 at 30 September, with a cheque of 2,000.00 not cleared
        rows = ("Date,Details,Amount,Dr/Cr,Balance\n11/09/2026,TRANSFER CUSTOMER A,30000.00,CR,174000.00\n"
                "16/09/2026,ADVISORY LLP,9000.00,DR,165000.00\n28/09/2026,PAYROLL SEPTEMBER,20000.00,DR,145000.00\n")
        for extra, state, count in (("", "ok", 0), ("30/09/2026,CARD,25.00,,\n", "unread", 1)):
            v = h.api("POST", f"/api/w/{ws}/close/{run}/statement",
                      files={"file": ("sep.csv", (rows + extra).encode())})
            check = next(c for c in v["readiness"]["checks"] if c["key"] == "bank")
            self.assertEqual((v["bank"]["matched"], v["bank"]["difference"], check["data"]["state"]), (3, 0.0, state))
            self.assertEqual(v["statement"]["unread"]["count"], count)


class TheAssistantsTool(Base):
    def test_it_names_the_column_and_says_what_was_left_out(self) -> None:
        self.load("bank.csv", "Bank statement October", [
            ["Date", "Description", "Amount", "Dr/Cr", "Balance"],
            ["03/10/2026", "Receipt", "500.00", "CR", "54500.00"],
            ["04/10/2026", "Card", "12.50", "DR", "54487.50"], ["05/10/2026", "Card", "8.00", "", "54479.50"]])
        out = self.call("bank_reconciliation", {})
        self.assertEqual([(x["in"], x["out"]) for x in out.data["bank_only"]], [(500.0, 0.0), (0.0, 12.5)])
        self.assertEqual((out.data["statement"]["columns"]["mark"], out.data["statement"]["unread_rows"]), ("Dr/Cr", 1))
        self.assertIn("1 statement rows were left out", out.for_model())


if __name__ == "__main__":
    unittest.main()
