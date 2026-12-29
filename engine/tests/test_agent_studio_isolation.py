"""Agent Studio, the security pass of phase 2: agent isolation and flow security
(docs/agent-studio/15-security-test-report.md, "What the pass at the end of phase 2 found").

What going through teams, the flow, drafts from saved things, policies, memory and the counts again found, and what
their own tests had not held:

* every route of the Studio answers each kind of member as ``docs/agent-studio/09-api-reference.md`` says, and that
  document lists every route and no other;
* an agent that may search the workspace searches what the workspace shares and nothing that is its owner's alone:
  no conversation, and of memory what its version lets a run be told. A person's own search is what it was;
* a figure a model made up in one run is not found again by an agent that searches for it, and a figure found only
  in a memory is named as from memory;
* a step of a team's plan cannot search for what another step read or wrote;
* what a team's run holds is in nothing a member who does not oversee the team is given, and in no log, hook or
  audit entry.

Five people on a Team Server: the workspace's owner Olive, the editor whose agents these are, a second editor, an
admin and a viewer. Every name, key and figure is made up, and the model is a script.
"""

from __future__ import annotations

import json
import logging
import re
import time
import unittest
from pathlib import Path
from typing import Any

import httpx2 as httpx

from desk_engine.agent.knowledge_tools import NOT_FOR_AN_AGENT
from desk_engine.db import dumps
from desk_engine.routes.studio import router
from desk_engine.studio import schedule

from .test_agent_studio_approvals import ORIGIN, PW, cfg
from .test_agent_studio_flow import sends
from .test_agent_studio_policy import Policies
from .test_agent_studio_teams import Plans, step

CLEAN = "Nothing is more than 30 days overdue."
MADE_UP = "Northwind owes 99,999.99 in all."
LIMIT = "The credit limit of Northwind is 50,000."
OWN_NOTE = "My own note: the bonus pool for Northwind is 77,777.77."
UNREAD = {"before_delivery": False}
REFERENCE = Path(__file__).resolve().parents[2] / "docs" / "agent-studio" / "09-api-reference.md"
ROW = re.compile(r"^\| `(GET|POST|PUT|DELETE) ([^`]+)` \| (viewer|editor|admin) \|([^|]*)\|", re.M)
NOT_THEIRS = ("not_agent_owner", "approval_not_yours")
LEDGER = ("Date,Entry,Account,Description,Debit,Credit\n"
          "2026-11-03,JE-1,Sales,Invoice 1001 to Northwind,0,1200.00\n"
          "2026-11-03,JE-1,Receivables,Invoice 1001 to Northwind,1200.00,0\n").encode()


def shape(path: str) -> str:
    """A path with whatever names its parts taken out: the reference writes ``{id}`` where the router says ``{aid}``."""
    return re.sub(r"\{[^}]+\}", "{}", path)


def reference() -> dict[tuple[str, str], tuple[str, str]]:
    """The table of routes in the API reference: for each method and path, the least role and what else is needed."""
    text = REFERENCE.read_text(encoding="utf-8")
    table = text[text.index("## Routes"):text.index("An agent's approval is decided through")]
    return {(m.group(1), shape("/" + m.group(2))): (m.group(3), m.group(4).strip()) for m in ROW.finditer(table)}


def answered(least: str, also: str) -> dict[str, str]:
    """Who the reference says is answered, for the four members of the workspace: ``yes``, ``forbidden`` (the role
    is below the route's) or ``not_theirs`` (the agent is somebody else's, and an admin would not do or the caller
    is none)."""
    also = also.lower()
    overseers = also.startswith(("owner or admin", "owner of the agent or admin"))
    owner_only = (also.startswith("owner") and not overseers) or also.startswith("for a record's slot")
    if least == "admin":
        return {"viewer": "forbidden", "second": "forbidden", "editor": "forbidden", "admin": "yes"}
    out = {"viewer": "yes" if least == "viewer" else "forbidden", "second": "yes", "editor": "yes", "admin": "yes"}
    if overseers or owner_only:
        out["second"] = "not_theirs"
        if least == "viewer":
            out["viewer"] = "not_theirs"
    if owner_only:
        out["admin"] = "not_theirs"
    return out


# ---------------------------------------------------------------------------------------------------------------------
class EveryRoute(Policies):
    """Who is answered by each route of the Studio. The reference is the rule, and the engine is held to it."""

    def prepared(self) -> dict[str, str]:
        """An agent of the editor's with a run that finished, a result that waits to be read, a test that ended,
        and around it a document, a template and a workflow that a draft can be made from."""
        aid = self.agent()
        done, asked = self.waits(aid, [CLEAN])
        self.decide("admin", asked["id"])
        self.ended(done, "done")
        _, waiting = self.waits(aid, [CLEAN])
        self.h.llm.script = [CLEAN]
        test = self.call("editor", "POST", f"/agents/{aid}/tests", 200, json={"data": "sample"})["run_id"]
        self.until(lambda: self.status(test) in ("done", "failed"))
        flow = self.call("editor", "POST", "/workflows", 200, json={"name": "Monday receivables", "enabled": True, "definition": {
            "trigger": {"type": "schedule", "cron": "0 8 * * 1"},
            "steps": [{"id": "ask", "type": "agent", "name": "Ask", "prompt": "List who is more than 60 days late."}]}})["id"]
        # (a document is known by what it holds, so each of these is another one)
        policy = self.document(f"Expenses of {aid}.md", f"# Expenses\n\nEvery expense over SAR 5,000 needs a second approval. ({aid})\n")
        return {"aid": aid, "rid": done, "test": test, "version": "1", "slot": aid, "approval": waiting["id"], "flow": flow,
                "document": policy, "template": self.call("viewer", "GET", "/agent-templates", 200)[0]["id"]}

    def ask(self, who: str, method: str, path: str, at: dict[str, str]) -> tuple[int, str]:
        """One route asked by one person, with a body that fits it. The status, and the code of a refusal."""
        bodies: dict[tuple[str, str], dict[str, Any]] = {
            ("POST", "/agent-drafts"): {"sentence": "Every Monday list what is overdue."},
            ("POST", "/agent-policy-rules"): {"document": at["document"]},
            ("POST", "/agent-saved"): {"kind": "workflow", "id": at["flow"]},
            ("POST", "/agent-files"): {"file": {"format": "ofintech-desk-agent", "format_version": 1, "config": {
                "schema_version": 1, "name": f"Brought in by {who}", "abilities": ["calc_arithmetic"]}}},
            ("PUT", "/agent-working-copies/{slot}"): {"config": cfg(), "base_version": 1},
            ("PUT", "/agent-abilities/{name}"): {"enabled": True},
            ("POST", "/agents"): {"config": cfg(name=f"Made by {who}")},
            ("PUT", "/agents/{aid}"): {"config": cfg(description="Changed.")},
            ("POST", "/agents/{aid}/duplicate"): {},
            ("POST", "/agents/{aid}/tests"): {"data": "sample"},
            ("POST", "/agent-approvals/{approval}/changes"): {"text": "Shorter."},
            ("POST", "/agent-approvals/{approval}/comments"): {"text": "Looks fine."},
            ("POST", "/agent-stop"): {"note": f"Stopped by {who}"},
            ("PUT", "/agent-governance"): {"second_person": False},
            ("PUT", "/agent-retention"): {"days": None},
        }
        fill = at | {"name": at["template"] if "agent-templates" in path or "agent-catalog" in path else "calc_arithmetic"} \
            | ({"rid": at["test"]} if "/tests/" in path else {})
        self.h.llm.script = [CLEAN] * 4                     # whatever is started has something to say
        r = self.clients[who].request(method, f"/api/w/{self.ws}{path.format(**fill)}", headers=ORIGIN,
                                      **({"json": bodies[(method, path)]} if (method, path) in bodies else {}))
        return r.status_code, (r.json().get("error", "") if r.status_code >= 400 and r.content else "")

    def test_every_route_answers_each_member_as_the_reference_says(self) -> None:
        routes = sorted((next(iter(r.methods - {"HEAD"})), r.path.replace("/api/w/{ws}", "")) for r in router.routes)
        written = reference()
        # the reference lists every route of the Studio and no other: a route nobody wrote down is not served unseen
        self.assertEqual(sorted((m, shape(p)) for m, p in routes), sorted(written))
        self.assertGreaterEqual(len(routes), 54)
        rule = {(m, p): answered(*written[(m, shape(p))]) for m, p in routes}
        # the rule itself says something: there are routes for anybody, for editors, for an agent's owner alone,
        # for those who oversee it, and for admins
        self.assertEqual({tuple(sorted(r.items())) for r in rule.values()}, {tuple(sorted(x.items())) for x in (
            answered("viewer", ""), answered("editor", ""), answered("editor", "owner"), answered("editor", "owner or admin"),
            answered("viewer", "owner or admin"), answered("admin", ""))})

        def held(who: str, method: str, path: str, at: dict[str, str]) -> None:
            status, code = self.ask(who, method, path, at)
            expected = rule[(method, path)][who]
            if expected == "yes":
                # answered: done, or refused for the state things are in (409) or for what is missing (422), which
                # only somebody who may ask is told
                self.assertTrue(status < 400 or status in (409, 422), (who, method, path, status, code))
            elif expected == "forbidden":
                self.assertEqual((status, code), (403, "forbidden"), (who, method, path))
            else:
                self.assertEqual(status, 403, (who, method, path, code))
                self.assertIn(code, NOT_THEIRS, (who, method, path))

        # those who are refused are asked first, of an agent nobody has touched: what they are told must not
        # depend on the state it is in
        at = self.prepared()
        before = self.call("editor", "GET", f"/agents/{at['aid']}", 200)
        for who in ("viewer", "second"):
            for method, path in routes:
                held(who, method, path, at)
        after = self.call("editor", "GET", f"/agents/{at['aid']}", 200)
        self.assertEqual([after[k] for k in ("state", "current_version", "active_version", "config")],
                         [before[k] for k in ("state", "current_version", "active_version", "config")])
        # its owner and an admin, each with an agent of their own to ask about; what takes it away comes last
        last = ["/changes", "/comments", "/stop", "/pause", "/resume", "/archive", "/unarchive"]

        def late(route: tuple[str, str]) -> tuple[int, int]:
            method, path = route
            return (2, 0) if (method, path) == ("DELETE", "/agents/{aid}") else \
                (1, next((i for i, end in enumerate(last) if path.endswith(end)), 0)) if path.endswith(tuple(last)) else (0, 0)
        for who in ("editor", "admin"):
            mine = self.prepared()
            for method, path in sorted(routes, key=late):
                held(who, method, path, mine)

    def test_the_rule_is_read_from_the_reference_as_it_is_written(self) -> None:
        self.assertEqual(answered("editor", "owner; the agent is switched on and has no run under way"),
                         {"viewer": "forbidden", "second": "not_theirs", "editor": "yes", "admin": "not_theirs"})
        self.assertEqual(answered("editor", "owner of the agent or admin; the approval waits"),
                         {"viewer": "forbidden", "second": "not_theirs", "editor": "yes", "admin": "yes"})
        self.assertEqual(answered("viewer", "owner or admin"),
                         {"viewer": "not_theirs", "second": "not_theirs", "editor": "yes", "admin": "yes"})
        self.assertEqual(answered("editor", "for a record's slot: its owner")["admin"], "not_theirs")
        self.assertEqual(answered("editor", "the document is one of the workspace and has been read")["second"], "yes")
        self.assertEqual(answered("admin", ""), {"viewer": "forbidden", "second": "forbidden", "editor": "forbidden", "admin": "yes"})
        self.assertEqual(shape("/agents/{aid}/runs/{rid}"), shape("/agents/{id}/runs/{run}"))
        written = reference()
        self.assertEqual(written[("GET", "/agents/{}/performance")], ("viewer", "owner or admin"))
        self.assertEqual(written[("PUT", "/agent-abilities/{}")][0], "admin")


class WhatIsKeptForTheBuilder(Policies):
    def test_a_working_copy_holds_no_number_a_browser_could_not_read_back(self) -> None:
        mine = self.clients["editor"]
        kept = {"config": cfg(name="Half written"), "base_version": None}
        self.call("editor", "PUT", "/agent-working-copies/new", 200, json=kept)
        # a request written by hand can say "not a number" and "infinity", which a browser's own reader refuses.
        # Kept, the copy could not be given back and the builder would not open: so it is not kept
        for number in ("NaN", "Infinity", "-Infinity", "1e999"):
            body = '{"config": {"name": "x", "team": {"limits": {"calls": %s}}}, "base_version": null}' % number
            r = mine.put(f"/api/w/{self.ws}/agent-working-copies/new", content=body, headers=ORIGIN | {"content-type": "application/json"})
            self.assertEqual((r.status_code, r.json()["error"]), (422, "invalid"), (number, r.text))
        # what was kept before is still there, and is read back
        self.assertEqual(self.call("editor", "GET", "/agent-working-copies/new", 200)["config"], kept["config"])
        # and an agent's own configuration never held one: every number in it is of a kind that refuses them
        for config in ({"memory": {"use": True, "max_age_days": "NaN"}},):
            self.assertEqual(self.call("editor", "POST", "/agents", 422, json={"config": cfg() | config})["error"], "invalid")
        r = mine.post(f"/api/w/{self.ws}/agents", headers=ORIGIN | {"content-type": "application/json"},
                      content='{"config": {"name": "x", "responsibilities": ["Do it."], "abilities": ["calc_arithmetic"], '
                              '"output": {"recipients": "me"}, "memory": {"use": true, "max_age_days": NaN}}}')
        self.assertEqual(r.status_code, 422, r.text)

    def test_a_plan_is_not_saved_with_a_number_that_is_not_one(self) -> None:
        # the one number a person types into a plan that is not a whole one: what a figure of the books is held against
        plan = ('{"config": {"name": "Month end", "output": {"recipients": "me"}, "team": {"steps": ['
                '{"id": "owed", "kind": "data", "source": "receivables"}, '
                '{"id": "over", "kind": "notify", "to": "me", "text": "Old debts are over the limit.", "needs": ["owed"], '
                '"when": {"step": "owed", "figure": "over_30", "op": "gt", "value": %s}}]}}}')
        mine = self.clients["editor"]
        for number in ("NaN", "Infinity", "-Infinity", "1e999", "1e16"):
            r = mine.post(f"/api/w/{self.ws}/agents", content=plan % number, headers=ORIGIN | {"content-type": "application/json"})
            self.assertEqual((r.status_code, r.json()["error"]), (422, "invalid"), (number, r.text[:200]))
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM agents WHERE workspace_id = ?", (self.ws,)), 0)
        made = mine.post(f"/api/w/{self.ws}/agents", content=plan % "500000.5", headers=ORIGIN | {"content-type": "application/json"})
        self.assertEqual(made.status_code, 200, made.text[:200])
        self.assertEqual(made.json()["config"]["team"]["steps"][1]["when"]["value"], 500000.5)


# ---------------------------------------------------------------------------------------------------------------------
class Searching(Policies):
    """The five people, and what a run of an agent is answered when it searches the workspace."""

    def remember(self, who: str, content: str, **more: Any) -> str:
        return self.call(who, "POST", "/memories", 200, json={"content": content} | more)["id"]

    def said(self, run: str) -> list[dict[str, Any]]:
        """What was said in the conversation a run did its work in, in order."""
        rows = self.db.all("SELECT m.role, m.content, m.payload FROM messages m JOIN threads t ON t.id = m.thread_id WHERE "
                           "t.channel = ? ORDER BY m.created_at, m.rowid", (dumps({"type": "workflow", "run_id": run}),))
        return [{"role": r["role"], "content": r["content"], "payload": json.loads(r["payload"] or "{}")} for r in rows]

    def searcher(self, who: str = "editor", **over: Any) -> str:
        return self.agent(who, **({"name": "Searches", "abilities": ["search_workspace"], "output": {"recipients": "me"},
                                   "responsibilities": ["Say what is known about Northwind."]} | over))

    def found(self, aid: str, query: str, who: str = "editor", **more: Any) -> str:
        """What the search answers a run of the agent that asks it for ``query``."""
        self.h.llm.script = [[("search_workspace", {"query": query} | more)], "That is what I found."]
        run = self.start(aid, who)
        self.ended(run, "done")
        return next(m["content"] for m in self.said(run) if m["role"] == "tool")

    def talks(self, who: str, text: str, answer: str, **thread: Any) -> str:
        """A conversation of a person's own with the assistant."""
        t = self.call(who, "POST", "/threads", 200, json=thread)["id"]
        self.h.llm.script = [answer]
        self.call(who, "POST", f"/threads/{t}/messages", 200, json={"text": text})
        self.until(lambda: self.db.scalar("SELECT COUNT(*) FROM messages WHERE thread_id = ? AND role = 'assistant'", (t,)) == 1)
        return t


class WhatAnAgentSearches(Searching):
    def test_an_agent_searches_what_the_workspace_shares_and_nothing_that_is_its_owners_alone(self) -> None:
        # what is its owner's alone: a conversation only its owner opens, a memory saved as "only me", and the
        # conversation in which another agent of the same owner did its work
        private = self.talks("editor", "Northwind: note that Olive earns 55,555.55", "Noted.", visibility="private")
        shared = self.talks("editor", "Northwind pays on the 20th of each month", "Noted.")
        self.remember("editor", OWN_NOTE, scope="personal")
        other = self.agent(name="Makes it up", abilities=["calc_arithmetic"], output={"recipients": "me"},
                           responsibilities=["Say what Northwind owes."])
        self.h.llm.script = [MADE_UP]
        self.ended(self.start(other), "done")
        # what the workspace shares: a memory a person saved for everybody, and a dataset
        self.remember("admin", LIMIT)
        up = self.clients["editor"].post(f"/api/w/{self.ws}/imports", files={"file": ("northwind.csv", LEDGER)}, headers=ORIGIN).json()
        self.call("editor", "POST", f"/imports/{up['upload_id']}/commit", 200, json={"name": "Northwind ledger", "sheet": None, "header_row": 1})

        aid = self.searcher()
        answer = self.found(aid, "Northwind")
        self.assertIn(f"- [memory] Memory (workspace, fact): {LIMIT}", answer)
        self.assertIn("- [datasets] Northwind ledger", answer)
        for word in ("55,555.55", "77,777.77", "99,999.99", "20th", "[conversations]", "personal", private, shared):
            self.assertNotIn(word, answer, word)
        # it is told that no conversation was searched, so that it does not say it looked
        self.assertTrue(answer.endswith(NOT_FOR_AN_AGENT), answer)
        # asked for conversations and nothing else, it is answered with nothing; and its own earlier run is not found
        only = self.found(aid, "Northwind", sources=["conversations"])
        self.assertEqual(only, f"Nothing matched.\n{NOT_FOR_AN_AGENT}")
        self.assertNotIn("That is what I found", self.found(aid, "found"))
        # asked for something else than conversations, the answer does not speak of them
        self.assertEqual(self.found(aid, "Northwind", sources=["memory"]), f"- [memory] Memory (workspace, fact): {LIMIT} "
                         f"(open: memory?id={self.db.scalar('SELECT id FROM memories WHERE content = ?', (LIMIT,))})")
        # another editor's agent is answered the same: nothing of anybody's own
        theirs = self.found(self.searcher("second"), "Northwind", who="second")
        self.assertIn(LIMIT, theirs)
        self.assertNotIn("77,777.77", theirs)

    def test_a_persons_own_search_is_what_it_was(self) -> None:
        private = self.talks("editor", "Northwind: note that Olive earns 55,555.55", "Noted.", visibility="private")
        self.remember("editor", OWN_NOTE, scope="personal")
        self.remember("admin", LIMIT)
        # the same person, asking the assistant in a conversation of their own: their private conversation and their
        # own memory are theirs to find
        t = self.call("editor", "POST", "/threads", 200, json={})["id"]
        self.h.llm.script = [[("search_workspace", {"query": "Northwind"})], "Found."]
        self.call("editor", "POST", f"/threads/{t}/messages", 200, json={"text": "What do we know?"})
        self.until(lambda: self.db.scalar("SELECT COUNT(*) FROM messages WHERE thread_id = ? AND role = 'assistant' AND content = 'Found.'", (t,)) == 1)
        answer = self.db.scalar("SELECT content FROM messages WHERE thread_id = ? AND role = 'tool'", (t,))
        for word in ("55,555.55", "77,777.77", LIMIT, "[conversations]", private):
            self.assertIn(word, answer, word)
        self.assertNotIn(NOT_FOR_AN_AGENT, answer)
        # which conversations are an agent's is asked of the engine, and falls closed
        find = self.engine.studio.memories_an_agent_may_find
        self.assertIsNone(find(self.ws, t))                              # a person's own
        self.assertIsNone(find(self.ws, None))
        self.assertIsNone(find(self.ws, "t_nothing_of_the_kind"))
        aid = self.searcher()
        self.found(aid, "Northwind")
        run = self.db.scalar("SELECT id FROM workflow_runs WHERE agent_id = ? ORDER BY started_at DESC", (aid,))
        (thread,) = schedule.conversations(self.engine, self.ws, run)
        limit = self.db.scalar("SELECT id FROM memories WHERE content = ?", (LIMIT,))
        self.assertEqual(find(self.ws, thread), {limit})
        self.assertIsNone(find("ws_another", thread))                    # and of the workspace it is in
        # a run that is another workspace's is not looked up, whatever a conversation here says of it
        beta = self.clients["owner"].post("/api/workspaces", json={"name": "Beta Ltd", "base_currency": "SAR"}, headers=ORIGIN).json()["id"]
        self.db.execute("UPDATE workflow_runs SET workspace_id = ? WHERE id = ?", (beta, run))
        self.assertIsNone(find(self.ws, thread))
        self.db.execute("UPDATE workflow_runs SET workspace_id = ? WHERE id = ?", (self.ws, run))
        # a run whose version cannot be read finds no memory, and a run whose agent was deleted is still an agent's
        self.db.execute("UPDATE workflow_runs SET agent_version = 99 WHERE id = ?", (run,))
        self.assertEqual(find(self.ws, thread), set())
        self.db.execute("UPDATE workflow_runs SET agent_version = 1 WHERE id = ?", (run,))
        self.call("editor", "DELETE", f"/agents/{aid}", 204)
        self.assertEqual(find(self.ws, thread), set())

    def test_what_it_finds_of_memory_is_what_its_version_lets_a_run_be_told(self) -> None:
        new = self.remember("admin", LIMIT)
        old = self.remember("admin", "Northwind was given 45 days to pay in 2024.")
        self.db.execute("UPDATE memories SET updated_at = ? WHERE id = ?", (time.time() - 100 * 86_400, old))
        # a row written past the Desk, which refuses to save one: it holds what looks like a key
        planted = "sk-memory_test_token_0123456789abcdef"
        self.db.execute("INSERT INTO memories (id, workspace_id, scope, category, content, status, pinned, created_by, approved_by, "
                        "created_at, updated_at, use_count) SELECT 'mem_planted', workspace_id, scope, category, ?, status, 0, "
                        "created_by, approved_by, created_at, updated_at, 0 FROM memories WHERE id = ?",
                        (f"The Northwind portal key is {planted}", new))
        aid = self.searcher()
        answer = self.found(aid, "Northwind")
        self.assertIn(LIMIT, answer)
        self.assertIn("45 days", answer)
        self.assertNotIn(planted, answer)
        # a version that leaves out what nobody saved or changed in 30 days does not find the old one by searching
        config = cfg(name="Searches", abilities=["search_workspace"], output={"recipients": "me"},
                     responsibilities=["Say what is known about Northwind."])
        self.call("editor", "PUT", f"/agents/{aid}", 200, json={"config": config | {"memory": {"use": True, "max_age_days": 30}}})
        self.call("editor", "POST", f"/agents/{aid}/activate", 200)
        answer = self.found(aid, "Northwind")
        self.assertIn(LIMIT, answer)
        self.assertNotIn("45 days", answer)
        # and one that runs without memory finds none: searching is not a way round the switch
        self.call("editor", "PUT", f"/agents/{aid}", 200, json={"config": config | {"memory": {"use": False}}})
        self.call("editor", "POST", f"/agents/{aid}/activate", 200)
        self.assertEqual(self.found(aid, "Northwind"), f"Nothing matched.\n{NOT_FOR_AN_AGENT}")

    def test_a_figure_a_model_made_up_is_not_found_again_by_searching_for_it(self) -> None:
        first = self.agent(name="Makes it up", abilities=["calc_arithmetic"], output={"recipients": "me"},
                           responsibilities=["Say what Northwind owes."])
        self.h.llm.script = [MADE_UP]
        run = self.start(first)
        self.ended(run, "done")
        self.assertEqual(self.said(run)[-1]["payload"]["unverified_figures"], ["99,999.99"])
        # another agent of the same owner searches for it and says it again, to everybody and with no reading asked
        second = self.searcher(output={"recipients": "everyone"}, review=UNREAD, responsibilities=["Say what Northwind owes."])
        self.h.llm.script = [[("search_workspace", {"query": "Northwind owes"})], MADE_UP]
        run = self.start(second)
        self.until(lambda: self.status(run) == "waiting_approval" and self.pending(run))
        answer = next(m["content"] for m in self.said(run) if m["role"] == "tool")
        self.assertNotIn("99,999.99", answer)                           # the first agent's words were not there to find
        last = self.said(run)[-1]["payload"]
        self.assertEqual(([f["source"] for f in last["figure_provenance"]], last["unverified_figures"]),
                         (["unsupported"], ["99,999.99"]))
        # so it is not delivered unread: a person is asked, and the card names the figure
        (asked,) = self.pending(run)
        self.assertEqual(self.card("admin", asked["id"])["figures"], {"in_result": 1, "not_traced": ["99,999.99"], "not_traced_count": 1})
        self.assertEqual(self.delivered(), [])

    def test_a_figure_found_only_in_a_memory_is_named_as_from_memory(self) -> None:
        self.remember("admin", LIMIT)
        # its task shares no word with the memory, so the run is not told it; it finds it by searching
        aid = self.searcher(responsibilities=["Report the bank balance."])
        self.h.llm.script = [[("search_workspace", {"query": "credit limit Northwind"})], "The credit limit of Northwind is 50,000."]
        run = self.start(aid)
        self.ended(run, "done")
        account = self.call("editor", "GET", f"/agents/{aid}/runs/{run}/activity", 200)
        self.assertEqual(account["inputs"]["memory"]["told"], [])
        self.assertEqual(self.said(run)[-1]["payload"]["figure_provenance"], [{"figure": "50,000", "kind": "amount", "source": "memory"}])
        # a person approved the memory, so the figure is traced; it is named apart, as one a run was told would be
        self.assertEqual(self.call("editor", "GET", f"/agents/{aid}/runs/{run}", 200)["figures"],
                         {"in_result": 1, "not_traced": [], "not_traced_count": 0, "from_memory": ["50,000"]})
        # a figure that was only said in an earlier conversation is never traced, should an answer ever hold one
        from desk_engine.studio import figures
        thread = schedule.conversations(self.engine, self.ws, run)[0]
        row = self.db.one("SELECT id, payload FROM messages WHERE thread_id = ? AND role = 'assistant' ORDER BY created_at DESC, "
                          "rowid DESC LIMIT 1", (thread,)) or {}
        payload = json.loads(row["payload"]) | {"said_figures": ["7,250.50"]}
        self.db.execute("UPDATE messages SET payload = ? WHERE id = ?", (json.dumps(payload), row["id"]))
        self.assertEqual(figures.of_thread(self.engine, thread), {"in_result": 1, "not_traced": ["7,250.50"], "not_traced_count": 1,
                                                                  "from_memory": ["50,000"]})


# ---------------------------------------------------------------------------------------------------------------------
WORDS = {
    "first step": "zephyrquartz",          # what the first agent of the plan wrote
    "second step": "amberthistle",         # what the second wrote, having been handed the first's result
    "inside a call": "indigoanchor",       # in a call the first agent made, and so in what the ability answered
    "comment": "cobaltmeadow",             # what a person wrote on the reading in the middle of the plan
    "said beside": "obsidianlantern",      # the model's own words beside the call it asked for
}


class InATeam(Plans):
    """The five people, a model that answers each agent by its part, a hook that asked for every event, and
    everything the engine logs."""

    def setUp(self) -> None:
        super().setUp()
        self.sent: list[str] = []
        self.h.router.add("POST", "https://hooks.alpha.test/", lambda request: (self.sent.append(request.content.decode()),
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

    @staticmethod
    def where(got: dict[str, str], words: dict[str, str] = WORDS) -> dict[str, list[str]]:
        """For each word that turned up anywhere, the addresses it turned up at."""
        out: dict[str, list[str]] = {}
        for path, text in got.items():
            for name, word in words.items():
                if word in text:
                    out.setdefault(name, []).append(path)
        return out

    def everything(self, who: str, at: dict[str, Any]) -> dict[str, str]:
        """Every page of the Studio and of what stands around it, as one person is given it: the address, and the
        text of the answer whatever its status."""
        team, run = at["team"], at["run"]
        paths = ["", "/agents", "/agent-section", "/agent-approvals", "/agent-approvals?status=decided", "/agent-activity",
                 "/agent-abilities", "/agent-saved", "/approvals", "/notifications", "/threads", "/workflows", "/audit", "/oversight",
                 "/usage", "/webhooks", "/members", "/memories", "/files", "/datasets", "/review", "/overview",
                 f"/workflow-runs/{run}"]
        for aid, runs in [(team, [run]), *at["steps"].items()]:
            paths += [f"/agents/{aid}", f"/agents/{aid}/compiled", f"/agents/{aid}/versions", f"/agents/{aid}/versions/1",
                      f"/agents/{aid}/memory", f"/agents/{aid}/performance", f"/agents/{aid}/runs", f"/agents/{aid}/tests",
                      f"/agents/{aid}/estimate"]
            for r in runs:
                paths += [f"/agents/{aid}/runs/{r}", f"/agents/{aid}/runs/{r}/activity", f"/workflow-runs/{r}"]
        paths += [f"/agent-approvals/{a}" for a in at["approvals"]]
        paths += [x for t in at["threads"] for x in (f"/threads/{t}", f"/threads/{t}/trace", f"/comments?target_type=thread&target_id={t}")]
        hook = self.db.scalar("SELECT id FROM webhooks WHERE workspace_id = ?", (self.ws,))
        paths.append(f"/webhooks/{hook}/deliveries")
        got = {path: self.clients[who].get(f"/api/w/{self.ws}{path}", headers=ORIGIN).text for path in paths}
        for name, word in WORDS.items():                                    # and what looking for each word finds
            found = self.clients[who].post(f"/api/w/{self.ws}/search", json={"query": word}, headers=ORIGIN)
            got[f"search: {name}"] = json.dumps(found.json().get("results")) if found.status_code == 200 else found.text
        return got

    def journey(self, pause: Any = None) -> dict[str, Any]:
        """One run of a team with everything in it: an agent that calls an ability and writes a result, a second
        that is handed it and writes another, a reading in the middle that a person comments on and approves, a
        communication to the admins that waits for approval, and a report that goes to the editors."""
        w = WORDS
        first, second = self.member("first"), self.member("second")
        team = self.team([step("first", first), step("second", second, needs=["first"]),
                          step("read", needs=["second"], title="Read the note"), sends("tell", "admins", "read", "second")],
                         output={"recipients": "editors"})
        self.says("first", [("calc_arithmetic", {"steps": [{"label": w["inside a call"], "operation": "add", "values": [1200, 300]}]})],
                  f"The {w['first step']} total is 1,500.00.")
        self.says("second", f"A note about {w['second step']}.")
        run = self.start(team)
        self.until(lambda: self.status(run) == "waiting_approval" and self.pending(run))
        kids = {c["agent_id"]: c["id"] for c in self.children(run) if c["agent_id"] != team}
        threads = [t for r in kids.values() for t in schedule.conversations(self.engine, self.ws, r)]
        asked = self.db.one("SELECT id FROM messages WHERE thread_id = ? AND role = 'assistant' ORDER BY created_at, rowid LIMIT 1",
                            (threads[0],)) or {}
        self.db.execute("UPDATE messages SET content = ? WHERE id = ?", (f"I think {w['said beside']} first.", asked["id"]))
        reading = self.pending(run)[0]["id"]
        at = {"team": team, "run": run, "steps": {a: [r] for a, r in kids.items()}, "threads": threads, "approvals": [reading]}
        if pause:
            pause(at)                                                       # the reading in the middle waits
        self.call("admin", "POST", f"/agent-approvals/{reading}/comments", 200, json={"text": f"Fine, {w['comment']} aside."})
        self.decide("editor", reading)
        seen = {reading}
        while True:                                                         # the communication, then the report
            self.until(lambda: self.status(run) != "waiting_approval" or any(a["id"] not in seen for a in self.pending(run)))
            if self.status(run) != "waiting_approval":
                break
            (next_one,) = [a["id"] for a in self.pending(run) if a["id"] not in seen]
            seen.add(next_one)
            self.decide("admin", next_one)
        self.assertEqual(self.ended(run)["status"], "done")
        while self.h.client.portal.call(self.engine.webhooks.deliver_pending, 200):   # the hook is sent what waits for it
            pass
        return at | {"approvals": [reading, *sorted(seen - {reading})]}


class WhatATeamsRunHolds(InATeam):
    def test_a_step_of_a_plan_cannot_search_for_what_another_step_read(self) -> None:
        # two agents side by side: the plan hands the second nothing of the first
        first, second = self.member("first"), self.member("second")
        team = self.team([step("first", first), step("second", second)])
        self.says("first", f"Payroll for the month is {WORDS['first step']} 88,888.88.")
        gate = self.in_the_loop(__import__("asyncio").Event)
        self.says("second", ("hold", gate, [("search_workspace", {"query": f"Payroll {WORDS['first step']}"})]), "I found nothing.")
        run = self.start(team)
        self.until(lambda: self.stands(run).get("first") == "done")           # the first has written its result
        self.let(gate)
        self.assertEqual(self.ended(run)["status"], "done")
        (asked,) = [said for said in self.asked_of("second") if "88,888.88" in said] or [None]
        self.assertIsNone(asked)                                            # nothing it was told held the first one's words
        second_run = self.child(run, "second")["id"]
        (thread,) = schedule.conversations(self.engine, self.ws, second_run)
        answer = self.db.scalar("SELECT content FROM messages WHERE thread_id = ? AND role = 'tool'", (thread,))
        self.assertEqual(answer, f"Nothing matched.\n{NOT_FOR_AN_AGENT}")

    def test_what_a_teams_run_holds_is_in_nothing_a_member_who_does_not_oversee_it_is_given(self) -> None:
        before: dict[str, dict[str, list[str]]] = {}

        def while_it_waits(at: dict[str, Any]) -> None:
            for who in ("second", "viewer"):
                before[who] = self.where(self.everything(who, at))
        at = self.journey(while_it_waits)
        team, run = at["team"], at["run"]
        got = {who: self.everything(who, at) for who in self.clients}
        report = f"/agents/{team}/runs/{run}"
        # 1. while a reading in the middle of the plan waits, nobody but those who oversee the team is given a word
        self.assertEqual(before, {"second": {}, "viewer": {}})
        # 2. afterwards a member the report was not delivered to is still given none
        self.assertEqual(self.where(got["viewer"]), {})
        # 3. a member it was delivered to is given the report, where a result is read, and nothing else: not a
        #    step's own run, not a call, not what anybody wrote on an approval, not the model's words beside a call
        theirs = self.where(got["second"])
        self.assertEqual(set(theirs), {"first step", "second step"})
        self.assertLessEqual({p for places in theirs.values() for p in places}, {report, "/notifications"})
        # 4. an admin oversees the team: the run, its account, its approvals and the communication sent to the
        #    admins, but no conversation an agent worked in
        admin = self.where(got["admin"])
        self.assertNotIn("said beside", admin)
        for thread in at["threads"]:
            self.assertEqual(self.clients["admin"].get(f"/api/w/{self.ws}/threads/{thread}", headers=ORIGIN).status_code, 404)
        self.assertEqual(set(admin), set(WORDS) - {"said beside"})
        self.assertEqual(self.where(got["owner"]), admin)                   # the workspace's owner is an admin
        # 5. the team's owner reads the conversations too, and only there are the model's own words
        mine = self.where(got["editor"])
        self.assertEqual(set(mine), set(WORDS))
        self.assertEqual(mine["said beside"], [f"/threads/{at['threads'][0]}"])
        # nobody else is given anything out of a conversation an agent worked in, by opening it or by searching
        for who in ("owner", "admin", "second", "viewer"):
            places = {p for found in self.where(got[who]).values() for p in found}
            self.assertEqual({p for p in places if p.startswith(("/threads/", "/comments", "search:"))}, set(), who)
        # 6. the counts of how the team and its agents have done hold none of it, for anybody
        for who, pages in got.items():
            for path, text in pages.items():
                if path.endswith(("/performance", "/memory")):
                    self.assertEqual(self.where({path: text}), {}, (who, path))
        # 7. the audit log, the hook and the engine's own log hold none of it, and no password
        everything = WORDS | {"a password": PW}
        audit = json.dumps(self.db.all("SELECT * FROM audit_log WHERE workspace_id = ?", (self.ws,)), default=str)
        self.assertGreater(audit.count('"agent.'), 5)
        self.assertEqual(self.where({"audit log": audit}, everything), {})
        deliveries = json.dumps(self.db.all("SELECT * FROM webhook_deliveries"), default=str)
        self.assertGreaterEqual(len(self.sent), 6)
        self.assertEqual(self.where({"hook": "\n".join(self.sent), "deliveries": deliveries}, everything), {})
        self.assertGreater(len(self.logged), 20)
        self.assertEqual(self.where({"log": "\n".join(self.logged)}, everything), {})
        # 8. a notice holds the words only of what was delivered to its reader: the report for the editors, the
        #    communication for the admins
        for who in self.clients:
            notices = self.where({"notices": "\n".join(self.told(who))})
            self.assertLessEqual(set(notices), set() if who == "viewer" else {"first step", "second step"}, who)


if __name__ == "__main__":
    unittest.main()
