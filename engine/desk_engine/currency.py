"""How many decimals the amounts of a currency are kept, compared and shown with."""

from __future__ import annotations

# The currencies of ISO 4217 whose smallest unit is a thousandth. Every other one gets two decimals, those with no
# smaller unit (the yen) included: that is how they have been shown so far.
THREE_DECIMALS = frozenset({"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"})


def decimals(currency: str | None) -> int:
    """The decimals of a currency code; two when the code is unknown or missing."""
    return 3 if (currency or "").upper() in THREE_DECIMALS else 2
