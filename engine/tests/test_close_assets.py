"""The fixed-asset register, on small invented ledgers whose depreciation is worked out by hand."""

from __future__ import annotations

import unittest
from datetime import date
from typing import Any
from unittest.mock import patch

from desk_engine.close import compute
from desk_engine.close.assets import before_ledger, register, schedule

from . import test_close
from .helpers import Harness
from .test_close import ACC_DEP, AP, BANK, CAPITAL, DEP, VEH
from .test_close_prepayments import entry

LAND = ("1400", "Land", "Asset")
EQUIPMENT = ("1600", "Office equipment", "Asset")
ACC_VEH = ("1591", "Accumulated depreciation - vehicles", "Asset")
ACC_EQU = ("1691", "Accumulated depreciation - equipment", "Asset")
GAIN = ("7100", "Gain on sale of assets", "Other income")
LOSS = ("7200", "Loss on sale of assets", "Other expense")
SALES_TAX = ("2200", "VAT payable", "Liability")

START = entry("2026-01-01", "START", (BANK, 200000.0), (CAPITAL, -200000.0))
VAN = entry("2026-01-01", "VAN-1", (VEH, 36000.0), (BANK, -36000.0), text="Delivery van", party="Dealer")


def key(account: tuple) -> str:
    return f"{account[0]}|{account[1]}"


def line(ref: str, account: tuple, amount: float) -> str:
    return f"{ref}|{key(account)}|{round(amount * 100)}"


def life(months: int = 36, residual: float = 0, starts: str = "month") -> dict[str, Any]:
    return {"method": "straight_line", "life_months": months, "residual_pct": residual, "starts": starts}


NOT_DEPRECIATED = {"method": "none"}


def charge(month: str, amount: float = 1000.0, ref: str = "", to: tuple = ACC_DEP) -> list[dict[str, Any]]:
    return entry(compute.month_end(month), ref or f"DEP-{month}", (DEP, amount), (to, -amount), text="Depreciation")


def charges(*months: str, **kw: Any) -> list[dict[str, Any]]:
    return [ln for m in months for ln in charge(m, **kw)]


def reg(lines: list[dict[str, Any]], month: str, classes: dict[tuple, dict[str, Any]] | None = None, *,
        bought: dict[str, str] | None = None, of: dict[str, str] | None = None, start: list[dict[str, Any]] = START,
        sheet: list[list[Any]] | None = None) -> dict[str, Any]:
    every = start + lines
    before = before_ledger(every, sheet or [])
    return register(every, compute.Accounts(every + before, {}), month, {
        "class": {key(a): s for a, s in ({VEH: life()} if classes is None else classes).items()},
        "bought": {k: {"date": d} for k, d in (bought or {}).items()},
        "of": {k: {"line": v} for k, v in (of or {}).items()}}, before)


def month_of(r: dict[str, Any], month: str | None = None, check: int = 0) -> tuple:
    m = next(x for x in r["checks"][check]["months"] if x["month"] == (month or r["month"]))
    return m["expected"], m["charged"], m["difference"], m["state"]


def to_date(r: dict[str, Any], check: int = 0) -> tuple:
    return tuple(r["checks"][check]["to_date"][k] for k in ("expected", "ledger", "difference"))


def shares(cents: int, day: str, setting: dict[str, Any], sold: str | None = None) -> dict[str, int]:
    return schedule(cents, date.fromisoformat(day), setting, sold and date.fromisoformat(sold))[0]


class Schedule(unittest.TestCase):
    def test_equal_months_over_the_life(self) -> None:
        got, start, end = schedule(3600000, date(2026, 1, 1), life())
        self.assertEqual((start, end), (date(2026, 1, 1), date(2028, 12, 31)))
        self.assertEqual((len(got), set(got.values())), (36, {100000}))
        # 10% is left at the end: 32,400.00 over 36 months
        self.assertEqual(set(shares(3600000, "2026-01-01", life(residual=10)).values()), {90000})
        # 1,000.00 over 36 months is 27.78, and the last month takes the rest: 1,000.00 - 35 x 27.78 = 27.70
        cents = list(shares(100000, "2026-01-01", life()).values())
        self.assertEqual((cents[0], cents[34], cents[35], sum(cents)), (2778, 2778, 2770, 100000))

    def test_the_month_of_purchase_is_counted_as_a_person_says(self) -> None:
        # bought on 16 April: 15 of its 30 days are left, half a month
        for starts, want in (("day", (50000, 100000, "2029-04-15")), ("month", (100000, 100000, "2029-03-31")),
                             ("next", (0, 100000, "2029-04-30"))):
            with self.subTest(starts=starts):
                got, _, end = schedule(3600000, date(2026, 4, 16), life(starts=starts))
                self.assertEqual((got.get("2026-04", 0), got["2026-05"], end.isoformat()), want)
                self.assertEqual(sum(got.values()), 3600000)

    def test_the_month_of_sale_follows_the_month_of_purchase(self) -> None:
        # sold on 10 April: nine days in use, none, or the whole month
        for starts, day, april in (("day", "2026-01-01", 30000), ("month", "2026-01-01", 0), ("next", "2025-12-05", 100000)):
            with self.subTest(starts=starts):
                got = shares(3600000, day, life(starts=starts), "2026-04-10")
                self.assertEqual((got["2026-03"], got.get("2026-04", 0), max(got) <= "2026-04"), (100000, april, True))
        self.assertEqual(sum(shares(3600000, "2026-04-16", life(starts="day"), "2026-04-19").values()), 10000)  # 3 of 15 days of 500
        self.assertEqual(sum(shares(3600000, "2026-04-16", life(starts="day"), "2026-04-16").values()), 0)

    def test_a_life_that_starts_on_the_last_day_of_a_month(self) -> None:
        _, start, end = schedule(100000, date(2026, 8, 31), life(6, starts="day"))
        self.assertEqual((start, end), (date(2026, 8, 31), date(2027, 2, 27)))


class Register(unittest.TestCase):
    def test_one_asset_bought_in_full(self) -> None:
        r = reg(VAN + charges("2026-01", "2026-02", "2026-03"), "2026-03")
        self.assertEqual(month_of(r), (1000.0, 1000.0, 0.0, "agrees"))
        self.assertEqual(to_date(r), (3000.0, 3000.0, 0.0))
        row, = r["rows"]
        self.assertEqual((row["entry"], row["bought"], row["cost"], row["month"], row["to_date"], row["book"], row["end"]),
                         ("VAN-1", "2026-01-01", 36000.0, 1000.0, 3000.0, 33000.0, "2028-12-31"))
        self.assertEqual([(x["entry"], x["account"], x["debit"], x["credit"]) for x in row["evidence"]],
                         [("VAN-1", "Vehicles", 36000.0, 0.0), ("VAN-1", "Bank", 0.0, 36000.0)])
        c, = r["classes"]
        self.assertEqual((c["name"], c["register"], c["ledger"], c["difference"]), ("Vehicles", 36000.0, 36000.0, 0.0))
        self.assertEqual((r["cost_accounts"], r["compared"]), (1000.0, 1000.0))

    def test_nothing_is_worked_out_before_a_person_sets_the_class(self) -> None:
        r = reg(VAN + charges("2026-01"), "2026-01", {})
        self.assertEqual(month_of(r), (None, 1000.0, None, "unknown"))
        self.assertEqual(to_date(r), (None, 1000.0, None))
        self.assertEqual(r["checks"][0]["missing"], {"life": 1, "date": 0, "of": 0, "asset": 0})
        row, = r["rows"]
        self.assertEqual((row["needs"], row["month"], row["to_date"], row["book"], row["cost"]), ("life", None, None, None, 36000.0))
        self.assertEqual(r["classes"][0]["difference"], 0.0)    # the cost needs no life

    def test_charged_too_low_too_high_twice_and_not_at_all(self) -> None:
        for posted, want in (
                (charge("2026-02", 900.0), (1000.0, 900.0, -100.0, "low")),
                (charge("2026-02", 1100.0), (1000.0, 1100.0, 100.0, "high")),
                (charge("2026-02") + charge("2026-02", ref="DEP-again"), (1000.0, 2000.0, 1000.0, "twice")),
                (charge("2026-02", 2000.0), (1000.0, 2000.0, 1000.0, "high")),          # one entry is not two
                (charge("2026-02") + charge("2026-02", -1000.0, "REV"), (1000.0, 0.0, -1000.0, "none")),
                ([], (1000.0, 0.0, -1000.0, "none")),
                (charge("2026-02", 999.99), (1000.0, 999.99, -0.01, "agrees"))):        # shown, and only a rounding
            with self.subTest(want=want):
                r = reg(VAN + charge("2026-01") + posted, "2026-02")
                self.assertEqual(month_of(r), want)
                self.assertEqual(month_of(r, "2026-01"), (1000.0, 1000.0, 0.0, "agrees"))
                self.assertEqual(to_date(r), (2000.0, 1000.0 + want[1], want[2]))

    def test_a_month_made_good_later_shows_in_the_month_and_not_in_the_total(self) -> None:
        r = reg(VAN + charge("2026-02", 2000.0), "2026-02")
        self.assertEqual([month_of(r, m)[2:] for m in ("2026-01", "2026-02")], [(-1000.0, "none"), (1000.0, "high")])
        self.assertEqual(to_date(r), (2000.0, 2000.0, 0.0))

    def test_an_addition_is_a_line_of_its_own(self) -> None:
        lift = entry("2026-03-01", "LIFT-1", (VEH, 6000.0), (AP, -6000.0), text="Tail lift for the van")
        r = reg(VAN + lift + charges("2026-01", "2026-02", "2026-03"), "2026-03")
        self.assertEqual([(x["entry"], x["month"], x["to_date"]) for x in r["rows"]],
                         [("VAN-1", 1000.0, 3000.0), ("LIFT-1", 166.67, 166.67)])
        self.assertEqual(month_of(r), (1166.67, 1000.0, -166.67, "low"))
        self.assertEqual(r["classes"][0]["register"], 42000.0)

    def test_fully_depreciated_is_charged_no_more(self) -> None:
        r = reg(VAN + charges("2026-01", "2026-02", amount=18000.0) + charge("2026-03", 18000.0), "2026-03", {VEH: life(2)})
        self.assertEqual(month_of(r, "2026-02"), (18000.0, 18000.0, 0.0, "agrees"))
        self.assertEqual(month_of(r), (0.0, 18000.0, 18000.0, "high"))
        self.assertEqual(to_date(r), (36000.0, 54000.0, 18000.0))
        self.assertEqual((r["rows"][0]["month"], r["rows"][0]["book"]), (0.0, 0.0))

    def test_land_is_not_depreciated(self) -> None:
        land = entry("2026-01-10", "LAND-1", (LAND, 80000.0), (BANK, -80000.0))
        r = reg(VAN + land + charge("2026-01"), "2026-01", {VEH: life(), LAND: NOT_DEPRECIATED})
        self.assertEqual(month_of(r), (1000.0, 1000.0, 0.0, "agrees"))
        self.assertEqual(r["checks"][0]["classes"], ["Vehicles"])
        row = next(x for x in r["rows"] if x["entry"] == "LAND-1")
        self.assertEqual((row["needs"], row["month"], row["book"]), (None, 0.0, 80000.0))
        self.assertIsNone(month_of(reg(VAN + land, "2026-01"))[0])      # until a person says so it is asked about


class Sales(unittest.TestCase):
    BEFORE = VAN + charges("2026-01", "2026-02", "2026-03")

    def sold(self, received: float, removed: float = 3000.0, tax: float = 0.0, **kw: Any) -> dict[str, Any]:
        gain = received + removed - 36000
        sale = entry("2026-04-10", "SALE-1", (BANK, received + tax), (ACC_DEP, removed), (VEH, -36000.0),
                     *([(SALES_TAX, -tax)] if tax else []), *([(GAIN if gain > 0 else LOSS, -gain)] if gain else []), text="Van sold")
        return reg(self.BEFORE + sale, "2026-04", **kw)

    def test_a_gain_and_a_loss(self) -> None:
        # 36,000 less three months of 1,000 is 33,000
        for received, tax, gain in ((34000.0, 0.0, 1000.0), (34000.0, 5100.0, 1000.0), (30000.0, 0.0, -3000.0)):
            with self.subTest(received=received, tax=tax):
                r = self.sold(received, tax=tax)
                c, = r["credits"]
                self.assertEqual((c["line_entry"], c["to_date"], c["removed"], c["received"], c["gain"], c["gain_register"]),
                                 ("VAN-1", 3000.0, 3000.0, received, gain, gain))
                self.assertEqual((r["rows"][0]["left"], r["rows"][0]["book"], r["classes"][0]["difference"]), (0.0, 0.0, 0.0))
                self.assertEqual((month_of(r), to_date(r)), ((0.0, 0.0, 0.0, "agrees"), (0.0, 0.0, 0.0)))

    def test_depreciation_left_behind_by_a_sale(self) -> None:
        r = self.sold(34000.0, removed=2000.0)
        c, = r["credits"]
        self.assertEqual((c["removed"], c["to_date"], c["gain"], c["gain_register"]), (2000.0, 3000.0, 0.0, 1000.0))
        self.assertEqual(to_date(r), (0.0, 1000.0, 1000.0))     # still on the account, for an asset that is gone

    def test_the_month_of_sale_is_charged_as_the_class_says(self) -> None:
        self.assertEqual(month_of(self.sold(34000.0, classes={VEH: life(starts="day")}))[0], 300.0)     # 9 of 30 days
        self.assertEqual(self.sold(34000.0, classes={VEH: life(starts="day")})["credits"][0]["to_date"], 3300.0)

    def test_a_sale_over_several_entries_has_no_gain_to_show(self) -> None:
        out = entry("2026-04-10", "OUT-1", (("7300", "Disposal of assets", "Other expense"), 36000.0), (VEH, -36000.0))
        off = entry("2026-04-10", "OUT-2", (ACC_DEP, 3000.0), (("7300", "Disposal of assets", "Other expense"), -3000.0))
        r = reg(self.BEFORE + out + off, "2026-04")
        self.assertEqual((r["credits"][0]["gain"], r["credits"][0]["line_entry"]), (None, "VAN-1"))
        self.assertEqual((month_of(r), to_date(r)), ((0.0, 0.0, 0.0, "agrees"), (0.0, 0.0, 0.0)))   # not a charge taken back

    def test_a_credit_that_fits_no_line_or_several_is_asked_about(self) -> None:
        second = entry("2026-02-01", "VAN-2", (VEH, 36000.0), (BANK, -36000.0))
        sale = entry("2026-03-05", "SALE-1", (BANK, 36000.0), (VEH, -36000.0))
        r = reg(VAN + second + sale, "2026-03")
        c, = r["credits"]
        self.assertEqual((c["line"], [f["entry"] for f in c["fits"]]), (None, ["VAN-1", "VAN-2"]))
        self.assertEqual((month_of(r)[3], r["checks"][0]["missing"]["of"]), ("unknown", 1))
        v, = r["classes"]
        self.assertEqual((v["register"], v["ledger"], v["difference"]), (72000.0, 36000.0, -36000.0))
        # a person says it was the second: it was held in February only
        r = reg(VAN + second + sale, "2026-03", of={line("SALE-1", VEH, -36000): line("VAN-2", VEH, 36000)})
        self.assertEqual([(x["entry"], x["left"]) for x in r["rows"]], [("VAN-1", 36000.0), ("VAN-2", 0.0)])
        self.assertEqual([month_of(r, m)[0] for m in ("2026-01", "2026-02", "2026-03")], [1000.0, 2000.0, 1000.0])
        self.assertEqual((r["credits"][0]["to_date"], r["classes"][0]["difference"]), (1000.0, 0.0))
        # an answer that no longer fits is asked for again, also when one line has the amount
        self.assertIsNone(reg(VAN + sale, "2026-03", of={line("SALE-1", VEH, -36000): "gone"})["credits"][0]["line"])
        # two bought on the same day are the same to the register
        twin = entry("2026-01-01", "VAN-2", (VEH, 36000.0), (BANK, -36000.0))
        self.assertEqual(reg(VAN + twin + sale, "2026-03")["credits"][0]["line_entry"], "VAN-1")

    def test_a_part_sold_or_credited(self) -> None:
        note = entry("2026-03-01", "CN-1", (AP, 7200.0), (VEH, -7200.0), text="Price reduced")
        r = reg(VAN + note, "2026-03")
        self.assertIsNone(r["credits"][0]["line"])
        r = reg(VAN + note, "2026-03", of={line("CN-1", VEH, -7200): line("VAN-1", VEH, 36000)})
        # 28,800 left: 800 a month; the 7,200 was depreciated by 200 in January and in February
        self.assertEqual((r["rows"][0]["left"], r["rows"][0]["month"], r["rows"][0]["to_date"]), (28800.0, 800.0, 2400.0))
        self.assertEqual((r["credits"][0]["to_date"], month_of(r, "2026-02")[0]), (400.0, 1000.0))
        # more than the line has left cannot come from it
        two = note + entry("2026-03-02", "CN-2", (AP, 30000.0), (VEH, -30000.0))
        of = {line("CN-1", VEH, -7200): line("VAN-1", VEH, 36000), line("CN-2", VEH, -30000): line("VAN-1", VEH, 36000)}
        self.assertEqual([c["line"] is None for c in reg(VAN + two, "2026-03", of=of)["credits"]], [False, True])

    def test_an_asset_is_not_sold_before_it_was_bought(self) -> None:
        sale = entry("2026-01-05", "SALE-0", (BANK, 36000.0), (VEH, -36000.0))
        late = entry("2026-02-01", "VAN-2", (VEH, 36000.0), (BANK, -36000.0))
        self.assertIsNone(reg(sale + late, "2026-02")["credits"][0]["line"])
        self.assertIsNone(reg(sale + late, "2026-02", of={line("SALE-0", VEH, -36000): line("VAN-2", VEH, 36000)})["credits"][0]["line"])


class Opening(unittest.TestCase):
    OPEN = entry("2025-12-31", "OPEN", (BANK, 50000.0), (VEH, 36000.0), (ACC_DEP, -12000.0), (CAPITAL, -74000.0))
    KEY = line("OPEN", VEH, 36000)

    def test_the_day_it_was_bought_is_asked_for(self) -> None:
        r = reg(charge("2026-01"), "2026-01", start=self.OPEN)
        row, = r["rows"]
        self.assertEqual((row["opening"], row["needs"], row["bought"], row["cost"], row["month"]), (True, "date", None, 36000.0, None))
        self.assertEqual((month_of(r), r["checks"][0]["missing"]), ((None, 1000.0, None, "unknown"), {"life": 0, "date": 1, "of": 0, "asset": 0}))
        self.assertEqual((to_date(r), r["classes"][0]["difference"]), ((None, 13000.0, None), 0.0))
        # bought on 1 January 2025: twelve months of 1,000 are in the opening balance
        r = reg(charge("2026-01"), "2026-01", start=self.OPEN, bought={self.KEY: "2025-01-01"})
        self.assertEqual((month_of(r), to_date(r)), ((1000.0, 1000.0, 0.0, "agrees"), (13000.0, 13000.0, 0.0)))
        self.assertEqual([m["month"] for m in r["checks"][0]["months"]], ["2026-01"])   # December is in the balance
        # bought half a year earlier the opening balance is 6,000 short, and that is shown
        self.assertEqual(to_date(reg(charge("2026-01"), "2026-01", start=self.OPEN, bought={self.KEY: "2024-07-01"})),
                         (19000.0, 13000.0, -6000.0))
        # a day after the balance it stands in is no answer
        self.assertEqual(reg([], "2026-01", start=self.OPEN, bought={self.KEY: "2026-01-02"})["rows"][0]["needs"], "date")

    def test_an_opening_entry_is_known_by_its_words_or_by_what_it_does(self) -> None:
        for text, day, rest in (("Opening balance", "2026-01-15", (AP, -36000.0)), ("Asiento de apertura", "2026-01-15", (AP, -36000.0)),
                                ("رصيد افتتاحي", "2026-01-15", (AP, -36000.0)), ("Fleet", "2026-01-01", (CAPITAL, -36000.0))):
            with self.subTest(text=text):
                self.assertTrue(reg(entry(day, "J-1", (VEH, 36000.0), rest, text=text), "2026-01")["rows"][0]["opening"])
        both = entry("2026-01-15", "J-1", (VEH, 36000.0), (ACC_DEP, -6000.0), (AP, -30000.0))
        r = reg(both, "2026-01")
        self.assertEqual((r["rows"][0]["opening"], r["checks"][0]["months"][0]["charged"]), (True, 0.0))
        self.assertFalse(reg(entry("2026-01-15", "J-1", (VEH, 36000.0), (AP, -36000.0), text="Shop opening"), "2026-01")["rows"][0]["opening"])

    def test_what_is_not_an_opening_entry(self) -> None:
        # a van the owner brings in later has a day of purchase, and no answer changes a day the ledger gives
        own = entry("2026-02-10", "OWN-1", (VEH, 36000.0), (CAPITAL, -36000.0))
        r = reg(own, "2026-02", bought={line("OWN-1", VEH, 36000): "2026-01-05"})
        self.assertEqual((r["rows"][0]["opening"], r["rows"][0]["bought"]), (False, "2026-02-10"))

    def test_the_charges_in_an_opening_trial_balance_are_not_of_its_month(self) -> None:
        trial = entry("2026-03-31", "TB", (VEH, 36000.0), (DEP, 3000.0), (ACC_DEP, -3000.0), (CAPITAL, -36000.0), text="Opening balances")
        r = reg(trial + charge("2026-04"), "2026-04", start=[], bought={line("TB", VEH, 36000): "2026-01-01"})
        self.assertEqual([(m["month"], m["charged"]) for m in r["checks"][0]["months"]], [("2026-04", 1000.0)])
        r = reg(trial + charge("2026-04"), "2026-04", bought={line("TB", VEH, 36000): "2026-01-01"})
        self.assertEqual((month_of(r, "2026-03")[1], to_date(r)), (0.0, (4000.0, 4000.0, 0.0)))

    def test_a_balance_sheet_gives_what_no_entry_shows(self) -> None:
        # a synced ledger of the last months only: 36,000 at cost and 12,000 of depreciation came before it. The vans did
        # not move since, so no line of the ledger names their account
        sheet = [["2026-01-31", "Assets", "Fixed", name, amount] for name, amount in (
            ("Vehicles", 36000.0), ("Accumulated depreciation", -13000.0), ("Bank", 200000.0), ("Receivables", 700.0))]
        vans = ("", "Vehicles", "Asset")
        r = reg(charge("2026-01"), "2026-01", {vans: life()}, sheet=sheet)
        self.assertEqual(([(x["entry"], x["cost"], x["needs"]) for x in r["rows"]], r["classes"][0]["ledger"], month_of(r)[3]),
                         ([(None, 36000.0, "date")], 36000.0, "unknown"))
        r = reg(charge("2026-01"), "2026-01", {vans: life()}, sheet=sheet, bought={r["rows"][0]["key"]: "2025-01-01"})
        self.assertEqual((month_of(r), to_date(r)), ((1000.0, 1000.0, 0.0, "agrees"), (13000.0, 13000.0, 0.0)))
        # with a van bought since, only the 36,000 is from before
        r = reg(VAN + charge("2026-01"), "2026-01", sheet=[["2026-01-31", "Assets", "Fixed", "Vehicles", 72000.0]])
        self.assertEqual([(x["entry"], x["cost"], x["opening"]) for x in r["rows"]], [(None, 36000.0, True), ("VAN-1", 36000.0, False)])

    def test_a_charge_for_an_asset_the_ledger_does_not_show(self) -> None:
        r = reg(charge("2026-01"), "2026-01")
        self.assertEqual((r["rows"], month_of(r), r["checks"][0]["missing"]["asset"]), ([], (None, 1000.0, None, "unknown"), 1))


class Classes(unittest.TestCase):
    def test_each_class_against_its_own_account(self) -> None:
        desk = entry("2026-01-01", "DESK-1", (EQUIPMENT, 2400.0), (BANK, -2400.0))
        classes = {VEH: life(), EQUIPMENT: life(24)}
        # vehicles 100 too high and equipment 100 too low: the total alone would agree
        r = reg(VAN + desk + charge("2026-01", 1100.0, "D1", ACC_VEH) + entry("2026-01-31", "D2", (DEP, 0.0), (ACC_EQU, 0.0)), "2026-01", classes)
        self.assertEqual([(c["classes"], [a["code"] for a in c["accounts"]]) for c in r["checks"]], [(["Vehicles"], ["1591"]), (["Office equipment"], [])])
        self.assertEqual([month_of(r, check=i) for i in (0, 1)], [(1000.0, 1100.0, 100.0, "high"), (100.0, 0.0, -100.0, "none")])
        # one account for both: they are compared together
        r = reg(VAN + desk + charge("2026-01", 1100.0), "2026-01", classes)
        self.assertEqual((r["checks"][0]["classes"], month_of(r)), (["Vehicles", "Office equipment"], (1100.0, 1100.0, 0.0, "agrees")))

    def test_an_account_that_fits_two_classes_is_for_both(self) -> None:
        desk = entry("2026-01-01", "DESK-1", (EQUIPMENT, 2400.0), (("1610", "Office furniture", "Asset"), 1200.0), (BANK, -3600.0))
        r = reg(desk + charge("2026-01", 150.0, to=("1690", "Accumulated depreciation - office", "Asset")), "2026-01",
                {EQUIPMENT: life(24), ("1610", "Office furniture", "Asset"): life(24)})
        self.assertEqual((r["checks"][0]["classes"], month_of(r)), (["Office equipment", "Office furniture"], (150.0, 150.0, 0.0, "agrees")))

    def test_depreciation_written_off_the_asset_itself(self) -> None:
        r = reg(VAN + charge("2026-01", to=VEH), "2026-01")
        self.assertEqual((r["credits"], month_of(r), to_date(r)), ([], (1000.0, 1000.0, 0.0, "agrees"), (1000.0, 1000.0, 0.0)))
        self.assertEqual((r["classes"][0]["register"], r["classes"][0]["ledger"]), (35000.0, 35000.0))

    def test_depreciation_posted_elsewhere_is_shown(self) -> None:
        r = reg(VAN + charge("2026-01") + charge("2026-01", 250.0, "AMORT", ("1800", "Software", "Asset")), "2026-01")
        self.assertEqual((r["cost_accounts"], r["compared"]), (1250.0, 1000.0))

    def test_later_lines_and_a_ledger_without_fixed_assets(self) -> None:
        r = reg(VAN + charge("2026-01") + charge("2026-02", 5000.0) + entry("2026-02-01", "VAN-2", (VEH, 9000.0), (BANK, -9000.0)), "2026-01")
        self.assertEqual((len(r["rows"]), to_date(r), r["classes"][0]["ledger"]), (1, (1000.0, 1000.0, 0.0), 36000.0))
        self.assertIsNone(reg([], "2026-01"))

    def test_lines_that_are_alike_are_kept_apart(self) -> None:
        r = reg(entry("2026-01-05", "VANS", (VEH, 5000.0), (VEH, 5000.0), (BANK, -10000.0)), "2026-01")
        self.assertEqual([x["key"] for x in r["rows"]], [line("VANS", VEH, 5000), line("VANS", VEH, 5000) + "#2"])
        # a line without an entry number is not called by its row, which moves when the file is uploaded again
        r = reg(entry("2026-01-05", "row 7", (VEH, 5000.0), text="Van"), "2026-01")
        self.assertEqual(r["rows"][0]["key"], line("2026-01-05 van", VEH, 5000))

    def test_every_line_counts_when_not_all_are_kept(self) -> None:
        with patch("desk_engine.close.assets.MAX_ROWS", 2):
            r = reg(VAN + entry("2026-01-02", "A", (VEH, 3600.0), (AP, -3600.0)) + entry("2026-01-03", "B", (VEH, 3600.0), (AP, -3600.0),
                    text="Opening balance"), "2026-01")
        self.assertEqual(([x["entry"] for x in r["rows"]], r["more"], r["classes"][0]["register"]), (["VAN-1", "B"], 1, 43200.0))
        # a credit that waits for a person is kept before one that has its asset
        sold = entry("2026-01-10", "WHOLE", (BANK, 36000.0), (VEH, -36000.0)) + entry("2026-01-11", "PART", (BANK, 100.0), (VEH, -100.0))
        with patch("desk_engine.close.assets.MAX_ROWS", 1):
            self.assertEqual([x["entry"] for x in reg(VAN + sold, "2026-01")["credits"]], ["PART"])


class OnThePage(unittest.TestCase):
    """The invented books of test_close.py: Vehicles of 48,000 in the opening entry, 1,000 charged from June to August
    and nothing in September. A second van is bought on 1 August."""

    def setUp(self) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)
        self.ws = self.h.setup_workspace()
        self.did = self.load()
        self.run = self.h.api("POST", f"/api/w/{self.ws}/close", json={"month": "2026-09"})

    def load(self, **kw: Any) -> str:
        with patch.object(test_close, "ROWS", list(test_close.ROWS)):
            test_close.entry("2026-08-01", "VAN-2", "Dealer", (VEH, 12000, 0, "Second van"), (AP, 0, 12000, "Second van"))
            up = self.h.api("POST", f"/api/w/{self.ws}/cost-centres/ledger/upload", files={"file": ("GL.xlsx", test_close.ledger_xlsx())}, **kw)
        return up["dataset"]["id"]

    def put(self, expect: int = 200, run: str | None = None, **body: Any) -> dict[str, Any]:
        return self.h.api("PUT", f"/api/w/{self.ws}/close/{run or self.run['id']}/assets", json=body, expect=expect)

    def test_answers_are_kept_with_who_gave_them(self) -> None:
        self.assertEqual([(r["entry"], r["needs"]) for r in self.run["assets"]["rows"]], [("OPEN", "life"), ("VAN-2", "life")])
        four_years = {"key": key(VEH), **life(48)}
        v = self.put(classes=[four_years])
        self.assertEqual([(r["entry"], r["needs"]) for r in v["assets"]["rows"]], [("OPEN", "date"), ("VAN-2", None)])
        # bought when the ledger starts: 48,000 and 12,000 over 48 months are 1,000 and 250
        v = self.put(bought=[{"key": line("OPEN", VEH, 48000), "date": "2026-06-01"}])
        months = [(m["month"], m["expected"], m["charged"], m["state"]) for m in v["assets"]["checks"][0]["months"]]
        self.assertEqual(months, [("2026-06", 1000.0, 1000.0, "agrees"), ("2026-07", 1000.0, 1000.0, "agrees"),
                                  ("2026-08", 1250.0, 1000.0, "low"), ("2026-09", 1250.0, 0.0, "none")])
        self.assertEqual(to_date(v["assets"]), (4500.0, 3000.0, -1500.0))
        setting = v["assets"]["classes"][0]["setting"]
        self.assertEqual({k: setting[k] for k in life()}, life(48))
        who = self.h.engine.db.one("SELECT name FROM users")["name"]
        self.assertEqual((setting["by"], v["assets"]["rows"][0]["given"]["by"]), (who, who))
        self.assertTrue(setting["at"])
        audit = self.h.engine.db.all("SELECT detail FROM audit_log WHERE action = 'close.assets' ORDER BY created_at")
        self.assertEqual(len(audit), 2)
        self.assertIn("48", audit[0]["detail"])
        # they hold for every close of the ledger, and after the ledger is read again
        self.load(data={"dataset_id": self.did})
        other = self.h.api("POST", f"/api/w/{self.ws}/close", json={"month": "2026-08"})
        self.assertEqual(month_of(other["assets"]), (1250.0, 1000.0, -250.0, "low"))
        # an answer can be taken back
        v = self.put(bought=[{"key": line("OPEN", VEH, 48000), "date": None}])
        self.assertEqual(v["assets"]["rows"][0]["needs"], "date")

    def test_a_difference_proposes_nothing_and_changes_no_check(self) -> None:
        before = [(i["kind"], i["data"]["key"], i["status"], i["data"].get("amount")) for i in self.run["items"]]
        v = self.put(classes=[{"key": key(VEH), **life(48)}], bought=[{"key": line("OPEN", VEH, 48000), "date": "2026-06-01"}])
        self.assertEqual(month_of(v["assets"])[3], "none")
        self.assertEqual([(i["kind"], i["data"]["key"], i["status"], i["data"].get("amount")) for i in v["items"]], before)
        self.assertEqual((v["readiness"], v["journal"]["entries"]), (self.run["readiness"], 0))

    def test_what_is_refused(self) -> None:
        good = {"key": key(VEH), **life(48)}
        for bad in ({"classes": [good | {"key": "9|Nothing"}]}, {"classes": [good | {"life_months": 0}]}, {"classes": [good | {"residual_pct": 101}]},
                    {"classes": [{"key": key(VEH), "method": "straight_line"}]}, {"classes": [good | {"residual_pct": None}]},
                    {"classes": [good | {"starts": None}]}, {"classes": [good | {"method": "guess"}]},
                    {"bought": [{"key": line("OPEN", VEH, 48000), "date": "2026-06-02"}]},     # after the balance it is in
                    {"bought": [{"key": line("VAN-2", VEH, 12000), "date": "2026-01-01"}]},    # the ledger says when
                    {"taken_from": [{"key": "nothing", "line": None}]}):
            with self.subTest(bad=bad):
                self.put(expect=422, **bad)
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM asset_choices"), 0)
        self.h.api("POST", f"/api/w/{self.ws}/close/{self.run['id']}/status", json={"status": "closed"})
        self.put(expect=409, classes=[good])

    def test_a_sale_is_placed_by_a_person(self) -> None:
        with patch.object(test_close, "ROWS", list(test_close.ROWS)):
            test_close.entry("2026-09-10", "PART", None, (BANK, 8000, 0, "One of the vans"), (VEH, 0, 8000, "One of the vans"))
            self.h.api("POST", f"/api/w/{self.ws}/cost-centres/ledger/upload", files={"file": ("GL.xlsx", test_close.ledger_xlsx())},
                       data={"dataset_id": self.did})
        v = self.h.api("POST", f"/api/w/{self.ws}/close/{self.run['id']}/refresh", json={})
        c, = v["assets"]["credits"]
        self.assertEqual((c["line"], [f["entry"] for f in c["fits"]], v["assets"]["classes"][0]["difference"]), (None, ["OPEN"], -8000.0))
        self.put(expect=422, taken_from=[{"key": c["key"], "line": "another"}])
        v = self.put(taken_from=[{"key": c["key"], "line": c["fits"][0]["key"]}])
        self.assertEqual((v["assets"]["rows"][0]["left"], v["assets"]["classes"][0]["difference"]), (40000.0, 0.0))
        v = self.put(taken_from=[{"key": c["key"], "line": None}])
        self.assertIsNone(v["assets"]["credits"][0]["line"])

    def test_another_workspace_or_close(self) -> None:
        self.put(classes=[{"key": key(VEH), **life(48)}])
        self.assertEqual(self.h.engine.close._asset_choices("ws_other", self.did), {"class": {}, "bought": {}, "of": {}})
        self.put(expect=404, run="cl_other", classes=[{"key": key(VEH), **life(48)}])


if __name__ == "__main__":
    unittest.main()
