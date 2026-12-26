"""An evaluation of the catalog's agents on the synthetic books (issue #136).

Each file of ``desk_engine/studio/catalog`` is opened as a draft, saved and run as an agent in a workspace that holds
Alpha Trading's books (``studio/sample_data``). Every figure of the agent's result is then given two verdicts that do
not depend on each other:

* **the books**: whether it is one of the worked answers this file's agent is expected to report. The answers are
  read from ``studio/sample_data/expected.json``, which ``fixtures/agent-studio/generate.py`` works out from the
  events it made up, without any part of the Desk. A figure matches an answer only to the cent; the sign is not
  compared, because a reply may put a difference into words ("56,300.13 less than the ledger").
* **the Desk's own check**: where the check made in the assistant's loop traced the figure (``agent/figures.py``),
  and what the run's check says of the result (``studio/figures.py``). This module does not check provenance again.

A file passes when its result states every one of its worked answers, the Desk's check traced every figure, and
there was a check to read. Where right figures can still be read the wrong way round, a file also has words its
result must hold (``SAYS``); most have none. A result with no figures has nothing to compare and does not pass. A
file whose agent cannot be switched on with these books is reported as not run, and one for which the books hold no
worked answer is reported as having nothing to compare; neither counts as a pass or a failure.

The build runs it with a scripted model (``tests/fixtures/catalog_eval_replies.json``, read by ``FakeLLM``): no
network and no key. Those replies are fixed, so a pass in the build shows that the run and the scoring
work, not that a model reports the books well. To measure a model, run it by hand:

    python -m tests.catalog_eval --base-url http://localhost:11434/v1 --model <model>

The numbers that prints describe that run and nothing more.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from desk_engine.agent import figures as check
from desk_engine.studio import catalog, figures, portable, sample

DATA = Path(sample.__file__).resolve().parent / "sample_data"
EXPECTED = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))
ALPHA = EXPECTED["alpha"]
MONTH = ALPHA["month"]
PREVIOUS = "2026-10"
REPLIES = Path(__file__).parent / "fixtures" / "catalog_eval_replies.json"
ENDED = {"done", "failed", "stopped", "rejected", "waiting_approval"}

PASS, FAIL, NOTHING, NOT_RUN = "pass", "fail", "nothing to compare", "not run"


def _bank_items() -> dict[str, float]:
    bank = ALPHA["bank"]
    out = {f"on the statement, not in the ledger: {x['date']}": x["money_in"] or x["money_out"]
           for x in bank["on_the_statement_not_in_the_ledger"]}
    out |= {f"in the ledger, not on the statement: {x['entry']}": x["money_in"] or x["money_out"]
            for x in bank["in_the_ledger_not_on_the_statement"]}
    return out


def _accounts(*names: str) -> dict[str, float]:
    accounts = ALPHA["expenses"]["accounts"]
    out: dict[str, float] = {}
    for name in names:
        out[f"{name}, {MONTH}"] = accounts[name]["month"]
        if accounts[name]["average_of_the_six"]:
            out[f"{name}, average of the six months before"] = accounts[name]["average_of_the_six"]
    return out


def _collections() -> dict[str, float]:
    now, before = ALPHA["collections"][MONTH], ALPHA["collections"][PREVIOUS]
    return {
        f"customers owe, {MONTH}": now["total"],
        f"customers owe, {PREVIOUS}": before["total"],
        f"older than 60 days, {MONTH}": now["over_60"],
        f"older than 90 days, {MONTH}": now["over_90"],
        f"older than 90 days, {PREVIOUS}": before["over_90"],
        f"change in older than 90 days, {MONTH}": now["over_90_change"],
        "five largest customers, together": now["top_five_total"],
        **{f"five largest customers: {name}": owed for name, owed in now["top_five"].items()},
    }


def _payables_close() -> dict[str, float]:
    payables = ALPHA["payables"]
    balances = {party: row["closing"] for party, row in payables["by_party"].items()
                if party != "—" and row["closing"] > 0}
    largest = max(balances, key=balances.__getitem__)
    return {
        "closing payables": payables["total"],
        f"largest supplier balance: {largest}": balances[largest],
        **{f"unapplied payments: {party}": amount for party, amount in payables["paid_ahead"].items()},
        **{f"possible duplicate payment: {row['supplier']}": row["amount"]
           for row in ALPHA["duplicates"]["bills_paid_twice"]},
    }


def _runway() -> dict[str, float]:
    cash = ALPHA["cash"]
    return {
        f"cash, {MONTH}": cash["closing"][MONTH],
        **{f"net cash out, {month}": cash["net_out"][month] for month in ("2026-09", PREVIOUS, MONTH)},
        "net cash out, average of the three months": cash["average_net_out_of_three_months"],
    }


# What the books say each file's agent should report about November 2026, by what its responsibilities ask for.
ANSWERS: dict[str, dict[str, float]] = {
    "bank-reconciliation-watch": {
        "statement closing balance": ALPHA["bank"]["statement_closing"],
        "ledger closing balance": ALPHA["bank"]["ledger_closing"],
        "statement less ledger": ALPHA["bank"]["statement_less_ledger"],
        **_bank_items(),
    },
    "cash-runway-review": _runway(),
    "collections-dso-watch": _collections(),
    "payables-close-review": _payables_close(),
    "forecast-against-actuals": {
        f"{name}, {kind}": value for name, line in ALPHA["forecast"].items() for kind, value in line.items()
    },
    "ledger-hygiene-check": {
        **{f"entered twice: {d['supplier']}": d["amount"] for d in ALPHA["duplicates"]["bills_entered_twice"]},
        **{f"paid twice: {d['supplier']}": d["amount"] for d in ALPHA["duplicates"]["bills_paid_twice"]},
        **_accounts("Marketing", "Training"),
    },
    "monthly-statements-digest": {
        f"revenue, {MONTH}": ALPHA["sales"]["month"],
        **_accounts("Marketing", "Cost of Goods", "Training"),
    },
    "project-cost-watch": {
        f"{name}, {kind}": value for name, centre in ALPHA["cost_centres"].items() for kind, value in centre.items()
    },
}


def _runway_words() -> dict[str, tuple[str, ...]]:
    cash = ALPHA["cash"]
    at_average = cash["months_of_cash_left"]
    at_last_month = cash["closing"][MONTH] / cash["net_out"][MONTH]
    odd_month = f"{abs(cash['net_out']['2026-09']):,.2f}"

    def lasts(months: float) -> str:         # as the ability prints it, or to the hundredth
        return rf"\b(?:{re.escape(f'{months:.1f}')}|{re.escape(f'{months:.2f}')}) months\b"

    last_month = r"last month|latest month|2026-11|November"
    near = r"(?:(?!\baverage\b|\bthan\b).)*"  # so that "shorter" is said of the last month and not of the average

    # A count of months runs out during the month after the last whole one: the 7th after November, and the 3rd.
    return {
        "months at the three-month average": (lasts(at_average), r"\baverage\b", r"2027-06|June 2027",
                                              rf"^(?!.*{lasts(at_last_month)})"),
        "months at the last month's rate": (lasts(at_last_month), last_month,
                                            r"2027-02|February 2027", rf"^(?!.*{lasts(at_average)})"),
        "why the two differ": (r"2026-09|September", re.escape(odd_month), r"\baverage\b",
                               r"\bcame in\b|\bbrought in\b|\breceived\b|\binflow\b",
                               r"\b(?:lower(?:s|ed)?|reduces?d?|(?:pull|bring|drag)s? .*\bdown)\b"),
        "which rate gives the shorter time": (
            rf"(?:{last_month}){near}\bshorter\b|\bshorter\b{near}(?:{last_month})",),
        "that neither is a forecast": (r"\b(?:not|neither|nor)\b.*\b(?:forecast|prediction)s?\b",),
        "the currency": (r"\bSAR\b|\briyals?\b",),
    }


# What a result must say in words, by file, where every figure can be right and the reading wrong: the last month's
# number of months given as the average, say. One sentence has to hold every pattern of a label; the file's own
# instructions ask for such a sentence. It reads English and knows no synonyms, so it is for few files and few words.
SAYS: dict[str, dict[str, tuple[str, ...]]] = {"cash-runway-review": _runway_words()}


def not_said(text: str, says: dict[str, tuple[str, ...]]) -> list[str]:
    """The labels for which no one sentence of the result holds every pattern."""
    sentences = [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
    return [label for label, patterns in says.items()
            if not any(all(re.search(p, s, re.I) for p in patterns) for s in sentences)]


def _is(stated: check.Figure, answer: float) -> bool:
    """To the cent, whatever the sign: a figure rounded to a whole number is not the answer."""
    return stated.kind == "amount" and stated.half_unit <= 0.005 and round(abs(stated.value), 2) == round(abs(answer), 2)


def score(provenance: list[dict[str, Any]] | None, found: dict[str, Any] | None,
          answers: dict[str, float], unsaid: list[str] | None = None) -> dict[str, Any]:
    """The two verdicts on every figure of one result, the worked answers it did not state, and the file's verdict.

    ``provenance`` is the ``figure_provenance`` kept with the result's answer and ``found`` what the run's check says
    of it (``studio.figures.of_run``); either is None when the run kept no check. ``unsaid`` is what ``not_said``
    found missing from the result's words."""
    rows = []
    stated: set[str] = set()
    for item in provenance or []:
        parsed = check.parse(str(item["figure"]))
        hits = [label for label, value in answers.items() if parsed and _is(parsed[0], value)]
        stated.update(hits)
        rows.append({"figure": item["figure"], "books": hits[0] if hits else None, "desk": item.get("source")})
    missing = [label for label in answers if label not in stated]
    not_traced = None if found is None else found["not_traced"]
    if not answers:
        verdict = NOTHING
    elif found is None or provenance is None:
        verdict = FAIL                       # the Desk kept no check of this result: nothing says where a figure is from
    elif not rows:
        verdict = NOTHING
    elif missing or unsaid or found["not_traced_count"]:
        verdict = FAIL
    else:
        verdict = PASS
    return {"figures": rows, "missing": missing, "unsaid": unsaid or [], "not_traced": not_traced, "verdict": verdict}


def format_report(results: dict[str, dict[str, Any]]) -> str:
    """One section per file, then one line per file. Nothing in it depends on when or where it was run."""
    lines: list[str] = []
    for entry_id, r in results.items():
        lines.append(f"## {entry_id}: {r['verdict']}" + (f" ({r['why']})" if r.get("why") else ""))
        if r.get("figures"):
            lines += ["", "| Figure | The books | The Desk's check |", "|---:|---|---|"]
            for row in r["figures"]:
                books = f"matches: {row['books']}" if row["books"] else "not a worked answer"
                lines.append(f"| {row['figure']} | {books} | {row['desk']} |")
        if r.get("missing"):
            lines += ["", "Worked answers not stated: " + "; ".join(
                f"{label} ({ANSWERS[entry_id][label]:,.2f})" for label in r["missing"])]
        if r.get("unsaid"):
            lines += ["", "Not said in one sentence: " + "; ".join(r["unsaid"])]
        if r.get("not_traced"):
            lines += ["", "Not found in anything the agent read: " + ", ".join(r["not_traced"])]
        lines.append("")
    lines += ["| File | Verdict | Figures | Worked answers stated |", "|---|---|---:|---:|"]
    for entry_id, r in results.items():
        n = len(ANSWERS[entry_id])
        stated = f"{n - len(r.get('missing') or [])} of {n}" if n else "-"
        lines.append(f"| {entry_id} | {r['verdict']} | {len(r.get('figures') or [])} | {stated} |")
    return "\n".join(lines) + "\n"


def entry_ids() -> list[str]:
    return sorted(path.name[:-len(portable.SUFFIX)] for path in catalog.DIR.glob("*" + portable.SUFFIX))


def load_replies(path: Path = REPLIES) -> dict[str, dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))["replies"]


def as_script(reply: dict[str, Any]) -> list[Any]:
    """A reply of the fixture as FakeLLM's script: the calls it asks for, then the result."""
    return [[(name, args) for name, args in reply["calls"]], reply["result"]]


def run_one(h: Any, ws: str, entry_id: str, script: list[Any] | None = None, timeout: float = 600) -> dict[str, Any]:
    """Opens one file of the catalog as a draft, saves it, switches it on and runs it once. ``script`` is what a
    scripted model answers; None when a real model does. What comes back is the file's evaluation."""
    answers = ANSWERS[entry_id]
    draft = h.api("GET", f"/api/w/{ws}/agent-catalog/{entry_id}")
    made = h.api("POST", f"/api/w/{ws}/agents", json={"config": draft["config"]})
    switched = h.client.post(f"/api/w/{ws}/agents/{made['id']}/activate")
    if switched.status_code != 200:
        codes = sorted({d.get("code", "") for d in switched.json().get("details", [])})
        return {"verdict": NOT_RUN, "why": "it cannot be switched on: "
                                           f"{switched.json().get('error')} {', '.join(codes)}".strip()}
    if script is not None:
        h.llm.script = list(script)
    run_id = h.api("POST", f"/api/w/{ws}/agents/{made['id']}/run")["run_id"]
    deadline = time.time() + timeout
    while True:
        run = h.api("GET", f"/api/w/{ws}/agents/{made['id']}/runs/{run_id}")
        if run["status"] in ENDED:
            break
        if time.time() > deadline:
            return {"verdict": FAIL, "why": "the run did not end"}
        time.sleep(0.05)
    thread = next((s.get("thread_id") for s in run["timeline"] if s["id"] == "work"), None)
    provenance, text = None, ""
    if thread:
        said = [m for m in h.api("GET", f"/api/w/{ws}/threads/{thread}")["messages"] if m["role"] == "assistant"]
        last = said[-1]["payload"] if said else {}
        text = (said[-1]["content"] or "") if said else ""
        provenance = last.get("figure_provenance") if isinstance(last.get("figure_provenance"), list) else None
    out = score(provenance, figures.of_run(h.engine, run), answers, not_said(text, SAYS.get(entry_id, {})))
    if run["status"] not in {"done", "waiting_approval"}:
        out |= {"verdict": FAIL, "why": f"the run ended {run['status']}"}
    return out


def new_workspace(h: Any) -> str:
    """A workspace with Alpha Trading's books, in SAR as they are kept."""
    ws = h.api("POST", "/api/workspaces", json={"name": "Alpha Trading", "base_currency": "SAR", "country": "SA",
                                               "fiscal_year_start_month": 1, "accounting_framework": "IFRS",
                                               "timezone": "Asia/Riyadh"})["id"]
    me = h.api("GET", "/api/session")["user"]["id"]
    ledger = sample.load(h.engine, ws, me, "alpha")[0]
    # Only in the disposable evaluation workspace: these are saved items, not uploaded datasets.
    inputs = json.loads((DATA / "alpha" / "planning.json").read_text(encoding="utf-8"))
    dataset = {"dataset_id": ledger["id"]}
    h.api("POST", f"/api/w/{ws}/forecasts", json=inputs["forecast"] | dataset)
    for centre in inputs["cost_centres"]:
        h.api("POST", f"/api/w/{ws}/cost-centres", json=centre | dataset)
    return ws


def run_recorded(h: Any, ws: str, replies: dict[str, dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """Every file of the catalog, each answered by its scripted reply. ``h`` is a ``tests.helpers.Harness`` whose
    workspace ``ws`` reaches FakeLLM."""
    replies = load_replies() if replies is None else replies
    return {entry_id: run_one(h, ws, entry_id, as_script(replies[entry_id]) if entry_id in replies else ["Done."])
            for entry_id in entry_ids()}


def evaluate_repetitions(run_once: Callable[[], dict[str, dict[str, Any]]], repetitions: int) -> str:
    """Report each attempt and show how often each template passed over the planned attempts."""
    attempts = [run_once() for _ in range(repetitions)]
    if repetitions == 1:
        return format_report(attempts[0])

    reports = ["## Passes across planned attempts", "",
               "| File | Passed / planned | Failed | Nothing to compare | Not run |",
               "|---|---:|---:|---:|---:|"]
    for entry_id in entry_ids():
        verdicts = [attempt.get(entry_id, {}).get("verdict", NOT_RUN) for attempt in attempts]
        reports.append(f"| {entry_id} | {verdicts.count(PASS)} / {repetitions} | {verdicts.count(FAIL)} | "
                       f"{verdicts.count(NOTHING)} | {verdicts.count(NOT_RUN)} |")

    for index, attempt in enumerate(attempts, 1):
        reports += ["", f"# Attempt {index} of {repetitions}", "", format_report(attempt).rstrip()]

    return "\n".join(reports) + "\n"


@contextmanager
def live() -> Iterator[Any]:
    """Same engine as tests/helpers.Harness, but with the real network, so the model's endpoint is reached."""
    from starlette.testclient import TestClient

    from desk_engine.app import Engine, create_app
    from tests.helpers import settings

    with tempfile.TemporaryDirectory() as tmp:
        cfg = settings(Path(tmp), "desktop")
        engine = Engine(cfg)
        client = TestClient(create_app(cfg, engine=engine), base_url="http://localhost")
        client.__enter__()
        client.headers["authorization"] = f"Bearer {cfg.local_token}"

        class Live:
            def __init__(self) -> None:
                self.client, self.engine = client, engine

            def api(self, method: str, path: str, expect: int | None = 200, **kw: Any) -> Any:
                resp = self.client.request(method, path, **kw)
                if expect is not None and resp.status_code != expect:
                    raise RuntimeError(f"{method} {path} -> {resp.status_code}: {resp.text[:300]}")
                return resp.json() if resp.content else None

        try:
            yield Live()
        finally:
            client.__exit__(None, None, None)
            engine.db.close()


def add_model(h: Any, ws: str, args: argparse.Namespace) -> None:
    """The model named on the command line, as the workspace's only one."""
    h.api("POST", f"/api/w/{ws}/providers", json={
        "kind": "openai_compatible", "label": "Evaluated model", "base_url": args.base_url,
        "api_key": os.environ.get(args.api_key_env, "none"), "models": [args.model]})


def main(argv: list[str] | None = None) -> None:
    from tests.helpers import FakeLLM, Harness

    parser = argparse.ArgumentParser(description="Runs each agent of the catalog on Alpha Trading's synthetic books "
                                                 "and compares the figures of its result with the worked answers.")
    parser.add_argument("--base-url", help="OpenAI-compatible base URL of a real model; without it, the scripted replies")
    parser.add_argument("--model", help="model name at that endpoint")
    parser.add_argument("--api-key-env", default="DESK_EVAL_API_KEY", help="environment variable holding the key")
    parser.add_argument("--repetitions", type=int, default=1, help="run the catalog this many times, each with fresh books")
    args = parser.parse_args(argv)
    if args.repetitions < 1:
        parser.error("--repetitions must be positive")
    if bool(args.base_url) != bool(args.model):
        parser.error("--base-url and --model go together")

    if not args.base_url:
        h = Harness(script=[])

        def scripted_run() -> dict[str, dict[str, Any]]:
            ws = new_workspace(h)
            h.api("POST", f"/api/w/{ws}/providers", json={"kind": "openai_compatible", "label": "Scripted",
                                                         "base_url": FakeLLM.BASE, "api_key": "sk-test"})
            return run_recorded(h, ws)

        try:
            print("Scripted replies (tests/fixtures/catalog_eval_replies.json), not a model:\n")
            print(evaluate_repetitions(scripted_run, args.repetitions), end="")
        finally:
            h.close()
        return

    with live() as h:
        def live_run() -> dict[str, dict[str, Any]]:
            ws = new_workspace(h)
            add_model(h, ws, args)
            return {entry_id: run_one(h, ws, entry_id) for entry_id in entry_ids()}

        print(f"Model {args.model} at {args.base_url}, {time.strftime('%Y-%m-%d')}:\n")
        print(evaluate_repetitions(live_run, args.repetitions), end="")


if __name__ == "__main__":
    main()
