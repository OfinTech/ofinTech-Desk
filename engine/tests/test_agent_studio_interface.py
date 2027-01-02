"""Agent Studio: what the interface repeats from the engine is the engine's.

The builder counts characters against limits, names every problem and every refusal in the reader's language, and
lists the kinds of ability, the audiences and the channels. Each of those is decided here in the engine and written
a second time in ``ui/src/lib/studio.ts`` so that a page can show it without a round trip. Two copies drift; this
file is what notices. It reads the interface's source as text: nothing of the interface runs in this suite.
"""

from __future__ import annotations

import inspect
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import get_args

from desk_engine import token_budget
from desk_engine.config import Settings
from desk_engine.routes import studio as routes
from desk_engine.studio import (abilities, activity, catalog, config, figures, governance, memory, performance, policy, portable, propose, retention, review,
                                saved, schedule, service, sources, teams, templates, trial, working)
from desk_engine.studio.config import Output
from desk_engine.workflows.engine import StepBase

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "ui" / "src" / "lib" / "studio.ts"
PAGES = SOURCE.parent.parent / "pages" / "studio"


def choices(annotation: object) -> tuple[str, ...]:
    """The words a field may hold, also where the field may be left out (``Literal[...] | None``)."""
    args = get_args(annotation)
    inner = next((a for a in args if a is not type(None) and get_args(a)), None)
    return get_args(inner) if inner is not None and type(None) in args else args


@unittest.skipUnless(SOURCE.exists(), "the interface's source is not in this checkout")
def _typed(block: str, *, stop: bool = False) -> set[str]:
    """The fields a TypeScript object type names at its own level, not those of the objects inside it. ``block`` is
    what follows the opening brace; with ``stop`` it is read up to the brace that closes it."""
    keys, depth = set(), 0
    for found in re.finditer(r"[{}]|(\w+)\??: ", block):
        if found.group(0) == "{":
            depth += 1
        elif found.group(0) == "}":
            if depth == 0 and stop:
                break
            depth -= 1
        elif depth == 0:
            keys.add(found.group(1))
    return keys


class WhatTheInterfaceRepeats(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ts = SOURCE.read_text(encoding="utf-8")

    def block(self, opening: str, closing: str) -> str:
        start = self.ts.index(opening) + len(opening)
        return self.ts[start:self.ts.index(closing, start)]

    def test_the_limits_a_field_counts_against_are_the_engines(self) -> None:
        shown = {k: int(v) for k, v in re.findall(r"(\w+): (\d+)", self.block("export const LIMITS = {", "}"))}
        self.assertEqual(shown, {
            "name": config.NAME_CHARS, "description": config.DESCRIPTION_CHARS, "responsibility": config.RESPONSIBILITY_CHARS,
            "responsibilities": config.MAX_RESPONSIBILITIES, "instructions": config.INSTRUCTIONS_CHARS,
            "abilities": config.MAX_ABILITIES, "knowledge": config.MAX_KNOWLEDGE, "note": routes.NOTE_CHARS,
            "policyRules": config.MAX_POLICY_RULES, "policyName": config.POLICY_NAME_CHARS, "policySection": config.SECTION_CHARS,
            "policyQuote": config.QUOTE_CHARS, "memoryDays": config.MEMORY_DAYS_MAX})

    def test_the_list_of_problem_codes_is_what_the_check_gives(self) -> None:
        source = inspect.getsource(service.problems)
        given = set(re.findall(r'add\("[a-z_]+", "([a-z_]+)"', source)) | set(re.findall(r'why == "([a-z_]+)"', source))
        self.assertEqual(given, set(service.PROBLEM_CODES))

    def test_every_problem_the_check_can_give_has_words(self) -> None:
        listed = set(re.findall(r'"([a-z_]+)"', self.block("export const PROBLEM_CODES = [", "]")))
        worded = set(re.findall(r'case "([a-z_]+)":', self.block("export function problemWords(", "\n}\n")))
        self.assertEqual(set(service.PROBLEM_CODES) - listed, set())
        self.assertEqual(listed - worded, set())             # and none is listed without a sentence of its own
        # the reasons an ability cannot be used are the problems that name an ability
        reasons = set(re.findall(r'state === "([a-z_]+)"', self.block("export function reasonWords(", "\n}\n")))
        self.assertEqual(reasons, {"role_too_low", "ability_off", "sealed", "not_available"})
        self.assertLessEqual(reasons, set(service.PROBLEM_CODES))

    def test_every_refusal_a_person_can_meet_has_words(self) -> None:
        engine = ROOT / "engine" / "desk_engine"
        raised: set[str] = set()
        for path in [*(engine / "studio").glob("*.py"), engine / "routes" / "studio.py"]:
            raised |= set(re.findall(r'code="((?:agent_|not_agent_|test_|tests_|no_sample|run_|slot_|team_|saved_|policy_)[a-z_]*)"',
                                     path.read_text(encoding="utf-8")))
        # an approval is refused by the approvals themselves (decided already, out of time) and by the Studio's own
        # rules for an agent's (not this person's to decide, changes asked for too often, changes asked of a team)
        raised |= set(re.findall(r'code="(approval_[a-z_]*)"', (engine / "approvals.py").read_text(encoding="utf-8")))
        raised |= {review.NOT_YOURS, review.ROUNDS, review.NO_CHANGES}
        # what a workspace decides for its agents is refused by codes the module names once (governance.py)
        raised |= set(governance.REFUSALS)
        # and the workspace's monthly budget refuses a run of an agent as it refuses any other (token_budget.py)
        raised |= {token_budget.CODE}
        worded = set(re.findall(r'case "([a-z_]+)":', self.block("export function refusalWords(", "\n}\n")))
        # a run that starts after its agent was deleted, a test whose copy is gone and a time of a timetable that
        # has its run already are refused inside the engine: no request of a person's gets any of them, and the
        # second is shown as the test's own error
        self.assertEqual(raised - worded, {"agent_deleted", "test_lost", "slot_taken"})
        self.assertEqual(worded - raised, set())

    def test_what_a_run_says_about_its_place_on_the_timetable_has_words(self) -> None:
        listed = re.findall(r'"([a-z_]+)"', self.block("export const RUN_REASONS = [", "]"))
        self.assertEqual(tuple(listed), schedule.REASONS)
        self.assertEqual(set(re.findall(r'case "([a-z_]+)":', self.block("export function runReasonWords(", "\n}\n"))), set(listed))
        # the reasons are the module's own names: twelve of the timetable's, the five for which an approval no
        # longer stands, the six of a team's run and the two stops. Each has the sentence the API and the audit
        # log carry
        self.assertEqual({schedule.BUSY, schedule.OWNER, schedule.MISSED, schedule.SUPERSEDED, schedule.NOT_ACTIVE,
                          schedule.DELETED, schedule.DEADLINE, schedule.CANCELLED, schedule.UNDECIDED,
                          schedule.CANNOT_START, schedule.NO_DATA, schedule.BUDGET} | set(schedule.VOID) | set(schedule.TEAM)
                         | set(schedule.STOPS), set(listed))
        self.assertEqual((len(listed), len(schedule.VOID), len(schedule.TEAM), len(schedule.STOPS)), (25, 5, 6, 2))
        # the page names the two stops by the same codes, and says each in a sentence of its own
        self.assertEqual(tuple(re.findall(r'"([a-z_]+)"', self.block("export const STOP_REASONS = [", "]"))), schedule.STOPS)
        # a run that is refused because its abilities have nothing to work with is passed over with that reason
        self.assertIn(f'code="{schedule.MISSING_DATA}"', inspect.getsource(service))
        self.assertTrue(all(schedule.WORDS[code].endswith(".") for code in listed))
        # the states the page reads a run again in, and the two only an agent's run has
        self.assertEqual(tuple(re.findall(r'"([a-z_]+)"', self.block("export const RUN_WORKING = [", "]"))), schedule.UNDER_WAY)
        self.assertEqual((re.search(r'export const RUN_WAITING = "([a-z_]+)";', self.ts).group(1),
                          re.search(r'export const RUN_PASSED_OVER = "([a-z_]+)";', self.ts).group(1)),
                         (schedule.SCHEDULED, schedule.SKIPPED))
        # what a timetable may say about a run it could not start on time
        self.assertEqual(set(re.findall(r'"([a-z]+)"', self.block("export type Missed = ", ";"))),
                         set(get_args(config.Timetable.model_fields["missed"].annotation)))
        self.assertEqual({schedule.RUN, schedule.SKIP}, set(get_args(config.Timetable.model_fields["missed"].annotation)))
        self.assertEqual(config.Timetable.model_fields["missed"].default, schedule.RUN)
        # and the numbers the pages put into words are the engine's: five minutes for late, three tries. How long a run
        # and a test may take is an operator's to set, so it is said from the run itself
        builder = (SOURCE.parent.parent / "pages" / "studio" / "Builder.tsx").read_text(encoding="utf-8")
        self.assertIn("It had not finished {time} after it started", self.ts)
        self.assertIn("The test had not finished {time} after it started", self.ts)
        self.assertEqual((schedule.LATE, "five minutes late or more" in builder), (300, True))
        self.assertEqual(schedule.MAX_ATTEMPTS, 3)

    def test_what_an_approval_and_an_activity_say_in_codes_has_words(self) -> None:
        # why an approval no longer stands: the engine's five reasons, each said before anybody presses anything
        void = re.findall(r'"([a-z_]+)"', self.block("export const VOID_REASONS = [", "]"))
        self.assertEqual(tuple(void), schedule.VOID)
        self.assertEqual(set(re.findall(r'case "([a-z_]+)":', self.block("export function stillWords(", "\n}\n"))), set(void))
        # a refusal of an approval that no longer stands carries its reason in its code, and is worded by that reason
        refused = self.block("export function refusalWords(", "\n}\n")
        self.assertIn('code.startsWith("approval_") ? runReasonWords(code.slice("approval_".length), tr)', refused)
        source = inspect.getsource(review)
        self.assertIn('code=f"approval_{why}"', source)
        named = set(re.findall(r'^[A-Z_]+ = "(approval_[a-z_]+)"$', source, re.M))
        self.assertEqual(named, {review.NOT_YOURS, review.ROUNDS, review.NO_CHANGES})
        self.assertLessEqual(named | {"approval_decided", "approval_expired"}, set(re.findall(r'case "([a-z_]+)":', refused)))
        # what approving does
        does = re.findall(r'"([a-z_]+)"', self.block("export const CONSEQUENCE_CODES = [", "]"))
        self.assertEqual(tuple(does), review.CONSEQUENCE_CODES)
        worded = set(re.findall(r'case "([a-z_]+)":', self.block("export function consequenceWords(", "\n}\n")))
        self.assertEqual(worded | {review.ACTS}, set(does))            # "acts" is what anything unnamed is said to do
        # the limits a field counts against, and the number the page says
        self.assertEqual((int(re.search(r"export const APPROVAL_NOTE_CHARS = (\d+);", self.ts).group(1)),
                          int(re.search(r"export const APPROVAL_ROUNDS = (\d+);", self.ts).group(1))),
                         (review.NOTE_CHARS, review.MAX_ROUNDS))
        self.assertEqual((review.MAX_ROUNDS, "Changes were asked for three times in this run already" in self.ts), (3, True))
        # what happened in a run, and what the feed says was done to an agent
        events = re.findall(r'"([a-z_]+)"', self.block("export const RUN_EVENTS = [", "]"))
        self.assertEqual(tuple(events), activity.EVENTS)
        told = set(re.findall(r'case "([a-z_]+)":', self.block("export function runEventWords(", "\n}\n")))
        self.assertEqual(told | {"ended"}, set(events))                 # the last case of the switch is how it ended
        self.assertEqual(set(re.findall(r'"kind": "([a-z_]+)"', inspect.getsource(activity.of_run)))
                         | {"approved", "rejected", "changes", "closed"}, set(events))
        # why a result is read by a person although its agent delivers without a reading: the engine's two reasons,
        # each with a sentence for the card and one for the account of the run
        held = re.findall(r'"([a-z_]+)"', self.block("export const HELD_REASONS = [", "]"))
        self.assertEqual(tuple(held), figures.REASONS)
        self.assertEqual(set(figures.WORDS), set(held))
        self.assertEqual(set(re.findall(r'code === "([a-z_]+)"', self.block("export function heldWords(", "\n}\n"))), set(held))
        self.assertIn('case "held": return e.reason === "figures_not_checked"', self.ts)
        done = re.findall(r'"([a-z_]+)"', self.block("export const LIFECYCLE = [", "]"))
        self.assertEqual(done, list(activity.LIFECYCLE.values()))
        said = set(re.findall(r'case "([a-z_]+)":', self.block("export function feedWords(", "\n}\n")))
        self.assertEqual(said | {"run_stopped"}, set(done))             # the last case is a run that a person stopped
        # every action the feed tells of is one the Studio writes to the audit log
        written = set(re.findall(r'"(agent\.[a-z_.]+)"', inspect.getsource(service) + inspect.getsource(governance)))
        self.assertLessEqual(set(activity.LIFECYCLE) | set(activity.FOR_ALL), written)
        # and what was done to every agent at once is told in words of its own, by the same names
        workspace = re.findall(r'"([a-z_]+)"', self.block("export const FEED_WORKSPACE = [", "]"))
        self.assertEqual(tuple(workspace), activity.WORKSPACE)
        feed = self.block("export function feedWords(", "\n}\n")
        self.assertEqual(set(re.findall(r'i\.did === "([a-z_]+)"', feed)) | {"second_person_off"}, set(workspace))

    def test_what_a_workspace_decides_for_its_agents_has_words(self) -> None:
        # the history shows what the module shows, and each entry is worded; the limits the page counts against
        history = re.findall(r'"([a-z.]+)"', self.block("export const HISTORY_ACTIONS = [", "]"))
        self.assertEqual(tuple(history), governance.HISTORY_ACTIONS)
        self.assertEqual(set(re.findall(r'case "([a-z.]+)":', self.block("export function historyWords(", "\n}\n"))), set(history))
        self.assertEqual(int(re.search(r"export const STOP_NOTE_CHARS = (\d+);", self.ts).group(1)), governance.NOTE_CHARS)
        self.assertEqual([int(re.search(rf"export const RUN_DAYS_{end} = (\d+);", self.ts).group(1)) for end in ("MIN", "MAX")],
                         [retention.DAYS_MIN, retention.DAYS_MAX])
        self.assertEqual(tuple(re.findall(r'"([a-z_]+)"', self.block("export const DECIDES = [", "]"))),
                         ("owner_or_admin", "another_admin"))
        self.assertIn('"owner_or_admin"', inspect.getsource(service.Studio.permissions))
        self.assertIn('"another_admin"', inspect.getsource(service.Studio.permissions))

    def test_what_a_teams_plan_and_a_run_of_it_say_in_codes_has_words(self) -> None:
        # what stands between a plan and being switched on: every code the two checks can give is on the list, and
        # every one on the list is listed and worded in the interface
        given = set(re.findall(r'add\("(team_[a-z_]+)"', inspect.getsource(teams.plan_problems)))
        live = set(re.findall(r'add\("(team_[a-z_]+)"', inspect.getsource(teams.Teams.live_problems)))
        self.assertEqual((given, live), (set(teams.PLAN_CODES), set(teams.LIVE_CODES)))
        listed = set(re.findall(r'"([a-z_]+)"', self.block("export const PROBLEM_CODES = [", "]")))
        self.assertEqual((given | live) - listed, set())
        # the form's own two: a step with no agent chosen yet, and a step that does not hold what its kind must name
        self.assertEqual({c for c in listed if c.startswith("team_")} - given - live, {"team_step_no_agent", "team_step_unfinished"})
        # what can stand in the way of an ability a plan calls by itself is what stands in the way of an agent's own
        source = inspect.getsource(teams.Teams.live_problems)
        self.assertEqual(set(re.findall(r'add\("([a-z_]+)"', source)) - live | set(re.findall(r'why == "([a-z_]+)"', source)),
                         set(teams.ABILITY_CODES))
        self.assertLessEqual(set(teams.ABILITY_CODES), set(service.PROBLEM_CODES))
        # and the form asks what the plan's own check asks, each by its code
        form = self.block("export function teamProblems(", "\n}\n")
        asked_by_form = set(re.findall(r'add\("(team_[a-z_]+)"', form))
        self.assertEqual(given - asked_by_form, set())
        self.assertEqual(live - asked_by_form, set())
        # what a plan may hold and what a run of it may use
        shown = {k: int(v) for k, v in re.findall(r"(\w+): (\d+)", self.block("export const TEAM_LIMITS = {", "}"))}
        self.assertEqual(shown, {"steps": config.MAX_TEAM_STEPS, "needs": config.MAX_NEEDS, "title": config.TITLE_CHARS,
                                 "retries": config.MAX_RETRIES, "depth": teams.MAX_DEPTH, "agents": teams.MAX_AGENTS})
        run = {k: (int(a), int(b), int(c)) for k, a, b, c in re.findall(
            r"(\w+): \[(\d+), (\d+), (\d+)\]", self.block("export const TEAM_RUN_LIMITS = {", "}"))}
        fields = config.TeamLimits.model_fields
        bounds = {name: (next(m.ge for m in f.metadata if hasattr(m, "ge")), next(m.le for m in f.metadata if hasattr(m, "le")),
                         f.default) for name, f in fields.items()}
        self.assertEqual(run, bounds)
        self.assertEqual(set(run), {"calls", "tokens", "minutes"})
        # what a condition may be asked of a step, how a step of a run stands, and why it was not run
        outcomes = re.findall(r'"([a-z_]+)"', self.block("export const OUTCOMES: Outcome[] = [", "]"))
        self.assertEqual(tuple(outcomes), choices(config.When.model_fields["outcome"].annotation))
        self.assertEqual(set(re.findall(r'"([a-z_]+)"', self.block("export type Outcome = ", ";"))), set(outcomes))
        states = re.findall(r'"([a-z_]+)"', self.block("export const TEAM_STEP_STATES = [", "]"))
        self.assertEqual(tuple(states), (teams.PENDING, teams.RUNNING, teams.ASKING, teams.DONE, teams.FAILED, teams.STOPPED,
                                         teams.SKIPPED))
        self.assertEqual(set(re.findall(r'case "([a-z_]+)":', self.block("export function teamStepWords(", "\n}\n"))), set(states))
        reasons = re.findall(r'"([a-z_]+)"', self.block("export const TEAM_STEP_REASONS = [", "]"))
        self.assertEqual(tuple(reasons), (*teams.SKIPS, teams.RUN_MISSING))
        self.assertEqual(set(re.findall(r'case "([a-z_]+)":', self.block("export function teamStepReasonWords(", "\n}\n"))), set(reasons))
        # what an approval was asked for, as the feed and a run's account tell it: the engine's five, each with words
        asked = re.findall(r'"([a-z_]+)"', self.block("export const ASKED_FOR = [", "]"))
        self.assertEqual(tuple(asked), activity.ASKED)
        for told in ("runEventWords", "feedWords"):
            block = self.block(f"export function {told}(", "\n}\n")
            self.assertEqual(set(re.findall(r'what === "([a-z_]+)"', block)) | {"action"}, set(asked), told)   # an action is the rest
        # how a run came to start: the feed and a run's own account say each of the four
        self.assertEqual(set(re.findall(r'(?:return|else) "([a-z]+)"', inspect.getsource(activity._how))),   # noqa: SLF001
                         {"team", "try", "timetable", "hand"})
        for how in ("team", "try", "timetable"):
            self.assertIn(f'e.how === "{how}"', self.block("export function runEventWords(", "\n}\n"))
            self.assertIn(f'i.how === "{how}"', self.block("export function feedWords(", "\n}\n"))
        # the kinds of record, and of step
        self.assertEqual((service.AGENT, service.TEAM), ("agent", "team"))
        self.assertIn('kind: "agent" | "team";', self.ts)
        # the limits the pages put into words; how many steps run at once is the operator's to set
        page = (PAGES / "Plan.tsx").read_text(encoding="utf-8")
        self.assertIn("session.team_steps_at_once", page)
        self.assertEqual(Settings.studio_retry_after, (300, 1800))

    def test_what_a_flow_may_hold_is_the_engines(self) -> None:
        def listed(name: str, of: str) -> tuple[str, ...]:
            return tuple(re.findall(r'"([a-z_]+)"', self.block(f"export const {name}: {of}[] = [", "]")))

        # the kinds of step, and which of them produce a result, wait for a person or tell people
        self.assertEqual(choices(config.TeamStep.model_fields["kind"].annotation), config.STEP_KINDS)
        self.assertEqual((listed("STEP_KINDS", "StepKind"), listed("RESULT_KINDS", "StepKind"), listed("CHECKPOINT_KINDS", "StepKind"),
                          listed("TELLING_KINDS", "StepKind")),
                         (config.STEP_KINDS, config.RESULT_KINDS, config.CHECKPOINT_KINDS, config.TELLING_KINDS))
        self.assertEqual(set(re.findall(r'"([a-z_]+)"', self.block("export type StepKind = ", ";"))), set(config.STEP_KINDS))
        self.assertEqual(set(config.DIRECT_KINDS), set(config.RESULT_KINDS) - {"agent"})
        worded = set(re.findall(r'case "([a-z_]+)":', self.block("export function kindWords(", "\n}\n")))
        self.assertEqual(worded | {"agent"}, set(config.STEP_KINDS))                    # an agent's step is the rest
        named = set(re.findall(r'case "([a-z_]+)":', self.block("export function stepName(", "\n}\n")))
        self.assertEqual(named | {"agent"}, set(config.STEP_KINDS))
        self.assertEqual(set(teams.KIND_NAMES), set(config.CHECKPOINT_KINDS) | set(config.TELLING_KINDS))
        # what a step of each kind must name: the form's own check of a step is the model's
        finished = self.block("export function stepFinished(", "\n}\n")
        for kind, field in (("agent", "agent_id"), ("data", "source"), ("ability", "ability"), ("message", "to"), ("notify", "to")):
            self.assertRegex(finished, rf'case "{kind}": return Boolean\(s\.{field}\)')
        # who is told: the audiences of the workspace and nobody by name
        self.assertEqual(choices(config.TeamStep.model_fields["to"].annotation), config.AUDIENCES)
        self.assertEqual(listed("RECIPIENTS", "Recipients"), config.AUDIENCES)
        self.assertEqual(int(re.search(r"export const MESSAGE_CHARS = (\d+);", self.ts).group(1)), config.MESSAGE_CHARS)
        # a condition on a figure: the four comparisons, each a choice and a sentence
        self.assertEqual(choices(config.When.model_fields["op"].annotation), config.COMPARISONS)
        self.assertEqual(listed("COMPARISONS", "Comparison"), config.COMPARISONS)
        self.assertEqual(set(re.findall(r'"([a-z_]+)"', self.block("export type Comparison = ", ";"))), set(config.COMPARISONS))
        for words in ("comparisonWords", "whenWords"):
            cases = set(re.findall(r'case "(gt|gte|lt|lte)":', self.block(f"export function {words}(", "\n}\n")))
            self.assertEqual(len(cases), len(config.COMPARISONS) - 1, words)             # the last one is the rest
        # the financial data sources: every figure but a KPI has its words here, and a KPI has none (the KPIs page names it)
        self.assertEqual(listed("UNITS", "Unit"), sources.UNITS)
        self.assertEqual(set(re.findall(r'"([a-z_]+)"', self.block("export type Unit = ", ";"))), set(sources.UNITS))
        self.assertLessEqual(set(re.findall(r'case "([a-z_]+)":', self.block("export function unitWords(", "\n}\n"))), set(sources.UNITS))
        figures_block = self.block("export const FIGURE_WORDS: Record<string, Record<string, string>> = {", "\n};")
        worded_figures = {source: set(re.findall(r"(\w+): N\(", body))
                          for source, body in re.findall(r"^  (\w+): \{(.*?)\},$", figures_block, re.M | re.S)}
        self.assertEqual(worded_figures, {s.id: set(s.figures) for s in sources.SOURCES.values() if s.id != "kpis"})
        # what a decision in the middle of a plan is, on the card and in a run's account
        approvals = (PAGES / "Approvals.tsx").read_text(encoding="utf-8")
        agent = (PAGES / "Agent.tsx").read_text(encoding="utf-8")
        self.assertIn(f'a.action.does === "{review.SENDS}"', approvals)
        self.assertIn('a.asks === "approval"', approvals)
        for what in activity.ASKED:
            if what not in ("review", "action"):
                self.assertIn(f'x.what === "{what}"', agent, what)
        # a working copy is kept under the names the engine knows, and a failed try of a step the Desk does waits as the page says
        builder = (PAGES / "Builder.tsx").read_text(encoding="utf-8")
        self.assertIn(f'/agent-working-copies/${{id || (team ? "{working.NEW_TEAM}" : "{working.NEW}")}}', builder)
        plan = (PAGES / "Plan.tsx").read_text(encoding="utf-8")
        self.assertEqual((StepBase.model_fields["retry_delay"].default, "After half a minute, and then after a minute." in plan), (30, True))

    def test_what_a_test_reports_in_codes_has_words(self) -> None:
        limits = set(re.findall(r'"([a-z_]+)"', self.block("export const TEST_LIMITS = [", "]")))
        self.assertEqual(limits, set(trial.LIMITS))
        self.assertEqual(set(re.findall(r'case "([a-z_]+)":', self.block("export function limitWords(", "\n}\n"))), limits)
        # the limits a report can state are named in the function that states them, and are all of them
        self.assertEqual(set(re.findall(r'"([a-z_]+)"', inspect.getsource(trial.report).split("limits = ")[1].split("return {")[0])) - {"kind"},
                         set(trial.LIMITS))
        reasons = set(re.findall(r'"([a-z_]+)"', self.block("export const LEFT_OUT = [", "]")))
        self.assertEqual(reasons, set(trial.LEFT_OUT))
        self.assertEqual(set(re.findall(r'case "([a-z_]+)":', self.block("export function leftOutWords(", "\n}\n"))), reasons)
        given = set(re.findall(r'"(unknown_ability|role_too_low|ability_off|sealed|nothing_in_copy|not_available)"', inspect.getsource(trial.plan)))
        self.assertEqual(given - {"not_available"}, set(trial.LEFT_OUT))       # not_available is what "not today" is made of
        # the periods the page offers, and the states it reads a test again in
        self.assertEqual(tuple(int(n) for n in re.findall(r"\d+", self.block("export const TEST_DAYS = [", "]"))), service.TEST_DAYS)
        self.assertEqual(tuple(re.findall(r'"([a-z_]+)"', self.block("export const TEST_WORKING = [", "]"))), service.UNDER_WAY)

    def test_the_kinds_the_audiences_and_the_channels_are_the_engines(self) -> None:
        kinds = set(re.findall(r"(\w+): N\(", self.block("export const KIND_WORDS: Record<AbilityKind, string> = {", "}")))
        self.assertEqual(kinds, {abilities.CALCULATE, abilities.READ, abilities.READ_OUTSIDE, abilities.CREATE, abilities.WRITE})
        listed = re.findall(r'"([a-z_]+)"', self.block("export const KINDS: AbilityKind[] = [", "]"))
        self.assertEqual(sorted(listed), sorted(kinds))
        channels = re.findall(r'"([a-z_]+)"', self.block("export const CHANNELS: Channel[] = [", "]"))
        self.assertEqual(channels, list(config.CHANNELS))
        recipients = re.findall(r'"([a-z_]+)"', self.block("export const RECIPIENTS: Recipients[] = [", "]"))
        self.assertEqual(recipients, list(get_args(Output.model_fields["recipients"].annotation)))

    def test_every_question_of_a_proposed_draft_has_words(self) -> None:
        asked = set(re.findall(r'"code": "([a-z_]+)"', inspect.getsource(propose.from_fields)))
        of_a_template = set(re.findall(r'"code": "([a-z_]+)"', inspect.getsource(templates.draft)))
        self.assertEqual(of_a_template - asked, {"abilities_not_yet"})         # the one question only a template asks
        self.assertEqual(asked | of_a_template, set(propose.QUESTION_CODES))
        # and the questions only a draft from something saved asks (saved.py)
        of_something_saved = set(re.findall(r'"code": "([a-z_]+)"', inspect.getsource(saved)))
        self.assertEqual(of_something_saved, set(saved.QUESTION_CODES))
        worded = set(re.findall(r'case "([a-z_]+)":', self.block("export function questionWords(", "\n}\n")))
        self.assertEqual(worded, set(propose.QUESTION_CODES) | set(saved.QUESTION_CODES) | set(portable.QUESTION_CODES))
        # the kinds of saved thing, in the order they are offered, each with a heading and a way to say one of them
        kinds = re.findall(r'"([a-z_]+)"', self.block("export const SAVED_KINDS = [", "]"))
        self.assertEqual(kinds, list(saved.KINDS))
        for function in ("export function savedKindWords(", "export function savedThingWords("):
            named = set(re.findall(r'case "([a-z_]+)":', self.block(function, "\n}\n")))
            self.assertEqual(named, set(saved.KINDS) - {"close"}, function)       # the last kind is the default of each
        # what the address of the new-agent page may ask for is a kind and an id of the shape a request takes
        limits = {k: getattr(m, k) for m in routes.SavedIn.model_fields["id"].metadata for k in ("pattern", "min_length", "max_length")
                  if getattr(m, k, None) is not None}
        self.assertEqual(limits, {"pattern": r"^[A-Za-z0-9_-]+$", "min_length": 1, "max_length": 80})
        self.assertIn(r"/^[A-Za-z0-9_-]{1,80}$/", self.ts)
        reasons = set(re.findall(r'why === "([a-z_]+)"', self.block("export function rulesWords(", "\n}\n")))
        self.assertLessEqual(reasons, set(propose.RULES_REASONS))
        self.assertEqual(int(re.search(r"export const SENTENCE_CHARS = (\d+);", self.ts).group(1)), propose.SENTENCE_CHARS)
        # the shapes a proposal's timetable may take are the builder's own
        self.assertEqual(set(propose.EVERY) | {"custom"}, set(re.findall(r'\["([a-z_]+)", N\(', self.block("export const EVERY: [Every, string][] = [", "];"))))
        self.assertEqual(list(propose.MINUTES), [int(n) for n in re.findall(r"\d+", self.block("export const MINUTES = [", "]"))])

    def test_what_is_said_of_an_agents_file_is_the_engines(self) -> None:
        # the format's name and version, the ending of a file's name and its size are said once more in the interface
        said = self.block("export const AGENT_FILE = {", "}")
        self.assertEqual((re.search(r'format: "([^"]+)"', said).group(1), int(re.search(r"version: (\d+)", said).group(1)),
                          re.search(r'suffix: "([^"]+)"', said).group(1), int(re.search(r"chars: (\d+)", said).group(1))),
                         (portable.FORMAT, portable.FORMAT_VERSION, portable.SUFFIX, portable.FILE_CHARS))
        # what a file leaves behind: every code the engine gives, each with a sentence
        source = inspect.getsource(portable)
        self.assertEqual(set(re.findall(r'left\.append\(\{"code": "([a-z_]+)"', source)), set(portable.LEFT_OUT))
        listed = re.findall(r'"([a-z_]+)"', self.block("export const FILE_LEFT_OUT = [", "]"))
        self.assertEqual(tuple(listed), portable.LEFT_OUT)
        self.assertEqual(set(re.findall(r'case "([a-z_]+)":', self.block("export function fileLeftOutWords(", "\n}\n"))), set(listed))
        # what a draft from a file asks: the questions any draft asks, and three of its own
        asked = set(re.findall(r'"code": "([a-z_]+)"', inspect.getsource(portable.draft)))
        self.assertEqual({code for code in asked if code.startswith("file_")}, set(portable.QUESTION_CODES))
        self.assertLessEqual(asked - set(portable.QUESTION_CODES) - {"check_timetable"}, set(propose.QUESTION_CODES))
        self.assertIn('"check_timetable" if', inspect.getsource(portable.draft))
        # every reason a file is refused for is one the module lists, and has words (the test of refusals above)
        self.assertEqual(set(re.findall(r'code="(agent_file_[a-z_]+)"', source)), set(portable.REFUSALS))
        worded = set(re.findall(r'case "([a-z_]+)":', self.block("export function refusalWords(", "\n}\n")))
        self.assertLessEqual(set(portable.REFUSALS), worded)
        # the builder hands the Desk the whole document and reads nothing out of it itself; the agent's page saves
        # what the Desk answered, under the name the Desk gave
        builder = (PAGES / "Builder.tsx").read_text(encoding="utf-8")
        self.assertIn('post<Proposal>(wsPath(ws, "/agent-files"), { file: parsed.document })', builder)
        self.assertNotIn("parsed.document.", builder)
        self.assertIn('proposal.source === "file" ? tr("From the file “{name}”. Nothing is saved yet."', builder)
        page = (PAGES / "Agent.tsx").read_text(encoding="utf-8")
        self.assertIn("JSON.stringify(out.file, null, 2)", page)
        self.assertIn("link.download = out.name;", page)
        self.assertIn("a.can.export &&", page)
        self.assertIn('"export"', self.block("export type Action = ", ";"))
        self.assertIn('"file"', self.block("export type Proposal = {", "\n"))

    def test_what_is_said_of_the_catalog_is_the_engines(self) -> None:
        # the ten categories, in the engine's order, each with a name in the reader's words
        listed = re.findall(r'"([a-z_]+)"', self.block("export const CATALOG_CATEGORIES = [", "]"))
        self.assertEqual(tuple(listed), portable.CATEGORIES)
        self.assertEqual(set(re.findall(r'case "([a-z_]+)":', self.block("export function categoryWords(", "\n}\n"))), set(listed))
        self.assertEqual(set(portable.About.model_fields["category"].annotation.__args__), set(portable.CATEGORIES))
        self.assertEqual(set(catalog.BUILT_IN_CATEGORY), set(templates.IDS))
        self.assertLessEqual(set(catalog.BUILT_IN_CATEGORY.values()), set(portable.CATEGORIES))
        # where an entry is from, and what an entry holds
        sources = re.findall(r'"([a-z_]+)"', self.block("export const CATALOG_SOURCES = [", "]"))
        self.assertEqual(sources, [catalog.BUILT_IN, catalog.FILE])
        given = set(re.findall(r'"([a-z_]+)": ', inspect.getsource(catalog._from_file).split("return {", 1)[1]))      # noqa: SLF001
        self.assertEqual(given, set(re.findall(r'"([a-z_]+)": ', inspect.getsource(catalog._built_in).split("return {", 1)[1])))  # noqa: SLF001
        self.assertEqual(_typed(self.block("export type CatalogEntry = {", "export type Catalog = "), stop=True), given)
        # what is said of a signature is the engine's four answers and no fifth: "Signed by" only of one that was
        # checked against a key this Desk trusts, and a failed check is never shown as an unsigned file
        self.assertEqual(catalog.UNSIGNED, "none")
        said = self.block("export function signatureWords(", "\n}\n")
        self.assertIn('signature === "none" ? tr("Not signed")', said)
        self.assertIn('signature === "verified" ? tr("Signed by {publisher}", { publisher })', said)
        self.assertIn('signature === "untrusted" ? tr("Signed, with a key this Desk does not trust")', said)
        self.assertTrue(said.rstrip().endswith(': tr("Signature check failed");'))
        self.assertEqual(set(re.findall(r'signature === "([a-z]+)"', said)) | {"invalid"},
                         {portable.UNSIGNED, portable.SIGNED_VERIFIED, portable.SIGNED_UNTRUSTED, portable.SIGNED_INVALID})
        builder = (PAGES / "Builder.tsx").read_text(encoding="utf-8")
        self.assertIn('signatureWords(proposal.signature ?? "none", tr, proposal.about?.publisher ?? "")', builder)
        self.assertNotRegex(builder, r'signature === "')            # one place decides the words, for both pages
        self.assertNotRegex(self.ts, r'tr\("[^"]*\b[Vv]erified\b')
        self.assertNotIn('"signature": "verified"', inspect.getsource(catalog))
        # the page asks the Desk and nobody else, and using an entry is the builder's draft
        page = (PAGES / "Catalog.tsx").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"\b(?:get|post|put|del)<[^>]*>\((.*?)\), \[", page), ["wsPath(ws, `/agent-catalog?lang=${lang()}`)"])
        self.assertEqual(len(re.findall(r"\b(?:get|post|put|del|upload|download)[<(]", page)), 1)
        self.assertNotRegex(page, r"https?://|fetch\(")
        self.assertIn("go(`agents/new?catalog=${e.id}`)", page)
        self.assertIn("{editor && <button", page)
        builder = (PAGES / "Builder.tsx").read_text(encoding="utf-8")
        self.assertIn("get<Proposal>(wsPath(ws, `/agent-catalog/${entry}?lang=${lang()}`))", builder)
        self.assertIn("catalogFromAddress(query().get(\"catalog\"))", builder)

    def test_what_a_reading_of_a_policy_says_in_codes_has_words(self) -> None:
        def listed(name: str) -> list[str]:
            return re.findall(r'"([a-z_]+)"', self.block(f"export const {name} = [", "]"))

        def worded(function: str) -> set[str]:
            return set(re.findall(r'case "([a-z_]+)":', self.block(f"export function {function}(", "\n}\n")))

        # the four lists of codes are the engine's, in its order, and each code has a sentence of its own
        self.assertEqual(listed("POLICY_READ_AS"), list(policy.READ_AS))
        self.assertEqual(listed("POLICY_UNCLEAR"), list(policy.UNCLEAR_CODES))
        self.assertEqual(listed("POLICY_CHECK"), list(policy.CHECK_CODES))
        self.assertEqual(listed("POLICY_LEFT_OUT"), list(policy.LEFT_OUT))
        self.assertEqual(worded("policyUnclearWords"), set(policy.UNCLEAR_CODES))
        self.assertEqual(worded("policyCheckWords"), set(policy.CHECK_CODES))
        self.assertEqual(worded("policyLeftOutWords"), set(policy.LEFT_OUT))
        self.assertEqual(set(re.findall(r'read === "([a-z_]+)"', self.block("export function policyReadWords(", "\n}\n"))),
                         set(policy.READ_AS) - {"as_written"})                 # the other is what is said otherwise
        # every code the module answers with is one of those it names
        source = inspect.getsource(policy)
        self.assertEqual(set(re.findall(r'"code": "([a-z_]+)"', source)), set(policy.UNCLEAR_CODES))
        self.assertEqual(set(re.findall(r'check(?:\.append\(| = \[)"([a-z_]+)"', source)), set(policy.CHECK_CODES))
        self.assertEqual(set(re.findall(r'left\["([a-z_]+)"\] \+= 1', source)), set(policy.LEFT_OUT))
        self.assertEqual(set(re.findall(r'"read": "([a-z_]+)"', source)), set(policy.READ_AS))
        # why the plain rules read a policy: the reasons a draft from a sentence has
        self.assertLessEqual(set(re.findall(r'why === "([a-z_]+)"', self.block("export function policySourceWords(", "\n}\n"))),
                             set(policy.RULES_REASONS))
        # what a reading is asked with, and what a rule may hold
        self.assertEqual({k: int(v) for k, v in re.findall(r"(\w+): (\d+)", self.block("export const POLICY_AGAINST = {", "}"))},
                         {"rules": policy.AGAINST, "chars": policy.AGAINST_CHARS})
        against = routes.PolicyIn.model_fields["against"]
        self.assertEqual(next(m.max_length for m in against.metadata if getattr(m, "max_length", None)), policy.AGAINST)
        self.assertEqual(set(config.PolicyRule.model_fields), {"text", "policy", "section", "page", "quote"})
        self.assertEqual(set(re.findall(r"(\w+):", self.block("export type PolicyRule = {", "}"))), set(config.PolicyRule.model_fields))
        # the room an agent's own rules and its rules from policies share is counted the same way on both sides:
        # the sentence before the rules has one length, and three rules that ui/test/studio.test.mjs counts with the
        # interface's own function come to the same number here
        self.assertEqual(int(re.search(r"export const POLICY_RULES_HEADING_CHARS = (\d+);", self.ts).group(1)),
                         len(config.POLICY_RULES_HEADING))
        rule = {"text": "Flag every expense over SAR 5,000 with no approval recorded.", "policy": "Expense policy.md",
                "section": "2. Approval limits", "page": 3, "quote": "Expenses over SAR 5,000 must be approved by the Finance Manager."}
        three = config.AgentConfig.model_validate({"name": "x", "policy_rules": [
            rule, rule | {"page": None}, {"text": "List travel booked late.", "policy": "Travel policy"}]}).policy_rules
        self.assertEqual((config.rules_chars("", three), config.rules_chars("Use exact arithmetic.", three)), (428, 449))
        unit_test = (ROOT / "ui" / "test" / "studio.test.mjs").read_text(encoding="utf-8")
        self.assertIn('assert.equal(rulesChars("", three), 428);', unit_test)
        self.assertIn("rulesChars(draft.instructions, draft.policy_rules)", (PAGES / "Builder.tsx").read_text(encoding="utf-8"))
        # a rule is as long as a responsibility may be, in the engine and in the form
        self.assertEqual(next(m.max_length for m in config.PolicyRule.model_fields["text"].metadata if getattr(m, "max_length", None)),
                         config.RESPONSIBILITY_CHARS)
        self.assertIn("maxLength={Math.min(LIMITS.responsibility, ", (PAGES / "Builder.tsx").read_text(encoding="utf-8"))

    def test_what_is_said_of_memory_in_codes_has_words(self) -> None:
        def listed(name: str) -> list[str]:
            return re.findall(r'"([a-z_]+)"', self.block(f"export const {name} = [", "]"))

        # why a saved memory is not told, and why one is: the engine's codes, in its order, each with words
        self.assertEqual(listed("MEMORY_LEFT_OUT"), list(memory.LEFT_OUT))
        self.assertEqual(listed("MEMORY_WHY"), list(memory.WHY))
        self.assertEqual(set(re.findall(r'case "([a-z_]+)":', self.block("export function memoryLeftOutWords(", "\n}\n"))),
                         set(memory.LEFT_OUT))
        self.assertEqual(set(re.findall(r'why === "([a-z_]+)"', self.block("export function memoryWhyWords(", "\n}\n"))),
                         {memory.PINNED})                                         # the other is what is said otherwise
        source = inspect.getsource(memory)
        self.assertEqual(set(re.findall(r"left\[([A-Z]+)\] \+= 1", source)), {"OLD", "SECRET"})
        self.assertEqual({memory.OLD, memory.SECRET, memory.PINNED, memory.MATCHES}, {*memory.LEFT_OUT, *memory.WHY})
        # the setting is a switch and a number of days on both sides, and the ages the form offers are ones the engine takes
        self.assertEqual(set(re.findall(r"(\w+):", self.block("export type MemoryUse = {", "}"))), set(config.MemoryUse.model_fields))
        ages = [int(n) for n in re.findall(r"\d+", self.block("export const MEMORY_AGES = [", "]"))]
        self.assertEqual(ages, sorted(set(ages)))
        for days in ages:
            self.assertEqual(config.MemoryUse(max_age_days=days).max_age_days, days)
        # what the page of an agent is given is what the interface expects, for an agent and for a team
        plain = config.AgentConfig.model_validate({"name": "x", "responsibilities": ["Add up what is overdue."]})
        row = {"id": "mem_1", "scope": "workspace", "category": "fact", "content": "Overdue means 30 days.", "pinned": 0,
               "created_at": 1.0, "updated_at": 2.0, "last_used_at": None, "use_count": 0, "created_by_name": "A",
               "approved_by_name": "B"}
        seen = memory.view(SimpleNamespace(db=SimpleNamespace(all=lambda *_: [row])), "ws", plain, 1)
        shown = self.block("export type MemoryView = {", "};")
        self.assertEqual(set(re.findall(r"(\w+): ", shown)), set(seen))
        self.assertEqual(set(seen), set(memory.view(None, "ws", config.AgentConfig.model_validate(      # type: ignore[arg-type]
            {"name": "t", "team": {"steps": [{"id": "a", "agent_id": "ag_0123456789abcdef0123"}]}}), 1)))
        self.assertEqual(set(re.findall(r"(\w+): ", self.block("export type MemoryTold = {", "};"))), set(seen["told"][0]))
        self.assertEqual((seen["told"][0]["saved_by"], seen["told"][0]["changed_at"], seen["told"][0]["why"]), ("B", 2.0, memory.MATCHES))
        # a run's account says what it was told, and the check of its figures names the ones that rest on memory
        self.assertIn('"memory": {"use": ', inspect.getsource(activity.of_run))
        self.assertIn("memory?: { use: boolean; max_age_days: number | null; told: { id: string; content: string }[] }", self.ts)
        self.assertIn('| from_memory(p["figure_provenance"])', inspect.getsource(figures.of_thread))
        self.assertEqual((figures.from_memory([{"figure": "50,000", "source": "memory"}, {"figure": "7", "source": "tool"}]),
                          figures.from_memory([{"figure": "7", "source": "tool"}]), figures.from_memory(None)),
                         ({"from_memory": ["50,000"]}, {}, {}))
        self.assertIn("from_memory?: string[]", self.block("export type Figures = {", "};"))

    def test_what_is_said_of_how_an_agent_has_done_is_the_engines_and_never_accuracy(self) -> None:
        def listed(name: str) -> list[str]:
            return re.findall(r'"([a-z_]+)"', self.block(f"export const {name} = [", "]"))

        # the periods, the suggestions and where each points: the engine's, each suggestion with a sentence of its own
        self.assertEqual([int(n) for n in re.findall(r"\d+", self.block("export const PERFORMANCE_DAYS = [", "]"))],
                         list(performance.PERIODS))
        self.assertEqual(listed("PERFORMANCE_SUGGESTIONS"), list(performance.SUGGESTIONS))
        self.assertEqual(listed("PERFORMANCE_ABOUT"), list(performance.ABOUT))
        self.assertEqual(set(re.findall(r'case "([a-z_]+)":', self.block("export function suggestionWords(", "\n}\n"))),
                         set(performance.SUGGESTIONS))
        source = inspect.getsource(performance)
        self.assertEqual(set(re.findall(r"add\(([A-Z_]+),", source)), {
            "SENT_BACK", "SAME_ERROR", "REFUSED_CALLS", "FIGURES_NOT_FOUND", "PASSED_OVER", "NOBODY_DECIDED", "SLOW_DECISIONS"})
        # what the engine answers is what the interface expects, key for key
        row = {"db": SimpleNamespace(all=lambda *_: [], one=lambda *_: None)}
        seen = performance.of_agent(SimpleNamespace(**row), "ws", "ag", days=30, at=1_800_000_000.0)
        shape = self.block("export type Performance = {", "\n};")
        self.assertEqual(_typed(shape), set(seen))
        for group in ("runs", "decisions", "calls", "figures", "usage", "cost", "previous", "duration"):
            inside = shape[shape.index(f"{group}: {{") + len(group) + 3:] if f"{group}: {{" in shape else None
            if inside is None:              # a group whose shape has a name of its own
                self.assertEqual((group, set(seen[group])), ("duration", _typed(self.block("export type Span = {", "};"))))
                continue
            self.assertEqual(_typed(inside, stop=True), set(seen[group]), group)
        self.assertEqual(_typed(shape[shape.index("readings: {") + 11:], stop=True), set(seen["decisions"]["readings"]))
        self.assertEqual(_typed(shape[shape.index("actions: {") + 10:], stop=True), set(seen["decisions"]["actions"]))
        # no accuracy, ever: the field is there and empty, and the type says that it cannot hold anything
        self.assertEqual((seen["accuracy"], seen["accuracy_why"], seen["estimated"]), (None, performance.NO_GROUND_TRUTH, ["cost"]))
        self.assertIn("accuracy: null; accuracy_why: string; estimated: string[];", shape)
        # the words for what people decided are counts of decisions, and do not say that a result was right
        decided = "".join(self.block(f"export function {name}(", "\n}\n") for name in (
            "decisionsWords", "suggestionWords", "tookWords", "spanWords", "costWords"))
        page = (PAGES / "Agent.tsx").read_text(encoding="utf-8")
        panel = page[page.index("function HowItHasDone("):page.index("function Crumbs(")]
        sentences = re.findall(r'tr\("((?:[^"\\]|\\.)*)"', decided + panel)
        self.assertGreater(len(sentences), 40)
        for sentence in sentences:
            for words in ("accura", "correct", "right", "wrong", "success", "precis", "quality", "%", "score", "reliab"):
                self.assertNotIn(words, sentence.lower(), sentence)
        # the one sentence that speaks of accuracy says that none is stated, and the panel shows it beside the decisions
        said = self.block("export function noAccuracyWords(", "\n}\n")
        self.assertIn("not a measure of how accurate the agent is", said)
        self.assertIn("the Desk states no accuracy", said)
        self.assertIn("{noAccuracyWords(tr)}", panel)
        # what is worked out is said to be that, wherever it is shown
        self.assertIn("Worked out, not a bill", self.block("export function costWords(", "\n}\n"))
        self.assertIn("costWords(p.cost, tr)", panel)
        # a suggestion changes nothing, and the panel says so under them
        self.assertIn("Nothing is changed by them", panel)
        self.assertNotIn("post(", panel)
        self.assertNotIn("put(", panel)

    def test_a_timetable_the_form_writes_is_one_the_engine_reads(self) -> None:
        # the five shapes of ui/src/lib/studio.ts `cronOf`, at the edges of what the form offers
        from desk_engine.workflows.cron import Cron

        for expr, weekdays in (("0 8 * * *", set(range(7))), ("45 23 * * 1-5", {1, 2, 3, 4, 5}), ("0 0 * * 0-4", {0, 1, 2, 3, 4}),
                               ("30 7 * * 0", {0}), ("15 17 * * 6", {6}), ("0 8 28 * *", set(range(7)))):
            self.assertEqual(config.Timetable(type="schedule", cron=expr).cron, expr)
            self.assertEqual(Cron(expr).weekdays, weekdays, expr)
        for shape in ('`${at} * * *`', '`${at} * * 1-5`', '`${at} * * 0-4`', '`${at} * * ${c.weekday}`', '`${at} ${c.monthDay} * *`'):
            self.assertIn(shape, self.ts)


if __name__ == "__main__":
    unittest.main()
