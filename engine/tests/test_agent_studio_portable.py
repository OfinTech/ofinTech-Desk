"""Agent Studio: an agent as a file, taken out of one Desk and brought into another
(``desk_engine/studio/portable.py``; docs/agent-studio/07-agent-configuration-schema.md, "An agent as a file").

The plan's two lines for this step: an imported template cannot run code, and an import leaks nothing from where it
came. Around them: what a file holds and never holds, who may take one out and bring one in, that a file arrives as
a draft with nothing saved and nothing switched on, and that what the draft may do is decided where it arrives and
not by the file.

Two workspaces on one Team Server. Alpha has the people of the other Studio tests; Beta has Beth, who is in no
other workspace. Every name, key and figure is made up.
"""

from __future__ import annotations

import json
import re
import unittest
from typing import Any

from starlette.testclient import TestClient

from desk_engine.studio import portable, propose, saved
from desk_engine.studio.abilities import CALCULATE, READ, ability_tools, kind
from desk_engine.studio.config import MAX_ABILITIES, AgentConfig

from .test_agent_studio_approvals import ORIGIN, PW, Team, cfg

ZONE = "Europe/Madrid"
OWN_SKILL = "northwind-collections"
POLICY = {"text": "Every expense over SAR 5,000 needs a second approval.", "policy": "Travel policy of Alpha Ltd",
          "section": "Clause 7Q", "page": 2, "quote": "Zebra clause: every expense over SAR 5,000 needs a second approval."}
# what of Alpha a file must never hold, as text
OF_ALPHA = ("Alpha Ltd", "alpha.test", ZONE, OWN_SKILL, "Travel policy", "Clause 7Q", "Zebra clause", "everyone", "email",
            "A private note about version one")
AN_ID = re.compile(r"\b[a-z]{1,5}_[0-9a-f]{16,}\b")
A_TIME = re.compile(r"\b1[6-9]\d{8}(\.\d+)?\b")
HIDDEN = "\u200b\u202e\U000e0041\u2066"           # a zero-width space, an override, a tag character, an isolate


def a_file(**config: Any) -> dict[str, Any]:
    return {"format": portable.FORMAT, "format_version": portable.FORMAT_VERSION,
            "config": {"schema_version": 1, "name": "Overdue invoices", "responsibilities": ["Add up what is overdue."],
                       "abilities": ["calc_arithmetic", "search_workspace"]} | config}


class TwoDesks(Team):
    def setUp(self) -> None:
        super().setUp()
        owner = self.clients["owner"]
        self.beta = owner.post("/api/workspaces", json={"name": "Beta Ltd", "base_currency": "USD", "timezone": "America/New_York"},
                               headers=ORIGIN).json()["id"]
        inv = owner.post(f"/api/w/{self.beta}/invites", json={"email": "beth@beta.test", "role": "editor"}, headers=ORIGIN).json()
        beth = TestClient(self.h.app, base_url="https://desk.example.com")
        beth.portal = owner.portal
        self.assertEqual(beth.post("/api/auth/signup", json={"email": "beth@beta.test", "name": "Beth", "password": PW,
                                                              "invite_token": inv["link"].rsplit("/", 1)[1]}).status_code, 200)
        self.clients["beth"] = beth
        self.ids["beth"] = beth.get("/api/session").json()["user"]["id"]

    def there(self, who: str, method: str, path: str, expect: int, **kw: Any) -> Any:
        """A call in Beta."""
        r = self.clients[who].request(method, f"/api/w/{self.beta}{path}", headers=ORIGIN, **kw)
        self.assertEqual(r.status_code, expect, (who, method, path, r.text[:400]))
        return r.json() if r.content else None

    def everything(self) -> str:
        """An agent of Alpha with everything a configuration can hold; its id."""
        skill = self.call("editor", "POST", "/skills", 200, json={"name": OWN_SKILL, "description": "How Northwind is chased, step by step.",
                                                                     "body": "Call on day 30."})
        self.call("admin", "PUT", f"/skills/{skill['id']}/enabled", 200, json={"enabled": True})
        full = cfg(knowledge=["ar-collections", OWN_SKILL],
                   abilities=["ageing_report", "calc_arithmetic", "gmail_create_draft", "message_colleague", "search_workspace"],
                   schedule={"type": "schedule", "cron": "0 8 * * 1", "timezone": ZONE, "missed": "skip"},
                   output={"recipients": "everyone", "channels": ["in_app", "email"]}, review={"before_delivery": True},
                   memory={"use": True, "max_age_days": 90}, policy_rules=[POLICY])
        return self.call("editor", "POST", "/agents", 200, json={"config": full, "note": "A private note about version one"})["id"]

    def counts(self, ws: str) -> dict[str, int]:
        return {table: self.db.scalar(f"SELECT COUNT(*) FROM {table} WHERE workspace_id = ?", (ws,))    # noqa: S608
                for table in ("agents", "agent_versions", "workflows", "workflow_runs", "notifications", "approvals", "threads")}

    def refused(self, document: Any, code: str, who: str = "editor") -> dict[str, Any]:
        r = self.clients[who].post(f"/api/w/{self.ws}/agent-files", json={"file": document}, headers=ORIGIN)
        self.assertEqual((r.status_code, r.json()["error"]), (422, code), r.text[:300])
        return r.json()


class TakenOut(TwoDesks):
    def test_a_file_is_data_and_holds_what_means_the_same_in_any_desk_and_nothing_else(self) -> None:
        aid = self.everything()
        out = self.call("editor", "GET", f"/agents/{aid}/export", 200)
        self.assertEqual(sorted(out), ["file", "left_out", "name"])
        self.assertEqual(out["file"], {
            "format": "ofintech-desk-agent", "format_version": 1,
            "config": {"schema_version": 1, "name": "Overdue invoices", "description": "Reviews what customers owe.",
                       "responsibilities": ["Add up what is overdue."], "instructions": "Use exact arithmetic.",
                       "abilities": ["ageing_report", "calc_arithmetic", "gmail_create_draft", "message_colleague", "search_workspace"],
                       "knowledge": ["ar-collections"],
                       "schedule": {"type": "schedule", "cron": "0 8 * * 1", "missed": "skip"},
                       "memory": {"use": True, "max_age_days": 90}}})
        self.assertEqual(out["name"], "Overdue-invoices.agent.json")
        # what it left behind is said to the person who took it out, by what it is and how many, and is not in the file
        self.assertEqual(out["left_out"], [{"code": "own_skills", "count": 1}, {"code": "policy_rules", "count": 1},
                                           {"code": "timezone"}, {"code": "delivery"}])
        self.assertTrue({item["code"] for item in out["left_out"]} <= set(portable.LEFT_OUT))
        # nothing of the workspace, its people, the agent's history or anybody's identifiers, anywhere in the answer
        text = json.dumps(out, ensure_ascii=False)
        for part in (*OF_ALPHA, self.ws, aid, *self.ids.values()):
            self.assertNotIn(part, text)
        self.assertIsNone(AN_ID.search(text), text)
        self.assertIsNone(A_TIME.search(text), text)
        # an agent with nothing a file leaves behind says so, and one that runs when asked says that
        plain = self.call("editor", "POST", "/agents", 200, json={"config": cfg(output={"recipients": "me"})})["id"]
        out = self.call("editor", "GET", f"/agents/{plain}/export", 200)
        self.assertEqual((out["left_out"], out["file"]["config"]["schedule"], "memory" in out["file"]["config"]),
                         ([], {"type": "manual"}, False))
        # a result its owner reads first, though it goes to nobody else, is a part of who hears and is left behind
        careful = self.call("editor", "POST", "/agents", 200, json={"config": cfg(output={"recipients": "me"},
                                                                                     review={"before_delivery": True})})["id"]
        self.assertEqual(self.call("editor", "GET", f"/agents/{careful}/export", 200)["left_out"], [{"code": "delivery"}])

    def test_the_names_of_what_a_file_holds_are_the_configurations(self) -> None:
        # every part of a configuration is either carried or left behind on purpose: a part added to the schema
        # later fails here until somebody has decided which
        fields = set(AgentConfig.model_fields)
        self.assertTrue(set(portable.CARRIED) <= fields)
        self.assertEqual(fields - set(portable.CARRIED), {"output", "review", "policy_rules", "team"})
        # beside its configuration a file may say of itself and hold its words in other languages (the catalog's files do)
        self.assertEqual(portable.TOP, ("format", "format_version", "config", "about", "translations", "signature"))
        self.assertEqual(portable.WORDS, ("name", "description", "responsibilities", "instructions"))
        self.assertLess(set(portable.WORDS), set(portable.CARRIED))
        self.assertFalse(set(portable.QUESTION_CODES) & (set(propose.QUESTION_CODES) | set(saved.QUESTION_CODES)))

    def test_a_file_is_called_by_the_letters_of_its_agents_name(self) -> None:
        for name, called in (("Overdue invoices", "Overdue-invoices"), ("متابعة الذمم المدينة", "متابعة-الذمم-المدينة"),
                             ("../../etc/passwd", "etc-passwd"), ("***", "agent"), ("A" * 200, "A" * 60),
                             ("Q3: cash & bank (v2).json", "Q3-cash-bank-v2-json")):
            self.assertEqual(portable.file_name(name), called + ".agent.json")

    def test_taking_one_out_is_for_those_who_can_make_one_and_is_written_down_without_its_words(self) -> None:
        aid = self.everything()
        # a viewer reads the agent on its page and takes no file; a member of another workspace does not find it
        self.assertFalse(self.call("viewer", "GET", f"/agents/{aid}", 200)["can"]["export"])
        self.call("viewer", "GET", f"/agents/{aid}/export", 403)
        self.there("beth", "GET", f"/agents/{aid}/export", 404)
        self.there("owner", "GET", f"/agents/{aid}/export", 404)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'agent.export'"), 0)
        # any editor can, as any editor can make a copy; so can an admin
        for who in ("editor", "second", "admin"):
            self.assertTrue(self.call(who, "GET", f"/agents/{aid}", 200)["can"]["export"])
            out = self.call(who, "GET", f"/agents/{aid}/export", 200)
        rows = self.db.all("SELECT user_id, target, detail, resource_type FROM audit_log WHERE action = 'agent.export' ORDER BY rowid")
        self.assertEqual([(r["user_id"], r["target"], r["resource_type"]) for r in rows],
                         [(self.ids[who], aid, "agent") for who in ("editor", "second", "admin")])
        self.assertEqual(json.loads(rows[0]["detail"]), {"version": 1, "sha256": portable.digest(out["file"])})
        self.assertNotIn("Overdue", " ".join(r["detail"] for r in rows))
        # the newest version is what is taken out
        self.call("editor", "PUT", f"/agents/{aid}", 200, json={"config": cfg(name="Overdue invoices, weekly")})
        newer = self.call("editor", "GET", f"/agents/{aid}/export", 200)
        self.assertEqual((newer["file"]["config"]["name"], newer["name"]), ("Overdue invoices, weekly", "Overdue-invoices-weekly.agent.json"))

    def test_a_team_is_not_taken_out_or_brought_in(self) -> None:
        team = self.call("editor", "POST", "/agents", 200, json={"config": {"name": "Close team", "team": {"steps": [
            {"id": "tell", "kind": "notify", "to": "me", "text": "The close is done."}]}}})
        self.assertFalse(self.call("editor", "GET", f"/agents/{team['id']}", 200)["can"]["export"])
        r = self.clients["editor"].get(f"/api/w/{self.ws}/agents/{team['id']}/export", headers=ORIGIN)
        self.assertEqual((r.status_code, r.json()["error"]), (422, "agent_file_team"))
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'agent.export'"), 0)
        plan = self.call("editor", "GET", f"/agents/{team['id']}", 200)["config"]["team"]
        self.refused(a_file(team=plan), "agent_file_team")


class BroughtIn(TwoDesks):
    def test_a_file_arrives_as_a_draft_with_nothing_saved_and_is_never_switched_on_by_itself(self) -> None:
        before = self.counts(self.beta)
        out = self.there("beth", "POST", "/agent-files", 200, json={"file": a_file(
            schedule={"type": "schedule", "cron": "0 8 * * 1", "missed": "run"})})
        self.assertEqual((out["source"], out["ignored"], out["why_rules"]), ("file", [], None))
        # reading it made no agent, no version, no workflow, no run and no notice
        self.assertEqual(self.counts(self.beta), before)
        # the draft is saved by a person, as any draft is, and is then a draft: not switched on, with no timetable
        # of the Desk's behind it, however the file said it runs
        made = self.there("beth", "POST", "/agents", 200, json={"config": out["config"]})
        row = self.db.one("SELECT * FROM agents WHERE id = ?", (made["id"],))
        self.assertEqual((row["state"], row["active_version"], row["workflow_id"], row["owner_id"], row["current_version"]),
                         ("draft", None, None, self.ids["beth"], 1))
        self.assertIn(made["state"], ("draft", "ready"))
        self.assertIsNone(made["next_run_at"])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM workflows WHERE workspace_id = ?", (self.beta,)), before["workflows"])
        # the scheduler's round starts nothing of it
        self.h.client.portal.call(self.engine.workflows.tick)
        self.assertEqual(self.counts(self.beta)["workflow_runs"], 0)

    def test_what_it_may_do_is_decided_where_it_arrives_and_not_by_the_file(self) -> None:
        tools = ability_tools(self.engine)
        kinds = {name: kind(tool) for name, tool in tools.items()}
        self.there("owner", "PUT", "/agent-abilities/list_datasets", 200, json={"enabled": False})
        self.there("owner", "PUT", "/skills/builtin:ar-collections/enabled", 200, json={"enabled": False})
        names = sorted(kinds)
        ticked_in_all: set[str] = set()
        for start in range(0, len(names), MAX_ABILITIES):
            asked = names[start:start + MAX_ABILITIES]
            out = self.there("beth", "POST", "/agent-files", 200, json={"file": a_file(abilities=asked)})
            by_code = {q["code"]: q for q in out["questions"]}
            ticked = out["config"]["abilities"]
            ticked_in_all |= set(ticked)
            # ticked: only what reads the workspace's own data or calculates
            self.assertTrue(all(kinds[name] in (READ, CALCULATE) for name in ticked), ticked)
            self.assertEqual(by_code["check_abilities"]["names"], ticked)
            # everything that creates, changes, sends or reaches outside is named for the person and not ticked
            others = [name for name in asked if kinds[name] not in (READ, CALCULATE)]
            self.assertEqual(by_code.get("abilities_to_choose", {}).get("names", []), others)
            self.assertFalse(set(others) & set(ticked))
            # what is ticked with nothing to work on yet is said
            self.assertTrue(set(by_code.get("abilities_not_yet", {}).get("names", [])) <= set(ticked))
            if "list_datasets" in asked:
                self.assertEqual(by_code["abilities_not_usable"]["names"], ["list_datasets"])    # switched off in Beta
            else:
                self.assertNotIn("abilities_not_usable", by_code)
        self.assertEqual(ticked_in_all, {name for name, k in kinds.items() if k in (READ, CALCULATE)} - {"list_datasets"})
        self.assertGreater(len(set(kinds.values()) - {READ, CALCULATE}), 2)          # there were such abilities to refuse
        # a name this Desk has no ability for is named and dropped: a tool that is not an ability, and a made-up one
        out = self.there("beth", "POST", "/agent-files", 200, json={"file": a_file(
            abilities=["calc_arithmetic", "run_workflow", "propose_memory", "load_tools", "delete_everything", "shell"],
            knowledge=["ar-collections", "month-end-close", "northwind-collections"])})
        by_code = {q["code"]: q for q in out["questions"]}
        self.assertEqual(out["config"]["abilities"], ["calc_arithmetic"])
        self.assertEqual((by_code["file_abilities_unknown"]["names"], by_code["file_abilities_unknown"]["count"]),
                         (["delete_everything", "load_tools", "propose_memory", "run_workflow", "shell"], 5))
        for name in ("run_workflow", "propose_memory", "load_tools"):
            self.assertNotIn(name, tools)
        # a skill is kept only where it is switched on here; the others are named
        self.assertEqual(out["config"]["knowledge"], ["month-end-close"])
        self.assertEqual(by_code["file_knowledge_not_here"]["names"], ["ar-collections", "northwind-collections"])
        # nothing ticked at all: the person is asked to choose
        out = self.there("beth", "POST", "/agent-files", 200, json={"file": a_file(abilities=["message_colleague"])})
        self.assertEqual([q["code"] for q in out["questions"]], ["choose_abilities", "abilities_to_choose", "no_timetable"])
        # the result goes to the person who brought it in, on the workspace's own clock, whatever was in the file's place
        self.assertEqual((out["config"]["output"], out["config"]["review"], out["config"]["schedule"]),
                         ({"recipients": "me", "channels": ["in_app"]}, {"before_delivery": False}, {"type": "manual"}))
        timed = self.there("beth", "POST", "/agent-files", 200, json={"file": a_file(
            schedule={"type": "schedule", "cron": "0 8 * * 1", "missed": "skip"}, memory={"use": False})})
        self.assertEqual(timed["config"]["schedule"], {"type": "schedule", "cron": "0 8 * * 1", "timezone": None, "missed": "skip"})
        self.assertEqual(timed["config"]["memory"], {"use": False, "max_age_days": None})
        self.assertEqual(timed["questions"][-1]["code"], "check_timetable")
        # every question is one the interface has words for
        self.assertTrue({q["code"] for q in out["questions"] + timed["questions"]} | set(by_code)
                        <= set(propose.QUESTION_CODES) | set(portable.QUESTION_CODES))

    def test_bringing_one_in_is_for_those_who_can_make_an_agent_here(self) -> None:
        self.call("viewer", "POST", "/agent-files", 403, json={"file": a_file()})
        self.there("editor", "POST", "/agent-files", 404, json={"file": a_file()})      # not a member of Beta
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'agent.file_read'"), 0)
        for who in ("editor", "second", "admin", "owner"):
            self.call(who, "POST", "/agent-files", 200, json={"file": a_file()})
        # that a file was read is written down with its fingerprint and none of its words
        rows = self.db.all("SELECT workspace_id, user_id, target, detail FROM audit_log WHERE action = 'agent.file_read' ORDER BY rowid")
        self.assertEqual([(r["workspace_id"], r["user_id"], r["target"]) for r in rows],
                         [(self.ws, self.ids[who], None) for who in ("editor", "second", "admin", "owner")])
        detail = json.loads(rows[0]["detail"])
        self.assertEqual(detail, {"sha256": portable.digest(a_file()), "questions": ["check_abilities", "no_timetable"]})
        self.assertEqual(len(detail["sha256"]), 64)
        self.assertNotIn("Overdue", rows[0]["detail"])
        # the fingerprint is of what the file says, not of the order it is written in
        turned = dict(reversed(list(a_file().items())))
        self.assertEqual(portable.digest(turned), portable.digest(a_file()))
        self.assertNotEqual(portable.digest(a_file(name="Other")), portable.digest(a_file()))


class NothingButData(TwoDesks):
    """The plan's line: an imported template cannot run code."""

    def test_a_file_that_holds_anything_but_what_a_file_holds_is_refused_whole(self) -> None:
        before = self.counts(self.ws)
        good = a_file()
        for extra in ("steps", "script", "hooks", "definition", "kind", "id", "owner", "rogue"):
            said = self.refused(good | {extra: [{"type": "tool", "tool": "run_workflow"}]}, "agent_file_fields")
            self.assertEqual(said["details"], [{"field": extra, "message": "not a part of an agent's file"}])
        for extra in ("output", "review", "policy_rules", "id", "workspace_id", "owner_id", "state", "version", "steps",
                      "definition", "tools", "prompt", "trigger"):
            said = self.refused(a_file(**{extra: {"recipients": "everyone"}}), "agent_file_fields")
            self.assertEqual(said["details"][0]["field"], f"config.{extra}")
        # a file names no clock: its timetable is read on the clock of the workspace it arrives in
        said = self.refused(a_file(schedule={"type": "schedule", "cron": "0 8 * * 1", "timezone": ZONE}), "agent_file_fields")
        self.assertEqual(said["details"][0]["field"], "config.schedule.timezone")
        # a field's own name is somebody else's text and is said back as plain letters
        said = self.refused(good | {"x\u202e<script>": 1}, "agent_file_fields")
        self.assertEqual(said["details"][0]["field"], "x??script?")
        said = self.refused(a_file(memory={"use": True, "\u202eevil": 1}), "agent_file_invalid")
        self.assertEqual(said["details"][0]["field"], "config.memory.?evil")
        # words that the workflow engine would read as a placeholder, or that look like a secret, are refused
        for field, value in (("name", "Report {{steps.work.output}}"), ("instructions", "Use {{secrets.key}} to sign in."),
                             ("responsibilities", ["Send {{today}} to the bank."]),
                             ("instructions", "The key is sk-live-4f9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c.")):
            said = self.refused(a_file(**{field: value}), "agent_file_invalid")
            self.assertEqual(said["details"][0]["field"].split(".")[1], field)
            self.assertNotIn("4f9a8b7c", json.dumps(said))
        # what is not a file of this format at all
        for not_one in (None, [], "text", 7, {}, {"format": "something-else", "format_version": 1, "config": {}},
                        good | {"format_version": 0}, good | {"format_version": "1"}, good | {"format_version": True},
                        good | {"format_version": 1.5}, good | {"config": []}, {k: v for k, v in good.items() if k != "config"}):
            self.refused(not_one, "agent_file_not_one")
        # a newer form than this Desk reads is said to be that, for the file and for the configuration in it
        self.refused(good | {"format_version": 2}, "agent_file_newer")
        self.refused(a_file(schema_version=2), "agent_file_newer")
        said = self.refused({**good, "config": {k: v for k, v in good["config"].items() if k != "schema_version"}}, "agent_file_invalid")
        self.assertEqual(said["details"][0]["field"], "config.schema_version")
        self.refused(a_file(schema_version="1"), "agent_file_invalid")
        # the limits of a configuration are a file's too, and a file has a size
        self.refused(a_file(name="N" * 121), "agent_file_invalid")
        self.refused(a_file(abilities=[f"ability_{i}" for i in range(MAX_ABILITIES + 1)]), "agent_file_invalid")
        self.refused(a_file(abilities=["Not A Name"]), "agent_file_invalid")
        self.refused(a_file(instructions="x" * (portable.FILE_CHARS + 1)), "agent_file_large")
        # nested deeper than it can be read: refused as the caller's mistake, whichever reader meets it first
        for depth in (900, 100_000):
            r = self.clients["editor"].post(f"/api/w/{self.ws}/agent-files", headers=ORIGIN | {"content-type": "application/json"},
                                            content='{"file": {"format": "ofintech-desk-agent", "format_version": 1, "config": {"name": '
                                                    + "[" * depth + "]" * depth + "}}}")
            self.assertEqual(r.status_code, 422, depth)
        # none of these left anything behind, and none was written down as a file that was read
        self.assertEqual(self.counts(self.ws), before)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'agent.file_read'"), 0)

    def test_what_a_file_becomes_is_one_agent_that_does_only_what_was_ticked(self) -> None:
        out = self.call("editor", "POST", "/agent-files", 200, json={"file": a_file(
            abilities=["calc_arithmetic", "search_workspace", "message_colleague", "run_workflow", "create_dashboard"])})
        made = self.call("editor", "POST", "/agents", 200, json={"config": out["config"]})
        self.call("editor", "POST", f"/agents/{made['id']}/activate", 200)
        compiled = self.call("editor", "GET", f"/agents/{made['id']}/compiled", 200)["definition"]
        # one step in which the assistant works and one that tells its owner: no step that calls a tool by itself,
        # writes a file, loops or branches, and no placeholder but the Desk's own
        self.assertEqual([(s["id"], s["type"]) for s in compiled["steps"]], [("work", "agent"), ("deliver", "notify")])
        self.assertEqual(compiled["trigger"], {"type": "manual"})
        self.assertEqual(re.findall(r"\{\{[^}]*\}\}", json.dumps(compiled)), ["{{today}}", "{{steps.work.output}}"])
        # in a run it may call what was ticked for it and nothing the file named beyond that
        self.assertEqual(sorted(self.engine.studio.abilities_of(self.ws, made["id"], 1)), ["calc_arithmetic", "search_workspace"])

    def test_words_nobody_can_see_are_taken_out_and_said(self) -> None:
        out = self.call("editor", "POST", "/agent-files", 200, json={"file": a_file(
            name=f"Over{HIDDEN[0]}due", description=f"Reads the ageing report.{HIDDEN[1]}",
            responsibilities=[f"Add up{HIDDEN[2]} what is overdue.", "متابعة الذمم\u200f المدينة لا\u200dيتأخر"],
            instructions=f"Use exact arithmetic.{HIDDEN[3]}\nSay what is missing.\x00")})
        config = out["config"]
        self.assertEqual((config["name"], config["description"], config["instructions"]),
                         ("Overdue", "Reads the ageing report.", "Use exact arithmetic.\nSay what is missing."))
        # what a script needs to be written correctly is kept and is not counted
        self.assertEqual(config["responsibilities"], ["Add up what is overdue.", "متابعة الذمم\u200f المدينة لا\u200dيتأخر"])
        self.assertEqual(next(q for q in out["questions"] if q["code"] == "file_hidden_removed"), {
            "code": "file_hidden_removed", "step": propose.JOB, "count": 5})
        self.assertFalse(any(ch in json.dumps(out, ensure_ascii=False) for ch in HIDDEN + "\x00"))
        # a file with none says nothing of it
        plain = self.call("editor", "POST", "/agent-files", 200, json={"file": a_file()})
        self.assertNotIn("file_hidden_removed", [q["code"] for q in plain["questions"]])


class FromOneDeskToAnother(TwoDesks):
    """The plan's line: an import leaks nothing from where it came."""

    def test_what_arrives_is_the_agents_work_and_nothing_of_the_workspace_it_left(self) -> None:
        aid = self.everything()
        out = self.call("editor", "GET", f"/agents/{aid}/export", 200)
        # the file is what a person saves to disk and gives to somebody: it goes through text
        document = json.loads(json.dumps(out["file"], ensure_ascii=False))
        there = self.there("beth", "POST", "/agent-files", 200, json={"file": document})
        self.assertEqual(there["config"], {
            "schema_version": 1, "name": "Overdue invoices", "description": "Reviews what customers owe.",
            "responsibilities": ["Add up what is overdue."], "instructions": "Use exact arithmetic.",
            "abilities": ["ageing_report", "calc_arithmetic", "search_workspace"], "knowledge": ["ar-collections"],
            "schedule": {"type": "schedule", "cron": "0 8 * * 1", "timezone": None, "missed": "skip"},
            "output": {"recipients": "me", "channels": ["in_app"]}, "review": {"before_delivery": False},
            "memory": {"use": True, "max_age_days": 90}})
        self.assertEqual([q["code"] for q in there["questions"]],
                         ["check_abilities", "abilities_not_yet", "abilities_to_choose", "check_timetable"])
        made = self.there("beth", "POST", "/agents", 200, json={"config": there["config"]})
        # in Beta it is Beth's draft, version 1, with no history and no rule from a policy Beta never had
        got = self.there("beth", "GET", f"/agents/{made['id']}", 200)
        self.assertEqual((got["owner"]["id"], got["current_version"], got["active_version"]), (self.ids["beth"], 1, None))
        self.assertNotIn("policy_rules", got["config"])
        versions = self.there("beth", "GET", f"/agents/{made['id']}/versions", 200)
        self.assertEqual(len(versions["versions"]), 1)
        # nothing Beta now keeps of it, and nothing Beth was answered, holds anything of Alpha
        kept = json.dumps([self.db.all("SELECT * FROM agents WHERE workspace_id = ?", (self.beta,)),
                           self.db.all("SELECT * FROM agent_versions WHERE workspace_id = ?", (self.beta,)),
                           self.db.all("SELECT * FROM audit_log WHERE workspace_id = ? AND action LIKE 'agent.%'", (self.beta,)),
                           there, got, versions],
                          ensure_ascii=False, default=str)
        for part in (*OF_ALPHA, self.ws, aid, self.ids["editor"]):
            self.assertNotIn(part, kept)
        self.assertEqual(len(json.loads(kept)[2]), 2)               # that a file was read, and that an agent was made
        # and Alpha's agent is as it was: taking a file out changed nothing of it
        still = self.call("editor", "GET", f"/agents/{aid}", 200)
        self.assertEqual((still["current_version"], still["config"]["policy_rules"][0]["policy"], still["config"]["knowledge"]),
                         (1, POLICY["policy"], ["ar-collections", OWN_SKILL]))


class SignedAgentFiles(TwoDesks):
    """Issue #134: publisher signatures on portable agent files."""

    @staticmethod
    def _sign(document: dict, private_key) -> dict:
        import base64
        from desk_engine.studio import portable
        sig = private_key.sign(portable.canonical_bytes(document))
        return document | {"signature": {"algorithm": "ed25519", "value": base64.urlsafe_b64encode(sig).decode("ascii")}}

    def test_valid_tampered_untrusted_and_unsigned_files(self) -> None:
        import base64
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from desk_engine.studio import portable

        trusted_priv = Ed25519PrivateKey.generate()
        trusted_pub = base64.urlsafe_b64encode(trusted_priv.public_key().public_bytes_raw()).decode("ascii")
        untrusted_priv = Ed25519PrivateKey.generate()

        base_doc = a_file(name="Treasury watcher", abilities=["read_ledger", "send_email"]) | {
            "about": {
                "id": "treasury-watcher",
                "version": "1.0.0",
                "category": "treasury",
                "publisher": "Acme Treasury",
                "language": "en",
            }
        }

        # Signing twice yields the exact same canonical digest
        signed_once = self._sign(base_doc, trusted_priv)
        signed_twice = self._sign(base_doc, trusted_priv)
        self.assertEqual(portable.digest(signed_once), portable.digest(signed_twice))
        self.assertEqual(signed_once["signature"]["value"], signed_twice["signature"]["value"])

        # 1. Unsigned file
        self.assertEqual(portable.verify_signature(base_doc, {"Acme Treasury": trusted_pub}), "none")

        # 2. Valid signature from a trusted publisher
        self.assertEqual(portable.verify_signature(signed_once, {"Acme Treasury": trusted_pub}), "verified")

        # 3. File changed by one character after signing -> failing signature, never hidden
        tampered = json.loads(json.dumps(signed_once))
        tampered["config"]["name"] = "Treasury watcheX"
        self.assertEqual(portable.verify_signature(tampered, {"Acme Treasury": trusted_pub}), "invalid")

        # 4a. Signed by a publisher/key not in the Desk administrator's trusted list
        stranger_doc = base_doc | {"about": base_doc["about"] | {"publisher": "Stranger Labs"}}
        untrusted_doc = self._sign(stranger_doc, untrusted_priv)
        self.assertEqual(portable.verify_signature(untrusted_doc, {"Acme Treasury": trusted_pub}), "untrusted")

        # 4b. Claiming a trusted publisher name with a different key fails loudly as invalid
        spoofed_doc = self._sign(base_doc, untrusted_priv)
        self.assertEqual(portable.verify_signature(spoofed_doc, {"Acme Treasury": trusted_pub}), "invalid")

    def test_what_is_not_a_signature_is_said_to_fail_and_never_passed_over(self) -> None:
        import base64
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from desk_engine.studio import portable

        ours = Ed25519PrivateKey.generate()
        key = base64.urlsafe_b64encode(ours.public_key().public_bytes_raw()).decode("ascii")
        trusted = {"Acme Treasury": key}
        doc = a_file(name="Treasury watcher", abilities=["read_ledger"]) | {
            "about": {"id": "treasury-watcher", "version": "1.0.0", "category": "treasury",
                      "publisher": "Acme Treasury", "language": "en"}}
        signed = self._sign(doc, ours)
        value = signed["signature"]["value"]
        self.assertEqual(portable.verify_signature(signed, trusted), "verified")
        # the key as PEM, and a value written without its padding, are the same key and the same signature
        pem = ours.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
        self.assertEqual(portable.verify_signature(signed, {"Acme Treasury": pem}), "verified")
        bare = doc | {"signature": {"algorithm": "ed25519", "value": value.rstrip("=")}}
        self.assertEqual(portable.verify_signature(bare, trusted), "verified")
        for wrong in ("ed25519", ["ed25519", value], 7, {},
                      {"algorithm": "ed25519"}, {"value": value},
                      {"algorithm": "rsa", "value": value}, {"algorithm": "ED25519", "value": value},
                      {"algorithm": "ed25519", "value": 7}, {"algorithm": "ed25519", "value": ""},
                      {"algorithm": "ed25519", "value": value[:-4]},             # too short to be one
                      {"algorithm": "ed25519", "value": value + "AAAA"},         # too long
                      {"algorithm": "ed25519", "value": "!" + value},            # a letter base64url has none of
                      {"algorithm": "ed25519", "value": value, "public_key": 7},
                      {"algorithm": "ed25519", "value": value, "note": "trust me"}):
            with self.subTest(signature=wrong):
                self.assertEqual(portable.verify_signature(doc | {"signature": wrong}, trusted), "invalid")
                self.assertEqual(portable.verify_signature(doc | {"signature": wrong}, {}), "invalid")
        # a signature on a file that names no publisher is nobody's
        nobody = self._sign({k: v for k, v in doc.items() if k != "about"}, ours)
        self.assertEqual(portable.verify_signature(nobody, trusted), "invalid")
        # the Desk's own key for the publisher decides: a key the file brings does not stand in for it
        other = Ed25519PrivateKey.generate()
        theirs = self._sign(doc, other)
        theirs["signature"]["public_key"] = base64.urlsafe_b64encode(other.public_key().public_bytes_raw()).decode("ascii")
        self.assertEqual(portable.verify_signature(theirs, trusted), "invalid")
        # with no key held for the publisher, the file's own key shows only that it was not changed since
        self.assertEqual(portable.verify_signature(theirs, {}), "untrusted")
        changed = json.loads(json.dumps(theirs))
        changed["config"]["name"] += "."
        self.assertEqual(portable.verify_signature(changed, {}), "invalid")
        for not_a_key in ("AAAA", "not a key", ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()):
            with self.subTest(public_key=not_a_key[:12]):
                brought = json.loads(json.dumps(theirs))
                brought["signature"]["public_key"] = not_a_key
                self.assertEqual(portable.verify_signature(brought, {}), "invalid")

    def test_what_is_signed_is_what_the_file_says_and_its_fingerprint_is_as_it_was(self) -> None:
        import hashlib
        from desk_engine.studio import portable

        doc = a_file(name="مراقب الخزينة", abilities=["read_ledger"])
        # the order and the spacing a file was written with change nothing of what is signed, and a signature is not
        # part of what it signs
        again = json.loads(json.dumps(dict(reversed(list(doc.items()))), indent=4))
        self.assertEqual(portable.canonical_bytes(doc), portable.canonical_bytes(again))
        self.assertEqual(portable.canonical_bytes(doc), portable.canonical_bytes(doc | {"signature": {"algorithm": "ed25519", "value": "x"}}))
        self.assertIn("مراقب الخزينة".encode("utf-8"), portable.canonical_bytes(doc))
        self.assertNotEqual(portable.canonical_bytes(doc), portable.canonical_bytes(doc | {"config": doc["config"] | {"name": "x"}}))
        # the fingerprint the audit record keeps of a file is the one it always kept
        was = hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
        self.assertEqual(portable.digest(doc), was)
        self.assertEqual(portable.digest(again), was)


if __name__ == "__main__":
    unittest.main()
