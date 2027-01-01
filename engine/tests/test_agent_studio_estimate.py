"""Agent Studio: what a month of an agent would cost, worked out from its tests (``desk_engine.studio.estimate``).

The tests are real ones over the sample company with a scripted model; the tokens each used are then set to figures
a person can multiply on paper. Every name, rate and figure is invented.
"""

from __future__ import annotations

import time
import unittest
from datetime import UTC, datetime
from typing import Any

from desk_engine.db import dumps
from desk_engine.studio import estimate, trial
from desk_engine.studio.config import AgentConfig

from .test_agent_studio_test_run import Case, cfg

WEEKDAYS = {"type": "schedule", "cron": "0 8 * * 1-5"}           # in the workspace's zone, Asia/Riyadh
RATE = {"model": "fake-large", "currency": "USD", "input_per_m": 3.0, "output_per_m": 15.0, "effective_from": "2026-01-01"}
DECEMBER = datetime(2026, 12, 28, 12, tzinfo=UTC).timestamp()     # so the month asked about is January 2027


def runs_in(cron: str, zone: str, at: datetime) -> tuple[str, int]:
    config = AgentConfig.model_validate(cfg(schedule={"type": "schedule", "cron": cron, "timezone": zone}))
    month, _ = estimate._month(config, {"timezone": "UTC"}, at.timestamp()) or ({}, 0)
    return month["from"], month["runs"]


class Estimated(Case):
    def priced(self, **over: Any) -> None:
        self.h.api("POST", self.path("/prices"), json=RATE | over)

    def used(self, aid: str, seconds: float = 60, **tokens: int) -> str:
        """A test that ended well, with these tokens and this length."""
        rid = self.tried(aid, ["Nothing is overdue."])["id"]
        thread = trial.thread_of(self.engine, self.ws, rid)
        # the tokens stand in for what the provider reported, so the run's count by model is not kept beside them
        self.engine.db.execute("UPDATE agent_runs SET usage = ?, state = json_remove(state, '$.usage_by_model') "
                               "WHERE thread_id = ?", (dumps(tokens), thread))
        self.engine.db.execute("UPDATE workflow_runs SET finished_at = started_at + ? WHERE id = ?", (seconds, rid))
        return rid

    def asked(self, aid: str, at: float = DECEMBER) -> dict[str, Any]:
        studio, version = self.engine.studio, self.engine.studio._row(self.ws, aid)["current_version"]
        return estimate.of_agent(self.engine, self.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,)), aid,
                                 version, studio._config(self.ws, aid, version), at)


class WhatAMonthWouldCost(Estimated):
    def test_the_sum_can_be_done_again_by_hand(self) -> None:
        self.priced()
        aid = self.agent(schedule=WEEKDAYS)
        for seconds, tokens in ((40, 30_000), (110, 42_000), (60, 36_000)):
            self.used(aid, seconds, input_tokens=tokens, output_tokens=2_000)
        # 0.12, 0.138 and 0.156 a run; January 2027 has 21 weekdays
        self.assertEqual(self.asked(aid), {
            "estimated": True, "version": 1, "tests": 3, "left_out": 0, "model": "fake-large",
            "month": {"from": "2027-01-01", "to": "2027-01-31", "timezone": "Asia/Riyadh", "runs": 21},
            "tokens": {"input_tokens": 36_000, "output_tokens": 2_000, "cache_read": 0, "cache_write": 0},
            "seconds": {"count": 3, "median": 60, "longest": 110},
            "money": {"currency": "USD", "run": {"mean": 0.138, "least": 0.12, "most": 0.156},
                      "month": {"mean": 2.898, "least": 2.52, "most": 3.276},
                      "rate": {"input_per_m": 3.0, "output_per_m": 15.0, "cache_read_per_m": 0.0, "cache_write_per_m": 0.0,
                               "effective_from": "2026-01-01"}}})

    def test_cached_tokens_are_billed_at_their_own_rate(self) -> None:
        self.priced(cache_read_per_m=0.3)
        aid = self.agent(schedule=WEEKDAYS)
        self.used(aid, input_tokens=36_000, output_tokens=2_000, cache_read=30_000)
        # 6,000 at 3.00, 30,000 at 0.30 and 2,000 at 15.00
        self.assertEqual(self.asked(aid)["money"]["run"]["mean"], 0.057)

    def test_without_a_rate_there_are_tokens_and_no_price(self) -> None:
        aid = self.agent(schedule=WEEKDAYS)
        self.used(aid, input_tokens=36_000, output_tokens=2_000)
        self.priced(model="fake-model")
        self.priced(effective_from="2027-01-15")                  # not yet in force when the month begins
        out = self.asked(aid)
        self.assertEqual((out["money"], out["tokens"]["input_tokens"], out["month"]["runs"]), (None, 36_000, 21))

    def test_a_rate_entered_for_the_first_of_the_month_is_that_months_rate(self) -> None:
        self.priced()
        self.priced(input_per_m=6.0, effective_from="2027-01-01")
        aid = self.agent(schedule=WEEKDAYS)
        self.used(aid, input_tokens=36_000, output_tokens=2_000)
        # Riyadh is three hours ahead of the midnight the rate starts at
        self.assertEqual(self.asked(aid)["money"]["rate"]["effective_from"], "2027-01-01")
        self.assertEqual(self.asked(aid)["money"]["run"]["mean"], 0.246)

    def test_an_agent_a_person_starts_has_a_run_and_no_month(self) -> None:
        self.priced()
        aid = self.agent()
        self.used(aid, input_tokens=36_000, output_tokens=2_000)
        out = self.asked(aid)
        self.assertEqual((out["month"], out["money"]["month"], out["money"]["run"]["mean"]), (None, None, 0.138))


class WhatItRestsOn(Estimated):
    def test_only_tests_that_say_something_about_this_version_count(self) -> None:
        self.priced()
        aid = self.agent(schedule=WEEKDAYS)
        self.used(aid, input_tokens=900_000, output_tokens=2_000)
        self.h.api("PUT", self.path(f"/agents/{aid}"), json={"config": cfg(schedule=WEEKDAYS, instructions="Be brief.")})
        self.assertEqual((self.asked(aid)["version"], self.asked(aid)["tests"]), (2, 0))
        other = self.used(aid, input_tokens=800_000, output_tokens=2_000)
        thread = trial.thread_of(self.engine, self.ws, other)
        self.engine.db.execute("UPDATE messages SET payload = json_set(payload, '$.model', 'fake-model') WHERE thread_id = ? "
                               "AND role = 'assistant'", (thread,))
        self.used(aid)                                            # its provider reported no tokens: not a free run
        stopped = self.used(aid, input_tokens=700_000, output_tokens=2_000)
        self.engine.db.execute("UPDATE workflow_runs SET status = 'stopped' WHERE id = ?", (stopped,))
        self.used(aid, input_tokens=36_000, output_tokens=2_000)
        out = self.asked(aid)
        self.assertEqual((out["tests"], out["left_out"], out["model"]), (1, 2, "fake-large"))
        self.assertEqual(out["money"]["run"], {"mean": 0.138, "least": 0.138, "most": 0.138})

    def test_a_test_that_moved_to_the_second_model_is_left_out(self) -> None:
        # issue #246: it used two models, so it says nothing of what a run on one costs
        self.priced()
        aid = self.agent(schedule=WEEKDAYS)
        self.used(aid, input_tokens=36_000, output_tokens=2_000)
        moved = self.used(aid, input_tokens=900_000, output_tokens=2_000)
        both = [{"provider_id": "p_first", "model": "first-model", "input_tokens": 400_000, "output_tokens": 1_000},
                {"provider_id": "p_second", "model": "fake-large", "input_tokens": 500_000, "output_tokens": 1_000}]
        self.engine.db.execute("UPDATE agent_runs SET state = json_set(state, '$.usage_by_model', json(?)) WHERE thread_id = ?",
                               (dumps(both), trial.thread_of(self.engine, self.ws, moved)))
        out = self.asked(aid)
        self.assertEqual((out["tests"], out["left_out"], out["model"]), (1, 1, "fake-large"))
        self.assertEqual(out["money"]["run"], {"mean": 0.138, "least": 0.138, "most": 0.138})

    def test_a_newest_test_wholly_on_the_second_model_does_not_set_the_model(self) -> None:
        # it moved to the second model at its first call, so it used one model, but not the one it was set up with:
        # the estimate stays on the default model's tests
        self.priced()
        aid = self.agent(schedule=WEEKDAYS)
        self.used(aid, input_tokens=36_000, output_tokens=2_000)
        moved = self.used(aid, input_tokens=900_000, output_tokens=2_000)
        thread = trial.thread_of(self.engine, self.ws, moved)
        switch = {"provider_id": "p_second", "model": "second-model", "from_provider_id": "p_first",
                  "from_model": "fake-large", "code": "llm_unavailable"}
        self.engine.db.execute("UPDATE agent_runs SET state = json_set(state, '$.model_switch', json(?)) WHERE thread_id = ?",
                               (dumps(switch), thread))
        self.engine.db.execute("UPDATE messages SET payload = json_set(payload, '$.model', 'second-model') WHERE thread_id = ? "
                               "AND role = 'assistant'", (thread,))
        out = self.asked(aid)
        self.assertEqual((out["tests"], out["left_out"], out["model"]), (1, 1, "fake-large"))
        self.assertEqual(out["money"]["run"], {"mean": 0.138, "least": 0.138, "most": 0.138})

    def test_an_agent_that_was_not_tested_has_no_estimate(self) -> None:
        self.priced()
        out = self.h.api("GET", self.path(f"/agents/{self.agent(schedule=WEEKDAYS)}/estimate"))
        self.assertTrue(out["estimated"])
        self.assertEqual((out["tests"], out["tokens"], out["seconds"], out["money"]), (0, None, None, None))

    def test_the_page_is_given_the_same_and_the_report_still_estimates_nothing(self) -> None:
        self.priced()
        aid = self.agent(schedule=WEEKDAYS)
        rid = self.used(aid, input_tokens=36_000, output_tokens=2_000)
        before = time.time()
        self.assertIn(self.h.api("GET", self.path(f"/agents/{aid}/estimate")), (self.asked(aid, before), self.asked(aid, time.time())))
        self.assertEqual(self.report(aid, rid)["cost"]["money"], {"amount": 0.138, "currency": "USD"})
        self.assertNotIn("estimated", self.report(aid, rid))


class TheTimesOfAMonth(unittest.TestCase):
    def test_they_are_counted_on_the_timetables_own_clock(self) -> None:
        for cron, zone, at, expected in (
                ("0 8 * * *", "UTC", datetime(2026, 12, 31, 23, tzinfo=UTC), ("2027-01-01", 31)),
                ("0 8 * * *", "Asia/Riyadh", datetime(2026, 12, 31, 23, tzinfo=UTC), ("2027-02-01", 28)),   # January there
                ("0 0 1 * *", "UTC", datetime(2026, 12, 5, tzinfo=UTC), ("2027-01-01", 1)),                 # its first minute
                ("59 23 31 * *", "UTC", datetime(2026, 12, 5, tzinfo=UTC), ("2027-01-01", 1)),              # and its last
                ("0 8 31 * *", "UTC", datetime(2027, 1, 5, tzinfo=UTC), ("2027-02-01", 0)),
                ("* * * * *", "UTC", datetime(2026, 12, 5, tzinfo=UTC), ("2027-01-01", 31 * 24 * 60)),
                ("30 1 * * *", "Europe/London", datetime(2027, 2, 5, tzinfo=UTC), ("2027-03-01", 31)),      # an hour is skipped
                ("30 1 * * *", "Europe/London", datetime(2027, 9, 5, tzinfo=UTC), ("2027-10-01", 31))):     # an hour comes twice
            with self.subTest(cron=cron, zone=zone):
                self.assertEqual(runs_in(cron, zone, at), expected)


if __name__ == "__main__":
    unittest.main()
