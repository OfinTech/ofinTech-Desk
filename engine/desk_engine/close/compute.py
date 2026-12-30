"""Month-end close checks over general-ledger lines. Pure functions: no database, no model.

Everything here is arithmetic on the ledger, so every finding can be shown with the lines behind it:

* **health**: entries in the month that do not balance, accounts whose role is only suggested;
* **missing recurring costs**: a cost account charged every month for the last three months, within 25% of one
  another, with nothing this month. The proposal is an accrual (or a depreciation charge) of last month's amount;
* **prepayments**: a cost paid once for several months, with the period read from its line; the proposal is the month's
  share. A period that cannot be read is asked for;
* **customers not invoiced**: a customer invoiced in each of the last three months and not in this one;
* **variances**: P&L accounts whose month differs from the average of the previous three months by at least the
  materiality amount and 20%, explained by the month's largest entries on the account.
"""

from __future__ import annotations

import calendar
from collections import Counter, defaultdict
from datetime import date
from statistics import mean
from typing import Any

from ..analysis.roles import PL_ROLES, account_key, role_fits, suggest
from ..costcentres.rules import norm
from ..currency import decimals, half_unit
from .period import longer_than_a_month, paid_ahead, read_period, spread

COST_ROLES = {"cogs", "payroll", "opex", "depreciation", "interest", "other_expense", "tax"}
INCOME_ROLES = {"revenue", "other_income"}
LOOKBACK = 3
REGULAR = 1.25          # largest / smallest of the last three months
VARIANCE_SHARE = 0.20   # and at least this share of the three-month average
MAX_VARIANCES = 12

ACCRUAL_WORDS = [norm(w) for w in ("accrued", "accrual", "accruals", "مصروفات مستحقة", "مستحقات", "مصاريف مستحقة",
                                   "devengad", "gastos devengados", "charges a payer", "charges à payer")]
ACCUM_DEP_WORDS = [norm(w) for w in ("accumulated depreciation", "accumulated amortisation", "accumulated amortization",
                                     "مجمع الاهلاك", "مجمع الاستهلاك", "amortizacion acumulada",
                                     "amortissements cumules")]
PREPAID_WORDS = [norm(w) for w in ("prepaid", "prepayment", "paid in advance", "مدفوعة مقدما", "مدفوعات مقدمة",
                                   "مصاريف مقدمة", "gastos anticipados", "pagos anticipados", "pagado por anticipado",
                                   "pagados por anticipado", "constatees d'avance", "payees d'avance", "payes d'avance")]
# Tax paid ahead is settled by a return, not by the passing of months.
TAX_WORDS = {norm(w) for w in ("tax", "taxes", "vat", "gst", "zakat", "ضريبة", "الضريبة", "ضرائب", "زكاة", "الزكاة",
                               "impuesto", "impuestos", "iva", "impot", "impots", "tva")}
PREPAID_COSTS = COST_ROLES - {"tax", "interest", "depreciation"}


def month_end(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{month}-{calendar.monthrange(y, m)[1]:02d}"


def prev_months(month: str, n: int) -> list[str]:
    y, m = int(month[:4]), int(month[5:7])
    out = []
    for _ in range(n):
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        out.append(f"{y:04d}-{m:02d}")
    return list(reversed(out))


def rounded(v: float, places: int) -> float:
    return round(v + 0.0, places)


class Accounts:
    """Roles for the ledger's accounts: the person's choice where it fits the class, the suggestion otherwise. And the
    decimals their amounts are kept with."""

    def __init__(self, lines: list[dict[str, Any]], chosen: dict[str, str], currency: str | None = None) -> None:
        self.places = decimals(currency)
        self.half_unit = half_unit(self.places)
        self.info: dict[str, dict[str, Any]] = {}
        for ln in lines:
            k = account_key(ln["account_code"], ln["account"])
            if k not in self.info:
                c = chosen.get(k)
                role = c if c and role_fits(c, ln["account_class"]) else suggest(ln["account_class"], ln["account"])
                self.info[k] = {"key": k, "code": ln["account_code"], "name": ln["account"],
                                "class": ln["account_class"], "role": role, "confirmed": bool(c)}

    def role(self, ln: dict[str, Any]) -> str:
        return self.info[account_key(ln["account_code"], ln["account"])]["role"]

    def find(self, words: list[str], *, roles: set[str] | None = None, classes: set[str] | None = None) -> dict[str, Any] | None:
        for a in sorted(self.info.values(), key=lambda a: (a["code"] or "", a["name"])):
            if roles and a["role"] not in roles:
                continue
            if classes and a["class"] not in classes:
                continue
            n = f" {norm(a['name'])} "
            if any(w in n for w in words):
                return a
        return None


def line_ref(ln: dict[str, Any], places: int) -> dict[str, Any]:
    return {"date": ln["date"], "entry": ln["entry"], "account_code": ln["account_code"], "account": ln["account"],
            "debit": rounded(ln["debit"], places), "credit": rounded(ln["credit"], places),
            "description": ln.get("description"), "party": ln.get("party")}


def health(lines: list[dict[str, Any]], accts: Accounts, month: str) -> dict[str, Any]:
    places, tolerance = accts.places, 0.01 if accts.places == 2 else accts.half_unit
    in_month = [ln for ln in lines if ln["date"][:7] == month]
    sums: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for ln in in_month:
        sums[ln["entry"]][0] += ln["debit"]
        sums[ln["entry"]][1] += ln["credit"]
    unbalanced = [{"entry": e, "debit": rounded(d, places), "credit": rounded(c, places), "difference": rounded(d - c, places)}
                  for e, (d, c) in sums.items() if abs(d - c) > tolerance]
    used = {account_key(ln["account_code"], ln["account"]) for ln in in_month}
    unconfirmed = [accts.info[k] for k in used if not accts.info[k]["confirmed"]]
    later = sum(1 for ln in lines if ln["date"] > month_end(month))
    return {"lines": len(in_month), "entries": len(sums), "debit": rounded(sum(d for d, _ in sums.values()), places),
            "credit": rounded(sum(c for _, c in sums.values()), places), "unbalanced": unbalanced[:50],
            "unbalanced_count": len(unbalanced), "unconfirmed_accounts": len(unconfirmed),
            "unconfirmed": [{"code": a["code"], "name": a["name"], "role": a["role"]} for a in unconfirmed[:30]],
            "later_lines": later}


def _net_by_month(lines: list[dict[str, Any]], key: str) -> dict[str, float]:
    out: dict[str, float] = defaultdict(float)
    for ln in lines:
        if account_key(ln["account_code"], ln["account"]) == key:
            out[ln["date"][:7]] += ln["debit"] - ln["credit"]
    return out


def missing_recurring(lines: list[dict[str, Any]], accts: Accounts, month: str) -> list[dict[str, Any]]:
    """Cost accounts charged in each of the last three months, regularly, with nothing this month."""
    places = accts.places
    history = prev_months(month, LOOKBACK)
    first = min((ln["date"][:7] for ln in lines), default=month)
    if history[0] < first:
        return []
    by_entry: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)      # some books number each month from 1
    for ln in lines:
        if ln["date"][:7] in history:
            by_entry[ln["date"], ln["entry"]].append(ln)
    accrual_acc = accts.find(ACCRUAL_WORDS, classes={"Liability"})
    out = []
    for key, a in accts.info.items():
        if a["role"] not in COST_ROLES - {"tax"}:
            continue
        net = _net_by_month(lines, key)
        amounts = [net.get(m, 0.0) for m in history]
        if min(amounts) <= 0 or max(amounts) / min(amounts) > REGULAR:
            continue
        if net.get(month, 0.0) > accts.half_unit:
            continue
        expected = rounded(amounts[-1], places)
        # where last month's charge went: the account credited most in the entries that charged this account
        credits: dict[str, float] = defaultdict(float)
        evidence = []
        for e, ent in by_entry.items():
            mine = [ln for ln in ent if account_key(ln["account_code"], ln["account"]) == key]
            if not mine:
                continue
            evidence.extend(line_ref(ln, places) for ln in mine)
            for ln in ent:
                k2 = account_key(ln["account_code"], ln["account"])
                if k2 != key and ln["credit"] > 0:
                    credits[k2] += ln["credit"]
        counterpart = accts.info[max(credits, key=lambda k: credits[k])] if credits else None
        if a["role"] == "depreciation":
            kind = "depreciation"
            acc = accts.find(ACCUM_DEP_WORDS, classes={"Asset"})
            if counterpart and counterpart["role"] not in ("cash", "payables", "receivables"):
                acc = counterpart
            credit_to = acc or {"code": None, "name": "Accumulated depreciation", "class": "Asset", "role": "fixed_assets"}
            what = f"Charge {a['name']} for {month}"
        else:
            kind = "accrual"
            credit_to = accrual_acc or {"code": None, "name": "Accrued expenses", "class": "Liability",
                                        "role": "other_current_liabilities"}
            what = f"Accrue {a['name']} for {month}"
        new_account = credit_to.get("code") is None and account_key(None, credit_to["name"]) not in accts.info
        out.append({
            "key": f"{kind}:{key}", "kind": kind, "amount": expected,
            "title": what,
            "reason": (f"{a['name']} was charged every month from {history[0]} to {history[-1]} "
                       f"({', '.join(f'{x:,.{places}f}' for x in amounts)}) and has nothing in {month}."),
            "method": "Last month's amount; the three months are within 25% of one another.",
            "history": [{"month": m, "amount": rounded(x, places)} for m, x in zip(history, amounts, strict=True)],
            "lines": [
                {"account_code": a["code"], "account": a["name"], "account_class": a["class"], "debit": expected, "credit": 0.0},
                {"account_code": credit_to.get("code"), "account": credit_to["name"],
                 "account_class": credit_to["class"], "debit": 0.0, "credit": expected},
            ],
            "warning": (f"“{credit_to['name']}” is not in this ledger's chart of accounts; choose the account you use "
                        "before importing the journal.") if new_account else None,
            "evidence": sorted(evidence, key=lambda x: (x["date"], x["entry"]))[-12:],
        })
    return sorted(out, key=lambda x: -x["amount"])


def _pair(others: list[tuple[str, int]], amount: int) -> str | None:
    """The account on the other side of an amount: the one with the same figure, or the only one there is."""
    same = {k for k, c in others if abs(c) == amount} or {k for k, _ in others}
    return next(iter(same)) if len(same) == 1 else None


def _due(s: dict[str, Any], amount: int, month: str) -> dict[str, int]:
    """What each month has of a prepayment's amount. Of a cost charged in full: the part of the later months, to be moved."""
    posted, due = s["ln"]["date"][:7], defaultdict(int)
    for m, c in spread(amount, *s["span"]).items():
        due[max(m, posted)] += c        # months before the invoice are charged with it
    return dict(due) if s["held"] else {month: sum(c for m, c in due.items() if m > month)}


def _amounts(s: dict[str, Any], m: str, month: str, places: int) -> list[int]:
    """What a month's share can be in the ledger, the likeliest first: the share as it is, and with three decimals also
    what it was when the close worked in cents, or the share rounded to two decimals."""
    share = s["due"][m]
    if places == 2:
        return [share]
    cent = 10 ** (places - 2)
    return [share, _due(s, s["cents"], month).get(m, 0) * cent, (share + cent // 2) // cent * cent]


def _settle(wanted: list[tuple[dict[str, Any], list[int]]],
            posted: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], int]:
    """Which wanted shares the ledger already has: each posting is one of them, by its exact amount, or all that are left
    together are the sum of what is left. Also what was posted and is none of them. Of two with the same amount, the
    words and the account say which; the amount alone decides that one is posted, as a note replaces words. An amount a
    share can also have (``_amounts``) is looked for once no posting has the one before it."""
    left, found = list(posted), {}
    tries = range(max((len(amounts) for _, amounts in wanted), default=0))
    for n in tries:
        for like in (lambda s, p: norm(s["ln"]["entry"]) in p["words"], lambda s, p: s["cost"] == p["cost"], lambda s, p: True):
            for s, amounts in wanted:
                hit = next((p for p in left if p["units"] == amounts[n] and like(s, p)), None)
                if hit and s["key"] not in found:
                    found[s["key"]] = hit
                    left = [p for p in left if p is not hit]
    rest = [(s, amounts) for s, amounts in wanted if s["key"] not in found]
    if left and any(sum(p["units"] for p in left) == sum(amounts[n] for _, amounts in rest) for n in tries):
        found |= {s["key"]: {"cost": None, "entries": [e for p in left for e in p["entries"]]} for s, _ in rest}
        left = []
    return found, sum(p["units"] for p in left)


def prepayments(lines: list[dict[str, Any]], accts: Accounts, month: str,
                answers: dict[str, tuple[date, date] | None] | None = None) -> dict[str, Any]:
    """Costs paid once for several months.

    A debit on a prepayment account is the cost to spread: the proposal is this month's share. A cost charged in full
    this month for months still to come has its later part moved to prepayments first; that entry names the months left,
    so the closes after it read it like any other prepayment and nothing is counted twice.

    ``answers`` holds the periods people gave, by item key (None: a person said there is nothing to spread). The rest of
    the result tells the check for missing costs what is a prepayment: the entries that are posted shares, and the share
    of each cost account that belongs to this month."""
    answers = answers or {}
    places, unit = accts.places, 10 ** accts.places
    last, first = month_end(month), min((ln["date"] for ln in lines), default="")[:7]
    held = {k for k, a in accts.info.items() if a["class"] == "Asset" and not TAX_WORDS & set(norm(a["name"]).split())
            and any(w in norm(a["name"]) for w in PREPAID_WORDS)}
    costs = {k for k, a in accts.info.items() if a["role"] in COST_ROLES}
    entries: dict[tuple[str, str], list[tuple[str, int, dict[str, Any]]]] = defaultdict(list)
    for ln in lines:
        if ln["date"] <= last:
            entries[ln["date"], ln["entry"]].append((account_key(ln["account_code"], ln["account"]),
                                                     round((ln["debit"] - ln["credit"]) * unit), ln))
    sources: list[dict[str, Any]] = []
    shares, moved = [], []              # posted already: from a prepayment to a cost, and from a cost to a prepayment
    credits: list[tuple[str, int, dict[str, Any]]] = []
    balance: dict[str, int] = defaultdict(int)
    seen: Counter[str] = Counter()
    for at, ent in sorted(entries.items(), key=lambda kv: kv[0]):
        charged, uncharged = ([(k, c) for k, c, _ in ent if k in costs and c * sign > 0] for sign in (1, -1))
        into, out_of = (any(k in held and c * sign > 0 for k, c, _ in ent) for sign in (1, -1))
        only_share = all((k in costs and c > 0) or (k in held and c < 0) for k, c, _ in ent)
        for k, c, ln in ent:
            source = c > 0 and (k in held or (at[0][:7] == month and accts.info[k]["role"] in PREPAID_COSTS
                                              and not into and not out_of))
            if k in held:
                balance[k] += c
            if source:
                # a line without an entry number is called by its row, which another upload changes
                name = f"{at[0]} {norm(ln.get('description'))[:80]}" if at[1].startswith("row ") else at[1]
                # in cents whatever the currency: what people decided is saved under this key
                cents = round((ln["debit"] - ln["credit"]) * 100)
                name = f"prepayment:{name}|{k}|{cents}"
                seen[name] += 1
                sources.append({"key": name + (f"#{seen[name]}" if seen[name] > 1 else ""), "account": k, "units": c,
                                "cents": cents, "ln": ln, "held": k in held, "cost": _pair(uncharged, c) if k in held else k,
                                "split": bool(charged), "span": None, "words": "", "due": {}, "missing": [],
                                "credited": 0, "other": 0, "posted": False, "cancelled": False})
            elif c < 0 and k in held and charged:
                shares.append({"account": k, "month": at[0][:7], "units": -c, "cost": _pair(charged, -c),
                               "words": norm(ln.get("description")), "entries": [at] if only_share else []})
            elif c < 0 and k in costs and into:
                moved.append({"account": k, "month": at[0][:7], "units": -c, "cost": k,
                              "words": norm(ln.get("description")), "entries": []})
            elif c < 0 and (k in held or (k in costs and at[0][:7] == month)):
                credits.append((k, -c, ln))
    for k, c, ln in credits:            # a credit note or a reversal: of the whole amount, or of a part
        party = norm(ln.get("party"))
        before = [s for s in sources if s["account"] == k and s["ln"]["date"] <= ln["date"] and not s["cancelled"]]
        whole = [s for s in before if s["units"] == c and (not party or norm(s["ln"].get("party")) in ("", party))]
        if whole:
            whole[-1]["cancelled"] = True
            continue
        for s in before:
            if norm(s["ln"].get("party")) == party:
                s["credited"] += c
    sources = [s for s in sources if not s["cancelled"]]

    ask = []
    for s in sources:
        posted = s["ln"]["date"][:7]
        given = answers.get(s["key"])
        spans, s["words"] = read_period(s["ln"].get("description"))
        if not s["held"] and not given:
            if (spans and max(e for _, e in spans).isoformat() <= last) or not (spans or paid_ahead(s["ln"].get("description"))):
                continue                # for months already gone, or nothing says it was paid ahead
            if len(spans) == 1 and not longer_than_a_month(*next(iter(spans))):
                continue
        s["by"] = "person" if given else "line"
        s["span"] = given or (next(iter(spans)) if len(spans) == 1 else None)
        if s["held"] and s["span"] and not given and (s["span"][0].isoformat()[:7] < first or (
                s["split"] and s["span"][0].isoformat()[:7] <= posted)):
            s["span"] = None            # part of it was charged already, so the amount is not that of the whole period
        if not s["span"]:
            ask.append(s)
            continue
        s["due"] = _due(s, s["units"], month)

    share_entries: set[tuple[str, str]] = set()
    for k in {s["account"] for s in sources}:
        mine = [s for s in sources if s["account"] == k]
        short = 0                       # by how much shares posted with two decimals are less than what was due
        for m in sorted({m for s in mine for m in s["due"] if m <= month}):
            wanted = [(s, _amounts(s, m, month, places)) for s in mine if s["due"].get(m)]
            there = [p for p in (shares if k in held else moved) if p["account"] == k and p["month"] == m]
            found, other = _settle(wanted, there)
            short += sum(s["due"][m] for s, _ in wanted if s["key"] in found) - sum(p["units"] for p in there) + other
            for s, _ in wanted:
                hit = found.get(s["key"])
                if hit:
                    s["cost"] = s["cost"] or hit["cost"]
                    share_entries.update(hit["entries"])
                elif other == 0:
                    s["missing"].append(m)
                if m == month:
                    s["posted"], s["other"] = bool(hit), other
        # a period is asked for only while the account still holds the amount: what was used up is the oldest
        spare = balance[k] - short - sum(c for s in mine for m, c in s["due"].items() if m > month or m in s["missing"])
        for s in reversed([s for s in ask if s["account"] == k and s["held"]]):
            if spare <= 0 or (s["key"] in answers and answers[s["key"]] is None):
                ask.remove(s)
            spare -= s["units"]

    items, covered = [], defaultdict(int)
    for s in sources:
        needs = "period" if any(s is a for a in ask) else None
        amount = s["due"].get(month, 0)
        if not needs and not amount:
            continue
        cost = accts.info[s["cost"]] if s["cost"] else _named_cost(accts, s)
        if s["held"] and cost["key"]:
            covered[cost["key"]] += amount
        if s["posted"]:
            continue
        needs = needs or ("credited" if s["credited"] else "posted" if s["other"] else None)
        account = accts.info[s["account"]] if s["held"] else _prepaid_account(accts, held, cost)
        items.append(_prepayment_item(s, month, amount, cost, account, needs, places))
    return {"items": items, "share_entries": share_entries, "covered": covered}


def _named_cost(accts: Accounts, s: dict[str, Any]) -> dict[str, Any]:
    """The cost account a prepayment belongs to: the only one named in the line or in the prepayment account's name."""
    text = f" {norm(s['ln'].get('description'))} | {norm(s['ln']['account'])} "
    named = [a for a in accts.info.values() if a["role"] in PREPAID_COSTS and f" {norm(a['name'])} " in text]
    return named[0] if len(named) == 1 else {"key": None, "code": None, "name": "Other costs", "class": "Expense"}


def _prepaid_account(accts: Accounts, held: set[str], cost: dict[str, Any]) -> dict[str, Any]:
    words = {w for w in norm(cost["name"]).split() if len(w) > 3}
    found = [accts.info[k] for k in held if len(held) == 1 or words & set(norm(accts.info[k]["name"]).split())]
    return found[0] if len(found) == 1 else {"key": None, "code": None, "name": "Prepayments", "class": "Asset"}


def _prepayment_item(s: dict[str, Any], month: str, amount: int, cost: dict[str, Any], account: dict[str, Any],
                     needs: str | None, places: int) -> dict[str, Any]:
    ln, step, unit = s["ln"], "share" if s["held"] else "move", 10 ** places
    start, end = s["span"] or (None, None)
    months = [m for m in spread(s["units"], start, end) if m > month] if start else []
    earlier = [m for m in s["missing"] if m < month]
    why = [f"{ln['entry']} of {ln['date']}{', ' + ln['party'] if ln.get('party') else ''}: {s['units'] / unit:,.{places}f} on "
           f"{ln['account']}."]
    if start:
        why.append(f"It covers {start} to {end}, "
                   + ("as a person gave it." if s["by"] == "person" else f"read from “{s['words']}” in the line."))
    if needs == "period":
        title = f"Which months does {ln['entry']} of {ln['date']} cover?"
        why.append("The line does not say it clearly, so give the first and the last day the amount is for.")
    elif step == "share":
        title = f"Prepaid {cost['name']}: share of {month}, {ln['entry']}"
        why.append(f"The share of {month} is {amount / unit:,.{places}f}; {len(months)} months are left after it.")
    else:
        # the period comes first and in one form: the closes of the months after read it from here
        title = f"Prepaid {max(start.isoformat(), months[0] + '-01')} to {end}: {cost['name']}, {ln['entry']}"
        why.append(f"All of it was charged in {month}; {amount / unit:,.{places}f} belongs to the {len(months)} months left.")
    if earlier:
        why.append(f"The ledger has no share for {', '.join(earlier)}.")
    if needs == "credited":
        why.append(f"Nothing is proposed: {s['credited'] / unit:,.{places}f} was credited on the account afterwards, so the "
                   "amount to spread is for a person to work out.")
    elif needs == "posted":
        why.append(f"Nothing is proposed: {s['other'] / unit:,.{places}f} was already moved on the account this month, and "
                   "nothing shows whether this is part of it.")
    debit, credit = (cost, account) if step == "share" else (account, cost)
    new = next((a for a in (debit, credit) if a["key"] is None), None)
    value = 0.0 if needs else amount / unit
    return {
        "key": s["key"], "kind": "prepayment", "amount": value, "title": title, "reason": " ".join(why),
        "method": "Equal shares for whole months, by days for a month covered in part; the last month takes the rest.",
        "prepaid": {"step": step, "needs": needs, "entry": ln["entry"], "date": ln["date"], "party": ln.get("party"),
                    "account": ln["account"], "cost": cost["name"], "amount": s["units"] / unit,
                    "start": start and start.isoformat(), "end": end and end.isoformat(), "by": s["by"],
                    "words": s["words"], "months_left": len(months), "earlier": earlier,
                    "other": (s["credited"] if needs == "credited" else s["other"]) / unit},
        "lines": [] if needs else [
            {"account_code": a["code"], "account": a["name"], "account_class": a["class"], "debit": d, "credit": c}
            for a, d, c in ((debit, value, 0.0), (credit, 0.0, value))],
        "warning": (f"“{new['name']}” is not in this ledger's chart of accounts; choose the account you use before "
                    "importing the journal.") if new and not needs else None,
        "evidence": [line_ref(ln, places)],
    }


def not_invoiced(lines: list[dict[str, Any]], accts: Accounts, month: str) -> list[dict[str, Any]]:
    """Customers invoiced in each of the last three months and not in this one."""
    places = accts.places
    history = prev_months(month, LOOKBACK)
    entries: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for ln in lines:
        if ln["date"][:7] in history or ln["date"][:7] == month:
            entries[ln["date"], ln["entry"]].append(ln)
    by_party: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    last_ref: dict[str, dict[str, Any]] = {}
    for ent in entries.values():
        revenue = sum(ln["credit"] - ln["debit"] for ln in ent if accts.role(ln) == "revenue")
        if revenue <= 0:
            continue
        party = next((ln["party"] for ln in ent if ln.get("party")), None)
        if not party:
            continue
        m = ent[0]["date"][:7]
        by_party[party][m] += revenue
        if m in history:
            last_ref[party] = max(last_ref.get(party, ent[0]), ent[0], key=lambda x: x["date"])
    out = []
    for party, months in by_party.items():
        amounts = [months.get(m, 0.0) for m in history]
        if min(amounts) > 0 and months.get(month, 0.0) <= 0:
            ref = last_ref.get(party)
            out.append({"key": f"unbilled:{norm(party)}", "kind": "unbilled", "party": party,
                        "amount": rounded(mean(amounts), places),
                        "title": f"{party} was not invoiced in {month}",
                        "reason": (f"{party} was invoiced every month from {history[0]} to {history[-1]} "
                                   f"(average {mean(amounts):,.{places}f}) and has no revenue in {month}."),
                        "history": [{"month": m, "amount": rounded(x, places)} for m, x in zip(history, amounts, strict=True)],
                        "evidence": [{"date": ref["date"], "entry": ref["entry"], "description": ref.get("description")}]
                        if ref else []})
    return sorted(out, key=lambda x: -x["amount"])


def materiality_default(lines: list[dict[str, Any]], accts: Accounts, month: str) -> float:
    history = prev_months(month, LOOKBACK)
    rev = sum(ln["credit"] - ln["debit"] for ln in lines if ln["date"][:7] in history and accts.role(ln) == "revenue")
    monthly = rev / LOOKBACK if rev > 0 else 0.0
    return float(max(500, round(monthly * 0.01 / 100) * 100))


def variances(lines: list[dict[str, Any]], accts: Accounts, month: str, materiality: float,
              skip: set[str] | None = None) -> list[dict[str, Any]]:
    """P&L accounts that moved by at least the materiality amount and 20% against the previous three months."""
    places = accts.places
    history = prev_months(month, LOOKBACK)
    first = min((ln["date"][:7] for ln in lines), default=month)
    usable = [m for m in history if m >= first]
    if not usable:
        return []
    net: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    month_lines: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ln in lines:
        m = ln["date"][:7]
        if m != month and m not in usable:
            continue
        k = account_key(ln["account_code"], ln["account"])
        if accts.info[k]["role"] not in PL_ROLES:
            continue
        sign = -1 if accts.info[k]["role"] in INCOME_ROLES else 1
        net[k][m] += sign * (ln["debit"] - ln["credit"])
        if m == month:
            month_lines[k].append(ln)
    out = []
    for k, months in net.items():
        if skip and k in skip:
            continue
        cur = months.get(month, 0.0)
        avg = mean(months.get(m, 0.0) for m in usable)
        prev = months.get(usable[-1], 0.0)
        diff = cur - avg
        if abs(diff) < materiality or (avg and abs(diff) < VARIANCE_SHARE * abs(avg)):
            continue
        a = accts.info[k]
        top = sorted(month_lines[k], key=lambda ln: -abs(ln["debit"] - ln["credit"]))[:3]
        income = a["role"] in INCOME_ROLES
        up = diff > 0
        word = ("higher" if up else "lower")
        drivers = "; ".join(
            f"{ln['entry']} {ln['date']}"
            + (f" {ln['party']}" if ln.get("party") else "")
            + (f" “{ln['description']}”" if ln.get("description") else "")
            + f" {abs(ln['debit'] - ln['credit']):,.{places}f}" for ln in top)
        out.append({
            "key": f"variance:{k}", "kind": "variance", "account_code": a["code"], "account": a["name"],
            "role": a["role"], "income": income, "amount": rounded(cur, places), "previous": rounded(prev, places),
            "average": rounded(avg, places), "difference": rounded(diff, places),
            "change_pct": rounded(diff / abs(avg) * 100, 2) if avg else None,
            "good": (up if income else not up),
            "title": f"{a['name']}: {cur:,.{places}f} in {month}, {word} than the {len(usable)}-month average {avg:,.{places}f}",
            "reason": (f"{diff:+,.{places}f} against the average of {usable[0]} to {usable[-1]}"
                       + (f" ({diff / abs(avg) * 100:+.0f}%)" if avg else "") + "."
                       + (f" Largest entries this month: {drivers}." if top else " Nothing was posted this month.")),
            "evidence": [line_ref(ln, places) for ln in top],
        })
    out.sort(key=lambda x: -abs(x["difference"]))
    return out[:MAX_VARIANCES]


def prepare(lines: list[dict[str, Any]], chosen: dict[str, str], month: str, *,
            materiality: float | None = None,
            answers: dict[str, tuple[date, date] | None] | None = None,
            currency: str | None = None) -> dict[str, Any]:
    """Everything the close computes from the ledger for one month (bank matching is added separately)."""
    accts = Accounts(lines, chosen, currency)
    h = health(lines, accts, month)
    pre = prepayments(lines, accts, month, answers)
    # A share of a prepayment is not a cost that comes every month by itself: neither accrued after the period has ended,
    # nor beside this month's share of the same cost.
    missing = [it for it in missing_recurring([ln for ln in lines if (ln["date"], ln["entry"]) not in pre["share_entries"]],
                                              accts, month)
               if pre["covered"].get(it["key"].split(":", 1)[1], 0) * REGULAR < it["amount"] * 10 ** accts.places]
    mat = materiality if materiality is not None else materiality_default(lines, accts, month)
    skip = {it["key"].split(":", 1)[1] for it in missing}
    used = {account_key(ln["account_code"], ln["account"]) for ln in lines if ln["date"][:7] == month}
    skip |= {account_key(ln["account_code"], ln["account"]) for it in pre["items"] for ln in it["lines"][:1]} - used
    var = variances(lines, accts, month, mat, skip)
    unbilled = not_invoiced(lines, accts, month)
    return {"month": month, "month_end": month_end(month), "materiality": mat, "health": h,
            "proposals": [*missing, *pre["items"]], "variances": var, "unbilled": unbilled,
            "cash_accounts": [{"key": a["key"], "code": a["code"], "name": a["name"]}
                              for a in accts.info.values() if a["role"] == "cash"]}
