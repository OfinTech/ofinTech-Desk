"""Provenance-aware check of the figures in an answer (audit finding AI-05).

Every figure the assistant states is classified by where it can be traced to:

* ``tool``     -- it matches a figure in a tool result (ledger, dataset, calculator): verified;
* ``derived``  -- it is the sum, difference, ratio or change of two *verified figures stated in the same answer*,
                  recomputed here exactly: verified;
* ``document`` -- it is in a text somebody wrote that a tool read (``TEXT_TOOLS``: a document, an e-mail, ...), or is
                  worked out from such a figure, and is in no other tool result: it was read, in words that may be
                  anybody's, and it is *not* from the books. It is named as that, and not as unsupported;
* ``memory``   -- it matches a memory a person approved: shown as consulted memory;
* ``user``     -- it appears only in the user's own messages: the user's figure, *not* checked against the books;
* ``conversation`` -- it appears only in what a search of earlier conversations returned: somebody, a person or a
                  model, said it before. That it was said is not evidence, so it is *not* verified;
* ``unsupported`` -- none of the above: the model produced it without evidence.

Matching is deterministic and unit-aware, and its tolerance comes from the figures' own precision rather than from
a percentage: "45,000.00" must agree with its source to the cent, "1.2m" to the nearest 50,000, "45.2%" to 0.05 of a
point. A percentage is compared with percentages (or with a plain fraction, 0.452), never with a ratio ("0.45×"), a
count of days or an amount. Counts below 100 are checked when they carry a unit (days, invoices, months, ...).

A calculator's result counts as a tool result only when every number that went into it has a source of its own (a
result of another tool, the user's messages, an approved memory, an earlier sound calculation) or is a plain
constant of arithmetic (12 months, 100 per cent, 365 days). A rate or a base the model supplied itself makes the
result ``unsupported``: the sum is right and what it was a sum of came from nowhere.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import combinations
from math import isfinite
from typing import Any

from ..textnorm import western_figures

COUNT_UNITS = ("days", "day", "months", "month", "weeks", "week", "years", "year", "invoices", "invoice", "bills",
               "bill", "customers", "customer", "suppliers", "supplier", "vendors", "vendor", "transactions",
               "transaction", "entries", "entry", "lines", "line", "accounts", "account", "orders", "order",
               "employees", "employee", "items", "item", "payments", "payment", "times", "periods", "period")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_SCALE_WORDS = {
    1e3: ("ألف", "الف", "ألفا", "الفا", "آلاف", "الاف"),
    1e6: ("مليون", "مليونا", "ملايين"),
    1e9: ("مليار", "مليارا", "مليارات"),
}
ARABIC_SCALES = {word: scale for scale, words in _SCALE_WORDS.items() for word in words}

# Where a figure may start. Not inside a Latin word, an id, a date or a time ("INV-1104", "Q3", "v1.2") -- and
# not in the middle of another figure. Two things this used to get wrong, both seen on 23 Nov 2026 in Arabic answers:
#  * Arabic writes "and" and "by" as one letter joined to the next word, so "و79,605.55" is the figure 79,605.55
#    with "and" in front of it. The old test was "not after any letter", which refused to start there...
#  * ...and then started three characters later, after the comma, and reported the unknown figure "605.55".
#    A correct answer was marked "check before relying on" for a number nobody wrote. Never start after "digit,".
_NUM = re.compile(
    r"(?<![A-Za-z0-9_.\-/:])(?<!\d,)"
    r"(?P<neg>[-−(])?"
    r"(?P<cur>[$€£¥]|USD|EUR|GBP|SAR|AED|QAR|KWD|BHD|OMR|EGP)?\s?"
    r"(?P<num>\d{1,3}(?:,\d{3})+|\d+)(?P<dec>\.\d+)?"
    r"(?P<suf>\s?(?:%|٪|percent\b|per cent\b|pct\b|bn\b|billion\b|million\b|m\b|k\b|x(?![\w])|×"
    r"|(?:" + "|".join(ARABIC_SCALES) + r")\b))?"
    r"(?P<unit>\s+(?:" + "|".join(COUNT_UNITS) + r")\b)?"
    r"(?![\w/]|\.\d|-\d)",
    re.I)
_DATE = re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{1,2}:\d{2}\b")
_CITE = re.compile(r"\[\d+\]")
_LIST = re.compile(r"(?m)^\s*\d+[.)]\s")


@dataclass
class Figure:
    raw: str
    value: float          # in natural units: 45.2% -> 45.2 (percent points); 1.2m -> 1,200,000
    kind: str             # percent | ratio | count | amount
    half_unit: float      # half of the last digit shown: the rounding the figure can carry
    start: int = 0
    unit: str = ""        # for counts: the unit word, singular ("day", "invoice")
    provenance: str = ""
    via: dict[str, Any] = field(default_factory=dict)


def _singular(unit: str) -> str:
    if unit in ("entries",):
        return "entry"
    return unit[:-1] if unit.endswith("s") and unit not in ("times",) else unit


def parse(text: str, *, evidence: bool = False) -> list[Figure]:
    """The figures in a text. In an answer, a bare number under 100 is a list number or a step and is left alone;
    in evidence it is kept as kind ``small``, so that "4 items" in an answer can be traced to "4 found" in a tool
    result (it was reported as unknown on 24 Nov 2026). A ``small`` figure supports counts only, never an amount,
    a percentage or a ratio."""
    text = text or ""
    masked = _DATE.sub(lambda m: " " * len(m.group(0)), text)
    masked = _CITE.sub(lambda m: " " * len(m.group(0)), masked)
    masked = _LIST.sub(lambda m: " " * len(m.group(0)), masked)
    plain = western_figures(masked)
    out: list[Figure] = []
    for m in _NUM.finditer(plain):
        whole = m.group("num").replace(",", "")
        dec = m.group("dec") or ""
        suf = (m.group("suf") or "").strip().lower()
        unit = (m.group("unit") or "").strip().lower()
        decimals = len(dec) - 1 if dec else 0
        try:
            value = float(whole + dec)
        except ValueError:
            continue
        scale = {"k": 1e3, "m": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9, **ARABIC_SCALES}.get(suf, 1.0)
        if suf in ("%", "٪", "percent", "per cent", "pct"):
            kind = "percent"
        elif suf in ("x", "×"):
            kind = "ratio"
        elif unit:
            kind = "count"
        else:
            kind = "amount"
        after = masked[m.end():m.end() + 12].lower().lstrip()
        before = masked[max(0, m.start() - 12):m.start()].lower()
        # dates written in words ("31 October", "October 31", "Q3 2026" is masked by the year rule below)
        if kind == "amount" and (after[:3] in MONTHS or any(before.rstrip().endswith(mo) or before.rstrip().endswith(mo + ".")
                                                          for mo in MONTHS)) and value <= 31 and not dec:
            continue
        if kind == "amount" and not dec and "," not in m.group("num") and scale == 1.0 and 1900 <= value <= 2100:
            continue                                   # a year
        if kind == "amount" and not dec and scale == 1.0 and value < 100 and not m.group("cur"):
            if not evidence:
                continue                               # small counts, list numbers, steps: no unit, nothing to check
            kind = "small"
        sign = -1.0 if m.group("neg") else 1.0
        out.append(Figure(raw=masked[m.start():m.end()].strip(), value=sign * value * scale, kind=kind,
                          half_unit=0.5 * (10 ** -decimals) * scale, start=m.start(),
                          unit=_singular(unit)))
    return out


def _close(a: Figure, e: Figure, e_value: float, e_half: float) -> bool:
    tol = max(a.half_unit, e_half) + 1e-9 * max(1.0, abs(e_value))
    return abs(abs(a.value) - abs(e_value)) <= tol


def matches(a: Figure, e: Figure) -> bool:
    """Same figure, allowing for the rounding either side shows; units must agree."""
    if a.kind == "percent":
        if e.kind == "percent":
            return _close(a, e, e.value, e.half_unit)
        if e.kind == "amount" and abs(e.value) <= 10 and e.half_unit <= 0.005:
            return _close(a, e, e.value * 100, e.half_unit * 100)      # a plain fraction such as 0.4523
        return False
    if a.kind == "ratio":
        return e.kind in ("ratio", "amount") and _close(a, e, e.value, e.half_unit)
    if a.kind == "count":
        # 5 days is not 5 customers: a count matches a plain number or a count of the same unit
        return ((e.kind in ("amount", "small") or (e.kind == "count" and e.unit == a.unit))
                and _close(a, e, e.value, e.half_unit))
    # an amount: amounts, counts and ratios written as plain numbers; never a percentage
    return e.kind in ("amount", "count", "ratio") and _close(a, e, e.value, e.half_unit)


def _derived(a: Figure, verified: list[Figure]) -> dict[str, Any] | None:
    """Is ``a`` the exact result of one operation on two verified figures stated in the same answer?"""
    pool = [f for f in verified if f is not a and f.kind in ("amount", "count")][:40]
    for x, y in combinations(pool, 2):
        for p, q in ((x, y), (y, x)):
            cands: list[tuple[str, float, float]] = []
            if a.kind in ("amount", "count"):
                cands += [("sum", p.value + q.value, p.half_unit + q.half_unit),
                          ("difference", p.value - q.value, p.half_unit + q.half_unit)]
            if a.kind == "percent" and q.value:
                cands += [("share", p.value / q.value * 100, 0.0), ("change", (p.value - q.value) / abs(q.value) * 100, 0.0)]
            if a.kind == "ratio" and q.value:
                cands.append(("ratio", p.value / q.value, 0.0))
            for op, val, half in cands:
                if (op in ("sum", "difference") and a.kind == p.kind == q.kind == "amount"
                        and max(a.half_unit, p.half_unit, q.half_unit) <= 0.005):
                    # Cent-precision amounts are exact. Do not accumulate rounding or scale a float tolerance.
                    if not all(isfinite(f.value) for f in (a, p, q)):
                        continue
                    actual, first, second = (Decimal(str(f.value)) for f in (a, p, q))
                    expected = first + second if op == "sum" else first - second
                    matched = abs(actual) == abs(expected)
                else:
                    matched = abs(abs(a.value) - abs(val)) <= a.half_unit + half + 1e-9 * max(1.0, abs(val))
                if matched:
                    return {"op": op, "of": [p.raw, q.raw]}
    return None


# --- what went into a calculation ---------------------------------------------------------------------------------
# Numbers that arithmetic itself supplies: small whole numbers (a count of months, a list of three), and the
# constants of percentages, years and thousands. Anything else a calculator is given must have been read somewhere.
CONSTANTS = {24.0, 28.0, 29.0, 30.0, 31.0, 52.0, 60.0, 90.0, 91.25, 100.0, 180.0, 360.0, 365.0, 366.0, 1000.0, 1_000_000.0}


# The calculators that take any figures at all ("figures you already have, copied exactly"). The financial
# calculators (NPV, loan schedules, depreciation) take parameters a person chooses, and are not held to this.
PLAIN_CALCULATORS = {"calc_arithmetic", "calc_what_if"}


def is_calculator(name: str) -> bool:
    return name in PLAIN_CALCULATORS


# The tools whose answer is text that people, or other systems, wrote. A figure in it was read, but whoever wrote the
# text chose it: a contract states its own amount, and an e-mail can carry an instruction to repeat one. The check
# cannot tell those two apart and does not try; it says that the figure came from a text and not from the books.
# An MCP server's tools are not here: what they answer may well be a ledger.
TEXT_TOOLS = {"read_document", "search_documents", "check_invoice", "inspect_file", "gmail_search", "gmail_read",
              "webhook_events", "get_file_review"}

# The tools that answer with the model's own words: the memory it proposed, the title and the cells of a file it wrote.
# They are the source of nothing: a figure the model made up, or took from a text, would otherwise be found in the
# answer to its own call. Where such a figure came from is found where it was read, not where it was written.
ECHO_TOOLS = {"propose_memory", "create_workbook", "create_report", "edit_file"}

# The tools whose answer puts a number between quotation marks only if the call gave it, or if it was worked out from
# nothing else: the total of two costs added to a burn of zero, or a cash of zero less what is paid out.
GIVEN_TOOLS = {"cash_runway"}

# An answer that only says what is wrong with the arguments of the call. It quotes them and has read nothing.
_BAD_ARGUMENTS = ("Error: the arguments do not match", "Invalid query:", "Invalid widget ")
_CUT = 80                  # the length cash_runway cuts a change's label to
_QUOTED_NUMBER = re.compile(r"“(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?)”")


def _words(args: Any) -> list[str]:
    """Every text among a tool call's arguments that holds a digit."""
    if isinstance(args, str):
        text = args.strip()
        return [text] if any(c.isdigit() for c in text) else []
    if isinstance(args, (dict, list)):
        return [w for x in (args.values() if isinstance(args, dict) else args) for w in _words(x)]
    return []


def without_echo(answer: str, args: Any, name: str = "") -> str:
    """A tool's answer without the parts that only repeat what the call asked for.

    "No entry in the general ledger matches “50,543.90”" is not a figure read in the ledger: it is the model's own
    question. The tools put what they repeat between quotation marks, so an argument is left out where it stands there
    alone, and nowhere else: a figure that was looked up and found is in the answer again, outside them, and counts.
    A long text may be repeated cut to ``_CUT`` characters, and a number is repeated in the tool's own format: 50543.9
    comes back as “50,543.90”. In the answer of one of the ``GIVEN_TOOLS`` every quoted number is left out."""
    if answer.startswith(_BAD_ARGUMENTS):
        return ""
    words = set(_words(args))
    for text in sorted(words | {w[:_CUT].strip() for w in words}, key=len, reverse=True):
        answer = re.sub(rf"“\s*{re.escape(text)}\s*”|'\s*{re.escape(text)}\s*'", "“”", answer)
    numbers = _numbers(args)

    def is_given(m: re.Match[str]) -> bool:
        if name in GIVEN_TOOLS:
            return True
        shown = abs(float(m[1].replace(",", "")))
        half = 0.5 * 10 ** -len(m[2] or "")
        return any(abs(shown - abs(n)) <= half + 1e-9 * max(1.0, shown) for n in numbers)
    return _QUOTED_NUMBER.sub(lambda m: "“”" if is_given(m) else m[0], answer)


def _numbers(args: Any) -> list[float]:
    """Every number among a tool call's arguments (labels and other text are not read: a year in a label is not an
    input)."""
    if isinstance(args, bool):
        return []
    if isinstance(args, (int, float)):
        return [float(args)]
    if isinstance(args, dict):
        return [x for v in args.values() for x in _numbers(v)]
    if isinstance(args, (list, tuple)):
        return [x for v in args for x in _numbers(v)]
    return []


def _half(v: float) -> float:
    """Half of the last digit the number shows: 148083.31 -> 0.005, 0.561 -> 0.0005, 38000 -> 0.5."""
    text = repr(float(v))
    if "e" in text or "E" in text:
        return abs(v) * 1e-9
    decimals = len(text.split(".")[1]) if "." in text and not text.endswith(".0") else 0
    return 0.5 * 10 ** -decimals


def _sourced(v: float, evidence: list[Figure], derived: list[tuple[float, float]] = ()) -> bool:
    if abs(v) in CONSTANTS or (float(v).is_integer() and abs(v) <= 12):
        return True
    half = _half(v)
    for e in evidence:
        tol = max(half, e.half_unit) + 1e-9 * max(1.0, abs(e.value))
        if abs(abs(v) - abs(e.value)) <= tol:
            return True
        if e.kind == "percent" and abs(abs(v) * 100 - abs(e.value)) <= e.half_unit + 1e-9:
            return True                                # 0.561 for "56.1%"
    return any(abs(abs(v) - abs(d)) <= max(half, dh) + 1e-6 for d, dh in derived)


# How far the search for a total goes: the longest run of a row that is added up (a year of months), and the most
# figures a row may have for its pairs to be tried. A row of a statement is at most 12 months and a year to date.
_RUN = 13
_ROW = 16


def row_derivations(texts: list[str]) -> list[tuple[float, float]]:
    """Figures one step from a single row of a table a tool showed, with the rounding each can carry: the total
    of a run of the row (a quarter of months, a year) and the difference of two of its figures (the change between
    two months, a loan repaid between two month-ends). A row is a line of a tool's text: the tools write a table
    one row to a line.

    Seen on 30 Nov 2026 in production: correct answers were shown "a calculation in this answer used figures that
    were read nowhere" because the model gave the calculator a quarter's total, or the change in working capital,
    instead of the figures it was made of -- each one step along a row on screen.

    Kept to one row on purpose. A figure of the user's added to a tool's figure is not accepted: a what-if with
    its sign reversed (a missing cost added to profit) is exactly that sum, and it must stay visible."""
    out: list[tuple[float, float]] = []
    for text in texts:
        for line in (text or "").splitlines():
            row = [f for f in parse(line, evidence=True) if f.kind == "amount"]
            if len(row) > _ROW:
                continue
            for i in range(len(row)):
                total, half = row[i].value, row[i].half_unit
                for j in range(i + 1, min(len(row), i + _RUN)):
                    # A ledger figure shown to the cent is exact, so the total of a run is exact too: the tolerance is
                    # the coarsest figure's rounding, not the sum of them (a figure a cent out stays a figure a cent
                    # out, however many figures went into the total)
                    total += row[j].value
                    half = max(half, row[j].half_unit)
                    out.append((total, half))                         # a run: i..j
                    out.append((row[j].value - row[i].value, max(row[i].half_unit, row[j].half_unit)))
    return out


def sound_calculations(calcs: list[tuple[Any, str]], evidence_texts: list[str], *,
                       since: int = 0, derived: list[tuple[float, float]] = ()) -> tuple[list[str], list[str]]:
    """The results of the calculator calls whose inputs all have a source, and the inputs that have none (as text,
    in call order). A sound result becomes evidence for the calls after it: a total, then a share of that total.

    ``since`` is the index of the first call that belongs to the answer being checked. Every call is judged, so
    that an unsound one from an earlier turn stays out of the evidence, but only the later ones are reported:
    on 24 Nov 2026 two numbers from the second answer of a conversation were shown under its third, fourth,
    fifth and sixth, whose own calculations were sound."""
    evidence = [f for t in evidence_texts for f in parse(t, evidence=True)]
    sound: list[str] = []
    orphans: list[str] = []
    for i, (args, result) in enumerate(calcs):
        missing = [v for v in _numbers(args) if not _sourced(v, evidence, derived)]
        if missing:
            if i >= since:
                orphans += [f"{v:,.10g}" for v in missing]
            continue
        sound.append(result)
        evidence += parse(result, evidence=True)
    return sound, list(dict.fromkeys(orphans))


def _work_out(figs: list[Figure], pool: list[Figure], rows: list[tuple[float, float]], provenance: str) -> None:
    """Gives ``provenance`` to the figures that have none yet and can be worked out from ``pool`` (figures of the same
    answer) or are one step from a row a tool showed (``rows``, from ``row_derivations``)."""
    # derived figures may build on each other (a total, then a share of that total): a few passes, each recomputed
    for _ in range(3):
        grew = False
        for f in figs:
            if f.provenance:
                continue
            via = _derived(f, pool)
            if via:
                f.provenance, f.via = provenance, via
                pool.append(f)
                grew = True
        if not grew:
            break
    for f in figs:      # one step from a row a tool showed: a loan repaid between two month-ends
        if not f.provenance and f.kind == "amount" and any(
                abs(abs(f.value) - abs(d)) <= max(f.half_unit, dh) + 1e-6 for d, dh in rows):
            f.provenance, f.via = provenance, {"op": "row"}


def classify(answer: str, tool_texts: list[str], user_texts: list[str], memory_texts: list[str], *,
             derived: list[tuple[float, float]] = (), said_texts: list[str] | tuple[str, ...] = (),
             document_texts: list[str] | tuple[str, ...] = (),
             document_derived: list[tuple[float, float]] = ()) -> list[Figure]:
    tools = [f for t in tool_texts for f in parse(t, evidence=True)]
    written = [f for t in document_texts for f in parse(t, evidence=True)]
    users = [f for t in user_texts for f in parse(t)]
    memories = [f for t in memory_texts for f in parse(t)]
    said = [f for t in said_texts for f in parse(t)]
    figs = parse(answer)
    in_text = {id(f) for f in figs if any(matches(f, e) for e in written)}
    for f in figs:
        if any(matches(f, e) for e in tools):
            f.provenance = "tool"
        elif id(f) not in in_text and any(matches(f, e) for e in memories):
            f.provenance = "memory"             # in a memory, and in nothing that was read
    verified = [f for f in figs if f.provenance == "tool"]
    _work_out(figs, verified, derived, "derived")
    if written:         # after the books, so a figure the books account for is never said to be a text's alone
        for f in figs:
            if not f.provenance and id(f) in in_text:
                f.provenance = "document"
        _work_out(figs, verified + [f for f in figs if f.provenance == "document"], document_derived, "document")
    for f in figs:
        if f.provenance:
            continue
        if any(matches(f, e) for e in users):
            f.provenance = "user"
        elif any(matches(f, e) for e in said):
            f.provenance = "conversation"
        else:
            f.provenance = "unsupported"
    return figs


def report(answer: str, tool_texts: list[str], user_texts: list[str], memory_texts: list[str], *,
           calcs: list[tuple[Any, str]] | None = None, calcs_since: int = 0,
           said_texts: list[str] | tuple[str, ...] = (),
           document_texts: list[str] | tuple[str, ...] = ()) -> dict[str, Any]:
    """What the app stores with an answer: unverified figures, the user's own figures, the figures that were only
    said in an earlier conversation (``said_texts``: what a search of conversations returned), the figures that come
    from a text and not from the books (``document_texts``: what ``TEXT_TOOLS`` returned), and every figure's source.
    The keys of the figures said and of those from a text are there only where there are some.

    ``calcs`` are the calculator calls of the conversation as (arguments, result), in order, kept apart from
    ``tool_texts``: only those whose inputs have a source count as evidence. ``calcs_since`` is how many of them
    were made before the user's latest message; unsourced inputs are reported for the ones after it. A calculation
    that is sound only with a figure from a text gives a figure from a text."""
    orphans: list[str] = []
    derived, document_derived = row_derivations(tool_texts), row_derivations(list(document_texts))
    if calcs:
        given = [*tool_texts, *user_texts, *memory_texts]
        sound, orphans = sound_calculations(calcs, [*given, *document_texts], since=calcs_since,
                                            derived=[*derived, *document_derived])
        if document_texts:
            of_books, _ = sound_calculations(calcs, given, derived=derived)
            document_texts = [*document_texts, *(r for r in sound if r not in of_books)]
            sound = of_books
        tool_texts = [*tool_texts, *sound]
    figs = classify(answer, tool_texts, user_texts, memory_texts, derived=derived, said_texts=said_texts,
                    document_texts=document_texts, document_derived=document_derived)
    heard = [f.raw for f in figs if f.provenance == "conversation"]
    written = [f.raw for f in figs if f.provenance == "document"]

    def uniq(xs: list[str]) -> list[str]:
        return list(dict.fromkeys(xs))[:20]
    return {
        "unverified_figures": uniq([f.raw for f in figs if f.provenance == "unsupported"]),
        "user_figures": uniq([f.raw for f in figs if f.provenance == "user"]),
        "figure_provenance": [{"figure": f.raw, "kind": f.kind, "source": f.provenance, **({"via": f.via} if f.via else {})}
                              for f in figs][:60],
        # found only in what a search of earlier conversations returned: said before, and read from nothing here
        **({"said_figures": uniq(heard)} if heard else {}),
        # read in a document, an e-mail or another text, or worked out from one that was, and not in the books
        **({"document_figures": uniq(written)} if written else {}),
        # numbers given to a calculator that were read nowhere; its result is then no evidence for the answer
        **({"unsourced_inputs": orphans[:20]} if orphans else {}),
    }
