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
from typing import get_args

from desk_engine.routes import studio as routes
from desk_engine.studio import abilities, config, propose, schedule, service, templates, trial
from desk_engine.studio.config import Output

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "ui" / "src" / "lib" / "studio.ts"


@unittest.skipUnless(SOURCE.exists(), "the interface's source is not in this checkout")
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
            "abilities": config.MAX_ABILITIES, "knowledge": config.MAX_KNOWLEDGE, "note": routes.NOTE_CHARS})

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
            raised |= set(re.findall(r'code="((?:agent_|not_agent_|test_|tests_|no_sample|run_|slot_)[a-z_]*)"',
                                     path.read_text(encoding="utf-8")))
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
        # the reasons are the module's own ten names, and each has the sentence the API and the audit log carry
        self.assertEqual({schedule.BUSY, schedule.OWNER, schedule.MISSED, schedule.SUPERSEDED, schedule.NOT_ACTIVE,
                          schedule.DELETED, schedule.DEADLINE, schedule.CANCELLED, schedule.UNDECIDED,
                          schedule.CANNOT_START}, set(listed))
        self.assertEqual(len(listed), 10)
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
        # and the numbers the pages put into words are the engine's: a day for a run, an hour for a test, five
        # minutes for late, three tries
        builder = (SOURCE.parent.parent / "pages" / "studio" / "Builder.tsx").read_text(encoding="utf-8")
        self.assertEqual((schedule.RUN_SECONDS, "It had not finished a day after it started" in self.ts), (24 * 3600, True))
        self.assertEqual((schedule.TEST_SECONDS, "The test had not finished an hour after it started" in self.ts), (3600, True))
        self.assertEqual((schedule.LATE, "five minutes late or more" in builder), (300, True))
        self.assertEqual(schedule.MAX_ATTEMPTS, 3)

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
        # the periods the page offers, the states it reads a test again in, and how many it says are kept
        self.assertEqual(tuple(int(n) for n in re.findall(r"\d+", self.block("export const TEST_DAYS = [", "]"))), service.TEST_DAYS)
        self.assertEqual(tuple(re.findall(r'"([a-z_]+)"', self.block("export const TEST_WORKING = [", "]"))), service.UNDER_WAY)
        page = (SOURCE.parent.parent / "pages" / "studio" / "Test.tsx").read_text(encoding="utf-8")
        self.assertEqual((service.TESTS_KEPT, "The newest twenty are kept." in page), (20, True))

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
        worded = set(re.findall(r'case "([a-z_]+)":', self.block("export function questionWords(", "\n}\n")))
        self.assertEqual(worded, set(propose.QUESTION_CODES))
        reasons = set(re.findall(r'why === "([a-z_]+)"', self.block("export function rulesWords(", "\n}\n")))
        self.assertLessEqual(reasons, set(propose.RULES_REASONS))
        self.assertEqual(int(re.search(r"export const SENTENCE_CHARS = (\d+);", self.ts).group(1)), propose.SENTENCE_CHARS)
        # the shapes a proposal's timetable may take are the builder's own
        self.assertEqual(set(propose.EVERY) | {"custom"}, set(re.findall(r'\["([a-z_]+)", N\(', self.block("export const EVERY: [Every, string][] = [", "];"))))
        self.assertEqual(list(propose.MINUTES), [int(n) for n in re.findall(r"\d+", self.block("export const MINUTES = [", "]"))])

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
