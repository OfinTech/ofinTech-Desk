"""Bank statements in ISO 20022 camt.053 (issue #128).

Two whole files are fixtures and are also read by the corpus test, which holds their totals and dates; their
descriptions are held here. The rest are small files, each about one rule. What is expected was worked out from the
ISO 20022 definitions and by hand, not taken from what the reader returned.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from desk_engine.close.statement import read_statement
from desk_engine.errors import Invalid

CORPUS = Path(__file__).resolve().parents[2] / "fixtures" / "statements"


def bal(code: str, amount: str, side: str = "CRDT", day: str = "2026-11-30", sub: str = "", ccy: str = "EUR") -> str:
    sub = f"<SubTp><Cd>{sub}</Cd></SubTp>" if sub else ""
    return (f'<Bal><Tp><CdOrPrtry><Cd>{code}</Cd></CdOrPrtry>{sub}</Tp><Amt Ccy="{ccy}">{amount}</Amt>'
            f"<CdtDbtInd>{side}</CdtDbtInd><Dt><Dt>{day}</Dt></Dt></Bal>")


def entry(amount: str = "10.00", side: str = "DBIT", rest: str = "", *, status: str = "BOOK", ccy: str = "EUR",
          booked: str = "<BookgDt><Dt>2026-11-10</Dt></BookgDt>") -> str:
    return (f'<Ntry><Amt Ccy="{ccy}">{amount}</Amt><CdtDbtInd>{side}</CdtDbtInd><Sts>{status}</Sts>{booked}{rest}</Ntry>')


def tx(rest: str) -> str:
    return f"<NtryDtls><TxDtls>{rest}</TxDtls></NtryDtls>"


def stmt(*inside: str, account: str = "00001111", ccy: str = "EUR", pages: str = "") -> str:
    return (f"<Stmt><Id>S</Id>{pages}<Acct><Id><Othr><Id>{account}</Id></Othr></Id><Ccy>{ccy}</Ccy></Acct>"
            f"{''.join(inside)}</Stmt>")


def doc(*statements: str, version: str = "02", pages: str = "", before: str = "", encoding: str = "UTF-8") -> str:
    return (f'<?xml version="1.0" encoding="{encoding}"?>{before}<Document xmlns="urn:iso:std:iso:20022:tech:xsd:'
            f'camt.053.001.{version}"><BkToCstmrStmt><GrpHdr><MsgId>M</MsgId>{pages}</GrpHdr>{"".join(statements)}'
            "</BkToCstmrStmt></Document>")


def paging(tag: str, number: str, last: str) -> str:
    return f"<{tag}><PgNb>{number}</PgNb><LastPgInd>{last}</LastPgInd></{tag}>"


def read(text: str | bytes, name: str = "statement.xml") -> dict[str, Any]:
    return read_statement(text.encode() if isinstance(text, str) else text, name)


def one(entry_: str) -> dict[str, Any]:
    lines = read(doc(stmt(entry_)))["lines"]
    assert len(lines) == 1, lines
    return lines[0]


class Camt(unittest.TestCase):
    def refused(self, text: str | bytes, code: str, *says: str, name: str = "statement.xml") -> None:
        with self.assertRaises(Invalid) as caught:
            read(text, name)
        self.assertEqual(caught.exception.code, code, caught.exception.message)
        for words in says:
            self.assertIn(words, caught.exception.message)


class Fixtures(Camt):
    def lines(self, path: str) -> list[tuple[str, float, str]]:
        got = read_statement((CORPUS / path).read_bytes(), Path(path).name)
        return [(x["date"][5:], x["amount"], x["description"]) for x in got["lines"]]

    def test_version_2(self) -> None:
        self.assertEqual(self.lines("nl/camt053-v2-batch/statement.xml"), [
            ("11-03", 2420.00, "TULPENHOF BV - Factuur 2026-118"), ("11-05", -1815.50, "DRUKKERIJ VOORBEELD - Order 77"),
            ("11-12", -4300.00, "SALARIES NOVEMBER"), ("11-16", -215.00, "OUDE REKENING BV - Nota 9"),
            ("11-17", 215.00, "OUDE REKENING BV - Nota 9"), ("11-30", -18.75, "BANK CHARGES NOVEMBER")])

    def test_version_8_a_statement_a_day_newest_first(self) -> None:
        self.assertEqual(self.lines("de/camt053-v8-daily/statement.xml"), [
            ("11-02", -850.00, "HAUSVERWALTUNG BEISPIEL - Miete November"), ("11-03", 1190.00, "MUSTERKUNDE GMBH - RE-2026-041"),
            ("11-30", -12.40, "KONTOFÜHRUNG"), ("11-30", 0.90, "HABENZINSEN")])


class Entries(Camt):
    def test_the_sign_is_the_marks_and_a_reversal_does_not_turn_it(self) -> None:
        for side, sign in (("CRDT", 1), ("DBIT", -1)):
            for reversal in ("", "<RvslInd>true</RvslInd>", "<RvslInd>false</RvslInd>"):
                with self.subTest(side=side, reversal=reversal):
                    self.assertEqual(one(entry("12.50", side, reversal))["amount"], sign * 12.5)

    def test_only_booked_entries_are_read_and_the_others_are_counted(self) -> None:
        def nested(code: str) -> str:
            return f"<Cd>{code}</Cd>"
        for way in (str, nested):
            with self.subTest(way=way):
                got = read(doc(stmt(bal("OPBD", "100.00"), entry("1.00", status=way("PDNG")),
                                    entry("2.00", status=way("BOOK")), entry("4.00", status=way("INFO")),
                                    entry("8.00", status=way("FUTR")), entry("16.00", status=way("PDNG")),
                                    bal("CLBD", "98.00"))))
                self.assertEqual([(x["row"], x["amount"]) for x in got["lines"]], [(2, -2.0)])
                self.assertEqual(got["left_out"], {"PDNG": 2, "INFO": 1, "FUTR": 1})
        self.assertEqual(read(doc(stmt(entry())))["left_out"], {})

    def test_a_status_nobody_knows_is_refused(self) -> None:
        for status in ("", "ACSC", "book", "<Prtry>BOOK</Prtry>"):
            with self.subTest(status=status):
                self.refused(doc(stmt(entry(), entry(status=status))), "unreadable_file", "Entry 2", "status")

    def test_the_day_is_the_one_the_bank_wrote(self) -> None:
        for booked in ("<Dt>2026-11-30</Dt>", "<Dt>2026-11-30+01:00</Dt>", "<Dt>2026-11-30Z</Dt>",
                       "<DtTm>2026-11-30T12:00:00</DtTm>", "<DtTm>2026-11-30T23:30:00.000-05:00</DtTm>",   # 1 December in Greenwich
                       "<DtTm>2026-11-30T00:15:00+01:00</DtTm>", "<DtTm>2026-11-30T08:00:00Z</DtTm>"):     # the first: 29 November
            with self.subTest(booked=booked):
                self.assertEqual(one(entry(booked=f"<BookgDt>{booked}</BookgDt><ValDt><Dt>2026-12-01</Dt></ValDt>"))["date"],
                                 "2026-11-30")
        self.assertEqual(one(entry(booked="<ValDt><Dt>2026-11-29</Dt></ValDt>"))["date"], "2026-11-29")

    def test_a_date_that_is_no_day_is_refused(self) -> None:
        for booked in ("<BookgDt><Dt>2026-11-31</Dt></BookgDt>", "<BookgDt><Dt>30.11.2026</Dt></BookgDt>", "",
                       "<BookgDt><Dt>20261130</Dt></BookgDt>", "<BookgDt><Dt></Dt></BookgDt><ValDt><Dt>2026-11-30</Dt></ValDt>"):
            with self.subTest(booked=booked):
                self.refused(doc(stmt(entry(), entry(booked=booked))), "unreadable_file", "date of entry 2")

    def test_an_amount_that_is_not_one_figure_is_refused(self) -> None:
        for amount in ("1,234.56", "12,50", "-12.50", "1E5", "NaN", "Infinity", ".", "9" * 19, ""):
            with self.subTest(amount=amount):
                self.refused(doc(stmt(entry(), entry(amount))), "unreadable_file", "amount of entry 2", amount[:40])
        for side in ("", "C", "crdt"):
            self.refused(doc(stmt(entry(), entry(side=side))), "unreadable_file", "amount of entry 2")
        for amount, read_ in (("1005", 1005.0), ("1.005", 1.01), ("1234.5", 1234.5), (".75", 0.75)):
            self.assertEqual(one(entry(amount, "CRDT"))["amount"], read_)

    def test_an_entry_of_nothing_is_left_out(self) -> None:
        got = read(doc(stmt(entry("0.00"), entry())))
        self.assertEqual([(x["id"], x["row"], x["amount"]) for x in got["lines"]], [("s2", 2, -10.0)])

    def test_another_currency_is_refused(self) -> None:
        self.refused(doc(stmt(entry(), entry(ccy="USD"))), "mixed_currencies", "Entry 2", "USD", "EUR")
        self.refused(doc(stmt(bal("CLBD", "10.00", ccy="USD"), entry())), "mixed_currencies", "USD", "EUR")
        # an amount the payment was made in, before the bank converted it, is not the entry's
        paid = tx('<AmtDtls><InstdAmt><Amt Ccy="USD">11.00</Amt></InstdAmt></AmtDtls>')
        self.assertEqual(one(entry(rest=paid))["amount"], -10.0)


class Words(Camt):
    def test_the_other_party_is_never_the_account_owner(self) -> None:
        for party in ("<{0}><Nm>{1}</Nm></{0}>", "<{0}><Pty><Nm>{1}</Nm></Pty></{0}>"):
            both = tx(f"<RltdPties>{party.format('Dbtr', 'WHO PAID')}{party.format('Cdtr', 'WHO WAS PAID')}</RltdPties>")
            for side, reversal, name in (("CRDT", "", "WHO PAID"), ("DBIT", "", "WHO WAS PAID"),
                                         ("CRDT", "<RvslInd>true</RvslInd>", "WHO WAS PAID"),
                                         ("DBIT", "<RvslInd>true</RvslInd>", "WHO PAID")):
                with self.subTest(party=party, side=side, reversal=reversal):
                    self.assertEqual(one(entry(side=side, rest=reversal + both))["description"], name)

    def test_name_and_remittance(self) -> None:
        name = "<RltdPties><Cdtr><Nm>SHOP</Nm></Cdtr></RltdPties>"
        for rest, text in ((tx(name + "<RmtInf><Ustrd>ORDER 7</Ustrd><Ustrd>PART 2</Ustrd></RmtInf>"), "SHOP - ORDER 7 PART 2"),
                           (tx(name + "<RmtInf><Strd><CdtrRefInf><Ref>REF 9</Ref></CdtrRefInf></Strd></RmtInf>"), "SHOP - REF 9"),
                           (tx(name) + "<AddtlNtryInf>CARD</AddtlNtryInf>", "SHOP"),
                           (tx("<RmtInf><Ustrd>ORDER 7</Ustrd></RmtInf>") + "<AddtlNtryInf>CARD</AddtlNtryInf>", "CARD - ORDER 7"),
                           ("<AddtlNtryInf>  MONTHLY\n FEE </AddtlNtryInf>", "MONTHLY FEE"), ("", ""),
                           (tx("<RmtInf><Ustrd>A &amp; B &lt;C&gt;</Ustrd></RmtInf>"), "A & B <C>")):
            with self.subTest(rest=rest):
                self.assertEqual(one(entry(rest=rest))["description"], text)
        self.assertEqual(len(one(entry(rest=f"<AddtlNtryInf>{'x' * 500}</AddtlNtryInf>"))["description"]), 200)

    def test_a_batch_is_one_line_of_the_booked_amount(self) -> None:
        def part(name: str, amount: str) -> str:
            return (f'<TxDtls><AmtDtls><TxAmt><Amt Ccy="EUR">{amount}</Amt></TxAmt></AmtDtls><RltdPties><Cdtr><Nm>{name}</Nm>'
                    "</Cdtr></RltdPties><RmtInf><Ustrd>ONE OF THEM</Ustrd></RmtInf></TxDtls>")
        batch = f"<NtryDtls>{part('A', '4.00')}{part('B', '3.00')}</NtryDtls><NtryDtls>{part('A', '3.00')}</NtryDtls>"
        line = one(entry(rest=batch))
        self.assertEqual((line["amount"], line["description"]), (-10.0, "A, B"))
        self.assertEqual(one(entry(rest=batch + "<AddtlNtryInf>WAGES</AddtlNtryInf>"))["description"], "WAGES")


class Balances(Camt):
    def test_the_closing_balance_is_the_booked_one_with_its_own_mark_and_date(self) -> None:
        got = read(doc(stmt(bal("CLAV", "70.00"), bal("ITBD", "71.00"), bal("PRCD", "100.00", day="2026-10-31"),
                            entry("180.25"), bal("CLBD", "80.25", "DBIT", "2026-11-29"), bal("FWAV", "72.00"))))
        self.assertEqual(got["closing"], {"date": "2026-11-29", "amount": -80.25})
        self.assertIsNone(read(doc(stmt(bal("CLAV", "70.00"), entry())))["closing"])

    def test_a_statement_that_does_not_add_up_is_refused_with_both_figures(self) -> None:
        good = (bal("OPBD", "1000.00"), entry("250.00"), entry("40.00", "CRDT"))
        self.assertEqual(read(doc(stmt(*good, bal("CLBD", "790.00"))))["closing"]["amount"], 790.0)
        self.refused(doc(stmt(*good, bal("CLBD", "790.01"))), "does_not_add_up", "790.00", "790.01", "1,000.00")
        self.refused(doc(stmt(*good, bal("CLBD", "790.00", "DBIT"))), "does_not_add_up", "790.00", "-790.00")
        self.refused(doc(stmt(bal("OPBD", "1000.00", "DBIT"), *good[1:], bal("CLBD", "790.00"))), "does_not_add_up")

    def test_the_closing_balance_of_the_day_before_is_an_opening_balance(self) -> None:
        before = bal("PRCD", "100.00", day="2026-10-31")
        self.assertEqual(read(doc(stmt(before, entry(), bal("CLBD", "90.00"))))["closing"]["amount"], 90.0)
        self.refused(doc(stmt(before, entry(), bal("CLBD", "91.00"))), "does_not_add_up", "90.00", "91.00")

    def test_it_is_added_up_as_written_and_not_as_rounded(self) -> None:
        # Bahrain and Kuwait write three decimals: 1.004 three times is 3.012, and as cents 3.00
        three = [entry("1.004", "CRDT", ccy="KWD")] * 3
        got = read(doc(stmt(bal("OPBD", "0", ccy="KWD"), *three, bal("CLBD", "3.012", ccy="KWD"), ccy="KWD")))
        self.assertEqual(([x["amount"] for x in got["lines"]], got["closing"]["amount"]), ([1.0] * 3, 3.01))
        self.refused(doc(stmt(bal("OPBD", "0", ccy="KWD"), *three, bal("CLBD", "3.010", ccy="KWD"), ccy="KWD")),
                     "does_not_add_up", "3.012", "3.010")

    def test_a_balance_for_every_day_of_one_statement(self) -> None:
        days = (bal("OPBD", "90.00", day="2026-11-11"), bal("CLBD", "85.00", day="2026-11-11"),
                bal("OPBD", "100.00", day="2026-11-10"), bal("CLBD", "90.00", day="2026-11-10"))
        for order in (days, days[::-1]):
            self.assertEqual(read(doc(stmt(*order, entry("10.00"), entry("5.00"))))["closing"],
                             {"date": "2026-11-11", "amount": 85.0})

    def test_a_balance_that_cannot_be_read_is_refused(self) -> None:
        self.refused(doc(stmt(entry(), bal("CLBD", "1,00"))), "unreadable_file", "closing balance", "1,00")
        self.refused(doc(stmt(entry(), bal("OPBD", "1.00", day="2026-02-30"))), "unreadable_file", "opening balance")


class SeveralStatements(Camt):
    first = stmt(bal("OPBD", "100.00", day="2026-11-10"), entry("10.00"), bal("CLBD", "90.00", day="2026-11-10"))
    second = stmt(bal("OPBD", "90.00", day="2026-11-11"), entry("5.00"), bal("CLBD", "85.00", day="2026-11-11"))

    def test_statements_that_follow_each_other_are_joined_in_either_order(self) -> None:
        for text in (doc(self.first, self.second), doc(self.second, self.first)):
            got = read(text)
            self.assertEqual([x["amount"] for x in got["lines"]], [-10.0, -5.0])
            self.assertEqual(got["closing"], {"date": "2026-11-11", "amount": 85.0})
        self.assertEqual(len({x["id"] for x in got["lines"]}), 2)

    def test_a_gap_between_two_statements_is_refused(self) -> None:
        late = stmt(bal("OPBD", "70.00", day="2026-11-12"), entry("5.00"), bal("CLBD", "65.00", day="2026-11-12"))
        self.refused(doc(self.first, late), "incomplete_statement", "90.00", "70.00")
        self.refused(doc(self.first, stmt(entry("5.00"))), "incomplete_statement", "no opening or closing balance")

    def test_the_same_statement_twice_is_refused(self) -> None:
        even = stmt(bal("OPBD", "100.00"), entry("10.00"), entry("10.00", "CRDT"), bal("CLBD", "100.00"))
        self.refused(doc(even, even), "incomplete_statement", "twice")

    def test_two_accounts_or_two_currencies_are_refused(self) -> None:
        self.refused(doc(self.first, stmt(entry(), account="00002222")), "several_accounts", "…1111 EUR, …2222 EUR")
        self.refused(doc(stmt(entry()), stmt(entry(ccy="USD"), ccy="USD")), "several_accounts", "…1111 EUR, …1111 USD")
        # in two messages of one file
        two = doc(self.first).replace("</Document>", "") + doc(stmt(entry(), account="00002222")).partition("<BkToCstmrStmt>")[2]
        self.refused(two.replace("</BkToCstmrStmt><GrpHdr>", "</BkToCstmrStmt><BkToCstmrStmt><GrpHdr>"), "several_accounts")

    def test_pages_are_joined_and_a_missing_one_is_refused(self) -> None:
        one_ = (bal("OPBD", "100.00"), entry("10.00"), bal("CLBD", "90.00", sub="INTM"))
        two = (bal("OPBD", "90.00", sub="INTM"), entry("5.00"), bal("CLBD", "85.00"))
        got = read(doc(stmt(*one_, pages=paging("StmtPgntn", "1", "false")), stmt(*two, pages=paging("StmtPgntn", "2", "true"))))
        self.assertEqual(([x["amount"] for x in got["lines"]], got["closing"]["amount"]), ([-10.0, -5.0], 85.0))
        self.refused(doc(stmt(*one_)), "incomplete_statement", "last page")
        self.refused(doc(stmt(*two)), "incomplete_statement", "first page")
        for tag in ("StmtPgntn", "MsgPgntn"):
            for number, last, says in (("1", "false", "last page"), ("2", "true", "first page"), ("00001", "true", "")):
                with self.subTest(tag=tag, number=number, last=last):
                    pages = paging(tag, number, last)
                    text = doc(self.first, pages=pages) if tag == "MsgPgntn" else doc(self.first.replace("<Acct>", pages + "<Acct>"))
                    if says:
                        self.refused(text, "incomplete_statement", says)
                    else:
                        self.assertEqual(len(read(text)["lines"]), 1)

    def test_a_statement_with_nothing_on_it_is_refused(self) -> None:
        empty = stmt(bal("OPBD", "90.00", day="2026-11-11"), bal("CLBD", "90.00", day="2026-11-11"))
        self.refused(doc(empty), "no_transactions")
        self.refused(doc(stmt(entry(status="PDNG"))), "no_transactions")
        self.refused(doc(), "not_a_statement")
        self.assertEqual(read(doc(self.first, empty))["closing"], {"date": "2026-11-11", "amount": 90.0})


class TheFile(Camt):
    def test_every_version_and_every_way_to_write_the_namespace(self) -> None:
        plain = doc(stmt(entry()))
        prefixed = plain.replace("xmlns=", "xmlns:a=").replace("</", "\0").replace("<", "<a:").replace("\0", "</a:").replace("<a:?", "<?")
        for text in (*(doc(stmt(entry()), version=v) for v in ("02", "04", "06", "08", "10", "13")), prefixed,
                     plain.replace(' xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02"', ""),
                     plain.replace("<Document", "<Envelope><Document").replace("</Document>", "</Document></Envelope>")):
            with self.subTest(text=text[:120]):
                self.assertEqual(read(text)["lines"][0]["amount"], -10.0)
                self.assertEqual(read("\ufeff \n" + text if "encoding" not in text else text, "download.txt")["lines"][0]["amount"], -10.0)

    def test_an_xml_file_in_its_own_encoding(self) -> None:
        for encoding in ("windows-1252", "ISO-8859-1", "UTF-16", "UTF-8"):
            with self.subTest(encoding=encoding):
                data = doc(stmt(entry(rest="<AddtlNtryInf>GEBÜHR</AddtlNtryInf>")), encoding=encoding).encode(encoding)
                self.assertEqual(read(data)["lines"][0]["description"], "GEBÜHR")

    def test_the_other_messages_are_named(self) -> None:
        for tag, number in (("BkToCstmrAcctRpt", "052"), ("BkToCstmrDbtCdtNtfctn", "054")):
            text = doc(stmt(entry())).replace("BkToCstmrStmt", tag).replace("camt.053", f"camt.{number}")
            self.refused(text, "not_a_statement", f"camt.{number}")
        self.refused("<?xml version='1.0'?><Document/>", "not_a_statement", "No camt.053")

    def test_a_file_that_is_not_whole_is_refused(self) -> None:
        whole = doc(stmt(entry(), entry()))
        for text in (whole[:-20], whole[:whole.rindex("<Ntry>")], whole.replace("</Ntry>", "", 1),
                     doc(stmt(entry(rest="<AddtlNtryInf>A & B</AddtlNtryInf>"))), whole.replace("UTF-8", "no-such-code"), ""):
            self.refused(text, "unreadable_file", "damaged or was cut short")

    def test_deep_nesting_does_not_exhaust_the_reader(self) -> None:
        deep = "<A>" * 100_000 + "</A>" * 100_000
        self.assertEqual(read(doc(stmt(entry(rest=deep))))["lines"][0]["amount"], -10.0)

    def test_a_document_type_is_refused_before_anything_in_it_is_read(self) -> None:
        # the first is defined in the file itself: a parser that fetches nothing would still have expanded it
        for name, entity in (("internal", '<!ENTITY x "EXPANDED">'),
                             ("external", f'<!ENTITY x SYSTEM "{Path(__file__).resolve().as_uri()}">'),
                             ("growing", '<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;"><!ENTITY x "&b;&b;&b;&b;">')):
            for encoding in ("UTF-8", "UTF-16"):
                with self.subTest(name=name, encoding=encoding):
                    text = doc(stmt(entry(rest="<AddtlNtryInf>&x;</AddtlNtryInf>")), encoding=encoding,
                               before=f"<!DOCTYPE Document [{entity}]>")
                    self.refused(text.encode(encoding), "unreadable_file", "DOCTYPE")
        self.refused(doc(stmt(entry()), before='<!DOCTYPE Document SYSTEM "camt.dtd">'), "unreadable_file", "DOCTYPE")

    def test_a_table_is_still_read_as_a_table(self) -> None:
        got = read("Date,Description,Amount\n2026-11-02,<BkToCstmrStmt> camt.053.001.02,5.00\n", "statement.csv")
        self.assertEqual([(x["amount"], x["description"]) for x in got["lines"]], [(5.0, "<BkToCstmrStmt> camt.053.001.02")])
        self.assertNotIn("left_out", got)


if __name__ == "__main__":
    unittest.main()
