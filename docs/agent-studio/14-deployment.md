# Agent Studio: running it

**What this file is.** What somebody who runs a Desk (the desktop app, or a Team Server) needs to know about
Agent Studio, as the code stands after step T2. It says what the code does. The general guide is
`docs/DEPLOYMENT.md`; this file only adds what the Studio adds.

## Nothing to install and nothing that must be set

The Studio is part of the engine. It adds no service, no queue, no worker process and no port, and no setting it
needs. An agent runs through the workflow engine, in the engine's own process. The settings it has are bounds an
operator may change ("What an operator can set") and the operator's stop.

## The database

Seven migrations, applied by themselves when the engine starts, like every other (`engine/desk_engine/db.py`):

| Migration | What it adds |
|---|---|
| 27 | `agents` and `agent_versions` |
| 28 | An agent's own row in `workflows`; on `workflow_runs` the agent, the version, `mode` and the run's own copy of its steps; `agent_ability_settings` |
| 29 | On `workflow_runs`: `slot`, `attempt`, `retry_of`, `start_after`, `deadline_at`, `reason`; a unique index on the agent, the slot and the try; an index over the runs that have not ended |
| 30 | `agent_approvals` (what an agent's approval was asked for) and `approval_notes` (what people wrote on one); on `approvals`, an index over those that wait. No column of `approvals` is added or changed |
| 31 | On `workflow_runs`: `team_run_id` and `team_step`, which a run that is a step of a team's plan carries, and an index over the first. A team itself adds no table: it is a row of `agents` whose configuration holds a plan |
| 32 | `agent_working_copies`: what a person typed in the builder and has not saved, one row for a workspace, a person and a slot. The steps of a plan that the Desk does by itself add no table and no column: each is a row of `workflow_runs`, like a step an agent does |
| 35 | `agent_governance`: a workspace's stop (who made it, when, and its note) and whether it asks for a second person, one row for a workspace that has decided either. On `agent_versions`: `reviewed_by` and `reviewed_at` |
| 36 | On `embedded_integrations`: `studio_agents`, the agents an admin named for an integration to read and test (`docs/embedded/STUDIO-API.md`). Empty for every integration that exists |
| 39 | On `agent_governance`: `run_days`, for how many days a workspace keeps its agents' runs; empty, for ever, for every workspace that exists. On `workflow_runs`: `kept_at` and `kept_by`, a person's mark that a run is not deleted, and an index by the end of a run. On `agent_runs`, an index by conversation |

The security pass at the end of phase 1 (S9) added none. The reading a run is given because of its figures is
written into the run's own copy of its steps, a column that migration 28 added.

A backup taken before an upgrade is restored the usual way (`docs/DEPLOYMENT.md`, Backups). The health check
reports a database that is ahead of the build, or behind it, as it does for every migration.

Agents, their versions, their runs, what was written beside their approvals and the working copies are rows of
the main database, so they are in every backup. A working copy is small (64,000 bytes at most, forty for one
person in one workspace) and is deleted when its author saves or cancels, and with the record it is of. A test's copy
of data is not (below).

## The scheduler

The engine has one background loop. Every fifteen seconds it reads the timetables, and for agents it does four
things in this order (`engine/desk_engine/studio/schedule.py`, and `teams.py` for the last):

1. ends the runs that have run out of time (a day for a run, an hour for a test);
2. for each agent whose time has come, starts its run or writes down why it did not start;
3. starts the tries whose time has come;
4. looks at every team's run that waits on its plan: starts a step whose agent was busy or whose next try has come,
   and ends a run that has reached a limit of its plan or whose team may no longer run; then stops any step that
   is still under way although its team's run has ended.

What follows from that for whoever runs the Desk:

- **A time is met within about fifteen seconds of the clock.** A run says how late it started when that is five
  minutes or more.
- **A Desk that was off starts each agent once when it is back**, for the time that was due, however many times
  passed meanwhile. A desktop Desk on a computer that sleeps at night behaves this way every morning. An agent's
  owner can choose to leave such a run out instead.
- **One engine process per database.** The engine is built to be the only process that writes its database. If a
  second one is ever pointed at the same file, a time of a timetable still has one run, because the table
  refuses a second row for it; nothing else about two processes is supported.
- **The health check's `scheduler` line** (`docs/DEPLOYMENT.md`) covers this loop: a loop that has not come round
  for sixty seconds makes the engine unready.
- **Failures are counted.** `desk_background_failures_total` has three more kinds: `agent_schedule`, when starting
  an agent's run failed in a way the code did not expect (the timetable is moved on and the error is logged),
  `agent_retry`, the same for a try, and `agent_team`, when looking at a team's plan failed that way (the run is
  ended as failed, so that it does not wait for ever).
- **A team's steps are ordinary runs.** A team's run with three steps under way is four rows of `workflow_runs`
  and three turns of the assistant at once. Nothing else is started for it. A step the Desk does by itself is a
  row too, with no turn of the assistant: one call of an ability in the engine's own process, or one delivery.

## The interface is more than one file

Until T2 the built interface was one script and one stylesheet. It is now built in parts
(`ui/build.mjs`): the app's own file, the code its parts share, and the flow view of Agent Studio, which a browser
fetches when somebody first opens it. For whoever serves or packages the Desk:

- **Ship the whole of `ui/dist`**, as before. The names in `ui/dist/assets` carry a content hash and change with
  every build; nothing should name one of them.
- **Every hashed file is served `immutable`**, the shared code and the flow view included; `index.html` is served
  `no-cache` and names the app's file and preloads the shared one.
- **A file of an earlier build that is gone is answered `404`, not with the app's page.** A browser that has had
  the Desk open since before an update may ask for the flow view by its old name. It is told the file is not
  there (`cache-control: no-store`), the page says so and offers to reload, and the list view goes on working.
  Something in front of the engine that answers every unknown path with `index.html` would hand that browser a
  page where it asked for a script: leave `/assets/` to the engine, or answer `404` there
  (`engine/tests/test_ui_cache.py`, `e2e/bundle_cache.py`).

## The clock

Times of a timetable are read on the clock of a time zone, the timetable's own or the workspace's, with the time
zone data of the machine the engine runs on (Python's `zoneinfo`; on Windows, which has none, the `tzdata`
package that comes with the engine). The engine's own clock decides when a time has come. A machine whose clock is
wrong starts agents at the wrong time; one whose clock is moved back does not start a time twice, because a time
has one run.

Changing a workspace's time zone moves the next run of every timetable that follows the workspace, at once.

## When the engine restarts

| What was happening | After the restart |
|---|---|
| A run between two steps | Carries on with the next step |
| A run waiting for a person's decision | Still waiting; the decision finds it |
| A run whose assistant was working | Ends as failed with "Interrupted by a restart."; for an agent on a timetable that is tried again, five minutes later, unless it had already done something a second try would do again |
| A try waiting for its time | Still waiting: it is a row of the database |
| A team's run that waits on its plan | Looked at again when the scheduler first comes round. How each step stands is read from that step's own run, so a step that had started is not started again |
| A step the Desk was doing by itself (one call of an ability, or one delivery) | Its run carries on like any run that was in a plain step: the step is done again from its start. A reading of the books is read again. A delivery, or an ability that makes a record, is made a second time if the Desk stopped after it was made and before that was written down |
| A communication that waits for approval | Still waiting: what it says is kept with the team's run, and the decision finds it |
| A team's run that had just ended, with a step not yet stopped | The step is stopped when the scheduler first comes round |
| A step of a team's plan whose assistant was working | Ends as failed like any such run. The plan makes it again if it allows the step another try and the step had done nothing a second try would do again; otherwise it does what it says for a step that does not finish |
| A test | Ended, and says that the Desk restarted; its copy of data is deleted |

Nothing an agent's run needs is kept in memory only, except the copy a test reads.

## What a test puts on disk

A test reads a copy of data, never the workspace's own tables. The copy is a SQLite file of its own under
`<data dir>/sandbox/`, a directory only the engine's user may open (mode 700). It is deleted when the test ends,
whichever way it ends, and every file left in that directory is deleted when the engine starts.

- A test on the sample company copies 2,575 invented rows (2,038 ledger lines, 501 invoices and bills, 36
  statement lines; counted on this commit with `sandbox.of_sample`).
- A test on a workspace's own data copies its datasets up to the last day asked for: at most 2,000,000 rows, and
  a workspace with more is refused. Leave room for that on the data volume.
- Four tests at most are under way on a Desk at once, unless the operator set another number
  (`DESK_STUDIO_TESTS_AT_ONCE`), and one for an agent.

The sample company and the synthetic books the templates are checked against are part of the engine's package
(`engine/desk_engine/studio/sample_data/`, about 360 KB). They are invented, and they are never copied into a
workspace.

## What an operator can set

Each of these is a variable in the engine's environment, read when the engine starts. With nothing set, the value
is the one the Studio was built and tested with. A value that is not a whole number stops the engine with a message
that names the variable. A value outside the range is brought to the nearer end of it, and the log says so.

| What | Variable | Default | Range |
|---|---|---|---|
| A run is ended after | `DESK_STUDIO_RUN_SECONDS` | 86400 (24 hours) | 300 to 604800 (five minutes to a week) |
| A test is ended after | `DESK_STUDIO_TEST_SECONDS` | 3600 (1 hour) | 60 to 86400 |
| The waits before the second and the third try of one time, and of a team's step | `DESK_STUDIO_RETRY_AFTER` | `300,1800` (5 and then 30 minutes) | two numbers of seconds, each 10 to 86400 |
| Steps of one team's run under way at once | `DESK_STUDIO_TEAM_STEPS_AT_ONCE` | 3 | 1 to 12 |
| Tests kept for an agent | `DESK_STUDIO_TESTS_KEPT` | 20 | 1 to 200 |
| Tests under way on a Desk | `DESK_STUDIO_TESTS_AT_ONCE` | 4 | 1 to 32 |

`DESK_STUDIO_TRUSTED_PUBLISHERS` names the publishers of agent files this Desk trusts, each with its Ed25519 public
key: a JSON object (`{"Acme Treasury": "<key>"}`) or `Publisher=key` pairs with commas between them, the key as PEM
or as its 32 bytes in base64url. It is empty unless set, and then no file is shown as signed by anybody. A key that
is not an Ed25519 public key stops the engine at its start, naming the publisher
(`07-agent-configuration-schema.md`, "Signing an agent file").

They are for the whole Desk: a workspace has none of its own. A change holds from the next start. A run that is
under way keeps the last moment it was given when it started, and a try that is waiting keeps its time. Tests
beyond a smaller `DESK_STUDIO_TESTS_KEPT` go when the agent is next tested.

Each test holds a copy of data on disk while it runs ("What a test puts on disk"), so a larger
`DESK_STUDIO_TESTS_AT_ONCE` needs that much more room on the data volume.

The pages and the messages of the Desk say the values that are set. A run or a test that was ended for its time says
the time it had when it started, also after the setting has changed.

## What is fixed

These are constants of the code. There is no setting for any of them.

| What | Value | Where |
|---|---|---|
| How often timetables are read | every 15 seconds | `app.py` |
| "Late" begins at | 5 minutes | `schedule.LATE` |
| Tries of one time | 3 | `schedule.MAX_ATTEMPTS` |
| Steps in a team's plan; steps one step waits for; tries of a step | 12; 6; the first and 2 more | `config.MAX_TEAM_STEPS`, `MAX_NEEDS`, `MAX_RETRIES` |
| Different agents in a plan; the longest chain of steps | 8; 6 | `teams.MAX_AGENTS`, `MAX_DEPTH` |
| A person's sentence or covering words in a plan | 500 characters | `config.MESSAGE_CHARS` |
| A working copy; working copies for one person in one workspace | 64,000 bytes; 40 | `working.MAX_BYTES`, `KEPT` |
| A step the Desk does by itself is tried again after | 30 seconds, then 60 | `workflows.engine.StepBase.retry_delay` |
| Rows a test may copy | 2,000,000 | `sandbox.ROWS_MAX` |
| The note left with a workspace's stop | 200 characters | `governance.NOTE_CHARS` |

## Stopping every agent of the server

`DESK_AGENTS_STOPPED=1` (or `true`) in the engine's environment stops every agent of every workspace on the
server. Nothing starts: no run by hand, no test, no team, and no time of a timetable, which is passed over with the
reason `server_stopped`. What was waiting for a person or for its time when the server came up is ended the first
time the scheduler comes round (within 15 seconds), each owner is told once, and the workspace's audit log has an
`agent.stop.server` entry with the counts. A decision on an agent's approval is refused. Nothing else of the Desk
stops: people sign in, read, import and use the assistant as before.

It is read when the engine starts, so it is set and cleared by restarting it with or without the variable. No page
and no route lifts it, and an admin of a workspace is told that it holds and that it is the operator's. A
workspace's admin also has a stop of their own, for that workspace (`05-permissions-and-governance.md`,
"Governance").

## What there is not

- No stop for one agent but pausing it.
- No limit on how many agents a workspace has, on how many agents of different owners or teams run at the same
  moment, or on how often a timetable may run (a cron expression may name every minute). What one run of a team may
  use is set in its plan, inside bounds that are constants too (`07-agent-configuration-schema.md`): at most 400
  calls of abilities, 5,000,000 tokens of the model and 1,440 minutes.
- No pausing of an agent whose runs keep failing.
