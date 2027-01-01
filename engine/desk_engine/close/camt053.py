"""Bank statements in ISO 20022 camt.053 (BankToCustomerStatement, XML).

The message has been published in several versions, each with a namespace of its own. What the close needs has the
same name in all of them; two things moved: the status of an entry (``Sts`` held the code itself, now ``Sts/Cd`` does) and
the name of a party (``Dbtr/Nm``, now ``Dbtr/Pty/Nm``). Both places are read, so the version is not asked for. Definitions are those of the ISO 20022 Message Definition Report for camt.053.001.08.

The file comes from outside. A document type declaration is refused, so no entity is ever defined, expanded or
fetched.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date
from decimal import Decimal
from typing import Any
from xml.etree.ElementTree import Element, TreeBuilder
from xml.parsers import expat

from ..errors import Invalid
from .bankfile import Line, Part, describe, statement

MAX_ELEMENTS = 1_500_000
#: Entries that are not in the booked balance: not completed, for information only, booked with a later value.
NOT_BOOKED = {"PDNG", "INFO", "FUTR"}
#: The message of each kind, and what the ones that are not a statement are called.
MESSAGE = "BkToCstmrStmt"
OTHERS = {"BkToCstmrAcctRpt": "an account report of the day (camt.052)",
          "BkToCstmrDbtCdtNtfctn": "a debit and credit notification (camt.054)"}

_UTF16 = (b"\xff\xfe", b"\xfe\xff")
_KNOWN = re.compile(r"camt\.05[234]\.|<(?:[\w.-]+:)?BkToCstmr(?:Stmt|AcctRpt|DbtCdtNtfctn)\b")
# A date, or a date and a time; either may carry a zone (the ISODate and ISODateTime types)
_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?")
_AMOUNT = re.compile(r"\+?(?:\d{1,18}(?:\.\d{0,18})?|\.\d{1,18})")


def _damaged() -> Invalid:
    return Invalid("This camt.053 file is damaged or was cut short. Download it from the bank again.",
                   code="unreadable_file")


def is_camt(data: bytes, filename: str) -> bool:
    """By what the file holds, because banks also save it as .txt; by its name only so that another file called .xml
    is told what is read."""
    head = data[:4096].decode("utf-16" if data.startswith(_UTF16) else "latin-1", "replace").lstrip("\ufeffï»¿ \t\r\n")
    return head.startswith("<") and bool(_KNOWN.search(head)) or filename.lower().endswith(".xml")


def _tree(data: bytes) -> Element:
    """The document, with the namespace taken off every name."""
    tree, count = TreeBuilder(), 0

    def start(name: str, attributes: dict[str, str]) -> None:
        nonlocal count
        count += 1
        if count > MAX_ELEMENTS:
            raise Invalid("This camt.053 file is too large to be read as one statement.", code="unreadable_file")
        tree.start(name.rpartition(" ")[2], attributes)

    def doctype(*_: Any) -> None:
        raise Invalid("This file declares a document type (DOCTYPE), which a camt.053 statement does not need. It was "
                      "not read.", code="unreadable_file")

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.buffer_text = True
    parser.StartElementHandler = start
    parser.EndElementHandler = lambda name: tree.end(name.rpartition(" ")[2])
    parser.CharacterDataHandler = tree.data
    parser.StartDoctypeDeclHandler = doctype       # called before anything the declaration holds is read
    try:
        parser.Parse(data if data.startswith(_UTF16) else data.lstrip(), True)
    except (expat.ExpatError, LookupError, ValueError) as exc:     # not well formed, or an encoding nobody knows
        raise _damaged() from exc
    return tree.close()


def _text(node: Element | None, *paths: str) -> str:
    """The text at the first of ``paths`` that has any."""
    for path in paths:
        found = " ".join((node.findtext(path) or "").split()) if node is not None else ""
        if found:
            return found
    return ""


def _day(node: Element | None) -> date | None:
    """The day as the bank wrote it, from ``Dt`` or ``DtTm``. A time and a zone do not move it to another day."""
    m = _DATE.fullmatch(_text(node, "Dt", "DtTm"))
    try:
        return date.fromisoformat(m[1]) if m else None
    except ValueError:
        return None


def _signed(node: Element) -> Decimal | None:
    """``Amt`` with the sign of ``CdtDbtInd``, the only place the message gives one."""
    text, side = _text(node, "Amt"), _text(node, "CdtDbtInd")
    if not _AMOUNT.fullmatch(text) or side not in ("CRDT", "DBIT"):
        return None
    return Decimal(text) if side == "CRDT" else -Decimal(text)


def _currency(node: Element) -> str:
    amount = node.find("Amt")
    return (amount.get("Ccy") or "").strip().upper() if amount is not None else ""


def _name(party: Element | None) -> str:
    return _text(party, "Nm", "Pty/Nm", "Agt/FinInstnId/Nm")


def _description(entry: Element) -> str:
    """The other party and the remittance text; for a batch, what the bank says of it or the parties in it."""
    details = entry.findall("NtryDtls/TxDtls")
    # The debtor paid and the creditor was paid. A payment that comes back keeps the two as they were, so the other
    # party of money returned to this account is still the creditor.
    returned = _text(entry, "RvslInd").lower() in ("true", "1")
    other = "Dbtr" if (_text(entry, "CdtDbtInd") == "CRDT") != returned else "Cdtr"
    about = _text(entry, "AddtlNtryInf")
    names = list(dict.fromkeys(n for d in details if (n := _name(d.find(f"RltdPties/{other}")))))
    if len(details) != 1:
        return describe(about or ", ".join(names), "")
    tx = details[0]
    text = " ".join(u.text or "" for u in tx.findall("RmtInf/Ustrd")).strip() or _text(
        tx, "RmtInf/Strd/CdtrRefInf/Ref", "RmtInf/Strd/RfrdDocInf/Nb", "AddtlTxInf")
    return describe(names[0] if names else about, text)


def _entry(n: int, entry: Element, currency: str) -> Line:
    day = _day(entry.find("BookgDt")) if entry.find("BookgDt") is not None else _day(entry.find("ValDt"))
    amount = _signed(entry)
    if day is None or amount is None:
        # A line left out in silence would come back as a difference nobody can find.
        what, read = (("date", _text(entry, "BookgDt/Dt", "BookgDt/DtTm", "ValDt/Dt", "ValDt/DtTm")) if day is None
                      else ("amount", f"{_text(entry, 'Amt')} {_text(entry, 'CdtDbtInd')}".strip()))
        raise Invalid(f"The {what} of entry {n} in this camt.053 file could not be read: “{read[:40]}”.",
                      code="unreadable_file")
    if _currency(entry) != currency:
        raise Invalid(f"Entry {n} in this camt.053 file is in {_currency(entry)[:3] or 'no currency'} and not in "
                      f"{currency[:3]}, the statement's currency, so the lines cannot be added up.",
                      code="mixed_currencies")
    return Line(n, day, amount, _description(entry))


def _balances(stmt: Element) -> tuple[Element | None, Element | None]:
    """The booked balance the statement starts from and the one it ends on. A statement over several days may give
    them for each day: then the first and the last are meant."""
    dated: dict[str, list[tuple[date, Element]]] = {}
    for bal in stmt.findall("Bal"):
        code = _text(bal, "Tp/CdOrPrtry/Cd")
        if code not in ("OPBD", "PRCD", "CLBD"):
            continue                               # available, expected and interim balances are not the booked one
        day = _day(bal.find("Dt"))
        if day is None or _signed(bal) is None:
            raise Invalid(f"The {'closing' if code == 'CLBD' else 'opening'} balance in this camt.053 file could not "
                          f"be read: “{_text(bal, 'Amt')[:40]}”.", code="unreadable_file")
        dated.setdefault(code, []).append((day, bal))
    opening, closing = dated.get("OPBD") or dated.get("PRCD"), dated.get("CLBD")
    return (min(opening, key=lambda x: x[0])[1] if opening else None,
            # the last of those with the latest day
            max(reversed(closing), key=lambda x: x[0])[1] if closing else None)


def _page(stmt: Element, message: Element) -> tuple[bool, bool]:
    """Whether this is the first and whether it is the last page, by the page numbers of the message or of the
    statement itself."""
    first = last = True
    for pages in (message.find("GrpHdr/MsgPgntn"), stmt.find("StmtPgntn")):
        if pages is not None:
            first = first and _text(pages, "PgNb").lstrip("0") in ("", "1")
            last = last and _text(pages, "LastPgInd").lower() not in ("false", "0")
    return first, last


def read_camt053(data: bytes, places: int = 2) -> dict[str, Any]:
    """What ``read_statement`` returns for a table, read from the file's own fields: booked entries only, with the
    number of the others under ``left_out``."""
    from ..data.importer import MAX_ROWS

    root = _tree(data)
    messages = [root] if root.tag == MESSAGE else root.findall(f".//{MESSAGE}")
    if not messages:
        other = next((name for tag, name in OTHERS.items() if root.find(f".//{tag}") is not None), None)
        raise Invalid(f"This file is {other}, not a statement. Download the camt.053 statement of the month."
                      if other else "No camt.053 bank statement was found in this XML file.", code="not_a_statement")
    parts, n, left_out = [], 0, Counter[str]()
    for message, stmt in ((m, s) for m in messages for s in m.findall("Stmt")):
        opening, closing = _balances(stmt)
        currency = (_text(stmt, "Acct/Ccy") or next((_currency(x) for x in (closing, opening, stmt.find("Ntry"))
                                                     if x is not None), "")).upper()
        for bal in (opening, closing):
            if bal is not None and _currency(bal) != currency:
                raise Invalid(f"A balance in this camt.053 file is in {_currency(bal)[:3] or 'no currency'} and the "
                              f"account in {currency[:3]}.", code="mixed_currencies")
        first, last = _page(stmt, message)
        part = Part(_text(stmt, "Acct/Id/IBAN", "Acct/Id/Othr/Id"), currency,
                    _signed(opening) if opening is not None else None,
                    _signed(closing) if closing is not None else None,
                    _day(closing.find("Dt")) if closing is not None else None,
                    starts=first and (opening is None or _text(opening, "Tp/SubTp/Cd") != "INTM"),
                    ends=last and (closing is None or _text(closing, "Tp/SubTp/Cd") != "INTM"))
        for entry in stmt.findall("Ntry"):
            n += 1
            if n > MAX_ROWS:
                raise Invalid(f"This statement has more than {MAX_ROWS:,} entries.", code="unreadable_file")
            status = _text(entry, "Sts/Cd", "Sts")
            if status in NOT_BOOKED:
                left_out[status] += 1
            elif status == "BOOK":
                part.lines.append(_entry(n, entry, currency))
            else:
                raise Invalid(f"Entry {n} in this camt.053 file has a status that is not known: “{status[:40]}”. It "
                              "cannot be told whether it was booked.", code="unreadable_file")
        parts.append(part)
    if not parts:
        raise Invalid("No camt.053 bank statement was found in this XML file.", code="not_a_statement")
    return statement(parts, "camt.053", places) | {"left_out": dict(left_out)}
