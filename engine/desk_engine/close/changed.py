"""What an import or a sync changed in months that were already closed.

A ledger that is imported or synced again replaces its lines, also those of months whose figures were reported. The
lines of the closed months are read before that and after it, both from the database so that they are written the same
way, and compared inside the transaction that replaces them: an import that fails leaves neither its lines nor a
notice. The close itself is not touched: its figures stay as they were prepared and the month stays closed.

* **An entry is known by its number** within the month. It is *changed* when a line of it has another date, account,
  account class, amount, party or description. Type and cost-centre tags are not compared.
* **A line without an entry number** is known by what it says, never by its row: a row added above it moves nothing.
* **An account with a code may be renamed** without its entries counting as changed.
* **A month outside what the ledger covers** is told as such. A sync reads the last 24 months, so an old month drops
  out of it one day, and that is not the same as somebody removing its entries.
* **A synced or pushed ledger that gains or loses its third decimal** is compared to two decimals that one time. Its
  ``source_ref`` says how many decimals its lines were saved with (``places``; two when it says nothing).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..analysis.roles import PL_ROLES, account_key, role_fits, suggest
from ..costcentres.service import _s, is_ledger
from ..currency import decimals
from ..db import dumps, loads, new_id, now

if TYPE_CHECKING:
    import sqlite3

    from ..app import Engine

ACTION = "close.ledger_changed"
MAX_ENTRIES = 200   # kept and shown for a month, those with the largest effect first; the totals count every one
MAX_LINES = 50      # kept for one entry
MAX_SHOWN = 10      # imports shown on the page of a close
TOTALS = ("status", "added", "removed", "changed", "revenue", "profit", "cash")

Account = tuple[str | None, str, str]                                             # code, name, class
Line = tuple[str | None, str, Account, float, str | None, str | None]             # entry, date, account, debit less
#                                                                                   credit, description, party


@dataclass
class Side:
    """The closed months of a ledger as it was before an import, or as it is after it."""
    first: str | None                       # the months the whole ledger covers
    last: str | None
    accounts: set[Account]
    entries: dict[str, set[str | None]]     # entry numbers by month
    rows: Counter[tuple[Any, ...]]          # lines as the database has them, and how many of each

    def covers(self, month: str) -> bool:
        return bool(self.first and self.last and self.first <= month <= self.last)


def _account(code: Any, name: Any, cls: Any) -> Account:
    return _s(code), _s(name) or "", _s(cls) or ""


def closed_runs(c: sqlite3.Connection, ws_id: str, ds: dict[str, Any], columns: list[dict[str, str]]) -> dict[str, str]:
    """The closed months of this dataset with their close; none when it is not a ledger, before or after."""
    if not (is_ledger(ds) and is_ledger({"columns": columns})):
        return {}
    return {r[0]: r[1] for r in c.execute("SELECT month, id FROM close_runs WHERE workspace_id = ? AND dataset_id = ? "
                                          "AND status = 'closed' ORDER BY month", (ws_id, ds["id"]))}


def read(c: sqlite3.Connection, table: str, months: dict[str, str], before: Side | None = None) -> Side:
    """The lines of these months. With ``before``, the lines both sides have are taken out of it and left out here, so
    that what remains is the difference and a long ledger is held in memory once."""
    cur = c.cursor()
    cur.row_factory = None          # plain tuples: they are counted, and there may be hundreds of thousands
    first, last = cur.execute(f"SELECT MIN(substr(c0, 1, 7)), MAX(substr(c0, 1, 7)) FROM {table} "
                              "WHERE c0 GLOB '[0-9][0-9][0-9][0-9]-*'").fetchone()
    rest = before.rows if before else {}
    rows: Counter[tuple[Any, ...]] = Counter()
    accounts: set[tuple[Any, ...]] = set()
    entries: dict[str, set[Any]] = defaultdict(set)
    for row in cur.execute(f"SELECT c0, c1, c3, c4, c5, c6, c7, c8, c9 FROM {table} WHERE substr(c0, 1, 7) IN "
                           f"({', '.join('?' for _ in months)})", tuple(months)):
        accounts.add(row[2:5])
        entries[row[0][:7]].add(row[1])
        times = rest.get(row, 0)
        if times > 1:
            rest[row] = times - 1
        elif times:
            del rest[row]
        else:
            rows[row] += 1
    return Side(first, last, {_account(*a) for a in accounts}, {m: {_s(e) for e in found} for m, found in entries.items()}, rows)


def _compared_to(was: dict[str, Any], now: dict[str, Any]) -> int:
    """The decimals two versions of a ledger are compared to, from their ``source_ref``: three, and two when one of them
    was saved with two decimals and the other with three."""
    return 3 if was.get("places", 2) == now.get("places", 2) else 2


def _by_month(rows: Counter[tuple[Any, ...]], names: dict[Account, Account], places: int = 3) -> dict[str, Counter[Line]]:
    """Lines as they are compared, by month; an account goes by the name in ``names`` when it has one there."""
    out: dict[str, Counter[Line]] = defaultdict(Counter)
    for (day, entry, code, name, cls, debit, credit, text, party), times in rows.items():
        account = _account(code, name, cls)
        debit, credit = debit or 0, credit or 0
        if places == 2:             # each side by itself, as a ledger with two decimals was saved
            debit, credit = round(debit, 2), round(credit, 2)
            if not debit and not credit:
                continue            # less than half a cent: some connectors leave such a line out at two decimals
        out[day[:7]][(_s(entry), day[:10], names.get(account, account), round(debit - credit, places),
                      _s(text), _s(party))] += times
    return out


def renamed(old: Side, new: Side) -> dict[Account, Account]:
    """Accounts that kept their code and class and have another name now. A code that several accounts share says
    nothing about which of them is which."""
    def by_code(side: Side) -> dict[str, list[Account]]:
        out: dict[str, list[Account]] = defaultdict(list)
        for a in side.accounts:
            if a[0]:
                out[a[0]].append(a)
        return out

    after = by_code(new)
    return {was[0]: after[code][0] for code, was in by_code(old).items()
            if len(was) == 1 and len(after.get(code, [])) == 1 and was[0][2] == after[code][0][2] and was[0] != after[code][0]}


def compare(before: Counter[Line], after: Counter[Line], had: set[str | None], has: set[str | None],
            chosen: dict[str, str], names: dict[Account, Account], places: int = 2) -> dict[str, Any] | None:
    """What happened to one month, or None when nothing did, from the lines that are on one side only. ``had`` and
    ``has``: the entry numbers of the month on each side. ``names``: accounts by the name they had before."""
    if before == after:
        return None
    was = {b: a for a, b in names.items()}

    def role(account: Account) -> str:
        """The role a person chose, also under the account's former name, else the suggestion: one for both sides."""
        for a in (account, was.get(account)):
            r = chosen.get(account_key(a[0], a[1])) if a else None
            if r and role_fits(r, account[2]):
                return r
        return suggest(account[2], account[1])

    found: dict[Any, dict[str, Any]] = {}
    for side, sign, lines in (("before", -1, before - after), ("now", 1, after - before)):
        for ln, times in lines.items():
            entry, day, account, amount, text, party = ln
            r = role(account)
            for i in range(times):
                e = found.setdefault(entry or (side, i, ln), {
                    "entry": entry, "date": day, "party": party, "description": text, "revenue": 0.0, "profit": 0.0,
                    "cash": 0.0, "lines": [],
                    "change": "changed" if entry and entry in had and entry in has else "removed" if sign < 0 else "added"})
                if r in PL_ROLES:
                    e["profit"] -= sign * amount
                    if r == "revenue":
                        e["revenue"] -= sign * amount
                elif r == "cash":
                    e["cash"] += sign * amount
                if e["lines"] and e["lines"][-1]["side"] != side:      # a changed entry goes by what it says now
                    e |= {"date": day, "party": party, "description": text}
                e["party"], e["description"] = e["party"] or party, e["description"] or text
                e["lines"].append({"side": side, "date": day, "account_code": account[0], "account": account[1],
                                   "debit": max(amount, 0.0), "credit": max(-amount, 0.0), "description": text, "party": party})
    entries = list(found.values())
    kinds = Counter(e["change"] for e in entries)
    out: dict[str, Any] = {"status": "changed", **{k: kinds[k] for k in ("added", "removed", "changed")}}
    for k in ("revenue", "profit", "cash"):
        out[k] = round(sum(e[k] for e in entries), places) + 0.0      # + 0.0: never a minus before a zero
        for e in entries:
            e[k] = round(e[k], places) + 0.0
    entries.sort(key=lambda e: (-max(abs(e[k]) for k in ("revenue", "profit", "cash")), e["date"], e["entry"] or ""))
    for e in entries[:MAX_ENTRIES]:
        e["more_lines"] = max(len(e["lines"]) - MAX_LINES, 0)
        e["lines"] = e["lines"][:MAX_LINES]
    return out | {"entries": entries[:MAX_ENTRIES], "more": max(len(entries) - MAX_ENTRIES, 0)}


def record(engine: Engine, c: sqlite3.Connection, ws_id: str, ds: dict[str, Any], table: str, runs: dict[str, str],
           old: Side, user_id: str | None, source_ref: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Compares the closed months with the lines now in ``table`` and writes a notice and an audit entry for each one
    that changed, in the caller's transaction. Returns their totals, for ``tell`` and for whoever imported. ``ds`` is the
    dataset as it was; ``source_ref`` is the one the new lines came with, when they came with one."""
    new = read(c, table, runs, old)
    if not old.rows and not new.rows:
        return []
    chosen = {r[0]: r[1] for r in c.execute("SELECT account_key, role FROM account_roles WHERE workspace_id = ? AND "
                                            "dataset_id = ?", (ws_id, ds["id"]))}
    places = decimals(c.execute("SELECT base_currency FROM workspaces WHERE id = ?", (ws_id,)).fetchone()[0])
    names = renamed(old, new)
    to = _compared_to(ds["source_ref"], ds["source_ref"] if source_ref is None else source_ref)
    before, after = _by_month(old.rows, names, to), _by_month(new.rows, {}, to)
    out = []
    for month, run_id in runs.items():
        if month not in before and month not in after:
            continue
        data: dict[str, Any] | None
        if not new.covers(month):
            data = {"status": "left", "first": new.first, "last": new.last}
        elif not old.covers(month):
            data = {"status": "back"}
        else:
            data = compare(before[month], after[month], old.entries.get(month, set()), new.entries.get(month, set()),
                           chosen, names, places)
        if data is None:
            continue
        c.execute("INSERT INTO close_changes (id, run_id, workspace_id, data, created_by, created_at) VALUES (?,?,?,?,?,?)",
                  (new_id("cx_"), run_id, ws_id, dumps(data), user_id, now()))
        # counts and totals only: a webhook's payload is limited, and the entries are on the page of the close
        found = {"month": month, "ledger": ds["name"], **{k: data[k] for k in TOTALS if k in data}}
        engine.audit(ws_id, user_id, ACTION, run_id, found, within=c)
        out.append(found | {"run_id": run_id})
    return out


def tell(engine: Engine, ws_id: str, user_id: str | None, found: list[dict[str, Any]]) -> None:
    """The outgoing webhooks, once the transaction is through."""
    for f in found:
        engine.tell_webhooks(ws_id, user_id, ACTION, f["run_id"], {k: v for k, v in f.items() if k != "run_id"})


def since_prepared(engine: Engine, run: dict[str, Any]) -> dict[str, Any]:
    """The changes that the figures of a close do not hold: those that came after it was last prepared. A month that is
    reopened and refreshed from the ledger has taken them in."""
    rows = engine.db.all("SELECT x.id, x.data, x.created_at, u.name AS by_name FROM close_changes x LEFT JOIN users u ON "
                         "u.id = x.created_by WHERE x.run_id = ? AND x.created_at > ? ORDER BY x.created_at DESC",
                         (run["id"], run["prepared_at"] or 0))
    return {"imports": [{"id": r["id"], "at": r["created_at"], "by_name": r["by_name"]} | loads(r["data"], {})
                        for r in rows[:MAX_SHOWN]], "more": max(len(rows) - MAX_SHOWN, 0)}
