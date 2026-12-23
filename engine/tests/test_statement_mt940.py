"""Bank statements in SWIFT MT940 (issue #128).

Two whole files are fixtures and are also read by the corpus test, which holds their totals and dates; their
descriptions are held here. The rest are small files, each about one rule. What is expected was worked out from
SWIFT's Category 9 Message Reference Guide and by hand, not taken from what the reader returned.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from desk_engine.close.statement import read_statement
from desk_engine.errors import Invalid

CORPUS = Path(__file__).resolve().parents[2] / "fixtures" / "statements"


def page(*fields: str, opening: str = "60F:C261031EUR100,00", closing: str = "62F:C261130EUR90,00",
         account: str = "00001111", after: str = "") -> str:
    return "\n".join([":20:REF", f":25:{account}", ":28C:1/1", f":{opening}", *fields, f":{closing}"]) + "\n" + after


def read(text: str | bytes, name: str = "statement.sta") -> dict[str, Any]:
    return read_statement(text.encode() if isinstance(text, str) else text, name)


def described(*about: str, line: str = ":61:261110D10,00NTRFNONREF") -> str:
    lines = read(page(line, *about))["lines"]
    assert len(lines) == 1, lines
    return lines[0]["description"]


class Mt940(unittest.TestCase):
    def refused(self, text: str | bytes, code: str, *says: str, name: str = "statement.sta") -> None:
        with self.assertRaises(Invalid) as caught:
            read(text, name)
        self.assertEqual(caught.exception.code, code, caught.exception.message)
        for words in says:
            self.assertIn(words, caught.exception.message)


class Fixtures(Mt940):
    def lines(self, path: str) -> list[tuple[str, float, str]]:
        got = read_statement((CORPUS / path).read_bytes(), Path(path).name)
        return [(x["date"], x["amount"], x["description"]) for x in got["lines"]]

    def test_numbered_parts_in_field_86(self) -> None:
        self.assertEqual(self.lines("de/mt940-numbered-86/statement.sta"), [
            ("2026-11-02", 1190.00, "MÜLLER & SOHN GMBH - Rechnung 2026-041 vielen Dank"),
            ("2026-11-09", -850.00, "HAUSVERWALTUNG BEISPIEL - Miete November"),
            ("2026-11-12", -45.00, "ALTES KONTO GBR - Nota 9"), ("2026-11-13", 45.00, "ALTES KONTO GBR - Nota 9"),
            ("2026-11-30", -7.90, "ENTGELTABSCHLUSS - NOVEMBER")])

    def test_two_pages_over_new_year(self) -> None:
        self.assertEqual(self.lines("nl/mt940-swift-pages/statement.txt"), [
            ("2026-12-31", 1000.00, "TRANSFER NORTHWIND"), ("2027-01-02", -40.50, "MONTHLY FEE"),
            ("2026-12-31", -100.00, "INV-88"), ("2027-01-04", 12.00, "INTEREST")])


class StatementLine(Mt940):
    def test_the_mark_gives_the_sign_and_a_funds_code_is_not_part_of_it(self) -> None:
        for mark, sign in (("C", 1), ("D", -1), ("RC", -1), ("RD", 1), ("CR", 1), ("DR", -1), ("CD", 1), ("DD", -1),
                           ("RCR", -1), ("RDR", 1), ("RCD", -1)):
            with self.subTest(mark=mark):
                closing = f"62F:C261130EUR{100 + sign * 10},00"
                got = read(page(f":61:2611101110{mark}10,00NTRFNONREF", closing=closing))
                self.assertEqual(got["lines"][0]["amount"], sign * 10.0)

    def test_the_amount_has_a_decimal_comma(self) -> None:
        for text, amount in (("10,", 10.0), ("10,5", 10.5), ("10,55", 10.55), ("0,75", 0.75)):
            closing = f"62F:C261130EUR{100 + amount:.2f}".replace(".", ",")
            with self.subTest(text=text):
                self.assertEqual(read(page(f":61:261110C{text}NTRFNONREF", closing=closing))["lines"][0]["amount"], amount)

    def test_a_line_that_cannot_be_read_is_refused(self) -> None:
        good = ":61:261110D10,00NTRFNONREF"
        for line in ("261110D10.00NTRFNONREF", "261110D10NTRFNONREF", "261110D1.000,00NTRFNONREF", "261110D,50NTRFNONREF",
                     "261110D-10,00NTRFNONREF", "261110X10,00NTRFNONREF", "261110ED10,00NTRFNONREF", "D10,00NTRFNONREF", ""):
            with self.subTest(line=line):
                self.refused(page(good, ":61:" + line), "unreadable_file", "Entry 2", line[:40])
        for line in ("261131D10,00NTRFNONREF", "261301D10,00NTRFNONREF", "2611101131D10,00NTRFNONREF", "2611100229D10,00NTRFNONREF"):
            with self.subTest(line=line):
                self.refused(page(good, ":61:" + line), "unreadable_file", "date of entry 2")

    def test_the_date_is_the_day_it_was_booked(self) -> None:
        def day(line: str, start: str, end: str) -> str:
            return read(page(f":61:{line}D10,00NTRFNONREF", opening=f"60F:C{start}EUR100,00",
                             closing=f"62F:C{end}EUR90,00"))["lines"][0]["date"]
        for line, start, end, expected in (
                ("261110", "261031", "261130", "2026-11-10"),            # no entry date: the value date
                ("2611091110", "261031", "261130", "2026-11-10"),
                ("2612310102", "261230", "270104", "2027-01-02"),         # booked after New Year, value before it
                ("2701021231", "261230", "270104", "2026-12-31"),         # and the other way round
                ("2701021231", "261230", "261231", "2026-12-31"),
                ("2603011130", "261130", "261130", "2026-11-30"),         # nine months back in value, booked now
                ("2601050105", "260101", "261231", "2026-01-05"),         # a whole year on one statement
                ("2612311231", "260101", "261231", "2026-12-31"),
                ("2802290229", "280201", "280229", "2028-02-29")):
            with self.subTest(line=line, start=start, end=end):
                self.assertEqual(day(line, start, end), expected)

    def test_a_29_february_in_a_year_without_one_is_refused(self) -> None:
        self.refused(page(":61:2703010229D10,00NTRFNONREF", opening="60F:C270131EUR100,00", closing="62F:C270228EUR90,00"),
                     "unreadable_file", "date of entry 1", "0229")

    def test_a_line_of_nothing_is_left_out(self) -> None:
        got = read(page(":61:261110C0,00NTRFNONREF", ":61:261110D10,00NTRFNONREF"))
        self.assertEqual([(x["id"], x["row"], x["amount"]) for x in got["lines"]], [("s2", 2, -10.0)])


class Words(Mt940):
    def test_free_text(self) -> None:
        for about, text in (((":86:RENT NOVEMBER",), "RENT NOVEMBER"), ((":86:RENT", "NOVEMBER"), "RENT NOVEMBER"),
                            ((":86:" + "X" * 65, "YZ"), "X" * 65 + "YZ"),                  # a full line runs on
                            ((":86:/ORDP/SHOP/REMI/ORDER 7",), "/ORDP/SHOP/REMI/ORDER 7"),
                            ((":86:10?20 PEOPLE",), "10?20 PEOPLE"),
                            ((":86:" + "X" * 65,) + ("X" * 65,) * 5, "X" * 200)):
            with self.subTest(about=about):
                self.assertEqual(described(*about), text)

    def test_numbered_parts(self) -> None:
        for about, text in (("166?00TRANSFER?20ORDER 7?21PART 2?32SHOP", "SHOP - ORDER 7 PART 2"),
                            ("166~00TRANSFER~20ORDER 7~32SHOP", "SHOP - ORDER 7"), ("?00FEE?20NOVEMBER", "FEE - NOVEMBER"),
                            ("166?00TRANSFER?20" + "X" * 27 + "?21YZ?32" + "N" * 27 + "?33M", "N" * 27 + "M - " + "X" * 27 + "YZ"),
                            ("166?20ORDER 7?60LAST?32SHOP?34000", "SHOP - ORDER 7 LAST"),
                            ("166?20EREF+E1?21KREF+K1?22SVWZ+ORDER 7?23PART 2?24ABWA+OTHER?32SHOP", "SHOP - ORDER 7 PART 2"),
                            ("166?20EREF+E1?32SHOP", "SHOP - E1"), ("166?00TRANSFER", "TRANSFER")):
            for width in (65, 20):
                with self.subTest(about=about, width=width):
                    pieces = [about[i:i + width] for i in range(0, len(about), width)]
                    self.assertEqual(described(":86:" + pieces[0], *pieces[1:]), text)

    def test_without_field_86(self) -> None:
        for line, text in (("NTRFNONREF//B1\nTRANSFER SHOP", "TRANSFER SHOP"), ("NTRFINV-7//B1", "INV-7"),
                           ("NTRFNONREF//B1", ""), ("NTRFNONREF", ""), ("", "")):
            with self.subTest(line=line):
                self.assertEqual(described(line=":61:261110D10,00" + line), text)

    def test_field_86_after_the_closing_balance_is_not_the_last_lines(self) -> None:
        got = read(page(":61:261110D10,00NTRFINV-7", after=":64:C261130EUR1,00\n:86:PRIME RATE 11 PCT\n"))
        self.assertEqual(got["lines"][0]["description"], "INV-7")

    def test_the_character_set(self) -> None:
        text = page(":61:261110D10,00NTRFNONREF", ":86:GEBÜHR")
        for codec in ("utf-8", "utf-8-sig", "cp1252", "utf-16"):
            with self.subTest(codec=codec):
                self.assertEqual(read(text.encode(codec))["lines"][0]["description"], "GEBÜHR")


class Balances(Mt940):
    line = ":61:261110D10,00NTRFNONREF"

    def test_the_closing_balance_is_the_booked_one(self) -> None:
        after = ":64:C261130EUR70,00\n:65:C261201EUR71,00\n"
        self.assertEqual(read(page(self.line, after=after))["closing"], {"date": "2026-11-30", "amount": 90.0})
        got = read(page(self.line, opening="60F:D261031EUR70,25", closing="62F:D261129EUR80,25"))
        self.assertEqual(got["closing"], {"date": "2026-11-29", "amount": -80.25})

    def test_a_statement_that_does_not_add_up_is_refused_with_both_figures(self) -> None:
        self.refused(page(self.line, closing="62F:C261130EUR90,01"), "does_not_add_up", "90.00", "90.01", "100.00")
        self.refused(page(self.line, closing="62F:D261130EUR90,00"), "does_not_add_up", "90.00", "-90.00")
        self.refused(page(self.line, self.line), "does_not_add_up", "80.00", "90.00")

    def test_a_balance_that_cannot_be_read_is_refused(self) -> None:
        for closing in ("62F:C261130EUR90.00", "62F:C261131EUR90,00", "62F:RC261130EUR90,00", "62F:261130EUR90,00", "62F:"):
            with self.subTest(closing=closing):
                self.refused(page(self.line, closing=closing), "unreadable_file", "closing balance", closing[4:])
        self.refused(page(self.line, opening="60F:C261031100,00"), "unreadable_file", "opening balance")
        self.refused(page(self.line, closing="62F:C261130USD90,00"), "mixed_currencies", "EUR", "USD")


class Pages(Mt940):
    one = page(":61:261110D10,00NTRFNONREF", closing="62M:C261110EUR90,00")
    two = page(":61:261111C5,00NTRFNONREF", ":86:SECOND", opening="60M:C261110EUR90,00", closing="62M:C261111EUR95,00")
    three = page(":61:261112C1,00NTRFNONREF", opening="60M:C261111EUR95,00", closing="62F:C261112EUR96,00")

    def test_the_pages_of_a_statement_are_joined(self) -> None:
        got = read(self.one + self.two + self.three)
        self.assertEqual([(x["row"], x["amount"]) for x in got["lines"]], [(1, -10.0), (2, 5.0), (3, 1.0)])
        self.assertEqual(got["closing"], {"date": "2026-11-12", "amount": 96.0})

    def test_a_missing_page_is_refused(self) -> None:
        self.refused(self.one + self.two, "incomplete_statement", "last page")
        self.refused(self.two + self.three, "incomplete_statement", "first page")
        self.refused(self.one + self.three, "incomplete_statement", "90.00", "95.00")

    def test_a_statement_for_each_day_in_either_order(self) -> None:
        first = page(":61:261110D10,00NTRFNONREF", closing="62F:C261110EUR90,00")
        second = page(":61:261111D5,00NTRFNONREF", opening="60F:C261111EUR90,00", closing="62F:C261111EUR85,00")
        for text in (first + "-\n" + second + "-\n", second + first):
            got = read(text)
            self.assertEqual([x["amount"] for x in got["lines"]], [-10.0, -5.0])
            self.assertEqual(got["closing"], {"date": "2026-11-11", "amount": 85.0})
        other = page(":61:261111D5,00NTRFNONREF", opening="60F:C261111EUR90,00", closing="62F:C261111EUR85,00", account="00002222")
        self.refused(first + other, "several_accounts", "…1111 EUR, …2222 EUR", "one account at a time")

    def test_a_statement_with_nothing_on_it_is_refused(self) -> None:
        self.refused(page(closing="62F:C261130EUR100,00"), "no_transactions")


class TheFile(Mt940):
    whole = page(":61:261110D10,00NTRFNONREF", ":86:RENT")

    def test_with_and_without_the_envelope(self) -> None:
        head, tail = "{1:F01EXAMNL2AXXXX0000000000}{2:O9400800261201EXAMNL2AXXXX00000000002612010800N}", "-}{5:{CHK:000000000000}}"
        for text in (self.whole, self.whole + "-\n", f"{head}{{4:\n{self.whole}{tail}\n", f"{head}\n{{4:\n{self.whole}-}}\n{{5:}}\n",
                     f"{head}{{4:{self.whole}{tail}", "\n\n" + self.whole, f"\x01{head}{{4:\n{self.whole}{tail}\x03"):
            for name in ("statement.sta", "STATEMENT.940", "x.mt940", "statement.txt", "download"):
                for newline in ("\n", "\r\n", "\r"):
                    with self.subTest(text=text[:90], name=name, newline=newline):
                        got = read(text.replace("\n", newline), name)
                        self.assertEqual([(x["amount"], x["description"]) for x in got["lines"]], [(-10.0, "RENT")])

    def test_a_file_that_is_not_whole_is_refused(self) -> None:
        for tag in (":62F:", ":60F:", ":25:"):
            lines = [x for x in self.whole.split("\n") if not x.startswith(tag)]
            with self.subTest(without=tag):
                self.refused("\n".join(lines), "unreadable_file", "damaged or was cut short")
        self.refused(self.whole[:self.whole.index(":62F:")], "unreadable_file", "damaged or was cut short")
        self.refused(self.whole + ":61:261110D10,00NTRFNONREF\n", "unreadable_file", "damaged or was cut short")
        self.refused(self.whole.partition("\n")[2] + self.whole, "unreadable_file", "damaged or was cut short")

    def test_what_ends_a_message_is_not_part_of_it(self) -> None:
        december = page(":61:261210D10,00NTRFNONREF", ":86:GAS", opening="60F:C261130EUR90,00", closing="62F:C261231EUR80,00")
        for end in ("-\n", "-", ":64:C261130EUR5,00\n-\n", "-}{5:{CHK:000000000000}}\n", "-}\n{5:{CHK:000000000000}}\n"):
            with self.subTest(end=end):
                got = read(self.whole + end)
                self.assertEqual((got["closing"]["amount"], [x["description"] for x in got["lines"]]), (90.0, ["RENT"]))
        for between in ("-\n", "-}{5:{CHK:000000000000}}\n{1:F01EXAMNL2AXXXX0000000000}{4:\n"):
            with self.subTest(between=between):
                got = read(self.whole + between + december + "-")
                self.assertEqual((got["closing"]["amount"], [x["description"] for x in got["lines"]]), (80.0, ["RENT", "GAS"]))

    def test_a_file_of_nothing_but_lines_is_refused(self) -> None:
        self.refused(self.whole + ":20:\n" * 2_000_001, "unreadable_file", "too large")

    def test_another_file_is_told_so(self) -> None:
        interim = ":20:REF\n:25:00001111\n:28C:1/1\n:34F:EUR0,\n:13D:2611101200+0100\n:61:261110D10,00NTRFNONREF\n:90D:1EUR10,00\n-\n"
        self.refused(interim, "not_a_statement", "MT942")
        for text in ("", "Date,Amount\n2026-11-02,5.00\n", "<html></html>"):
            self.refused(text, "unreadable_file", "not an MT940 file")

    def test_a_table_is_still_read_as_a_table(self) -> None:
        got = read('Date,Description,Amount\n2026-11-02,":20:REF :25:1 :60F:C261031EUR100,00",5.00\n', "statement.csv")
        self.assertEqual([(x["amount"], x["description"]) for x in got["lines"]], [(5.0, ":20:REF :25:1 :60F:C261031EUR100,00")])


if __name__ == "__main__":
    unittest.main()
