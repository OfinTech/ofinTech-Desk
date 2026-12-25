"""Agent Studio: how long a workspace keeps its agents' runs (``desk_engine/studio/retention.py``;
docs/agent-studio/05-permissions-and-governance.md, "How long an agent's runs are kept").

The four lines the work was asked to prove are ``TheStatements``. Around them: the age on dates worked out by hand
(``TheAge``), what holds a run back (``WhatHoldsARun``), what goes together (``Together``), batches, failures and two
schedulers (``ABatch``), and who may set the days (``TheSetting``).

Nothing here waits for a real month: a run is made by the engine or copied from one that was, its end is written by
the test, and the scheduler is told what time it is. Every person, company and figure is invented.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from typing import Any
from unittest import mock

from desk_engine.db import dumps, new_id
from desk_engine.studio import retention

from .test_agent_studio_approvals import ORIGIN, RESULT, TELL, Team
from .test_agent_studio_governance import ALONE, Stops
from .test_agent_studio_teams import Plans, step


def at(text: str) -> float:
    """A moment as it is written, with its offset."""
    return datetime.fromisoformat(text).timestamp()


# 30 days before 31 March 12:00 is 1 March 12:00: the 30 days are 30 and 31 March's 31 days less one
NOON = at("2026-03-31T12:00:00+00:00")
LIMIT = at("2026-03-01T12:00:00+00:00")
OLD, YOUNG = at("2026-01-02T08:00:00+00:00"), at("2026-03-20T08:00:00+00:00")
CLEAR = {"steps": 0, "conversations": 0, "approvals": 0, "comments": 0}


class Kept(Stops):
    """What these tests do to a workspace's runs, for the people of ``Team`` and of ``Plans`` alike."""

    def days(self, days: int | None, who: str = "admin", expect: int = 200) -> Any:
        return self.call(who, "PUT", "/agent-retention", expect, json={"days": days})

    def sweep(self, ts: float = NOON) -> None:
        self.h.client.portal.call(retention.sweep, self.engine, ts)

    def aged(self, run_id: str, ended: float | None, started: float | None = None) -> str:
        self.db.execute("UPDATE workflow_runs SET started_at = ?, finished_at = ? WHERE id = ?",
                        (started if started is not None else (ended or OLD) - 60, ended, run_id))
        return run_id

    def copy(self, run_id: str, ended: float | None, **values: Any) -> str:
        """Another run like this one, with an end and what else the test says of it. It has no conversation."""
        row = self.row(run_id) | {"id": new_id("run_"), "finished_at": ended, "started_at": (ended or OLD) - 60} | values
        self.db.execute(f"INSERT INTO workflow_runs ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})", tuple(row.values()))
        return row["id"]

    def there(self, *runs: str) -> list[bool]:
        return [bool(self.row(r)) for r in runs]

    def gone(self, ws: str | None = None) -> list[dict[str, Any]]:
        return [json.loads(r["detail"]) for r in self.db.all(
            "SELECT detail FROM audit_log WHERE workspace_id = ? AND action = 'agent.runs.deleted' ORDER BY id", (ws or self.ws,))]

    def simple(self) -> tuple[str, str]:
        """An agent whose runs end by themselves, and one that has."""
        aid = self.agent(**ALONE)
        self.h.llm.script = [RESULT]
        run_id = self.start(aid)
        self.ended(run_id, "done")
        return aid, run_id

    def threads(self, run_id: str) -> list[str]:
        return [t["id"] for t in self.db.all("SELECT id FROM threads WHERE channel LIKE ?", (f'%"{run_id}"%',))]

    def everywhere(self, *ids: str) -> set[str]:
        """Every table that says one of these ids anywhere in one of its rows."""
        found = set()
        for t in self.db.all("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"):
            columns = [c["name"] for c in self.db.all(f"PRAGMA table_info(\"{t['name']}\")")]
            for i in ids:
                if self.db.one(f"SELECT 1 FROM \"{t['name']}\" WHERE " + " OR ".join(f'instr("{c}", ?) > 0' for c in columns),
                               (i,) * len(columns)):
                    found.add(t["name"])
        return found


class Aged(Kept, Team):
    def full(self) -> dict[str, list[str]]:
        """A run that has left something in every place a run can: it asked a colleague to be told, and a person
        allowed it; its result was read, commented on and approved; people wrote on the run and on its conversation;
        it made a file."""
        aid = self.agent(name="Teller", abilities=["calc_arithmetic", "message_colleague"], output={"recipients": "everyone"})
        run_id, tell = self.waits(aid, [[TELL], RESULT])
        self.decide("editor", tell["id"])
        self.until(lambda: self.status(run_id) == "waiting_approval" and self.pending(run_id))
        result = self.pending(run_id)[0]
        self.call("admin", "POST", f"/agent-approvals/{result['id']}/comments", 200, json={"text": "Is Juniper right?"})
        self.decide("editor", result["id"])
        self.ended(run_id, "done")
        threads = self.threads(run_id)
        self.assertTrue(threads)
        for kind, target in (("workflow_run", run_id), ("thread", threads[0])):
            self.db.insert("comments", {"id": new_id("cm_"), "workspace_id": self.ws, "target_type": kind, "target_id": target,
                                        "author_id": self.ids["editor"], "body": "Northwind again.", "created_at": OLD})
        for link in (f"/agents/{aid}?run={run_id}", f"/workflows?run={run_id}"):
            self.db.insert("notifications", {"id": new_id("nt_"), "workspace_id": self.ws, "user_id": self.ids["editor"],
                                             "kind": "mention", "title": "Northwind again.", "link": link, "created_at": OLD})
        made = new_id("fl_")
        self.db.insert("files", {"id": made, "workspace_id": self.ws, "thread_id": threads[0], "name": "Overdue.xlsx",
                                 "kind": "xlsx", "created_at": OLD, "updated_at": OLD})
        turns = [t["id"] for t in self.db.all("SELECT id FROM agent_runs WHERE thread_id = ?", (threads[0],))]
        return {"run": [run_id], "threads": threads, "turns": turns, "approvals": [tell["id"], result["id"]],
                "file": [made], "agent": [aid]}


class TheStatements(Aged):
    def test_an_old_run_is_deleted_with_everything_it_kept(self) -> None:
        old, young = self.full(), self.full()
        self.aged(old["run"][0], OLD)
        self.aged(young["run"][0], YOUNG)
        ids = [*old["run"], *old["threads"], *old["turns"], *old["approvals"]]
        kept = [*young["run"], *young["threads"], *young["turns"], *young["approvals"]]
        # it had left something in each of these, so that finding nothing afterwards says something
        before = self.everywhere(*ids)
        self.assertLessEqual({"workflow_runs", "threads", "messages", "agent_runs", "approvals", "agent_approvals",
                              "approval_notes", "comments", "notifications", "files", "audit_log"}, before)
        beside = {t: self.db.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("agents", "agent_versions", "workflows", "usage", "users")}
        young_before = self.everywhere(*kept)
        self.days(30)
        self.sweep()
        # nothing of it is left but what the audit log says of it, and the note of a message that was delivered
        self.assertLessEqual(self.everywhere(*ids), {"audit_log", "notifications"})
        self.assertEqual({n["kind"] for i in ids for n in self.db.all("SELECT kind FROM notifications WHERE instr(link, ?) > 0", (i,))}
                         - {"message"}, set())
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM messages_fts WHERE messages_fts MATCH 'Northwind'"),
                         self.db.scalar("SELECT COUNT(*) FROM messages WHERE content LIKE '%Northwind%' AND thread_id IN "
                                        "(SELECT id FROM threads)"))
        # the file it made is the workspace's and stays, and so does everything beside it
        self.assertEqual(self.db.one("SELECT name, thread_id FROM files WHERE id = ?", (old["file"][0],)),
                         {"name": "Overdue.xlsx", "thread_id": None})
        self.assertEqual({t: self.db.scalar(f"SELECT COUNT(*) FROM {t}") for t in beside}, beside)
        # and the younger one is as it was, in every place
        self.assertEqual(self.everywhere(*kept), young_before)
        self.assertEqual(self.db.scalar("SELECT thread_id FROM files WHERE id = ?", (young["file"][0],)), young["threads"][0])
        self.call("editor", "GET", f"/agents/{old['agent'][0]}/runs/{old['run'][0]}", 404)
        self.call("editor", "GET", f"/agents/{young['agent'][0]}/runs/{young['run'][0]}", 200)
        self.assertEqual(self.db.all("PRAGMA foreign_key_check"), [])

    def test_a_younger_run_is_not_deleted_and_nothing_is_while_no_days_are_set(self) -> None:
        _, first = self.simple()
        self.aged(first, OLD)
        young = self.copy(first, YOUNG)
        self.sweep()                                               # nobody has decided anything
        self.assertEqual(self.there(first, young), [True, True])
        self.days(30)
        self.days(None)                                            # and here an admin went back to keeping them for ever
        self.sweep()
        self.assertEqual((self.there(first, young), self.gone()), ([True, True], []))
        self.days(30)
        self.sweep()
        self.assertEqual(self.there(first, young), [False, True])

    def test_a_run_that_waits_for_a_person_is_not_deleted_however_old(self) -> None:
        aid = self.agent()
        run_id, asked = self.waits(aid)
        self.aged(run_id, None, started=at("2020-01-01T00:00:00+00:00"))
        # whatever has not ended: it runs, it waits for a step of its team, it is a try that waits for its time
        others = [self.copy(run_id, None, status=s, started_at=at("2020-01-01T00:00:00+00:00")) for s in ("running", "waiting", "scheduled")]
        self.days(30)
        self.sweep()
        self.assertEqual((self.there(run_id, *others), self.gone()), ([True] * 4, []))
        self.assertEqual(self.approval(asked["id"])["status"], "pending")
        for r in others:
            self.db.execute("DELETE FROM workflow_runs WHERE id = ?", (r,))
        # it is decided as ever, and its days start then, not when it began
        self.decide("editor", asked["id"])
        self.ended(run_id, "done")
        self.sweep(time.time())
        self.assertEqual(self.there(run_id), [True])
        self.sweep(time.time() + 30 * 86_400 + 3_600)
        self.assertEqual(self.there(run_id), [False])

    def test_another_workspaces_runs_are_untouched(self) -> None:
        beta, theirs = self.elsewhere()
        _, run_id = self.simple()
        self.aged(run_id, OLD)
        anchor = self.db.scalar("SELECT id FROM workflows WHERE agent_id = ?", (theirs,))
        other = self.copy(run_id, OLD, workspace_id=beta, agent_id=theirs, workflow_id=anchor)
        for i, (ws, target) in enumerate(((beta, other), (beta, run_id))):       # the second is a row that names a run of Alpha
            self.db.insert("comments", {"id": f"cm_beta{i}", "workspace_id": ws, "target_type": "workflow_run", "target_id": target,
                                        "author_id": self.ids["owner"], "body": "Ours.", "created_at": OLD})
        self.days(30)
        self.sweep()
        self.assertEqual(self.there(run_id, other), [False, True])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM comments WHERE workspace_id = ?", (beta,)), 2)
        self.assertEqual((len(self.gone()), self.gone(beta)), (1, []))
        # each workspace has days of its own
        owner = self.clients["owner"]
        self.assertEqual(owner.get(f"/api/w/{beta}/agent-governance").json()["run_days"], None)
        self.assertEqual(owner.put(f"/api/w/{beta}/agent-retention", headers=ORIGIN, json={"days": 60}).status_code, 200)
        self.assertEqual(self.call("viewer", "GET", "/agent-governance", 200)["run_days"], 30)
        self.sweep()
        self.assertEqual((self.there(other), [d["runs"] for d in self.gone(beta)]), ([False], [1]))

    def test_what_was_deleted_is_counted_in_the_audit_log_without_a_word_of_it(self) -> None:
        old = self.full()
        self.aged(old["run"][0], OLD)
        self.days(30)
        log = self.db.scalar("SELECT COUNT(*) FROM audit_log")
        self.sweep()
        entry = self.db.one("SELECT * FROM audit_log WHERE action = 'agent.runs.deleted'")
        self.assertEqual((entry["workspace_id"], entry["user_id"], entry["target"], entry["resource_type"]), (self.ws, None, None, "agent"))
        self.assertEqual(json.loads(entry["detail"]), {"days": 30, "runs": 1, "steps": 0, "conversations": len(old["threads"]),
                                                       "approvals": 2, "comments": 2})
        for word in ("Northwind", "Juniper", "48,211", "Teller", *old["run"], *old["agent"], *old["threads"]):
            self.assertNotIn(word, dumps(dict(entry)))
        # the log itself is not shortened, and a round that deletes nothing writes nothing
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log"), log + 1)
        self.sweep()
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log"), log + 1)


class TheAge(Aged):
    def test_the_age_is_counted_from_the_end_and_never_reached_early(self) -> None:
        _, first = self.simple()
        self.aged(first, LIMIT - 1, started=LIMIT - 86_400)                    # 1 March 11:59:59, begun the day before
        exact = self.copy(first, LIMIT, started_at=LIMIT - 86_400)             # 1 March 12:00:00
        later = self.copy(first, LIMIT + 1_800, started_at=LIMIT - 86_400)     # 1 March 12:30, begun before the limit
        self.days(30)
        self.sweep(NOON - 1)                                                   # 11:59:59: the limit is 1 March 11:00
        self.assertEqual(self.there(first, exact, later), [True, True, True])
        self.sweep()                                                           # 12:00: the limit is 1 March 12:00
        self.assertEqual(self.there(first, exact, later), [False, True, True])
        self.sweep(at("2026-03-31T12:59:59+00:00"))                            # the same limit for the whole hour
        self.assertEqual(self.there(exact, later), [True, True])
        self.sweep(at("2026-03-31T13:00:00+00:00"))                            # half an hour late for the third, not early
        self.assertEqual(self.there(exact, later), [False, False])

    def test_a_day_is_24_hours_in_every_time_zone_and_when_the_clocks_change(self) -> None:
        # Berlin went from +01:00 to +02:00 on 29 March: noon on the 30th is 47 hours after noon on the 28th
        noon = at("2026-03-28T12:00:00+01:00")
        self.assertEqual(retention.limit(2, at("2026-03-30T12:00:00+02:00")), noon - 3_600)
        self.assertEqual(retention.limit(2, at("2026-03-30T13:00:00+02:00")), noon)
        # a zone a quarter of an hour off the others: still at the full hour of UTC, and never later than so many days ago
        self.assertEqual(retention.limit(1, at("2026-03-30T12:00:00+05:45")), at("2026-03-29T06:00:00+00:00"))
        self.assertEqual(retention.limit(30, NOON), LIMIT)
        self.assertLess(retention.limit(retention.DAYS_MAX, NOON), 0)          # a hundred years before 2026 is before 1970

    def test_however_it_ended_it_ages_alike(self) -> None:
        _, first = self.simple()
        self.aged(first, OLD)
        others = [self.copy(first, OLD, status=s) for s in ("failed", "stopped", "rejected", "skipped")]
        self.days(30)
        self.sweep()
        self.assertEqual((self.there(first, *others), self.gone()[0]["runs"]), ([False] * 5, 5))

    def test_a_test_and_a_workflows_run_are_not_an_agents_runs(self) -> None:
        aid, first = self.simple()
        self.aged(first, OLD)
        test = self.copy(first, OLD, mode="test")
        flow = new_id("wf_")
        self.db.execute("INSERT INTO workflows (id, workspace_id, name, definition, created_by, created_at, updated_at) VALUES "
                        "(?,?,?,?,?,?,?)", (flow, self.ws, "Weekly note", "{}", self.ids["editor"], OLD, OLD))
        ordinary = self.copy(first, OLD, workflow_id=flow, agent_id=None)
        self.days(30)
        self.sweep()
        self.assertEqual(self.there(first, test, ordinary), [False, True, True])
        self.call("admin", "POST", f"/agents/{aid}/runs/{test}/keep", 404)     # and a test cannot be marked


class WhatHoldsARun(Aged):
    def test_a_run_marked_to_keep_stays_until_the_mark_is_taken_away(self) -> None:
        aid, run_id = self.simple()
        self.aged(run_id, OLD)
        path = f"/agents/{aid}/runs/{run_id}"
        self.assertEqual(self.call("editor", "GET", path, 200)["kept_at"], None)
        self.call("viewer", "POST", f"{path}/keep", 403)
        self.assertEqual(self.call("second", "POST", f"{path}/keep", 403)["error"], "not_agent_owner")
        self.assertEqual(self.call("editor", "POST", f"{path}/keep", 200), {"id": run_id, "kept": True})
        self.call("admin", "POST", f"{path}/keep", 200)                        # twice is once
        shown = self.call("admin", "GET", path, 200)
        self.assertEqual((shown["kept_by"], shown["kept_at"] is not None), (self.ids["editor"], True))
        self.days(30)
        self.sweep()
        self.assertEqual(self.there(run_id), [True])
        self.call("second", "DELETE", f"{path}/keep", 403)
        self.call("admin", "DELETE", f"{path}/keep", 200)
        self.assertEqual([(a["by"], a["run_id"]) for action in ("agent.run.keep", "agent.run.unkeep") for a in self.audited(action)],
                         [(self.ids["editor"], run_id), (self.ids["admin"], run_id)])
        told = [i["action"] for i in self.call("editor", "GET", f"/agents/{aid}/history", 200)["items"]]
        self.assertEqual(told[:2], ["agent.run.unkeep", "agent.run.keep"])
        self.sweep()
        self.assertEqual(self.there(run_id), [False])
        self.call("editor", "POST", f"{path}/keep", 404)                       # there is nothing left to mark

    def test_a_run_whose_conversation_is_in_use_stays(self) -> None:
        # its owner went on in the conversation after the run had ended, and the assistant is at work or waits for them
        _, run_id = self.simple()
        self.aged(run_id, OLD)
        turn = self.db.scalar("SELECT id FROM agent_runs WHERE thread_id = ?", (self.threads(run_id)[0],))
        self.days(30)
        self.db.execute("UPDATE agent_runs SET status = 'running' WHERE id = ?", (turn,))
        self.sweep()
        self.assertEqual(self.there(run_id), [True])
        self.db.execute("UPDATE agent_runs SET status = 'waiting_approval' WHERE id = ?", (turn,))
        self.db.insert("approvals", {"id": "ap_late", "workspace_id": self.ws, "source": "agent", "source_id": turn,
                                     "tool": "message_colleague", "summary": "Tell a colleague", "arguments": "{}", "status": "pending",
                                     "requested_by": self.ids["editor"], "created_at": OLD, "expires_at": NOON + 60})
        self.sweep()
        self.assertEqual(self.there(run_id), [True])
        self.sweep(NOON + 3_600)                                               # nobody can decide it any more
        self.assertEqual((self.there(run_id), self.approval("ap_late")), ([False], {}))

    def test_a_stop_and_a_deleted_agent_do_not_hold_it(self) -> None:
        aid, first = self.simple()
        self.aged(first, OLD)
        young = self.copy(first, YOUNG)
        self.call("editor", "DELETE", f"/agents/{aid}", 204)
        self.stop()
        self.days(30)
        anchor = self.row(first)["workflow_id"]
        self.sweep()
        self.assertEqual(self.there(first, young), [False, True])
        # the emptied row the runs hang on is there for as long as one of them is, and goes with the last
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM workflows WHERE id = ?", (anchor,)), 1)
        self.sweep(NOON + 40 * 86_400)
        self.assertEqual((self.there(young), self.db.scalar("SELECT COUNT(*) FROM workflows WHERE id = ?", (anchor,))), ([False], 0))

    def test_an_agent_that_is_still_there_keeps_its_row_and_runs_again(self) -> None:
        aid, first = self.simple()
        self.aged(first, OLD)
        self.days(30)
        self.sweep()
        self.assertEqual(self.call("editor", "GET", f"/agents/{aid}/runs", 200)["runs"], [])
        self.h.llm.script = [RESULT]
        self.assertEqual(self.ended(self.start(aid), "done")["error"], None)


class Together(Kept, Plans):
    def test_a_teams_run_and_its_steps_go_together(self) -> None:
        one, two = self.member("one"), self.member("two")
        tid = self.team([step("first", one), step("second", two)])
        run_id = self.start(tid)
        self.ended(run_id, "done")
        steps = [r["id"] for r in self.db.all("SELECT id FROM workflow_runs WHERE team_run_id = ? ORDER BY id", (run_id,))]
        self.assertGreaterEqual(len(steps), 2)
        self.days(30)
        for s in steps:                                             # its steps are old, and the team's run is not
            self.aged(s, OLD)
        self.aged(run_id, YOUNG)
        self.sweep()
        self.assertEqual(self.there(run_id, *steps), [True] * (1 + len(steps)))
        self.aged(run_id, OLD)
        owner = self.row(steps[0])["agent_id"]                      # one step is marked, and the whole of it stays
        self.call("editor", "POST", f"/agents/{owner}/runs/{steps[0]}/keep", 200)
        self.sweep()
        self.assertEqual(self.there(run_id, *steps), [True] * (1 + len(steps)))
        self.call("editor", "DELETE", f"/agents/{owner}/runs/{steps[0]}/keep", 200)
        thread = self.threads(steps[0])[0]                          # somebody goes on in a step's conversation
        self.db.execute("UPDATE agent_runs SET status = 'running' WHERE thread_id = ?", (thread,))
        self.sweep()
        self.assertEqual(self.there(run_id, *steps), [True] * (1 + len(steps)))
        self.db.execute("UPDATE agent_runs SET status = 'done' WHERE thread_id = ?", (thread,))
        with mock.patch.object(retention, "now", return_value=NOON):
            self.assertEqual(self.call("admin", "GET", "/agent-retention?days=30", 200), {"days": 30, "runs": 1})
        self.sweep()
        self.assertEqual(self.there(run_id, *steps), [False] * (1 + len(steps)))
        self.assertEqual((self.gone()[0]["runs"], self.gone()[0]["steps"]), (1, len(steps)))
        self.assertLessEqual(self.everywhere(run_id, *steps), {"audit_log"})

    def test_the_tries_of_one_time_go_together(self) -> None:
        aid = self.member("one")
        self.ended(self.start(aid), "done")
        made = self.db.one("SELECT id FROM workflow_runs WHERE agent_id = ?", (aid,))["id"]
        first = self.copy(made, OLD, slot="2026-01-02T08:00", attempt=1, status="failed")
        second = self.copy(made, YOUNG, slot="2026-01-02T08:00", attempt=2, retry_of=first)
        other = self.copy(made, OLD, slot="2026-01-03T08:00", attempt=1)
        self.days(30)
        self.sweep()
        self.assertEqual(self.there(first, second, other), [True, True, False])
        self.aged(second, OLD + 600)
        # both are old now, but something can still be decided in the second one
        self.db.insert("approvals", {"id": "ap_try", "workspace_id": self.ws, "source": "workflow", "source_id": second,
                                     "tool": "message_colleague", "summary": "Tell a colleague", "arguments": "{}", "status": "pending",
                                     "requested_by": self.ids["editor"], "created_at": OLD, "expires_at": NOON + 60})
        self.sweep()
        self.assertEqual(self.there(first, second), [True, True])
        self.sweep(NOON + 3_600)
        self.assertEqual(self.there(first, second), [False, False])


class ABatch(Aged):
    def many(self, n: int) -> list[str]:
        _, first = self.simple()
        self.aged(first, OLD)
        return [first, *(self.copy(first, OLD + i) for i in range(1, n))]

    def left(self) -> int:
        return self.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE workspace_id = ?", (self.ws,))

    def test_a_round_has_an_end_and_the_next_goes_on_oldest_first(self) -> None:
        runs = self.many(7)
        self.days(30)
        with mock.patch.object(retention, "BATCH", 3):
            self.sweep()
            self.assertEqual(self.there(*runs), [False] * 3 + [True] * 4)
            self.sweep()
            self.sweep()
        self.assertEqual((self.left(), [d["runs"] for d in self.gone()]), (0, [3, 3, 1]))

    def test_a_failure_halfway_leaves_the_batch_as_it_was_and_the_next_round_does_it(self) -> None:
        old = self.full()
        self.aged(old["run"][0], OLD)
        beta, _ = self.elsewhere()
        ids = [i for k in ("run", "threads", "turns", "approvals") for i in old[k]]
        self.days(30)
        before = self.everywhere(*ids)
        left: list[int] = []
        real = type(self.engine).audit

        def refuses(engine: Any, ws: Any, user: Any, action: str, *a: Any, **k: Any) -> Any:
            if action == retention.DELETED:                         # everything is deleted by now, and nothing is written
                left.append(engine.db.conn.execute("SELECT COUNT(*) FROM workflow_runs WHERE id = ?", old["run"]).fetchone()[0])
                raise RuntimeError("the disk is full")
            return real(engine, ws, user, action, *a, **k)

        with mock.patch.object(type(self.engine), "audit", refuses), self.assertLogs("desk.studio.retention", "ERROR"), \
                mock.patch.object(self.engine, "background_failed") as counted:
            self.sweep()
        counted.assert_called_once_with("agent_retention")          # the operator's figures say that it failed
        self.assertEqual(left, [0])
        self.assertEqual((self.everywhere(*ids), self.gone()), (before, []))
        self.sweep()
        self.assertEqual((self.there(*old["run"]), len(self.gone())), ([False], 1))

    def test_two_schedulers_at_once_delete_and_count_each_run_once(self) -> None:
        self.many(12)
        self.days(30)
        both, counts, errors = threading.Barrier(2), [], []

        def scheduler() -> None:
            try:
                both.wait(10)
                while n := retention.delete_due(self.engine, self.ws, NOON, 5):
                    counts.append(n)
            except Exception as exc:  # noqa: BLE001 -- told to the test below
                errors.append(exc)

        threads = [threading.Thread(target=scheduler) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        self.assertEqual((errors, sum(counts), self.left(), sum(d["runs"] for d in self.gone())), ([], 12, 0, 12))

    def test_a_mark_set_after_the_round_looked_is_met(self) -> None:
        (run_id,) = self.many(1)
        self.days(30)
        real = self.engine.read

        async def looks(fn: Any, *a: Any) -> Any:
            found = await real(fn, *a)
            if fn is retention._any:                                # it is due, and in this moment somebody marks it
                self.db.execute("UPDATE workflow_runs SET kept_at = ? WHERE id = ?", (NOON, run_id))
            return found

        with mock.patch.object(self.engine, "read", looks):
            self.sweep()
        self.assertEqual((self.there(run_id), self.gone()), ([True], []))

    def test_one_workspace_that_cannot_be_read_does_not_keep_the_others_waiting(self) -> None:
        self.many(1)
        beta, _ = self.elsewhere()
        self.db.execute("INSERT INTO agent_governance (workspace_id, run_days, updated_at) VALUES (?, 30, 0)", (beta,))
        self.days(30)
        real = retention._any

        def breaks(engine: Any, ws_id: str, *a: Any) -> bool:
            if ws_id == beta:
                raise RuntimeError("cannot be read")
            return real(engine, ws_id, *a)

        with mock.patch.object(retention, "_any", breaks), self.assertLogs("desk.studio.retention", "ERROR"):
            self.sweep()
        self.assertEqual(self.left(), 0)

    def test_the_scheduler_does_it_when_it_comes_round(self) -> None:
        (run_id,) = self.many(1)
        self.days(30)
        self.tick()                                                 # today, which is long after January 2026
        self.assertEqual(self.there(run_id), [False])


class TheSetting(Aged):
    def test_only_an_admin_sets_the_days_and_every_member_reads_them(self) -> None:
        for who in ("editor", "second", "viewer"):
            self.assertEqual(self.days(30, who, 403)["error"], "forbidden")
            self.call(who, "GET", "/agent-retention?days=30", 403)
        self.assertEqual(self.days(30)["run_days"], 30)
        self.assertEqual({w: self.call(w, "GET", "/agent-governance", 200)["run_days"] for w in self.clients}, dict.fromkeys(self.clients, 30))
        self.days(30)                                               # the same again is no decision
        self.days(None, "owner")
        self.assertEqual([(a["by"], a["was"], a["days"]) for a in self.audited("agent.governance.run_days")],
                         [(self.ids["admin"], None, 30), (self.ids["owner"], 30, None)])

    def test_the_days_and_the_other_rules_do_not_undo_each_other(self) -> None:
        self.days(30)
        self.stop(note="Audit.")
        self.lift()
        self.call("owner", "PUT", "/agent-governance", 200, json={"second_person": True})
        self.assertEqual(self.call("viewer", "GET", "/agent-governance", 200)["run_days"], 30)
        self.assertEqual(self.days(60)["second_person"], True)

    def test_a_number_no_run_can_be_kept_for_is_refused_and_deletes_nothing(self) -> None:
        (_, run_id) = self.simple()
        self.aged(run_id, OLD)
        for days in (0, -1, 1, 29, retention.DAYS_MAX + 1, 10 ** 30):
            self.assertEqual(self.days(days, expect=422)["error"], "agent_run_days", days)
        for body in ({"days": 1.5}, {"days": "30"}, {"days": True}, {}, {"days": 30, "more": 1}):
            self.call("admin", "PUT", "/agent-retention", 422, json=body)
        for text in ("0", "-1", "1", "29", "1.5", "abc", "", "36501", "9999999999"):
            self.assertEqual(self.call("admin", "GET", f"/agent-retention?days={text}", 422)["error"], "agent_run_days", text)
        self.assertEqual(self.call("viewer", "GET", "/agent-governance", 200)["run_days"], None)
        self.assertEqual([self.days(n)["run_days"] for n in (retention.DAYS_MIN, retention.DAYS_MAX, None)],
                         [30, 36_500, None])
        # a number that got into the database some other way keeps every run
        for days in (0, -5, 1, 29, 40_000, "soon", 1.5):
            self.db.execute("UPDATE agent_governance SET run_days = ? WHERE workspace_id = ?", (days, self.ws))
            self.sweep()
            self.assertEqual(self.there(run_id), [True], days)

    def test_the_count_before_saving_is_what_the_scheduler_then_deletes(self) -> None:
        aid, first = self.simple()
        self.aged(first, OLD)
        runs = [first, *(self.copy(first, OLD) for _ in range(3)), self.copy(first, YOUNG), self.copy(first, None, status="running")]
        self.call("editor", "POST", f"/agents/{aid}/runs/{runs[1]}/keep", 200)
        with mock.patch.object(retention, "now", return_value=NOON):
            self.assertEqual({n: self.call("admin", "GET", f"/agent-retention?days={n}", 200)["runs"] for n in (30, 88, 89)},
                             {30: 3, 88: 3, 89: 0})     # 2 January 08:00 is 88 days and 4 hours before
            self.assertEqual(self.call("admin", "GET", "/agent-retention", 200), {"days": None, "runs": 0})
        self.assertEqual(self.there(*runs), [True] * 6)             # to look deletes nothing, and neither does saving
        self.days(30)
        self.assertEqual(self.there(*runs), [True] * 6)
        self.sweep()
        self.assertEqual((self.there(*runs), self.gone()), ([False, True, False, False, True, True],
                                                            [{"days": 30, "runs": 3} | CLEAR | {"conversations": 1}]))
        self.db.execute("DELETE FROM workflow_runs WHERE id = ?", (runs[5],))
