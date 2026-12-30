"""Agent Studio: what a month of an agent would cost and how long a run takes, worked out from its tests.

Everything ``performance`` says is about runs that have been. This is said before the first one, to a person about to
switch an agent on, and it is an estimate: it goes nowhere near a report or a figure of the books, and the pages that
show it say so. What it is worked out from is part of the answer, so that a person can do the sum again:

* **The tests.** The ones of the newest version that ended well, on the model the newest of them used. A test on
  another model, one that moved to the workspace's second model (whether it then used two models or only the second),
  or one whose provider reported no tokens, is left out and counted as left out.
* **The timetable.** The times it comes in the next whole month of its own clock, counted one by one, so a short
  month, a weekday and the night the clock changes come out as they will.
* **The rate.** The one the workspace entered that is in force when that month begins. With none there is no price:
  the tokens are given and ``money`` is null. Nothing is converted to another currency.

One test says little about the next, so with more than one the cheapest and the dearest are given beside the mean.
A test stands in for some abilities and nobody asks it for changes, so a real run may use more.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from .. import pricing
from ..db import loads, now
from ..workflows.cron import Cron
from . import performance, schedule
from .scope import TEST
from .trial import priced_parts

if TYPE_CHECKING:
    from ..app import Engine
    from .config import AgentConfig

TOKENS = ("input_tokens", "output_tokens", "cache_read", "cache_write")
EVERY_MINUTE = 31 * 24 * 60 + 60           # no month has more minutes on any clock


def _next_month(tz: str, at: float) -> tuple[datetime, datetime]:
    """The first moment of the next month on the clock of ``tz``, and the first moment of the one after it."""
    first = datetime.fromtimestamp(at, ZoneInfo(tz)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    start = (first + timedelta(days=32)).replace(day=1)
    return start, (start + timedelta(days=32)).replace(day=1)


def _month(config: AgentConfig, workspace: dict[str, Any], at: float) -> tuple[dict[str, Any], float] | None:
    """The next whole month of its timetable and the moment its rate is looked up at, or None for an agent a person
    starts. A rate takes effect at midnight UTC, which on a clock ahead of it is some hours into the 1st: a rate
    entered for the 1st is the month's rate there too."""
    if config.schedule.type != "schedule":
        return None
    tz = schedule.zone({"timezone": config.schedule.timezone}, workspace)
    start, end = _next_month(tz, at)
    begins = start.timestamp()
    runs = schedule.passed(Cron(config.schedule.cron), tz, begins - 1, end.timestamp() - 1, EVERY_MINUTE)
    first = datetime(start.year, start.month, 1, tzinfo=UTC).timestamp()
    return {"from": start.date().isoformat(), "to": (end.date() - timedelta(days=1)).isoformat(), "timezone": tz,
            "runs": runs}, max(begins, first)


def _tests(engine: Engine, ws_id: str, agent_id: str, version: int) -> tuple[list[dict[str, Any]], int]:
    """The tests the estimate rests on, newest first, each with its tokens and how long it took; and how many of
    the tests that ended well were left out."""
    rows = engine.db.all("SELECT id, started_at, finished_at FROM workflow_runs WHERE workspace_id = ? AND agent_id = ? "
                         "AND mode = ? AND agent_version = ? AND status = 'done' ORDER BY started_at DESC, rowid DESC",
                         (ws_id, agent_id, TEST, version))
    threads = performance._conversations(engine, ws_id, [r["id"] for r in rows])     # noqa: SLF001 -- one reading of a run's work
    work = performance._work(engine, ws_id, threads)                                  # noqa: SLF001
    used = [{"model": w["model"], "tokens": w["tokens"], "seconds": r["finished_at"] - r["started_at"]}
            for r in rows if (w := work.get(r["id"])) and w["model"] and any(w["tokens"].values())
            and len(priced_parts(w["model"], w["turns"])) == 1 and not _moved(w["turns"])]
    same = [t for t in used if t["model"] == used[0]["model"]]
    return same, len(rows) - len(same)


def _moved(turns: list[dict[str, Any]]) -> bool:
    """Whether a test moved to the workspace's second model (``agent.harness``): what it used says nothing of a run on
    the model it was set up with."""
    return any((loads(t.get("state"), {}) or {}).get("model_switch") for t in turns)


def _spread(costs: list[float], times: int = 1) -> dict[str, float]:
    return {"mean": round(sum(costs) / len(costs) * times, 6), "least": round(min(costs) * times, 6),
            "most": round(max(costs) * times, 6)}


def of_agent(engine: Engine, workspace: dict[str, Any], agent_id: str, version: int, config: AgentConfig,
             at: float | None = None) -> dict[str, Any]:
    """The estimate for this version of the agent, as it stands at ``at`` (now, when not given)."""
    at = now() if at is None else at
    tests, left_out = _tests(engine, workspace["id"], agent_id, version)
    timetable = _month(config, workspace, at)
    month, rated_at = timetable if timetable else (None, at)
    out: dict[str, Any] = {"estimated": True, "version": version, "tests": len(tests), "left_out": left_out, "month": month,
                           "model": None, "tokens": None, "seconds": None, "money": None}
    if not tests:
        return out
    model = tests[0]["model"]
    out["model"] = model["name"]
    out["tokens"] = {k: round(sum(t["tokens"][k] for t in tests) / len(tests)) for k in TOKENS}
    out["seconds"] = performance._span([t["seconds"] for t in tests])                 # noqa: SLF001
    rate = pricing.in_force(pricing.rates_for(engine.db, workspace["id"]), model.get("provider_id"), str(model["name"]), rated_at)
    if rate is not None:
        costs = [pricing.cost_of(t["tokens"], rate) for t in tests]
        out["money"] = {"currency": rate["currency"], "run": _spread(costs), "month": _spread(costs, month["runs"]) if month else None,
                        "rate": {k: rate[k] for k in pricing.RATE_FIELDS}
                        | {"effective_from": datetime.fromtimestamp(rate["effective_from"], UTC).date().isoformat()}}
    return out
