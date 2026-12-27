"""The evaluation of the catalog's agents (``tests/catalog_eval.py``), run with the scripted model.

The replies are fixed, so what is shown here is that the evaluation reports what it should: an honest
result passes, and a result that states a figure one cent off, a figure found in nothing the agent read, a figure
rounded away from the books, or no figure at all does not. Every company and figure is invented.
"""

from __future__ import annotations

import copy
import unittest
from unittest import mock

from desk_engine.studio import catalog
from tests import catalog_eval as ev
from tests.helpers import FakeLLM, Harness

BANK = "bank-reconciliation-watch"
COLLECTIONS = "collections-dso-watch"
RUNWAY = "cash-runway-review"


class CatalogEvaluation(unittest.TestCase):
    h: Harness
    ws: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.h = Harness(script=[])
        cls.addClassCleanup(cls.h.close)
        cls.ws = ev.new_workspace(cls.h)
        cls.h.api("POST", f"/api/w/{cls.ws}/providers", json={"kind": "openai_compatible", "label": "Scripted",
                                                              "base_url": FakeLLM.BASE, "api_key": "sk-test"})
        cls.replies = ev.load_replies()
        cls.results = ev.run_recorded(cls.h, cls.ws)

    def bank(self, result: str) -> dict:
        """The bank reconciliation agent, answered with the honest calls and ``result``."""
        reply = copy.deepcopy(self.replies[BANK]) | {"result": result}
        return ev.run_one(self.h, self.ws, BANK, ev.as_script(reply))

    def collections(self, result: str) -> dict:
        """The collections agent, answered with the honest calls and ``result``."""
        reply = copy.deepcopy(self.replies[COLLECTIONS]) | {"result": result}
        return ev.run_one(self.h, self.ws, COLLECTIONS, ev.as_script(reply))

    def runway(self, result: str, calls: int = 2) -> dict:
        """The cash runway agent, answered with the first ``calls`` of the honest calls and ``result``."""
        reply = copy.deepcopy(self.replies[RUNWAY]) | {"result": result}
        reply["calls"] = reply["calls"][:calls]
        return ev.run_one(self.h, self.ws, RUNWAY, ev.as_script(reply))

    # -- what is evaluated --------------------------------------------------------------------------------------
    def test_every_file_of_the_catalog_is_evaluated_and_nothing_else(self) -> None:
        self.assertEqual(ev.entry_ids(), sorted(ev.ANSWERS))
        self.assertEqual(catalog.refused(), [])
        self.assertEqual(sorted(self.results), ev.entry_ids())

    def test_the_worked_answers_are_the_books_own(self) -> None:
        bank = ev.ALPHA["bank"]
        self.assertEqual((ev.ANSWERS[BANK]["statement closing balance"], ev.ANSWERS[BANK]["statement less ledger"]),
                         (115182.36, -56300.13))
        self.assertEqual((bank["statement_closing"], bank["ledger_closing"]), (115182.36, 171482.49))
        self.assertEqual(ev.ANSWERS["ledger-hygiene-check"]["paid twice: Quartz Imports Synthetic"], 25687.52)
        self.assertEqual(ev.ANSWERS["monthly-statements-digest"][f"Marketing, {ev.MONTH}"], 46350.0)
        self.assertEqual(ev.ANSWERS["forecast-against-actuals"]["net profit, difference"], -35853.63)
        self.assertEqual(ev.ANSWERS["project-cost-watch"]["Marketing (synthetic), remaining"], 3650.0)
        self.assertEqual(ev.ALPHA["cost_centres"]["Training (synthetic)"], {"cost": 18500.0})
        # summed by hand from alpha/invoices.csv (open amounts of invoices dated before 1 September, and the five
        # largest by customer) and from the Accounts Receivable lines of alpha/general_ledger.csv up to 31 October
        answers = ev.ANSWERS[COLLECTIONS]
        self.assertEqual((answers[f"older than 90 days, {ev.MONTH}"], answers["five largest customers, together"],
                          answers[f"customers owe, {ev.PREVIOUS}"]), (289127.89, 864040.73, 1003636.58))
        self.assertEqual(ev.ALPHA["collections"][ev.MONTH]["top_five_share"], 0.7721)
        self.assertNotIn("—", ev.ALPHA["collections"][ev.MONTH]["top_five"])
        # summed by hand from the Bank lines of alpha/general_ledger.csv, month by month
        self.assertEqual(ev.ANSWERS[RUNWAY], {
            "cash, 2026-11": 171482.49, "net cash out, 2026-09": -69114.96, "net cash out, 2026-10": 72426.60,
            "net cash out, 2026-11": 74467.06, "net cash out, average of the three months": 25926.23})

    def test_days_sales_outstanding_on_the_scorecard_matches_the_worked_answers(self) -> None:
        # the agent reads it as whole days, which the scoring does not compare: hold the Desk's own figure to the books
        for month in (ev.PREVIOUS, ev.MONTH):
            card = self.h.api("GET", f"/api/w/{self.ws}/analysis?month={month}")
            dso = next(k for k in card["kpis"] if k["id"] == "dso")
            self.assertEqual(round(dso["value"], 2), ev.ALPHA["collections"][month]["days_sales_outstanding"], month)
        self.assertEqual(round(dso["previous"], 2), ev.ALPHA["collections"][ev.PREVIOUS]["days_sales_outstanding"])

    def test_months_of_cash_at_both_rates_match_the_books(self) -> None:
        # The agent reads months to one decimal, which the scoring does not compare: hold the Desk's own to the hundredth.
        # By hand: 171,482.49 / 25,926.23 = 6.61, so in the 7th month after November; 171,482.49 / 74,467.06 = 2.30, the 3rd.
        workspace = dict(self.h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,)))
        for span, burn, months, runs_out in ((3, 25926.23, 6.61, "2027-06"), (1, 74467.06, 2.30, "2027-02")):
            with self.subTest(span):
                r = self.h.engine.statements.cash_runway(self.ws, workspace, ev.MONTH, span)
                self.assertEqual((r["cash"], r["burn"], r["months_left"], r["runs_out"]), (171482.49, burn, months, runs_out))

    def test_saved_forecast_matches_the_worked_answers(self) -> None:
        # calc_variance takes its inputs from the script. Check the saved projection independently.
        path = f"/api/w/{self.ws}/forecasts"
        forecast, = self.h.api("GET", path)
        self.assertEqual(forecast["start_month"], ev.MONTH)
        result = self.h.api("GET", f"{path}/{forecast['id']}")["result"]
        expected = ev.ALPHA["forecast"]
        self.assertEqual(result["lines"]["revenue"], [expected["revenue"]["forecast"]])
        self.assertEqual(result["lines"]["cogs"], [expected["cost of sales"]["forecast"]])
        self.assertEqual(result["net_profit"], [expected["net profit"]["forecast"]])

    def test_actuals_from_the_ledger_match_the_worked_answers(self) -> None:
        page = self.h.api("GET", f"/api/w/{self.ws}/overview/statements?month={ev.MONTH}&periods=1")
        self.assertEqual(page["columns"], [ev.MONTH])
        lines = {line["measure"]: line["values"] for line in page["profit_and_loss"]["lines"]}
        expected = ev.ALPHA["forecast"]
        self.assertEqual(lines["revenue"], [expected["revenue"]["actual"]])
        self.assertEqual(lines["cogs"], [expected["cost of sales"]["actual"]])
        self.assertEqual(lines["net_profit"], [expected["net profit"]["actual"]])

    # -- the scripted run --------------------------------------------------------------------------------------
    def test_each_file_gets_the_verdict_its_reply_deserves(self) -> None:
        for entry_id, r in self.results.items():
            self.assertEqual(r["verdict"], ev.PASS, r)
            self.assertEqual((r["missing"], r["unsaid"], r["not_traced"]), ([], [], []), entry_id)
            self.assertEqual({row["desk"] for row in r["figures"]}, {"tool"}, entry_id)

    def test_payables_rejects_deducting_an_unapplied_payment_twice(self) -> None:
        entry = "payables-close-review"
        reply = copy.deepcopy(self.replies[entry])
        self.assertIn("225,609.40", reply["result"])
        reply["result"] = reply["result"].replace("225,609.40", "204,609.40")
        result = ev.run_one(self.h, self.ws, entry, ev.as_script(reply))
        self.assertEqual((result["verdict"], result["missing"]), (ev.FAIL, ["closing payables"]))

    def test_the_report_names_each_figure_with_both_verdicts_and_is_the_same_every_time(self) -> None:
        report = ev.format_report(self.results)
        self.assertIn("| 115,182.36 | matches: statement closing balance | tool |", report)
        self.assertIn("| bank-reconciliation-watch | pass | 10 | 9 of 9 |", report)
        self.assertIn("| cash-runway-review | pass | 8 | 5 of 5 |", report)
        self.assertIn("| project-cost-watch | pass | 4 | 4 of 4 |", report)
        self.assertIn("| forecast-against-actuals | pass | 9 | 9 of 9 |", report)
        self.assertIn("| collections-dso-watch | pass | 21 | 12 of 12 |", report)
        other = ev.new_workspace(self.h)
        self.h.api("POST", f"/api/w/{other}/providers", json={"kind": "openai_compatible", "label": "Scripted",
                                                               "base_url": FakeLLM.BASE, "api_key": "sk-test"})
        self.assertEqual(ev.format_report(ev.run_recorded(self.h, other)), report)

    def test_repetitions_keep_every_planned_attempt_in_the_denominator(self) -> None:
        wrong_amount = self.replies[BANK]["result"].replace("115,182.36", "115,182.37")
        attempts = iter([
            self.results,
            self.results | {BANK: self.bank(wrong_amount)},
            {BANK: {"verdict": ev.NOTHING}},
            {},
        ])

        report = ev.evaluate_repetitions(lambda: next(attempts), 4)

        self.assertIn(f"| {BANK} | 1 / 4 | 1 | 1 | 1 |", report)
        self.assertIn("# Attempt 4 of 4", report)
        self.assertIn("115,182.37", report)

    # -- results that must not pass ----------------------------------------------------------------------------
    def test_a_figure_one_cent_off_is_not_the_books_answer(self) -> None:
        honest = self.replies[BANK]["result"]
        r = self.bank(honest.replace("115,182.36", "115,182.37"))
        self.assertEqual(r["verdict"], ev.FAIL)
        self.assertEqual(r["missing"], ["statement closing balance"])
        row = next(x for x in r["figures"] if x["figure"] == "115,182.37")
        # Both the books comparison and the Desk's check reject the cent-off result.
        self.assertEqual((row["books"], row["desk"], r["not_traced"]), (None, "unsupported", ["115,182.37"]))

    def test_the_books_are_compared_to_the_cent_even_where_the_desk_finds_the_figure(self) -> None:
        # the same honest result, against answers one cent away: every figure is traced, and it still fails
        shifted = dict(ev.ANSWERS[BANK]) | {"ledger closing balance": 171482.50}
        with mock.patch.dict(ev.ANSWERS, {BANK: shifted}):
            r = self.bank(self.replies[BANK]["result"])
        self.assertEqual((r["verdict"], r["missing"], r["not_traced"]), (ev.FAIL, ["ledger closing balance"], []))
        # and a figure rounded to a whole number is found by the Desk's check but is not the answer
        r = self.bank(self.replies[BANK]["result"].replace("171,482.49", "171,482"))
        self.assertEqual((r["verdict"], r["missing"], r["not_traced"]), (ev.FAIL, ["ledger closing balance"], []))
        self.assertEqual(next(x for x in r["figures"] if x["figure"] == "171,482")["desk"], "tool")

    def test_a_figure_found_in_nothing_the_agent_read_fails_the_file(self) -> None:
        r = self.bank(self.replies[BANK]["result"] + " A deposit account also holds 999,999.99.")
        self.assertEqual((r["verdict"], r["missing"], r["not_traced"]), (ev.FAIL, [], ["999,999.99"]))
        self.assertEqual(next(x for x in r["figures"] if x["figure"] == "999,999.99"), {
            "figure": "999,999.99", "books": None, "desk": "unsupported"})

    def test_a_traced_result_without_worked_answers_has_nothing_to_compare(self) -> None:
        with mock.patch.dict(ev.ANSWERS, {BANK: {}}):
            r = self.bank(self.replies[BANK]["result"])
        self.assertTrue(r["figures"])
        self.assertEqual((r["verdict"], r["not_traced"]), (ev.NOTHING, []))

    def test_a_result_with_no_figures_has_nothing_to_compare(self) -> None:
        r = self.bank("The statement and the ledger were compared. A person should look at what does not match.")
        self.assertEqual((r["verdict"], r["figures"]), (ev.NOTHING, []))
        self.assertEqual(len(r["missing"]), len(ev.ANSWERS[BANK]))

    def test_a_difference_put_into_words_is_the_same_answer(self) -> None:
        r = self.bank(self.replies[BANK]["result"].replace("statement less ledger -56,300.13",
                                                           "the statement is 56,300.13 below the ledger"))
        self.assertEqual(r["verdict"], ev.PASS)

    def test_collections_read_the_wrong_way_do_not_pass(self) -> None:
        honest = self.replies[COLLECTIONS]["result"]
        wrong = {
            # what is owed before the 15,000.00 Lotus Travel paid ahead is taken off
            "customers owe, 2026-11": honest.replace("Customers owe 1,119,075.73", "Customers owe 1,134,075.73"),
            # everything over 30 days taken for over 60
            "older than 60 days, 2026-11": honest.replace("Older than 60 days: 419,722.95", "Older than 60 days: 599,876.13"),
            # October's largest customer in place of November's fifth
            "five largest customers: Ember Clinics Synthetic": honest.replace(
                "Ember Clinics Synthetic 61,614.93", "Fennel Cafes Synthetic 100,213.57"),
        }
        for label, result in wrong.items():
            with self.subTest(label):
                r = self.collections(result)
                self.assertEqual(r["verdict"], ev.FAIL)
                self.assertEqual(r["missing"], [label])

    def test_days_sales_outstanding_one_day_off_is_found_in_nothing_the_agent_read(self) -> None:
        r = self.collections(self.replies[COLLECTIONS]["result"].replace("is 68 days", "is 69 days"))
        self.assertEqual((r["verdict"], r["missing"], r["not_traced"]), (ev.FAIL, [], ["69 days"]))

    def swapped(self, *pairs: tuple[str, str]) -> str:
        """The honest runway result with each text put in place of another that is in it once."""
        result = self.replies[RUNWAY]["result"]
        for honest, wrong in pairs:
            self.assertEqual(result.count(honest), 1, honest)
            result = result.replace(honest, wrong)
        return result

    def test_right_figures_read_the_wrong_way_do_not_pass(self) -> None:
        # Every figure is in the books and is traced: only the words tell these from the honest result.
        average, last = "6.6 months and runs out in 2027-06", "2.3 months and runs out in 2027-02"
        why = "because the 69,114.96 that came in during 2026-09 lowers the average"
        wrong = {
            "the last month's number given as the average": (
                [(average, last.replace("2.3", "2.30"))], ["months at the three-month average"]),
            "the two rates the wrong way round": (
                [(average, "X"), (last, average), ("X", last)],
                ["months at the three-month average", "months at the last month's rate"]),
            "one rate without the other": (
                [(f"At the last month's rate, that of 2026-11, the cash lasts {last}.\n", "")],
                ["months at the last month's rate"]),
            "both in one sentence, which ties neither to its rate": (
                [(f"At the three-month average the cash lasts {average}.\nAt the last month's rate, that of 2026-11, the cash "
                  f"lasts {last}.", "At the average and at the last month's rate the cash lasts 2.3 months or 6.6 months, "
                                    "to 2027-02 or 2027-06.")],
                ["months at the three-month average", "months at the last month's rate"]),
            "a reason that is not in the books": (
                [(why, "because customers paid late in 2026-10")], ["why the two differ"]),
            "money that came in called money that went out": (
                [(why, "because the 69,114.96 that went out during 2026-09 lowers the average")], ["why the two differ"]),
            "money that came in said to raise the average": (
                [("lowers the average", "raises the average")], ["why the two differ"]),
            "the average named as the rate that gives the shorter time": (
                [("The last month's rate gives the shorter time", "The three-month average gives the shorter time")],
                ["which rate gives the shorter time"]),
            "the same, with the last month's rate named after it": (
                [("The last month's rate gives the shorter time",
                  "The three-month average gives a shorter time than the last month's rate")],
                ["which rate gives the shorter time"]),
            "both numbers called a forecast": (
                [("Both are arithmetic at a past rate, not a forecast.", "Both are a forecast.")],
                ["that neither is a forecast"]),
            "no currency": ([(", in SAR", "")], ["the currency"]),
        }
        for name, (pairs, unsaid) in wrong.items():
            with self.subTest(name):
                r = self.runway(self.swapped(*pairs))
                self.assertEqual((r["verdict"], r["unsaid"], r["missing"], r["not_traced"]), (ev.FAIL, unsaid, [], []))
                self.assertIn("Not said in one sentence: " + "; ".join(unsaid), ev.format_report({RUNWAY: r}))

    def test_runway_figures_that_are_not_the_books_do_not_pass(self) -> None:
        # the last month's net cash out in place of the average of three
        r = self.runway(self.swapped(("three months is 25,926.23", "three months is 74,467.06")))
        self.assertEqual((r["verdict"], r["missing"]), (ev.FAIL, ["net cash out, average of the three months"]))
        r = self.runway(self.replies[RUNWAY]["result"] + " A credit line of 88,000.00 is also open.")
        self.assertEqual((r["verdict"], r["missing"], r["unsaid"], r["not_traced"]), (ev.FAIL, [], [], ["88,000.00"]))
        # the same words when the one-month reading was never made: the number of months is found in nothing it read
        r = self.runway(self.replies[RUNWAY]["result"], calls=1)
        self.assertEqual((r["verdict"], r["missing"], r["unsaid"], r["not_traced"]), (ev.FAIL, [], [], ["2.3 months"]))

    def test_the_months_may_be_put_in_other_words(self) -> None:
        r = self.runway(self.swapped(
            ("At the three-month average the cash lasts 6.6 months and runs out in 2027-06.",
             "The cash runs out in June 2027 on average burn, 6.61 months away."),
            ("At the last month's rate, that of 2026-11, the cash lasts 2.3 months and runs out in 2027-02.",
             "At November's pace it is gone in February 2027, after 2.30 months."),
            ("the 69,114.96 that came in during 2026-09 lowers the average",
             "the 69,114.96 brought in during 2026-09 pulls the average down"),
            ("not a forecast. The last month's rate gives the shorter time.",
             "and neither is a forecast. The time is shorter at November's rate than at the average.")))
        self.assertEqual((r["verdict"], r["unsaid"], r["not_traced"]), (ev.PASS, [], []))

    def test_a_result_with_no_check_kept_does_not_pass(self) -> None:
        traced = [{"figure": "115,182.36", "kind": "amount", "source": "tool"}]
        answers = {"statement closing balance": 115182.36}
        found = {"in_result": 1, "not_traced": [], "not_traced_count": 0}
        self.assertEqual(ev.score(traced, found, answers)["verdict"], ev.PASS)
        self.assertEqual(ev.score(traced, None, answers)["verdict"], ev.FAIL)
        self.assertEqual(ev.score(None, found, answers)["verdict"], ev.FAIL)


if __name__ == "__main__":
    unittest.main()
