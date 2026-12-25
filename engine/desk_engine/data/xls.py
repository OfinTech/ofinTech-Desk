"""Excel 97-2003 workbooks (.xls), and those of Excel 5.0 and 95.

xlrd reads the cells. It was written for files a person trusts: a few kilobytes can ask it for gigabytes, or for a loop
that does not end. So the file is taken apart here first, nothing in it is believed, and xlrd is handed a new stream
that holds only the records a table needs (the cells, their texts, the number formats). What those will take in memory
is worked out before anything is built from them, and held to the limit an .xlsx is held to (``files/limits.py``).
Defined names, links to other files, comments, charts and macros are left out and never read.

Whether a number is a date is decided by openpyxl's own rules, so that a workbook gives the same table saved either way.
"""

from __future__ import annotations

import re
import struct
from collections.abc import Iterator
from typing import Any

from ..errors import Invalid
from ..files import limits

OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

# Records, by the names [MS-XLS] gives them.
BOF, EOF, CONTINUE, FILEPASS, BOUNDSHEET, SST, STRING = 0x809, 0x0A, 0x3C, 0x2F, 0x85, 0xFC, 0x207
XF, RSTRING, MULRK = 0xE0, 0xD6, 0xBD
GLOBALS = {0x42, 0x22, 0x41E, XF, SST}                         # code page, 1904 dates, number formats, texts
CELLS = {0x203, 0xFD, 0x204, RSTRING, 0x27E, MULRK, 0x06, 0x206, 0x406, 0x205}
OLD_BOF = (b"\x09\x00", b"\x09\x02", b"\x09\x04")              # Excel 2, 3 and 4: one sheet, another layout
# What xlrd and the table keep for each of these, in bytes. Rounded up from what was measured.
ROW, SLOT, CELL, TEXT, RUN, FORMAT = 300, 24, 48, 80, 160, 4000


_HTML = re.compile(r"<(!doctype html|!--|(html|head|meta|style|body|table|div)\b)")


class _Damaged(Exception):
    pass


class _Quiet:
    """xlrd reports on standard output unless it is given somewhere else to write."""

    def write(self, _text: str) -> None:
        pass


def _too_large() -> Invalid:
    return Invalid("This workbook would need too much memory to open here. Split it into smaller files.",
                   code="document_too_large")


def read_sheets(data: bytes, max_cols: int) -> Iterator[tuple[str, list[list[Any]]]]:
    """The name and the rows of every worksheet, one at a time. Raises Invalid, saying what the file is, when it is
    not a workbook that can be read."""
    if not data.startswith(OLE_SIGNATURE) and data[:2] != b"\x09\x08":
        raise Invalid(_what_it_is(data), code="unsupported_file")
    try:
        yield from _sheets(_only_what_is_read(_workbook_stream(data)), max_cols)
    except Invalid:
        raise
    except Exception as exc:  # xlrd raises many types for damaged files, assertion errors among them
        raise Invalid("This file could not be read as an Excel workbook.", code="unreadable_file") from exc


# --- a file that is not a workbook ---------------------------------------------------------------


def _what_it_is(data: bytes) -> str:
    named = "This file is named .xls but it is "
    save = " Open it in a spreadsheet program and save it as .xlsx."
    if not data.strip():
        return "This file is empty."
    if data[:2] in OLD_BOF:
        return "This workbook was saved by Excel 4 or earlier, which is not supported." + save
    if data.startswith(b"PK"):
        if b"xl/workbook.xml" in data:
            return named + "a newer Excel workbook. Rename it to end in .xlsx and upload it again."
        return named + "a zip archive or another kind of document, not an Excel workbook."
    if data.startswith(b"%PDF"):
        return named + "a PDF."
    wide = data.startswith((b"\xff\xfe", b"\xfe\xff"))
    head = data[:8192].decode("utf-16" if wide else "utf-8-sig", errors="replace").lstrip().lower()
    if head.startswith("<") and "schemas-microsoft-com:office:spreadsheet" in head:
        return named + "an XML spreadsheet (Excel 2003 XML)." + save
    if head.startswith("mime-version:") or _HTML.match(head):
        return named + "a web page (HTML), which some systems export as a spreadsheet." + save
    if "\x00" in head or sum(ch < " " and ch not in "\t\r\n\f" for ch in head):
        return "This file is named .xls but it is not an Excel workbook."
    if wide:
        return named + "plain text." + save
    return named + "plain text, such as a CSV file. Rename it to end in .csv and upload it again."


# --- the container -------------------------------------------------------------------------------


def _workbook_stream(data: bytes) -> bytes:
    """The workbook inside the compound file ([MS-CFB]). Every chain of sectors is followed at most once round."""
    if not data.startswith(OLE_SIGNATURE):
        return data
    if len(data) < 512:
        raise _Damaged("header")
    shift, mini_shift = struct.unpack_from("<HH", data, 30)
    if shift not in (9, 12) or mini_shift != 6:
        raise _Damaged("sector size")
    size, ints = 1 << shift, 1 << (shift - 2)
    first_dir, _, mini_cutoff, first_minifat, _, sid, _ = struct.unpack_from("<iIIiIiI", data, 48)
    count = len(data) // size + 1

    def sector(n: int) -> bytes:
        if not 0 <= n < count:
            raise _Damaged("sector outside the file")
        return data[(n + 1) * size:(n + 2) * size]

    def numbers(raw: bytes) -> list[int]:
        return list(struct.unpack(f"<{len(raw) // 4}i", raw[:len(raw) // 4 * 4]))

    table = list(struct.unpack_from("<109i", data, 76))
    seen: set[int] = set()
    while sid >= 0:
        if sid in seen:
            raise _Damaged("loop")
        seen.add(sid)
        more = numbers(sector(sid))
        if len(more) != ints:
            raise _Damaged("short sector")
        table += more[:-1]
        sid = more[-1]
    table = [n for n in table if n >= 0]
    if len(table) > count or len(set(table)) != len(table):
        raise _Damaged("allocation table")
    fat = [n for at in table for n in numbers(sector(at))]

    def chain(start: int, nexts: list[int]) -> Iterator[int]:
        left = len(nexts)
        while start >= 0:
            if start >= len(nexts) or left == 0:
                raise _Damaged("chain")
            yield start
            start, left = nexts[start], left - 1

    def stream(start: int) -> bytes:
        return b"".join(sector(n) for n in chain(start, fat))

    entries = stream(first_dir)

    def entry(n: int) -> tuple[str, int, int, int, int, int]:
        raw = entries[n * 128:n * 128 + 128]
        if len(raw) < 128:
            raise _Damaged("directory")
        name = raw[:max(struct.unpack_from("<H", raw, 64)[0] - 2, 0)].decode("utf-16-le", errors="replace")
        return (name.lower(), *struct.unpack_from("<iii", raw, 68), *struct.unpack_from("<iI", raw, 116))

    # Only what lies at the top of the file: a workbook embedded in this one has a stream of the same name, further in.
    _, _, _, child, mini_start, _ = entry(0)
    top: dict[str, tuple[int, int]] = {}
    todo, visited = [child], set()
    while todo:
        n = todo.pop()
        if n < 0 or n in visited:
            continue
        visited.add(n)
        name, before, after, _, start, length = entry(n)
        top[name] = (start, length)
        todo += [before, after]
    if "encryptedpackage" in top:
        raise _locked()
    found = top.get("workbook") or top.get("book")
    if found is None:
        raise Invalid("This file is named .xls but it is another kind of file, such as an old Word document or a saved "
                      "e-mail, not an Excel workbook.", code="unsupported_file")
    start, length = found
    if length >= mini_cutoff:
        out = stream(start)
    else:
        minifat, small = numbers(stream(first_minifat)), stream(mini_start)
        out = b"".join(small[n * 64:n * 64 + 64] for n in chain(start, minifat))
    if len(out) < length:
        raise _Damaged("short stream")
    return out[:length]


def _locked() -> Invalid:
    return Invalid("This workbook is encrypted with a password. Open it in a spreadsheet program, remove the password, "
                   "save it and upload it again.", code="encrypted_document")


# --- the records ---------------------------------------------------------------------------------


def _records(stream: bytes, at: int) -> Iterator[tuple[int, int, int]]:
    """Code, first byte of the content and first byte after it, up to the end of the part that starts at ``at``. A
    chart placed on a sheet is a part inside the part, and is passed over."""
    depth = 0
    while True:
        if at + 4 > len(stream):
            raise _Damaged("no end")
        code, length = struct.unpack_from("<HH", stream, at)
        start, at = at + 4, at + 4 + length
        if at > len(stream):
            raise _Damaged("record cut off")
        if depth == 0 and code != BOF:
            raise _Damaged("no beginning")
        depth += (code == BOF) - (code == EOF)
        if depth == 0 or depth == 1 and (code != EOF):
            yield code, start, at
        if depth == 0:
            return


def _only_what_is_read(stream: bytes) -> bytes:
    """A workbook stream with only the globals and cells that make a table, once their size has been found to be
    within the limit."""
    need = 2 * len(stream)                              # this copy, and the texts written in the cells themselves

    def add(size: int) -> None:
        nonlocal need
        need += size
        if need > limits.MAX_OFFICE_UNCOMPRESSED:
            raise _too_large()

    if stream[:2] != b"\x09\x08":
        raise Invalid("This workbook was saved by Excel 4 or earlier, which is not supported. Open it in a spreadsheet "
                      "program and save it as .xlsx.", code="unsupported_file")
    out = bytearray()
    sheets: list[tuple[int, int]] = []                  # where the sheet is, and where its new place is written down
    texts: list[tuple[int, int]] = []
    last = None
    for code, start, end in _records(stream, 0):
        if code == FILEPASS:
            raise _locked()
        if code == CONTINUE and last == SST:
            texts.append((start, end))
        elif code == BOUNDSHEET:
            if end - start < 6:
                raise _Damaged("sheet record")
            if stream[start + 5]:                       # a chart, a macro sheet or a module
                continue
            sheets.append((struct.unpack_from("<I", stream, start)[0], len(out) + 4))
            if len(sheets) > limits.MAX_OFFICE_MEMBERS:
                raise Invalid("This workbook has too many parts to be read here.", code="document_too_large")
        elif code in GLOBALS or code in (BOF, EOF):
            if code == SST:
                if texts:
                    raise _Damaged("two tables of texts")
                texts.append((start, end))
            elif code == XF:
                add(FORMAT)
            last = code
        else:
            last = code
            continue
        out += stream[start - 4:end]
    if texts:
        add(_texts_need(stream, texts))
    walked = 0
    for at, written in sheets:
        struct.pack_into("<I", out, written, len(out))
        add(FORMAT)
        widths: dict[int, int] = {}
        last = None
        for code, start, end in _records(stream, at):
            walked += end - start + 4
            if walked > len(stream):                    # two sheets in one place: small to write, long to read
                raise _Damaged("sheets overlap")
            if code in CELLS:
                if end - start < 6:
                    raise _Damaged("cell record")
                row, col = struct.unpack_from("<HH", stream, start)
                add(CELL)
                if code == MULRK:
                    col = struct.unpack_from("<H", stream, end - 2)[0]
                    add((end - start) // 6 * CELL)
                elif code == RSTRING:
                    add((end - start) // 2 * RUN)
                if col > widths.get(row, -1):
                    widths[row] = col
            elif code not in (BOF, EOF, STRING) and not (code == CONTINUE and last == STRING):
                last = code
                continue
            if code != CONTINUE:
                last = code
            out += stream[start - 4:end]
        if widths:
            rows, cols = max(widths) + 1, max(widths.values()) + 1
            add(rows * (ROW + 8 * cols) + SLOT * (sum(widths.values()) + len(widths)))
    return bytes(out)


def _texts_need(stream: bytes, parts: list[tuple[int, int]]) -> int:
    """What the table of shared texts will take. Walked as xlrd walks it, because a length in it is believed there: one
    below zero sends it back over the same text, as many times as the table says it has texts."""
    part, (at, end) = 0, parts[0]
    if end - at < 8:
        raise _Damaged("texts")
    count = struct.unpack_from("<I", stream, at + 4)[0]
    if count > sum(b - a for a, b in parts) // 3:
        raise _Damaged("more texts than there is room for")
    at, need = at + 8, count * TEXT

    def turn() -> None:
        nonlocal part, at, end
        part += 1
        if part >= len(parts):
            raise _Damaged("texts cut off")
        at, end = parts[part]

    for n in range(count):
        if at + 3 > end:
            raise _Damaged("text")
        chars, options = struct.unpack_from("<HB", stream, at)
        at += 3
        runs = extra = 0
        if options & 8:
            runs = struct.unpack_from("<H", stream, at)[0]
            at += 2
        if options & 4:
            extra = struct.unpack_from("<i", stream, at)[0]
            at += 4
        if extra < 0 or at > end:
            raise _Damaged("text")
        need += 4 * chars + RUN * runs
        while True:
            wide = options & 1
            got = min(chars, max(end - at, 0) >> wide)
            at, chars = at + (got << wide), chars - got
            if not chars:
                break
            turn()                                      # a text that goes on says again how it is written
            if at >= end:
                raise _Damaged("text")
            options, at = stream[at], at + 1
        skip = 4 * runs + extra
        while at + skip >= end and n < count - 1:
            skip -= end - at
            turn()
        at += skip
    return need


# --- the cells -----------------------------------------------------------------------------------


def _sheets(stream: bytes, max_cols: int) -> Iterator[tuple[str, list[list[Any]]]]:
    import xlrd
    from openpyxl.styles.numbers import is_date_format, is_timedelta_format
    from openpyxl.utils.datetime import MAC_EPOCH, WINDOWS_EPOCH, from_excel

    book = xlrd.open_workbook(file_contents=stream, logfile=_Quiet(), formatting_info=True, on_demand=True,
                              ragged_rows=True)
    epoch = MAC_EPOCH if book.datemode else WINDOWS_EPOCH
    formats = []
    for xf in book.xf_list:
        known = book.format_map.get(xf.format_key)
        text = known.format_str if known else None
        formats.append((is_date_format(text), is_timedelta_format(text)))

    def number(value: float, xf: int) -> Any:
        # Every number of an .xls is a float. An .xlsx writes 1200 and not 1200.0, and a whole number shown as text
        # (an account code, a reference) has to come out the same.
        plain = int(value) if value.is_integer() and abs(value) < 1e16 else value
        is_date, is_period = formats[xf] if xf < len(formats) else (False, False)
        if not is_date:
            return plain
        try:
            return from_excel(plain, epoch, timedelta=is_period)
        except (OverflowError, ValueError):             # shown as ##### in Excel; openpyxl says the same of it
            return "#VALUE!"

    for n in range(book.nsheets):
        sheet = book.sheet_by_index(n)
        width = min(sheet.ncols, max_cols)
        rows = []
        for r in range(sheet.nrows):
            row: list[Any] = []
            kinds, values = sheet.row_types(r, 0, width), sheet.row_values(r, 0, width)
            for c, (kind, value) in enumerate(zip(kinds, values, strict=True)):
                if kind == xlrd.XL_CELL_TEXT:
                    row.append(value or None)
                elif kind in (xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_DATE):
                    row.append(number(value, sheet.cell_xf_index(r, c)))
                elif kind == xlrd.XL_CELL_BOOLEAN:
                    row.append(bool(value))
                elif kind == xlrd.XL_CELL_ERROR:
                    row.append(xlrd.error_text_from_code.get(value, "#VALUE!"))
                else:
                    row.append(None)
            rows.append(row + [None] * (width - len(row)))
        name = sheet.name
        book.unload_sheet(n)
        del sheet
        yield name, rows
