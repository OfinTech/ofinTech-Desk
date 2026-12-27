"""What an import or a sync changes in a month that was already closed.

The ledger is small enough to work out by hand. November 2026 is closed with revenue 100,000 and rent 60,000, a profit
of 40,000. Then the ledger is read again with a credit note of 5,000 dated 28 November and a repair of 3,000 dated 30
November, not paid: revenue 95,000, costs 63,000, profit 32,000. So revenue -5,000, profit -8,000, cash 0.

``DESK_CLOSED_MONTH_LINES=500000`` measures the comparison on a ledger of that many lines and holds it to
``MOST_SECONDS``. Without it the same check runs on a small ledger and looks at the result only: how long a shared
build machine takes says little.
"""

from __future__ import annotations

import asyncio
import csv
import io
import os
import time
import unittest
from typing import Any
from unittest import mock

from desk_engine.connectors.accounting import GL_COLUMNS, sync_connection
from desk_engine.data import store
from desk_engine.db import loads
from desk_engine.errors import UpstreamError

from .helpers import Harness

LINES = int(os.environ.get("DESK_CLOSED_MONTH_LINES") or 0)
MOST_SECONDS = 60

BANK = ("1000", "Bank", "Bank")
AR = ("1200", "Receivables", "Receivable")
AP = ("2000", "Payables", "Payable")
SALES = ("4000", "Sales", "Income")
RENT = ("6100", "Rent", "Expense")
REPAIRS = ("6200", "Repairs", "Expense")
KINDS = ("added", "removed", "changed")
EFFECT = ("revenue", "profit", "cash")


def entry(day: str, ref: str, party: str, text: str, debit: tuple, credit: tuple, amount: float, tag: str = "") -> list[list[Any]]:
    return [[day, ref, "Journal", *debit, amount, None, text, party, tag], [day, ref, "Journal", *credit, None, amount, text, party, tag]]


OCTOBER = entry("2026-10-05", "INV-1", "Customer A", "October", AR, SALES, 50000)
INVOICE = entry("2026-11-05", "INV-2", "Customer A", "November", AR, SALES, 100000)
RENT_PAID = entry("2026-11-10", "PAY-1", "Landlord", "Office rent", RENT, BANK, 60000)
DECEMBER = entry("2026-12-02", "INV-3", "Customer A", "December", AR, SALES, 20000)
BOOKS = OCTOBER + INVOICE + RENT_PAID + DECEMBER
CREDIT_NOTE = entry("2026-11-28", "CN-1", "Customer A", "Credit for November", SALES, AR, 5000)
REPAIR = entry("2026-11-30", "BILL-9", "Fixers", "Door repair", REPAIRS, AP, 3000)


def file(rows: list[list[Any]]) -> bytes:
    out = io.StringIO()
    csv.writer(out).writerows([[c["name"] for c in GL_COLUMNS], *rows])
    return out.getvalue().encode()


class ClosedMonths(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)
        self.ws = self.h.setup_workspace(with_model=False)
        self.did = self.upload(BOOKS, into=None)["dataset"]["id"]
        self.run = self.close("2026-11")

    # -- what people do, through the routes of the pages ------------------------------------------------------------
    def upload(self, rows: list[list[Any]], into: str | None = "", expect: int = 200) -> dict[str, Any]:
        data = {} if into is None else {"dataset_id": into or self.did}
        return self.h.api("POST", f"/api/w/{self.ws}/cost-centres/ledger/upload", expect=expect,
                          files={"file": ("GL.csv", file(rows))}, data=data)

    def close(self, month: str, did: str | None = None) -> str:
        run = self.h.api("POST", f"/api/w/{self.ws}/close", json={"month": month, "dataset_id": did or self.did})["id"]
        self.status(run, "closed")
        return run

    def status(self, run: str, status: str) -> None:
        self.h.api("POST", f"/api/w/{self.ws}/close/{run}/status", json={"status": status})

    def view(self, run: str | None = None) -> dict[str, Any]:
        return self.h.api("GET", f"/api/w/{self.ws}/close/{run or self.run}")

    def imports(self, run: str | None = None) -> list[dict[str, Any]]:
        return (self.view(run).get("ledger_changes") or {}).get("imports", [])

    def audited(self) -> list[dict[str, Any]]:
        return [loads(r["detail"], {}) | {"target": r["target"], "user": r["user_id"]} for r in self.h.engine.db.all(
            "SELECT target, user_id, detail FROM audit_log WHERE action = 'close.ledger_changed' ORDER BY rowid")]

    def assertChange(self, found: dict[str, Any], kinds: tuple[int, int, int], effect: tuple[float, float, float]) -> None:
        self.assertEqual(tuple(found[k] for k in KINDS), kinds)
        self.assertEqual(tuple(found[k] for k in EFFECT), effect)

    def assertSilent(self) -> None:
        self.assertEqual((self.imports(), self.audited()), ([], []))

    def figures(self, month: str) -> tuple[float, float, float]:
        """Revenue, profit and the bank balance as the analysis pages work them out from the ledger."""
        from desk_engine.analysis.roles import INCOME_ROLES, PL_ROLES

        led, _ = self.h.engine.analysis.load(self.ws, self.did)
        profit = sum(led.flows[r][month] * (1 if r in INCOME_ROLES else -1) for r in PL_ROLES)
        return led.flows["revenue"][month], profit, led.stocks["cash"][month]

    # -- the example ------------------------------------------------------------------------------------------------
    def test_a_credit_note_and_a_cost_dated_in_a_closed_month(self) -> None:
        before, was = self.view(), self.figures("2026-11")
        self.assertEqual(was, (100000.0, 40000.0, -60000.0))
        up = self.upload(BOOKS + CREDIT_NOTE + REPAIR)
        now = self.figures("2026-11")
        self.assertEqual(now, (95000.0, 32000.0, -60000.0))
        found = self.imports()
        self.assertEqual(len(found), 1, "the closed month moved and the close says nothing")
        self.assertChange(found[0], (2, 0, 0), (-5000.0, -8000.0, 0.0))
        self.assertEqual(tuple(found[0][k] for k in EFFECT), tuple(b - a for a, b in zip(was, now, strict=True)))
        self.assertEqual([(e["entry"], e["change"], e["date"], e["party"], *(e[k] for k in EFFECT)) for e in found[0]["entries"]],
                         [("CN-1", "added", "2026-11-28", "Customer A", -5000.0, -5000.0, 0.0),
                          ("BILL-9", "added", "2026-11-30", "Fixers", 0.0, -3000.0, 0.0)])
        self.assertEqual([(ln["side"], ln["account_code"], ln["debit"], ln["credit"]) for ln in found[0]["entries"][0]["lines"]],
                         [("now", "4000", 5000.0, 0.0), ("now", "1200", 0.0, 5000.0)])
        # the person who imported is told at once, with the way to the close
        self.assertEqual([(m["month"], m["run_id"], m["profit"]) for m in up["closed_months"]], [("2026-11", self.run, -8000.0)])
        # the list of closes marks the month
        marked = self.h.api("GET", f"/api/w/{self.ws}/close")["runs"]
        self.assertEqual([(r["month"], r["ledger_changes"]) for r in marked], [("2026-11", 1)])
        # and the close itself is as it was
        after = self.view()
        self.assertEqual({k: v for k, v in after.items() if k != "ledger_changes"},
                         {k: v for k, v in before.items() if k != "ledger_changes"})

    def test_the_audit_log_and_a_webhook_carry_the_totals_and_no_entries(self) -> None:
        self.h.api("POST", f"/api/w/{self.ws}/webhooks", json={"direction": "out", "name": "ERP", "events": ["close"],
                                                               "url": "https://erp.example.com/hooks/desk"})
        self.upload(BOOKS + CREDIT_NOTE + REPAIR)
        totals = {"month": "2026-11", "ledger": "GL · General ledger", "status": "changed", "added": 2, "removed": 0,
                  "changed": 0, "revenue": -5000.0, "profit": -8000.0, "cash": 0.0}
        me = self.h.engine.db.scalar("SELECT id FROM users")
        self.assertEqual(self.audited(), [totals | {"target": self.run, "user": me}])
        sent = self.h.engine.db.all("SELECT payload FROM webhook_deliveries WHERE event = 'close.ledger_changed'")
        self.assertEqual([(loads(s["payload"])["target"], loads(s["payload"])["detail"]) for s in sent], [(self.run, totals)])

    def test_a_cost_that_was_paid_moves_cash(self) -> None:
        self.upload(BOOKS + entry("2026-11-30", "PAY-2", "Fixers", "Door repair", REPAIRS, BANK, 3000))
        self.assertChange(self.imports()[0], (1, 0, 0), (0.0, -3000.0, -3000.0))
        self.assertEqual(self.figures("2026-11")[2], -63000.0)

    # -- nothing to say ---------------------------------------------------------------------------------------------
    def test_the_same_ledger_in_another_order_says_nothing(self) -> None:
        self.assertEqual(self.upload(BOOKS).get("closed_months", []), [])
        self.upload(BOOKS[::-1])
        self.assertSilent()

    def test_a_change_in_an_open_month_says_nothing(self) -> None:
        self.upload([r for r in BOOKS if r not in OCTOBER] + entry("2026-10-05", "INV-1", "Customer A", "October", AR, SALES, 1)
                    + entry("2026-12-20", "INV-4", "Customer B", "New", AR, SALES, 700))
        self.assertSilent()

    def test_tags_types_and_a_renamed_account_say_nothing(self) -> None:
        rows = [list(r) for r in BOOKS]
        for r in rows:
            r[2], r[10] = "Invoice", "Project: Tower"
            if r[3] == "6100":
                r[4] = "Rent and rates"
        self.upload(rows)
        self.assertSilent()

    def test_the_same_figures_stored_another_way_say_nothing(self) -> None:
        rows = [[f"{r[0]} 00:00:00", f" {r[1]} ", *r[2:6], float(r[6] or 0), float(r[7] or 0), *r[8:10], None] for r in BOOKS]
        store.replace_rows(self.h.engine, self.ws, self.did, [dict(c) for c in GL_COLUMNS], rows)
        self.assertSilent()

    def test_a_file_that_is_refused_leaves_the_lines_and_no_notice(self) -> None:
        self.upload([*BOOKS, ["no date", "X", "", *RENT, 1, None, "", "", ""]], expect=422)
        self.assertSilent()
        self.assertEqual(self.figures("2026-11")[0], 100000.0)

    def test_an_import_that_fails_half_way_leaves_the_lines_and_no_notice(self) -> None:
        with mock.patch("desk_engine.data.store.dumps", side_effect=RuntimeError("disk")), self.assertRaises(RuntimeError):
            store.replace_rows(self.h.engine, self.ws, self.did, [dict(c) for c in GL_COLUMNS], BOOKS + CREDIT_NOTE)
        self.assertSilent()
        self.assertEqual(self.figures("2026-11")[0], 100000.0)

    # -- how entries are matched ------------------------------------------------------------------------------------
    def test_another_amount_is_a_changed_entry(self) -> None:
        self.upload(OCTOBER + entry("2026-11-05", "INV-2", "Customer A", "November", AR, SALES, 90000) + RENT_PAID + DECEMBER)
        found = self.imports()[0]
        self.assertChange(found, (0, 0, 1), (-10000.0, -10000.0, 0.0))
        self.assertEqual([(ln["side"], ln["account"], ln["debit"], ln["credit"]) for ln in found["entries"][0]["lines"]],
                         [("before", "Receivables", 100000.0, 0.0), ("before", "Sales", 0.0, 100000.0),
                          ("now", "Receivables", 90000.0, 0.0), ("now", "Sales", 0.0, 90000.0)])

    def test_another_party_is_a_changed_entry_without_an_effect(self) -> None:
        self.upload(OCTOBER + entry("2026-11-05", "INV-2", "Customer B", "November", AR, SALES, 100000) + RENT_PAID + DECEMBER)
        found = self.imports()[0]
        self.assertChange(found, (0, 0, 1), (0.0, 0.0, 0.0))
        self.assertEqual(found["entries"][0]["party"], "Customer B")

    def test_another_account_class_moves_the_profit(self) -> None:
        asset = ("6100", "Rent", "Asset")
        self.upload(OCTOBER + INVOICE + entry("2026-11-10", "PAY-1", "Landlord", "Office rent", asset, BANK, 60000) + DECEMBER)
        self.assertChange(self.imports()[0], (0, 0, 1), (0.0, 60000.0, 0.0))

    def test_an_entry_moved_to_the_next_month_is_gone_from_the_closed_one(self) -> None:
        self.upload(OCTOBER + INVOICE + entry("2026-12-01", "PAY-1", "Landlord", "Office rent", RENT, BANK, 60000) + DECEMBER)
        self.assertChange(self.imports()[0], (0, 1, 0), (0.0, 60000.0, 60000.0))

    def test_a_line_without_a_number_is_known_by_what_it_says(self) -> None:
        def bare(rows: list[list[Any]]) -> list[list[Any]]:
            return [[r[0], "", *r[2:6], r[6] or 0, r[7] or 0, *r[8:]] for r in rows]

        def replace(rows: list[list[Any]]) -> None:
            store.replace_rows(self.h.engine, self.ws, self.did, [dict(c) for c in GL_COLUMNS], rows)

        self.status(self.run, "open")
        replace(bare(BOOKS))
        self.status(self.run, "closed")
        late = [["2026-11-01", "", "Journal", *REPAIRS, 40, 0, "Late", "Fixers", ""]]
        replace(late + bare(BOOKS))
        self.assertChange(self.imports()[0], (1, 0, 0), (0.0, -40.0, 0.0))
        self.assertEqual(len(self.imports()), 1)
        replace(late + late + bare(BOOKS))        # the same line twice is one more
        self.assertChange(self.imports()[0], (1, 0, 0), (0.0, -40.0, 0.0))
        self.assertEqual(len(self.imports()), 2)
        other = [["2026-11-02", "", "Journal", *REPAIRS, 7, 0, "Other", "Fixers", ""]]
        replace(late + other * 3 + bare(BOOKS))     # one of the two is gone, and three that are alike are three entries
        self.assertChange(self.imports()[0], (3, 1, 0), (0.0, 19.0, 0.0))

    def test_a_role_a_person_chose_counts_also_after_the_account_was_renamed(self) -> None:
        till = ("1300", "Till", "Asset")
        sale = entry("2026-11-07", "S-1", "Walk-in", "Sale", till, SALES, 200)
        self.status(self.run, "open")
        self.upload(BOOKS + sale)
        self.h.engine.db.insert("account_roles", {"workspace_id": self.ws, "dataset_id": self.did, "account_key": "1300|Till",
                                                  "role": "cash", "updated_at": time.time()})
        self.status(self.run, "closed")
        drawer = ("1300", "Drawer", "Asset")
        self.upload(BOOKS + entry("2026-11-07", "S-1", "Walk-in", "Sale", drawer, SALES, 250))
        self.assertChange(self.imports()[0], (0, 0, 1), (50.0, 50.0, 50.0))

    # -- what the ledger covers -------------------------------------------------------------------------------------
    def test_a_month_the_ledger_no_longer_covers_is_not_called_removed(self) -> None:
        self.upload(DECEMBER)
        found = self.imports()[0]
        self.assertEqual((found["status"], found["first"], found["last"]), ("left", "2026-12", "2026-12"))
        self.assertNotIn("removed", found)
        self.upload(DECEMBER)                       # still not there: said once
        self.assertEqual(len(self.imports()), 1)
        december = self.close("2026-12")
        self.upload(DECEMBER + entry("2026-12-09", "BILL-10", "Fixers", "Paint", REPAIRS, AP, 70))
        self.assertEqual((len(self.imports(december)), len(self.imports())), (1, 1))
        self.status(december, "open")
        self.upload(BOOKS)                          # there again: what it held before is not known any more
        self.assertEqual([x["status"] for x in self.imports()], ["back", "left"])
        self.assertEqual([a["status"] for a in self.audited()], ["left", "changed", "back"])

    def test_a_month_emptied_inside_the_ledger_is_entries_removed(self) -> None:
        self.upload(OCTOBER + DECEMBER)
        self.assertChange(self.imports()[0], (0, 2, 0), (-100000.0, -40000.0, 60000.0))

    # -- since when -------------------------------------------------------------------------------------------------
    def test_a_month_reopened_and_refreshed_has_taken_the_change_in(self) -> None:
        self.upload(BOOKS + REPAIR)
        self.status(self.run, "open")
        self.assertEqual(len(self.imports()), 1)    # reopened: still what the figures do not hold
        self.h.api("POST", f"/api/w/{self.ws}/close/{self.run}/refresh", json={})
        self.assertEqual(self.imports(), [])
        self.upload(BOOKS)                          # an open month: nothing to say
        self.assertEqual(self.imports(), [])
        self.status(self.run, "closed")
        self.assertEqual(self.imports(), [])
        self.assertEqual(len(self.audited()), 1)

    def test_every_import_and_every_closed_month_by_itself(self) -> None:
        october = self.close("2026-10")
        self.upload(BOOKS + REPAIR)
        self.upload(BOOKS + REPAIR + CREDIT_NOTE + entry("2026-10-09", "PAY-0", "Fixers", "Paint", REPAIRS, BANK, 70))
        self.assertEqual([[x[k] for k in EFFECT] for x in self.imports()], [[-5000.0, -5000.0, 0.0], [0.0, -3000.0, 0.0]])
        self.assertEqual([[x[k] for k in EFFECT] for x in self.imports(october)], [[0.0, -70.0, -70.0]])

    def test_another_ledger_is_not_compared(self) -> None:
        other = self.upload(OCTOBER, into=None)["dataset"]["id"]
        self.upload(OCTOBER + REPAIR, into=other)
        self.assertSilent()

    def test_a_deleted_close_takes_its_notices_with_it(self) -> None:
        self.upload(BOOKS + REPAIR)
        self.h.api("DELETE", f"/api/w/{self.ws}/close/{self.run}", expect=None)
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM close_changes"), 0)

    # -- the other two ways in --------------------------------------------------------------------------------------
    @staticmethod
    def pushed(rows: list[list[Any]]) -> list[dict[str, Any]]:
        return [{"date": r[0], "entry": r[1], "account_code": r[3], "account": r[4], "account_class": r[5], "debit": r[6] or 0,
                 "credit": r[7] or 0, "description": r[8], "party": r[9]} for r in rows]

    def test_lines_pushed_by_another_system(self) -> None:
        key = self.h.api("POST", f"/api/w/{self.ws}/connections/custom", json={"label": "ERP", "mode": "push"})["ingest_key"]

        def push(rows: list[list[Any]]) -> str:
            r = self.h.client.post("/api/ingest/v1/accounting/journal-lines", json={"lines": self.pushed(rows)},
                                   headers={"authorization": f"Bearer {key}"})
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()["dataset_id"]

        run = self.close("2026-11", push(BOOKS))
        push(BOOKS)
        self.assertEqual(self.imports(run), [])
        push(BOOKS + REPAIR)
        found = self.imports(run)
        self.assertChange(found[0], (1, 0, 0), (0.0, -3000.0, 0.0))
        self.assertIsNone(found[0]["by_name"])

    def test_a_sync_of_a_connection(self) -> None:
        books = {"rows": BOOKS}

        class Books:
            async def journal_lines(self, start: Any, end: Any) -> list[dict[str, Any]]:
                return ClosedMonths.pushed(books["rows"])

            async def none(self, *a: Any, **kw: Any) -> list[dict[str, Any]]:
                raise UpstreamError("not in this test")

            profit_and_loss = balance_sheet = invoices = bills = none

        connection = {"id": "cn_1", "workspace_id": self.ws, "provider": "odoo", "label": "Books", "config": "{}"}
        with mock.patch("desk_engine.connectors.accounting.client_for", return_value=Books()):
            did = asyncio.run(sync_connection(self.h.engine, connection))["datasets"]["general_ledger"]
            run = self.close("2026-11", did)
            asyncio.run(sync_connection(self.h.engine, connection))
            self.assertEqual(self.imports(run), [])
            books["rows"] = BOOKS + CREDIT_NOTE
            asyncio.run(sync_connection(self.h.engine, connection))
            self.assertChange(self.imports(run)[0], (1, 0, 0), (-5000.0, -5000.0, 0.0))
            books["rows"] = DECEMBER                # the window of 24 months has moved on
            asyncio.run(sync_connection(self.h.engine, connection))
            self.assertEqual(self.imports(run)[0]["status"], "left")

    # -- size -------------------------------------------------------------------------------------------------------
    def test_a_month_with_more_entries_than_are_kept(self) -> None:
        self.upload(BOOKS + [r for n in range(1, 251) for r in entry("2026-11-20", f"B{n}", "Fixers", "Part", REPAIRS, AP, n)])
        found = self.imports()[0]
        self.assertChange(found, (250, 0, 0), (0.0, -31375.0, 0.0))             # 1 + 2 + ... + 250
        self.assertEqual((len(found["entries"]), found["more"]), (200, 50))
        self.assertEqual((found["entries"][0]["entry"], found["entries"][-1]["entry"]), ("B250", "B51"))

    def test_a_long_ledger_with_every_month_closed(self) -> None:
        entries = max(LINES, 4800) // 2
        months = [f"{y}-{m:02d}" for y in (2025, 2026) for m in range(1, 13)]
        rows = [r for n in range(entries) for r in
                entry(f"{months[n % 24]}-{n % 28 + 1:02d}", f"E{n}", f"Customer {n % 500}", f"Order {n}", AR, SALES, 100 + n % 900)]
        did = self.upload(BOOKS, into=None)["dataset"]["id"]
        columns = [dict(c) for c in GL_COLUMNS]
        store.replace_rows(self.h.engine, self.ws, did, columns, rows)
        for n, month in enumerate(months):
            self.h.engine.db.insert("close_runs", {"id": f"cl_{n}", "workspace_id": self.ws, "dataset_id": did, "month": month,
                                                   "status": "closed", "prepared_at": 1.0, "created_at": 1.0, "updated_at": 1.0})
        rows[1] = [*rows[1][:7], 90, *rows[1][8:]]              # E0, January 2025: 100 becomes 90
        rows[0] = [*rows[0][:6], 90, *rows[0][7:]]
        started = time.perf_counter()
        changed_months = store.replace_rows(self.h.engine, self.ws, did, columns, rows)["closed_months"]
        took = time.perf_counter() - started
        self.assertEqual([(m["month"], *(m[k] for k in (*KINDS, *EFFECT))) for m in changed_months],
                         [("2025-01", 0, 0, 1, -10.0, -10.0, 0.0)])
        if LINES:
            print(f"\n{len(rows)} lines, 24 closed months: replaced and compared in {took:.1f} s")
            self.assertLess(took, MOST_SECONDS)


if __name__ == "__main__":
    unittest.main()
