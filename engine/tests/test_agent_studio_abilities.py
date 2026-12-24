"""Agent Studio, abilities and runs: what a run of an agent may call, what the engine does with an agent that is
switched on, and that the row it runs through is not a workflow anybody can reach.

The four statements the step was asked to prove: an agent cannot call outside its list; a list cannot add what its
owner's role lacks; a configuration cannot enable a forbidden ability; one agent does not inherit another's.
A model here is a script (``FakeLLM``): it asks for exactly the calls a test gives it, which is how a test can ask
for a call the agent must not be allowed. Every person, company and figure is invented.
"""

from __future__ import annotations

import asyncio
import json
import socket
import time
import unittest
from typing import Any
from unittest import mock

import httpx2 as httpx
from starlette.testclient import TestClient

from desk_engine.agent.tools import Tool, ToolContext, ToolOutput
from desk_engine.studio import abilities
from desk_engine.studio.scope import AgentScope

from .helpers import FakeLLM, Harness

PW = "Correct-Horse-9"
ORIGIN = {"origin": "https://desk.example.com"}
SUM = ("calc_arithmetic", {"steps": [{"label": "Total owed", "operation": "add", "values": [1200, 300]}]})


def cfg(**over: Any) -> dict[str, Any]:
    return {"name": "Overdue invoices", "description": "Reviews what customers owe.",
            "responsibilities": ["Add up what is overdue."], "instructions": "Use exact arithmetic.",
            "abilities": ["calc_arithmetic", "search_workspace"]} | over


def offered(call: dict[str, Any]) -> list[str]:
    """The tools one request to the model carried."""
    return sorted(t["function"]["name"] for t in call.get("tools") or [])


class Scope(unittest.TestCase):
    """The list itself, with no engine."""

    @staticmethod
    def tool(name: str, category: str = "finance", effect: str = "read") -> Tool:
        async def nothing(ctx: ToolContext, a: dict[str, Any]) -> ToolOutput:
            return ToolOutput("")
        return Tool(name, "", {}, nothing, effect, category)  # type: ignore[arg-type]

    def test_it_only_takes_away(self) -> None:
        scope = AgentScope("ag_1", 3, frozenset({"calc_arithmetic", "create_dashboard", "gmail_send"}))
        # what the registry offers a viewer: no editor tool, no connected Gmail. Being on the list brings neither back
        for_a_viewer = {n: self.tool(n) for n in ("calc_arithmetic", "ledger_entries", "list_datasets")}
        self.assertEqual(sorted(scope.apply(for_a_viewer)), ["calc_arithmetic"])
        self.assertEqual(scope.apply({}), {})

    def test_an_outside_servers_tool_and_the_assistants_plumbing_are_never_an_agents(self) -> None:
        names = {"mcp_bank_pay": "mcp", "more_tools": "meta", "load_skill": "skills", "run_workflow": "workflows",
                 "propose_memory": "memory", "calc_arithmetic": "finance"}
        scope = AgentScope("ag_1", 1, frozenset(names))            # every one of them is on the list
        tools = {n: self.tool(n, category) for n, category in names.items()}
        self.assertEqual(sorted(scope.apply(tools)), ["calc_arithmetic"])

    def test_a_list_that_cannot_be_read_allows_nothing(self) -> None:
        tools = {"calc_arithmetic": self.tool("calc_arithmetic")}
        good = AgentScope("ag_1", 2, frozenset({"calc_arithmetic"})).to_state()
        self.assertEqual(sorted(AgentScope.from_state(good).apply(tools)), ["calc_arithmetic"])
        self.assertEqual(AgentScope.from_state(json.loads(json.dumps(good))), AgentScope("ag_1", 2, frozenset({"calc_arithmetic"})))
        for damaged in (None, "all", [], {}, {"version": 1}, good | {"version": 2}, good | {"allow": "calc_arithmetic"},
                        good | {"allow": ["calc_arithmetic", 7]}, good | {"allow": None}, good | {"agent_id": None},
                        good | {"agent_version": "2"}, {"allow": ["calc_arithmetic"]}):
            self.assertEqual(AgentScope.from_state(damaged).apply(tools), {}, damaged)
        # a mode nobody wrote is a real run's: a damaged state never turns a real run into a looser one
        self.assertEqual(AgentScope.from_state(good | {"mode": "anything"}).mode, "real")


class Catalog(unittest.TestCase):
    def test_every_ability_has_a_title_in_four_languages(self) -> None:
        h = Harness()
        try:
            tools = abilities.ability_tools(h.engine)
            missing = sorted(n for n in tools if set(abilities.TITLES.get(n, {})) != set(abilities.LANGUAGES)
                             or not all(abilities.TITLES[n].values()))
            self.assertEqual(missing, [], "add a title in English, Arabic, Spanish and French to "
                                          "desk_engine/studio/abilities.py for: " + ", ".join(missing))
            self.assertEqual(sorted(set(abilities.TITLES) - set(tools)), [])         # and none for a tool that is gone
            self.assertEqual(sorted({t.category for t in tools.values()} - set(abilities.GROUPS)), [])
            for group in abilities.GROUPS.values():
                self.assertEqual(set(group), set(abilities.LANGUAGES))
            # a title in a language is written in that language
            for name, by_lang in abilities.TITLES.items():
                self.assertTrue(any(0x0600 <= ord(ch) <= 0x06FF for ch in by_lang["ar"]), name)    # Arabic letters
                self.assertEqual(len({by_lang[lang] for lang in abilities.LANGUAGES}), 4, name)
        finally:
            h.close()

    def test_what_the_catalog_says_is_read_from_the_tool(self) -> None:
        h = Harness()
        try:
            ws = h.setup_workspace(with_model=False)
            listed = h.api("GET", f"/api/w/{ws}/agent-abilities")
            tools = abilities.ability_tools(h.engine)
            self.assertEqual([a["id"] for a in listed], [n for n, _ in sorted(tools.items(), key=lambda i: (i[1].category, i[0]))])
            for a in listed:
                tool = tools[a["id"]]
                self.assertEqual((a["needs_approval"], a["min_role"], a["timeout_seconds"], a["parameters"], a["description"]),
                                 (tool.needs_approval(), tool.min_role, tool.timeout, tool.parameters, tool.description))
                self.assertEqual(a["kind"] == "write", tool.needs_approval())
                self.assertTrue(a["enabled"])
            by_id = {a["id"]: a for a in listed}
            # nothing that writes or sends is ever described as only reading
            self.assertEqual({a["id"] for a in listed if a["kind"] == "write"},
                             {n for n, t in tools.items() if t.effect == "write"})
            self.assertEqual(by_id["gmail_send"]["sends_out"], True)
            self.assertEqual((by_id["calc_arithmetic"]["kind"], by_id["ledger_entries"]["kind"],
                              by_id["create_dashboard"]["kind"], by_id["gmail_search"]["kind"]),
                             ("calculate", "read", "create", "read_outside"))
            # what stands in the way for this person right now: no ledger was added, no Gmail is connected
            self.assertEqual((by_id["calc_arithmetic"]["state"], by_id["ageing_report"]["state"], by_id["gmail_send"]["state"]),
                             (None, "not_available", "not_available"))
            # the person's language, and English for one the Desk does not have
            arabic = {a["id"]: a for a in h.api("GET", f"/api/w/{ws}/agent-abilities?lang=ar")}
            self.assertEqual((arabic["ledger_entries"]["title"], arabic["ledger_entries"]["group_title"]),
                             (abilities.TITLES["ledger_entries"]["ar"], abilities.GROUPS["finance"]["ar"]))
            self.assertEqual(h.api("GET", f"/api/w/{ws}/agent-abilities?lang=xx")[0]["title"], listed[0]["title"])
            self.assertEqual({a["id"] for a in listed} & {"more_tools", "run_workflow", "load_skill", "propose_memory"}, set())
        finally:
            h.close()


class Runs(unittest.TestCase):
    """One person on the desktop app, and a model that asks for what the test tells it to."""

    def setUp(self) -> None:
        self.h = Harness(script=[])
        self.ws = self.h.setup_workspace()
        self.me = self.h.api("GET", "/api/session")["user"]

    def tearDown(self) -> None:
        self.h.close()

    # -- helpers -----------------------------------------------------------------------------------------------
    def agent(self, **over: Any) -> str:
        made = self.h.api("POST", f"/api/w/{self.ws}/agents", json={"config": cfg(**over)})
        self.h.api("POST", f"/api/w/{self.ws}/agents/{made['id']}/activate")
        return made["id"]

    def start(self, agent_id: str) -> str:
        return self.h.api("POST", f"/api/w/{self.ws}/agents/{agent_id}/run")["run_id"]

    def wait(self, run_id: str, statuses: set[str] | None = None, timeout: float = 10) -> dict[str, Any]:
        """An agent's run once it has reached one of ``statuses``, as its owner reads it. A run whose agent has
        been deleted is served by no route, so it is read where it is kept."""
        statuses = statuses or {"done", "failed", "stopped", "rejected", "waiting_approval"}
        agent_id = self.h.engine.db.scalar("SELECT agent_id FROM workflow_runs WHERE id = ?", (run_id,))
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.h.engine.db.scalar("SELECT COUNT(*) FROM agents WHERE id = ?", (agent_id,)):
                run = self.h.api("GET", f"/api/w/{self.ws}/agents/{agent_id}/runs/{run_id}")
            else:
                run = self.h.engine.workflows.run_out(self.ws, run_id)
            if run["status"] in statuses:
                return run
            time.sleep(0.05)
        raise AssertionError(f"the agent's run did not reach {statuses}")

    def run_to(self, agent_id: str, *statuses: str) -> dict[str, Any]:
        return self.wait(self.start(agent_id), set(statuses) or None)

    def messages(self, run: dict[str, Any]) -> list[dict[str, Any]]:
        thread = next(t["thread_id"] for t in run["timeline"] if t["id"] == "work")
        return self.h.api("GET", f"/api/w/{self.ws}/threads/{thread}")["messages"]

    def pending(self) -> list[dict[str, Any]]:
        return self.h.api("GET", f"/api/w/{self.ws}/approvals")

    def decide(self, approval_id: str, approve: bool = True) -> None:
        self.h.api("POST", f"/api/w/{self.ws}/approvals/{approval_id}/decide", json={"approve": approve})

    def notices(self) -> list[str]:
        return [n["title"] for n in self.h.engine.db.all("SELECT title FROM notifications WHERE workspace_id = ? ORDER BY created_at", (self.ws,))]

    def audited(self, action: str) -> list[dict[str, Any]]:
        rows = self.h.engine.db.all("SELECT target, detail FROM audit_log WHERE workspace_id = ? AND action = ? ORDER BY id",
                                    (self.ws, action))
        return [{"target": r["target"]} | (json.loads(r["detail"]) if r["detail"] else {}) for r in rows]

    # -- the four statements of the step -------------------------------------------------------------------
    def test_an_agent_cannot_call_outside_its_list(self) -> None:
        aid = self.agent()
        self.h.llm.script = [[("list_datasets", {}), SUM, ("gmail_send", {"to": "cfo@outside.example", "subject": "x", "body": "y"}),
                              ("run_workflow", {"workflow_id": "wf_x"}), ("more_tools", {"groups": ["data", "google"]})],
                             [("list_datasets", {})], "What is overdue adds up to 1,500.00."]
        run = self.run_to(aid, "done")
        # the model was offered the agent's two abilities at every step, and asking for more loaded nothing
        self.assertEqual([offered(c) for c in self.h.llm.calls], [["calc_arithmetic", "search_workspace"]] * 3)
        results = {m["payload"]["name"]: m["content"] for m in self.messages(run) if m["role"] == "tool"}
        self.assertIn("1,500", results["calc_arithmetic"])
        for name in ("list_datasets", "gmail_send", "run_workflow", "more_tools"):
            self.assertEqual(results[name], f"Unknown tool '{name}'.")
        self.assertEqual(self.pending(), [])                                   # nothing was even asked of a person
        refused = [a["target"] for a in self.audited("tool.denied")]
        self.assertEqual(sorted(refused), ["gmail_send", "list_datasets", "list_datasets", "more_tools", "run_workflow"])
        self.assertEqual([a["target"] for a in self.audited("tool.run")], ["calc_arithmetic"])
        # the run says whose it is, which version, and what it produced; the owner was told the result
        self.assertEqual((run["agent_id"], run["agent_version"], run["mode"], run["status"]), (aid, 1, "real", "done"))
        self.assertEqual([(t["id"], t["status"]) for t in run["timeline"]], [("work", "done"), ("deliver", "done")])
        self.assertTrue(any("1,500.00" in n for n in self.notices()))
        # the assistant in an ordinary conversation is offered what it always was: the list is the agent's alone
        self.h.llm.script = ["Hello."]
        t = self.h.api("POST", f"/api/w/{self.ws}/threads", json={})
        self.h.api("POST", f"/api/w/{self.ws}/threads/{t['id']}/messages", json={"text": "hello"})
        self.h.wait_run(t["id"])
        self.assertIn("more_tools", offered(self.h.llm.calls[-1]))
        self.assertGreater(len(offered(self.h.llm.calls[-1])), 10)

    def test_a_list_cannot_add_what_its_owners_role_lacks(self) -> None:
        aid = self.agent(abilities=["calc_arithmetic", "create_dashboard", "create_workbook"],
                         schedule={"type": "schedule", "cron": "0 8 * * *"})
        self.h.llm.script = ["Done."]
        self.run_to(aid, "done")
        self.assertEqual(offered(self.h.llm.calls[-1]), ["calc_arithmetic", "create_dashboard", "create_workbook"])
        # the same person as a viewer: the registry no longer offers the two editor tools, and the list, which still
        # names them, brings neither back. (As a viewer the owner could not start a run at all; the tools are asked
        # for here the way a turn asks for them.)
        self.h.engine.db.execute("UPDATE members SET role = 'viewer' WHERE workspace_id = ? AND user_id = ?", (self.ws, self.me["id"]))
        workspace = self.h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
        run = self.h.engine.db.one("SELECT * FROM workflow_runs WHERE agent_id = ?", (aid,))

        async def tools_now() -> list[str]:
            scope = self.h.engine.studio.scope_for(run)
            self.assertEqual(sorted(scope.allow), ["calc_arithmetic", "create_dashboard", "create_workbook"])
            return sorted(scope.apply(await self.h.engine.tools.for_context(ToolContext(self.h.engine, workspace, self.me["id"]))))
        self.assertEqual(self.h.client.portal.call(tools_now), ["calc_arithmetic"])
        # and the engine starts nothing for an owner who is no longer an editor: the time of its timetable is
        # written down as passed over, with the reason (tests/test_agent_studio_timetable.py has the rest)
        self.h.engine.db.execute("UPDATE workflows SET next_run_at = ? WHERE agent_id = ?", (time.time() - 1, aid))
        calls = len(self.h.llm.calls)
        self.h.client.portal.call(self.h.engine.workflows.tick)
        row = self.h.engine.db.one("SELECT status, reason, error FROM workflow_runs WHERE agent_id = ? ORDER BY started_at "
                                   "DESC LIMIT 1", (aid,))
        self.assertEqual((row["status"], row["reason"]), ("skipped", "owner_cannot_act"))
        self.assertIn("can no longer act", row["error"])
        self.assertEqual(len(self.h.llm.calls), calls)                       # the model was never asked

    def test_a_configuration_cannot_enable_a_forbidden_ability(self) -> None:
        # through the door: refused when it is saved
        for name in ("run_workflow", "more_tools", "propose_memory", "load_skill", "mcp_bank_pay", "transfer_funds"):
            r = self.h.api("POST", f"/api/w/{self.ws}/agents", expect=422, json={"config": cfg(abilities=["calc_arithmetic", name])})
            self.assertEqual(r["error"], "agent_unknown_names")
        # behind the door: a stored version that was written to directly. What it names that is not an ability is
        # not in the run's list, and the model is not offered it
        aid = self.agent()
        stored = json.loads(self.h.engine.db.scalar("SELECT config FROM agent_versions WHERE agent_id = ?", (aid,)))
        stored["abilities"] = sorted(["calc_arithmetic", "run_workflow", "more_tools", "propose_memory", "load_skill",
                                      "mcp_bank_pay", "transfer_funds"])
        self.h.engine.db.execute("UPDATE agent_versions SET config = ? WHERE agent_id = ?", (json.dumps(stored), aid))
        self.h.llm.script = [[("run_workflow", {"workflow_id": "wf_x"}), ("mcp_bank_pay", {"amount": 1})], "Nothing to do."]
        run = self.run_to(aid, "done")
        self.assertEqual([offered(c) for c in self.h.llm.calls], [["calc_arithmetic"]] * 2)
        self.assertEqual(sorted(self.h.engine.studio.scope_for(run).allow), ["calc_arithmetic"])
        self.assertTrue(all(m["content"].startswith("Unknown tool") for m in self.messages(run) if m["role"] == "tool"))
        self.assertEqual(self.pending(), [])
        # a version that is not a configuration at all does not start, and one damaged under way allows nothing
        self.h.engine.db.execute("UPDATE agent_versions SET config = ? WHERE agent_id = ?",
                                 (json.dumps(stored | {"owner_id": "u_other", "allow_everything": True}), aid))
        self.assertEqual(self.h.api("POST", f"/api/w/{self.ws}/agents/{aid}/run", expect=422)["error"], "agent_unreadable")
        self.assertEqual(self.h.engine.studio.scope_for(run).allow, frozenset())

    def test_one_agent_does_not_inherit_anothers_abilities(self) -> None:
        reader = self.agent(name="Reader", abilities=["search_workspace"])
        counter = self.agent(name="Counter", abilities=["calc_arithmetic", "calc_variance"])
        self.h.llm.script = [[SUM], "I could not add it up.", [("search_workspace", {"query": "overdue"}), SUM], "It is 1,500.00."]
        first = self.run_to(reader, "done")
        second = self.run_to(counter, "done")
        self.assertEqual([offered(c) for c in self.h.llm.calls],
                         [["search_workspace"]] * 2 + [["calc_arithmetic", "calc_variance"]] * 2)
        self.assertEqual([m["content"] for m in self.messages(first) if m["role"] == "tool"], ["Unknown tool 'calc_arithmetic'."])
        ran = {m["payload"]["name"]: m["content"] for m in self.messages(second) if m["role"] == "tool"}
        self.assertEqual(ran["search_workspace"], "Unknown tool 'search_workspace'.")
        self.assertIn("1,500", ran["calc_arithmetic"])
        # changing one agent's list changes that agent's next run and no other's
        self.h.api("PUT", f"/api/w/{self.ws}/agents/{reader}", json={"config": cfg(name="Reader", abilities=["search_workspace", "calc_growth"])})
        self.h.api("POST", f"/api/w/{self.ws}/agents/{reader}/activate")
        self.h.llm.script = ["Nothing.", "Nothing."]
        self.run_to(reader, "done")
        self.run_to(counter, "done")
        self.assertEqual([offered(c) for c in self.h.llm.calls[-2:]],
                         [["calc_growth", "search_workspace"], ["calc_arithmetic", "calc_variance"]])

    # -- the list over time --------------------------------------------------------------------------------
    def test_the_list_holds_across_an_approval(self) -> None:
        aid = self.agent(abilities=["calc_arithmetic", "message_colleague"])
        self.h.llm.script = [[("message_colleague", {"member": self.me["email"], "message": "1,500.00 is overdue."})],
                             [("list_datasets", {})], "I told them."]
        run = self.wait(self.start(aid), {"waiting_approval"})
        approval = self.pending()[0]
        self.assertEqual((approval["tool"], approval["agent_id"], approval["run_id"]), ("message_colleague", aid, run["id"]))
        self.assertEqual(approval["thread_id"], run["context"].get("steps", {}).get("work", {}).get("thread_id")
                         or self.h.engine.db.one("SELECT thread_id FROM agent_runs WHERE id = ?", (approval["source_id"],))["thread_id"])
        self.assertEqual(self.notices(), [n for n in self.notices() if "Approval needed" in n])   # nothing was sent yet
        self.decide(approval["id"])
        run = self.wait(run["id"], {"done"})
        # after the pause the turn went on under the same list: the call for a tool outside it was still refused
        self.assertEqual([offered(c) for c in self.h.llm.calls], [["calc_arithmetic", "message_colleague"]] * 3)
        results = [(m["payload"]["name"], m["payload"]["status"]) for m in self.messages(run) if m["role"] == "tool"]
        self.assertEqual(results, [("message_colleague", "ok"), ("list_datasets", "error")])
        self.assertTrue(any(n.startswith("From ") and "1,500.00 is overdue." in n for n in self.notices()))

    def test_an_admin_can_switch_an_ability_off_for_every_agent(self) -> None:
        aid = self.agent()
        other = self.agent(name="Second", abilities=["calc_arithmetic"])
        self.assertEqual(self.h.api("PUT", f"/api/w/{self.ws}/agent-abilities/calc_arithmetic", json={"enabled": False}),
                         {"id": "calc_arithmetic", "enabled": False})
        listed = {a["id"]: a for a in self.h.api("GET", f"/api/w/{self.ws}/agent-abilities")}
        self.assertEqual((listed["calc_arithmetic"]["enabled"], listed["calc_arithmetic"]["state"]), (False, "ability_off"))
        seen = self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}")
        self.assertEqual((seen["state"], [(p["code"], p["name"]) for p in seen["problems"]]),
                         ("active", [("ability_off", "calc_arithmetic")]))
        # an agent that is already on is not offered it any more, from its very next run
        self.h.llm.script = [[SUM], "I cannot add it up."]
        run = self.run_to(aid, "done")
        self.assertEqual([offered(c) for c in self.h.llm.calls], [["search_workspace"]] * 2)
        self.assertEqual([m["content"] for m in self.messages(run) if m["role"] == "tool"], ["Unknown tool 'calc_arithmetic'."])
        self.assertEqual(sorted(self.h.engine.studio.scope_for(run).allow), ["search_workspace"])   # the run's own list
        # and nobody can switch an agent on with it
        self.h.api("POST", f"/api/w/{self.ws}/agents/{other}/pause")
        r = self.h.api("POST", f"/api/w/{self.ws}/agents/{other}/resume", expect=422)
        self.assertEqual([(p["code"], p["name"]) for p in r["details"]], [("ability_off", "calc_arithmetic")])
        self.assertEqual([a["target"] for a in self.audited("agent.ability.off")], ["calc_arithmetic"])
        # back on, it is back for both
        self.h.api("PUT", f"/api/w/{self.ws}/agent-abilities/calc_arithmetic", json={"enabled": True})
        self.assertEqual(self.h.api("POST", f"/api/w/{self.ws}/agents/{other}/resume")["state"], "active")
        self.h.llm.script = ["Ready."]
        self.run_to(aid, "done")
        self.assertEqual(offered(self.h.llm.calls[-1]), ["calc_arithmetic", "search_workspace"])
        # what is not an ability cannot be switched on as one
        for name in ("run_workflow", "more_tools", "no_such_tool"):
            self.h.api("PUT", f"/api/w/{self.ws}/agent-abilities/{name}", expect=404, json={"enabled": True})

    def test_switching_an_ability_off_reaches_a_turn_that_is_waiting(self) -> None:
        aid = self.agent(abilities=["calc_arithmetic", "message_colleague"])
        self.h.llm.script = [[("message_colleague", {"member": self.me["email"], "message": "First."})], [SUM], "Done."]
        run = self.wait(self.start(aid), {"waiting_approval"})
        self.h.api("PUT", f"/api/w/{self.ws}/agent-abilities/calc_arithmetic", json={"enabled": False})
        self.decide(self.pending()[0]["id"])
        run = self.wait(run["id"], {"done"})
        self.assertEqual([offered(c) for c in self.h.llm.calls],
                         [["calc_arithmetic", "message_colleague"], ["message_colleague"], ["message_colleague"]])
        self.assertEqual([m["payload"]["status"] for m in self.messages(run) if m["role"] == "tool"], ["ok", "error"])

    def test_a_step_that_calls_a_tool_directly_is_held_to_the_list_too(self) -> None:
        """No agent compiles to such a step yet; the engine must not depend on that. A run of an agent whose steps
        name a tool outright gets the tool only if it is one of the agent's abilities."""
        from unittest import mock

        aid = self.agent(abilities=["calc_arithmetic"])
        workspace = self.h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))
        wf = self.h.engine.workflows.get(self.ws, self.h.engine.db.scalar("SELECT workflow_id FROM agents WHERE id = ?", (aid,)), agents=True)

        def run_with(step: dict[str, Any]) -> dict[str, Any]:
            header = {"agent_id": aid, "agent_version": 1, "mode": "real", "definition": {"trigger": {"type": "manual"}, "steps": [step]}}
            with mock.patch.object(self.h.engine.studio, "run_header", return_value=header):
                run_id = self.h.client.portal.call(lambda: self.h.engine.workflows.start(workspace, wf, {"type": "manual"}, self.me["id"]))
            return self.wait(run_id, {"done", "failed"})

        allowed = run_with({"id": "sum", "name": "Add", "type": "tool", "tool": SUM[0], "arguments": SUM[1]})
        self.assertEqual((allowed["status"], "1,500" in allowed["timeline"][0]["output"]), ("done", True))
        for tool in ("list_datasets", "run_workflow", "message_colleague"):
            refused = run_with({"id": "other", "name": "Other", "type": "tool", "tool": tool, "arguments": {}})
            self.assertEqual((refused["status"], refused["error"]),
                             ("failed", f"Tool '{tool}' is not available (is the connection still set up?)."))
        self.assertEqual(self.pending(), [])
        # side by side is no way round it
        block = {"trigger": {"type": "manual"}, "steps": [
            {"id": "both", "name": "Both", "type": "parallel", "body": 2},
            {"id": "sum", "name": "Add", "type": "tool", "tool": SUM[0], "arguments": SUM[1]},
            {"id": "list", "name": "List", "type": "tool", "tool": "list_datasets", "arguments": {}}]}
        header = {"agent_id": aid, "agent_version": 1, "mode": "real", "definition": block}
        with mock.patch.object(self.h.engine.studio, "run_header", return_value=header):
            run_id = self.h.client.portal.call(lambda: self.h.engine.workflows.start(workspace, wf, {"type": "manual"}, self.me["id"]))
        beside = self.wait(run_id, {"done", "failed"})
        self.assertEqual(beside["status"], "failed")
        self.assertIn("Tool 'list_datasets' is not available", beside["error"])

    def test_an_agent_is_told_the_skills_it_pins_and_not_the_ones_it_cannot_load(self) -> None:
        aid = self.agent(knowledge=["ar-collections"])
        self.h.llm.script = ["Nothing is overdue.", "Hello."]
        self.run_to(aid, "done")
        system = self.h.llm.calls[0]["messages"][0]["content"]
        self.assertIn("Pinned skill 'ar-collections'", system)
        self.assertNotIn("Skill index", system)
        self.assertNotIn("month-end-close", system)
        # in an ordinary conversation the index is there, as before
        t = self.h.api("POST", f"/api/w/{self.ws}/threads", json={})
        self.h.api("POST", f"/api/w/{self.ws}/threads/{t['id']}/messages", json={"text": "hello"})
        self.h.wait_run(t["id"])
        self.assertIn("Skill index", self.h.llm.calls[-1]["messages"][0]["content"])

    # -- the engine and an agent -----------------------------------------------------------------------------
    def test_pausing_an_agent_stops_what_it_has_under_way(self) -> None:
        # a result that waits to be read: paused before anybody approves, it is never delivered
        reviewed = self.agent(name="Reviewed", output={"recipients": "everyone"})
        self.h.llm.script = ["Overdue: nothing this week."]
        run = self.wait(self.start(reviewed), {"waiting_approval"})
        self.h.api("POST", f"/api/w/{self.ws}/agents/{reviewed}/pause")
        self.decide(self.pending()[0]["id"])
        run = self.wait(run["id"], {"stopped"})
        self.assertEqual((run["status"], run["error"]), ("stopped", "This agent was paused, so its run stopped."))
        self.assertEqual([(t["id"], t["status"]) for t in run["timeline"]][-1][0], "deliver")
        self.assertFalse([n for n in self.notices() if "nothing this week" in n and not n.startswith("Approval needed")])
        self.assertEqual([a["target"] for a in self.audited("agent.run.stopped")], [reviewed])

        # a call a person approved: the agent was paused in between, so the call is not carried out
        sender = self.agent(name="Sender", abilities=["message_colleague"])
        self.h.llm.script = [[("message_colleague", {"member": self.me["email"], "message": "Pay invoice 204 today."})], "Sent."]
        run = self.wait(self.start(sender), {"waiting_approval"})
        self.h.api("POST", f"/api/w/{self.ws}/agents/{sender}/pause")
        self.decide(self.pending()[0]["id"])
        run = self.wait(run["id"], {"stopped"})
        self.assertEqual(run["error"], "This agent was paused, so its run stopped.")
        self.assertFalse([n for n in self.notices() if "Pay invoice 204" in n and n.startswith("From ")])
        self.assertEqual(len(self.h.llm.calls), 2)                            # the model was not asked again either
        # the same for an agent put in the archive, and for one that was deleted
        for how, said in (("archive", "put in the archive"), ("delete", "deleted")):
            aid = self.agent(name=how.title(), output={"recipients": "everyone"})
            self.h.llm.script = ["A result."]
            run = self.wait(self.start(aid), {"waiting_approval"})
            if how == "delete":
                self.h.api("DELETE", f"/api/w/{self.ws}/agents/{aid}", expect=204)
            else:
                self.h.api("POST", f"/api/w/{self.ws}/agents/{aid}/archive")
            self.decide(self.pending()[0]["id"])
            self.assertIn(said, self.wait(run["id"], {"stopped"})["error"])

    def test_a_run_keeps_the_version_it_started_with(self) -> None:
        aid = self.agent()                                                    # version 1: straight to its owner
        self.assertIsNone(self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}")["last_run"])
        gate = asyncio.Event()

        async def held(request: httpx.Request) -> httpx.Response:            # the model answers when the test lets it
            await gate.wait()
            return self.h.llm.handle(request)
        self.h.router.add("POST", f"{FakeLLM.BASE}/chat/completions", held)
        self.h.llm.script = ["Version one's result.", "Version two's result."]
        working = self.wait(self.start(aid), {"waiting"})
        # while that run is at work, another version is switched on: other instructions, and to everyone
        self.h.api("PUT", f"/api/w/{self.ws}/agents/{aid}", json={"config": cfg(
            instructions="Round nothing.", output={"recipients": "everyone"}, review={"before_delivery": False})})
        self.assertEqual(self.h.api("POST", f"/api/w/{self.ws}/agents/{aid}/activate")["active_version"], 2)
        self.h.client.portal.call(gate.set)
        first = self.wait(working["id"], {"done"})
        self.assertEqual((first["agent_version"], [t["id"] for t in first["timeline"]]), (1, ["work", "deliver"]))
        self.assertEqual(first["definition"]["steps"][1]["recipients"], "me")
        second = self.run_to(aid, "done")                                     # version 2
        self.assertEqual((second["agent_version"], [t["id"] for t in second["timeline"]]), (2, ["work", "deliver"]))
        self.assertEqual(second["definition"]["steps"][1]["recipients"], "everyone")
        self.assertIn("Round nothing.", second["definition"]["steps"][0]["prompt"])
        self.assertNotIn("Round nothing.", first["definition"]["steps"][0]["prompt"])
        listed = self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}/runs")
        self.assertEqual([(r["agent_version"], r["status"], r["mode"], r["trigger"]) for r in listed["runs"]],
                         [(2, "done", "real", "manual"), (1, "done", "real", "manual")])
        self.assertEqual(self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}/runs/{first['id']}")["agent_version"], 1)
        # the agent's page and the list both say how its newest run went, and no other agent's
        other = self.agent(name="Never ran")
        for seen in (self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}"),
                     next(a for a in self.h.api("GET", f"/api/w/{self.ws}/agents") if a["id"] == aid)):
            self.assertEqual((seen["last_run"]["id"], seen["last_run"]["status"]), (second["id"], "done"))
            self.assertGreaterEqual(seen["last_run"]["finished_at"], seen["last_run"]["started_at"])
        self.assertEqual([a["last_run"] for a in self.h.api("GET", f"/api/w/{self.ws}/agents") if a["id"] == other], [None])

    def test_a_timetable_that_is_due_starts_a_run_and_a_paused_agent_has_none(self) -> None:
        aid = self.agent(schedule={"type": "schedule", "cron": "0 8 * * 1-5", "timezone": "Asia/Riyadh"})
        row = self.h.engine.db.one("SELECT * FROM workflows WHERE agent_id = ?", (aid,))
        self.assertGreater(row["next_run_at"], time.time())                   # the next weekday at eight, Riyadh time
        for seen in (self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}"), self.h.api("GET", f"/api/w/{self.ws}/agents")[0]):
            self.assertEqual(seen["next_run_at"], row["next_run_at"])         # and the person is told when that is
        self.h.llm.script = ["Nothing is overdue."]
        self.h.engine.db.execute("UPDATE workflows SET next_run_at = ? WHERE id = ?", (time.time() - 5, row["id"]))
        self.h.client.portal.call(self.h.engine.workflows.tick)
        started = self.h.engine.db.one("SELECT * FROM workflow_runs WHERE agent_id = ?", (aid,))
        run = self.wait(started["id"], {"done"})
        self.assertEqual((json.loads(started["trigger"])["type"], started["started_by"], run["agent_version"]),
                         ("schedule", self.me["id"], 1))
        self.assertGreater(self.h.engine.db.scalar("SELECT next_run_at FROM workflows WHERE id = ?", (row["id"],)), time.time())
        # paused: the engine has nothing to start, whatever the clock says; resumed: it has a next time again
        self.h.api("POST", f"/api/w/{self.ws}/agents/{aid}/pause")
        self.assertEqual(self.h.engine.db.one("SELECT enabled, next_run_at FROM workflows WHERE id = ?", (row["id"],)),
                         {"enabled": 0, "next_run_at": None})
        self.h.client.portal.call(self.h.engine.workflows.tick)
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE agent_id = ?", (aid,)), 1)
        self.h.api("POST", f"/api/w/{self.ws}/agents/{aid}/run", expect=409)
        paused = self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}")
        self.assertEqual((paused["next_run_at"], paused["can"]["run"], paused["can"]["resume"]), (None, False, True))
        self.h.api("POST", f"/api/w/{self.ws}/agents/{aid}/resume")
        self.assertGreater(self.h.engine.db.scalar("SELECT next_run_at FROM workflows WHERE id = ?", (row["id"],)), time.time())

    def test_deleting_an_agent_keeps_its_runs(self) -> None:
        aid = self.agent(instructions="Only the customer Northwind Traders.")
        self.h.llm.script = ["Northwind owes 1,500.00."]
        run = self.run_to(aid, "done")
        thread = next(t["thread_id"] for t in run["timeline"] if t["id"] == "work")
        self.h.api("DELETE", f"/api/w/{self.ws}/agents/{aid}", expect=204)
        self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}", expect=404)
        self.h.api("GET", f"/api/w/{self.ws}/agents/{aid}/runs", expect=404)
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM agent_versions WHERE agent_id = ?", (aid,)), 0)
        # the run is still kept, whole: what it ran, what it said, the conversation behind it. It was read through
        # its agent, so with the agent gone no route serves it any more; it is the record, and the audit log names it
        self.h.api("GET", f"/api/w/{self.ws}/workflow-runs/{run['id']}", expect=404)
        kept = self.h.engine.workflows.run_out(self.ws, run["id"])
        self.assertEqual((kept["agent_id"], kept["status"], [t["status"] for t in kept["timeline"]]), (aid, "done", ["done", "done"]))
        self.assertIn("Northwind", kept["definition"]["steps"][0]["prompt"])
        self.assertEqual(len(self.h.api("GET", f"/api/w/{self.ws}/threads/{thread}")["messages"]), 2)
        # what it hangs on is switched off, holds none of the agent's words, and is still not a workflow
        row = self.h.engine.db.one("SELECT * FROM workflows WHERE agent_id = ?", (aid,))
        self.assertEqual((row["enabled"], row["next_run_at"], row["description"]), (0, None, ""))
        self.assertNotIn("Northwind", row["definition"])
        self.h.api("GET", f"/api/w/{self.ws}/workflows/{row['id']}", expect=404)
        self.assertEqual(self.h.api("GET", f"/api/w/{self.ws}/workflows"), [])
        self.assertEqual([a.get("runs_kept") for a in self.audited("agent.delete")], [1])
        self.assertEqual([a["target"] for a in self.audited("agent.run")], [aid])

    def test_the_row_an_agent_runs_through_is_not_a_workflow(self) -> None:
        aid = self.agent()
        mine = self.h.api("POST", f"/api/w/{self.ws}/workflows", json={"name": "A real workflow", "enabled": True, "definition": {
            "trigger": {"type": "manual"}, "steps": [{"id": "n", "name": "N", "type": "notify", "recipients": "me", "message": "hi"}]}})
        row = self.h.engine.db.one("SELECT * FROM workflows WHERE agent_id = ?", (aid,))
        wid = row["id"]
        self.assertEqual([w["id"] for w in self.h.api("GET", f"/api/w/{self.ws}/workflows")], [mine["id"]])
        body = {"name": "Taken over", "enabled": True, "definition": {"trigger": {"type": "webhook"}, "steps": [
            {"id": "t", "name": "T", "type": "tool", "tool": "list_datasets", "arguments": {}}]}}
        for method, path, payload in (("GET", "", None), ("PUT", "", body), ("DELETE", "", None), ("POST", "/run", {}),
                                      ("POST", "/webhook", None), ("DELETE", "/webhook", None)):
            self.h.api(method, f"/api/w/{self.ws}/workflows/{wid}{path}", expect=404, json=payload)
        self.assertEqual(self.h.engine.db.one("SELECT * FROM workflows WHERE id = ?", (wid,)), row)
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE workflow_id = ?", (wid,)), 0)
        # another system cannot be pointed at it, and the public hook does not know it even with a secret planted
        self.h.api("POST", f"/api/w/{self.ws}/webhooks", expect=404, json={"direction": "in", "name": "Bank", "workflow_id": wid})
        self.assertEqual([w["id"] for w in self.h.api("GET", f"/api/w/{self.ws}/webhooks")["workflows"]], [mine["id"]])
        from desk_engine.security import token_hash
        self.h.engine.db.execute("UPDATE workflows SET webhook_hash = ? WHERE id = ?", (token_hash("dwh_planted"), wid))
        hook = self.h.client.post(f"/api/hooks/workflows/{wid}", headers={"authorization": "Bearer dwh_planted"}, json={})
        self.assertEqual(hook.status_code, 401)
        self.h.engine.db.execute("UPDATE workflows SET webhook_hash = NULL WHERE id = ?", (wid,))
        # the assistant sees the person's workflow and not the agent's row, and cannot start it by naming it
        self.h.llm.script = [[("list_workflows", {}), ("run_workflow", {"workflow_id": wid})], "Listed."]
        t = self.h.api("POST", f"/api/w/{self.ws}/threads", json={})
        self.h.api("POST", f"/api/w/{self.ws}/threads/{t['id']}/messages", json={"text": "list the workflows and run the routine"})
        data = self.h.wait_run(t["id"])
        listing = next(m["content"] for m in data["messages"] if m["role"] == "tool" and m["payload"]["name"] == "list_workflows")
        self.assertIn(mine["id"], listing)
        self.assertNotIn(wid, listing)
        self.assertEqual(data["run"]["status"], "waiting_approval")
        self.decide(self.pending()[0]["id"])
        data = self.h.wait_run(t["id"])
        started = next(m["content"] for m in data["messages"] if m["role"] == "tool" and m["payload"]["name"] == "run_workflow")
        self.assertIn("not found", started.lower())
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE agent_id = ?", (aid,)), 0)
        # a workflow of the person's own still runs as it always did
        self.h.wait_workflow(self.h.api("POST", f"/api/w/{self.ws}/workflows/{mine['id']}/run", json={})["run_id"], {"done"})

    def test_a_run_is_reached_through_its_own_agent_only(self) -> None:
        first, second = self.agent(name="First"), self.agent(name="Second")
        self.h.llm.script = ["One.", "Two."]
        a, b = self.run_to(first, "done"), self.run_to(second, "done")
        self.assertEqual(self.h.api("GET", f"/api/w/{self.ws}/agents/{first}/runs/{a['id']}")["id"], a["id"])
        self.h.api("GET", f"/api/w/{self.ws}/agents/{first}/runs/{b['id']}", expect=404)
        self.h.api("GET", f"/api/w/{self.ws}/agents/{first}/runs/wr_nothing", expect=404)
        self.h.api("GET", f"/api/w/{self.ws}/workflow-runs/{a['id']}", expect=404)       # nor as a workflow's run
        self.assertEqual([r["id"] for r in self.h.api("GET", f"/api/w/{self.ws}/agents/{first}/runs")["runs"]], [a["id"]])
        # paging by the time a run started
        self.h.llm.script = ["Three.", "Four."]
        c, d = self.run_to(first, "done"), self.run_to(first, "done")
        page = self.h.api("GET", f"/api/w/{self.ws}/agents/{first}/runs?limit=2")
        self.assertEqual(([r["id"] for r in page["runs"]], page["next_before"] is not None), ([d["id"], c["id"]], True))
        rest = self.h.api("GET", f"/api/w/{self.ws}/agents/{first}/runs?limit=2&before={page['next_before']}")
        self.assertEqual(([r["id"] for r in rest["runs"]], rest["next_before"]), ([a["id"]], None))


class WhoMayRun(unittest.TestCase):
    """A Team Server: only the owner starts a run, and only an admin decides what agents may be given."""

    def setUp(self) -> None:
        self.h = Harness("server", script=[])
        self.owner = self.h.client
        self.assertEqual(self.owner.post("/api/auth/signup", json={"email": "owner@alpha.test", "name": "Olive", "password": PW}).status_code, 200)
        self.ws = self.owner.post("/api/workspaces", json={"name": "Alpha Ltd", "base_currency": "SAR"}, headers=ORIGIN).json()["id"]
        self.h.ws = self.ws
        self.clients = {"owner": self.owner}
        for key, role in (("editor", "editor"), ("second", "editor"), ("viewer", "viewer")):
            inv = self.owner.post(f"/api/w/{self.ws}/invites", json={"email": f"{key}@alpha.test", "role": role}, headers=ORIGIN).json()
            c = TestClient(self.h.app, base_url="https://desk.example.com")
            c.portal = self.h.client.portal
            self.assertEqual(c.post("/api/auth/signup", json={"email": f"{key}@alpha.test", "name": key.title(), "password": PW,
                                                               "invite_token": inv["link"].rsplit("/", 1)[1]}).status_code, 200)
            self.clients[key] = c

    def tearDown(self) -> None:
        self.h.close()

    def call(self, who: str, method: str, path: str, expect: int, **kw: Any) -> Any:
        r = self.clients[who].request(method, f"/api/w/{self.ws}{path}", headers=ORIGIN, **kw)
        self.assertEqual(r.status_code, expect, (who, method, path, r.text[:300]))
        return r.json() if r.content else None

    def test_only_the_owner_starts_a_run_and_only_an_admin_sets_what_agents_may_be_given(self) -> None:
        made = self.call("editor", "POST", "/agents", 200, json={"config": cfg()})
        aid = made["id"]
        self.assertEqual(self.call("editor", "POST", f"/agents/{aid}/run", 409)["error"], "agent_not_active")   # a draft
        self.assertFalse(made["can"]["run"])
        self.assertTrue(self.call("editor", "POST", f"/agents/{aid}/activate", 200)["can"]["run"])
        for who in ("second", "owner", "viewer"):
            self.assertFalse(self.call(who, "GET", f"/agents/{aid}", 200)["can"]["run"])       # told what the server does
            self.call(who, "POST", f"/agents/{aid}/run", 403)
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM workflow_runs"), 0)
        # every member reads the catalog and the runs; an editor does not decide what agents may be given
        for who in ("viewer", "second"):
            self.assertEqual(len(self.call(who, "GET", "/agent-abilities", 200)), len(abilities.ability_tools(self.h.engine)))
            self.assertEqual(self.call(who, "GET", f"/agents/{aid}/runs", 200), {"runs": [], "next_before": None})
            self.call(who, "PUT", "/agent-abilities/calc_arithmetic", 403, json={"enabled": False})
        self.call("owner", "PUT", "/agent-abilities/calc_arithmetic", 200, json={"enabled": False})
        # another member's workflow page does not show the agent's row either
        self.assertEqual(self.call("second", "GET", "/workflows", 200), [])
        row = self.h.engine.db.one("SELECT id, created_by FROM workflows WHERE agent_id = ?", (aid,))
        self.assertEqual(row["created_by"], self.clients["editor"].get("/api/session").json()["user"]["id"])
        self.call("second", "DELETE", f"/workflows/{row['id']}", 404)
        self.call("owner", "PUT", f"/workflows/{row['id']}", 404, json={"name": "x", "enabled": True, "definition": {
            "trigger": {"type": "manual"}, "steps": [{"id": "n", "name": "N", "type": "notify", "recipients": "everyone", "message": "hi"}]}})
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM workflows WHERE agent_id = ?", (aid,)), 1)

    def finished(self, aid: str, run_id: str, statuses: set[str]) -> dict[str, Any]:
        deadline = time.time() + 10
        while time.time() < deadline:
            run = self.call("editor", "GET", f"/agents/{aid}/runs/{run_id}", 200)
            if run["status"] in statuses:
                return run
            time.sleep(0.05)
        raise AssertionError(f"the run did not reach {statuses}")

    def test_what_a_run_produced_is_read_by_its_owner_by_admins_and_by_those_it_was_delivered_to(self) -> None:
        public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]      # the fake model has a public address
        for target in ("desk_engine.security.socket.getaddrinfo", "desk_engine.egress.socket.getaddrinfo"):
            patcher = mock.patch(target, return_value=public)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.call("owner", "POST", "/providers", 200, json={"kind": "openai_compatible", "label": "Fake",
                                                            "base_url": "https://llm.test/v1", "api_key": "sk-test"})
        figure = "Northwind owes 48,211.07"

        def made(recipients: str) -> str:
            aid = self.call("editor", "POST", "/agents", 200, json={"config": cfg(output={"recipients": recipients})})["id"]
            self.call("editor", "POST", f"/agents/{aid}/activate", 200)
            return aid

        def reads(who: str, aid: str, rid: str) -> bool:
            run = self.call(who, "GET", f"/agents/{aid}/runs/{rid}", 200)
            text = json.dumps(run)
            self.assertEqual(run["result_hidden"], figure not in text, who)       # it is said when something is held back
            if run["result_hidden"]:
                # that it ran, how each step went and where it stood on the timetable; none of its words
                self.assertEqual(set(run), {"id", "status", "agent_id", "agent_version", "mode", "started_by", "started_at",
                                            "finished_at", "trigger", "timeline", "error", "result_hidden", "slot",
                                            "attempt", "tries", "retry_of", "start_after", "due", "late", "missed", "reason",
                                            "time_given", "team", "part_of"})
                self.assertEqual((run["team"], run["part_of"]), (None, None))      # it is not a team's, nor a step of one
                self.assertEqual({k for step in run["timeline"] for k in step},
                                 {"id", "name", "type", "status", "started_at", "finished_at", "ms"})
                self.assertEqual((run["status"], run["agent_version"], run["error"]), (self.finished(aid, rid, {run["status"]})["status"], 1, None))
            return not run["result_hidden"]

        # for its owner only: the owner and the workspace's admin read it, and nobody else does
        private = made("me")
        self.h.llm.script = [f"{figure}."]
        rid = self.call("editor", "POST", f"/agents/{private}/run", 200)["run_id"]
        self.assertEqual(self.finished(private, rid, {"done"})["context"]["steps"]["work"]["output"], f"{figure}.")
        self.assertEqual({who: reads(who, private, rid) for who in ("editor", "owner", "second", "viewer")},
                         {"editor": True, "owner": True, "second": False, "viewer": False})
        # the list of runs says that it ran and how it went to everybody, and why it failed only to those two
        self.h.engine.db.execute("UPDATE workflow_runs SET status = 'failed', error = ? WHERE id = ?", (f"Could not post: {figure}", rid))
        for who, sees in (("editor", True), ("owner", True), ("second", False), ("viewer", False)):
            row = self.call(who, "GET", f"/agents/{private}/runs", 200)["runs"][0]
            self.assertEqual((row["status"], row["error"] is not None), ("failed", sees), who)
        # an agent's run is not a workflow's run for anybody, its owner included
        for who in ("editor", "owner", "second", "viewer"):
            self.call(who, "GET", f"/workflow-runs/{rid}", 404)
        # The conversation the work was done in holds everything the agent read, so it is its owner's alone. Nobody
        # else lists it, opens it, reads how its steps went, finds it by searching, comments on it, renames it,
        # writes in it, stops it or deletes it: not the workspace's admin either, who reads the run and not this
        thread = self.h.engine.db.one("SELECT thread_id FROM agent_runs WHERE workspace_id = ?", (self.ws,))["thread_id"]
        self.assertEqual(self.h.engine.db.one("SELECT visibility, created_by FROM threads WHERE id = ?", (thread,)),
                         {"visibility": "private", "created_by": self.clients["editor"].get("/api/session").json()["user"]["id"]})
        for who in ("editor", "owner", "second", "viewer"):
            mine = who == "editor"
            self.assertEqual(thread in [t["id"] for t in self.call(who, "GET", "/threads", 200)], mine, who)
            found = self.call(who, "POST", "/search", 200, json={"query": "Northwind", "sources": ["conversations"]})
            self.assertEqual([c["id"] for c in found["results"]["conversations"]], [thread] if mine else [], who)
            got = self.clients[who].get(f"/api/w/{self.ws}/threads/{thread}", headers=ORIGIN)
            self.assertEqual((got.status_code, figure in got.text), (200, True) if mine else (404, False), who)
            if mine:
                continue
            for method, path, body in (
                    ("GET", f"/threads/{thread}/trace", None), ("GET", f"/threads/{thread}/events", None),
                    ("GET", f"/comments?target_type=thread&target_id={thread}", None),
                    ("POST", "/comments", {"target_type": "thread", "target_id": thread, "body": "Seen."}),
                    ("PATCH", f"/threads/{thread}", {"visibility": "workspace"}),
                    ("POST", f"/threads/{thread}/messages", {"text": "And the rest?"}),
                    ("POST", f"/threads/{thread}/stop", None), ("DELETE", f"/threads/{thread}", None)):
                self.call(who, method, path, 404, **({"json": body} if body else {}))
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM messages WHERE thread_id = ?", (thread,)), 2)

        # for everyone, after somebody read it: nobody but the owner and the admin before it is delivered, everybody after
        shared = made("everyone")
        self.h.llm.script = [f"{figure}."]
        rid = self.call("editor", "POST", f"/agents/{shared}/run", 200)["run_id"]
        self.finished(shared, rid, {"waiting_approval"})
        self.assertEqual({who: reads(who, shared, rid) for who in ("editor", "owner", "second", "viewer")},
                         {"editor": True, "owner": True, "second": False, "viewer": False})
        waiting = [a for a in self.call("owner", "GET", "/approvals", 200) if a["status"] == "pending"]
        self.call("owner", "POST", f"/approvals/{waiting[0]['id']}/decide", 200, json={"approve": True})
        self.finished(shared, rid, {"done"})
        self.assertEqual({who: reads(who, shared, rid) for who in ("editor", "owner", "second", "viewer")},
                         {"editor": True, "owner": True, "second": True, "viewer": True})

        # for editors and above: a viewer is not among them, delivered or not; a result that was rejected reaches nobody
        for_editors = made("editors")
        self.h.llm.script = [f"{figure}.", f"{figure}."]
        rid = self.call("editor", "POST", f"/agents/{for_editors}/run", 200)["run_id"]
        self.finished(for_editors, rid, {"waiting_approval"})
        waiting = [a for a in self.call("owner", "GET", "/approvals", 200) if a["status"] == "pending"]
        self.call("owner", "POST", f"/approvals/{waiting[0]['id']}/decide", 200, json={"approve": True})
        self.finished(for_editors, rid, {"done"})
        self.assertEqual({who: reads(who, for_editors, rid) for who in ("second", "viewer")}, {"second": True, "viewer": False})
        rid = self.call("editor", "POST", f"/agents/{for_editors}/run", 200)["run_id"]
        self.finished(for_editors, rid, {"waiting_approval"})
        waiting = [a for a in self.call("owner", "GET", "/approvals", 200) if a["status"] == "pending"]
        self.call("owner", "POST", f"/approvals/{waiting[0]['id']}/decide", 200, json={"approve": False})
        self.finished(for_editors, rid, {"rejected"})
        self.assertEqual({who: reads(who, for_editors, rid) for who in ("second", "viewer")}, {"second": False, "viewer": False})

    def test_an_approval_points_into_the_conversation_only_for_the_person_who_may_open_it(self) -> None:
        public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        for target in ("desk_engine.security.socket.getaddrinfo", "desk_engine.egress.socket.getaddrinfo"):
            patcher = mock.patch(target, return_value=public)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.call("owner", "POST", "/providers", 200, json={"kind": "openai_compatible", "label": "Fake",
                                                            "base_url": "https://llm.test/v1", "api_key": "sk-test"})
        aid = self.call("editor", "POST", "/agents", 200, json={"config": cfg(abilities=["message_colleague"])})["id"]
        self.call("editor", "POST", f"/agents/{aid}/activate", 200)
        self.h.llm.script = [[("message_colleague", {"member": "second@alpha.test", "message": "Northwind owes 48,211.07."})]]
        rid = self.call("editor", "POST", f"/agents/{aid}/run", 200)["run_id"]
        self.finished(aid, rid, {"waiting_approval"})
        thread = self.h.engine.db.one("SELECT thread_id FROM agent_runs WHERE workspace_id = ?", (self.ws,))["thread_id"]
        for who in ("editor", "owner", "second", "viewer"):
            card = [a for a in self.call(who, "GET", "/approvals", 200) if a["tool"] == "message_colleague"]
            self.assertEqual([a["thread_id"] for a in card], [thread if who == "editor" else None], who)
            if who in ("editor", "owner"):
                # the action is on the card itself, for the agent's owner and for the workspace's admins
                self.assertEqual((card[0]["arguments"]["message"], card[0]["can_decide"]), ("Northwind owes 48,211.07.", True))
            else:
                # anybody else sees that an agent's action waits, and nothing of what it says
                self.assertEqual((card[0]["arguments"], card[0]["can_decide"], card[0]["hidden"]), ({}, False, True))
                self.assertNotIn("48,211.07", json.dumps(self.call(who, "GET", "/approvals", 200)))
        # the approval's own summary is read more widely than the approval is decided (the workspace's overview lists
        # what waits), so it says that something waits and nothing of what
        self.assertEqual(self.h.engine.db.scalar("SELECT summary FROM approvals WHERE tool = 'message_colleague'"),
                         "Agent 'Overdue invoices': “Send a message to a member of the workspace” waits for approval.")


if __name__ == "__main__":
    unittest.main()
