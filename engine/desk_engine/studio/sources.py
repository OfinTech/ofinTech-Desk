"""Agent Studio: financial data sources, and the figures a plan's condition may ask about.

A step of a plan can read the books by code, with no model asked: the Desk calls one of its own reading abilities
with arguments fixed here, and keeps what it answered. The answer is handed to the steps that wait for it, as any
step's result is, and a small number of figures in it can be asked about by a condition: "what customers owe from
more than 30 days ago is more than 5,000".

**A source is an ability, called the way its page calls it.** Nothing here computes anything. Each source names an
ability of the registry (``desk_engine.studio.abilities``) and the arguments it is called with, and each figure
says where in that ability's own structured answer the number stands. So a condition asks the number the
Receivables page, the bank reconciliation or the KPIs page shows, for the latest month of the ledger, and not a
number worked out a second way. Whether the team's owner may call the ability at all is asked as for any ability:
its role, what an admin switched off, a sealed workspace, and whether the books it reads are there.

**A figure is a number or it is nothing.** A figure the answer does not hold (a KPI the ledger cannot give yet, a
month with no statement) is ``None``; a condition about it cannot be asked, and the step it guards is not run.
Nothing is estimated and no text is parsed: what a model would read of the same answer is never looked at.

**The list is closed.** A plan names a source by its id and a figure by its name. There is no path, no expression
and no query a person or a file could write: a condition is one declared comparison of one of these numbers with
one number a person typed (``config.When``).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..analysis.kpis import CATALOG as KPI_CATALOG

MONEY, COUNT, MONTHS, DAYS, PERCENT, RATIO, NUMBER = "money", "count", "months", "days", "percent", "ratio", "number"
UNITS = (MONEY, COUNT, MONTHS, DAYS, PERCENT, RATIO, NUMBER)

Reader = Callable[[dict[str, Any]], Any]


@dataclass(frozen=True)
class Source:
    """One financial data source: the ability it is, the arguments it is called with, and its figures: for each
    name, a unit and where the number stands in the ability's own answer."""
    id: str
    ability: str
    arguments: dict[str, Any] = field(default_factory=dict)
    figures: dict[str, tuple[str, Reader]] = field(default_factory=dict)

    def units(self) -> dict[str, str]:
        return {name: unit for name, (unit, _) in self.figures.items()}


def _number(value: Any) -> float | None:
    """A figure as a number, or nothing. A boolean, a text and a number that is not finite are not figures."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _aged(kind: str) -> Source:
    """What is owed by customers or to suppliers, by age, as the Receivables and Payables pages show it."""
    return Source(kind, "ageing_report", {"kind": kind}, {
        "total": (MONEY, lambda d: d["totals"]["closing"]),
        "over_30": (MONEY, lambda d: d["totals"]["overdue_30"]),            # older than 30 days, from the document date
        "over_90": (MONEY, lambda d: d["totals"]["buckets"][3]),
        "paid_ahead": (MONEY, lambda d: d["totals"]["unapplied"]),          # payments matched to no document
    })


def _kpi(kpi_id: str) -> Reader:
    def read(data: dict[str, Any]) -> Any:
        return next((k.get("value") for k in data.get("kpis") or [] if k.get("id") == kpi_id), None)
    return read


def _line(label: str) -> Reader:
    """A line of the income statement for its newest month: the row with this label, in the last month's column."""
    def read(data: dict[str, Any]) -> Any:
        months = len(data.get("columns") or [])
        row = next((r for r in data.get("rows") or [] if r and r[0] == label), None)
        return row[months] if row is not None and months and len(row) > months else None
    return read


SOURCES: dict[str, Source] = {s.id: s for s in (
    _aged("receivables"),
    _aged("payables"),
    Source("bank_reconciliation", "bank_reconciliation", {}, {
        # how far the statement's closing balance is from the books', whichever is the larger
        "difference": (MONEY, lambda d: abs(d["difference"])),
        "unexplained": (MONEY, lambda d: abs(d["unexplained"])),            # of it, what no unmatched line accounts for
        "only_in_books": (COUNT, lambda d: len(d["book_only"])),
        "only_at_bank": (COUNT, lambda d: len(d["bank_only"])),
    }),
    Source("cash", "cash_runway", {}, {
        "cash": (MONEY, lambda d: d["cash"]),
        "monthly_burn": (MONEY, lambda d: d["burn"]),
        "months_left": (MONTHS, lambda d: d["months_left"]),                # nothing when cash is not being used up
    }),
    Source("anomalies", "ledger_anomalies", {}, {
        "found": (COUNT, lambda d: d["count"]),
    }),
    Source("income", "financial_statements", {"statement": "profit_and_loss"}, {
        "revenue": (MONEY, _line("Revenue")),
        "expenses": (MONEY, _line("Total expenses (all cost lines)")),
        "net_profit": (MONEY, _line("Net profit")),
    }),
    # every KPI of the Desk's own catalogue, by its id and in its own unit, as the KPIs page computes it with the
    # workspace's own formulas and for the latest month
    Source("kpis", "financial_kpis", {}, {k["id"]: (k["unit"] if k["unit"] in UNITS else NUMBER, _kpi(k["id"]))
                                           for k in KPI_CATALOG}),
)}

# The abilities the sources stand on, for whoever asks what a plan may call by itself.
ABILITIES = frozenset(s.ability for s in SOURCES.values())

# What each source is called: the heading its answer stands under in a report, in the language of the plan's owner,
# and what the interface shows where a person chooses one. The names of the figures are the interface's own
# (ui/src/lib/studio.ts): the engine never writes one.
TITLES: dict[str, dict[str, str]] = {
    "receivables": {"en": "What customers owe, by age", "ar": "ما يدين به العملاء، بحسب العمر",
                    "es": "Lo que deben los clientes, por antigüedad", "fr": "Ce que doivent les clients, par ancienneté"},
    "payables": {"en": "What is owed to suppliers, by age", "ar": "ما هو مستحق للموردين، بحسب العمر",
                 "es": "Lo que se debe a proveedores, por antigüedad", "fr": "Ce qui est dû aux fournisseurs, par ancienneté"},
    "bank_reconciliation": {"en": "The bank statement against the ledger", "ar": "كشف الحساب البنكي مقابل دفتر الأستاذ",
                            "es": "El extracto bancario frente al libro mayor",
                            "fr": "Le relevé bancaire face au grand livre"},
    "cash": {"en": "Cash, and how long it lasts", "ar": "النقد، وكم يكفي",
             "es": "La tesorería y cuánto dura", "fr": "La trésorerie, et combien de temps elle dure"},
    "anomalies": {"en": "Postings that break the usual pattern", "ar": "القيود الخارجة عن النمط المعتاد",
                  "es": "Apuntes que se salen de lo habitual", "fr": "Les écritures qui sortent de l’habitude"},
    "income": {"en": "The income statement of the latest month", "ar": "قائمة الدخل لآخر شهر",
               "es": "La cuenta de resultados del último mes", "fr": "Le compte de résultat du dernier mois"},
    "kpis": {"en": "The KPI scorecard", "ar": "لوحة مؤشرات الأداء",
             "es": "El cuadro de indicadores", "fr": "Le tableau des indicateurs"},
}
LANGUAGES = ("en", "ar", "es", "fr")


def title(source_id: str | None, lang: str | None) -> str:
    entry = TITLES.get(source_id or "")
    if entry is None:
        return str(source_id or "").replace("_", " ")
    return entry.get(lang if lang in LANGUAGES else "en") or entry["en"]


def get(source_id: str | None) -> Source | None:
    return SOURCES.get(source_id or "")


def read(source: Source, data: Any) -> dict[str, float | None]:
    """The figures of one answer, each a number or nothing. An answer that is not what the ability usually gives
    (it could not read the month, say) has no figures: every one of them is nothing."""
    out: dict[str, float | None] = {}
    for name, (unit, where) in source.figures.items():
        try:
            found = _number(where(data))
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            found = None                 # the answer is not shaped as this ability's answers are: no figure, and no guess
        # a share is kept as the page writes it and as a person says it: 59.7 for 59.7%, not 0.597
        out[name] = found * 100 if found is not None and unit == PERCENT else found
    return out


def compare(left: float, op: str, right: float) -> bool:
    """One declared comparison, to two decimal places on both sides: money to the cent, so that 5,000.004 is not
    more than 5,000, and a share, a ratio or a number of days as a page shows it."""
    a, b = round(left, 2), round(right, 2)
    return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]


def against(a_op: str, a: float, b_op: str, b: float) -> bool:
    """Two comparisons of the same figure that cannot both hold: one says it is above a number and the other that
    it is below a number that is not higher."""
    above = [(op, v) for op, v in ((a_op, a), (b_op, b)) if op in ("gt", "gte")]
    below = [(op, v) for op, v in ((a_op, a), (b_op, b)) if op in ("lt", "lte")]
    if len(above) != 1 or len(below) != 1:
        return False
    (up, low), (down, high) = above[0], below[0]
    low, high = round(low, 2), round(high, 2)
    return low > high or (low == high and (up == "gt" or down == "lt"))


def catalog(lang: str | None) -> list[dict[str, Any]]:
    """Every source with its title in a language, its figures and their units, and its place in the order they are
    offered in (the order of ``SOURCES``). The interface has the words for each figure; a KPI goes by the name the
    KPIs page gives it."""
    names = {k["id"]: k["name"] for k in KPI_CATALOG}
    return [{"id": s.id, "title": title(s.id, lang), "ability": s.ability, "order": place,
             "figures": [{"id": name, "unit": unit} | ({"name": names[name]} if s.id == "kpis" else {})
                         for name, unit in s.units().items()]}
            for place, s in enumerate(SOURCES.values())]
