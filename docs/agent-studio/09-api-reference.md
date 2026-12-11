# Agent Studio: API reference

**What this file is.** The routes Agent Studio adds to the engine, as they stand after step S4. Each later step adds
its routes here in the pull request that builds them. What a configuration may hold, the states and who may do what
are in `07-agent-configuration-schema.md`.

All routes are under `/api/w/{ws}/`, behind the engine's own sign-in, its check of the request's origin for a
signed-in browser, and the membership of the caller in `{ws}`. An agent of another workspace is `404` under every
one of them, and each is part of `tests/test_tenant_isolation.py`. Answers are JSON. An error is
`{"error": code, "message": text, "details": [...]}`; the message is English and the code is what an interface
translates from.

## Routes

| Method and path | Least role | Also needed | Body | Answer |
|---|---|---|---|---|
| `GET agents` | viewer | | | A list of summaries, by name |
| `POST agents` | editor | | `{"config": {...}, "note": "…"}` | The agent. The caller is its owner |
| `GET agents/{id}` | viewer | | | The agent |
| `PUT agents/{id}` | editor | owner | `{"config": {...}, "note": "…"}` | The agent. A new version, unless nothing changed |
| `DELETE agents/{id}` | editor | owner or admin | | `204` |
| `GET agents/{id}/versions` | viewer | | | `{"versions", "total", "next_before"}`: the history, newest first, without the configurations |
| `GET agents/{id}/versions/{n}` | viewer | | | One version with its configuration |
| `POST agents/{id}/versions/{n}/restore` | editor | owner | | The agent. A new version equal to version `n` |
| `POST agents/{id}/duplicate` | editor | | `{"name": "…"}` or `{}` | A new agent owned by the caller, a draft at version 1 |
| `POST agents/{id}/activate` | editor | owner | | The agent, switched on with its newest version |
| `POST agents/{id}/pause` | editor | owner or admin | | The agent |
| `POST agents/{id}/resume` | editor | owner | | The agent |
| `POST agents/{id}/archive` | editor | owner or admin | | The agent |
| `POST agents/{id}/unarchive` | editor | owner | | The agent, a draft again |
| `GET agents/{id}/compiled` | viewer | | | `{"version", "definition", "problems"}`: the workflow definition the newest version compiles to |
| `POST agents/{id}/run` | editor | owner; the agent is switched on | | `{"run_id"}` |
| `GET agents/{id}/runs` | viewer | | | `{"runs", "next_before"}`: newest first; `?limit=` (1 to 100, 30 when left out) and `?before=` |
| `GET agents/{id}/runs/{run}` | viewer | | | The run: its status, the version it ran and its steps one by one. What each step produced, the error text, the log and the definition come only for the owner, an admin, or somebody the result was delivered to; anybody else gets `result_hidden: true` and none of those (`08-workflow-engine.md`) |
| `POST agent-drafts` | editor | | `{"sentence": "…", "lang": "ar"}` | A draft proposed from the sentence, with the questions it leaves open. Nothing is saved |
| `GET agent-templates` | viewer | | | The five templates, in `?lang=` or the caller's language |
| `GET agent-templates/{id}` | editor | | | One template as a draft for the caller in this workspace, with the questions it leaves open. Nothing is saved |
| `GET agent-abilities` | viewer | | | Every ability, by group, with a title in `?lang=` or the caller's language |
| `PUT agent-abilities/{id}` | admin | | `{"enabled": true}` or `false` | `{"id", "enabled"}` |

`note` is optional. A body may hold nothing but the fields shown; anything else is refused with `422`.

The history is read a page at a time: `?limit=` (1 to 100, 50 when left out) and `?before=`, the version number the
previous page ended on, which the answer gives as `next_before` while there is more. `total` is the number of
versions.

A copy made without a `name` is called after its source with ` (copy)` added. An interface passes the name in the
person's own language.

## An agent

```json
{
  "id": "ag_5f0c2a9d41b84e7c9a10",
  "name": "Overdue invoices",
  "description": "Reviews what customers owe.",
  "state": "active",
  "owner": {"id": "u_3b1d…", "name": "Editor"},
  "current_version": 3,
  "active_version": 2,
  "pending_changes": true,
  "schedule": {"type": "schedule", "cron": "0 8 * * 1-5", "timezone": "Asia/Riyadh"},
  "next_run_at": 1797051600.0,
  "last_run": {"id": "wfr_81c0…", "status": "done", "started_at": 1796965200.3, "finished_at": 1796965241.9},
  "problems_count": 0,
  "created_at": 1797011421.48,
  "updated_at": 1797015000.02,
  "config": {"schema_version": 1, "name": "Overdue invoices", "…": "…"},
  "problems": [],
  "can": {"edit": true, "activate": true, "pause": true, "resume": false, "archive": true, "unarchive": false,
          "delete": true, "duplicate": true, "run": true}
}
```

The example is invented. A summary in the list has the fields down to `updated_at`. `state` is `draft`, `ready`,
`active`, `paused` or `archived`. `pending_changes` is true when the agent is on or paused and a newer version than
the one switched on has been saved. `next_run_at` is when the timetable next starts the agent, and is empty for an
agent that is not switched on or has no timetable. `last_run` is the newest real run, or empty. `problems_count` is
how many things stand between the newest version and being switched on; the list itself, `problems`, comes with one
agent and not with the list of them. `config` is the newest version. `can` says what this caller may do now, so an
interface need not repeat the rules; the server decides again on every request.

Each problem is `{"field", "code", "message"}`, with `name` when it is about one ability or one skill. The codes are
`unreadable`, `owner_cannot_act`, `no_work`, `no_abilities`, `unknown_ability`, `role_too_low`, `ability_off`,
`sealed`, `not_available` and `skill_off` (`PROBLEM_CODES` in `desk_engine/studio/service.py`). The interface has a
sentence for each in its four languages, and `tests/test_agent_studio_interface.py` fails when a code has none.

## A proposed draft

```json
{"config": {"schema_version": 1, "name": "Overdue invoices", "…": "…"},
 "questions": [{"code": "check_abilities", "step": 2, "names": ["ageing_report"]},
               {"code": "abilities_to_choose", "step": 2, "names": ["message_colleague"]},
               {"code": "check_timetable", "step": 3},
               {"code": "not_taken", "step": 0, "names": ["owner_id", "state"], "count": 2}],
 "ignored": ["owner_id", "state"], "source": "model", "why_rules": null}
```

`config` is a whole configuration, ready for `POST agents`. `questions` are what the person should decide, each
with the step of the builder that answers it (0 to 3); the codes are `check_abilities`, `choose_abilities`,
`abilities_to_choose`, `abilities_not_usable`, `abilities_not_yet`, `check_timetable`, `no_timetable`,
`result_for_others` and `not_taken`. `source` is `model` or `rules`, and `why_rules` says why the rules filled in
the form: `no_model`, `no_api_key`, `sealed`, `model_failed` or `unreadable_reply`. What is taken from a sentence
and from a reply is in `07-agent-configuration-schema.md`.

A draft opened from a template has the same shape, with `"source": "template"`, the template's id in `template`,
an empty `ignored` and no `why_rules`. `abilities_not_yet` is its question alone: abilities that are ticked and
have nothing to work on in this workspace yet.

## A template

```json
{"id": "cash_flow", "name": "Cash flow watch", "description": "Reports the money in the bank, …",
 "responsibilities": ["Report the bank balance at the end of the month …", "…"],
 "abilities": [{"id": "cash_runway", "title": "Read how long the cash lasts"}, {"id": "…", "title": "…"}],
 "asks_first": [], "schedule": {"type": "schedule", "cron": "30 7 * * 1", "timezone": null}}
```

`abilities` are the ones the template needs and the ones it uses where they exist, with the catalog's titles in the
language asked for. `asks_first` are abilities that create, change or send, which a draft never ticks. The ids are
`accounts_receivable`, `duplicate_payments`, `cash_flow`, `expense_review` and `month_end_close`; an id that is not
one of them answers `404`.

## An ability

```json
{"id": "ageing_report", "title": "Read what customers owe and what is owed to suppliers, by age",
 "group": "finance", "group_title": "Ledger and calculations", "description": "…the tool's own description…",
 "kind": "read", "needs_approval": false, "sends_out": false, "min_role": "viewer", "timeout_seconds": 300,
 "parameters": {"type": "object", "…": "…"}, "enabled": true, "state": "not_available"}
```

`kind` is `calculate`, `read`, `read_outside`, `create` or `write` (`05-permissions-and-governance.md`). `enabled`
is the admin's switch for the workspace. `state` is empty when the caller could switch an agent on with the ability
right now, and otherwise why not: `role_too_low`, `ability_off`, `sealed` or `not_available`.

## A version

```json
{"version": 2, "note": "raised the limit to 45 days", "restored_from": null,
 "created_by": {"id": "u_3b1d…", "name": "Editor"}, "created_at": 1797012000.5,
 "activated_at": 1797012100.1, "activated_by": "u_3b1d…", "current": false, "active": true,
 "config": {"schema_version": 1, "…": "…"}}
```

`current` marks the newest version. `active` marks the one that is switched on or paused. `activated_at` is the
first time the version was switched on and is empty for a version that never was.

## Errors

| Status | Code | When |
|---|---|---|
| 401 | `unauthorized` | Not signed in |
| 403 | `forbidden` | The caller's role is below the route's |
| 403 | `not_agent_owner` | The agent belongs to somebody else, and the caller is not an admin where an admin would do |
| 403 | `bad_origin` | A signed-in browser's write did not come from the Desk's own address |
| 404 | `not_found` | The workspace, the agent or the version is not there for this caller |
| 409 | `agent_archived` | The agent is in the archive and was asked to change, be switched on or be archived again |
| 409 | `agent_not_active`, `agent_not_paused`, `agent_not_archived` | The move does not start from the state the agent is in |
| 409 | `agent_changed` | The agent was saved or moved while this request was switching it on |
| 409 | `agent_not_active` | Also: a run was asked of an agent that is not switched on |
| 409 | `agent_deleted` | A run was to start for an agent that no longer exists |
| 422 | `invalid` | The body does not fit: an unknown field, a value out of its limits, a placeholder, something that looks like a secret. `details` names each field |
| 422 | `agent_unknown_names` | An ability or a skill that does not exist here. `details` names each one |
| 422 | `agent_incomplete` | `activate` or `resume` while something is missing. `details` is the list of problems |
| 422 | `agent_unreadable` | The stored version cannot be read by this version of the Desk |
| 422 | `agent_not_compilable` | The workflow engine's validator refused what the version compiles to |

Every `403` is written to the audit log as `access.denied` by the router.
