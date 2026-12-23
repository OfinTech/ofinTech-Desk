"""Bank statements in OFX and QFX (issue #129).

The three whole files are fixtures and are also read by the corpus test, which holds their totals and dates; their
descriptions are held here. The rest are small files, each about one rule. What is expected was worked out from the
OFX 2.2 specification and by hand, not taken from what the reader returned.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from desk_engine.close.statement import read_statement
from desk_engine.errors import Invalid

CORPUS = Path(__file__).resolve().parents[2] / "fixtures" / "statements"
HEADER = "OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\nSECURITY:NONE\nENCODING:{}\nCHARSET:{}\nCOMPRESSION:NONE\n\n"
XML = '<?xml version="1.0" encoding="UTF-8"?>\n<?OFX OFXHEADER="200" VERSION="220" SECURITY="NONE"?>\n'
BALANCE = "<LEDGERBAL><BALAMT>100.00<DTASOF>20261130</LEDGERBAL>"


def tran(posted: str = "20261110", amount: str = "-10.00", rest: str = "<NAME>SHOP") -> str:
    return f"<STMTTRN><TRNTYPE>OTHER<DTPOSTED>{posted}<TRNAMT>{amount}<FITID>1{rest}</STMTTRN>"


def account(trans: str, balance: str = BALANCE, number: str = "00001111") -> str:
    return (f"<STMTTRNRS><STMTRS><CURDEF>USD<BANKACCTFROM><BANKID>0<ACCTID>{number}</BANKACCTFROM>"
            f"<BANKTRANLIST><DTSTART>20261101<DTEND>20261130{trans}</BANKTRANLIST>{balance}</STMTRS></STMTTRNRS>")


def sgml(*accounts: str, encoding: str = "USASCII", charset: str = "1252") -> str:
    return HEADER.format(encoding, charset) + f"<OFX><BANKMSGSRSV1>{''.join(accounts)}</BANKMSGSRSV1></OFX>"


def xml(rest: str = "<NAME>SHOP</NAME>", before: str = "") -> str:
    return (XML + before + "<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>USD</CURDEF><BANKTRANLIST><STMTTRN>"
            f"<DTPOSTED>20261110</DTPOSTED><TRNAMT>-10.00</TRNAMT>{rest}</STMTTRN></BANKTRANLIST></STMTRS>"
            "</STMTTRNRS></BANKMSGSRSV1></OFX>")


def read(text: str | bytes, name: str = "statement.ofx") -> dict[str, Any]:
    return read_statement(text.encode() if isinstance(text, str) else text, name)


def one(trans: str) -> dict[str, Any]:
    lines = read(sgml(account(trans)))["lines"]
    assert len(lines) == 1, lines
    return lines[0]


class Ofx(unittest.TestCase):
    def refused(self, text: str | bytes, code: str, *says: str, name: str = "statement.ofx") -> str:
        with self.assertRaises(Invalid) as caught:
            read(text, name)
        self.assertEqual(caught.exception.code, code, caught.exception.message)
        for words in says:
            self.assertIn(words, caught.exception.message)
        return caught.exception.message


class Fixtures(Ofx):
    def lines(self, path: str) -> list[tuple[str, float, str]]:
        got = read_statement((CORPUS / path).read_bytes(), Path(path).name)
        return [(x["date"][5:], x["amount"], x["description"]) for x in got["lines"]]

    def test_1x_without_closing_tags(self) -> None:
        self.assertEqual(self.lines("us/ofx-1-no-closing-tags/statement.ofx"), [
            ("11-02", 1850.00, "MAPLE STREET BAKERY - INV 3107"), ("11-05", -96.35, "GRANITE HARDWARE"),
            ("11-09", -1200.00, "CHECK 1042 - NOVEMBER RENT"), ("11-16", 742.80, "WILLOW CREEK SCHOOL - INV 3111"),
            ("11-20", -318.25, "OAK & ASH ELECTRIC"), ("11-25", -2450.00, "PAYROLL - NOVEMBER WAGES"),
            ("11-30", -12.00, "MONTHLY SERVICE FEE")])

    def test_2x_xml(self) -> None:
        self.assertEqual(self.lines("gb/ofx-2-xml/statement.ofx"), [
            ("11-02", 980.00, "HAZEL POTTERY - INV 512"), ("11-06", -45.90, "CAFÉ INVENTÉ"),
            ("11-12", -625.00, "QUARRY LANE STUDIOS - RENT"), ("11-19", 1312.75, "FINCH & DAUGHTERS - INV 509"),
            ("11-26", -210.10, "KILN SUPPLIES"), ("11-30", 3.85, "INTEREST")])

    def test_qfx_credit_card(self) -> None:
        self.assertEqual(self.lines("us/qfx-credit-card/statement.qfx"), [
            ("11-03", -58.20, "STATION STREET PARKING"), ("11-08", -129.99, "EXAMPLE BOOKSHOP"),
            ("11-15", 410.25, "PAYMENT RECEIVED THANK YOU"), ("11-21", -34.50, "GINGER & LIME CATERING"),
            ("11-28", -6.40, "INTEREST CHARGE")])


class DatesAndAmounts(Ofx):
    def test_the_day_is_the_one_the_bank_wrote(self) -> None:
        for posted in ("20261130", "202611301200", "20261130120000", "20261130120000.000", "20261130120000[-5:EST]",
                       "20261130120000.000[-5:EST]", "20261130120000 [-5]", "20261130120000[+5.50:IST]",
                       "20261130233000[-5:EST]",          # already 1 December in Greenwich
                       "20261130003000[+2:EET]"):         # still 29 November in Greenwich
            with self.subTest(posted=posted):
                self.assertEqual(one(tran(posted))["date"], "2026-11-30")

    def test_a_date_that_is_no_day_is_refused(self) -> None:
        for posted in ("20261131", "2026113", "30/11/2026", "14480611", ""):
            with self.subTest(posted=posted):
                self.refused(sgml(account(tran() + tran(posted))), "unreadable_file", "date of transaction 2", posted)

    def test_the_sign_is_the_amounts_and_not_the_types(self) -> None:
        for kind in ("DEBIT", "CREDIT"):
            for text, amount in (("-12.50", -12.5), ("12.50", 12.5), ("+12.50", 12.5)):
                with self.subTest(kind=kind, text=text):
                    self.assertEqual(one(tran(amount=text).replace("OTHER", kind))["amount"], amount)

    def test_a_comma_is_a_decimal_mark(self) -> None:
        for text, amount in (("-1234,56", -1234.56), ("12,5", 12.5), (",75", 0.75), ("550", 550.0), ("550.", 550.0),
                             ("1.005", 1.01), ("-1.005", -1.01)):     # half a cent goes up, which a float would lose
            with self.subTest(text=text):
                self.assertEqual(one(tran(amount=text))["amount"], amount)

    def test_an_amount_that_is_not_one_figure_is_refused(self) -> None:
        for text in ("1,234.56", "1.234,56", "12.50-", "1E5", "NaN", "Infinity", "$5.00", "9" * 40, "-", ""):
            with self.subTest(text=text):
                self.refused(sgml(account(tran() + tran(amount=text))), "unreadable_file", "amount of transaction 2")

    def test_a_line_of_nothing_is_left_out(self) -> None:
        got = read(sgml(account(tran(amount="0.00") + tran())))["lines"]
        self.assertEqual([(x["id"], x["row"], x["amount"]) for x in got], [("s2", 2, -10.0)])

    def test_an_amount_in_another_currency_is_refused_unless_it_was_converted(self) -> None:
        def foreign(tag: str, code: str) -> str:
            return tran(rest=f"<NAME>SHOP<{tag}><CURRATE>1.1<CURSYM>{code}</{tag}>")
        self.refused(sgml(account(foreign("CURRENCY", "EUR"))), "mixed_currencies", "Transaction 1", "EUR")
        self.assertEqual(one(foreign("ORIGCURRENCY", "EUR"))["amount"], -10.0)
        self.assertEqual(one(foreign("CURRENCY", "USD"))["amount"], -10.0)


class Words(Ofx):
    def test_name_and_memo(self) -> None:
        for rest, text in (("<NAME>SHOP<MEMO>ORDER 7", "SHOP - ORDER 7"), ("<NAME>SHOP", "SHOP"),
                           ("<MEMO>ORDER 7", "ORDER 7"), ("", ""),
                           ("<PAYEE><NAME>SHOP<CITY>X</PAYEE><MEMO>ORDER 7", "SHOP - ORDER 7"),
                           ("<NAME>LONG NAME CUT<MEMO>Long name cut short", "Long name cut short"),
                           ("<NAME>SHOP ORDER 7<MEMO>ORDER 7", "SHOP ORDER 7"),
                           ("<NAME>  SHOP \n  TWO ", "SHOP TWO")):
            with self.subTest(rest=rest):
                self.assertEqual(one(tran(rest=rest))["description"], text)
        self.assertEqual(len(one(tran(rest="<NAME>SHOP<MEMO>" + "x" * 500))["description"]), 200)

    def test_an_empty_element_does_not_hold_what_follows_it(self) -> None:
        self.assertEqual(one("<STMTTRN><CHECKNUM>\n<DTPOSTED>20261110\n<MEMO>\n<TRNAMT>-10.00\n<NAME>SHOP\n</STMTTRN>"),
                         {"id": "s1", "row": 1, "date": "2026-11-10", "amount": -10.0, "description": "SHOP",
                          "balance": None})

    def test_escaped_characters_are_unescaped_once(self) -> None:
        for raw, text in (("A &amp; B", "A & B"), ("A &lt;B&gt;", "A <B>"), ("A &amp;lt; B", "A &lt; B"),
                          ("A&nbsp;B&nbsp;", "A B"), ("CAF&#201;", "CAFÉ")):
            with self.subTest(raw=raw):
                self.assertEqual(one(tran(rest=f"<NAME>{raw}"))["description"], text)
                self.assertEqual(read(xml(f"<NAME>{raw}</NAME>"))["lines"][0]["description"], text)
        # an ampersand nobody escaped is one in 1.x, and "&copy" in a name is not a copyright sign
        self.assertEqual(one(tran(rest="<NAME>A & B&copyshop"))["description"], "A & B&copyshop")

    def test_the_characters_are_those_the_header_names(self) -> None:
        for encoding, charset, codec, name in (
                ("USASCII", "1252", "cp1252", "CAFÉ “NOIR”"), ("USASCII", "ISO-8859-1", "latin-1", "CAFÉ"),
                ("USASCII", "1256", "cp1256", "رسوم"), ("USASCII", "1252", "utf-8", "CAFE"),
                ("UTF-8", "NONE", "utf-8", "CAFÉ رسوم"), ("USASCII", "NONE", "utf-8", "CAFÉ"),
                ("USASCII", "NONE", "cp1252", "CAFÉ"), ("UNICODE", "NONE", "utf-16", "CAFÉ رسوم"),
                ("USASCII", "1252", "utf-8-sig", "CAFE")):
            with self.subTest(encoding=encoding, charset=charset, codec=codec):
                data = sgml(account(tran(rest=f"<NAME>{name}")), encoding=encoding, charset=charset).encode(codec)
                self.assertEqual(read(data)["lines"][0]["description"], name)
        # the two bytes of a UTF-8 É are two characters in a file that says it is 1252
        self.assertEqual(read(sgml(account(tran(rest="<NAME>É"))))["lines"][0]["description"], "Ã‰")

    def test_an_xml_file_in_its_own_encoding(self) -> None:
        for encoding in ("windows-1252", "ISO-8859-1", "UTF-16", "UTF-8"):
            with self.subTest(encoding=encoding):
                data = xml("<NAME>CAFÉ</NAME>").replace("UTF-8", encoding).encode(encoding)
                self.assertEqual(read(data)["lines"][0]["description"], "CAFÉ")


class Statement(Ofx):
    def test_the_closing_balance_is_the_ledger_balance_on_its_own_date(self) -> None:
        available = "<AVAILBAL><BALAMT>70.00<DTASOF>20261130</AVAILBAL>"
        ledger = "<LEDGERBAL><BALAMT>-80,25<DTASOF>20261201020000[-5:EST]</LEDGERBAL>"
        for balance, closing in ((available + ledger, {"date": "2026-12-01", "amount": -80.25}), (available, None),
                                 ("", None), ("<LEDGERBAL><BALAMT>5.00<DTASOF>00000000</LEDGERBAL>", None)):
            with self.subTest(balance=balance):
                self.assertEqual(read(sgml(account(tran(), balance)))["closing"], closing)

    def test_first_and_last_dates_in_any_order(self) -> None:
        got = read(sgml(account(tran("20261120") + tran("20261103") + tran("20261111"))))
        self.assertEqual((got["first_date"], got["last_date"], got["date_order"]), ("2026-11-03", "2026-11-20", None))

    def test_pending_transactions_are_not_on_the_statement(self) -> None:
        pending = "<BANKTRANLISTP><DTASOF>20261130" + tran(amount="-99.00").replace("STMTTRN>", "STMTTRNP>") + "</BANKTRANLISTP>"
        self.assertEqual([x["amount"] for x in read(sgml(account(tran(), pending + BALANCE)))["lines"]], [-10.0])

    def test_a_corrected_transaction_is_counted_once(self) -> None:
        def record(number: str, amount: str, rest: str = "") -> str:
            return tran(amount=amount, rest=rest).replace("<FITID>1", f"<FITID>{number}")
        got = read(sgml(account(
            record("A", "-10.00") + record("B", "-20.00") + record("C", "-30.00")
            + record("D", "-11.00", "<CORRECTFITID>A<CORRECTACTION>REPLACE")
            + record("E", "-20.00", "<CORRECTFITID>B<CORRECTACTION>DELETE")
            + record("C", "-33.00", "<CORRECTFITID>C<CORRECTACTION>REPLACE"))))
        self.assertEqual([x["amount"] for x in got["lines"]], [-11.0, -33.0])

    def test_two_accounts_are_refused(self) -> None:
        both = sgml(account(tran()), account(tran(amount="5.00"), number="00002222"))
        self.refused(both, "several_accounts", "2 statements", "…1111, …2222", "one account at a time")
        card = ("<CCSTMTTRNRS><CCSTMTRS><CURDEF>USD<CCACCTFROM><ACCTID>3333</CCACCTFROM></CCSTMTRS></CCSTMTTRNRS>")
        self.refused(sgml(account(tran()), card), "several_accounts", "…1111, …3333")

    def test_a_file_with_nothing_to_reconcile_is_refused(self) -> None:
        self.refused(sgml(account("")), "no_transactions", "no transactions")
        self.refused(sgml(account(tran(amount="0.00"))), "no_transactions")
        self.refused(sgml("<STMTTRNRS><STATUS><CODE>2003<SEVERITY>ERROR</STATUS></STMTTRNRS>"), "not_a_statement")
        self.refused(sgml("<INVSTMTRS><INVTRANLIST><INVBANKTRAN>" + tran() + "</INVBANKTRAN></INVTRANLIST></INVSTMTRS>"),
                     "not_a_statement")


class Damaged(Ofx):
    def test_a_file_that_is_not_whole_is_refused(self) -> None:
        whole = sgml(account(tran() + tran(amount="5.00")))
        for tag in ("</STMTTRN>", "</BANKTRANLIST>", "</LEDGERBAL>", "</STMTRS>", "</OFX>"):
            with self.subTest(cut_before=tag):
                self.refused(whole[:whole.index(tag)], "unreadable_file", "damaged or was cut short")
            with self.subTest(without=tag):
                self.refused(whole.replace(tag, "", 1), "unreadable_file", "damaged or was cut short")
        self.refused(whole.replace("<STMTTRN>", "", 1), "unreadable_file", "damaged or was cut short")
        self.refused(whole.replace("</STMTTRN>", ""), "unreadable_file", "damaged or was cut short")
        for text in (xml()[:-20], xml("<NAME>A & B</NAME>"), xml("<NAME>SHOP"), xml().replace("UTF-8", "no-such-code")):
            self.refused(text, "unreadable_file", "damaged or was cut short")

    def test_deep_nesting_does_not_exhaust_the_reader(self) -> None:
        deep = "<A>" * 100_000 + "</A>" * 100_000
        self.assertEqual(read(sgml(deep, account(tran())))["lines"][0]["amount"], -10.0)
        self.assertEqual(read(xml().replace("<BANKMSGSRSV1>", deep + "<BANKMSGSRSV1>"))["lines"][0]["amount"], -10.0)
        self.refused(HEADER + "<OFX>" * 100_000, "unreadable_file")

    def test_a_document_type_is_refused_before_anything_in_it_is_read(self) -> None:
        # the first is defined in the file itself: a parser that fetches nothing would still have expanded it
        for name, entity in (("internal", '<!ENTITY x "EXPANDED">'),
                             ("external", f'<!ENTITY x SYSTEM "{Path(__file__).resolve().as_uri()}">'),
                             ("growing", '<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;"><!ENTITY x "&b;&b;&b;&b;">')):
            for encoding in ("UTF-8", "UTF-16"):
                with self.subTest(name=name, encoding=encoding):
                    text = xml("<NAME>&x;</NAME>", f"<!DOCTYPE OFX [{entity}]>").replace("UTF-8", encoding)
                    self.refused(text.encode(encoding), "unreadable_file", "DOCTYPE")
        self.refused(xml(before='<!DOCTYPE OFX SYSTEM "ofx.dtd">'), "unreadable_file", "DOCTYPE")
        # 1.x is not given to an XML parser: an entity in it is only text
        self.assertEqual(one(tran(rest="<NAME>&x;"))["description"], "&x;")


class WhichReader(Ofx):
    def test_ofx_is_known_by_what_it_holds(self) -> None:
        whole = sgml(account(tran()))
        for name in ("statement.ofx", "STATEMENT.QFX", "statement.txt", "download"):
            for text in (whole, whole.replace("\n", "\r\n"), "\n" + whole, whole[whole.index("<OFX>"):], xml(), "\n" + xml()):
                with self.subTest(name=name, text=text[:20]):
                    self.assertEqual(read(text, name)["lines"][0]["amount"], -10.0)

    def test_another_file_called_ofx_is_told_so(self) -> None:
        for text in ("", "Date,Amount\n2026-11-02,5.00\n", "<html><body>Sign in</body></html>"):
            self.refused(text, "unreadable_file", "not an OFX or QFX file")

    def test_a_table_is_still_read_as_a_table(self) -> None:
        got = read("Date,Description,Amount\n2026-11-02,OFXHEADER:100 <OFX>,5.00\n", "statement.csv")
        self.assertEqual([(x["amount"], x["description"]) for x in got["lines"]], [(5.0, "OFXHEADER:100 <OFX>")])
        self.refused("<?xml version='1.0'?><Document/>", "not_a_statement", name="statement.txt")
        self.refused("x", "unsupported_file", name="statement.pdf")


if __name__ == "__main__":
    unittest.main()
