"""The months a cost paid once covers: read from the words of a ledger line, and the cost shared over them.

Only two dates with a word or a dash between them are a period (*1 Jan 2026 to 31 Dec 2026*, *01/01/2026-31/12/2026*,
*Jan-Dec 2026*). One date, a number, a year alone or "12 months" is not, and dates that can be read day first and month
first give both readings, so that the caller asks instead of choosing. The words are matched and nothing else is done
with them: no model reads them.
"""

from __future__ import annotations

import calendar
import re
from datetime import date
from fractions import Fraction
from functools import lru_cache

from ..costcentres.rules import norm
from ..data.importer import date_readings, parse_date

MAX_YEARS = 10
_MONTHS = {norm(w): n for n, words in enumerate((
    "january jan enero ene janvier janv يناير", "february feb febrero fevrier fevr fev فبراير",
    "march mar marzo mars مارس", "april apr abril abr avril avr أبريل", "may mayo mai مايو",
    "june jun junio juin يونيو يونيه", "july jul julio juillet juil يوليو يوليه", "august aug agosto ago aout أغسطس",
    "september sept sep septiembre setiembre septembre سبتمبر", "october oct octubre octobre أكتوبر",
    "november nov noviembre novembre نوفمبر", "december dec diciembre dic decembre ديسمبر"), 1) for w in words.split()}
_M = "(?:" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\b\.?"
_D = r"\d{1,2}(?:st|nd|rd|th|er|o)?\b"
_S = r"(?:\s{1,3}(?:de|del|of)\s{1,3}|[\s,-]{1,3})"
_Y = rf"(?:{_S}\d{{4}}\b)?"
_DAY = rf"(?:\d{{1,4}}[/.-]\d{{1,2}}[/.-]\d{{1,4}}|{_D}{_S}{_M}{_Y}|{_M}{_S}{_D}{_Y}|{_M}{_Y})"
_TO = (r"(?:\s{1,3}(?:to|until|till|through|thru|a|al|hasta|hasta el|au|jusqu['’]au|الي|حتي)\s{1,3}"
       r"|\s{0,3}[-–—/]\s{0,3})")
_RANGE = re.compile(rf"(?<![\w/.#-])({_DAY}){_TO}({_DAY})(?![\w/-])")

# Words that say a cost was paid ahead without saying for which months: enough to ask, never enough to assume.
_AHEAD = re.compile(r"\b(?:prepaid|prepayment|in advance|por anticipado|por adelantado|d['’]avance|par avance|مقدما)\b"
                    r"|\b(?:[2-9]|[1-9]\d) ?(?:months|meses|mois|اشهر|شهور|شهرا|شهر)\b")
_YEARLY = re.compile(r"\b(?:annual|yearly|anual|annuel|annuelle|(?:ال)?سنوي|(?:ال)?سنويه)\b")
_PAID_YEARLY = re.compile(r"\b(?:insurance|premium|licen[cs]e|subscription|rent|maintenance|hosting|seguro|licencia|"
                          r"suscripcion|alquiler|mantenimiento|assurance|abonnement|loyer|"
                          r"(?:ال)?(?:تامين|رخصه|ترخيص|اشتراك|ايجار|صيانه))\b")

Day = tuple[int | None, int, int | None]    # year, month, day as they are written


def _fold(text: str) -> tuple[str, list[int]]:
    """The text as ``norm`` writes it, with the place in the original of every letter, to quote the line as it is."""
    out, at = [], []
    for i, ch in enumerate(text):
        for f in " " if ch.isspace() else norm(ch):
            out.append(f)
            at.append(i)
    return "".join(out), at


def _readings(written: str) -> tuple[Day | None, Day | None]:
    """One end of a period, read day first and read month first (the same twice when there is one way to read it)."""
    word = re.search(_M, written)
    if word:
        numbers = re.findall(r"\d+", written)
        year = next((int(n) for n in numbers if len(n) == 4), None)
        day = next((int(n) for n in numbers if len(n) < 3), None)
        one = (year, _MONTHS[word.group().rstrip(".")], day)
        return one, one
    both = date_readings(written) or (parse_date(written),) * 2
    first, second = ((d.year, d.month, d.day) if d else None for d in both)
    return first, second


def _span(a: Day | None, b: Day | None) -> tuple[date, date] | None:
    if a is None or b is None or b[0] is None:
        return None
    try:
        end = date(b[0], b[1], b[2] or calendar.monthrange(b[0], b[1])[1])
        # "16 March to 15 March 2027": the year is written once, at the end
        start = date(a[0] or b[0] - ((a[1], a[2] or 1) > (end.month, end.day)), a[1], a[2] or 1)
    except ValueError:
        return None
    ok = 2000 <= start.year and end.year <= 2100 and start <= end and end.year - start.year <= MAX_YEARS
    return (start, end) if ok else None


def read_period(text: str | None) -> tuple[set[tuple[date, date]], str]:
    """Every period the text can be read as, and the words the first was read from. One reading is an answer; none or
    several are a question."""
    text = str(text or "")[:500]
    folded, at = _fold(text)
    spans: set[tuple[date, date]] = set()
    words = ""
    for m in _RANGE.finditer(folded):
        found = {_span(a, b) for a, b in zip(_readings(m[1]), _readings(m[2]), strict=True)} - {None}
        if found and not words:
            words = text[at[m.start()]:at[m.end() - 1] + 1]
        spans |= {s for s in found if s}
    return spans, words


def paid_ahead(text: str | None) -> bool:
    t = norm(text)
    return bool(_AHEAD.search(t) or (_YEARLY.search(t) and _PAID_YEARLY.search(t)))


def longer_than_a_month(start: date, end: date) -> bool:
    y, m = (start.year + 1, 1) if start.month == 12 else (start.year, start.month + 1)
    return end >= date(y, m, min(start.day, calendar.monthrange(y, m)[1]))


@lru_cache(maxsize=4096)
def _shares(start: date, end: date) -> tuple[tuple[str, int, int], ...]:
    """Each calendar month of a period with its part of the whole, as a numerator and a denominator. Many assets have
    the same months, and exact fractions are slow to work out for each of them."""
    weights: dict[str, Fraction] = {}
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        days = calendar.monthrange(y, m)[1]
        a = start.day if (y, m) == (start.year, start.month) else 1
        b = end.day if (y, m) == (end.year, end.month) else days
        weights[f"{y:04d}-{m:02d}"] = Fraction(b - a + 1, days)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    total = sum(weights.values())
    return tuple((month, *(w / total).as_integer_ratio()) for month, w in weights.items())


def spread(amount: int, start: date, end: date) -> dict[str, int]:
    """An amount in the currency's smallest unit over the calendar months of a period. A whole month counts as one, and
    a month covered in part as its days out of the days it has, so that 16 March to 15 March is twelve months. Each
    share is rounded to that unit and the last month takes what is left."""
    out, left = {}, amount
    for month, part, whole in _shares(start, end):
        out[month] = min(left, (2 * amount * part + whole) // (2 * whole))      # half a unit goes up
        left -= out[month]
    out[month] += left
    return out
