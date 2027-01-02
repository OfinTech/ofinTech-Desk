"""The monthly budget for model calls: what counts, when people are warned, and what the limit stops.

The model is a script whose every answer uses 120 tokens (``FakeLLM``). Every rate, person and figure is invented.
"""

from __future__ import annotations

import asyncio
import datetime
import json
import time
import unittest
from typing import Any
from unittest import mock

from desk_engine import token_budget
from desk_engine.db import now
from desk_engine.studio import schedule

from . import test_agent_studio_teams as teams_tests
from . import test_agent_studio_timetable as timetable_tests
from . import test_channels as channel_tests
from .helpers import Harness

ASK = {"id": "ask", "name": "Ask", "type": "agent", "prompt": "Review the receivables."}
TELL = {"id": "tell", "name": "Tell", "type": "notify", "message": "Close starts tomorrow"}


def at(*when: int) -> float:
    return datetime.datetime(*when, tzinfo=datetime.UTC).timestamp()       # type: ignore[arg-type, misc]


def used(ws: str, inp: int, out: int = 0, *, model: str = "big", when: float | None = None) -> dict[str, Any]:
    return {"workspace_id": ws, "provider_id": None, "model": model, "input_tokens": inp, "output_tokens": out,
            "cache_read": 0, "cache_write": 0, "source": "test", "created_at": now() if when is None else when}


class TheMonth(unittest.TestCase):
    def test_it_is_the_workspaces_calendar_month(self) -> None:
        riyadh = {"timezone": "Asia/Riyadh"}                       # three hours ahead of UTC
        since, until, following = token_budget.month(riyadh, at(2027, 1, 31, 20, 59, 59))
        self.assertEqual((since, until), (at(2026, 12, 31, 21), at(2027, 1, 31, 21)))
        self.assertEqual(following.isoformat(), "2027-02-01")
        # a second later February has begun there, while it is still January in UTC
        self.assertEqual(token_budget.month(riyadh, at(2027, 1, 31, 21))[:2], (at(2027, 1, 31, 21), at(2027, 2, 28, 21)))

    def test_the_year_ends_and_the_clocks_change(self) -> None:
        since, until, following = token_budget.month({"timezone": "UTC"}, at(2026, 12, 31, 23, 59))
        self.assertEqual((since, until, following.isoformat()), (at(2026, 12, 1), at(2027, 1, 1), "2027-01-01"))
        # London's March begins in winter time and ends in summer time
        self.assertEqual(token_budget.month({"timezone": "Europe/London"}, at(2027, 3, 15))[:2],
                         (at(2027, 3, 1), at(2027, 3, 31, 23)))
        # a zone nobody knows is read as UTC, as the scheduler reads it
        self.assertEqual(token_budget.month({"timezone": "Nowhere/Else"}, at(2027, 3, 15))[0], at(2027, 3, 1))


class Case(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)
        self.ws = self.h.setup_workspace()
        self.db = self.h.engine.db

    def api(self, method: str, path: str, expect: int = 200, **kw: Any) -> Any:
        return self.h.api(method, f"/api/w/{self.ws}{path}", expect=expect, **kw)

    def budget(self, amount: float, expect: int = 200, **kw: Any) -> Any:
        return self.api("PUT", "/token-budget", expect, json={"unit": "tokens", "amount": amount} | kw)

    def state(self) -> Any:
        return self.api("GET", "/token-budget")["budget"]

    def spend(self, inp: int, out: int = 0, *, times: int = 1, **kw: Any) -> None:
        for _ in range(times):
            self.db.insert("usage", used(self.ws, inp, out, **kw))

    def rate(self, inp: float, out: float, currency: str = "USD", model: str = "big") -> str:
        return self.api("POST", "/prices", json={"model": model, "currency": currency, "input_per_m": inp,
                                                 "output_per_m": out, "effective_from": "2020-01-01"})["id"]

    def notes(self) -> list[str]:
        return [n["title"] for n in self.db.all("SELECT title FROM notifications WHERE kind = 'budget' ORDER BY rowid")]

    def workflow(self, *steps: dict[str, Any], trigger: dict[str, Any] | None = None) -> str:
        return self.api("POST", "/workflows", json={"name": "Weekly check", "enabled": True, "definition": {
            "trigger": trigger or {"type": "manual"}, "steps": list(steps)}})["id"]

    def runs(self) -> int:
        return self.db.scalar("SELECT COUNT(*) FROM workflow_runs")


class WhatCounts(Case):
    def test_no_budget_stops_nothing(self) -> None:
        self.spend(10**9)
        self.assertIsNone(self.state())
        token_budget.check(self.h.engine, self.db.one("SELECT * FROM workspaces"))

    def test_tokens_of_this_month_and_where_each_level_begins(self) -> None:
        self.budget(1000, warn_percent=80)
        since = self.state()["since"]
        self.spend(5000, when=since - 1)                           # last month's
        self.spend(700, 99, when=since)                            # this month's first moment
        self.assertEqual([self.state()[k] for k in ("used", "percent", "level")], [799, 79, "ok"])
        self.spend(0, 1)
        self.assertEqual([self.state()[k] for k in ("used", "percent", "level")], [800, 80, "warning"])
        self.spend(199)
        self.assertEqual([self.state()[k] for k in ("used", "percent", "level")], [999, 99, "warning"])
        self.spend(1)
        self.assertEqual([self.state()[k] for k in ("used", "percent", "level")], [1000, 100, "reached"])

    def test_money_is_counted_at_the_workspaces_own_rates(self) -> None:
        """A workflow every five minutes, 200,000 tokens in and 10,000 out at 3 and 15 a million: 0.75 a run."""
        self.rate(3, 15)
        self.budget(100, unit="money", currency="usd")
        self.spend(200_000, 10_000, times=133)
        self.assertEqual([self.state()[k] for k in ("currency", "used", "level")], ["USD", 99.75, "warning"])
        self.spend(200_000, 10_000)
        self.assertEqual([self.state()[k] for k in ("used", "percent", "level")], [100.5, 100, "reached"])

    def test_correcting_a_rate_corrects_what_was_used(self) -> None:
        rate = self.rate(30, 0)                                    # typed ten times too high
        self.budget(10, unit="money", currency="USD")
        self.spend(1_000_000)
        self.assertEqual((self.state()["used"], self.state()["level"]), (30, "reached"))
        self.api("PATCH", f"/prices/{rate}", json={"input_per_m": 3})
        self.assertEqual((self.state()["used"], self.state()["level"]), (3, "ok"))

    def test_what_a_budget_in_money_cannot_count_is_said_beside_it(self) -> None:
        self.rate(3, 15)
        self.rate(8, 8, "EUR", model="other")
        self.budget(100, unit="money", currency="USD")
        self.spend(1_000_000)
        self.spend(1_000_000, model="other")
        self.spend(500, 20, model="nobody-priced-this", times=2)
        state = self.state()
        self.assertEqual((state["used"], state["other_currencies"]), (3, {"EUR": 8}))
        self.assertEqual(state["unpriced"], {"calls": 2, "input_tokens": 1000, "output_tokens": 40})


class SettingIt(Case):
    def test_setting_changing_and_removing_it_is_in_the_audit_log(self) -> None:
        self.rate(3, 15)
        self.budget(5000)
        self.budget(5000)                                          # nothing changed, so nothing is written
        self.budget(20, unit="money", currency="USD", warn_percent=50)
        self.api("DELETE", "/token-budget")
        self.assertIsNone(self.state())
        self.api("DELETE", "/token-budget", 404)
        rows = self.db.all("SELECT action, user_id, detail FROM audit_log WHERE action LIKE 'token_budget.%' ORDER BY id")
        tokens = {"unit": "tokens", "amount": 5000, "currency": None, "warn_percent": 80}
        money = {"unit": "money", "amount": 20, "currency": "USD", "warn_percent": 50}
        self.assertEqual([(r["action"], json.loads(r["detail"])) for r in rows],
                         [("token_budget.set", tokens), ("token_budget.change", {"was": tokens, "now": money}),
                          ("token_budget.remove", money)])
        self.assertTrue(all(r["user_id"] for r in rows))

    def test_what_is_refused(self) -> None:
        for wrong in ({"amount": 0}, {"amount": -5}, {"warn_percent": 0}, {"warn_percent": 100}, {"unit": "hours"}):
            self.api("PUT", "/token-budget", 422, json={"unit": "tokens", "amount": 100} | wrong)
        self.assertEqual(self.budget(10.5, 422)["error"], "bad_amount")
        self.assertEqual(self.budget(10, 422, unit="money")["error"], "no_currency")
        # a currency without a rate would never fill up, so it would never stop anything
        self.assertEqual(self.budget(10, 422, unit="money", currency="USD")["error"], "no_rate")
        self.assertIsNone(self.state())

    def test_members_read_how_far_it_is_and_admins_the_amounts(self) -> None:
        self.budget(1000)
        self.spend(900)
        for role, sees in (("owner", True), ("admin", True), ("editor", False), ("viewer", False)):
            self.db.execute("UPDATE members SET role = ?", (role,))
            state = self.state()
            self.assertEqual((state["level"], state["percent"]), ("warning", 90))
            self.assertEqual("amount" in state and "used" in state, sees, role)
        self.assertEqual(set(state), {"level", "percent", "warn_percent", "resets_on"})
        self.budget(5000, 403)
        self.api("DELETE", "/token-budget", 403)


class AtTheLimit(Case):
    def test_a_conversation_is_refused_before_anything_is_written(self) -> None:
        self.budget(100)
        t = self.api("POST", "/threads", json={})["id"]
        self.api("POST", f"/threads/{t}/messages", json={"text": "What is overdue?"})
        self.h.wait_run(t)                                         # started under the limit, so it is answered
        self.assertEqual(self.state()["used"], 120)
        said = self.api("POST", f"/threads/{t}/messages", 409, json={"text": "And now?"})
        self.assertEqual(said["error"], "budget_reached")
        self.assertIn(f"until {self.state()['resets_on']}", said["message"])
        self.assertIn("An admin of the workspace can raise it", said["message"])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM messages WHERE role = 'user'"), 1)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM agent_runs"), 1)
        self.budget(1000)                                          # raised: it goes on at once
        self.api("POST", f"/threads/{t}/messages", json={"text": "And now?"})
        self.h.wait_run(t)

    def test_a_run_under_way_finishes_and_the_next_does_not_start(self) -> None:
        self.budget(100)
        wf = self.workflow(ASK, ASK | {"id": "again", "name": "Ask again"})
        run = self.h.wait_workflow(self.api("POST", f"/workflows/{wf}/run", json={})["run_id"])
        self.assertEqual(run["status"], "done", run)               # its second step began above the limit
        self.assertEqual((len(self.h.llm.calls), self.state()["used"]), (2, 240))
        self.assertEqual(self.api("POST", f"/workflows/{wf}/run", 409, json={})["error"], "budget_reached")
        self.assertEqual(self.runs(), 1)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'workflow.run'"), 1)

    def test_a_workflow_that_asks_no_model_goes_on(self) -> None:
        self.budget(100)
        self.spend(100)
        run = self.h.wait_workflow(self.api("POST", f"/workflows/{self.workflow(TELL)}/run", json={})["run_id"])
        self.assertEqual(run["status"], "done")

    def test_a_scheduled_workflow_does_not_start_and_people_are_told_once(self) -> None:
        self.budget(100)
        wf = self.workflow(ASK, trigger={"type": "schedule", "cron": "0 0 1 1 *"})

        def comes() -> None:
            self.db.execute("UPDATE workflows SET next_run_at = 1 WHERE id = ?", (wf,))
            self.h.client.portal.call(self.h.engine.workflows.tick)
        self.spend(85)
        comes()
        self.assertEqual(self.runs(), 1)
        self.h.wait_workflow(self.db.scalar("SELECT id FROM workflow_runs"))
        for _ in range(3):
            comes()
        self.assertEqual(self.runs(), 1)
        self.assertGreater(self.db.scalar("SELECT next_run_at FROM workflows WHERE id = ?", (wf,)), time.time())
        warned, stopped = self.notes()
        self.assertTrue(warned.startswith("85% of this month's budget"), warned)
        self.assertIn("is used up", stopped)
        # a budget that was changed is a new one to be told about
        self.budget(150)
        comes()
        self.assertEqual(len(self.notes()), 3)

    async def without_the_scheduler(self) -> None:
        for task in self.h.engine._background:
            task.cancel()
        await asyncio.gather(*self.h.engine._background, return_exceptions=True)

    def test_mail_waits_for_the_budget_and_is_not_lost(self) -> None:
        wf = self.workflow(ASK, trigger={"type": "email", "query": "from:bank.test"})
        asked: list[str] = []

        class Mailbox:
            def __init__(self, *_: Any) -> None:
                pass

            async def search(self, query: str, _most: int) -> list[dict[str, Any]]:
                asked.append(query)
                return [{"id": "m1", "from": "bank.test", "subject": "Statement", "snippet": "Attached", "attachments": []}]
        self.budget(100)
        self.spend(100)
        self.h.client.portal.call(self.without_the_scheduler)   # its own first look at the mail sets the cursor too
        with mock.patch("desk_engine.connectors.google.GoogleClient", Mailbox), \
                mock.patch("desk_engine.connectors.oauth.get_connection", return_value={}):
            self.h.engine.workflows._set(f"wf_email_cursor:{wf}", 1000)
            self.h.client.portal.call(self.h.engine.workflows.poll_email)
            self.assertEqual(self.runs(), 0)
            self.budget(5000)
            self.h.client.portal.call(self.h.engine.workflows.poll_email)
        self.assertEqual(asked[-2:], ["(from:bank.test) after:1000"] * 2)   # asked for from the same moment again
        self.assertEqual(self.runs(), 1)
        self.h.wait_workflow(self.db.scalar("SELECT id FROM workflow_runs"))


class AnAgentsTimetable(timetable_tests.Case):
    def setUp(self) -> None:
        super().setUp()
        self.h.api("PUT", f"/api/w/{self.ws}/token-budget", json={"unit": "tokens", "amount": 100})

    def test_its_runs_count_and_a_time_at_the_limit_is_passed_over(self) -> None:
        aid = self.agent()
        self.comes(aid, timetable_tests.hour(1))
        self.tick()
        self.ends(self.rows(aid)[0]["id"], "done")
        self.comes(aid, timetable_tests.hour())
        self.tick()
        self.assertEqual(self.shape(aid), [("done", None, 1), ("skipped", "budget_reached", 1)])
        self.assertIn("An admin of the workspace can raise it", self.rows(aid)[1]["error"])
        self.assertEqual(self.by_hand(aid, 409)["error"], "budget_reached")
        refused = self.h.api("POST", f"/api/w/{self.ws}/agents/{aid}/tests", json={"data": "sample"}, expect=409)
        self.assertEqual(refused["error"], "budget_reached")

    def test_a_run_that_waits_for_a_person_is_not_ended_for_one_that_cannot_start(self) -> None:
        aid = self.agent(output={"recipients": "everyone"})
        self.comes(aid, timetable_tests.hour(1))
        self.tick()
        first = self.rows(aid)[0]["id"]
        self.until(lambda: self.status(first) == "waiting_approval")
        self.comes(aid, timetable_tests.hour())
        self.tick()
        self.assertEqual([r["status"] for r in self.rows(aid)], ["waiting_approval", "skipped"])
        (asked,) = self.approvals("pending")
        self.decide(asked["id"])
        self.assertEqual(self.ends(first)["status"], "done")

    def test_a_try_that_was_waiting_is_dropped_with_the_reason(self) -> None:
        self.a_model_that_fails()
        aid = self.agent()
        self.comes(aid, timetable_tests.hour())
        self.tick()
        self.until(lambda: len(self.rows(aid)) == 2)
        self.the_model_answers_again()
        self.db.insert("usage", used(self.ws, 100))
        self.db.execute("UPDATE workflow_runs SET start_after = 1 WHERE status = ?", (schedule.SCHEDULED,))
        self.tick()
        self.assertEqual(self.shape(aid)[1][:2], ("skipped", "budget_reached"))


class ATeamsPlan(teams_tests.Plans):
    def test_every_step_of_a_plan_under_way_runs(self) -> None:
        self.call("admin", "PUT", "/token-budget", 200, json={"unit": "tokens", "amount": 100})
        first, second = self.member("first"), self.member("second")
        tid = self.team([teams_tests.step("one", first), teams_tests.step("two", second, needs=["one"])])
        run = self.start(tid)
        self.ended(run, "done")
        self.assertEqual([c["status"] for c in self.children(run)], ["done", "done"])
        self.assertEqual(self.call("editor", "POST", f"/agents/{tid}/run", 409)["error"], "budget_reached")


class AMessagingChannel(channel_tests.TelegramChannel):
    test_link_and_chat = None                                      # type: ignore[assignment]

    def test_a_chat_is_told_why_nothing_started(self) -> None:
        h, ws = self.h, self.ws
        cid = h.api("POST", f"/api/w/{ws}/connections/telegram", json={"bot_token": channel_tests.BOT})["id"]
        code = h.api("POST", f"/api/w/{ws}/connections/{cid}/pair")["code"]
        self.deliver(42, f"/start {code}")
        self.wait_sent(1)
        h.api("POST", f"/api/w/{ws}/workflows", json={"name": "Cash", "enabled": True, "definition": {
            "trigger": {"type": "channel_command", "keyword": "cash"}, "steps": [ASK]}})
        h.api("PUT", f"/api/w/{ws}/token-budget", json={"unit": "tokens", "amount": 1})
        h.engine.db.insert("usage", used(ws, 1))
        for n, text in enumerate(("/cash", "What is overdue?"), 2):
            self.deliver(42, text)
            self.wait_sent(n)
            self.assertIn("An admin of the workspace can raise it", self.sent[-1]["text"])
        self.assertEqual(h.llm.calls, [])
