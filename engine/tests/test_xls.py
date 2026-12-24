"""Old Excel workbooks (.xls): the same table as the workbook saved as .xlsx, and a plain refusal of everything else.

``fixtures/old_workbook.xls`` and ``.xlsx`` are one invented workbook, the .xls written by LibreOffice. The other files
are written here, record by record (``xls_files.py``), because no spreadsheet program would write them."""

from __future__ import annotations

import io
import struct
import time
import unittest
from datetime import date, datetime, timedelta
from datetime import time as clock
from pathlib import Path
from typing import Any
from unittest import mock

from openpyxl import Workbook
from openpyxl.utils.datetime import CALENDAR_MAC_1904

from desk_engine.close.statement import read_statement
from desk_engine.data.importer import Table, read_workbook, shape
from desk_engine.errors import Invalid
from desk_engine.files import limits
from tests.helpers import Harness
from tests.xls_files import DATE, compound, flag, label, number, rec, shared, sst, workbook

FIXTURES = Path(__file__).parent / "fixtures"
XLS, XLSX = ((FIXTURES / f"old_workbook.{ext}").read_bytes() for ext in ("xls", "xlsx"))


def cells(tables: list[Table]) -> list[tuple[str, list[list[tuple[type, Any]]]]]:
    """Every cell with its type, since 1 == 1.0 == True and only one of them prints as 1."""
    return [(t.name, [[(type(v), v) for v in row] for row in t.raw]) for t in tables]


def read(stream: bytes, name: str = "Workbook") -> list[Table]:
    return read_workbook(compound(stream, name), "book.xls")


class SameAsXlsxTests(unittest.TestCase):
    maxDiff = None

    def test_every_cell_is_the_same_saved_either_way(self) -> None:
        old, new = read_workbook(XLS, "a.xls"), read_workbook(XLSX, "a.xlsx")
        self.assertEqual(cells(old), cells(new))
        for a, b in zip(old, new, strict=True):
            a, b = shape(a), shape(b)
            self.assertEqual((a.header_row, a.columns, a.rows), (b.header_row, b.columns, b.rows))

    def test_what_the_workbook_says(self) -> None:
        # Said here too: two readers that are wrong in the same way would agree with each other.
        ledger, budget = read_workbook(XLS, "a.xls")            # the third sheet is empty and is left out
        self.assertEqual((ledger.name, budget.name), ("Ledger", "Budget"))
        self.assertEqual(ledger.raw[1], [None] * 8)
        self.assertEqual(ledger.raw[5], [None] * 8)
        self.assertEqual(ledger.raw[3], [datetime(2026, 1, 5), 4000, "Sale, café & شركة", 1200, 0.15, True,
                                         datetime(2026, 1, 6, 14, 30), "0012"])
        self.assertEqual([r[3] for r in ledger.raw[4:7]], [-850.75, None, -1234567.89])
        self.assertEqual(len(ledger.raw[7][2]), 9000)           # a text longer than one record holds
        self.assertEqual(ledger.raw[7][6], clock(8, 15))
        self.assertEqual(ledger.raw[8][3], timedelta(hours=30, minutes=15))
        self.assertEqual(budget.raw[2], ["Payroll", -60, -61])

    def test_dates_booleans_and_errors(self) -> None:
        serials = [0, 0.5, 1, 59, 60, 61, 46027.75, 2958465, 2958466, -1]
        for mac in (False, True):
            wb, buf = Workbook(), io.BytesIO()
            if mac:
                wb.epoch = CALENDAR_MAC_1904
            ws = wb.active
            ws.title = "S"
            body = b""
            for i, n in enumerate(serials):
                ws.cell(i + 1, 1, n).number_format = "mm-dd-yy"
                body += number(i, 0, n, DATE)
            for i, (value, record) in enumerate([(True, flag(0, 1, 1)), (False, flag(1, 1, 0)),
                                                 ("#DIV/0!", flag(2, 1, 7, 1)), ("#N/A", flag(3, 1, 42, 1))]):
                ws.cell(i + 1, 2, value)
                body += record
            wb.save(buf)
            old = read(workbook([("S", body)], date1904=mac))
            with self.subTest(mac=mac), self.assertWarns(UserWarning):      # openpyxl warns of a date out of range
                self.assertEqual(cells(old), cells(read_workbook(buf.getvalue(), "a.xlsx")))
        # 61 is the 1st of March 1900 in one calendar and the 2nd of March 1904 in the other
        first = [read(workbook([("S", number(0, 0, 61, DATE))], date1904=m))[0].raw[0][0].date() for m in (False, True)]
        self.assertEqual(first, [date(1900, 3, 1), date(1904, 3, 2)])

    def test_excel_95_in_an_arabic_code_page(self) -> None:
        body = label(0, 0, "البيان".encode("cp1256")) + number(1, 0, -5)
        t = read(workbook([("S", body)], version=0x500), "Book")
        self.assertEqual(t[0].raw, [["البيان"], [-5]])

    def test_a_chart_on_a_sheet_and_records_not_needed_are_passed_over(self) -> None:
        chart = rec(0x809, struct.pack("<HHHHII", 0x600, 0x20, 0, 0, 0, 0)) + number(0, 0, 99) + rec(0x0A)
        name = rec(0x18, b"\xff" * 40)                          # a defined name that means nothing
        t = read(workbook([("S", number(0, 0, 1) + chart + number(1, 0, 2))], extra=name))
        self.assertEqual(t[0].raw, [[1], [2]])

    def test_columns_past_the_limit_are_cut(self) -> None:
        t = read(workbook([("S", number(0, 0, 1) + number(0, 255, 2))]))
        self.assertEqual(len(t[0].raw[0]), 200)

    def test_no_data(self) -> None:
        with self.assertRaises(Invalid) as c:
            read(workbook([("S", b"")]))
        self.assertEqual(c.exception.code, "empty_file")


class Refusals(unittest.TestCase):
    def refused(self, data: bytes, code: str) -> str:
        started = time.monotonic()
        with self.assertRaises(Invalid) as c:
            read_workbook(data, "export.xls")
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(c.exception.code, code)
        self.assertNotIsInstance(c.exception.__cause__, MemoryError)    # refused, and not after filling the memory
        return c.exception.message


class RefusedTests(Refusals):
    def test_another_file_named_xls_is_refused_with_what_it_is(self) -> None:
        for data, what in (
                (b"Date,Amount\n2026-01-05,12.50\n", "such as a CSV file. Rename it to end in .csv"),
                ("Date;Betrag\n05.01.2026;Müller\n".encode("cp1252"), "such as a CSV file"),
                ("Date\tAmount\n".encode("utf-16"), "plain text"),
                (b"\n <html><body><table><tr><td>1</td></tr></table>", "a web page (HTML)"),
                (b"<table border=1><tr><td>1</td></tr></table>", "a web page (HTML)"),
                (b"MIME-Version: 1.0\nContent-Type: multipart/related\n", "a web page (HTML)"),
                (b'<?xml version="1.0"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet">',
                 "an XML spreadsheet"),
                (XLSX, "a newer Excel workbook. Rename it to end in .xlsx"),
                (b"PK\x03\x04 something else", "a zip archive"),
                (b"%PDF-1.7\n", "a PDF"),
                (b"\x09\x04\x06\x00\x00\x00\x10\x00\x00\x00", "Excel 4 or earlier"),
                (b"\x89PNG\r\n\x1a\n\x00\x00", "not an Excel workbook"),
                (compound(b"\0", "WordDocument"), "not an Excel workbook"),
                (b"", "empty")):
            with self.subTest(what):
                self.assertIn(what, self.refused(data, "unsupported_file"))

    def test_encrypted(self) -> None:
        for data in (compound(workbook([("S", number(0, 0, 1))], extra=rec(0x2F, bytes(54)))),
                     compound(b"\0", "EncryptedPackage")):      # a newer workbook with a password is a file like this
            self.assertIn("password", self.refused(data, "encrypted_document"))

    def test_damaged(self) -> None:
        book = compound(workbook([("S", number(0, 0, 1))]))
        fat = len(book) - 512
        self.assertEqual(struct.unpack_from("<i", book, fat)[0], 1)
        for name, data in (("signature only", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"), ("cut short", book[:3000]),
                           ("a sector that leads to itself", book[:fat] + struct.pack("<i", 0) + book[fat + 4:]),
                           ("cell cut short", compound(workbook([("S", rec(0x203, b"\0"))]))),
                           ("format that is not there", compound(workbook([("S", number(0, 0, 1, 900))])))):
            with self.subTest(name):
                self.refused(data, "unreadable_file")


class LimitTests(Refusals):
    """Small files that ask for a lot. Each is refused before xlrd is given it."""

    def refused(self, data: bytes, code: str) -> str:
        with mock.patch("xlrd.open_workbook", side_effect=AssertionError("read")) as opened:
            message = super().refused(data, code)
        opened.assert_not_called()
        return message

    def test_memory(self) -> None:
        wide = b"".join(number(r, 255, 1) for r in range(65536))        # 1.2 MB that comes to 16.7 million places
        self.assertIn("too much memory", self.refused(compound(workbook([("S", wide)])), "document_too_large"))
        far = [(f"S{i}", number(65535, 255, 1)) for i in range(10)]     # one cell in the last corner of each sheet
        self.refused(compound(workbook(far)), "document_too_large")

    def test_it_is_the_limit_an_xlsx_is_held_to(self) -> None:
        data = compound(workbook([("S", b"".join(number(r, 0, 1) for r in range(2000)))]))
        self.assertEqual(len(read_workbook(data, "a.xls")[0].raw), 2000)
        with mock.patch.object(limits, "MAX_OFFICE_UNCOMPRESSED", 200_000):
            self.refused(data, "document_too_large")
        with mock.patch.object(limits, "MAX_OFFICE_MEMBERS", 2):
            self.refused(compound(workbook([(f"S{i}", b"") for i in range(3)])), "document_too_large")

    def test_time(self) -> None:
        body = b"".join(number(r, 0, 1) for r in range(500))
        same = workbook([(f"S{i}", b"" if i else body) for i in range(2000)], places=[0] * 2000)
        self.refused(compound(same), "unreadable_file")                 # one sheet under two thousand names
        # A text whose length is below zero sends the reader back to its start, once for every text there is.
        back = b"\x64\x00\x04" + struct.pack("<i", -107) + b"x" * 100
        for texts in (sst(2000, back + bytes(6000)), sst(2**31 - 1, b"\1\0\0a")):
            self.refused(compound(workbook([("S", shared(0, 0, 0))], extra=texts)), "unreadable_file")


class WhereItIsUsedTests(unittest.TestCase):
    def test_a_bank_statement(self) -> None:
        day = 46027                                                     # 5 January 2026
        words = (b"Date", b"Description", b"Amount", b"Rent", b"Sale")
        texts = b"".join(struct.pack("<HB", len(t), 0) + t for t in words)
        body = shared(0, 0, 0) + shared(0, 1, 1) + shared(0, 2, 2)
        for r, (text, amount) in enumerate(((3, -850.75), (4, 1200)), start=1):
            body += number(r, 0, day + r, DATE) + shared(r, 1, text) + number(r, 2, amount)
        got = read_statement(compound(workbook([("Account", body)], extra=sst(5, texts))), "january.xls")
        self.assertEqual([(x["date"], x["description"], x["amount"]) for x in got["lines"]],
                         [("2026-01-06", "Rent", -850.75), ("2026-01-07", "Sale", 1200)])

    def test_a_dataset(self) -> None:
        h = Harness()
        self.addCleanup(h.close)
        ws = h.setup_workspace(with_model=False)
        up = h.api("POST", f"/api/w/{ws}/imports", files={"file": ("old.xls", XLS)})
        self.assertEqual([s["sheet"] for s in up["sheets"]], ["Ledger", "Budget"])
        ds = h.api("POST", f"/api/w/{ws}/imports/{up['upload_id']}/commit", json={"sheet": "Budget"})
        self.assertEqual([(c["name"], c["type"]) for c in ds["columns"]],
                         [("Line", "text"), ("Jan 2026", "number"), ("Feb 2026", "number")])


if __name__ == "__main__":
    unittest.main()
