# Agent Studio: how an agent runs

**What this file is.** What the workflow engine does with an agent, as the code stands after step S7
(`engine/desk_engine/workflows/engine.py`, `engine/desk_engine/agent/harness.py`,
`engine/desk_engine/studio/service.py`, `scope.py` and `schedule.py`, migrations 28 and 29). There is no second
engine: an agent runs through the one that runs workflows. When an agent may run is the Studio's to decide, and
the engine asks it (`schedule.py`).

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
doing; a test, after an hour. Its approvals are closed with it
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

## Deleting an agent that has run

A run hangs on its row of `workflows` and is deleted with it, so deleting an agent does not delete that row when
the agent has runs. The agent and its versions are removed; the row is switched off and emptied of the agent's
words and stays unreachable; the runs, their conversations and the audit entries stay
(`test_deleting_an_agent_keeps_its_runs`). An agent that never ran leaves nothing. A kept run is a record: it was
read through its agent, so once the agent is gone no route serves it.

## Not yet

- An agent whose runs keep failing is not paused by the engine: each time of its timetable is tried, and its
  owner is told each time one finally fails.
- The numbers are the engine's and cannot be set for a workspace or an agent: a day for a run and an hour for a
  test, five minutes for "late", three tries with five and thirty minutes between them.
- A time that was passed over is not run later, and the later times a late run counted are not run.
- An account that is disabled, as opposed to a member who is removed or made a viewer, is met at the run's next
  step and at the next time of the timetable, not at the moment it is disabled: the engine has no route that
  disables an account, so there is no moment for it to act on.
- A scope of data narrower than the abilities, and limits on steps, calls or cost: not built.
