# Agent Studio: permissions

**What this file is.** What an agent may do and who decides it, as the code stands after step S2. Governance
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

1. The agent's owner is, at that moment, an active member with the editor role. Otherwise the run does not go on.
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

## Who decides what

| Decision | Who |
|---|---|
| Which abilities an agent has | Its owner, by saving a version and switching it on |
| Switching an ability off for every agent of the workspace, or back on | An admin (`PUT /api/w/{ws}/agent-abilities/{id}`). The default is on |
| Starting a run by hand | The owner, and only while the agent is switched on |
| Stopping a run | Whoever may pause the agent: its owner or an admin |
| Approving a call that writes or sends | An editor or above, as for any approval |

Switching an ability off takes effect at once: an agent that is on is no longer offered it from its next step, and
no agent can be switched on with it (`test_an_admin_can_switch_an_ability_off_for_every_agent`).

## Not built

A scope of data narrower than what an ability reads; limits on steps, tool calls, time and cost for an agent;
review of a version by somebody other than its owner; a stop for a whole workspace or a server. Until then the
existing limits apply as they do to any turn of the assistant (16 steps a turn, a timeout for each tool).
