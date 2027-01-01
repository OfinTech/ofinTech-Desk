"""Bank statements for the close: read a statement file and match it to the ledger's bank lines.

Matching is by amount (to the currency's smallest unit) and date (within five days, nearest first). What is left is the
reconciliation:

* in the ledger, not yet on the statement: cheques and transfers not cleared, deposits in transit;
* on the statement, not in the ledger: bank charges, interest, receipts nobody recorded.

One line that is several on the other side (a deposit of five receipts, a payment the bank made in three transfers) is
looked for among what is left and proposed (``propose_groups``). It counts as matched once a person accepts it.

With the statement's closing balance:  statement + ledger-only items = ledger balance + statement-only items.
Whatever does not agree is shown as the unexplained difference.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Collection
from datetime import date
from hashlib import sha256
from typing import Any

from ..analysis.reconcile import combinations
from ..costcentres.rules import norm
from ..currency import half_unit
from ..data.importer import parse_number
from ..db import dumps
from ..errors import Invalid
from .camt053 import is_camt, read_camt053
from .compute import rounded
from .mt940 import is_mt940, read_mt940
from .ofx import is_ofx, read_ofx

DATE_WORDS = ["date", "value date", "posting date", "transaction date", "booking date", "تاريخ", "التاريخ",
              "تاريخ القيد", "تاريخ العملية", "fecha", "fecha valor", "date operation", "date valeur", "date de valeur",
              "buchungstag", "buchungsdatum", "valuta", "wertstellung", "data contabile", "data valuta", "data operazione"]
DESC_WORDS = ["description", "details", "narrative", "narration", "memo", "reference", "particulars", "transaction",
              "البيان", "الوصف", "التفاصيل", "المرجع", "concepto", "descripcion", "detalle", "libelle", "libelle operation",
              "verwendungszweck", "buchungstext", "descrizione", "causale"]
# Read before the other names above when a file has both: some exports head a column "Details" that holds only DEBIT
# or CREDIT, or "Reference" that holds a number, and put the text of the line under "Description".
DESC_FIRST = ["description"]
# One column for both sides, which is how a statement writes the amount when the sign is carried in the figure
# ("1,234.00-", "1,234.00 CR") rather than in the column. Only the joined headings belong here: a column headed
# plainly "Debit" is one side of a pair and is read below, and a reader that took that for the amount would
# halve every statement in the world.
AMOUNT_WORDS = ["amount", "net amount", "المبلغ", "القيمة", "importe", "montant", "betrag", "importo",
                "credit/debit", "debit/credit", "credit / debit", "debit / credit",
                "مدين/دائن", "دائن/مدين", "مدين / دائن", "دائن / مدين",
                "debe/haber", "haber/debe", "debit/credit euros", "soll/haben", "dare/avere"]
OUT_WORDS = ["debit", "debits", "withdrawal", "withdrawals", "money out", "paid out", "payments", "مدين", "سحب",
             "مسحوبات", "cargo", "cargos", "retiros", "debit euros", "soll", "dare"]
IN_WORDS = ["credit", "credits", "deposit", "deposits", "money in", "paid in", "receipts", "دائن", "ايداع", "ايداعات",
            "abono", "abonos", "ingresos", "credit euros", "haben", "avere"]
TOTAL_WORDS = ["total", "totals", "المجموع", "الاجمالي", "اجمالي", "totales", "totaux", "summe", "totale"]
BALANCE_WORDS = ["balance", "running balance", "running bal", "closing balance", "الرصيد", "saldo", "solde"]

FEE_WORDS = [norm(w) for w in ("fee", "fees", "charge", "charges", "commission", "service charge", "bank charge",
                               "رسوم", "عمولة", "عمولات", "comision", "comisiones", "frais", "commissions")]
INTEREST_WORDS = [norm(w) for w in ("interest", "فوائد", "فائدة", "intereses", "interets")]


def _named(words: list[str]) -> re.Pattern[str]:
    """Any of the words, whole: "fee" is in "coffee" and "charge" in "recharge". Only Latin letters end a word here,
    because the Arabic article and "and" are written onto it."""
    return re.compile("(?<![a-z])(?:" + "|".join(map(re.escape, words)) + ")(?![a-z])")


FEE, INTEREST = _named(FEE_WORDS), _named(INTEREST_WORDS)
BANK_CHARGE_ACCOUNT = [norm(w) for w in ("bank charge", "bank charges", "bank fee", "bank fees", "رسوم بنكية",
                                         "عمولات بنكية", "مصاريف بنكية", "comisiones bancarias", "gastos bancarios",
                                         "frais bancaires")]
INTEREST_INCOME_ACCOUNT = [norm(w) for w in ("interest income", "interest received", "ايرادات فوائد", "ايراد فوائد",
                                             "ingresos por intereses", "produits financiers", "interets recus")]
MATCH_DAYS = 5
GROUP_DAYS_MAX = 31     # the most days a person can allow between a line and the lines of its group
GROUP_PARTIES = 500     # a bank line names no party the Desk knows, so all parties of its days are looked at
UNCLEAR_SHOWN = 20      # lines with more than one combination, and combinations shown for each of them
#: How many of the rows that could not be read are kept to be shown. All of them are counted.
UNREAD_SHOWN = 20
#: Where a statement is written month first. Used only when no date in the file shows the order.
MONTH_FIRST_COUNTRIES = {"US"}


def date_order(cells: list[Any], country: str | None = None) -> dict[str, Any] | None:
    """The one order a statement's numeric dates are read in, and what it rests on.

    ``by`` is "file" when a date in the file shows the order (19/07 or 07/19), "country" when none does and the
    workspace is in a country that writes the month first, and "assumed" when none does and the day is taken first
    as before. ``either`` counts the dates that read both ways: when ``by`` is not "file" those are the dates the
    reader could not tell, and the caller is told rather than left with one reading picked in silence. None when
    the file has no date of this kind (2026-07-04, 4 Jul 2026 and a spreadsheet's own dates need no order).

    A date shows the order when it is a day of the calendar read one way and none read the other. 31/04/2026 is a
    day in neither (April has thirty), so it shows nothing: counted on its two numbers it was a vote for day
    first, and one mistyped row in a month-first statement undid the order the other rows had settled.
    """
    from ..data.importer import date_readings

    day_first = month_first = either = 0
    for cell in cells:
        day, month = date_readings(cell) or (None, None)
        if day and not month:
            day_first += 1
        elif month and not day:
            month_first += 1
        elif day and month and day != month:
            either += 1
    if not (day_first or month_first or either):
        return None
    rows = {"day_first": day_first, "month_first": month_first, "either": either}
    if day_first != month_first:
        # Both kinds in one file is a file that contradicts itself: the dates that read one way only are read
        # that way, and the rest follow the larger number.
        return {"order": "MDY" if month_first > day_first else "DMY", "by": "file", "rows": rows}
    if (country or "").upper() in MONTH_FIRST_COUNTRIES:
        return {"order": "MDY", "by": "country", "rows": rows}
    return {"order": "DMY", "by": "assumed", "rows": rows}


def _exact(names: list[str], words: list[str], skip: Collection[int] = ()) -> int | None:
    return next((i for i, n in enumerate(names) if i not in skip and n in words), None)


def _loose(names: list[str], words: list[str], skip: Collection[int] = ()) -> int | None:
    return next((i for i, n in enumerate(names) if i not in skip and n
                 and any(n.startswith(w) or f" {w}" in f" {n}" for w in words)), None)


def _col(names: list[str], words: list[str], skip: Collection[int] = ()) -> int | None:
    i = _exact(names, words, skip)         # exact header first
    return i if i is not None else _loose(names, words, skip)


def _says(name: str, words: list[str]) -> bool:
    """Whether a heading has one of the words in it, whole: "amount (debit)" says debit, "debited" does not."""
    text = " " + re.sub(r"\W+", " ", name).strip() + " "
    return any(f" {w} " in text for w in words)


def _pair(names: list[str], words: dict[str, list[str]]) -> tuple[int, int] | None:
    """The money-out and money-in columns, when the file has one for each: headed plainly ("Debit"), or as the
    amount of one side ("Debit Amount"). A heading that names both sides is one joined column and never half of a
    pair, and one that names a side and no amount ("Debit Account") may not hold money at all."""
    def side(this: str, other: str) -> int | None:
        i = _exact(names, words[this])
        return i if i is not None else next(
            (i for i, n in enumerate(names)
             if _says(n, words["amount"]) and _says(n, words[this]) and not _says(n, words[other])), None)

    c_out, c_in = side("out", "in"), side("in", "out")
    return (c_out, c_in) if c_out is not None and c_in is not None else None


def _description(names: list[str], words: dict[str, list[str]], taken: Collection[int]) -> int | None:
    """The column with the text of the line: never one that is read as something else, nor another date."""
    skip = {*taken, *(i for i, n in enumerate(names) if n in words["date"])}
    for find in (_exact, _loose):
        for wanted in (words["desc_first"], words["desc"]):
            i = find(names, wanted, skip)
            if i is not None:
                return i
    return None


# A figure that can only be read with the other decimal mark than its statement has: "45,50" where the point is the
# decimal mark, "45.50" where the comma is. "1,23,456.00" (lakh) and "1.234" are neither.
_OTHER_MARK = {False: re.compile(r",\d{1,2}(?![\d,])|\.\d+,\d"),
               True: re.compile(r"\d\.(\d{1,2}(?!\d)|\d{4})|,\d+\.\d")}


def _figure(cell: Any, comma: bool) -> float | None:
    """The figure in a cell, with the comma as the decimal mark or the point. None when it cannot be read, or only with
    the other mark: read with this one it would be a hundred times too large."""
    # Only a figure whose last mark is the other one can be such a figure, which spares the rest the search.
    if isinstance(cell, str) and (cell.rfind(",") > cell.rfind(".")) != comma and _OTHER_MARK[comma].search(cell):
        return None
    value = parse_number(cell, comma)
    return value if value is not None and math.isfinite(value) else None


def _written(cell: Any) -> str:
    """What a cell says; "" when it is blank or holds only the dash some banks print in an empty column."""
    text = str(cell if cell is not None else "").strip()
    return "" if text.strip("-–—") == "" else text


def _unread(day: date | None, amount: float | None, date_cell: Any, money: list[Any],
            comma: bool, least: float) -> str | None:
    """Why a row that is not read as a line has to be shown: "date" or "amount" for a cell that cannot be read,
    "no_date" for money on a row without one. None when nothing on it was lost: a blank row, a heading, an opening
    balance with no amount beside it, a line of zero (less than ``least``)."""
    garbled = [_written(c) for c in money if _written(c) and _figure(c, comma) is None]
    if day is not None:
        return "amount" if amount is None and garbled else None
    if amount is not None and abs(amount) >= least:
        return "date" if _written(date_cell) else "no_date"
    # Neither can be read. With a digit in both it was a line; without, it is the heading repeated on a new page.
    both = re.search(r"\d", _written(date_cell)) and any(re.search(r"\d", c) for c in garbled)
    return "date" if both else None


def _balance_moved(balance: float | None, lines: list[dict[str, Any]], least: float) -> bool:
    """Whether a balance with no amount beside it is neither what the line above left nor what it started from."""
    before = lines[-1] if lines else None
    if balance is None or before is None or before["balance"] is None:
        return False
    return all(abs(balance - known) >= least for known in (before["balance"], before["balance"] - before["amount"]))


def _adds_up_the_lines(raw: list[Any], money: list[Any], lines: list[dict[str, Any]], comma: bool, least: float) -> bool:
    """Whether a row without a date is the statement's own total: it says so, and it is what the lines above it come
    to. Either one alone could be a payment ("Total Energies", or a second receipt equal to the first)."""
    words = [norm(w) for w in TOTAL_WORDS]
    if not any(isinstance(c, str) and _says(norm(c), words) for c in raw):
        return False
    came = sum(x["amount"] for x in lines if x["amount"] > 0)
    gone = -sum(x["amount"] for x in lines if x["amount"] < 0)
    said = [_figure(c, comma) or 0.0 for c in money]
    if len(said) == 1:
        return abs(said[0] - (came - gone)) < least
    return abs(abs(said[0]) - gone) < least and abs(said[1] - came) < least


def _statement_columns(names: list[str], rows: list[list[Any]], words: dict[str, list[str]], c_date: int) -> slice:
    """Keep a neighbouring pivot's figures out of the statement, even when its headings say Date and Amount."""
    # A pivot can touch either side of a statement, with no spacer.
    labels = {"row labels", "etiquetas de fila", "etiquettes de lignes", norm("تسميات الصفوف")}
    end = next((i for i in range(c_date + 1, len(names)) if names[i] in labels), len(names))
    gaps = [i for i, name in enumerate(names[:end])
            if not name and all(i >= len(r) or r[i] in (None, "") for r in rows)]
    start = 0
    if any(name in labels for name in names[:c_date]):
        start = max((i + 1 for i in gaps if i < c_date), default=c_date)
        gaps = [i for i in gaps if i >= start]
    if not gaps:
        return slice(start, end)
    # Blank columns can separate the balance or the description from the rest of the
    # statement. Only split where two tables offer competing transaction amounts.
    amounts = []
    for left, right in zip([start] + [i + 1 for i in gaps], gaps + [end]):
        block = names[left:right]
        if _col(block, words["amount"]) is not None or _pair(block, words):
            amounts.append(slice(left, right))
    if len(amounts) > 1:
        # Prefer a real amount or debit/credit pair over a loose match such as "Sum of Amount".
        dated = [span for span in amounts if _col(names[span], words["date"]) is not None]
        for span in dated:
            if _exact(names[span], words["amount"]) is not None or _pair(names[span], words):
                return span
        if dated:
            return dated[0]
    return slice(start, end)


def read_statement(data: bytes, filename: str, country: str | None = None) -> dict[str, Any]:
    """The first statement, for callers that work with a single account."""
    return read_statements(data, filename, country)[0][0]


def read_statements(data: bytes, filename: str, country: str | None = None,
                    places: int = 2) -> tuple[list[dict[str, Any]], list[str]]:
    """One statement per account sheet in workbook order, and the names of the sheets left out. Each statement
    gives the lines (date, description, amount with money in positive) and the closing balance if it has a
    balance column. Raises Invalid naming what is missing if no sheet holds a statement. Amounts are kept to ``places``
    decimals.

    An OFX or QFX file, a camt.053 and an MT940 state these facts in fields of their own and are read by ``read_ofx``,
    ``read_camt053`` and ``read_mt940``; everything else is a table.

    Dates written as numbers (04/07/2026) are read in one order for the whole statement, settled by ``date_order``
    from the date column; ``country`` is the workspace's, and decides only when the file shows nothing.

    A row of the table that has money on it and cannot be read is not a line, and is never dropped in silence:
    ``unread`` counts these rows and keeps the first of them, each with its place in the file and the reason.

    A row with text and nothing else, directly under a line, is the rest of that line's description. A row with a
    balance and no amount is not: when its balance is another one than the line above left, money moved, and the row is
    counted as one whose amount cannot be read. In a file with the newest line first the balance of such a row is what
    the line above started from, which an opening balance shows as well, so it is not counted there.

    ``12,500`` and ``1.000`` are read with one decimal mark for the whole statement, settled by the figures in its money
    columns (``money_decimal_comma``). A figure that can only be read with the other mark is an amount that cannot be
    read. When nothing settles the mark, ``assumed_figure`` has the first such figure as it is written and as it was read.

    ``1,23,456.00`` (lakh) is read as 123,456.00. A money column that has it beside ``1,234,567.00`` is refused with
    both figures named (``check_grouping``).

    An amount without a sign beside a column of debit and credit marks gets its direction from the mark
    (``data/marks.py``). When nothing settles it the row is one that cannot be read: "direction"."""
    from ..data.importer import check_grouping, date_readings, money_decimal_comma, parse_date, read_workbook
    from ..data.marks import find_marks, holds_marks

    if is_ofx(data, filename):
        return [read_ofx(data, places)], []
    if is_camt(data, filename):
        return [read_camt053(data, places)], []
    if is_mt940(data, filename):
        return [read_mt940(data, places)], []
    words = {"date": [norm(w) for w in DATE_WORDS], "desc": [norm(w) for w in DESC_WORDS],
             "desc_first": [norm(w) for w in DESC_FIRST],
             "amount": [norm(w) for w in AMOUNT_WORDS], "out": [norm(w) for w in OUT_WORDS],
             "in": [norm(w) for w in IN_WORDS], "balance": [norm(w) for w in BALANCE_WORDS]}
    least = half_unit(places)
    directionless = False
    statements, skipped = [], []
    for table in read_workbook(data, filename, include_empty=True):
        for hi, row in enumerate(table.raw[:30]):
            names = [norm(str(v or "").strip()) for v in row]
            c_date = _col(names, words["date"])
            if c_date is None:
                continue
            rows = table.raw[hi + 1:]
            if not table.delimiter:
                span = _statement_columns(names, rows, words, c_date)
                if span != slice(0, len(names)):
                    row, names = row[span], names[span]
                    rows = [r[span] for r in rows]
                    c_date = _col(names, words["date"])
                    if c_date is None:
                        continue
            # Only a row with a date is a line: a heading repeated on a new page or a note under the table says
            # nothing about what a column holds.
            dated = [list(r) + [None] * len(names) for r in rows
                     if len(r) > c_date and parse_date(r[c_date]) is not None]
            # A column of DR and CR is never the amount, though "Debit/Credit" is one of the names for it.
            marked = {i for i, n in enumerate(names) if i != c_date and holds_marks(n, [r[i] for r in dated])}
            c_amt, c_out, c_in = (_col(names, words[w], marked) for w in ("amount", "out", "in"))
            if c_amt is not None and names[c_amt] not in words["amount"]:
                # Found by a word inside its heading only. "Debit Amount" says amount and is one side of the money:
                # taken for the signed amount, it read every payment as money in and dropped every receipt. Two
                # columns that are the two sides settle it.
                pair = _pair(names, words)
                if pair is not None:
                    c_amt, (c_out, c_in) = None, pair
            if c_amt is None and (c_out is None or c_in is None):
                continue
            c_bal = _col(names, words["balance"], marked)
            columns = [c for c in ((c_out, c_in) if c_amt is None else (c_amt,)) + (c_bal,) if c is not None]
            comma, unsettled = money_decimal_comma([r[c] for r in dated[:500] for c in columns])
            if not comma:
                for c in columns:
                    check_grouping([r[c] for r in dated], str(row[c]).strip())
            marks = find_marks(names, dated, [_figure(r[c_amt], comma) for r in dated], c_amt, c_bal,
                               marked) if c_amt is not None else None
            taken = {c for c in (c_date, c_bal, marks.column if marks else None,
                                 *((c_out, c_in) if c_amt is None else (c_amt,))) if c is not None}
            c_desc = _description(names, words, taken)
            lines: list[dict[str, Any]] = []
            unread, unread_rows = 0, []
            last_row = 0                # the last row that is a line or the rest of one
            # One order for the statement, not one per row. Read row by row, 04/07/2026 was the 4th of July and
            # the 04/19/2026 under it the 19th of April: two calendars in one file, and every line dated on or
            # before the 12th of a month-first statement landed in the wrong month.
            order = date_order([r[c_date] for r in rows if len(r) > c_date], country)
            for n, raw in enumerate(rows, start=hi + 2):
                raw = list(raw) + [None] * len(names)
                d = None
                if raw[c_date] not in (None, ""):
                    # A date that cannot be read in the statement's order (19/07 in a month-first file) has only
                    # one reading, and gets it.
                    d = (parse_date(raw[c_date], order["order"]) if order else None) or parse_date(raw[c_date])
                if isinstance(d, date) and d.year < 1800:
                    # 1447-05-03 is a Hijri date, which the general reader is happy to read as the year 1447. A
                    # month is reconciled and closed in this calendar, so the line is left out, and counted, rather
                    # than dated eight hundred years ago.
                    d = None
                if c_amt is not None:
                    money = [raw[c_amt]]
                    figure = amount = _figure(raw[c_amt], comma)
                    if marks and figure:
                        amount = marks.amount(figure, raw[marks.column])
                else:
                    money = [raw[c_out], raw[c_in]]
                    out_v, in_v = _figure(raw[c_out], comma) or 0.0, _figure(raw[c_in], comma) or 0.0
                    figure = amount = in_v - abs(out_v) if (out_v or in_v) else None
                text = str(raw[c_desc]).strip()[:200] if c_desc is not None and raw[c_desc] not in (None, "") else ""
                bal = _figure(raw[c_bal], comma) if c_bal is not None else None
                if d is None or amount is None or abs(amount) < least:
                    alone = not any(_written(c) for i, c in enumerate(raw) if i != c_desc)
                    if text and alone and lines and last_row == n - 1:
                        lines[-1]["description"] = f"{lines[-1]['description']} {text}".strip()[:200]
                        last_row = n
                        continue
                    why = _unread(d, figure, raw[c_date], money, comma, least)
                    if why is None and not any(_written(c) for c in money) and _balance_moved(bal, lines, least):
                        why = "amount"
                    if d is not None and amount is None and figure is not None and abs(figure) >= least:
                        why, directionless = "direction", True
                    if why and not (d is None and _adds_up_the_lines(raw, money, lines, comma, least)):
                        unread += 1
                        if len(unread_rows) < UNREAD_SHOWN:
                            cell = money[0] if why == "direction" else raw[c_date] if why != "amount" else next(
                                (c for c in money if _written(c) and _figure(c, comma) is None), None)
                            unread_rows.append({"row": n, "reason": why, "cell": _written(cell)[:40],
                                                "date": d.isoformat() if d else None,
                                                "amount": rounded(amount, places) if amount is not None else None,
                                                "description": text})
                    continue
                last_row = n
                lines.append({"id": f"s{n}", "row": n, "date": d.isoformat(), "amount": rounded(amount, places),
                              "description": text,
                              "balance": rounded(bal, places) if bal is not None else None})
                if order and order["by"] == "assumed":
                    # Nothing settled the order, so the reading that was not taken is kept beside the one that
                    # was: what it would change can then be worked out rather than guessed (``turned``).
                    day_first, month_first = date_readings(raw[c_date]) or (None, None)
                    if day_first and month_first and day_first != month_first:
                        lines[-1]["other_date"] = (month_first if order["order"] == "DMY" else day_first).isoformat()
            if not lines:
                continue
            statements.append({
                "sheet": table.name, "header_row": hi + 1, "lines": lines, "closing": closing_of(lines),
                "first_date": min(x["date"] for x in lines), "last_date": max(x["date"] for x in lines),
                "date_order": order, "unread": {"count": unread, "rows": unread_rows},
                "assumed_figure": {"written": unsettled[:40], "read": _figure(unsettled, comma)} if unsettled else None,
            })
            break
        else:
            skipped.append(table.name)
    if statements:
        return statements, skipped
    if directionless:
        raise Invalid("No line of this statement says whether it is money in or money out: the debit and credit marks "
                      "are missing, or say the opposite of the signs of the amounts.", code="not_a_statement")
    raise Invalid("No bank statement table was found: the file needs a date column and either an amount column or "
                  "money-in and money-out columns, under a header row.", code="not_a_statement")


def closing_of(lines: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The balance the statement ends on, when it has a balance column: the last one in the order of its dates."""
    if not any(x["balance"] is not None for x in lines):
        return None
    ascending = lines[0]["date"] <= lines[-1]["date"]
    ordered = lines if ascending else list(reversed(lines))
    last = [x for x in ordered if x["balance"] is not None][-1]
    return {"date": last["date"], "amount": last["balance"]}


def turned(statement: dict[str, Any]) -> dict[str, Any] | None:
    """The statement with its dates read in the other order, or None when that cannot be worked out.

    It can when the order was assumed and each line kept its other reading (``other_date``). A statement read
    before that was kept has the count of dates that read both ways and not the dates themselves."""
    order = statement.get("date_order") or {}
    lines = statement.get("lines") or []
    if order.get("by") != "assumed" or not any("other_date" in ln for ln in lines):
        return None
    again = [{k: v for k, v in ln.items() if k != "other_date"} | {"date": ln.get("other_date") or ln["date"]}
             for ln in lines]
    return statement | {"lines": again, "closing": closing_of(again),
                        "first_date": min(x["date"] for x in again), "last_date": max(x["date"] for x in again)}


def _days(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def _match(stmt: list[dict[str, Any]], book: list[dict[str, Any]],
           places: int) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Pairs under the rule (same amount to the smallest unit, dates at most MATCH_DAYS apart), as many as the rule allows.

    Each statement line, in date order, tries its candidates nearest date first; when the one it wants is taken, the
    line holding it looks for another (an augmenting path). Taking the nearest line greedily could leave a later
    statement line with nothing although a full pairing existed, and report two false exceptions."""
    unit, near_enough = 10 ** places, half_unit(places)
    by_amount: dict[int, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    for n, b in enumerate(book):
        by_amount[round(b["amount"] * unit)].append((n, b))

    def candidates(s: dict[str, Any]) -> list[dict[str, Any]]:
        units = round(s["amount"] * unit)       # one to either side: a bank may write one more decimal
        near = [(_days(b["date"], s["date"]), b["date"], n, b) for c in (units - 1, units, units + 1)
                for n, b in by_amount.get(c, ()) if abs(b["amount"] - s["amount"]) < near_enough]
        return [x[3] for x in sorted(x for x in near if x[0] <= MATCH_DAYS)]

    cands = {s["id"]: candidates(s) for s in stmt}
    owner: dict[str, dict[str, Any]] = {}          # ledger id -> statement line

    def place(start: dict[str, Any]) -> None:
        # depth-first search for an augmenting path, without recursion (many equal amounts make long chains)
        seen: set[str] = set()
        stack = [(start, iter(cands[start["id"]]))]
        via: list[dict[str, Any]] = []             # the ledger line taken at each level of the stack
        while stack:
            s, options = stack[-1]
            for b in options:
                if b["id"] in seen:
                    continue
                seen.add(b["id"])
                if b["id"] not in owner:
                    owner[b["id"]] = s
                    for (level, _), taken in zip(stack[:-1], via, strict=True):
                        owner[taken["id"]] = level
                    return
                via.append(b)
                stack.append((owner[b["id"]], iter(cands[owner[b["id"]]["id"]])))
                break
            else:
                stack.pop()
                if via:
                    via.pop()

    for s in stmt:
        place(s)
    by_id = {b["id"]: b for b in book}
    pairs = [(s, by_id[bid]) for bid, s in owner.items()]
    return sorted(pairs, key=lambda p: (p[0]["date"], p[0]["id"]))


def _said(line: dict[str, Any]) -> tuple[Any, ...]:
    """What a line says, by which it is known again in another import or statement: never its place in the file."""
    entry = str(line.get("entry") or "")
    return (line["date"], round(line["amount"], 3), "" if entry.startswith("row ") else entry,
            line.get("description") or "", line.get("party") or "")


def _group(statement: list[dict[str, Any]], ledger: list[dict[str, Any]], account: dict[str, Any],
           places: int) -> dict[str, Any]:
    """One line of one side and the several of the other that add up to it, as an item of the close. Its key is what
    the lines say, so a group with a line that says something else is another group."""
    one, many = (statement[0], ledger) if len(statement) == 1 else (ledger[0], statement)
    said = [account.get("key"), sorted(map(_said, statement)), sorted(map(_said, ledger))]
    where = ("ledger", "statement") if many is ledger else ("statement", "ledger")
    return {"key": "bank_group:" + sha256(dumps(said).encode()).hexdigest(), "kind": "bank_group",
            "amount": rounded(one["amount"], places), "date": one["date"], "account_key": account.get("key"),
            "statement": statement, "ledger": ledger, "days": max(_days(one["date"], x["date"]) for x in many),
            "title": f"{one['date']} {one['amount']:,.{places}f}: {len(many)} lines in the {where[0]} for one in the {where[1]}"}


def _apply(accepted: Collection[dict[str, Any]], stmt_only: list[dict[str, Any]], ledger_only: list[dict[str, Any]],
           account: dict[str, Any], places: int) -> list[dict[str, Any]]:
    """The accepted groups whose lines are all among those left over, as they were, with the lines of today."""
    left: dict[str, dict[Any, list[dict[str, Any]]]] = {"statement": defaultdict(list), "ledger": defaultdict(list)}
    for side, lines in (("statement", stmt_only), ("ledger", ledger_only)):
        for x in reversed(lines):       # taken from the end: the first of several that say the same goes first
            left[side][_said(x)].append(x)
    out = []
    for g in accepted:
        wanted = {side: Counter(_said(x) for x in g[side]) for side in left}
        if g["account_key"] != account.get("key") or any(len(left[side].get(w, ())) < n for side in left
                                                         for w, n in wanted[side].items()):
            continue
        out.append(_group(*([left[side][w].pop() for w, n in wanted[side].items() for _ in range(n)] for side in left),
                          account, places))
    return out


def propose_groups(rec: dict[str, Any], days: int, places: int = 2) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Among the lines of a reconciliation that are left over: one line that is several on the other side, to the smallest
    unit and within ``days`` of each of them. Returns the groups to propose, and what cannot be proposed.

    A line that was found in two combinations is in no proposal: nothing says which of them is right, so they are
    shown. Nothing here changes the reconciliation; a person accepts a group (``reconcile``, ``accepted``)."""
    sides = {"statement": rec["statement_only"], "ledger": rec["ledger_only"]}

    def moves(side: str) -> list[dict[str, Any]]:
        return [{"at": (side, n), "date": x["date"], "in": max(x["amount"], 0.0), "out": max(-x["amount"], 0.0),
                 "text": x["description"], "entry": _said(x)[2], "party": x.get("party")} for n, x in enumerate(sides[side])]

    found, unfinished = combinations(moves("statement"), moves("ledger"), days, max_parties=GROUP_PARTIES, places=places)
    groups = []
    for pair in found:
        s, b = ([sides[side][n] for side, n in (x["at"] for x in part)] for part in pair)
        if abs(sum(x["amount"] for x in s) - sum(x["amount"] for x in b)) < half_unit(places):     # also with one more decimal
            groups.append(([x["at"] for part in pair for x in part], _group(s, b, rec["account"], places)))
    held = Counter(at for spots, _ in groups for at in spots)
    proposed = [g for spots, g in groups if all(held[at] == 1 for at in spots)]
    # the others by the lines they share, each set once
    root: dict[Any, Any] = {}

    def top(at: Any) -> Any:
        while root.setdefault(at, at) != at:
            at = root[at]
        return at

    for spots, _ in groups:
        for at in spots[1:]:
            root[top(at)] = top(spots[0])
    unclear: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    for spots, g in groups:
        if any(held[at] > 1 for at in spots):
            unclear[top(spots[0])].append({k: g[k] for k in ("amount", "date", "statement", "ledger")})
    shown = sorted(unclear.values(), key=lambda c: (c[0]["date"], -abs(c[0]["amount"])))
    return proposed, {"days": days, "unfinished": unfinished, "unclear_count": len(shown),
                      "unclear": [{"count": len(c), "combinations": c[:UNCLEAR_SHOWN]} for c in shown[:UNCLEAR_SHOWN]]}


def reconcile(statement: dict[str, Any], ledger_lines: list[dict[str, Any]], *, month: str, month_end: str,
              account: dict[str, Any], book_balance: float, closing_balance: float | None,
              accepted: Collection[dict[str, Any]] = (), places: int = 2) -> dict[str, Any]:
    """Match the month's statement lines to the month's ledger lines on the bank account and reconcile. Lines are paired
    first; an accepted group then takes its lines from what is left, if they are all there as they were. Both sides are
    held against each other with ``places`` decimals."""
    stmt = [x for x in statement["lines"] if x["date"][:7] == month]
    # by what the lines say and not by their place in the files, so that the order of either file changes nothing
    book = [{"id": f"l{ln['row']}", "date": ln["date"], "amount": rounded(ln["debit"] - ln["credit"], places),
             "entry": ln["entry"], "description": ln.get("description") or "", "party": ln.get("party")}
            for ln in ledger_lines if ln["date"][:7] == month and abs(ln["debit"] - ln["credit"]) > half_unit(places)]
    book.sort(key=lambda b: (b["date"], b["amount"], str(b["entry"] or ""), b["description"], b["party"] or ""))
    free = {b["id"]: b for b in book}
    matched = []
    for s, best in _match(sorted(stmt, key=lambda x: (x["date"], x["amount"], x["description"] or "")), book, places):
        del free[best["id"]]
        matched.append({"statement": s, "ledger": best})
    matched_ids = {m["statement"]["id"] for m in matched}
    stmt_only = [s for s in stmt if s["id"] not in matched_ids]
    ledger_only = sorted(free.values(), key=lambda b: b["date"])
    groups = _apply(accepted, stmt_only, ledger_only, account, places)
    used = {x["id"] for g in groups for side in ("statement", "ledger") for x in g[side]}
    stmt_only, ledger_only = ([x for x in lines if x["id"] not in used] for lines in (stmt_only, ledger_only))
    for b in ledger_only:
        b["age_days"] = _days(b["date"], month_end)
    closing = closing_balance
    if closing is None and statement.get("closing") and statement["closing"]["date"][:7] == month:
        closing = statement["closing"]["amount"]
    out: dict[str, Any] = {
        "account": account, "statement_lines": len(stmt), "ledger_lines": len(book),
        "matched": len(matched) + sum(len(g["statement"]) for g in groups), "accepted_groups": groups,
        "unread": (statement.get("unread") or {}).get("count", 0),      # rows of the file, whatever their month
        "matched_pairs": matched[:500], "statement_only": stmt_only, "ledger_only": ledger_only,
        "statement_in": rounded(sum(s["amount"] for s in stmt if s["amount"] > 0), places),
        "statement_out": rounded(-sum(s["amount"] for s in stmt if s["amount"] < 0), places),
        "book_balance": rounded(book_balance, places),
        "closing_balance": rounded(closing, places) if closing is not None else None,
        "ledger_only_total": rounded(sum(b["amount"] for b in ledger_only), places),
        "statement_only_total": rounded(sum(s["amount"] for s in stmt_only), places),
    }
    if closing is not None:
        adjusted_bank = closing + out["ledger_only_total"]
        adjusted_book = book_balance + out["statement_only_total"]
        out["adjusted_bank"] = rounded(adjusted_bank, places)
        out["adjusted_book"] = rounded(adjusted_book, places)
        out["difference"] = rounded(adjusted_bank - adjusted_book, places)
    else:
        out["difference"] = None
    return out


def statement_proposals(rec: dict[str, Any], accts: Any, month_end: str,
                        places: int = 2) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Entries for bank charges and interest that are on the statement only, and review items for the rest."""
    account = rec["account"]
    bank_line = {"account_code": account["code"], "account": account["name"], "account_class": "Bank"}
    fee_acc = accts.find(BANK_CHARGE_ACCOUNT, classes={"Expense", "Other expense"})
    int_acc = accts.find(INTEREST_INCOME_ACCOUNT, classes={"Income", "Other income"})
    entries, review = [], []
    for s in rec["statement_only"]:
        text = norm(s["description"])
        amt = rounded(abs(s["amount"]), places)
        evidence = [{"date": s["date"], "entry": f"statement row {s['row']}", "description": s["description"],
                     "debit": 0.0, "credit": 0.0, "amount": s["amount"]}]
        if s["amount"] < 0 and FEE.search(text):
            acc = fee_acc or {"code": None, "name": "Bank charges", "class": "Expense"}
            entries.append({"key": f"bank_fee:{s['date']}:{s['amount']}:{norm(s['description'])[:40]}",
                            "kind": "bank_fee", "amount": amt, "date": s["date"], "description": s["description"],
                            "title": f"Bank charge {s['date']}: {s['description'] or 'no description'}",
                            "reason": f"On the bank statement ({s['date']}, {s['amount']:,.{places}f}) and not in the ledger.",
                            "method": "The statement line, charged to bank charges.",
                            "lines": [{"account_code": acc["code"], "account": acc["name"], "account_class": acc["class"],
                                       "debit": amt, "credit": 0.0}, {**bank_line, "debit": 0.0, "credit": amt}],
                            "warning": None if fee_acc else "“Bank charges” is not in this ledger's chart of accounts; "
                                                            "choose the account you use before importing the journal.",
                            "evidence": evidence})
        elif s["amount"] > 0 and INTEREST.search(text):
            acc = int_acc or {"code": None, "name": "Interest income", "class": "Other income"}
            entries.append({"key": f"bank_interest:{s['date']}:{s['amount']}:{norm(s['description'])[:40]}",
                            "kind": "bank_interest", "amount": amt, "date": s["date"], "description": s["description"],
                            "title": f"Interest received {s['date']}: {s['description'] or 'no description'}",
                            "reason": f"On the bank statement ({s['date']}, {s['amount']:,.{places}f}) and not in the ledger.",
                            "method": "The statement line, credited to interest income.",
                            "lines": [{**bank_line, "debit": amt, "credit": 0.0},
                                      {"account_code": acc["code"], "account": acc["name"], "account_class": acc["class"],
                                       "debit": 0.0, "credit": amt}],
                            "warning": None if int_acc else "“Interest income” is not in this ledger's chart of "
                                                            "accounts; choose the account you use before importing.",
                            "evidence": evidence})
        else:
            review.append({"key": f"bank_unknown:{s['date']}:{s['amount']}:{norm(s['description'])[:40]}",
                           "kind": "bank_unknown", "amount": s["amount"], "date": s["date"], "description": s["description"],
                           "title": f"On the statement, not in the ledger: {s['date']} {s['description'] or ''} "
                                    f"{s['amount']:,.{places}f}".replace("  ", " "),
                           "reason": ("Money in that nobody recorded: find the invoice it pays, or record it."
                                      if s["amount"] > 0 else
                                      "Money out that nobody recorded: find the bill or the transfer, or record it."),
                           "evidence": evidence})
    return entries, review
