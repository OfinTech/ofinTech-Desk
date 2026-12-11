# Agent Studio: how an agent runs

**What this file is.** What the workflow engine does with an agent, as the code stands after step S4
(`engine/desk_engine/workflows/engine.py`, `engine/desk_engine/agent/harness.py`,
`engine/desk_engine/studio/service.py` and `scope.py`, migration 28). There is no second engine: an agent runs
through the one that runs workflows.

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
| `mode` | `real`. `test` is kept for the test run of S6 |
| `definition` | The run's own copy of its steps, compiled from that version as it is stored |

- **It starts only from a version that is switched on.** `Studio.run_header` refuses a draft, a paused, an archived
  or a deleted agent, and compiles from the stored version, not from the row above.
- **It keeps the version it started with.** A version switched on later is for the next run
  (`test_a_run_keeps_the_version_it_started_with`). A workflow's run, as before, reads the workflow's steps as they
  are now; only a run that has its own copy uses it.
- **It acts as the agent's owner.** As for any workflow, the engine checks before the run goes on that this person
  is still an active member with the editor role; if not, the run fails and says so, and the model is never asked
  (`test_a_list_cannot_add_what_its_owners_role_lacks`).
- **It stops when its agent is stopped.** Before every step the engine asks `Studio.stop_reason`, and so does the
  assistant before every step of its turn and before it carries out a call a person approved. An agent that was
  paused, archived or deleted meanwhile goes no further: the run ends as `stopped` with the reason, the result is
  not delivered and an approved call is not carried out (`test_pausing_an_agent_stops_what_it_has_under_way`).

The audit log has `agent.run` when a run starts and `agent.run.done`, `.failed`, `.stopped` or `.rejected` when it
ends, each with the agent, the run and the version.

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
produced is another matter, because it was read with its owner's rights. `GET agents/{id}/runs/{run}` gives the
whole run to the agent's owner, to the workspace's admins, and to the people the owner had the result delivered
to, once it has been delivered: everyone when the audience is everyone, editors and above when it is editors. So a
result that still waits for somebody to read it, or that was rejected, has reached nobody else. Any other member
gets the run with `result_hidden: true` and none of its words: no output, no error text, no log, no conversation
(`test_what_a_run_produced_is_read_by_its_owner_by_admins_and_by_those_it_was_delivered_to`). The list of runs
gives a run's error text to the owner and to admins only.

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

## Deleting an agent that has run

A run hangs on its row of `workflows` and is deleted with it, so deleting an agent does not delete that row when
the agent has runs. The agent and its versions are removed; the row is switched off and emptied of the agent's
words and stays unreachable; the runs, their conversations and the audit entries stay
(`test_deleting_an_agent_keeps_its_runs`). An agent that never ran leaves nothing. A kept run is a record: it was
read through its agent, so once the agent is gone no route serves it.

## Not yet

- One key for each scheduled time, one run of an agent at a time, a deadline, and cancelling a run: S7. Until then
  a timetable behaves as a workflow's does today, and a run is stopped by pausing its agent.
- The test run: S6.
- A scope of data narrower than the abilities, and limits on steps, calls, time or cost: not built.
