"""A row of a bank statement that cannot be read is counted with its reason, never dropped silently (issue #47).

Every row here has money on it and something wrong with its date or its amount. The reader left such a row out and
said nothing, and because the closing balance is the one on the last line it read, a close without its last rows
could still come out as reconciled.
"""

from __future__ import annotations

import io
import unittest
from typing import Any

from openpyxl import Workbook

from desk_engine.close.statement import read_statement

from .helpers import Harness
from .test_close import ledger_xlsx, statement_csv
from .test_statement_corpus import CORPUS

SIGNED = "Date,Description,Amount,Balance\n"
SIDES = "Date,Description,Debit,Credit,Balance\n"


def read(text: str) -> dict[str, Any]:
    return read_statement(text.encode(), "statement.csv")


def unread(text: str) -> list[tuple]:
    got = read(text)["unread"]
    assert got["count"] == len(got["rows"])
    return [(r["row"], r["reason"], r["cell"], r["amount"]) for r in got["rows"]]


class Counted(unittest.TestCase):
    def test_the_row_reported_on_the_issue(self) -> None:
        got = read(SIGNED + "04/07/2026,Fictional deposit,25.00,125.00\n04/19/2026,Fictional fee,-7.00,118.00\n"
                            "31/04/2026,Fictional typo,-1.00,117.00\n")
        self.assertEqual([(x["date"], x["amount"]) for x in got["lines"]], [("2026-04-07", 25.0), ("2026-04-19", -7.0)])
        self.assertEqual(got["unread"], {"count": 1, "rows": [
            {"row": 4, "reason": "date", "cell": "31/04/2026", "date": None, "amount": -1.0,
             "description": "Fictional typo"}]})

    def test_a_date_that_cannot_be_read(self) -> None:
        for cell in ("Pending", "1447-05-03", "30/09", "20260930"):
            with self.subTest(cell=cell):
                self.assertEqual(unread(f"{SIGNED}01/09/2026,A,10.00,10.00\n{cell},B,-4.00,6.00\n"),
                                 [(3, "date", cell, -4.0)])

    def test_money_on_a_row_without_a_date(self) -> None:
        self.assertEqual(unread(SIDES + "01/09/2026,A,,10.00,10.00\n,B the same day,4.00,,6.00\n"),
                         [(3, "no_date", "", -4.0)])

    def test_an_amount_that_cannot_be_read(self) -> None:
        for cell in ("25.00*", "#REF!", "12.50 / 15.00", "nan"):
            with self.subTest(cell=cell):
                self.assertEqual(unread(f"{SIGNED}01/09/2026,A,10.00,10.00\n02/09/2026,B,{cell},6.00\n"),
                                 [(3, "amount", cell, None)])
        got = read(SIDES + "01/09/2026,A,,10.00,10.00\n02/09/2026,B,-,4.00*,14.00\n")
        self.assertEqual(got["unread"]["rows"], [{"row": 3, "reason": "amount", "cell": "4.00*", "date": "2026-09-02",
                                                  "amount": None, "description": "B"}])

    def test_neither_can_be_read(self) -> None:
        self.assertEqual(unread(SIGNED + "01/09/2026,A,10.00,10.00\n31/09/2026,B,4.00*,6.00\n"),
                         [(3, "date", "31/09/2026", None)])

    def test_all_are_counted_and_the_first_twenty_kept(self) -> None:
        got = read(SIGNED + "01/09/2026,A,10.00,10.00\n" + "31/09/2026,B,-1.00,\n" * 25)["unread"]
        self.assertEqual((got["count"], [r["row"] for r in got["rows"]]), (25, list(range(3, 23))))

    def test_a_workbook(self) -> None:
        wb = Workbook()
        for row in (["Date", "Description", "Amount"], ["01/09/2026", "A", 10], ["31/09/2026", "B", -4], [None, "C", 3]):
            wb.active.append(row)
        buf = io.BytesIO()
        wb.save(buf)
        got = read_statement(buf.getvalue(), "statement.xlsx")["unread"]
        self.assertEqual([(r["row"], r["reason"], r["amount"]) for r in got["rows"]], [(3, "date", -4.0), (4, "no_date", 3.0)])


class NotCounted(unittest.TestCase):
    def test_rows_with_nothing_on_them_to_lose(self) -> None:
        self.assertEqual(unread(
            SIDES + "31/08/2026,Opening balance,,,100.00\n01/09/2026,A,,10.00,110.00\n\n,,,,\n"
            "02/09/2026,A line of zero,0.00,,110.00\n03/09/2026,Dashes,-,–,110.00\nDate,Description,Debit,Credit,Balance\n"
            "04/09/2026,B,4.00,,106.00\n,Closing balance,,,106.00\nPrinted 05/09/2026,,,,\n"), [])
        self.assertEqual(unread(SIGNED + "01/09/2026,A,10.00,10.00\nPending,Zero,0.00,10.00\n,Zero,0.00,10.00\n"), [])

    def test_the_statements_own_total(self) -> None:
        # out 4.00 + 1.50 = 5.50, in 10.00; signed, 10.00 - 4.00 - 1.50 = 4.50
        sides = SIDES + "01/09/2026,A,,10.00,\n02/09/2026,B,4.00,,\n03/09/2026,C,1.50,,\n"
        signed = SIGNED + "01/09/2026,A,10.00,\n02/09/2026,B,-4.00,\n03/09/2026,C,-1.50,\n"
        for text in (sides + "Total,,5.50,10.00,\n", sides + ",TOTALS,5.50,10.00,\n", sides + ",الإجمالي,5.50,10.00,\n",
                     signed + "Total,,4.50,\n"):
            with self.subTest(text=text[-30:]):
                self.assertEqual(unread(text), [])

    def test_a_payment_is_not_taken_for_a_total(self) -> None:
        first = SIGNED + "01/09/2026,A,10.00,10.00\n"
        # says total and is another figure; is the same figure and does not say total
        self.assertEqual(unread(first + ",TOTAL ENERGIES,-4.00,6.00\n"), [(3, "no_date", "", -4.0)])
        self.assertEqual(unread(first + ",A again,10.00,20.00\n"), [(3, "no_date", "", 10.0)])
        # the total of a file with an unreadable row is not what the lines read come to, so it is shown as well
        self.assertEqual([r[0] for r in unread(first + "31/09/2026,B,-4.00,6.00\nTotal,,6.00,\n")], [3, 4])
        sides = SIDES + "01/09/2026,A,,10.00,\n02/09/2026,B,4.00,,\n"
        self.assertEqual([r[0] for r in unread(sides + "Total,,4.00,9.00,\nTotal,,3.00,10.00,\n")], [4, 5])

    def test_no_row_of_the_corpus_or_of_the_close_tests_statement(self) -> None:
        tables = [p for p in CORPUS.rglob("statement.*") if p.suffix in (".csv", ".xlsx")]
        self.assertGreaterEqual(len(tables), 8)
        for path in tables:
            with self.subTest(fixture=path.parent.name):
                self.assertEqual(read_statement(path.read_bytes(), path.name)["unread"], {"count": 0, "rows": []})
        self.assertEqual(read_statement(statement_csv(None), "sep.csv")["unread"]["count"], 0)


class OverTwoRows(unittest.TestCase):
    def test_text_alone_under_a_line_is_the_rest_of_its_description(self) -> None:
        got = read(SIDES + "01/09/2026,PAYMENT TO,4.00,,6.00\n,LARKSPUR,,,\n,FITTINGS,-,–,\n02/09/2026,B,,1.00,7.00\n")
        self.assertEqual([x["description"] for x in got["lines"]], ["PAYMENT TO LARKSPUR FITTINGS", "B"])
        self.assertEqual(got["unread"]["count"], 0)

    def test_text_that_is_not_directly_under_a_line_is_not_added(self) -> None:
        for between in (",,,,\n", "31/09/2026,Lost,1.00,,\n"):
            with self.subTest(between=between):
                got = read(f"{SIDES}01/09/2026,A,4.00,,6.00\n{between},A note,,,\n")
                self.assertEqual([x["description"] for x in got["lines"]], ["A"])

    def test_a_balance_that_moved_with_no_amount_is_not_the_rest_of_a_description(self) -> None:
        first = SIDES + "01/09/2026,A,4.00,,6.00\n"
        self.assertEqual(unread(first + ",B,,,5.00\n"), [(3, "amount", "", None)])
        self.assertEqual(unread(first + "02/09/2026,B,,,5.00\n"), [(3, "amount", "", None)])
        # the closing balance, and the opening one at the end of a file with the newest line first, move nothing
        self.assertEqual(unread(first + ",Closing balance,,,6.00\n"), [])
        self.assertEqual(unread(first + ",Opening balance,,,10.00\n"), [])


class OnTheCloseScreen(unittest.TestCase):
    """The ledger of test_close: 143,000 at 30 September with a 2,000 cheque not cleared. Its bank statement ends on
    146,475 = 145,000 + 1,500 received - 25 charged, and those last two rows are the ones that cannot be read."""

    ROWS = ("Value Date,Details,Money out,Money in,Balance\n31/08/2026,Opening balance,,,144000.00\n"
            "11/09/2026,TRANSFER CUSTOMER A,,30000.00,174000.00\n16/09/2026,ADVISORY LLP,9000.00,,165000.00\n"
            "28/09/2026,PAYROLL SEPTEMBER,20000.00,,145000.00\n")
    BAD = "31/09/2026,TRANSFER FROM ACME TRADING,,1500.00,146500.00\n30/09/2026,MONTHLY SERVICE CHARGE,25.00*,,146475.00\n"

    def setUp(self) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)
        self.ws = self.h.setup_workspace()
        self.h.api("POST", f"/api/w/{self.ws}/cost-centres/ledger/upload", files={"file": ("GL.xlsx", ledger_xlsx())})
        self.run_id = self.h.api("POST", f"/api/w/{self.ws}/close", json={"month": "2026-09"})["id"]

    def add(self, text: str) -> tuple[dict, dict]:
        v = self.h.api("POST", f"/api/w/{self.ws}/close/{self.run_id}/statement", files={"file": ("sep.csv", text.encode())})
        return v, next(c for c in v["readiness"]["checks"] if c["key"] == "bank")

    def test_a_close_that_agrees_without_its_last_rows_is_not_called_reconciled(self) -> None:
        v, check = self.add(self.ROWS + self.BAD)
        self.assertEqual((v["bank"]["closing_balance"], v["bank"]["difference"]), (145000.0, 0.0))
        self.assertEqual((check["status"], check["data"]["state"], check["data"]["unread"]), ("warn", "unread", 2))
        self.assertEqual([(r["row"], r["reason"]) for r in v["statement"]["unread"]["rows"]], [(6, "date"), (7, "amount")])

    def test_the_same_file_corrected(self) -> None:
        v, check = self.add(self.ROWS + self.BAD.replace("31/09", "29/09").replace("*", ""))
        self.assertEqual((v["bank"]["closing_balance"], v["bank"]["difference"], v["statement"]["unread"]["count"]),
                         (146475.0, 0.0, 0))
        self.assertEqual((check["status"], check["data"]["state"]), ("todo", "open"))       # the 1,500 and the 25
        _, check = self.add(self.ROWS)
        self.assertEqual((check["status"], check["data"]["state"]), ("ok", "ok"))

    def test_a_difference_is_still_said_first(self) -> None:
        self.add(self.ROWS + self.BAD)
        v = self.h.api("PUT", f"/api/w/{self.ws}/close/{self.run_id}/statement", json={"closing_balance": 146475})
        self.assertEqual(v["bank"]["difference"], 1475.0)                                    # 1,500 - 25
        self.assertEqual(next(c for c in v["readiness"]["checks"] if c["key"] == "bank")["data"]["state"], "difference")
        self.assertEqual(v["statement"]["unread"]["count"], 2)

    def test_a_statement_added_before_rows_were_counted(self) -> None:
        import json
        self.add(self.ROWS)
        db = self.h.engine.db
        stored = json.loads(db.one("SELECT statement FROM close_runs WHERE id = ?", (self.run_id,))["statement"])
        del stored["parsed"]["unread"]
        db.execute("UPDATE close_runs SET statement = ? WHERE id = ?", (json.dumps(stored), self.run_id))
        v = self.h.api("PUT", f"/api/w/{self.ws}/close/{self.run_id}/statement", json={"closing_balance": None})
        self.assertEqual((v["statement"]["unread"], v["bank"]["unread"]), ({"count": 0, "rows": []}, 0))


if __name__ == "__main__":
    unittest.main()
