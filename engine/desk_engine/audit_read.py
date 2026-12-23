"""Reading a workspace's audit log: one selection, used by the Audit log page and by the export.

A selection is who (one person, or the entries nobody signed for), what (an action, or the start of one) and a
period in whole days of the workspace's clock. The list and the export build their query here and nowhere else, so a
file holds what the page showed for the same filters, and both stay inside one workspace.

A filter that cannot be read is refused rather than left out: an auditor who asks for one quarter and is handed the
whole log, or the other way round, has no way to notice.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from .db import Database, loads
from .errors import Invalid
from .files.cells import csv_safe

PAGE = 200                 # entries in one page of the list
EXPORT_BATCH = 1000        # entries read at a time while a file is written
FORMATS = {"csv": "text/csv; charset=utf-8", "jsonl": "application/x-ndjson; charset=utf-8"}
SYSTEM = "system"          # stands for the entries that carry no person; a person's id always starts with "u_"
COLUMNS = ("id", "event_id", "time_utc", "time_workspace", "user_id", "user_name", "action", "target", "resource_type",
           "decision", "result", "approval_id", "request_id", "detail")

_WORD = re.compile(r"[A-Za-z0-9_.-]{1,80}")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_SELECT = "SELECT a.*, u.name AS user_name FROM audit_log a LEFT JOIN users u ON u.id = a.user_id WHERE "


@dataclass(frozen=True)
class Selection:
    where: str
    params: tuple[Any, ...]
    zone: ZoneInfo
    asked: dict[str, str] = field(default_factory=dict)    # the filters as they were given, for the entry of an export


def workspace_zone(workspace: Mapping[str, Any]) -> ZoneInfo:
    try:
        return ZoneInfo(workspace.get("timezone") or "UTC")
    except Exception:  # noqa: BLE001 -- an unknown zone name falls back to UTC, as the scheduler does
        return ZoneInfo("UTC")


def _word(value: str, name: str) -> str:
    if not _WORD.fullmatch(value):
        raise Invalid(f"“{name}” is not one the audit log can be filtered by.", code="bad_filter")
    return value


def _day(value: str, name: str) -> date:
    try:
        if _DAY.fullmatch(value):
            return date.fromisoformat(value)
    except ValueError:
        pass
    raise Invalid(f"“{name}” is a day written as YYYY-MM-DD.", code="bad_filter")


def _midnight(day: date, zone: ZoneInfo) -> float:
    try:
        return datetime.combine(day, time.min, zone).timestamp()
    except (OverflowError, ValueError):
        raise Invalid("That day is outside the calendar.", code="bad_filter") from None


def select(workspace: Mapping[str, Any], query: Mapping[str, str]) -> Selection:
    """The part of the log that ``user``, ``action``, ``from`` and ``to`` ask for; each may be left out.

    ``action`` is one action, or the start of one when it ends in a dot (``agent.``): ``agent.run`` does not bring in
    ``agent.run.skipped``. ``from`` and ``to`` are both included, from the first midnight to the one that ends the
    last day, so a day that the clocks make 23 or 25 hours long is still one whole day.
    """
    zone = workspace_zone(workspace)
    where, params = ["a.workspace_id = ?"], [workspace["id"]]
    asked = {k: v for k in ("user", "action", "from", "to") if (v := query.get(k))}
    if user := asked.get("user"):
        if user == SYSTEM:
            where.append("a.user_id IS NULL")
        else:
            where.append("a.user_id = ?")
            params.append(_word(user, "user"))
    if action := asked.get("action"):
        _word(action, "action")
        if action.endswith("."):
            # not LIKE: "_" is a wildcard there, and action names have it (cost_centre.create)
            where.append("substr(a.action, 1, ?) = ?")
            params += [len(action), action]
        else:
            where.append("a.action = ?")
            params.append(action)
    first = _day(asked["from"], "from") if "from" in asked else None
    last = _day(asked["to"], "to") if "to" in asked else None
    if first and last and first > last:
        raise Invalid("The first day is after the last day.", code="bad_filter")
    if first:
        where.append("a.created_at >= ?")
        params.append(_midnight(first, zone))
    if last:
        if last == date.max:
            raise Invalid("That day is outside the calendar.", code="bad_filter")
        where.append("a.created_at < ?")
        params.append(_midnight(last + timedelta(days=1), zone))
    return Selection(" AND ".join(where), tuple(params), zone, asked)


def page(db: Database, chosen: Selection, *, before: int | None = None, limit: int = PAGE) -> list[dict[str, Any]]:
    """Newest first, in the order the entries were written; ``before`` is the id of the last entry already read."""
    where, params = chosen.where, chosen.params
    if before is not None:
        where, params = where + " AND a.id < ?", (*params, before)
    rows = db.all(f"{_SELECT}{where} ORDER BY a.id DESC LIMIT ?", (*params, limit))
    for r in rows:
        r["detail"] = loads(r["detail"], None)
    return rows


def extent(db: Database, chosen: Selection) -> tuple[int, int]:
    """How many entries are selected now, and the id of the newest of them (0 when there are none)."""
    row = db.one(f"SELECT COUNT(*) AS n, COALESCE(MAX(a.id), 0) AS newest FROM audit_log a WHERE {chosen.where}",
                 chosen.params) or {}
    return int(row["n"]), int(row["newest"])


def _record(row: dict[str, Any], zone: ZoneInfo) -> dict[str, Any]:
    at = datetime.fromtimestamp(row["created_at"], timezone.utc)
    return {**{c: row.get(c) for c in COLUMNS}, "time_utc": at.isoformat(timespec="milliseconds"),
            "time_workspace": at.astimezone(zone).isoformat(timespec="milliseconds")}


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def write(db: Database, chosen: Selection, fmt: str, newest: int) -> Iterator[bytes]:
    """The file, a batch at a time, so that a log of any length is never in memory whole. Entries are never changed
    or deleted, so the ones up to ``newest`` are the same from the first batch to the last, whatever is written
    meanwhile; and no read is left open between two batches."""
    if fmt == "csv":
        # with the mark Excel needs to read Arabic and accented names as they are
        yield (",".join(COLUMNS) + "\r\n").encode("utf-8-sig")
    before = newest + 1
    while rows := page(db, chosen, before=before, limit=EXPORT_BATCH):
        before = rows[-1]["id"]
        records = [_record(r, chosen.zone) for r in rows]
        if fmt == "csv":
            buf = io.StringIO()
            out = csv.writer(buf)
            for r in records:
                r["detail"] = None if r["detail"] is None else _json(r["detail"])
                out.writerow(["" if v is None else csv_safe(v) for v in r.values()])
            text = buf.getvalue()
        else:
            text = "".join(_json(r) + "\n" for r in records)
        # half of a surrogate pair cannot be written in UTF-8; its \uXXXX form can, and JSON reads it back
        yield text.encode("utf-8", "backslashreplace")


def choices(db: Database, ws_id: str) -> dict[str, Any]:
    """What the filters can be set to: everyone in the workspace, everyone else its log names (somebody who has left
    is still asked about), and the actions it holds. Names only: an e-mail address is not in the log today."""
    people = db.all(
        "SELECT u.id, u.name, m.user_id IS NOT NULL AS member FROM users u LEFT JOIN members m ON m.user_id = u.id AND "
        "m.workspace_id = ? WHERE m.user_id IS NOT NULL OR u.id IN (SELECT user_id FROM audit_log WHERE workspace_id = ?) "
        "ORDER BY member DESC, u.name COLLATE NOCASE, u.id", (ws_id, ws_id))
    unsigned = db.scalar("SELECT EXISTS (SELECT 1 FROM audit_log WHERE workspace_id = ? AND user_id IS NULL)", (ws_id,))
    return {"people": [p | {"member": bool(p["member"])} for p in people], "system": bool(unsigned),
            "actions": [r["action"] for r in db.all("SELECT DISTINCT action FROM audit_log WHERE workspace_id = ? "
                                                    "ORDER BY action", (ws_id,))]}
