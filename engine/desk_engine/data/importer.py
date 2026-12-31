"""Excel and CSV import: header detection, type inference (numbers in any common notation,
dates in day-first or month-first order), and an optional wide-to-long unpivot for reports that
put periods in columns."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from ..errors import Invalid
from ..files.limits import check_office_zip

MAX_ROWS = 200_000
MAX_COLS = 200

_NUM_CLEAN = re.compile(r"[\s '’]")
# The codes that may stand in front of an amount: ISO 4217, the ones lately withdrawn, and the short forms people write
# instead. Not any three letters: "INV-1001" is the number of an invoice and not minus one thousand and one.
_CODES = (
    "AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN BZD CAD CDF "
    "CHF CLF CLP CNH CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ "
    "GYD HKD HNL HRK HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR "
    "LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK "
    "PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SLL SOS SRD SSP STN SVC SYP SZL THB TJS "
    "TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VED VES VND VUV WST XAF XCD XCG XOF XPF YER ZAR ZMW ZWG ZWL"
    " CFA DHS NIS NTD RMB STG").split()
_CURRENCY = re.compile(rf"^(?:{'|'.join(_CODES)})\s*|\s*[A-Z]{{3}}$|[$€£¥₹₩₺₪₦₱฿₫₴₸₽﷼]|R\$|CHF|kr\.?|zł|Rp\.?|RM|S\$|A\$|C\$")
_EU_NUMBER = re.compile(r"^-?\d{1,3}(\.\d{3})+(,\d+)?$|^-?\d+,\d+$")
_US_NUMBER = re.compile(r"^-?\d{1,3}(,\d{3})+(\.\d+)?$|^-?\d+\.\d+$")
# Lakh and crore grouping, as India, Pakistan, Nepal and Bangladesh write it: three digits, then pairs. "1,23,456.00"
# is 123,456.00. Two commas or more, so the comma groups and the point is the decimal mark.
_LAKH_NUMBER = re.compile(r"^-?\d{1,2}(,\d{2})+,\d{3}(\.\d+)?$")
# Grouped in thousands and never in lakh, which would write 1,23,456 and 12,34,567. "12,500" is the same in both.
_THOUSANDS_ONLY = re.compile(r"^-?(\d{3},\d{3}|\d{1,3}(,\d{3}){2,})(\.\d+)?$")
# One mark before exactly three digits: "12,500" is twelve thousand five hundred or twelve and a half.
_LONE_MARK = re.compile(r"^-?[1-9]\d{0,2}[.,]\d{3}$")
# Three decimals after a point, and no other way to read it: a nought groups nothing, and a comma did the grouping.
_THREE_AFTER_POINT = re.compile(r"^-?0\.\d{3}$|^-?\d{1,3}(,\d{3})+\.\d{3}$")
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_MONTH_HEADER = re.compile(r"^(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*[\s\-/']*(\d{2,4})?$", re.I)


# Arabic-Indic digits and the separators printed with them. A Gulf bank writes ١٢٣٤٫٥٠, and `parse_date` has
# always read ١٧/١٠/٢٠٢٦ -- so a statement in these digits kept its dates and lost every amount, which is the
# worst shape a defect can take: the rows vanish and the file still looks like it was read.
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_ARABIC_MARKS = {"\u066b": ".", "\u066c": ",", "\u060c": ",", "\u066a": "%"}
# The side written as a word instead of a sign, on either hand of the figure: a statement prints "3,967.74 DR",
# and a right-to-left page gives it back as "DR 3,967.74".
_SIDE = re.compile(r"^(?P<side>CR|DR|C/R|D/R)\.?\s*(?P<num>[-(]?[\d.,\s]+\)?)$"
                   r"|^(?P<num2>[-(]?[\d.,\s]+\)?)\s*(?P<side2>CR|DR|C/R|D/R)\.?$", re.I)
# The sign after the figure, with or without a space: "1,234.50-" and "2,383.31 -" are the same statement.
_TRAIL_SIGN = re.compile(r"^(?P<num>[\d\s.,]*\d)\s*(?P<sign>[-+])$")


def _arabic_digits(s: str) -> str:
    if s.isascii():
        return s
    s = s.translate(_ARABIC_DIGITS)
    for mark, plain in _ARABIC_MARKS.items():
        s = s.replace(mark, plain)
    return s


def parse_number(value: Any, decimal_comma: bool = False) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = _arabic_digits(str(value).strip())
    if not s or s in {"-", "–", "—"}:
        return None
    negative = False
    side = _SIDE.match(s)
    if side:                       # read only where what is left is a figure, so an account called "Q1 DR" stays text
        s = (side.group("num") or side.group("num2") or "").strip()
        if (side.group("side") or side.group("side2") or "").upper().startswith("D"):
            negative = True
    bare = _CURRENCY.sub("", s).strip()        # "$(1,234.50)" and "(500) SAR": the currency outside the brackets
    if bare.startswith("(") and bare.endswith(")"):
        negative, s = True, bare[1:-1]
    trailing = _TRAIL_SIGN.match(s)
    if trailing:                   # the sign written after the figure, which some ledgers and many banks do
        negative, s = trailing.group("sign") == "-", trailing.group("num")
    elif s.startswith("+"):
        s = s[1:]
    s = _CURRENCY.sub("", s).strip()
    percent = s.endswith("%")
    if percent:
        s = s[:-1]
    s = _NUM_CLEAN.sub("", s)
    if s.startswith("-"):
        negative, s = not negative, s[1:]
    if decimal_comma:
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        number = float(s)
    except ValueError:
        return None
    if percent:
        number /= 100
    return -number if negative else number


def parse_date(value: Any, order: str = "auto") -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    if not s:
        return None
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T].*)?$", s)
    if m:
        return _safe_date(int(m[1]), int(m[2]), int(m[3]))
    # A four-digit year first, with slashes or dots. Unambiguous, and printed by banks on three continents.
    # Bounded, because a year outside it is another calendar: 1447/05/03 is a Hijri date, and reading it as the
    # year 1447 puts a wrong date on a real amount.
    m = re.match(r"^(\d{4})[/.](\d{1,2})[/.](\d{1,2})$", s)
    if m and 1900 <= int(m[1]) <= 2200:
        return _safe_date(int(m[1]), int(m[2]), int(m[3]))
    # A named-month date that came back out of a right-to-left page with its parts turned round: "01-Jan-2025"
    # arrives as "Jan-2025-01". A month name and a four-digit year leave nothing to guess, and refusing it loses
    # every line of the statement rather than one field of it.
    m = re.match(r"^([A-Za-z]{3,9})[\s\-](\d{4})[\s\-,]+(\d{1,2})$", s)
    if m and m[1][:3].lower() in _MONTHS:
        return _safe_date(int(m[2]), _MONTHS[m[1][:3].lower()], int(m[3]))
    m = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})$", s)
    if m:
        a, b, y = int(m[1]), int(m[2]), int(m[3])
        y = y + 2000 if y < 100 else y
        if order == "MDY" or (order == "auto" and b > 12 >= a):
            return _safe_date(y, a, b)
        return _safe_date(y, b, a)
    m = re.match(r"^(\d{1,2})[\s\-]([A-Za-z]{3,9})[\s\-,]+(\d{2,4})$", s)
    if m and m[2][:3].lower() in _MONTHS:
        y = int(m[3])
        return _safe_date(y + 2000 if y < 100 else y, _MONTHS[m[2][:3].lower()], int(m[1]))
    m = re.match(r"^([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})$", s)
    if m and m[1][:3].lower() in _MONTHS:
        return _safe_date(int(m[3]), _MONTHS[m[1][:3].lower()], int(m[2]))
    m = _MONTH_HEADER.match(s)
    if m and m[2]:
        y = int(m[2])
        return _safe_date(y + 2000 if y < 100 else y, _MONTHS[m[1][:3].lower()], 1)
    return None


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


_NUMERIC_DATE = re.compile(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})$")


def date_readings(value: Any) -> tuple[date | None, date | None] | None:
    """A date written as three numbers (04/07/2026), read day first and read month first; None when the value is
    not written that way.

    A reading is None when it is no day of the calendar. That is what makes a date evidence of an order: 19/07/2026
    is a day read day first and none read month first. Two numbers alone are not enough: 31/04/2026 has a 31 and a
    4 in it, and is no day in either order (April has thirty), so it says nothing about the file it is in."""
    m = _NUMERIC_DATE.match(value.strip()) if isinstance(value, str) else None
    if not m:
        return None
    a, b, y = int(m[1]), int(m[2]), int(m[3])
    y = y + 2000 if y < 100 else y
    return _safe_date(y, b, a), _safe_date(y, a, b)


@dataclass
class Column:
    key: str
    name: str
    type: str  # number | date | text

    def to_dict(self) -> dict[str, str]:
        return {"key": self.key, "name": self.name, "type": self.type}


@dataclass
class Table:
    name: str
    raw: list[list[Any]]
    header_row: int = 0
    columns: list[Column] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    delimiter: str = ""   # what separates the fields of a text file; "" for a workbook
    # The first number that reads two ways when the file does not settle which: as it is written, and as it was read.
    assumed: tuple[str, float] | None = None
    # How the file was read, for what is read later: period headings, and figures in a column of text.
    decimal_comma: bool = False
    date_order: str = "auto"


# --- reading -----------------------------------------------------------------------------------


def read_workbook(data: bytes, filename: str, *, include_empty: bool = False) -> list[Table]:
    lower = filename.lower()
    if lower.endswith((".csv", ".txt", ".tsv")):
        raw, delimiter = _read_csv(data)
        return [Table(name=filename.rsplit(".", 1)[0], raw=raw, delimiter=delimiter)]
    if lower.endswith((".xlsx", ".xlsm")):
        return _read_xlsx(data, include_empty=include_empty)
    if lower.endswith(".xls"):
        return _read_xls(data, include_empty=include_empty)
    raise Invalid("Upload an .xlsx, .xlsm, .xls or .csv file.", code="unsupported_file")


def _read_csv(data: bytes) -> tuple[list[list[Any]], str]:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:20000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = []
    # The sniffer says a quote inside a quoted field is written twice ("") only when its sample happens to hold
    # one. A file whose first such field came later was read the other way: the field cut at the quote, and every
    # column after it moved one to the right on that row. Doubling is how spreadsheets and accounting systems write
    # a quote (RFC 4180) and the sniffer never finds an escape character to read it any other way, so a doubled
    # quote is read as one quote whatever the sample held.
    for i, row in enumerate(csv.reader(io.StringIO(text), dialect, doublequote=True)):
        if i > MAX_ROWS:
            break
        rows.append(row[:MAX_COLS])
    return rows, dialect.delimiter


def _read_xlsx(data: bytes, *, include_empty: bool = False) -> list[Table]:
    from openpyxl import load_workbook

    check_office_zip(data, what="workbook")
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl raises many types for damaged files
        raise Invalid("This file could not be read as an Excel workbook.", code="unreadable_file") from exc
    tables: list[Table] = []
    for ws in wb.worksheets:
        raw = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i > MAX_ROWS:
                break
            raw.append(list(row[:MAX_COLS]))
        _add_sheet(tables, ws.title, raw, include_empty=include_empty)
    wb.close()
    if not any(table.raw for table in tables):
        raise Invalid("The workbook has no data.", code="empty_file")
    return tables


def _read_xls(data: bytes, *, include_empty: bool = False) -> list[Table]:
    from .xls import read_sheets

    tables: list[Table] = []
    for name, raw in read_sheets(data, MAX_COLS):       # a sheet of an .xls has at most 65,536 rows
        _add_sheet(tables, name, raw, include_empty=include_empty)
    if not any(table.raw for table in tables):
        raise Invalid("The workbook has no data.", code="empty_file")
    return tables


def _add_sheet(tables: list[Table], name: str, raw: list[list[Any]], *, include_empty: bool = False) -> None:
    while raw and all(v in (None, "") for v in raw[-1]):
        raw.pop()
    if raw or include_empty:
        tables.append(Table(name=name, raw=raw))


# --- shaping -----------------------------------------------------------------------------------


def detect_header_row(raw: list[list[Any]]) -> int:
    best, best_score = 0, -1.0
    for i, row in enumerate(raw[:25]):
        cells = [c for c in row if c not in (None, "")]
        if len(cells) < 2:
            continue
        texts = sum(1 for c in cells if isinstance(c, str) and parse_number(c) is None)
        score = texts / max(len(row), 1) + len(cells) / 100
        if texts >= max(2, len(cells) * 0.6) and score > best_score:
            best, best_score = i, score
    return best


def _unique_names(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for i, n in enumerate(names):
        base = (n or f"Column {i + 1}").strip()[:80] or f"Column {i + 1}"
        key = base.lower()
        if key in seen:
            seen[key] += 1
            base = f"{base} ({seen[key]})"
        else:
            seen[key] = 1
        out.append(base)
    return out


def infer_type(values: list[Any], decimal_comma: bool, date_order: str) -> str:
    present = [v for v in values if v not in (None, "")]
    if not present:
        return "text"
    sample = present[:2000]
    dates = sum(1 for v in sample if isinstance(v, (date, datetime)) or
                (isinstance(v, str) and parse_date(v, date_order) is not None))
    if dates >= 0.9 * len(sample):
        return "date"
    nums = sum(1 for v in sample if parse_number(v, decimal_comma) is not None)
    if nums >= 0.9 * len(sample):
        return "number"
    return "text"


def guess_decimal_comma(raw: list[list[Any]], delimiter: str = "", places: int = 2) -> tuple[bool, bool]:
    """Whether the comma is the decimal mark of a file, and whether the file settles it. It does not when nothing in it
    shows the mark, or when the figures that read both ways outvote the ones that show it.

    One answer for the whole file, because "12,500" alone reads both ways. The larger number of figures written one way
    or the other decides: "1,234.50" and "12.5" against "1.234,50" and "12,5". The two that read both ways:

    * "12,500" counts as a decimal comma only when something else says so: another figure with one, points between the
      thousands, or semicolons between the fields, which is what a spreadsheet writes where the comma is the decimal
      mark. Without that the comma separates thousands.
    * "1.000" counts as thousands, unless "0.750" or "1,250.500" shows that the file writes three decimals after a
      point and nothing in it has a decimal comma.

    "1,23,456" (lakh) shows that the comma groups, so neither of the two counts as a decimal comma beside it.

    ``places`` is the decimals of the workspace's currency. With three, "400.253" is how an amount is written: unless a
    figure shows a decimal comma, it counts as a decimal point, with a currency too. Where semicolons make "12,500"
    count as a decimal comma beside a figure with a point, the larger number wins and the file does not settle it.

    A figure with a currency, a side, spaces or a percent sign is asked only when no plain one counts: it may be quoted
    from elsewhere ("USD 10.50" beside "9,20").
    """
    plain, dressed = [0, 0], [0, 0]           # figures that show [a decimal point, a decimal comma]
    lone_commas = lone_points = noughts = three_after_point = lakhs = dressed_points = 0
    for row in raw[:500]:
        for v in row:
            if not isinstance(v, str) or not ("," in v or "." in v or not v.isascii()):
                continue
            s = v.strip()
            figure = _figure_in(s)
            tally = plain if figure == s else dressed
            if _LONE_MARK.match(figure):
                if tally is plain:            # "$3.459" and "12,500 EUR" say no more than they do without the currency
                    lone_commas += "," in figure
                    lone_points += "." in figure
                else:
                    dressed_points += "." in figure
            elif _THREE_AFTER_POINT.match(figure):
                three_after_point += tally is plain
                if tally is plain and "," not in figure:
                    noughts += 1
                else:
                    tally[0] += 1
            elif _EU_NUMBER.match(figure):
                tally[1] += 1
            elif _LAKH_NUMBER.match(figure):
                tally[0] += 1
                lakhs += tally is plain
            elif _US_NUMBER.match(figure):
                tally[0] += 1
    shown = bool(any(plain) or noughts or (lone_commas and delimiter == ";") or (any(dressed) and not lone_points))
    two_ways = lone_commas + lone_points
    thousandths = places == 3 and not (plain[1] or dressed[1])
    if thousandths:
        plain[0] += lone_points + dressed_points
        lone_points = 0
    if three_after_point and not plain[1]:
        plain[0] += noughts
        lone_points = 0
    else:
        lone_points += noughts
    if lakhs and not plain[1]:
        lone_commas = lone_points = 0
    clear = plain if any(plain) else dressed
    outvoted = two_ways > 0 and any(clear) and clear[0] >= clear[1]       # should the comma win below
    contested = thousandths and delimiter == ";" and lone_commas > 0 and plain[0] > 0
    if plain[1] or dressed[1] or lone_points or delimiter == ";":
        plain[1] += lone_points + lone_commas
    point, comma = plain if any(plain) else dressed
    return comma > point, shown and not contested and not (outvoted and comma > point)


def money_decimal_comma(cells: list[Any]) -> tuple[bool, str | None]:
    """Whether the comma is the decimal mark in the money columns of a bank statement, and the first figure that reads
    two ways when none of them shows it: ``guess_decimal_comma``, asked only about the figures that read one way.

    Nobody sees a preview of a statement, so what does not show a decimal comma is read with the point: "12,500" is
    twelve thousand five hundred, and "12.500" is how a bank writes twelve and a half dinars."""
    texts = [c.strip() for c in cells if isinstance(c, str)]
    comma, shown = guess_decimal_comma([[c for c in texts if not _LONE_MARK.match(c)]])
    return comma, None if shown else next(
        (c for c in texts if ("," in c or "." in c) and _LONE_MARK.match(_figure_in(c))), None)


def check_grouping(cells: list[Any], column: str) -> None:
    """Refuse a column that groups its figures in lakh and in thousands: "1,23,456.00" and "1,234,567.00".

    One system writes one of them, so a column with both was put together from two sources or damaged on the way, and
    which of the two is right is not guessed. Asked only of a column whose decimal mark is the point."""
    lakh = thousands = None
    for c in cells:
        if not isinstance(c, str) or ("," not in c and c.isascii()):
            continue
        figure = _figure_in(c.strip())
        if lakh is None and _LAKH_NUMBER.match(figure):
            lakh = c.strip()
        elif thousands is None and _THOUSANDS_ONLY.match(figure):
            thousands = c.strip()
        if lakh and thousands:
            raise Invalid(f"The column “{column}” groups its figures in two ways: “{lakh[:40]}” in lakh and "
                          f"“{thousands[:40]}” in thousands. Check these figures, write the column in one way and "
                          "upload the file again.", code="mixed_grouping")


def _figure_in(s: str) -> str:
    """The digits and marks of a cell that is a number, without its currency, sign, side or spaces; the cell as it is
    when it is not one."""
    if _EU_NUMBER.match(s) or _US_NUMBER.match(s) or _LAKH_NUMBER.match(s) or (parse_number(s) is None and parse_number(s, True) is None):
        return s
    return re.sub(r"[^\d.,]", "", _arabic_digits(s))


def guess_date_order(raw: list[list[Any]]) -> str:
    dmy = mdy = 0
    for row in raw[:500]:
        for v in row:
            # Only a date that is a day of the calendar in one order and not in the other is counted.
            day, month = date_readings(v) or (None, None)
            if day and not month:
                dmy += 1
            elif month and not day:
                mdy += 1
    return "MDY" if mdy > dmy else "DMY"


def shape(table: Table, *, header_row: int | None = None, decimal_comma: bool | None = None,
          date_order: str | None = None, places: int = 2) -> Table:
    raw = table.raw
    hr = detect_header_row(raw) if header_row is None else header_row
    if hr >= len(raw):
        raise Invalid("Header row is beyond the end of the sheet.")
    dc, shown = guess_decimal_comma(raw, table.delimiter, places) if decimal_comma is None else (decimal_comma, True)
    order = guess_date_order(raw) if date_order in (None, "auto") else date_order
    header = raw[hr]
    width = max((len(r) for r in raw[hr:hr + 1000]), default=0)
    names = _unique_names([_header_text(header[i]) if i < len(header) else "" for i in range(width)])
    body = [list(r) + [None] * (width - len(r)) for r in raw[hr + 1:]]
    body = [r for r in body if any(v not in (None, "") for v in r)]
    # drop columns that are entirely empty and unnamed
    keep = [i for i in range(width) if names[i] and (not names[i].startswith("Column ") or
                                                      any(r[i] not in (None, "") for r in body))]
    columns = []
    for out_i, src_i in enumerate(keep):
        values = [r[src_i] for r in body]
        columns.append(Column(f"c{out_i}", names[src_i], infer_type(values, dc, order)))
        if columns[-1].type == "number" and not dc:
            check_grouping(values, names[src_i])
    rows = []
    for r in body:
        rows.append([convert(r[src_i], col.type, dc, order) for src_i, col in zip(keep, columns, strict=True)])
    assumed = None if shown else next(
        ((r[i].strip(), row[k]) for r, row in zip(body[:500], rows, strict=False) for k, i in enumerate(keep)
         if columns[k].type == "number" and isinstance(r[i], str) and ("," in r[i] or "." in r[i])
         and _LONE_MARK.match(_figure_in(r[i].strip()))), None)
    return Table(table.name, raw, hr, columns, rows, table.delimiter, assumed, dc, order)


def _header_text(v: Any) -> str:
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return "" if v is None else str(v).strip()


def convert(v: Any, typ: str, decimal_comma: bool, date_order: str) -> Any:
    if v in (None, ""):
        return None
    if typ == "number":
        return parse_number(v, decimal_comma)
    if typ == "date":
        parsed = parse_date(v, date_order)
        return parsed.isoformat() if parsed else None
    if isinstance(v, (datetime, date)):
        return v.isoformat()[:10]
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()[:2000]


def period_columns(table: Table) -> list[str]:
    """Column names that look like periods (Jan 2026, 2026-01-31, FY2025, Q1 2026)."""
    out = []
    for c in table.columns:
        n = c.name.strip()
        if parse_date(n) or re.match(r"^(FY\s?\d{2,4}|Q[1-4][\s\-]?\d{2,4}|\d{4}[\s\-]?Q[1-4]|\d{4})$", n, re.I):
            out.append(c.name)
    return out


def unpivot(table: Table, id_columns: list[str], value_name: str = "Amount",
            variable_name: str = "Period") -> Table:
    by_name = {c.name: (i, c) for i, c in enumerate(table.columns)}
    missing = [n for n in id_columns if n not in by_name]
    if missing:
        raise Invalid(f"Unknown columns: {', '.join(missing)}")
    value_cols = [(i, c) for i, c in enumerate(table.columns) if c.name not in id_columns]
    if not value_cols:
        raise Invalid("Choose at least one column to keep and leave the period columns to unpivot.")
    period_dates = {c.name: parse_date(c.name, table.date_order) for _, c in value_cols}
    all_dates = all(period_dates.values())
    cols = [Column(f"c{k}", table.columns[by_name[n][0]].name, table.columns[by_name[n][0]].type)
            for k, n in enumerate(id_columns)]
    cols.append(Column(f"c{len(cols)}", variable_name, "date" if all_dates else "text"))
    cols.append(Column(f"c{len(cols)}", value_name, "number"))
    rows = []
    for r in table.rows:
        ids = [r[by_name[n][0]] for n in id_columns]
        for i, c in value_cols:
            v = r[i]
            if v is None:
                continue
            if not isinstance(v, (int, float)):
                v = parse_number(v, table.decimal_comma)
                if v is None:
                    continue
            period = period_dates[c.name].isoformat() if all_dates else c.name
            rows.append([*ids, period, float(v)])
    return Table(table.name, table.raw, table.header_row, cols, rows, table.delimiter, table.assumed,
                 table.decimal_comma, table.date_order)


def preview(table: Table, limit: int = 20) -> dict[str, Any]:
    return {
        "sheet": table.name,
        "header_row": table.header_row,
        "columns": [c.to_dict() for c in table.columns],
        "rows": table.rows[:limit],
        "row_count": len(table.rows),
        "period_columns": period_columns(table),
        "assumed_figure": {"written": table.assumed[0][:40], "read": table.assumed[1]} if table.assumed else None,
    }
