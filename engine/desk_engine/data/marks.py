"""The column of a bank statement that says debit or credit, for an amount written without its sign.

Many exports write ``400.00`` and put ``DR``, or ``Debit``, in a column of its own. Its heading may be anything
("Dr/Cr", "Type", "Transaction Type"), so it is known by what its cells say. Both readers of a statement use this:
the close (``close/statement.py``) and the assistant (``analysis/reconcile.py``).

On a statement a debit is money out and a credit is money in.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from ..costcentres.rules import norm

# The marks read inside a figure ("400.00 DR"), the words the two readers know as headings, and camt.053's own.
DEBIT = {norm(w) for w in ("dr", "d/r", "debit", "dbit", "مدين", "debe", "cargo")}
CREDIT = {norm(w) for w in ("cr", "c/r", "credit", "crdt", "دائن", "haber", "abono")}


_LONGEST = 12       # characters; no mark is near it, and a description need not be looked at


def _side(cell: Any, letters: bool) -> int | None:
    """-1 for a debit mark, 1 for a credit mark, None for anything else. A single D or C counts with ``letters``."""
    text = str(cell if cell is not None else "").strip()
    return _side_of(text, letters) if len(text) <= _LONGEST else None


@lru_cache(maxsize=1024)
def _side_of(text: str, letters: bool) -> int | None:
    text = norm(text).rstrip(".")
    if text in DEBIT or (letters and text == "d"):
        return -1
    return 1 if text in CREDIT or (letters and text == "c") else None


def _both_sides(name: str) -> bool:
    """Whether a heading names debit and credit: "Dr/Cr", "D/C", "Debit / Credit". Under any other heading a C can
    be a cheque and a D a deposit."""
    said = {_side(w, True) for w in re.findall(r"\w+", name)}
    return {-1, 1} <= said


def holds_marks(name: str, cells: Sequence[Any]) -> bool:
    """Whether a column holds debit and credit marks and nothing else. Under a heading that names both sides it may
    hold another word too, which is then a mark that cannot be read; a figure there makes it an amount column."""
    both = _both_sides(name)
    known = False
    for cell in cells:
        text = str(cell if cell is not None else "").strip()
        if not text.strip("-–—"):
            continue
        if _side(text, both) is not None:
            known = True
        elif not both or re.search(r"\d", text):
            return False
    return known


@dataclass(frozen=True)
class Marks:
    column: int
    letters: bool
    signed: bool        # the amounts have signs of their own, which are never turned

    def amount(self, figure: float, cell: Any) -> float | None:
        """The amount with money in positive, or None when nothing settles its direction: no sign and no mark that
        can be read, or a mark that says the opposite of the sign."""
        side = _side(cell, self.letters)
        if not self.signed:
            return side * figure if side else None
        return None if side and side * figure < 0 else figure


def find_marks(names: Sequence[str], rows: Sequence[Sequence[Any]], figures: Sequence[float | None], amount: int,
               balance: int | None, columns: Collection[int] | None = None) -> Marks | None:
    """The marks of the amount column, or None when the statement has none.

    ``names`` are the headings as ``norm`` writes them, ``rows`` the rows with a date and ``figures`` their amounts;
    ``columns`` are the columns that hold marks, when the caller knows them already. Of several the nearest to the
    amount is taken, the one after it first: a second one signs the balance."""
    if columns is None:
        columns = [i for i in range(len(names)) if holds_marks(names[i], [r[i] for r in rows])]
    about_balance = {norm(w) for w in ("balance", "الرصيد", "saldo", "solde")}
    near = sorted((i for i in columns if i != amount and not about_balance & set(re.findall(r"\w+", names[i]))),
                  key=lambda i: (abs(i - amount), i < amount))
    if not near:
        return None
    column = near[0]
    letters = _both_sides(names[column])
    signed = any(f is not None and f < 0 for f in figures)
    if signed and (balance is not None and column == balance + 1
                   or len({_side(r[column], letters) for r in rows} - {None}) < 2):
        # Nothing to hold against the signs: the mark of the balance, or the same word on every row (a kind of account).
        return None
    return Marks(column, letters, signed)
