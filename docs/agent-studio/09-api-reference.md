# Agent Studio: API reference

**What this file is.** The routes Agent Studio adds to the engine, as they stand after step E3. Each later step adds
its routes here in the pull request that builds them. What a configuration may hold, the states and who may do what
are in `07-agent-configuration-schema.md`.

All routes are under `/api/w/{ws}/`, behind the engine's own sign-in, its check of the request's origin for a
signed-in browser, and the membership of the caller in `{ws}`. An agent of another workspace is `404` under every
one of them, and each is part of `tests/test_tenant_isolation.py`. The table below is held to the engine by
`tests/test_agent_studio_isolation.py`: every route is asked by a viewer, by another editor, by the agent's owner
and by an admin, and is answered as its row says; a route with no row, and a row with no route, fail that test. Answers are JSON. An error is
`{"error": code, "message": text, "details": [...]}`; the message is English and the code is what an interface
translates from.

## Routes

These are the routes of the Desk, for its members. An outside application reads agents, and tests them on the
sample company, through the embedded gateway with its integration key and nothing else: `docs/embedded/STUDIO-API.md`.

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
| `GET agents/{id}/export` | editor | | | The newest version as a file to take to another Desk, what to call it, and what of the agent the file does not carry (below, "An agent as a file"). Not for a team. Written to the audit log with the file's fingerprint |
| `POST agents/{id}/activate` | editor | owner | | The agent, switched on with its newest version |
| `POST agents/{id}/pause` | editor | owner or admin | | The agent |
| `POST agents/{id}/resume` | editor | owner | | The agent |
| `POST agents/{id}/archive` | editor | owner or admin | | The agent |
| `POST agents/{id}/unarchive` | editor | owner | | The agent, a draft again |
| `GET agents/{id}/compiled` | viewer | | | `{"version", "definition", "problems"}`: the workflow definition the newest version compiles to |
| `GET agents/{id}/memory` | viewer | | | What a run of the agent would be told from the workspace's memory if it started now (below). Nothing is written |
| `GET agents/{id}/performance` | viewer | owner or admin | | How the agent did over the last 7, 30 or 90 days, counted from what the Desk kept of its runs (below). `?days=` is 7, 30 or 90, and 30 when left out. Nothing is written |
| `POST agents/{id}/run` | editor | owner; the agent is switched on and has no run under way | | `{"run_id"}` |
| `GET agents/{id}/runs` | viewer | | | `{"runs", "next_before"}`: newest first; `?limit=` (1 to 100, 30 when left out) and `?before=`. A time of the timetable that was passed over and a try that waits for its time are rows here too (below) |
| `GET agents/{id}/runs/{run}` | viewer | | | The run: its status, the version it ran, its place on the timetable and its steps one by one. What each step produced, the error text, the log and the definition come only for the owner, an admin, or somebody the result was delivered to; anybody else gets `result_hidden: true` and none of those (`08-workflow-engine.md`) |
| `POST agents/{id}/runs/{run}/stop` | editor | owner or admin | | `{"id", "status"}`: `stopped` for a run that was under way, `skipped` for a try that was waiting for its time |
| `POST agents/{id}/runs/{run}/keep` | editor | owner or admin | | `{"id", "kept"}`. The run is not deleted for its age. Twice is once. A test is not found here |
| `DELETE agents/{id}/runs/{run}/keep` | editor | owner or admin | | The same, with the mark taken away |
| `GET agents/{id}/runs/{run}/activity` | viewer | | | What the run did, in the order it happened (below). The owner and admins get all of it; any other member gets that it started and how it ended (`hidden: true`). `?lang=` for the titles |
| `POST agents/{id}/tests` | editor | owner; the agent is not in the archive | `{"data": "sample"}`, or `{"data": "workspace", "days": 30}` (7, 30 or 90), or `{"data": "workspace", "from": "2026-11-01", "to": "2026-11-30"}` | `{"run_id"}`. A test of the newest version saved. Nothing is sent, created or changed |
| `GET agents/{id}/tests` | viewer | owner or admin | | `{"tests", "kept"}`: the tests that are kept, newest first, each with what it was tried on and how it ended, and how many are kept |
| `GET agents/{id}/tests/{run}` | viewer | owner or admin | | A test's report (below). `?lang=` for the titles of the abilities |
| `GET agents/{id}/estimate` | viewer | owner or admin | | What the next month of the newest version would cost and how long a run takes, worked out from its tests (below) |
| `POST agents/{id}/tests/{run}/stop` | editor | owner or admin | | `{"id", "status": "stopped"}`. The copy the test was reading is thrown away |
| `POST agent-drafts` | editor | | `{"sentence": "…", "lang": "ar"}` | A draft proposed from the sentence, with the questions it leaves open. Nothing is saved |
| `GET agent-templates` | viewer | | | The five templates, in `?lang=` or the caller's language |
| `GET agent-templates/{id}` | editor | | | One template as a draft for the caller in this workspace, with the questions it leaves open. Nothing is saved |
| `GET agent-saved` | editor | | | What members saved in this workspace that a draft can be made from (below). Nothing is written |
| `POST agent-saved` | editor | | `{"kind": "dashboard", "id": "…", "lang": "ar"}` | One of them as a draft for the caller, with the questions it leaves open. Nothing is saved, and nothing is written |
| `GET agent-catalog` | viewer | | | Everything a person can start from, as it was shipped with this Desk: the five built-in templates and the files of the bundled catalog, each with its category, who published it, its version and what it names (below, "The catalog"). Nothing is fetched and nothing is written |
| `GET agent-catalog/{id}` | editor | | | One entry as a draft for the caller, with the questions it leaves open. Nothing is saved, and nothing is written |
| `GET agent-governance` | viewer | | | What the workspace decided for all of its agents: `{"stopped", "stopped_by", "stopped_at", "note", "server_stopped", "second_person", "run_days", "deciders", "can": {"stop", "decide"}}` (below, "Governance") |
| `PUT agent-governance` | admin | | `{"second_person": true}` or `false` | The same. Asking for a second person needs two admins (`409 agent_governance_needs_two`); switching it off needs nobody else. Written to the audit log when it changes |
| `GET agent-retention` | admin | | | `{"days", "runs"}`: how many runs would be deleted now if runs were kept for `?days=`. Nothing is changed. A number that is not whole or not from 30 to 36500 is refused (`422 agent_run_days`) |
| `PUT agent-retention` | admin | | `{"days": 90}`, or `{"days": null}` for ever | The same as `GET agent-governance`, with `run_days`. The scheduler deletes the runs that ended longer ago than that (`05-permissions-and-governance.md`, "How long an agent's runs are kept"). Written to the audit log when it changes |
| `POST agent-stop` | admin | | `{"note": "…"}` (at most 200 characters, held to the rules of an agent's words) | The same, stopped. What waits for a person and what waits for its time is ended, an assistant's turn under way is cut, and what is in the middle of a step goes no further than that step. Each owner whose runs were ended is told once. Asked twice, it is the same stop |
| `DELETE agent-stop` | admin | | | The same, lifted. Nothing that was ended starts again, and the times that came during the stop are not made up for. The operator's stop is not lifted here |
| `GET agents/{id}/permissions` | viewer | | | What the agent may do as things stand now, worked out when asked: whose role it runs with, each ability with whether it can be used, waits for a person and can send outside, its knowledge, memory, who hears it, who decides what it asks, its limits, what stops it, and the review of its version |
| `GET agents/{id}/history` | viewer | owner or admin | | `{"items": [{"at", "action", "by", "detail"}], "next_before"}`: what the audit log holds of the agent, newest first, none of its words. `?limit=` (1 to 100) and `?before=` |
| `POST agents/{id}/versions/{n}/review` | admin | not the agent's owner | | The agent, with `review` saying who reviewed its newest version and when. Twice is once. Under the second-person rule a version is switched on only once it has been reviewed (`409 agent_version_not_reviewed`); its owner is refused (`403 agent_review_own`) |
| `POST agent-files` | editor | | `{"file": {...}, "lang": "ar"}` | An agent's file as a draft for the caller, with the questions it leaves open. No agent is made and nothing is switched on; that a file was read is written to the audit log with its fingerprint |
| `POST agent-policy-rules` | editor | the document is one of the workspace and has been read | `{"document": "doc_…", "lang": "ar", "against": ["…"]}` | The rules the document states, as proposals (below). Nothing is saved and no agent is changed |
| `GET agent-abilities` | viewer | | | Every ability, by group, with a title in `?lang=` or the caller's language, whether a team's plan may have the Desk call it by itself, and the financial data sources that stand on it (below) |
| `PUT agent-abilities/{id}` | admin | | `{"enabled": true}` or `false` | `{"id", "enabled"}` |
| `GET agent-section` | viewer | | | `{"approvals", "activity", "waiting", "for_me"}`: whether any agent has asked for an approval or run, how many approvals wait, and how many of them this person may decide |
| `GET agent-approvals` | viewer | | | `{"approvals", "next_before"}`: the approvals agents asked for, newest first, as short cards (below). `?status=waiting` (the default), `decided` or `all`; `?limit=` (1 to 100, 30) and `?before=` |
| `GET agent-approvals/{id}` | viewer | | | One card, whole for the agent's owner and admins, with what the agent did before it asked (`evidence`) |
| `POST agent-approvals/{id}/changes` | editor | owner of the agent or admin; the approval waits; fewer than three requests in the run | `{"text": "…"}` | `{"id", "status": "rejected", "changes": true}`. The agent does it again with these words |
| `POST agent-approvals/{id}/comments` | editor | owner of the agent or admin | `{"text": "…"}` | `{"id"}`. Decides nothing |
| `GET agent-activity` | viewer | | | `{"items", "next_before"}`: what the workspace's agents did and what was done to them, newest first; `?limit=` (1 to 100, 50) and `?before=`. No words of a run or of an approval |
| `GET agent-working-copies/{slot}` | editor | for a record's slot: its owner | | `{"slot", "config", "base_version", "updated_at"}`: what the caller kept in the slot. `config` is `null` when nothing is kept, which is an answer and not an error |
| `PUT agent-working-copies/{slot}` | editor | for a record's slot: its owner | `{"config": {...}, "base_version": 3}` | `{"slot", "updated_at"}` |
| `DELETE agent-working-copies/{slot}` | editor | | | `204`, whether or not anything was kept |

An agent's approval is decided through the workspace's one route, `POST approvals/{id}/decide` with
`{"approve": true|false, "note": "…"}`; for an agent's it needs the agent's owner or an admin
(`05-permissions-and-governance.md`, "An approval an agent asked for").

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
  "schedule": {"type": "schedule", "cron": "0 8 * * 1-5", "timezone": "Asia/Riyadh", "missed": "run"},
  "next_run_at": 1797051600.0,
  "last_run": {"id": "wfr_81c0…", "status": "done", "started_at": 1796965200.3, "finished_at": 1796965241.9},
  "problems_count": 0,
  "created_at": 1797011421.48,
  "updated_at": 1797015000.02,
  "config": {"schema_version": 1, "name": "Overdue invoices", "…": "…"},
  "problems": [],
  "can": {"edit": true, "activate": true, "pause": true, "resume": false, "archive": true, "unarchive": false,
          "delete": true, "duplicate": true, "export": true, "run": true, "stop": true, "test": true,
          "tests": true}
}
```

The example is invented. A summary in the list has the fields down to `updated_at`. `state` is `draft`, `ready`,
`active`, `paused` or `archived`. `pending_changes` is true when the agent is on or paused and a newer version than
the one switched on has been saved. `next_run_at` is when the timetable next starts the agent, and is empty for an
agent that is not switched on or has no timetable. `schedule.missed` is what the timetable does with a run the Desk
could not start on time: `run` (start it once when the Desk is back; what a timetable does unless told otherwise)
or `skip`. `last_run` is the newest real run, or empty; it may be a time that was passed over (`skipped`) or a try
that waits (`scheduled`). `problems_count` is
how many things stand between the newest version and being switched on; the list itself, `problems`, comes with one
agent and not with the list of them. `config` is the newest version. `can` says what this caller may do now, so an
interface need not repeat the rules; the server decides again on every request.

Each problem is `{"field", "code", "message"}`, with `name` when it is about one ability or one skill. The codes are
`unreadable`, `owner_cannot_act`, `no_work`, `no_abilities`, `unknown_ability`, `role_too_low`, `ability_off`,
`sealed`, `not_available` and `skill_off` (`PROBLEM_CODES` in `desk_engine/studio/service.py`), and for a team the
twelve of a plan (`PLAN_CODES` and `LIVE_CODES` in `desk_engine/studio/teams.py`, listed in
`07-agent-configuration-schema.md`). The interface has a sentence for each in its four languages, and
`tests/test_agent_studio_interface.py` fails when a code has none.

## A team

A team has no routes of its own. It is made with `POST agents`, read, saved, switched on, paused, run and deleted
through the routes above, and its record is an agent's with these differences:

| Where | For a team |
|---|---|
| A summary | `kind` is `team`; it is `agent` for every other record |
| `config` | Holds `team`, the plan, and no responsibilities, instructions, abilities or skills (`07-agent-configuration-schema.md`, "A team's plan") |
| `problems` | Each one that is about a step has that step's id in `name`. The codes are those of a plan (`07-agent-configuration-schema.md` lists them), beside `unreadable` and `owner_cannot_act` |
| `can.test` | Always false: `POST agents/{id}/tests` is refused with `409 test_team` |
| `GET agents/{id}/compiled` | A definition whose first step is of the type `team` and holds the plan |
| `POST agents/{id}/run` | Refused with `409 team_not_ready` while a step of the plan could not run; `details` is the list of problems. When the only thing wrong is that what a step reads is gone, the code is `agent_missing_data`, as for an agent |
| `GET agents/{id}/runs`, `last_run`, `GET agent-activity` | Hold the team's own runs. A step the Desk did by itself is a run of the team too (below) and is in none of the three |

An agent, team or not, says in `in_teams` which teams of the workspace name it in their newest plan, as
`[{"id", "name"}]`. Every member is given it.

**A run of a team** is read at `GET agents/{id}/runs/{run}` under the rules of an agent's run, with one field more
that every member is given and that holds no word of any result:

| Field | Meaning |
|---|---|
| `team.steps` | The plan's steps in its order, each `{"id", "kind", "title", "agent_id", "agent_name", "source", "ability", "to", "needs", "when", "status", "reason", "attempt", "run_id", "started_at", "finished_at", "waits_for_agent", "not_before"}` |
| `…title` | The heading a person gave the step, or its agent's name as it was when the run began; empty for a step that has neither, which an interface names from `kind`, `source` and `ability` in the reader's language |
| `…status` | `pending`, `running`, `asking` (a reading, an approval or a communication that waits for a person), `done`, `failed`, `stopped`, `skipped` |
| `…reason` | For `failed` and `stopped`: the reason of the step's own run, as in the table of reasons, or `run_missing`, or `rejected` for a communication that was rejected where the plan goes on without it, or a refusal's code such as `team_not_approved`. For `skipped`: `condition_not_met` or `condition_not_asked` |
| `…run_id`, `…attempt` | The step's own run, the newest when it was made again, and which try that is. The run is read at its own agent's address |
| `…waits_for_agent`, `…not_before` | The step could start but its agent has a run under way; and for a step that will be made again, when |
| `team.limits` | What the plan allows: `{"calls", "tokens", "minutes"}` |
| `team.started_at` | When the run came to its plan |
| `team.used` | `{"calls", "tokens"}` so far, for those who oversee the team; `null` for anybody else |

`team` is `null` for an agent's run and for a team's run that has not come to its plan.

**A step's own run** is a run of its agent: `trigger` is `team`, a row of `GET agents/{id}/runs` carries
`team_run_id`, and the run itself carries `part_of`, which every member is given:
`{"run_id", "step", "team": {"id", "name"}}`. `part_of` is `null` for any other run. Such a run has one step, the
agent's work; it asks for no reading of its own and delivers nothing.

**A step the Desk did by itself** (`data`, `ability`, `notify`, and a `message` once it was approved) is a run too,
with `part_of` like any step's. It is a run of the team: it is read at the team's own address,
`GET agents/{team}/runs/{run}`, under the rules of any run, and `part_of.team.id` is the team it is read under. Its
one step is of the type `tool` (the ability the plan names) or `notify` (the people the plan names). What a `data`
step read is not part of `team.steps`: it is the result of the step's own run, for those who may read a result.

## A run and the timetable

A row of `GET agents/{id}/runs`, and the run itself, carry the run's place on the timetable. Every member sees
these; they hold none of the run's words.

| Field | Meaning |
|---|---|
| `status` | `running`, `waiting` (the assistant is working), `waiting_approval`, `done`, `failed`, `stopped`, `rejected`; and two only an agent's run has: `scheduled`, a try that waits for its time, and `skipped`, a time of the timetable that did not run |
| `trigger` | `schedule` or `manual`; `team` for a run that is a step of a team's plan |
| `slot` | For a run its timetable started: the time the timetable's own clock showed, with the zone, as in `2026-12-14T08:00[Asia/Riyadh]`. Empty for a run started by hand |
| `due`, `late`, `missed` | The moment the time was due; how many seconds late the run started, when that is five minutes or more; how many later times of the timetable had also passed by then and were not run |
| `attempt`, `tries`, `retry_of` | Which try of its time this is, out of how many at most (3), and the first try's run. `tries` is empty for a run started by hand, which is never tried again |
| `start_after` | For `scheduled`: when the try starts |
| `time_given` | How many seconds after its start the run is ended when it has not finished, as it was set when the run started. Empty for a row that has not run |
| `reason` | Why the Studio passed the time over or ended the run: `busy`, `missed`, `owner_cannot_act`, `cannot_start`, `missing_data`, `budget_reached`, `superseded`, `not_active`, `deleted`, `undecided`, `cancelled`, `deadline`, and the five for which an approval no longer stood: `agent_changed`, `recipients_changed`, `data_changed`, `content_changed`, `unverifiable`; and six of a team: `team_step_failed`, `team_limit_calls`, `team_limit_budget`, `team_limit_time` and `team_path` for a team's run, `team_ended` for a step whose team's run ended (`08-workflow-engine.md` says what each is). Empty for a run that ended by itself. `error` has the same in an English sentence, for the owner and admins |

A `skipped` or `scheduled` row has no steps: `timeline` is empty. The interface has a sentence for each reason in
its four languages, and `tests/test_agent_studio_interface.py` fails when a reason has none.

**The run itself**, `GET agents/{id}/runs/{run}`, is given in four ways (`08-workflow-engine.md`, "Who reads what
a run produced"): whole to the agent's owner; without where the conversation is to an admin who is not the owner;
as what any member sees plus the delivered result (`context.steps.work.output`) to somebody it was delivered to;
and with `result_hidden: true` and no words to anybody else. Whoever is given the result is given `figures` with
it:

| Field | Meaning |
|---|---|
| `figures` | What the check of the result's figures found: `{"in_result", "not_traced", "not_traced_count", "from_memory"}`: how many figures the result holds, the ones found in nothing the agent read (at most 50 of them, each cut to 60 characters) and how many those are, and, only where there are some, the ones found in a memory the run was told and in nothing it read (`from_memory`, at most 50). Those are traced, since a person approved the memory; they are listed because nobody read them from the books in that run. `null` beside a result means that no check is kept with it; `null` without a result means there is none yet |

`POST agents/{id}/run` is refused with `409 agent_missing_data` when an ability of the agent has nothing to work
with now; `details` lists each such ability as a problem with the code `not_available`.

## An approval an agent asked for

A card. Every member gets the first group of fields; the second only those who decide it (`hidden: false`).

| Field | Meaning |
|---|---|
| `id`, `status`, `created_at`, `expires_at`, `expired`, `decided_at` | The approval itself. `status` is the approvals' own: `pending`, `approved`, `executing`, `executed`, `rejected`, `expired` |
| `kind` | `review`: the result waits to be read before it is delivered, or, in a team's plan, what has been produced so far waits to be read before the plan goes on; `action`: a call that writes or sends |
| `agent` | `{"id", "name", "version", "owner", "deleted"}` |
| `run_id`, `run` | The run it was asked in, and how that run stands (`{"status", "reason"}`) |
| `action` | `{"name", "title", "does"}`: the ability and what approving it does, as a code: `delivers`, `continues` (a reading or an approval in the middle of a team's plan: the plan goes on and nothing is delivered), `sends` (a communication in a team's plan: it is delivered to the members named in `recipients`, and the plan goes on), `sends_email`, `prepares_draft`, `messages_member`, `changes_file`, `adds_document`, `adds_dataset`, or `acts` for anything else |
| `needs` | `{"who": "owner_or_admin", "fresh"}`: `fresh` when approving may ask for the password again, as for anything that leaves the Desk |
| `round`, `rounds`, `sent_back` | How many times changes were asked for in the run, out of 3; and whether this one was closed by asking for changes |
| `void` | Why it no longer stands, once it does not (`agent_changed`, `recipients_changed`, `data_changed`, `content_changed`, `unverifiable`) |
| `can` | `{"read", "decide", "changes", "comment"}` for this person. `changes` is false for a team's run: its report is several agents' work |
| `content`, `content_cut` | What it says: the whole result, or every argument of the action, the ability's own first |
| `recipients` | Who it reaches, as it would now: members with their role and how each is told, or the addresses of an e-mail with `outside: true`. For a communication in a team's plan: the members of its audience; for a reading or an approval there: nobody |
| `context` | `{"today", "asked_at", "datasets"}`: the day the run was told it is, and the workspace's datasets with their rows and when each was last written |
| `still` | For one that waits: why it can no longer be approved as things are now, or empty |
| `history` | What happened to it, oldest first: `asked`, `comment`, `changes`, `approved`, `rejected`, `closed`, each with who and their words |
| `evidence` | On the single card: the calls the agent made before it asked (as in a run's activity) and, for a result, how many of its figures were found in what was read to produce it |
| `figures` | On a result that waits (`kind: review`, `pending`), also in the list: what the check of its figures found, as on a run, so that it is said where the result is read and before anybody decides. `null` when no check is kept with the result. Absent once the approval is decided |
| `held` | Why this result is read first although its agent delivers without a reading: `figures_not_traced`, `figures_not_checked`, or empty |
| `team`, `checkpoint` | Whether the run is a team's; and for a decision in the middle of its plan, the id of the plan's step. For a team, `content` is the report as it stands (for such a decision: what the steps it waits for produced, under the covering words of a communication) and each call under `evidence` names the step it was made in (`step`) |
| `asks`, `next` | For a decision in the middle of a plan: which it is (`review`, `approval` or `message`), and the steps that wait for it, each `{"id", "kind", "title", "name", "agent_id", "source", "ability", "to"}`. `name` is what the step goes by in `?lang=` where it has a name of its own, and empty otherwise. Nothing of any result is in it |
| `figures`, `evidence` for such a decision | Taken from every step that ends before it in the plan, directly or through others, not only from the steps whose results are shown: a figure an earlier agent wrote with nothing behind it is named although the step that is shown found it in what it was handed, and a call the Desk made by itself two steps back is listed |

A decision on an approval that no longer stands is refused with `409 approval_<reason>` and the reason's sentence,
and the run is ended with that reason. The interface has words for each code in its four languages.

In a run's activity and in the workspace's feed an approval says which of five it was (`what`): `review`,
`action`, or in the middle of a team's plan `reading`, `go_ahead` (an approval before the plan goes on) or `sending`
(a communication before it is sent).

## What a run did

`GET agents/{id}/runs/{run}/activity`, for the owner and admins:

| Field | Meaning |
|---|---|
| `events` | In the order they happened: `started` (with `how`: `hand`, `timetable`, `try`, or `team` for a step of a team's plan, and `late`), `called` (the ability's `name` and `title`, `status`), `asked`, `approved`, `rejected`, `changes`, `closed` (with `reason`), `result`, `held` (with `reason`: the result was given a reading because of its figures), `delivered` (`count`, `ways`), `retry`, `ended` (`status`, `reason`) |
| `calls` | Each call of an ability: what the ability says of it, its arguments cut to 200 characters, how it went (`ok`, `error`, `rejected`, or `refused` for one that was not on its list and did not run), how long it took |
| `decisions` | Each approval of the run, with who decided, the words they wrote and the comments |
| `inputs` | The version, the day the run was told it is, the abilities the version names, and `memory`: `{"use", "max_age_days", "told"}`, what the version let the run be told of the workspace's memory and the memories its results were told, each `{"id", "content"}` as it read at that moment (at most 40) |
| `exceptions` | The calls that failed or were refused |
| `figures`, `duration`, `usage` | How many figures the result holds, the ones found in nothing that was read to produce it, and, where there are some, the ones found in a memory the run was told and in nothing it read (`from_memory`); how long the run took; the model's calls and tokens, and a cost only where the workspace entered a rate |

Nothing in it was written by a model: not its words between calls, not its instructions, not a key or an address.
Any other member gets `{"hidden": true, "events": [...]}` with only `started` and `ended`. A time that was passed
over and a try that waits for its time never ran: their account has no `started`.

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

## Something saved

```json
[{"kind": "dashboard", "id": "db_611322fddde24288a37d", "name": "Spend board", "count": 3, "updated_at": 1797123120.4},
 {"kind": "forecast", "id": "fc_6b7d06f30bb14100b6bc", "name": "FY plan Base", "count": null, "updated_at": 1797123118.9},
 {"kind": "kpis", "id": "targets", "name": "", "count": 2, "updated_at": 1797123101.2}]
```

`GET agent-saved` answers with what members of the workspace saved that a draft can be made from, the fifty newest
of each kind. `kind` is `dashboard`, `workflow`, `cost_centre`, `forecast`, `kpis` or `close`; `name` is the words
of whoever saved it (a forecast's name and scenario; the month of the close; empty for `kpis`); `count` is a
dashboard's widgets or the KPIs that have a target. Each of these can be read by every member on its own page; the
list is for those who may make an agent.

`POST agent-saved` takes `{"kind": "…", "id": "…", "lang": "…"}` and nothing else, and answers with a draft in the
shape of a proposed draft, with `"source": "saved"`, `"from": {"kind": "…", "id": "…", "name": "…"}`, an empty
`ignored` and no `why_rules`. Three questions are its own: `saved_left_out` (`count` widgets of the dashboard
could not each be said whole in one sentence; `names` are the titles of the first of them that can be shown),
`saved_words_not_taken` (a workflow's question was not carried) and `saved_timetable_not_taken`. A draft from the
close is the month-end close template and carries `template`. Neither route saves anything or writes to the audit
log. What is taken from a saved thing is in `07-agent-configuration-schema.md`.

## An agent as a file

```json
{
  "file": {
    "format": "ofintech-desk-agent",
    "format_version": 1,
    "config": {"schema_version": 1, "name": "Overdue invoices", "description": "Reviews what customers owe.",
               "responsibilities": ["Add up what is overdue."], "instructions": "Use exact arithmetic.",
               "abilities": ["ageing_report", "calc_arithmetic"], "knowledge": ["ar-collections"],
               "schedule": {"type": "schedule", "cron": "0 8 * * 1", "missed": "run"}}
  },
  "name": "Overdue-invoices.agent.json",
  "left_out": [{"code": "policy_rules", "count": 1}, {"code": "timezone"}, {"code": "delivery"}]
}
```

The format of `file` is published as a JSON Schema, with its constants, a checker, examples and fixtures, in
`sdk/agent-studio` (`10-developer-sdk.md`). The engine's suite holds each of them to what this route reads.

## Governance

`GET agent-governance` is read by every member, and answers the same to each, but for `can`: whether this member
may stop and lift (`stop`) and decide the second-person rule (`decide`), which is an admin. `stopped_by` is a
name; `server_stopped` says that the operator's stop holds, which no route lifts. `deciders` is the number of
admins whose accounts are enabled. While either stop holds, `POST agents/{id}/run`, `POST agents/{id}/tests`, a
team's run and a decision on an agent's approval answer `409 agents_stopped` with the stop's own sentence. `run_days`
is for how many days runs are kept, or `null` for ever. A run read by those who oversee its agent has `kept_at` and
`kept_by`, which are `null` unless somebody marked it to keep.

`GET agents/{id}` carries two more fields: `stopped` (`workspace_stopped`, `server_stopped` or `null`) and `review`
(`{"needed", "reviewed", "by", "at", "can"}`, of the newest version). A version in `GET agents/{id}/versions` has
`reviewed` (`{"by", "at"}` or `null`). `can.history` says whether the reader may read the history.

`GET agents/{id}/permissions?lang=` answers `{"version", "of", "runs_as", "abilities", "knowledge", "memory",
"hears", "decides", "limits", "stops", "review"}`. `of` is `active` (the version at work) or `newest`. Each ability
is `{"id", "title", "kind", "state", "needs_approval", "sends_out"}`, where `state` is `null` when it can be used
now or what stands in the way, said of the agent's owner: `role_too_low`, `ability_off`, `sealed`,
`not_available`, `unknown_ability`. `decides` is `owner_or_admin` or `another_admin`. `stops` is `{"agent", "workspace",
"server"}`.

The audit log's new actions are in `07-agent-configuration-schema.md`, "What is written to the audit log".

`GET agents/{id}/export` answers with the newest version as a file. `file` is the whole of what is saved to disk:
the format's name, the version of the format, and the part of the configuration that means the same thing in any
Desk. `name` is what to call it, made from the letters and digits of the agent's name. `left_out` says, to the
person who took it out and not in the file, what of the agent the file does not carry: `own_skills` (`count` skills
the workspace wrote or imported itself), `policy_rules` (`count` rules approved from its policies), `timezone` (the
clock its timetable named) and `delivery` (who is told the result, where, and whether a person reads it first).
What a file holds and never holds is in `07-agent-configuration-schema.md`, "An agent as a file". A team has no
file (`422`, `agent_file_team`).

`POST agent-files` takes `{"file": …}`, the one JSON document of a file, and optionally `"lang"`. It answers with a
draft in the shape of a proposed draft, with `"source": "file"`, an empty `ignored` and no `why_rules`; `about` is
what the file says of itself (or `null`), as its own word, and `language` is the language the draft's words were
taken in: the caller's where the file has a translation, and the file's own otherwise. The draft's
abilities are those of the file that only read the workspace's own data or calculate and that the caller can use
here; the result goes to the caller alone. Three questions are its own: `file_abilities_unknown` (`count` names
this Desk has no ability for, the first twenty of them in `names`), `file_knowledge_not_here` (skills that are not
switched on in this workspace) and `file_hidden_removed` (`count` characters nobody can see were taken out of the
file's words). A file is refused as a whole, with nothing read from it and nothing written down, when it is not a
file of this format, was written in a newer form, is too large, holds a field a file never holds, holds a team's
plan, or holds words or names a configuration would refuse (below, "Errors").

## The catalog

```json
{
  "categories": ["accounting", "accounts_payable", "accounts_receivable", "treasury", "reconciliation",
                 "financial_planning", "financial_reporting", "expense_management", "month_end_closing",
                 "industry_specific"],
  "entries": [
    {"id": "bank-reconciliation-watch", "source": "file", "category": "reconciliation", "publisher": "OfinTech",
     "version": "1.0.0", "languages": ["en", "ar", "es", "fr"], "language": "en", "signature": "none",
     "name": "Bank reconciliation watch", "description": "Compares the bank statement with the ledger each week…",
     "responsibilities": ["…"], "instructions": "…",
     "abilities": [{"id": "bank_reconciliation", "title": "Compare a bank statement with the ledger", "kind": "read"}],
     "asks_first": [], "unknown": [], "knowledge": ["bank-reconciliation"],
     "schedule": {"type": "schedule", "cron": "0 8 * * 1", "timezone": null, "missed": "run"}}
  ]
}
```

`GET agent-catalog?lang=…` answers with the ten categories and every entry, the five built-in templates first
(`"source": "built_in"`) and then the files of the bundled folder by name (`"source": "file"`). An entry's words
are in the caller's language where the entry has it (`language` says which it is, `languages` which it has).
`abilities` are the abilities it names that this Desk has, each with its title and what kind of thing it does
(`calculate`, `read`, `read_outside`, `create` or `write`); `asks_first` are the ones a built-in template offers
as a question; `unknown` are names it holds that this Desk has no ability for. `publisher` and `version` are the
entry's own word; for a built-in template they are the Desk's. `signature` is the Desk's answer and never the
file's: `"none"` for a file with no signature and for every built-in template, `"verified"` when the signature is
that of a key the operator trusts for the file's publisher, `"untrusted"` when the Desk holds no key for that
publisher, and `"invalid"` when the signature is not that key's or the file was changed after it was signed
(`07-agent-configuration-schema.md`, "Signing an agent file"). A draft from a file carries the same answer. The catalog is read from the Desk's own files: no route fetches one from
anywhere, and a file of the folder that the Desk cannot read is not listed.

`GET agent-catalog/{id}?lang=…` answers with the entry as a draft in the shape of a proposed draft, and
`"catalog": {"id", "source", "publisher", "version"}`. A built-in template is the draft `agent-templates/{id}`
gives. A file is opened as `POST agent-files` opens any file: what arrives ticked is decided for the caller, and
the answer carries `about` and `language`. An id that is not in the catalog is `404`.

## A policy read for rules

`POST agent-policy-rules` takes the id of a document of the workspace, the language to answer in, and up to 40 rules
the agent in the form already has (each up to 600 characters), which the proposals are compared with. It takes
nothing else: no agent, no configuration and no text of a policy. It answers:

```json
{"policy": {"id": "doc_…", "name": "Expense policy.pdf", "pages": 4},
 "source": "model", "why_rules": null,
 "rules": [{"n": 1, "policy": "Expense policy.pdf", "section": "2. Approval limits", "page": 2,
            "quote": "Expenses over SAR 5,000 must be approved by the Finance Manager before payment.",
            "rule": "Flag every expense over SAR 5,000 that has no approval recorded.",
            "read": "restated", "note": {"unclear": "…", "check": "…"},
            "unclear": [{"code": "vague_words", "words": ["where possible"]}],
            "check": ["meaning", "figure", "restating"],
            "conflicts": [{"with": "proposed", "n": 2}, {"with": "existing", "n": 1}]}],
 "left_out": {"long": 0, "not_words": 0, "not_in_text": 1, "not_read": 0},
 "ignored": ["abilities"], "more": 0, "cut": false}
```

`source` is `model` or `rules`, and `why_rules` says why the plain rules read it (`no_model`, `no_api_key`, `sealed`,
`model_failed`, `unreadable_reply`). `read` is `as_written` or `restated`. `left_out` counts what was not turned
into a proposal: a sentence too long to be a rule, one that holds a placeholder or something that looks like a
secret, a rule of a model's reply whose passage is not in the document, and a part of a reply that is no rule.
`ignored` names what else a model's reply held. `more` is how many rules were found beyond the 30 answered, and
`cut` is whether the document was longer than what is read. In `conflicts`, `n` is the number of another proposal,
or the place of a rule in `against`, counted from 1. What each code means, and what is and is not checked, is in
`07-agent-configuration-schema.md`, "Rules from a policy".

A proposal becomes a rule by being saved in an agent's configuration as
`{"text", "policy", "section", "page", "quote"}` under `policy_rules`, through the routes that save an agent.

## What an agent would be told from memory

`GET agents/{id}/memory`, for every member. It describes the version that is at work where the agent is switched
on or paused, and the newest one otherwise (`07-agent-configuration-schema.md`, "Memory").

| Field | Meaning |
|---|---|
| `version` | The version it describes |
| `team` | `true` for a team, which asks no model and is told nothing: the other fields are then empty |
| `use`, `max_age_days` | The version's setting: whether its runs are told anything, and how many days ago a person may last have saved or changed a memory for it to be told (`null`: however long) |
| `saved` | How many memories the workspace has saved and a person approved. No personal memory is counted |
| `left_out` | `{"old", "secret"}`: how many of them are not told because of their age, and because they look like a secret |
| `told` | The ones a run would be told now, as a run is told them: each `{"id", "category", "content", "why", "saved_by", "changed_at", "last_used_at", "use_count"}`. `why` is `pinned` (a person set it to be told always) or `matches` (its words bear on the task); `saved_by` is the name of who approved it; `changed_at` is when a person last saved or changed it |

It holds what `GET memories` shows every member, and no personal memory of anybody. A step of a team's plan is also
told what bears on what it is handed, which is not known before it runs. A version this Desk cannot read answers
`422 agent_unreadable`. A memory is corrected, put away or deleted through the Memory page's own routes
(`docs/MEMORY.md`); the Studio has no route that writes one.

## How an agent has done

`GET agents/{id}/performance?days=30`, for the agent's owner and the workspace's admins; any other member is
answered `403 not_agent_owner`. `days` is 7, 30 or 90 (30 when left out); anything else is `422
agent_performance_days`. What each number is counted from is in `08-workflow-engine.md`, "How an agent has done".

| Field | Meaning |
|---|---|
| `days`, `from`, `to` | The period: its length in days, and its first and last moment in seconds since 1970 (UTC) |
| `kind` | `agent` or `team` |
| `cut` | `true` when the period had more than 2,000 runs and only the newest were read |
| `runs` | `{"started", "done", "failed", "stopped", "rejected", "under_way", "undecided", "passed_over", "waiting_to_try", "tried_again", "how"}`. `undecided` is, of `stopped`, the runs the Desk ended because nobody decided in time. `passed_over` (times of the timetable that did not run) and `waiting_to_try` (tries that wait for their time) are not among `started`. `how` is `{"schedule", "manual", "team"}`: what started each run |
| `decisions.readings` | `{"asked", "approved_as_written", "approved_after_changes", "rejected", "sent_back", "closed", "waiting"}`: each thing a person was asked to read before it went on, by how that ended. The six after `asked` add up to it |
| `decisions.actions` | `{"asked", "approved", "rejected", "sent_back", "closed", "waiting"}`: each action the agent proposed |
| `decisions.changes_asked` | How often a person asked for changes |
| `decisions.time_to_decide`, `duration` | Each `{"count", "median", "longest"}`, in seconds: from asking to deciding, and from a run's start to its end. `median` and `longest` are `null` where `count` is 0 |
| `calls` | `{"made", "failed", "refused", "refused_names", "runs_with", "runs_with_exceptions"}`. `made` is every call the agent asked for; `refused` are the ones that are not among its abilities, and `refused_names` at most five of their names, plain names only |
| `figures` | `{"results", "not_checked", "all_found", "with_not_found", "with_from_memory"}`: results, by what the check of their figures found |
| `usage` | `{"model_calls", "tokens": {"input_tokens", "output_tokens", "cache_read", "cache_write"}}`, as the provider reported them |
| `cost` | `{"by_currency": [{"currency", "amount", "runs"}], "priced_runs", "unpriced_runs"}`. Worked out from the tokens at the rates the workspace entered; `by_currency` is empty where no run's model had a rate |
| `estimated` | The groups that are worked out and not counted: `["cost"]` |
| `errors[]` | `{"what", "code", "count"}`: what ended more than one run the same way. `code: true` when `what` is one of the Studio's reasons (`08-workflow-engine.md`, "The timetable"), `false` when it is the first 120 characters of an error |
| `accuracy`, `accuracy_why` | Always `null` and `"no_ground_truth"`. What people decided is not accuracy, and nothing else in the answer is |
| `by_version[]` | `{"version", "started", "done", "failed", "readings", "approved_as_written", "sent_back"}`, newest version first. `readings` are the ones a person decided |
| `previous` | `{"started", "done", "failed", "readings", "approved_as_written"}` for the same number of days before the period |
| `suggestions[]` | `{"code", "about", "facts"}`. `code` is one of `sent_back`, `same_error`, `refused_calls`, `figures_not_found`, `passed_over`, `nobody_decided`, `slow_decisions`; `about` is `instructions`, `schedule`, `review` or `runs`; `facts` holds the counts it rests on, from `n`, `of`, `what`, `coded`, `names` and `hours`. It is for a person to read, and there is no route that applies one |

## A test's report

`GET agents/{id}/tests/{run}` answers while the test is under way (`status` is `running` or `waiting`) and after it
has ended (`done`, `failed`, `stopped`). A run is not served here and a test is not served as a run.

| Field | Meaning |
|---|---|
| `id`, `status`, `agent_version`, `started_at`, `finished_at`, `error` | The test |
| `reason` | Why the Studio ended it, when it did: `cancelled` (a person stopped it), `deadline` (it had not finished in the time it was given), `owner_cannot_act`. Empty otherwise |
| `time_given` | How many seconds the test may take, as it was set when the test started |
| `data` | What it was tried on: `kind` (`sample` or `workspace`), `company` (the sample's name), `from`, `to`, `today` (the day the agent was told it is), `closes` (month-end closes copied) and `datasets` |
| `data.datasets[]` | `name`; `rows` in the workspace; `kept` in the copy; `later`, left out as dated after `to`; `undated`, kept with no date; `in_period`, dated from `from` to `to`; `by`: `posting_date`, `earliest_date` or `no_date`; `first` and `last` date |
| `result` | What the agent wrote, or null |
| `calls[]` | Each call in order: `name`, `title`, `status` (`ok`, `error`, `refused`), `ran` (`copy` or `stand_in`), `kind` (what the ability is in a real run), `arguments`, `what` (the action in words, for an ability that has them), `error`, `ms` |
| `held`, `at_once`, `not_read`, `refused`, `errors` | The calls again, sorted: what a real run would have held for approval; what it does at once; what a test does not read; what was asked for and is not one of the agent's abilities; what failed |
| `unused` | Abilities the test was given and did not call |
| `left_out[]` | Abilities on the agent's list that the test was not given, each with `reason`: `unknown_ability`, `role_too_low`, `ability_off`, `sealed`, `nothing_in_copy` |
| `not_today` | Abilities the test was given that a real run could not use today, because a connection or their data is missing |
| `figures` | `in_result`: how many figures the result holds; `not_traced`: those found in nothing its abilities answered. Null while there is no result |
| `firmness` | A list, empty when nothing the agent read rests on a reading the engine had to assume; null when it was not worked out (the test did not end well). Each entry: `what` (`statement_date_order`), `month`, `read_as`, `other`, `dates_either_way`, `measured`, and `as_read` and `other_reading`, each with `statement_lines`, `matched`, `statement_only`, `statement_only_total`, `ledger_only`, `ledger_only_total`, `difference` |
| `cost` | `model`, `model_calls`, `tokens`, and `money`: `{amount, currency}` at the rate the workspace entered for the model, or null when it entered none |
| `limits[]` | What this test cannot tell its reader, as codes: `one_run`, `invented`, `as_it_is_now`, `earlier_rows_kept`, `not_copied`, `no_memory`, `not_delivered` |

### The estimate

`GET agents/{id}/estimate`. Everything in it is worked out, and `estimated` is always true. How is in
`06-financial-integrity.md`, "The estimate is not part of the report".

| Field | Meaning |
|---|---|
| `version`, `model` | The newest version, and the model its newest test used. `model` is null while there is no test to go by |
| `tests`, `left_out` | How many finished tests of that version it rests on; how many were left out because they used another model or reported no tokens |
| `month` | `{"from", "to", "timezone", "runs"}`: the next calendar month on the timetable's clock, and how often its time comes in it. Null for an agent that a person starts |
| `tokens` | The mean of one run: `input_tokens`, `output_tokens`, `cache_read`, `cache_write`. Null with no test |
| `seconds` | `{"count", "median", "longest"}` over the same tests |
| `money` | `{"currency", "run", "month", "rate"}`, or null when no rate is entered for the model. `run` and `month` are `{"mean", "least", "most"}`; `month` is null where there is no timetable |

An agent's `can` has three more entries: `test` (the caller may start one), `tests` (the caller may read them) and
`stop` (the caller may stop a run or a test that is under way: the owner and admins).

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

Two more fields say what a team's plan may have the Desk do by itself (`07-agent-configuration-schema.md`):

| Field | Meaning |
|---|---|
| `direct` | Whether a step of the kind `ability` may name it: it reads, calculates or makes a record of the workspace, and has no required argument |
| `sources` | The financial data sources that stand on this ability, each `{"id", "title", "order", "figures": [{"id", "unit"}]}`. `title` is in `?lang=`; `order` is its place among all sources; `unit` is `money`, `count`, `months`, `days`, `percent`, `ratio` or `number`. A KPI also has `name`, the name the KPIs page gives it; every other figure is named by the interface. Empty for an ability no source stands on |

For the entry above: `"direct": false` (it has to be told which of the two to read) and two sources, `receivables`
and `payables`.

One ability reads less in an agent's run than its owner reads with it: `search_workspace`, whose title here is
"Search the workspace's saved memory, files and datasets". For an agent it searches no conversation and no
personal memory (`05-permissions-and-governance.md`, "What an agent's search reads").

## A working copy

What a person has in the builder and has not saved, kept by the Desk a moment after each change so that closing
the window loses nothing (`studio/working.py`, migration 32). It is scratch work:

- **Its author's alone.** It is kept under the workspace, the person and a slot, and given back to that person
  only. An admin is no exception.
- **Never a version.** Nothing validates it as a configuration, compiles it, switches it on or shows it to
  anybody, and nothing is written to the audit log. Saving goes through `POST agents` or `PUT agents/{id}`, where
  every rule on a configuration is applied.
- **A slot** is `new` (a new agent), `new-team`, or the id of a record of this workspace that the caller owns.
  Anything else is `404`; a record that is somebody else's is `403 not_agent_owner`.
- **What it may hold:** one JSON object of at most 64,000 bytes, and nothing that looks like a secret (`422`, and the
  refusal does not repeat it). `base_version` is the version the person started from, so that an interface can say
  when a newer one has been saved since.
- **How many:** forty for one person in one workspace; the one written longest ago gives way. A record that is
  deleted takes the working copies of it along.

`test_it_is_its_authors_alone_and_is_never_a_version`, `test_it_is_of_one_workspace`, `test_what_it_may_hold`
(`engine/tests/test_agent_studio_flow.py`).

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
| 404 | `not_found` | The workspace, the agent or the version is not there for this caller. Also: a saved thing of that kind and id is not in this workspace, or is a workflow that does more than ask one question on a timetable |
| 409 | `agent_archived` | The agent is in the archive and was asked to change, be switched on or be archived again |
| 409 | `agent_not_active`, `agent_not_paused`, `agent_not_archived` | The move does not start from the state the agent is in |
| 409 | `agent_changed` | The agent was saved or moved while this request was switching it on |
| 409 | `agent_not_active` | Also: a run was asked of an agent that is not switched on |
| 409 | `agent_deleted` | A run was to start for an agent that no longer exists |
| 409 | `agent_running` | `run` while a run of the agent is under way. One run of an agent at a time |
| 409 | `budget_reached` | `run` or `test` when the workspace has used its monthly budget for model calls (`docs/COSTS.md`) |
| 409 | `agent_missing_data` | `run` while an ability of the agent has nothing to work with: a dataset or a connection it reads is gone. `details` names each such ability. A time of the timetable in the same state is passed over with the reason `missing_data` |
| 409 | `team_not_ready` | `run` of a team while a step of its plan could not run: an agent of it is gone, is not switched on, is itself a team or is not the team's owner's own, or an ability the plan calls by itself cannot be used by the team's owner now. `details` is the list. A time of the timetable in the same state is passed over with the reason `cannot_start` |
| 409 | `team_in_team` | A team was to run as a step of a team's plan |
| 409 | `team_ability_not_direct` | A step of a plan was to call an ability that cannot be a step by itself. No route of a person's gets it: the plan is refused before, with a problem of the same code |
| 409 | `team_not_approved` | A communication was to be sent, or a step that makes or changes something was to start, and no person had approved in that run. No route of a person's gets it: it is the reason such a step is recorded with when the engine itself is asked to start it |
| 409 | `test_team` | A test of a team. Each of its agents has its own |
| 409 | `approval_no_changes` | Changes were asked of a team's report or of a reading in its plan |
| 409 | `run_ended` | `stop` for a run or a test that has already ended |
| 409 | `run_busy` | `stop` in the moment an approved action is being carried out or the result is being delivered. Try again in a moment |
| 403 | `approval_not_yours` | A decision, a request for changes or a comment on an agent's approval by somebody who is neither the agent's owner nor an admin |
| 409 | `approval_decided`, `approval_expired` | The approval was decided or closed already, or its time ran out (its run is then ended) |
| 409 | `approval_rounds` | Changes were asked for three times in this run already |
| 409 | `approval_agent_changed`, `approval_recipients_changed`, `approval_data_changed`, `approval_content_changed`, `approval_unverifiable` | Approving an agent's approval that no longer stands. It is closed and its run ended with that reason |
| 422 | `invalid` | The body does not fit: an unknown field, a value out of its limits, a placeholder, something that looks like a secret. `details` names each field |
| 422 | `agent_unknown_names` | An ability or a skill that does not exist here. `details` names each one |
| 422 | `agent_file_not_one` | `agent-files`: what was sent is not an agent's file: not an object, another format's name, no whole number for its version, no configuration, or nested deeper than it can be read |
| 422 | `agent_file_newer` | `agent-files`: the file's format, or the schema of the configuration in it, is newer than this Desk reads |
| 422 | `agent_file_large` | `agent-files`: the file is more than 200,000 characters as it is written |
| 422 | `agent_file_fields` | `agent-files`: the file holds a field a file never holds, at its top, in its configuration or in its timetable. `details` names each, in plain letters. Nothing of the file was read |
| 422 | `agent_file_team` | `export` of a team, or `agent-files` with a team's plan in it |
| 422 | `agent_file_invalid` | `agent-files`: words or names a configuration would refuse: too long, a placeholder, something that looks like a secret, a name that is not one, no schema version. `details` names each field |
| 422 | `agent_incomplete` | `activate` or `resume` while something is missing. `details` is the list of problems. Also a test of an agent with nothing to do or nothing to do it with |
| 409 | `test_running` | A test of this agent is still under way |
| 409 | `tests_busy` | Four tests are under way on this Desk |
| 422 | `test_period` | The days asked for are not the last 7, 30 or 90, or a first and a last day that is not after today |
| 422 | `agent_performance_days` | How an agent has done was asked for a number of days that is not 7, 30 or 90 |
| 422 | `test_too_large` | The workspace's datasets hold more than 2,000,000 rows up to the last day |
| 422 | `no_sample` | This build does not carry the sample company |
| 409 | `policy_not_ready` | A document was to be read for rules that the Desk has not finished reading, or could not read |
| 422 | `policy_no_text` | The document has no text |
| 422 | `policy_name_refused` | The document's name cannot be an agent's words (too long, a placeholder, something that looks like a secret), and every rule would carry it |
| 422 | `saved_name_refused` | A draft was asked from a saved thing whose own name cannot be an agent's words: too long, a placeholder, something that looks like a secret, a character nobody can see |
| 422 | `agent_unreadable` | The stored version cannot be read by this version of the Desk |
| 422 | `agent_not_compilable` | The workflow engine's validator refused what the version compiles to |

Every `403` is written to the audit log as `access.denied` by the router.

`slot_taken` is a code the engine uses with itself (a time of a timetable that has its run already); no request
of a person's is answered with it.
