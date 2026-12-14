# Agent Studio over the embedded gateway: version 1

A partner's server reads the agents of a workspace that an admin named for its integration, and may try them on the
sample company. It never runs one. This is the whole of the Studio's API for an outside application; the Desk's own
routes (`docs/agent-studio/09-api-reference.md`) are for its members, and an integration key is not accepted there.

The code is `engine/desk_engine/embedded/studio.py`. Its tests are `engine/tests/test_embedded_studio.py`, and the
first of them is the plan's line for this step: an API consumer cannot go from reading to running.

## Who calls it, and with what

A partner's **server**, with the integration's key, as `Authorization: Bearer odk_…`. A page's session token is
refused here (401): an agent's configuration and its runs are not for a web page, and the key is never put in one
(guide 09). There is no preflight for these routes and no browser SDK for them; `sdk/embedded-agent` is for pages
and does not call them.

Everything the gateway checks for any request is checked here too: the key, the integration's status, its
workspace and its service user, a sealed workspace (refused, `egress_blocked`), and the limits of requests a
minute: 60 from one address (`UNAUTH_RATE_PER_MINUTE`) and 60 for one key (`SESSIONS_RATE_PER_MINUTE`), each shared
with the gateway's other routes that take them.

## What an admin decides

An integration names at least one allowed origin, as every integration does, although these routes do not use
it. It is made and changed by an admin with a fresh session (`POST` and `PATCH
/api/w/{ws}/embedded/integrations`). Two more things decide what it reaches in the Studio:

- **its capabilities**: `studio_read` and `studio_test`, beside the three of the embedded agents. Neither is a way
  to run an agent, and no capability to run one exists or can be granted: a name the gateway does not know is
  refused (`bad_capability`).
- **`studio_agents`**: the ids of the agents it may see, at most 50, each an agent of the integration's own
  workspace (`bad_studio_agents` otherwise). None until an admin names them. An agent taken off the list, or
  deleted, is not found from the next request on.

The integration acts as its **service user**, a viewer of the workspace that cannot sign in and stays a viewer. The
Studio decides what that viewer may read, as for any viewer.

## The routes

| Route | Needs | What it does |
|---|---|---|
| `GET /api/embedded/v1/studio/agents` | `studio_read` | The agents named for the integration, as the Studio lists them for a viewer |
| `GET /api/embedded/v1/studio/agents/{agent_id}` | `studio_read` | One agent as a viewer reads it: its configuration, its versions and its state |
| `GET /api/embedded/v1/studio/agents/{agent_id}/runs` | `studio_read` | Its runs, as a viewer reads them |
| `GET /api/embedded/v1/studio/agents/{agent_id}/runs/{run_id}` | `studio_read` | One run and how it stands. Its result and what the check of its figures found are given where a viewer is given them, and not otherwise |
| `POST /api/embedded/v1/studio/agents/{agent_id}/runs` | none can | Refused, every time: `403 studio_run_from_outside`, written to the audit log. A run is started in the Desk by a person who may run the agent |
| `POST /api/embedded/v1/studio/agents/{agent_id}/tests` | `studio_test` | A test of the newest version on the sample company. No body: a test from outside is on the sample company and nothing else (`studio_test_body` for any body). `202 {"run_id": …}` |
| `GET /api/embedded/v1/studio/agents/{agent_id}/tests/{test_id}` | `studio_test` | The report of a test the integration started, and of no other (404). `?lang=` one of `en`, `ar`, `es`, `fr` |
| `POST /api/embedded/v1/studio/agents/{agent_id}/tests/{test_id}/stop` | `studio_test` | Stops a test the integration started, and no other |
| `POST /api/embedded/v1/studio/files/check` | `studio_read` | `{"file": …}`: what the Desk's reader says of an agent's file (`sdk/agent-studio`): `{"ok": true, "languages": […]}` or `{"ok": false, "error": …, "details": […]}`. Saves nothing |
| `POST /api/embedded/v1/studio/files/draft` | `studio_read` | `{"file": …, "lang": …}`: the draft the file would make, as for a viewer: what arrives ticked and what is left to decide. `"saved": false`; no agent is made. A person brings the file into the Desk to make one |

Every answer carries `x-ofintech-api: studio/1`. An agent not named for the integration is answered as one that is
not there (404), so the integration is told nothing of agents it was not given.

## A test from outside

It is the Studio's own test (`docs/agent-studio/12-user-guide.md`, "Testing an agent"), started by the service user,
with one difference: it is on the sample company and never on a copy of the workspace's own data. Everything else
is the same: nothing is sent, created or changed; a stop of the workspace's agents or the server's refuses it
(`409 agents_stopped`); one test of an agent at a time, and no more on the Desk than it allows. A test asks a
model, so it counts against the integration's limits as a run of an embedded agent does: its runs a minute
(`429 rate_limited`) and its runs a day, of which each test from outside is one (`403 entitlement_exceeded`). The
model's tokens of a test are counted with the workspace's usage, not in the integration's own usage. The agent's owner and
the workspace's admins read it among the agent's tests. The integration reads its own tests and no others.

## What is written down

`embedded.studio.read`, `.check`, `.draft`, `.test` and `.test.stop`, with the integration and, where there is one,
the agent; a file is named by the first 16 characters of its fingerprint and none of its words. Every refusal is an
`embedded.denied` entry with its reason: `capability_missing`, `studio_agent_not_named`, `studio_run_from_outside`,
and those of the gateway.

## Not built

A way to run an agent from outside; a way to save an agent or change one; a test on the workspace's own data from
outside; approvals from outside. Each would move a decision the Desk keeps for a person to an application, and none
is planned.
