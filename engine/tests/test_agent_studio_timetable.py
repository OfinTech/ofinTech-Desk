"""Agent Studio, the timetable: when an agent runs, and what happens to a run that cannot go on.

What the step was asked to prove, each with its own test below: a disabled owner's agent does not run; a revoked
permission stops a sensitive step; a retry does not repeat an approved side effect; a time of the timetable does
not run twice. And around them: one run of an agent at a time, a run that could not start on time, a run that has
run out of time, a run a person stops, the night a clock shows an hour twice, a workspace that moves to another
time zone, and that nothing here needs anybody to be signed in.

Time is not waited for. The engine's scheduler is stopped in these tests and asked to come round by hand; a time of
a timetable "comes" by writing the moment into the agent's own row, the way the engine itself leaves it, and a
try's time or a run's last moment by writing that. The model is a script (``FakeLLM``), or a stand-in that never
answers, or one that answers with a failure. Every person, company and figure is invented.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
import socket
import sqlite3
import time
import unittest
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest import mock
from zoneinfo import ZoneInfo

import httpx2 as httpx
from starlette.testclient import TestClient

from desk_engine.config import Settings
from desk_engine.studio import schedule
from desk_engine.studio.scope import REAL, TEST
from desk_engine.workflows.cron import Cron

from .helpers import FakeLLM, Harness, changed

PW = "Correct-Horse-9"
ORIGIN = {"origin": "https://desk.example.com"}
MODEL = f"{FakeLLM.BASE}/chat/completions"
HOURLY = {"type": "schedule", "cron": "0 * * * *"}
SUM = ("calc_arithmetic", {"steps": [{"label": "Total owed", "operation": "add", "values": [1200, 300]}]})


def cfg(**over: Any) -> dict[str, Any]:
    return {"name": "Overdue invoices", "description": "Reviews what customers owe.",
            "responsibilities": ["Add up what is overdue."], "instructions": "Use exact arithmetic.",
            "abilities": ["calc_arithmetic", "search_workspace"], "schedule": HOURLY} | over


def hour(ago: int = 0) -> float:
    """The top of the hour ``ago`` hours back: a time of an hourly timetable that has already come."""
    return math.floor(time.time() / 3600) * 3600 - ago * 3600


class TheSlot(unittest.TestCase):
    """The key a scheduled start carries, with no engine."""

    def test_a_slot_is_the_time_the_timetables_own_clock_showed(self) -> None:
        at = datetime(2026, 12, 14, 5, 0, tzinfo=UTC).timestamp()
        self.assertEqual(schedule.slot_key(at, "Asia/Riyadh"), "2026-12-14T08:00[Asia/Riyadh]")
        self.assertEqual(schedule.slot_key(at, "Europe/London"), "2026-12-14T05:00[Europe/London]")
        self.assertEqual(schedule.slot_key(at + 59, "Asia/Riyadh"), "2026-12-14T08:00[Asia/Riyadh]")
        self.assertNotEqual(schedule.slot_key(at + 60, "Asia/Riyadh"), schedule.slot_key(at, "Asia/Riyadh"))
        # the zone the timetable is read in, whichever of the two names it: its own, or the workspace's
        self.assertEqual(schedule.zone({"timezone": "Asia/Riyadh"}, {"timezone": "Europe/London"}), "Asia/Riyadh")
        self.assertEqual(schedule.zone({"timezone": None}, {"timezone": "Europe/London"}), "Europe/London")
        self.assertEqual(schedule.zone({}, {}), "UTC")

    def test_an_hour_the_clock_shows_twice_has_one_key_and_an_hour_it_never_shows_has_the_one_it_jumped_to(self) -> None:
        # London, 25 October 2026: at 02:00 summer time the clock goes back to 01:00. 01:30 is shown twice
        first = datetime(2026, 10, 25, 0, 30, tzinfo=UTC).timestamp()
        second = datetime(2026, 10, 25, 1, 30, tzinfo=UTC).timestamp()
        self.assertEqual(datetime.fromtimestamp(first, ZoneInfo("Europe/London")).utcoffset(), timedelta(hours=1))
        self.assertEqual(datetime.fromtimestamp(second, ZoneInfo("Europe/London")).utcoffset(), timedelta(0))
        self.assertEqual(schedule.slot_key(first, "Europe/London"), "2026-10-25T01:30[Europe/London]")
        self.assertEqual(schedule.slot_key(second, "Europe/London"), schedule.slot_key(first, "Europe/London"))
        # and the timetable itself gives that night one time for it, not two
        nightly = Cron("30 1 * * *")
        met = nightly.next_after(datetime(2026, 10, 24, 12, 0, tzinfo=UTC), "Europe/London")
        self.assertEqual(met.timestamp(), first)
        self.assertEqual(nightly.next_after(met, "Europe/London").timestamp(),
                         datetime(2026, 10, 26, 1, 30, tzinfo=UTC).timestamp())
        # 29 March 2026: at 01:00 the clock jumps to 02:00, so 01:30 is never shown. The time is met at the jump's
        # other side, once, and that is the slot
        jumped = nightly.next_after(datetime(2026, 3, 28, 12, 0, tzinfo=UTC), "Europe/London")
        self.assertEqual(schedule.slot_key(jumped.timestamp(), "Europe/London"), "2026-03-29T02:30[Europe/London]")
        self.assertEqual(schedule.slot_key(nightly.next_after(jumped, "Europe/London").timestamp(), "Europe/London"),
                         "2026-03-30T01:30[Europe/London]")

    def test_the_times_that_passed_are_counted_and_the_counting_has_an_end(self) -> None:
        hourly, at = Cron("0 * * * *"), datetime(2026, 12, 14, 5, 0, tzinfo=UTC).timestamp()
        self.assertEqual(schedule.passed(hourly, "UTC", at, at), 0)
        self.assertEqual(schedule.passed(hourly, "UTC", at, at + 3599), 0)
        self.assertEqual(schedule.passed(hourly, "UTC", at, at + 3600), 1)
        self.assertEqual(schedule.passed(hourly, "UTC", at, at + 5 * 3600 + 10), 5)
        self.assertEqual(schedule.passed(Cron("0 8 * * *"), "Asia/Riyadh", at, at + 3 * 86400), 3)
        # a timetable for every minute and a Desk that was away for a month: counted as far as the limit and no further
        every_minute = Cron("* * * * *")
        self.assertEqual(schedule.passed(every_minute, "UTC", at, at + 30 * 86400), schedule.PASSED_MAX)
        self.assertEqual(schedule.passed(every_minute, "UTC", at, at + 30 * 86400, limit=7), 7)

    def test_the_numbers_the_rules_are_made_of(self) -> None:
        # what the documents say: a day for a run and an hour for a test, five minutes late is late, three tries,
        # five minutes and then thirty between them
        self.assertEqual((Settings.studio_run_seconds, Settings.studio_test_seconds, schedule.LATE), (86400, 3600, 300))
        self.assertEqual((schedule.MAX_ATTEMPTS, Settings.studio_retry_after), (3, (300, 1800)))
        self.assertEqual(len(Settings.studio_retry_after), schedule.MAX_ATTEMPTS - 1)
        self.assertEqual(set(schedule.WORDS), set(schedule.REASONS))
        # only a failure that may pass is tried again: the model could not be reached, or the Desk restarted
        self.assertEqual(schedule.RETRIABLE, {"llm_rate_limited", "llm_unavailable", "llm_timeout", "llm_network",
                                              "llm_incomplete", "llm_malformed", "interrupted"})


class Case(unittest.TestCase):
    """One person on the desktop app, the scheduler stopped, and a model that does what the test tells it to."""

    def setUp(self) -> None:
        env = mock.patch.dict(os.environ, {"DESK_LLM_RETRIES": "0"})     # the turn's own quick retries are not waited for
        env.start()
        self.addCleanup(env.stop)
        self.h = Harness(script=[])
        self.addCleanup(self.h.close)
        self.ws = self.h.setup_workspace()
        self.db = self.h.engine.db
        self.me = self.h.api("GET", "/api/session")["user"]
        self.stop_the_scheduler()

    # -- the engine's clockwork -------------------------------------------------------------------------------
    def stop_the_scheduler(self) -> None:
        async def stop() -> None:
            task = self.h.engine._background[0]
            task.cancel()
            with contextlib.suppress(BaseException):
                await task
        self.h.client.portal.call(stop)

    def tick(self, times: int = 1) -> None:
        for _ in range(times):
            self.h.client.portal.call(self.h.engine.workflows.tick)

    def comes(self, aid: str, at: float) -> None:
        """A time of the agent's timetable has come: the moment is in its row, as the engine leaves it."""
        self.db.execute("UPDATE workflows SET next_run_at = ? WHERE agent_id = ?", (at, aid))

    def next_time(self, aid: str) -> float | None:
        return self.db.scalar("SELECT next_run_at FROM workflows WHERE agent_id = ?", (aid,))

    # -- the model ----------------------------------------------------------------------------------------------
    def a_model_that_never_answers(self) -> None:
        async def never(request: httpx.Request) -> httpx.Response:
            await asyncio.Event().wait()
            raise AssertionError("unreachable")
        self.h.router.add("POST", MODEL, never)

    def a_model_that_fails(self, status: int = 503) -> None:
        self.h.router.add("POST", MODEL, lambda request: httpx.Response(status, json={"error": {"message": "overloaded"}}))

    def the_model_answers_again(self) -> None:
        self.h.router.handlers.pop()

    def asked(self) -> int:
        """How many times the model was asked anything, whichever stand-in answered."""
        return len(self.h.router.find(MODEL, "POST"))

    # -- agents and their runs ------------------------------------------------------------------------------
    def agent(self, **over: Any) -> str:
        made = self.h.api("POST", f"/api/w/{self.ws}/agents", json={"config": cfg(**over)})
        self.h.api("POST", f"/api/w/{self.ws}/agents/{made['id']}/activate")
        return made["id"]

    def by_hand(self, aid: str, expect: int = 200) -> Any:
        return self.h.api("POST", f"/api/w/{self.ws}/agents/{aid}/run", expect=expect)

    def rows(self, aid: str) -> list[dict[str, Any]]:
        rows = self.db.all("SELECT * FROM workflow_runs WHERE agent_id = ? AND mode = 'real' ORDER BY rowid", (aid,))
        for r in rows:
            r["trigger"] = json.loads(r["trigger"])
        return rows

    def shape(self, aid: str) -> list[tuple[Any, ...]]:
        return [(r["status"], r["reason"], r["attempt"]) for r in self.rows(aid)]

    def status(self, run_id: str) -> str:
        return self.db.scalar("SELECT status FROM workflow_runs WHERE id = ?", (run_id,))

    def its_time_is_over(self, run_id: str) -> None:
        """The run was started so long ago that its last moment, which stays as far from its start, was a second ago."""
        last = time.time() - 1
        self.db.execute("UPDATE workflow_runs SET started_at = started_at - deadline_at + ?, deadline_at = ? WHERE id = ?",
                        (last, last, run_id))

    def until(self, what: Any, timeout: float = 10) -> None:
        """Waits for something the engine does on its own loop, which is another thread than the test's. Once it
        holds, the loop is let come round once more before the test goes on: what made it hold was written in the
        middle of a function of the engine, and that function, with what it left to be done a moment later, has
        then run to its end. A test that next reads what the same function writes after it reads it then, and not
        in the moment before, which a busy machine makes long enough to fall into."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if what():
                self.h.client.portal.call(asyncio.sleep, 0)
                return
            time.sleep(0.02)
        raise AssertionError("it did not happen in time")

    def ends(self, run_id: str, *statuses: str) -> dict[str, Any]:
        wanted = set(statuses) or {"done", "failed", "stopped", "rejected", "skipped"}
        self.until(lambda: self.status(run_id) in wanted)
        return self.db.one("SELECT * FROM workflow_runs WHERE id = ?", (run_id,)) or {}

    def read(self, aid: str, run_id: str) -> dict[str, Any]:
        return self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}/runs/{run_id}")

    def listed(self, aid: str) -> list[dict[str, Any]]:
        return self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}/runs")["runs"]

    def stop(self, aid: str, run_id: str, expect: int = 200) -> Any:
        return self.h.api("POST", f"/api/w/{self.ws}/agents/{aid}/runs/{run_id}/stop", expect=expect)

    def turns(self) -> list[str]:
        return [r["status"] for r in self.db.all("SELECT status FROM agent_runs ORDER BY created_at")]

    # -- what people were asked and told --------------------------------------------------------------------
    def approvals(self, status: str | None = None) -> list[dict[str, Any]]:
        rows = self.db.all("SELECT * FROM approvals WHERE workspace_id = ? ORDER BY created_at", (self.ws,))
        return [a for a in rows if status is None or a["status"] == status]

    def decide(self, approval_id: str, approve: bool = True, expect: int = 200) -> Any:
        return self.h.api("POST", f"/api/w/{self.ws}/approvals/{approval_id}/decide", json={"approve": approve}, expect=expect)

    def notes(self) -> list[str]:
        return [n["title"] for n in self.db.all("SELECT title FROM notifications WHERE workspace_id = ? ORDER BY created_at, rowid",
                                                (self.ws,))]

    def audited(self, action: str) -> list[dict[str, Any]]:
        rows = self.db.all("SELECT user_id, target, detail FROM audit_log WHERE workspace_id = ? AND action = ? ORDER BY id",
                           (self.ws, action))
        return [{"by": r["user_id"], "target": r["target"]} | (json.loads(r["detail"]) if r["detail"] else {}) for r in rows]


class ATimeOfTheTimetable(Case):
    def test_it_starts_one_run_however_often_it_is_asked(self) -> None:
        aid = self.agent()
        self.h.llm.script = ["Nothing is overdue."]
        at = hour()
        self.comes(aid, at)

        async def twice_at_once() -> None:
            await asyncio.gather(self.h.engine.workflows.tick(), self.h.engine.workflows.tick())
        self.h.client.portal.call(twice_at_once)
        (run,) = self.rows(aid)
        key = datetime.fromtimestamp(at, ZoneInfo("Europe/London")).strftime("%Y-%m-%dT%H:00") + "[Europe/London]"
        self.assertEqual((run["slot"], run["attempt"], run["retry_of"], run["trigger"]["type"]), (key, 1, None, "schedule"))
        self.assertEqual((run["trigger"]["slot"], run["trigger"]["due"]), (key, at))
        self.assertEqual(run["started_by"], self.me["id"])
        self.assertEqual(self.ends(run["id"])["status"], "done")
        # the timetable was moved on with the same stroke that wrote the run: its next time is the next hour
        self.assertEqual(self.next_time(aid), at + 3600)
        self.assertEqual(self.audited("agent.run")[0] | {"by": None}, {
            "by": None, "target": aid, "run_id": run["id"], "trigger": "schedule", "version": 1, "mode": "real",
            "slot": key, "attempt": 1})
        # The scheduler comes round again with the same time still in the row: it stopped after writing the run and
        # before moving the timetable on, or a second process read the row a moment earlier. Nothing starts.
        for _ in range(3):
            self.comes(aid, at)
            self.tick()
            self.assertEqual(self.next_time(aid), at + 3600)       # and the row is moved on each time
        self.assertEqual(self.shape(aid), [("done", None, 1)])
        self.assertEqual(self.asked(), 1)
        self.assertEqual(len(self.audited("agent.run")), 1)
        # a time that has its run already is an ordinary thing to meet, not a failure of the scheduler
        self.assertNotIn("desk_background_failures_total{", self.h.engine.metrics.render())      # no sample of that counter
        # the table itself refuses a second row for the time, whoever writes it
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO workflow_runs (id, workflow_id, workspace_id, status, started_at, agent_id, slot, "
                            "attempt) VALUES ('wr_second', ?, ?, 'running', ?, ?, ?, 1)",
                            (run["workflow_id"], self.ws, time.time(), aid, key))
        # another time of the timetable is another slot, and it runs
        self.h.llm.script = ["Still nothing."]
        self.comes(aid, at - 3600)
        self.tick()
        self.assertEqual(len(self.rows(aid)), 2)
        self.assertNotEqual(self.rows(aid)[1]["slot"], key)
        self.assertEqual(self.ends(self.rows(aid)[1]["id"])["status"], "done")

    def test_a_run_by_hand_has_no_slot_and_an_agent_with_no_timetable_is_never_started_by_the_clock(self) -> None:
        aid = self.agent(schedule={"type": "manual"})
        self.assertIsNone(self.next_time(aid))
        self.h.llm.script = ["Nothing is overdue."]
        run = self.ends(self.by_hand(aid)["run_id"])
        self.assertEqual((run["status"], run["slot"], run["attempt"], run["retry_of"]), ("done", None, 1, None))
        self.assertAlmostEqual(run["deadline_at"], run["started_at"] + 24 * 3600, delta=1)
        # a row with a time in it and no timetable behind it (written by hand here): nothing is started for it,
        # the time is taken away, and the agent stays as it was
        self.comes(aid, hour())
        self.tick()
        self.assertEqual(self.shape(aid), [("done", None, 1)])
        self.assertIsNone(self.next_time(aid))
        self.assertEqual(self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}")["state"], "active")
        self.assertEqual(self.db.scalar("SELECT enabled FROM workflows WHERE agent_id = ?", (aid,)), 1)

    def test_one_run_of_an_agent_at_a_time(self) -> None:
        aid = self.agent()
        self.a_model_that_never_answers()
        first = self.by_hand(aid)["run_id"]
        self.until(lambda: self.status(first) == "waiting" and self.asked() == 1)
        # by hand again: refused, and nothing is written
        self.assertEqual(self.by_hand(aid, expect=409)["error"], "agent_running")
        self.assertEqual(len(self.rows(aid)), 1)
        # its timetable's time comes while it is still working: passed over, and the list says so
        self.comes(aid, hour(1))
        self.tick()
        self.comes(aid, hour())
        self.tick()
        self.assertEqual(self.shape(aid), [("waiting", None, 1), ("skipped", "busy", 1), ("skipped", "busy", 1)])
        self.assertEqual(self.asked(), 1)
        passed_over = self.rows(aid)[1]
        self.assertEqual((passed_over["finished_at"], passed_over["step_index"], passed_over["definition"]),
                         (passed_over["started_at"], 0, None))
        self.assertEqual(passed_over["error"], schedule.WORDS["busy"])
        # its owner is told once, not at every time that is passed over
        self.assertEqual([n for n in self.notes() if "did not run" in n],
                         ["Agent 'Overdue invoices' did not run at its time: its last run was still under way."])
        self.assertEqual([(a["reason"], a["slot"]) for a in self.audited("agent.run.skipped")],
                         [("busy", self.rows(aid)[1]["slot"]), ("busy", self.rows(aid)[2]["slot"])])
        # as the page reads them: what each was, why, and no steps for a run that never started
        newest = self.listed(aid)[0]
        self.assertEqual((newest["status"], newest["reason"], newest["trigger"], newest["slot"]),
                         ("skipped", "busy", "schedule", self.rows(aid)[2]["slot"]))
        self.assertEqual(self.read(aid, newest["id"])["timeline"], [])
        self.assertEqual(self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}")["last_run"]["status"], "skipped")
        # the run that was in the way is stopped; the next time of the timetable starts
        self.assertEqual(self.stop(aid, first), {"id": first, "status": "stopped"})
        self.the_model_answers_again()
        self.h.llm.script = ["Nothing is overdue."]
        self.comes(aid, hour(2))
        self.tick()
        last = self.rows(aid)[-1]
        self.assertEqual(self.ends(last["id"])["status"], "done")
        self.assertEqual(len([n for n in self.notes() if "did not run" in n]), 1)

    def test_a_time_that_comes_while_the_last_run_only_waits_for_a_decision_ends_that_run(self) -> None:
        aid = self.agent(output={"recipients": "everyone"})          # somebody reads the result before it is delivered
        self.h.llm.script = ["452,222.54 is overdue."]
        self.comes(aid, hour(1))
        self.tick()
        first = self.rows(aid)[0]["id"]
        self.until(lambda: self.status(first) == "waiting_approval")
        (asked,) = self.approvals("pending")
        self.assertEqual(asked["tool"], "workflow.approval")
        # nobody decides, and the next time comes
        self.h.llm.script = ["452,222.54 is still overdue."]
        self.comes(aid, hour())
        self.tick()
        self.assertEqual(self.shape(aid)[0], ("stopped", "undecided", 1))
        self.assertEqual(self.db.scalar("SELECT error FROM workflow_runs WHERE id = ?", (first,)), schedule.WORDS["undecided"])
        second = self.rows(aid)[1]["id"]
        self.until(lambda: self.status(second) == "waiting_approval")
        # the decision nobody made can no longer be made, and nothing of the first run was delivered
        self.assertEqual(self.db.scalar("SELECT status FROM approvals WHERE id = ?", (asked["id"],)), "expired")
        self.assertEqual(self.decide(asked["id"], expect=409)["error"], "approval_decided")
        self.assertEqual(self.status(first), "stopped")
        self.assertFalse(any(n.startswith("Overdue invoices: ") for n in self.notes()))
        self.assertIn("Agent 'Overdue invoices': nobody decided on its last run before the next one was due, so that run "
                      "was ended.", self.notes())
        # the new run is decided, and its result is delivered once
        (again,) = self.approvals("pending")
        self.decide(again["id"])
        self.assertEqual(self.ends(second)["status"], "done")
        self.assertEqual([n for n in self.notes() if n.startswith("Overdue invoices: ")],
                         ["Overdue invoices: 452,222.54 is still overdue."])

    def test_a_run_whose_assistant_is_carrying_on_after_an_approval_is_not_one_that_only_waits(self) -> None:
        aid = self.agent(abilities=["calc_arithmetic", "message_colleague"])
        self.h.llm.script = [[("message_colleague", {"member": self.me["email"], "message": "1,500.00 is overdue."})]]
        self.comes(aid, hour(1))
        self.tick()
        first = self.rows(aid)[0]["id"]
        self.until(lambda: self.status(first) == "waiting_approval")
        self.a_model_that_never_answers()
        self.decide(self.approvals("pending")[0]["id"])
        # the message went out, and the assistant is asking the model what to do next: the row still says it waits
        self.until(lambda: self.turns() == ["running"] and self.asked() == 2)
        self.assertEqual(self.status(first), "waiting_approval")
        self.comes(aid, hour())
        self.tick()
        self.assertEqual(self.shape(aid), [("waiting_approval", None, 1), ("skipped", "busy", 1)])
        self.assertEqual(sum(n.startswith("From ") for n in self.notes()), 1)

    def test_a_time_the_desk_could_not_start_on_runs_once_when_it_is_back(self) -> None:
        aid = self.agent()
        self.h.llm.script = ["Nothing is overdue."]
        at = hour(5)                                   # the Desk was off for five hours
        self.comes(aid, at)
        self.tick()
        (run,) = self.rows(aid)
        self.assertEqual(self.ends(run["id"])["status"], "done")
        came = run["trigger"]["at"]
        self.assertEqual(run["trigger"]["late"], round(came - at))
        self.assertGreaterEqual(run["trigger"]["late"], 5 * 3600)
        # the five times that came after it had passed too: they are counted, and they are not run
        self.assertEqual(run["trigger"]["missed"], int((came - at) // 3600))
        self.assertEqual(run["trigger"]["missed"], 5)
        self.assertEqual(self.next_time(aid), hour() + 3600)
        self.tick(3)
        self.assertEqual(len(self.rows(aid)), 1)
        self.assertEqual(self.asked(), 1)
        seen = self.read(aid, run["id"])
        self.assertEqual((seen["slot"], seen["due"], seen["late"], seen["missed"], seen["attempt"], seen["tries"]),
                         (run["slot"], at, run["trigger"]["late"], 5, 1, 3))

    def test_a_timetable_that_says_skip_leaves_a_late_time_out(self) -> None:
        aid = self.agent(schedule=HOURLY | {"missed": "skip"})
        self.comes(aid, hour(5))
        self.tick()
        (row,) = self.rows(aid)
        self.assertEqual((row["status"], row["reason"], row["trigger"]["missed"]), ("skipped", "missed", 5))
        self.assertEqual((self.asked(), self.notes()), (0, []))          # nothing ran, and it is what the owner asked for
        self.assertEqual(self.next_time(aid), hour() + 3600)
        # a time that is seconds late is not a late one: it runs. Five minutes is where late begins
        self.h.llm.script = ["Nothing is overdue.", "Nothing is overdue."]
        self.comes(aid, time.time() - (schedule.LATE - 30))
        self.tick()
        on_time = self.rows(aid)[1]
        self.assertEqual(self.ends(on_time["id"])["status"], "done")
        self.assertNotIn("late", on_time["trigger"])
        self.comes(aid, time.time() - (schedule.LATE + 30))
        self.tick()
        self.assertEqual(self.shape(aid)[2], ("skipped", "missed", 1))
        # the same lateness under the rule every other agent has: it runs, and says how late it was
        other = self.agent(name="Second")
        self.comes(other, time.time() - (schedule.LATE + 30))
        self.tick()
        late = self.rows(other)[0]
        self.assertEqual(self.ends(late["id"])["status"], "done")
        self.assertGreaterEqual(late["trigger"]["late"], schedule.LATE + 30)

    def test_a_time_that_cannot_start_for_a_reason_of_the_agents_own_says_so(self) -> None:
        aid = self.agent()
        self.db.execute("UPDATE agent_versions SET config = ? WHERE agent_id = ?", ("{not a document", aid))
        for ago in (1, 0):
            self.comes(aid, hour(ago))
            self.tick()
        self.assertEqual(self.shape(aid), [("skipped", "cannot_start", 1)] * 2)
        self.assertEqual({r["error"] for r in self.rows(aid)}, {"This version cannot be read by this Desk. Save the agent again."})
        self.assertEqual(self.notes(), ["Agent 'Overdue invoices' could not start at its time. Open it to see why."])
        self.assertEqual((self.asked(), self.next_time(aid)), (0, hour() + 3600))      # and the timetable goes on

    def test_in_one_round_what_ran_out_of_time_is_ended_first_and_a_waiting_try_gives_way_to_the_timetable(self) -> None:
        # a run that hung has its last moment behind it when the next time of the timetable comes: the same round
        # ends it and starts the new one, instead of passing the time over because "it is still running"
        aid = self.agent()
        self.a_model_that_never_answers()
        self.comes(aid, hour(1))
        self.tick()
        hung = self.rows(aid)[0]["id"]
        self.until(lambda: self.status(hung) == "waiting" and self.asked() == 1)
        self.db.execute("UPDATE workflow_runs SET deadline_at = ? WHERE id = ?", (time.time() - 1, hung))
        self.the_model_answers_again()
        self.h.llm.script = ["Nothing is overdue."]
        self.comes(aid, hour())
        self.tick()
        self.assertEqual(self.shape(aid)[0], ("failed", "deadline", 1))
        self.assertEqual(self.ends(self.rows(aid)[1]["id"])["status"], "done")
        # a try waits, and its time and the next time of the timetable come in the same round: the time of the
        # timetable is the newer run, so it starts and the try is not made (not the other way round)
        other = self.agent(name="Second")
        self.a_model_that_fails()
        self.comes(other, hour(1))
        self.tick()
        self.until(lambda: [r[0] for r in self.shape(other)] == ["failed", "scheduled"])
        self.the_model_answers_again()
        self.h.llm.script = ["Nothing is overdue."]
        self.db.execute("UPDATE workflow_runs SET start_after = ? WHERE agent_id = ? AND status = 'scheduled'", (time.time() - 1, other))
        self.comes(other, hour())
        self.tick()
        newest = self.rows(other)[2]
        self.assertEqual(self.ends(newest["id"])["status"], "done")
        self.assertEqual(self.shape(other), [("failed", None, 1), ("skipped", "superseded", 2), ("done", None, 1)])
        self.assertNotEqual(newest["slot"], self.rows(other)[0]["slot"])

    def test_todays_date_is_the_workspaces_and_what_the_agent_is_asked_agrees_with_what_the_assistant_is_told(self) -> None:
        aid = self.agent()
        # one zone ahead of UTC by fourteen hours and one behind by eleven: at any moment of the day at least one
        # of them is on another calendar day than UTC is
        differed = 0
        for zone in ("Pacific/Kiritimati", "Pacific/Pago_Pago"):
            self.h.api("PATCH", f"/api/w/{self.ws}", json={"timezone": zone})
            before = datetime.now(ZoneInfo(zone)).date()
            self.h.llm.script = ["Nothing is overdue."]
            self.ends(self.by_hand(aid)["run_id"], "done")
            days = {before, datetime.now(ZoneInfo(zone)).date()}             # two, if midnight there fell in between
            sent = self.h.llm.calls[-1]["messages"]
            asked_of_it = next(m["content"] for m in sent if m["role"] == "user" and "You are working as the agent" in str(m["content"]))
            told = " ".join(str(m["content"]) for m in sent if m["role"] == "system")
            # the task says the day as a date, the assistant's own instructions say it in words: the same day
            self.assertTrue(any(f"Today is {day.isoformat()}." in asked_of_it for day in days), asked_of_it[-200:])
            self.assertTrue(any(f"Today is {day:%A %d %B %Y}." in told for day in days), told[-300:])
            differed += before != datetime.now(UTC).date()
        self.assertGreaterEqual(differed, 1)

    def test_a_timetable_follows_the_workspace_to_another_time_zone_and_its_slots_say_whose_clock_they_are(self) -> None:
        follows = self.agent(schedule={"type": "schedule", "cron": "0 8 * * *"})
        own = self.agent(name="Second", schedule={"type": "schedule", "cron": "0 8 * * *", "timezone": "America/New_York"})

        def clock(aid: str, zone: str) -> tuple[int, int]:
            t = datetime.fromtimestamp(self.next_time(aid) or 0, ZoneInfo(zone))
            return t.hour, t.minute
        self.assertEqual((clock(follows, "Europe/London"), clock(own, "America/New_York")), ((8, 0), (8, 0)))
        before = self.next_time(own)
        self.h.api("PATCH", f"/api/w/{self.ws}", json={"timezone": "Asia/Riyadh"})
        self.assertEqual((clock(follows, "Asia/Riyadh"), self.next_time(own)), ((8, 0), before))
        self.assertEqual(self.h.api("GET", f"/api/w/{self.ws}/agents/{follows}")["next_run_at"], self.next_time(follows))
        # a time that comes now is a slot of the new clock; the same moment on the old clock would be another key,
        # so a slot the timetable made before the move is never mistaken for one after it
        self.h.llm.script = ["Nothing is overdue.", "Nothing is overdue."]
        at = hour()
        self.comes(follows, at)
        self.tick()
        (run,) = self.rows(follows)
        self.assertEqual(run["slot"], schedule.slot_key(at, "Asia/Riyadh"))
        self.assertTrue(run["slot"].endswith("[Asia/Riyadh]"))
        self.assertNotEqual(run["slot"], schedule.slot_key(at, "Europe/London"))
        self.ends(run["id"], "done")
        self.comes(own, at)
        self.tick()
        self.assertTrue(self.rows(own)[0]["slot"].endswith("[America/New_York]"))

    def test_the_night_a_clock_shows_an_hour_twice_the_time_in_it_runs_once(self) -> None:
        aid = self.agent(schedule={"type": "schedule", "cron": "30 1 * * *", "timezone": "Europe/London"})
        self.h.llm.script = ["Nothing is overdue."]
        first = datetime(2026, 10, 25, 0, 30, tzinfo=UTC).timestamp()        # 01:30, summer time
        second = datetime(2026, 10, 25, 1, 30, tzinfo=UTC).timestamp()       # 01:30 again, an hour later
        self.comes(aid, first)
        self.tick()
        (run,) = self.rows(aid)
        self.assertEqual(run["slot"], "2026-10-25T01:30[Europe/London]")
        self.ends(run["id"], "done")
        # were anything ever to put the second showing into the row, it is the same slot and nothing starts
        self.comes(aid, second)
        self.tick()
        self.assertEqual(self.shape(aid), [("done", None, 1)])
        self.assertEqual(self.asked(), 1)
        self.assertGreater(self.next_time(aid) or 0, time.time())


class TryingAgain(Case):
    """A run its timetable started and that failed for a reason that may pass."""

    def a_try_comes_due(self, aid: str) -> dict[str, Any]:
        """The time of the try that is waiting has come."""
        (waiting,) = [r for r in self.rows(aid) if r["status"] == "scheduled"]
        self.db.execute("UPDATE workflow_runs SET start_after = ? WHERE id = ?", (time.time() - 1, waiting["id"]))
        return waiting

    def failed_once(self, **over: Any) -> tuple[str, dict[str, Any]]:
        aid = self.agent(**over)
        self.a_model_that_fails()
        self.comes(aid, hour())
        self.tick()
        first = self.rows(aid)[0]
        self.ends(first["id"], "failed")
        return aid, first

    def test_it_is_made_again_after_five_minutes_and_its_owner_is_not_told_it_failed(self) -> None:
        aid, first = self.failed_once()
        failed, waiting = self.rows(aid)
        self.assertEqual((failed["status"], failed["attempt"], failed["reason"]), ("failed", 1, None))
        self.assertIn("HTTP 503", failed["error"])
        self.assertEqual((waiting["status"], waiting["attempt"], waiting["retry_of"], waiting["slot"]),
                         ("scheduled", 2, first["id"], first["slot"]))
        self.assertAlmostEqual(waiting["start_after"], failed["finished_at"] + 300, delta=1)
        self.assertEqual((waiting["finished_at"], waiting["definition"], waiting["deadline_at"]), (None, None, None))
        self.assertEqual(self.notes(), [])                               # it has not failed yet: another try is coming
        self.assertEqual(self.audited("agent.run.failed")[0]["retry"], {"attempt": 2, "after": waiting["start_after"]})
        # as the page reads it: the try that waits, which try it is, and when it starts; it has no steps yet
        seen = self.read(aid, waiting["id"])
        self.assertEqual((seen["status"], seen["attempt"], seen["tries"], seen["start_after"], seen["retry_of"], seen["timeline"]),
                         ("scheduled", 2, 3, waiting["start_after"], first["id"], []))
        self.assertEqual(self.listed(aid)[0]["status"], "scheduled")
        # its time has not come: the scheduler starts nothing
        self.tick(3)
        self.assertEqual((self.shape(aid), self.asked()), ([("failed", None, 1), ("scheduled", None, 2)], 1))
        # its time comes and the model is back: the same row becomes the run
        self.the_model_answers_again()
        self.h.llm.script = ["Nothing is overdue."]
        self.a_try_comes_due(aid)
        self.tick()
        second = self.ends(waiting["id"], "done")
        self.assertEqual(self.shape(aid), [("failed", None, 1), ("done", None, 2)])
        self.assertEqual((second["slot"], second["retry_of"], second["start_after"], second["agent_version"]),
                         (first["slot"], first["id"], None, 1))
        self.assertAlmostEqual(second["deadline_at"], second["started_at"] + 24 * 3600, delta=1)
        self.assertEqual(json.loads(second["trigger"])["attempt"], 2)
        self.assertEqual([n for n in self.notes() if "failed" in n], [])
        self.assertEqual([(a["slot"], a["attempt"]) for a in self.audited("agent.run")], [(first["slot"], 1), (first["slot"], 2)])
        self.assertEqual(self.read(aid, waiting["id"])["context"]["steps"]["work"]["output"], "Nothing is overdue.")

    def test_three_tries_at_most_and_then_its_owner_is_told_once(self) -> None:
        aid, first = self.failed_once()
        self.a_try_comes_due(aid)
        self.tick()
        self.until(lambda: self.shape(aid)[1][0] == "failed")
        second, third = self.rows(aid)[1], self.rows(aid)[2]
        self.assertEqual((third["status"], third["attempt"], third["retry_of"]), ("scheduled", 3, first["id"]))
        self.assertAlmostEqual(third["start_after"], second["finished_at"] + 1800, delta=1)      # the wait grows
        self.assertEqual(self.notes(), [])
        self.a_try_comes_due(aid)
        self.tick()
        self.until(lambda: self.shape(aid)[2][0] == "failed")
        self.assertEqual(self.shape(aid), [("failed", None, 1), ("failed", None, 2), ("failed", None, 3)])
        self.assertEqual(len({r["slot"] for r in self.rows(aid)}), 1)
        (told,) = self.notes()
        self.assertTrue(told.startswith("Agent 'Overdue invoices' failed after 3 tries: "), told)
        self.assertNotIn("retry", self.audited("agent.run.failed")[-1])
        self.tick(3)
        self.assertEqual((len(self.rows(aid)), self.asked()), (3, 3))
        # the next time of the timetable is a new slot and starts at its first try
        self.the_model_answers_again()
        self.h.llm.script = ["Nothing is overdue."]
        self.comes(aid, hour(1))
        self.tick()
        self.assertEqual(self.rows(aid)[-1]["attempt"], 1)

    def test_the_operator_sets_the_waits_between_tries(self) -> None:
        with changed(self.h.engine.settings, studio_retry_after=(60, 120)):
            aid, _first = self.failed_once()
            failed, waiting = self.rows(aid)
            self.assertAlmostEqual(waiting["start_after"], failed["finished_at"] + 60, delta=1)
            self.a_try_comes_due(aid)
            self.tick()
            self.until(lambda: self.shape(aid)[1][0] == "failed")
            second, third = self.rows(aid)[1], self.rows(aid)[2]
            self.assertAlmostEqual(third["start_after"], second["finished_at"] + 120, delta=1)

    def test_what_will_not_pass_is_not_tried_again_and_neither_is_a_run_started_by_hand(self) -> None:
        aid = self.agent()
        self.a_model_that_fails(401)                            # the key is refused: trying again changes nothing
        self.comes(aid, hour())
        self.tick()
        self.ends(self.rows(aid)[0]["id"], "failed")
        self.assertEqual(self.shape(aid), [("failed", None, 1)])
        self.assertEqual(len([n for n in self.notes() if n.startswith("Agent 'Overdue invoices' failed: ")]), 1)
        self.the_model_answers_again()
        # by hand, and the model cannot be reached: the person who started it is looking at it, and decides
        self.a_model_that_fails()
        by_hand = self.by_hand(aid)["run_id"]
        self.ends(by_hand, "failed")
        self.assertEqual(self.shape(aid), [("failed", None, 1), ("failed", None, 1)])
        self.assertEqual(len([n for n in self.notes() if n.startswith("Agent 'Overdue invoices' failed: ")]), 2)

    def test_a_retry_does_not_repeat_an_approved_side_effect(self) -> None:
        aid = self.agent(abilities=["calc_arithmetic", "message_colleague"])
        self.h.llm.script = [[("message_colleague", {"member": self.me["email"], "message": "1,500.00 is overdue."})]]
        self.comes(aid, hour())
        self.tick()
        first = self.rows(aid)[0]
        self.until(lambda: self.status(first["id"]) == "waiting_approval")
        # a person approves, the message goes out, and then the model cannot be reached
        self.a_model_that_fails()
        self.decide(self.approvals("pending")[0]["id"])
        self.ends(first["id"], "failed")
        self.assertEqual(self.approvals()[0]["status"], "executed")
        sent = [n for n in self.notes() if n.startswith("From ") and "1,500.00 is overdue." in n]
        self.assertEqual(len(sent), 1)
        # the failure is one that is tried again, and this run is one its timetable started; it is still not tried
        # again, because it did something a second try would do again. Its owner is told that it failed.
        self.assertEqual(self.shape(aid), [("failed", None, 1)])
        self.assertNotIn("retry", self.audited("agent.run.failed")[0])
        self.assertTrue(any(n.startswith("Agent 'Overdue invoices' failed: ") for n in self.notes()))
        self.the_model_answers_again()
        self.h.llm.script = [[("message_colleague", {"member": self.me["email"], "message": "1,500.00 is overdue."})]]
        self.tick(3)
        self.assertEqual((len(self.rows(aid)), self.approvals("pending")), (1, []))
        self.assertEqual(len([n for n in self.notes() if n.startswith("From ") and "1,500.00 is overdue." in n]), 1)
        # the approval that was used cannot be used again, by anybody
        self.assertEqual(self.decide(self.approvals()[0]["id"], expect=409)["error"], "approval_decided")

    def test_what_counts_as_having_done_something(self) -> None:
        engine = self.h.engine
        aid = self.agent(abilities=["calc_arithmetic", "search_workspace", "create_workbook", "message_colleague"])
        # reading and calculating can be done twice
        self.h.llm.script = [[SUM, ("search_workspace", {"query": "overdue"})]]
        calls = {"n": 0}

        def once_then_fail(request: httpx.Request) -> httpx.Response:      # the script answers once, then the model is gone
            calls["n"] += 1
            return self.h.llm.handle(request) if calls["n"] == 1 else httpx.Response(503, json={"error": {"message": "overloaded"}})
        self.h.router.add("POST", MODEL, once_then_fail)
        self.comes(aid, hour())
        self.tick()
        first = self.rows(aid)[0]
        self.ends(first["id"], "failed")
        ran = [(json.loads(m["payload"])["name"], json.loads(m["payload"])["status"]) for m in self.db.all(
            "SELECT payload FROM messages WHERE role = 'tool' ORDER BY created_at, rowid")]
        self.assertEqual(ran, [("calc_arithmetic", "ok"), ("search_workspace", "ok")])
        self.assertFalse(schedule.carried_out(engine, first))
        self.assertEqual(self.shape(aid), [("failed", None, 1), ("scheduled", None, 2)])
        # the same run, had one of its calls been of an ability that makes something: nothing is tried again
        thread = schedule.conversations(engine, self.ws, first["id"])[0]
        for name, status, expected in (("create_workbook", "error", False), ("create_workbook", "ok", True),
                                       ("message_colleague", "ok", True), ("an_ability_this_desk_no_longer_has", "ok", True),
                                       ("calc_arithmetic", "ok", False)):
            self.db.execute("DELETE FROM messages WHERE thread_id = ? AND role = 'tool'", (thread,))
            self.db.insert("messages", {"id": f"m_{name}_{status}", "thread_id": thread, "role": "tool", "content": "",
                                        "payload": json.dumps({"name": name, "status": status}), "created_at": time.time()})
            self.assertEqual(schedule.carried_out(engine, first), expected, (name, status))
            self.assertEqual(schedule.retry_plan(engine, first, "failed", "llm_unavailable") is None, expected, (name, status))
        # and an approval a person gave for the run, used or not
        self.db.insert("approvals", {"id": "ap_x", "workspace_id": self.ws, "source": "workflow", "source_id": first["id"],
                                     "tool": "workflow.approval", "arguments": "{}", "summary": "x", "status": "pending",
                                     "requested_by": self.me["id"], "created_at": time.time()})
        self.assertFalse(schedule.carried_out(engine, first))
        for status in ("approved", "executing", "executed"):
            self.db.execute("UPDATE approvals SET status = ? WHERE id = 'ap_x'", (status,))
            self.assertTrue(schedule.carried_out(engine, first), status)
        self.db.execute("UPDATE approvals SET status = 'rejected' WHERE id = 'ap_x'")
        # what is never tried again, whatever the run did: a run that did not fail, one by hand, a failure that
        # will not pass, a third try, an agent that is no longer switched on
        plan = schedule.retry_plan(engine, first, "failed", "llm_unavailable")
        self.assertEqual((plan or {}).get("attempt"), 2)
        for change, code, status in (({}, "llm_auth", "failed"), ({}, None, "failed"), ({}, "llm_unavailable", "stopped"),
                                     ({"slot": None}, "llm_unavailable", "failed"), ({"attempt": 3}, "llm_unavailable", "failed"),
                                     ({"mode": "test"}, "llm_unavailable", "failed")):
            self.assertIsNone(schedule.retry_plan(engine, first | change, status, code), (change, code, status))
        self.assertEqual(schedule.retry_plan(engine, first | {"attempt": 2}, "failed", "interrupted")["attempt"], 3)
        self.h.api("POST", f"/api/w/{self.ws}/agents/{aid}/pause")
        self.assertIsNone(schedule.retry_plan(engine, first, "failed", "llm_unavailable"))

    def test_a_try_that_is_waiting_is_dropped_when_a_newer_run_starts_or_the_agent_is_switched_off(self) -> None:
        aid, first = self.failed_once()
        self.the_model_answers_again()
        self.h.llm.script = ["Nothing is overdue.", "Nothing is overdue."]
        # its owner does not wait for it: a run by hand starts, and the try is not made
        by_hand = self.by_hand(aid)["run_id"]
        self.ends(by_hand, "done")
        self.assertEqual(self.shape(aid), [("failed", None, 1), ("skipped", "superseded", 2), ("done", None, 1)])
        self.assertEqual(self.rows(aid)[1]["error"], schedule.WORDS["superseded"])
        self.tick(2)
        self.assertEqual(self.asked(), 2)
        # another agent's try waits; the agent is paused: the try is closed at once, and resuming does not bring it back
        self.a_model_that_fails()
        other = self.agent(name="Second")
        self.comes(other, hour())
        self.tick()
        self.until(lambda: [r[0] for r in self.shape(other)] == ["failed", "scheduled"])
        self.h.api("POST", f"/api/w/{self.ws}/agents/{other}/pause")
        self.assertEqual(self.shape(other), [("failed", None, 1), ("skipped", "not_active", 2)])
        self.h.api("POST", f"/api/w/{self.ws}/agents/{other}/resume")
        self.tick(2)
        self.assertEqual(len(self.rows(other)), 2)

    def test_a_try_that_is_waiting_can_be_stopped_and_asks_everything_again_when_its_time_comes(self) -> None:
        aid, first = self.failed_once()
        waiting = self.rows(aid)[1]
        self.assertEqual(self.stop(aid, waiting["id"]), {"id": waiting["id"], "status": "skipped"})
        self.assertEqual(self.shape(aid), [("failed", None, 1), ("skipped", "cancelled", 2)])
        self.assertEqual(self.stop(aid, waiting["id"], expect=409)["error"], "run_ended")
        self.db.execute("UPDATE workflow_runs SET start_after = ? WHERE id = ?", (time.time() - 1, waiting["id"]))
        self.tick(2)                                             # the time it would have had comes: nothing starts
        self.assertEqual(self.asked(), 1)
        self.assertEqual(self.audited("agent.run.stop"), [{"by": self.me["id"], "target": aid, "run_id": waiting["id"],
                                                           "was": "scheduled", "mode": "real"}])
        # another try waits, and by its time the owner can no longer act: it is not made
        other = self.agent(name="Second")
        self.comes(other, hour())
        self.tick()
        self.until(lambda: [r[0] for r in self.shape(other)] == ["failed", "scheduled"])
        self.db.execute("UPDATE users SET disabled = 1 WHERE id = ?", (self.me["id"],))
        self.a_try_comes_due(other)
        self.tick()
        self.assertEqual(self.shape(other), [("failed", None, 1), ("skipped", "owner_cannot_act", 2)])
        self.assertEqual(self.audited("agent.run.skipped")[-1] | {"by": None},
                         {"by": None, "target": other, "run_id": self.rows(other)[1]["id"], "slot": self.rows(other)[1]["slot"],
                          "reason": "owner_cannot_act", "attempt": 2})
        self.assertEqual(self.asked(), 2)

    def test_a_try_starts_from_the_version_that_is_switched_on_when_its_time_comes(self) -> None:
        aid, first = self.failed_once()
        self.h.api("PUT", f"/api/w/{self.ws}/agents/{aid}", json={"config": cfg(abilities=["calc_arithmetic"])})
        self.h.api("POST", f"/api/w/{self.ws}/agents/{aid}/activate")
        self.assertEqual(self.shape(aid), [("failed", None, 1), ("scheduled", None, 2)])      # switching on drops nothing
        self.the_model_answers_again()
        self.h.llm.script = ["Nothing is overdue."]
        waiting = self.a_try_comes_due(aid)
        self.tick()
        run = self.ends(waiting["id"], "done")
        self.assertEqual(run["agent_version"], 2)
        self.assertEqual(sorted(t["function"]["name"] for t in self.h.llm.calls[-1]["tools"]), ["calc_arithmetic"])

    def test_a_run_the_desks_own_restart_cut_short_is_tried_again(self) -> None:
        aid = self.agent()
        self.a_model_that_never_answers()
        self.comes(aid, hour())
        self.tick()
        first = self.rows(aid)[0]
        self.until(lambda: self.turns() == ["running"] and self.status(first["id"]) == "waiting")

        async def the_process_stops() -> None:
            tasks = [t for t in self.h.engine.agent.tasks.values() if not t.done()]
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        self.h.client.portal.call(the_process_stops)
        self.h.engine.bootstrap()
        self.h.client.portal.call(self.h.engine.workflows.resume_interrupted)
        self.assertEqual(self.shape(aid), [("failed", None, 1), ("scheduled", None, 2)])
        self.assertEqual(self.rows(aid)[0]["error"], "Interrupted by a restart.")
        self.assertEqual(self.notes(), [])
        self.the_model_answers_again()
        self.h.llm.script = ["Nothing is overdue."]
        (waiting,) = [r for r in self.rows(aid) if r["status"] == "scheduled"]
        self.db.execute("UPDATE workflow_runs SET start_after = ? WHERE id = ?", (time.time() - 1, waiting["id"]))
        self.tick()
        self.assertEqual(self.ends(waiting["id"])["status"], "done")
        # a restart while the try waits loses nothing either: the row is all there is
        self.h.engine.bootstrap()
        self.h.client.portal.call(self.h.engine.workflows.resume_interrupted)
        self.assertEqual(self.shape(aid), [("failed", None, 1), ("done", None, 2)])


class OutOfTimeAndStopped(Case):
    def test_the_operator_sets_how_long_a_run_and_a_test_may_take(self) -> None:
        aid = self.agent(schedule={"type": "manual"})
        self.h.llm.script = ["Nothing is overdue."]
        with changed(self.h.engine.settings, studio_run_seconds=7200, studio_test_seconds=600):
            run = self.ends(self.by_hand(aid)["run_id"])
            self.assertAlmostEqual(run["deadline_at"], run["started_at"] + 7200, delta=1)
            self.assertEqual((self.h.engine.studio.run_seconds(REAL), self.h.engine.studio.run_seconds(TEST)), (7200, 600))
            self.h.llm.script = ["452,222.54 is overdue."]
            other = self.agent(name="Second", output={"recipients": "everyone"})
            run_id = self.by_hand(other)["run_id"]
            self.until(lambda: self.status(run_id) == "waiting_approval")
        # the run is ended when the time it was given is over, and that time is what is said, not the one set since
        self.its_time_is_over(run_id)
        self.tick()
        said = "This run had not finished 2 hours after it started, so it was ended."
        self.assertEqual((self.rows(other)[0]["reason"], self.rows(other)[0]["error"]), ("deadline", said))
        self.assertIn(f"Agent 'Second' failed: {said}", self.notes())
        # the pages are given the same number with the run, in the list, in the feed and with what it asked for
        base = f"/api/w/{self.ws}"
        (listed,) = self.h.api("GET", f"{base}/agents/{other}/runs")["runs"]
        (told,) = [i for i in self.h.api("GET", f"{base}/agent-activity")["items"] if i.get("run_id") == run_id and i["kind"] == "run"]
        (card,) = [a for a in self.h.api("GET", f"{base}/agent-approvals?status=all")["approvals"] if a["run_id"] == run_id]
        self.assertEqual((listed["time_given"], self.h.api("GET", f"{base}/agents/{other}/runs/{run_id}")["time_given"],
                          told["time_given"], card["run"]["time_given"]), (7200,) * 4)
        self.assertNotIn("deadline_at", listed)

    def test_a_length_that_was_set_is_said_exactly(self) -> None:
        self.assertEqual([schedule._length(n) for n in (604800, 86400, 90000, 5400, 3600, 300, 90, 60)],   # noqa: SLF001
                         ["7 days", "24 hours", "25 hours", "90 minutes", "60 minutes", "5 minutes", "90 seconds", "60 seconds"])
        self.assertIsNone(schedule.time_given({"started_at": 100.0, "deadline_at": None}))         # a try that waits has none yet
        self.assertEqual(schedule.ran_out({"started_at": 100.0, "mode": REAL}), schedule.WORDS["deadline"])

    def test_a_run_that_has_not_finished_a_day_after_it_started_is_ended(self) -> None:
        aid = self.agent(output={"recipients": "everyone"})
        self.h.llm.script = ["452,222.54 is overdue."]
        run_id = self.by_hand(aid)["run_id"]
        self.until(lambda: self.status(run_id) == "waiting_approval")
        (asked,) = self.approvals("pending")
        row = self.rows(aid)[0]
        self.assertAlmostEqual(row["deadline_at"], row["started_at"] + 24 * 3600, delta=1)
        self.tick()
        self.assertEqual(self.status(run_id), "waiting_approval")              # its last moment has not come
        self.its_time_is_over(run_id)
        self.tick()
        said = "This run had not finished 24 hours after it started, so it was ended."
        self.assertEqual(self.shape(aid), [("failed", "deadline", 1)])
        self.assertEqual(self.rows(aid)[0]["error"], said)
        # the decision can no longer be made, nothing was delivered, and its owner is told
        self.assertEqual(self.decide(asked["id"], expect=409)["error"], "approval_decided")
        self.assertFalse(any(n.startswith("Overdue invoices: ") for n in self.notes()))
        self.assertIn(f"Agent 'Overdue invoices' failed: {said}", self.notes())
        self.assertEqual(self.audited("agent.run.failed")[0]["reason"], "deadline")
        # a run that ran out of time is not tried again, and one that ended on its own is not ended again
        self.tick(2)
        self.assertEqual(len(self.rows(aid)), 1)
        self.h.llm.script = ["Nothing is overdue."]
        other = self.agent(name="Second")
        done = self.ends(self.by_hand(other)["run_id"], "done")
        self.its_time_is_over(done["id"])
        self.tick()
        self.assertEqual(self.shape(other), [("done", None, 1)])

    def test_a_run_that_is_working_when_its_time_runs_out_is_cut_off(self) -> None:
        aid = self.agent()
        self.a_model_that_never_answers()
        run_id = self.by_hand(aid)["run_id"]
        self.until(lambda: self.status(run_id) == "waiting" and self.asked() == 1)
        self.its_time_is_over(run_id)
        self.tick()
        self.assertEqual(self.shape(aid), [("failed", "deadline", 1)])
        self.until(lambda: not [t for t in self.h.engine.agent.tasks.values() if not t.done()])
        self.assertEqual(self.turns(), ["error"])
        self.assertEqual(self.db.scalar("SELECT error FROM agent_runs"),
                         "This run had not finished 24 hours after it started, so it was ended.")
        # the agent is free again
        self.the_model_answers_again()
        self.h.llm.script = ["Nothing is overdue."]
        self.assertEqual(self.ends(self.by_hand(aid)["run_id"])["status"], "done")

    def test_a_person_stops_a_run_that_is_working(self) -> None:
        aid = self.agent()
        self.a_model_that_never_answers()
        run_id = self.by_hand(aid)["run_id"]
        self.until(lambda: self.status(run_id) == "waiting" and self.asked() == 1)
        self.assertTrue(self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}")["can"]["stop"])
        self.assertEqual(self.stop(aid, run_id), {"id": run_id, "status": "stopped"})
        self.assertEqual(self.shape(aid), [("stopped", "cancelled", 1)])
        self.until(lambda: not [t for t in self.h.engine.agent.tasks.values() if not t.done()])
        self.assertEqual(self.turns(), ["error"])
        seen = self.read(aid, run_id)
        self.assertEqual((seen["status"], seen["reason"], seen["error"]), ("stopped", "cancelled", schedule.WORDS["cancelled"]))
        # the step it was cut off in is not shown as still running, and what came after it did not run
        self.assertEqual([(t["id"], t["status"]) for t in seen["timeline"]], [("work", "stopped"), ("deliver", "not run")])
        self.assertEqual(self.audited("agent.run.stop"), [{"by": self.me["id"], "target": aid, "run_id": run_id, "was": "waiting",
                                                           "mode": "real"}])
        self.assertEqual(self.audited("agent.run.stopped")[0]["reason"], "cancelled")
        # nothing more happens to it: not a second stop, not a late answer from the assistant, not a notification
        self.assertEqual(self.stop(aid, run_id, expect=409)["error"], "run_ended")
        stale = self.rows(aid)[0] | {"status": "waiting", "finished_at": None}      # the row as something slow still holds it
        self.assertFalse(schedule.halt(self.h.engine, stale, "failed", "deadline", schedule.WORDS["deadline"]))
        self.assertFalse(self.h.engine.workflows._finish(stale, "done"))
        self.assertEqual(len(self.audited("agent.run.stopped")) + len(self.audited("agent.run.failed")) + len(self.audited("agent.run.done")), 1)
        self.tick(2)
        self.assertEqual((self.shape(aid), self.notes(), self.asked()), ([("stopped", "cancelled", 1)], [], 1))
        self.assertEqual(self.h.api("POST", f"/api/w/{self.ws}/agents/{aid}/runs/wr_nothing/stop", expect=404)["error"], "not_found")
        # and the agent runs again
        self.the_model_answers_again()
        self.h.llm.script = ["Nothing is overdue."]
        self.assertEqual(self.ends(self.by_hand(aid)["run_id"])["status"], "done")

    def test_a_person_stops_a_run_that_waits_for_a_decision_and_the_decision_can_no_longer_be_made(self) -> None:
        aid = self.agent(abilities=["calc_arithmetic", "message_colleague"])
        self.h.llm.script = [[("message_colleague", {"member": self.me["email"], "message": "1,500.00 is overdue."})]]
        run_id = self.by_hand(aid)["run_id"]
        self.until(lambda: self.status(run_id) == "waiting_approval")
        (asked,) = self.approvals("pending")
        # in the moment an approved action is being carried out, a run is not cut: the row as it is in that moment
        self.db.execute("UPDATE approvals SET status = 'executing' WHERE id = ?", (asked["id"],))
        self.assertEqual(self.stop(aid, run_id, expect=409)["error"], "run_busy")
        self.assertEqual(self.status(run_id), "waiting_approval")
        self.db.execute("UPDATE approvals SET status = 'pending' WHERE id = ?", (asked["id"],))
        # nor in the moment its own step is running (delivering the result is such a step)
        self.db.execute("UPDATE workflow_runs SET status = 'running' WHERE id = ?", (run_id,))
        self.assertEqual(self.stop(aid, run_id, expect=409)["error"], "run_busy")
        self.db.execute("UPDATE workflow_runs SET status = 'waiting_approval' WHERE id = ?", (run_id,))
        self.assertEqual(self.stop(aid, run_id)["status"], "stopped")
        self.assertEqual(self.db.scalar("SELECT status FROM approvals WHERE id = ?", (asked["id"],)), "expired")
        self.assertEqual(self.decide(asked["id"], expect=409)["error"], "approval_decided")
        self.assertEqual(self.turns(), ["error"])
        self.assertFalse(any(n.startswith("From ") for n in self.notes()))          # the message was never sent
        self.assertEqual(self.asked(), 1)

    def test_stopping_or_deleting_the_conversation_the_agent_works_in_stops_its_run(self) -> None:
        aid = self.agent(abilities=["calc_arithmetic", "message_colleague"])

        def conversation() -> str:
            return self.db.scalar("SELECT thread_id FROM agent_runs ORDER BY created_at DESC, rowid DESC LIMIT 1")
        # while the assistant is working
        self.a_model_that_never_answers()
        working = self.by_hand(aid)["run_id"]
        self.until(lambda: self.status(working) == "waiting" and self.asked() == 1)
        self.h.api("POST", f"/api/w/{self.ws}/threads/{conversation()}/stop", expect=None)
        self.ends(working, "stopped", "failed")
        # while it waits for a person to approve what it asked for
        self.the_model_answers_again()
        self.h.llm.script = [[("message_colleague", {"member": self.me["email"], "message": "1,500.00 is overdue."})]]
        waiting = self.by_hand(aid)["run_id"]
        self.until(lambda: self.status(waiting) == "waiting_approval")
        (asked,) = self.approvals("pending")
        self.h.api("POST", f"/api/w/{self.ws}/threads/{conversation()}/stop", expect=None)
        self.ends(waiting, "stopped", "failed")
        self.assertEqual(self.decide(asked["id"], expect=409)["error"], "approval_decided")
        # and when the conversation is deleted under it
        self.a_model_that_never_answers()
        deleted = self.by_hand(aid)["run_id"]
        self.until(lambda: self.status(deleted) == "waiting" and self.asked() == 3)
        self.h.api("DELETE", f"/api/w/{self.ws}/threads/{conversation()}", expect=None)
        self.ends(deleted, "stopped", "failed")
        # each is a run a person stopped: not a failure, nobody is told it failed, and nothing was sent
        self.assertEqual(self.shape(aid), [("stopped", "cancelled", 1)] * 3)
        self.assertEqual({r["error"] for r in self.rows(aid)}, {"Stopped by the user."})
        self.assertEqual(self.notes(), [n for n in self.notes() if n.startswith("Approval needed")])
        self.assertEqual([a["reason"] for a in self.audited("agent.run.stopped")], ["cancelled"] * 3)
        self.assertEqual(self.audited("agent.run.failed"), [])
        # the agent is free: nothing of the three is still under way
        self.the_model_answers_again()
        self.h.llm.script = ["Nothing is overdue."]
        self.assertEqual(self.ends(self.by_hand(aid)["run_id"])["status"], "done")

    def test_a_test_is_stopped_and_one_that_runs_out_of_time_is_ended(self) -> None:
        aid = self.agent()
        tests = f"/api/w/{self.ws}/agents/{aid}/tests"
        folder = self.h.engine.settings.data_dir / "sandbox"

        def copies() -> list[str]:
            """The copies of data on disk; each has a file of its own (and SQLite's two beside it while it is open)."""
            return sorted(p.name for p in folder.iterdir() if p.name.endswith(".sqlite3")) if folder.is_dir() else []
        # an outgoing webhook that asked for every event: it hears of the agent, and nothing of its tests
        self.h.api("POST", f"/api/w/{self.ws}/webhooks", json={"direction": "out", "name": "Everything", "events": ["*"],
                                                               "url": "https://hooks.example.test/in"})
        self.h.api("PUT", f"/api/w/{self.ws}/agents/{aid}", json={"config": cfg(description="Tried twice.")})

        def heard() -> list[str]:
            return [r["event"] for r in self.db.all("SELECT event FROM webhook_deliveries ORDER BY rowid")]
        self.assertEqual(heard(), ["agent.update"])
        self.a_model_that_never_answers()
        for how in ("a person stops it", "its hour is over"):
            test_id = self.h.api("POST", tests, json={"data": "sample"})["run_id"]
            self.until(lambda: self.status(test_id) == "waiting" and len(copies()) == 1 and self.asked() >= 1)
            row = self.db.one("SELECT * FROM workflow_runs WHERE id = ?", (test_id,)) or {}
            self.assertAlmostEqual(row["deadline_at"], row["started_at"] + 3600, delta=1)
            if how == "a person stops it":
                self.assertEqual(self.h.api("POST", f"{tests}/{test_id}/stop"), {"id": test_id, "status": "stopped"})
                self.assertEqual(self.h.api("POST", f"{tests}/{test_id}/stop", expect=409)["error"], "run_ended")
            else:
                self.its_time_is_over(test_id)
                self.tick()
            report = self.h.api("GET", f"{tests}/{test_id}")
            self.assertEqual((report["status"], report["error"]),
                             ("stopped", schedule.WORDS["cancelled"] if how == "a person stops it"
                              else "This test had not finished 60 minutes after it started, so it was ended."), how)
            self.assertEqual(report["time_given"], 3600)
            # the copy it was reading is thrown away, and the agent can be tested again
            self.until(lambda: list(folder.iterdir()) == [])
        self.assertEqual(heard(), ["agent.update"])                           # written down, and kept in
        self.assertEqual([(a["was"], a["mode"]) for a in self.audited("agent.test.stop")], [("waiting", "test")])
        self.assertEqual(self.rows(aid), [])                                  # a test is not a run, stopped or not
        self.assertEqual(self.h.api("POST", f"/api/w/{self.ws}/agents/{aid}/runs/{test_id}/stop", expect=404)["error"], "not_found")
        self.assertEqual(self.notes(), [])


class TheOwner(unittest.TestCase):
    """A Team Server with five people: the workspace's owner Olive (an admin of it), the editor whose agents these
    are, a second editor, an admin, and a viewer. A run acts as the agent's owner, so what that person may do is
    asked again whenever something is about to happen."""

    def setUp(self) -> None:
        env = mock.patch.dict(os.environ, {"DESK_LLM_RETRIES": "0"})
        env.start()
        self.addCleanup(env.stop)
        public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]      # the fake model has a public address
        for target in ("desk_engine.security.socket.getaddrinfo", "desk_engine.egress.socket.getaddrinfo"):
            patcher = mock.patch(target, return_value=public)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.h = Harness("server", script=[])
        self.addCleanup(self.h.close)
        self.db = self.h.engine.db
        owner = self.h.client
        self.assertEqual(owner.post("/api/auth/signup", json={"email": "owner@alpha.test", "name": "Olive", "password": PW}).status_code, 200)
        self.ws = owner.post("/api/workspaces", json={"name": "Alpha Ltd", "base_currency": "SAR", "timezone": "Asia/Riyadh"},
                             headers=ORIGIN).json()["id"]
        self.h.ws = self.ws
        self.clients = {"owner": owner}
        for key, role in (("editor", "editor"), ("second", "editor"), ("admin", "admin"), ("viewer", "viewer")):
            inv = owner.post(f"/api/w/{self.ws}/invites", json={"email": f"{key}@alpha.test", "role": role}, headers=ORIGIN).json()
            c = TestClient(self.h.app, base_url="https://desk.example.com")
            c.portal = self.h.client.portal
            self.assertEqual(c.post("/api/auth/signup", json={"email": f"{key}@alpha.test", "name": key.title(), "password": PW,
                                                               "invite_token": inv["link"].rsplit("/", 1)[1]}).status_code, 200)
            self.clients[key] = c
        self.ids = {k: c.get("/api/session").json()["user"]["id"] for k, c in self.clients.items()}
        self.call("owner", "POST", "/providers", 200, json={"kind": "openai_compatible", "label": "Fake",
                                                            "base_url": "https://llm.test/v1", "api_key": "sk-test"})

        async def stop() -> None:
            task = self.h.engine._background[0]
            task.cancel()
            with contextlib.suppress(BaseException):
                await task
        self.h.client.portal.call(stop)

    # -- helpers -----------------------------------------------------------------------------------------------
    def call(self, who: str, method: str, path: str, expect: int, **kw: Any) -> Any:
        r = self.clients[who].request(method, f"/api/w/{self.ws}{path}", headers=ORIGIN, **kw)
        self.assertEqual(r.status_code, expect, (who, method, path, r.text[:300]))
        return r.json() if r.content else None

    def agent(self, who: str = "editor", **over: Any) -> str:
        aid = self.call(who, "POST", "/agents", 200, json={"config": cfg(**over)})["id"]
        self.call(who, "POST", f"/agents/{aid}/activate", 200)
        return aid

    def tick(self, times: int = 1) -> None:
        for _ in range(times):
            self.h.client.portal.call(self.h.engine.workflows.tick)

    def comes(self, aid: str, at: float) -> None:
        self.db.execute("UPDATE workflows SET next_run_at = ? WHERE agent_id = ?", (at, aid))

    def shape(self, aid: str) -> list[tuple[Any, ...]]:
        return [(r["status"], r["reason"]) for r in self.db.all(
            "SELECT status, reason FROM workflow_runs WHERE agent_id = ? AND mode = 'real' ORDER BY rowid", (aid,))]

    def last(self, aid: str) -> dict[str, Any]:
        return self.db.one("SELECT * FROM workflow_runs WHERE agent_id = ? AND mode = 'real' ORDER BY rowid DESC LIMIT 1", (aid,)) or {}

    def until(self, what: Any, timeout: float = 10) -> None:
        """As ``Case.until`` above: once it holds, the engine's loop is let come round once more."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if what():
                self.h.client.portal.call(asyncio.sleep, 0)
                return
            time.sleep(0.02)
        raise AssertionError("it did not happen in time")

    def asked(self) -> int:
        return len(self.h.router.find(MODEL, "POST"))

    def told(self, who: str) -> list[str]:
        return [n["title"] for n in self.db.all("SELECT title FROM notifications WHERE workspace_id = ? AND user_id = ? "
                                                "ORDER BY created_at, rowid", (self.ws, self.ids[who]))]

    def a_model_that_never_answers(self) -> None:
        async def never(request: httpx.Request) -> httpx.Response:
            await asyncio.Event().wait()
            raise AssertionError("unreachable")
        self.h.router.add("POST", MODEL, never)

    def tools_run(self) -> list[tuple[str, str]]:
        return [(json.loads(m["payload"])["name"], json.loads(m["payload"])["status"]) for m in self.db.all(
            "SELECT payload FROM messages WHERE role = 'tool' ORDER BY created_at, rowid")]

    # -- the tests ---------------------------------------------------------------------------------------------
    def test_a_disabled_owners_agent_does_not_run(self) -> None:
        aid = self.agent()
        self.db.execute("UPDATE users SET disabled = 1 WHERE id = ?", (self.ids["editor"],))       # the operator's act
        self.h.llm.script = ["452,222.54 is overdue."]
        for ago in (2, 1):
            self.comes(aid, hour(ago))
            self.tick()
        self.assertEqual(self.shape(aid), [("skipped", "owner_cannot_act"), ("skipped", "owner_cannot_act")])
        self.assertEqual(self.asked(), 0)                                     # nothing was read, nothing was asked
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM threads"), 0)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'agent.run'"), 0)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'agent.run.skipped'"), 2)
        # the people who can do something about it are told, once; the person who cannot act is not
        note = "Agent 'Overdue invoices' did not run: its owner can no longer act in this workspace."
        self.assertEqual((self.told("owner"), self.told("admin")), ([note], [note]))
        self.assertEqual((self.told("editor"), self.told("second"), self.told("viewer")), ([], [], []))
        # the agent's page says what is wrong, and anybody sees that the times were passed over and why
        seen = self.call("admin", "GET", f"/agents/{aid}", 200)
        self.assertEqual([p["code"] for p in seen["problems"]], ["owner_cannot_act"])
        listed = self.call("viewer", "GET", f"/agents/{aid}/runs", 200)["runs"]
        self.assertEqual([(r["status"], r["reason"], r["error"]) for r in listed], [("skipped", "owner_cannot_act", None)] * 2)
        # the same for an owner who is made a viewer, and for one who is taken out of the workspace
        self.db.execute("UPDATE users SET disabled = 0 WHERE id = ?", (self.ids["editor"],))
        self.clients["owner"].patch(f"/api/w/{self.ws}/members/{self.ids['editor']}", json={"role": "viewer"}, headers=ORIGIN)
        self.comes(aid, hour())
        self.tick()
        self.assertEqual(self.shape(aid)[-1], ("skipped", "owner_cannot_act"))
        other = self.agent("second")
        self.clients["owner"].delete(f"/api/w/{self.ws}/members/{self.ids['second']}", headers=ORIGIN)
        self.comes(other, hour())
        self.tick()
        self.assertEqual(self.shape(other), [("skipped", "owner_cannot_act")])
        self.assertEqual(self.asked(), 0)
        # an owner who can act again is not kept out: the next time of the timetable runs, as that person
        self.clients["owner"].patch(f"/api/w/{self.ws}/members/{self.ids['editor']}", json={"role": "editor"}, headers=ORIGIN)
        self.comes(aid, hour(3))
        self.tick()
        run = self.last(aid)
        self.until(lambda: self.last(aid)["status"] == "done")
        self.assertEqual((run["started_by"], self.asked()), (self.ids["editor"], 1))

    def test_a_run_that_is_under_way_goes_no_further_when_its_owner_is_disabled(self) -> None:
        aid = self.agent()

        def disabled_while_the_model_thinks(request: httpx.Request) -> httpx.Response:
            self.db.execute("UPDATE users SET disabled = 1 WHERE id = ?", (self.ids["editor"],))
            return self.h.llm.handle(request)
        self.h.llm.script = [[SUM], "It adds up to 1,500.00."]
        self.h.router.add("POST", MODEL, disabled_while_the_model_thinks)
        self.comes(aid, hour())
        self.tick()
        self.until(lambda: self.last(aid)["status"] not in ("running", "waiting"))
        run = self.last(aid)
        self.assertEqual((run["status"], run["reason"], run["error"]),
                         ("stopped", "owner_cannot_act", schedule.WORDS["owner_cannot_act"]))
        # what the model asked for after that was not called, and the model was not asked again
        self.assertEqual((self.tools_run(), self.asked()), ([], 1))
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'tool.run'"), 0)
        self.assertEqual(self.told("editor"), [])                     # stopped is not failed: nobody is told it failed

    def test_a_result_is_not_delivered_for_an_owner_who_was_disabled_while_it_was_being_written(self) -> None:
        aid = self.agent(output={"recipients": "everyone"}, review={"before_delivery": False})

        def disabled_while_the_model_writes(request: httpx.Request) -> httpx.Response:
            self.db.execute("UPDATE users SET disabled = 1 WHERE id = ?", (self.ids["editor"],))
            return self.h.llm.handle(request)
        self.h.llm.script = ["452,222.54 is overdue."]
        self.h.router.add("POST", MODEL, disabled_while_the_model_writes)
        self.comes(aid, hour())
        self.tick()
        self.until(lambda: self.last(aid)["status"] not in ("running", "waiting"))
        run = self.last(aid)
        # the answer was written; the step that would tell everybody was never taken
        self.assertEqual((run["status"], run["reason"], run["error"]),
                         ("stopped", "owner_cannot_act", schedule.WORDS["owner_cannot_act"]))
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM notifications WHERE title LIKE 'Overdue invoices: %'"), 0)
        self.assertEqual(self.asked(), 1)

    def test_a_member_who_is_made_a_viewer_or_removed_takes_what_their_agents_have_under_way(self) -> None:
        # one run waits for somebody to read its result; its owner is made a viewer
        waits = self.agent(output={"recipients": "everyone"})
        self.h.llm.script = ["452,222.54 is overdue."]
        first = self.call("editor", "POST", f"/agents/{waits}/run", 200)["run_id"]
        self.until(lambda: self.last(waits)["status"] == "waiting_approval")
        asked = self.db.one("SELECT * FROM approvals WHERE status = 'pending'") or {}
        self.clients["owner"].patch(f"/api/w/{self.ws}/members/{self.ids['editor']}", json={"role": "viewer"}, headers=ORIGIN)
        self.assertEqual(self.shape(waits), [("stopped", "owner_cannot_act")])
        self.assertEqual(self.db.scalar("SELECT status FROM approvals WHERE id = ?", (asked["id"],)), "expired")
        self.assertEqual(self.call("admin", "POST", f"/approvals/{asked['id']}/decide", 409, json={"approve": True})["error"],
                         "approval_decided")
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM notifications WHERE title LIKE 'Overdue invoices: %'"), 0)
        self.assertEqual(self.db.scalar("SELECT status FROM workflow_runs WHERE id = ?", (first,)), "stopped")
        # another is working when its owner is taken out of the workspace: it is cut off there and then
        works = self.agent("second")
        self.a_model_that_never_answers()
        self.call("second", "POST", f"/agents/{works}/run", 200)
        self.until(lambda: self.last(works)["status"] == "waiting" and self.asked() == 2)
        self.clients["owner"].delete(f"/api/w/{self.ws}/members/{self.ids['second']}", headers=ORIGIN)
        self.assertEqual(self.shape(works), [("stopped", "owner_cannot_act")])
        self.until(lambda: not [t for t in self.h.engine.agent.tasks.values() if not t.done()])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM agent_runs WHERE status IN ('running', 'waiting_approval')"), 0)
        # and a try of theirs that was waiting for its time is not made
        self.assertEqual(self.h.engine.studio.owner_gone(self.ws, self.ids["second"]), 0)       # nothing is left to stop

    def test_a_revoked_permission_stops_a_sensitive_step(self) -> None:
        said = {"member": "second@alpha.test", "message": "1,500.00 is overdue."}
        # 1. an admin switches the ability off for the workspace's agents while the run waits for a person to
        #    approve a call of it. The approval is given; the call is not made.
        aid = self.agent(abilities=["calc_arithmetic", "message_colleague"])
        self.h.llm.script = [[("message_colleague", said)], "I could not tell them."]
        self.comes(aid, hour())
        self.tick()
        self.until(lambda: self.last(aid)["status"] == "waiting_approval")
        asked = self.db.one("SELECT * FROM approvals WHERE status = 'pending'") or {}
        self.assertEqual((asked["tool"], asked["requested_by"]), ("message_colleague", self.ids["editor"]))
        self.call("admin", "PUT", "/agent-abilities/message_colleague", 200, json={"enabled": False})
        self.call("admin", "POST", f"/approvals/{asked['id']}/decide", 200, json={"approve": True})
        self.until(lambda: self.last(aid)["status"] == "done")
        self.assertEqual(self.tools_run(), [("message_colleague", "error")])
        self.assertEqual(self.told("second"), [n for n in self.told("second") if not n.startswith("From ")])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'tool.run' AND target = 'message_colleague'"), 0)
        self.assertEqual(self.db.scalar("SELECT status FROM approvals WHERE id = ?", (asked["id"],)), "approved")   # given, never used
        self.call("admin", "PUT", "/agent-abilities/message_colleague", 200, json={"enabled": True})
        # 2. the agent is paused while its result waits to be read. The reader approves; nothing is delivered.
        reviewed = self.agent(name="Second", output={"recipients": "everyone"})
        self.h.llm.script = ["452,222.54 is overdue."]
        self.comes(reviewed, hour())
        self.tick()
        self.until(lambda: self.last(reviewed)["status"] == "waiting_approval")
        review = self.db.one("SELECT * FROM approvals WHERE status = 'pending'") or {}
        self.call("editor", "POST", f"/agents/{reviewed}/pause", 200)
        self.call("admin", "POST", f"/approvals/{review['id']}/decide", 200, json={"approve": True})
        self.assertEqual(self.shape(reviewed), [("stopped", "not_active")])
        self.assertEqual(self.db.scalar("SELECT status FROM approvals WHERE id = ?", (review["id"],)), "expired")
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM notifications WHERE title LIKE 'Second: %'"), 0)
        # 3. the owner loses the role the call needs between asking and the decision: the decision cannot be made
        third = self.agent(name="Third", abilities=["calc_arithmetic", "message_colleague"])
        self.h.llm.script = [[("message_colleague", said)]]
        self.comes(third, hour())
        self.tick()
        self.until(lambda: self.last(third)["status"] == "waiting_approval")
        pending = self.db.one("SELECT * FROM approvals WHERE status = 'pending'") or {}
        self.clients["owner"].patch(f"/api/w/{self.ws}/members/{self.ids['editor']}", json={"role": "viewer"}, headers=ORIGIN)
        self.assertEqual(self.call("admin", "POST", f"/approvals/{pending['id']}/decide", 409, json={"approve": True})["error"],
                         "approval_decided")
        self.assertEqual(self.shape(third), [("stopped", "owner_cannot_act")])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM notifications WHERE title LIKE 'From %'"), 0)
        self.assertEqual(self.asked(), 4)                         # no run was given another word from the model

    def test_who_may_stop_a_run(self) -> None:
        aid = self.agent()
        self.a_model_that_never_answers()
        run_id = self.call("editor", "POST", f"/agents/{aid}/run", 200)["run_id"]
        self.until(lambda: self.last(aid)["status"] == "waiting" and self.asked() == 1)
        self.assertEqual({who: self.call(who, "GET", f"/agents/{aid}", 200)["can"]["stop"] for who in self.clients},
                         {"owner": True, "admin": True, "editor": True, "second": False, "viewer": False})
        self.assertEqual(self.call("second", "POST", f"/agents/{aid}/runs/{run_id}/stop", 403)["error"], "not_agent_owner")
        self.call("viewer", "POST", f"/agents/{aid}/runs/{run_id}/stop", 403)
        self.assertEqual(self.last(aid)["status"], "waiting")
        # a run is stopped through its own agent: through another agent of the same person it is not found
        other = self.agent(name="Second")
        self.assertEqual(self.call("editor", "POST", f"/agents/{other}/runs/{run_id}/stop", 404)["error"], "not_found")
        self.assertEqual(self.call("editor", "POST", f"/agents/{aid}/tests/{run_id}/stop", 404)["error"], "not_found")
        self.assertEqual(self.last(aid)["status"], "waiting")
        # an agent of another workspace's is not found, whoever asks
        elsewhere = self.clients["owner"].post("/api/workspaces", json={"name": "Beta Ltd", "base_currency": "SAR"}, headers=ORIGIN).json()["id"]
        r = self.clients["owner"].post(f"/api/w/{elsewhere}/agents/{aid}/runs/{run_id}/stop", headers=ORIGIN)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.last(aid)["status"], "waiting")
        # an admin stops it, and its owner is told who did
        self.assertEqual(self.call("admin", "POST", f"/agents/{aid}/runs/{run_id}/stop", 200), {"id": run_id, "status": "stopped"})
        self.assertEqual(self.told("editor"), ["Admin stopped a run of agent 'Overdue invoices'."])
        stopped = self.db.one("SELECT user_id, detail FROM audit_log WHERE action = 'agent.run.stop'") or {}
        self.assertEqual((stopped["user_id"], json.loads(stopped["detail"])), (self.ids["admin"], {"run_id": run_id, "was": "waiting", "mode": "real"}))
        # everybody sees that it was stopped and why; only those who oversee it read the words
        for who in ("second", "viewer"):
            seen = self.call(who, "GET", f"/agents/{aid}/runs/{run_id}", 200)
            self.assertEqual((seen["status"], seen["reason"], seen["error"], seen["result_hidden"]), ("stopped", "cancelled", None, True))
        self.assertEqual(self.call("editor", "GET", f"/agents/{aid}/runs/{run_id}", 200)["error"], schedule.WORDS["cancelled"])

    def test_nothing_here_needs_anybody_to_be_signed_in(self) -> None:
        aid = self.agent(abilities=["calc_arithmetic", "search_workspace"])
        cookies = [v for c in self.clients.values() for v in c.cookies.values() if len(v) >= 16]
        self.assertTrue(cookies)
        # everybody signs out, and every session the server ever had is gone
        for c in self.clients.values():
            c.post("/api/auth/logout", headers=ORIGIN)
        self.db.execute("DELETE FROM sessions")
        self.assertEqual(self.clients["editor"].get(f"/api/w/{self.ws}/agents", headers=ORIGIN).status_code, 401)
        self.h.llm.script = [[SUM], "What is overdue adds up to 1,500.00."]
        self.comes(aid, hour())
        self.tick()
        self.until(lambda: self.last(aid)["status"] == "done")
        run = self.last(aid)
        # it ran as its owner, read from the agent's own row, with that person's membership as it is now
        self.assertEqual(run["started_by"], self.ids["editor"])
        self.assertEqual(self.db.scalar("SELECT user_id FROM agent_runs"), self.ids["editor"])
        thread = self.db.one("SELECT created_by, visibility FROM threads") or {}
        self.assertEqual((thread["created_by"], thread["visibility"]), (self.ids["editor"], "private"))
        self.assertEqual(self.tools_run(), [("calc_arithmetic", "ok")])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM sessions"), 0)
        # and nothing that was kept for the run holds anything a browser was given
        kept = json.dumps([self.db.all("SELECT * FROM workflow_runs"), self.db.all("SELECT * FROM agent_runs"),
                           self.db.all("SELECT * FROM workflows"), self.db.all("SELECT * FROM agents"),
                           self.db.all("SELECT * FROM agent_versions")], default=str)
        for value in cookies:
            self.assertNotIn(value, kept)


if __name__ == "__main__":
    unittest.main()
