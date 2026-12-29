"""Agent Studio: agents, their versions, their runs, and the abilities an agent may be given.

Reading needs membership, as it does for workflows. Every route that changes something needs the editor role, and
the service then asks whose agent it is: see ``desk_engine.studio.service`` for who may do what.

A request carries a configuration and, when one is saved, a note. It has no field for an id, a workspace, an
owner, a state or a version number: those are the server's, and a body that names one is refused as a whole.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from ..studio import abilities, catalog, governance, policy, saved, sources, templates, working
from ..studio.config import NAME_CHARS, AgentConfig, words
from ..studio.review import NOTE_CHARS as NOTE_CHARS_APPROVAL
from ..studio.propose import SENTENCE_CHARS, propose
from ..web import Ctx, Router

router = Router()

NOTE_CHARS = 300


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentIn(_Strict):
    config: AgentConfig
    note: str = Field(default="", max_length=NOTE_CHARS)   # what changed, in the person's words; kept with the version

    @field_validator("note", mode="before")
    @classmethod
    def _as_any_words(cls, value: Any) -> Any:
        return words(value)      # kept beside the configuration, so held to the same rules


class SavedIn(_Strict):
    """Which saved thing of the workspace a draft is asked from: its kind and its id, and nothing of what it holds.
    What it holds is read from the workspace's own row."""
    kind: Literal["dashboard", "workflow", "cost_centre", "forecast", "kpis", "close"]
    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    lang: str | None = Field(default=None, max_length=8)


class FileIn(_Strict):
    """An agent's file, as the one JSON document it is. It is not read as anything here: what a file may hold, and
    what is made of it, is ``desk_engine.studio.portable``'s, which refuses the whole of a file it does not know."""
    file: Any
    lang: str | None = Field(default=None, max_length=8)      # whose words to take, where the file has a translation


class PolicyIn(_Strict):
    """Which document of the workspace is read as a policy, and the rules the agent in the form already has, which
    the proposals are compared with. What the document holds is read from the workspace's own copy of it, and a
    request names no agent: reading a policy changes none."""
    document: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    lang: str | None = Field(default=None, max_length=8)
    against: list[Annotated[str, Field(max_length=policy.AGAINST_CHARS)]] = Field(default_factory=list, max_length=policy.AGAINST)


class StopIn(_Strict):
    """Why every agent of the workspace is stopped, in the admin's own words, for the people who meet the stop."""
    note: str = Field(default="", max_length=governance.NOTE_CHARS * 4)

    @field_validator("note", mode="before")
    @classmethod
    def _as_any_words(cls, value: Any) -> Any:
        return words(value)

    @field_validator("note")
    @classmethod
    def _short(cls, value: str) -> str:
        if len(value) > governance.NOTE_CHARS:
            raise ValueError(f"keep it to {governance.NOTE_CHARS} characters")
        return value


class GovernanceIn(_Strict):
    """Whether the workspace asks for a second person. A yes or a no, and nothing that only reads like one."""
    second_person: StrictBool


class RetentionIn(_Strict):
    """For how many days the runs of agents are kept; null keeps them for ever. It has to be said: a body without it
    is refused, and so is anything that only reads like a whole number."""
    days: Annotated[int, Field(strict=True)] | None


class DuplicateIn(_Strict):
    name: str | None = Field(default=None, max_length=NAME_CHARS * 4)   # checked as a name by the configuration


class EnabledIn(_Strict):
    enabled: bool


class DraftIn(_Strict):
    """One sentence about the job. It is cleaned and checked as an agent's own words are, before anything reads it:
    a sentence that holds a placeholder or something that looks like a secret is refused, and is not sent to a model."""
    sentence: str = Field(min_length=1, max_length=SENTENCE_CHARS * 4)     # counted again once it is cleaned
    lang: str | None = Field(default=None, max_length=8)

    @field_validator("sentence", mode="before")
    @classmethod
    def _as_any_words(cls, value: Any) -> Any:
        return words(value)

    @field_validator("sentence")
    @classmethod
    def _one_sentence(cls, value: str) -> str:
        if not value:
            raise ValueError("write what the agent should do")
        if len(value) > SENTENCE_CHARS:
            raise ValueError(f"keep it to {SENTENCE_CHARS} characters; the rest is written in the builder")
        return value


class TestIn(_Strict):
    """What to try the agent on. The sample company has its own dates; the workspace's own data is tried up to a
    day: the last 7, 30 or 90 days, or from one day to another."""
    data: Literal["sample", "workspace"]
    days: Literal[7, 30, 90] | None = None
    first: date | None = Field(default=None, alias="from")
    last: date | None = Field(default=None, alias="to")

    @model_validator(mode="after")
    def _one_way_to_say_when(self) -> TestIn:
        dated = self.first is not None or self.last is not None
        if self.data == "sample" and (self.days is not None or dated):
            raise ValueError("the sample company has its own dates")
        if self.data == "workspace" and (self.days is None) == (not dated):
            raise ValueError("choose the last 7, 30 or 90 days, or a first and a last day")
        if self.data == "workspace" and dated and (self.first is None or self.last is None or self.first > self.last):
            raise ValueError("give a first day and a last day, in that order")
        return self


class WordsIn(_Strict):
    """What a person writes on an agent's approval: the changes they ask for, or a comment. It is held to the rules
    of an agent's own words, because the first of the two is read by the agent."""
    text: str = Field(min_length=1, max_length=NOTE_CHARS_APPROVAL * 4)

    @field_validator("text", mode="before")
    @classmethod
    def _as_any_words(cls, value: Any) -> Any:
        return words(value, lines=True)

    @field_validator("text")
    @classmethod
    def _some_words(cls, value: str) -> str:
        if not value:
            raise ValueError("write what you mean")
        if len(value) > NOTE_CHARS_APPROVAL:
            raise ValueError(f"keep it to {NOTE_CHARS_APPROVAL} characters")
        return value


class WorkingCopyIn(BaseModel):
    """What the builder holds and has not saved. It is not read as a configuration here: it may be half written."""
    model_config = ConfigDict(extra="forbid")
    config: dict[str, Any]
    base_version: int | None = Field(default=None, ge=1, le=10**9)


def _aid(ctx: Ctx) -> str:
    return ctx.request.path_params["aid"]


def _before(ctx: Ctx) -> float | None:
    raw = ctx.request.query_params.get("before") or ""
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def _whole(ctx: Ctx, name: str) -> int | None:
    """A whole number from the query string, or nothing when it is absent or is not one."""
    text = ctx.request.query_params.get(name) or ""
    return int(text) if text.isascii() and text.isdigit() and len(text) <= 9 else None


def _lang(ctx: Ctx) -> str | None:
    return ctx.request.query_params.get("lang") or (ctx.user or {}).get("language")


# -- a draft from a sentence ---------------------------------------------------------------------------------
@router.post("/api/w/{ws}/agent-drafts", role="editor", body=DraftIn)
async def propose_draft(ctx: Ctx) -> dict[str, Any]:
    """A draft configuration proposed from one sentence, with the questions it leaves open. Nothing is saved and
    nothing is switched on: the caller reads the draft and creates an agent from it, or does not."""
    return await propose(ctx.engine, ctx.workspace, ctx.user_id, ctx.body.sentence, ctx.body.lang or _lang(ctx))


@router.post("/api/w/{ws}/agent-policy-rules", role="editor", body=PolicyIn)
async def read_policy(ctx: Ctx) -> dict[str, Any]:
    """The rules a policy document of this workspace states, as proposals: each with the section and the words it
    rests on, what is unclear in it and what a person must confirm. Nothing is saved and no agent is changed; a
    rule exists once its reader has approved it in the builder and saved the agent."""
    return await policy.read(ctx.engine, ctx.workspace, ctx.user_id, ctx.body.document, ctx.body.lang or _lang(ctx),
                             ctx.body.against)


# -- templates ------------------------------------------------------------------------------------------------
@router.get("/api/w/{ws}/agent-templates", role="viewer")
async def list_templates(ctx: Ctx) -> list[dict[str, Any]]:
    """The agents a person can start from, in their language: what each is for, what it reads and when it runs."""
    return templates.catalog(ctx.engine, _lang(ctx))


@router.get("/api/w/{ws}/agent-templates/{name}", role="editor")
async def template_draft(ctx: Ctx) -> dict[str, Any]:
    """One template as a draft for this person in this workspace, in the shape of a draft proposed from a sentence.
    Nothing is saved: the caller reads the draft and creates an agent from it, or does not."""
    return await ctx.engine.read(templates.draft, ctx.engine, ctx.workspace, ctx.user_id,
                                 ctx.request.path_params["name"], _lang(ctx))


# -- an agent from something the Desk already keeps ---------------------------------------------------------
@router.get("/api/w/{ws}/agent-saved", role="editor")
async def list_saved(ctx: Ctx) -> list[dict[str, Any]]:
    """What of this workspace a draft can be made from: dashboards, cost centres, forecasts, the KPIs that have a
    target, the month-end close, and workflows that ask the assistant one question on a timetable. Each is
    something a member saved, by its name; nothing here was worked out from what anybody did."""
    return await ctx.engine.read(saved.listing, ctx.engine, ctx.ws_id)


@router.post("/api/w/{ws}/agent-saved", role="editor", body=SavedIn)
async def saved_draft(ctx: Ctx) -> dict[str, Any]:
    """One of them as a draft for this person, in the shape of a draft proposed from a sentence. Nothing is saved
    and nothing is written down: the caller reads the draft and creates an agent from it, or does not."""
    return await ctx.engine.read(saved.draft, ctx.engine, ctx.workspace, ctx.user_id, ctx.body.kind, ctx.body.id,
                                 ctx.body.lang or _lang(ctx))


# -- an agent from a file -------------------------------------------------------------------------------------
@router.post("/api/w/{ws}/agent-files", role="editor", body=FileIn)
async def file_draft(ctx: Ctx) -> dict[str, Any]:
    """An agent's file as a draft for this person, in the shape of a draft proposed from a sentence. Nothing is
    saved and nothing is switched on. What the draft may read is decided for this person in this workspace and
    not by the file: what only reads or calculates arrives ticked, everything else is named for them to choose."""
    return ctx.engine.studio.from_file(ctx.workspace, ctx.user_id, ctx.role, ctx.body.file, ctx.body.lang or _lang(ctx))


# -- the catalog ----------------------------------------------------------------------------------------------
@router.get("/api/w/{ws}/agent-catalog", role="viewer")
async def list_catalog(ctx: Ctx) -> dict[str, Any]:
    """Everything a person can start from, as it was shipped with this Desk: the five built-in templates and the
    files of the bundled catalog, each with its category, who published it, its version and what it would read.
    Nothing is fetched from anywhere, and reading it writes nothing."""
    return await ctx.engine.read(catalog.listing, ctx.engine, _lang(ctx))


@router.get("/api/w/{ws}/agent-catalog/{name}", role="editor")
async def catalog_draft(ctx: Ctx) -> dict[str, Any]:
    """One entry of the catalog as a draft for this person in this workspace, in the shape of a draft proposed from
    a sentence. Nothing is saved. A file of the catalog is opened as any file from outside is: what arrives ticked
    is decided here, for this person, and not by the file."""
    return await ctx.engine.read(catalog.draft, ctx.engine, ctx.workspace, ctx.user_id,
                                 ctx.request.path_params["name"], _lang(ctx))


# -- a working copy: what a person had in the builder and has not saved ----------------------------------------
@router.get("/api/w/{ws}/agent-working-copies/{slot}", role="editor")
async def working_copy(ctx: Ctx) -> dict[str, Any]:
    """This person's own unsaved draft of a new agent, a new team or a record of theirs. Nobody else's."""
    return await ctx.engine.read(working.read, ctx.engine, ctx.ws_id, ctx.user_id, ctx.request.path_params["slot"])


@router.put("/api/w/{ws}/agent-working-copies/{slot}", role="editor", body=WorkingCopyIn)
async def keep_working_copy(ctx: Ctx) -> dict[str, Any]:
    b: WorkingCopyIn = ctx.body
    return working.keep(ctx.engine, ctx.ws_id, ctx.user_id, ctx.request.path_params["slot"], b.config, b.base_version)


@router.delete("/api/w/{ws}/agent-working-copies/{slot}", role="editor")
async def forget_working_copy(ctx: Ctx) -> None:
    working.forget(ctx.engine, ctx.ws_id, ctx.user_id, ctx.request.path_params["slot"])


# -- what a workspace decides for all of its agents ----------------------------------------------------------
@router.get("/api/w/{ws}/agent-governance", role="viewer")
async def read_governance(ctx: Ctx) -> dict[str, Any]:
    """Whether the workspace's agents are stopped, by whom and why; whether the server's operator has stopped every
    agent; and whether the workspace asks for a second person. Every member reads it."""
    return await ctx.engine.read(governance.view, ctx.engine, ctx.ws_id, ctx.role)


@router.put("/api/w/{ws}/agent-governance", role="admin", body=GovernanceIn)
async def decide_governance(ctx: Ctx) -> dict[str, Any]:
    """An admin decides whether a second person is needed: a version is then switched on only after an admin who is
    not its agent's owner has reviewed it, and an agent's owner does not approve what their own agent asks for."""
    return governance.decide(ctx.engine, ctx.ws_id, ctx.user_id, ctx.role, ctx.body.second_person)


@router.get("/api/w/{ws}/agent-retention", role="admin")
async def look_at_retention(ctx: Ctx) -> dict[str, Any]:
    """How many runs are older than ``?days=`` now, for an admin to read before saving that number. Changes nothing."""
    text = ctx.request.query_params.get("days")
    # what is not a whole number is refused like one that is out of range, and not answered with a count of nothing
    days = None if text is None else _whole(ctx, "days") or 0
    return await ctx.engine.read(governance.would_delete, ctx.engine, ctx.ws_id, ctx.role, days)


@router.put("/api/w/{ws}/agent-retention", role="admin", body=RetentionIn)
async def decide_retention(ctx: Ctx) -> dict[str, Any]:
    """An admin decides for how many days the runs of the workspace's agents are kept. The scheduler deletes the older
    ones, with everything they kept, but for those that have not ended and those a person marked to keep."""
    return governance.keep_runs_for(ctx.engine, ctx.ws_id, ctx.user_id, ctx.role, ctx.body.days)


@router.post("/api/w/{ws}/agent-stop", role="admin", body=StopIn)
async def stop_everything(ctx: Ctx) -> dict[str, Any]:
    """An admin stops every agent of the workspace. Nothing starts, what was waiting is ended, what is in the
    middle of a step goes no further than that step, and nothing that was approved before is carried out."""
    return governance.stop(ctx.engine, ctx.ws_id, ctx.user_id, ctx.role, ctx.body.note)


@router.delete("/api/w/{ws}/agent-stop", role="admin")
async def lift_stop(ctx: Ctx) -> dict[str, Any]:
    """An admin lifts the workspace's stop. Each agent is as it was; nothing that was ended starts again."""
    return governance.lift(ctx.engine, ctx.ws_id, ctx.user_id, ctx.role)


# -- abilities ------------------------------------------------------------------------------------------------
@router.get("/api/w/{ws}/agent-abilities", role="viewer")
async def list_abilities(ctx: Ctx) -> list[dict[str, Any]]:
    """What an agent may be given, with a title in the person's language, and for each one whether this person
    could switch an agent on with it right now."""
    def read() -> list[dict[str, Any]]:
        usable = ctx.engine.studio.live(ctx.workspace, ctx.user_id).abilities
        entries = abilities.catalog(ctx.engine, ctx.ws_id, _lang(ctx), usable)
        # What a team's plan may have the Desk do by itself: an ability that can be a step with no arguments, and
        # the financial data sources that stand on an ability, each with the figures a condition may ask about.
        direct = ctx.engine.studio.teams.direct()
        standing_on: dict[str, list[dict[str, Any]]] = {}
        for source in sources.catalog(_lang(ctx)):
            standing_on.setdefault(source["ability"], []).append({k: v for k, v in source.items() if k != "ability"})
        for entry in entries:
            entry["direct"] = entry["id"] in direct and not (entry["parameters"] or {}).get("required")
            entry["sources"] = standing_on.get(entry["id"], []) if entry["id"] in direct else []
        return entries
    return await ctx.engine.read(read)


@router.put("/api/w/{ws}/agent-abilities/{name}", role="admin", body=EnabledIn)
async def set_ability(ctx: Ctx) -> dict[str, Any]:
    """An admin switches an ability off, or back on, for every agent of the workspace."""
    name = ctx.request.path_params["name"]
    abilities.set_enabled(ctx.engine, ctx.ws_id, ctx.user_id, name, ctx.body.enabled)
    return {"id": name, "enabled": ctx.body.enabled}


@router.get("/api/w/{ws}/agents", role="viewer")
async def list_agents(ctx: Ctx) -> list[dict[str, Any]]:
    return await ctx.engine.read(ctx.engine.studio.agents, ctx.workspace)


@router.post("/api/w/{ws}/agents", role="editor", body=AgentIn)
async def create(ctx: Ctx) -> dict[str, Any]:
    b: AgentIn = ctx.body
    return ctx.engine.studio.create(ctx.workspace, ctx.user_id, ctx.role, b.config, b.note)


@router.get("/api/w/{ws}/agents/{aid}", role="viewer")
async def get(ctx: Ctx) -> dict[str, Any]:
    return await ctx.engine.read(ctx.engine.studio.get, ctx.workspace, _aid(ctx), ctx.user_id, ctx.role)


@router.put("/api/w/{ws}/agents/{aid}", role="editor", body=AgentIn)
async def save(ctx: Ctx) -> dict[str, Any]:
    b: AgentIn = ctx.body
    return ctx.engine.studio.save(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx), b.config, b.note)


@router.delete("/api/w/{ws}/agents/{aid}", role="editor")
async def delete(ctx: Ctx) -> None:
    ctx.engine.studio.delete(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx))


@router.get("/api/w/{ws}/agents/{aid}/compiled", role="viewer")
async def compiled(ctx: Ctx) -> dict[str, Any]:
    return await ctx.engine.read(ctx.engine.studio.compiled, ctx.workspace, _aid(ctx))


@router.get("/api/w/{ws}/agents/{aid}/memory", role="viewer")
async def memory(ctx: Ctx) -> dict[str, Any]:
    """What a run of this agent would be told from the workspace's memory if it started now. It shows what every
    member reads on the Memory page and no personal memory; a memory is corrected, archived or deleted there."""
    return await ctx.engine.read(ctx.engine.studio.memory_view, ctx.ws_id, _aid(ctx))


@router.get("/api/w/{ws}/agents/{aid}/performance", role="viewer")
async def performance(ctx: Ctx) -> dict[str, Any]:
    """How the agent has done over the last 7, 30 or 90 days (``?days=``, 30 when left out), for its owner and the
    workspace's admins. Counted from what the Desk kept; reading it writes nothing."""
    asked = ctx.request.query_params.get("days")
    days = _whole(ctx, "days")
    if asked is not None and days is None:
        days = -1                                   # said, and not a number: refused like a number that is not offered
    return await ctx.engine.read(ctx.engine.studio.performance, ctx.ws_id, _aid(ctx), ctx.user_id, ctx.role, days)


@router.get("/api/w/{ws}/agents/{aid}/permissions", role="viewer")
async def permissions(ctx: Ctx) -> dict[str, Any]:
    """What this agent may do as things stand now: who it works as, each ability with whether it can be used at
    this moment, what it is told, who hears, who decides what it asks for, its limits and what stops it. Worked
    out when asked; nothing of it is kept."""
    return await ctx.engine.read(ctx.engine.studio.permissions, ctx.workspace, _aid(ctx), ctx.user_id, ctx.role, _lang(ctx))


@router.get("/api/w/{ws}/agents/{aid}/history", role="viewer")
async def history(ctx: Ctx) -> dict[str, Any]:
    """What the audit log holds about this agent, newest first, for its owner and the workspace's admins."""
    limit = _whole(ctx, "limit")
    return await ctx.engine.read(lambda: ctx.engine.studio.history(
        ctx.ws_id, _aid(ctx), ctx.user_id, ctx.role, before=_before(ctx), **({"limit": limit} if limit is not None else {})))


@router.get("/api/w/{ws}/agents/{aid}/versions", role="viewer")
async def versions(ctx: Ctx) -> dict[str, Any]:
    limit = _whole(ctx, "limit")
    return ctx.engine.studio.versions(ctx.ws_id, _aid(ctx), before=_whole(ctx, "before"),
                                      **({"limit": limit} if limit is not None else {}))


@router.get("/api/w/{ws}/agents/{aid}/versions/{version}", role="viewer")
async def version(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.version(ctx.ws_id, _aid(ctx), ctx.request.path_params["version"])


@router.post("/api/w/{ws}/agents/{aid}/versions/{version}/restore", role="editor")
async def restore(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.restore(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx),
                                     ctx.request.path_params["version"])


@router.post("/api/w/{ws}/agents/{aid}/versions/{version}/review", role="admin")
async def review_version(ctx: Ctx) -> dict[str, Any]:
    """An admin who is not the agent's owner says they have read this version. Where the workspace asks for a
    second person, a version is switched on only after this."""
    return ctx.engine.studio.review_version(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx),
                                            ctx.request.path_params["version"])


@router.post("/api/w/{ws}/agents/{aid}/duplicate", role="editor", body=DuplicateIn)
async def duplicate(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.duplicate(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx), ctx.body.name)


@router.get("/api/w/{ws}/agents/{aid}/export", role="editor")
async def export(ctx: Ctx) -> dict[str, Any]:
    """The newest version of an agent as a file to take to another Desk: data only, with nothing of this
    workspace, its people or the agent's history in it. The answer also says what of the agent the file does not
    carry."""
    return ctx.engine.studio.export(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx))


@router.post("/api/w/{ws}/agents/{aid}/activate", role="editor")
async def activate(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.activate(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx))


@router.post("/api/w/{ws}/agents/{aid}/pause", role="editor")
async def pause(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.pause(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx))


@router.post("/api/w/{ws}/agents/{aid}/resume", role="editor")
async def resume(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.resume(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx))


@router.post("/api/w/{ws}/agents/{aid}/archive", role="editor")
async def archive(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.archive(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx))


@router.post("/api/w/{ws}/agents/{aid}/unarchive", role="editor")
async def unarchive(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.unarchive(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx))


# -- runs --------------------------------------------------------------------------------------------------
@router.post("/api/w/{ws}/agents/{aid}/run", role="editor")
async def run_now(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.run_now(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx))


@router.get("/api/w/{ws}/agents/{aid}/runs", role="viewer")
async def runs(ctx: Ctx) -> dict[str, Any]:
    limit = _whole(ctx, "limit")
    return ctx.engine.studio.runs(ctx.ws_id, _aid(ctx), ctx.user_id, ctx.role, before=_before(ctx),
                                  **({"limit": limit} if limit is not None else {}))


@router.get("/api/w/{ws}/agents/{aid}/runs/{rid}", role="viewer")
async def run(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.run(ctx.ws_id, _aid(ctx), ctx.request.path_params["rid"], ctx.user_id, ctx.role)


@router.get("/api/w/{ws}/agents/{aid}/runs/{rid}/activity", role="viewer")
async def run_activity(ctx: Ctx) -> dict[str, Any]:
    """What one run did, in the order it happened. Its owner and admins read all of it; any other member reads that
    it started and how it ended."""
    return await ctx.engine.read(ctx.engine.studio.run_activity, ctx.ws_id, _aid(ctx), ctx.request.path_params["rid"],
                                 ctx.user_id, ctx.role, _lang(ctx))


@router.post("/api/w/{ws}/agents/{aid}/runs/{rid}/stop", role="editor")
async def stop_run(ctx: Ctx) -> dict[str, Any]:
    """The owner or an admin stops a run that is under way, or a try that is waiting for its time."""
    return ctx.engine.studio.stop_run(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx), ctx.request.path_params["rid"])


@router.post("/api/w/{ws}/agents/{aid}/runs/{rid}/keep", role="editor")
async def keep_run(ctx: Ctx) -> dict[str, Any]:
    """The owner or an admin marks a run to keep: it is not deleted, however old it gets."""
    return ctx.engine.studio.keep_run(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx), ctx.request.path_params["rid"], True)


@router.delete("/api/w/{ws}/agents/{aid}/runs/{rid}/keep", role="editor")
async def let_run_go(ctx: Ctx) -> dict[str, Any]:
    """The mark is taken away: the run is deleted at its age like any other."""
    return ctx.engine.studio.keep_run(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx), ctx.request.path_params["rid"], False)


# -- tests -------------------------------------------------------------------------------------------------
@router.post("/api/w/{ws}/agents/{aid}/tests", role="editor", body=TestIn)
async def start_test(ctx: Ctx) -> dict[str, Any]:
    """The owner tries the newest version on the sample company or on a copy of the workspace's own datasets.
    Nothing is sent, created or changed, and nobody is told."""
    b: TestIn = ctx.body
    return await ctx.engine.studio.test(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx), data=b.data, days=b.days,
                                        first=b.first, last=b.last)


@router.get("/api/w/{ws}/agents/{aid}/tests", role="viewer")
async def tests(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.tests(ctx.ws_id, _aid(ctx), ctx.user_id, ctx.role)


@router.get("/api/w/{ws}/agents/{aid}/estimate", role="viewer")
async def estimate(ctx: Ctx) -> dict[str, Any]:
    """What a month of the newest version would cost and how long a run takes, worked out from its tests."""
    return await ctx.engine.read(ctx.engine.studio.estimate, ctx.workspace, _aid(ctx), ctx.user_id, ctx.role)


@router.post("/api/w/{ws}/agents/{aid}/tests/{rid}/stop", role="editor")
async def stop_test(ctx: Ctx) -> dict[str, Any]:
    """The owner or an admin stops a test that is under way. The copy it was reading is thrown away."""
    return ctx.engine.studio.stop_test(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx), ctx.request.path_params["rid"])


@router.get("/api/w/{ws}/agents/{aid}/tests/{rid}", role="viewer")
async def test_report(ctx: Ctx) -> dict[str, Any]:
    """What a test did: what it could read, what it read, what it would have done, and what it cannot tell."""
    return await ctx.engine.read(ctx.engine.studio.test_report, ctx.ws_id, _aid(ctx), ctx.request.path_params["rid"],
                                 ctx.user_id, ctx.role, _lang(ctx))



# -- approvals agents asked for, and what agents did ---------------------------------------------------------
# An agent's approval is decided through the workspace's one route, POST /api/w/{ws}/approvals/{id}/decide. These
# routes are what the Studio's own pages read, and the two things only an agent's approval has.
@router.get("/api/w/{ws}/agent-section", role="viewer")
async def section(ctx: Ctx) -> dict[str, Any]:
    """Which of the section's tabs have something to show, and how many approvals wait for this person."""
    return ctx.engine.studio.section(ctx.ws_id, ctx.user_id, ctx.role)


@router.get("/api/w/{ws}/agent-approvals", role="viewer")
async def agent_approvals(ctx: Ctx) -> dict[str, Any]:
    status = ctx.request.query_params.get("status") or "waiting"
    limit = _whole(ctx, "limit")
    return ctx.engine.studio.approvals(ctx.workspace, ctx.user_id, ctx.role, _lang(ctx),
                                       status=status if status in ("waiting", "decided", "all") else "waiting",
                                       before=_before(ctx), **({"limit": limit} if limit is not None else {}))


@router.get("/api/w/{ws}/agent-approvals/{approval}", role="viewer")
async def agent_approval(ctx: Ctx) -> dict[str, Any]:
    """One approval an agent asked for. Those who decide it read what it says, who it would reach, what it was
    worked out from and what the agent did to get there; any other member reads that it waits."""
    return await ctx.engine.read(ctx.engine.studio.approval, ctx.workspace, ctx.request.path_params["approval"],
                                 ctx.user_id, ctx.role, _lang(ctx))


@router.post("/api/w/{ws}/agent-approvals/{approval}/changes", role="editor", body=WordsIn)
async def ask_changes(ctx: Ctx) -> dict[str, Any]:
    """The agent's owner or an admin asks for changes: nothing is done, and the agent is told their words."""
    return await ctx.engine.studio.ask_changes(ctx.workspace, ctx.request.path_params["approval"], ctx.user_id, ctx.role,
                                               ctx.body.text)


@router.post("/api/w/{ws}/agent-approvals/{approval}/comments", role="editor", body=WordsIn)
async def comment(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.comment(ctx.workspace, ctx.request.path_params["approval"], ctx.user_id, ctx.role,
                                     ctx.body.text)


@router.get("/api/w/{ws}/agent-activity", role="viewer")
async def agent_activity(ctx: Ctx) -> dict[str, Any]:
    """What the workspace's agents did and what was done to them, newest first. No words of a run or an approval."""
    limit = _whole(ctx, "limit")
    return await ctx.engine.read(_feed, ctx.engine, ctx.ws_id, _lang(ctx), _before(ctx), limit)


def _feed(engine: Any, ws_id: str, lang: str | None, before: float | None, limit: int | None) -> dict[str, Any]:
    return engine.studio.activity(ws_id, lang, before=before, **({"limit": limit} if limit is not None else {}))
