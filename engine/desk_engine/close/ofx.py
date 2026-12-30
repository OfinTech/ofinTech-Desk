"""Bank and credit card statements in OFX (Open Financial Exchange) and QFX, the same format with a few tags added.

Two ways of writing one structure: 1.x is SGML, where an element may have no closing tag and only the aggregates
that hold others must be closed; 2.x is XML. Both are read into the same small tree and everything after that is
shared. Section numbers below are those of the OFX 2.2 specification.

The file comes from outside. A document type declaration is refused, so no entity is ever defined, expanded or
fetched, and a file that is cut short or whose tags do not close is refused rather than read in part.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from typing import Any
from xml.parsers import expat

from ..errors import Invalid
from .bankfile import to_places

#: Statements the reader takes, and the others it has to know to see that a file covers more than one account.
READ = {"STMTRS", "CCSTMTRS"}
STATEMENTS = READ | {"INVSTMTRS", "LOANSTMTRS"}
#: Tags that hold other tags. In 1.x one of these without its closing tag is damage, not an empty element.
HOLDS = STATEMENTS | {"OFX", "BANKTRANLIST", "BANKTRANLISTP", "STMTTRN", "STMTTRNP", "LEDGERBAL", "AVAILBAL", "PAYEE",
                      "CURRENCY", "ORIGCURRENCY", "BANKACCTFROM", "CCACCTFROM"}
MAX_ELEMENTS = 1_500_000

_UTF16 = (b"\xff\xfe", b"\xfe\xff")
_START = re.compile(r"OFXHEADER\s*:|<OFX>|<\?(?:xml|OFX)\b.*?<OFX\b", re.I | re.S)
_TAG = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9._-]*)\s*>")
_CODE_PAGE = re.compile(r"CHARSET\s*:\s*(?:CP|WINDOWS-)?(125[0-8])(?!\d)", re.I)
_LATIN_1 = re.compile(r"CHARSET\s*:\s*(?:ISO-)?8859-1(?!\d)", re.I)
_ESCAPE = re.compile(r"&(?:amp|lt|gt|quot|apos|nbsp|#\d{1,7}|#x[0-9a-f]{1,6});", re.I)
# YYYYMMDDHHMMSS.XXX[gmt offset:tz name], with parts left out from the right (3.2.8.1)
_DATE = re.compile(r"(\d{4})(\d\d)(\d\d)(?:\d\d(?:\d\d(?:\d\d(?:\.\d+)?)?)?)?\s*(?:\[[^\]]*\])?", re.ASCII)
# A decimal point or a decimal comma, and never a mark between thousands (3.2.9.1)
_AMOUNT = re.compile(r"[+-]?(?:\d{1,15}(?:[.,]\d{0,15})?|[.,]\d{1,15})", re.ASCII)


class _Node:
    __slots__ = ("children", "name", "value")

    def __init__(self, name: str, value: str = "") -> None:
        self.name, self.value = name, value
        self.children: list[_Node] | None = None

    def all(self, name: str) -> Iterator[_Node]:
        return (c for c in self.children or () if c.name == name)

    def get(self, *path: str) -> str:
        """The text of the element at the end of ``path``, or "" when it is not there."""
        node: _Node | None = self
        for name in path:
            node = next(node.all(name), None) if node is not None else None
        return " ".join(node.value.split()) if node is not None else ""


class _Tree:
    """Puts the tags of either version together, and refuses what cannot be a whole file."""

    def __init__(self) -> None:
        self.root = _Node("")
        self.open = [self.root]
        self.count = 0

    def add(self, name: str, value: str = "") -> _Node:
        self.count += 1
        if self.count > MAX_ELEMENTS:
            raise Invalid("This OFX file is too large to be read as one statement.", code="unreadable_file")
        node, parent = _Node(name, value), self.open[-1]
        if parent.children is None:
            parent.children = []
        parent.children.append(node)
        return node

    def start(self, name: str) -> None:
        self.open.append(self.add(name))

    def end(self, name: str) -> None:
        if self.open[-1].name != name:
            raise _damaged()
        self.open.pop()

    def done(self) -> _Node:
        if len(self.open) != 1:
            raise _damaged()
        return self.root


def _damaged() -> Invalid:
    return Invalid("This OFX file is damaged or was cut short: its tags do not close. Download it from the bank again.",
                   code="unreadable_file")


def _head(data: bytes) -> str:
    head = data[:4096]
    return head.decode("utf-16" if head.startswith(_UTF16) else "latin-1", "replace").lstrip("\ufeffï»¿ \t\r\n")


def is_ofx(data: bytes, filename: str) -> bool:
    """By what the file holds, because banks also save it as .txt; by its name only so that a file called .ofx
    that is something else is told so."""
    return bool(_START.match(_head(data))) or filename.lower().endswith((".ofx", ".qfx"))


def _xml(data: bytes) -> _Node:
    tree, text = _Tree(), []

    def start(name: str, _: Any) -> None:
        text.clear()
        tree.start(name.upper())

    def end(name: str) -> None:
        node = tree.open[-1]
        if node.children is None:
            node.value = "".join(text)
        text.clear()
        tree.end(name.upper())

    def doctype(*_: Any) -> None:
        raise Invalid("This file declares a document type (DOCTYPE), which an OFX statement does not need. It was "
                      "not read.", code="unreadable_file")

    parser = expat.ParserCreate()
    parser.buffer_text = True
    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.CharacterDataHandler = text.append
    parser.StartDoctypeDeclHandler = doctype       # called before anything the declaration holds is read
    if not data.startswith(_UTF16):
        # The specification asks for &nbsp; at the ends of a value (2.3.1.1) and XML does not know it by name.
        data = data.lstrip().replace(b"&nbsp;", b"&#160;")
    try:
        parser.Parse(data, True)
    except (expat.ExpatError, LookupError, ValueError) as exc:     # not well formed, or an encoding nobody knows
        raise _damaged() from exc
    return tree.done()


def _sgml_text(data: bytes) -> str:
    """The characters of a 1.x file, by the ENCODING and CHARSET lines of its header."""
    if data.startswith(_UTF16):
        return data.decode("utf-16", "replace")
    header = data[:data.find(b"<")].decode("latin-1") if b"<" in data[:4096] else ""
    if not re.search(r"ENCODING\s*:\s*(?:UTF-?8|UNICODE)", header, re.I):
        page = _CODE_PAGE.search(header)
        if page:
            return data.decode(f"cp{page[1]}", "replace")
        if _LATIN_1.search(header):
            return data.decode("cp1252", "replace")        # the same letters, and the marks Windows adds to them
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _sgml(data: bytes) -> _Node:
    text = _sgml_text(data)
    closed = {m[2].upper() for m in _TAG.finditer(text) if m[1]}
    tree = _Tree()
    tag = _TAG.search(text)
    written = ""                                   # the element just read, whose closing tag may follow
    while tag:
        after = _TAG.search(text, tag.end())
        name = tag[2].upper()
        if tag[1]:
            if name != written:
                tree.end(name)
            written = ""
        else:
            value = text[tag.end():after.start() if after else len(text)].strip()
            if name not in HOLDS and (value or name not in closed):
                # An element, with text or with none: <MEMO> alone on its line does not hold what comes after it.
                # Unescaped once, after the tags are found, so "&lt;" in a name is a character and never a tag.
                tree.add(name, _ESCAPE.sub(lambda m: html.unescape(m[0].lower()), value))
                written = name
            else:
                tree.start(name)
                written = ""
        tag = after
    return tree.done()


def _date(text: str) -> date | None:
    """The day as the bank wrote it. The time and the zone after it are not used to move it to another zone: a
    payment posted at 23:30 in New York was posted that day there (3.2.8.4), whatever day it was in Greenwich."""
    m = _DATE.fullmatch(text)
    if not m or not 1900 <= int(m[1]) <= 2200:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None


def _amount(text: str, places: int) -> float | None:
    """The figure to the decimals the close keeps, worked out in decimal and handed over as every other reader hands it."""
    if not _AMOUNT.fullmatch(text):
        return None
    return to_places(Decimal(text.replace(",", ".")), places)


def _description(tran: _Node) -> str:
    name, memo = tran.get("NAME") or tran.get("PAYEE", "NAME"), tran.get("MEMO")
    # The name has room for 32 characters, so many banks write it again in full at the start of the memo.
    if memo.casefold().startswith(name.casefold()):
        return memo[:200]
    return (f"{name} - {memo}" if memo and memo.casefold() not in name.casefold() else name)[:200]


def _statement(root: _Node) -> _Node:
    """The one statement in the file."""
    found, todo = [], [root]
    while todo:
        node = todo.pop()
        if node.name in STATEMENTS:
            found.append(node)
        else:
            todo.extend(reversed(node.children or ()))
    if len(found) > 1:
        ends = [(s.get("BANKACCTFROM", "ACCTID") or s.get("CCACCTFROM", "ACCTID") or s.get("INVACCTFROM", "ACCTID")
                 or s.get("LOANACCTFROM", "LOANACCTID"))[-4:] for s in found[:10]]
        accounts = ", ".join(f"…{e}" for e in ends if e)
        raise Invalid(f"This file holds {len(found)} statements{f' (accounts {accounts})' if accounts else ''}. The "
                      "close reads one account at a time: download the statement of one account and add that file.",
                      code="several_accounts")
    if not found or found[0].name not in READ:
        raise Invalid("No bank or credit card statement was found in this OFX file.", code="not_a_statement")
    return found[0]


def _corrected(trans: list[_Node]) -> set[int]:
    """The transactions a later record of the same file replaces or deletes, and the records that only delete one
    (11.4.4.1). They are by position, because a record may keep the number of the one it corrects."""
    corrects = {t.get("CORRECTFITID"): n for n, t in enumerate(trans) if t.get("CORRECTFITID")}
    return {n for n, t in enumerate(trans)
            if t.get("CORRECTACTION").upper() == "DELETE" or corrects.get(t.get("FITID"), n) != n}


def read_ofx(data: bytes, places: int = 2) -> dict[str, Any]:
    """What ``read_statement`` returns for a table, read from the file's own fields: posted transactions only, the
    amount with the sign it is written with, and the ledger balance as the closing balance on its own date."""
    from ..data.importer import MAX_ROWS

    if not _START.match(_head(data)):
        raise Invalid("This is not an OFX or QFX file.", code="unreadable_file")
    st = _statement(_xml(data) if _head(data).startswith("<?") else _sgml(data))
    trans = [t for group in st.all("BANKTRANLIST") for t in group.all("STMTTRN")]
    if len(trans) > MAX_ROWS:
        raise Invalid(f"This statement has more than {MAX_ROWS:,} transactions.", code="unreadable_file")
    lines: list[dict[str, Any]] = []
    skip = _corrected(trans)
    for n, tran in enumerate(trans):
        if n in skip:
            continue
        posted, amount = _date(tran.get("DTPOSTED")), _amount(tran.get("TRNAMT"), places)
        if posted is None or amount is None:
            # A line left out in silence would come back as a difference nobody can find.
            what, tag = ("date", "DTPOSTED") if posted is None else ("amount", "TRNAMT")
            raise Invalid(f"The {what} of transaction {n + 1} in this OFX file could not be read: "
                          f"“{tran.get(tag)[:40]}”.", code="unreadable_file")
        currency = tran.get("CURRENCY", "CURSYM").upper()
        if currency and currency != st.get("CURDEF").upper():
            # With CURRENCY the amount has not been converted; with ORIGCURRENCY it has (5.2).
            raise Invalid(f"Transaction {n + 1} in this OFX file is in {currency[:3]} and not in the statement's "
                          "currency, so the lines cannot be added up.", code="mixed_currencies")
        if amount:
            lines.append({"id": f"s{n + 1}", "row": n + 1, "date": posted.isoformat(), "amount": amount,
                          "description": _description(tran), "balance": None})
    if not lines:
        raise Invalid("This OFX file has no transactions: the bank sent a statement with nothing on it.",
                      code="no_transactions")
    as_of, balance = _date(st.get("LEDGERBAL", "DTASOF")), _amount(st.get("LEDGERBAL", "BALAMT"), places)
    closing = {"date": as_of.isoformat(), "amount": balance} if as_of and balance is not None else None
    return {"sheet": "OFX", "header_row": None, "lines": lines, "closing": closing,
            "first_date": min(x["date"] for x in lines), "last_date": max(x["date"] for x in lines),
            "date_order": None}
