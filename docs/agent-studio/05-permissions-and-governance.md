# Agent Studio: permissions

**What this file is.** What an agent may do and who decides it, as the code stands after step S7. Governance
(review of a version, separation of duties, the stops) is added here when E3 builds it.

## An ability is a tool of the registry

`engine/desk_engine/studio/abilities.py` adds no tool, wraps none and changes none. The catalog
(`GET /api/w/{ws}/agent-abilities`) is a view of the registry: what an ability is, the role it needs, whether it
waits for a person, whether it reaches outside and how long it may take are read from the tool, so the catalog
cannot say something the tool does not do (`test_what_the_catalog_says_is_read_from_the_tool`). The one thing
written by hand is a title in plain words in English, Arabic, Spanish and French, because a tool's own name and
description are written for a model. A tool that is added to the registry without a title in all four fails
`test_every_ability_has_a_title_in_four_languages`.

Every built-in tool is an ability except four categories: the assistant's own plumbing (`meta`, `skills`) and what
reaches past an agent's task (`memory`, `workflows`). A tool of an outside server is never one.

| Kind | Read from the tool as | Count on this commit |
|---|---|---|
| `calculate` | Pure arithmetic in code: no data of the workspace, no network | 12 |
| `read` | Reads the workspace | 29 |
| `read_outside` | Reads a connected outside account (Gmail, Google Drive) | 3 |
| `create` | Makes or refreshes a record of the workspace with no approval; needs the editor role | 6 |
| `write` | Changes or sends something, and waits for a person's approval of its exact arguments first | 8 |

The counts are from the registry in a local run on 11 December 2026: 58 abilities.

## What an agent can actually call

Worked out on the server each time, never taken from a request, an instruction or a model. A tool is offered to a
run only if **all** of these hold:

1. The agent's owner is, at that moment, an active member with the editor role. Otherwise the run does not go on
   (below, "Whose a run is").
2. The owner's role is high enough for the tool, the tool has what it needs in the workspace (a connection, a
   ledger), and the workspace is not sealed against it. These are the registry's own filters.
3. The tool is one of the abilities of the version the run started with.
4. The tool is an ability of this Desk at all: not plumbing, not an outside server's.
5. The workspace's admin has not switched the ability off.

And a tool with the effect `write` still waits for a person's approval, as it does in a conversation. Nothing in
the Studio removes that.

The list can only take away. An ability on an agent's list that its owner may not use is not offered
(`test_a_list_cannot_add_what_its_owners_role_lacks`); a name written into a stored version that is not an ability
is not offered (`test_a_configuration_cannot_enable_a_forbidden_ability`); one agent's list is never another's
(`test_one_agent_does_not_inherit_anothers_abilities`).

## Whose a run is

A run acts as the agent's owner. The owner is a column of the agent's own row; a run reads it from there and
keeps no session, no token and nothing else a browser was given, so a timetable goes on while nobody is signed in
and stops when the person can no longer act (`test_nothing_here_needs_anybody_to_be_signed_in`). Whether that
person is still an active member with the editor role is asked again, from the membership as it is then:

| When | What happens when the owner can no longer act |
|---|---|
| A time of the timetable comes | Nothing starts. The time is written down as passed over (`owner_cannot_act`) and the workspace's admins are told once |
| Before each step of a run, before each step of the assistant's turn, before any call the model has just asked for, and before an approved call is carried out | The run ends as `stopped` with the reason. Nothing further is read, called or delivered |
| A decision on the run arrives (a result approved for delivery) | The approval is closed unused and the run stops |
| A try that was waiting reaches its time | It is not made |
| An admin removes the member or makes them a viewer | At that moment: every run and test of their agents that is under way is stopped, their open approvals are closed, and their waiting tries are dropped |

An account that is disabled is met at the first of these that comes next. The agent is not deleted and its state
is not changed: its page says that its owner can no longer act, and when the owner can act again the timetable
goes on. There is still no way to give an agent to another owner; another member copies it.

The same question is asked about the agent itself (paused, archived, deleted) at the same moments, and about each
ability each time the turn is entered (the conditions above). So a permission that is taken away while a call
waits for approval is not used when the approval comes (`test_a_revoked_permission_stops_a_sensitive_step`).

## What a test is given instead

A test of an agent (`studio/trial.py`, `studio/sandbox.py`) is not a run with a flag set. It is handed a different
set of tools, built on the server when the test starts:

| The ability | In a test |
|---|---|
| A calculator, and the sixteen abilities that read nothing but datasets and what the engine works out from them (`trial.ON_COPY`: the ledger, the statements, the KPIs, the month-end close, the datasets themselves) | The tool itself, run over a copy. It is given the copy's stand-in for the engine and never the engine: there is no mailer, connection, secret, file storage, memory or event hub in it to reach for. What it writes (a close it prepares) lands in the copy |
| Every other ability: what sends or changes, what creates a record, what reads documents, files, e-mail, contacts, cost centres, forecasts or a connected system | A stand-in with the same name and arguments and nothing behind it. It answers at once with what a real run would have done there (waited for approval; done it at once) or that a test does not read it. It needs no approval because there is nothing to approve |

The same five conditions decide what is on the list, with two differences. An ability that only has nothing to
work with in the workspace yet (no ledger, Gmail not connected) is still given to a test, because a test reads
the copy and sends nothing, and the report names it as something a real run could not use today. An ability that
reads the copy and finds nothing there for it is left out, and the report says so.

A tool added to the registry later is not in `ON_COPY`, so it stands in until somebody has looked at what it reads
(`test_the_list_of_what_reads_the_copy_names_only_what_the_copy_can_answer`). What a stored record says about an
ability is not believed over that list (`test_every_ability_reads_the_copy_or_stands_in_and_none_is_handed_the_engine`),
and a test under way loses what its agent's list or its owner's role loses
(`test_a_test_under_way_loses_what_its_list_loses`).

## Who decides what

| Decision | Who |
|---|---|
| Which abilities an agent has | Its owner, by saving a version and switching it on |
| Trying an agent | Its owner, on the newest version saved, switched on or not. Not an admin: a test works as the owner |
| Reading what a test did | The owner and the workspace's admins. Nobody else, and it is delivered to nobody |
| Switching an ability off for every agent of the workspace, or back on | An admin (`PUT /api/w/{ws}/agent-abilities/{id}`). The default is on |
| Starting a run by hand | The owner, and only while the agent is switched on and no run of it is under way |
| Stopping a run or a test that is under way, or a try that waits for its time | Whoever may pause the agent: its owner or an admin (`POST …/runs/{run}/stop`). When an admin does, the owner is told who. Pausing the agent stops a run at its next step instead |
| What a timetable does with a run the Desk could not start on time | Its owner, in the version: run it once when the Desk is back, or leave it out |
| Approving a call that writes or sends | An editor or above, as for any approval |

Switching an ability off takes effect at once: an agent that is on is no longer offered it from its next step, and
no agent can be switched on with it (`test_an_admin_can_switch_an_ability_off_for_every_agent`).

## Not built

A scope of data narrower than what an ability reads; limits on steps, tool calls, time and cost for an agent;
review of a version by somebody other than its owner; a stop for a whole workspace or a server. Until then the
existing limits apply as they do to any turn of the assistant (16 steps a turn, a timeout for each tool).
