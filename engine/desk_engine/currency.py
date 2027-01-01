"""How many decimals the amounts of a currency are kept, compared and shown with."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

# The Bahraini, Jordanian and Kuwaiti dinars and the Omani rial are kept to the thousandth. Every other code gets two
# decimals, the other currencies with a smallest unit of a thousandth (IQD, LYD, TND) included.
THREE_DECIMALS = frozenset({"BHD", "JOD", "KWD", "OMR"})


def decimals(currency: str | None) -> int:
    """The decimals of a currency code; two when the code is unknown or missing."""
    return 3 if (currency or "").upper() in THREE_DECIMALS else 2


def half_unit(places: int) -> float:
    """The boundary between zero and one smallest unit at the given precision."""
    return 0.5 * 10 ** -places


def number_format(places: int) -> str:
    """How a workbook shows an amount with that many decimals."""
    return "#,##0." + "0" * places


def rounding(currency: str | None) -> Callable[[float | None], float | None]:
    """Rounds an amount to the decimals of the currency; an amount that is missing stays missing."""
    places = decimals(currency)
    if places == 2:
        return lambda v: None if v is None else round(v, places)
    return lambda v: None if v is None else float(round(Decimal(str(v)), places))
