"""Agent Studio over the embedded gateway: version 1 of the API a partner's server calls with its integration key.

What an outside application may do is decided here and in no other place, and it is small on purpose:

- ``studio_read``: list the agents an admin named for the integration; read one's configuration, its runs and a run,
  each as a viewer of the workspace reads them (the integration's service user is a viewer, and stays one); check an
  agent's file and see the draft it would make, saving nothing.
- ``studio_test``: try an agent an admin named for the integration on the sample company, follow that test, read
  its report and stop it. Never on a copy of the workspace's own data, and never another's test.

There is no capability to run an agent, and none can be granted: a run is started in the Desk by a person. The
request for one is answered, every time, with a refusal that says so (``studio_run_from_outside``). The Studio's
service decides everything else as it does for a person: what a viewer may read, whether a stop holds, what a test
may use and how it ends. The gateway only narrows: an agent not named for the integration is not found, and a
capability it does not hold is refused and written to the audit log.

These routes take the integration key, never a page's session token: a key is kept on a server, and an agent's
configuration and its runs are not for a web page of a partner.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from ..db import loads
from ..errors import AppError, Forbidden, Invalid, NotFound
from ..studio import portable
from ..web import parse_body
from .model import DEFAULT_LIMITS

if TYPE_CHECKING:
    from ..app import Engine

VERSION = 1
PREFIX = f"/api/embedded/v{VERSION}/studio"
READ = "studio_read"
TEST = "studio_test"
ROLE = "viewer"                 # what the service user is, in the Studio's own checks
LANGS = ("en", "ar", "es", "fr")


class Caller:
    """An integration's backend, as the Studio sees it: a viewer of one workspace, with the agents an admin named."""

    def __init__(self, integration: dict[str, Any], workspace: dict[str, Any], user: dict[str, Any]) -> None:
        self.integration = integration
        self.workspace = workspace
        self.user_id: str = user["id"]
        self.capabilities = set(loads(integration["capabilities"], []))
        self.agents = set(loads(integration.get("studio_agents"), []))


def _caller(request: Request, engine: Engine, capability: str, *, agent_id: str | None = None) -> Caller:
    auth = engine.embedded.auth
    integration = auth.integration_from_key(request)
    workspace, user = auth.bound(request, integration)
    caller = Caller(integration, workspace, user)
    if capability not in caller.capabilities:
        auth.denied(request, "capability_missing", integration=integration, extra={"capability": capability})
        raise Forbidden(f"This integration does not have the {capability} capability.", code="capability_missing")
    if agent_id is not None and agent_id not in caller.agents:
        # the same answer as for an agent that is not there: what an integration was not given, it is not told of
        auth.denied(request, "studio_agent_not_named", integration=integration, extra={"agent": agent_id[:40]})
        raise NotFound("Agent not found.", code="agent_not_found")
    return caller


def _audit(engine: Engine, caller: Caller, action: str, target: str | None, detail: dict[str, Any]) -> None:
    engine.audit(caller.workspace["id"], caller.user_id, "embedded.studio." + action, target,
                 {"integration_id": caller.integration["id"], **detail}, resource_type="embedded", decision="allowed",
                 result="ok")


def _lang(request: Request) -> str | None:
    lang = request.query_params.get("lang")
    return lang if lang in LANGS else None


def _ok(body: Any, status: int = 200) -> JSONResponse:
    return JSONResponse(body, status_code=status, headers={"x-ofintech-api": f"studio/{VERSION}"})


# -- reading -----------------------------------------------------------------------------------------------------------
async def list_agents(request: Request, engine: Engine) -> Response:
    caller = _caller(request, engine, READ)
    rows = await engine.read(engine.studio.agents, caller.workspace)
    return _ok({"agents": [row for row in rows if row.get("id") in caller.agents], "version": VERSION})


async def get_agent(request: Request, engine: Engine) -> Response:
    aid = request.path_params["agent_id"]
    caller = _caller(request, engine, READ, agent_id=aid)
    agent = await engine.read(engine.studio.get, caller.workspace, aid, caller.user_id, ROLE)
    _audit(engine, caller, "read", aid, {"what": "agent"})
    return _ok(agent)


async def list_runs(request: Request, engine: Engine) -> Response:
    aid = request.path_params["agent_id"]
    caller = _caller(request, engine, READ, agent_id=aid)
    runs = engine.studio.runs(caller.workspace["id"], aid, caller.user_id, ROLE)
    _audit(engine, caller, "read", aid, {"what": "runs"})
    return _ok(runs)


async def get_run(request: Request, engine: Engine) -> Response:
    aid, rid = request.path_params["agent_id"], request.path_params["run_id"]
    caller = _caller(request, engine, READ, agent_id=aid)
    run = engine.studio.run(caller.workspace["id"], aid, rid, caller.user_id, ROLE)
    _audit(engine, caller, "read", aid, {"what": "run", "run_id": rid})
    return _ok(run)


class FileIn(BaseModel):
    file: Any = Field(...)
    lang: str | None = Field(default=None, pattern=r"^(en|ar|es|fr)$")


def _file(raw: Any) -> Any:
    try:
        size = len(json.dumps(raw, ensure_ascii=False))
    except (RecursionError, TypeError, ValueError):
        return None
    return raw if size <= portable.FILE_CHARS * 2 else None


async def check_file(request: Request, engine: Engine) -> Response:
    """What the Desk's reader says of an agent's file: that it would read it, or why not. Saves nothing."""
    caller = _caller(request, engine, READ)
    body: FileIn = await parse_body(request, FileIn)
    document = _file(body.file)
    if document is None:
        raise Invalid(f"An agent's file is at most {portable.FILE_CHARS:,} characters, and this one is larger.",
                      code="agent_file_large")
    try:
        portable.checked(document)
    except Invalid as exc:
        return _ok({"ok": False, "error": exc.code, "message": exc.message, "details": exc.details or []})
    _audit(engine, caller, "check", None, {"fingerprint": portable.digest(document)[:16]})
    return _ok({"ok": True, "languages": portable.languages(document)})


async def draft(request: Request, engine: Engine) -> Response:
    """The draft an agent's file would make for this integration, as for a viewer: nothing is saved, nothing is
    switched on, and no agent is made. A person brings the file into the Desk to make one."""
    caller = _caller(request, engine, READ)
    body: FileIn = await parse_body(request, FileIn)
    document = _file(body.file)
    if document is None:
        raise Invalid(f"An agent's file is at most {portable.FILE_CHARS:,} characters, and this one is larger.",
                      code="agent_file_large")
    out = await engine.read(portable.draft, engine, caller.workspace, caller.user_id, document, body.lang)
    _audit(engine, caller, "draft", None, {"fingerprint": portable.digest(document)[:16]})
    return _ok(out | {"saved": False})


# -- running: never from outside ---------------------------------------------------------------------------------------
async def run_refused(request: Request, engine: Engine) -> Response:
    aid = request.path_params["agent_id"]
    caller = _caller(request, engine, READ, agent_id=aid)
    engine.embedded.auth.denied(request, "studio_run_from_outside", integration=caller.integration, extra={"agent": aid})
    raise Forbidden("An agent is run in the Desk, by a person who may run it. An integration reads agents and tests "
                    "them on the sample company; it does not run them.", code="studio_run_from_outside")


# -- a test on the sample company --------------------------------------------------------------------------------------
async def start_test(request: Request, engine: Engine) -> Response:
    aid = request.path_params["agent_id"]
    caller = _caller(request, engine, TEST, agent_id=aid)
    raw = await request.body()
    if raw.strip() not in (b"", b"{}"):
        # a test from outside is on the sample company and nothing else, so there is nothing to choose
        raise Invalid("A test from an integration is on the sample company, and takes no body.", code="studio_test_body")
    _within_limits(request, engine, caller)
    started = await engine.studio.test_for_integration(caller.workspace, caller.user_id, aid)
    _audit(engine, caller, "test", aid, {"run_id": started["run_id"], "data": "sample"})
    return _ok(started, status=202)


def _within_limits(request: Request, engine: Engine, caller: Caller) -> None:
    """A test asks a model, so it counts against the integration's limits as a run of an embedded agent does: the
    runs a minute, and the runs a day (a test from outside is one of them)."""
    limits = {**DEFAULT_LIMITS, **loads(caller.integration["limits"], {})}
    iid = caller.integration["id"]
    if engine.embedded.auth.limiter.limited(f"runs:int:{iid}", int(limits["runs_per_minute"])):
        raise AppError("Too many runs for this integration; slow down.", code="rate_limited", status=429)
    since = engine.embedded.metering.day_start()
    used = engine.embedded.metering.today(iid)["runs"] + int(engine.db.scalar(
        "SELECT COUNT(*) FROM workflow_runs WHERE workspace_id = ? AND started_by = ? AND started_at >= ?",
        (caller.workspace["id"], caller.user_id, since)) or 0)
    if used >= int(limits["runs_per_day"]):
        engine.embedded.auth.denied(request, "entitlement_exceeded", integration=caller.integration,
                                    extra={"limit": limits["runs_per_day"], "used": used})
        raise Forbidden("The integration reached its daily run limit.", code="entitlement_exceeded")


async def get_test(request: Request, engine: Engine) -> Response:
    aid, rid = request.path_params["agent_id"], request.path_params["test_id"]
    caller = _caller(request, engine, TEST, agent_id=aid)
    report = await engine.read(lambda: engine.studio.test_report(caller.workspace["id"], aid, rid, caller.user_id, ROLE,
                                                                 _lang(request), own=True))
    return _ok(report)


async def stop_test(request: Request, engine: Engine) -> Response:
    aid, rid = request.path_params["agent_id"], request.path_params["test_id"]
    caller = _caller(request, engine, TEST, agent_id=aid)
    out = engine.studio.stop_integration_test(caller.workspace, caller.user_id, aid, rid)
    _audit(engine, caller, "test.stop", aid, {"run_id": rid})
    return _ok(out)


ROUTES: list[tuple[str, str, Any]] = [
    ("GET", "/agents", list_agents),
    ("GET", "/agents/{agent_id}", get_agent),
    ("GET", "/agents/{agent_id}/runs", list_runs),
    ("GET", "/agents/{agent_id}/runs/{run_id}", get_run),
    ("POST", "/agents/{agent_id}/runs", run_refused),
    ("POST", "/agents/{agent_id}/tests", start_test),
    ("GET", "/agents/{agent_id}/tests/{test_id}", get_test),
    ("POST", "/agents/{agent_id}/tests/{test_id}/stop", stop_test),
    ("POST", "/files/check", check_file),
    ("POST", "/files/draft", draft),
]
# What each route asks of an integration, for the reference and its test: None is a request that is always refused.
NEEDS: dict[str, str | None] = {
    "list_agents": READ, "get_agent": READ, "list_runs": READ, "get_run": READ, "check_file": READ, "draft": READ,
    "run_refused": None, "start_test": TEST, "get_test": TEST, "stop_test": TEST,
}
