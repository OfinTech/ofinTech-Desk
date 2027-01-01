"""The fixed-asset register, rebuilt from the ledger, and the depreciation charged held against it. Pure functions.

What the ledger says is taken from it: what was bought, when, for how much, and what was taken out again. What it does
not say is asked for and never assumed: the method, the life, the residual value and the first month of each class (a
class is one cost account), the day an asset in an opening balance was bought, and the line a credit belongs to when no
single line has its amount. Until it is answered there is no figure to compare with, and the register says what is
missing. A difference is shown and nothing is proposed from it.

Amounts are in the currency's smallest unit inside this module and money in what it returns.
"""

from __future__ import annotations

import calendar
from collections import Counter, defaultdict
from datetime import date, timedelta
from fractions import Fraction
from typing import Any

from ..analysis.ledger import opening_from_balance_sheet
from ..analysis.roles import PL_ROLES, account_key, suggest
from ..costcentres.rules import norm
from ..currency import half_unit
from .compute import COST_ROLES, Accounts, line_ref, month_end
from .period import spread

MAX_ROWS = 500          # register lines kept for the page; every total counts all of them
MAX_MONTHS = 36         # months compared one by one; the balance counts every month
MAX_LINES = 12          # ledger lines kept behind each one
OPENING_WORDS = [norm(w) for w in (
    "opening balance", "opening balances", "opening entry", "brought forward", "balance b/f", "رصيد افتتاحي",
    "الرصيد الافتتاحي", "أرصدة افتتاحية", "الأرصدة الافتتاحية", "قيد افتتاحي", "القيد الافتتاحي", "saldo inicial",
    "saldos iniciales", "asiento de apertura", "solde d'ouverture", "soldes d'ouverture", "à nouveau", "à nouveaux")]

Entry = list[tuple[str, int, dict[str, Any]]]       # account key, debit less credit in units, the ledger line


def before_ledger(lines: list[dict[str, Any]], bs_rows: list[list[Any]], places: int = 2) -> list[dict[str, Any]]:
    """What a synced balance sheet holds on asset accounts and the ledger's lines do not show, because it came before
    them: as lines without an entry, on the ledger's first day. An account that did not move at all since then is on the
    balance sheet only."""
    if not lines or not bs_rows:
        return []
    opening, info = opening_from_balance_sheet(lines, bs_rows)
    first = min(ln["date"] for ln in lines)
    accounts = {account_key(ln["account_code"], ln["account"]): (ln["account_code"], ln["account"], ln["account_class"])
                for ln in lines}
    known = {norm(n) for code, name, _ in accounts.values() for n in (name, f"{code} {name}", f"{code} - {name}")}
    least = half_unit(places)
    found = [(*accounts[k], v) for k, v in opening.items() if accounts[k][2] == "Asset"]
    found += [(None, str(r[3]), "Asset", float(r[4] or 0)) for r in bs_rows
              if str(r[0])[:10] == info["as_of"] and r[1] == "Assets" and r[3] and norm(r[3]) not in known]
    return [{"date": first, "entry": None, "account_code": code, "account": name, "account_class": cls, "debit": max(v, 0.0),
             "credit": max(-v, 0.0), "description": None, "party": None} for code, name, cls, v in found if abs(v) >= least]


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def _half_up(v: Fraction) -> int:
    return int(v + Fraction(1, 2))


def schedule(units: int, bought: date, setting: dict[str, Any],
             sold: date | None = None) -> tuple[dict[str, int], date, date]:
    """Straight-line depreciation of an amount, month by month, with the first and the last day of its life.

    The months are shared as those of a prepayment are (``period.spread``). ``starts`` says how the month of purchase
    counts, and the month of sale follows from it: ``day`` counts both by days, ``month`` has a full first month and none
    in the month of sale, ``next`` starts the month after and has a full month of sale."""
    starts = setting["starts"]

    def from_(d: date) -> date:
        return d if starts == "day" else d.replace(day=1) if starts == "month" else _add_months(d.replace(day=1), 1)

    start = from_(bought)
    end = _add_months(start, setting["life_months"]) - timedelta(days=1)
    shares = spread(units - _half_up(units * Fraction(str(setting["residual_pct"])) / 100), start, end)
    if sold is None:
        return shares, start, end
    stop = from_(sold)                          # the first day it is no longer depreciated
    out = {m: c for m, c in shares.items() if m < stop.isoformat()[:7]}
    m = stop.isoformat()[:7]
    if m in shares and stop.day > 1:
        a = start.day if start.isoformat()[:7] == m else 1
        b = end.day if end.isoformat()[:7] == m else calendar.monthrange(stop.year, stop.month)[1]
        out[m] = _half_up(Fraction(shares[m] * max(min(stop.day - 1, b) - a + 1, 0), b - a + 1))
    return out, start, end


def _is_opening(ent: Entry, day: str, first: str, accts: Accounts, accumulated: set[str]) -> bool:
    """An entry that brings balances in from before the ledger: it says so, it sets balances against equity on the
    ledger's first day, or it brings in a cost with its depreciation and no charge."""
    texts = {norm(ln.get(f)) for _, _, ln in ent for f in ("type", "entry", "description")}
    if "opening" in texts or any(f" {w} " in f" {t} " for t in texts for w in OPENING_WORDS):
        return True
    roles = {accts.info[k]["role"] for k, _, _ in ent}
    if roles & set(PL_ROLES):
        return False
    return (day == first and "equity" in roles) or (
        any(k in accumulated and c < 0 for k, c, _ in ent)
        and any(k not in accumulated and c > 0 and accts.info[k]["role"] == "fixed_assets" for k, c, _ in ent))


def _state(expected: int | None, charged: int, entries: int, pieces: int) -> str:
    """How a month's charge compares. Each piece of the register is rounded to the smallest unit, so one unit a piece is
    not a difference to look at; the figure is shown all the same."""
    if expected is None:
        return "unknown"
    if abs(charged - expected) <= pieces:
        return "agrees"
    if not charged:
        return "none"
    if entries > 1 and abs(charged - 2 * expected) <= 2 * pieces:
        return "twice"
    return "low" if charged < expected else "high"


def _names(name: str) -> set[str]:
    return {w for w in norm("".join(c if c.isalnum() else " " for c in norm(name))).split() if len(w) > 3}


def _linked(name: str, cost: list[dict[str, Any]]) -> str | None:
    """The class an accumulated depreciation account is for: the one with most words of its name in common, a word and
    its plural being the same. None when no class or more than one fits."""
    words = _names(name)
    common = {a["key"]: sum(any(w.startswith(v) or v.startswith(w) for v in words) for w in _names(a["name"])) for a in cost}
    best = max(common.values(), default=0)
    found = [k for k, n in common.items() if n == best]
    return found[0] if best and len(found) == 1 else None


def _sale(ent: Entry, accts: Accounts, accumulated: set[str], units: int) -> tuple[int, int, int] | None:
    """What the entry that took a cost out says beside it: the depreciation taken out, what was received (net of tax)
    and the gain. None when the entry does not hold the whole sale."""
    role = {k: accts.info[k]["role"] for k, _, _ in ent}
    if sum(1 for k, _, _ in ent if role[k] == "fixed_assets" and k not in accumulated) != 1:
        return None
    removed = sum(c for k, c, _ in ent if k in accumulated and c > 0)
    result = sum(c for k, c, _ in ent if role[k] in PL_ROLES and role[k] != "depreciation")
    received = sum(c for k, c, _ in ent if role[k] != "fixed_assets" and role[k] not in PL_ROLES)
    whole = removed + received + result == units and result != units
    return (removed, received, -result) if whole else None


def register(lines: list[dict[str, Any]], accts: Accounts, month: str, choices: dict[str, dict[str, Any]] | None = None,
             before: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """The register at the end of ``month``; None when the ledger has no fixed assets.

    ``choices`` holds what people gave: ``class`` by account, ``bought`` by register line (a day), ``of`` by credit (the
    line it belongs to). ``before`` holds what came before the ledger and no entry in it shows (``before_ledger``); its
    accounts are in ``accts`` too."""
    choices = choices or {}
    places, unit = accts.places, 10 ** accts.places
    settings, bought, taken_from = (choices.get(k) or {} for k in ("class", "bought", "of"))
    last = month_end(month)
    fixed = {k for k, a in accts.info.items() if a["role"] == "fixed_assets"}
    accumulated = {k for k in fixed if suggest("Expense", accts.info[k]["name"]) == "depreciation"}
    first = min((ln["date"] for ln in lines), default=last)

    entries: dict[tuple[str, str], Entry] = defaultdict(list)
    ledger: Counter[str] = Counter()            # what the accounts hold, summed apart from the register
    for ln in lines:
        if ln["date"] <= last:
            k, c = account_key(ln["account_code"], ln["account"]), round((ln["debit"] - ln["credit"]) * unit)
            entries[ln["date"], ln["entry"]].append((k, c, ln))
            ledger[k] += c

    rows: list[dict[str, Any]] = []
    credits: list[dict[str, Any]] = []
    charges: list[dict[str, Any]] = []
    seen: Counter[str] = Counter()

    def add(k: str, c: int, day: str, entry: str | None, ln: dict[str, Any], ent: Entry, is_opening: bool) -> None:
        # a line without an entry number is called by its row, which another upload changes
        name = entry if entry and not entry.startswith("row ") else f"{day} {norm(ln.get('description'))[:80]}"
        # in cents whatever the currency: what people answered is saved under this key
        name = f"{name}|{k}|{round((ln['debit'] - ln['credit']) * 100)}"
        seen[name] += 1
        x = {"key": name + (f"#{seen[name]}" if seen[name] > 1 else ""), "account": k, "units": abs(c), "date": day,
             "entry": entry, "ln": ln, "ent": ent}
        if c < 0:
            credits.append(x | {"row": None, "by": None, "taken": None})
            return
        given = bought.get(x["key"]) if is_opening else None
        given = given if given and given["date"] <= day else None
        rows.append(x | {"opening": is_opening, "left": abs(c), "parts": [], "given": given,
                         "bought": date.fromisoformat(given["date"] if given else day) if given or not is_opening else None})

    for ln in before or []:
        k, c = account_key(ln["account_code"], ln["account"]), round((ln["debit"] - ln["credit"]) * unit)
        ledger[k] += c
        if k in fixed - accumulated:
            add(k, c, first, None, ln, [], True)
    cost_accounts: set[str] = set()             # the cost accounts depreciation was charged to
    opened: set[str] = set()
    for (day, entry), ent in sorted(entries.items(), key=lambda kv: kv[0]):
        if not any(k in fixed for k, _, _ in ent):
            continue
        is_opening = _is_opening(ent, day, first, accts, accumulated)
        if is_opening:
            opened.add(day)
        debited = {k for k, c, _ in ent if c > 0 and accts.info[k]["role"] in COST_ROLES}
        credited = {k for k, c, _ in ent if c < 0}
        charge = sum(c for k, c, _ in ent if accts.info[k]["role"] == "depreciation")
        # depreciation written off the asset's own account, in a ledger without an accumulated depreciation account
        direct = bool(charge) and not is_opening and not accumulated & {k for k, _, _ in ent} and charge == -sum(
            c for k, c, _ in ent if k in fixed)
        for k, c, ln in ent:
            if k not in fixed or not c:
                continue
            if k in accumulated or direct:
                if direct or (not is_opening and (debited if c < 0 else credited & cost_accounts)):
                    charges.append({"account": k, "units": -c, "date": day, "entry": entry, "ln": ln})
                    cost_accounts |= debited if c < 0 else set()
            else:
                add(k, c, day, entry, ln, ent, is_opening)
    if not rows and not credits and not charges:
        return None

    # which line each credit takes from: the one a person named, or the only one of its amount
    alike: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        alike[r["account"], r["units"]].append(r)
    for named in (True, False):
        for x in credits:
            given = taken_from.get(x["key"])
            if x["row"] or bool(given) != named:
                continue
            if named:
                found = [r for r in rows if r["key"] == given["line"] and r["account"] == x["account"]
                         and r["date"] <= x["date"] and r["left"] >= x["units"]]
            else:
                found = [r for r in alike[x["account"], x["units"]] if r["date"] <= x["date"] and not r["parts"]]
                if len(found) > 1 and len({r["bought"] for r in found} | {None}) != 2:
                    found = []          # bought on different days, or on days nobody gave
            if found:
                x["row"], x["by"] = found[0], given
                found[0]["left"] -= x["units"]
                found[0]["parts"].append(x)

    due: dict[str, Counter[str]] = defaultdict(Counter)     # by class, what each month should have charged
    pieces: Counter[str] = Counter()
    for r in rows:
        s = settings.get(r["account"])
        r["needs"] = "life" if not s else "date" if s["method"] != "none" and not r["bought"] else None
        r["month"] = r["to_date"] = 0
        r["start"] = r["end"] = None
        if r["needs"] or s["method"] == "none":
            for x in r["parts"]:
                x["taken"] = None if r["needs"] else 0
            continue
        for units, x in [(r["left"], None), *((x["units"], x) for x in r["parts"])]:
            if not units:
                continue
            shares, r["start"], r["end"] = schedule(units, r["bought"], s, date.fromisoformat(x["date"]) if x else None)
            so_far = {m: c for m, c in shares.items() if m <= month}
            due[r["account"]].update(so_far)
            pieces[r["account"]] += 1
            r["month"] += so_far.get(month, 0)
            if x:
                x["taken"] = sum(so_far.values())
            else:
                r["to_date"] = sum(so_far.values())

    moved = {x["account"] for x in (*rows, *credits, *charges)}
    cost = sorted((accts.info[k] for k in (fixed - accumulated) & moved),
                  key=lambda a: (a["code"] or "", a["name"]))
    direct_by = Counter()
    for x in charges:
        if x["account"] not in accumulated:
            direct_by[x["account"]] += x["units"]
    classes = []
    for a in cost:
        k = a["key"]
        in_register = sum(r["left"] for r in rows if r["account"] == k) - direct_by[k]
        classes.append({"key": k, "code": a["code"], "name": a["name"], "setting": settings.get(k),
                        "register": in_register / unit, "ledger": ledger[k] / unit,
                        "difference": (ledger[k] - in_register) / unit})

    # a class is compared with its own accumulated depreciation account; the ones without one are compared together
    link = {k: _linked(accts.info[k]["name"], cost) for k in accumulated if ledger[k] or k in moved}
    own = set(link.values()) - {None}
    together = [a for a in cost if a["key"] not in own and (
        (settings.get(a["key"]) or {}).get("method") != "none" or direct_by[a["key"]])]
    shared = [k for k, c in link.items() if c is None]
    groups = [([a], [k for k, c in link.items() if c == a["key"]]) for a in cost if a["key"] in own]
    if together or shared:
        groups.append((together, shared))
    # the balances of an opening entry on the last day of a month hold that month's charge already
    months, m = [], first[:7]
    if any(d == month_end(m) for d in opened):
        m = _add_months(date.fromisoformat(f"{m}-01"), 1).isoformat()[:7]
    while m <= month:
        months.append(m)
        m = _add_months(date.fromisoformat(f"{m}-01"), 1).isoformat()[:7]

    checks = []
    for members, accounts in groups:
        keys = {a["key"] for a in members}
        mine = [x for x in charges if x["account"] in keys or x["account"] in accounts]
        missing = {"life": sum(1 for a in members if a["key"] not in settings),
                   "date": sum(1 for r in rows if r["account"] in keys and r["needs"] == "date"),
                   "of": sum(1 for x in credits if x["account"] in keys and not x["row"]),
                   "asset": int(not members)}       # charged for an asset the ledger does not show
        known = not any(missing.values())
        n = sum(pieces[k] for k in keys)
        by_month = []
        for m in months[-MAX_MONTHS:]:
            posted = [x for x in mine if x["date"][:7] == m]
            charged = sum(x["units"] for x in posted)
            expected = sum(due[k][m] for k in keys) if known else None
            by_month.append({"month": m, "expected": expected if expected is None else expected / unit, "charged": charged / unit,
                             "difference": None if expected is None else (charged - expected) / unit,
                             "state": _state(expected, charged, len({(x["date"], x["entry"]) for x in posted}), n)})
        # what the accumulated depreciation is for assets still held: what was sold went out with its cost
        expected = sum(r["to_date"] for r in rows if r["account"] in keys) if known else None
        booked = -sum(ledger[k] for k in accounts) + sum(direct_by[k] for k in keys)
        checks.append({
            "classes": [a["name"] for a in members],
            "accounts": [{"code": accts.info[k]["code"], "name": accts.info[k]["name"]} for k in sorted(accounts)],
            "missing": missing, "months": by_month,
            "to_date": {"expected": expected if expected is None else expected / unit, "ledger": booked / unit,
                        "difference": None if expected is None else (booked - expected) / unit},
            "evidence": [line_ref(x["ln"], places) for x in mine if x["date"][:7] == month][:MAX_LINES]})

    def behind(x: dict[str, Any]) -> list[dict[str, Any]]:
        return [line_ref(ln, places) for _, _, ln in sorted(x["ent"], key=lambda t: t[2] is not x["ln"])[:MAX_LINES]]

    def common(x: dict[str, Any]) -> dict[str, Any]:
        return {"key": x["key"], "class": accts.info[x["account"]]["name"], "class_key": x["account"], "date": x["date"],
                "entry": x["entry"], "description": x["ln"].get("description"), "party": x["ln"].get("party"),
                "evidence": behind(x)}

    order = {a["key"]: i for i, a in enumerate(cost)}
    out_rows = [common(r) | {
        "cost": r["units"] / unit, "left": r["left"] / unit, "opening": r["opening"], "needs": r["needs"],
        "bought": r["bought"] and r["bought"].isoformat(), "given": r["given"],
        "start": r["start"] and r["start"].isoformat(), "end": r["end"] and r["end"].isoformat(),
        "month": None if r["needs"] else r["month"] / unit, "to_date": None if r["needs"] else r["to_date"] / unit,
        "book": None if r["needs"] else (r["left"] - r["to_date"]) / unit,
    } for r in sorted(rows, key=lambda r: (order[r["account"]], r["date"], r["entry"] or ""))]
    out_credits = []
    for x in credits:
        sale = _sale(x["ent"], accts, accumulated, x["units"])
        out_credits.append(common(x) | {
            "amount": x["units"] / unit, "line": x["row"] and x["row"]["key"], "given": x["by"],
            "line_entry": x["row"] and x["row"]["entry"],
            "fits": [] if x["row"] else [{"key": r["key"], "date": r["date"], "entry": r["entry"], "left": r["left"] / unit,
                                          "description": r["ln"].get("description")}
                                         for r in rows if r["account"] == x["account"] and r["date"] <= x["date"]
                                         and r["left"] >= x["units"]][:50],
            "to_date": None if x["taken"] is None else x["taken"] / unit,
            "removed": sale and sale[0] / unit, "received": sale and sale[1] / unit, "gain": sale and sale[2] / unit,
            "gain_register": (sale[1] - x["units"] + x["taken"]) / unit if sale and x["taken"] is not None else None})
    on_cost = sum(c for (day, _), ent in entries.items() if day[:7] == month
                  for k, c, _ in ent if accts.info[k]["role"] == "depreciation")
    compared = sum(x["units"] for x in charges if x["date"][:7] == month)

    def kept(items: list[dict[str, Any]], waits: list[bool]) -> list[dict[str, Any]]:
        """As many as the page keeps, first those that wait for an answer, in the order they had."""
        return [items[i] for i in sorted(sorted(range(len(items)), key=lambda i: (not waits[i], i))[:MAX_ROWS])]

    return {"month": month, "first_date": first, "has_opening": any(r["opening"] for r in rows), "classes": classes,
            "checks": checks, "rows": kept(out_rows, [bool(r["needs"]) for r in out_rows]),
            "more": max(len(out_rows) - MAX_ROWS, 0),
            "credits": kept(out_credits, [not x["line"] for x in out_credits]),
            "cost_accounts": on_cost / unit, "compared": compared / unit}
