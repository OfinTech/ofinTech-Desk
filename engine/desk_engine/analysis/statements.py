"""The CFO's pages, read from the same ledger as the KPIs: monthly financial statements, budget against actual by
line, receivables and payables by party with ageing, and anomalies in what was posted.

Everything is derived from ``Ledger`` (analysis/ledger.py) so the statements agree with the scorecard and the
executive overview at the workspace precision. Nothing here changes data.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from statistics import mean, pstdev
from typing import TYPE_CHECKING, Any

from ..currency import decimals, half_unit, rounding
from ..errors import Invalid
from .ledger import Ledger, open_item_order
from .overview import PL_LINES, fiscal_start
from .roles import PL_ROLES, account_key

if TYPE_CHECKING:
    from ..app import Engine

BS_SECTIONS: list[tuple[str, list[str]]] = [
    ("current_assets", ["cash", "receivables", "inventory", "other_current_assets"]),
    ("non_current_assets", ["fixed_assets", "other_non_current_assets"]),
    ("current_liabilities", ["payables", "other_current_liabilities", "short_term_debt"]),
    ("non_current_liabilities", ["long_term_debt", "other_non_current_liabilities"]),
]
AGE_BUCKETS = [(0, 30), (31, 60), (61, 90), (91, None)]
UNIT = 1_000_000            # the open items are added up in whole millionths, so nothing is lost between their sums
DUPLICATE_DAYS = 7          # two postings of one amount further apart than this are not held against each other


def _variance(actual: float, planned: float | None, cost: bool,
              money: Callable[[float | None], float | None], threshold: float) -> dict[str, Any]:
    """Actual less plan; favourable when a cost is under plan or income is over it."""
    if planned is None:
        return {"amount": None, "pct": None, "favourable": None}
    d = actual - planned
    return {"amount": money(d), "pct": round(d / abs(planned), 4) if abs(planned) > threshold else None,
            "favourable": (d <= 0) if cost else (d >= 0)}


def month_end(m: str) -> date:
    y, mo = int(m[:4]), int(m[5:7])
    nxt = date(y + 1, 1, 1) if mo == 12 else date(y, mo + 1, 1)
    return nxt - timedelta(days=1)


def _bucket(day: str, end: date) -> int:
    """The age bucket of a document at a date."""
    age = (end - date.fromisoformat(day)).days
    return next(n for n, (_, hi) in enumerate(AGE_BUCKETS) if hi is None or age <= hi)


def _minor_units(units: int, places: int) -> int:
    if places == 2:
        return round(round(units / UNIT, places) * 100)
    return round(Decimal(units) * 10 ** places / UNIT)


def _add_up(parts: list[int], total: int, places: int) -> list[int]:
    """Round the parts to minor units, assigning any gap to the part rounded furthest the other way."""
    out = [_minor_units(p, places) for p in parts]
    while gap := total - sum(out):
        step = 1 if gap > 0 else -1
        n = max((n for n, p in enumerate(parts) if p), key=lambda n: step * (parts[n] - out[n] * UNIT // 10 ** places))
        out[n] += step
    return out


@dataclass
class _Account:
    """One party's open items at a month end, and what they were at the month end before."""
    docs: list[list[Any]] = field(default_factory=list)     # [date, entry, open now, open at the month end before]
    unapplied: int = 0                                      # settlements that found no open document
    unapplied_before: int = 0
    raised: int = 0                                         # in the month
    settled: int = 0

    def aged(self, end: date, places: int, before: bool = False) -> tuple[int, list[int]]:
        """The balance in minor units, and the four buckets and the unapplied payments (as a minus) that add up to it."""
        parts = [0, 0, 0, 0, -(self.unapplied_before if before else self.unapplied)]
        for d in self.docs:
            if left := d[3 if before else 2]:
                parts[_bucket(d[0], end)] += left
        balance = _minor_units(sum(parts), places)
        return balance, _add_up(parts, balance, places)


def _open_items(led: Ledger, kind: str, m: str) -> dict[str, _Account]:
    """The ledger replayed once to the end of a month: each settlement goes to the party's oldest open documents. The
    state at the month end before is kept on the way, so both dates come from the same pass."""
    accounts: dict[str, _Account] = defaultdict(_Account)
    end = month_end(m).isoformat()
    in_month = False
    for ln in sorted(led.lines, key=lambda x: open_item_order(x, kind)):
        if led.role_of(ln) != kind or ln["date"] > end:
            continue
        if not in_month and ln["date"] >= m:
            in_month = True
            _keep(accounts)
        a = accounts[(ln.get("party") or "").strip() or "—"]
        debit, credit = round(ln["debit"] * UNIT), round(ln["credit"] * UNIT)
        raised, paid = (debit, credit) if kind == "receivables" else (credit, debit)
        if in_month:
            a.raised += raised
            a.settled += paid
        # some systems reverse an entry with a minus on the same side: that is the other side by another name
        up, left = max(raised, 0) + max(-paid, 0), max(paid, 0) + max(-raised, 0)
        if up:
            a.docs.append([ln["date"], ln["entry"], up, 0])
        for d in a.docs:
            if not left:
                break
            take = min(d[2], left)
            d[2] -= take
            left -= take
        a.unapplied += left
    if not in_month:
        _keep(accounts)
    return accounts


def _keep(accounts: dict[str, _Account]) -> None:
    for a in accounts.values():
        a.unapplied_before = a.unapplied
        for d in a.docs:
            d[3] = d[2]


def _standing(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Of the lines of one account, party and amount, in the order they were posted, the ones that still stand.

    A line on the other side takes away the nearest line before it: a posting and its reversal are the same amount
    on opposite sides, and are not two of anything. What is left is all on one side."""
    kept: list[dict[str, Any]] = []
    for ln in lines:
        side = ln["debit"] > ln["credit"]
        other = next((k for k in reversed(kept) if (k["debit"] > k["credit"]) != side), None)
        if other is None:
            kept.append(ln)
        else:
            kept.remove(other)
    return kept


class Statements:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def _load(self, ws_id: str, month: str | None) -> tuple[Ledger, dict[str, Any], int]:
        ev, meta = self.engine.analysis.evaluator(ws_id)
        months = ev.ledger.months
        if not months:
            raise Invalid("The general ledger has no dated lines yet.", code="no_ledger")
        i = months.index(month) if month in months else len(months) - 1
        return ev.ledger, meta, i

    # -- bank reconciliation ----------------------------------------------------------------------------------------------
    def bank_reconciliation(self, ws_id: str, workspace: dict[str, Any], statement: str | None = None,
                            month: str | None = None, account: str | None = None,
                            columns: dict[str, Any] | None = None) -> dict[str, Any]:
        """One month of a bank statement dataset against the ledger's bank and cash lines (analysis/reconcile.py).
        Reads only."""
        from ..costcentres.service import is_ledger
        from ..data.store import find_dataset, list_datasets, table_name
        from .reconcile import MAX_ROWS, detect_columns, mark_of, reconcile, statement_balances, statement_lines

        if statement:
            ds = find_dataset(self.engine, ws_id, statement)
            if is_ledger(ds):
                raise Invalid(f"“{ds['name']}” is a general ledger, not a bank statement. Name the dataset that holds "
                              "the bank's statement.", code="not_a_statement")
            cols = detect_columns(ds["columns"], columns)
        else:
            found = []
            for d in list_datasets(self.engine, ws_id):
                if is_ledger(d):
                    continue
                try:
                    found.append((d, detect_columns(d["columns"], columns)))
                except Invalid:
                    continue
            if not found:
                raise Invalid("No dataset in this workspace reads as a bank statement (a date column, and money in "
                              "and money out or one amount column). Import the bank's statement under Data, then "
                              "ask again.", code="no_statement")
            if len(found) > 1:
                raise Invalid("More than one dataset reads as a bank statement: "
                              + ", ".join(f"“{d['name']}”" for d, _ in found[:8]) + ". Say which one with statement.",
                              code="which_statement")
            ds, cols = found[0]
        keys = ", ".join(c["key"] for c in ds["columns"])
        places, money = decimals(workspace.get("base_currency")), rounding(workspace.get("base_currency"))
        rows = [list(r) for r in self.engine.db.conn.execute(
            f"SELECT {keys} FROM {table_name(ds['id'])} ORDER BY _row LIMIT ?", (MAX_ROWS,)).fetchall()]
        marks = mark_of(ds["columns"], rows, cols)
        lines, unread = statement_lines(rows, cols, marks, places)
        if marks:
            cols = cols | {"mark": marks.column}
        if not lines:
            raise Invalid(f"The statement “{ds['name']}” has no row with a date that can be read"
                          + (" and an amount whose debit or credit mark can be used." if marks else "."), code="no_statement")
        covered = sorted({x["date"][:7] for x in lines})
        m = month or covered[-1]
        if m not in covered:
            raise Invalid(f"The statement “{ds['name']}” has no rows in {m}: it covers {covered[0]} to {covered[-1]}.",
                          code="month_not_covered")
        led, meta, _ = self._load(ws_id, m)
        if m not in led.months:
            raise Invalid(f"The general ledger has no lines in {m}: it covers {led.months[0]} to {led.months[-1]}.",
                          code="month_not_covered")
        cash: dict[str, str] = {}
        for ln in led.lines:
            if led.role_of(ln) == "cash":
                cash.setdefault(account_key(ln["account_code"], ln["account"]),
                                f"{ln['account_code']} {ln['account']}".strip() if ln["account_code"] else ln["account"])
        if account:
            want = account.strip().lower()
            chosen = {k: n for k, n in cash.items() if want == k.split("|")[0].lower() or want in n.lower()}
            if not chosen:
                raise Invalid(f"No bank or cash account in the ledger matches “{account}”. The ledger's bank and cash "
                              "accounts are: " + ", ".join(sorted(cash.values())) + ".", code="no_such_account")
        else:
            chosen = cash
        if not chosen:
            raise Invalid("The general ledger has no account with the bank and cash role. Finance sets account roles "
                          "under Financial analysis.", code="no_cash_account")
        book = []
        for ln in led.lines:
            if ln["date"][:7] != m or account_key(ln["account_code"], ln["account"]) not in chosen:
                continue
            net = ln["debit"] - ln["credit"]
            book.append({"date": ln["date"], "entry": ln["entry"], "in": money(max(net, 0.0)),
                         "out": money(max(-net, 0.0)),
                         "text": " · ".join(x for x in (ln.get("description"), ln.get("party")) if x)})
        i = led.months.index(m)
        closing = sum(led.balances.get(k, {}).get(m, 0.0) for k in chosen)
        movement = sum(x["in"] - x["out"] for x in book)
        opening = (sum(led.balances.get(k, {}).get(led.months[i - 1], 0.0) for k in chosen) if i > 0
                   else closing - movement)
        s_open, s_close, s_date = statement_balances(lines, m, places)
        in_month = [x for x in lines if x["date"][:7] == m]
        r = reconcile(in_month, book, statement_opening=s_open, statement_closing=s_close,
                      book_opening=money(opening), book_closing=money(closing), places=places)
        return r | {"month": m, "months": led.months, "as_of": month_end(m).isoformat(), "statement_date": s_date,
                    "statement": {"id": ds["id"], "name": ds["name"], "rows": len(rows), "unread_rows": unread,
                                  "truncated": len(rows) >= MAX_ROWS,
                                  "columns": {k: ds["columns"][v]["name"] for k, v in cols.items()}},
                    "accounts": sorted(chosen.values()), "other_cash_accounts": sorted(set(cash.values()) - set(chosen.values())),
                    "currency": workspace.get("base_currency"), "provenance": self.engine.overview._provenance(meta),
                    "ledger": meta["ledger"]}

    # -- an account's lines, whole entries, and what moved a month's profit (analysis/activity.py) -------------------------
    def _span(self, led: Ledger, first: str | None, last: str | None) -> tuple[str, str]:
        """The months asked for, inside what the ledger covers: all of it when neither is given, one month when
        only one is."""
        lo, hi = first or last or led.months[0], last or first or led.months[-1]
        if lo > hi:
            raise Invalid(f"The period runs backwards: {lo} is after {hi}.", code="bad_period")
        for m in (lo, hi):
            if m not in led.months:
                raise Invalid(f"No ledger data for {m}: the ledger covers {led.months[0]} to {led.months[-1]}.",
                              code="month_not_covered")
        return lo, hi

    def _about(self, workspace: dict[str, Any], led: Ledger, meta: dict[str, Any]) -> dict[str, Any]:
        return {"months": led.months, "currency": workspace.get("base_currency"),
                "provenance": self.engine.overview._provenance(meta), "ledger": meta["ledger"]}

    def account_activity(self, ws_id: str, workspace: dict[str, Any], account: str, first: str | None = None,
                         last: str | None = None, party: str | None = None) -> dict[str, Any]:
        from .activity import account_activity, chart, match_accounts

        led, meta, _ = self._load(ws_id, None)
        lo, hi = self._span(led, first, last)
        accounts = chart(led)
        keys = match_accounts(accounts, account)
        listed = sorted(accounts.values(), key=lambda a: (a["code"], a["name"]))
        return self._about(workspace, led, meta) | {
            "asked": account, "first": lo, "last": hi, "chart": listed if len(keys) != 1 else [],
            "matches": [accounts[k] for k in keys],
            "accounts": [account_activity(led, k, lo, hi, party) for k in keys[:4]]}

    def ledger_entries(self, ws_id: str, workspace: dict[str, Any], entry: str | None = None, search: str | None = None,
                       first: str | None = None, last: str | None = None) -> dict[str, Any]:
        from .activity import find_entries

        led, meta, _ = self._load(ws_id, None)
        lo, hi = self._span(led, first, last)
        return self._about(workspace, led, meta) | find_entries(led, lo, hi, entry, search)

    def cash_runway(self, ws_id: str, workspace: dict[str, Any], month: str | None = None, span: int = 3,
                    changes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        from .runway import cash_runway

        led, meta, i = self._load(ws_id, month)
        return self._about(workspace, led, meta) | cash_runway(led, led.months[i], span, changes)

    def weekly_cash(self, ws_id: str, workspace: dict[str, Any], month: str | None = None, customer_terms: Any = None,
                    supplier_terms: Any = None, floor: Any = None) -> dict[str, Any]:
        from .weekly_cash import weekly_cash

        led, meta, i = self._load(ws_id, month)
        return self._about(workspace, led, meta) | weekly_cash(led, led.months[i], customer_terms, supplier_terms, floor)

    def profit_drivers(self, ws_id: str, workspace: dict[str, Any], month: str | None = None, against: str = "average",
                       span: int = 6) -> dict[str, Any]:
        from .activity import profit_drivers

        led, meta, i = self._load(ws_id, month)
        return self._about(workspace, led, meta) | profit_drivers(led, led.months[i], against, span)

    # -- statements -------------------------------------------------------------------------------------------------------
    def statements(self, ws_id: str, workspace: dict[str, Any], month: str | None = None, periods: int = 12) -> dict[str, Any]:
        led, meta, i = self._load(ws_id, month)
        months = led.months
        cols = months[max(0, i - periods + 1): i + 1]
        m = months[i]
        fy_first = fiscal_start(m, int(workspace.get("fiscal_year_start_month") or 1))
        ytd = [x for x in months[: i + 1] if x >= fy_first]
        plan = self.engine.overview._plan_lines(ws_id, meta)

        money = rounding(workspace.get("base_currency"))

        def flow(name: str, x: str) -> float:
            return led.value(name, x) or 0.0

        pl = []
        for name, kind, drill in PL_LINES:
            pl.append({"measure": name, "kind": kind, "drillable": drill, "values": [money(flow(name, x)) for x in cols],
                       "ytd": money(sum(flow(name, x) for x in ytd)),
                       "plan": [money(plan[name].get(x)) if name in plan else None for x in cols] if name in plan else None,
                       "accounts": len(led.by_account.get(name, {}).get(m, {})) if drill else 0})
        rev = [flow("revenue", x) for x in cols]
        margins = {name: [round(flow(name, x) / r, 4) if r else None for x, r in zip(cols, rev, strict=False)]
                   for name, kind, _ in PL_LINES if kind in ("subtotal", "total")}

        def stock(name: str, x: str) -> float:
            return led.value(name, x) or 0.0

        bs = []
        for section, roles in BS_SECTIONS:
            rows = [{"measure": r, "values": [money(stock(r, x)) for x in cols],
                     "accounts": len(led.by_account.get(r, {}).get(m, {}))} for r in roles]
            bs.append({"section": section, "rows": rows, "total": [money(sum(stock(r, x) for r in roles)) for x in cols]})
        totals = {k: [money(stock(k, x)) for x in cols] for k in ("total_assets", "total_liabilities", "equity", "working_capital", "net_debt")}
        # The accounting identity, shown so a reader can see the two sides tie: assets = liabilities + equity. With
        # equity derived as assets less liabilities it ties by construction; the independent check against the
        # equity accounts is a later change (docs/DECISIONS pending). Here it is the line the eye looks for first.
        totals["total_liabilities_equity"] = [money(stock("total_liabilities", x) + stock("equity", x)) for x in cols]

        cf = []
        first = months.index(cols[0])
        prev_cash: float | None = stock("cash", months[first - 1]) if first > 0 else None
        for x in cols:
            ocf, icf, fin = flow("ocf", x), flow("icf", x), flow("fcf_fin", x)
            closing = stock("cash", x)
            opening = prev_cash if prev_cash is not None else closing - (ocf + icf + fin)
            cf.append({"month": x, "operating": money(ocf), "investing": money(icf), "financing": money(fin), "net": money(ocf + icf + fin),
                       "opening": money(opening), "closing": money(closing), "unexplained": money(closing - opening - (ocf + icf + fin)),
                       "cash_in": money(flow("cash_in", x)), "cash_out": money(flow("cash_out", x)), "free": money(ocf + icf)})
            prev_cash = closing
        return {"month": m, "months": months, "columns": cols, "fiscal_year_start": fy_first, "currency": workspace.get("base_currency"),
                "provenance": self.engine.overview._provenance(meta), "plan": meta.get("plan"),
                "profit_and_loss": {"lines": pl, "margins": margins}, "balance_sheet": {"sections": bs, "totals": totals},
                "cash_flow": cf, "ledger": meta["ledger"]}

    # -- budget against actual --------------------------------------------------------------------------------------------
    def budget(self, ws_id: str, workspace: dict[str, Any], month: str | None = None) -> dict[str, Any]:
        led, meta, i = self._load(ws_id, month)
        money = rounding(workspace.get("base_currency"))
        threshold = half_unit(decimals(workspace.get("base_currency")))
        months = led.months
        m = months[i]
        fy_first = fiscal_start(m, int(workspace.get("fiscal_year_start_month") or 1))
        ytd = [x for x in months[: i + 1] if x >= fy_first]
        plan = self.engine.overview._plan_lines(ws_id, meta)
        lines = []
        for name, kind, drill in PL_LINES:
            actual = led.value(name, m) or 0.0
            actual_ytd = sum(led.value(name, x) or 0.0 for x in ytd)
            p = plan.get(name)
            planned = p.get(m) if p else None
            planned_ytd = sum(p.get(x, 0.0) for x in ytd if x in p) if p else None
            lines.append({"measure": name, "kind": kind, "drillable": drill, "actual": money(actual),
                          "plan": money(planned), "variance": _variance(actual, planned, kind == "cost", money, threshold),
                          "actual_ytd": money(actual_ytd), "plan_ytd": money(planned_ytd),
                          "variance_ytd": _variance(actual_ytd, planned_ytd, kind == "cost", money, threshold)})
        # the accounts behind the largest unfavourable cost variances this month, so the CFO sees where
        drivers = []
        for ln in lines:
            if ln["kind"] == "cost" and ln["variance"]["amount"] and not ln["variance"]["favourable"]:
                prev = months[i - 1] if i >= 1 else None
                accts = led.by_account.get(ln["measure"], {}).get(m, {})
                before = led.by_account.get(ln["measure"], {}).get(prev, {}) if prev else {}
                top = sorted(accts.items(), key=lambda kv: -(kv[1] - before.get(kv[0], 0.0)))[:3]
                drivers.append({"measure": ln["measure"], "over_by": ln["variance"]["amount"],
                                "accounts": [{"key": k, "account": led.names.get(k, k), "value": money(v), "previous": money(before.get(k))}
                                             for k, v in top]})
        return {"month": m, "months": months, "fiscal_year_start": fy_first, "currency": workspace.get("base_currency"),
                "provenance": self.engine.overview._provenance(meta), "plan": meta.get("plan"), "has_plan": bool(plan),
                "lines": lines, "drivers": sorted(drivers, key=lambda d: -(d["over_by"] or 0))[:4]}

    # -- receivables and payables by party, with ageing --------------------------------------------------------------------
    def parties(self, ws_id: str, workspace: dict[str, Any], kind: str, month: str | None = None, limit: int = 60) -> dict[str, Any]:
        if kind not in ("receivables", "payables"):
            raise Invalid("kind is receivables or payables.")
        led, meta, i = self._load(ws_id, month)
        places = decimals(workspace.get("base_currency"))
        scale = 10 ** places
        open_threshold = UNIT // (2 * scale)
        money = rounding(workspace.get("base_currency"))
        months = led.months
        m = months[i]
        end = month_end(m)
        since = month_end(months[i - 1]) if i else None            # the ledger's first month has none before it
        rows, changes, moved = [], [], []
        for party, a in _open_items(led, kind, m).items():
            closing, now = a.aged(end, places)
            opening, then = a.aged(since, places, before=True) if since else (0, [0] * 5)
            if not any(now) and not a.raised and not a.settled:
                continue
            raised, less = _add_up([a.raised, -a.settled], closing - opening, places)
            open_docs = [d for d in a.docs if d[2] > open_threshold]
            row = {"party": party, "opening": opening / scale, "raised": raised / scale, "settled": -less / scale,
                   "closing": closing / scale}
            rows.append({**row, "buckets": [b / scale for b in now[:4]], "unapplied": -now[4] / scale,
                         "overdue_30": sum(now[1:4]) / scale, "oldest": min((d[0] for d in open_docs), default=None),
                         "open_documents": len(open_docs)})
            if since is None:
                continue
            # what is open now was open then too, unless it is of this month, and that is at most 30 days old
            older: dict[tuple[str, str], list[int]] = {}           # (date, entry) -> [open now, bucket then, bucket now]
            for day, entry, left, _ in a.docs:
                if left > open_threshold and (was := _bucket(day, since)) < (is_now := _bucket(day, end)):
                    older.setdefault((day, entry), [0, was, is_now])[0] += left
            moved += [{"party": party, "entry": entry, "date": day, "amount": _minor_units(left, places) / scale, "from": was, "to": is_now}
                      for (day, entry), (left, was, is_now) in older.items()]
            step = [x - y for x, y in zip(now, then, strict=True)]
            changes.append({**row, "buckets": [x / scale for x in step[:4]], "unapplied": -step[4] / scale})
        rows.sort(key=lambda r: -abs(r["closing"] or 0))
        total = sum(r["closing"] or 0 for r in rows)
        totals = {"closing": money(total), "buckets": [money(sum(r["buckets"][n] or 0 for r in rows)) for n in range(4)],
                  "overdue_30": money(sum(r["overdue_30"] or 0 for r in rows)), "unapplied": money(sum(r["unapplied"] or 0 for r in rows)),
                  "raised": money(sum(r["raised"] or 0 for r in rows)), "settled": money(sum(r["settled"] or 0 for r in rows))}
        ledger_balance = led.value(kind, m) or 0.0
        return {"month": m, "months": months, "kind": kind, "currency": workspace.get("base_currency"),
                "provenance": self.engine.overview._provenance(meta), "as_of": end.isoformat(),
                "ledger_balance": money(ledger_balance), "difference": money(ledger_balance - total),
                "with_party": sum(1 for r in rows if r["party"] != "—"), "rows": rows[:limit], "count": len(rows), "totals": totals,
                "changes": self._changes(since, changes, moved, limit, places),
                "buckets": [{"from": lo, "to": hi} for lo, hi in AGE_BUCKETS]}

    @staticmethod
    def _changes(since: date | None, rows: list[dict[str, Any]], moved: list[dict[str, Any]],
                 limit: int, places: int) -> dict[str, Any]:
        """What changed since the month end before, over every party; the lists are cut to ``limit``, the totals are not.

        The parties with the most invoiced and settled come first, then those whose balance only grew older: one that
        paid everything has no balance left to be sorted by."""
        def total(key: str) -> float:
            return round(sum(r[key] for r in rows), places)

        rows.sort(key=lambda r: (-(abs(r["raised"]) + abs(r["settled"])), -sum(abs(b) for b in r["buckets"])))
        moved.sort(key=lambda d: (-d["amount"], d["date"]))
        return {"since": since.isoformat() if since else None, "rows": rows[:limit], "count": len(rows),
                "totals": {**{k: total(k) for k in ("opening", "raised", "settled", "closing", "unapplied")},
                           "buckets": [round(sum(r["buckets"][n] for r in rows), places) for n in range(4)]} if since else None,
                "moved": moved[:limit], "moved_count": len(moved), "moved_total": round(sum(d["amount"] for d in moved), places)}

    # -- anomalies ----------------------------------------------------------------------------------------------------------
    def anomalies(self, ws_id: str, workspace: dict[str, Any], month: str | None = None) -> dict[str, Any]:
        led, meta, i = self._load(ws_id, month)
        places = decimals(workspace.get("base_currency"))
        threshold = half_unit(places)
        money = rounding(workspace.get("base_currency"))
        months = led.months
        m = months[i]
        rev = [led.value("revenue", x) or 0.0 for x in months[max(0, i - 2): i + 1]]
        materiality = max(500.0, 0.01 * (sum(rev) / len(rev) if rev else 0.0))
        out: list[dict[str, Any]] = []
        history = months[max(0, i - 12): i]
        for role in PL_ROLES:
            keys = {k for x in months[: i + 1] for k in led.by_account.get(role, {}).get(x, {})}
            for key in keys:
                series = [led.by_account[role].get(x, {}).get(key, 0.0) for x in history]
                now = led.by_account[role].get(m, {}).get(key, 0.0)
                posted_before = [v for v in series if abs(v) > threshold]
                name = led.names.get(key, key)
                if not posted_before and abs(now) >= materiality:
                    out.append({"kind": "new_account", "measure": role, "key": key, "account": name, "value": money(now), "level": "medium"})
                    continue
                if len(posted_before) >= 4:
                    recent = series[-3:]
                    if len(recent) == 3 and all(abs(v) > threshold for v in recent) and abs(now) < threshold and abs(mean(recent)) >= materiality:
                        out.append({"kind": "missing_posting", "measure": role, "key": key, "account": name, "average": money(mean(recent)),
                                    "level": "medium"})
                        continue
                    mu, sd = mean(series[-6:]), pstdev(series[-6:])
                    diff = now - mu
                    if abs(diff) >= materiality and (sd == 0 or abs(diff) / sd >= 2.5) and abs(diff) >= 0.3 * max(abs(mu), 1):
                        out.append({"kind": "unusual_amount", "measure": role, "key": key, "account": name, "value": money(now),
                                    "average": money(mu), "change": round(diff / abs(mu), 4) if abs(mu) > threshold else None,
                                    "level": "high" if abs(diff) >= 3 * materiality else "medium"})
        def posted(x: dict[str, Any]) -> tuple[str, int]:
            return x["date"], x.get("row") or 0

        def close_together(a: dict[str, Any], b: dict[str, Any]) -> bool:
            return (led.entry_of(a) != led.entry_of(b)
                    and (date.fromisoformat(b["date"]) - date.fromisoformat(a["date"])).days <= DUPLICATE_DAYS)

        # possible duplicates: same account, party and amount within seven days, in different entries. A posting
        # and its reversal are taken away first (``_standing``): until 11 Dec 2026 the amount was compared without
        # its side, and a bill entered to the wrong account and reversed the next day was reported as posted twice.
        seen: dict[tuple[str, str, float], list[dict[str, Any]]] = defaultdict(list)
        for ln in led.lines:
            if ln["date"][:7] != m:
                continue
            role = led.role_of(ln)
            if role not in PL_ROLES:
                continue
            amt = round(abs(ln["debit"] - ln["credit"]), places)
            if amt < materiality / 2:
                continue
            key = (account_key(ln["account_code"], ln["account"]), (ln.get("party") or "").strip().lower(), amt)
            seen[key].append(ln)
        for (akey, _party, amt), lines in seen.items():
            for a, b in pairwise(_standing(sorted(lines, key=posted))):
                if close_together(a, b):
                    out.append({"kind": "possible_duplicate", "measure": led.role_of(a), "key": akey, "account": led.names.get(akey, akey),
                                "value": money(amt), "party": (a.get("party") or "").strip() or None, "entries": [a["entry"], b["entry"]],
                                "dates": [a["date"], b["date"]], "level": "high"})
        # paid twice: one supplier, one amount, two entries that each take money out of the bank against what is
        # owed, within seven days. The second is in the month asked about; the first may be in the last days of
        # the month before. Told by the payable line, so a payment that settles several bills is held line by
        # line, and a reversal or a credit note (no money leaves) is never one of the two. A payment with no
        # supplier on it cannot be said to be to the same one, and is left alone.
        first_day = (date.fromisoformat(m + "-01") - timedelta(days=DUPLICATE_DAYS)).isoformat()
        last_day = month_end(m).isoformat()
        near = [ln for ln in led.lines if first_day <= ln["date"] <= last_day]
        money_out = {led.entry_of(ln) for ln in near if led.role_of(ln) == "cash" and ln["credit"] > ln["debit"]}
        paid: dict[tuple[str, str, float], list[dict[str, Any]]] = defaultdict(list)
        for ln in near:
            party = (ln.get("party") or "").strip()
            amt = round(ln["debit"] - ln["credit"], places)
            if led.entry_of(ln) not in money_out or not party or amt < materiality / 2 or led.role_of(ln) != "payables":
                continue
            paid[(account_key(ln["account_code"], ln["account"]), party.lower(), amt)].append(ln)
        for (akey, _party, amt), lines in paid.items():
            for a, b in pairwise(sorted(lines, key=posted)):
                if close_together(a, b) and b["date"][:7] == m:
                    out.append({"kind": "duplicate_payment", "measure": "payables", "key": akey, "account": led.names.get(akey, akey),
                                "value": money(amt), "party": (a.get("party") or "").strip(), "entries": [a["entry"], b["entry"]],
                                "dates": [a["date"], b["date"]], "level": "high"})
        order = {"high": 0, "medium": 1}
        out.sort(key=lambda a: (order[a["level"]], -abs(a.get("value") or a.get("average") or 0)))
        return {"month": m, "months": months, "currency": workspace.get("base_currency"), "materiality": money(materiality),
                "provenance": self.engine.overview._provenance(meta), "items": out[:40], "count": len(out),
                "history_months": len(history)}
