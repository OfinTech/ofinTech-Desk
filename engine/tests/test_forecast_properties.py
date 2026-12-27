"""What holds for every forecast, tried on generated ledgers and assumptions (analysis/forecast.py).

What this guards. A forecast is read by the people who decide on cash, and the other tests work out one invented
company by hand. Here a ledger that Hypothesis makes up (``test_ledger_properties``) is carried forward with a
method drawn for every line, working-capital days, capital spending and debt repayment, and every projected month is
held to: the balance sheet balances, cash moves by its three flows, profit is what equity gained, and cash runs out
in the first month it closes below zero. The assumptions a new forecast starts from are always ones it accepts.

A forecast holds the balances it does not project (docs/FORECASTING.md): the balance sheet is therefore the ledger's
last one, moved by what the forecast says of cash, receivables, inventory and payables, by capital spending less
depreciation, and by the debt repaid.

Time and seeds are those of ``test_ledger_properties``: about 10 seconds, a fixed seed, and the same two variables to
look further. A case that breaks a property gets a test in ``KnownCounterExamples``.
"""

from __future__ import annotations

import unittest
from collections.abc import Callable
from typing import Any

from desk_engine.analysis.forecast import COSTS, LINES, MAX_DAYS, add_month, default_start, defaults, project
from desk_engine.analysis.kpis import Evaluator, definitions
from desk_engine.analysis.ledger import Ledger

from .test_ledger_properties import CENT, Lines, every, ledger_of, ledgers, st

MONEY = st.integers(0, 10_000_000).map(lambda cents: cents / 100)
DAYS = st.just(0.0) | st.integers(0, MAX_DAYS * 10).map(lambda tenths: tenths / 10)


@st.composite
def line_method(draw: Callable[..., Any], line: str, history: int, months: int) -> dict[str, Any]:
    """A method and an assumption for one line of the profit and loss that the forecast accepts."""
    above = LINES[:LINES.index(line)] + (["profit_before_tax"] if line == "tax" else [])
    method = draw(st.sampled_from(["growth", "average", "trend", "fixed", "manual", *(["pct_of"] if above else []),
                                   *(["yoy"] if history >= 12 else [])]))
    x: dict[str, Any] = {"method": method}
    if method in ("growth", "yoy"):
        x["value"] = draw(st.integers(-100, 100)) / 10
    elif method == "pct_of":
        x |= {"of": draw(st.sampled_from(above)), "value": draw(st.integers(0, 1500)) / 10}
    elif method == "fixed":
        x["value"] = draw(MONEY)
    elif method == "manual":
        x["values"] = draw(st.lists(st.none() | MONEY, max_size=months))
    if method in ("growth", "average", "trend"):
        x["n"] = draw(st.integers(1, 24))
    return x


@st.composite
def forecasts(draw: Callable[..., Any]) -> tuple[Lines, dict[str, Any], str, int]:
    """A ledger, assumptions, the first month projected (it may be one the ledger already has) and how many."""
    lines = draw(ledgers())
    led = Ledger(lines, {})
    start = draw(st.sampled_from([default_start(led), *led.months[1:]]))
    months, history = draw(st.integers(1, 36)), sum(m < start for m in led.months)
    a = {"lines": {line: draw(line_method(line, history, months)) for line in LINES}, "dso": draw(DAYS), "dio": draw(DAYS),
         "dpo": draw(DAYS), "capex": draw(MONEY), "debt_repayment": draw(MONEY)}
    return lines, a, start, months


class EveryForecast(unittest.TestCase):
    def assertCents(self, got: float, want: float, msg: Any = None, figures: int = 1) -> None:
        """Equal, but for the rounding to cents of that many figures."""
        self.assertAlmostEqual(got, want, delta=figures * CENT + 1e-5, msg=msg)

    @every(forecasts())
    def test_every_projected_month_balances_and_cash_moves_by_its_flows(self, drawn: tuple[Any, ...]) -> None:
        lines, a, start, months = drawn
        led = Ledger(lines, {})
        r = project(led, a, start, months)
        f, rows, last = r["lines"], r["balances"], r["last_actual_month"]
        self.assertEqual(r["months"], [add_month(start, i) for i in range(months)])
        self.assertEqual(last, max(m for m in led.months if m < start))
        before = r["opening"]
        for name, value in before.items():
            self.assertCents(value, led.value(name, last), name)
        spent = repaid = gained = 0.0
        for i, m in enumerate(r["months"]):
            now = {name: rows[name][i] for name in rows}
            net, charged = r["net_profit"][i], f["depreciation"][i]
            self.assertCents(net, sum(-f[x][i] if x in COSTS else f[x][i] for x in LINES), m)
            up = {name: now[name] - before[name] for name in now}
            operating = net + charged - up["receivables"] - up["inventory"] + up["payables"]
            self.assertCents(now["cash"], before["cash"] + operating - a["capex"] - a["debt_repayment"], m, figures=9)
            spent, repaid, gained = spent + a["capex"] - charged, repaid + a["debt_repayment"], gained + net
            moved = {name: now[name] - r["opening"][name] for name in now}
            assets = led.value("total_assets", last) + moved["cash"] + moved["receivables"] + moved["inventory"] + spent
            liabilities = led.value("total_liabilities", last) + moved["payables"] - repaid
            self.assertCents(assets, liabilities + led.value("equity", last) + gained, m, figures=11)
            before = now

    @every(forecasts())
    def test_the_summary_is_what_the_months_say(self, drawn: tuple[Any, ...]) -> None:
        lines, a, start, months = drawn
        r = project(Ledger(lines, {}), a, start, months)
        cash, said = r["balances"]["cash"], r["summary"]
        self.assertEqual(said["cash_negative_from"], next((m for m, c in zip(r["months"], cash, strict=True) if c < 0), None))
        self.assertEqual((said["ending_cash"], said["lowest_cash"]), (cash[-1], min(cash)))
        self.assertEqual(said["lowest_cash_month"], r["months"][cash.index(min(cash))])
        self.assertCents(said["net_profit"], sum(r["net_profit"]))
        self.assertCents(said["revenue"], sum(r["lines"]["revenue"]))

    @every(ledgers())
    def test_the_assumptions_a_new_forecast_starts_from_are_accepted(self, lines: Lines) -> None:
        project(*started(lines), months=12)


def started(lines: Lines) -> tuple[Ledger, dict[str, Any], str]:
    """A ledger with the assumptions and the first month a new forecast on it is given."""
    led = Ledger(lines, {})
    kpis, latest = Evaluator(led, definitions({})), len(led.months) - 1
    return led, defaults(led, {k: kpis.value(k, latest) for k in ("dso", "dpo", "dio")}), default_start(led)


class KnownCounterExamples(unittest.TestCase):
    """The smallest case for each property found not to hold."""

    def test_old_debts_beside_a_quiet_quarter_do_not_stop_a_forecast(self) -> None:       # found by #219, fixed
        led, a, start = started(ledger_of(("2026-01-15", [("1100", 100_000_00, None), ("4000", -100_000_00, None)]),
                                          ("2026-06-15", [("1000", 5_000_00, None), ("4000", -5_000_00, None)])))
        self.assertEqual(a["dso"], MAX_DAYS)
        self.assertEqual(project(led, a, start, 12)["opening"]["receivables"], 100_000.0)


if __name__ == "__main__":
    unittest.main()
