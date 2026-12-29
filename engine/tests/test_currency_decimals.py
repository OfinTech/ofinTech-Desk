"""The amounts of a currency whose smallest unit is a thousandth keep their third decimal.

Every name and amount is invented.
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import Any

from desk_engine.analysis import statements
from desk_engine.analysis.ledger import Ledger
from desk_engine.currency import decimals


def line(row: int, entry: str, code: str, account: str, cls: str, debit: float, credit: float) -> dict[str, Any]:
    return {"date": "2026-10-15", "entry": entry, "party": "Alder Joinery", "account_code": code, "account": account,
            "account_class": cls, "debit": debit, "credit": credit, "row": row}


# A sale of 1,250.504 and a rent of 400.250, both through the bank: 850.254 is left.
LEDGER = [line(1, "S-1", "1000", "Bank current account", "Bank", 1250.504, 0.0),
          line(2, "S-1", "4000", "Sales", "Income", 0.0, 1250.504),
          line(3, "R-1", "6100", "Rent", "Expense", 400.25, 0.0),
          line(4, "R-1", "1000", "Bank current account", "Bank", 0.0, 400.25)]


def shown(currency: str) -> tuple[float, float, float]:
    """Revenue, the bank balance and the closing cash, as the statements give them."""
    engine: Any = SimpleNamespace(
        analysis=SimpleNamespace(evaluator=lambda ws: (SimpleNamespace(ledger=Ledger(LEDGER, {})), {"ledger": {}})),
        overview=SimpleNamespace(_provenance=lambda meta: {}, _plan_lines=lambda ws, meta: {}))
    r = statements.Statements(engine).statements("w", {"base_currency": currency}, "2026-10")
    revenue = next(x for x in r["profit_and_loss"]["lines"] if x["measure"] == "revenue")
    bank = next(x for s in r["balance_sheet"]["sections"] for x in s["rows"] if x["measure"] == "cash")
    return revenue["values"][-1], bank["values"][-1], r["cash_flow"][-1]["closing"]


class Decimals(unittest.TestCase):
    def test_three_where_the_smallest_unit_is_a_thousandth(self) -> None:
        for code in ("KWD", "BHD", "JOD", "OMR"):
            with self.subTest(code):
                self.assertEqual(decimals(code), 3)

    def test_two_for_every_other(self) -> None:
        for code in ("USD", "GBP", "SAR", "JPY", "", None):
            with self.subTest(code):
                self.assertEqual(decimals(code), 2)


class TheStatements(unittest.TestCase):
    def test_a_dinar_keeps_its_fils(self) -> None:
        self.assertEqual(shown("KWD"), (1250.504, 850.254, 850.254))

    def test_a_pound_is_shown_to_the_penny_as_before(self) -> None:
        self.assertEqual(shown("GBP"), (1250.5, 850.25, 850.25))


if __name__ == "__main__":
    unittest.main()
