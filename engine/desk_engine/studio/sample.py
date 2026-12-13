"""Agent Studio: the synthetic books an agent can be tried on.

Two invented companies, written by ``fixtures/agent-studio/generate.py`` and by nothing else, live beside this
module as plain CSV files (``sample_data/``). **Alpha Trading** is the one the templates are tried on: fourteen
months of a general ledger, its invoices and bills in four currencies, and one month's bank statement, holding on
purpose the things each template exists to find. **Beta Services** is three months small enough to add up by hand,
and is there so that a test can show nothing of one workspace is read from another.

``expected.json`` is what is true of those books, worked out by the script that wrote them from the events it made
up, with no part of this engine. A test that holds an ability's answer against it compares two separate workings.

The files go in through the reader a person's own upload goes through (``data.importer``), for the reason the demo
company's do (``demo.py``): if these books stopped looking like an imported ledger, that is a fact to find out here.
Every dataset loaded carries ``source_ref["synthetic"] = True`` and is named "(synthetic)", so that nothing made up
can be taken for a company's own figures; that one mark is also what ``remove`` deletes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..data import importer, store
from ..errors import Invalid

if TYPE_CHECKING:
    from ..app import Engine

#: The companies, the name each dataset of theirs is given, and their files in the order they are loaded. The
#: general ledger is first and is the one the statements, the ageing and the anomalies are read from.
COMPANIES: dict[str, dict[str, Any]] = {
    "alpha": {"name": "Alpha Trading (synthetic)",
              "files": (("general_ledger.csv", "General ledger"), ("invoices.csv", "Invoices and bills"),
                        ("bank_statement_2026-11.csv", "Bank statement"))},
    "beta": {"name": "Beta Services (synthetic)", "files": (("general_ledger.csv", "General ledger"),)},
}


#: What both invented companies are: they keep their books in riyals, by the calendar year.
PROFILE = {"base_currency": "SAR", "country": "SA", "fiscal_year_start_month": 1, "accounting_framework": "IFRS",
           "timezone": "Asia/Riyadh"}


def profile(company: str = "alpha") -> dict[str, Any]:
    """The company as a workspace would describe itself: its name and how it keeps its books."""
    if company not in COMPANIES:
        raise Invalid("There is no such synthetic company.", code="no_sample")
    return {"name": COMPANIES[company]["name"]} | PROFILE


def directory() -> Path | None:
    """Where the files are, or None when this build does not carry them (the routes then say so)."""
    here = Path(__file__).resolve().parent / "sample_data"
    return here if (here / "expected.json").is_file() else None


def available() -> bool:
    return directory() is not None


def expected(company: str = "alpha") -> dict[str, Any]:
    """What is true of a company's books, as the script that wrote them worked it out."""
    folder = directory()
    if folder is None or company not in COMPANIES:
        raise Invalid("This build does not carry the synthetic books.", code="no_sample")
    return json.loads((folder / "expected.json").read_text(encoding="utf-8"))[company]


def loaded(engine: Engine, ws_id: str) -> list[dict[str, Any]]:
    """The synthetic datasets in this workspace, a company's files in the order of ``COMPANIES``."""
    rank = {(company, filename): (c, f) for c, (company, spec) in enumerate(COMPANIES.items())
            for f, (filename, _) in enumerate(spec["files"])}
    mine = [d for d in store.list_datasets(engine, ws_id) if (d.get("source_ref") or {}).get("synthetic")]
    return sorted(mine, key=lambda d: rank.get(((d["source_ref"]).get("company"), d["source_ref"].get("filename")),
                                               (len(COMPANIES), 0)))


def load(engine: Engine, ws_id: str, user_id: str, company: str = "alpha") -> list[dict[str, Any]]:
    """Read a company's files into the workspace as datasets. Returns what is there afterwards.

    Already loaded is not an error and not a second copy. A workspace holds one of the two companies at most: two
    general ledgers in one workspace would be two companies added together."""
    if company not in COMPANIES:
        raise Invalid("There is no such synthetic company.", code="no_sample")
    existing = loaded(engine, ws_id)
    if existing:
        if any(d["source_ref"].get("company") != company for d in existing):
            raise Invalid("This workspace already holds the other synthetic company. Remove it first.", code="sample_loaded")
        return existing
    folder = directory()
    if folder is None:
        raise Invalid("This build does not carry the synthetic books.", code="no_sample")
    spec = COMPANIES[company]
    created: list[dict[str, Any]] = []
    try:
        for filename, label in spec["files"]:
            tables = importer.read_workbook((folder / company / filename).read_bytes(), filename)
            shaped = importer.shape(tables[0]) if tables else None
            if shaped is None or not shaped.rows:
                raise Invalid(f"{company}/{filename} holds no rows.", code="bad_sample")
            created.append(store.create_dataset(
                engine, ws_id, name=f"{spec['name']} · {label}", source="csv",
                columns=[c.to_dict() for c in shaped.columns], rows=shaped.rows,
                source_ref={"filename": filename, "sheet": shaped.name, "synthetic": True, "company": company},
                created_by=user_id))
    except Exception:
        # half a company is worse than none: figures from a ledger whose statement never arrived
        for ds in created:
            try:
                store.delete_dataset(engine, ws_id, ds["id"])
            except Exception:                      # noqa: BLE001 -- the first failure is the one worth raising
                pass
        raise
    return created


def remove(engine: Engine, ws_id: str) -> int:
    """Delete every dataset this loaded, and nothing else. Returns how many went."""
    gone = 0
    for ds in loaded(engine, ws_id):
        store.delete_dataset(engine, ws_id, ds["id"])
        gone += 1
    return gone
