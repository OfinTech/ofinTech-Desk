"""Bank statements in SWIFT MT940 (Customer Statement Message, text).

A statement is one message or several, one for each page. A message is a list of fields, each starting on a line of
its own with ``:tag:`` and going on over the lines that do not. Field numbers and rules are those of SWIFT's
Category 9 Message Reference Guide; the envelope a bank may leave around the text (``{1:...}{2:...}{4:`` and
``-}{5:...}``) is not needed and not read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from ..errors import Invalid
from .bankfile import Line, Part, describe, statement

_UTF16 = (b"\xff\xfe", b"\xfe\xff")
_KNOWN = re.compile(r"^(?:\{.*\{4:)?:20:.*?^:25P?:", re.M | re.S)
_TAG = re.compile(r":(\d{2}[A-Z]?|NS):")
#: 1!a6!n3!a15d: C or D, the date, the currency, the amount with its decimal comma
_BALANCE = re.compile(r"([CD])(\d{6})([A-Z]{3})(\d{1,15},\d*)")
#: 6!n[4!n]2a[1!a]15d1!a3!c16x: value date, entry date, mark, funds code, amount, type, references. "RC" and "RD" are
#: tried first, so that the C and the D in them are not taken for the mark.
_LINE = re.compile(r"(\d{6})(\d{4})?(RC|RD|C|D)[A-Z]?(\d{1,15},\d*)(?:[A-Z][A-Z0-9]{3}(.*))?")
#: Money out: a debit, and the reversal of a credit.
_OUT = {"D", "RC"}
#: Field 86 in numbered parts: a code of three digits, a separator and the number of the part ("166?00...?20...").
_NUMBERED = re.compile(r"(?:\d{3})?([?~^<])\d\d")
_KEYWORD = re.compile(r"([A-Z]{2,4})\+")
WIDTH_86, WIDTH_PART = 65, 27
#: Far more than a bank sends: field 86 has six lines of 65, and an entry with all its text eight.
MAX_LINES, MAX_TEXT = 1_000_000, 4_000


@dataclass
class _Page:
    account: str = ""
    opening: re.Match[str] | None = None
    closing: re.Match[str] | None = None
    first: bool = True
    last: bool = True
    entries: list[tuple[list[str], list[str]]] = field(default_factory=list)       # the lines of :61: and its :86:


def _damaged() -> Invalid:
    return Invalid("This MT940 file is damaged or was cut short: a statement in it has no account, opening balance or "
                   "closing balance. Download it from the bank again.", code="unreadable_file")


def _decode(data: bytes) -> str:
    if data.startswith(_UTF16):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def is_mt940(data: bytes, filename: str) -> bool:
    """By what the file holds, because banks save it under many names, often .txt; by its name only so that a file
    called .sta or .mt940 that is something else is told so."""
    head = re.sub(r"\r\n?", "\n", _decode(data[:4096] if not data.startswith(_UTF16) else data[:8192]))
    return bool(_KNOWN.search(head)) or filename.lower().endswith((".sta", ".mt940", ".940"))


def _fields(text: str) -> list[tuple[str, list[str]]]:
    """Every field with its lines, in order. A field ends where the next one starts."""
    found: list[tuple[str, list[str]]] = []
    if text.count("\n") + text.count("\r") > 2 * MAX_LINES:
        raise Invalid("This MT940 file is too large to be read as one statement.", code="unreadable_file")
    for line in re.split(r"[\r\n]+", re.sub(r"[\x00-\x08\x0e-\x1f]", "", text)):
        if line.startswith("{"):                   # the envelope; the text may start on the same line
            line = line.partition("{4:")[2]
        tag = _TAG.match(line)
        if tag:
            found.append((tag[1], [line[tag.end():]]))
        elif found and line:
            found[-1][1].append(line)
    return found


def _pages(fields: list[tuple[str, list[str]]]) -> list[_Page]:
    pages: list[_Page] = []
    before = ""
    for tag, lines in fields:
        if tag == "20":
            pages.append(_Page())
        elif not pages:
            raise _damaged()
        page = pages[-1]
        if tag in ("25", "25P"):
            page.account = lines[0].strip()
        elif tag in ("60F", "60M", "62F", "62M"):
            opens = tag[0:2] == "60"
            read = _BALANCE.fullmatch(lines[0].strip())
            if read is None or _date(read[2]) is None:
                raise Invalid(f"The {'opening' if opens else 'closing'} balance (:{tag}:) in this MT940 file could "
                              f"not be read: “{lines[0].strip()[:40]}”.", code="unreadable_file")
            if page.opening if opens else page.closing:
                raise _damaged()
            if opens:
                page.opening, page.first = read, tag == "60F"
            else:
                page.closing, page.last = read, tag == "62F"
        elif tag == "61":
            if page.opening is None or page.closing:
                raise _damaged()
            page.entries.append((lines, []))
        elif tag == "86" and before == "61":       # after the closing balance it is about the statement as a whole
            page.entries[-1][1].extend(lines)
        before = tag
    if any(not p.account or p.opening is None or p.closing is None for p in pages):
        raise _damaged()
    return pages


def _date(text: str) -> date | None:
    try:
        return date(2000 + int(text[:2]), int(text[2:4]), int(text[4:6]))
    except ValueError:
        return None


def _entry_date(text: str, value: date, start: date, end: date) -> date | None:
    """The day an entry was booked, which is written without its year. It is the year that puts the day inside the
    statement, or nearest to it: 0102 on a statement of 31 December to 4 January is in the new year, whatever the
    year of the value date. When two years do, the one nearer to the value date."""
    start, end = min(start, end), max(start, end)
    best = None
    for year in range(start.year - 1, end.year + 2):
        try:
            day = date(year, int(text[:2]), int(text[2:]))
        except ValueError:                         # 29 February, in most years
            continue
        away = max((start - day).days, (day - end).days, 0)
        if away <= 183 and (best is None or (away, abs((day - value).days)) < best[0]):
            best = ((away, abs((day - value).days)), day)
    return best[1] if best else None


def _money(text: str) -> Decimal:
    return Decimal(text.replace(",", "."))


def _join(pieces: list[tuple[str, bool]]) -> str:
    """Pieces of one text, each with whether its line was full: a full one was cut there and goes on in the next, a
    shorter one ended."""
    return "".join(text if full else text.rstrip() + " " for text, full in pieces).strip()


def _about(lines: list[str]) -> str:
    """The description in field 86. In numbered parts, 32 and 33 are the other party, 20 to 29 and 60 to 63 the
    remittance text and 00 what kind of booking it is; free text is given as the bank wrote it."""
    lines = [x[:MAX_TEXT] for x in lines[:MAX_TEXT // WIDTH_86]]
    numbered = _NUMBERED.match(lines[0]) if lines else None
    if not numbered:
        return describe("", _join([(x, len(x) >= WIDTH_86) for x in lines]))
    mark = re.escape(numbered[1])
    split = re.split(f"{mark}(\\d\\d)", "".join(lines))
    parts = list(zip(split[1::2], split[2::2]))
    remittance: dict[str, list[tuple[str, bool]]] = {}
    word = ""
    for number, text in parts:
        if "20" <= number <= "29" or "60" <= number <= "63":
            full = len(text) >= WIDTH_PART
            keyword = _KEYWORD.match(text)         # EREF+, SVWZ+ and others, at the start of a part
            if keyword:
                word, text = keyword[1], text[keyword.end():]
            remittance.setdefault(word, []).append((text, full))
    pieces = remittance.get("SVWZ") or [p for group in remittance.values() for p in group]
    name = _join([(t, len(t) >= WIDTH_PART) for number, t in parts if number in ("32", "33")])
    return describe(name or " ".join(t for number, t in parts if number == "00"), _join(pieces))


def _entry(n: int, lines: list[str], about: list[str], start: date, end: date) -> Line:
    read = _LINE.fullmatch(lines[0].strip())
    if read is None:
        raise Invalid(f"Entry {n} in this MT940 file could not be read: “{lines[0].strip()[:40]}”.",
                      code="unreadable_file")
    value = _date(read[1])
    day = value and (_entry_date(read[2], value, start, end) if read[2] else value)
    if day is None:
        raise Invalid(f"The date of entry {n} in this MT940 file could not be read: “{read[1]}{read[2] or ''}”.",
                      code="unreadable_file")
    reference = (read[5] or "").partition("//")[0].strip()
    text = _about(about) or describe("", " ".join(lines[1:])) or ("" if reference == "NONREF" else reference)
    return Line(n, day, -_money(read[4]) if read[3] in _OUT else _money(read[4]), text)


def read_mt940(data: bytes, places: int = 2) -> dict[str, Any]:
    """What ``read_statement`` returns for a table, read from the file's own fields: each line on the day it was
    booked, and the final booked balance (field 62F) as the closing balance, never the available one (64)."""
    from ..data.importer import MAX_ROWS

    fields = _fields(_decode(data))
    if not any(tag == "20" for tag, _ in fields):
        raise Invalid("This is not an MT940 file.", code="unreadable_file")
    if any(tag == "34F" for tag, _ in fields) and not any(tag.startswith("60") for tag, _ in fields):
        raise Invalid("This file is an interim report (MT942), not a statement. Download the MT940 statement of the "
                      "month.", code="not_a_statement")
    parts, n = [], 0
    for page in _pages(fields):
        opening, closing = page.opening, page.closing
        assert opening and closing                 # _pages lets no page through without them
        if opening[3] != closing[3]:
            raise Invalid(f"A statement in this MT940 file starts in {opening[3]} and ends in {closing[3]}.",
                          code="mixed_currencies")
        start, end = _date(opening[2]), _date(closing[2])
        assert start and end
        part = Part(page.account, opening[3], *((-_money(b[4]) if b[1] == "D" else _money(b[4]))
                                               for b in (opening, closing)), end, starts=page.first, ends=page.last)
        for lines, about in page.entries:
            n += 1
            if n > MAX_ROWS:
                raise Invalid(f"This statement has more than {MAX_ROWS:,} entries.", code="unreadable_file")
            part.lines.append(_entry(n, lines, about, start, end))
        parts.append(part)
    return statement(parts, "MT940", places)
