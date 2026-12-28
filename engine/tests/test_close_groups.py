"""One bank line that is several ledger lines, and the reverse, in the month-end close (close/statement.py).

The Desk proposes such a group and never accepts it. Worked out by hand on small invented books: five receipts of
300.00 paid in as one deposit of 1,500.00, and one payment of 900.00 that the bank made in three transfers.
"""

from __future__ import annotations

import csv
import io
import os
import random
import time
import unittest
from datetime import date
from typing import Any
from unittest.mock import patch

from openpyxl import Workbook, load_workbook

from desk_engine.close.statement import propose_groups, reconcile

from . import test_close
from .helpers import Harness
from .test_close import AP, AR, BANK, CAPITAL, ledger_xlsx

MONTH = "2026-12"
SAVINGS = ("1010", "Savings", "Bank")
ACCOUNT = {"key": "1000|Bank", "code": "1000", "name": "Bank"}
Line = tuple[int, float, str, str | None]           # day, amount, text or entry number, party

FIVE: list[Line] = [(3, 300.0, f"RCPT-{n}", "Alder Bakery") for n in range(1, 6)]
DEPOSIT: Line = (5, 1500.0, "PAYING IN 0042", None)


def bank(statement: list[Line], book: list[Line], accepted: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    stmt = [{"id": f"s{n}", "row": n, "date": f"{MONTH}-{d:02d}", "amount": a, "description": t, "balance": None}
            for n, (d, a, t, _) in enumerate(statement)]
    lines = [{"row": n, "entry": e or f"row {n}", "date": f"{MONTH}-{d:02d}", "debit": max(a, 0.0), "credit": max(-a, 0.0),
              "description": "Posted", "party": p} for n, (d, a, e, p) in enumerate(book)]
    total = round(sum(x[1] for x in statement), 2)
    return reconcile({"lines": stmt}, lines, month=MONTH, month_end=f"{MONTH}-31", account=ACCOUNT, accepted=accepted or [],
                     book_balance=round(sum(x[1] for x in book), 2), closing_balance=total)


def proposed(statement: list[Line], book: list[Line], days: int = 5) -> tuple[list[tuple[list[str], list[str]]], dict[str, Any]]:
    """The proposals by what their lines are called, and what is not proposed."""
    groups, rest = propose_groups(bank(statement, book), days)
    return [([x["description"] for x in g["statement"]], [x["entry"] for x in g["ledger"]]) for g in groups], rest


class Proposals(unittest.TestCase):
    def test_a_deposit_of_five_receipts(self) -> None:
        before = bank([DEPOSIT], FIVE)
        groups, rest = propose_groups(before, 5)
        self.assertEqual(before, bank([DEPOSIT], FIVE))         # proposing changes nothing in the reconciliation
        self.assertEqual((before["matched"], len(before["statement_only"]), len(before["ledger_only"])), (0, 1, 5))
        (g,) = groups
        self.assertEqual((g["amount"], g["date"], g["days"], len(g["statement"])), (1500.0, "2026-12-05", 2, 1))
        self.assertEqual([x["entry"] for x in g["ledger"]], ["RCPT-1", "RCPT-2", "RCPT-3", "RCPT-4", "RCPT-5"])
        self.assertEqual(sum(x["amount"] for x in g["ledger"]), 1500.0)
        self.assertEqual((rest["unclear"], rest["unfinished"], rest["days"]), ([], 0, 5))

    def test_a_payment_in_three_transfers(self) -> None:
        transfers: list[Line] = [(10, -200.0, "TRF 1", None), (11, -300.0, "TRF 2", None), (12, -400.0, "TRF 3", None)]
        groups, _ = proposed(transfers, [(10, -900.0, "PAY-7", "Birch Mills")])
        self.assertEqual(groups, [(["TRF 1", "TRF 2", "TRF 3"], ["PAY-7"])])

    def test_a_payment_run_to_several_suppliers(self) -> None:
        book: list[Line] = [(9, -120.0, "PAY-1", "Alder"), (9, -230.0, "PAY-2", "Birch"), (9, -350.0, "PAY-3", None)]
        self.assertEqual(proposed([(10, -700.0, "RUN 12", None)], book)[0], [(["RUN 12"], ["PAY-1", "PAY-2", "PAY-3"])])

    def test_more_parties_in_the_month_than_the_assistant_looks_at(self) -> None:
        others: list[Line] = [(5, 700.0 + n, f"R-{n}", f"Customer {n}") for n in range(40)]
        self.assertEqual(proposed([DEPOSIT], [*others, *FIVE])[0], [(["PAYING IN 0042"], [x[2] for x in FIVE])])

    def test_only_an_exact_sum(self) -> None:
        for off in (-0.01, 0.01):
            self.assertEqual(proposed([(5, 1500.0 + off, "PAYING IN", None)], FIVE)[0], [])
        self.assertEqual(proposed([(5, 1500.004, "PAYING IN", None)], FIVE)[0], [(["PAYING IN"], [x[2] for x in FIVE])])
        self.assertEqual(proposed([(5, 600.008, "PAYING IN", None)], [(5, 300.0, "A", None), (5, 300.0, "B", None)])[0], [])
        self.assertEqual(proposed([(5, -1500.0, "PAID OUT", None)], FIVE)[0], [])       # money in is not money out

    def test_a_third_decimal_does_not_add_up(self) -> None:
        # each transfer rounds to the cent, 300.004 to 300.00; together they are 0.012 more than the ledger's 900.00
        transfers: list[Line] = [(5, 300.004, f"TRF {n}", None) for n in range(3)]
        self.assertEqual(proposed(transfers, [(5, 900.0, "RCPT", None)])[0], [])

    def test_the_days_are_between_the_line_and_each_of_its_group(self) -> None:
        book: list[Line] = [(3, 100.0, "A", None), (8, 200.0, "B", None), (13, 400.0, "C", None)]
        self.assertEqual(proposed([(8, 700.0, "IN", None)], book, days=5)[0], [(["IN"], ["A", "B", "C"])])
        self.assertEqual(proposed([(8, 700.0, "IN", None)], book, days=4)[0], [])
        self.assertEqual(proposed([(8, 700.0, "IN", None)], [(8, *x[1:]) for x in book], days=0)[0], [(["IN"], ["A", "B", "C"])])
        self.assertEqual(proposed([(7, 700.0, "IN", None)], [(8, *x[1:]) for x in book], days=0)[0], [])

    def test_one_to_one_comes_first(self) -> None:
        # 1,500.00 has a receipt of its own, so the five are not looked at
        rec = bank([DEPOSIT], [*FIVE, (5, 1500.0, "RCPT-9", None)])
        self.assertEqual([m["ledger"]["entry"] for m in rec["matched_pairs"]], ["RCPT-9"])
        self.assertEqual(propose_groups(rec, 5)[0], [])

    def test_two_combinations_for_one_line_are_shown_and_not_proposed(self) -> None:
        book: list[Line] = [(3, 100.0, "A", None), (3, 200.0, "B", None), (3, 120.0, "C", None), (3, 180.0, "D", None)]
        groups, rest = proposed([(5, 300.0, "IN", None)], book)
        self.assertEqual((groups, rest["unclear_count"], rest["unclear"][0]["count"]), ([], 1, 2))
        self.assertEqual({tuple(x["entry"] for x in c["ledger"]) for c in rest["unclear"][0]["combinations"]}, {("A", "B"), ("C", "D")})

    def test_two_lines_for_one_combination_are_shown_and_not_proposed(self) -> None:
        groups, rest = proposed([DEPOSIT, (4, 1500.0, "PAYING IN 0043", None)], FIVE)
        self.assertEqual((groups, rest["unclear_count"], rest["unclear"][0]["count"]), ([], 1, 2))
        self.assertEqual({c["statement"][0]["description"] for c in rest["unclear"][0]["combinations"]}, {"PAYING IN 0042", "PAYING IN 0043"})

    def test_lines_of_one_party_and_of_several_are_two_combinations(self) -> None:
        book: list[Line] = [(3, 100.0, "A", "Alder"), (3, 200.0, "B", "Alder"), (3, 130.0, "C", "Birch"), (3, 170.0, "D", "Cedar")]
        self.assertEqual(proposed([(5, 300.0, "IN", None)], book)[1]["unclear"][0]["count"], 2)
        self.assertEqual(proposed([(5, 300.0, "IN", None)], book[:3])[0], [(["IN"], ["A", "B"])])

    def test_a_search_that_did_not_finish_proposes_nothing_and_says_so(self) -> None:
        # 60 + 40 is among the 24 largest lines, but a line was left out: one combination is then no proof
        book: list[Line] = [(5, 60.0, "A", None), (5, 40.0, "B", None), *((5, 1.0 + n / 100, f"X{n}", None) for n in range(23))]
        groups, rest = proposed([(5, 100.0, "IN", None)], book)
        self.assertEqual((groups, rest["unclear"], rest["unfinished"]), ([], [], 1))
        self.assertEqual(proposed([(5, 100.0, "IN", None)], book[:-1])[0], [(["IN"], ["A", "B"])])

    def test_nine_lines_are_not_looked_for(self) -> None:
        for n, found in ((8, 1), (9, 0)):
            book: list[Line] = [(5, 100.0, f"R{k}", None) for k in range(n)]
            self.assertEqual(len(proposed([(5, 100.0 * n, "IN", None)], book)[0]), found)


class Accepted(unittest.TestCase):
    def accept(self, statement: list[Line], book: list[Line]) -> list[dict[str, Any]]:
        return propose_groups(bank(statement, book), 5)[0]

    def test_it_counts_as_matched_and_the_difference_stays(self) -> None:
        cheque: Line = (30, -80.0, "CHQ", None)
        groups = self.accept([DEPOSIT], [*FIVE, cheque])
        r = bank([DEPOSIT], [*FIVE, cheque], groups)
        self.assertEqual((r["matched"], r["statement_lines"], r["statement_only"]), (1, 1, []))
        self.assertEqual([x["entry"] for x in r["ledger_only"]], ["CHQ"])
        self.assertEqual((r["difference"], r["statement_only_total"], r["ledger_only_total"]), (0.0, 0.0, -80.0))
        self.assertEqual(propose_groups(r, 5)[0], [])

    def test_three_transfers_are_three_lines_matched(self) -> None:
        transfers: list[Line] = [(10, -200.0, "TRF 1", None), (11, -300.0, "TRF 2", None), (12, -400.0, "TRF 3", None)]
        book: list[Line] = [(10, -900.0, "PAY-7", None)]
        self.assertEqual(bank(transfers, book, self.accept(transfers, book))["matched"], 3)

    def test_it_is_known_by_what_its_lines_say_and_not_by_their_place(self) -> None:
        for numbered in (True, False):
            book = FIVE if numbered else [(d, a, "", p) for d, a, _, p in FIVE]
            groups = self.accept([DEPOSIT], book)
            r = bank([(1, 7.0, "FIRST", None), DEPOSIT], [(1, 9.0, "NEW", None), *reversed(book)], groups)
            self.assertEqual((r["matched"], len(r["ledger_only"])), (1, 1), numbered)
            self.assertEqual(r["accepted_groups"][0]["key"], groups[0]["key"])

    def test_it_goes_when_a_line_says_something_else(self) -> None:
        groups = self.accept([DEPOSIT], FIVE)
        for changed in ((4, 300.0, "RCPT-1", "Alder Bakery"), (3, 300.01, "RCPT-1", "Alder Bakery"),
                        (3, 300.0, "RCPT-8", "Alder Bakery"), (3, 300.0, "RCPT-1", "Birch"), None):
            with self.subTest(changed=changed):
                r = bank([DEPOSIT], [*([changed] if changed else []), *FIVE[1:]], groups)
                self.assertEqual((r["matched"], r["accepted_groups"], len(r["statement_only"])), (0, [], 1))
        for deposit in ((6, 1500.0, "PAYING IN 0042", None), (5, 1500.0, "PAYING IN 0043", None)):
            self.assertEqual(bank([deposit], FIVE, groups)["matched"], 0)

    def test_it_goes_when_a_line_has_a_pair_of_its_own_now(self) -> None:
        groups = self.accept([DEPOSIT], FIVE)
        r = bank([DEPOSIT, (3, 300.0, "TRANSFER", None)], FIVE, groups)
        self.assertEqual((r["matched"], len(r["matched_pairs"]), len(r["ledger_only"])), (1, 1, 4))

    def test_it_stays_on_its_bank_account(self) -> None:
        groups = [g | {"account_key": "1010|Savings"} for g in self.accept([DEPOSIT], FIVE)]
        self.assertEqual(bank([DEPOSIT], FIVE, groups)["matched"], 0)


class ThroughTheApp(unittest.TestCase):
    """The same books as files, on the page's own routes."""

    def setUp(self) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)
        self.ws = self.h.setup_workspace()
        self.did = self.ledger(FIVE)
        self.run_id = self.h.api("POST", f"/api/w/{self.ws}/close", json={"month": MONTH, "dataset_id": self.did})["id"]
        self.url = f"/api/w/{self.ws}/close/{self.run_id}"

    def ledger(self, book: list[Line], did: str | None = None, savings: list[Line] | None = None) -> str:
        rows: list[list[Any]] = []
        with patch.object(test_close, "ROWS", rows):
            test_close.entry("2026-11-01", "OPEN", None, (BANK, 5000.0, 0, "Opening"), (CAPITAL, 0, 5000.0, "Opening"))
            for account, lines in ((BANK, book), (SAVINGS, savings or [])):
                for d, a, ref, party in lines:
                    test_close.entry(f"{MONTH}-{d:02d}", ref, party, (account, max(a, 0), max(-a, 0), "Posted"),
                                     (AR if a > 0 else AP, max(-a, 0), max(a, 0), "Posted"))
            data = ledger_xlsx()
        return self.h.api("POST", f"/api/w/{self.ws}/cost-centres/ledger/upload", files={"file": ("GL.xlsx", data)},
                          data={"dataset_id": did} if did else None)["dataset"]["id"]

    def statement(self, *lines: Line, closing: float | None = None) -> dict[str, Any]:
        buf = io.StringIO()
        csv.writer(buf).writerows([["Date", "Description", "Amount"], *([date(2026, 12, d).isoformat(), t, a] for d, a, t, _ in lines)])
        return self.h.api("POST", f"{self.url}/statement", files={"file": ("dec.csv", buf.getvalue().encode())},
                          data={"closing_balance": str(closing if closing is not None else 5000 + sum(x[1] for x in lines))})

    def groups(self, view: dict[str, Any]) -> list[dict[str, Any]]:
        return [i for i in view["items"] if i["kind"] == "bank_group"]

    def set(self, item: dict[str, Any], status: str, expect: int = 200) -> dict[str, Any]:
        return self.h.api("PATCH", f"{self.url}/items/{item['id']}", json={"status": status}, expect=expect)

    def state(self, view: dict[str, Any]) -> tuple[Any, ...]:
        b = view["bank"]
        return b["matched"], b["statement_lines"], len(b["statement_only"]), len(b["ledger_only"]), b["difference"]

    def test_proposed_accepted_undone(self) -> None:
        v = self.statement(DEPOSIT)
        (g,) = self.groups(v)
        self.assertEqual((g["status"], g["data"]["amount"], len(g["data"]["ledger"])), ("proposed", 1500.0, 5))
        self.assertEqual(self.state(v), (0, 1, 1, 5, 0.0))
        # not one more thing to decide: the deposit itself is on the list until it is matched
        self.assertEqual([(i["kind"], i["status"]) for i in v["items"] if i["kind"] == "bank_unknown"], [("bank_unknown", "open")])
        waiting = v["readiness"]["open_items"]
        self.assertEqual(waiting, sum(i["status"] in ("open", "proposed") for i in v["items"]) - 1)
        kinds = {x["kind"] for x in self.h.api("GET", f"/api/w/{self.ws}/oversight")["open_close_items"]}
        self.assertIn("bank_unknown", kinds)
        self.assertNotIn("bank_group", kinds)

        v = self.set(g, "accepted")
        (g,) = self.groups(v)
        self.assertEqual((g["status"], bool(g["decided_by_name"]), bool(g["decided_at"])), ("accepted", True, True))
        self.assertEqual(self.state(v), (1, 1, 0, 0, 0.0))
        self.assertEqual(v["readiness"]["open_items"], waiting - 1)
        self.assertEqual([i["status"] for i in v["items"] if i["kind"] == "bank_unknown"], ["resolved"])
        self.assertEqual(self.h.api("GET", f"/api/w/{self.ws}/oversight")["unmatched"]["matched"], 1)
        self.assertEqual(v["journal"]["entries"], 0)
        cells = [[c.value for c in row] for row in load_workbook(io.BytesIO(
            self.h.client.get(f"{self.url}/pack.xlsx").content))["Bank reconciliation"].iter_rows()]
        at = next(n for n, row in enumerate(cells) if row[0] == "One line matched to several, accepted by a person")
        self.assertEqual([row[3] for row in cells[at + 2:]], [1500.0] + [300.0] * 5)
        self.assertEqual({row[4] for row in cells[at + 2:]}, {g["decided_by_name"]})

        v = self.set(g, "proposed")
        self.assertEqual([(x["status"], x["decided_by_name"]) for x in self.groups(v)], [("proposed", None)])
        self.assertEqual(self.state(v), (0, 1, 1, 5, 0.0))
        said = [r["detail"] for r in self.h.engine.db.all("SELECT detail FROM audit_log WHERE action = 'close.item' ORDER BY created_at")]
        self.assertEqual(["accepted" in x for x in said], [True, False])

    def test_the_desk_never_accepts(self) -> None:
        self.statement(DEPOSIT)
        for via in ("workflow", "assistant", "person"):
            v = self.h.engine.close.prepare(self.ws, None, month=MONTH, dataset_id=self.did, via=via)
            self.assertEqual([g["status"] for g in self.groups(v)], ["proposed"])
            self.assertEqual(v["bank"]["matched"], 0)

    def test_an_acceptance_is_kept_and_falls_away_in_sight(self) -> None:
        v = self.set(self.groups(self.statement(DEPOSIT))[0], "accepted")
        # another line in the ledger and a statement with a line above it: kept
        self.ledger([(1, 40.0, "RCPT-0", "Birch"), *FIVE], self.did)
        self.h.api("POST", f"{self.url}/refresh", json={})
        v = self.statement((1, 40.0, "BIRCH", None), DEPOSIT)
        self.assertEqual([g["status"] for g in self.groups(v)], ["accepted"])
        self.assertEqual(self.state(v), (2, 2, 0, 0, 0.0))
        # one receipt has another amount in the next import: the lines are unmatched, and the close says why
        self.ledger([(3, 310.0, "RCPT-1", "Alder Bakery"), (1, 40.0, "RCPT-0", "Birch"), *FIVE[1:]], self.did)
        v = self.h.api("POST", f"{self.url}/refresh", json={})
        (g,) = self.groups(v)
        self.assertEqual((g["status"], g["data"]["was"], bool(g["decided_by_name"])), ("resolved", "accepted", True))
        self.assertEqual(self.state(v)[:4], (1, 2, 1, 5))
        self.set(g, "accepted", expect=409)
        # the lines are back: proposed again, and a person decides again
        self.ledger([(1, 40.0, "RCPT-0", "Birch"), *FIVE], self.did)
        v = self.h.api("POST", f"{self.url}/refresh", json={})
        self.assertEqual([(g["status"], g["decided_by_name"]) for g in self.groups(v)], [("proposed", None)])
        self.assertEqual(v["bank"]["matched"], 1)

    def test_a_new_statement_with_another_line_ends_it(self) -> None:
        self.set(self.groups(self.statement(DEPOSIT))[0], "accepted")
        v = self.statement((6, 1500.0, "PAYING IN 0042", None))
        self.assertEqual(sorted((g["status"], g["data"].get("was")) for g in self.groups(v)), [("proposed", None), ("resolved", "accepted")])
        self.assertEqual(v["bank"]["matched"], 0)

    def test_a_person_sets_the_days_and_an_acceptance_outlives_them(self) -> None:
        v = self.statement(DEPOSIT)
        self.assertEqual(v["bank"]["groups"]["days"], 5)
        v = self.h.api("POST", f"{self.url}/refresh", json={"group_days": 1})       # two days apart
        self.assertEqual((self.groups(v), v["bank"]["groups"]["days"]), ([], 1))
        v = self.h.api("POST", f"{self.url}/refresh", json={})                      # kept with the month
        self.assertEqual((self.groups(v), v["bank"]["groups"]["days"]), ([], 1))
        v = self.h.api("POST", f"{self.url}/refresh", json={"group_days": 2})
        self.set(self.groups(v)[0], "accepted")
        v = self.h.api("POST", f"{self.url}/refresh", json={"group_days": 0})
        self.assertEqual([g["status"] for g in self.groups(v)], ["accepted"])
        for bad in (-1, 32, 1.5, True, "3"):
            self.h.api("POST", f"{self.url}/refresh", json={"group_days": bad}, expect=422)

    def test_a_closed_month_cannot_be_changed(self) -> None:
        (g,) = self.groups(self.statement(DEPOSIT))
        self.h.api("POST", f"{self.url}/status", json={"status": "closed"})
        self.set(g, "accepted", expect=409)
        self.h.api("POST", f"{self.url}/refresh", json={"group_days": 9}, expect=409)
        self.h.api("POST", f"{self.url}/status", json={"status": "open"})
        self.set(g, "accepted")
        self.h.api("POST", f"{self.url}/status", json={"status": "closed"})
        self.set(g, "proposed", expect=409)
        self.ledger(FIVE[1:], self.did)                                              # an import after the close
        v = self.h.api("GET", self.url)
        self.assertEqual(([x["status"] for x in self.groups(v)], self.state(v)), (["accepted"], (1, 1, 0, 0, 0.0)))

    def test_a_charge_that_was_approved_is_not_counted_twice(self) -> None:
        self.ledger([(20, -10.0, "FEE-1", None), (20, -15.0, "FEE-2", None)], self.did)
        v = self.statement((21, -25.0, "SERVICE CHARGE", None))
        fee = next(i for i in v["items"] if i["kind"] == "bank_fee")
        v = self.set(fee, "approved")
        self.assertEqual(v["journal"], {"entries": 1, "total": 25.0})
        v = self.set(self.groups(v)[0], "accepted")
        self.assertEqual(v["journal"], {"entries": 0, "total": 0})
        v = self.set(self.groups(v)[0], "proposed")
        self.assertEqual(v["journal"], {"entries": 1, "total": 25.0})

    def test_each_sheet_of_a_workbook_has_its_own(self) -> None:
        self.ledger(FIVE, self.did, savings=[(d, a, f"SAV-{ref}", p) for d, a, ref, p in FIVE])
        wb = Workbook()
        wb.active.title = "Current"
        wb.create_sheet("Savings")
        for ws in wb:
            for row in (["Date", "Description", "Amount"], [date(2026, 12, 5), "PAYING IN", 1500.0], [date(2026, 12, 6), "OTHER", 7.0]):
                ws.append(row)
        buf = io.BytesIO()
        wb.save(buf)
        self.h.api("POST", f"{self.url}/statement", files={"file": ("dec.xlsx", buf.getvalue())})
        for sheet, account in (("Current", "1000|Bank"), ("Savings", "1010|Savings")):
            v = self.h.api("PUT", f"{self.url}/statement", json={"sheet": sheet, "account_key": account})
        self.assertEqual({(g["data"]["sheet"], g["data"]["ledger"][0]["entry"]) for g in self.groups(v)},
                         {("Current", "RCPT-1"), ("Savings", "SAV-RCPT-1")})
        v = self.set(next(g for g in self.groups(v) if g["data"]["sheet"] == "Savings"), "accepted")
        self.assertEqual({t["sheet"]: t["bank"]["matched"] for t in v["statement_tabs"]}, {"Current": 0, "Savings": 1})
        pack = load_workbook(io.BytesIO(self.h.client.get(f"{self.url}/pack.xlsx").content))
        self.assertEqual([any("accepted by a person" in str(c.value) for c in pack[name]["A"])
                          for name in ("Bank reconciliation", "Bank reconciliation 2")], [False, True])
        # the sheet left out of the close: its acceptance ends in sight, the other sheet keeps its proposal
        v = self.h.api("PUT", f"{self.url}/statement", json={"sheet": "Savings", "excluded": True})
        self.assertEqual({(g["data"]["sheet"], g["status"]) for g in self.groups(v)}, {("Current", "proposed"), ("Savings", "resolved")})

    def test_only_accept_and_undo(self) -> None:
        (g,) = self.groups(self.statement(DEPOSIT))
        for body in ({"status": "approved"}, {"status": "reviewed"}, {"note": "x"}, {"status": "accepted", "amount": 5}, {}):
            self.h.api("PATCH", f"{self.url}/items/{g['id']}", json=body, expect=422)
        unknown = next(i for i in self.h.api("GET", self.url)["items"] if i["kind"] == "bank_unknown")
        self.set(unknown, "accepted", expect=422)

    def test_an_acceptance_that_cannot_be_worked_out_is_not_kept(self) -> None:
        (g,) = self.groups(self.statement(DEPOSIT))
        with patch.object(self.h.engine.close, "_compute", side_effect=ValueError("no")), self.assertRaises(ValueError):
            self.h.engine.close.decide(self.ws, None, self.run_id, g["id"], {"status": "accepted"})
        self.assertEqual([x["status"] for x in self.groups(self.h.api("GET", self.url))], ["proposed"])


@unittest.skipUnless(os.environ.get("DESK_BANK_LINES"), "DESK_BANK_LINES=20000 measures a month of that size")
class Time(unittest.TestCase):
    """The figure in docs/CLOSE.md. Half of the lines on each side, 400 customers, amounts to the cent."""

    def month(self, kind: str, n: int) -> tuple[list[Line], list[Line]]:
        r = random.Random(1)
        statement: list[Line] = []
        book: list[Line] = []

        def put(day: int, cents: int, at: int = 0) -> None:
            statement.append((min(28, day + at), cents / 100, f"TRF {len(statement)}", None))

        def post(day: int, cents: int, party: int) -> None:
            book.append((max(1, day), cents / 100, f"JV-{len(book)}", f"Customer {party}"))

        if kind == "usual":             # of 10,000 a side: 200 deposits of five receipts, 200 payments in three transfers
            for _ in range(n // 50):    # and the rest in pairs
                day, party, parts = r.randint(3, 26), r.randrange(400), [r.randint(1000, 300000) for _ in range(5)]
                put(day, sum(parts))
                for c in parts:
                    post(day - r.randint(0, 2), c, party)
                day, parts = r.randint(3, 26), [-r.randint(1000, 300000) for _ in range(3)]
                post(day, sum(parts), r.randrange(400))
                for c in parts:
                    put(day, c, r.randint(0, 2))
            while len(statement) < len(book):
                put(r.randint(1, 26), r.randint(1000, 300000))
        while len(book) < n:
            day, cents = r.randint(1, 26), r.randint(1000, 900000) * r.choice([1, -1])
            if kind == "twenty prices":
                put(day, r.randint(1, 20) * 500)
                post(day, r.randint(1, 20) * 500, r.randrange(400))
            else:
                put(day, 2 * cents, r.randint(0, 2))
                post(day, 2 * cents if kind == "usual" else 2 * r.randint(1000, 900000) + 1, r.randrange(400))
        return statement, book

    def test_a_large_month(self) -> None:
        for kind in ("usual", "twenty prices", "nothing pairs"):
            statement, book = self.month(kind, int(os.environ["DESK_BANK_LINES"]) // 2)
            start = time.perf_counter()
            r = bank(statement, book)
            paired = time.perf_counter()
            groups, rest = propose_groups(r, 5)
            done = time.perf_counter()
            print(f"{len(statement) + len(book)} lines, {kind}: pairs {paired - start:.1f} s, groups {done - paired:.1f} s; "
                  f"{r['matched']} matched, {len(groups)} proposed, {rest['unclear_count']} unclear, {rest['unfinished']} not finished")
            if kind == "usual":
                there = set()           # the groups that were put there, by the place of their lines
                for k in range(len(statement) // 50):
                    there |= {(frozenset([f"TRF {4 * k}"]), frozenset(f"JV-{6 * k + i}" for i in range(5))),
                              (frozenset(f"TRF {4 * k + i}" for i in range(1, 4)), frozenset([f"JV-{6 * k + 5}"]))}
                found = [(frozenset(x["description"] for x in g["statement"]), frozenset(x["entry"] for x in g["ledger"])) for g in groups]
                print(f"  put there {len(there)}; proposed of them: {sum(len(s) == 1 for s, b in found if (s, b) in there)} deposits, "
                      f"{sum(len(b) == 1 for s, b in found if (s, b) in there)} payments; proposed by chance: {sum(g not in there for g in found)}")
            self.assertLess(done - start, 120)


if __name__ == "__main__":
    unittest.main()
