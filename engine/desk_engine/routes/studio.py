"""Agent Studio: agents, their versions, their runs, and the abilities an agent may be given.

Reading needs membership, as it does for workflows. Every route that changes something needs the editor role, and
the service then asks whose agent it is: see ``desk_engine.studio.service`` for who may do what.

A request carries a configuration and, when one is saved, a note. It has no field for an id, a workspace, an
owner, a state or a version number: those are the server's, and a body that names one is refused as a whole.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..studio import abilities
from ..studio.config import NAME_CHARS, AgentConfig, words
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


class DuplicateIn(_Strict):
    name: str | None = Field(default=None, max_length=NAME_CHARS * 4)   # checked as a name by the configuration


class EnabledIn(_Strict):
    enabled: bool


def _aid(ctx: Ctx) -> str:
    return ctx.request.path_params["aid"]


def _whole(ctx: Ctx, name: str) -> int | None:
    """A whole number from the query string, or nothing when it is absent or is not one."""
    text = ctx.request.query_params.get(name) or ""
    return int(text) if text.isascii() and text.isdigit() and len(text) <= 9 else None


def _lang(ctx: Ctx) -> str | None:
    return ctx.request.query_params.get("lang") or (ctx.user or {}).get("language")


# -- abilities ------------------------------------------------------------------------------------------------
@router.get("/api/w/{ws}/agent-abilities", role="viewer")
async def list_abilities(ctx: Ctx) -> list[dict[str, Any]]:
    """What an agent may be given, with a title in the person's language, and for each one whether this person
    could switch an agent on with it right now."""
    def read() -> list[dict[str, Any]]:
        usable = ctx.engine.studio.live(ctx.workspace, ctx.user_id).abilities
        return abilities.catalog(ctx.engine, ctx.ws_id, _lang(ctx), usable)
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


@router.post("/api/w/{ws}/agents/{aid}/duplicate", role="editor", body=DuplicateIn)
async def duplicate(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.duplicate(ctx.workspace, ctx.user_id, ctx.role, _aid(ctx), ctx.body.name)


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
    raw = ctx.request.query_params.get("before") or ""
    try:
        before = float(raw) if raw else None
    except ValueError:
        before = None
    limit = _whole(ctx, "limit")
    return ctx.engine.studio.runs(ctx.ws_id, _aid(ctx), before=before, **({"limit": limit} if limit is not None else {}))


@router.get("/api/w/{ws}/agents/{aid}/runs/{rid}", role="viewer")
async def run(ctx: Ctx) -> dict[str, Any]:
    return ctx.engine.studio.run(ctx.ws_id, _aid(ctx), ctx.request.path_params["rid"])
