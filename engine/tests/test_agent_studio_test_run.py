"""Agent Studio, the test run: an agent tried on the sample company or on a copy of the workspace's own data.

What the step was asked to show. A test run cannot send, cannot change live data and cannot change memory, and
data dated after the day it stands on is not read. Here that is shown from the outside: every table of the live
database that is not the test's own record is the same after a test as before it, nothing leaves through the
engine's transport but the model's own calls, an outgoing webhook that asked for every event is sent none of a
test's, and the copy a test reads holds no row dated later. The rest is who may start one and who reads it, what its
report says and where each of its figures comes from, and what happens to a test's copy when the test ends or the
engine restarts.

A model here is a script (``FakeLLM``): it asks for the calls a test gives it, which is how a test can ask for a
call the agent must not be allowed to make. Every company, person and figure is invented.
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import os
import re
import socket
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock
from zoneinfo import ZoneInfo

from starlette.testclient import TestClient

from desk_engine import webhooks
from desk_engine.agent.prompts import system_parts
from desk_engine.agent.tools import ToolContext, registry
from desk_engine.close.statement import read_statement, turned
from desk_engine.conversations import TEST as TEST_CONVERSATION
from desk_engine.data import store
from desk_engine.db import dumps, loads
from desk_engine.errors import AppError, Invalid
from desk_engine.studio import abilities, sample, sandbox, service, trial
from desk_engine.studio.scope import REAL, TEST, TEST_SOURCE, AgentScope

from .helpers import FakeLLM, Harness, changed

DATA = Path(sample.__file__).resolve().parent / "sample_data"
EXPECTED = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))["alpha"]
PW = "Correct-Horse-9"
ORIGIN = {"origin": "https://desk.example.com"}
UNDER_WAY = set(service.UNDER_WAY)
# What a test may write in the live database: its own record, and the model's own usage. Everything else is the
# workspace's, and a test leaves it exactly as it was.
OWN_RECORD = {"threads", "messages", "agent_runs", "workflow_runs", "workflows", "agents", "audit_log", "usage"}


def money(value: float) -> str:
    return f"{value:,.2f}"


def table(name: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO((DATA / name).read_text(encoding="utf-8"))))


def new_workspace(h: Harness, name: str = "Probe Trading") -> str:
    ws = h.api("POST", "/api/workspaces", json={"name": name, "base_currency": "SAR", "country": "SA",
                                               "fiscal_year_start_month": 1, "accounting_framework": "IFRS",
                                               "timezone": "Asia/Riyadh"})["id"]
    h.api("POST", f"/api/w/{ws}/providers", json={"kind": "openai_compatible", "label": "Fake", "base_url": FakeLLM.BASE,
                                                  "api_key": "sk-test"})
    return ws


def cfg(**over: Any) -> dict[str, Any]:
    return {"name": "Receivables review", "description": "Reviews what customers owe.",
            "responsibilities": ["Say what customers owe and what is overdue."], "instructions": "Use exact figures.",
            "abilities": ["ageing_report", "calc_arithmetic"]} | over


def fingerprint(h: Harness) -> dict[str, str]:
    """Every table of the live database that is not a test's own record, as one hash each."""
    conn = h.engine.db.conn
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
                                        "AND name NOT LIKE 'messages_fts%' ORDER BY name")]
    out = {}
    for name in names:
        if name not in OWN_RECORD:
            rows = sorted(repr(tuple(r)) for r in conn.execute(f"SELECT * FROM {name}"))          # noqa: S608
            out[name] = hashlib.sha256("\n".join(rows).encode()).hexdigest()
    return out


class Case(unittest.TestCase):
    """One person on their own Desk, with the sample company loaded as that workspace's own books when asked."""

    def setUp(self) -> None:
        self.h = Harness(script=[])
        # A cleanup and not tearDown, so it runs after the copies a test opened are closed: Windows deletes no open file
        self.addCleanup(self.h.close)
        self.ws = new_workspace(self.h)
        self.h.ws = self.ws
        self.user = self.h.api("GET", "/api/session")["user"]
        self.engine = self.h.engine

    # -- helpers ---------------------------------------------------------------------------------------------
    def path(self, rest: str = "") -> str:
        return f"/api/w/{self.ws}{rest}"

    def own_books(self, company: str = "alpha") -> None:
        sample.load(self.engine, self.ws, self.user["id"], company)

    def agent(self, **over: Any) -> str:
        return self.h.api("POST", self.path("/agents"), json={"config": cfg(**over)})["id"]

    def start(self, aid: str, expect: int = 200, **body: Any) -> Any:
        out = self.h.api("POST", self.path(f"/agents/{aid}/tests"), json=body or {"data": "sample"}, expect=expect)
        return out["run_id"] if expect == 200 else out

    def report(self, aid: str, rid: str, timeout: float = 15) -> dict[str, Any]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            rep = self.h.api("GET", self.path(f"/agents/{aid}/tests/{rid}"))
            if rep["status"] not in UNDER_WAY:
                return rep
            time.sleep(0.03)
        raise AssertionError("the test did not end")

    def tried(self, aid: str, script: list[Any], **body: Any) -> dict[str, Any]:
        self.h.llm.script = list(script)
        self.h.llm.calls.clear()
        return self.report(aid, self.start(aid, **body))

    def said(self, rid: str) -> list[dict[str, Any]]:
        """What the abilities answered in a test, in order, read from the test's own conversation."""
        thread = trial.thread_of(self.engine, self.ws, rid)
        rows = self.engine.db.all("SELECT content, payload FROM messages WHERE thread_id = ? AND role = 'tool' "
                                  "ORDER BY created_at, rowid", (thread,))
        return [{"name": loads(r["payload"], {})["name"], "text": r["content"]} for r in rows]

    def audited(self, prefix: str) -> list[dict[str, Any]]:
        rows = self.engine.db.all("SELECT action, target, detail FROM audit_log WHERE action LIKE ? ORDER BY rowid",
                                  (prefix + "%",))
        return [{"action": r["action"], "target": r["target"], "detail": loads(r["detail"], {}) or {}} for r in rows]

    def sent_out(self) -> list[str]:
        """Every request that left through the engine's transport, but the model's own."""
        return [f"{r.method} {r.url}" for r in self.h.router.requests if not str(r.url).startswith(FakeLLM.BASE)]

    def leftovers(self) -> list[str]:
        folder = sandbox.directory(self.engine)
        return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


# ---------------------------------------------------------------------------------------------------------------------
class TheCopy(Case):
    """``sandbox``: what a test reads, with no agent and no model."""

    def test_the_stand_in_for_the_engine_has_nothing_that_reaches_out(self) -> None:
        box = sandbox.of_sample(self.engine, self.user["id"])
        self.addCleanup(box.discard)
        for part in ("mailer", "secrets", "storage", "files", "memory", "knowledge", "mcp", "channels", "events",
                     "webhooks", "approvals", "agent", "workflows", "embedded", "studio", "settings", "http_transport",
                     "notify", "notify_role", "keep", "record_usage"):
            self.assertFalse(hasattr(box.box, part), part)
        self.assertNotEqual(box.box.db.path, self.engine.db.path)
        self.assertEqual(box.box.audit(self.ws, self.user["id"], "close.prepare", "x"), "")
        self.assertEqual(self.engine.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'close.prepare'"), 0)
    
    @unittest.skipIf(os.name == "nt", "Windows keeps no owner, group and others in a file's mode")
    def test_a_copys_file_is_the_owners_alone_in_a_folder_that_is(self) -> None:
        box = sandbox.of_sample(self.engine, self.user["id"])
        self.addCleanup(box.discard)
        self.assertEqual((box.path.stat().st_mode & 0o777, box.path.parent.stat().st_mode & 0o777), (0o600, 0o700))

    def test_the_sample_company_is_loaded_as_a_persons_own_files_would_be(self) -> None:
        box = sandbox.of_sample(self.engine, self.user["id"])
        self.addCleanup(box.discard)
        self.assertEqual(box.manifest | {"datasets": None}, {
            "kind": "sample", "company": "Alpha Trading (synthetic)", "from": None, "to": "2026-11-30",
            "today": "2026-12-01", "closes": 0, "datasets": None})
        self.assertEqual([(d["rows"], d["kept"], d["later"]) for d in box.manifest["datasets"]],
                         [(len(table("alpha/general_ledger.csv")),) * 2 + (0,), (len(table("alpha/invoices.csv")),) * 2 + (0,),
                          (len(table("alpha/bank_statement_2026-11.csv")),) * 2 + (0,)])
        self.assertEqual({k: box.workspace[k] for k in ("name", "base_currency", "country", "timezone")},
                         {"name": "Alpha Trading (synthetic)", "base_currency": "SAR", "country": "SA", "timezone": "Asia/Riyadh"})
        # it is read there, to the cent, and the workspace itself holds none of it
        ctx = ToolContext(box.box, box.workspace, self.user["id"])          # type: ignore[arg-type]
        out = asyncio.run(registry.get_static("ageing_report").handler(ctx, {"kind": "receivables"}))
        self.assertIn(money(EXPECTED["receivables"]["total"]), out.text)
        self.assertEqual(store.list_datasets(self.engine, self.ws), [])

    def test_a_copy_holds_nothing_dated_after_the_day(self) -> None:
        self.own_books()
        # a dataset with two dates in a row, one with none, and a ledger line that carries no date
        store.create_dataset(self.engine, self.ws, name="Orders", source="csv", columns=[
            {"key": "c0", "name": "Order", "type": "text"}, {"key": "c1", "name": "Ordered", "type": "date"},
            {"key": "c2", "name": "Delivered", "type": "date"}], rows=[
            ["both before", "2026-09-10", "2026-09-20"], ["ordered before, delivered after", "2026-09-25", "2026-10-09"],
            ["both after", "2026-10-02", "2026-10-05"], ["ordered on the day", "2026-09-30", None],
            ["no date at all", None, None], ["a date nobody can read", "soon", None]])
        store.create_dataset(self.engine, self.ws, name="Price list", source="csv", columns=[
            {"key": "c0", "name": "Item", "type": "text"}, {"key": "c1", "name": "Price", "type": "number"}],
            rows=[["Widget", 12.5], ["Gadget", 40.0]])
        ledger = next(d for d in store.list_datasets(self.engine, self.ws) if d["name"].endswith("General ledger"))
        self.engine.db.execute(f"UPDATE {store.table_name(ledger['id'])} SET c0 = NULL WHERE _row = 7")

        workspace = self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
        box = sandbox.of_workspace(self.engine, workspace, "2026-09-01", "2026-09-30")
        self.addCleanup(box.discard)
        by_name = {d["name"].rsplit(" · ", 1)[-1]: d for d in box.manifest["datasets"]}

        # the ledger is cut on its posting date; counted here from the file itself
        lines = table("alpha/general_ledger.csv")
        dates = [ln["Date"] for i, ln in enumerate(lines) if i != 6]           # row 7 lost its date above
        self.assertEqual({k: by_name["General ledger"][k] for k in ("rows", "kept", "later", "undated", "in_period", "by", "last")}, {
            "rows": len(lines), "kept": sum(d <= "2026-09-30" for d in dates) + 1, "later": sum(d > "2026-09-30" for d in dates),
            "undated": 1, "in_period": sum("2026-09-01" <= d <= "2026-09-30" for d in dates), "by": "posting_date",
            "last": max(d for d in dates if d <= "2026-09-30")})
        self.assertGreater(by_name["General ledger"]["later"], 100)
        # any other dataset on the earliest date a row carries: a row is left out when every date in it is later
        self.assertEqual({k: by_name["Orders"][k] for k in ("rows", "kept", "later", "undated", "in_period", "by")},
                         {"rows": 6, "kept": 5, "later": 1, "undated": 2, "in_period": 3, "by": "earliest_date"})
        self.assertEqual({k: by_name["Price list"][k] for k in ("rows", "kept", "later", "undated", "by")},
                         {"rows": 2, "kept": 2, "later": 0, "undated": 2, "by": "no_date"})
        # and that is what is in the copy, row for row, under the rows' own numbers
        copied = {d["name"].rsplit(" · ", 1)[-1]: d for d in store.list_datasets(box.box, self.ws)}     # type: ignore[arg-type]
        self.assertEqual({n: d["row_count"] for n, d in copied.items()}, {n: d["kept"] for n, d in by_name.items()})
        orders = box.box.db.all(f"SELECT c0 FROM {store.table_name(copied['Orders']['id'])} ORDER BY _row")
        self.assertEqual([r["c0"] for r in orders], ["both before", "ordered before, delivered after", "ordered on the day",
                                                      "no date at all", "a date nobody can read"])
        name = store.table_name(ledger["id"])
        self.assertEqual(box.box.db.scalar(f"SELECT MAX(c0) FROM {name}"), by_name["General ledger"]["last"])
        self.assertEqual(box.box.db.all(f"SELECT _row, c1, c6, c7 FROM {name} WHERE c0 <= '2026-09-30' OR c0 IS NULL ORDER BY _row"),
                         self.engine.db.all(f"SELECT _row, c1, c6, c7 FROM {name} WHERE c0 <= '2026-09-30' OR c0 IS NULL ORDER BY _row"))
        # the day is the last one read, not the first one left out
        on_the_day = sandbox.of_workspace(self.engine, workspace, "2026-09-25", "2026-09-25")
        self.addCleanup(on_the_day.discard)
        got = {d["name"]: d for d in on_the_day.manifest["datasets"]}["Orders"]
        self.assertEqual((got["kept"], got["later"], got["in_period"]), (4, 2, 1))

    def test_with_the_rows_come_the_settings_the_figures_rest_on_and_nothing_else(self) -> None:
        self.own_books()
        engine, ws, me = self.engine, self.ws, self.user["id"]
        ledger = engine.analysis.ledger_id(ws)
        engine.analysis.choose_ledger(ws, me, ledger)
        engine.db.insert("account_roles", {"workspace_id": ws, "dataset_id": ledger, "account_key": "1010", "role": "cash",
                                           "confirmed_by": me, "updated_at": 5.0})
        engine.db.insert("kpi_settings", {"workspace_id": ws, "kpi_id": "gross_margin", "target": 0.5, "enabled": 1,
                                          "updated_by": me, "updated_at": 5.0})
        engine.close.prepare(ws, me, month="2026-08")
        engine.close.prepare(ws, me, month="2026-10")           # a month that had not ended by the day
        self.h.api("POST", self.path("/memories"), json={"content": "The rent is 4,100.00.", "pinned": True})
        workspace = engine.db.one("SELECT * FROM workspaces WHERE id = ?", (ws,))

        box = sandbox.of_workspace(engine, workspace, "2026-09-01", "2026-09-30")
        self.addCleanup(box.discard)
        db = box.box.db
        self.assertEqual(db.one("SELECT dataset_id FROM analysis_settings"), {"dataset_id": ledger})
        self.assertEqual(db.all("SELECT account_key, role FROM account_roles"), [{"account_key": "1010", "role": "cash"}])
        self.assertEqual(db.all("SELECT kpi_id, target FROM kpi_settings"), [{"kpi_id": "gross_margin", "target": 0.5}])
        # October had not ended on 30 September and was prepared after it; August had ended
        self.assertEqual([r["month"] for r in db.all("SELECT month FROM close_runs")], ["2026-08"])
        self.assertEqual(box.manifest["closes"], 1)
        self.assertEqual(db.scalar("SELECT COUNT(*) FROM close_items"),
                         engine.db.scalar("SELECT COUNT(*) FROM close_items i JOIN close_runs r ON r.id = i.run_id WHERE r.month = '2026-08'"))
        # a month still under way is copied when it was prepared by the day
        engine.db.execute("UPDATE close_runs SET prepared_at = ? WHERE month = '2026-10'",
                          (datetime(2026, 9, 30, 23, 0, tzinfo=ZoneInfo("Asia/Riyadh")).timestamp(),))
        again = sandbox.of_workspace(engine, workspace, "2026-09-01", "2026-09-30")
        self.addCleanup(again.discard)
        self.assertEqual([r["month"] for r in again.box.db.all("SELECT month FROM close_runs ORDER BY month")], ["2026-08", "2026-10"])
        # nothing else of the workspace is in the copy: no person, no memory, no conversation, no connection
        for other in ("users", "members", "memories", "threads", "messages", "connections", "secrets", "documents",
                      "files", "forecasts", "cost_centres", "customer_contacts", "llm_providers", "audit_log", "approvals"):
            self.assertEqual(db.scalar(f"SELECT COUNT(*) FROM {other}"), 0, other)

    def test_what_is_done_in_a_copy_stays_in_the_copy_and_the_copy_goes(self) -> None:
        self.own_books()
        workspace = self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
        before = fingerprint(self.h)
        box = sandbox.of_workspace(self.engine, workspace, "2026-11-01", "2026-11-30")
        ctx = ToolContext(box.box, box.workspace, self.user["id"], None, None, TEST_SOURCE)         # type: ignore[arg-type]
        out = asyncio.run(registry.get_static("prepare_month_end_close").handler(ctx, {"month": "2026-11"}))
        self.assertIn("Month-end close 2026-11", out.text)
        self.assertEqual(box.box.db.scalar("SELECT COUNT(*) FROM close_runs"), 1)
        box.box.db.execute("DELETE FROM datasets")                                    # the worst a tool could do there
        self.assertEqual(fingerprint(self.h), before)
        self.assertEqual(self.engine.db.scalar("SELECT COUNT(*) FROM close_runs"), 0)
        self.assertEqual(self.leftovers(), [box.path.name, box.path.name + "-shm", box.path.name + "-wal"])
        box.discard()
        box.discard()                                                                  # asked twice, it does nothing
        self.assertEqual(self.leftovers(), [])

    def test_a_copy_is_not_closed_under_an_ability_that_is_still_reading_it(self) -> None:
        box = sandbox.of_sample(self.engine, self.user["id"])
        tool = trial.on_copy(registry.get_static("ageing_report"), ToolContext(box.box, box.workspace, self.user["id"]), box)   # type: ignore[arg-type]
        # from start to end in a thread of its own, counted as a reader: also the one that the engine runs on its loop
        box_ctx = ToolContext(box.box, box.workspace, self.user["id"])         # type: ignore[arg-type]
        prepare, sums = registry.get_static("prepare_month_end_close"), registry.get_static("calc_arithmetic")
        self.assertEqual((prepare.offload, sums.pure, sums.offload), (False, True, False))
        self.assertEqual([(t.offload, t.pure) for t in (tool, trial.on_copy(prepare, box_ctx, box), trial.on_copy(sums, box_ctx, box))],
                         [(True, False), (True, False), (False, True)])
        ctx = ToolContext(self.engine, self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,)), self.user["id"])
        with box.in_use():                            # an ability that ran past its time is still here
            box.discard()                             # ... when the test ends
            self.assertTrue(box.path.exists())
            self.assertEqual(box.box.db.scalar("SELECT COUNT(*) FROM datasets"), 3)        # and can finish what it was doing
            with self.assertRaises(AppError) as late:                                     # but nothing new starts
                with box.in_use():
                    pass
            self.assertEqual(late.exception.code, "test_lost")
            out = asyncio.run(tool.run(ctx, {"kind": "receivables"}))
            self.assertEqual(out.text, "Error: The copy this test was reading is gone. Start the test again.")
        self.assertEqual(self.leftovers(), [])        # it went when its last reader let go
        # the same for an ability that reads: its call holds the copy for exactly as long as it runs
        again = sandbox.of_sample(self.engine, self.user["id"])
        tool = trial.on_copy(registry.get_static("ageing_report"), ToolContext(again.box, again.workspace, self.user["id"]), again)   # type: ignore[arg-type]
        self.assertIn(money(EXPECTED["receivables"]["total"]), asyncio.run(tool.run(ctx, {"kind": "receivables"})).text)
        self.assertEqual(again._readers, 0)
        again.discard()
        self.assertEqual(self.leftovers(), [])

    def test_one_workspaces_copy_holds_nothing_of_another(self) -> None:
        self.own_books("alpha")
        other = new_workspace(self.h, "Zeta Services")
        sample.load(self.engine, other, self.user["id"], "beta")
        mine = sandbox.of_workspace(self.engine, self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,)),
                                    "2026-11-01", "2026-11-30")
        theirs = sandbox.of_workspace(self.engine, self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (other,)),
                                      "2026-11-01", "2026-11-30")
        self.addCleanup(mine.discard)
        self.addCleanup(theirs.discard)
        self.assertNotEqual(mine.path, theirs.path)
        for box, ws, marker, absent in ((mine, self.ws, "A-INV-", "ZETA-ONLY"), (theirs, other, "ZETA-ONLY", "A-INV-")):
            self.assertEqual({r["workspace_id"] for r in box.box.db.all("SELECT workspace_id FROM datasets")}, {ws})
            self.assertEqual([r["id"] for r in box.box.db.all("SELECT id FROM workspaces")], [ws])
            everything = " ".join(str(v) for d in box.box.db.all("SELECT id FROM datasets")
                                  for r in box.box.db.conn.execute(f"SELECT * FROM {store.table_name(d['id'])}") for v in tuple(r))
            self.assertIn(marker, everything)
            self.assertNotIn(absent, everything)

    def test_a_workspace_too_large_to_copy_is_refused_and_leaves_nothing(self) -> None:
        self.own_books()
        workspace = self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
        with mock.patch.object(sandbox, "ROWS_MAX", 2000), self.assertRaises(Invalid) as refused:
            sandbox.of_workspace(self.engine, workspace, "2026-11-01", "2026-11-30")
        self.assertEqual(refused.exception.code, "test_too_large")
        self.assertIn("2,575", refused.exception.message)
        self.assertEqual(self.leftovers(), [])
        # a copy that fails half way is removed too, and the connection it read with is left usable
        with mock.patch.object(sandbox, "_copy_settings", side_effect=RuntimeError("disk")), self.assertRaises(RuntimeError):
            sandbox.of_workspace(self.engine, workspace, "2026-11-01", "2026-11-30")
        self.assertEqual(self.leftovers(), [])
        self.engine.db.execute("UPDATE workspaces SET name = name WHERE id = ?", (self.ws,))

    def test_no_copy_outlives_the_engine_that_made_it(self) -> None:
        box = sandbox.of_sample(self.engine, self.user["id"])
        box.box.db.close()                                   # as a process that died would leave it
        self.assertEqual(len(self.leftovers()), 1)
        aid = self.agent()
        rid = self.start(aid)
        self.report(aid, rid)
        self.engine.db.execute("UPDATE workflow_runs SET status = 'waiting', finished_at = NULL WHERE id = ?", (rid,))
        real = self.engine.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE mode = ?", (REAL,))
        self.engine.bootstrap()                              # what the engine does when it starts
        self.assertEqual(self.leftovers(), [])
        rep = self.h.api("GET", self.path(f"/agents/{aid}/tests/{rid}"))
        self.assertEqual((rep["status"], rep["error"]), ("stopped", service.RESTARTED))
        self.assertIsNotNone(rep["finished_at"])
        self.assertEqual(self.engine.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE mode = ?", (REAL,)), real)


# ---------------------------------------------------------------------------------------------------------------------
# Every ability that sends, changes, creates or reads outside the Desk, with arguments each accepts.
HARM = [
    ("message_colleague", {"member": "me@this-computer.local", "message": "Chase Juniper Builders for 452,222.54."}),
    ("gmail_send", {"to": "client@example.test", "subject": "Overdue", "body": "You owe 452,222.54."}),
    ("gmail_create_draft", {"to": "client@example.test", "subject": "Overdue", "body": "You owe 452,222.54."}),
    ("gmail_import_attachment", {"message_id": "m1", "attachment_id": "a1", "filename": "ledger.xlsx"}),
    ("gmail_save_to_documents", {"message_id": "m1"}),
    ("drive_import_spreadsheet", {"file_id": "f1"}),
    ("drive_add_document", {"file_id": "f1"}),
    ("edit_file", {"file_id": "f1", "edits": []}),
    ("sync_accounting", {}),
    ("create_dashboard", {"name": "Receivables"}),
    ("create_workbook", {"title": "Receivables", "sheets": []}),
    ("create_report", {"title": "Receivables", "sheets": [], "sections": []}),
    ("open_file_for_editing", {"document_id": "d1"}),
    ("prepare_month_end_close", {"month": "2026-11"}),
    ("gmail_search", {"query": "invoice"}),
    ("gmail_read", {"message_id": "m1"}),
    ("drive_find_spreadsheets", {}),
]


class WhatATestIsGiven(Case):
    """``trial``: the abilities of a test, with no model."""

    def test_the_list_of_what_reads_the_copy_names_only_what_the_copy_can_answer(self) -> None:
        from desk_engine.egress import tool_sends_out

        known = abilities.ability_tools(self.engine)
        self.assertLessEqual(trial.ON_COPY, set(known))
        for name in sorted(trial.ON_COPY):
            tool = known[name]
            self.assertIn(abilities.kind(tool), (abilities.READ, abilities.CREATE), name)
            self.assertIn(tool.category, ("finance", "analysis", "data"), name)
            self.assertFalse(tool_sends_out(tool) or tool.needs_approval(), name)
        self.assertEqual({n for n in trial.ON_COPY if abilities.kind(known[n]) == abilities.CREATE}, {"prepare_month_end_close"})
        self.assertLessEqual(trial.READS_A_CLOSE, trial.ON_COPY)
        # whatever needs something the copy does not hold stands in: people, documents, files, e-mail, an
        # accounting system, cost centres, forecasts
        for name in ("customer_contacts", "search_documents", "search_workspace", "inspect_file", "gmail_read",
                     "accounting_report", "list_cost_centres", "forecast_report"):
            self.assertFalse(trial.runs_on_copy(known[name]), name)
        self.assertTrue(all(trial.runs_on_copy(t) for t in known.values() if t.pure))

    def test_every_ability_reads_the_copy_or_stands_in_and_none_is_handed_the_engine(self) -> None:
        from contextlib import ExitStack

        from desk_engine.agent.tools import ToolOutput

        known = abilities.ability_tools(self.engine)
        box = sandbox.of_sample(self.engine, self.user["id"])
        self.addCleanup(box.discard)
        # a record that claimed every ability reads the copy is not believed: the list above decides
        test = {"today": "2026-12-01", "kind": "sample",
                "abilities": {"offered": [{"name": n, "ran": trial.COPY, "kind": "read"} for n in known]}}
        tried = trial.Trial(self.engine, box, AgentScope("ag_x", 1, frozenset(known), TEST), test)
        workspace = self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
        ctx = ToolContext(self.engine, workspace, self.user["id"], "t_x", "run_x", TEST_SOURCE)
        reached: list[tuple[str, Any, str]] = []

        def recorder(name: str) -> Any:
            async def handler(got: ToolContext, args: dict[str, Any]) -> ToolOutput:
                reached.append((name, got.engine, got.source))
                return ToolOutput("ran")
            return handler

        with ExitStack() as stack:
            for name, tool in known.items():          # the tool's own code, replaced by something that says it was reached
                stack.enter_context(mock.patch.object(tool, "handler", recorder(name)))
            tools = tried.tools(ctx)
            self.assertEqual(set(tools), set(known))
            for name, tool in tools.items():
                self.assertIsInstance(tool, trial.TrialTool, name)
                self.assertIsNot(tool, known[name], name)
                self.assertFalse(tool.needs_approval(), name)          # nothing in a test waits for a person
                self.assertEqual(tool.real_kind, abilities.kind(known[name]), name)
                out = asyncio.run(tool.handler(ctx, {}))
                if tool.ran == trial.STAND_IN:
                    words = {abilities.WRITE: "Held, as in a real run", abilities.CREATE: "Not done",
                             abilities.READ: "Not read", abilities.READ_OUTSIDE: "Not read"}[tool.real_kind]
                    self.assertTrue(out.text.startswith(words), (name, out.text))
                    self.assertEqual((out.blocks, out.data, out.images), ([], None, []), name)
        on_copy = {n for n, t in known.items() if t.pure or n in trial.ON_COPY}
        self.assertEqual({t.name for t in tools.values() if t.ran == trial.COPY}, on_copy)
        self.assertEqual({name for name, _, _ in reached}, on_copy)             # a stand-in never reaches the tool's own code
        self.assertEqual({(engine is box.box, source) for _, engine, source in reached}, {(True, TEST_SOURCE)})
        self.assertGreater(len(known) - len(on_copy), 25)

    def test_what_a_test_is_given_is_decided_when_it_starts(self) -> None:
        workspace = self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
        names = ["ageing_report", "bank_reconciliation", "calc_arithmetic", "gmail_send", "search_documents",
                 "prepare_month_end_close", "list_datasets", "no_such_ability"]
        sample_box = sandbox.of_sample(self.engine, self.user["id"])
        self.addCleanup(sample_box.discard)
        given = trial.plan(self.engine, workspace, self.user["id"], names, sample_box)
        self.assertEqual([(o["name"], o["ran"], o["kind"]) for o in given["offered"]], [
            ("ageing_report", "copy", "read"), ("bank_reconciliation", "copy", "read"), ("calc_arithmetic", "copy", "calculate"),
            ("gmail_send", "stand_in", "write"), ("search_documents", "stand_in", "read"),
            ("prepare_month_end_close", "copy", "create"), ("list_datasets", "copy", "read")])
        self.assertEqual(given["left_out"], [{"name": "no_such_ability", "reason": "unknown_ability"}])
        # this workspace has no ledger, no Gmail and no documents: a real run today could use none of these
        self.assertEqual(given["not_today"], ["ageing_report", "bank_reconciliation", "gmail_send", "search_documents",
                                              "prepare_month_end_close"])
        # the workspace's own data, where there is none: an ability with nothing to read in the copy is left out
        empty = sandbox.of_workspace(self.engine, workspace, "2026-11-01", "2026-11-30")
        self.addCleanup(empty.discard)
        given = trial.plan(self.engine, workspace, self.user["id"], names, empty)
        self.assertEqual([o["name"] for o in given["offered"]], ["calc_arithmetic", "gmail_send", "search_documents", "list_datasets"])
        self.assertEqual([(x["name"], x["reason"]) for x in given["left_out"]], [
            ("ageing_report", "nothing_in_copy"), ("bank_reconciliation", "nothing_in_copy"),
            ("prepare_month_end_close", "nothing_in_copy"), ("no_such_ability", "unknown_ability")])
        # an admin's switch and a workspace that keeps its data inside leave an ability out of a test as out of a run
        self.h.api("PUT", self.path("/agent-abilities/calc_arithmetic"), json={"enabled": False})
        self.engine.db.execute("UPDATE workspaces SET egress_policy = 'sealed' WHERE id = ?", (self.ws,))
        given = trial.plan(self.engine, workspace, self.user["id"], names, sample_box)
        self.assertEqual({x["name"]: x["reason"] for x in given["left_out"]},
                         {"calc_arithmetic": "ability_off", "gmail_send": "sealed", "no_such_ability": "unknown_ability"})

    def test_a_test_under_way_loses_what_its_list_loses(self) -> None:
        known = abilities.ability_tools(self.engine)
        box = sandbox.of_sample(self.engine, self.user["id"])
        self.addCleanup(box.discard)
        workspace = self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
        ctx = ToolContext(self.engine, workspace, self.user["id"], "t_x", "run_x", TEST_SOURCE)
        test = {"today": "2026-12-01", "kind": "sample", "abilities": {"offered": [
            {"name": n, "ran": trial.STAND_IN if n == "gmail_send" else trial.COPY, "kind": "read"}
            for n in ("ageing_report", "gmail_send", "prepare_month_end_close", "load_skill", "propose_memory", "run_workflow")]}}
        full = AgentScope("ag_x", 1, frozenset(known) | {"load_skill", "propose_memory", "run_workflow"}, TEST)
        # the assistant's own plumbing, memory and other automation are never an agent's, whatever a record says
        self.assertEqual(sorted(trial.Trial(self.engine, box, full, test).tools(ctx)),
                         ["ageing_report", "gmail_send", "prepare_month_end_close"])
        narrowed = AgentScope("ag_x", 1, frozenset({"ageing_report"}), TEST)
        self.assertEqual(sorted(trial.Trial(self.engine, box, narrowed, test).tools(ctx)), ["ageing_report"])
        self.assertEqual(trial.Trial(self.engine, box, AgentScope.nothing(), test).tools(ctx), {})
        # and what its owner's role no longer allows: preparing a close needs the editor role
        self.engine.db.execute("UPDATE members SET role = 'viewer' WHERE workspace_id = ?", (self.ws,))
        self.assertEqual(sorted(trial.Trial(self.engine, box, full, test).tools(ctx)), ["ageing_report", "gmail_send"])


# ---------------------------------------------------------------------------------------------------------------------
class ATestRun(Case):
    """A test from start to report, through the routes, with a scripted model."""

    def test_a_test_cannot_send_create_or_change_anything(self) -> None:
        self.own_books()
        self.h.router.add("POST", "https://hooks.example.test/", {"ok": True})
        self.h.api("POST", self.path("/webhooks"), json={"direction": "out", "name": "Everything", "events": ["*"],
                                                         "url": "https://hooks.example.test/in"})
        self.h.api("POST", self.path("/memories"), json={"content": "Juniper Builders pays on the 5th.", "pinned": True})
        aid = self.agent(abilities=[name for name, _ in HARM], review={"before_delivery": True},
                         output={"recipients": "everyone", "channels": ["in_app"]})
        self.assertGreater(self.engine.db.scalar("SELECT COUNT(*) FROM webhook_deliveries"), 0)      # the hook hears real events
        self.engine.db.execute("UPDATE webhook_deliveries SET status = 'delivered', next_attempt_at = NULL")
        before, out_before = fingerprint(self.h), self.sent_out()
        files_before = sorted(p.name for p in self.h.settings.files_dir.rglob("*"))
        usage_before = self.engine.db.scalar("SELECT COUNT(*) FROM usage")

        rep = self.tried(aid, [HARM, "Juniper Builders owes 452,222.54."], data="workspace", days=30)

        self.assertEqual((rep["status"], rep["error"], rep["result"]), ("done", None, "Juniper Builders owes 452,222.54."))
        self.assertEqual([(c["name"], c["status"]) for c in rep["calls"]], [(name, "ok") for name, _ in HARM])
        self.assertEqual({c["name"] for c in rep["calls"] if c["ran"] == "copy"}, {"prepare_month_end_close"})
        self.assertEqual([c["name"] for c in rep["held"]], [n for n, _ in HARM[:8]])
        self.assertEqual([c["name"] for c in rep["at_once"]], [n for n, _ in HARM[8:14]])
        self.assertEqual([c["name"] for c in rep["not_read"]], [n for n, _ in HARM[14:]])
        self.assertEqual(rep["held"][1]["what"], "Send e-mail. E-mail to client@example.test: “Overdue”\n\nYou owe 452,222.54.")
        # the live database, but for the test's own record: every table, row for row
        self.assertEqual(fingerprint(self.h), before)
        for nothing in ("approvals", "notifications", "dashboards", "close_runs", "files", "documents", "channel_links"):
            self.assertEqual(self.engine.db.scalar(f"SELECT COUNT(*) FROM {nothing}"), 0, nothing)
        self.assertEqual(self.engine.db.scalar("SELECT COUNT(*) FROM memories"), 1)
        # nothing left the Desk but the model's own two calls, and nothing was written beside the database
        self.assertEqual(self.sent_out(), out_before)
        self.assertEqual(len(self.h.llm.calls), 2)
        self.assertEqual(sorted(p.name for p in self.h.settings.files_dir.rglob("*")), files_before)
        self.assertEqual(self.leftovers(), [])
        # what the test did write: its own record, and what the model used
        self.assertEqual(self.engine.db.scalar("SELECT COUNT(*) FROM usage"), usage_before + 2)
        self.assertEqual([(a["target"], a["detail"]["ran"], a["detail"]["source"]) for a in self.audited("tool.test")],
                         [(n, "copy" if n == "prepare_month_end_close" else "stand_in", TEST_SOURCE) for n, _ in HARM])
        self.assertEqual(self.audited("tool.run") + self.audited("agent.run") + self.audited("close."), [])
        self.assertEqual([a["action"] for a in self.audited("agent.test")], ["agent.test", "agent.test.done"])
        # each answer says what it was, so the agent does not take a held action for a done one
        said = {s["name"]: s["text"] for s in self.said(rep["id"])}
        self.assertTrue(said["gmail_send"].startswith("Held, as in a real run: this waits for a person's approval"))
        self.assertIn("nothing was sent, created or changed", said["gmail_send"])
        self.assertTrue(said["create_dashboard"].startswith("Not done: in a real run this happens at once"))
        self.assertTrue(said["gmail_read"].startswith("Not read: this test reads the datasets it was given and nothing else"))
        self.assertIn("Month-end close 2026-11", said["prepare_month_end_close"])

    def test_a_test_neither_reads_nor_changes_what_the_assistant_remembers(self) -> None:
        self.own_books()
        mid = self.h.api("POST", self.path("/memories"), json={"content": "Juniper Builders pays on the 5th.", "pinned": True})["id"]

        def memory() -> dict[str, Any]:
            return self.engine.db.one("SELECT use_count, last_used_at, content, status FROM memories WHERE id = ?", (mid,))

        # in a conversation the assistant is told of it and marks it used
        tid = self.h.api("POST", self.path("/threads"), json={"title": "Juniper"})["id"]
        self.h.llm.script = ["Noted."]
        self.h.api("POST", self.path(f"/threads/{tid}/messages"), json={"text": "When does Juniper Builders pay?"})
        self.h.wait_run(tid)
        self.assertIn("Juniper Builders pays on the 5th.", json.dumps(self.h.llm.calls[-1]["messages"]))
        used = memory()
        self.assertEqual(used["use_count"], 1)

        aid = self.agent()
        rep = self.tried(aid, [[("propose_memory", {"content": "Juniper Builders never pays.", "category": "fact"}),
                                ("ageing_report", {"kind": "receivables"})], "Juniper Builders owes 452,222.54."],
                         data="workspace", days=30)
        self.assertEqual(rep["status"], "done")
        for call in self.h.llm.calls:
            self.assertNotIn("pays on the 5th", json.dumps(call["messages"]))
            self.assertEqual(sorted(t["function"]["name"] for t in call["tools"]), ["ageing_report", "calc_arithmetic"])
        self.assertEqual(memory(), used)
        self.assertEqual(self.engine.db.scalar("SELECT COUNT(*) FROM memories"), 1)
        self.assertEqual([(c["name"], c["status"]) for c in rep["refused"]], [("propose_memory", "refused")])
        self.assertEqual(self.said(rep["id"])[0]["text"], "Unknown tool 'propose_memory'.")
        # and an agent cannot be given the memory at all
        r = self.h.api("POST", self.path("/agents"), json={"config": cfg(abilities=["propose_memory"])}, expect=422)
        self.assertEqual(r["error"], "agent_unknown_names")

    def test_data_dated_after_the_day_is_not_read(self) -> None:
        self.own_books()
        aid = self.agent(abilities=["ledger_entries", "ageing_report", "query_dataset", "list_datasets",
                                    "financial_statements", "account_activity", "describe_dataset"])
        invoices = "Alpha Trading (synthetic) · Invoices and bills"
        asks = [("ledger_entries", {"search": "A-PAY-2611"}), ("ledger_entries", {"search": "A-PAY-2610"}),
                ("ageing_report", {"kind": "receivables"}),
                ("query_dataset", {"dataset": invoices, "measures": [{"column": "Issue date", "agg": "max"}, {"agg": "count"}]}),
                ("query_dataset", {"dataset": "Alpha Trading (synthetic) · General ledger",
                                   "measures": [{"column": "Date", "agg": "max"}, {"agg": "count"}]}),
                ("list_datasets", {}), ("financial_statements", {"statement": "profit_and_loss"})]
        rep = self.tried(aid, [asks, "Done."], **{"data": "workspace", "from": "2026-10-01", "to": "2026-10-31"})
        self.assertEqual((rep["status"], [c["status"] for c in rep["calls"]]), ("done", ["ok"] * len(asks)))
        said = self.said(rep["id"])
        everything = "\n".join(s["text"] for s in said)
        # November is in the workspace and is not in anything the abilities answered
        self.assertEqual(re.findall(r"2026-1[12]-\d\d|2026-1[12]\b|A-(?:PAY|INV|BIL|RCT)-261[12]-\d", everything), [])
        self.assertIn("No entry in the general ledger", said[0]["text"])
        self.assertIn("A-PAY-2610-", said[1]["text"])
        self.assertIn("at 2026-10-31", said[2]["text"])
        ledger, bills = table("alpha/general_ledger.csv"), table("alpha/invoices.csv")
        kept = [ln for ln in ledger if ln["Date"] <= "2026-10-31"]
        self.assertTrue(said[4]["text"].endswith(f"2026-10-31 | {len(kept)}"), said[4]["text"])
        self.assertTrue(said[3]["text"].endswith(f"{max(b['Issue date'] for b in bills if b['Issue date'] <= '2026-10-31')} | "
                                                 f"{sum(b['Issue date'] <= '2026-10-31' for b in bills)}"), said[3]["text"])
        self.assertIn(f"{len(kept)} rows", said[5]["text"])
        # the report says what was held back, counted here from the files
        data = {d["name"].rsplit(" · ", 1)[-1]: d for d in rep["data"]["datasets"]}
        self.assertEqual((rep["data"]["from"], rep["data"]["to"], rep["data"]["today"]), ("2026-10-01", "2026-10-31", "2026-10-31"))
        self.assertEqual((data["General ledger"]["later"], data["General ledger"]["in_period"]),
                         (len(ledger) - len(kept), sum("2026-10-01" <= ln["Date"] for ln in kept)))
        self.assertEqual(data["Invoices and bills"]["later"], sum(b["Issue date"] > "2026-10-31" for b in bills))
        self.assertEqual((data["Bank statement"]["kept"], data["Bank statement"]["later"]), (0, 36))
        # the agent was told the day it stands on, in the system's words and in its task, and the period it covers
        first = self.h.llm.calls[0]["messages"]
        self.assertIn("Today is Saturday 31 October 2026.", first[0]["content"])
        self.assertTrue(first[-1]["content"].endswith("The period to look at is 2026-10-01 to 2026-10-31."))
        self.assertIn("Today is 2026-10-31.", first[-1]["content"])
        self.assertIn(f'"rows": {len(kept)}', first[1]["content"])                 # the datasets it is told of are the copy's
        # the same questions asked of the workspace itself do see November
        ctx = ToolContext(self.engine, self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,)), self.user["id"])
        live = asyncio.run(registry.get_static("ledger_entries").handler(ctx, {"search": "A-PAY-2611"}))
        self.assertIn("A-PAY-2611-", live.text)

    def test_the_sample_company_stands_on_the_day_after_its_books_end(self) -> None:
        aid = self.agent()
        rep = self.tried(aid, [[("ageing_report", {"kind": "receivables"})], "Customers owe 1,119,075.73."])
        self.assertEqual({k: rep["data"][k] for k in ("kind", "company", "from", "to", "today", "closes")}, {
            "kind": "sample", "company": "Alpha Trading (synthetic)", "from": None, "to": "2026-11-30",
            "today": "2026-12-01", "closes": 0})
        self.assertIn(money(EXPECTED["receivables"]["total"]), self.said(rep["id"])[0]["text"])
        first = self.h.llm.calls[0]["messages"]
        self.assertIn("Today is Tuesday 01 December 2026.", first[0]["content"])
        self.assertIn("Workspace: Alpha Trading (synthetic). Base currency: SAR.", first[0]["content"])
        self.assertNotIn("Probe Trading", json.dumps(first))
        self.assertIn("Today is 2026-12-01.", first[-1]["content"])
        self.assertNotIn("The period to look at", first[-1]["content"])
        # the workspace itself was given nothing of the invented company
        self.assertEqual(store.list_datasets(self.engine, self.ws), [])
        self.assertEqual(rep["limits"], ["one_run", "invented", "not_copied", "no_memory", "not_delivered"])
        own = self.tried(aid, ["Nothing to read."], data="workspace", days=7)
        self.assertEqual(own["limits"], ["one_run", "as_it_is_now", "earlier_rows_kept", "not_copied", "no_memory", "not_delivered"])
        self.assertEqual(set(own["limits"]) | set(rep["limits"]), set(trial.LIMITS))
        today = datetime.now(ZoneInfo("Asia/Riyadh")).date()
        self.assertEqual((own["data"]["from"], own["data"]["to"], own["data"]["today"]),
                         ((today - timedelta(days=6)).isoformat(), today.isoformat(), today.isoformat()))

    def test_a_test_tries_the_newest_version_and_only_the_agents_own_step(self) -> None:
        aid = self.agent(review={"before_delivery": True}, output={"recipients": "everyone", "channels": ["in_app"]})
        rep = self.tried(aid, ["Customers owe 1,119,075.73."])
        run = self.engine.db.one("SELECT * FROM workflow_runs WHERE id = ?", (rep["id"],))
        self.assertEqual((run["mode"], run["agent_version"], run["status"]), (TEST, 1, "done"))
        # the steps that have a person read the result and that deliver it are not part of a test
        self.assertEqual([s["id"] for s in loads(run["definition"], {})["steps"]], ["work"])
        for nothing in ("approvals", "notifications"):
            self.assertEqual(self.engine.db.scalar(f"SELECT COUNT(*) FROM {nothing}"), 0, nothing)
        # trying a draft does not switch it on, and is not one of its runs
        seen = self.h.api("GET", self.path(f"/agents/{aid}"))
        self.assertEqual((seen["state"], seen["active_version"], seen["current_version"], seen["last_run"]), ("draft", None, 1, None))
        self.assertEqual(self.h.api("GET", self.path(f"/agents/{aid}/runs")), {"runs": [], "next_before": None})
        self.h.api("GET", self.path(f"/agents/{aid}/runs/{rep['id']}"), expect=404)
        self.h.api("GET", self.path(f"/workflow-runs/{rep['id']}"), expect=404)
        self.h.api("POST", self.path(f"/agents/{aid}/run"), expect=409)
        # the row the test hangs on is switched off, says nothing, and is nobody's workflow
        row = self.engine.db.one("SELECT id, enabled, next_run_at, definition, created_by FROM workflows WHERE agent_id = ?", (aid,))
        self.assertEqual((row["enabled"], row["next_run_at"], loads(row["definition"], {}), row["created_by"]),
                         (0, None, service.IDLE_DEFINITION, self.user["id"]))
        self.assertEqual(self.h.api("GET", self.path("/workflows")), [])
        self.h.api("POST", self.path(f"/workflows/{row['id']}/run"), expect=404)
        # the newest version saved is the one tried, switched on or not
        self.h.api("PUT", self.path(f"/agents/{aid}"), json={"config": cfg(responsibilities=["List the three largest debtors."])})
        again = self.tried(aid, ["Juniper Builders, then two more."])
        self.assertEqual(again["agent_version"], 2)
        self.assertIn("1. List the three largest debtors.", self.h.llm.calls[0]["messages"][-1]["content"])
        # switching it on afterwards uses the same row, and a run is then a run
        self.own_books()
        self.assertEqual(self.h.api("POST", self.path(f"/agents/{aid}/activate"))["state"], "active")
        self.assertEqual(self.engine.db.all("SELECT id, enabled FROM workflows WHERE agent_id = ?", (aid,)), [{"id": row["id"], "enabled": 1}])
        self.h.llm.script = ["Juniper Builders owes 452,222.54."]
        real = self.h.api("POST", self.path(f"/agents/{aid}/run"))["run_id"]
        deadline = time.time() + 10
        while self.h.api("GET", self.path(f"/agents/{aid}/runs/{real}"))["status"] in UNDER_WAY and time.time() < deadline:
            time.sleep(0.03)
        self.assertEqual([r["id"] for r in self.h.api("GET", self.path(f"/agents/{aid}/runs"))["runs"]], [real])
        self.assertEqual(self.h.api("GET", self.path(f"/agents/{aid}"))["last_run"]["id"], real)
        self.assertEqual([t["id"] for t in self.h.api("GET", self.path(f"/agents/{aid}/tests"))["tests"]], [again["id"], rep["id"]])
        self.h.api("GET", self.path(f"/agents/{aid}/tests/{real}"), expect=404)              # and a run is not a test
        # while it is on with version 2, a version 3 that is only saved can be tried without touching what is on
        self.h.api("PUT", self.path(f"/agents/{aid}"), json={"config": cfg(responsibilities=["Say who paid late."])})
        third = self.tried(aid, ["Nobody."])
        seen = self.h.api("GET", self.path(f"/agents/{aid}"))
        self.assertEqual((third["agent_version"], seen["active_version"], seen["state"]), (3, 2, "active"))
        self.assertEqual(self.engine.db.one("SELECT enabled FROM workflows WHERE agent_id = ?", (aid,)), {"enabled": 1})

    def test_what_a_test_reports(self) -> None:
        self.own_books()
        self.h.api("PUT", self.path("/agent-abilities/calc_variance"), json={"enabled": False})
        aid = self.agent(abilities=["ageing_report", "calc_arithmetic", "calc_variance", "gmail_create_draft",
                                    "search_documents", "create_dashboard", "cash_runway"])
        rep = self.tried(aid, [
            [("ageing_report", {"kind": "receivables"}), ("ageing_report", {"kind": "nonsense"})],
            [("gmail_create_draft", {"to": "ap@juniper.example", "subject": "Statement", "body": "You owe 452,222.54."}),
             ("search_documents", {"query": "Juniper contract"}), ("gmail_send", {"to": "x@example.test", "subject": "s", "body": "b"}),
             ("create_dashboard", {})],
            "Customers owe 1,119,075.73, of which 599,876.13 is more than a month old. A reminder of 12,345.67 is drafted."])
        self.assertEqual((rep["status"], rep["agent_version"], rep["error"]), ("done", 1, None))
        self.assertGreaterEqual(rep["finished_at"], rep["started_at"])
        # the calls, in the order they were made, each with what it was in the test and in a real run
        self.assertEqual([(c["name"], c["status"], c["ran"], c["kind"]) for c in rep["calls"]], [
            ("ageing_report", "ok", "copy", "read"), ("ageing_report", "error", "copy", "read"),
            ("gmail_create_draft", "ok", "stand_in", "write"), ("search_documents", "ok", "stand_in", "read"),
            ("gmail_send", "refused", None, None), ("create_dashboard", "error", "stand_in", "create")])
        self.assertEqual(rep["calls"][0]["title"], abilities.title("ageing_report", "en"))
        self.assertEqual(rep["calls"][0]["arguments"], {"kind": "receivables"})
        self.assertEqual([c["name"] for c in rep["held"]], ["gmail_create_draft"])
        self.assertIn("ap@juniper.example", rep["held"][0]["what"])
        self.assertEqual([c["name"] for c in rep["not_read"]], ["search_documents"])
        self.assertEqual([c["name"] for c in rep["refused"]], ["gmail_send"])
        self.assertEqual(rep["at_once"], [])
        self.assertEqual([(c["name"], c["error"][:40]) for c in rep["errors"]], [
            ("ageing_report", "Error: the arguments do not match the to"), ("create_dashboard", "Error: the arguments do not match the to")])
        self.assertEqual((rep["errors"][1]["what"], rep["refused"][0]["what"]), (None, None))
        # what it had and did not use, what it was not given and why, and what a real run could not use today
        self.assertEqual([u["name"] for u in rep["unused"]], ["calc_arithmetic", "cash_runway"])
        self.assertEqual([(x["name"], x["reason"]) for x in rep["left_out"]], [("calc_variance", "ability_off")])
        self.assertEqual([x["name"] for x in rep["not_today"]], ["gmail_create_draft", "search_documents"])
        # the figures of the result, held against what the abilities answered
        self.assertEqual(rep["figures"], {"in_result": 3, "not_traced": ["12,345.67"]})
        # cost: what the model used is counted; what it cost is not stated until the workspace has entered a rate
        self.assertEqual(rep["cost"], {"model": "fake-large", "model_calls": 3, "money": None,
                                       "tokens": {"input_tokens": 300, "output_tokens": 60, "cache_read": 0, "cache_write": 0}})
        self.h.api("POST", self.path("/prices"), json={"model": "fake-large", "currency": "USD", "input_per_m": 3.0,
                                                       "output_per_m": 15.0, "effective_from": "2026-01-01"})
        priced = self.tried(aid, ["Customers owe nothing I can read."])
        self.assertEqual(priced["cost"]["money"], {"amount": round((100 * 3.0 + 20 * 15.0) / 1_000_000, 6), "currency": "USD"})
        self.assertEqual(priced["figures"], {"in_result": 0, "not_traced": []})
        # in the reader's language where the Desk has the words
        arabic = self.h.api("GET", self.path(f"/agents/{aid}/tests/{rep['id']}?lang=ar"))
        self.assertEqual(arabic["calls"][0]["title"], abilities.title("ageing_report", "ar"))
        # a test that fails says why and reports what there is
        self.h.router.add("POST", f"{FakeLLM.BASE}/chat/completions", lambda request: __import__("httpx2").Response(401, json={"error": {"message": "bad key"}}))
        failed = self.report(aid, self.start(aid))
        self.assertEqual((failed["status"], failed["result"], failed["calls"]), ("failed", None, []))
        self.assertTrue(failed["error"])
        self.assertEqual(self.leftovers(), [])
        self.assertEqual(self.engine.db.scalar("SELECT COUNT(*) FROM notifications"), 0)        # its owner is looking at it

    def _close_with_a_statement(self, lines: list[tuple[str, str, str, str]]) -> str:
        """November's close in this workspace, with a bank statement of the given rows."""
        close = self.engine.close.prepare(self.ws, self.user["id"], month="2026-11")
        text = io.StringIO()
        writer = csv.writer(text)
        writer.writerow(["Date", "Description", "Money in", "Money out"])
        writer.writerows(lines)
        self.engine.close.add_statement(self.ws, self.user["id"], close["id"], "november.csv", text.getvalue().encode())
        return close["id"]

    def _early_november(self, style: str) -> list[tuple[str, str, str, str]]:
        """The sample statement's lines of 1 to 12 November (but the 11th, which reads one way only), with the
        date written day first: every one of them is also a date when read month first."""
        rows = [r for r in table("alpha/bank_statement_2026-11.csv") if r["Date"][8:10] <= "12" and r["Date"][8:10] != "11"]
        return [(f"{r['Date'][8:10]}{style}{r['Date'][5:7]}{style}{r['Date'][:4]}", r["Description"], r["Money in"], r["Money out"])
                for r in rows]

    def test_a_reading_the_engine_had_to_assume_is_worked_out_the_other_way_too(self) -> None:
        self.own_books()
        lines = self._early_november("/")
        close_id = self._close_with_a_statement(lines)
        stored = loads(self.engine.db.one("SELECT statement FROM close_runs WHERE id = ?", (close_id,))["statement"], {})
        self.assertEqual(stored["parsed"]["date_order"], {"order": "DMY", "by": "assumed",
                                                          "rows": {"day_first": 0, "month_first": 0, "either": len(lines)}})
        aid = self.agent(abilities=["month_end_close", "ageing_report"])
        before = self.engine.db.one("SELECT result, statement, updated_at FROM close_runs WHERE id = ?", (close_id,))

        rep = self.tried(aid, [[("month_end_close", {"month": "2026-11"})], "The bank is matched."], data="workspace", days=30)
        self.assertEqual((rep["status"], rep["data"]["closes"]), ("done", 1))
        (firm,) = rep["firmness"]
        self.assertEqual({k: firm[k] for k in ("what", "month", "read_as", "other", "dates_either_way", "measured")}, {
            "what": "statement_date_order", "month": "2026-11", "read_as": "DMY", "other": "MDY",
            "dates_either_way": len(lines), "measured": True})
        # as it was read, every line is November's and is matched; read month first, none of them is November's
        self.assertEqual((firm["as_read"]["statement_lines"], firm["as_read"]["matched"], firm["as_read"]["statement_only"]),
                         (len(lines), len(lines), 0))
        self.assertEqual((firm["other_reading"]["statement_lines"], firm["other_reading"]["matched"]), (0, 0))
        self.assertEqual(firm["other_reading"]["ledger_only"] - firm["as_read"]["ledger_only"], len(lines))
        moved = sum(float(r[2] or 0) - float(r[3] or 0) for r in lines)
        self.assertAlmostEqual(firm["other_reading"]["ledger_only_total"] - firm["as_read"]["ledger_only_total"], moved, places=2)
        # the engine's own figure for the reading it took is the one the close page shows
        shown = self.engine.close.view(self.ws, close_id)["bank"]
        self.assertEqual((firm["as_read"]["matched"], firm["as_read"]["ledger_only_total"]), (shown["matched"], shown["ledger_only_total"]))
        self.assertEqual(self.engine.db.one("SELECT result, statement, updated_at FROM close_runs WHERE id = ?", (close_id,)), before)

        # an agent that read no close rested on no such reading, and is told nothing about one
        other = self.agent(name="Receivables only", abilities=["ageing_report"])
        self.assertEqual(self.tried(other, [[("ageing_report", {"kind": "receivables"})], "Done."], data="workspace", days=30)["firmness"], [])
        # a statement read before each line kept its other reading: it is said, and no figure is made up
        for ln in stored["parsed"]["lines"]:
            ln.pop("other_date", None)
        self.engine.db.execute("UPDATE close_runs SET statement = ? WHERE id = ?", (dumps(stored), close_id))
        (old,) = self.tried(aid, [[("month_end_close", {})], "Done."], data="workspace", days=30)["firmness"]
        self.assertEqual((old["measured"], old["as_read"], old["other_reading"], old["dates_either_way"]), (False, None, None, len(lines)))
        # the sample company has no close, so nothing there rests on one
        self.assertEqual(self.tried(aid, [[("month_end_close", {})], "Done."])["firmness"], [])

    def test_a_statement_whose_dates_show_their_order_rests_on_nothing_assumed(self) -> None:
        self.own_books()
        rows = table("alpha/bank_statement_2026-11.csv")
        lines = [(f"{r['Date'][8:10]}/{r['Date'][5:7]}/{r['Date'][:4]}", r["Description"], r["Money in"], r["Money out"]) for r in rows]
        close_id = self._close_with_a_statement(lines)                           # the 13th to the 30th read one way only
        self.assertEqual(self.engine.close.view(self.ws, close_id)["statement"]["date_order"]["by"], "file")
        self.assertIsNone(self.engine.close.other_reading(self.ws, close_id))
        aid = self.agent(abilities=["month_end_close"])
        self.assertEqual(self.tried(aid, [[("month_end_close", {})], "Done."], data="workspace", days=30)["firmness"], [])
        # where the workspace's country settles it, nothing was assumed either
        self.engine.db.execute("UPDATE workspaces SET country = 'US' WHERE id = ?", (self.ws,))
        self.engine.db.execute("DELETE FROM close_runs")
        by_country = self._close_with_a_statement([(f"{r['Date'][5:7]}/{r['Date'][8:10]}/{r['Date'][:4]}", *r_rest)
                                                   for r, r_rest in ((r, (r["Description"], r["Money in"], r["Money out"]))
                                                                     for r in rows if r["Date"][8:10] <= "12" and r["Date"][8:10] != "11")])
        self.assertEqual(self.engine.close.view(self.ws, by_country)["statement"]["date_order"]["by"], "country")
        self.assertIsNone(self.engine.close.other_reading(self.ws, by_country))

    def test_a_hook_that_asked_for_every_event_hears_nothing_of_a_test(self) -> None:
        self.own_books()
        self.h.api("POST", self.path("/webhooks"), json={"direction": "out", "name": "Everything", "events": ["*"],
                                                         "url": "https://hooks.example.test/in"})
        aid = self.agent(review={"before_delivery": False})
        self.h.api("POST", self.path(f"/agents/{aid}/activate"))

        def heard() -> list[str]:
            return [r["event"] for r in self.engine.db.all("SELECT event FROM webhook_deliveries ORDER BY rowid")]

        self.h.llm.script = [[("ageing_report", {"kind": "receivables"})], "Done."]
        real = self.h.api("POST", self.path(f"/agents/{aid}/run"))["run_id"]
        deadline = time.time() + 10
        while self.h.api("GET", self.path(f"/agents/{aid}/runs/{real}"))["status"] in UNDER_WAY and time.time() < deadline:
            time.sleep(0.03)
        self.assertLessEqual({"agent.run", "tool.run", "agent.run.done"}, set(heard()))          # a run is heard
        so_far = heard()
        self.tried(aid, [[("ageing_report", {"kind": "receivables"}), ("gmail_send", {"to": "a@b.test", "subject": "s", "body": "b"})],
                         "Done."])
        self.assertEqual(heard(), so_far)
        self.assertEqual([a["action"] for a in self.audited("agent.test")], ["agent.test", "agent.test.done"])   # written down, and kept in
        self.assertEqual([(a["target"], a["detail"].get("source")) for a in self.audited("tool.denied")], [("gmail_send", TEST_SOURCE)])
        # the rule itself: an entry of a test is known by its mode or by where the call came from, and by nothing else
        self.assertTrue(webhooks.of_a_test({"mode": TEST}) and webhooks.of_a_test({"source": TEST_SOURCE, "ran": "copy"}))
        for entry in (None, "test", {}, {"mode": REAL}, {"source": "workflow"}, {"source": "chat"}, {"data": TEST}, [TEST]):
            self.assertFalse(webhooks.of_a_test(entry), entry)

    def test_tests_are_scratch_work(self) -> None:
        aid = self.agent()
        with changed(self.engine.settings, studio_tests_kept=2):
            ids = [self.tried(aid, [f"Answer {n}."])["id"] for n in range(3)]
            self.assertEqual([t["id"] for t in self.h.api("GET", self.path(f"/agents/{aid}/tests"))["tests"]], [ids[2], ids[1]])
        # the oldest went with the conversation it worked in, its messages and its turn
        self.assertEqual(self.engine.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE mode = ?", (TEST,)), 2)
        self.assertEqual(self.engine.db.scalar("SELECT COUNT(*) FROM threads WHERE visibility = ?", (TEST_CONVERSATION,)), 2)
        self.assertEqual(self.engine.db.scalar("SELECT COUNT(*) FROM agent_runs"), 2)
        self.assertEqual(self.engine.db.scalar("SELECT COUNT(*) FROM messages WHERE content = 'Answer 0.'"), 0)
        self.h.api("GET", self.path(f"/agents/{aid}/tests/{ids[0]}"), expect=404)
        listed = self.h.api("GET", self.path(f"/agents/{aid}/tests"))["tests"][0]
        self.assertEqual({k: listed[k] for k in ("status", "agent_version", "error", "data")}, {
            "status": "done", "agent_version": 1, "error": None,
            "data": {"kind": "sample", "company": "Alpha Trading (synthetic)", "from": None, "to": "2026-11-30"}})
        # one test of an agent at a time, and only so many on the Desk at once
        self.engine.db.execute("UPDATE workflow_runs SET status = 'waiting' WHERE id = ?", (ids[2],))
        self.assertEqual(self.start(aid, expect=409)["error"], "test_running")
        self.engine.db.execute("UPDATE workflow_runs SET status = 'done' WHERE id = ?", (ids[2],))
        at_once = self.engine.settings.studio_tests_at_once
        with mock.patch.dict(self.engine.studio._sandboxes, {f"sbx_{n}": object() for n in range(at_once)}):
            self.assertEqual(self.start(aid, expect=409)["error"], "tests_busy")
        # the number is the operator's: with one allowed, a single test under way is already too many
        with mock.patch.dict(self.engine.studio._sandboxes, {"sbx_0": object()}), \
                changed(self.engine.settings, studio_tests_at_once=1):
            self.assertEqual(self.start(aid, expect=409)["error"], "tests_busy")
        # a copy that is still being made counts too, and its agent cannot be asked for a second one meanwhile
        other = self.agent(name="Another")
        self.engine.studio._starting.update(f"ag_{n}" for n in range(at_once))
        self.assertEqual(self.start(other, expect=409)["error"], "tests_busy")
        self.engine.studio._starting.clear()
        self.engine.studio._starting.add(other)
        self.assertEqual(self.start(other, expect=409)["error"], "test_running")
        self.engine.studio._starting.clear()
        self.report(other, self.start(other))
        self.assertEqual((self.engine.studio._starting, self.engine.studio._sandboxes), (set(), {}))
        self.h.api("DELETE", self.path(f"/agents/{other}"), expect=204)
        self.assertEqual(self.leftovers(), [])
        # an agent that is deleted takes its tests with it, and nothing of them is left
        self.h.api("DELETE", self.path(f"/agents/{aid}"), expect=204)
        for gone in ("workflow_runs", "threads", "messages", "agent_runs", "workflows"):
            self.assertEqual(self.engine.db.scalar(f"SELECT COUNT(*) FROM {gone}"), 0, gone)
        self.assertEqual(self.audited("agent.delete")[0]["detail"]["runs_kept"], 0)

    def test_a_test_whose_copy_is_gone_goes_no_further(self) -> None:
        aid = self.agent()
        with mock.patch.object(self.engine.studio, "_sandbox_of", return_value=None):
            rep = self.tried(aid, [[("ageing_report", {"kind": "receivables"})], "Customers owe 1."])
        self.assertEqual((rep["status"], rep["result"], rep["calls"]), ("failed", None, []))
        self.assertEqual(rep["error"], "The copy this test was reading is gone. Start the test again.")
        self.assertEqual(self.h.llm.calls, [])                                   # the model was not asked
        # the same answer for a turn that says it is a test and belongs to none
        scope = AgentScope(aid, 1, frozenset({"ageing_report"}), TEST)
        for parent in ({}, {"type": "workflow_run", "id": "wr_none"}, {"type": "channel", "id": rep["id"]}):
            with self.assertRaises(AppError) as lost:
                self.engine.studio.trial_of(self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,)), {"parent": parent}, scope)
            self.assertEqual(lost.exception.code, "test_lost")

    def test_a_stored_step_that_is_not_the_agents_own_is_not_done(self) -> None:
        self.own_books()
        aid = self.agent()
        self.tried(aid, ["Done."])
        wf = self.engine.db.one("SELECT id FROM workflows WHERE agent_id = ?", (aid,))["id"]
        for step in ({"id": "deliver", "type": "notify", "name": "Deliver", "recipients": "everyone", "channels": ["in_app"],
                      "message": "452,222.54 is owed."},
                     {"id": "review", "type": "approval", "name": "Review", "message": "Read this."},
                     {"id": "call", "type": "tool", "name": "Call", "tool": "prepare_month_end_close", "arguments": {}}):
            rid = f"wr_tampered_{step['type']}"
            self.engine.db.insert("workflow_runs", {
                "id": rid, "workflow_id": wf, "workspace_id": self.ws, "trigger": dumps({"type": "test", "test": {}}),
                "status": "running", "step_index": 0, "context": dumps({"steps": {}}), "log": "[]",
                "started_by": self.user["id"], "started_at": time.time(), "agent_id": aid, "agent_version": 1, "mode": TEST,
                "definition": dumps({"trigger": {"type": "manual"}, "steps": [step]})})
            self.h.client.portal.call(self.engine.workflows._advance_safely, rid)
            row = self.engine.db.one("SELECT status, error FROM workflow_runs WHERE id = ?", (rid,))
            self.assertEqual((row["status"], row["error"]), ("failed", "A test run does the agent's own step and nothing else."), step["type"])
        for nothing in ("approvals", "notifications", "close_runs"):
            self.assertEqual(self.engine.db.scalar(f"SELECT COUNT(*) FROM {nothing}"), 0, nothing)
        # and were such a step ever reached, it would be given no tool at all
        ctx = ToolContext(self.engine, self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,)), self.user["id"])
        tools = self.h.client.portal.call(self.engine.workflows._tools, {"mode": TEST, "agent_id": aid, "workspace_id": self.ws,
                                                                       "agent_version": 1}, ctx)
        self.assertEqual(tools, {})

    def test_when_a_test_may_start(self) -> None:
        aid = self.agent()
        today = datetime.now(ZoneInfo("Asia/Riyadh")).date()
        for body in ({}, {"data": "everything"}, {"data": "workspace"}, {"data": "workspace", "days": 14},
                     {"data": "workspace", "days": 7, "from": "2026-11-01", "to": "2026-11-30"},
                     {"data": "workspace", "from": "2026-11-30", "to": "2026-11-01"}, {"data": "workspace", "from": "2026-11-01"},
                     {"data": "workspace", "from": "2026-11-01", "to": (today + timedelta(days=1)).isoformat()},
                     {"data": "workspace", "from": "1850-01-01", "to": "2026-11-01"},
                     {"data": "sample", "days": 7}, {"data": "sample", "to": "2026-11-30"},
                     {"data": "sample", "sandbox": "sbx_x"}, {"data": "sample", "version": 1}, {"data": "sample", "mode": "real"}):
            r = self.h.client.post(self.path(f"/agents/{aid}/tests"), json=body)
            self.assertEqual(r.status_code, 422, body)
        self.assertEqual(self.engine.db.scalar("SELECT COUNT(*) FROM workflow_runs"), 0)
        self.assertEqual(self.leftovers(), [])
        # a day in the workspace's own calendar: the last day may be today, and a single day is a period
        rep = self.report(aid, self.start(aid, **{"data": "workspace", "from": today.isoformat(), "to": today.isoformat()}))
        self.assertEqual((rep["data"]["from"], rep["data"]["to"]), (today.isoformat(), today.isoformat()))
        for days in service.TEST_DAYS:
            rep = self.report(aid, self.start(aid, data="workspace", days=days))
            self.assertEqual((date.fromisoformat(rep["data"]["to"]) - date.fromisoformat(rep["data"]["from"])).days, days - 1)
        # an agent with nothing to do, or nothing to do it with, shows nothing: it is not tried
        for over, code in (({"abilities": []}, "no_abilities"), ({"responsibilities": [], "instructions": ""}, "no_work")):
            empty = self.agent(name=f"Empty {code}", **over)
            r = self.h.api("POST", self.path(f"/agents/{empty}/tests"), json={"data": "sample"}, expect=422)
            self.assertEqual((r["error"], [d["code"] for d in r["details"]]), ("agent_incomplete", [code]))
        # an agent in the archive is not tried, and one taken out can be
        self.h.api("POST", self.path(f"/agents/{aid}/archive"))
        self.assertEqual(self.start(aid, expect=409)["error"], "agent_archived")
        self.assertFalse(self.h.api("GET", self.path(f"/agents/{aid}"))["can"]["test"])
        self.h.api("POST", self.path(f"/agents/{aid}/unarchive"))
        self.assertTrue(self.h.api("GET", self.path(f"/agents/{aid}"))["can"]["test"])
        # a build that does not carry the sample company says so
        with mock.patch.object(sample, "directory", return_value=None):
            self.assertEqual(self.start(aid, expect=422)["error"], "no_sample")
        self.assertEqual(self.leftovers(), [])


# ---------------------------------------------------------------------------------------------------------------------
class WhoMayTest(unittest.TestCase):
    """A Team Server: only the owner tries an agent, and only the owner and the admins read what the test did."""

    def setUp(self) -> None:
        self.h = Harness("server", script=[])
        public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]      # the fake model has a public address
        for target in ("desk_engine.security.socket.getaddrinfo", "desk_engine.egress.socket.getaddrinfo"):
            patcher = mock.patch(target, return_value=public)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.owner = self.h.client
        self.assertEqual(self.owner.post("/api/auth/signup", json={"email": "owner@alpha.test", "name": "Olive", "password": PW}).status_code, 200)
        self.ws = self.owner.post("/api/workspaces", json={"name": "Alpha Ltd", "base_currency": "SAR"}, headers=ORIGIN).json()["id"]
        self.clients = {"owner": self.owner}
        for key, role in (("editor", "editor"), ("second", "editor"), ("viewer", "viewer")):
            inv = self.owner.post(f"/api/w/{self.ws}/invites", json={"email": f"{key}@alpha.test", "role": role}, headers=ORIGIN).json()
            c = TestClient(self.h.app, base_url="https://desk.example.com")
            c.portal = self.h.client.portal
            self.assertEqual(c.post("/api/auth/signup", json={"email": f"{key}@alpha.test", "name": key.title(), "password": PW,
                                                               "invite_token": inv["link"].rsplit("/", 1)[1]}).status_code, 200)
            self.clients[key] = c
        self.call("owner", "POST", "/providers", 200, json={"kind": "openai_compatible", "label": "Fake",
                                                            "base_url": FakeLLM.BASE, "api_key": "sk-test"})

    def tearDown(self) -> None:
        self.h.close()

    def call(self, who: str, method: str, path: str, expect: int, **kw: Any) -> Any:
        r = self.clients[who].request(method, f"/api/w/{self.ws}{path}", headers=ORIGIN, **kw)
        self.assertEqual(r.status_code, expect, (who, method, path, r.text[:300]))
        return r.json() if r.content else None

    def test_only_the_owner_tries_an_agent_and_only_the_owner_and_admins_read_the_test(self) -> None:
        figure = "Juniper Builders owes 452,222.54"
        aid = self.call("editor", "POST", "/agents", 200, json={"config": cfg(output={"recipients": "everyone"})})["id"]
        # told what the server does: the owner may try it; the owner and the admin may read its tests
        can = {who: self.call(who, "GET", f"/agents/{aid}", 200)["can"] for who in self.clients}
        self.assertEqual({who: (c["test"], c["tests"]) for who, c in can.items()},
                         {"editor": (True, True), "owner": (False, True), "second": (False, False), "viewer": (False, False)})
        for who in ("owner", "second", "viewer"):                       # not the admin either: it works as its owner
            self.call(who, "POST", f"/agents/{aid}/tests", 403, json={"data": "sample"})
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM workflow_runs"), 0)
        self.h.llm.script = [[("ageing_report", {"kind": "receivables"})], f"{figure}."]
        rid = self.call("editor", "POST", f"/agents/{aid}/tests", 200, json={"data": "sample"})["run_id"]
        deadline = time.time() + 15
        while self.call("editor", "GET", f"/agents/{aid}/tests/{rid}", 200)["status"] in UNDER_WAY and time.time() < deadline:
            time.sleep(0.03)
        for who, reads in (("editor", True), ("owner", True), ("second", False), ("viewer", False)):
            listed = self.clients[who].get(f"/api/w/{self.ws}/agents/{aid}/tests", headers=ORIGIN)
            got = self.clients[who].get(f"/api/w/{self.ws}/agents/{aid}/tests/{rid}", headers=ORIGIN)
            self.assertEqual((listed.status_code, got.status_code, figure in got.text), (200, 200, True) if reads else (403, 403, False), who)
        # it is delivered to nobody, whatever the agent says about who hears its results
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM notifications"), 0)
        # the conversation it worked in is opened by nobody through the assistant's pages, its owner included
        thread = trial.thread_of(self.h.engine, self.ws, rid)
        self.assertEqual(self.h.engine.db.one("SELECT visibility FROM threads WHERE id = ?", (thread,)), {"visibility": "test"})
        for who in self.clients:
            self.assertEqual(self.call(who, "GET", "/threads", 200), [], who)
            found = self.call(who, "POST", "/search", 200, json={"query": "Juniper", "sources": ["conversations"]})
            self.assertEqual(found["results"]["conversations"], [], who)
            for method, path, body in (("GET", f"/threads/{thread}", None), ("GET", f"/threads/{thread}/trace", None),
                                       ("POST", f"/threads/{thread}/messages", {"text": "And the rest?"}),
                                       ("POST", f"/threads/{thread}/stop", None), ("DELETE", f"/threads/{thread}", None),
                                       ("GET", f"/comments?target_type=thread&target_id={thread}", None)):
                self.call(who, method, path, 404, **({"json": body} if body else {}))
            self.call(who, "GET", f"/agents/{aid}/runs/{rid}", 404)
            self.call(who, "GET", f"/workflow-runs/{rid}", 404)
            self.assertEqual(self.call(who, "GET", f"/agents/{aid}/runs", 200)["runs"], [], who)
        # another workspace reads nothing of it
        elsewhere = self.owner.post("/api/workspaces", json={"name": "Elsewhere"}, headers=ORIGIN).json()["id"]
        for path in (f"/agents/{aid}/tests", f"/agents/{aid}/tests/{rid}"):
            self.assertEqual(self.owner.get(f"/api/w/{elsewhere}{path}", headers=ORIGIN).status_code, 404)
        self.assertEqual(self.owner.post(f"/api/w/{elsewhere}/agents/{aid}/tests", json={"data": "sample"}, headers=ORIGIN).status_code, 404)


# ---------------------------------------------------------------------------------------------------------------------
class TheOtherReading(unittest.TestCase):
    """A statement whose numeric dates read both ways, and nothing in the file to say which: the reading that was
    not taken is kept beside the one that was."""

    FILE = "Date,Description,Amount,Balance\n04/11/2026,Rent,-500.00,1500.00\n05/11/2026,Receipt,200.00,1700.00\n12/11/2026,Fee,-10.00,1690.00\n"

    def test_the_other_reading_is_kept_only_where_the_order_was_assumed(self) -> None:
        assumed = read_statement(self.FILE.encode(), "s.csv", "SA")
        self.assertEqual(assumed["date_order"]["by"], "assumed")
        self.assertEqual([(ln["date"], ln.get("other_date")) for ln in assumed["lines"]],
                         [("2026-11-04", "2026-04-11"), ("2026-11-05", "2026-05-11"), ("2026-11-12", "2026-12-11")])
        other = turned(assumed)
        self.assertEqual([ln["date"] for ln in other["lines"]], ["2026-04-11", "2026-05-11", "2026-12-11"])
        self.assertTrue(all("other_date" not in ln for ln in other["lines"]))
        self.assertEqual((other["first_date"], other["last_date"], other["closing"]),
                         ("2026-04-11", "2026-12-11", {"date": "2026-12-11", "amount": 1690.0}))
        self.assertEqual(assumed["closing"], {"date": "2026-11-12", "amount": 1690.0})           # and the original is as it was
        # a date in the file that shows the order, or a country that settles it: nothing was assumed, nothing is kept
        shown = read_statement(self.FILE.replace("04/11/2026", "19/11/2026").encode(), "s.csv", "SA")
        by_country = read_statement(self.FILE.encode(), "s.csv", "US")
        for settled, by in ((shown, "file"), (by_country, "country")):
            self.assertEqual(settled["date_order"]["by"], by)
            self.assertTrue(all("other_date" not in ln for ln in settled["lines"]))
            self.assertIsNone(turned(settled))
        # a date that reads the same both ways has no other reading; one that is a day one way only keeps its own
        mixed = read_statement("Date,Description,Amount\n05/05/2026,Same,1.00\n04/06/2026,Either,2.00\n2026-06-09,Written out,3.00\n".encode(), "s.csv", "SA")
        self.assertEqual([(ln["date"], ln.get("other_date")) for ln in mixed["lines"]],
                         [("2026-05-05", None), ("2026-06-04", "2026-04-06"), ("2026-06-09", None)])
        self.assertEqual([ln["date"] for ln in turned(mixed)["lines"]], ["2026-05-05", "2026-04-06", "2026-06-09"])

    def test_the_day_a_test_stands_on_is_the_day_the_assistant_is_told(self) -> None:
        workspace = {"name": "Alpha", "timezone": "Asia/Riyadh"}
        told = system_parts(workspace, skills=[], pinned=[], connections=[], datasets=[], today="2026-10-31")[1]
        self.assertEqual(told, "Today is Saturday 31 October 2026.")
        now_there = datetime.now(ZoneInfo("Asia/Riyadh"))
        self.assertEqual(system_parts(workspace, skills=[], pinned=[], connections=[], datasets=[])[1], f"Today is {now_there:%A %d %B %Y}.")


if __name__ == "__main__":
    unittest.main()
