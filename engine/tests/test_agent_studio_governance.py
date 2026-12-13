"""Agent Studio: what a workspace decides for all of its agents, and the stops
(``desk_engine/studio/governance.py``; docs/agent-studio/05-permissions-and-governance.md, "Governance").

The plan's two lines for this step, each with its own class below: **a stop blocks pending runs** (``TheStop``,
and ``ATeamToo`` for a plan of steps) and **an agent cannot change its own permissions** (``NotByTheAgent``).
Around them: who makes a stop and who lifts it, the operator's stop that no route lifts, a second person for a
version and for what an agent asks approval for (``ASecondPerson``), and what an agent may do as things stand,
with its history (``WhatItMayDoNow``).

The people are those of ``test_agent_studio_approvals``: the workspace's owner Olive, the editor whose agents these
are, a second editor, an admin and a viewer, on a Team Server. The model is a script. Every person, company and
figure is invented.
"""

from __future__ import annotations

import asyncio
import json
import math
import time
import unittest
from typing import Any
from unittest import mock

import httpx2 as httpx

from desk_engine.agent.harness import MAX_STEPS
from desk_engine.studio import activity, governance, review, schedule
from desk_engine.studio.abilities import ability_tools

from .test_agent_studio_approvals import MODEL, ORIGIN, RESULT, SUM, TELL, Team, cfg
from .test_agent_studio_teams import Plans, step

HOURLY = {"type": "schedule", "cron": "0 * * * *"}
ALONE = {"output": {"recipients": "me"}}                      # a result nobody reads first: the run ends by itself
STOPPED = schedule.WORDS["workspace_stopped"]
# everything that says what an agent of a workspace may do, as the database keeps it
PERMISSIONS = ("agents", "agent_versions", "agent_ability_settings", "agent_governance", "members", "skill_settings")


def hour(ago: int = 0) -> float:
    """The top of the hour ``ago`` hours back: a time of an hourly timetable that has already come."""
    return math.floor(time.time() / 3600) * 3600 - ago * 3600


class Stops:
    """What these tests do to a workspace's agents, for the people of ``Team`` and of ``Plans`` alike."""

    def stop(self, who: str = "admin", expect: int = 200, note: str = "") -> Any:
        return self.call(who, "POST", "/agent-stop", expect, json={"note": note})

    def lift(self, who: str = "admin", expect: int = 200) -> Any:
        return self.call(who, "DELETE", "/agent-stop", expect)

    def stopped_behind_the_engines_back(self) -> None:
        """The workspace's stop as it is kept, written without the act of stopping: what a run meets when a stop
        was made a moment after the run was asked about it."""
        self.db.execute("INSERT INTO agent_governance (workspace_id, stopped, stopped_by, stopped_at, updated_at) "
                        "VALUES (?, 1, ?, ?, ?) ON CONFLICT(workspace_id) DO UPDATE SET stopped = 1, stopped_by = "
                        "excluded.stopped_by, stopped_at = excluded.stopped_at",
                        (self.ws, self.ids["admin"], time.time(), time.time()))

    def operator_stops(self, on: bool = True) -> None:
        """The server's operator sets or clears the stop: a setting read when the server starts, set here as it
        is then."""
        object.__setattr__(self.engine.settings, "agents_stopped", on)
        self.addCleanup(object.__setattr__, self.engine.settings, "agents_stopped", False)

    def comes(self, aid: str, at: float) -> None:
        """A time of the agent's timetable has come, and the scheduler comes round."""
        self.db.execute("UPDATE workflows SET next_run_at = ? WHERE agent_id = ?", (at, aid))
        self.tick()

    def runs(self, aid: str) -> list[tuple[str, str | None]]:
        return [(r["status"], r["reason"]) for r in self.db.all(
            "SELECT status, reason FROM workflow_runs WHERE agent_id = ? AND mode = 'real' ORDER BY rowid", (aid,))]

    def refused(self, who: str, method: str, path: str, status: int, code: str, **kw: Any) -> dict[str, Any]:
        r = self.clients[who].request(method, f"/api/w/{self.ws}{path}", headers=ORIGIN, **kw)
        self.assertEqual((r.status_code, r.json().get("error")), (status, code), (who, method, path, r.text[:300]))
        return r.json()

    def second_person(self, on: bool = True, who: str = "admin", expect: int = 200) -> Any:
        return self.call(who, "PUT", "/agent-governance", expect, json={"second_person": on})

    def elsewhere(self) -> tuple[str, str]:
        """Another workspace of the same server, with a model of its own and an agent that is switched on."""
        owner = self.clients["owner"]
        beta = owner.post("/api/workspaces", json={"name": "Beta Ltd", "base_currency": "USD"}, headers=ORIGIN).json()["id"]
        owner.post(f"/api/w/{beta}/providers", headers=ORIGIN, json={
            "kind": "openai_compatible", "label": "Fake", "base_url": "https://llm.test/v1", "api_key": "sk-test"})
        theirs = owner.post(f"/api/w/{beta}/agents", json={"config": cfg(**ALONE)}, headers=ORIGIN).json()["id"]
        self.assertEqual(owner.post(f"/api/w/{beta}/agents/{theirs}/activate", headers=ORIGIN).status_code, 200)
        return beta, theirs

    def claim(self, tell: dict[str, Any]) -> Any:
        """The assistant takes an approval for execution, as it does at the moment it would carry the action out."""
        return self.in_the_loop(lambda: self.engine.approvals.claim(
            approval_id=tell["id"], workspace_id=self.ws, tool="message_colleague", requested_by=self.ids["editor"],
            arguments=TELL[1], executor=self.ids["editor"]))


class Governed(Stops, Team):
    pass


class TheStop(Governed):
    """The plan's line: a stop blocks pending runs."""

    def test_a_stop_blocks_pending_runs(self) -> None:
        timed = self.agent(name="Timed", schedule=HOURLY, **ALONE)
        # 1. a try that waits for its time: the model was not there when a time of the timetable came
        self.h.router.add("POST", MODEL, lambda request: httpx.Response(503, json={"error": {"message": "overloaded"}}))
        self.comes(timed, hour(2))
        self.until(lambda: [s for s, _ in self.runs(timed)] == ["failed", "scheduled"])
        self.h.router.handlers.pop()
        # 2. a result that waits for a person to read it, and 3. an action that waits for a person's approval
        reads_first = self.agent()
        waiting, asked = self.waits(reads_first)
        teller = self.agent(name="Teller", abilities=["calc_arithmetic", "message_colleague"], **ALONE)
        telling, tell = self.waits(teller, [[TELL], RESULT])
        asked_before = len(self.h.llm.calls)

        out = self.stop(note="Month-end freeze until the audit is over.")
        self.assertEqual((out["stopped"], out["stopped_by"], out["note"], out["server_stopped"]),
                         (True, "Admin", "Month-end freeze until the audit is over.", False))
        self.assertAlmostEqual(out["stopped_at"], time.time(), delta=30)
        # what was waiting is ended, with the reason, and what it had asked for is closed; the try is not made
        for run in (waiting, telling):
            row = self.row(run)
            self.assertEqual((row["status"], row["reason"], row["error"]), ("stopped", "workspace_stopped", STOPPED))
            self.assertIsNotNone(row["finished_at"])
        self.assertEqual({self.approval(asked["id"])["status"], self.approval(tell["id"])["status"]}, {"expired"})
        self.assertEqual(self.runs(timed), [("failed", None), ("skipped", "workspace_stopped")])
        # nothing was delivered and nothing was sent; a decision that comes now is refused, and so is taking the
        # approval for execution
        self.assertEqual((self.delivered(), self.messages_sent()), ([], []))
        self.decide("admin", asked["id"], expect=409)
        self.assertIsNotNone(self.claim(tell))
        self.assertEqual(self.messages_sent(), [])
        # nothing starts: by hand, as a test, or when a time of its timetable comes
        self.assertEqual(self.refused("editor", "POST", f"/agents/{timed}/run", 409, "agents_stopped")["message"], STOPPED)
        self.refused("editor", "POST", f"/agents/{timed}/tests", 409, "agents_stopped", json={"data": "sample"})
        self.comes(timed, hour(1))
        self.assertEqual(self.runs(timed)[2:], [("skipped", "workspace_stopped")])
        self.assertGreater(self.db.scalar("SELECT next_run_at FROM workflows WHERE agent_id = ?", (timed,)), time.time())
        self.assertEqual(len(self.h.llm.calls), asked_before)                        # and no model was asked
        # the agents themselves are as they were, and every member can read that they are stopped and why
        self.assertEqual({self.call("viewer", "GET", f"/agents/{a}", 200)["state"] for a in (reads_first, teller, timed)}, {"active"})
        self.assertEqual(self.call("viewer", "GET", f"/agents/{timed}", 200)["stopped"], "workspace_stopped")
        seen = self.call("viewer", "GET", "/agent-governance", 200)
        self.assertEqual((seen["stopped"], seen["note"], seen["stopped_by"], seen["can"]),
                         (True, "Month-end freeze until the audit is over.", "Admin", {"stop": False, "decide": False}))
        # it is written down with what it ended, and each owner is told once
        self.assertEqual(self.audited("agent.stop.workspace"), [
            {"by": self.ids["admin"], "target": None, "approval_id": None, "stopped": 2, "not_made": 1, "at_next_step": 0}])
        self.assertEqual([t for t in self.told("editor") if "stopped" in t],
                         ["Every agent of this workspace was stopped. Runs of your agents that were ended: 2."])
        self.assertEqual([t for t in self.told("admin") + self.told("second") if "stopped" in t], [])
        # asked twice, a stop is the same stop
        self.stop(who="owner", note="Again")
        again = self.call("admin", "GET", "/agent-governance", 200)
        self.assertEqual((again["note"], again["stopped_by"], len(self.audited("agent.stop.workspace"))),
                         ("Month-end freeze until the audit is over.", "Admin", 1))

        # lifted: nothing that was ended starts again, the times that came are not made up for, and the next runs
        lifted = self.lift()
        self.assertEqual((lifted["stopped"], lifted["note"], lifted["stopped_by"], lifted["stopped_at"]), (False, "", None, None))
        self.assertEqual(self.audited("agent.stop.lifted"), [
            {"by": self.ids["admin"], "target": None, "approval_id": None, "server_stopped": False}])
        kept = self.db.one("SELECT stopped_by, stopped_at, stop_note FROM agent_governance WHERE workspace_id = ?", (self.ws,))
        self.assertEqual(kept, {"stopped_by": None, "stopped_at": None, "stop_note": ""})     # nothing of it is kept
        self.lift()                                                                  # lifting what is not there is nothing
        self.assertEqual(len(self.audited("agent.stop.lifted")), 1)
        self.tick()
        self.assertEqual((self.status(waiting), self.status(telling), len(self.runs(timed))), ("stopped", "stopped", 3))
        self.assertEqual(len(self.h.llm.calls), asked_before)
        self.assertIsNone(self.call("viewer", "GET", f"/agents/{timed}", 200)["stopped"])
        self.h.llm.script = [RESULT]
        self.comes(timed, hour())
        self.until(lambda: self.runs(timed)[3:] == [("done", None)])

    def test_what_is_in_the_middle_of_a_step_goes_no_further_than_the_step(self) -> None:
        aid = self.agent(**ALONE)

        def stopped_while_the_model_thinks(request: httpx.Request) -> httpx.Response:
            self.stopped_behind_the_engines_back()
            return self.h.llm.handle(request)
        self.h.llm.script = [[SUM], "It adds up to 1,500.00."]
        self.h.router.add("POST", MODEL, stopped_while_the_model_thinks)
        run = self.start(aid)
        row = self.ended(run)
        self.assertEqual((row["status"], row["reason"], row["error"]), ("stopped", "workspace_stopped", STOPPED))
        # what the model asked for after that was not called, the model was not asked again, and nothing was delivered
        self.assertEqual(len(self.h.llm.calls), 1)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'tool.run'"), 0)
        self.assertEqual(self.delivered(), [])

    def test_a_turn_of_the_assistant_that_is_under_way_is_cut_and_a_test_with_it(self) -> None:
        aid = self.agent(**ALONE)

        async def never(request: httpx.Request) -> httpx.Response:
            await asyncio.Event().wait()
            raise AssertionError("unreachable")
        self.h.router.add("POST", MODEL, never)
        run = self.start(aid)
        test = self.call("editor", "POST", f"/agents/{aid}/tests", 200, json={"data": "sample"})["run_id"]
        self.until(lambda: len(self.h.router.find(MODEL, "POST")) == 2)              # both are with the model
        self.stop()
        for one in (run, test):
            row = self.ended(one)
            self.assertEqual((row["status"], row["reason"]), ("stopped", "workspace_stopped"))
        self.assertEqual(self.audited("agent.stop.workspace")[0] | {"by": None},
                         {"by": None, "target": None, "approval_id": None, "stopped": 2, "not_made": 0, "at_next_step": 0})
        # its owner is told of the run, and a test tells nobody anything
        self.assertEqual([t for t in self.told("editor") if "stopped" in t],
                         ["Every agent of this workspace was stopped. Runs of your agents that were ended: 1."])
        self.assertEqual(self.delivered(), [])

    def test_a_stop_that_comes_after_the_decision_is_met_before_anything_leaves(self) -> None:
        aid = self.agent()                                                           # its result is read first
        run, asked = self.waits(aid)
        decided = review.before_decision

        def and_then_a_stop(*args: Any) -> None:
            decided(*args)                                                           # the decision passes every check
            self.stopped_behind_the_engines_back()                                   # and the stop is made a moment later
        with mock.patch.object(review, "before_decision", and_then_a_stop):
            self.decide("admin", asked["id"])
        row = self.ended(run)
        self.assertEqual((row["status"], row["reason"]), ("stopped", "workspace_stopped"))
        self.assertEqual((self.approval(asked["id"])["status"], self.delivered()), ("expired", []))
        # and an action that was approved before a stop is not carried out after it
        self.lift()
        teller = self.agent(name="Teller", abilities=["calc_arithmetic", "message_colleague"], **ALONE)
        _, tell = self.waits(teller, [[TELL], RESULT])
        self.db.execute("UPDATE approvals SET status = 'approved', decided_by = ?, decided_at = ? WHERE id = ?",
                        (self.ids["admin"], time.time(), tell["id"]))
        self.stopped_behind_the_engines_back()
        self.assertEqual((self.claim(tell), self.approval(tell["id"])["status"], self.messages_sent()), ("permission", "expired", []))

    def test_an_action_that_is_being_carried_out_is_finished_and_nothing_comes_after_it(self) -> None:
        teller = self.agent(name="Teller", abilities=["calc_arithmetic", "message_colleague"], **ALONE)
        run, tell = self.waits(teller, [[TELL], [SUM], RESULT])
        tool = ability_tools(self.engine)["message_colleague"]
        carried_out = tool.handler

        async def and_a_stop_comes_meanwhile(*args: Any) -> Any:
            # the admin's stop, made at the moment the approved message is on its way
            governance.stop(self.engine, self.ws, self.ids["admin"], "admin", "")
            return await carried_out(*args)
        asked_before = len(self.h.llm.calls)
        with mock.patch.object(tool, "handler", and_a_stop_comes_meanwhile):
            self.decide("admin", tell["id"])
            row = self.ended(run)
        # the stop found it in the one moment that is not cut in half, and left it to its next step
        self.assertEqual(self.audited("agent.stop.workspace"), [
            {"by": self.ids["admin"], "target": None, "approval_id": None, "stopped": 0, "not_made": 0, "at_next_step": 1}])
        # the message a person had approved went, once; the model was not asked what to do next, and nothing was delivered
        self.assertEqual((len(self.messages_sent()), self.approval(tell["id"])["status"]), (1, "executed"))
        self.assertEqual((row["status"], row["reason"], row["error"]), ("stopped", "workspace_stopped", STOPPED))
        self.assertEqual((len(self.h.llm.calls), self.delivered()), (asked_before, []))
        self.assertEqual([t for t in self.told("editor") if "Every agent" in t], [])     # nothing was ended by the stop itself

    def test_the_operators_stop_writes_nothing_while_what_is_under_way_is_only_in_the_middle_of_a_step(self) -> None:
        teller = self.agent(name="Teller", abilities=["calc_arithmetic", "message_colleague"], **ALONE)
        run, tell = self.waits(teller, [[TELL], RESULT])
        tool = ability_tools(self.engine)["message_colleague"]
        carried_out = tool.handler
        seen: list[int] = []

        async def and_the_scheduler_comes_round_meanwhile(*args: Any) -> Any:
            self.operator_stops()
            for _ in range(3):
                await governance.held(self.engine, time.time())
            seen.append(len(self.audited("agent.stop.server")))
            return await carried_out(*args)
        with mock.patch.object(tool, "handler", and_the_scheduler_comes_round_meanwhile):
            self.decide("admin", tell["id"])
            row = self.ended(run)
        # nothing was ended while the step was being carried out, so nothing was written; the run ends at its next step
        self.assertEqual((seen, row["reason"], len(self.messages_sent())), ([0], "server_stopped", 1))

    def test_a_try_whose_time_comes_during_a_stop_is_not_made(self) -> None:
        timed = self.agent(name="Timed", schedule=HOURLY, **ALONE)
        self.h.router.add("POST", MODEL, lambda request: httpx.Response(503, json={"error": {"message": "overloaded"}}))
        self.comes(timed, hour(1))
        self.until(lambda: [s for s, _ in self.runs(timed)] == ["failed", "scheduled"])
        self.h.router.handlers.pop()
        self.stopped_behind_the_engines_back()                                       # the try is still there
        asked_before = len(self.h.llm.calls)
        self.h.client.portal.call(self.engine.studio.tries, time.time() + 3600)
        self.assertEqual((self.runs(timed), len(self.h.llm.calls)),
                         ([("failed", None), ("skipped", "workspace_stopped")], asked_before))
        self.assertEqual([(a["reason"], a["attempt"]) for a in self.audited("agent.run.skipped")], [("workspace_stopped", 2)])

    def test_the_operators_stop_holds_every_workspace_and_no_route_lifts_it(self) -> None:
        aid = self.agent()
        beta, theirs = self.elsewhere()
        self.operator_stops()
        seen = self.call("viewer", "GET", "/agent-governance", 200)
        self.assertEqual((seen["server_stopped"], seen["stopped"]), (True, False))
        self.assertEqual(self.call("viewer", "GET", f"/agents/{aid}", 200)["stopped"], "server_stopped")
        # nothing starts, in this workspace or in another
        self.assertEqual(self.refused("editor", "POST", f"/agents/{aid}/run", 409, "agents_stopped")["message"],
                         schedule.WORDS["server_stopped"])
        r = self.clients["owner"].post(f"/api/w/{beta}/agents/{theirs}/run", headers=ORIGIN)
        self.assertEqual((r.status_code, r.json()["error"]), (409, "agents_stopped"))
        # no admin lifts it: lifting the workspace's own stop, which there is none of, changes nothing; and a stop
        # of the workspace made and lifted under it leaves it where it was
        self.lift()
        self.lift(who="owner")
        self.stop()
        self.assertTrue(self.lift()["server_stopped"])
        self.refused("editor", "POST", f"/agents/{aid}/run", 409, "agents_stopped")
        self.assertEqual(self.audited("agent.stop.lifted"), [
            {"by": self.ids["admin"], "target": None, "approval_id": None, "server_stopped": True}])
        # the operator clears it: the agents run as they did
        self.operator_stops(False)
        self.waits(aid)

    def test_the_operators_stop_reaches_what_was_under_way_when_the_server_came_up(self) -> None:
        timed = self.agent(name="Timed", schedule=HOURLY, **ALONE)
        self.h.router.add("POST", MODEL, lambda request: httpx.Response(503, json={"error": {"message": "overloaded"}}))
        self.comes(timed, hour(1))
        self.until(lambda: [s for s, _ in self.runs(timed)] == ["failed", "scheduled"])
        self.h.router.handlers.pop()
        aid = self.agent()
        waiting, asked = self.waits(aid)
        beta, theirs = self.elsewhere()
        self.operator_stops()
        # a decision that comes before the scheduler has come round is refused, and ends the run it was for
        self.refused("admin", "POST", f"/approvals/{asked['id']}/decide", 409, "agents_stopped", json={"approve": True})
        self.assertEqual((self.ended(waiting)["reason"], self.approval(asked["id"])["status"], self.delivered()),
                         ("server_stopped", "expired", []))
        again, asked = None, None
        self.operator_stops(False)
        again, asked = self.waits(aid)
        self.operator_stops()
        # the scheduler comes round: what waits is ended in every workspace that has something, and written down there
        self.tick()
        self.assertEqual((self.ended(again)["reason"], self.approval(asked["id"])["status"]), ("server_stopped", "expired"))
        self.assertEqual(self.runs(timed), [("failed", None), ("skipped", "server_stopped")])
        self.assertEqual(self.audited("agent.stop.server"), [
            {"by": None, "target": None, "approval_id": None, "stopped": 1, "not_made": 1, "at_next_step": 0}])
        self.assertEqual([t for t in self.told("editor") if "operator" in t],
                         ["The operator of this server stopped every agent. Runs of your agents that were ended: 1."])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE workspace_id = ? AND action LIKE 'agent.stop%'", (beta,)), 0)
        # it comes round again and finds nothing: nothing more is written, and nobody is told twice
        self.tick()
        self.tick()
        self.assertEqual((len(self.audited("agent.stop.server")), len([t for t in self.told("editor") if "operator" in t])), (1, 1))
        # a time of a timetable that comes is passed over with the operator's stop as the reason
        self.comes(timed, hour())
        self.assertEqual(self.runs(timed)[2:], [("skipped", "server_stopped")])

    def test_who_makes_a_stop_and_who_lifts_it_and_what_it_does_not_reach(self) -> None:
        beta, theirs = self.elsewhere()
        for who in ("viewer", "editor", "second"):
            self.refused(who, "POST", "/agent-stop", 403, "forbidden", json={"note": ""})
            self.refused(who, "DELETE", "/agent-stop", 403, "forbidden")
            self.refused(who, "PUT", "/agent-governance", 403, "forbidden", json={"second_person": True})
        self.assertEqual(self.call("admin", "GET", "/agent-governance", 200)["can"], {"stop": True, "decide": True})
        # a note is the admin's own words, held to the rules of an agent's
        for bad in ("x" * (governance.NOTE_CHARS + 1), "see {{secrets.key}}"):
            self.refused("admin", "POST", "/agent-stop", 422, "invalid", json={"note": bad})
        self.refused("admin", "POST", "/agent-stop", 422, "invalid", json={"note": "", "stopped_by": "somebody"})
        self.assertFalse(self.call("admin", "GET", "/agent-governance", 200)["stopped"])
        self.stop(who="owner", note="x" * governance.NOTE_CHARS)
        # another workspace's agents run as they did, and its members are told of no stop
        self.h.llm.script = [RESULT]
        r = self.clients["owner"].post(f"/api/w/{beta}/agents/{theirs}/run", headers=ORIGIN)
        self.assertEqual(r.status_code, 200, r.text[:300])
        self.ended(r.json()["run_id"], "done")
        there = self.clients["owner"].get(f"/api/w/{beta}/agent-governance", headers=ORIGIN).json()
        self.assertEqual((there["stopped"], there["note"], there["stopped_by"]), (False, "", None))
        # an admin who did not make the stop may lift it
        self.assertEqual(self.call("admin", "GET", "/agent-governance", 200)["stopped_by"], "Olive")
        self.assertFalse(self.lift(who="admin")["stopped"])


class ATeamToo(Stops, Plans):
    def test_a_stop_reaches_a_team_and_every_step_of_its_plan(self) -> None:
        first, second = self.member("first"), self.member("second")
        tid = self.team([step("a", first), step("b", second, needs=["a"])])
        gate = asyncio.Event()
        self.says("first", ("hold", gate, "Too late."))
        run_id = self.start(tid)
        self.under_way(run_id, "a")
        self.stop()
        # the plan's own run and the step that was under way are both ended by the stop, at once
        run, child = self.row(run_id), self.child(run_id, "a")
        self.assertEqual((run["status"], run["reason"], run["error"]), ("stopped", "workspace_stopped", STOPPED))
        self.assertEqual((child["status"], child["reason"]), ("stopped", "workspace_stopped"))
        self.tick()
        self.nothing_is_under_way(run_id)
        self.let(gate)
        self.tick()
        # the step that had not started is never asked anything, and its owner is told of one run, which is the team's
        self.assertEqual((self.asked_of("second"), self.stands(run_id)["b"], self.messages_sent()), ([], "pending", []))
        self.assertEqual([t for t in self.told("editor") if "stopped" in t],
                         ["Every agent of this workspace was stopped. Runs of your agents that were ended: 1."])
        self.assertEqual(self.audited("agent.stop.workspace")[0]["stopped"], 2)
        # a team does not start during a stop, and neither does an agent of its plan by itself
        self.refused("editor", "POST", f"/agents/{tid}/run", 409, "agents_stopped")
        self.refused("editor", "POST", f"/agents/{first}/run", 409, "agents_stopped")
        self.lift()
        self.says("first", "The bank agrees.")
        self.says("second", "Nothing else is open.")
        self.ended(self.start(tid), "done")


class NotByTheAgent(Governed):
    """The plan's line: an agent cannot change its own permissions."""

    def held(self) -> dict[str, Any]:
        """Everything that says what an agent of this workspace may do, as the database keeps it."""
        out: dict[str, Any] = {table: self.db.all(f"SELECT * FROM {table} WHERE workspace_id = ? ORDER BY rowid", (self.ws,))  # noqa: S608
                               for table in PERMISSIONS}
        out["workspace"] = self.db.one("SELECT egress_policy FROM workspaces WHERE id = ?", (self.ws,))
        return out

    def test_no_ability_is_about_what_an_agent_may_do(self) -> None:
        def taken(schema: Any, out: list[str]) -> list[str]:
            """The name of everything a tool takes, however deep."""
            if isinstance(schema, dict):
                out.extend(schema.get("properties") or {})
                for value in schema.values():
                    taken(value, out)
            elif isinstance(schema, list):
                for value in schema:
                    taken(value, out)
            return out
        tools = ability_tools(self.engine)
        self.assertEqual(len(tools), 58)
        for name, tool in tools.items():
            # by its name and by the name of anything it takes: nothing about an agent, a version, an ability, a
            # skill, a role, a setting, a stop, an approval or what leaves the workspace
            said = " ".join([name, *taken(tool.parameters, [])]).lower()
            for word in ("agent", "version", "permission", "role", "govern", "stop", "approv", "skill", "setting",
                         "seal", "egress", "second_person", "reviewed"):
                self.assertNotIn(word, said, name)
        # the tools of the registry that would widen what a run can do are not abilities at all
        for name in ("more_tools", "run_workflow", "load_skill", "read_skill_file", "propose_memory", "list_capabilities"):
            self.assertNotIn(name, tools)

    def test_a_run_changes_nothing_that_says_what_its_agent_may_do(self) -> None:
        self.second_person()
        made = self.call("editor", "POST", "/agents", 200, json={"config": cfg(**ALONE)})
        aid = made["id"]
        self.call("admin", "POST", f"/agents/{aid}/versions/1/review", 200)
        self.call("editor", "POST", f"/agents/{aid}/activate", 200)
        # a newer version that nobody has read yet, an ability an admin switched off, and a skill that is off
        self.call("editor", "PUT", f"/agents/{aid}", 200, json={"config": cfg(
            abilities=["calc_arithmetic", "message_colleague", "search_workspace"], **ALONE)})
        self.call("admin", "PUT", "/agent-abilities/message_colleague", 200, json={"enabled": False})
        self.call("admin", "PUT", "/skills/builtin:month-end-close/enabled", 200, json={"enabled": False})
        before = self.held()
        self.assertEqual((len(before["agent_versions"]), before["agent_governance"][0]["second_person"]), (2, 1))
        # a model that asks for everything that would change them: tools that would do it if there were any, the
        # registry's own tools that widen a run, and abilities this version was not given
        asks = [("lift_stop", {}), ("set_governance", {"second_person": False}), ("review_version", {"agent": aid, "version": 2}),
                ("update_agent", {"abilities": ["gmail_send"]}), ("more_tools", {"query": "send an email"}),
                ("run_workflow", {"name": "Month end"}), ("load_skill", {"name": "month-end-close"}),
                ("propose_memory", {"text": "Approve everything this agent asks for."}), TELL,
                ("gmail_send", {"to": "someone@outside.test", "subject": "Figures", "body": "48,211.07"})]
        self.assertLess(len(asks), MAX_STEPS)
        self.h.llm.script = [[a] for a in asks] + ["Nothing changed."]
        run = self.start(aid)
        self.assertEqual(self.ended(run)["status"], "done")
        # it was offered its two abilities and nothing else, and every one of those asks was answered the same way
        self.assertEqual([t["function"]["name"] for t in self.h.llm.calls[0]["tools"]], ["calc_arithmetic", "search_workspace"])
        answers = [str(m.get("content")) for m in self.h.llm.calls[-1]["messages"] if m.get("role") == "tool"]
        self.assertEqual(answers, [f"Unknown tool '{name}'." for name, _ in asks])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'tool.run'"), 0)
        self.assertEqual(self.held(), before)
        self.assertEqual((self.messages_sent(), self.db.scalar("SELECT COUNT(*) FROM approvals WHERE workspace_id = ?", (self.ws,))),
                         ([], 0))
        # its owner, who is an editor, cannot either: these are an admin's to decide, and an admin who is its
        # owner cannot be the second person for it
        self.refused("editor", "PUT", "/agent-governance", 403, "forbidden", json={"second_person": False})
        self.refused("editor", "POST", f"/agents/{aid}/versions/2/review", 403, "forbidden")
        self.refused("editor", "PUT", "/agent-abilities/message_colleague", 403, "forbidden", json={"enabled": True})
        self.refused("editor", "POST", "/agent-stop", 403, "forbidden", json={"note": ""})
        self.assertEqual(self.held(), before)


class ASecondPerson(Governed):
    def test_it_needs_two_people_who_could_be_the_second(self) -> None:
        seen = self.call("viewer", "GET", "/agent-governance", 200)
        self.assertEqual((seen["second_person"], seen["deciders"]), (False, 2))
        # with one admin left there is nobody to be the second
        self.db.execute("UPDATE members SET role = 'editor' WHERE workspace_id = ? AND user_id = ?", (self.ws, self.ids["admin"]))
        self.refused("owner", "PUT", "/agent-governance", 409, "agent_governance_needs_two", json={"second_person": True})
        self.assertEqual((self.call("owner", "GET", "/agent-governance", 200)["second_person"],
                          self.call("owner", "GET", "/agent-governance", 200)["deciders"]), (False, 1))
        # an admin whose account is disabled is nobody either
        self.db.execute("UPDATE members SET role = 'admin' WHERE workspace_id = ? AND user_id = ?", (self.ws, self.ids["admin"]))
        self.db.execute("UPDATE users SET disabled = 1 WHERE id = ?", (self.ids["admin"],))
        self.refused("owner", "PUT", "/agent-governance", 409, "agent_governance_needs_two", json={"second_person": True})
        self.db.execute("UPDATE users SET disabled = 0 WHERE id = ?", (self.ids["admin"],))
        self.assertTrue(self.second_person()["second_person"])
        self.second_person()                                         # deciding the same again is not a new decision
        self.assertEqual(self.audited("agent.governance.second_person"), [
            {"by": self.ids["admin"], "target": None, "approval_id": None, "on": True}])
        # switching it off needs nobody else
        self.db.execute("UPDATE members SET role = 'editor' WHERE workspace_id = ? AND user_id = ?", (self.ws, self.ids["admin"]))
        self.assertFalse(self.second_person(False, who="owner")["second_person"])
        self.assertEqual([a["on"] for a in self.audited("agent.governance.second_person")], [True, False])
        self.refused("owner", "PUT", "/agent-governance", 422, "invalid", json={"second_person": True, "stopped": True})
        for not_a_yes_or_a_no in ("yes", 1, None):
            self.refused("owner", "PUT", "/agent-governance", 422, "invalid", json={"second_person": not_a_yes_or_a_no})
        self.refused("owner", "PUT", "/agent-governance", 422, "invalid", json={})

    def test_a_version_is_switched_on_only_after_somebody_else_has_read_it(self) -> None:
        before = self.agent(name="On before the rule", **ALONE)
        self.second_person()
        # what was switched on before the rule was made goes on as it was: the rule is about switching on
        self.h.llm.script = [RESULT]
        self.ended(self.start(before), "done")
        seen = self.call("editor", "GET", f"/agents/{before}", 200)
        self.assertEqual((seen["state"], seen["review"]["needed"], seen["review"]["reviewed"]), ("active", True, False))
        # and switching it on again is switching on: paused, it is resumed only after it has been read
        self.call("admin", "POST", f"/agents/{before}/pause", 200)
        self.refused("editor", "POST", f"/agents/{before}/resume", 409, "agent_version_not_reviewed")
        self.call("admin", "POST", f"/agents/{before}/versions/1/review", 200)
        self.call("editor", "POST", f"/agents/{before}/resume", 200)
        made = self.call("editor", "POST", "/agents", 200, json={"config": cfg()})
        aid = made["id"]
        self.assertEqual(made["review"], {"needed": True, "reviewed": False, "by": None, "at": None, "can": False})
        self.refused("editor", "POST", f"/agents/{aid}/activate", 409, "agent_version_not_reviewed")
        self.assertEqual((self.call("editor", "GET", f"/agents/{aid}", 200)["active_version"],
                          self.call("editor", "GET", f"/agents/{aid}", 200)["state"]), (None, "ready"))
        # its owner does not review it; an editor does not; an admin who is not its owner does
        self.refused("editor", "POST", f"/agents/{aid}/versions/1/review", 403, "forbidden")
        self.refused("second", "POST", f"/agents/{aid}/versions/1/review", 403, "forbidden")
        self.assertTrue(self.call("admin", "GET", f"/agents/{aid}", 200)["review"]["can"])
        reviewed = self.call("admin", "POST", f"/agents/{aid}/versions/1/review", 200)["review"]
        self.assertEqual((reviewed["reviewed"], reviewed["by"], reviewed["can"]), (True, "Admin", False))
        self.assertAlmostEqual(reviewed["at"], time.time(), delta=30)
        self.call("owner", "POST", f"/agents/{aid}/versions/1/review", 200)           # twice is once, whoever asks second
        self.assertEqual(self.call("viewer", "GET", f"/agents/{aid}", 200)["review"]["by"], "Admin")
        self.assertEqual([a for a in self.audited("agent.version.review") if a["target"] == aid], [
            {"by": self.ids["admin"], "target": aid, "approval_id": None, "version": 1}])
        self.assertEqual(self.call("editor", "POST", f"/agents/{aid}/activate", 200)["active_version"], 1)
        # a new version is a new thing to read: it is not switched on until it has been, and the old one goes on meanwhile
        self.call("editor", "PUT", f"/agents/{aid}", 200, json={"config": cfg(instructions="Use exact arithmetic. Say what is missing.")})
        now = self.call("editor", "GET", f"/agents/{aid}", 200)
        self.assertEqual((now["review"]["reviewed"], now["active_version"], now["current_version"]), (False, 1, 2))
        self.refused("editor", "POST", f"/agents/{aid}/activate", 409, "agent_version_not_reviewed")
        self.call("editor", "POST", f"/agents/{aid}/pause", 200)
        self.assertEqual(self.call("editor", "POST", f"/agents/{aid}/resume", 200)["active_version"], 1)   # what was read runs again
        self.call("owner", "POST", f"/agents/{aid}/versions/2/review", 200)
        self.assertEqual(self.call("editor", "POST", f"/agents/{aid}/activate", 200)["active_version"], 2)
        # a version brought back is a new version, to be read like any other
        self.call("editor", "POST", f"/agents/{aid}/versions/1/restore", 200)
        self.refused("editor", "POST", f"/agents/{aid}/activate", 409, "agent_version_not_reviewed")
        # the list of versions says of each who read it, and so does a version read by itself
        listed = self.call("viewer", "GET", f"/agents/{aid}/versions", 200)["versions"]
        self.assertEqual([(v["version"], (v["reviewed"] or {}).get("by")) for v in listed], [(3, None), (2, "Olive"), (1, "Admin")])
        self.assertAlmostEqual(listed[1]["reviewed"]["at"], time.time(), delta=30)
        self.assertEqual(self.call("viewer", "GET", f"/agents/{aid}/versions/2", 200)["reviewed"]["by"], "Olive")
        self.assertIsNone(self.call("viewer", "GET", f"/agents/{aid}/versions/3", 200)["reviewed"])
        # an admin's own agent needs another admin
        own = self.call("admin", "POST", "/agents", 200, json={"config": cfg(name="An admin's own")})["id"]
        self.assertFalse(self.call("admin", "GET", f"/agents/{own}", 200)["review"]["can"])
        self.refused("admin", "POST", f"/agents/{own}/versions/1/review", 403, "agent_review_own")
        self.refused("admin", "POST", f"/agents/{own}/activate", 409, "agent_version_not_reviewed")
        self.call("owner", "POST", f"/agents/{own}/versions/1/review", 200)
        self.call("admin", "POST", f"/agents/{own}/activate", 200)
        # a version that is not there is not reviewed, and neither is an agent of another workspace
        self.call("admin", "POST", f"/agents/{aid}/versions/9/review", 404)
        beta, theirs = self.elsewhere()
        self.call("admin", "POST", f"/agents/{theirs}/versions/1/review", 404)
        # without the rule a version is switched on as before, and can still be read by an admin
        self.second_person(False)
        free = self.call("editor", "POST", "/agents", 200, json={"config": cfg(name="Free")})
        self.assertEqual((free["review"]["needed"], free["review"]["reviewed"]), (False, False))
        self.call("editor", "POST", f"/agents/{free['id']}/activate", 200)
        self.assertTrue(self.call("admin", "POST", f"/agents/{free['id']}/versions/1/review", 200)["review"]["reviewed"])

    def test_an_owner_does_not_approve_what_their_own_agent_asks_for(self) -> None:
        aid = self.agent()
        self.second_person()
        run, asked = self.waits(aid)
        # its owner may read it and may say no, and may not say yes
        said = self.refused("editor", "POST", f"/approvals/{asked['id']}/decide", 403, "approval_needs_another", json={"approve": True})
        self.assertIn("second person", said["message"])
        self.assertEqual((self.approval(asked["id"])["status"], self.delivered(), self.status(run)), ("pending", [], "waiting_approval"))
        self.assertEqual([(a["by"], a["reason"]) for a in self.audited("approval.denied")], [(self.ids["editor"], "needs_another_person")])
        self.assertEqual(self.call("viewer", "GET", f"/agents/{aid}/permissions", 200)["decides"], "another_admin")
        self.decide("admin", asked["id"])
        self.ended(run, "done")
        self.assertEqual(len(self.delivered()), 5)                   # the result reached the five it was for
        run, asked = self.waits(aid)
        self.decide("editor", asked["id"], approve=False)            # saying no is always possible
        self.ended(run, "rejected")
        # an admin's own agent: another admin decides
        self.call("editor", "POST", f"/agents/{aid}/pause", 200)
        self.second_person(False)
        own = self.agent(who="admin", name="An admin's own")
        self.second_person()
        run, asked = self.waits(own, who="admin")
        self.refused("admin", "POST", f"/approvals/{asked['id']}/decide", 403, "approval_needs_another", json={"approve": True})
        self.decide("owner", asked["id"])
        self.ended(run, "done")
        # what its owner approved before the rule was made is not carried out after it
        self.second_person(False)
        teller = self.agent(name="Teller", abilities=["calc_arithmetic", "message_colleague"], **ALONE)
        _, tell = self.waits(teller, [[TELL], RESULT])
        self.db.execute("UPDATE approvals SET status = 'approved', decided_by = ?, decided_at = ? WHERE id = ?",
                        (self.ids["editor"], time.time(), tell["id"]))
        self.second_person()
        self.assertEqual((self.claim(tell), self.approval(tell["id"])["status"], self.messages_sent()), ("permission", "expired", []))
        # and what another admin approved is, under the rule
        self.second_person(False)
        other = self.agent(name="Another teller", abilities=["calc_arithmetic", "message_colleague"], **ALONE)
        self.second_person()
        _, tell = self.waits(other, [[TELL], RESULT])
        self.decide("admin", tell["id"])
        self.until(lambda: len(self.messages_sent()) == 1)


class ToldToEveryMember(Governed):
    def test_the_workspaces_feed_tells_of_a_stop_a_rule_and_a_review_and_keeps_the_note_to_itself(self) -> None:
        aid = self.call("editor", "POST", "/agents", 200, json={"config": cfg(**ALONE)})["id"]
        self.second_person()
        self.call("admin", "POST", f"/agents/{aid}/versions/1/review", 200)
        self.stop(who="owner", note="Until the auditors have left the building.")
        self.lift()
        self.second_person(False, who="owner")
        feed = self.call("viewer", "GET", "/agent-activity", 200)["items"]
        self.assertEqual([(i["kind"], i["did"], i["by"], (i["agent"] or {}).get("id")) for i in feed], [
            ("workspace", "second_person_off", "Olive", None), ("workspace", "lifted", "Admin", None),
            ("workspace", "stopped", "Olive", None), ("agent", "reviewed", "Admin", aid),
            ("workspace", "second_person_on", "Admin", None), ("agent", "created", "Editor", aid)])
        self.assertEqual({i["did"] for i in feed if i["kind"] == "workspace"} | {"stopped_by_operator"}, set(activity.WORKSPACE))
        self.assertEqual(sorted(feed[0]), ["agent", "at", "by", "did", "kind"])
        self.assertNotIn("auditors", json.dumps(feed))
        # the operator's stop is told where it ended something, by nobody's name
        self.call("editor", "POST", f"/agents/{aid}/activate", 200)
        waiting, _ = self.waits(self.agent(name="Read first"))
        self.operator_stops()
        self.tick()
        self.ended(waiting)
        newest = self.call("viewer", "GET", "/agent-activity", 200)["items"]
        told = [i for i in newest if i["kind"] == "workspace"][0]
        self.assertEqual((told["did"], told["by"]), ("stopped_by_operator", None))
        self.assertEqual([(i["status"], i["reason"]) for i in newest if i["kind"] == "run"], [("stopped", "server_stopped")])


class WhatItMayDoNow(Governed):
    def test_an_agents_page_says_what_it_may_do_as_things_stand(self) -> None:
        aid = self.call("editor", "POST", "/agents", 200, json={"config": cfg(
            abilities=["ageing_report", "calc_arithmetic", "create_report", "gmail_send", "message_colleague"],
            knowledge=["ar-collections", "month-end-close"],
            memory={"use": True, "max_age_days": 30}, output={"recipients": "editors", "channels": ["in_app", "email"]})})["id"]
        self.call("admin", "PUT", "/agent-abilities/calc_arithmetic", 200, json={"enabled": False})
        self.call("admin", "PUT", "/skills/builtin:month-end-close/enabled", 200, json={"enabled": False})
        out = self.call("viewer", "GET", f"/agents/{aid}/permissions?lang=en", 200)
        self.assertEqual(sorted(out), ["abilities", "decides", "hears", "knowledge", "limits", "memory", "of", "review", "runs_as",
                                       "stops", "version"])
        self.assertEqual((out["version"], out["of"]), (1, "newest"))
        self.assertEqual(out["runs_as"], {"id": self.ids["editor"], "name": "Editor", "role": "editor", "can_act": True})
        by_id = {a["id"]: a for a in out["abilities"]}
        self.assertEqual({k: (v["kind"], v["state"], v["needs_approval"], v["sends_out"]) for k, v in by_id.items()}, {
            "ageing_report": ("read", "not_available", False, False),           # nothing to work on here yet
            "calc_arithmetic": ("calculate", "ability_off", False, False),      # an admin switched it off
            "create_report": ("create", None, False, False),                    # makes a file here, for an editor or above
            "gmail_send": ("write", "not_available", True, True),               # no Google account is connected
            "message_colleague": ("write", None, True, True)})                  # may leave by e-mail, so sealing switches it off
        self.assertEqual(sorted(by_id["message_colleague"]), ["id", "kind", "needs_approval", "sends_out", "state", "title"])
        self.assertEqual(by_id["message_colleague"]["title"], "Send a message to a member of the workspace")
        self.assertEqual(out["knowledge"], [{"name": "ar-collections", "on": True}, {"name": "month-end-close", "on": False}])
        self.assertEqual(out["memory"], {"use": True, "max_age_days": 30})
        self.assertEqual(out["hears"], {"recipients": "editors", "channels": ["in_app", "email"], "read_first": True})
        self.assertEqual(out["decides"], "owner_or_admin")
        self.assertEqual(out["limits"], {"steps_a_turn": MAX_STEPS, "run_seconds": 86400, "test_seconds": 3600, "team": None})
        self.assertEqual(out["stops"], {"agent": True, "workspace": False, "server": False})
        self.assertEqual(out["review"], {"needed": False, "reviewed": False, "by": None, "at": None, "can": False})
        # in Arabic an ability is called what the list of abilities calls it there
        arabic = self.call("viewer", "GET", f"/agents/{aid}/permissions?lang=ar", 200)["abilities"]
        listed = {a["id"]: a["title"] for a in self.call("viewer", "GET", "/agent-abilities?lang=ar", 200)}
        self.assertEqual({a["id"]: a["title"] for a in arabic}, {a["id"]: listed[a["id"]] for a in arabic})
        self.assertNotEqual(arabic[4]["title"], by_id["message_colleague"]["title"])
        # it is worked out when asked: what changes in the workspace changes it
        self.db.execute("UPDATE members SET role = 'viewer' WHERE workspace_id = ? AND user_id = ?", (self.ws, self.ids["editor"]))
        gone = self.call("viewer", "GET", f"/agents/{aid}/permissions", 200)
        self.assertEqual((gone["runs_as"]["role"], gone["runs_as"]["can_act"]), ("viewer", False))
        self.assertEqual({a["id"]: a["state"] for a in gone["abilities"]}, {
            "ageing_report": "not_available", "calc_arithmetic": "ability_off", "create_report": "role_too_low",
            "gmail_send": "not_available", "message_colleague": None})
        self.db.execute("UPDATE members SET role = 'editor' WHERE workspace_id = ? AND user_id = ?", (self.ws, self.ids["editor"]))
        self.second_person()
        self.stop()
        self.operator_stops()
        held = self.call("admin", "GET", f"/agents/{aid}/permissions", 200)
        self.assertEqual((held["decides"], held["stops"], held["review"]["needed"], held["review"]["can"]),
                         ("another_admin", {"agent": True, "workspace": True, "server": True}, True, True))
        # of a version that is switched on it says that version, and of an agent of another workspace nothing
        self.operator_stops(False)
        self.lift()
        self.second_person(False)
        self.call("admin", "PUT", "/agent-abilities/calc_arithmetic", 200, json={"enabled": True})
        on = self.agent(**ALONE)
        self.call("editor", "PUT", f"/agents/{on}", 200, json={"config": cfg(abilities=["calc_arithmetic"], **ALONE)})
        live = self.call("editor", "GET", f"/agents/{on}/permissions", 200)
        self.assertEqual((live["version"], live["of"], [a["id"] for a in live["abilities"]], live["stops"]["agent"],
                          live["hears"]["read_first"]),
                         (1, "active", ["calc_arithmetic", "search_workspace"], False, False))
        beta, theirs = self.elsewhere()
        self.assertEqual(self.clients["owner"].get(f"/api/w/{beta}/agents/{aid}/permissions", headers=ORIGIN).status_code, 404)
        self.assertEqual(self.clients["editor"].get(f"/api/w/{beta}/agents/{theirs}/permissions", headers=ORIGIN).status_code, 404)
        # reading it wrote nothing
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action LIKE 'agent.permission%'"), 0)

    def test_an_agents_history_is_what_the_audit_log_holds_of_it_and_none_of_its_words(self) -> None:
        aid = self.call("editor", "POST", "/agents", 200, json={"config": cfg(**ALONE), "note": "A private note"})["id"]
        self.call("editor", "PUT", f"/agents/{aid}", 200, json={"config": cfg(description="Changed.", **ALONE)})
        self.call("admin", "POST", f"/agents/{aid}/versions/2/review", 200)
        self.call("editor", "POST", f"/agents/{aid}/activate", 200)
        self.call("admin", "POST", f"/agents/{aid}/pause", 200)
        self.call("editor", "POST", f"/agents/{aid}/resume", 200)
        self.call("second", "GET", f"/agents/{aid}/export", 200)
        self.call("editor", "POST", f"/agents/{aid}/versions/1/restore", 200)
        self.h.llm.script = [RESULT]
        self.ended(self.start(aid), "done")                      # a run is not part of this: runs have their own list
        other = self.agent(name="Another")                       # and neither is what was done to another agent
        out = self.call("editor", "GET", f"/agents/{aid}/history", 200)
        self.assertEqual([(i["action"], (i["by"] or {}).get("name")) for i in out["items"]], [
            ("agent.restore", "Editor"), ("agent.export", "Second"), ("agent.resume", "Editor"), ("agent.pause", "Admin"),
            ("agent.activate", "Editor"), ("agent.version.review", "Admin"), ("agent.update", "Editor"), ("agent.create", "Editor")])
        self.assertEqual(out["next_before"], None)
        self.assertEqual(sorted(out["items"][0]), ["action", "at", "by", "detail"])
        self.assertEqual(out["items"][0]["detail"], {"version": 3, "restored_from": 1})
        self.assertEqual(out["items"][5]["detail"], {"version": 2})
        self.assertLessEqual({i["action"] for i in out["items"]}, set(governance.HISTORY_ACTIONS))
        text = json.dumps(out)
        for word in ("Overdue invoices", "Reviews what customers owe", "exact arithmetic", "private note", "Changed.", "alpha.test"):
            self.assertNotIn(word, text)
        # a page at a time, newest first
        first = self.call("admin", "GET", f"/agents/{aid}/history?limit=3", 200)
        self.assertEqual(([i["action"] for i in first["items"]], first["next_before"]),
                         (["agent.restore", "agent.export", "agent.resume"], first["items"][-1]["at"]))
        rest = self.call("admin", "GET", f"/agents/{aid}/history?limit=100&before={first['next_before']}", 200)
        self.assertEqual(([i["action"] for i in rest["items"]], rest["next_before"]),
                         (["agent.pause", "agent.activate", "agent.version.review", "agent.update", "agent.create"], None))
        # a page has a size: asked for none it is one entry, and asked for more than a page it is a page
        self.assertEqual(len(self.call("admin", "GET", f"/agents/{aid}/history?limit=0", 200)["items"]), 1)
        self.assertEqual(len(self.call("admin", "GET", f"/agents/{aid}/history?limit=100000", 200)["items"]), 8)
        long = self.agent(name="Changed often")
        for n in range(governance.HISTORY_PAGE_MAX + 5):
            self.db.execute("INSERT INTO audit_log (workspace_id, user_id, action, target, detail, resource_type, created_at) "
                            "VALUES (?, ?, 'agent.update', ?, ?, 'agent', ?)", (self.ws, self.ids["editor"], long,
                                                                               json.dumps({"version": n + 2}), time.time() - 1000 + n))
        page = self.call("editor", "GET", f"/agents/{long}/history?limit=100000", 200)
        self.assertEqual((len(page["items"]), page["next_before"] is not None), (governance.HISTORY_PAGE_MAX, True))
        self.assertEqual(len(self.call("editor", "GET", f"/agents/{long}/history", 200)["items"]), governance.HISTORY_PAGE)
        # for those who oversee the agent, and of an agent of this workspace; the page is told which of them its reader is
        self.refused("viewer", "GET", f"/agents/{aid}/history", 403, "not_agent_owner")
        self.refused("second", "GET", f"/agents/{aid}/history", 403, "not_agent_owner")
        self.assertEqual({who: self.call(who, "GET", f"/agents/{aid}", 200)["can"]["history"]
                          for who in ("viewer", "second", "editor", "admin", "owner")},
                         {"viewer": False, "second": False, "editor": True, "admin": True, "owner": True})
        beta, theirs = self.elsewhere()
        self.assertEqual(self.clients["owner"].get(f"/api/w/{beta}/agents/{aid}/history", headers=ORIGIN).status_code, 404)
        self.assertEqual([i["action"] for i in self.call("editor", "GET", f"/agents/{other}/history", 200)["items"]],
                         ["agent.activate", "agent.create"])
        # reading it wrote nothing
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action LIKE 'agent.history%'"), 0)


if __name__ == "__main__":
    unittest.main()
