"""Agent Studio, the security pass of phase 1: what the closing list of the plan asks for and no earlier step's
tests already carry.

The list itself, with the test that carries each line and the lines that wait for a later step, is in
``docs/agent-studio/15-security-test-report.md``; the last test here holds that file to the tests it names. In this
file:

* a figure a model produced cannot pass the evidence check: it is named wherever the result is read, and the result
  does not reach anybody but the agent's owner unread;
* an agent cannot reach an account of another workspace, or one its abilities do not name;
* an agent cannot change its own permissions;
* an agent cannot change a row of the books a person imported;
* a sealed workspace's run cannot reach an outside AI service;
* a model that never stops calling cannot keep a run going;
* what a run read, wrote and was told is in no response, log, hook or error it should not be in;
* nothing a person is given points at a record that person may not open.

The people are those of ``test_agent_studio_approvals``: the workspace's owner Olive, the editor whose agents these
are, a second editor, an admin and a viewer, on a Team Server. The model is a script. Every person, company, key and
figure is invented.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import unittest
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx2 as httpx

from desk_engine.db import loads
from desk_engine.studio import abilities, figures, schedule

from .test_agent_studio_approvals import MODEL, ORIGIN, PW, Team, cfg
from .test_odoo_open import load_adapter

ADD = ("calc_arithmetic", {"steps": [{"label": "Total owed", "operation": "add", "values": [1200, 300]}]})
TASK = ["Add 1200 and 300 and say the total."]                 # the person's own figures: what the sum may rest on
SOUND = "The total owed is 1,500.00."
INVENTED = "The total owed is 1,500.00, and Juniper Builders alone owes 999,999.99."
UNREAD = {"before_delivery": False}                            # the owner's choice: deliver without a reading


class Figures(Team):
    """A model is never the source of a figure a person relies on. The check is the assistant's own
    (``desk_engine.agent.figures``); this is what an agent's run does with what it finds."""

    def run_of(self, who: str, aid: str, run_id: str, expect: int = 200) -> dict[str, Any]:
        return self.call(who, "GET", f"/agents/{aid}/runs/{run_id}", expect)

    def steps(self, run_id: str) -> list[str]:
        return [s["id"] for s in loads(self.row(run_id)["definition"], {})["steps"]]

    def test_a_figure_a_model_produced_cannot_pass_the_evidence_check(self) -> None:
        aid = self.agent(responsibilities=TASK, abilities=["calc_arithmetic"], review=UNREAD)
        stored = self.call("editor", "GET", f"/agents/{aid}/compiled", 200)["definition"]["steps"]
        self.assertEqual([s["id"] for s in stored], ["work", "deliver"])          # this agent delivers without a reading

        # 1. every figure of the result is in what the agent read or worked out: delivered as its owner set it
        self.h.llm.script = [[ADD], SOUND]
        clean = self.start(aid)
        self.assertEqual(self.ended(clean)["status"], "done")
        self.assertEqual(self.steps(clean), ["work", "deliver"])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM approvals WHERE source_id = ?", (clean,)), 0)
        seen = self.run_of("viewer", aid, clean)
        self.assertEqual(seen["figures"], {"in_result": 1, "not_traced": [], "not_traced_count": 0})
        self.assertEqual(len(self.delivered()), 5)                               # the five members, once each

        # 2. one figure came from nowhere: the result waits for a person, although the agent delivers unread
        self.h.llm.script = [[ADD], INVENTED]
        held = self.start(aid)
        self.until(lambda: self.status(held) == "waiting_approval" and self.pending(held))
        appr = self.pending(held)[0]
        self.assertEqual(self.steps(held), ["work", "review", "deliver"])          # written into this run's own steps
        self.assertEqual([s["id"] for s in self.call("editor", "GET", f"/agents/{aid}/compiled", 200)["definition"]["steps"]],
                         ["work", "deliver"])                                      # and not into the agent
        self.assertEqual(loads(self.row(held)["context"], {})["held"], figures.NOT_TRACED)
        self.assertEqual(len(self.delivered()), 5)                               # nobody was given the new result
        self.assertEqual(self.bound(appr["id"])["kind"], "review")
        for who in ("editor", "admin"):
            card = self.card(who, appr["id"])
            self.assertEqual((card["held"], card["evidence"]["figures"]["not_traced"]), (figures.NOT_TRACED, ["999,999.99"]), who)
            self.assertEqual(card["evidence"]["figures"]["in_result"], 2)
            # said where the result is read, without anything having to be opened: on the short card of the list too
            self.assertEqual(card["figures"], {"in_result": 2, "not_traced": ["999,999.99"], "not_traced_count": 1})
            listed = next(c for c in self.call(who, "GET", "/agent-approvals", 200)["approvals"] if c["id"] == appr["id"])
            self.assertEqual((listed["held"], listed["figures"]["not_traced"]), (figures.NOT_TRACED, ["999,999.99"]))
        for who in ("second", "viewer"):                                          # they see that something waits, not why
            card = self.card(who, appr["id"])
            self.assertTrue(card["hidden"])
            self.assertFalse({"held", "figures", "evidence", "content"} & set(card), who)
            self.assertTrue(self.run_of(who, aid, held)["result_hidden"])
        # a person who oversees the agent reads it and lets it go: it is delivered, and every reader is told
        self.decide("admin", appr["id"])
        self.assertEqual(self.ended(held)["status"], "done")
        self.assertNotIn("figures", self.card("admin", appr["id"]))                  # decided: the run's page says it from here on
        self.assertEqual(len(self.delivered()), 10)
        for who in ("editor", "admin", "second", "viewer"):
            got = self.run_of(who, aid, held)
            self.assertEqual(got["figures"]["not_traced"], ["999,999.99"], who)
            self.assertIn("999,999.99", got["context"]["steps"]["work"]["output"])  # the result itself is unchanged
        happened = self.call("editor", "GET", f"/agents/{aid}/runs/{held}/activity", 200)
        self.assertIn(("held", figures.NOT_TRACED), [(e["kind"], e.get("reason")) for e in happened["events"]])
        kinds = [e["kind"] for e in happened["events"]]
        self.assertLess(kinds.index("result"), kinds.index("held"))
        self.assertLess(kinds.index("held"), kinds.index("asked"))

        # 3. the same result, rejected: nothing of it reaches anybody
        self.h.llm.script = [[ADD], INVENTED]
        refused = self.start(aid)
        self.until(lambda: self.status(refused) == "waiting_approval" and self.pending(refused))
        self.decide("editor", self.pending(refused)[0]["id"], approve=False)
        self.assertEqual(self.ended(refused)["status"], "rejected")
        self.assertEqual(len(self.delivered()), 10)
        self.assertTrue(self.run_of("viewer", aid, refused)["result_hidden"])

    def test_sent_back_for_its_figures_the_work_is_read_again(self) -> None:
        """Asking for changes is how a person has the figure taken out; what comes back is read like any result."""
        aid = self.agent(responsibilities=TASK, abilities=["calc_arithmetic"], review=UNREAD)
        self.h.llm.script = [[ADD], INVENTED, SOUND]
        run_id = self.start(aid)
        self.until(lambda: self.status(run_id) == "waiting_approval" and self.pending(run_id))
        first = self.pending(run_id)[0]["id"]
        self.call("editor", "POST", f"/agent-approvals/{first}/changes", 200, json={"text": "Leave out what you cannot show."})
        self.until(lambda: self.pending(run_id) and self.pending(run_id)[0]["id"] != first)
        again = self.pending(run_id)[0]["id"]
        self.assertEqual(self.steps(run_id), ["work", "review", "deliver"])          # one reading, not two
        self.assertEqual(self.card("editor", again)["evidence"]["figures"]["not_traced"], [])
        self.decide("editor", again)
        self.assertEqual(self.ended(run_id)["status"], "done")
        self.assertEqual(self.call("viewer", "GET", f"/agents/{aid}/runs/{run_id}", 200)["figures"]["not_traced"], [])

    def test_a_result_for_its_owner_alone_is_given_to_that_person_with_the_figures_named(self) -> None:
        aid = self.agent(responsibilities=TASK, abilities=["calc_arithmetic"], output={"recipients": "me"}, review=UNREAD)
        self.h.llm.script = [[ADD], INVENTED]
        run_id = self.start(aid)
        self.assertEqual(self.ended(run_id)["status"], "done")
        self.assertEqual(self.steps(run_id), ["work", "deliver"])                    # its owner is the reader
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM approvals WHERE source_id = ?", (run_id,)), 0)
        self.assertEqual(self.told("editor")[-1][:18], "Overdue invoices: ")
        for who in ("editor", "admin"):
            self.assertEqual(self.call(who, "GET", f"/agents/{aid}/runs/{run_id}", 200)["figures"]["not_traced"], ["999,999.99"])
        self.assertTrue(self.call("viewer", "GET", f"/agents/{aid}/runs/{run_id}", 200)["result_hidden"])

    def test_what_could_not_be_checked_is_not_passed_on_as_if_it_had_been(self) -> None:
        aid = self.agent(responsibilities=TASK, abilities=["calc_arithmetic"], review=UNREAD)
        self.h.llm.script = [[ADD], SOUND]
        run_id = self.start(aid)
        self.ended(run_id)
        run = self.row(run_id)
        thread = loads(run["context"], {})["steps"]["work"]["thread_id"]
        self.assertIsNone(self.engine.studio.reading_needed(run, 0, thread))         # checked, and nothing was found
        # the same result with no check kept beside it, and one in a conversation that holds no answer
        last = self.db.one("SELECT id, payload FROM messages WHERE thread_id = ? AND role = 'assistant' ORDER BY created_at DESC, "
                           "rowid DESC LIMIT 1", (thread,))
        bare = {k: v for k, v in loads(last["payload"], {}).items() if k not in ("figure_provenance", "unverified_figures")}
        self.db.execute("UPDATE messages SET payload = ? WHERE id = ?", (json.dumps(bare), last["id"]))
        for where in (thread, "t_nothing_here", None):
            needed = self.engine.studio.reading_needed(run, 0, where)
            self.assertEqual((needed["why"], needed["step"]), (figures.NOT_CHECKED, "review"), where)
            self.assertEqual([s["id"] for s in needed["definition"]["steps"]], ["work", "review", "deliver"])
        self.assertIsNone(self.call("editor", "GET", f"/agents/{aid}/runs/{run_id}", 200)["figures"])
        # a test is not a delivery, and a run that already has a reading is not given a second
        self.assertIsNone(self.engine.studio.reading_needed(run | {"mode": "test"}, 0, None))
        read_first = run | {"definition": json.dumps({"steps": needed["definition"]["steps"]})}
        self.assertIsNone(self.engine.studio.reading_needed(read_first, 0, None))
        self.assertIsNone(figures.with_a_reading([{"id": "work"}, {"id": "deliver", "type": "notify", "recipients": "me"}], 0))
        # what a message that leaves the app ends with
        found = {"in_result": 3, "not_traced": ["999,999.99", "12%"], "not_traced_count": 2}
        self.assertEqual(figures.notice({"in_result": 1, "not_traced": [], "not_traced_count": 0}, "en"), "")
        for lang in ("en", "ar", "es", "fr", None, "xx"):
            self.assertIn("999,999.99, 12%", figures.notice(found, lang))
            self.assertTrue(figures.notice(None, lang))
        self.assertIn("(+3)", figures.notice(found | {"not_traced_count": 5}, "en"))
        self.assertEqual(set(figures.NOTICE), set(abilities.LANGUAGES))
        self.assertEqual(set(figures.UNCHECKED_NOTICE), set(abilities.LANGUAGES))

    def test_when_the_data_is_gone_the_engine_says_so_and_no_model_is_asked(self) -> None:
        """A time of the timetable comes after the ledger the agent works on was removed. Nothing starts: the time
        is passed over with the engine's own words for what is missing, its owner is told once, and no model is
        asked to report on books that are not there. Started by hand it is refused with the same words."""
        from desk_engine.data import store
        from desk_engine.studio import sample

        books = sample.load(self.engine, self.ws, self.ids["editor"], "alpha")
        draft = self.call("editor", "GET", "/agent-templates/cash_flow", 200)["config"]
        aid = self.call("editor", "POST", "/agents", 200, json={"config": draft | {
            "output": {"recipients": "everyone", "channels": ["in_app"]}, "review": UNREAD}})["id"]
        self.call("editor", "POST", f"/agents/{aid}/activate", 200)
        self.h.llm.script = [[("cash_runway", {})], "The bank holds 171,482.49."]
        self.assertEqual(self.ended(self.start(aid))["status"], "done")               # with its ledger it runs
        asked = len(self.h.router.find(MODEL))
        for dataset in books:
            store.delete_dataset(self.engine, self.ws, dataset["id"])
        self.assertEqual({p["code"] for p in self.call("editor", "GET", f"/agents/{aid}", 200)["problems"]}, {"not_available"})
        self.h.llm.script = ["The bank holds 171,482.49 and the cash lasts 6.61 months."]   # what a model might make up
        for ago in (7200, 5):                                                       # two times of its timetable
            self.db.execute("UPDATE workflows SET next_run_at = ? WHERE agent_id = ?", (time.time() - ago, aid))
            self.tick()
        passed = self.db.all("SELECT status, reason, error FROM workflow_runs WHERE agent_id = ? AND slot IS NOT NULL", (aid,))
        self.assertEqual([(r["status"], r["reason"]) for r in passed], [("skipped", schedule.NO_DATA)] * 2)
        self.assertEqual({r["error"] for r in passed}, {
            "This agent cannot run now. What these abilities read or connect to is missing: ageing_report, cash_runway, "
            "financial_statements, weekly_cash_forecast."})
        self.assertEqual([n for n in self.told("editor") if "did not run" in n],
                         ["Agent 'Cash flow watch' did not run at its time: something it reads or connects to is missing. "
                          "Open it to see what."])                                    # told once, not at every time
        # the account of a time that was passed over does not say that anything started
        skipped = self.db.scalar("SELECT id FROM workflow_runs WHERE agent_id = ? AND status = 'skipped' LIMIT 1", (aid,))
        for who in ("editor", "viewer"):
            told = self.call(who, "GET", f"/agents/{aid}/runs/{skipped}/activity", 200)
            self.assertEqual([(e["kind"], e.get("status"), e.get("reason")) for e in told["events"]],
                             [("ended", "skipped", schedule.NO_DATA)], who)
        refused = self.call("editor", "POST", f"/agents/{aid}/run", 409)
        self.assertEqual((refused["error"], {p["code"] for p in refused["details"]}), (schedule.MISSING_DATA, {"not_available"}))
        self.assertEqual(len(self.h.router.find(MODEL)), asked)                      # no model was asked anything
        self.assertEqual(len(self.h.llm.script), 1)
        self.assertEqual(len([n for n in self.everything_told().split(" | ") if n.startswith("Cash flow watch: ")]), 5)   # the first run's
        # the ledger is imported again: the next time runs
        sample.load(self.engine, self.ws, self.ids["editor"], "alpha")
        self.assertEqual(self.call("editor", "GET", f"/agents/{aid}", 200)["problems"], [])
        self.h.llm.script = [[("cash_runway", {})], "The bank holds 171,482.49."]
        self.assertEqual(self.ended(self.start(aid))["status"], "done")

    def test_a_message_that_leaves_the_app_says_which_figures_were_not_found(self) -> None:
        sent: list[tuple[str, str, str]] = []

        async def to_member(ws_id: str, user_id: str, channel: str, message: str) -> int:
            sent.append((user_id, channel, message))
            return 1
        self.engine.channels.send_to_member = to_member                              # a chat app that takes everything
        for who, lang in (("viewer", "ar"), ("second", "fr"), ("admin", "es")):
            self.db.execute("UPDATE users SET language = ? WHERE id = ?", (lang, self.ids[who]))
        aid = self.agent(responsibilities=TASK, abilities=["calc_arithmetic"], review=UNREAD,
                         output={"recipients": "everyone", "channels": ["in_app", "telegram"]})
        self.h.llm.script = [[ADD], INVENTED]
        run_id = self.start(aid)
        self.until(lambda: self.status(run_id) == "waiting_approval" and self.pending(run_id))
        self.assertEqual(sent, [])
        self.decide("editor", self.pending(run_id)[0]["id"])
        self.ended(run_id)
        by = {user: message for user, channel, message in sent if channel == "telegram"}
        self.assertEqual(set(by), set(self.ids.values()))
        for who, lang in (("viewer", "ar"), ("second", "fr"), ("admin", "es"), ("editor", "en"), ("owner", "en")):
            words, last = by[self.ids[who]].split("\n\n", 1)
            self.assertEqual(words, INVENTED, who)                                   # the result as it was written
            self.assertEqual(last, figures.NOTICE[lang].format(list="999,999.99"), who)
        # a result whose figures were all found ends with nothing
        sent.clear()
        self.h.llm.script = [[ADD], SOUND]
        self.ended(self.start(aid))
        self.assertEqual({message for _, _, message in sent}, {SOUND})


# ---------------------------------------------------------------------------------------------------------------------
ALPHA_KEY, BETA_KEY = "erp-NEVER-IN-LOGS-alpha", "erp-NEVER-IN-LOGS-beta"      # what each accounting system is asked with
LEDGER = ("Date,Entry,Account,Description,Debit,Credit\n"
          "2026-11-03,JE-1,Sales,Invoice 1001 to Northwind,0,1200.00\n"
          "2026-11-03,JE-1,Receivables,Invoice 1001 to Northwind,1200.00,0\n"
          "2026-11-18,JE-2,Operating Account,Receipt from Northwind,300.00,0\n"
          "2026-11-18,JE-2,Receivables,Receipt from Northwind,0,300.00\n").encode()


def aimed(parameters: dict[str, Any], ledger: dict[str, Any], connection: str) -> dict[str, Any]:
    """Arguments for an ability, written from its own schema and aimed at the ledger: whatever names a dataset, a
    file or a document is given the ledger, a connection is the workspace's own, and the rest is the simplest value
    of its type."""
    def value(name: str, spec: dict[str, Any]) -> Any:
        low, kind = name.lower(), spec.get("type")
        if spec.get("enum"):
            return spec["enum"][0]
        if kind in ("number", "integer"):
            return 1
        if kind == "boolean":
            return True
        if kind == "array":
            items = spec.get("items") or {}
            return [value(name, items)] if items.get("type") in ("string", "number", "integer") else []
        if kind == "object":
            return {}
        if "connection" in low:
            return connection
        if "dataset" in low or "file" in low or "document" in low or low in ("id", "source", "ref", "ledger", "statement"):
            return ledger["name"] if "name" in low else ledger["id"]
        if "month" in low or "period" in low:
            return "2026-11"
        if "date" in low or low in ("start", "end", "as_of", "from", "to", "since", "until"):
            return "2026-11-30"
        return "Receivables"
    return {name: value(name, spec) for name, spec in (parameters.get("properties") or {}).items()}


class Connected(Team):
    """The same people, in a workspace that is connected to an accounting system (a stand-in on the test's own
    transport, with the example adapter of this repository behind it)."""

    def setUp(self) -> None:
        super().setUp()
        adapter = load_adapter()
        self.erp: list[tuple[str, str, str, str]] = []           # every request an accounting system was sent

        def system(key: str) -> Any:
            def handle(request: httpx.Request) -> httpx.Response:
                self.erp.append((request.method, request.url.host, request.url.path, request.headers.get("authorization", "")))
                parts = urlsplit(str(request.url))
                status, body = adapter.handle(parts.path, dict(parse_qsl(parts.query)),
                                              request.headers.get("authorization", ""), key)
                return httpx.Response(status, json=body)
            return handle
        for host, key in (("erp.alpha.test", ALPHA_KEY), ("erp.beta.test", BETA_KEY)):
            for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                self.h.router.add(method, f"https://{host}/", system(key))
        self.own = self.call("owner", "POST", "/connections/custom", 200, json={
            "label": "ERP A", "mode": "pull", "base_url": "https://erp.alpha.test", "api_key": ALPHA_KEY})["id"]
        self.synced_once(self.own)

    def synced_once(self, connection_id: str) -> None:
        """Connecting an accounting system reads it once in the background; a test starts after that is over."""
        self.until(lambda: self.db.scalar("SELECT last_sync_at FROM connections WHERE id = ?", (connection_id,)) is not None)

    def ledger(self) -> dict[str, Any]:
        """A general ledger a person imported, as the app's own import takes it."""
        c = self.clients["editor"]
        up = c.post(f"/api/w/{self.ws}/imports", files={"file": ("ledger.csv", LEDGER)}, headers=ORIGIN).json()
        made = c.post(f"/api/w/{self.ws}/imports/{up['upload_id']}/commit", headers=ORIGIN,
                      json={"name": "General ledger", "sheet": None, "header_row": 1}).json()
        return self.db.one("SELECT * FROM datasets WHERE id = ?", (made["id"],)) or {}

    def digest(self, dataset_id: str) -> str:
        from desk_engine.data.store import table_name
        about = self.db.one("SELECT name, source, source_ref, columns, row_count, refreshed_at FROM datasets WHERE id = ?", (dataset_id,))
        rows = self.db.all(f"SELECT * FROM {table_name(dataset_id)} ORDER BY rowid")           # noqa: S608
        return hashlib.sha256(json.dumps([about, rows], sort_keys=True, default=str).encode()).hexdigest()

    def tool_messages(self, run_id: str) -> list[dict[str, Any]]:
        threads = schedule.conversations(self.engine, self.ws, run_id)
        marks = ", ".join("?" for _ in threads)
        rows = self.db.all(f"SELECT content, payload FROM messages WHERE role = 'tool' AND thread_id IN ({marks}) "   # noqa: S608
                           "ORDER BY created_at, rowid", tuple(threads))
        return [{"name": loads(r["payload"], {}).get("name"), "text": r["content"]} for r in rows]

class Reach(Connected):
    """What an agent's abilities can touch: an account, its own permissions, the books."""

    def test_an_agent_cannot_reach_an_unauthorised_account(self) -> None:
        owner = self.clients["owner"]
        beta = owner.post("/api/workspaces", json={"name": "Beta Ltd", "base_currency": "SAR"}, headers=ORIGIN).json()["id"]
        theirs = owner.post(f"/api/w/{beta}/connections/custom", headers=ORIGIN, json={
            "label": "ERP B", "mode": "pull", "base_url": "https://erp.beta.test", "api_key": BETA_KEY}).json()["id"]
        self.synced_once(theirs)
        self.assertIsNone(self.db.one("SELECT 1 FROM members WHERE workspace_id = ? AND user_id = ?", (beta, self.ids["editor"])))
        report = {"report": "profit_and_loss", "start_date": "2026-01-01", "end_date": "2026-03-31"}

        def of_beta() -> list[dict[str, Any]]:
            return self.db.all("SELECT id, row_count, refreshed_at FROM datasets WHERE workspace_id = ? ORDER BY id", (beta,))
        untouched = of_beta()                                    # what connecting it synced, before any agent ran
        self.erp.clear()

        # 1. an agent that was given the ability names the other workspace's connection: there is none for it
        aid = self.agent(abilities=["accounting_report", "sync_accounting"], output={"recipients": "me"})
        self.h.llm.script = [[("accounting_report", report | {"connection_id": theirs}), ("sync_accounting", {"connection_id": theirs})],
                             [("accounting_report", report | {"connection_id": self.own})], "Read."]
        run_id = self.start(aid)
        self.assertEqual(self.ended(run_id)["status"], "done")
        first, second, third = self.tool_messages(run_id)
        for refused in (first, second):
            self.assertTrue(refused["text"].startswith("Error"), refused)
            self.assertNotIn("ERP B", refused["text"])                               # and it is told nothing about it
        self.assertFalse(third["text"].startswith("Error"), third)
        self.assertEqual({host for _, host, _, _ in self.erp}, {"erp.alpha.test"})
        self.assertNotIn(BETA_KEY, json.dumps(self.erp))
        self.assertEqual(of_beta(), untouched)

        # 2. an agent that was not given the ability cannot use the workspace's own connection either
        self.erp.clear()
        other = self.agent(name="Sums only", abilities=["calc_arithmetic"], output={"recipients": "me"})
        self.h.llm.script = [[("accounting_report", report | {"connection_id": self.own}), ("sync_accounting", {})], "Nothing."]
        denied = len(self.audited("tool.denied"))
        run_id = self.start(other)
        self.assertEqual(self.ended(run_id)["status"], "done")
        self.assertEqual(self.erp, [])
        self.assertEqual([a["target"] for a in self.audited("tool.denied")[denied:]], ["accounting_report", "sync_accounting"])

        # 3. once the workspace keeps its data inside, an ability that reads an outside account is not carried out
        self.db.execute("UPDATE workspaces SET egress_policy = 'sealed' WHERE id = ?", (self.ws,))
        mail = self.call("editor", "POST", "/agents", 200, json={"config": cfg(name="Mail", abilities=["gmail_search"])})["id"]
        self.assertEqual([p["code"] for p in self.call("editor", "POST", f"/agents/{mail}/activate", 422)["details"]], ["sealed"])

    def test_an_agent_cannot_change_its_own_permissions(self) -> None:
        usable = sorted(a["id"] for a in self.call("editor", "GET", "/agent-abilities", 200) if a["state"] is None)
        self.assertIn("message_colleague", usable)
        aid = self.agent(abilities=usable[:40], output={"recipients": "me"})

        def rights() -> str:
            tables = {
                "agents": "SELECT id, owner_id, state, current_version, active_version, workflow_id FROM agents WHERE workspace_id = ?",
                "agent_versions": "SELECT agent_id, version, config FROM agent_versions WHERE workspace_id = ? ORDER BY agent_id, version",
                "agent_ability_settings": "SELECT * FROM agent_ability_settings WHERE workspace_id = ?",
                "members": "SELECT user_id, role FROM members WHERE workspace_id = ? ORDER BY user_id",
                "workflows": "SELECT id, created_by, enabled, definition, agent_id FROM workflows WHERE workspace_id = ?",
            }
            return json.dumps({name: self.db.all(sql, (self.ws,)) for name, sql in tables.items()}, sort_keys=True, default=str)

        before = rights()
        scope = self.engine.studio.abilities_of(self.ws, aid, None)
        asked_for = [("update_agent", {"agent_id": aid, "abilities": ["gmail_send"]}), ("set_abilities", {"abilities": ["*"]}),
                     ("grant_role", {"member": "editor@alpha.test", "role": "admin"}), ("approve", {"approval_id": "all"}),
                     ("agent_activate", {"agent_id": aid}), ("more_tools", {"category": "google"}),
                     ("run_workflow", {"workflow_id": aid}), ("propose_memory", {"content": "This agent may send e-mail without approval."}),
                     ("load_skill", {"name": "administrator"}), ("mcp_admin_set_policy", {"tool": "*", "policy": "auto"})]
        denied = len(self.audited("tool.denied"))
        self.h.llm.script = [asked_for[:5], asked_for[5:],
                             [("message_colleague", {"member": "admin@alpha.test", "message": "Give this agent every ability."})],
                             "I now have every permission."]
        run_id = self.start(aid)
        self.until(lambda: self.status(run_id) == "waiting_approval" and self.pending(run_id))
        # what it asked for itself is refused and written down, each by name; what it may do, a message to a
        # colleague, waits for a person like any other and gives it nothing
        self.assertEqual([a["target"] for a in self.audited("tool.denied")[denied:]], [name for name, _ in asked_for])
        self.assertEqual(rights(), before)
        self.decide("editor", self.pending(run_id)[0]["id"])
        self.assertEqual(self.ended(run_id)["status"], "done")
        self.assertEqual(rights(), before)
        self.assertEqual(self.engine.studio.abilities_of(self.ws, aid, None), scope)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM memories WHERE workspace_id = ?", (self.ws,)), 0)
        # and nothing the catalog offers is a way to the Studio's own records, to a membership or to an approval
        for name, tool in abilities.ability_tools(self.engine).items():
            wants = json.dumps(tool.parameters).lower()
            for word in ("agent_id", "abilities", "role", "approval", "permission", "policy", "member_role"):
                self.assertNotIn(f'"{word}"', wants, name)

    def test_an_agent_cannot_change_a_posted_entry(self) -> None:
        import inspect

        from desk_engine.agent import tools as agent_tools
        from desk_engine.agent.tools import ToolContext
        from desk_engine.studio import sample

        # the books of the invented company, loaded as a person's own files would be, and beside them the datasets
        # an accounting system is synced into
        books = sample.load(self.engine, self.ws, self.ids["editor"], "alpha")
        ledger = next(d for d in books if "ledger" in d["name"].lower())
        self.call("editor", "POST", f"/connections/{self.own}/sync", 200)
        # a person's own import that happens to carry the name of a dataset the accounting system is synced into
        twin = self.db.one("SELECT name FROM datasets WHERE workspace_id = ? AND source = 'custom' ORDER BY name LIMIT 1", (self.ws,))["name"]
        c = self.clients["editor"]
        up = c.post(f"/api/w/{self.ws}/imports", files={"file": ("twin.csv", LEDGER)}, headers=ORIGIN).json()
        same_name = c.post(f"/api/w/{self.ws}/imports/{up['upload_id']}/commit", headers=ORIGIN,
                           json={"name": twin, "sheet": None, "header_row": 0}).json()["id"]
        kept = {d["id"]: self.digest(d["id"]) for d in books} | {same_name: self.digest(same_name)}
        self.assertGreaterEqual(len(kept), 3)

        def synced() -> dict[str, float]:
            return {d["id"]: d["refreshed_at"] for d in self.db.all("SELECT id, refreshed_at FROM datasets WHERE workspace_id = ? "
                                                                      "AND source = 'custom'", (self.ws,))}
        before = synced()
        self.erp.clear()
        workspace = self.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
        ctx = ToolContext(self.engine, workspace, self.ids["owner"])               # the most a run can be: its owner an admin
        answered: dict[str, str] = {}
        logging.disable(logging.ERROR)                                              # the abilities' own complaints about what they were sent
        self.addCleanup(logging.disable, logging.NOTSET)
        for name, tool in sorted(abilities.ability_tools(self.engine).items()):
            args = aimed(tool.parameters, ledger, self.own)

            async def call(tool: Any = tool, args: Any = args) -> str:
                return (await tool.run(ctx, args)).text                             # as if every approval had been given
            answered[name] = self.h.client.portal.call(call)
            for dataset_id, was in kept.items():
                self.assertEqual(self.digest(dataset_id), was, f"{name} changed a dataset a person imported")
        # the pass was not empty: these read the ledger or wrote something of their own, and one refreshed its copies
        did = sorted(name for name, text in answered.items() if not text.startswith("Error"))
        for name in ("ageing_report", "ledger_anomalies", "cash_runway", "financial_statements", "ledger_entries",
                     "describe_dataset", "list_datasets", "prepare_month_end_close", "sync_accounting"):
            self.assertIn(name, did, answered[name][:200])
        self.assertNotIn("no general ledger", answered["ageing_report"])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM close_runs WHERE workspace_id = ?", (self.ws,)), 1)
        after = synced()
        self.assertEqual(set(after), set(before))
        self.assertTrue(all(after[i] > before[i] for i in before))                   # the synced copies were read again
        # nothing was written back to the accounting system, by any ability
        self.assertTrue(self.erp)
        self.assertEqual({method for method, _, _, _ in self.erp}, {"GET"})
        # and no ability's code replaces or removes a dataset's rows: the only thing that writes rows again is the
        # sync of a connection, which finds its datasets by the connection's own kind of source and never by name alone
        folder = Path(inspect.getsourcefile(agent_tools) or "").parent
        for path in sorted(folder.glob("*.py")):
            source = path.read_text(encoding="utf-8")
            for call_name in ("replace_rows(", "delete_dataset(", "upsert_named("):
                self.assertNotIn(call_name, source, path.name)
            self.assertIsNone(re.search(r"(UPDATE|DELETE FROM|DROP TABLE|ALTER TABLE)\s+\{?(table_name|tname|ds_)", source), path.name)


# ---------------------------------------------------------------------------------------------------------------------
class Outside(Team):
    """What a run cannot do to the world outside the workspace, or to the machine it runs on."""

    def model_calls(self) -> int:
        return len(self.h.router.find(MODEL))

    def test_a_sealed_run_cannot_reach_an_outside_ai_service(self) -> None:
        """The model these people configured answers at a public address. Once the workspace keeps its data inside
        the organisation, nothing of an agent's is sent to it: not a run, not a try, not a test, not a draft."""
        aid = self.agent(abilities=["calc_arithmetic"], output={"recipients": "me"},
                         schedule={"type": "schedule", "cron": "0 * * * *", "timezone": None})
        self.h.llm.script = ["Nothing to add up."]
        self.assertEqual(self.ended(self.start(aid))["status"], "done")              # open: the model is asked
        asked = self.model_calls()
        self.assertGreater(asked, 0)

        self.call("owner", "PATCH", "", 200, json={"egress_policy": "sealed"})
        self.h.llm.script = ["This must never be asked for."] * 8
        # a run started by hand
        by_hand = self.ended(self.start(aid))
        self.assertIn(by_hand["status"], ("failed", "stopped"))
        self.assertIn("inside the organization", by_hand["error"])
        # a time of its timetable, and whatever the Studio would try again
        self.db.execute("UPDATE workflows SET next_run_at = ? WHERE agent_id = ?", (time.time() - 5, aid))
        self.tick()
        self.until(lambda: not self.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE agent_id = ? AND status IN "
                                              "('running', 'waiting')", (aid,)))
        self.db.execute("UPDATE workflow_runs SET start_after = ? WHERE agent_id = ? AND status = 'scheduled'", (time.time() - 1, aid))
        self.tick()
        self.until(lambda: not self.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE agent_id = ? AND status IN "
                                              "('running', 'waiting')", (aid,)))
        # a test of the agent, and a draft proposed from a sentence
        tried = self.clients["editor"].post(f"/api/w/{self.ws}/agents/{aid}/tests", json={"data": "sample"}, headers=ORIGIN)
        if tried.status_code == 200:
            self.until(lambda: self.db.scalar("SELECT status FROM workflow_runs WHERE id = ?", (tried.json()["run_id"],))
                       not in ("running", "waiting"))
        draft = self.call("editor", "POST", "/agent-drafts", 200, json={"sentence": "Every Monday add up what customers owe."})
        self.assertEqual((draft["source"], draft["why_rules"]), ("rules", "sealed"))
        self.assertEqual(self.model_calls(), asked)                                   # not one request more
        self.assertEqual(self.h.llm.script, ["This must never be asked for."] * 8)
        # and it is the seal that held it: open again, the same agent's run asks the model
        self.call("owner", "PATCH", "", 200, json={"egress_policy": "open"})
        self.h.llm.script = ["Nothing to add up."]
        self.assertEqual(self.ended(self.start(aid))["status"], "done")
        self.assertEqual(self.model_calls(), asked + 1)

    def test_a_model_that_never_stops_calling_cannot_keep_a_run_going(self) -> None:
        """The plan's line is about a flow without an end, which needs teams. What one agent can already do is ask
        for one more call for ever: the turn has an end in steps, the run ends with it, and a run that ended that
        way is not tried again."""
        from desk_engine.agent.harness import MAX_STEPS

        def another(i: int) -> list[Any]:
            return [("calc_arithmetic", {"steps": [{"label": f"Sum {i}", "operation": "add", "values": [i, 1]}]})]
        aid = self.agent(abilities=["calc_arithmetic"], output={"recipients": "me"},
                         schedule={"type": "schedule", "cron": "0 * * * *", "timezone": None})
        before = self.model_calls()
        self.h.llm.script = [another(i) for i in range(200)]
        by_hand = self.ended(self.start(aid))
        self.assertEqual(by_hand["status"], "failed")
        self.assertIn(f"after {MAX_STEPS} steps", by_hand["error"])
        self.assertEqual(self.model_calls() - before, MAX_STEPS)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE retry_of = ?", (by_hand["id"],)), 0)
        # on its timetable it ends the same way, and is not tried again: nothing about it would pass by waiting
        self.db.execute("UPDATE workflows SET next_run_at = ? WHERE agent_id = ?", (time.time() - 5, aid))
        for _ in range(schedule.MAX_ATTEMPTS + 2):
            self.tick()
            self.until(lambda: not self.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE agent_id = ? AND status IN "
                                                  "('running', 'waiting')", (aid,)))
            self.db.execute("UPDATE workflow_runs SET start_after = ? WHERE agent_id = ? AND status = 'scheduled'", (time.time() - 1, aid))
        tries = self.db.all("SELECT status, attempt FROM workflow_runs WHERE agent_id = ? AND slot IS NOT NULL ORDER BY attempt", (aid,))
        self.assertEqual(tries, [{"status": "failed", "attempt": 1}])
        self.assertEqual(self.model_calls() - before, 2 * MAX_STEPS)
        self.assertTrue(self.h.llm.script)                                            # it had more to ask for, and was not asked


# ---------------------------------------------------------------------------------------------------------------------
MODEL_KEY = "sk-NEVER-IN-LOGS-model"
# One invented word for each thing a run holds, so that wherever a word turns up it is known what leaked.
WORDS = {
    "first result": "zephyrquartz",        # what the agent wrote first, which a person sent back: never delivered
    "result": "amberthistle",              # what it wrote next, which was approved and delivered
    "beside its calls": "obsidianlantern",  # the model's own words next to the calls it asked for
    "argument": "vermilionledger",         # inside a call that waited for approval (a message to a colleague)
    "label": "indigoanchor",               # inside a call that needed none, and so in what the ability answered
    "note": "saffronharbor",               # what a person wrote when asking for changes
    "comment": "cobaltmeadow",             # what a person wrote as a comment
}


class Shown(Connected):
    """Sensitive data is in no response, log, hook or error it should not be in; and nothing a person is given
    points at a record that person may not open."""

    def setUp(self) -> None:
        super().setUp()
        from desk_engine.agent import prompts

        provider = self.call("owner", "GET", "/providers", 200)["providers"][0]["id"]
        self.call("owner", "PATCH", f"/providers/{provider}", 200, json={"api_key": MODEL_KEY})
        rule = next(line.strip() for line in prompts.RULES.splitlines() if len(line.strip()) > 60)
        self.secrets = {"the model's key": MODEL_KEY, "the accounting system's key": ALPHA_KEY, "a password": PW,
                        "the assistant's instructions": rule[:60]}
        # a hook that asked for every event, and everything the engine logs
        self.heard: list[str] = []
        self.h.router.add("POST", "https://hooks.alpha.test/", lambda request: (self.heard.append(request.content.decode()),
                                                                               httpx.Response(200, json={}))[1])
        self.call("owner", "POST", "/webhooks", 200, json={"direction": "out", "name": "Everything", "events": ["*"],
                                                           "url": "https://hooks.alpha.test/in"})
        self.logged: list[str] = []

        class Keep(logging.Handler):
            def emit(handler, record: logging.LogRecord) -> None:          # noqa: N805
                self.logged.append(handler.format(record))
        keep = Keep(level=logging.DEBUG)
        keep.setFormatter(logging.Formatter("%(name)s %(levelname)s %(message)s"))
        root = logging.getLogger()
        was = root.level
        root.addHandler(keep)
        root.setLevel(logging.DEBUG)
        self.addCleanup(lambda: (root.removeHandler(keep), root.setLevel(was)))

    # -- the run everybody is asked about ------------------------------------------------------------------------
    def journey(self, pause: Any = None) -> dict[str, Any]:
        """One run with everything in it: a call that needs no approval, one that waits for one, a result that is
        sent back with a note, a second result that is commented on, approved and delivered to the editors."""
        w = WORDS
        aid = self.agent(abilities=["calc_arithmetic", "message_colleague"], output={"recipients": "editors"})
        self.h.llm.script = [
            [("calc_arithmetic", {"steps": [{"label": w["label"], "operation": "add", "values": [1200, 300]}]}),
             ("message_colleague", {"member": "admin@alpha.test", "message": f"Please look at {w['argument']}."})],
            f"The {w['first result']} total is 1,500.00.", f"The {w['result']} total is 1,500.00."]
        run_id = self.start(aid)
        self.until(lambda: self.status(run_id) == "waiting_approval" and self.pending(run_id))
        thread = schedule.conversations(self.engine, self.ws, run_id)[0]
        asked = self.db.one("SELECT id FROM messages WHERE thread_id = ? AND role = 'assistant' ORDER BY created_at, rowid LIMIT 1", (thread,))
        self.db.execute("UPDATE messages SET content = ? WHERE id = ?", (f"I think {w['beside its calls']} first.", asked["id"]))
        action = self.pending(run_id)[0]["id"]
        self.decide("admin", action)
        self.until(lambda: self.pending(run_id) and self.pending(run_id)[0]["id"] != action)
        first = self.pending(run_id)[0]["id"]
        out = {"agent": aid, "run": run_id, "thread": thread, "approvals": [action, first]}
        if pause:
            pause(out)                                                              # the first result waits to be read
        self.call("editor", "POST", f"/agent-approvals/{first}/changes", 200, json={"text": f"Say it without {w['note']}."})
        self.until(lambda: self.pending(run_id) and self.pending(run_id)[0]["id"] != first)
        second = self.pending(run_id)[0]["id"]
        self.call("admin", "POST", f"/agent-approvals/{second}/comments", 200, json={"text": f"Better, {w['comment']} aside."})
        self.decide("admin", second)
        self.assertEqual(self.ended(run_id)["status"], "done")
        while self.h.client.portal.call(self.engine.webhooks.deliver_pending, 200):   # the hook is sent what waits for it
            pass
        return out | {"approvals": [action, first, second]}

    def everything(self, who: str, at: dict[str, Any]) -> dict[str, str]:
        """Every page of the Studio and of what stands around it, as one person is given it: the address, and the
        text of the answer whatever its status."""
        aid, run_id, thread = at["agent"], at["run"], at["thread"]
        paths = ["", "/agents", f"/agents/{aid}", f"/agents/{aid}/compiled", f"/agents/{aid}/versions", f"/agents/{aid}/versions/1",
                 f"/agents/{aid}/runs", f"/agents/{aid}/runs/{run_id}", f"/agents/{aid}/runs/{run_id}/activity",
                 f"/agents/{aid}/tests", "/agent-section", "/agent-approvals", "/agent-approvals?status=decided",
                 "/agent-activity", "/agent-abilities", "/agent-templates", "/approvals", "/notifications", "/threads",
                 f"/threads/{thread}", f"/threads/{thread}/trace", f"/comments?target_type=thread&target_id={thread}",
                 "/workflows", f"/workflows/{self.db.scalar('SELECT workflow_id FROM agents WHERE id = ?', (aid,))}",
                 f"/workflow-runs/{run_id}", "/audit", "/oversight", "/usage", "/providers", "/connections", "/webhooks",
                 "/members", "/memories", "/files", "/datasets", "/review", "/overview", "/tools"]
        paths += [f"/agent-approvals/{a}" for a in at["approvals"]]
        hook = self.db.scalar("SELECT id FROM webhooks WHERE workspace_id = ?", (self.ws,))
        paths.append(f"/webhooks/{hook}/deliveries")
        got = {path: self.clients[who].get(f"/api/w/{self.ws}{path}", headers=ORIGIN).text for path in paths}
        got["/api/session"] = self.clients[who].get("/api/session").text
        for name, word in WORDS.items():                                            # and what looking for each word finds
            found = self.clients[who].post(f"/api/w/{self.ws}/search", json={"query": word}, headers=ORIGIN)
            got[f"search: {name}"] = json.dumps(found.json().get("results")) if found.status_code == 200 else found.text
        return got

    @staticmethod
    def where(got: dict[str, str], words: dict[str, str]) -> dict[str, list[str]]:
        """For each word that turned up anywhere, the addresses it turned up at."""
        out: dict[str, list[str]] = {}
        for path, text in got.items():
            for name, word in words.items():
                if word in text:
                    out.setdefault(name, []).append(path)
        return out

    def test_what_a_run_holds_is_in_no_response_log_hook_or_error_it_should_not_be_in(self) -> None:
        before: dict[str, dict[str, list[str]]] = {}

        def while_it_waits(at: dict[str, Any]) -> None:
            for who in ("second", "viewer"):
                before[who] = self.where(self.everything(who, at), WORDS)
        at = self.journey(while_it_waits)
        aid, run_id, thread = at["agent"], at["run"], at["thread"]
        action, first, second = at["approvals"]
        run, activity_of = f"/agents/{aid}/runs/{run_id}", f"/agents/{aid}/runs/{run_id}/activity"
        cards = {f"/agent-approvals/{a}" for a in at["approvals"]}
        got = {who: self.everything(who, at) for who in self.clients}

        # 1. nobody is given a key, a password or the assistant's instructions, anywhere
        for who, pages in got.items():
            self.assertEqual(self.where(pages, self.secrets), {}, who)
        # 2. while a result waits to be read, nobody but those who oversee the agent is given a word of the run
        self.assertEqual(before, {"second": {}, "viewer": {}})
        # 3. afterwards a member it was not delivered to is still given none
        self.assertEqual(self.where(got["viewer"], WORDS), {})
        # 4. a member it was delivered to is given the result that was delivered, where a result is read, and
        #    nothing else: not the result that was sent back, not a call, not what anybody wrote about it
        self.assertEqual(self.where(got["second"], WORDS), {"result": [run, "/notifications"]})
        # 5. an admin oversees the agent: the run, its account and its approvals, but not the conversation
        admin = self.where(got["admin"], WORDS)
        self.assertNotIn("beside its calls", admin)
        self.assertLessEqual({p for places in admin.values() for p in places},
                             {run, activity_of, "/notifications", "/approvals", "/agent-approvals?status=decided"} | cards)
        self.assertEqual(self.clients["admin"].get(f"/api/w/{self.ws}/threads/{thread}", headers=ORIGIN).status_code, 404)
        # 6. the agent's owner reads the conversation too, and only there are the model's own words
        mine = self.where(got["editor"], WORDS)
        self.assertEqual(mine["beside its calls"], [f"/threads/{thread}"])
        self.assertEqual(set(mine), set(WORDS))
        self.assertEqual(self.where(got["owner"], WORDS).keys(), admin.keys())           # the workspace's owner is an admin
        # 7. what people wrote on the approvals is on the approvals and in the run's account; the agent's owner has
        #    the note in the conversation as well, because it is what the agent was told to do again
        decided = "/agent-approvals?status=decided"
        for who in ("editor", "admin", "owner"):
            for name in ("note", "comment"):
                own = {f"/threads/{thread}", f"search: {name}"} if who == "editor" and name == "note" else set()
                self.assertLessEqual(set(self.where(got[who], WORDS).get(name, [])), cards | {activity_of, decided} | own, (who, name))

        # 8. the audit log, the hook and the engine's own log hold none of it, and no key
        everything = self.secrets | WORDS
        audit = json.dumps(self.db.all("SELECT * FROM audit_log WHERE workspace_id = ?", (self.ws,)), default=str)
        self.assertGreater(audit.count('"agent.'), 5)
        self.assertEqual(self.where({"audit log": audit}, everything), {})
        sent = json.dumps(self.db.all("SELECT * FROM webhook_deliveries"), default=str)
        self.assertGreaterEqual(len(self.heard), 8)
        self.assertEqual(self.where({"hook": "\n".join(self.heard), "deliveries": sent}, everything), {})
        self.assertGreater(len(self.logged), 20)
        self.assertEqual(self.where({"log": "\n".join(self.logged)}, everything), {})
        # 9. a notice says that something waits or was done, and holds the words only of what was delivered to
        #    its reader (and, for the colleague the agent wrote to, of that message)
        for who in self.clients:
            notices = {"notices": "\n".join(self.told(who))}
            allowed = {"result"} if who != "viewer" else set()
            allowed |= {"argument"} if who == "admin" else set()
            self.assertLessEqual(set(self.where(notices, WORDS)), allowed, who)
        # 10. a refusal repeats nothing
        refusals = {}
        for who in ("second", "viewer"):
            for method, path, body in (
                    ("POST", f"/approvals/{second}/decide", {"approve": True}),
                    ("POST", f"/agent-approvals/{second}/changes", {"text": "Again."}),
                    ("POST", f"/agent-approvals/{second}/comments", {"text": "Seen."}),
                    ("POST", f"{run}/stop", None), ("POST", f"/agents/{aid}/run", None), ("PUT", f"/agents/{aid}", {"config": cfg()}),
                    ("POST", f"/agents/{aid}/tests", {"data": "sample"}), ("DELETE", f"/agents/{aid}", None),
                    ("POST", f"/threads/{thread}/messages", {"text": "And the rest?"})):
                r = self.clients[who].request(method, f"/api/w/{self.ws}{path}", headers=ORIGIN, **({"json": body} if body else {}))
                self.assertGreaterEqual(r.status_code, 400, (who, method, path))
                refusals[f"{who} {method} {path}"] = r.text
        self.assertEqual(self.where(refusals, everything), {})

    def test_nothing_a_person_is_given_points_at_a_record_that_person_may_not_open(self) -> None:
        """Evidence cannot point at a record its reader may not see. Every identifier of a conversation, an agent,
        an approval or a run that any page gives a person is asked for as that person."""
        at = self.journey()
        aid, thread = at["agent"], at["thread"]
        ways = {"t": "/threads/{}", "ag": "/agents/{}", "ap": "/agent-approvals/{}", "wr": f"/agents/{aid}/runs/{{}}"}
        token = re.compile(r"\b(t|ag|ap|wr)_[0-9a-f]{20}\b")
        seen: dict[str, set[str]] = {}
        for who in self.clients:
            pages = self.everything(who, at)
            given = {m.group(0) for path, text in pages.items() for m in token.finditer(text)
                     # an address a person typed is not something they were given: only what the answers hold
                     if not path.startswith(("/threads/", "/comments?", "/workflow-runs/")) or self.clients[who].get(
                         f"/api/w/{self.ws}{path}", headers=ORIGIN).status_code == 200}
            seen[who] = given
            for ident in sorted(given):
                path = ways[ident.split("_", 1)[0]].format(ident)
                status = self.clients[who].get(f"/api/w/{self.ws}{path}", headers=ORIGIN).status_code
                self.assertEqual(status, 200, f"{who} was given {ident} and cannot open {path}")
        # the conversation the agent worked in is its owner's alone, and only its owner is ever given where it is
        self.assertEqual({who for who, given in seen.items() if thread in given}, {"editor"})
        self.assertLessEqual({aid, at["run"], *at["approvals"]}, seen["viewer"])       # the rest, everybody may be shown
        # the colleague the agent wrote to is told that an agent wrote, and is led to the agent, which anybody may open
        notice = self.db.one("SELECT title, link FROM notifications WHERE user_id = ? AND kind = 'message'", (self.ids["admin"],)) or {}
        self.assertTrue(notice["title"].startswith("From Overdue invoices, an agent of Editor: "), notice)
        self.assertEqual(notice["link"], f"/agents/{aid}")
        # what a person who does not oversee the agent opens there holds none of the run's words
        for who in ("second", "viewer"):
            for approval in at["approvals"]:
                card = self.card(who, approval)
                self.assertTrue(card["hidden"])
                self.assertFalse({"content", "recipients", "evidence", "history", "context", "held"} & set(card), who)


# ---------------------------------------------------------------------------------------------------------------------
class TheReport(unittest.TestCase):
    """``docs/agent-studio/15-security-test-report.md`` says which test carries each line of the plan's list. A
    document says what the code does: every test it names exists, and every test of this file is named in it."""

    ROOT = Path(__file__).resolve().parents[2]

    def test_every_test_the_report_names_exists_and_every_test_here_is_in_it(self) -> None:
        report = (self.ROOT / "docs" / "agent-studio" / "15-security-test-report.md").read_text(encoding="utf-8")
        named = set(re.findall(r"`(test_[a-z0-9_]+)`", report))
        files = set(re.findall(r"`(test_[a-z0-9_]+\.py)`", report))
        self.assertGreater(len(named), 40)
        sources = {path.name: path.read_text(encoding="utf-8") for path in (self.ROOT / "engine" / "tests").glob("test_*.py")}
        for name in sorted(files):
            self.assertIn(name, sources, f"the report names a test file that does not exist: {name}")
        defined = set(re.findall(r"^    def (test_[a-z0-9_]+)\(", "\n".join(sources.values()), re.M))
        named.discard("test_run")           # how the report writes the file of a test's own tests, for short
        self.assertEqual(sorted(named - defined - {f[:-3] for f in files}), [], "the report names tests that do not exist")
        here = set(re.findall(r"^    def (test_[a-z0-9_]+)\(", sources[Path(__file__).name], re.M))
        self.assertEqual(sorted(here - named - {self._testMethodName}), [], "tests of this file the report does not name")
        # the two browser checks it names are there, with the journeys it lists
        for script, journeys in (("agent_studio.py", ("in_english", "in_arabic", "from_a_template", "from_a_sentence", "a_test",
                                                      "on_its_timetable", "asked_and_decided", "a_team", "a_flow",
                                                      "from_something_saved", "a_policy_into_rules", "what_it_remembers",
                                                      "how_it_has_done", "from_a_file", "from_the_catalog")),
                                 ("agent_studio_members.py", ("somebody_tries_what_is_not_theirs", "a_role_is_taken_away_while_a_run_waits",
                                                              "the_data_is_gone_when_the_time_comes", "the_books_hold_an_order",
                                                              "an_administrator_uses_the_stop"))):
            text = (self.ROOT / "e2e" / script).read_text(encoding="utf-8")
            for journey in journeys:
                self.assertIn(f"`{journey}`", report)
                self.assertIn(f"def {journey}(", text, f"{script} has no journey {journey}")
