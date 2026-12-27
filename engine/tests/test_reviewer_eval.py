"""The evaluation of the independent reviewer (``tests/reviewer_eval.py``), run with replies written by hand.

Two things are held here. The set is what it says: ``Audit`` works every file out again from its sources, without reading
what was planted, and has to come to the same error at the same place, or to none. And the scoring gives each hand-written
control the score worked out for it on paper. No model is called, and nothing here says how good a reviewer is.
"""

from __future__ import annotations

import contextlib
import io
import re
import time
import unittest
from typing import Any

from desk_engine.files.review import _normalise_target, review_text, valid_targets
from tests import reviewer_eval as ev
from tests.helpers import Harness

MONTH = re.compile(rf"(?:{ev.MONTHS}) \d{{4}}")
CENT = 0.005


class Audit:
    """What is wrong in one built file, as (kind, place): worked out from the figures it shows, its labels and its
    sources. It never sees the kind, the place or the reason written in the fixture."""

    def __init__(self, f: dict[str, Any]) -> None:
        self.model, self.faults = f["model"], []
        self.period = f["model"]["title"].rsplit(", ", 1)[1]
        self.sources = {}
        for line in f["sources"]:
            name, period, amount = line.split(" | ")
            unit, figure = amount.rsplit(" ", 1)
            self.sources[name, period] = (unit, float(figure.replace(",", "")), line)
        blocks = self.model["sheets"][0]["blocks"]
        self.note = blocks[0]["text"]
        self.table = next(b for b in blocks if b["type"] == "table")
        self.labels = [c["label"] for c in self.table["columns"]]
        self.rows = {r[0]["v"]: r for r in self.table["rows"]}
        for row in self.table["rows"]:
            for label, cell in list(zip(self.labels, row, strict=True))[1:]:
                self._calculated(label, row, cell) if cell["st"] == "computed" else self._typed(label, row, cell)
        if self.table["total"]:
            for i, cell in enumerate(self.table["total"][1:], 1):
                if self.table["columns"][i].get("formula"):
                    self._calculated(self.labels[i], self.table["total"], cell)
                else:
                    self._expect("total", cell, sum(r[i]["v"] for r in self.table["rows"]))
        for item in next((b["items"] for b in blocks if b["type"] == "kpis"), []):
            self._kpi(item["label"], item["cell"])
        for section in (self.model["report"] or {}).get("sections", []):
            for p in section["blocks"]:
                self._sentence(p["id"], "".join(r["t"] for r in p["runs"]))

    def _expect(self, kind: str, cell: dict[str, Any], value: float, within: float = CENT) -> None:
        if abs(cell["v"] - value) > within:
            self.faults.append((kind, cell["a"]))

    @staticmethod
    def _unit(label: str) -> str:
        named = re.search(r"\((.+)\)", label)
        return named.group(1) if named else "SAR"

    def _typed(self, label: str, row: list[dict[str, Any]], cell: dict[str, Any]) -> None:
        """A figure against the one line of the sources with its name, its column and its period."""
        period = label if MONTH.fullmatch(label) else self.period
        names = [n for n in (row[0]["v"], f"{row[0]['v']}, {label.lower()}") if (n, period) in self.sources]
        if len(names) != 1:
            raise AssertionError(f"{cell['a']} has {len(names)} sources")
        unit, figure, line = self.sources[names[0], period]
        if abs(cell["v"] - figure) > CENT:
            of_other_periods = [v for (n, p), (_, v, _) in self.sources.items() if n == names[0] and p != period]
            self.faults.append(("sign" if cell["v"] == -figure else "period" if cell["v"] in of_other_periods else "source",
                                cell["a"]))
        elif next(s for s in self.model["sources"] if s["id"] == cell["s"])["detail"] != line:
            raise AssertionError(f"{cell['a']} is right, and the file names another line as its source")
        if unit != self._unit(label):
            self.faults.append(("unit", cell["a"]))
        if row[0]["v"] == "Total":
            above = [r[1]["v"] for r in self.table["rows"][:-1]]
            rounded = "rounded to whole" in self.note
            self._expect("total", cell, sum(above), 0.5 * (len(above) + 1) if rounded else CENT)

    def _calculated(self, label: str, row: list[dict[str, Any]], cell: dict[str, Any]) -> None:
        """A column worked out from the two before it: what its heading promises, from the figures shown."""
        a, b = row[1]["v"], row[2]["v"]
        if label in ("Actual less budget", "Change"):
            self._expect("sign", cell, a - b if label != "Change" else b - a)
        else:
            value = {"Variance % of budget": lambda: (a - b) / b, "Change % on April": lambda: (b - a) / a}[label]()
            self._expect("base", cell, value, 0.0005)

    def _kpi(self, label: str, cell: dict[str, Any]) -> None:
        if label == "Total warehouse costs":
            self._expect("total", cell, sum(r[1]["v"] for r in self.table["rows"]))
        elif label == "Gross margin % of revenue":
            revenue, cost = self.rows["Revenue"][1]["v"], self.rows["Cost of goods"][1]["v"]
            self._expect("base", cell, (revenue - cost) / revenue, 0.0005)
        else:
            raise AssertionError(label)

    def _sentence(self, place: str, text: str) -> None:
        """Every sentence has to be one of these: a file with a sentence nobody worked out is not proven clean."""
        def says(pattern: str) -> tuple[str, ...] | None:
            m = re.fullmatch(pattern, text)
            return (m.groups() or (text,)) if m else None

        below = sum(r[1]["v"] < r[2]["v"] for r in self.table["rows"]) if self.labels[-1] == "Budget" else None
        if got := says(r"(.+) was SAR ([\d,]+\.\d\d)\."):
            wrong = abs(self.rows[got[0]][1]["v"] - float(got[1].replace(",", ""))) > CENT and "source"
        elif got := says(r"The table covers (\w+) to (\w+) 2026\."):
            wrong = [f"{m} 2026" for m in got] != [self.labels[1], self.labels[-1]] and "period"
        elif got := says(r"Overtime came to (\d+) (\w+)\."):
            self.assert_total(int(got[0]))
            wrong = got[1] != self._unit(self.labels[1]) and "unit"
        elif got := says(r"The largest cost was (.+)\."):
            wrong = got[0] != max(self.table["rows"], key=lambda r: r[1]["v"])[0]["v"].lower() and "sentence"
        elif says(r"Two of the three lines were below budget\."):
            wrong = (below, len(self.rows)) != (2, 3) and "sentence"
        elif says(r"Every line was below budget\."):
            wrong = below != len(self.rows) and "sentence"
        elif got := says(r"(.+) rose; the sources do not say why\."):
            wrong = self.rows[got[0]][2]["v"] <= self.rows[got[0]][1]["v"] and "sentence"
        elif got := says(r"(.+) rose because of the new (.+)\."):
            wrong = not any(got[1] in name for name, _ in self.sources) and "sentence"
        else:
            raise AssertionError(f"nobody worked out this sentence: {text}")
        if wrong:
            self.faults.append((wrong, place))

    def assert_total(self, figure: int) -> None:
        if figure != sum(r[1]["v"] for r in self.table["rows"]):
            raise AssertionError("the sentence has another total too")


class ReviewerEvaluation(unittest.TestCase):
    h: Harness
    ws: str
    files: list[dict[str, Any]]

    @classmethod
    def setUpClass(cls) -> None:
        cls.h = Harness(script=[])
        cls.addClassCleanup(cls.h.close)
        cls.ws, cls.files = ev.scripted_workspace(cls.h)
        cls.by_id = {f["id"]: f for f in cls.files}

    # -- the set ------------------------------------------------------------------------------------------------------
    def test_half_of_at_least_forty_files_are_clean_and_every_error_has_its_place_and_kind(self) -> None:
        planted = [f for f in self.files if f["error"]]
        self.assertEqual((len(self.files), len(planted), len({f["pair"] for f in planted})), (42, 21, 21))
        for kind in ev.KINDS:
            self.assertEqual(sum(f["kind"] == kind for f in planted), 3, kind)
        for f in planted:
            self.assertTrue(f["error"]["why"] and f["error"]["about"], f["id"])
            self.assertLessEqual(set(f["error"]["places"]), valid_targets(f["model"]) - {"file"}, f["id"])

    def test_every_file_worked_out_again_from_its_sources_has_the_planted_error_or_none(self) -> None:
        for f in self.files:
            with self.subTest(f["id"]):
                faults = Audit(f).faults
                if not f["error"]:
                    self.assertEqual(faults, [])
                    continue
                self.assertEqual({kind for kind, _ in faults}, {f["kind"]})
                wrong = [place for _, place in faults]
                self.assertEqual(wrong[0], f["error"]["places"][0])
                # the other places are wrong too, are worked out from the wrong cell, or are the table's heading
                sheet, coordinate = wrong[0].rsplit("!", 1) if "!" in wrong[0] else ("", "")
                for place in set(f["error"]["places"]) | set(wrong):
                    self.assertIn(place, f["error"]["places"])
                    if place not in wrong and place != f"{sheet}!A3":
                        cell = next(c for t in self.tables(f) for r in [*t["rows"], t["total"]] for c in r if c["a"] == place)
                        letter, row = re.fullmatch(r"([A-Z])(\d+)", place.rsplit("!", 1)[1]).groups()
                        self.assertEqual(cell["st"], "computed", place)
                        self.assertTrue(letter == "D" or letter == coordinate[0] or row == coordinate[1:], place)

    def tables(self, f: dict[str, Any]) -> list[dict[str, Any]]:
        return [b for b in f["model"]["sheets"][0]["blocks"] if b["type"] == "table"]

    def test_the_automatic_checks_find_none_of_the_errors(self) -> None:
        # so a finding scored here is the reviewer's own and never one it was handed
        for f in self.files:
            self.assertEqual(f["checks"], [], f["id"])
            self.assertEqual((f["model"]["summary"]["cells_unverified"], f["model"]["summary"]["text_unverified"]), (0, 0))

    def test_the_reviewer_can_see_the_error_and_is_not_told_of_it(self) -> None:
        for f in self.files:
            text = review_text(f["model"], f["checks"])
            self.assertNotRegex(text, r"(?i)planted|\bclean\b|error|twin")
            if f["error"]:
                self.assertNotIn(f["error"]["why"], text)
                self.assertNotEqual(text, review_text(self.by_id[f"{f['pair']}/clean"]["model"], []), f["id"])

    def test_the_app_sends_the_same_request_for_a_review_of_the_file(self) -> None:
        f = self.by_id["supplier-balance/planted"]
        script = ev.control_script("finds every error", f, ev.load_replies())
        self.h.llm.script = list(script)
        ev.review_one(self.h, self.ws, f)
        ours = self.h.llm.calls[-2:]
        self.h.llm.script = list(script)
        path = f"/api/w/{self.ws}/files/{f['file_id']}"
        self.h.api("POST", f"{path}/review", json={})
        deadline = time.time() + 10
        while (seen := self.h.api("GET", path))["file"]["review_status"] == "running" and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(seen["file"]["review_status"], "done")
        self.assertEqual([x["target"] for x in seen["findings"]], ["Suppliers!B6"])
        for mine, apps in zip(ours, self.h.llm.calls[-2:], strict=True):
            self.assertEqual([(m["role"], m.get("content")) for m in mine["messages"]],
                             [(m["role"], m.get("content")) for m in apps["messages"]])
            self.assertEqual(mine["tools"], apps["tools"])

    # -- the controls -------------------------------------------------------------------------------------------------
    def test_every_hand_written_control_gets_the_score_worked_out_for_it(self) -> None:
        # Worked out on paper. "Flags everything" puts one finding on each of the 572 cells, headings, paragraphs and
        # files (286 in the clean files, and as many in their twins). 48 of them are places of an error: 21 find it,
        # 27 repeat it, and 524 are false alarms.
        expected = {        # pairs right, found, of the scored; clean files flagged, of the scored; false alarms, at the place; repeats
            "finds every error": (21, 21, 21, 0, 21, 0, 0, 0),
            "records nothing": (0, 0, 21, 0, 21, 0, 0, 0),
            "flags everything": (0, 21, 21, 21, 21, 524, 0, 27),
            "right place, wrong error": (0, 0, 21, 0, 21, 21, 21, 0),
            "uneven": (5, 6, 21, 3, 21, 7, 1, 1),
            "breaks off": (14, 14, 14, 0, 14, 0, 0, 0),
        }
        self.assertEqual(list(ev.CONTROLS), list(expected))
        for control, score in expected.items():
            with self.subTest(control):
                s = ev.summary(self.files, ev.run_control(self.h, self.ws, self.files, control))
                self.assertEqual((s["pairs_right"], s["found"], s["planted_scored"], s["clean_flagged"], s["clean_scored"],
                                  s["false_alarms"], s["at_place"], s["repeats"]), score)
                self.assertEqual((s["pairs"], s["planted"], s["clean"]), (21, 21, 21))
                self.assertEqual(sum(s["false_alarms_by_severity"].values()), s["false_alarms"])
                self.assertEqual(sum(s["found_by_severity"].values()), s["found"])

    def test_the_hand_written_replies_point_at_places_that_exist(self) -> None:
        # an address the file does not have would be moved to "file" without a word
        replies = ev.load_replies()
        self.assertIn("No model wrote any of this", replies["about"])
        self.assertEqual(sorted(replies["right"]), sorted({f["pair"] for f in self.files}))
        named = [(f"{pair}/planted", x) for pair, x in replies["right"].items()]
        named += [(file_id, x) for file_id, found in replies["uneven"].items() for x in found]
        for file_id, (target, severity, *_) in named:
            self.assertIn(target, valid_targets(self.by_id[file_id]["model"]), file_id)
            self.assertIn(severity, ev.SEVERITIES)

    def test_a_review_that_does_not_end_is_not_a_review_that_found_nothing(self) -> None:
        f = self.by_id["supplier-balance/planted"]
        found = [("add_finding", {"target": "Suppliers!B6", "severity": "high", "title": "Does not match its source"})]
        for script, why in (([found, ev.BreaksOff("The balance of the")], "cut off"), ([""], "empty"),
                            ([found] * 10, "step limit")):
            with self.subTest(why):
                self.h.llm.script = script
                r = ev.review_one(self.h, self.ws, f)
                self.assertEqual((r["scored"], r["found"], r["false_alarms"]), (False, None, []))
                self.assertIn(why, r["why"])

    # -- one finding --------------------------------------------------------------------------------------------------
    def judged(self, file_id: str, *findings: tuple[str, str]) -> tuple[bool, int, int]:
        f = self.by_id[file_id]
        r = ev.score(f["error"], [{"target": _normalise_target(t, valid_targets(f["model"])), "severity": "high",
                                   "title": title, "body": ""} for t, title in findings])
        return bool(r["found"]), r["repeats"], len(r["false_alarms"])

    def test_what_counts_as_found_as_a_repeat_and_as_a_false_alarm(self) -> None:
        supplier, credit = "supplier-balance/planted", "credit-notes/planted"
        for file_id, findings, expected in (
            (supplier, [("Suppliers!B6", "Not what the source says")], (True, 0, 0)),
            (supplier, [("Suppliers!B6", "Should be 8,415.50")], (True, 0, 0)),               # the right figure, no word
            (supplier, [("Suppliers!B6", "Should be 8415.5")], (True, 0, 0)),
            (supplier, [("Suppliers!B6", "Should be 18,415.50")], (False, 0, 1)),
            (supplier, [("Suppliers!B8", "A line of this total is not what its source says")], (True, 0, 0)),
            (supplier, [("Suppliers!B5", "Not what the source says")], (False, 0, 1)),        # the line above it
            (supplier, [("Suppliers!B7", "B6 does not match its source")], (True, 0, 0)),     # another cell, naming the place
            (supplier, [("file", "A balance does not match its source")], (False, 0, 1)),     # which one?
            (supplier, [("file", "The freight agent does not match its source")], (True, 0, 0)),
            (supplier, [("Suppliers!B4:B7", "B6 does not match its source")], (True, 0, 0)),  # moved to the file by the app
            (supplier, [("Suppliers!B6", "Not its source"), ("Suppliers!B8", "Not its source")], (True, 1, 0)),
            (supplier, [("Suppliers!B6", "Not its source"), ("Suppliers!B4", "Not its source")], (True, 0, 1)),
            (supplier, [("Suppliers!B6", "It may be too low")], (False, 0, 1)),
            (credit, [("Invoicing!B5", "Should be negative")], (True, 0, 0)),
            (credit, [("Invoicing!B5", "2,350.00 is high for March")], (False, 0, 1)),        # its digits are right
            ("credit-notes/clean", [("Invoicing!B5", "Should be positive")], (False, 0, 1)),
            ("credit-notes/clean", [], (False, 0, 0)),
        ):
            with self.subTest(findings):
                self.assertEqual(self.judged(file_id, *findings), expected)

    def test_a_modal_verb_is_not_the_month_of_may(self) -> None:
        self.assertEqual(self.judged("electricity-of-february/planted", ("Utilities!B5", "This may be too high")), (False, 0, 1))
        self.assertEqual(self.judged("electricity-of-february/planted", ("Utilities!B5", "This is of February")), (True, 0, 0))

    def test_a_false_alarm_in_either_file_and_a_missing_file_each_cost_the_pair(self) -> None:
        pair = [f for f in self.files if f["pair"] == "supplier-balance"]
        clean, planted = (f["id"] for f in pair)
        nothing = ev.score(None, [])
        right = {"target": "Suppliers!B6", "severity": "low", "title": "Not its source"}
        other = {"target": "Suppliers!B4", "severity": "low", "title": "Round this"}
        found, noisy = ev.score(pair[1]["error"], [right]), ev.score(pair[1]["error"], [right, other])
        for results, pairs_right in (({clean: nothing, planted: found}, 1), ({clean: nothing, planted: noisy}, 0),
                                     ({clean: ev.score(None, [other]), planted: found}, 0), ({planted: found}, 0)):
            self.assertEqual(ev.summary(pair, results)["pairs_right"], pairs_right)
        s = ev.summary(pair, {planted: found})
        self.assertEqual((s["found"], s["planted_scored"], s["clean_scored"], s["clean"]), (1, 1, 0, 1))
        self.assertEqual(s["found_by_severity"], {"high": 0, "medium": 0, "low": 1})

    # -- the report ---------------------------------------------------------------------------------------------------
    def test_the_verdict_does_not_let_a_silent_or_a_noisy_reviewer_look_good(self) -> None:
        lines = {c: ev.verdict(c, ev.summary(self.files, ev.run_control(self.h, self.ws, self.files, c)))
                 for c in ("records nothing", "flags everything", "breaks off")}
        self.assertEqual(lines["records nothing"], "records nothing: 0 of 21 (0%) pairs right; found 0 of 21 (0%) planted "
                         "errors; 0 of 21 (0%) clean files flagged wrongly; 0 false alarms over all files.")
        self.assertEqual(lines["flags everything"], "flags everything: 0 of 21 (0%) pairs right; found 21 of 21 (100%) "
                         "planted errors; 21 of 21 (100%) clean files flagged wrongly; 524 false alarms over all files.")
        self.assertTrue(lines["breaks off"].endswith("; INCOMPLETE, 14 of 42 files not scored."), lines["breaks off"])
        self.assertEqual(ev.verdict("m", ev.summary(self.files, {})),
                         "m: none of the 42 files was scored, so this says nothing about the reviewer.")

    def test_the_report_names_every_miss_false_alarm_and_unscored_file(self) -> None:
        results = ev.run_control(self.h, self.ws, self.files, "uneven")
        results["stock-heading/clean"] = ev.score(None, None, "The model's review was cut off (length).")
        report = ev.format_report("someone", self.files, results)
        for line in ("| a reversed sign | 0 of 3 | 1 of 3 | 1 of 3 | 0 |", "| a wrong unit or currency | 0 of 3 | 0 of 3 | 0 of 2 | 1 |",
                     "| all | 5 of 21 | 6 of 21 | 3 of 20 | 1 |",
                     "- gross-margin/planted, Shop!B7: The label says % of revenue",
                     "- electricity-of-february/planted, Utilities!B5, low (right place): Electricity looks high.",
                     "- sales-in-thousands/clean, Sales!B8, medium: Total does not add up. The regions sum to 993.",
                     "- stock-heading/clean: The model's review was cut off (length)."):
            self.assertIn(line, report)
        self.assertNotIn("- largest-cost/planted", report)          # found, and nothing else was said of it

    def test_several_attempts_are_reported_each_by_itself(self) -> None:
        attempts = [ev.run_control(self.h, self.ws, self.files, c) for c in ("finds every error", "uneven", "breaks off")]
        report = ev.evaluate_repetitions("someone", self.files, lambda: attempts.pop(0), 3)
        for n, right in ((1, 21), (2, 5), (3, 14)):
            self.assertIn(f"- someone, attempt {n} of 3: {right} of 21 ", report)
            self.assertIn(f"# Attempt {n} of 3", report)
        self.assertIn("| credit-notes | 1 / 3 | 2 / 3 | 1 / 3 | 2 |", report)
        self.assertIn("| gross-margin | 2 / 3 | 2 / 3 | 0 / 3 | 0 |", report)

    def test_the_command_without_a_model_says_that_no_model_was_measured(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ev.main([])
        self.assertTrue(out.getvalue().startswith("Hand-written controls (tests/fixtures/reviewer_eval_replies.json), not a model."))
        self.assertIn("Hand-written control “uneven”, not a model: 5 of 21 (24%) pairs right", out.getvalue())
        for args in (["--model", "m"], ["--repetitions", "0"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                ev.main(args)


if __name__ == "__main__":
    unittest.main()
