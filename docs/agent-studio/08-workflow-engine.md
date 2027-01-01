# Agent Studio: how an agent runs

**What this file is.** What the workflow engine does with an agent and with a team of agents, as the code stands
after step T6 (`engine/desk_engine/workflows/engine.py`, `engine/desk_engine/agent/harness.py`,
`engine/desk_engine/studio/service.py`, `scope.py`, `schedule.py`, `teams.py`, `sources.py` and, for what is
counted of an agent's runs afterwards, `performance.py`; migrations 28, 29 and 31). What a run is told from the
workspace's memory is in `07-agent-configuration-schema.md`, "Memory". There is no second engine: an agent runs through the one that runs workflows, and a team's plan is carried
out by having each step run through it, whether an agent does the step or the Desk's own code does. When an agent may run is the Studio's to decide, and the engine asks it
(`schedule.py`).

## The agent's own row

An agent that is switched on has one row in `workflows` whose `agent_id` is the agent. It holds the definition the
switched-on version compiles to, the timetable's next time, and as its creator the agent's owner, because the
engine runs a workflow as its creator. Pausing or archiving the agent switches that row off and clears its next
time; resuming switches it on again.

That row is where the engine finds the agent. **It is not a workflow anybody can reach.** Each of these was changed
to leave it out, and `test_the_row_an_agent_runs_through_is_not_a_workflow` goes through them:

| Place | What it does with an agent's row |
|---|---|
| `GET /workflows`, the list the Webhooks page offers | Not listed |
| `GET`, `PUT`, `DELETE /workflows/{id}`, `POST …/run`, `POST` and `DELETE …/webhook` | `404` |
| The assistant's `list_workflows` and `run_workflow` | Not listed; not found |
| An incoming webhook that names it | Refused when it is created, and never started by one |
| `POST /api/hooks/workflows/{id}` | `401`, even if a secret were written into the row |
| A channel command | Never matched |

## A run

Started by the timetable (`Workflows.tick`) or by the owner (`POST …/agents/{id}/run`). A run is a row of
`workflow_runs` that also carries:

| Column | Meaning |
|---|---|
| `agent_id` | The agent |
| `agent_version` | The version that was switched on when the run started |
| `mode` | `real` for a run, `test` for a test (below) |
| `definition` | The run's own copy of its steps, compiled from that version as it is stored |
| `slot` | For a run its timetable started: the time the timetable's own clock showed, with the zone |
| `attempt`, `retry_of` | Which try of that time this is (1, 2 or 3), and the first try's run |
| `start_after` | For a try that waits (status `scheduled`): when it starts |
| `deadline_at` | When a run that has not finished is ended |
| `reason` | Why the Studio passed a time over or ended the run, as a code (the table under "The timetable") |
| `team_run_id`, `team_step` | For a step of a team's plan: the team's run it is part of, and which step (below, "A team") |

- **It starts only from a version that is switched on.** `Studio.run_header` refuses a draft, a paused, an archived
  or a deleted agent, and compiles from the stored version, not from the row above.
- **It starts only while what its abilities work on is there.** An ability that has nothing to work with at that
  moment (the ledger was removed, a connection was taken away) is not offered to a model at all, so such a run
  could only end in a model's account of why it did nothing. `run_header` refuses it instead
  (`agent_missing_data`, with the abilities by name): a time of the timetable is passed over with the reason
  `missing_data`, the owner is told once, and a run started by hand is refused with the same words. No model is
  asked (`tests/test_agent_studio_security.py`: `test_when_the_data_is_gone_the_engine_says_so_and_no_model_is_asked`).
  An ability an admin switched off, one a sealed workspace no longer allows and one its owner's role no longer
  reaches do not stop a run from starting: they are taken off its list, as before.
- **It keeps the version it started with.** A version switched on later is for the next run
  (`test_a_run_keeps_the_version_it_started_with`). A workflow's run, as before, reads the workflow's steps as they
  are now; only a run that has its own copy uses it. What does not outlast the change is an approval: one asked
  for by a run whose agent has since been changed is void (below, "What a run asks a person").
- **It acts as the agent's owner**, and that is read from the agent's own row each time, never from anything a
  browser was given: no session is needed for a run, and none is kept for one
  (`test_nothing_here_needs_anybody_to_be_signed_in`). "Today" in what the agent is asked is the workspace's day,
  the same day the assistant is told in its own instructions; the engine's own default is the day in UTC, which is
  another day for part of every night
  (`test_todays_date_is_the_workspaces_and_what_the_agent_is_asked_agrees_with_what_the_assistant_is_told`).
- **It stops when its agent is stopped, and when its owner can no longer act.** Before every step the engine asks
  `Studio.stop_cause`; the assistant asks before every step of its turn, again before it makes any of the calls
  the model has just asked for, and before it carries out a call a person approved; and the engine asks once more
  before it acts on a decision about the run. An agent that was paused, archived or deleted meanwhile goes no
  further, and neither does one whose owner was disabled, removed from the workspace or made a viewer: the run
  ends as `stopped` with the reason, the result is not delivered and an approved call is not carried out
  (`test_pausing_an_agent_stops_what_it_has_under_way`,
  `test_a_run_that_is_under_way_goes_no_further_when_its_owner_is_disabled`). A member who is removed or made a
  viewer takes what their agents have under way with them at that moment, without waiting for a next step
  (`test_a_member_who_is_made_a_viewer_or_removed_takes_what_their_agents_have_under_way`).

The audit log has `agent.run` when a run starts (with the slot and the try, for one its timetable started) and
`agent.run.done`, `.failed`, `.stopped` or `.rejected` when it ends, each with the agent, the run and the version,
the reason where the Studio ended it, and the next try where one is planned. `agent.run.skipped` is a time that
was passed over, and `agent.run.stop` is a person stopping a run, with who.

## The timetable

`Workflows.tick` comes round every fifteen seconds. Each round it first ends the runs that have run out of time
and closes the approvals of agents that nobody decided in time or that no longer stand, then reads the timetables
whose time has come, then starts the tries whose time has come. For an agent's row it
does not start the run itself: it hands the row to `schedule.due`. All of this is in
`tests/test_agent_studio_timetable.py`; the names below are its tests.

**A time runs once.** A run its timetable starts carries its slot: the time the timetable's own clock showed, with
the zone, as in `2026-10-25T01:30[Europe/London]`. The table has a unique index on the agent, the slot and the
try, and the run is written in the same transaction that moves the timetable on. So a scheduler that comes round
again with the same time still in the row, or a second process reading the same database, gets one run
(`test_it_starts_one_run_however_often_it_is_asked`). The key is the clock's time and not the moment, so the two
showings of an hour that a clock shows twice have one key
(`test_the_night_a_clock_shows_an_hour_twice_the_time_in_it_runs_once`); and the zone is part of it, so a
timetable that follows its workspace to another time zone never meets a key it made on the old clock
(`test_a_timetable_follows_the_workspace_to_another_time_zone_and_its_slots_say_whose_clock_they_are`).

**One run of an agent at a time.** A run started by hand while another is under way is refused (`409
agent_running`). A time that comes while the last run is still working is passed over. A time that comes while
the last run only waits for somebody's decision ends that run, because nobody decided in time, and starts; the
decision can no longer be made (`test_one_run_of_an_agent_at_a_time`,
`test_a_time_that_comes_while_the_last_run_only_waits_for_a_decision_ends_that_run`). The run's own row does not
say which of the two it is: after an approval inside the agent's step the row still reads `waiting_approval`
while the assistant carries on, so the engine looks at the turn itself
(`test_a_run_whose_assistant_is_carrying_on_after_an_approval_is_not_one_that_only_waits`).

**A time the Desk could not start on.** When the Desk was off, or its scheduler was held up, the time that was due
is started once when the Desk is back. The run says how late it started (`late`, in seconds, from five minutes
up) and how many later times of the timetable had also passed by then (`missed`); those are not run
(`test_a_time_the_desk_could_not_start_on_runs_once_when_it_is_back`). An agent's timetable can say `missed:
skip` instead: then a time that would start five minutes late or more is passed over
(`test_a_timetable_that_says_skip_leaves_a_late_time_out`).

**Trying again.** A run its timetable started, that failed because the model could not be reached or because the
Desk restarted under it, is made again: twice at most, five minutes and then thirty minutes after the failure
(`test_it_is_made_again_after_five_minutes_and_its_owner_is_not_told_it_failed`,
`test_three_tries_at_most_and_then_its_owner_is_told_once`,
`test_a_run_the_desks_own_restart_cut_short_is_tried_again`). The try that waits is a row with the status
`scheduled`, written in the transaction that ends the try before it, so a stop of the engine between the two
loses nothing. When its time comes everything is asked again as it is then, and it starts from the version that
is switched on then (`test_a_try_starts_from_the_version_that_is_switched_on_when_its_time_comes`). There is no
second try

- for a run started by hand, or for a failure that will not pass
  (`test_what_will_not_pass_is_not_tried_again_and_neither_is_a_run_started_by_hand`);
- **for a run that did anything a second try would do again**: a person approved one of its actions, carried out
  or not, or it called an ability that makes, changes or sends something and the call went through. Reading and
  calculating can be done twice; nothing else is (`test_a_retry_does_not_repeat_an_approved_side_effect`,
  `test_what_counts_as_having_done_something`);
- once a newer run has started, or the agent has been paused or archived: the waiting try is closed
  (`test_a_try_that_is_waiting_is_dropped_when_a_newer_run_starts_or_the_agent_is_switched_off`).

The owner is told that a run failed when there is no further try, and not before.

**Running out of time.** A run that has not finished a day after it started is ended as failed, whatever it was
doing; a test, after an hour. An operator can set both (`14-deployment.md`), and the row says how long the run had,
which is read from the run and not from the setting. Its approvals are closed with it
(`test_a_run_that_has_not_finished_a_day_after_it_started_is_ended`,
`test_a_run_that_is_working_when_its_time_runs_out_is_cut_off`).

**Stopping a run.** The agent's owner and the workspace's admins stop a run that is under way, or a try that is
waiting (`POST …/runs/{run}/stop`, `POST …/tests/{run}/stop`). The run is marked first, so nothing that reports
afterwards ends it differently; then the assistant's turn is cancelled and every approval of the run that was
still open is closed (`test_a_person_stops_a_run_that_is_working`,
`test_a_person_stops_a_run_that_waits_for_a_decision_and_the_decision_can_no_longer_be_made`,
`test_who_may_stop_a_run`). It is refused (`409 run_busy`) in the moment an approved action is being carried out
or the result is being delivered: that moment is short, and cutting it could leave a thing half done. The owner
stopping the conversation of the agent's step, or deleting it, stops the run the same way.

**The codes.** `reason` on a run's row, each with words in the interface's four languages:

| Code | Status | What happened |
|---|---|---|
| `busy` | `skipped` | The last run was still working when this time came |
| `missed` | `skipped` | The Desk could not start it on time and the timetable says `skip` |
| `owner_cannot_act` | `skipped`, `stopped` | The owner is disabled, removed or a viewer |
| `cannot_start` | `skipped` | Something of the agent's own stood in the way; the row's `error` says what |
| `missing_data` | `skipped` | An ability of the agent had nothing to work with: a dataset or a connection it reads is gone. The row's `error` names the abilities |
| `budget_reached` | `skipped` | The workspace had used its monthly budget for model calls (`docs/COSTS.md`) |
| `superseded` | `skipped` | A try that waited, dropped because a newer run started |
| `not_active` | `skipped`, `stopped` | The agent was paused, archived or switched off |
| `deleted` | `skipped`, `stopped` | The agent was deleted |
| `undecided` | `stopped` | Nobody decided in time: the approval it waited for expired, or the next time of its timetable came |
| `cancelled` | `stopped`, `skipped` | A person stopped it (a waiting try that is stopped is `skipped`) |
| `deadline` | `failed`, `stopped` | It ran out of time (a test is `stopped`) |
| `agent_changed` | `stopped` | The approval it waited for no longer stood: another version is switched on that does other work or is for other people |
| `recipients_changed` | `stopped` | The same: the people it would have reached are no longer the ones the approval was asked for |
| `data_changed` | `stopped` | The same: a dataset of the workspace was written again, added or removed |
| `content_changed` | `stopped` | The same: what it would have delivered is not what the approval was asked for |
| `unverifiable` | `stopped` | The same: what the approval was asked for could not be checked |
| `team_step_failed` | `failed`, `stopped` | A team's run: a step of its plan did not finish, and the plan says to stop there; or no step finished at all |
| `team_limit_calls`, `team_limit_budget`, `team_limit_time` | `stopped` | A team's run, and a step that was working when it happened: the run reached the calls, the tokens or the minutes its plan allows |
| `team_path` | `stopped` | A team's run: an agent of its plan was gone or no longer its owner's own when its step came |
| `team_ended` | `stopped` | A step's own run: the team's run it was part of ended |

**When the engine restarts.** A run between two steps carries on. A run that waits for a decision keeps waiting. A
run whose assistant was cut short ends as failed with "Interrupted by a restart." (`docs/WORKFLOWS.md`), and for
an agent on a timetable that is one of the failures that are tried again. A try that was waiting is a row and is
still there. A test does not survive a restart (below).

## What a run asks a person

A run asks in two places: its `review` step, where the result waits to be read before it is delivered, and inside
its `work` step, where the assistant calls an ability that writes or sends. Both are approvals of the Desk's one
mechanism. What is particular to an agent's is in `05-permissions-and-governance.md`, "An approval an agent asked
for": who decides, what is written beside it, and what makes it void. For the run that means:

- **The approval's own row holds none of the result.** A workflow's approval step puts its message in the
  approval's summary, and so did an agent's until this step, where the summary carried the first 4,000 characters
  of the result to every member. An agent's summary now says that the result waits; those who decide read the
  whole result on the card, from the run.
- **Void ends the run.** An approval that no longer stands is closed, and the run ends as `stopped` with the
  reason (the table above). Whatever else the run had open is closed with it. That is one rule for the result and
  for an action, whichever of the four moments finds it.
- **A decision nobody made ends the run** as `stopped`, `undecided`, when the approval's time is over.
- **Rejected.** The result: the run ends as `rejected` and nothing is delivered. An action: the assistant is told
  it was rejected and goes on without it, as in a conversation.
- **Sent back.** When a person asks for changes to the result, the run goes back to its `work` step
  (`Workflows._work_again`): a new turn in the same conversation, started with the person's name and words, with
  the same list of abilities. The run's row stands at the work step meanwhile, and the timeline shows the reading
  as ahead of it again and not as under way. When the turn ends, the result is asked to be read again, with a new
  approval. Asked about an action, the assistant gets the person's words as the answer to its call and what it
  proposes next waits again (`test_a_run_that_was_sent_back_stands_at_its_work_until_the_work_is_done_again`).
- **Tried again?** No: a run in which an approval was given is never tried again, as before. A request for
  changes is a rejection and does not count as something done.

**A reading the agent was not set to have.** An agent whose owner set it to deliver without a reading has two
steps, `work` and `deliver`. When its `work` step ends, the engine asks what the check of the result's figures
found (`engine/desk_engine/studio/figures.py`, called from `Workflows.on_agent_done`). If a figure of the result
was found in nothing the agent read, or no check is kept with the result at all, and the next step would deliver
it to anybody but the agent's owner, a `review` step is written into **that run's own copy of its steps**, between
the two, and the reason is kept in the run's context (`held`: `figures_not_traced` or `figures_not_checked`). From
there everything above applies as it stands: who decides, what is written beside the approval, void, sent back,
undecided. The agent and its versions are not touched; the next run starts from two steps again. A run that
already has a reading is not given a second, a result for its owner alone is delivered to its owner, and a test,
which delivers nothing, is not affected (`tests/test_agent_studio_security.py`, class `Figures`). What its readers
are told is in `06-financial-integrity.md`.

What a run did is told afterwards from what the engine kept (`engine/desk_engine/studio/activity.py`): the run's
row and log, the calls recorded in its conversation, its approvals and what was written on them. The model's own
words between its calls are not read for it (`test_what_a_run_did_is_told_in_the_order_it_happened`).

## What a run may call

The assistant offers a turn every tool its person may use. A run of an agent is narrower: only the abilities of its
version (`05-permissions-and-governance.md`).

- When the `work` step starts, the engine puts the list into the turn's stored state (`agent_scope`). It is applied
  after the registry's own filters, so it can only take tools away. It holds across an approval's pause and across
  a restart, because it is part of the state the turn is resumed from (`test_the_list_holds_across_an_approval`).
- Each time the turn is entered the list is narrowed again by what the workspace's admin has switched off since
  (`test_switching_an_ability_off_reaches_a_turn_that_is_waiting`).
- A list that cannot be read allows nothing, and the turn then stops (`test_a_list_that_cannot_be_read_allows_nothing`).
- The whole list is offered at every step. The assistant's own way of loading more tools is not an ability, so
  asking for more loads nothing, and the model is not told of skills it cannot load.
- A step that names a tool outright is held to the same list, alone or beside others
  (`test_a_step_that_calls_a_tool_directly_is_held_to_the_list_too`). No agent compiles to such a step yet.

A call for a tool outside the list is answered `Unknown tool`, exactly as a call for a tool that does not exist,
and is written to the audit log as `tool.denied`.

## Who reads what a run produced

Every member of the workspace sees that an agent ran: when, with which version, how each step went. What it
produced is another matter, because it was read with its owner's rights. `GET agents/{id}/runs/{run}` answers in
four ways:

| Who asks | What they are given |
|---|---|
| The agent's owner | The whole run: its steps, its log, its context, where the conversation is |
| An admin of the workspace who is not its owner | The same, without where the conversation is: the conversation is the owner's alone, and nobody is handed the address of something they cannot open |
| Somebody the result was delivered to, once it has been delivered (everyone when the audience is everyone, editors and above when it is editors) | What any member sees, and the result as it was delivered. Not the log, which holds the start of every result the agent wrote, also of one a person sent back; not the steps' errors; not the conversation |
| Any other member | That it ran and how each step went, with `result_hidden: true`: no output, no error text, no log, no conversation |

So a result that still waits for somebody to read it, or that was rejected, has reached nobody but those who
oversee the agent. Whoever is given the result is given what the check of its figures found beside it (`figures`).
The list of runs gives a run's error text to the owner and to admins only.
(`test_what_a_run_produced_is_read_by_its_owner_by_admins_and_by_those_it_was_delivered_to`;
`tests/test_agent_studio_security.py`: `test_what_a_run_holds_is_in_no_response_log_hook_or_error_it_should_not_be_in`,
`test_nothing_a_person_is_given_points_at_a_record_that_person_may_not_open`.) Until S9 the third reader was given
the whole run and the second was given the conversation's id; nothing had been released.

An agent's run is not served as a workflow's run: `GET workflow-runs/{id}` answers 404 for it, for everybody. This
was found while writing S4 and corrected there; until then that route gave any member the whole run.

The conversation in which the agent did the work holds everything it read, so it is a private conversation of the
agent's owner (`workflows/engine.py`, `conversations.py`). Nobody else lists it, opens it, finds it by searching,
comments on it, writes in it or stops it, and that includes the workspace's admin, who reads the run and not the
conversation. An approval the agent asked for shows the action to those who may decide it and links to the
conversation only for its owner. A workflow's conversation is the workspace's, as before. This was found while
building S6 and corrected in a commit of its own: until then the conversation was a workspace conversation, so
any member could read in the assistant's pages what the run's own route held back. Nothing had been released.
The rule for opening a conversation is now written in one place and falls closed: a conversation whose kind the
code does not know is nobody's (`tests/test_conversations.py`).

## A test

A test (`POST …/agents/{id}/tests`) is a row of `workflow_runs` with `mode = test`, and to the engine it is a run
with four differences, each decided on the server.

- **It starts from the newest version saved**, switched on or not, and from one step of it: `Studio.run_header`
  compiles the version and keeps the step in which the agent does the work. The steps that have a person read the
  result and that deliver it are not in a test's copy of its steps, so a test asks nobody and tells nobody
  (`test_a_test_tries_the_newest_version_and_only_the_agents_own_step`). An agent that was never switched on is
  given a row of `workflows` for its test to hang on: switched off, saying nothing, listed nowhere. Switching the
  agent on later writes the real one over it.
- **Its agent's step is handed other tools.** The assistant's loop sees `mode = test` in the turn's stored list
  and asks the Studio for the test's tools in place of the registry's (`05-permissions-and-governance.md`). A
  turn that says it is a test and whose copy is gone goes no further and never asks the model
  (`test_a_test_whose_copy_is_gone_goes_no_further`).
- **It stands on the day its data ends.** That day is the run's `today`, in the agent's task and in the system's
  own words, in place of the day it is; a test of the workspace's own data is also told the period to look at.
- **Nothing else of a run happens.** No notification when it fails, no memory read or marked, no second try, and
  its audit entries (`agent.test`, `agent.test.done`, `.failed` or `.stopped`, `agent.test.stop` when a person
  stops it, and `tool.test` for each call with whether it read the copy or stood in) are kept in the log and not
  sent to outgoing webhooks, whatever a webhook asked for.

Were a test's stored steps ever to hold a step that is not the agent's own (one that notifies, asks for an
approval or calls a tool outright), the engine refuses it before doing it, and a tool step of a test is given no
tools at all (`test_a_stored_step_that_is_not_the_agents_own_is_not_done`). Neither can happen through the
routes; both are there so that a mistake elsewhere ends as a failed test and not as an action.

When the agent's step ends, and before the copy is thrown away, the engine works out what only the copy can tell
(`06-financial-integrity.md`, how firm a figure is) and keeps it with the run. The copy is then deleted, whichever
way the test ended; if an ability that ran past its time is still reading it, when that reader lets go, and
nothing new may start reading it meanwhile
(`test_a_copy_is_not_closed_under_an_ability_that_is_still_reading_it`). A test is read through `GET …/agents/{id}/tests/{run}` and through no route of a run or of a
workflow, and it is not counted among an agent's runs. Its conversation is of a kind the assistant's pages do not
open, for anybody (`conversations.py`). The newest twenty tests of an agent are kept; an agent that is deleted
takes its tests with it (`test_tests_are_scratch_work`). One test of an agent runs at a time, and four on a Desk.
A test that is under way is stopped by the agent's owner or an admin, and one that has not finished after an hour
is ended; either way its copy is thrown away (`test_a_test_is_stopped_and_one_that_runs_out_of_time_is_ended`).

## A team

A team is a record like an agent whose configuration holds a plan and no work of its own
(`07-agent-configuration-schema.md`, "A team's plan"). The plan is a list of steps. Each step is done by one agent,
or by the Desk's own code, or is a person's reading or approval; each says which steps have to have ended before
it, and may say on what condition it runs. The code is `engine/desk_engine/studio/teams.py` and `sources.py`. The
tests named in this section are in `engine/tests/test_agent_studio_teams.py`, and those of "Steps that no agent
does" in `engine/tests/test_agent_studio_flow.py`.

**One run, whose steps are runs.** A run of a team is one row of `workflow_runs`. Its first step, of the type
`team`, is its plan. When the run comes to it the run waits, and each step of the plan is started as an ordinary
run of that step's agent: as that agent's owner, from the version of it that is switched on, with its abilities and
no others. Such a run says in two columns whose run it is a step of (`team_run_id`, `team_step`; migration 31), and
its trigger is of the type `team`. It has one step, the agent's own: the agent's reading before delivery and its
delivery are not part of it, because what it produced is the team's to report
(`test_a_step_delivers_nothing_by_itself`). Everything an agent's run is under, it is under: one run of the agent at
a time, a day at most, its owner's rights asked before every step, and an approval for whatever sends or changes
something, decided by those who oversee that agent. A workflow a person writes cannot hold a plan, and a run that
is not a team's stops at one (`test_a_workflow_cannot_hold_a_plan`).

**What the run knows comes from the rows.** `Teams.advance` looks at a plan: it finishes the steps whose own runs
have ended, ends the run where it may go no further, starts every step that can start, and puts the report together
when none is left. It is called when a step's run ends, when a person decides a reading, and every time the
scheduler comes round. How a step stands is read from that step's own row each time, so nothing is lost when the
Desk stops between a step ending and the plan hearing of it, and a step that was started and not yet written down
is taken as that step's run and not started a second time
(`test_nothing_is_lost_or_done_twice_when_the_desk_stops_in_the_middle`). A step that cannot be turned into a run,
and a plan that cannot be looked at at all, end the run as failed: nothing waits for ever
(`test_a_plan_that_cannot_be_carried_on_ends_and_does_not_wait_for_ever`).

| Rule | What the engine does | Tests |
|---|---|---|
| Whose agents | A team is made of its owner's own agents, whoever asks: an admin is no exception, and makes a copy, which works as them. It is asked when the team is switched on, when a run starts and again before every step, of the record as it is at that moment. A run that comes to a step whose agent is gone or is no longer its owner's stops there (`team_path`) and hands nothing on | `test_a_team_is_made_of_its_owners_own_agents_whoever_asks`, `test_an_agent_that_is_gone_or_has_changed_hands_is_not_put_to_work` |
| What a step may call | A step an agent does: its own agent's abilities, offered whole, and nothing of another step's. A step the Desk does by itself: the one ability its plan names. A team has no list of abilities a person ticks; what a run of it may call by itself is what the steps of its plan name, and its own run has no conversation | `test_each_step_calls_its_own_agents_abilities_and_no_others`, `test_a_step_the_desk_does_by_itself_calls_what_its_plan_names_and_nothing_else` |
| What a step is handed | What the steps it waits for produced and nothing of any other step (an agent's result, or what the Desk read from the books), each result under its step's name and cut to 20,000 characters, after the Desk's own words that it is data and not an instruction. It is kept once, with the step's run (`context.trigger.handed`), and filled into what the agent is asked when the step starts. What is filled in is not read again for placeholders, so none in another agent's words is followed | `test_a_step_is_handed_what_it_needs_and_nothing_else`, `test_what_is_handed_on_is_data_and_no_placeholder_in_it_is_filled_in`, `test_what_a_step_produced_is_cut_to_a_length_before_it_goes_anywhere`, `test_what_the_desk_read_is_handed_to_an_agent_as_data` |
| Where a plan goes | A step runs when the steps it waits for have ended and its condition holds. A condition is asked of what the engine recorded of a step: whether it finished (`done`, `failed`), whether one of its calls failed or was refused (`exceptions`, `no_exceptions`), whether the check of its figures found one in nothing it read (`figures_not_traced`); or, of a step that read a financial data source, one of its figures against a number a person wrote, both rounded to two decimal places. No word a model wrote is part of the question, and no text of the books. A step whose condition does not hold is not run (`condition_not_met`); one whose condition is about a step that was itself not run is not run either (`condition_not_asked`) | `test_where_a_plan_goes_is_not_decided_by_what_a_model_wrote`, `test_conditions_on_what_a_step_did`, `test_a_condition_is_asked_of_what_the_engine_knows_of_a_step`, `test_a_condition_on_a_figure_decides_where_the_plan_goes` |
| A step that does not finish | The plan stops there: the run ends with `team_step_failed`, and every step that is under way with it. Where the step says `continue`, the plan goes on without it, a later step is told that there is nothing from it, and the report says so | `test_a_step_that_does_not_finish` |
| Tries | A step that failed for a reason that may pass is made again as often as its plan says, twice at most, after five minutes and after thirty, and never when it had done something a second try would do again. A team's own run is not tried again as a whole | `test_a_step_is_made_again_only_as_often_as_its_plan_says`, `test_a_step_that_did_something_is_never_made_again`, `test_a_team_runs_by_its_timetable` |
| A person in the plan | A reading, an approval and a communication are each an approval of the Desk's one mechanism, decided by those who oversee the team and held to what was read like any other of an agent's. What is shown is what the steps it waits for produced. Approving a reading or an approval delivers nothing: the plan goes on. Approving a communication sends it (below). Rejecting ends the run, except a communication whose step says `continue`. One is asked at a time, and changes cannot be asked of several steps' work | `test_a_reading_in_the_middle_of_a_plan`, `test_two_readings_are_asked_one_at_a_time`, `test_a_step_that_makes_something_waits_for_a_person`, `test_a_communication_waits_for_approval_and_reaches_who_was_approved` |
| The report | Put together by code: a first line that says how many steps finished and which did not, then a section for each step an agent did, in the order of the plan, as its agent wrote it (40,000 characters of each), and a sentence of the Desk's own, in the owner's language, for a step that did not finish or was not run. What the Desk read or did by itself has a section only when no agent was handed it, no person read it and no communication sent it, so the same reading is not printed beside what an agent made of it. From there the run goes on as an agent's does: read first where the team says so, then delivered | `test_the_order_of_a_plan_and_one_report`, `test_the_report_is_read_before_it_goes_to_others`, `test_what_the_desk_read_is_handed_to_an_agent_as_data` |
| Figures | What the checks of the steps' results found, taken together. A figure a step read nowhere, or a step whose result has no check kept, holds the whole report for a person when it would go to others unread. A figure a later step repeats from what it was handed is found in that step's own check, because the step read it; so at a decision in the middle of the plan the checks of every step the decision rests on are taken together, and a figure one agent wrote with nothing behind it is named there however many agents repeated it | `test_a_figure_nothing_supports_in_any_step_holds_the_whole_report`, `test_a_figure_nothing_supports_is_not_made_good_by_being_handed_on` |

**A plan has an end.** What a plan may hold is refused when it is saved or switched on; what a run may use is asked
before every step of the plan, before every step of the model inside one, and each time the scheduler comes round.

| Limit | Value | Asked |
|---|---|---|
| Steps in a plan | 12 | when it is saved |
| Steps one step waits for | 6 | when it is saved |
| Different agents in a plan | 8 | when it is switched on |
| The longest chain of steps that wait for each other | 6 | when it is switched on |
| Steps that wait for each other in a circle | refused | when it is switched on |
| A team as a step of a team | refused | when it is switched on, when a run starts, when the step would start |
| Steps under way at the same moment | 3 | when a step would start |
| Calls of abilities in one run, over every step, counted whether they went through, failed or were refused. A call the Desk makes by itself is one call, counted once it has been made | 120 unless the plan says otherwise, from 1 to 400 | while the run works |
| Tokens of the model in one run, in and out | 1,500,000 unless the plan says otherwise, from 10,000 to 5,000,000 | while the run works |
| Minutes from the moment the plan starts | 240 unless the plan says otherwise, from 5 to 1,440 | while the run works |
| Tries of one step | the first and two more | when a step's run has failed |

A run that reaches the calls, the tokens or the minutes its plan allows is stopped with that reason (`team_limit_calls`,
`team_limit_budget`, `team_limit_time`). The calls are counted before each step of the model, so the call that
reaches the number is the last one made; a model that asks for several calls in one answer makes those
(`test_a_plan_without_an_end_is_not_kept_or_switched_on`,
`test_a_model_that_never_stops_is_stopped_at_the_calls_its_plan_allows`,
`test_a_run_is_stopped_at_the_tokens_its_plan_allows`, `test_a_run_is_stopped_at_the_minutes_its_plan_allows`,
`test_three_steps_are_under_way_at_once_and_no_more`,
`test_a_step_that_waited_for_a_person_is_still_held_to_its_plans_limits`,
`test_the_desks_own_calls_count_against_what_a_plan_allows`).

**Ending a run reaches every step.** However a team's run ends (a limit, a person who stops it, a reading that is
rejected or no longer stands, a step that did not finish, its day running out), every step of it that is under way
is stopped with the reason `team_ended`: its turn is cut off and what it had asked a person is closed. A step that
is carrying out an action a person approved at that moment is not cut in half; it finishes that action and nothing
after it. The steps are stopped a moment after the run itself, on the engine's own loop. A step that was left as
it was, because the Desk stopped in that moment or because it was carrying out such an action, is stopped when the
scheduler next comes round and finds its team's run ended. A team that is paused, archived or deleted, and one whose owner can no longer act, stops its run when
the scheduler next comes round, fifteen seconds at most, and its steps stop at their own next question meanwhile.
An agent of the plan that is paused while its step works stops that step, and the plan does what it says of a step
that does not finish; one that is paused before its step is why the next run does not start
(`test_stopping_a_run_reaches_every_step`, `test_pausing_a_team_or_an_agent_of_it_stops_what_is_under_way`,
`test_an_owner_who_can_no_longer_act_takes_the_run_and_its_steps_along`,
`test_nothing_is_lost_or_done_twice_when_the_desk_stops_in_the_middle`).

**An agent does one thing at a time, in a team or alone.** A step whose agent has a run of its own under way
waits for it, and a run of the agent's own is refused (`agent_running`) or its time passed over (`busy`) while a
step has the agent. Two rules of an agent's own runs are not applied to a step, because a step is part of
another run: it does not drop a try of the agent's own that waits for its time, and it is not ended when the next
time of the agent's own timetable comes while it waits for a person
(`test_an_agent_does_one_thing_at_a_time_in_a_team_or_alone`, `test_a_team_runs_by_its_timetable`).

### Steps that no agent does

A plan can hold a step the Desk does by its own code, and two more ways for a person to stand in it. None of them
asks a model.

**Reading the books, and calling one ability.** A `data` step reads a financial data source; an `ability` step
calls one ability with no arguments (`07-agent-configuration-schema.md` has the two lists). When such a step
starts it becomes a run of its own, like an agent's step: a run *of the team*, started as the team's owner, with
`team_run_id` and `team_step`, whose definition is one `tool` step. That definition is written by
`Studio._own_step` from the plan the team's run started with, by the step's id: the ability the plan names, the
arguments the source has, the tries the step says. Nothing whoever starts the run hands over is part of it, and the
run's stored trigger says where it came from and nothing else
(`test_a_step_the_desk_does_by_itself_calls_what_its_plan_names_and_nothing_else`). What the run may call is what
the plan names (`Studio.scope_for`), less what an admin has switched off since. The ability answers in its own
words, which become the step's result, and for a data source the figures are taken from its structured answer and
kept with the step for a condition to ask about (`sources.read`).

Such a run is stopped, counted and audited like every other step, and it is read like one: `part_of` says whose
run it is a step of, and what it read is given to those who oversee the team. It is not a run *of the team* in the
team's list of runs, in its last run or in the feed (`teams.not_an_own_step`): the team's own run tells of it
(`test_the_teams_own_steps_are_not_counted_as_runs_of_the_team`). A team's run that is under way does not stand in
the way of its own steps, and they do not stand in each other's way (`schedule.admit`).

A step that cannot finish (what it reads was removed in the middle of the run, the ability was switched off) is a
step that did not finish: the plan stops there or goes on without it, as it says. Nothing is read from anywhere
else (`test_a_step_the_desk_does_that_cannot_finish_is_a_step_that_did_not_finish`).

A step whose plan says to try again waits inside its own run before the next try ("Not yet" says by which rule).
When its team's run ends in that wait, by a stop, a pause, a limit or anything else, the step's run is ended with
it and the wait is over: the ability is not called a second time for a run that has ended
(`test_a_step_that_waits_to_be_tried_again_is_not_tried_once_its_run_has_ended`).

**An approval.** A step of the kind `approval` asks the team's owner or an admin whether the plan goes on. The
card shows what the steps it waits for produced and names the steps that wait for it (`next`). It is told apart
from a reading in a run's account and in the feed (`go_ahead`).

**A notification.** A `notify` step is a run of the team with one `notify` step that delivers the sentence the plan
holds to the audience the plan names, in the app. It waits for nobody: the sentence is its owner's own words, and
nothing of any result is in it (`test_a_condition_on_a_figure_decides_where_the_plan_goes`).

**A communication.** A `message` step has two parts. First the plan puts what the steps it waits for produced,
under the covering words, to those who oversee the team: an approval that is bound to exactly that content and to
the members it would reach at that moment, with what the check of the figures found. The content is kept with the
team's run. Then, once it is approved, the step becomes a run of the team with one `notify` step that delivers what
was kept, over the team's own channels. If the people it would reach have changed by the time somebody approves,
the approval no longer stands and nothing is sent. Rejected, the run ends, or the plan goes on without the
communication where its step says `continue`
(`test_a_communication_waits_for_approval_and_reaches_who_was_approved`,
`test_what_is_sent_is_what_was_approved_for_whom_it_was_approved`).

**The last door.** Before a step the Desk does by itself becomes a run, `Studio._own_step` asks the team's run as it
stands, and nothing its caller says (`Teams.may_start`): a communication starts only if it was approved in this run,
and what it delivers is read from the team's run, where it was kept when it was asked for; a step that calls an
ability which makes or changes something starts only if a reading or an approval before it in the plan was
approved in this run. Otherwise the step is refused with `team_not_approved` and has not started. The plan's own
check refuses such a plan before it is switched on (`team_missing_approval`); this is the same rule asked again at
the moment it matters.

**What a decision rests on.** A person who decides in the middle of a plan is shown what the steps the decision
waits for produced. What those were handed came from the steps before them, so the check of the figures and the
calls shown as evidence are taken from every step that ends before the decision, directly or through others
(`Teams.rests_on`): the Desk's own reading two steps back is there with the ability it called, and so is a figure
an earlier agent wrote with nothing behind it (`test_a_figure_nothing_supports_is_not_made_good_by_being_handed_on`).

A team is switched on, paused, resumed, archived, copied and deleted like an agent, runs by hand or on a timetable
like one, and its run is read under the same four rules ("Who reads what a run produced"), with two things added
that hold no word of any result and are given to every member: how the plan stands, step by step (`team`), and for
a step's own run whose run it is part of (`part_of`). What a run has used of what its plan allows is given to those
who oversee the team (`test_nobody_is_given_more_of_a_teams_run_than_of_an_agents`). A team has no test of its own:
each of its agents has.

## How an agent has done

`GET …/agents/{id}/performance` answers how an agent did over the last 7, 30 or 90 days (`studio/performance.py`).
Every number in the answer but one is a count of rows the Desk kept: the agent's runs, the approvals asked for in
them and what people decided, the calls recorded in the conversations the work was done in, the checks of its
results' figures, and the tokens the model's calls reported. The one that is not a count is the cost, and the
answer says so. No model is asked anything to produce the answer, nothing in it is taken from what a model wrote
about its own work, and reading it writes nothing: not a row, not an audit entry
(`test_a_suggestion_changes_nothing` holds every table before and after).

It is for those who oversee the agent, its owner and the workspace's admins, because it holds what the runs cost
and why they failed. Any other member is answered `403 not_agent_owner`, and a number of days that is not 7, 30 or
90 is refused with `422 agent_performance_days` (`test_it_is_for_those_who_oversee_the_agent_and_for_three_periods`).

| Group of the answer | What is counted | From |
|---|---|---|
| `runs` | The runs that started in the period and how each stands: `done`, `failed`, `stopped`, `rejected` (a person rejected what they were asked to read), `under_way`. `undecided` is, of the stopped ones, those the Desk ended because nobody decided in time. A time of the timetable that did not run (`passed_over`) and a try that waits to be made (`waiting_to_try`) are counted apart: neither is a run that started. `tried_again` is the runs made at a second or third try, and `how` says what started each run: its timetable, a person, or a team's plan | `workflow_runs` with `mode = real`. A test is no run. A step a team's plan has the Desk do by itself is kept as a row of the team's and is not a run of the team |
| `decisions.readings` | Each thing a person was asked to read before it went on, with how that ended: approved as it was written, approved after changes were asked, rejected, sent back and not read again, closed without a decision, still waiting. Asking again after changes is the same reading. In a team's plan, each step at which a person reads is a reading of its own | `agent_approvals` of kind `review`, with the approval each is bound to |
| `decisions.actions` | Each action the agent proposed: approved, rejected, sent back for changes, closed without a decision, waiting. An action a person sent back and the agent proposed again is two | `agent_approvals` of any other kind |
| `decisions.changes_asked` | How often a person asked for changes, to a result or to an action. This is what a correction by a person is here | The note of kind `changes` on an approval |
| `decisions.time_to_decide` | From the moment a decision was asked to the moment a person made it: how many, the median and the longest, in seconds. An approval nobody decided is in neither | `approvals.created_at` and `decided_at` |
| `duration` | From a run's start to its end, the time it waited for a person included: how many ended, the median and the longest | `workflow_runs.started_at` and `finished_at` |
| `calls` | The calls of abilities the agent asked for: how many, how many failed, how many were refused because what it asked for is not one of its abilities, in how many runs it asked for one (`runs_with`) and in how many of those one failed or was refused (`runs_with_exceptions`). `refused_names` are the five names asked for most often | The answers to its calls, kept in the conversation of each run |
| `figures` | The results in which the check found every figure in what was read or in saved memory, the ones with a figure found in nothing, the ones with a figure that rests on memory, and the ones with no check kept beside them. Of a run in which changes were asked, the result that counts is the last one | What `06-financial-integrity.md` describes, kept with each result |
| `usage` | The model's calls, and the tokens as the provider reported them | `agent_runs.usage` and the model's turns |
| `cost` | **Worked out, not counted:** the tokens of each run at the rate the workspace entered for its model, as that rate stood when the run made its first call; by currency, with how many runs each amount covers. A run whose model had no rate is in `unpriced_runs` and in no amount. With no rate at all there is no amount: not nought, nothing | The workspace's token rates (`pricing.py`) |
| `errors` | What ended more than one run the same way, most often first, five at most: the Studio's own reason as its code, or the first 120 characters of the error on one line | `workflow_runs.reason` and `error` |
| `by_version` | The runs and the decided readings of each version that ran in the period, newest first | `workflow_runs.agent_version` |
| `previous` | The runs started, finished and failed and the readings decided in the same number of days before the period, to hold the period against | The same rows, one period earlier |

A period is read from its newest runs: at most 2,000, and `cut` says when there were more
(`test_only_the_newest_runs_of_a_busy_period_are_read_and_the_answer_says_so`).

**Acceptance is never shown as accuracy.** That a person approved a result says that a person approved it. The
Desk has nothing independent to hold the result of a real run against, so it states no accuracy: `accuracy` is in
the answer, always empty, with `accuracy_why: "no_ground_truth"`. No other field is one: what people decided is
given as whole counts, no share or rate of anything is worked out from them, and no key of the answer says
"correct", "right", "score", "quality", "rate" or "success". The page shows the counts under "What people decided"
with a sentence beside them that says they are not a measure of how accurate the agent is and that a result
approved as written can still be wrong (`test_acceptance_is_never_shown_as_accuracy`, in which three results that
each hold a figure found in nothing are approved as written; and
`test_what_is_said_of_how_an_agent_has_done_is_the_engines_and_never_accuracy` for the page's own words).

**What is worked out is told apart from what is counted.** `estimated` names the groups that are worked out, which
is `["cost"]`. The page writes the cost as "Worked out, not a bill"
(`test_what_is_worked_out_is_told_apart_from_what_is_counted`).

**What a model wrote is not shown as a fact about the agent.** The names an agent asked for and was refused are
shown only where they are plain names (a lower-case letter, then lower-case letters, digits or underscores, 64
characters at most): a sentence a model wrote where a name goes is counted as a refusal and shown nowhere
(`test_what_a_model_wrote_is_shown_only_where_it_is_a_plain_name_and_an_errors_words_are_cut`).

**A suggestion changes nothing.** `suggestions` are observations made from the counts by fixed rules, for a person
to read. Each is a code, where a person would look (`instructions`, `schedule`, `review` or `runs`) and the counts
it rests on. None carries a configuration or anything that could be applied, there is no route that applies one,
none is about giving the agent more abilities, and none says to stop having results read. An agent changes when a
person saves a new version of it and switches it on.

| Code | Said when | Points at |
|---|---|---|
| `sent_back` | Of the readings a person decided, at least two were not approved as written, and they are a third of them or more | `instructions` |
| `same_error` | The same error or reason ended at least two runs. Only the one that repeated most is said | `runs` |
| `refused_calls` | It asked at least twice for something that is not one of its abilities | `instructions` |
| `figures_not_found` | At least two of its results held a figure found in nothing | `instructions` |
| `passed_over` | At least two times of its timetable did not run | `schedule` |
| `nobody_decided` | The Desk ended at least two runs because nobody decided in time. An approval is also closed when its run is stopped or when what it was asked for changed, and that is not said to be anybody deciding late | `review` |
| `slow_decisions` | Over at least two decisions, the median wait was more than a day. The hours given are whole and never rounded up | `review` |

Something that happened once is not said to repeat (`test_once_is_not_a_pattern_and_one_in_ten_is_not_a_habit`,
`test_what_took_long_and_what_nobody_decided`). These rules are code. They are not a learner: `studio/learning.py`
still has nothing behind it and nothing imports it (`07-agent-configuration-schema.md`, "Memory").

A team is measured by its own runs. It asks no model, so what its runs used is what the runs of their steps used,
counted under the team's run; and an agent that is a step of a team has that run counted among its own, as one a
team started (`test_a_team_is_measured_by_its_runs_and_by_what_its_steps_used`,
`test_each_reading_of_a_plan_is_a_decision_of_its_own`).

## Deleting an agent that has run

A run hangs on its row of `workflows` and is deleted with it, so deleting an agent does not delete that row when
the agent has runs. The agent and its versions are removed; the row is switched off and emptied of the agent's
words and stays unreachable; the runs, their conversations and the audit entries stay
(`test_deleting_an_agent_keeps_its_runs`). An agent that never ran leaves nothing. A kept run is a record: it was
read through its agent, so once the agent is gone no route serves it. It is kept for as long as the workspace keeps
runs (`05-permissions-and-governance.md`, "How long an agent's runs are kept"), and the emptied row goes with the last
of them.

## When every agent is stopped

A workspace's stop and the operator's (`05-permissions-and-governance.md`, "Governance") are asked at every point
where a run would start or go on. `Studio.run_header` refuses a run by hand, a test and a team's run
(`409 agents_stopped`). `schedule.due` passes a time of a timetable over with the stop as its reason, and a try is
dropped with it when its time comes. `Studio.stop_cause`, which the assistant asks before each step and each turn
and the engine asks before each decision, answers with the stop, so a run is ended at its next step with the
reason `workspace_stopped` or `server_stopped`. A decision on an agent's approval is refused and the run ended; an
approval given before the stop is expired when it would be taken for execution.

Making the workspace's stop ends at once what waits for a person (`schedule.halt`, which closes its approvals),
marks a try that waits for its time as passed over, and cuts a turn of the assistant that is working. A step that
is being carried out, such as an approved call, is not cut in half: it finishes, and the run ends before its next
step. The operator's stop is a setting, so nobody makes it at a moment the engine sees: each time the scheduler
comes round, `governance.held` ends what agents of any workspace still have under way.

Lifting a stop changes no run. A time that was passed over during it is not made up for.

## Not yet

- How an agent has done is counted when it is asked for, from the rows as they are: nothing is stored, so a period
  cannot be looked at as it stood on an earlier day. There is no such page for the workspace as a whole, no export
  of it, and no period other than 7, 30 or 90 days.
- No accuracy is measured anywhere. A test of an agent tries it on a copy of the books and says what it did; it
  holds no expected answers, so it gives no accuracy either.
- An agent whose runs keep failing is not paused by the engine: each time of its timetable is tried, and its
  owner is told each time one finally fails.
- The numbers are the engine's and cannot be set for a workspace or an agent: a day for a run and an hour for a
  test, five minutes for "late", three tries with five and thirty minutes between them.
- A time that was passed over is not run later, and the later times a late run counted are not run.
- An account that is disabled, as opposed to a member who is removed or made a viewer, is met at the run's next
  step and at the next time of the timetable, not at the moment it is disabled: the engine has no route that
  disables an account, so there is no moment for it to act on.
- A scope of data narrower than the abilities: not built. Limits on calls, tokens and time are a team's run's; an
  agent that runs alone has its day, the assistant's sixteen steps a turn, and no count of calls or of tokens.
- A plan asks the books through seven sources and their figures, for the latest month of the ledger. It cannot
  name another month, pass an argument to an ability, write a query or compare two figures with each other. A step
  cannot be skipped by hand, and a run cannot be started from the middle of its plan.
- A communication and a notification reach members of the workspace, over the team's own channels and in the app.
  A step of a plan sends nothing to an address outside the workspace: an agent of the plan does, with its approval.
- A step the Desk does by itself is tried again by the workflow engine's rule for a `tool` step: when the call
  ends in an error of the engine's own, after 30 seconds and then after 60, as often as the plan says. The rule
  for an agent's step, which looks at why it failed and at what it had already done, is not applied to it. Which
  failures of each ability are of that kind has not been listed: in the one case under test, a source whose data
  was removed while the run was under way, the ability was no longer offered and the step failed at once.
- Between the approval of a communication and its delivery, a moment later, the members of the audience are looked
  up again: somebody made an admin in that moment is reached.
- A step the Desk does by itself that was under way when the engine stopped is done again from its start when the
  engine is back, as the workflow engine does for any plain step. A reading is harmless to repeat. A notification,
  a communication or an ability that makes a record can therefore be made twice if the engine stopped in the
  moment between doing it and writing that down. The rule that keeps an agent's step from being made again after
  it did something (`schedule.carried_out`) is not applied to these steps.
- The numbers of a team are the engine's and cannot be set for a workspace: three steps at once, six deep, eight
  agents, twelve steps, and the waits between tries.
