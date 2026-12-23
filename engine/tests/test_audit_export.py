"""The audit log for an external auditor (issue #131): one person, one kind of action, one period, as a file.

The entries are written into the table with times chosen by hand, in a workspace whose clock is not UTC, so what each
filter must return is known before the code is asked. The files are read back with a CSV reader and a JSON parser and
held against the rows themselves."""

from __future__ import annotations

import csv
import io
import json
import unittest
from datetime import datetime, timezone
from typing import Any
from unittest import mock

from starlette.testclient import TestClient

from desk_engine import audit_read
from desk_engine.files.cells import FORMULA_PREFIXES

from .helpers import Harness

PW = "Correct-Horse-9"
ORIGIN = {"origin": "https://desk.example.com"}


def utc(text: str) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness("server", script=[])
        self.addCleanup(self.h.close)
        self.db = self.h.engine.db
        self.owner = self.h.client
        self.assertEqual(self.owner.post("/api/auth/signup", json={"email": "owner@a.test", "name": "Olive", "password": PW}).status_code, 200)
        self.owner_id = self.owner.get("/api/session").json()["user"]["id"]
        self.ws = self.workspace("Alpha Ltd", "Asia/Riyadh")         # three hours ahead of UTC all year
        self.other = self.workspace("Beta LLC", "UTC")
        self.editor, self.editor_id = self.member("editor@a.test", "Ed", "editor")
        self.viewer, self.viewer_id = self.member("viewer@a.test", "Vi", "viewer")
        self.start = self.db.scalar("SELECT MAX(id) FROM audit_log")   # what setting up wrote is older than this

    def workspace(self, name: str, zone: str) -> str:
        r = self.owner.post("/api/workspaces", json={"name": name, "base_currency": "USD", "timezone": zone}, headers=ORIGIN)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["id"]

    def member(self, email: str, name: str, role: str) -> tuple[TestClient, str]:
        inv = self.owner.post(f"/api/w/{self.ws}/invites", json={"email": email, "role": role}, headers=ORIGIN).json()
        c = TestClient(self.h.app, base_url="https://desk.example.com")
        c.portal = self.h.client.portal
        self.assertEqual(c.post("/api/auth/signup", json={"email": email, "name": name, "password": PW,
                                                           "invite_token": inv["link"].rsplit("/", 1)[1]}).status_code, 200)
        return c, c.get("/api/session").json()["user"]["id"]

    def entry(self, action: str, at: str, user: str | None = None, target: str = "", detail: Any = None, ws: str | None = None) -> str:
        """One entry at a UTC time; its target names it when none is given."""
        target = target or f"{action}@{at}"
        self.db.execute("INSERT INTO audit_log (event_id, workspace_id, user_id, action, target, detail, created_at) VALUES "
                        "(?, ?, ?, ?, ?, ?, ?)", ("ev_" + target[:40], ws or self.ws, user, action, target,
                                                  None if detail is None else json.dumps(detail), utc(at)))
        return target

    def listed(self, ws: str | None = None, **q: str) -> list[dict[str, Any]]:
        r = self.owner.get(f"/api/w/{ws or self.ws}/audit", params={k.rstrip("_"): v for k, v in q.items()})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def file(self, fmt: str, ws: str | None = None, **q: str) -> str:
        r = self.owner.get(f"/api/w/{ws or self.ws}/audit/export", params={"format": fmt} | {k.rstrip("_"): v for k, v in q.items()})
        self.assertEqual(r.status_code, 200, r.text)
        return r.content.decode("utf-8-sig" if fmt == "csv" else "utf-8")

    def rows(self, fmt: str, ws: str | None = None, **q: str) -> list[dict[str, Any]]:
        text = self.file(fmt, ws, **q)
        if fmt == "csv":
            return list(csv.DictReader(io.StringIO(text, newline="")))
        return [json.loads(line) for line in text.split("\n") if line]

    def assert_selects(self, expected: list[str], **q: str) -> None:
        """The page and both files hold exactly these targets, newest first."""
        self.assertEqual([r["target"] for r in self.listed(**q) if r["id"] > self.start], expected, q)
        for fmt in ("csv", "jsonl"):
            got = [r["target"] for r in self.rows(fmt, **q) if int(r["id"]) > self.start and r["action"] != "audit.export"]
            self.assertEqual(got, expected, (fmt, q))

    def exports(self) -> list[dict[str, Any]]:
        return self.db.all("SELECT * FROM audit_log WHERE action = 'audit.export' ORDER BY id")


class Filters(Base):
    def test_who(self) -> None:
        a = self.entry("file.edit", "2026-08-01T10:00:00", self.editor_id)
        b = self.entry("file.edit", "2026-08-02T10:00:00", self.viewer_id)
        c = self.entry("connection.sync", "2026-08-03T10:00:00", None)
        d = self.entry("file.delete", "2026-08-04T10:00:00", self.editor_id)
        self.assert_selects([d, a], user=self.editor_id)
        self.assert_selects([b], user=self.viewer_id)
        self.assert_selects([c], user="system")                    # what the Desk did by itself
        self.assert_selects([], user="u_nobody")
        self.assert_selects([d, c, b, a], user="", from_="2026-08-01", to="2026-08-31")   # an empty filter is no filter

    def test_what_is_one_action_or_the_start_of_one(self) -> None:
        run = self.entry("agent.run", "2026-08-01T10:00:00")
        skipped = self.entry("agent.run.skipped", "2026-08-01T11:00:00")
        other = self.entry("agentless.thing", "2026-08-01T12:00:00")
        centre = self.entry("cost_centre.create", "2026-08-01T13:00:00")
        decoy = self.entry("costxcentre.create", "2026-08-01T14:00:00")     # "_" stands for itself, not for any letter
        self.assert_selects([run], action="agent.run")
        self.assert_selects([skipped, run], action="agent.")
        self.assert_selects([skipped], action="agent.run.")
        self.assert_selects([centre], action="cost_centre.")
        self.assert_selects([decoy], action="costxcentre.create")
        self.assert_selects([], action="AGENT.")
        self.assert_selects([other], action="agentless.thing")

    def test_a_period_is_whole_days_of_the_workspaces_clock_and_includes_its_last_day(self) -> None:
        """The third quarter in Riyadh runs from 30 June 21:00 UTC to 30 September 21:00 UTC."""
        self.entry("a.b", "2026-06-30T20:59:59.999000")                 # 30 June, 23:59:59.999 in Riyadh
        first = self.entry("a.b", "2026-06-30T21:00:00")                # 1 July, 00:00
        middle = self.entry("a.b", "2026-08-15T12:00:00")
        last = self.entry("a.b", "2026-09-30T20:59:59.999000")          # 30 September, 23:59:59.999
        after = self.entry("a.b", "2026-09-30T21:00:00")                # 1 October, 00:00
        self.assert_selects([last, middle, first], from_="2026-07-01", to="2026-09-30", action="a.b")
        self.assert_selects([after], from_="2026-10-01", action="a.b")
        self.assert_selects([first], from_="2026-07-01", to="2026-07-01")          # one day
        times = [(r["time_utc"], r["time_workspace"]) for r in self.rows("csv", from_="2026-07-01", to="2026-07-01")]
        self.assertEqual(times, [("2026-06-30T21:00:00.000+00:00", "2026-07-01T00:00:00.000+03:00")])

    def test_a_day_the_clocks_change_is_still_one_day(self) -> None:
        """In New York 1 November 2026 has 25 hours: 04:00 UTC to 05:00 UTC the next day. 8 March has 23."""
        self.db.execute("UPDATE workspaces SET timezone = 'America/New_York' WHERE id = ?", (self.ws,))
        self.entry("a.b", "2026-03-08T04:59:59")
        short = [self.entry("a.b", "2026-03-08T05:00:00"), self.entry("a.b", "2026-03-09T03:59:59")]
        self.entry("a.b", "2026-03-09T04:00:00")
        self.entry("a.b", "2026-11-01T03:59:59")
        long = [self.entry("a.b", "2026-11-01T04:00:00"), self.entry("a.b", "2026-11-02T04:59:59")]
        self.entry("a.b", "2026-11-02T05:00:00")
        self.assert_selects(short[::-1], from_="2026-03-08", to="2026-03-08")
        self.assert_selects(long[::-1], from_="2026-11-01", to="2026-11-01")

    def test_filters_together(self) -> None:
        wanted = self.entry("agent.run", "2026-08-10T10:00:00", self.editor_id)
        self.entry("agent.run", "2026-08-10T10:00:00", self.viewer_id, target="someone else")
        self.entry("file.edit", "2026-08-10T10:00:00", self.editor_id)
        self.entry("agent.run", "2026-10-10T10:00:00", self.editor_id)
        self.assert_selects([wanted], user=self.editor_id, action="agent.", from_="2026-07-01", to="2026-09-30")

    def test_a_filter_that_cannot_be_read_is_refused_and_exports_nothing(self) -> None:
        for bad in ({"from": "01/07/2026"}, {"to": "2026-02-30"}, {"from": "20260701"}, {"to": "9999-12-31"},
                    {"from": "2026-09-30", "to": "2026-07-01"}, {"action": "agent.%"}, {"action": "x" * 81}, {"user": "a b"}):
            for path in ("audit", "audit/export"):
                r = self.owner.get(f"/api/w/{self.ws}/{path}", params=bad)
                self.assertEqual((r.status_code, r.json()["error"]), (422, "bad_filter"), (path, bad))
        self.assertEqual(self.owner.get(f"/api/w/{self.ws}/audit/export?format=xlsx").status_code, 422)
        self.assertEqual(self.exports(), [])

    def test_pages_of_a_filtered_list_meet_without_a_gap(self) -> None:
        for n in range(450):
            self.entry("a.b" if n % 2 else "c.d", "2026-08-01T10:00:00", target=f"t{n}")      # all in the same second
        first = self.listed(action="a.b")
        self.entry("a.b", "2026-08-01T10:00:00", target="written between two pages")
        second = self.listed(action="a.b", before=str(first[-1]["id"]))
        self.assertEqual((len(first), len(second)), (200, 25))
        self.assertEqual([r["target"] for r in first + second], [f"t{n}" for n in range(449, 0, -2)])


class Export(Base):
    def test_both_files_hold_every_entry_as_the_table_does(self) -> None:
        """More than a page of the list (200) and more than one batch of the writer."""
        for n in range(230):
            self.entry("a.b", "2026-08-01T10:00:00", self.editor_id if n % 3 else None, target=f"t{n}",
                       detail={"n": n, "note": "فاتورة, \"été\"\nline two"} if n % 2 else None)
        self.entry("z.z", "2026-08-01T10:00:00")
        want = self.db.all("SELECT * FROM audit_log WHERE action = 'a.b' ORDER BY id DESC")
        names = {self.editor_id: "Ed", None: None}
        with mock.patch.object(audit_read, "EXPORT_BATCH", 50):
            plain, sheet = self.rows("jsonl", action="a.b"), self.rows("csv", action="a.b")
        self.assertEqual((len(want), len(plain), len(sheet)), (230, 230, 230))
        for w, p, s in zip(want, plain, sheet, strict=True):
            self.assertEqual(list(p), list(audit_read.COLUMNS))
            self.assertEqual(p["detail"], json.loads(w["detail"]) if w["detail"] else None)
            self.assertEqual(p["user_name"], names[w["user_id"]])
            self.assertEqual(datetime.fromisoformat(p["time_utc"]).timestamp(), w["created_at"])
            for c in ("id", "event_id", "user_id", "action", "target", "resource_type", "decision", "result", "approval_id", "request_id"):
                self.assertEqual(p[c], w[c], c)
            # the same entry in the CSV: nothing for a missing value, and the detail as JSON
            self.assertEqual(json.loads(s["detail"]) if s["detail"] else None, p["detail"])
            self.assertEqual({k: v for k, v in s.items() if k != "detail"},
                             {k: "" if v is None else str(v) for k, v in p.items() if k != "detail"})

    def test_an_export_is_on_the_log_with_its_filters_and_count_and_not_in_its_own_file(self) -> None:
        self.entry("file.edit", "2026-08-01T10:00:00", self.editor_id)
        rows = self.rows("csv", user=self.editor_id, action="file.", from_="2026-07-01", to="2026-09-30")
        whole = self.rows("jsonl")
        first, second = self.exports()
        self.assertEqual((first["workspace_id"], first["user_id"], first["target"]), (self.ws, self.owner_id, "csv"))
        self.assertEqual(json.loads(first["detail"]), {"entries": 1, "timezone": "Asia/Riyadh", "filters": {
            "user": self.editor_id, "action": "file.", "from": "2026-07-01", "to": "2026-09-30"}})
        self.assertEqual(len(rows), 1)
        self.assertEqual(json.loads(second["detail"]), {"entries": len(whole), "timezone": "Asia/Riyadh", "filters": {}})
        self.assertEqual(max(r["id"] for r in whole), first["id"])      # the export before it is there, its own is not

    def test_what_is_written_while_a_file_goes_out_is_not_in_it(self) -> None:
        for n in range(5):
            self.entry("a.b", "2026-08-01T10:00:00", target=f"t{n}")
        chosen = audit_read.select({"id": self.ws, "timezone": "UTC"}, {"action": "a.b"})
        entries, newest = audit_read.extent(self.db, chosen)
        self.entry("a.b", "2026-08-01T10:00:00", target="before the first batch")
        with mock.patch.object(audit_read, "EXPORT_BATCH", 2):
            out = audit_read.write(self.db, chosen, "jsonl", newest)
            batches = [next(out)]
            self.entry("a.b", "2026-08-01T10:00:00", target="between two batches")
            batches += list(out)
        self.assertEqual([b.count(b"\n") for b in batches], [2, 2, 1])       # never more than a batch at a time
        got = [json.loads(line)["target"] for line in b"".join(batches).splitlines()]
        self.assertEqual((got, entries), (["t4", "t3", "t2", "t1", "t0"], 5))

    def test_no_cell_of_the_csv_is_a_formula(self) -> None:
        self.db.execute("UPDATE users SET name = ? WHERE id = ?", ("=HYPERLINK(\"http://evil.test\")", self.editor_id))
        texts = ["=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\ufeff=1+1", "plain, with = inside"]
        for t in texts:
            self.entry("a.b", "2026-08-01T10:00:00", self.editor_id, target=t, detail=-1)
        rows = self.rows("csv", action="a.b")
        self.assertEqual([r["target"] for r in rows], ["plain, with = inside", *("'" + t for t in reversed(texts[:-1]))])
        self.assertEqual({r["user_name"] for r in rows}, {"'=HYPERLINK(\"http://evil.test\")"})
        for r in csv.reader(io.StringIO(self.file("csv"), newline="")):
            for cell in r:
                self.assertFalse(cell.startswith(FORMULA_PREFIXES), cell)
        # JSON lines are read by a program: the text is as it was written
        self.assertEqual([r["target"] for r in self.rows("jsonl", action="a.b")], texts[::-1])

    def test_a_character_utf8_cannot_write_does_not_cut_the_file_short(self) -> None:
        self.entry("a.b", "2026-08-01T10:00:00", target="older")
        self.entry("a.b", "2026-08-01T10:00:00", target="newer", detail={"note": "\ud83d cut"})
        rows = self.rows("jsonl", action="a.b")
        self.assertEqual([(r["target"], r["detail"]) for r in rows], [("newer", {"note": "\ud83d cut"}), ("older", None)])
        self.assertEqual(json.loads(self.rows("csv", action="a.b")[0]["detail"]), {"note": "\ud83d cut"})


class WhoMayRead(Base):
    def test_a_member_who_is_not_an_admin_is_refused_the_list_and_the_export(self) -> None:
        for client in (self.editor, self.viewer):
            for path in ("audit", "audit?action=file.", "audit/choices", "audit/export?format=csv", "audit/export?format=jsonl"):
                r = client.get(f"/api/w/{self.ws}/{path}")
                self.assertEqual((r.status_code, r.json()["error"]), (403, "forbidden"), path)
        self.assertEqual(self.exports(), [])
        self.assertEqual(self.owner.patch(f"/api/w/{self.ws}/members/{self.editor_id}", json={"role": "admin"}, headers=ORIGIN).status_code, 200)
        for path in ("audit", "audit/choices", "audit/export"):
            self.assertEqual(self.editor.get(f"/api/w/{self.ws}/{path}").status_code, 200, path)

    def test_nothing_of_another_workspace(self) -> None:
        """The same owner in both, and entries alike in everything but the workspace."""
        mine = self.entry("file.edit", "2026-08-01T10:00:00", self.owner_id, target="alpha")
        self.entry("file.edit", "2026-08-01T10:00:00", self.owner_id, target="beta", ws=self.other)
        self.entry("beta.only", "2026-08-01T10:00:00", self.owner_id, ws=self.other)
        q = {"user": self.owner_id, "action": "file.", "from": "2026-08-01", "to": "2026-08-01"}
        self.assertEqual([r["target"] for r in self.listed(**q)], [mine])
        for fmt in ("csv", "jsonl"):
            self.assertEqual([r["target"] for r in self.rows(fmt, **q)], [mine])
            self.assertEqual([r["target"] for r in self.rows(fmt, self.other, **q)], ["beta"])
            whole = {int(r["id"]) for r in self.rows(fmt)}
            theirs = {r["id"] for r in self.db.all("SELECT id FROM audit_log WHERE workspace_id IS NOT ?", (self.ws,))}
            self.assertTrue(whole and theirs)
            self.assertEqual(whole & theirs, set())
        # nor a person or an action that only the other one knows
        self.db.execute("INSERT INTO users (id, email, name, created_at) VALUES ('u_beta', 'b@b.test', 'Bea', 1)")
        self.entry("file.edit", "2026-08-01T10:00:00", "u_beta", ws=self.other)
        choices = {ws: self.owner.get(f"/api/w/{ws}/audit/choices").json() for ws in (self.ws, self.other)}
        self.assertIn("beta.only", choices[self.other]["actions"])
        self.assertNotIn("beta.only", choices[self.ws]["actions"])
        self.assertIn("u_beta", [p["id"] for p in choices[self.other]["people"]])
        self.assertEqual({p["id"] for p in choices[self.ws]["people"]}, {self.owner_id, self.editor_id, self.viewer_id})
        # somebody who is an admin, but of the other workspace
        self.db.execute("DELETE FROM members WHERE workspace_id = ? AND user_id = ?", (self.ws, self.owner_id))
        for path in ("audit", "audit/choices", "audit/export"):
            self.assertEqual(self.owner.get(f"/api/w/{self.ws}/{path}").status_code, 404, path)

    def test_somebody_who_has_left_can_still_be_asked_about(self) -> None:
        done = self.entry("file.edit", "2026-08-01T10:00:00", self.editor_id)
        self.entry("connection.sync", "2026-08-01T11:00:00", None)
        self.assertEqual(self.owner.delete(f"/api/w/{self.ws}/members/{self.editor_id}", headers=ORIGIN).status_code, 204)
        choices = self.owner.get(f"/api/w/{self.ws}/audit/choices").json()
        self.assertEqual(choices["people"], [{"id": self.owner_id, "name": "Olive", "member": True},
                                             {"id": self.viewer_id, "name": "Vi", "member": True},
                                             {"id": self.editor_id, "name": "Ed", "member": False}])
        self.assertTrue(choices["system"])
        self.assertIn("file.edit", choices["actions"])
        got = self.rows("csv", user=self.editor_id, action="file.edit")
        self.assertEqual([(r["target"], r["user_name"]) for r in got], [(done, "Ed")])


if __name__ == "__main__":
    unittest.main()
