"""Agent Studio: where a test run reads.

A test run must not be able to change anything, and it must not read what is dated after the day it is asked to
stand on. Neither is left to a flag from the interface or to what a model chooses to do: the abilities of a test
run are not given the engine at all. They are given this.

A sandbox is a second database, in a file of its own, that holds a copy of what one test may read and nothing
else, and a stand-in for the engine (``Box``) that has the read-side services built over that file: the datasets,
the ledger, the statements, the KPIs and the month-end close. The stand-in has no mailer, no connections, no
secrets, no file storage, no memory and no event hub, so an ability that reached for one of them would fail; it
could not act. What an ability writes while it works (a close it prepares, a cache) lands in the copy and is
thrown away with it.

The copy is made in one of two ways:

- **The sample company.** The invented books that come with the Desk (``sample``), loaded exactly as a person's
  own files would be.
- **The workspace's own data, up to a day.** Every dataset of the workspace as it stands now, less every row dated
  after that day. A general ledger is cut on its posting date, which is the date the engine itself reads. Any other
  dataset is cut on the earliest date a row carries: a row is left out when every date in it is later. A row with
  no date is kept, and so is a dataset with no date column, and the test says how many. With the datasets come the
  settings the figures depend on (which ledger is read, the roles of the accounts, the KPI definitions) and each
  month-end close whose month had ended by that day or that was prepared by then. Nothing else is copied: no
  document, file, e-mail, contact, cost centre, forecast, connection or memory.

This is not the workspace as it stood on that day: a correction entered since and dated earlier is in the copy.
The test says so (``trial.LIMITS``).

One file per test, named by the test, deleted when the test ends and, for a test the engine did not see end, when
the engine next starts. A file never holds two workspaces.
"""

from __future__ import annotations

import asyncio
import calendar
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from ..agent.tools import registry
from ..analysis.overview import Overview
from ..analysis.review import Review
from ..analysis.service import Analysis
from ..analysis.statements import Statements
from ..close.service import Close
from ..costcentres.service import CostCentres, is_ledger
from ..data.store import _create_table, list_datasets, table_name
from ..db import Database, dumps, new_id, now
from ..errors import AppError, Invalid
from ..metrics import Metrics
from . import sample

if TYPE_CHECKING:
    from ..app import Engine

SAMPLE, WORKSPACE = "sample", "workspace"
ROWS_MAX = 2_000_000           # the rows one test copies at most, over all the workspace's datasets
CHUNK = 5_000                  # rows read and written at a time, so a large ledger is never held whole in memory
NO_DATE = "9999-12-31"         # stands for "this row carries no date" where the earliest date of a row is worked out
ISO = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*"

# What a row is cut on, said in the test's report.
BY_POSTING_DATE, BY_EARLIEST_DATE, BY_NOTHING = "posting_date", "earliest_date", "no_date"


class Box:
    """What a test run's abilities are given in the engine's place: the copy and the services that read it."""

    def __init__(self, path: Path) -> None:
        self.db = Database(path)
        self.db.migrate()
        self.tools = registry
        self.metrics = Metrics()                 # counted and read by nobody: the copy's counts are not the Desk's
        self.costcentres = CostCentres(self)     # type: ignore[arg-type]
        self.analysis = Analysis(self)           # type: ignore[arg-type]
        self.overview = Overview(self)           # type: ignore[arg-type]
        self.review = Review(self)               # type: ignore[arg-type]
        self.statements = Statements(self)       # type: ignore[arg-type]
        self.close = Close(self)                 # type: ignore[arg-type]

    def audit(self, *args: Any, **kwargs: Any) -> str:
        """Nothing done in a copy is part of the workspace's history. What the test itself did is recorded by the
        engine, in the workspace's own log (``harness._execute``)."""
        return ""

    async def read(self, fn: Any, *args: Any) -> Any:
        return await asyncio.to_thread(fn, *args)


@dataclass
class Sandbox:
    id: str
    path: Path
    box: Box
    workspace: dict[str, Any]                    # the workspace as the copy holds it
    manifest: dict[str, Any] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _readers: int = 0
    _discarded: bool = False
    _removed: bool = False

    @contextmanager
    def in_use(self) -> Iterator[None]:
        """Held by whatever is reading the copy, for as long as it reads.

        The copy is never closed under a reader. An ability that ran past its time is still on the copy's
        connection, in a thread of its own, when the test moves on and ends; closing a database connection that
        another thread is using crashes the process. So a copy that is discarded while it is being read goes when
        its last reader lets go, and nothing new may start reading it meanwhile."""
        with self._lock:
            if self._discarded:
                raise AppError("The copy this test was reading is gone. Start the test again.", code="test_lost")
            self._readers += 1
        try:
            yield
        finally:
            with self._lock:
                self._readers -= 1
                last = self._discarded and self._readers == 0
            if last:
                self._remove()

    def discard(self) -> None:
        """Closes the copy and removes its file, now or when its last reader lets go. Safe to call twice."""
        with self._lock:
            self._discarded = True
            idle = self._readers == 0
        if idle:
            self._remove()

    def _remove(self) -> None:
        with self._lock:
            if self._removed:
                return
            self._removed = True
        self.box.db.close()
        for suffix in ("", "-wal", "-shm"):
            Path(str(self.path) + suffix).unlink(missing_ok=True)


def directory(engine: Engine) -> Path:
    return engine.settings.data_dir / "sandbox"


def clear(engine: Engine) -> int:
    """Removes every copy left on disk. Called when the engine starts: no test survives a restart."""
    folder, removed = directory(engine), 0
    if folder.is_dir():
        for leftover in folder.iterdir():
            if leftover.is_file():
                leftover.unlink(missing_ok=True)
                removed += 1
    return removed


def _new(engine: Engine) -> tuple[str, Path, Box]:
    folder = directory(engine)
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    sandbox_id = new_id("sbx_")
    path = folder / f"{sandbox_id}.sqlite3"
    return sandbox_id, path, Box(path)


def month_end(month: str) -> str:
    year, m = int(month[:4]), int(month[5:7])
    return date(year, m, calendar.monthrange(year, m)[1]).isoformat()


def day_after(day: str) -> str:
    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()


# -- the sample company -------------------------------------------------------------------------------------------
def of_sample(engine: Engine, user_id: str, company: str = "alpha") -> Sandbox:
    """The invented company, loaded as a person's own files would be. The day the test stands on is the day after
    its books end, so "the month that has just ended" is the month the books were written for."""
    if not sample.available() or company not in sample.COMPANIES:
        raise Invalid("This build of the Desk does not carry the sample company.", code="no_sample")
    profile = sample.profile(company)
    sandbox_id, path, box = _new(engine)
    try:
        ws_id = f"sample_{company}"
        box.db.insert("workspaces", {"id": ws_id, "created_at": now()} | profile)
        made = sample.load(box, ws_id, user_id, company)          # type: ignore[arg-type]
        workspace = dict(box.db.one("SELECT * FROM workspaces WHERE id = ?", (ws_id,)) or {})
        last = month_end(sample.expected(company)["month"])
        manifest = {"kind": SAMPLE, "company": profile["name"], "from": None, "to": last, "today": day_after(last),
                    "datasets": [{"name": d["name"], "rows": d["row_count"], "kept": d["row_count"], "later": 0,
                                  "undated": 0, "in_period": None, "by": None} for d in made],
                    "closes": 0}
        return Sandbox(sandbox_id, path, box, workspace, manifest)
    except BaseException:
        box.db.close()
        for suffix in ("", "-wal", "-shm"):
            Path(str(path) + suffix).unlink(missing_ok=True)
        raise


# -- the workspace's own data, up to a day ------------------------------------------------------------------------
def _earliest(ds: dict[str, Any]) -> tuple[str, str]:
    """The SQL that gives the date a row is cut on (``NO_DATE`` when it carries none), and what that date is."""
    def iso(key: str) -> str:
        return f"CASE WHEN {key} GLOB '{ISO}' THEN substr({key}, 1, 10) ELSE '{NO_DATE}' END"
    if is_ledger(ds):
        return iso("c0"), BY_POSTING_DATE          # the first column of a ledger is the date the engine posts on
    dated = [c["key"] for c in ds["columns"] if c["type"] == "date"]
    if not dated:
        return f"'{NO_DATE}'", BY_NOTHING
    return "min('" + NO_DATE + "', " + ", ".join(iso(k) for k in dated) + ")", BY_EARLIEST_DATE


def _end_of_day(day: str, tz: str | None) -> float:
    try:
        zone = ZoneInfo(tz or "UTC")
    except Exception:  # noqa: BLE001 -- an unknown zone name falls back to UTC, as the scheduler does
        zone = ZoneInfo("UTC")
    return datetime.combine(date.fromisoformat(day), time.max, zone).timestamp()


def measure(engine: Engine, ws_id: str, first: str, last: str) -> list[dict[str, Any]]:
    """What a copy up to ``last`` would hold, dataset by dataset, without making it."""
    out = []
    for ds in list_datasets(engine, ws_id):
        earliest, by = _earliest(ds)
        row = engine.db.conn.execute(
            f"SELECT COUNT(*), COALESCE(SUM(e = ?), 0), COALESCE(SUM(e != ? AND e > ?), 0), "  # noqa: S608
            f"COALESCE(SUM(e >= ? AND e <= ?), 0), MIN(CASE WHEN e != ? THEN e END), "
            f"MAX(CASE WHEN e != ? AND e <= ? THEN e END) FROM (SELECT {earliest} AS e FROM {table_name(ds['id'])})",
            (NO_DATE, NO_DATE, last, first, last, NO_DATE, NO_DATE, last)).fetchone()
        rows, undated, later, inside = int(row[0]), int(row[1]), int(row[2]), int(row[3])
        out.append({"id": ds["id"], "name": ds["name"], "rows": rows, "kept": rows - later, "later": later,
                    "undated": undated, "in_period": inside, "by": by, "first": row[4], "last": row[5],
                    "_earliest": earliest, "_dataset": ds})
    return out


def of_workspace(engine: Engine, workspace: dict[str, Any], first: str, last: str) -> Sandbox:
    """A copy of the workspace's datasets with nothing dated after ``last``. ``first`` cuts nothing: a balance on a
    day is made of everything before it, so the earlier rows stay, and ``first`` only says which rows are counted
    as the period's."""
    ws_id = workspace["id"]
    src = engine.db.conn
    src.execute("BEGIN")          # one moment of the workspace for every dataset, however long the copy takes
    made: tuple[Path, Box] | None = None
    try:
        measured = measure(engine, ws_id, first, last)
        total = sum(d["kept"] for d in measured)
        if total > ROWS_MAX:
            raise Invalid(f"This workspace's datasets hold {total:,} rows up to {last}; a test run copies at most "
                          f"{ROWS_MAX:,}.", code="test_too_large")
        sandbox_id, path, box = _new(engine)
        made = (path, box)
        box.db.insert("workspaces", engine.db.one("SELECT * FROM workspaces WHERE id = ?", (ws_id,)) or {})
        for d in measured:
            ds = d["_dataset"]
            keys = ", ".join(["_row"] + [c["key"] for c in ds["columns"]])
            marks = ", ".join("?" for _ in range(len(ds["columns"]) + 1))
            name = table_name(ds["id"])
            cursor = src.execute(f"SELECT {keys} FROM {name} WHERE {d['_earliest']} <= ? OR {d['_earliest']} = ? "  # noqa: S608
                                 "ORDER BY _row", (last, NO_DATE))
            with box.db.tx() as c:
                _create_table(c, name, ds["columns"])
                while True:
                    chunk = cursor.fetchmany(CHUNK)
                    if not chunk:
                        break
                    c.executemany(f"INSERT INTO {name} ({keys}) VALUES ({marks})", [tuple(r) for r in chunk])  # noqa: S608
                c.execute("INSERT INTO datasets (id, workspace_id, name, source, source_ref, columns, row_count, "
                          "created_by, refreshed_at, created_at) VALUES (?,?,?,?,?,?,?,NULL,?,?)",
                          (ds["id"], ws_id, ds["name"], ds["source"], dumps(ds["source_ref"]), dumps(ds["columns"]),
                           d["kept"], ds["refreshed_at"], ds["created_at"]))
        closes = _copy_settings(engine, box, workspace, last)
        manifest = {"kind": WORKSPACE, "company": None, "from": first, "to": last, "today": last,
                    "datasets": [{k: v for k, v in d.items() if not k.startswith("_") and k != "id"} for d in measured],
                    "closes": closes}
        return Sandbox(sandbox_id, path, box, dict(box.db.one("SELECT * FROM workspaces WHERE id = ?", (ws_id,)) or {}),
                       manifest)
    except BaseException:
        if made is not None:
            made[1].db.close()
            for suffix in ("", "-wal", "-shm"):
                Path(str(made[0]) + suffix).unlink(missing_ok=True)
        raise
    finally:
        src.execute("ROLLBACK")


def _copy_rows(engine: Engine, box: Box, table: str, where: str, params: tuple[Any, ...]) -> int:
    rows = engine.db.all(f"SELECT * FROM {table} WHERE {where}", params)  # noqa: S608 -- the names are written here
    for r in rows:
        box.db.insert(table, r)
    return len(rows)


def _copy_settings(engine: Engine, box: Box, workspace: dict[str, Any], last: str) -> int:
    """What the figures depend on beside the rows: which ledger is read, what each account is, how each KPI is
    defined, and the month-end closes a reader standing on ``last`` could have had."""
    ws_id = workspace["id"]
    for table in ("analysis_settings", "account_roles", "kpi_settings", "asset_choices"):
        _copy_rows(engine, box, table, "workspace_id = ?", (ws_id,))
    by_then = _end_of_day(last, workspace.get("timezone"))
    kept = 0
    for run in engine.db.all("SELECT * FROM close_runs WHERE workspace_id = ? ORDER BY month", (ws_id,)):
        # a month that had ended by that day, as it stands now; or a month still under way that was prepared by then
        ended = month_end(run["month"]) <= last
        if not ended and not (run["prepared_at"] and run["prepared_at"] <= by_then):
            continue
        box.db.insert("close_runs", run)
        _copy_rows(engine, box, "close_items", "run_id = ? AND workspace_id = ?", (run["id"], ws_id))
        kept += 1
    return kept
