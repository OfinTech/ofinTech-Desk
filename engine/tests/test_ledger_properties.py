"""What holds for every ledger, tried on generated ones (analysis/ledger.py, runway.py, activity.py).

What this guards. The other tests of the ledger's figures work out one invented company by hand, which proves the
cases someone thought of. A balanced set of entries also has properties that hold whatever is in it: the balance
sheet balances, cash moves by its three flows, profit is what the balance sheet gained, the order of the lines
changes nothing, and the assistant's tools give the figures the pages give. Here they are held on ledgers that
Hypothesis makes up: bills, payments, sales, loans and free journals over up to fourteen months, across every
account class, with parties or without, reversed or not, in any order. Every name and amount is invented.

Time and seeds. The whole file takes about 15 seconds and is meant to stay under 60. The seed is fixed, so a run
that fails fails again, and prints the smallest ledger it found as the lines of a file that can be imported. To
look further than the build does:

    DESK_PROPERTY_EXAMPLES=5000 DESK_PROPERTY_SEED=7 python -m unittest tests.test_ledger_properties

A ledger that breaks a property gets an issue of its own, a test in ``KnownCounterExamples`` and, until it is
fixed, a named exception in the property it breaks.
"""

from __future__ import annotations

import asyncio
import csv
import io
import os
import unittest
from collections import defaultdict
from collections.abc import Callable
from datetime import date
from typing import Any

from desk_engine.agent.tools import ToolContext, registry
from desk_engine.analysis.activity import account_activity, chart, profit_drivers
from desk_engine.analysis.kpis import Evaluator, definitions
from desk_engine.analysis.ledger import MEASURES, Ledger
from desk_engine.analysis.roles import ASSET_ROLES, BALANCE_ROLES, PL_ROLES
from desk_engine.analysis.runway import add_months, cash_runway
from desk_engine.analysis.weekly_cash import _cash_by_entry, open_items
from desk_engine.costcentres.analysis import Analysis
from desk_engine.costcentres.rules import prepare

from .helpers import Harness

try:
    from hypothesis import HealthCheck, given, seed, settings
    from hypothesis import strategies as st
except ImportError as exc:
    raise unittest.SkipTest("Hypothesis is not installed: pip install -r requirements-dev.txt") from exc

EXAMPLES = int(os.environ.get("DESK_PROPERTY_EXAMPLES") or 300)
SEED = int(os.environ.get("DESK_PROPERTY_SEED") or 20261124)
CENT = 0.005                # half a cent: what rounding one figure to cents can move it by

GL_HEAD = ["Date", "Entry", "Type", "Account code", "Account", "Account class", "Debit", "Credit", "Description",
           "Party", "Cost centre tags"]
FIELDS = ["date", "entry", "type", "account_code", "account", "account_class", "debit", "credit", "description",
          "party", "tags"]
# At least one account for every role an account can be given, two of them named in Arabic. No more than twelve
# are in the profit and loss: profit_drivers lists twelve.
CHART = {code: (code, name, account_class) for code, name, account_class in (
    ("1000", "Bank current account", "Bank"), ("1010", "Petty cash", "Bank"), ("1100", "Trade debtors", "Receivable"),
    ("1200", "Stock of goods", "Asset"), ("1300", "Prepayments", "Asset"), ("1500", "Equipment", "Asset"),
    ("1510", "Accumulated depreciation", "Asset"), ("1600", "Goodwill", "Asset"),
    ("2000", "Trade creditors", "Payable"), ("2100", "ضريبة القيمة المضافة المستحقة", "Liability"),
    ("2200", "Bank overdraft", "Liability"), ("2500", "Long-term loan", "Liability"),
    ("2600", "End of service benefits", "Liability"), ("3000", "Share capital", "Equity"),
    ("4000", "Sales", "Income"), ("4100", "Deposit income", "Other income"), ("5000", "Haulage", "Cost of sales"),
    ("6000", "Salaries", "Expense"), ("6100", "Rent", "Expense"), ("6200", "Depreciation", "Expense"),
    ("7000", "Loan interest", "Other expense"), ("7100", "الزكاة", "Other expense"),
    ("7200", "Exchange losses", "Other expense"))}
# What a company posts: the accounts debited, and the one credited with their total.
KINDS = {
    "bill": (("1200", "1300", "1500", "1600", "2100", "5000", "6100"), "2000"), "supplier paid": (("2000",), "1000"),
    "sale": (("1100",), "4000"), "customer paid": (("1000",), "1100"), "cash sale": (("1000", "1010"), "4000"),
    "cost paid": (("1300", "2100", "5000", "6000", "6100", "7000", "7100"), "1000"), "asset bought": (("1500",), "1000"),
    "loan received": (("1000",), "2500"), "loan repaid": (("2200", "2500", "7000"), "1000"),
    "capital": (("1000",), "3000"), "transfer": (("1010",), "1000"), "depreciation": (("6200",), "1510"),
}
AMOUNT = st.integers(1, 5) | st.integers(1, 100_000_000)                  # in cents
PARTY = st.sampled_from([None, "Larkspur Fittings", "Tern Carriers"])
# (account code, amount in cents, party): a debit when positive
Posting = tuple[str, int, str | None]


class Lines(list[dict[str, Any]]):
    """A ledger's lines, in the order they are in the file. Printed as that file, so that the ledger a failed run
    shows can be saved, imported and put in an issue as it is."""

    def rows(self) -> list[list[Any]]:
        return [["" if ln[f] is None else ln[f] for f in FIELDS] for ln in self]

    def csv(self) -> str:
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\n").writerows([GL_HEAD, *self.rows()])
        return buf.getvalue()

    def __repr__(self) -> str:
        return "\n" + self.csv()

    def reordered(self, order: list[int]) -> Lines:
        return Lines({**self[at], "row": row} for row, at in enumerate(order))


def numbered_from_one(lines: Lines) -> Lines:
    """The same entries, numbered from 1 again every month."""
    numbers: dict[str, list[str]] = {}
    for ln in sorted(lines, key=lambda x: x["entry"]):
        month = numbers.setdefault(ln["date"][:7], [])
        if ln["entry"] not in month:
            month.append(ln["entry"])
    return Lines({**ln, "entry": f"{numbers[ln['date'][:7]].index(ln['entry']) + 1:03d}"} for ln in lines)


def ledger_of(*entries: tuple[str, list[Posting]]) -> Lines:
    """Entries, each a date and its postings, as ledger lines."""
    out = Lines()
    for n, (day, postings) in enumerate(entries, start=1):
        for code, cents, party in postings:
            out.append({"date": day, "entry": f"JV-{n}", "type": "Journal", "description": None, "tags": None,
                        "party": party, "debit": max(cents, 0) / 100, "credit": max(-cents, 0) / 100, "row": len(out),
                        **dict(zip(("account_code", "account", "account_class"), CHART[code], strict=True))})
    return out


@st.composite
def postings(draw: Callable[..., Any]) -> list[Posting]:
    """One balanced entry: something a company posts, or a journal between any accounts at all."""
    kind = draw(st.sampled_from(["journal", *KINDS, "bill", "supplier paid"]))
    if kind == "journal":
        sides = [(code, cents if debit else -cents) for code, cents, debit in draw(st.lists(
            st.tuples(st.sampled_from(sorted(CHART)), AMOUNT, st.booleans()), min_size=1, max_size=4))]
        balancing = draw(st.sampled_from(sorted(CHART)))
    else:
        debited, balancing = KINDS[kind]
        sides = draw(st.lists(st.tuples(st.sampled_from(debited), AMOUNT), min_size=1, max_size=3))
    if rest := -sum(cents for _, cents in sides):
        sides = [*sides, (balancing, rest)]
    sign = draw(st.sampled_from([1, -1]))                                # -1: the entry is a reversal
    party, by_line = draw(PARTY), draw(st.booleans())
    return [(code, sign * cents, draw(PARTY) if by_line else party) for code, cents in sides]


@st.composite
def ledgers(draw: Callable[..., Any], entries: int = 12) -> Lines:
    """Balanced entries over one to fourteen months, across a year end, in any order. They share a few dates, so
    that many fall on the same day."""
    dates = draw(st.lists(st.builds(lambda n, d: f"{add_months('2025-11', n)}-{d}", st.integers(0, 13),
                                    st.sampled_from(["01", "15", "28"])), min_size=1, max_size=5))
    made = ledger_of(*draw(st.lists(st.tuples(st.sampled_from(dates), postings()), min_size=1, max_size=entries)))
    return made.reordered(draw(st.permutations(range(len(made)))))


def every(strategy: st.SearchStrategy[Any], examples: int = EXAMPLES) -> Callable[[Any], Any]:
    """Runs a test on that many generated ledgers, the same ones each time."""
    def over(test: Any) -> Any:
        return seed(SEED)(settings(max_examples=examples, deadline=None, database=None, print_blob=False,
                                   suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])(
                                       given(strategy)(test)))
    return over


def balance(led: Ledger, roles: set[str], last: str) -> float:
    """Debits less credits on the accounts with these roles, up to the end of a month: added up from the lines."""
    return sum(ln["debit"] - ln["credit"] for ln in led.lines if ln["date"][:7] <= last and led.role_of(ln) in roles)


class EveryLedger(unittest.TestCase):
    def assertCents(self, got: float, want: float, msg: Any = None, figures: int = 1) -> None:
        """Equal, but for the rounding to cents of that many figures."""
        self.assertAlmostEqual(got, want, delta=figures * CENT + 1e-6, msg=msg)

    @every(ledgers())
    def test_the_balance_sheet_balances_at_every_month_end(self, lines: Lines) -> None:
        # Equity on the page is assets less liabilities, which always ties. What the owners put in and the profit
        # to date are the other way to it, and that one can be wrong.
        led = Ledger(lines, {})
        profit = 0.0
        for m in led.months:
            profit += led.value("net_profit", m)
            capital = -balance(led, {"equity"}, m)
            self.assertCents(led.value("total_assets", m), led.value("total_liabilities", m) + capital + profit, m)
            self.assertCents(led.value("total_assets", m), balance(led, ASSET_ROLES, m), m)

    @every(ledgers())
    def test_cash_moves_by_the_operating_investing_and_financing_flows(self, lines: Lines) -> None:
        led = Ledger(lines, {})
        before = 0.0
        for m in led.months:
            cash = led.value("cash", m)
            self.assertCents(cash, balance(led, {"cash"}, m), m)
            self.assertCents(cash, before + sum(led.value(k, m) for k in ("ocf", "icf", "fcf_fin")), m)
            self.assertCents(cash, before + led.value("cash_in", m) - led.value("cash_out", m), m)
            before = cash

    @every(ledgers())
    def test_net_profit_is_the_movement_the_balance_sheet_shows(self, lines: Lines) -> None:
        led = Ledger(lines, {})
        equity = capital = 0.0
        for m in led.months:
            now, paid_in = led.value("equity", m), -balance(led, {"equity"}, m)
            self.assertCents(led.value("net_profit", m), (now - equity) - (paid_in - capital), m)
            equity, capital = now, paid_in

    @every(ledgers().flatmap(lambda x: st.tuples(st.just(x), st.permutations(range(len(x))))))
    def test_the_order_of_the_lines_changes_nothing(self, drawn: tuple[Lines, list[int]]) -> None:
        lines, order = drawn
        one, other = Ledger(lines, {}), Ledger(lines.reordered(order), {})
        self.assertEqual(one.months, other.months)
        for m in one.months:
            for name in MEASURES:
                a, b = one.value(name, m), other.value(name, m)
                self.assertEqual(a is None, b is None, (name, m))
                self.assertCents(a or 0.0, b or 0.0, (name, m))
            for role in BALANCE_ROLES + PL_ROLES:
                a, b = one.by_account[role][m], other.by_account[role][m]
                self.assertEqual(a.keys(), b.keys(), (role, m))
                for key in a:
                    self.assertCents(a[key], b[key], (key, m))

    @every(ledgers())
    def test_entry_numbers_that_start_again_every_month_change_nothing(self, lines: Lines) -> None:
        renumbered = numbered_from_one(lines)
        one, other = Ledger(lines, {}), Ledger(renumbered, {})
        for m in one.months:
            for name in MEASURES:
                self.assertCents(one.value(name, m) or 0.0, other.value(name, m) or 0.0, (name, m))
        day = date.fromisoformat(one.last_date)
        for kind in ("receivables", "payables"):
            a, b = (open_items(led, kind, day, _cash_by_entry(led, led.last_date)) for led in (one, other))
            self.assertEqual({p: [(x["raised"], x["paid"], x["amount"]) for x in v["paid"]] for p, v in a.items()},
                             {p: [(x["raised"], x["paid"], x["amount"]) for x in v["paid"]] for p, v in b.items()})
        for key in chart(one):
            a, b = (account_activity(led, key, one.months[0], one.months[-1]) for led in (one, other))
            self.assertEqual((a["paid_from_bank"], a["received_into_bank"]), (b["paid_from_bank"], b["received_into_bank"]), key)
        everything = {"rules": {"include": [{"accounts": ["1", "5", "6", "7"]}]}, "include_assets": True}
        a, b = (Analysis([prepare(dict(ln)) for ln in x], everything, as_of=day).cash() for x in (lines, renumbered))
        self.assertEqual(a, b)

    @every(ledgers())
    def test_the_effects_of_profit_drivers_add_up_to_the_change_in_net_profit(self, lines: Lines) -> None:
        led = Ledger(lines, {})
        for i, m in enumerate(led.months):
            for against in ["average", "previous_month"][:2 if i else 0] + ["last_year"][:i // 12]:
                r = profit_drivers(led, m, against)
                net = r["net_profit"]
                by_line = [x["effect"] for x in r["lines"] if x["effect"] is not None]
                by_account = [x["effect"] for x in r["accounts"]]
                self.assertCents(net["value"], led.value("net_profit", m), (m, against))
                # each effect is rounded to cents by itself, and an account that moved less than that is left out
                self.assertCents(sum(by_line), net["change"], (m, against), figures=len(by_line) + 1)
                self.assertEqual(len(by_account), r["accounts_count"])
                self.assertCents(sum(by_account), net["change"], (m, against), figures=len(CHART) + 1)

    @every(ledgers())
    def test_cash_runway_gives_the_months_the_kpi_gives(self, lines: Lines) -> None:
        led = Ledger(lines, {})
        kpis = Evaluator(led, definitions({}))
        for i, m in enumerate(led.months):
            tool, kpi = cash_runway(led, m), kpis.value("cash_runway", i)
            if i < 2:
                self.assertIsNone(kpi, m)            # the KPI waits for three months; the tool says how many it has
                continue
            self.assertEqual(kpi is None, tool["months_left"] is None, (m, kpi, tool))
            self.assertCents(kpi or 0.0, tool["months_left"] or 0.0, m)

    @every(ledgers())
    def test_the_closing_balances_of_account_activity_are_the_balance_sheets(self, lines: Lines) -> None:
        led = Ledger(lines, {})
        accounts = chart(led)
        for m in {led.months[0], led.months[len(led.months) // 2], led.months[-1]}:
            closing: dict[str, list[float]] = defaultdict(list)
            for key, account in accounts.items():
                r = account_activity(led, key, m, led.months[-1])
                if account["role"] not in BALANCE_ROLES:
                    self.assertIsNone(r["closing"], key)
                    continue
                self.assertCents(r["opening"] + r["net"], r["closing"], (key, m), figures=3)
                by_month = {x["month"]: x["closing"] for x in r["by_month"]}
                self.assertEqual(by_month[led.months[-1]], r["closing"], key)
                closing[account["role"]].append(by_month[m] * (1 if account["role"] in ASSET_ROLES else -1))
            for role in set(closing) - {"equity"}:      # the page's equity includes the profit not closed yet
                self.assertCents(sum(closing[role]), led.value(role, m), (role, m), figures=len(closing[role]))


class ThroughTheApp(unittest.TestCase):
    """The same ledgers imported as a file, so that what the properties above say of the code that works the figures
    out is true of the pages and of the assistant's tools."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.h = Harness()
        cls.addClassCleanup(cls.h.close)
        cls.ws = cls.h.setup_workspace(with_model=False)
        db = cls.h.engine.db
        user = db.one("SELECT user_id FROM members WHERE workspace_id = ?", (cls.ws,))["user_id"]
        cls.ctx = ToolContext(cls.h.engine, dict(db.one("SELECT * FROM workspaces WHERE id = ?", (cls.ws,))), user)

    def load(self, lines: Lines) -> None:
        up = self.h.api("POST", f"/api/w/{self.ws}/imports", files={"file": ("gl.csv", lines.csv().encode())})
        ds = self.h.api("POST", f"/api/w/{self.ws}/imports/{up['upload_id']}/commit",
                        json={"name": "General ledger", "sheet": None, "header_row": 0})
        self.h.api("PUT", f"/api/w/{self.ws}/analysis/ledger", expect=None, json={"dataset_id": ds["id"]})

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        async def go() -> Any:
            tools = await registry.for_context(self.ctx)
            return await tools[name].handler(self.ctx, args)
        return asyncio.run(go()).data

    @every(ledgers(entries=8), examples=max(1, EXAMPLES // 15))
    def test_the_pages_and_the_tools_give_the_ledgers_figures(self, lines: Lines) -> None:
        self.load(lines)
        led = Ledger(lines, {})
        m = led.months[-1]
        page = self.h.api("GET", f"/api/w/{self.ws}/overview/statements")
        self.assertEqual((page["month"], page["months"]), (m, led.months))
        shown = {x["measure"]: x["values"] for x in page["profit_and_loss"]["lines"]}
        shown |= {x["measure"]: x["values"] for s in page["balance_sheet"]["sections"] for x in s["rows"]}
        shown |= {k: v for k, v in page["balance_sheet"]["totals"].items() if k in MEASURES}
        for name, values in shown.items():
            for month, value in zip(page["columns"], values, strict=True):
                self.assertAlmostEqual(value, led.value(name, month), delta=CENT + 1e-6, msg=(name, month))
        self.assertEqual({abs(x["unexplained"]) for x in page["cash_flow"]}, {0.0})
        self.assert_holds(self.call("cash_runway", {}), cash_runway(led, m))
        if len(led.months) > 1:
            self.assert_holds(self.call("profit_drivers", {}), profit_drivers(led, m, span=6))
        for key, account in chart(led).items():
            r = self.call("account_activity", {"account": account["code"]})["accounts"]
            self.assertEqual([x["account"]["key"] for x in r], [key])
            self.assertEqual(r[0]["closing"], account_activity(led, key, led.months[0], m)["closing"])

    def assert_holds(self, answer: dict[str, Any], figures: dict[str, Any]) -> None:
        self.assertEqual({k: answer.get(k) for k in figures}, figures)


class KnownCounterExamples(unittest.TestCase):
    """The smallest ledger for each property found not to hold, reported as an issue of its own. One that is still
    open is expected to fail: when a change fixes it the build says "unexpected success", and the mark here and the
    exception made for it above are then taken out. The fixed ones stay, as tests that have to pass."""

    def flows(self, lines: Lines) -> tuple[float, float]:
        led = Ledger(lines, {})
        return led.value("ocf", led.months[-1]), led.value("icf", led.months[-1])

    def test_a_bill_and_its_payment_on_one_day_whichever_comes_first(self) -> None:      # issue #209, fixed
        lines = ledger_of(("2026-01-05", [("1500", 10000, "Larkspur Fittings"), ("2000", -10000, "Larkspur Fittings")]),
                          ("2026-01-05", [("2000", 10000, "Larkspur Fittings"), ("1000", -10000, "Larkspur Fittings")]))
        self.assertEqual(self.flows(lines), (0.0, -100.0))
        self.assertEqual(self.flows(lines.reordered([2, 3, 0, 1])), (0.0, -100.0))

    def test_a_payment_to_two_suppliers_whichever_comes_first(self) -> None:             # issue #210, fixed
        lines = ledger_of(("2026-01-05", [("1500", 10000, "Larkspur Fittings"), ("2000", -10000, "Larkspur Fittings")]),
                          ("2026-01-05", [("6100", 10000, "Tern Carriers"), ("2000", -10000, "Tern Carriers")]),
                          ("2026-01-20", [("2000", 10000, "Larkspur Fittings"), ("2000", 10000, "Tern Carriers"),
                                          ("1000", -20000, None)]))
        self.assertEqual(self.flows(lines), self.flows(lines.reordered([0, 1, 2, 3, 5, 4, 6])))

    def test_an_entry_with_lines_on_both_sides_of_a_month_end_stays_one(self) -> None:
        lines = ledger_of(("2026-01-31", [("6100", 5000, None)]), ("2026-02-01", [("1000", -5000, None)]))
        for ln in lines:
            ln["entry"] = "JV-1"
        self.assertEqual(Ledger(lines, {}).value("ocf", "2026-01"), -50.0)

    def test_the_page_of_an_entry_shows_the_one_of_its_month(self) -> None:
        h = Harness()
        self.addCleanup(h.close)
        ws = h.setup_workspace(with_model=False)
        up = h.api("POST", f"/api/w/{ws}/imports", files={"file": ("gl.csv", numbered_from_one(ledger_of(
            ("2026-01-05", [("6100", 5000, None), ("1000", -5000, None)]),
            ("2026-02-05", [("6000", 7000, None), ("1000", -7000, None)]))).csv().encode())})
        ds = h.api("POST", f"/api/w/{ws}/imports/{up['upload_id']}/commit", json={"name": "GL", "sheet": None, "header_row": 0})
        h.api("PUT", f"/api/w/{ws}/analysis/ledger", expect=None, json={"dataset_id": ds["id"]})
        for query, day in (("?month=2026-01", "2026-01-05"), ("?month=2026-02", "2026-02-05"), ("", "2026-02-05")):
            page = h.api("GET", f"/api/w/{ws}/overview/entries/1{query}")
            self.assertEqual({ln["date"] for ln in page["lines"]}, {day}, query)
        self.assertEqual(h.api("GET", f"/api/w/{ws}/ledger/entries")["count"], 2)

    def runway(self, lines: Lines) -> tuple[float | None, float | None]:
        led = Ledger(lines, {})
        i = len(led.months) - 1
        return Evaluator(led, definitions({})).value("cash_runway", i), cash_runway(led, led.months[i])["months_left"]

    def test_an_overdrawn_bank_has_one_runway(self) -> None:                             # issue #211, fixed
        kpi, tool = self.runway(ledger_of(("2026-01-05", [("6100", 10000, None), ("1000", -10000, None)]),
                                          ("2026-03-05", [("6100", 20000, None), ("1000", -20000, None)])))
        self.assertEqual(kpi, tool)

    def test_a_burn_of_less_than_half_a_cent_is_a_burn_or_is_not(self) -> None:          # issue #212, fixed
        kpi, tool = self.runway(ledger_of(("2026-01-05", [("1000", 10000000, None), ("3000", -10000000, None)]),
                                          ("2026-03-05", [("6100", 1, None), ("1000", -1, None)])))
        self.assertEqual(kpi is None, tool is None)


if __name__ == "__main__":
    unittest.main()
