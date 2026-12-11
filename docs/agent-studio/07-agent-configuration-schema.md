# Agent Studio: the agent record and its configuration

**What this file is.** What an agent is in the database, what its configuration may hold, what happens to a version,
and who may do what to an agent. It describes the code as it stands (`engine/desk_engine/studio/`,
`engine/desk_engine/routes/studio.py`, migrations 27 and 28). The routes are listed in `09-api-reference.md`, how an
agent runs in `08-workflow-engine.md`, and what a run may call in `05-permissions-and-governance.md`.

**What exists and what does not.** The record, and since S2 its connection to the engine: an agent that is switched
on runs on its timetable or when its owner starts it, under the abilities of its version. There is no screen yet.

## The record

Two tables, added by migration 27 at the end of `MIGRATIONS`.

| Table | Column | Set by | Meaning |
|---|---|---|---|
| `agents` | `id` | server | `ag_` and 20 hexadecimal characters |
| | `workspace_id` | server | From the address of the request, after membership is checked. Deleting the workspace deletes its agents |
| | `owner_id` | server | The person who created it or copied it. The agent is to act as this person |
| | `name`, `description` | the newest version | Copies of the two fields of the newest version, for lists |
| | `state` | server | `draft`, `active`, `paused` or `archived` |
| | `current_version` | server | The newest version saved |
| | `active_version` | server | The version its owner switched on; empty until then |
| | `workflow_id` | server | The agent's own row in `workflows`, made the first time it is switched on (migration 28) |
| | `created_by`, `created_at`, `updated_at` | server | |
| `agent_versions` | `agent_id`, `workspace_id`, `version` | server | `(agent_id, version)` is unique. Numbers start at 1 |
| | `config` | the request, after validation | The configuration below, as JSON |
| | `note` | the request | What changed, in the person's words. Up to 300 characters, held to the rules for words below |
| | `restored_from` | server | The version this one is a copy of, when it was made by restoring |
| | `created_by`, `created_at` | server | |
| | `activated_at`, `activated_by` | server | The first time this version was switched on, and by whom |

`owner_id` and `created_by` are not foreign keys, like `workflows.created_by`: removing a person does not remove an
agent or its history. An agent whose owner has gone is refused at the checks below; it is not deleted.

A request has no field for any column the server sets. The body of a request holds `config` and, on a save, `note`;
a body or a configuration that names anything else is refused as a whole with `422`, never accepted with the extra
field ignored (`test_a_payload_cannot_set_a_server_field`).

## The configuration, schema 1

A declarative document. It holds words a person wrote, the names of things that already exist in this Desk, and a
few choices.

| Field | What it may be | When left out |
|---|---|---|
| `schema_version` | `1` | `1` |
| `name` | One line, 1 to 120 characters | required |
| `description` | One line, up to 600 characters | empty |
| `responsibilities` | Up to 12 lines of up to 300 characters each. An empty row is dropped | none |
| `instructions` | Up to 3,000 characters. Line breaks are kept; several empty lines become one | empty |
| `abilities` | Up to 40 names of tools of the registry (see below). Kept once each, in alphabetical order | none |
| `knowledge` | Up to 8 names of Skills. Kept once each, in alphabetical order | none |
| `schedule` | `{"type": "manual"}`, or `{"type": "schedule", "cron": …, "timezone": …}` with a five-field cron expression and an IANA time zone. Without a time zone the workspace's is used | manual |
| `output.recipients` | `me`, `admins`, `editors` or `everyone`: members of the workspace | `me` |
| `output.channels` | One or more of `in_app`, `email`, `telegram`, `whatsapp`, each once | `in_app` |
| `review.before_delivery` | `true` or `false`: a person reads the result before it is delivered | `true` when the result goes to anybody but its owner, otherwise `false` |

The value that is kept always has every field, so two versions can be compared field by field
(`test_every_field_has_a_value_once_it_is_kept`).

What the document cannot hold, because there is no field for it:

- **An address.** The result goes to members of the workspace, through the engine's own notify step. There is no
  e-mail address, no URL and no webhook in a configuration (`test_the_result_goes_to_members_only`).
- **A way to remove an approval.** `review` can only add a check by a person. The approval that every tool with the
  effect `write` waits for is the registry's, not the configuration's, and cannot be switched off from it.
- **An identifier of a workspace, a person or another agent.**
- **Code, a query or a condition written as text.** An ability is a name that must match `^[a-z][a-z0-9_]{1,63}$`
  and must be a tool of the registry.

Two things the plan lists are deliberately **not** in schema 1, because nothing would enforce them yet and a field
that is stored and not enforced is a false statement: a narrower scope of data than the abilities themselves give,
and limits (steps, tool calls, time, cost). What an agent could read is what its abilities read, as its owner. They
are added with the steps that enforce them (S2, S7 and T1), under a new `schema_version` if the shape changes.

### What is done to a person's words

The same words are later read by a model and by a colleague, and the two must be reading the same thing. So before
`name`, `description`, `responsibilities`, `instructions` or a `note` is kept:

1. **What cannot be seen is removed**: control characters, direction overrides and isolates, zero-width spaces, the
   byte-order mark, the soft hyphen, tag characters and lone surrogates. The joiners and the three direction marks
   that Arabic, Persian and Indic scripts need stay (U+200C, U+200D, U+200E, U+200F, U+061C). A sentence written in
   tag characters is invisible on a screen and readable to a model; none of it is kept
   (`test_what_cannot_be_seen_is_removed`).
2. **`{{` is refused.** The workflow engine reads `{{ … }}` as a placeholder. A person's words are taken as written,
   so the only placeholders in what an agent compiles to are the two the code writes itself
   (`test_a_placeholder_in_a_persons_words_is_refused`).
3. **A secret, a card number or a bank identifier is refused**, with the detector Memory uses
   (`desk_engine.memory.secret_in`), and the refusal does not repeat what it refused
   (`test_a_refusal_does_not_repeat_the_secret_it_refused`). The detector errs on the side of refusing: a sentence
   such as "anything described as a password manager" is refused too and has to be reworded.

### Names must exist

When a configuration is saved, every ability must be a tool an agent may be given and every skill must be a skill of
the workspace, or the save is refused with `agent_unknown_names` and the names.

The tools an agent may be given are the built-in tools of the registry outside four categories: `meta` and `skills`
(the assistant's own plumbing), and `memory` and `workflows` (they reach past the agent's own task). The nine tools
left out are `list_capabilities`, `more_tools`, `load_skill`, `read_skill_file`, `propose_memory`, `search_memory`,
`list_workflows`, `run_workflow` and `webhook_events`; `test_a_configuration_may_only_name_what_exists` holds that
list and refuses each of them. That leaves 58 of the registry's 67 tools, counted from the registry in a local run
on 11 December 2026. A tool of an outside server is never one of them. The catalog that names each ability in plain
words is described in `05-permissions-and-governance.md`.

## Versions

- Every save is a new version. No version is ever changed afterwards.
- Saving what the newest version already says adds nothing, however the request wrote it.
- Restoring version *n* adds a new version whose document is the stored document of *n*, byte for byte, with
  `restored_from` set to *n*. Any earlier version can be restored, whether it was ever switched on or not
  (`test_restore_gives_back_exactly_the_earlier_version`).
- Saving and restoring never change `active_version`. Only switching on does
  (`test_switching_on_is_its_owners_act_and_saving_never_does_it`).

## States

| State | Meaning | How it is reached |
|---|---|---|
| `draft` | Something is still missing | Created; taken out of the archive |
| `ready` | A draft with nothing missing. **Not stored**: worked out each time it is read, so it cannot go stale | |
| `active` | Its owner switched a version on | `activate`, `resume` |
| `paused` | Switched off for now; `active_version` is kept | `pause` |
| `archived` | Put away: it cannot be changed or switched on | `archive` |

The plan's sixth state, *disabled* (an admin's stop), arrives with governance in E3.

| Move | From | Who | What it does |
|---|---|---|---|
| `activate` | draft, paused, or active with a newer version saved | owner | Checks the newest version (below), then sets `active_version` to it and writes the agent's own row for the engine. On an agent that is already on with that version it changes nothing |
| `pause` | active | owner or admin | Nothing is scheduled or started, and a run that is under way stops at its next step |
| `resume` | paused | owner | Checks `active_version` again, then switches it back on |
| `archive` | anything but archived | owner or admin | As pause, and it cannot be changed |
| `unarchive` | archived | owner | Back to draft with `active_version` empty: it is not on until its owner says so again |
| delete | any | owner or admin | Removes the agent and its versions. Its runs and what the audit log says about it stay |

A move from any other state is refused with `409` (`test_the_states_and_the_moves_between_them`).

## Who may do what

Decided on the server from the membership as it is at that moment.

| | viewer | editor | the agent's owner | admin, owner of the workspace |
|---|---|---|---|---|
| List and read agents, versions and what they compile to | yes | yes | yes | yes |
| Create | no | yes | | yes |
| Copy (the copy is theirs) | no | yes | yes | yes |
| Save, restore, switch on, resume, take out of the archive | no | no | yes | no |
| Pause, archive, delete | no | no | yes | yes |

Only the owner changes an agent or switches it on, because the agent is to act as that person and nobody else may
decide what is done in their name. An admin can stop anything and can copy anything. The owner must hold the editor
role when they act; an owner who was made a viewer is refused by the route
(`test_only_the_owner_changes_an_agent_and_an_admin_may_only_stop_it`,
`test_an_owner_who_can_no_longer_act_cannot_have_an_agent_switched_on`).

Reading is open to every member, as it is for workflows. There is no way to move an agent to another owner; another
member copies it.

## What stands between a version and being switched on

Read from the workspace as it is at that moment, for the agent's owner. Each item has a `field`, a `code`, a message
in English and, where it is about one name, that `name`.

| Code | Meaning |
|---|---|
| `no_work` | Neither a responsibility nor an instruction |
| `no_abilities` | No ability chosen |
| `unknown_ability` | The name is not a tool an agent may be given (any longer) |
| `role_too_low` | The tool needs a role the owner does not hold |
| `ability_off` | An admin has switched the ability off for the agents of this workspace |
| `sealed` | The tool sends data out, and the workspace is sealed |
| `not_available` | The tool has nothing to work with here: a connection or the data it reads is missing |
| `skill_off` | The skill is not switched on in this workspace |
| `owner_cannot_act` | The owner is no longer an active member with the editor role |
| `unreadable` | The stored document cannot be read by this version of the Desk |

`activate` and `resume` are refused with `agent_incomplete` and the list while any item stands
(`test_switching_on_is_checked_against_the_workspace_as_it_is_now`).

## What a version compiles to

`studio/compile.py` turns a configuration into a workflow definition and has the workflow engine's own models check
it (`WorkflowDef` and its `problems`). `GET …/agents/{id}/compiled` returns it.

| From the configuration | Step |
|---|---|
| `name`, `description`, `responsibilities`, `instructions`, `knowledge` | `work`, an assistant step. Its text is written by code from those fields in that order, and ends with today's date |
| `review.before_delivery` is true | `review`, an approval step that shows the result of `work` |
| `output` | `deliver`, a notify step to `recipients` over `channels` with the result of `work` |
| `schedule` | The trigger: manual, or the cron expression with its time zone |

The text of `work` is what its owner would otherwise have typed to the assistant. It is a person's message, not a
system instruction, so it carries no more authority than its owner has. With every field at its limit it must stay
under the engine's limit of 8,000 characters for an assistant step, and
`test_the_largest_configuration_still_fits_the_engines_step` holds that; computed on this commit it is 7,636. The
only placeholders in a compiled definition are
`{{today}}` and `{{steps.work.output}}`
(`test_the_task_is_the_persons_words_and_the_only_placeholders_are_the_codes_own`). There is no tool step: nothing
is called outside the assistant's turn. The wording of the text has not been measured against a model; that belongs
to the templates and the test run (S5, S6).

## What is written to the audit log

`agent.create`, `agent.update`, `agent.restore`, `agent.activate`, `agent.pause`, `agent.resume`, `agent.archive`,
`agent.unarchive` and `agent.delete`, each with the person, the agent's id and the version number concerned; and
since S2 `agent.run`, `agent.run.done`, `.failed`, `.stopped` and `.rejected` for its runs, and `agent.ability.off`
and `.on` when an admin switches an ability. A copy
is an `agent.create` that names the agent it was copied from. No entry holds a responsibility, an instruction or a
note; the entry for a deletion keeps the agent's name, its state and how many versions it had. A refusal for lack of
role or ownership is an `access.denied` entry, written by the router as for every other route
(`test_every_change_is_on_the_audit_log_with_who_did_it_and_none_of_the_words`).

## Limits

- No screen. Messages are in English; each carries a code for the interface to translate from. The names and the
  messages of the steps a version compiles to are English too.
- No scope of data narrower than the abilities, and no limits, as said above.
- The words of the `work` step have not been tried against a real model: the tests drive it with a scripted one.
- An agent cannot be given to another owner.
- The detector for secrets refuses some harmless sentences (above).
