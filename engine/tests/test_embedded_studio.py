"""Agent Studio over the embedded gateway (``desk_engine/embedded/studio.py``; docs/embedded/STUDIO-API.md).

A partner's server calls version 1 of the Studio's API with its integration key. It reads the agents an admin named
for the integration, as a viewer of the workspace reads them, and with ``studio_test`` it tries them on the sample
company. It never runs one. The plan's line for the step is the first test here: an API consumer cannot go from
reading to running. The rest is what it reads, what a test from outside is, who is refused and what is written down.

Every company, person and figure is invented; the model is a script that answers "Done.".
"""

from __future__ import annotations

import json
import time
import unittest
from pathlib import Path
from typing import Any

from desk_engine.db import loads
from desk_engine.embedded import studio
from desk_engine.embedded.agents import CAPABILITIES, STUDIO_CAPABILITIES
from desk_engine.studio import service

from .embedded_helpers import Org, audit_actions, issue_session, make_org, new_harness

SDK = Path(__file__).resolve().parents[2] / "sdk" / "agent-studio"
UNDER_WAY = set(service.UNDER_WAY)


def cfg(name: str, **over: Any) -> dict[str, Any]:
    return {"name": name, "description": "Reviews what customers owe.",
            "responsibilities": ["Say what customers owe and what is overdue."], "instructions": "Use exact figures.",
            "abilities": ["calc_arithmetic"]} | over


class Case(unittest.TestCase):
    capabilities: list[str] = ["studio_read"]

    def setUp(self) -> None:
        self.h = new_harness(script=[])
        self.org = make_org(self.h, email="owner@studio-api.test", capabilities=list(self.capabilities), session=False)
        self.named = self.agent("Receivables review")
        self.other = self.agent("Payables review")
        self.name_agents([self.named])

    def tearDown(self) -> None:
        self.h.close()

    # -- helpers -------------------------------------------------------------------------------------------------------
    def agent(self, name: str) -> str:
        return self.org.admin_api("POST", f"/api/w/{self.org.ws}/agents", json={"config": cfg(name)})["id"]

    def name_agents(self, ids: list[str], expect: int = 200, org: Org | None = None) -> Any:
        org = org or self.org
        return org.admin_api("PATCH", f"/api/w/{org.ws}/embedded/integrations/{org.integration['id']}", expect,
                             json={"studio_agents": ids})

    def grant(self, capabilities: list[str], expect: int = 200) -> Any:
        return self.org.admin_api("PATCH", f"/api/w/{self.org.ws}/embedded/integrations/{self.org.integration['id']}",
                                  expect, json={"capabilities": capabilities})

    def call(self, method: str, rest: str, expect: int, *, key: str | None = None, **kw: Any) -> Any:
        headers = {"authorization": f"Bearer {key or self.org.key}"}
        r = self.h.client.request(method, studio.PREFIX + rest, headers=headers, **kw)
        self.assertEqual(r.status_code, expect, f"{method} {rest}: {r.text[:300]}")
        return r.json() if r.content else None

    def service_user(self) -> str:
        return self.org.integration["service_user_id"]

    def runs(self) -> list[dict[str, Any]]:
        return self.h.engine.db.all("SELECT id, mode, started_by, agent_id, status, trigger FROM workflow_runs "
                                    "WHERE workspace_id = ?", (self.org.ws,))

    def ended(self, aid: str, rid: str, timeout: float = 15) -> dict[str, Any]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            rep = self.call("GET", f"/agents/{aid}/tests/{rid}", 200)
            if rep["status"] not in UNDER_WAY:
                return rep
            time.sleep(0.03)
        raise AssertionError("the test did not end")


class FromReadingToRunning(Case):
    def test_an_api_consumer_cannot_go_from_reading_to_running(self) -> None:
        before = self.runs()
        # what it may do: read the one agent an admin named
        listed = self.call("GET", "/agents", 200)
        self.assertEqual([a["id"] for a in listed["agents"]], [self.named])
        read = self.call("GET", f"/agents/{self.named}", 200)
        self.assertEqual(read["id"], self.named)
        self.assertFalse([k for k, v in read["can"].items() if v], "a viewer may do nothing to an agent")
        self.call("GET", f"/agents/{self.other}", 404)
        # a run is refused every time, and so is a test without the capability for one
        refused = self.call("POST", f"/agents/{self.named}/runs", 403)
        self.assertEqual(refused["error"], "studio_run_from_outside")
        self.assertEqual(self.call("POST", f"/agents/{self.named}/tests", 403)["error"], "capability_missing")
        # no capability to run can be granted, whatever it is called
        for name in ("studio_run", "studio_write", "studio_admin", "run"):
            self.assertEqual(self.grant(["studio_read", name], 422)["error"], "bad_capability", name)
        self.assertFalse(any("run" in c.split("_") or "write" in c for c in CAPABILITIES))
        # the key is no way into the Desk's own routes, and a page's session token is no way into these
        self.assertEqual(self.h.client.get(f"/api/w/{self.org.ws}/agents",
                                           headers={"authorization": f"Bearer {self.org.key}"}).status_code, 401)
        self.assertEqual(self.h.client.post(f"/api/w/{self.org.ws}/agents/{self.named}/run",
                                            headers={"authorization": f"Bearer {self.org.key}"}).status_code, 401)
        issue_session(self.org, "user-1")
        self.assertEqual(self.h.client.get(studio.PREFIX + "/agents",
                                           headers=self.org.page()).status_code, 401)
        # with the capability to test as well: still no run, and a test is on the sample company and nothing else
        self.grant(["studio_read", "studio_test"])
        self.assertEqual(self.call("POST", f"/agents/{self.named}/runs", 403)["error"], "studio_run_from_outside")
        for body in ({"data": "workspace"}, {"data": "sample", "days": 7}, {"mode": "real"}):
            self.assertEqual(self.call("POST", f"/agents/{self.named}/tests", 422, json=body)["error"], "studio_test_body")
        self.call("POST", f"/agents/{self.other}/tests", 404)
        # the service user is a viewer, as it was made, and every run that exists is one a person started
        role = self.h.engine.db.scalar("SELECT role FROM members WHERE workspace_id = ? AND user_id = ?",
                                       (self.org.ws, self.service_user()))
        self.assertEqual(role, "viewer")
        self.assertEqual(self.runs(), before)
        self.assertFalse([r for r in self.runs() if r["started_by"] == self.service_user() and r["mode"] != service.TEST])
        denied = [loads(a["detail"], {}).get("reason") for a in audit_actions(self.h, "embedded.denied")]
        self.assertGreaterEqual(denied.count("studio_run_from_outside"), 2)
        self.assertIn("capability_missing", denied)
        self.assertIn("studio_agent_not_named", denied)

    def test_what_an_integration_reads_of_a_run_is_what_a_viewer_reads(self) -> None:
        # the owner switches the agent on and runs it, in the Desk; the result is the owner's
        self.org.admin_api("POST", f"/api/w/{self.org.ws}/agents/{self.named}/activate")
        rid = self.org.admin_api("POST", f"/api/w/{self.org.ws}/agents/{self.named}/run")["run_id"]
        deadline = time.time() + 10
        while self.h.engine.db.scalar("SELECT status FROM workflow_runs WHERE id = ?", (rid,)) in UNDER_WAY:
            self.assertLess(time.time(), deadline)
            time.sleep(0.03)
        self.assertEqual([r["id"] for r in self.call("GET", f"/agents/{self.named}/runs", 200)["runs"]], [rid])
        read = self.call("GET", f"/agents/{self.named}/runs/{rid}", 200)
        self.assertEqual((read["status"], read["result_hidden"]), ("done", True))
        whole = self.org.admin_api("GET", f"/api/w/{self.org.ws}/agents/{self.named}/runs/{rid}")
        for part in ("context", "log", "definition", "figures"):
            self.assertIn(part, whole)
            self.assertNotIn(part, read, part)
        self.assertEqual(self.call("GET", f"/agents/{self.named}/runs/wr_not_there", 404)["error"], "not_found")

    def test_an_integration_is_given_agents_of_its_own_workspace_only(self) -> None:
        elsewhere = make_org(self.h, email="second@studio-api.test", name="Beta", capabilities=["studio_read"], session=False)
        theirs = elsewhere.admin_api("POST", f"/api/w/{elsewhere.ws}/agents", json={"config": cfg("Their review")})["id"]
        self.assertEqual(self.name_agents([theirs], 422)["error"], "bad_studio_agents")
        self.assertEqual(self.name_agents([self.named, "agt_not_there"], 422)["error"], "bad_studio_agents")
        # named in its own workspace, it is still not read with another workspace's key
        self.name_agents([theirs], org=elsewhere)
        self.call("GET", f"/agents/{theirs}", 404)
        self.assertEqual([a["id"] for a in self.call("GET", "/agents", 200, key=elsewhere.key)["agents"]], [theirs])
        self.call("GET", f"/agents/{self.named}", 404, key=elsewhere.key)

    def test_what_an_admin_takes_back_is_gone_at_once(self) -> None:
        self.call("GET", f"/agents/{self.named}", 200)
        self.name_agents([])
        self.call("GET", f"/agents/{self.named}", 404)
        self.assertEqual(self.call("GET", "/agents", 200)["agents"], [])
        self.name_agents([self.named])
        self.grant(["ask_finance"])
        self.assertEqual(self.call("GET", "/agents", 403)["error"], "capability_missing")
        self.grant(["studio_read"])
        self.org.admin_api("PATCH", f"/api/w/{self.org.ws}/embedded/integrations/{self.org.integration['id']}",
                           json={"status": "suspended"})
        self.assertEqual(self.call("GET", "/agents", 403)["error"], "integration_suspended")
        self.org.admin_api("PATCH", f"/api/w/{self.org.ws}/embedded/integrations/{self.org.integration['id']}",
                           json={"status": "active"})
        self.org.admin_api("DELETE", f"/api/w/{self.org.ws}/agents/{self.named}", 204)
        self.call("GET", f"/agents/{self.named}", 404)
        self.h.api("PATCH", f"/api/w/{self.org.ws}", headers=self.org.owner(), json={"egress_policy": "sealed"})
        self.assertEqual(self.call("GET", "/agents", 403)["error"], "egress_blocked")

    def test_every_route_asks_for_what_the_reference_says(self) -> None:
        self.assertEqual(set(studio.NEEDS), {fn.__name__ for _, _, fn in studio.ROUTES})
        self.assertTrue(set(studio.NEEDS.values()) - {None} <= STUDIO_CAPABILITIES)
        reference = (Path(__file__).resolve().parents[2] / "docs" / "embedded" / "STUDIO-API.md").read_text(encoding="utf-8")
        for method, path, fn in studio.ROUTES:
            self.assertIn(f"`{method} {studio.PREFIX}{path}`", reference, fn.__name__)
        self.grant(["ask_finance"])
        body = {"file": {}}
        for method, path, fn in studio.ROUTES:
            rest = path.replace("{agent_id}", self.named).replace("{run_id}", "r1").replace("{test_id}", "t1")
            kw: dict[str, Any] = {"json": body} if fn.__name__ in ("check_file", "draft") else {}
            self.assertEqual(self.call(method, rest, 403, **kw)["error"], "capability_missing", fn.__name__)
            self.assertEqual(self.call(method, rest, 401, key="odk_not_a_key", **kw)["error"], "unauthorized", fn.__name__)


class ATestFromOutside(Case):
    capabilities = ["studio_read", "studio_test"]

    def test_a_test_from_outside_is_on_the_sample_company_and_is_the_integrations_own(self) -> None:
        started = self.call("POST", f"/agents/{self.named}/tests", 202)
        report = self.ended(self.named, started["run_id"])
        self.assertEqual(report["status"], "done")
        row = self.h.engine.db.one("SELECT mode, started_by, trigger FROM workflow_runs WHERE id = ?", (started["run_id"],))
        self.assertEqual((row["mode"], row["started_by"]), (service.TEST, self.service_user()))
        self.assertEqual((loads(row["trigger"], {})["test"] or {}).get("kind"), "sample")
        # the owner's own test is not the integration's: it is not found, not read and not stopped
        own = self.org.admin_api("POST", f"/api/w/{self.org.ws}/agents/{self.named}/tests", json={"data": "sample"})["run_id"]
        self.call("GET", f"/agents/{self.named}/tests/{own}", 404)
        self.call("POST", f"/agents/{self.named}/tests/{own}/stop", 404)
        # and the owner reads the integration's test, as any test of the agent
        self.org.admin_api("GET", f"/api/w/{self.org.ws}/agents/{self.named}/tests/{started['run_id']}")
        actions = [a["action"] for a in audit_actions(self.h, "embedded.studio")]
        self.assertIn("embedded.studio.test", actions)

    def test_a_stop_holds_a_test_from_outside_too(self) -> None:
        self.org.admin_api("POST", f"/api/w/{self.org.ws}/agent-stop", json={"note": "Year-end review."})
        self.assertEqual(self.call("POST", f"/agents/{self.named}/tests", 409)["error"], "agents_stopped")
        self.org.admin_api("DELETE", f"/api/w/{self.org.ws}/agent-stop")
        started = self.call("POST", f"/agents/{self.named}/tests", 202)
        self.ended(self.named, started["run_id"])


    def test_a_test_from_outside_counts_against_the_integrations_limits(self) -> None:
        iid = self.org.integration["id"]
        self.org.admin_api("PATCH", f"/api/w/{self.org.ws}/embedded/integrations/{iid}", json={"limits": {"runs_per_day": 1}})
        self.ended(self.named, self.call("POST", f"/agents/{self.named}/tests", 202)["run_id"])
        self.assertEqual(self.call("POST", f"/agents/{self.named}/tests", 403)["error"], "entitlement_exceeded")
        self.org.admin_api("PATCH", f"/api/w/{self.org.ws}/embedded/integrations/{iid}",
                           json={"limits": {"runs_per_day": 100, "runs_per_minute": 0}})
        self.assertEqual(self.call("POST", f"/agents/{self.named}/tests", 429)["error"], "rate_limited")
        reasons = [loads(a["detail"], {}).get("reason") for a in audit_actions(self.h, "embedded.denied")]
        self.assertIn("entitlement_exceeded", reasons)


class AFile(Case):
    def test_a_file_is_checked_and_drafted_and_nothing_is_saved(self) -> None:
        example = json.loads((SDK / "examples" / "sum-of-a-list.agent.json").read_text(encoding="utf-8"))
        agents = self.h.engine.db.scalar("SELECT COUNT(*) FROM agents")
        self.assertEqual(self.call("POST", "/files/check", 200, json={"file": example})["ok"], True)
        for path in sorted((SDK / "fixtures" / "invalid").glob("*.json")):
            answer = self.call("POST", "/files/check", 200, json={"file": json.loads(path.read_text(encoding="utf-8"))})
            self.assertEqual((answer["ok"], answer["error"]), (False, path.name.split("--")[0]), path.name)
        drafted = self.call("POST", "/files/draft", 200, json={"file": example})
        self.assertEqual((drafted["saved"], drafted["source"]), (False, "file"))
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM agents"), agents)
        self.assertEqual(self.call("POST", "/files/draft", 422, json={"file": {"format": "other"}})["error"],
                         "agent_file_not_one")


if __name__ == "__main__":
    unittest.main()
