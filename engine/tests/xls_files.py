"""Writes small .xls files by hand for the tests: a reader is tested against files that no spreadsheet
program would write."""

from __future__ import annotations

import struct

DATE, NUMBER = 1, 0             # the two cell formats every workbook made here has


def rec(code: int, body: bytes = b"") -> bytes:
    return struct.pack("<HH", code, len(body)) + body


def bof(kind: int, version: int = 0x600) -> bytes:
    return rec(0x809, struct.pack("<HHHHII", version, kind, 0, 0, 0, 0))


def number(row: int, col: int, value: float, fmt: int = NUMBER) -> bytes:
    return rec(0x203, struct.pack("<HHHd", row, col, fmt, value))


def label(row: int, col: int, text: bytes) -> bytes:
    """Text as Excel 5.0 and 95 write it, in the code page of the workbook."""
    return rec(0x204, struct.pack("<HHHH", row, col, 0, len(text)) + text)


def shared(row: int, col: int, n: int) -> bytes:
    return rec(0xFD, struct.pack("<HHHI", row, col, 0, n))


def flag(row: int, col: int, value: int, error: int = 0) -> bytes:
    return rec(0x205, struct.pack("<HHHBB", row, col, 0, value, error))


def sst(count: int, body: bytes) -> bytes:
    return rec(0xFC, struct.pack("<II", count, count) + body)


def workbook(sheets: list[tuple[str, bytes]], *, extra: bytes = b"", version: int = 0x600, date1904: bool = False,
             places: list[int] | None = None) -> bytes:
    """The stream: globals, then the sheets. ``places`` says which sheet each name points at instead of its own."""
    new = version >= 0x600
    xf = b"".join(rec(0xE0, struct.pack("<HHH", 0, f, 1) + bytes(14 if new else 10)) for f in (0, 14))
    head = bof(5, version) + rec(0x42, struct.pack("<H", 1200 if new else 1256)) + \
        rec(0x22, struct.pack("<H", int(date1904))) + xf + extra
    names = [n.encode() for n, _ in sheets]
    start = len(head) + sum(4 + 7 + new + len(n) for n in names) + 4
    at = []
    for _, body in sheets:
        at.append(start)
        start += len(bof(16, version)) + len(body) + 4
    for i, n in enumerate(names):
        place = at[places[i] if places else i]
        head += rec(0x85, struct.pack("<IBBB", place, 0, 0, len(n)) + (b"\0" if new else b"") + n)
    return head + rec(0x0A) + b"".join(bof(16, version) + body + rec(0x0A) for _, body in sheets)


def compound(stream: bytes, name: str = "Workbook") -> bytes:
    """The stream in a compound file ([MS-CFB]), as the one thing in it."""
    data = stream.ljust(max(4096, -(-len(stream) // 512) * 512), b"\0")
    count = len(data) // 512
    tables = 1
    while tables * 128 < count + 1 + tables:
        tables += 1
    assert tables <= 109, "a longer file needs a second table of tables"
    fat = [i + 1 for i in range(count - 1)] + [-2, -2] + [-3] * tables
    fat += [-1] * (tables * 128 - len(fat))
    first = count + 1

    def entry(title: str, kind: int, child: int, start: int, size: int) -> bytes:
        raw = (title + "\0").encode("utf-16-le")
        return raw.ljust(64, b"\0") + struct.pack("<HBBiii", len(raw), kind, 1, -1, -1, child) + bytes(36) + \
            struct.pack("<iII", start, size, 0)

    directory = (entry("Root Entry", 5, 1, -2, 0) + entry(name, 2, -1, 0, len(data))).ljust(512, b"\0")
    header = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(16) + \
        struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + bytes(10) + \
        struct.pack("<IiIIiIiI", tables, count, 0, 4096, -2, 0, -2, 0) + \
        struct.pack("<109i", *[first + i if i < tables else -1 for i in range(109)])
    return header + data + directory + struct.pack(f"<{len(fat)}i", *fat)
