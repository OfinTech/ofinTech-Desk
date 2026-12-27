"""Prepayments in the month-end close, on small invented ledgers whose shares are worked out by hand."""

from __future__ import annotations

import csv
import io
import unittest
from datetime import date
from typing import Any
from unittest.mock import patch

from openpyxl import load_workbook

from desk_engine.close import compute
from desk_engine.close.period import read_period, spread

from . import test_close
from .helpers import Harness
from .test_close import AP, BANK, CAPITAL, FEES, RENT

PREPAID = ("1300", "Prepaid expenses", "Asset")
VAT = ("1400", "VAT recoverable", "Asset")
INSURANCE = ("6200", "Insurance", "Expense")
SOFTWARE = ("6300", "Software", "Expense")
YEAR = "Insurance 1 January 2026 to 31 December 2026"
MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]


def entry(day: str, ref: str, *amounts: tuple, text: str = "", party: str | None = None) -> list[dict[str, Any]]:
    """The lines of one entry: (account, amount), a debit above zero and a credit below."""
    return [{"date": day, "entry": ref, "account_code": a[0], "account": a[1], "account_class": a[2], "debit": max(v, 0.0),
             "credit": max(-v, 0.0), "description": text, "party": party} for a, v in amounts]


OPENING = entry("2025-12-01", "OPEN", (BANK, 50000.0), (CAPITAL, -50000.0)) + entry(
    "2025-12-01", "ACCOUNTS", (INSURANCE, 0.0), (PREPAID, 0.0))


def bill(day: str, account: tuple, amount: float, text: str, ref: str = "BILL-9", party: str | None = "Insurer") -> list[dict[str, Any]]:
    return entry(day, ref, (account, amount), (AP, -amount), text=text, party=party)


def close(lines: list[dict[str, Any]], month: str, **kw: Any) -> dict[str, Any]:
    return compute.prepare(OPENING + lines, {}, month, **kw)


def found(lines: list[dict[str, Any]], month: str, **kw: Any) -> list[dict[str, Any]]:
    return [p for p in close(lines, month, **kw)["proposals"] if p["kind"] == "prepayment"]


def posted(item: dict[str, Any], month: str, text: str | None = None) -> list[dict[str, Any]]:
    """An approved proposal as the journal file brings it into the ledger: at the month end, with its title."""
    accounts = [((ln["account_code"], ln["account"], ln["account_class"]), ln["debit"] - ln["credit"]) for ln in item["lines"]]
    return entry(compute.month_end(month), f"CLOSE-{month}-{item['prepaid']['entry']}", *accounts, text=text or item["title"])


class Period(unittest.TestCase):
    def test_two_dates_with_a_word_or_a_dash_between_them_are_a_period(self) -> None:
        year = ("2026-01-01", "2026-12-31")
        for text, want, words in (
                (YEAR, year, "1 January 2026 to 31 December 2026"),
                ("Policy 77-2026: 01/01/2026-31/12/2026, paid", year, "01/01/2026-31/12/2026"),
                ("01/01/2026 - 12/31/2026", year, "01/01/2026 - 12/31/2026"),
                ("Licence 2026-01-01/2026-12-31", year, "2026-01-01/2026-12-31"),
                ("Hosting (Jan-Dec 2026)", year, "Jan-Dec 2026"),
                ("Hosting Jan 5, 2026 through Jan 4, 2027", ("2026-01-05", "2027-01-04"), "Jan 5, 2026 through Jan 4, 2027"),
                ("Cover 16 March to 15 March 2027", ("2026-03-16", "2027-03-15"), "16 March to 15 March 2027"),
                ("Nov 2026 – Feb 2027", ("2026-11-01", "2027-02-28"), "Nov 2026 – Feb 2027"),
                ("Seguro del 1 de enero de 2026 al 31 de diciembre de 2026", year, "1 de enero de 2026 al 31 de diciembre de 2026"),
                ("Loyer du 1er février 2026 au 31 août 2026", ("2026-02-01", "2026-08-31"), "1er février 2026 au 31 août 2026"),
                ("تأمين من 1 يناير 2026 إلى 31 ديسمبر 2026", year, "1 يناير 2026 إلى 31 ديسمبر 2026"),
                ("إيجار ٠١/٠١/٢٠٢٦ - ٣١/١٢/٢٠٢٦", year, "٠١/٠١/٢٠٢٦ - ٣١/١٢/٢٠٢٦")):
            with self.subTest(text=text):
                spans, read_from = read_period(text)
                self.assertEqual([(a.isoformat(), b.isoformat()) for a, b in spans], [want])
                self.assertEqual(read_from, words)

    def test_ordinary_text_is_not_a_period(self) -> None:
        for text in (None, "", "Invoice 2026-0142", "INV-2026-01-01-2026-12-31", "Paid 15 March 2026", "Insurance 2026", "FY 2026/27",
                     "Rent March 2026", "Licence for 12 months", "1 January to 31 December", "31 Dec 2026 to 1 Jan 2026",
                     "1447-01-01 to 1447-12-29", "Call 555-12-34 - 555-12-35", "Lines 10-12 of order 3-5", "Server 10.0.1.1-10.0.1.254",
                     "Parts 12/14 to 16/18", "Marketing to Maya 2026", "1 Jan 2026 to 31 Dec 2062", "31/02/2026 - 31/12/2026"):
            with self.subTest(text=text):
                self.assertEqual(read_period(text)[0], set())

    def test_dates_that_read_both_ways_and_two_periods_give_every_reading(self) -> None:
        self.assertEqual(read_period("01/02/2026 - 01/05/2026")[0], {(date(2026, 2, 1), date(2026, 5, 1)), (date(2026, 1, 2), date(2026, 1, 5))})
        self.assertEqual(len(read_period("Jan-Jun 2026 and Jul-Dec 2026")[0]), 2)

    def test_shares_add_up_to_the_cent(self) -> None:
        for amount, start, end, want in (
                (120000, date(2026, 1, 1), date(2026, 12, 31), [10000] * 12),
                (100000, date(2026, 1, 1), date(2026, 3, 31), [33333, 33333, 33334]),
                (10000, date(2026, 1, 1), date(2026, 12, 31), [833] * 11 + [837]),                  # 11 x 8.33 = 91.63
                (120000, date(2026, 3, 16), date(2027, 3, 15), [5161] + [10000] * 11 + [4839]),     # 100 x 16/31 and 15/31
                (9000, date(2026, 4, 16), date(2026, 5, 31), [3000, 6000]),                         # half of April, then May
                (6, date(2026, 1, 1), date(2026, 12, 31), [1] * 6 + [0] * 6),
                (5000, date(2026, 6, 10), date(2026, 6, 20), [5000])):
            with self.subTest(amount=amount, start=start):
                shares = spread(amount, start, end)
                self.assertEqual(list(shares.values()), want)
                self.assertEqual(sum(want), amount)
        self.assertEqual(list(spread(120000, date(2026, 3, 16), date(2027, 3, 15)))[::12], ["2026-03", "2027-03"])


class Proposals(unittest.TestCase):
    def test_a_cost_on_a_prepayment_account_gives_each_month_its_share_once(self) -> None:
        lines = bill("2026-01-10", PREPAID, 1000.0, "Insurance 1 Jan 2026 to 31 Mar 2026")
        for month, amount, left in (("2026-01", 333.33, 2), ("2026-02", 333.33, 1), ("2026-03", 333.34, 0)):
            p, = found(lines, month)
            self.assertEqual((p["amount"], p["prepaid"]["months_left"], p["prepaid"]["earlier"]), (amount, left, []))
            self.assertEqual([(ln["account"], ln["debit"], ln["credit"]) for ln in p["lines"]],
                             [("Insurance", amount, 0.0), ("Prepaid expenses", 0.0, amount)])
            self.assertIn("read from “1 Jan 2026 to 31 Mar 2026” in the line", p["reason"])
            self.assertEqual([(e["entry"], e["debit"]) for e in p["evidence"]], [("BILL-9", 1000.0)])
            self.assertIsNone(p["warning"])
            # a person's note replaces the title in the journal: the share is still known
            lines = lines + posted(p, month, text="as agreed")
            self.assertEqual(found(lines, month), [])
        # the period has ended: neither a share nor an accrual of a cost that only looked regular
        lines += bill("2026-04-02", FEES, 10.0, "Stamps")
        self.assertEqual(close(lines, "2026-04")["proposals"], [])

    def test_a_cost_charged_in_full_is_moved_first_and_then_shared(self) -> None:
        lines = entry("2026-01-10", "BILL-9", (INSURANCE, 1200.0), (VAT, 60.0), (AP, -1260.0), text=YEAR, party="Insurer")
        self.assertEqual(found(lines, "2026-02"), [])       # never moved: a share would count the cost twice
        p, = found(lines, "2026-01")
        self.assertEqual((p["amount"], p["prepaid"]["step"], p["prepaid"]["months_left"]), (1100.0, "move", 11))
        self.assertEqual([(ln["account"], ln["debit"], ln["credit"]) for ln in p["lines"]],
                         [("Prepaid expenses", 1100.0, 0.0), ("Insurance", 0.0, 1100.0)])
        self.assertEqual(p["title"], "Prepaid 2026-02-01 to 2026-12-31: Insurance, BILL-9")
        lines += posted(p, "2026-01")
        self.assertEqual(found(lines, "2026-01"), [])
        for n, month in enumerate(MONTHS[1:], 2):
            p, = found(lines, month)
            self.assertEqual((p["amount"], p["prepaid"]["step"], p["prepaid"]["months_left"]), (100.0, "share", 12 - n))
            self.assertEqual(p["lines"][0]["account"], "Insurance")
            lines += posted(p, month)
        net = sum(ln["debit"] - ln["credit"] for ln in lines if ln["account"] == "Insurance")
        self.assertAlmostEqual(net, 1200.0)
        self.assertAlmostEqual(sum(ln["debit"] - ln["credit"] for ln in lines if ln["account"] == "Prepaid expenses"), 0.0)

    def test_a_period_the_line_does_not_give_is_asked_for(self) -> None:
        for text in ("Storage permit", "Insurance for 12 months", "01/02/2026 - 01/05/2026", "Jan-Jun 2026 and Jul-Dec 2026"):
            with self.subTest(text=text):
                lines = bill("2026-01-10", PREPAID, 1200.0, text)
                p, = found(lines, "2026-02")
                self.assertEqual((p["prepaid"]["needs"], p["amount"], p["lines"], p["prepaid"]["start"]), ("period", 0.0, [], None))
        given = {p["key"]: (date(2026, 1, 1), date(2026, 6, 30))}
        p, = found(lines, "2026-02", answers=given)
        self.assertEqual((p["amount"], p["prepaid"]["by"], p["prepaid"]["earlier"], p["prepaid"]["months_left"]), (200.0, "person", ["2026-01"], 4))
        self.assertEqual(found(lines, "2026-02", answers={p["key"]: None}), [])
        # used up by hand already: there is nothing left to ask about
        self.assertEqual(found(lines + entry("2026-01-31", "J1", (INSURANCE, 1200.0), (PREPAID, -1200.0)), "2026-02"), [])

    def test_a_cost_account_is_asked_about_only_when_the_line_says_paid_ahead(self) -> None:
        for text, asked in (("Annual insurance premium", 1), ("Insurance for 12 months", 1), ("Rent in advance", 1), ("Seguro anual", 1),
                            ("Loyer payé d'avance", 1), ("اشتراك سنوي", 1), ("Annual staff dinner", 0), ("Office chairs", 0),
                            ("Insurance 1 Jan 2026 to 31 Jan 2026", 0), ("Insurance 16 Jan 2026 to 15 Feb 2026", 0),
                            ("Survey Oct 2025 to Dec 2025", 0), ("Survey 01/11/2025-02/12/2025", 0), ("01/02/2026 - 01/05/2026", 1)):
            with self.subTest(text=text):
                lines = bill("2026-01-20", INSURANCE, 600.0, text)
                self.assertEqual([p["prepaid"]["needs"] for p in found(lines, "2026-01")], ["period"] * asked)
                self.assertEqual(found(lines, "2026-02"), [])

    def test_periods_around_the_invoice_and_the_ledger(self) -> None:
        # invoiced in February for the year: January is charged with February
        lines = bill("2026-02-10", PREPAID, 1200.0, YEAR)
        self.assertEqual([[p["amount"] for p in found(lines, m)] for m in ("2026-02", "2026-03")], [[200.0], [100.0]])
        self.assertEqual([p["amount"] for p in found(bill("2026-02-10", INSURANCE, 1200.0, YEAR), "2026-02")], [1000.0])
        # paid in December for the next year
        self.assertEqual(found(bill("2025-12-20", PREPAID, 1200.0, YEAR), "2025-12"), [])
        self.assertEqual([p["amount"] for p in found(bill("2025-12-20", INSURANCE, 1200.0, YEAR), "2025-12")], [1200.0])
        # over, and not begun
        self.assertEqual(found(bill("2025-12-20", PREPAID, 1200.0, "Insurance 1 Dec 2025 to 31 Dec 2025"), "2026-01"), [])
        self.assertEqual(found(bill("2025-12-20", PREPAID, 1200.0, "Insurance Mar 2026 to Aug 2026"), "2026-01"), [])
        # began before the ledger, or charged in part by the same entry: the amount is not that of the whole period
        for lines in (bill("2025-12-01", PREPAID, 700.0, "Insurance 1 July 2025 to 30 June 2026"),
                      entry("2026-01-10", "BILL-9", (INSURANCE, 100.0), (PREPAID, 1100.0), (AP, -1200.0), text=YEAR)):
            self.assertEqual([p["prepaid"]["needs"] for p in found(lines, "2026-01")], ["period"])

    def test_credit_notes_and_reversals(self) -> None:
        for account in (PREPAID, INSURANCE):
            lines = bill("2026-01-10", account, 1200.0, YEAR)
            minus = entry("2026-01-20", "REV", (account, 0.0), (AP, 0.0), party="Insurer")
            minus[0]["debit"], minus[1]["credit"] = -1200.0, -1200.0        # a reversal posted as a minus on the same side
            for whole in (bill("2026-01-20", account, -1200.0, "Credit note"), minus):
                self.assertEqual(found(lines + whole, "2026-01"), [])
            p, = found(lines + bill("2026-01-20", account, -300.0, "Credit note"), "2026-01")
            self.assertEqual((p["prepaid"]["needs"], p["prepaid"]["other"], p["amount"], p["lines"]), ("credited", 300.0, 0.0, []))
            p, = found(lines + bill("2026-01-20", account, -300.0, "Credit note", party="Landlord"), "2026-01")
            self.assertIsNone(p["prepaid"]["needs"])

    def test_a_share_that_may_be_posted_is_not_proposed(self) -> None:
        lines = bill("2026-01-10", PREPAID, 1200.0, YEAR)
        p, = found(lines + entry("2026-01-31", "J1", (INSURANCE, 90.0), (PREPAID, -90.0)), "2026-01")
        self.assertEqual((p["prepaid"]["needs"], p["prepaid"]["other"], p["lines"]), ("posted", 90.0, []))
        two = lines + bill("2026-01-11", PREPAID, 1200.0, YEAR, ref="BILL-10")
        three = two + bill("2026-01-12", PREPAID, 600.0, YEAR, ref="BILL-11")
        self.assertEqual(len(found(two, "2026-01")), 2)
        one = two + entry("2026-01-31", "J1", (INSURANCE, 100.0), (PREPAID, -100.0), text="Share of BILL-10")
        self.assertEqual([p["prepaid"]["entry"] for p in found(one, "2026-01")], ["BILL-9"])
        self.assertEqual(found(three + entry("2026-01-31", "J1", (INSURANCE, 250.0), (PREPAID, -250.0)), "2026-01"), [])
        self.assertEqual([p["prepaid"]["earlier"] for p in found(one, "2026-02")], [["2026-01"], []])

    def test_tax_paid_ahead_is_not_spread(self) -> None:
        self.assertEqual(found(bill("2026-01-10", ("1310", "Prepaid income tax", "Asset"), 1200.0, YEAR), "2026-01"), [])
        self.assertEqual(len(found(bill("2026-01-10", ("1310", "Prepaid taxi passes", "Asset"), 1200.0, YEAR), "2026-01")), 1)

    def test_a_share_and_an_accrual_are_never_the_same_cost(self) -> None:
        rent = [ln for m in ("01", "02", "03") for ln in bill(f"2026-{m}-01", RENT, 5000.0, "Rent", ref=f"RENT{m}", party="Landlord")]
        quarter = bill("2026-04-01", PREPAID, 15000.0, "Rent Apr-Jun 2026", party="Landlord")
        res = close(rent + quarter, "2026-04")
        self.assertEqual([(p["kind"], p["amount"]) for p in res["proposals"]], [("prepayment", 5000.0)])
        self.assertEqual([v["account"] for v in res["variances"]], [])
        # a small share beside a regular cost: each is proposed for itself, before and after the share is posted
        lines = bill("2026-01-02", PREPAID, 1200.0, "Software Jan-Dec 2026")
        for month in MONTHS[:3]:
            lines += bill(f"{month}-05", SOFTWARE, 1450.0, "Subscription", ref=f"SUB{month}") + posted(found(lines, month)[0], month)
        lines += bill("2026-04-02", FEES, 10.0, "Stamps")
        self.assertEqual([(p["kind"], p["amount"]) for p in close(lines, "2026-04")["proposals"]], [("accrual", 1450.0), ("prepayment", 100.0)])
        lines += posted(found(lines, "2026-04")[0], "2026-04")
        self.assertEqual([(p["kind"], p["amount"]) for p in close(lines, "2026-04")["proposals"]], [("accrual", 1450.0)])


class OnTheInventedBooks(unittest.TestCase):
    """The books of ``test_close`` with three costs paid ahead: a licence from June, an insurance charged in full in
    September, and a permit whose line gives no period."""

    ADDED = (("2026-06-10", "BILL-LIC", "Licences Co", PREPAID, 1200.0, "Warehouse licence 1 June 2026 to 31 May 2027"),
             ("2026-09-02", "BILL-INS", "Insurer", INSURANCE, 2400.0, "Fleet cover 01/09/2026-31/08/2027"),
             ("2026-09-12", "BILL-X", "Port office", PREPAID, 600.0, "Storage permit"))

    def setUp(self) -> None:
        self.h = Harness()
        self.ws = self.h.setup_workspace()
        self.did = self.upload([])

    def tearDown(self) -> None:
        self.h.close()

    def upload(self, more: list[list[Any]]) -> str:
        rows = [*test_close.ROWS, *more]
        for day, ref, party, acc, amount, text in self.ADDED:
            for (code, name, cls), dr, cr in ((acc, amount, None), (AP, None, amount)):
                rows.append([date.fromisoformat(day), ref, "Journal", code, name, cls, dr, cr, text, party, None])
        data = {"dataset_id": self.did} if hasattr(self, "did") else None
        with patch.object(test_close, "ROWS", rows):
            up = self.h.api("POST", f"/api/w/{self.ws}/cost-centres/ledger/upload", files={"file": ("GL.xlsx", test_close.ledger_xlsx())},
                            **({"data": data} if data else {}))
        return up["dataset"]["id"]

    def close(self, month: str) -> tuple[str, dict[str, Any]]:
        v = self.h.api("POST", f"/api/w/{self.ws}/close", json={"month": month, "dataset_id": self.did})
        return f"/api/w/{self.ws}/close/{v['id']}", self.items(v)

    @staticmethod
    def items(view: dict[str, Any]) -> dict[str, Any]:
        return {i["data"]["prepaid"]["entry"]: i for i in view["items"] if i["kind"] == "prepayment"}

    def test_noticed_asked_for_approved_and_not_proposed_again(self) -> None:
        h = self.h
        url, items = self.close("2026-09")
        view = h.api("GET", url)
        self.assertEqual([(i["kind"], i["data"]["amount"]) for i in view["items"] if i["kind"] in ("accrual", "depreciation")],
                         [("accrual", 5000.0), ("depreciation", 1000.0)])         # as without the prepayments
        lic, ins, ask = (items[k] for k in ("BILL-LIC", "BILL-INS", "BILL-X"))
        self.assertEqual({i["status"] for i in items.values()}, {"proposed"})
        self.assertEqual((lic["data"]["amount"], lic["data"]["prepaid"]["months_left"], lic["data"]["prepaid"]["earlier"]),
                         (100.0, 8, ["2026-06", "2026-07", "2026-08"]))
        self.assertIn("not in this ledger", lic["data"]["warning"])               # nothing names its cost account
        self.assertEqual((ins["data"]["amount"], ins["data"]["prepaid"]["step"], ins["data"]["prepaid"]["words"]),
                         (2200.0, "move", "01/09/2026-31/08/2027"))
        self.assertEqual((ask["data"]["prepaid"]["needs"], ask["data"]["lines"]), ("period", []))
        self.assertEqual(view["journal"]["entries"], 0)
        self.assertEqual(list(csv.reader(io.StringIO(h.client.get(f"{url}/journal.csv").text)))[1:], [])
        pack = load_workbook(io.BytesIO(h.client.get(f"{url}/pack.xlsx").content))["Proposed entries"]
        self.assertIn(ask["data"]["title"], [c.value for c in pack["A"]])

        # the question: no entry to approve before it is answered, and only a period that makes sense answers it
        x = f"{url}/items/{ask['id']}"
        h.api("PATCH", x, json={"status": "approved"}, expect=422)
        h.api("PATCH", x, json={"amount": 100}, expect=422)
        h.api("PATCH", x, json={"period": {"start": "2027-02-28", "end": "2026-09-01"}}, expect=422)
        h.api("PATCH", f"{url}/items/{lic['id']}", json={"period": {"start": "2026-06-31", "end": "2027-05-31"}}, expect=422)
        other = next(i for i in view["items"] if i["kind"] == "accrual")
        h.api("PATCH", f"{url}/items/{other['id']}", json={"period": {"start": "2026-09-01", "end": "2027-02-28"}}, expect=422)
        v = h.api("PATCH", x, json={"period": {"start": "2026-09-01", "end": "2027-02-28"}})
        ask = self.items(v)["BILL-X"]
        self.assertEqual((ask["status"], ask["data"]["amount"], ask["data"]["prepaid"]["by"], ask["data"]["prepaid"]["months_left"]),
                         ("proposed", 100.0, "person", 5))
        self.assertEqual(v["journal"]["entries"], 0)

        # approved by a person: the permit on the account a person names, and the later part of the insurance
        h.api("PATCH", x, json={"lines": [{"index": 0, "account": FEES[1], "account_code": FEES[0]}]})
        h.api("PATCH", x, json={"status": "approved"})
        h.api("PATCH", x, json={"period": {"start": "2026-09-01", "end": "2026-12-31"}}, expect=409)
        h.api("PATCH", f"{url}/items/{ins['id']}", json={"status": "approved"})
        v = h.api("POST", f"{url}/refresh", json={})
        self.assertEqual({k: (i["id"], i["status"]) for k, i in self.items(v).items()},
                         {"BILL-LIC": (lic["id"], "proposed"), "BILL-INS": (ins["id"], "approved"), "BILL-X": (ask["id"], "approved")})
        journal = list(csv.reader(io.StringIO(h.client.get(f"{url}/journal.csv").content.decode("utf-8-sig"))))[1:]
        self.assertEqual(sorted((r[0], r[3], r[6], r[7]) for r in journal),
                         [("2026-09-30", "1300", "", "100.0"), ("2026-09-30", "1300", "2200.0", ""),
                          ("2026-09-30", "6200", "", "2200.0"), ("2026-09-30", "6400", "100.0", "")])

        # imported: neither is proposed again in September, and October knows the period and the cost account
        self.upload([[date.fromisoformat(r[0]), *r[1:6], float(r[6] or 0) or None, float(r[7] or 0) or None, r[8], None, None] for r in journal])
        again = self.items(h.api("POST", f"{url}/refresh", json={}))
        self.assertEqual({k: i["status"] for k, i in again.items()}, {"BILL-LIC": "proposed", "BILL-INS": "resolved", "BILL-X": "resolved"})
        _, october = self.close("2026-10")
        self.assertEqual({(i["data"]["prepaid"]["amount"], i["data"]["amount"], i["data"]["lines"][0]["account"], i["data"]["prepaid"]["months_left"])
                          for i in october.values()},
                         {(1200.0, 100.0, "Other costs", 7), (600.0, 100.0, "Professional fees", 4), (2200.0, 200.0, "Insurance", 10)})
        done = [a["action"] for a in h.engine.db.all("SELECT action FROM audit_log WHERE target = ?", (ask["id"],))]
        self.assertEqual(done, ["close.item"] * 3)

    def test_a_rejected_question_rests_and_a_changed_amount_is_approved_anew(self) -> None:
        h = self.h
        url, items = self.close("2026-09")
        h.api("PATCH", f"{url}/items/{items['BILL-X']['id']}", json={"status": "rejected", "note": "A deposit"})
        self.assertEqual(self.items(h.api("POST", f"{url}/refresh", json={}))["BILL-X"]["status"], "rejected")
        self.assertNotIn("BILL-X", self.close("2026-10")[1])
        lic = f"{url}/items/{items['BILL-LIC']['id']}"
        h.api("PATCH", lic, json={"status": "approved"})
        credit = [[date(2026, 9, 20), "CN-1", "Journal", *acc, dr, cr, "Credit note", "Licences Co", None]
                  for acc, dr, cr in ((AP, 300, None), (PREPAID, None, 300))]
        self.upload(credit)
        item = self.items(h.api("POST", f"{url}/refresh", json={}))["BILL-LIC"]
        self.assertEqual((item["status"], item["data"]["prepaid"]["needs"], item["data"]["lines"]), ("proposed", "credited", []))


if __name__ == "__main__":
    unittest.main()
