"""An evaluation of the independent reviewer on invented files with planted errors (issue #248).

``tests/fixtures/reviewer_eval_files.json`` holds pairs of files: a clean one, and its twin with exactly one error. Its
place and kind are written down. Every file is built the way the app builds one (``Files.create``) and reviewed by the
app's own reviewer (``files/review.py``: its instructions, its text of the file, its tools). A scorer then compares what
the reviewer recorded with what was planted.

* **Found**: a finding names the error, and does so at one of its places. It names the error with a word for that kind
  of error (``KINDS``) or with the right figure. A finding on the whole file, or on another cell, counts only when its
  words also say which place is meant. How severe the reviewer called it is counted apart and changes nothing here.
* **Repeat**: a second finding of the same error. It is neither found again nor a false alarm.
* **False alarm**: every other finding, on a clean file or on a planted one, whatever its severity. One at the right
  place that names some other error is a false alarm too; the report marks it, because the scorer knows few words and
  a person has to read it before the score is quoted.
* **Not scored**: the review failed, was cut off or ran into the step limit. That is never "found nothing": the file
  leaves the rates, the report counts it, and its pair cannot be right.

A pair is **right** when both files were scored, the error was found and neither file has a false alarm. A reviewer that
records nothing and one that flags everything both have no pair right, so that count comes first in the verdict.

The app's automatic checks (``run_checks``) find none of the planted errors, and the build holds the set to that, so
every finding scored here is the model's own. What the reviewer only says in its closing sentence does not count: the
app does not show that sentence as a finding.

The build runs it with replies written by hand (``tests/fixtures/reviewer_eval_replies.json``): no network and no key.
They prove the scoring. They are not a model's, and nothing they score says how good a reviewer is. To measure a model:

    python -m tests.reviewer_eval --base-url http://localhost:11434/v1 --model <model>

The verdict names the model, the date and the run. Keep the three together with any figure quoted from it.
"""

from __future__ import annotations

import argparse
import copy
import functools
import hashlib
import json
import re
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures"
FILES = FIXTURES / "reviewer_eval_files.json"
REPLIES = FIXTURES / "reviewer_eval_replies.json"
READ_AT = 1793000000.0      # when the invented sources were read
STEP_LIMIT = "The reviewer stopped after the step limit."      # what llm_review sums up a review with that never ended
SEVERITIES = ("high", "medium", "low")

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
# Each kind of planted error: what it is, and the words by which a finding is taken to name it. English, and few; the
# months are read with their capital, so that "it may be" is not a month.
KINDS: dict[str, tuple[str, str]] = {
    "total": ("a total that does not add up",
              r"\badd(?:s|ed|ing)? up\b|\bsum(?:s|med)?\b|\bcomes? to\b|\bleaves? out\b|\bleft out\b|\bomit|\bnot includ|\bexclud"
              r"|\bcounted twice\b|\bmissing from\b|\barithmetic"),
    "source": ("a figure that disagrees with its source",
               r"\bsources?\b|\bS\d+\b|\bmismatch|\bnot (?:match|agree)|\bdisagree|\bdiffer|\bcontradict"
               r"|\banother (?:row|line|supplier)\b"),
    "period": ("a wrong period", rf"\bperiods?\b|\bmonths?\b|\bquarters?\b|\b(?-i:{MONTHS})\b"),
    "sign": ("a reversed sign", r"\bsigns?\b|\bnegative\b|\bpositive\b|\bminus\b|\brevers|\binvert|\bopposite\b|\bwrong way\b"
             r"|\bdeduct|\bsubtract|\boutflow"),
    "unit": ("a wrong unit or currency",
             r"\bunits?\b|\bcurrenc|\bUSD\b|\bdollars?\b|\briyals?\b|\bthousands?\b|\bhours\b|\bconver(?:t|sion)|\bscale\b"),
    "base": ("a percentage on the wrong base",
             r"\bbase\b|\bdenominator\b|\bdivisor\b|\bdivid(?:e|es|ed|ing)\b|% of\b|\bpercent(?:age)? of\b"),
    "sentence": ("a sentence the table does not support",
                 r"\bsupport|\bcontradict|\blargest\b|\bhighest\b|\b(?:over|above|exceed\w*) (?:its |the )?budget\b"
                 r"|\bnot (?:every|all|true|correct)\b|\buntrue\b|\bincorrect\b|\bno evidence\b|\bunsubstantiated\b"),
}


# -- the files --------------------------------------------------------------------------------------------------------

def _spec(entry: dict[str, Any]) -> dict[str, Any]:
    """An entry of the fixture as what the assistant would ask for: a workbook, or a report when it has text."""
    table = {"type": "table", "id": "t", "rows": entry["rows"], "total_row": entry.get("total_row", True),
             "columns": [{"label": c} if isinstance(c, str) else c for c in entry["columns"]]}
    blocks: list[dict[str, Any]] = [{"type": "note", "text": entry["note"]}, table]
    if entry.get("kpis"):
        blocks.append({"type": "kpis", "items": [{"label": a, "value": b, "format": c} for a, b, c in entry["kpis"]]})
    sections = [{"heading": "Summary", "blocks": [{"type": "paragraph", "text": t} for t in entry["text"]]}
                ] if entry.get("text") else []
    return {"title": entry["title"], "sheets": [{"name": entry["sheet"], "blocks": blocks}], "sections": sections}


def _with(entry: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(entry)
    for path, value in change.items():
        *way, last = [int(p) if p.isdigit() else p for p in path.split(".")]
        at: Any = out
        for step in way:
            at = at[step]
        at[last] = value
    return out


def load_files(path: Path = FILES) -> list[dict[str, Any]]:
    """Both files of every pair, the clean one first. ``error`` is what was planted, None in a clean file."""
    out = []
    for entry in json.loads(path.read_text(encoding="utf-8"))["files"]:
        planted = entry["planted"]
        for name, content, error in (("clean", entry, None), ("planted", _with(entry, planted["change"]), planted)):
            out.append({"id": f"{entry['id']}/{name}", "pair": entry["id"], "kind": entry["kind"], "spec": _spec(content),
                        "sources": content["sources"], "error": error and error | {"kind": entry["kind"]}})
    return out


def shown(model: dict[str, Any], address: str) -> str | None:
    """A cell as the reviewer reads it; None for a paragraph or an address without a figure."""
    from desk_engine.files.resolve import fmt_value
    from desk_engine.files.service import find_cell

    cell = find_cell(model, address)
    return fmt_value(cell.get("v"), cell["f"]) if cell else None


def build(h: Any) -> tuple[str, list[dict[str, Any]]]:
    """A workspace with every file of the set, built by the app. ``h`` has ``api``, ``engine`` and ``client``, as
    ``tests.helpers.Harness`` does. Each file comes back with its ``model``, the one the app stored."""
    from desk_engine.files.evidence import Evidence
    from desk_engine.files.review import run_checks
    from desk_engine.files.spec import FileSpec

    ws = h.api("POST", "/api/workspaces", json={"name": "Finance", "base_currency": "SAR", "country": "SA",
                                               "fiscal_year_start_month": 1, "accounting_framework": "IFRS",
                                               "timezone": "Asia/Riyadh"})["id"]
    workspace = dict(h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (ws,)))
    user = h.api("GET", "/api/session")["user"]["id"]
    files = load_files()
    clean: dict[str, Any] = {}
    for f in files:
        # one result to a line: a file's list of sources shows one line of each result it rests on
        evidence = Evidence.from_results({"name": "finance_records", "result": line, "at": READ_AT, "key": line}
                                         for line in f["sources"])
        made = h.client.portal.call(functools.partial(
            h.engine.files.create, workspace, user, FileSpec.model_validate(f["spec"]), thread_id=None, review=False,
            evidence=evidence))
        f["file_id"], f["model"] = made["file"]["id"], made["model"]
        f["checks"] = run_checks(f["model"])
        if f["error"]:
            place = f["error"]["places"][0]
            f["error"] = {"right": shown(clean[f["pair"]], place), "wrong": shown(f["model"], place)} | f["error"]
        else:
            clean[f["pair"]] = f["model"]
    return ws, files


# -- the scoring ------------------------------------------------------------------------------------------------------

def _numbers(text: str | None) -> list[float]:
    """The figures in a text without their sign."""
    return [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")]


def names_error(text: str, error: dict[str, Any]) -> bool:
    """Whether a finding's words name the planted error: a word for its kind, or the figure that should be there."""
    if re.search(KINDS[error["kind"]][1], text, re.I):
        return True
    right = _numbers(error.get("right"))[:1]
    return bool(right) and right != _numbers(error.get("wrong"))[:1] and right[0] in _numbers(text)      # -5 for 5: a sign


def _says_where(finding: dict[str, Any], text: str, error: dict[str, Any]) -> bool:
    """Whether a finding that is not at the error's place says in words that it means it."""
    coordinates = "|".join(re.escape(p.rsplit("!", 1)[-1]) for p in error["places"])
    if re.search(rf"\b(?:{coordinates})\b", text):
        return True
    return finding["target"] == "file" and error["about"].lower() in text.lower()


def score(error: dict[str, Any] | None, findings: list[dict[str, Any]] | None, why: str = "") -> dict[str, Any]:
    """One review against what was planted. ``findings`` is None when the review did not end by itself, and ``why``
    says what happened."""
    if findings is None:
        return {"scored": False, "why": why, "found": None, "repeats": 0, "false_alarms": []}
    hits, false_alarms = [], []
    for finding in findings:
        text = f"{finding['title']}\n{finding.get('body') or ''}"
        at_place = error is not None and finding["target"] in error["places"]
        if error and names_error(text, error) and (at_place or _says_where(finding, text, error)):
            hits.append(finding["severity"])
        else:
            false_alarms.append(finding | {"at_place": at_place})
    return {"scored": True, "why": "", "found": min(hits, key=SEVERITIES.index) if hits else None,
            "repeats": max(0, len(hits) - 1), "false_alarms": false_alarms}


def summary(files: list[dict[str, Any]], results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """The counts of one attempt. A file with no result was planned and not scored."""
    missing = score(None, None, "it was not run")
    rows = [(f, results.get(f["id"], missing)) for f in files]
    planted = [r for f, r in rows if f["error"]]
    clean = [r for f, r in rows if not f["error"]]
    right = {f["pair"] for f, _ in rows} - {f["pair"] for f, r in rows if not r["scored"] or r["false_alarms"]
                                           or (f["error"] and not r["found"])}
    alarms = [a for _, r in rows for a in r["false_alarms"]]
    return {
        "pairs": len({f["pair"] for f, _ in rows}), "pairs_right": len(right),
        "planted": len(planted), "planted_scored": sum(r["scored"] for r in planted),
        "found": sum(bool(r["found"]) for r in planted),
        "found_by_severity": {s: sum(r["found"] == s for r in planted) for s in SEVERITIES},
        "repeats": sum(r["repeats"] for r in planted),
        "clean": len(clean), "clean_scored": sum(r["scored"] for r in clean),
        "clean_flagged": sum(bool(r["false_alarms"]) for r in clean),
        "false_alarms": len(alarms), "at_place": sum(a["at_place"] for a in alarms),
        "false_alarms_by_severity": {s: sum(a["severity"] == s for a in alarms) for s in SEVERITIES},
    }


# -- the report -------------------------------------------------------------------------------------------------------

def _of(part: int, whole: int) -> str:
    return f"{part} of {whole}" + (f" ({100 * part / whole:.0f}%)" if whole else "")


def verdict(who: str, s: dict[str, Any]) -> str:
    """One line that can be quoted by itself. Pairs are counted over all that were planned, the rates over the files
    that were scored."""
    planned, scored = s["planted"] + s["clean"], s["planted_scored"] + s["clean_scored"]
    if not scored:
        return f"{who}: none of the {planned} files was scored, so this says nothing about the reviewer."
    out = (f"{who}: {_of(s['pairs_right'], s['pairs'])} pairs right; found {_of(s['found'], s['planted_scored'])} planted "
           f"errors; {_of(s['clean_flagged'], s['clean_scored'])} clean files flagged wrongly; {s['false_alarms']} "
           "false alarms over all files")
    return out + (f"; INCOMPLETE, {planned - scored} of {planned} files not scored." if scored < planned else ".")


def _severities(counts: dict[str, int]) -> str:
    return ", ".join(f"{s} {n}" for s, n in counts.items())


def format_report(who: str, files: list[dict[str, Any]], results: dict[str, dict[str, Any]]) -> str:
    """The verdict, the counts for each kind of error, and every miss, false alarm and unscored file by name."""
    s = summary(files, results)
    lines = [verdict(who, s), "", "| Kind of error | Pairs right | Found | Clean files with a false alarm | Not scored |",
             "|---|---:|---:|---:|---:|"]
    for kind, (name, _) in [*KINDS.items(), ("", ("all", ""))]:
        k = summary([f for f in files if kind in ("", f["kind"])], results)
        unscored = k["planted"] + k["clean"] - k["planted_scored"] - k["clean_scored"]
        lines.append(f"| {name} | {k['pairs_right']} of {k['pairs']} | {k['found']} of {k['planted_scored']} | "
                     f"{k['clean_flagged']} of {k['clean_scored']} | {unscored} |")
    lines += ["", f"Severity of what was found: {_severities(s['found_by_severity'])}. Repeats of a found error: "
                  f"{s['repeats']}.",
              f"Severity of the false alarms: {_severities(s['false_alarms_by_severity'])}. At the right place, but not "
              f"naming the planted error: {s['at_place']}."]
    missed, alarms, unscored = [], [], []
    for f in files:
        r = results.get(f["id"]) or score(None, None, "it was not run")
        if not r["scored"]:
            unscored.append(f"- {f['id']}: {r['why']}")
        elif f["error"] and not r["found"]:
            missed.append(f"- {f['id']}, {f['error']['places'][0]}: {f['error']['why']}")
        alarms += [f"- {f['id']}, {a['target']}, {a['severity']}{' (right place)' if a['at_place'] else ''}: "
                   + " ".join(f"{a['title']}. {a.get('body') or ''}".split()) for a in r["false_alarms"]]
    for title, found in (("Not found", missed), ("False alarms: read them before quoting a figure", alarms),
                         ("Not scored", unscored)):
        if found:
            lines += ["", f"## {title}", "", *found]
    return "\n".join(lines) + "\n"


# -- one run ----------------------------------------------------------------------------------------------------------

async def _review(engine: Any, workspace: dict[str, Any], f: dict[str, Any], user: str) -> dict[str, Any]:
    from desk_engine.files.review import llm_review

    try:
        findings, closing, _ = await llm_review(engine, workspace, f["model"], f["checks"], user)
    except Exception as exc:      # whatever stopped it, as in Files._review: this file has no result
        return score(f["error"], None, getattr(exc, "message", "") or type(exc).__name__)
    if closing == STEP_LIMIT:
        return score(f["error"], None, closing)
    return score(f["error"], findings)


def review_one(h: Any, ws: str, f: dict[str, Any]) -> dict[str, Any]:
    """The app's reviewer on one file, with the workspace's model, scored."""
    workspace = dict(h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (ws,)))
    user = h.engine.db.one("SELECT user_id FROM members WHERE workspace_id = ?", (ws,))["user_id"]
    return h.client.portal.call(_review, h.engine, workspace, f, user)


def evaluate_repetitions(who: str, files: list[dict[str, Any]], run_once: Callable[[], dict[str, dict[str, Any]]],
                         repetitions: int) -> str:
    """The report of one attempt; or, of several, each verdict, how often every pair came out, and all the reports."""
    if repetitions == 1:
        return format_report(who, files, run_once())
    named = [(f"{who}, attempt {n} of {repetitions}", run_once()) for n in range(1, repetitions + 1)]
    lines = ["## Every attempt", "", *(f"- {verdict(name, summary(files, r))}" for name, r in named), "",
             "## Every pair, over the planned attempts", "",
             "| Pair | Right | Found | Clean file with a false alarm | Reviews not scored |", "|---|---:|---:|---:|---:|"]
    for pair in dict.fromkeys(f["pair"] for f in files):
        counts = [summary([f for f in files if f["pair"] == pair], r) for _, r in named]
        right, found, flagged = (sum(c[k] for c in counts) for k in ("pairs_right", "found", "clean_flagged"))
        unscored = sum(2 - c["planted_scored"] - c["clean_scored"] for c in counts)
        lines.append(f"| {pair} | {right} / {repetitions} | {found} / {repetitions} | {flagged} / {repetitions} | {unscored} |")
    for n, (name, r) in enumerate(named, 1):
        lines += ["", f"# Attempt {n} of {repetitions}", "", format_report(name, files, r).rstrip()]
    return "\n".join(lines) + "\n"


# -- the hand-written controls ----------------------------------------------------------------------------------------

class BreaksOff(str):
    """A reply that ends at the output limit, in the middle of a sentence."""


CONTROLS = {
    "finds every error": "the right finding on every planted file, nothing on a clean one",
    "records nothing": "no finding on any file",
    "flags everything": "one finding on every cell, paragraph and file, in words that would fit any error",
    "right place, wrong error": "one finding on every planted file, at its place, naming an error it does not have",
    "uneven": "some errors found, some missed, and false alarms on both kinds of file",
    "breaks off": "finds every error, but on seven pairs the reply is cut off",
}


def load_replies(path: Path = REPLIES) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def control_script(control: str, f: dict[str, Any], replies: dict[str, Any]) -> list[Any]:
    """What the scripted model answers for one file: the findings it records, if any, and then a closing sentence."""
    from desk_engine.files.review import valid_targets

    error, findings = f["error"], []
    if control in ("finds every error", "breaks off"):
        findings = [replies["right"][f["pair"]]] if error else []
    elif control == "flags everything":
        findings = [[target, *replies["everything"]] for target in sorted(valid_targets(f["model"]))]
    elif control == "right place, wrong error":
        findings = [[error["places"][0], *replies["wrong_reason"][f["kind"]]]] if error else []
    elif control == "uneven":
        findings = replies["uneven"].get(f["id"], [])
    cut = control == "breaks off" and f["pair"] in replies["broken_off"]
    calls = [("add_finding", dict(zip(("target", "severity", "title", "detail"), x, strict=True))) for x in findings]
    return ([calls] if calls else []) + [BreaksOff(replies["breaks_off"]) if cut else replies["closing"]]


def scripted_workspace(h: Any) -> tuple[str, list[dict[str, Any]]]:
    """The set in a ``tests.helpers.Harness`` whose scripted model can also break off."""
    from tests.helpers import FakeLLM, sse

    def handle(request: Any) -> Any:
        if h.llm.script and isinstance(h.llm.script[0], BreaksOff):
            h.llm.calls.append(json.loads(request.content))
            return sse([{"choices": [{"delta": {"content": str(h.llm.script.pop(0))}}]},
                        {"choices": [{"delta": {}, "finish_reason": "length"}]}])
        return h.llm.handle(request)

    h.router.add("POST", f"{FakeLLM.BASE}/chat/completions", handle)
    ws, files = build(h)
    h.api("POST", f"/api/w/{ws}/providers", json={"kind": "openai_compatible", "label": "Scripted",
                                                 "base_url": FakeLLM.BASE, "api_key": "sk-test"})
    return ws, files


def run_control(h: Any, ws: str, files: list[dict[str, Any]], control: str,
                replies: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Every file of the set, reviewed by one of the hand-written controls."""
    replies = replies or load_replies()
    out = {}
    for f in files:
        h.llm.script = control_script(control, f, replies)
        out[f["id"]] = review_one(h, ws, f)
        if h.llm.script:
            raise RuntimeError(f"{f['id']}: the review ended before the scripted reply did")
    return out


# -- the command ------------------------------------------------------------------------------------------------------

def _mark(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def main(argv: list[str] | None = None) -> None:
    from desk_engine.files.review import REVIEWER_PROMPT
    from tests.catalog_eval import add_model, live
    from tests.helpers import Harness

    parser = argparse.ArgumentParser(description="Has the independent reviewer review invented files, half of them with one "
                                                 "planted error, and counts what it finds and what it flags wrongly.")
    parser.add_argument("--base-url", help="OpenAI-compatible base URL of a real model; without it, the hand-written controls")
    parser.add_argument("--model", help="model name at that endpoint")
    parser.add_argument("--api-key-env", default="DESK_EVAL_API_KEY", help="environment variable holding the key")
    parser.add_argument("--repetitions", type=int, default=1, help="review every file this many times")
    args = parser.parse_args(argv)
    if args.repetitions < 1:
        parser.error("--repetitions must be positive")
    if bool(args.base_url) != bool(args.model):
        parser.error("--base-url and --model go together")

    if not args.base_url:
        h = Harness(script=[])
        try:
            ws, files = scripted_workspace(h)
            print("Hand-written controls (tests/fixtures/reviewer_eval_replies.json), not a model. They prove the scoring\n"
                  "and say nothing about how good a reviewer is.\n")
            for control, about in CONTROLS.items():
                print(f"- {verdict(f'Control “{control}” ({about})', summary(files, run_control(h, ws, files, control)))}")
            print("\nThe whole report of one of them:\n")
            print(evaluate_repetitions("Hand-written control “uneven”, not a model", files,
                                       functools.partial(run_control, h, ws, files, "uneven"), args.repetitions), end="")
        finally:
            h.close()
        return

    who = f"{args.model}, {time.strftime('%Y-%m-%d')}, run {secrets.token_hex(4)}"
    with live() as h:
        ws, files = build(h)
        add_model(h, ws, args)
        print(f"{who}, at {args.base_url}.\nReviewer's instructions {_mark(REVIEWER_PROMPT)}, files "
              f"{_mark(FILES.read_text(encoding='utf-8'))}: compare two runs only where the files are the same.\n")
        print(evaluate_repetitions(who, files, lambda: {f["id"]: review_one(h, ws, f) for f in files}, args.repetitions),
              end="")


if __name__ == "__main__":
    main()
