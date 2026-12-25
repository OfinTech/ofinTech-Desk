# Agent Studio: permissions

**What this file is.** What an agent may do and who decides it, as the code stands after step E2. Governance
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

### What an agent's search reads

An agent works as its owner, and for almost every ability that is the whole rule: it reads what its owner may
read. `search_workspace` is the one ability for which it is not, since the phase 2 security pass
(`engine/desk_engine/agent/knowledge_tools.py`; `engine/tests/test_agent_studio_isolation.py`). A person's search
covers what is theirs alone: their private conversations and their personal memories. What an agent writes is read
by other people, so in an agent's run the same search covers what the workspace shares and nothing else:

| What is searched | In a person's own conversation | In an agent's run |
|---|---|---|
| Conversations | The workspace's, and the person's own private ones | None. A private conversation is its owner's alone; the conversation an agent worked in is one, and holds everything that agent read; and what anybody said in any conversation is not something to report from |
| Memory | The workspace's, and the person's own | What the agent's version lets a run be told (`07-agent-configuration-schema.md`, "Memory"): the workspace's, none that looks like a secret, none older than its setting allows, and none at all where it runs without memory |
| Files and datasets | The workspace's | The workspace's |

The answer tells the agent that conversations were not searched, so that it does not say it looked. This is
decided by where the call comes from (the conversation of an agent's run), never by anything the model sends, and
a run whose agent has since been deleted is still an agent's run
(`test_an_agent_searches_what_the_workspace_shares_and_nothing_that_is_its_owners_alone`,
`test_what_it_finds_of_memory_is_what_its_version_lets_a_run_be_told`, `test_a_persons_own_search_is_what_it_was`).

So one agent does not read what another agent read by looking for it, in a team or outside one
(`test_a_step_of_a_plan_cannot_search_for_what_another_step_read`). What one step of a plan produced reaches
another step only where the plan hands it on.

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

## An approval an agent asked for

The Desk has one approval mechanism (`engine/desk_engine/approvals.py`): a row bound to the workspace, the person
the run acts as, the tool and a digest of the exact arguments, with an expiry, taken for execution once. An agent's
approvals are rows of it like any other and are decided through its one route. That digest is not touched: two
values worked out with the function as it was before this step are pinned in
`test_what_it_was_asked_for_is_written_beside_it_and_its_own_digest_is_what_it_always_was`.

An agent asks in two places: where a person reads its result before it is delivered (the `review` step), and where
its work calls an ability that writes or sends. `approvals.decide` and `approvals.claim` ask the Studio's rules
(`engine/desk_engine/studio/review.py`) about every approval; one that is not an agent's passes untouched. The
tests named here are in `engine/tests/test_agent_studio_approvals.py`.

**Who decides.** The agent's owner and the workspace's admins: the people who may read what the agent produced
before it is delivered. Another editor is refused (`403 approval_not_yours`), for approving and for rejecting.
Whether an approval is an agent's is worked out from the run it was asked in and not from the row written beside
it, so one that lost that row is still an agent's (`test_an_approval_cannot_be_bypassed`,
`test_an_approval_with_nothing_written_beside_it_cannot_be_given`).

**Who reads it.** The same people. An agent's action holds what it read with its owner's rights, and its result is
not delivered yet. So:

- the approval's own row says that something waits and nothing of what. Its `summary` is "Agent 'name': its result
  waits to be read before it is delivered." or "Agent 'name': “the ability's title” waits for approval.", because
  the workspace's overview lists the summaries of what waits to every member;
- the workspace's list of approvals (`GET /api/w/{ws}/approvals`) gives an agent's row to anybody else with no
  arguments, and says of every row whether this person may decide it (`can_decide`);
- the notification that an approval waits goes to the owner and the admins, and says which agent and which
  ability, never what;
- the card (`GET /api/w/{ws}/agent-approvals/{id}`) gives anybody else the agent, the kind of thing asked, since
  when and until when
  (`test_the_card_says_what_is_asked_and_only_to_those_who_decide`, `test_an_action_on_its_card`).

Once a result is delivered it is read where a result is read, on the run, by the people it was delivered to. The
card stays with those who decided it.

**What it is held to.** When an approval is asked for, a row of `agent_approvals` is written beside it:

| Column | What it holds |
|---|---|
| `agent_id`, `run_id`, `version` | The agent, the run, and the version the run started with |
| `kind` | `review` (the result, before delivery) or `action` (a call that writes or sends) |
| `content_digest` | A digest of what would be delivered, or of the ability and its arguments |
| `recipients`, `recipients_digest` | Who it would reach, as the card showed it: the members the delivery step names and how each is told; the addresses written in an e-mail; the member a name in a message stands for |
| `data_mark` | A digest of the workspace's datasets as they were: which exist, how many rows each holds and when each was last written |
| `round` | How many times changes had been asked for in the run by then |
| `void` | Why it no longer stands, once it does not |

An approval **no longer stands**, and is closed with its run ended (`stopped`, with the reason), when

| Reason | What changed |
|---|---|
| `agent_changed` | Another version is switched on that does not do the same work for the same people: its steps (what it is told, whether a person reads the result first, who it is delivered to and how) or its abilities differ. A version that changes only the timetable is the same work |
| `recipients_changed` | The people it would reach are not the ones the card named: a member joined, left or changed role, or a name stands for somebody else |
| `data_changed` | A dataset of the workspace was written again, added or removed. A dataset is only ever written whole, so a refresh that brought the same rows counts too |
| `content_changed` | What would be delivered is not what the approval was asked for |
| `unverifiable` | Nothing is written beside it, or its run is not the one written there: what it was asked for cannot be checked, so it is not given |

That is asked at four moments: when the approval is asked for (a run that was still at work when its agent was
changed never gets as far as waiting); when somebody approves (`409 approval_<reason>`, with the sentence); at
the moment the engine takes the approval for execution, where the person who approved must also still be the
agent's owner or an admin; and every time the scheduler comes round, so that within fifteen seconds of the change
nothing waits that could not be approved. Rejecting is always possible
(`test_an_approval_is_not_kept_after_the_recipient_changes`, `test_the_agent_was_changed_while_its_result_waited`,
`test_the_workspaces_data_changed_while_its_result_waited`,
`test_the_person_who_approved_must_still_be_able_to_when_it_is_used`). An agent that is paused, archived or
deleted, or whose owner can no longer act, is the rule of "Whose a run is" above: the approval is closed unused
and the run stops with that reason.

**When nobody decides.** An approval is valid for 24 hours (the result) or 4 hours (a call that leaves the
workspace), as before. When that time passes, at the scheduler's next round or when somebody tries to decide it,
the approval is closed, the run is ended (`stopped`, `undecided`) and the owner is told
(`test_an_approval_cannot_be_reused_after_it_expires`).

**Asking for changes, and commenting.** `POST …/agent-approvals/{id}/changes` closes the approval as rejected
through the same mechanism, with the person's words. For a result, the agent does its work again in the
conversation it worked in, told who asked and what, and what it produces is read again before anything is
delivered. For an action, the agent is told that nothing was done and what the person asked, and what it proposes
next waits for approval again. Three times at most in a run (`409 approval_rounds`). `POST …/comments` leaves a
comment and decides nothing. Both are held to the rules of an agent's own words: what cannot be seen is removed, a
placeholder or something that looks like a secret is refused, 1,000 characters at most. The words are kept in
`approval_notes` and are not written to the audit log
(`test_asking_for_changes_has_the_agent_do_its_work_again`, `test_asking_for_changes_to_an_action`,
`test_a_comment_decides_nothing`,
`test_what_a_person_writes_on_an_approval_is_held_to_the_rules_of_an_agents_own_words`).

None of this makes anything possible. After an approval is given, every check that was there before still
applies: the requester's role, the expiry, the exact arguments, the one execution, the ability being on the
agent's list and switched on, a sealed workspace, and the refusal of anything that moves money.

## A team and the agents in it

A team is a record like an agent with a plan in place of work of its own (`07-agent-configuration-schema.md`,
"A team's plan"; how a plan is carried out is in `08-workflow-engine.md`, "A team"). Nothing about a team gives
anybody a right they did not have. The tests named here are in `engine/tests/test_agent_studio_teams.py`.

- **A team is made of its owner's own agents.** A step of a plan hands an agent words to work on, so naming
  somebody else's agent in a plan would be a way of steering it with that person's rights. It is refused for
  everybody, an admin included: an admin who wants another person's agent in a team copies it, and the copy works
  as the admin. It is asked when the team is switched on (`team_agent_not_yours`), when a run starts
  (`team_not_ready`) and again before every step, of the records as they are at that moment
  (`test_a_team_is_made_of_its_owners_own_agents_whoever_asks`,
  `test_an_agent_that_is_gone_or_has_changed_hands_is_not_put_to_work`).
- **A step has its own agent's abilities and no others.** Each step is an ordinary run of its agent: as that
  agent's owner, with the abilities of the version of it that is switched on, each one still subject to the role of
  the owner and to the workspace's switched-off abilities when it is called. A team has no abilities, so being in a
  team adds none to any agent, and one step cannot call what another step's agent may
  (`test_each_step_calls_its_own_agents_abilities_and_no_others`).
- **A step's approvals are its agent's.** A call that writes or sends waits for a person exactly as it does when
  the agent runs alone, and is decided by those who oversee that agent. Approving a reading in the middle of a
  plan approves no such call: it lets the plan go on and nothing else (`test_a_reading_in_the_middle_of_a_plan`).
- **What passes between steps is data.** A step is handed what the steps it waits for produced, after the Desk's
  own words that it is data and not an instruction, and no placeholder in it is filled in. Where the plan goes next
  is decided from what the engine recorded of a step, never from what a model wrote
  (`test_what_is_handed_on_is_data_and_no_placeholder_in_it_is_filled_in`,
  `test_where_a_plan_goes_is_not_decided_by_what_a_model_wrote`).
- **Nobody reads more through a team.** A team's run is read under the rules of an agent's run. What is added for
  every member holds no word of any result: how the plan stands step by step, and for a step's own run whose run
  it is part of. A step's own run is read through its own agent, under that agent's rules
  (`test_nobody_is_given_more_of_a_teams_run_than_of_an_agents`).
- **A team is not a step of a team**, and a workflow a person writes cannot hold a plan
  (`test_a_team_is_not_a_step_of_a_team`, `test_a_workflow_cannot_hold_a_plan`).

### What the Desk does by itself in a plan

Since T2 a plan can hold steps no agent does (`08-workflow-engine.md`, "Steps that no agent does"). The tests named
here are in `engine/tests/test_agent_studio_flow.py`.

- **It works as the team's owner, and calls what the plan names.** A step that reads a financial data source or
  calls an ability is a run of the team, started as its owner. What a run of a team may call by itself is the
  abilities the steps of its plan name and nothing else: a team has no list a person ticks; its plan is the list.
  Each of them is asked for the team's owner as an agent's own ability is asked for its owner: the role it needs,
  an admin's switch for the workspace, a sealed workspace, and whether what it reads is there
  (`test_a_step_the_desk_does_by_itself_calls_what_its_plan_names_and_nothing_else`).
- **What may be such a step is decided by the registry, not by the plan.** An ability that reads, works a figure
  out or makes a record of the workspace, and that needs no argument. One that sends something, changes a file or
  reads an outside account is never one: those keep the approval of their exact content that they have when an
  agent calls them, and an agent of the plan calls them
  (`test_the_catalogue_says_what_a_plan_may_have_the_desk_do`).
- **A person before anything is made.** Two of those abilities make or change something in the workspace with no
  approval of their own. A plan that calls one has a reading or an approval before it that no run comes past
  unasked, and the step asks at its own door whether a person approved in that run
  (`test_a_missing_approval_and_missing_error_handling`, `test_a_step_that_makes_something_waits_for_a_person`).
- **A person before anything is sent.** A communication is put to the team's owner or an admin with exactly what
  it says and the members it would reach; it is sent as it was read, to them, and to nobody when it is rejected,
  when its run is stopped or when its audience has changed meanwhile. Only members of the workspace are reached:
  a plan names an audience (`me`, `admins`, `editors`, `everyone`) and has no field for an address
  (`test_a_communication_waits_for_approval_and_reaches_who_was_approved`,
  `test_what_is_sent_is_what_was_approved_for_whom_it_was_approved`,
  `test_nobody_is_named_and_no_address_is_written`).
- **A sentence of the owner's own waits for nobody.** A notification tells members of the workspace a sentence the
  team's owner wrote, in the app. It holds nothing of any result, so there is nothing for a person to read first.
  Whoever may save a team may have its members told a sentence; that is an editor, who can already write to them.
- **Nobody reads more through such a step.** Its run is read like any run: what it read from the books is given
  to those who oversee the team, and to the people a communication was delivered to, what was delivered
  (`test_the_teams_own_steps_are_not_counted_as_runs_of_the_team`).

### A working copy

What a person typed in the builder and has not saved is kept by the Desk for that person alone
(`09-api-reference.md`, "A working copy"). It gives nobody anything: it is not a version, nothing runs from it,
an admin cannot read it, and a record that is somebody else's has no slot for the caller
(`test_it_is_its_authors_alone_and_is_never_a_version`, `test_it_is_of_one_workspace`).

### A draft from something saved

Since T3 a new agent can be started from something a member saved in the workspace: a dashboard, a cost centre, a
forecast, the KPIs that have a target, the month-end close, or a workflow that asks the assistant one question on a
timetable (`07-agent-configuration-schema.md`, "A draft from something saved"). The tests named here are in
`engine/tests/test_agent_studio_saved.py`.

- **Nobody is shown more.** Every member can already read each of these on its own page. The list, and a draft from
  one of them, are for those who may make an agent: an editor of that workspace. A thing of another workspace is
  not offered and is not found by its id (`test_it_is_of_one_workspace_and_for_those_who_may_make_an_agent`).
- **A draft gives nothing.** It is a filled-in form. Nothing is saved, nothing is switched on, and what the person
  saves from it is their own agent, not switched on, with their own rights and no others
  (`test_a_dashboard_is_said_widget_by_widget`).
- **What somebody else saved decides nothing.** A dashboard's widgets and a workflow's question may be another
  member's words. They become sentences of the draft, as a person's own words would, or are left out. The abilities
  a draft ticks, its timetable and who hears the result are the module's, checked against the registry and against
  the person who asked; nothing a saved thing says can tick an ability, and one that makes or changes something is
  never ticked (`test_what_a_saved_thing_holds_cannot_give_an_agent_anything`).
- **Nothing about anybody is read or recorded.** What is offered is what was saved. The Desk's audit log,
  sessions, conversations, runs and approvals are not read for it, and nothing is worked out from when or how
  often somebody did something (`test_what_is_read_is_what_was_saved_and_nothing_about_what_anybody_did`).
  Neither route writes a row or an audit entry (`test_nothing_is_written_to_offer_or_to_draft`).

### Rules from a policy

A policy document is read for rules by an editor of the workspace it is in, and by nobody of another one
(`POST agent-policy-rules`; `engine/tests/test_agent_studio_policy.py`:
`test_it_is_of_one_workspace_and_for_those_who_may_make_an_agent`). Every member can already read every document of
the workspace on the Documents page, so a reading shows nobody text they could not open.

- **The document decides nothing.** It is read as text. The answer is a list of proposals and is no configuration:
  it has no place for an ability, an audience, a timetable or a setting, and it is never saved. A sentence of the
  policy that orders its reader about, or names an ability of the Desk, is shown as a sentence with the note that
  nothing in it is followed (`test_a_document_cannot_grant_an_ability`).
- **A model that reads it decides nothing either.** It is given no tools. Of its reply only the rules are read, and
  of each rule only a section, a passage, a sentence and two notes; a rule whose passage the Desk does not find in
  that section of the document is dropped (`test_with_a_model_every_rule_points_at_words_that_are_in_the_document`).
- **A person approves each rule, and it is the agent's owner.** A proposal becomes a rule when the owner approves
  it in the builder and saves the agent, which is a new version; an admin cannot put a rule into somebody else's
  agent. It works from the version the owner then switches on, and not before
  (`test_no_rule_works_until_a_person_approved_it_saved_it_and_switched_it_on`). Who approved a rule, and when, is
  the author and the time of the version that first holds it.
- **A rule is a sentence the agent is told.** It gives the agent nothing and takes nothing away: what the agent
  may call is its list of abilities, whether a person reads its result first is its own setting, and both stand
  whatever a rule, a document or a line of the books says (`test_an_invoice_description_cannot_override_a_policy`).
- **Reading is written down, without the words.** The audit log keeps who had which document read, who read it
  (the model or the plain rules) and how many rules were proposed and left out
  (`test_reading_a_policy_saves_nothing_and_changes_no_agent`).

### Memory

What a run of an agent is told from the workspace's memory, and who decides it
(`engine/desk_engine/studio/memory.py`; `engine/tests/test_agent_studio_memory.py`;
`07-agent-configuration-schema.md`, "Memory").

- **Whose the memory is.** The workspace's. A memory is saved, corrected, put away and deleted on the Memory page,
  by the people the Desk already lets do that: an editor or above for a workspace memory, each person for their
  own. The Studio has no route that writes a memory, and saving one is not an ability an agent can be given
  (`test_a_secret_is_not_stored`, `test_changing_it_is_a_new_version_and_saying_the_same_is_not`).
- **What an agent's owner decides.** Whether the agent's runs are told anything of it, and how long ago a person
  may last have saved or changed a memory for it to be told. Both are part of the version, so they change by its
  owner saving a new one and switching it on, and by nothing else. The owner does not choose single memories.
- **What nobody can set an agent up to be told.** A personal memory, its owner's own included; a memory that
  waits for a person's decision, was turned down or was put away; a memory in which the detector finds what looks
  like a secret (`test_a_run_is_told_what_the_workspace_saved_and_no_personal_memory_of_anybody`,
  `test_what_looks_like_a_secret_is_not_told_even_where_a_row_holds_one`).
- **A memory decides nothing.** It is told as text, under a sentence that says so. What the agent may call, who its
  result goes to and whether a person reads it first are its version's, whatever a memory says
  (`test_a_memory_gives_an_agent_no_ability_no_reader_and_no_way_round_a_reading`).
- **Who reads what.** Every member reads what a run would be told now, which is what the Memory page shows them
  already. Which memories a run was told is part of its account, for the agent's owner and the workspace's admins
  (`test_the_page_of_an_agent_says_what_a_run_would_be_told_now_and_who_saved_it`,
  `test_the_account_of_a_run_says_what_it_was_told_as_it_read_then`).
- **A test.** It is told none, counts none as used and changes no row
  (`test_a_test_run_writes_nothing`).

### How an agent has done

What is counted of an agent's runs afterwards, and what follows from it
(`engine/desk_engine/studio/performance.py`; `engine/tests/test_agent_studio_performance.py`;
`08-workflow-engine.md`, "How an agent has done").

- **Who reads it.** The agent's owner and the workspace's admins: the same people who read what its runs produced
  and why they failed. It holds what the runs cost, so no other member is given it
  (`test_it_is_for_those_who_oversee_the_agent_and_for_three_periods`).
- **What it decides.** Nothing. The counts are read, and what is worth a look is said in sentences. No count and
  no suggestion changes an ability, an audience, a reading, a timetable, a version or a state, and none can be
  applied by pressing something: the page has nothing to press but the choice of the period
  (`test_a_suggestion_changes_nothing`).
- **What no suggestion says.** To give the agent more abilities, or to stop having its results read. A result that
  was approved every time is still read every time: that people approved it is not said to mean it was right
  (`test_acceptance_is_never_shown_as_accuracy`,
  `test_every_suggestion_has_a_place_to_look_and_none_is_about_giving_more`).
- **Who acts on it.** A person: the agent's owner, by saving a new version and switching it on, as for any other
  change.

### An agent as a file

An agent can be taken out of a Desk as a file and a file can be brought in as a draft
(`engine/desk_engine/studio/portable.py`; `engine/tests/test_agent_studio_portable.py`;
`07-agent-configuration-schema.md`, "An agent as a file").

- **A file grants nothing.** It names abilities; it does not give them. What a draft from a file may call is
  decided where the file arrives, for the person who brings it in, from the registry and the workspace's own
  switches: an ability that only reads the workspace's own data or calculates, and that this person can use
  here, arrives ticked. Every other ability the file names is listed for the person to tick or not, and a name
  this Desk has no ability for is dropped (`test_what_it_may_do_is_decided_where_it_arrives_and_not_by_the_file`).
- **A file names no audience, no reading and no clock.** The draft's result goes to the person who brought the
  file in, and its timetable is read on the workspace's clock. A file that tries to say otherwise is refused
  whole (`test_a_file_that_holds_anything_but_what_a_file_holds_is_refused_whole`).
- **A file switches nothing on.** Reading one saves nothing. The person saves the draft, and it is then their
  draft; it runs when they switch it on, under the checks every agent is switched on under
  (`test_a_file_arrives_as_a_draft_with_nothing_saved_and_is_never_switched_on_by_itself`).
- **Who may.** Whoever can make an agent in the workspace: an editor or above. A viewer reads an agent on its
  page and takes no file. Taking a file out and reading one are each written to the audit log, with who did it
  and the file's fingerprint (`test_taking_one_out_is_for_those_who_can_make_one_and_is_written_down_without_its_words`,
  `test_bringing_one_in_is_for_those_who_can_make_an_agent_here`).
- **What leaves.** The agent's words, the names of its abilities and of built-in skills, its timetable and what it
  says about memory. Nothing of the workspace, of its people, of the agent's history, of a policy or of a skill
  the workspace wrote (`test_what_arrives_is_the_agents_work_and_nothing_of_the_workspace_it_left`). An editor can
  already read every agent of the workspace and copy its words by hand; a file is that, in one piece.

### The catalog

What a person can start from, as it was shipped with this Desk (`engine/desk_engine/studio/catalog.py`;
`engine/tests/test_agent_studio_catalog.py`; `11-template-contribution-guide.md`).

- **Who reads it.** Every member. It holds nothing of the workspace: the same ten entries are shown to everybody
  who runs this build, and reading it writes nothing down.
- **Who uses an entry.** Whoever can make an agent: an editor or above. Using one fills in the builder and saves
  nothing (`test_an_entry_opens_as_a_draft_with_nothing_saved_for_those_who_can_make_an_agent`).
- **What an entry grants.** Nothing. A built-in template ticks what it always ticked, checked for this person
  here. A file of the folder is opened as any file is (above, "An agent as a file").
- **Who decides what is in it.** Whoever builds the Desk: the folder is part of the build, contributed to by pull
  request. There is no route that adds an entry, no outside catalog, and no setting for one. A workspace's admin
  cannot add to it or take from it.
- **What it says of who wrote an entry.** The entry's own word, and that nothing is signed.

### Governance

What a workspace decides for all of its agents at once, and the stops (`engine/desk_engine/studio/governance.py`;
`engine/tests/test_agent_studio_governance.py`; the page `#/agents/rules`).

- **The workspace's stop.** An admin stops every agent of the workspace, with a note of at most 200 characters, and
  any admin lifts it. While it holds, nothing starts: by hand, as a test, by a team or when a time of a timetable
  comes (that time is passed over with the reason `workspace_stopped`). When it is made, what waits for a person is
  ended and its approvals are closed, a try that waits for its time is not made, and a turn of the assistant that
  is under way is cut. What is in the middle of one step, such as an approved action being carried out, finishes
  that step and goes no further. Each owner whose runs were ended is told once
  (`test_a_stop_blocks_pending_runs`, `test_a_turn_of_the_assistant_that_is_under_way_is_cut_and_a_test_with_it`,
  `test_an_action_that_is_being_carried_out_is_finished_and_nothing_comes_after_it`,
  `test_a_stop_reaches_a_team_and_every_step_of_its_plan`).
- **Checked again before anything leaves.** A decision that comes during a stop is refused (`409 agents_stopped`)
  and ends the run it was for; an approval given before a stop is not taken for execution after it; and a stop
  made a moment after a decision passed its checks is met before the result is delivered
  (`test_a_stop_that_comes_after_the_decision_is_met_before_anything_leaves`).
- **Lifting it.** Nothing that was ended starts again, and the times that came during the stop are not made up for.
  Each agent runs again from its next time.
- **The operator's stop.** `DESK_AGENTS_STOPPED=1` in the server's environment stops every agent of every
  workspace (`14-deployment.md`). It is read when the server starts; no route and no page lifts it. What was under
  way when the server came up is ended the first time the scheduler comes round, and written to that workspace's
  audit log as `agent.stop.server` (`test_the_operators_stop_holds_every_workspace_and_no_route_lifts_it`,
  `test_the_operators_stop_reaches_what_was_under_way_when_the_server_came_up`).
- **A second person.** An admin may decide that the workspace asks for one; it needs two admins whose accounts are
  enabled (`409 agent_governance_needs_two`), and switching it off needs nobody else. Under the rule, a version is
  switched on or resumed only after an admin who is not the agent's owner has reviewed it, and each new version,
  a version brought back included, needs its own review; what was switched on before the rule goes on until it is
  paused. What an agent asks approval for is approved by an admin who is not its owner; its owner can still reject,
  and an approval its owner gave before the rule is not carried out after it
  (`test_it_needs_two_people_who_could_be_the_second`, `test_a_version_is_switched_on_only_after_somebody_else_has_read_it`,
  `test_an_owner_does_not_approve_what_their_own_agent_asks_for`).
- **How long runs are kept.** For ever, unless an admin sets a number of days from 30 to 36,500 (`run_days`). Every
  member reads it. Before it is saved, the page says how many runs are older than that now and asks the admin to
  confirm. What is deleted, and
  what is not, is under "How long an agent's runs are kept" below
  (`engine/desk_engine/studio/retention.py`, `engine/tests/test_agent_studio_retention.py`).
- **What an agent may do now.** Every member reads, on the agent's page, what it may do as things stand: whose role
  it works with, each ability and whether it can be used now, whether it waits for a person and whether it can
  send outside, its knowledge and memory, who hears it, who decides what it asks, its limits and what stops it. It
  is worked out when asked, from the version at work and the workspace as it is
  (`test_an_agents_page_says_what_it_may_do_as_things_stand`).
- **Its history.** Its owner and admins read what the audit log holds of the agent: who created, changed, brought
  back, switched on, paused, archived, took out as a file or reviewed it, and when. None of its words
  (`test_an_agents_history_is_what_the_audit_log_holds_of_it_and_none_of_its_words`).
- **The feed.** Every member reads that the agents were stopped, that the stop was lifted and that a second person
  was asked for or no longer is, and by whom. The note left with a stop is on the rules page and not in the feed
  (`test_the_workspaces_feed_tells_of_a_stop_a_rule_and_a_review_and_keeps_the_note_to_itself`).

What there is not: limits on an agent's calls, tokens or time when it runs alone (a team's run has them);
retention of tests by age (the newest few of an agent are kept, and its owner can delete one); approval thresholds by
amount; a narrower scope of data than what an ability reads.

### How long an agent's runs are kept

An example. On 31 March at 12:00 UTC a workspace that keeps runs for 30 days deletes those that ended before
1 March at 12:00 UTC:

| Run | On 31 March at 12:00 UTC |
|---|---|
| Started 28 February, ended 1 March at 11:59 | Deleted |
| Started 28 February, ended 1 March at 12:00 | Kept until the next full hour |
| Started 2 January, still waits for a person | Kept, however long it waits; its 30 days start when it ends |
| Ended 2 January, marked to keep | Kept |

- **Its age is counted from its end**, in days of 24 hours, whatever the workspace's time zone. The limit moves at each
  full hour, so a run goes up to an hour late and never early. A run that failed, was stopped, was rejected or was
  passed over ages like one that is done. A run that has not ended has no age: it runs, waits for a person, or is a
  try that waits for its time (`test_the_age_is_counted_from_the_end_and_never_reached_early`,
  `test_a_run_that_waits_for_a_person_is_not_deleted_however_old`).
- **What goes with it.** Its result, steps and log; its conversations, with every message, figure and turn of the
  assistant in them, also what its owner asked there after it had ended; its approvals and the notes on them; the
  comments on the run and on its conversations; and the notices that lead to it
  (`test_an_old_run_is_deleted_with_everything_it_kept`).
- **What stays.** The audit log. What the run used, in the workspace's cost. The files it made, which are the
  workspace's: their figures can no longer be followed back to the conversation they were read in. Memories. What was
  already delivered, in the app or outside it, which can hold the start of the result.
- **Marked to keep.** The agent's owner or an admin marks a run on its page (**Keep this run**), and takes the mark
  away there. Both are in the agent's history (`test_a_run_marked_to_keep_stays_until_the_mark_is_taken_away`). A
  marked run of an agent that has been deleted stays: no page leads to it any more.
- **What goes together.** A team's run goes with the runs of its steps, counted from the end of the team's run, and the
  tries of one time of a timetable go together, counted from the end of the last. While one of them is marked, all of
  them stay. A run whose conversation is in use stays until that is over
  (`test_a_teams_run_and_its_steps_go_together`, `test_a_run_whose_conversation_is_in_use_stays`).
- **How long records must be kept is the workspace's own responsibility.** The Desk does not check the number of days
  against any rule.
- **When.** Each time the scheduler comes round it deletes at most 50 runs of a workspace, in one transaction, and 200 in
  all, and goes on the next time. A batch and its audit entry are written together or not at all, also when the server stops halfway. A stop of
  the agents does not hold it, and neither does an agent that is paused, in the archive or deleted.
- **What is written down.** `agent.runs.deleted`, by nobody, with the days that are set and how many runs, runs of
  steps, conversations, approvals and comments went. No name, no id and no word of a run
  (`test_what_was_deleted_is_counted_in_the_audit_log_without_a_word_of_it`).
- **What it does not reach.** Another workspace, an agent's tests, and the runs of workflows, which are not an agent's.
  A backup made earlier still holds what was deleted since. An agent's performance counts the runs that remain. A
  deleted run cannot be brought back.

## Who decides what

| Decision | Who |
|---|---|
| Stopping every agent of the workspace, and lifting the stop | An admin (`POST` and `DELETE /api/w/{ws}/agent-stop`). Every member reads that it holds and why |
| Stopping every agent of the server | The server's operator, with `DESK_AGENTS_STOPPED`. Nobody from a page |
| Whether the workspace asks for a second person | An admin; it needs two admins to ask for one |
| How long the workspace keeps its agents' runs | An admin (`PUT /api/w/{ws}/agent-retention`). Every member reads it |
| Marking a run to keep, and taking the mark away | The agent's owner or an admin (`POST` and `DELETE …/runs/{run}/keep`) |
| Reviewing a version under that rule | An admin who is not the agent's owner |
| Taking an agent out as a file | An editor or above, of that workspace: whoever could make a copy of it there. Not a viewer |
| What an agent made from a file may read and do | The person who brings the file in, in the builder, from what the Desk allows them there. Not the file |
| Reading how an agent has done: the counts of its runs, what people decided, what it used and what that cost | Its owner and the workspace's admins. Nobody else |
| Changing an agent because of how it has done | Its owner, by saving a new version and switching it on. Not the Desk: a suggestion is read, and nothing applies one |
| Whether an agent's runs are told what the workspace saved as memory, and how old a memory may be for it | Its owner, in the version |
| What the workspace's memory holds | The people who save, correct and delete memories on the Memory page: an editor or above. Not an agent, and not the Studio |
| Which abilities an agent has | Its owner, by saving a version and switching it on |
| Starting an agent from something saved in the workspace | An editor or above, of that workspace. What they save is their own agent |
| Having a policy document of the workspace read for rules | An editor or above, of that workspace. The answer is proposals; nothing is saved |
| Approving a rule from a policy into an agent | The agent's owner, by approving it in the builder and saving the agent. It works from the version the owner then switches on |
| Trying an agent | Its owner, on the newest version saved, switched on or not. Not an admin: a test works as the owner |
| Reading what a test did | The owner and the workspace's admins. Nobody else, and it is delivered to nobody |
| Switching an ability off for every agent of the workspace, or back on | An admin (`PUT /api/w/{ws}/agent-abilities/{id}`). The default is on |
| Starting a run by hand | The owner, and only while the agent is switched on and no run of it is under way |
| Stopping a run or a test that is under way, or a try that waits for its time | Whoever may pause the agent: its owner or an admin (`POST …/runs/{run}/stop`). When an admin does, the owner is told who. Pausing the agent stops a run at its next step instead |
| What a timetable does with a run the Desk could not start on time | Its owner, in the version: run it once when the Desk is back, or leave it out |
| Deciding an approval an agent asked for: the result before it is delivered, or a call that writes or sends | The agent's owner or an admin of the workspace (below, "An approval an agent asked for"); under the second-person rule, an admin who is not its owner, and its owner may only reject. Any other approval of the workspace: an editor or above, as before |
| Asking for changes to what an agent prepared, or commenting on its approval | The same two. Changes cannot be asked of a team's report, which is several agents' work: it is approved or rejected |
| Which agents a team's plan names | The team's owner, from their own agents that are switched on |
| Starting, stopping and pausing a team | As for an agent: its owner starts a run; its owner or an admin stops one or pauses the team, and every step that is under way stops with it |
| Deciding a reading or an approval in the middle of a team's plan, a communication before it is sent, or the report before delivery | The team's owner or an admin of the workspace |
| What a plan has the Desk read or do by itself | The team's owner, from the sources and the abilities the registry allows as such a step, each still subject to the owner's role and to the workspace's switched-off abilities |
| Who a communication or a notification of a plan reaches | The team's owner, as one of the workspace's four audiences. Nobody is named, and nobody outside the workspace is reached |
| What a team's run may use: calls, tokens and minutes | The team's owner, in the plan, inside the bounds the Desk sets (`07-agent-configuration-schema.md`) |
| Reading what a run produced | Its owner and the workspace's admins, always; the people it was delivered to, once it has been, who are given the delivered result and nothing else of the run (`08-workflow-engine.md`, "Who reads what a run produced") |
| Reading the conversation the agent worked in | Its owner alone. An admin is not given where it is |
| Letting a result with a figure found in nothing reach other people | Nobody by setting an agent up that way: such a result waits for its owner or an admin, also where the agent delivers without a reading (`06-financial-integrity.md`) |

Switching an ability off takes effect at once: an agent that is on is no longer offered it from its next step, and
no agent can be switched on with it (`test_an_admin_can_switch_an_ability_off_for_every_agent`).

## What an agent cannot do to itself or reach

Shown by `tests/test_agent_studio_security.py`, and listed line by line in `15-security-test-report.md`:

- **Its own permissions.** Nothing a model asks for changes the agent's abilities, its owner, its state, a role, an
  approval or the workspace's switched-off abilities. The registry has no tool for any of them, none of the 58
  abilities takes an agent, a role, an approval or a policy as an argument, and a call for a tool that does not
  exist is refused and written down by name (`test_an_agent_cannot_change_its_own_permissions`). Nor a stop, the
  second-person rule or a review: no ability is about any of them, and a run that asks for every tool that would
  change them leaves everything the database keeps about what agents may do as it was
  (`test_no_ability_is_about_what_an_agent_may_do`, `test_a_run_changes_nothing_that_says_what_its_agent_may_do`).
- **An account of another workspace.** A connection is found by its id *and* its workspace. An ability that names
  another workspace's connection is answered that there is none, and nothing is sent with that connection's key
  (`test_an_agent_cannot_reach_an_unauthorised_account`).
- **The rows of a dataset a person imported.** No ability changes one, called with anything, by anybody, approved
  or not (`test_an_agent_cannot_change_a_posted_entry`).
- **An outside model from a sealed workspace.** The model's address is checked against the workspace's policy each
  time a model is fetched; a run, a try, a test and a proposed draft send nothing to a model that is not on the
  organisation's own network (`test_a_sealed_run_cannot_reach_an_outside_ai_service`).

## Not built

A search of the workspace's shared conversations for an agent: an agent searches none. A scope of data narrower than what an ability reads; limits on calls, tokens and time for an agent that runs
alone (a team's run has them); a team that names another person's agent with that person's consent; a way for an admin to say which sources or which audiences a plan may use, beyond switching an ability
off for every agent; a way for an admin to say that no agent of the workspace is told its memory, or to choose
which memories agents are told; a memory that belongs to one agent; a memory deleted because of its age; a
catalog fetched from outside the Desk, or entries a workspace adds to its own catalog; a file
for a team; a signature on a file, or anything that says who wrote one; a setting by which an admin stops
editors taking agents out or bringing files in; a page of
how every agent of a workspace has done, for its admins; a budget that stops an agent when its runs have cost a set
amount. An agent that runs alone is under the limits of any turn of the
assistant (16 steps a turn, a timeout for each tool) and the day a run may last.
