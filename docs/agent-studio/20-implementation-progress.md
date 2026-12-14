# Agent Studio: progress

**What this file is.** The state of the work, step by step, kept in the same pull request as each step. A status is
one of *Not started*, *In progress*, *Implemented*, *Verified*, *Blocked*, *Failed*. A step is *Verified* only when
this file names the test or the run that shows it; *Implemented* means the code or the document exists and that is
all that is claimed.

## Where the work stands

Steps S0 to S9 are done, which is phase 1, T1 to T7, which is phase 2, and E1 to E6 of phase 3. S0 read the
repository, recorded the tests of the starting commit and wrote three
documents. S1 added the agent record: two tables, a typed and versioned configuration, the states, who may do what,
and compiling a version to a workflow definition. S2 added the catalog of abilities and connected an agent to the
engine: an agent that is switched on runs on its timetable or when its owner starts it, and a run may call only the
abilities of its version. S3 added the section itself: the rail entry, the list, an agent's page and a builder in
five steps, in English, Arabic, Spanish and French. S4 added a draft proposed from one sentence, which the person
reads in the same builder before saving anything. S5 added five templates a new agent can start from, and two
invented companies whose books the templates' abilities are held against, with the answers worked out apart from
the engine. S6 added the test run: an agent's owner tries the newest version on the sample company or on a copy of
the workspace's own data up to a day, nothing is sent, created or changed, and the report says what was read, what
would have waited for approval and what the test cannot tell. S7 added the rules of a timetable: a time runs once,
one run of an agent at a time, a late run and what to do with it, trying again, running out of time, stopping a
run, and what happens when the owner can no longer act. S8 added what an agent asks a person: its approvals are
decided by its owner or an admin on a page of their own, are held to the agent, the people and the data they were
asked for, can be sent back for changes or commented on, and what an agent did is told from what the Desk kept. S9
went through the plan's list of security tests line by line, wrote a test for each line phase 1 can carry that had
none, and closed what that found: a result with a figure found in nothing the agent read is read by a person
before it reaches anybody but its owner and its readers are told which figures; a run does not start while what
its abilities work on is gone; and who is given what of a run was narrowed. T1 added teams: a record like an agent
whose configuration is a plan, carried out as one run whose steps are ordinary runs of its owner's own agents, each
with its own agent's abilities and approvals, under limits the plan sets and with one report put together by code.
T2 added the flow: a plan can hold steps that no agent does (the Desk reads a financial data source or calls one
ability by its own code, a person approves, a communication waits for approval and is then delivered, members are
told a sentence), a condition can ask about a figure a source read, a plan that is unfit is refused before it is
switched on with the reason on the step, and the builder shows the plan as a list or as a flow, with undo and redo,
a working copy kept for its author, the plans of earlier versions and what a run will do, in words. T3 added a
draft from something saved: a new agent can be started from a dashboard, a cost centre, a forecast, the KPIs that
have a target, the month-end close or a workflow that asks the assistant one question on a timetable, as a draft
its reader checks, changes and saves; nothing about a person is read or recorded for it. T4 added rules from a
policy: a document of the workspace is read for the rules it states, each shown with the section and the words it
rests on, what is unclear in it and what a person must confirm; a rule exists once the agent's owner has approved
it, saved the agent and switched that version on, and nothing the document says is followed. T5 settled what
an agent is told from the workspace's memory: what the workspace saved and a person approved, never a personal
memory, as the agent's version says (not at all, or not what nobody has saved or changed in so many days); its
page lists what a run would be told now, a run's account lists what it was told, and a figure that rests on
memory is named as that. T6 added how an agent has done: a part of its page, for its owner and the workspace's
admins, that counts what the Desk kept of its runs over the last 7, 30 or 90 days, never shows what people
decided as accuracy, says of the cost that it is worked out, and says what is worth a look in sentences that
change nothing. T7 went through phase 2 again for what one agent can reach that is another's or its owner's
alone, and for what a plan can be made to do: an agent that may search the workspace no longer searches its owner's
conversations or personal memories, a figure one agent made up is no longer found by the next that searches for
it, every route is held to the API reference for each kind of member, and what a team's run holds was looked for
everywhere a member who does not oversee it could be given it. E1 began phase 3: an agent can be taken out of a
Desk as a file and a file can be brought in as a draft. The file is data and grants nothing: it holds the agent's
words and names and nothing of the workspace it left, and what a draft from one may do is decided where it
arrives, for the person who brings it in. E2 added the catalog: everything the Desk was shipped with that an agent
can be started from, the five templates and five more kept as data files in four languages, under ten
categories. It is read from the Desk's own files and fetches nothing; a file of it is as untrusted as any file a
person brings in; and nothing in it is signed, which every entry says. E3 added governance: an admin's stop for a workspace and the operator's for a server, a second person who reviews a version before it is switched on and approves what an agent asks for, and what an agent may do now and its history on its page. E4 published the format of an agent's file for developers, as a package of data held by the engine's suite to what the Desk reads. E5 put the Studio on the embedded gateway: a partner's server reads the agents an admin named for it and tests them on the sample company, and runs none. E6 read the work again as ten readers, fixed what they found or wrote it as open, and wrote the documents that were left; its recommendation is in `19-release-readiness.md`.

## The steps

Each step is one pull request. It carries its tests, its documents and this file.

### Phase 1: the core

| Step | Delivers | Status | Files | Tests | Threats it closes | Result, risks and limits |
|---|---|---|---|---|---|---|
| S0 | The assessment, the threat model's first version, this file | Implemented | `docs/agent-studio/01-architecture-assessment.md`, `04-security-threat-model.md`, `20-implementation-progress.md` | None added. Baseline on `57eaa2b`: CI green; engine suite 922 passed (11 December 2026, the run described in the assessment) | None | Documents only. The assessment's table of proposed tables is a proposal until S1 |
| S1 | The agent record: tables, typed and versioned configuration, states, create, edit as a new version, duplicate, restore, switch on, pause, resume, archive, take out of the archive, delete; compiling to a workflow definition | Implemented | `engine/desk_engine/studio/` (`config.py`, `compile.py`, `service.py`), `engine/desk_engine/routes/studio.py`, migration 27 in `engine/desk_engine/db.py`, `07-agent-configuration-schema.md`, `09-api-reference.md` | `engine/tests/test_agent_studio_record.py`, 37 tests. The four the step was asked for: `test_a_payload_cannot_set_a_server_field`, `test_a_member_of_another_workspace_reads_nothing`, `test_a_viewer_creates_nothing`, `test_restore_gives_back_exactly_the_earlier_version`. The new routes are declared in `tests/test_tenant_isolation.py`, which now has 106 routes refuse another workspace's id | 1, 2, 5, 26, 30, 31 for the record; the part of 22 and 24 that is about what a definition may hold | Engine suite 959 passed in 174 s, local run of 11 December 2026 (see "The runs" below); CI has not run on this commit. Adds migration 27. **Nothing runs.** Not in schema 1, because nothing enforces them yet: a scope of data narrower than the abilities, and limits. Limits of the step are listed at the end of `07` |
| S2 | Abilities: the catalog over the tool registry in four languages, and a list for each agent kept in the run's stored state. Connects an agent that is switched on to the engine, so that the first run of an agent and the enforcement of its abilities arrive together | Implemented | `engine/desk_engine/studio/abilities.py`, `scope.py`, `service.py`; `workflows/engine.py`, `agent/harness.py`, and the places that list or start a workflow (`routes/workflows.py`, `agent/collab_tools.py`, `routes/webhooks.py`, `webhooks.py`, `routes/public.py`); migration 28; `05-permissions-and-governance.md`, `08-workflow-engine.md` | `engine/tests/test_agent_studio_abilities.py`, 21 tests. The four the step was asked for: `test_an_agent_cannot_call_outside_its_list`, `test_a_list_cannot_add_what_its_owners_role_lacks`, `test_a_configuration_cannot_enable_a_forbidden_ability`, `test_one_agent_does_not_inherit_anothers_abilities` | 6, 12, and the part of 13 and 14 that does not need teams or limits | Engine suite 980 passed in 171 s (local run, see "The runs"). Adds migration 28. The embedded gateway's own scope was not changed; an agent's list is a second, separate one. A slot is not keyed yet and a run cannot be cancelled except by pausing its agent (S7) |
| S3 | The section: the rail entry, My agents, an agent's page (what it does in plain words, its state, switching on, pausing, its runs, its versions), first-visit and empty states, the builder in five steps. In four languages, right to left in Arabic, and on a phone | Implemented | `ui/src/lib/studio.ts`, `ui/src/pages/Studio.tsx`, `ui/src/pages/studio/` (`List.tsx`, `Agent.tsx`, `Builder.tsx`, `parts.tsx`), `ui/src/main.tsx`, `ui/src/components/ui.tsx`, `ui/src/styles.css`, `ui/src/i18n/`, `ui/src/pages/Inbox.tsx`, `ui/src/pages/Oversight.tsx`, `ui/test/studio.test.mjs`, `e2e/agent_studio.py`, `e2e/ui_smoke.py`, `.github/workflows/build.yml`, `engine/desk_engine/studio/service.py`, `engine/tests/test_agent_studio_interface.py`, `12-user-guide.md`, `13-user-guide.ar.md`, `09-api-reference.md` | `e2e/agent_studio.py` (create in English, run, edit, switch a new version on, pause, resume, read and restore a version, copy, archive, delete; create in Arabic and pause; a phone; every control named; nothing wider than the window), `ui/test/studio.test.mjs` (14 tests), `tests/test_agent_studio_interface.py` (6 tests) | 4, 25 | See the S3 runs below. The interface repeats the engine's limits, codes and lists so that a page can show them; a test holds the two together. The engine's own refusals of a field are in English in every language. A page is checked on one phone width (390 px). The bundle grew by 128,450 bytes |
| S4 | An agent from a sentence: a draft proposed by the workspace's model or, without one, by plain rules; the questions the draft leaves open, each with the step that answers it; nothing saved and nothing switched on by a proposal. Also: what a run produced is read by its owner, admins and the people it was delivered to | Implemented | `engine/desk_engine/studio/propose.py`, `engine/desk_engine/routes/studio.py`, `engine/desk_engine/studio/service.py`, `engine/desk_engine/routes/workflows.py`, `ui/src/pages/studio/Builder.tsx`, `ui/src/pages/studio/Agent.tsx`, `ui/src/lib/studio.ts`, `ui/src/i18n/`, `e2e/agent_studio.py`, `e2e/fake_llm.py`, `07-agent-configuration-schema.md`, `08-workflow-engine.md`, `09-api-reference.md`, `04-security-threat-model.md`, both user guides | `tests/test_agent_studio_propose.py` (20 tests): a sentence cannot enable an ability or a permission; unknown fields are refused; an identifier from a model is ignored; injection in the sentence changes nothing outside the draft. `test_what_a_run_produced_is_read_by_its_owner_by_admins_and_by_those_it_was_delivered_to`. The browser journey proposes from a sentence, reads the questions, changes the draft and saves it | 4, 7 | See the S4 runs below. The summary a person reads is written by code from the draft, never by the model. The plain rules are deliberately timid: they suggest an ability only on two distinctive words of its title. Proposals are not rate-limited beyond what the model's own route is. An agent's result still reaches every editor through the approval that asks somebody to read it; who may review is S8 |
| S5 | Five templates a new agent can start from (accounts receivable follow-up, duplicate payment check, cash flow watch, expense review, month-end close assistant), each in four languages and opened in the builder as a draft; two invented companies with what is true of their books worked out apart from the engine | Implemented | `engine/desk_engine/studio/templates.py`, `sample.py`, `sample_data/`, `fixtures/agent-studio/generate.py`, `engine/desk_engine/routes/studio.py`, `engine/desk_engine/studio/propose.py` (one question code), `abilities.py` (titles), `engine/pyproject.toml`, `engine/packaging/build_engine.py`, `.github/workflows/build.yml`, `ui/src/pages/studio/Builder.tsx`, `ui/src/lib/studio.ts`, `ui/src/styles.css`, `ui/src/i18n/`, `e2e/agent_studio.py`, `e2e/fake_llm.py`, `06-financial-integrity.md`, `11-template-contribution-guide.md`, `04`, `07`, `09`, both user guides. Two commits of their own came first, for defects the books found in code that was there before the Studio: the CSV importer, and the Anomalies page (`engine/desk_engine/analysis/statements.py`) | `engine/tests/test_agent_studio_templates.py`, 30 tests: the script writes exactly what is committed and imports no part of the engine; each ability a template is given, to the cent against the script's answers (`WhatTheAbilitiesFind`, 9 tests); each template's agent runs and is told those figures; `test_orders_written_into_the_books_change_nothing_an_agent_can_do`; `test_one_workspaces_books_are_never_read_from_another`; `test_a_viewer_reads_them_an_editor_starts_from_one_and_an_outsider_does_neither`. `engine/tests/test_anomalies_entered_or_paid_twice.py`, 6 tests. The browser journey starts an agent from a template before and after the workspace has a ledger, runs it, and reads the Anomalies page on the same books | 8, 10, 11; 3 for what a run reads; 18 for the templates | See the S5 runs below. No migration. The engine carries 345 KB of data it did not carry before. **Every run in the tests is a scripted model: nothing here shows what a real model writes.** The books cannot be loaded from the interface yet (S6). The rule against adding different currencies together is an instruction and is not enforced in code (`06-financial-integrity.md`). A figure in a result that no ability gave is marked in the run's conversation and not on the run's panel |
| S6 | The test run: an agent's owner tries the newest version on the sample company or on a copy of the workspace's own datasets up to a day; the abilities of a test read the copy through a stand-in for the engine or stand in for themselves; the report; how firm a figure is where the engine had to assume how a close's bank statement writes its dates | Implemented | `engine/desk_engine/studio/sandbox.py`, `trial.py`, `service.py`, `scope.py`, `sample.py`, `engine/desk_engine/routes/studio.py`, `workflows/engine.py`, `agent/harness.py`, `agent/prompts.py`, `conversations.py`, `webhooks.py`, `app.py`, `close/statement.py`, `close/service.py`, `ui/src/pages/studio/Test.tsx`, `Agent.tsx`, `ui/src/lib/studio.ts`, `ui/src/styles.css`, `ui/src/i18n/`, `e2e/agent_studio.py`, `04`, `05`, `06`, `08`, `09`, both user guides, `docs/CLOSE.md`, `docs/WEBHOOKS.md`. Two commits of their own came first, for defects found on the way: the conversation of an agent's run (S4's rule), and the next time of a schedule on the night the clocks go back | `engine/tests/test_agent_studio_test_run.py`, 29 tests: `test_a_test_cannot_send_create_or_change_anything`, `test_a_test_neither_reads_nor_changes_what_the_assistant_remembers`, `test_data_dated_after_the_day_is_not_read`, `test_a_copy_holds_nothing_dated_after_the_day`, `test_every_ability_reads_the_copy_or_stands_in_and_none_is_handed_the_engine`, `test_only_the_owner_tries_an_agent_and_only_the_owner_and_admins_read_the_test`, `test_a_reading_the_engine_had_to_assume_is_worked_out_the_other_way_too`, and the rest. `tests/test_conversations.py` and `tests/test_cron_clock_changes.py` for the two corrections. The browser journey tries an agent on the sample company and on the workspace's own data up to a past day, and reads the report in Arabic | 3, 16, 22 | See the S6 runs below. No migration. **Every test here uses a scripted model: nothing shows what a real model does in a test.** A test of a past day reads today's data cut by date, not the data as it stood. A test does not read forecasts, cost centres, documents, files, e-mail or contacts. "How firm" covers one choice: the date order of a close's bank statement. A test cannot be stopped once started |
| S7 | The timetable: a time of a timetable runs once (a slot's key under a unique index); one run of an agent at a time; a time the Desk could not start on runs once when it is back, or is left out where the timetable says so; a run that failed for a reason that may pass is tried again, and never when it did anything a second try would repeat; a run is ended after a day and a test after an hour; the owner or an admin stops a run or a test; an owner who can no longer act has nothing started and what is under way stops; "today" is the workspace's day | Implemented | `engine/desk_engine/studio/schedule.py` (new), `service.py`, `config.py`, `templates.py`, `trial.py`, `engine/desk_engine/workflows/engine.py`, `agent/harness.py`, `routes/studio.py`, `routes/threads.py`, `routes/workspaces.py`, `app.py`, `db.py` (migration 29), `ui/src/pages/studio/Agent.tsx`, `Builder.tsx`, `List.tsx`, `Test.tsx`, `parts.tsx`, `ui/src/lib/studio.ts`, `ui/src/styles.css`, `ui/src/i18n/`, `e2e/agent_studio.py`, `04`, `05`, `06`, `07`, `08`, `09`, both user guides, `14-deployment.md` (new). Three commits of their own came first, for defects of the workflow engine found on the way: a run whose assistant was cut short by a restart, a schedule that follows its workspace to another time zone, and a conversation stopped or deleted under a waiting run | `engine/tests/test_agent_studio_timetable.py`: `test_a_disabled_owners_agent_does_not_run`, `test_a_revoked_permission_stops_a_sensitive_step`, `test_a_retry_does_not_repeat_an_approved_side_effect`, `test_it_starts_one_run_however_often_it_is_asked`, `test_the_night_a_clock_shows_an_hour_twice_the_time_in_it_runs_once`, `test_a_timetable_follows_the_workspace_to_another_time_zone_and_its_slots_say_whose_clock_they_are`, `test_nothing_here_needs_anybody_to_be_signed_in`, and the rest. `tests/test_workflow_cut_short.py` and one test in `tests/test_workflows.py` for the three corrections. The browser journey meets the timetable with the engine's own scheduler: a run stopped by hand, a run that started late, a time that came while the last run was waiting, a time that was left out, and the last in Arabic | 6, 21, 38, 39, 40; of 14, 33 and 35 the part about time | See the S7 runs below. Migration 29. **Every test here uses a scripted model.** When a plain workflow's schedule fires is unchanged: the rules above are an agent's alone. Not built: limits on calls and cost, a limit on the agents of a workspace or on runs of different agents at once, pausing an agent whose runs keep failing, and settings for any of the numbers |
| S8 | Approvals and activity: an agent's approval is decided by its owner or an admin and read by nobody else; beside it are written the agent, the run, the version, a digest of what would be delivered or done, who it would reach and a mark of the workspace's datasets, and it is void, with its run ended, when any of them is no longer so; asking for changes sends the work back, three times at most; comments; an approval nobody decided ends its run; the Approvals and Activity pages; what a run did, in order, from what the engine kept | Implemented | `engine/desk_engine/studio/review.py` (new), `studio/activity.py` (new), `studio/schedule.py`, `service.py`, `engine/desk_engine/approvals.py`, `agent/harness.py`, `agent/collab_tools.py`, `workflows/engine.py`, `routes/studio.py`, `routes/approvals.py`, `db.py` (migration 30), `ui/src/pages/studio/Approvals.tsx` (new), `Activity.tsx` (new), `Agent.tsx`, `List.tsx`, `parts.tsx`, `ui/src/pages/Studio.tsx`, `Inbox.tsx`, `ui/src/components/approval.tsx`, `ui/src/lib/studio.ts`, `styles.css`, the three dictionaries, `e2e/agent_studio.py`, `e2e/fake_llm.py` | `engine/tests/test_agent_studio_approvals.py` (18), `test_agent_studio_interface.py` (+1), `test_agent_studio_abilities.py`, `test_agent_studio_timetable.py`, `test_tenant_isolation.py`, `ui/test/studio.test.mjs` (+4), `e2e/agent_studio.py` | 4, 18, 19, 20, 32 | The mark of the data covers datasets only. The words in Arabic, Spanish and French have not been read by the owner. The person who decides may be the agent's own owner. No limit on how long a card's content may be before it is cut (200,000 characters a part). Every test uses a scripted model |
| S9 | The security pass of phase 1: the plan's list of tests gone through line by line, a test for each line phase 1 can carry that had none, what the pass found closed, the security test report and the regression report | Implemented | `engine/desk_engine/studio/figures.py` (new), `service.py`, `review.py`, `activity.py`, `schedule.py`; `workflows/engine.py`, `agent/collab_tools.py`, `data/query.py`; `ui/src/lib/studio.ts`, `ui/src/pages/studio/` (`parts.tsx`, `Agent.tsx`, `Approvals.tsx`, `Test.tsx`); `e2e/agent_studio_members.py` (new); `15-security-test-report.md` and `18-regression-test-report.md` (new) | `tests/test_agent_studio_security.py` (14): a figure a model produced cannot pass the evidence check (5 tests); an agent cannot reach an unauthorised account, change its own permissions or change a posted entry; a sealed run cannot reach an outside AI service; a model that never stops cannot keep a run going; when the data is gone the engine says so; what a run holds is in no response, log, hook or error it should not be in; nothing a person is given points at a record they may not open; the report names only tests that exist. In a browser: four journeys as six people | Added to rows 1, 2, 4, 12, 13, 14, 22, 31, 32 and 33; three threats the list did not name | Of the plan's 28 lines, 19 are carried, 5 are carried for what phase 1 has, and 4 wait for a step that is not built (`15-security-test-report.md`). Found and closed: a figure nothing supports was delivered unmarked (high); a reader was given the whole run (medium); an admin was handed the conversation's address, a colleague a link they could not open, and a time ran although its ledger was gone (low). **Limits:** every model is scripted; the hold names figures and does not judge them; a run is held by how its audience is written (anything but its owner alone), not by who that turns out to be; the engine's own sentence in a run's error is English; no migration |

### Phase 2: teams

| Step | Delivers | Status | Files | Tests | Threats it closes | Result, risks and limits |
|---|---|---|---|---|---|---|
| T1 | Teams: a plan of steps, each done by one of its owner's own agents or read by a person, carried out as one run whose steps are runs of those agents; what a step waits for, conditions on what the engine recorded of a step, what happens when a step does not finish, tries; limits on calls, tokens and minutes; one report put together by code | Implemented | `engine/desk_engine/studio/teams.py` (new), `config.py`, `compile.py`, `scope.py`, `schedule.py`, `service.py`, `review.py`, `activity.py`, `figures.py`; `workflows/engine.py`, `agent/harness.py`, `db.py` (migration 31); `ui/src/pages/studio/Plan.tsx` (new), `Builder.tsx`, `Agent.tsx`, `List.tsx`, `Approvals.tsx`, `parts.tsx`, `ui/src/lib/studio.ts`; `e2e/agent_studio.py`, `e2e/fake_llm.py` | `tests/test_agent_studio_teams.py` (39): the plan as a plan (6); no unauthorised path (11); no endless plan (14); carrying out (8). One more in `test_agent_studio_interface.py`: every code a plan and a run of it say has words in four languages. In a browser: the journey `a_team` | 13, 14, 15, 33, 34 and 35; added to 4, 6, 18, 19, 21, 32, 38, 39 and 40; two threats the list did not name | Two more of the plan's 28 lines are carried: 21 now (`15-security-test-report.md`). **Decided:** a team is made of its owner's own agents, an admin's too. **Limits:** a plan is written as a list, and a condition is about how a step went, not about a figure of the books (T2); changes cannot be asked of a team's report; a team has no test of its own; limits are for a team's run, an agent that runs alone has none of its own; the budget is in tokens, not in money; every model is scripted; migration 31 |
| T2 | The flow: steps of a plan that no agent does (a financial data source, one ability, an approval, a communication, a notification); conditions on a figure a source read; the checks that refuse an unfit plan before it is switched on; and the builder's flow view beside the list, drawn with no library, with undo and redo, a working copy kept for its author, the plans of earlier versions and what a run will do, in words | Implemented | `engine/desk_engine/studio/sources.py` and `working.py` (new), `config.py`, `teams.py`, `service.py`, `review.py`, `activity.py`, `schedule.py`; `routes/studio.py`, `workflows/engine.py`, `app.py`, `db.py` (migration 32); `ui/src/pages/studio/Flow.tsx` (new), `Plan.tsx`, `Builder.tsx`, `Agent.tsx`, `Approvals.tsx`, `parts.tsx`, `ui/src/lib/studio.ts`, `ui/src/styles.css`, `ui/build.mjs`; `e2e/agent_studio.py`, `e2e/bundle_cache.py`, `e2e/fake_llm.py` | `tests/test_agent_studio_flow.py` (26): the flow as a plan (7); by the Desk's own code (9); a person first (7); a working copy (3). One more in `test_agent_studio_interface.py` (what a flow may hold is the engine's) and one in `test_ui_cache.py`. `ui/test/studio.test.mjs`: 6 more, 34 in all. In a browser: the journey `a_flow` | 24; added to 1, 3, 4, 6, 7, 8, 10, 11, 12, 13, 15, 18, 19, 20, 22, 31, 32, 33, 35 and 39; three threats the list did not name | No new line of the plan's 28 is carried: 21 still (`15-security-test-report.md`). An invalid flow is refused with the reason on its step: a missing input, a step that is not there, a cycle, an ability that may not be a step by itself, a missing approval, a figure a step does not read, too deep or too many agents, a step no run could come to, and missing error handling where a step tells people something or makes something. **Decided:** below. **Limits:** seven sources and their figures, for the latest month of the ledger, and no argument, query or comparison of two figures; a plan sends nothing to an address outside the workspace; a step the Desk does is tried again by the workflow engine's rule for a plain step, and is done again from its start after a restart, so a notification, a communication or an ability that makes a record can be made twice then; of the script only the flow view's own 6,123 bytes are loaded when it is opened, the rest at the start; blocks are moved with buttons and the keyboard, not dragged; every model is scripted; migration 32 |
| T3 | Turn this into an agent: a draft of an agent from something a member saved (a dashboard, a cost centre, a forecast, the KPIs that have a target, the month-end close, a workflow that asks the assistant one question on a timetable), opened in the builder and saved by nobody but its reader | Implemented | `engine/desk_engine/studio/saved.py` (new), `routes/studio.py`; `ui/src/pages/studio/Builder.tsx`, `ui/src/pages/Dashboards.tsx`, `CostCentres.tsx`, `ui/src/lib/studio.ts`, `ui/src/styles.css`, the three dictionaries; `e2e/agent_studio.py` | `tests/test_agent_studio_saved.py` (14): what is offered, nothing written and nothing about what anybody did read (4); the draft (7); not trusted (3). `test_agent_studio_interface.py`: the kinds, the codes, the words and the limits of an id are the engine's. `ui/test/studio.test.mjs`: 1 more, 49 in all. In a browser: the journey `from_something_saved` | Added to 1, 3, 4, 5, 7, 8, 12, 14, 24 and 31 | No new line of the plan's 28 is carried: 21 still (`15-security-test-report.md`). **Decided:** below. **Limits:** six kinds, and of a workflow one shape; of a dashboard the first ten widgets that can each be said whole in one sentence, the rest named; the sentences are words a model reads, the Desk does not compare what the agent then asks of a dataset with what the widget asks, and no model was asked to follow them; a draft from a dashboard ticks `query_dataset`, which reaches every dataset of the workspace; the agent does not follow its dashboard when that changes later; two pages have the button, which is not shown under 640 px; the words in Arabic, Spanish and French have not been read by the owner; no migration |
| T4 | A policy into rules, each approved by a person: a document of the workspace read for the rules it states, by the workspace's model or by plain rules; each proposal with the policy, the section, the words it rests on, how it was read, what is unclear, what it may disagree with and what to confirm; and the rule in an agent's configuration, told to the agent with where it is from | Implemented | `engine/desk_engine/studio/policy.py` (new), `config.py`, `compile.py`, `routes/studio.py`; `ui/src/pages/studio/Builder.tsx`, `parts.tsx`, `ui/src/lib/studio.ts`, `ui/src/styles.css`, the three dictionaries; `e2e/agent_studio.py`, `e2e/fake_llm.py` | `tests/test_agent_studio_policy.py` (17): what is proposed (10); who may ask (3); the rule (4), among them the two the plan names: `test_a_document_cannot_grant_an_ability` and `test_an_invoice_description_cannot_override_a_policy`. One more in `test_agent_studio_interface.py`: every code of a reading has words, and both sides count an agent's rules the same way. `ui/test/studio.test.mjs`: 1 more, 50 in all. In a browser: the journey `a_policy_into_rules` | 9 and 29; added to 1, 3, 4, 5, 7, 8, 10, 12, 14, 22, 31, 32 and 33 | Two more of the plan's 28 lines are carried: 23 now (`15-security-test-report.md`). **Decided:** below. **Limits:** a rule is a sentence the agent is told, and the Desk checks no result against it; the flags are lists of words in four languages and a comparison of figures, and decide nothing; a restated rule's passage is checked to be in the document, the restating is not; a policy is read from the text extracted when the document was added, up to 60,000 characters, and 30 rules are answered; an agent's own rules and its rules from policies share 3,000 characters; every model is scripted; the words in Arabic, Spanish and French have not been read by the owner; no migration |
| T5 | Agent memory: what a run is told from the workspace's memory (what the workspace saved and a person approved, no personal memory, nothing that looks like a secret); a switch to run without it and an age beyond which a memory is left out, both in the version; a page for one agent with what a run would be told now and who saved it; what each run was told, in its account; figures that rest on memory named apart; and the interface a learner would have, with nothing behind it | Implemented | `engine/desk_engine/studio/memory.py` and `learning.py` (new), `config.py`, `service.py`, `activity.py`, `figures.py`, `teams.py`; `agent/harness.py`, `memory.py`, `routes/studio.py`; `ui/src/pages/studio/Builder.tsx`, `Agent.tsx`, `parts.tsx`, `ui/src/pages/Memory.tsx`, `ui/src/lib/studio.ts`, `ui/src/styles.css`, the three dictionaries; `e2e/agent_studio.py`, `e2e/fake_llm.py` | `tests/test_agent_studio_memory.py` (20): what a run is told (7); nothing is saved by itself (2), which are the two the plan names: `test_a_secret_is_not_stored` and `test_a_test_run_writes_nothing`; what is read afterwards (5); the setting (3); what is not there (3). One more in `test_agent_studio_interface.py`: the codes, the limits and the shapes of memory are the engine's. `ui/test/studio.test.mjs`: 2 more, 52 in all. In a browser: the journey `what_it_remembers` | 16; added to 1, 3, 4, 5, 6, 12, 14, 22 and 31 | No new line of the plan's 28 is carried: 23 still, with a second test under "a test run cannot change production memory" (`15-security-test-report.md`). **Decided:** below. **Not built:** summaries of earlier runs as memory (an agent is not told what its earlier runs said); a memory of one agent's own; choosing memories one by one; deleting a memory by its age; a switch for a whole workspace. **Limits:** how a real model uses a memory was not tested; the detector for secrets lets through what it does not recognise; "how long it is kept" is how old a memory may be for one agent, and nothing is deleted |
| T6 | How an agent has done: a part of an agent's page, for its owner and the workspace's admins, over the last 7, 30 or 90 days, counted from what the Desk kept (runs and how each ended, what people decided of results and of actions, corrections, how long decisions and runs took, calls that failed or were refused, what the check of figures found, the model's calls and tokens), with the cost worked out where a rate was entered and said to be worked out, no accuracy, and seven fixed rules that say what is worth a look and change nothing | Implemented | `engine/desk_engine/studio/performance.py` (new), `service.py`, `routes/studio.py`; `ui/src/pages/studio/Agent.tsx`, `ui/src/lib/studio.ts`, `ui/src/styles.css`, the three dictionaries; `e2e/agent_studio.py`; and one test of the product, `engine/tests/test_search.py` | `tests/test_agent_studio_performance.py` (19): what is counted (11); what it is not (4), among them the plan's own `test_acceptance_is_never_shown_as_accuracy`; who reads it (2); the rules with no engine (2). One more in `test_agent_studio_interface.py`: the periods, the suggestions, the shape of the answer and the panel's sentences are the engine's, and none says accuracy. `ui/test/studio.test.mjs`: 4 more, 56 in all. In a browser: the journey `how_it_has_done` | Added to 1, 2, 4, 5, 8, 12, 14, 32, 33 and 35; and the plan's own line for this step | No new line of the plan's 28 is carried: 23 still. **Decided:** below. **Not built:** a measure of accuracy of any kind; a page for all the agents of a workspace; a stored history of the counts; a suggestion that can be applied; a budget that stops an agent. **Limits:** the counts are as good as the rows; the three numbers behind the suggestions (twice, a third, a day) were not tried on real use; the cost is tokens at rates a person typed; nothing shows that a reader takes the sentence about accuracy as it is meant |
| T7 | The security pass of phase 2: agent isolation and flow security. A probe for each question, a test for what it showed, and what was found closed: an agent's search of the workspace reads what the workspace shares and nothing that is its owner's alone; what a search of conversations returns is not evidence of a figure, for an agent or for the assistant; a working copy refuses a number that is not one. And two things held by tests that were not: every route answers each kind of member as the API reference says, and what a team's run holds reaches nobody it should not | Implemented | `engine/desk_engine/agent/knowledge_tools.py`, `agent/figures.py`, `agent/harness.py`, `knowledge/search.py`; `studio/service.py`, `figures.py`, `working.py`, `abilities.py`; `ui/src/pages/Chat.tsx`, the three dictionaries; `e2e/ui_smoke.py`, `e2e/fake_llm.py` | `tests/test_agent_studio_isolation.py` (11): every route (2); what the builder keeps and a plan may hold (2); what an agent searches (5); what a team's run holds (2). `tests/test_figure_provenance.py`: 4 more. In a browser: a step added to `ui_smoke.py` | Added to 1, 2, 4, 15, 32 and 33, and to the plan's line about a figure a model produced | No new line of the plan's 28 is carried: 23 still, three of them with more tests. **Found:** four, one high, two medium, one low, none critical, none released (`15-security-test-report.md`). **Decided:** below. **Not changed:** a Google ability reads its owner's mail and drive; a document, a file or a dataset that holds a made-up figure is read as what it is. **Limits:** the probes are the authors' own and no penetration test; the sweep looks for five words in one run of one plan; every model is a script |

### Phase 3: the ecosystem

| Step | Delivers | Status | Files | Tests | Threats it closes | Result, risks and limits |
|---|---|---|---|---|---|---|
| E1 | An agent as a file: taken out of a Desk (`GET agents/{id}/export`) and brought into another as a draft (`POST agent-files`). One JSON document: the format's name, its version, and nine named parts of a configuration | Implemented | `engine/desk_engine/studio/portable.py`; `studio/service.py`, `config.py`, `routes/studio.py`; `desk_engine/web.py` (a body that is not JSON); `ui/src/pages/studio/Agent.tsx`, `Builder.tsx`, `ui/src/lib/studio.ts`, the three dictionaries; `e2e/agent_studio.py` | `tests/test_agent_studio_portable.py` (12): what is taken out (5), what is brought in (3), nothing but data (3), from one Desk to another (1). `test_agent_studio_interface.py`: 1 more. `test_adversarial.py`: 1 more. In a browser: `from_a_file` | 3, 5, 7, 8, 17, 28, 29, 30, 31, and rows 1 and 2 for the two routes | Two more of the plan's 28 lines are carried, 25 now: an imported template cannot run code, and what a file carries from where it came. **Decided:** below. **Found in the product:** a body that is not UTF-8 or is nested too deep ended in a server error on every route with a body; corrected. **Limits:** one agent a file, never a team; a file is not signed and the Desk does not say who wrote one; its words are a stranger's and are not read for what they mean; no setting by which an admin stops editors taking agents out |
| E2 | The catalog: what the Desk was shipped with that an agent can be started from (`GET agent-catalog`, `GET agent-catalog/{id}`), the five built-in templates and the files of a bundled folder, under ten categories; searched, narrowed, read before use, and opened in the builder as a draft. A file may say of itself (`about`) and hold its words in other languages (`translations`) | Implemented | `engine/desk_engine/studio/catalog.py`, `studio/catalog/*.agent.json` (5), `studio/portable.py`, `routes/studio.py`, `studio/service.py`; `engine/pyproject.toml`, `engine/packaging/build_engine.py`; `ui/src/pages/studio/Catalog.tsx`, `Builder.tsx`, `List.tsx`, `ui/src/pages/Studio.tsx`, `ui/src/lib/studio.ts`, `styles.css`, the three dictionaries; `e2e/agent_studio.py` | `tests/test_agent_studio_catalog.py` (10): what is shipped (4), the catalog (2), a folder of other people's files (4). `test_agent_studio_interface.py`: 1 more. In a browser: `from_the_catalog` | 17, 23, 37 | No new line of the plan's 28: 25 still, one of them with more tests. **Decided:** below. **Not built, on purpose:** a catalog fetched from outside the Desk, and a setting for one. **Limits:** the five files were written for this step and are not tried on the synthetic books; their Arabic, Spanish and French have not been read by a native speaker; nothing is signed, and who contributed a file is known from the repository's history only; a workspace cannot add to the catalog |
| E3 | Governance and the stops: a workspace's stop made and lifted by an admin, and the operator's for a server (`DESK_AGENTS_STOPPED`), each checked when a run would start, before each step, before each decision and again before anything is delivered; a second person, by which a version is switched on only after an admin who is not its owner has reviewed it and what an agent asks for is approved by such an admin; what an agent may do as things stand, on its page; its history from the audit log; the feed's lines for a stop, the rule and a review | Implemented | `engine/desk_engine/studio/governance.py` (new), `service.py`, `schedule.py`, `review.py`, `activity.py`; `routes/studio.py` (seven routes), `config.py`, `db.py` (migration 35); `ui/src/pages/studio/Rules.tsx` (new), `Agent.tsx`, `List.tsx`, `Activity.tsx`, `parts.tsx`, `ui/src/pages/Studio.tsx`, `ui/src/lib/studio.ts`, `ui/src/i18n/`; `e2e/agent_studio_members.py` | `tests/test_agent_studio_governance.py` (19): the stop (10), a team too (1), not by the agent (2), a second person (3), told to every member (1), what it may do now and its history (2). In `test_agent_studio_interface.py`: one more, and three holding the two stops, the five refusals and the feed's new lines to the interface. `ui/test/studio.test.mjs`: one more, 61 in all. In a browser: the journey `an_administrator_uses_the_stop` | 2, 6; added to 5, 9, 16, 19 and 21 | The plan's two lines for this step are carried: a stop blocks pending runs (`test_a_stop_blocks_pending_runs`) and an agent cannot change its own permissions (`test_a_run_changes_nothing_that_says_what_its_agent_may_do`). **Decided:** approval thresholds are the second-person rule, not amounts; limits and retention are as they were and are said so (`05`, "Governance"); the operator's stop is a setting, not a screen. **Limits:** no stop for one agent but pausing it; no limits on calls, tokens or time for an agent that runs alone; runs are kept as long as the workspace; what is in the middle of one step finishes that step; every model is scripted; migration 35 |
| E4 | The developer SDK: the format of an agent's file as a package of data, `sdk/agent-studio` (`@ofintech/agent-studio-sdk` 1.0.0): the format as a JSON Schema generated from the engine's own models (`portable.json_schema()`), its constants, a checker with no dependency, TypeScript types, three examples and fixtures (2 valid, 16 refused, each named by the reason the Desk gives); the other interfaces the plan names are said where they already are (`10-developer-sdk.md`) | Implemented | `sdk/agent-studio/` (new: `src/index.js`, `src/index.d.ts`, `schemas/v1/agent-file.schema.json`, `examples/` (3), `fixtures/` (18), `test/` (2), `README.md`, `package.json`); `engine/desk_engine/studio/portable.py` (`json_schema`); `.github/workflows/build.yml` (the `sdk` job runs the package's tests); `docs/agent-studio/10-developer-sdk.md` (new), `09` | `tests/test_agent_studio_sdk.py` (5): the schema is the engine's own, the constants are the engine's, every example is read in each of its languages, every fixture is refused for the reason its name gives, and nothing of the engine opens the package. In the package: 6 tests (`npm test` in `sdk/agent-studio`), now run by the `sdk` job | 37 | The plan's line for this step: the examples run in CI, by the engine's suite in `test` and by the package's tests in `sdk`. No new line of the plan's 28: 27 still. **Decided:** the SDK is the file format only, because a file is the one interface of the Studio a developer writes for and the Desk reads as data; no client for the API (the API reference is that) and no way to add an ability or a skill from outside the build (`10`, "Not built"). **Limits:** the JSON Schema cannot say what a cron expression is, so a timetable of four fields passes it and is refused by the checker and the Desk; the checker checks shape, and the Desk checks the words, the timetable and the abilities; the package is not published to a registry; the three examples were written for this step and their Arabic, Spanish and French have not been read by a native speaker |
| E5 | Agent Studio over the embedded gateway, version 1 (`/api/embedded/v1/studio`): a partner's server, with its integration key, reads the agents an admin named for the integration and their runs as a viewer reads them, checks a file and sees its draft with nothing saved (`studio_read`), and tests a named agent on the sample company (`studio_test`). It never runs one: no capability to run exists, and the request is refused every time | Implemented | `engine/desk_engine/embedded/studio.py` (new), `agents.py` (two capabilities), `model.py` (`studio_agents`), `routes.py`, `auth.py` (`bound`); `studio/service.py` (a test from an integration, and its report and stop for the one who started it); `db.py` (migration 36); `docs/embedded/STUDIO-API.md` (new), `docs/embedded/guides/README.md` | `tests/test_embedded_studio.py` (8): from reading to running (1), what it reads of a run (1), its own workspace only (1), what an admin takes back (1), every route and the reference (1), a test from outside (2), a file (1). `test_backup.py`: the schema number, 36 | 13 | The plan's last open line is carried: an API consumer cannot go from reading to running (`test_an_api_consumer_cannot_go_from_reading_to_running`), 28 of 28. **Decided** (by the owner, 13 December 2026, when asked): a test from outside is on the sample company only, as the integration's service user, of the agents an admin named; a run is started in the Desk by a person and never from outside. **Not built:** a way to run, save or change an agent from outside, a test on the workspace's own data from outside, approvals from outside, a page for an admin to name the agents (it is the integration's admin API, as the rest of an integration is), and a browser SDK for these routes (they take the key, which is never in a page). **Limits:** the routes share the key's 60 requests a minute with the issuing of sessions; what a viewer reads of a run is little where the result went to its owner alone; every model is scripted; migration 36 |
| E6 | The final review: the work read again as ten readers, what they found fixed or written as open; the documents that were left (02 product requirements, 03 system architecture, 16 performance, 17 what was checked of the experience, 19 release readiness); a section of the README; and the final report | Implemented | `engine/desk_engine/embedded/studio.py` (a test from outside counts against the integration's limits); `CONTRIBUTING.md`; `README.md`; `docs/agent-studio/02`, `03`, `16`, `17`, `19` (new), `images/` (five screenshots of E5's run, reduced), `15`, `18`, `20`; `docs/embedded/STUDIO-API.md` | `tests/test_embedded_studio.py`: 1 more, 9 in all | 13, 37 | Four findings: one medium (a test from outside counted against no limit), fixed with a test; one low (the contributors' guide said nothing of templates), fixed; two informational, written as open (`15`, "What the final review found"). No critical or high. **Recommendation:** ready for internal testing (`19`). **Limits:** a review by the authors, not an audit; CI has not run on the branches of E3 to E6 |

## The runs

Numbers in this file come from these runs and from no other.

- **S0, baseline on `57eaa2b`:** described in `01-architecture-assessment.md`.
- **S1, local run of 11 December 2026** on the S1 commit, Python 3.13.18 with library versions older than the pins
  (CI, on Python 3.12 with the pinned versions, is the authority and has not run on this commit yet):
  `python -m unittest discover -s tests -t .` in `engine/`: 959 tests passed in 174 s (922 before, 37 new).
  `ruff check --select S --ignore S101,S110,S314,S603,S608 desk_engine` and `ruff check --select F . ../e2e`: clean.
  `node scripts/i18n.mjs`: 2,071 of 2,071 strings in Arabic, Spanish and French, as before; no string was added to
  the interface. `npm test` in `ui/`: 14 passed. `python fixtures/validate.py`: 6 of 6. Not run here: the type
  check and the build of the interface, and the browser checks; S1 changes no file they read, and CI runs them.
- **S1, each control removed in turn** (same day, same machine): 24 single changes that each break one rule of the
  record (accept an unknown field, read an agent without its workspace, let a viewer create, restore the wrong
  version, let another editor or an admin change an agent, keep a hidden character, a secret or a placeholder, skip
  the checks at switching on, and so on) were applied to a working copy one at a time; at least one test failed for
  each of the 24. The script that does this is not in the repository, so this is a statement about that run and
  not something CI repeats.

- **S2, local run of 11 December 2026**, same machine: 980 tests passed in 171 s (959 before, 21 new); ruff S and F
  clean. Each of 26 single changes that break one rule of S2 (the turn not narrowed to the list, a paused agent's
  run going on, the agent's row readable as a workflow, deleting an agent deleting its runs, and so on) was applied
  in turn to a working copy and at least one test failed for each; two were not noticed at first and tests were
  added for them.

- **S3, local run of 11 December 2026**, same machine. Engine suite: 986 tests passed in 171 s (980 before, 6 new);
  ruff S and F clean. Interface: `node scripts/i18n.mjs`, 2,275 of 2,275 strings in Arabic, Spanish and French
  (2,071 before, 204 new, none missing and none unused); `npm test`, 28 passed (14 before, 14 new);
  `node build.mjs` builds. `python e2e/agent_studio.py` passed in 13 s of wall time (headless Chromium, Playwright
  for Python), and `python e2e/ui_smoke.py` passed in 34 s with the rail's new entry.
  The type check here was `tsc` with a stand-in for React's type definitions, which are not on this machine
  (implicit `any` is an error in it, as in CI): no error in the new files. **CI's `npx tsc --noEmit`, with React's
  own definitions, has not run on this commit and is the authority.**
- **S3, what that browser run measured** (one run, one machine, an empty workspace; a timing from a script is not a
  study with people): opening the section for the first time, to its first words, 72 ms; saving an agent and
  switching it on, to its page, 136 ms; opening the list with one agent, 89 ms. Creating an agent by hand takes the
  five steps and three things that must be given: a name, one responsibility or rule, and one ability.
- **S3, the size of the interface**, `node build.mjs` on `57eaa2b` and on the S3 commit with esbuild 0.28.2:
  `app.js` 1,347,266 bytes (353,345 gzipped) before and 1,475,716 (384,990) after; `app.css` 48,292 (9,728) before
  and 51,567 (10,314) after. Most of the growth is the 204 new strings, each kept in three dictionaries.

- **S4, local run of 11 December 2026**, same machine. Engine suite: 1,008 tests passed in 179 s (986 before, 22
  new); ruff S and F clean. Translations: 2,297 of 2,297 in each language (22 new). `npm test` in `ui/`: 29 passed
  (1 new). `python e2e/agent_studio.py` passed with the new journey (a draft from a sentence, read, changed and
  saved) and with a name made of markup shown as words. Each of 23 single changes that break one rule of the
  proposal (take every field, tick an ability that sends, read a cron expression or a time zone from a reply, keep
  a refused text, give the model tools, write the sentence into the instructions, save the draft, keep the sentence
  in the audit log, let a viewer propose, and so on) was applied in turn to a working copy and at least one test
  failed for each. The first run caught 21 of 24: two tests were strengthened, and one change turned out to alter
  nothing (a guard that cannot be reached) and was dropped from the list.
- **S4, found and corrected:** until this step `GET /api/w/{ws}/workflow-runs/{id}` served an agent's run whole to
  any member, and so did the agent's own run route. Nothing had been released. Both are covered now by
  `test_what_a_run_produced_is_read_by_its_owner_by_admins_and_by_those_it_was_delivered_to`.

- **S5, local run of 12 December 2026**, same machine. Engine suite: 1,045 tests passed in 190 s
  (1,008 at S4; 1 new for the CSV correction, 6 for the Anomalies change and 30 for this step). ruff S and F clean.
  Translations: 2,303 of 2,303 in each language (6 new since S4: 2 for the Anomalies page, 4 for the templates).
  `npm test` in `ui/`: 29 passed. `python e2e/agent_studio.py` passed with the new journey (an agent from a
  template, saved without a ledger, switched on and run once the synthetic ledger was imported; the Anomalies page
  on the same books) and with the templates read in Arabic; `python e2e/ui_smoke.py` passed.
- **S5, each control removed in turn** (same day, same machine): 22 single changes that each break one rule of the
  step (tick an ability its owner cannot use, tick what creates or sends, offer it where it cannot be used, tick
  what needs more than a ledger, send a template's result to everyone, open an unknown template, save on opening,
  let a viewer open one, load the books unmarked or twice or half, remove every dataset, and so on) were applied to
  a working copy one at a time. The first run caught 20; a test was added for each of the other two (a load that
  fails half way, a build that does not carry the books) and all 22 are caught. For the Anomalies change, 16 of
  16, after two cases were added to its test for the two the first run missed.
- **S5, what the books found** in code that existed before the Studio, each corrected in a commit of its own with
  its own test: a posting and its reversal were reported as "posted twice"; a supplier paid twice among open bills
  was reported nowhere; a CSV row with a doubled quote inside a field, when the first such field came after the
  first 20,000 characters of the file, was imported one column to the right.
- **S5, the figures in `06-financial-integrity.md` and in the tests** are those of `expected.json`, written by
  `fixtures/agent-studio/generate.py` with seed 20261211. They are compared with the engine's answers in the suite
  above and are not copied from them.
- **S5, the size of the interface**, `node build.mjs` with esbuild 0.28.2: `app.js` 1,500,928 bytes
  (391,748 gzipped) and `app.css` 52,117 (10,434). At S3 they were 1,475,716 (384,990) and 51,567 (10,314).

- **S6, local run of 12 December 2026**, same machine (Python 3.13.18 with library versions older than the pins; CI
  has not run on any commit of this branch). Engine suite on the S6 commit's tree: 1,084 tests passed in 210 s
  (1,045 at S5; 3 for the conversation of a run, 6 for the schedule on a changed clock, 29 for the test run, 1 more
  in the interface's file). ruff S (`desk_engine`) and F (`engine`, `e2e`, `fixtures`) clean. Translations: 2,392
  of 2,392 in each language, none missing and none unused (89 new for the test run). `npm test` in `ui/`: 31 passed.
  `python e2e/agent_studio.py` passed with the new journey; `python e2e/ui_smoke.py` passed. Not run here: the type
  check with React's own types, and the checks CI alone runs (secret scan, dependency audits, desktop builds, the
  server image).
- **S6, each control removed in turn** (same day, same machine): 69 single changes that each break one rule of the
  step were applied to a working copy one at a time, and at least one test failed for each. They include: copy
  rows dated later, leave the day itself out, drop a row with no date, cut on the latest date, copy every close,
  skip the roles of the accounts, keep a copy after its test, let a stand-in run the tool, hand an ability the
  engine, run every ability, keep an ability its list or its owner's role lost, believe a stored record over the
  list, give a test the registry's tools, tell it of the workspace as it is, run every step of the agent, notify
  on failure, make its conversation its owner's, let an admin start one, let anybody read one, serve a test as a
  run, end a test after today, send its entries to a webhook, report an unpriced cost as zero, treat a settled
  date order as assumed, give figures for a statement that kept no other reading. The first run of 64 caught 64.
  Five more were written for the rule that a copy is not closed under an ability still reading it; the first run
  caught four of them and the test was strengthened for the fifth. The script is not in the repository.
- **S6, the conversation of a run, found and corrected in a commit of its own:** a probe on the S5 commit, as a
  second editor and as a viewer, listed the conversation of a run that was for its owner only and read its result
  there. Nothing had been released. `tests/test_conversations.py` and two tests in
  `tests/test_agent_studio_abilities.py`; 8 of 8 single changes to the rule were caught. Engine suite on that
  commit: 1,048 passed in 201 s.
- **S6, a schedule on the night the clocks go back, found and corrected in a commit of its own** while preparing
  S7's clock tests: for `30 1 * * *` in Europe/London on 25 October 2026, asked at 01:10 UTC, the next time came
  back as 00:30 UTC, in the past. `tests/test_cron_clock_changes.py`, 6 tests of which 3 fail on the commit
  before. Engine suite on that fix alone, on top of `57eaa2b`: 928 passed in 175 s (922 before).
- **S6, measured in the browser run** (headless Chromium, this machine, a scripted model that answers at once): a
  test on the sample company, from pressing *Start the test* to its report, 1.9 s, 1.9 s and 2.4 s in three runs.
  With a real model the time is the model's. No other timing of a test is stated anywhere.
- **S6, the size of the interface**, same build: `app.js` 1,564,899 bytes (407,453 gzipped) and `app.css` 52,664
  (10,526). Most of the growth is the three dictionaries.

- **S7, local run of 12 December 2026**, same machine (Python 3.13.18 with library versions older than the pins; CI
  has not run on any commit of this branch). Engine suite on the S7 commit's tree: 1,132 tests passed in 216 s
  (1,084 at S6; 8 for a run cut short or a conversation stopped under it, 1 for a schedule on a changed time zone,
  38 for the timetable, 1 more in the interface's file). ruff S (`desk_engine`) and F (`engine`, `e2e`, `fixtures`)
  clean. Translations: 2,426 of 2,426 in each language, none missing and none unused (34 new). `npm test` in
  `ui/`: 34 passed (3 new). `python e2e/agent_studio.py` passed with the new journey, in which the engine's own
  scheduler starts the runs: a time that had passed, a late run with the times it counted, a time left out, a run
  stopped by its owner, a run ended because nobody decided. `python e2e/ui_smoke.py` passed.
  `python fixtures/validate.py`: 6 of 6. Not run here: the type check with React's own types, and the checks CI
  alone runs (secret scan, dependency audits, desktop builds, the server image).
- **S7, each control removed in turn** (same day, same machine): 75 single changes that each break one rule of
  the step were applied to a working copy one at a time, with the timetable's tests, those of a run cut short,
  the interface's and the workflow engine's own; at least one test failed for each of the 75 in the first run.
  They include: let the table hold two runs for one time, key a time on the UTC clock and not the timetable's,
  leave the zone out of the key, not move the timetable on with the run, start beside a run that is working,
  never end a run that only waits when the next time comes, end one that is working, count the passed times
  without an end or not at all, leave a late run out unless told to run it, run it late where the timetable says
  to leave it out, try a run again that was started by hand, try again after any failure, after an approval was
  given, after a call that creates, count an ability the Desk no longer knows as nothing done, try without an
  end, tell the owner of a failure that will be tried again, keep a waiting try when a newer run starts or the
  agent is paused, start the tries before the timetables are read, let nothing run out of time, end a run and
  leave its approvals open or its assistant working, let any editor stop a run, cut a run while an approved
  action is carried out or while it delivers, start a time for an owner who cannot act, let a member who was
  removed or made a viewer keep their agents' runs, make the calls a model asked for after the agent was stopped,
  end a run twice, give a run the day in UTC. A 76th was added afterwards for a gap found by reading and not by
  the script: a person stopping a test was written to the audit log without the mark that keeps a test's entries
  from an outgoing webhook. It has a test now, which fails without the mark. The script is not in the repository.
- **S7, three defects of the workflow engine, each corrected in a commit of its own before the step** and each
  with a test that fails on the commit before it. A run whose assistant was cut short by a restart waited for
  ever: 4 tests, 3 failing before; engine suite on that fix alone, on top of `57eaa2b`, 926 passed in 179 s
  (922 before). A conversation stopped or deleted under a waiting run left the run waiting: 4 tests, 2 failing
  before; 930 passed in 172 s. A schedule that follows its workspace's clock kept the old zone when the
  workspace's time zone was changed: 1 test, failing before; 923 passed in 176 s.
- **S7, measured in the browser run** (headless Chromium, this machine, a scripted model that answers at once): a
  test on the sample company, from pressing *Start the test* to its report, 1.9 s. No timing of a scheduled run
  is stated: the scheduler comes round every fifteen seconds, so a run starts up to fifteen seconds after its time.
- **S7, the size of the interface**, same build: `app.js` 1,588,383 bytes (412,116 gzipped with `gzip -9`) and
  `app.css` 52,916 (10,537).

- **S8, local run of 12 December 2026**, same machine (Python 3.13.18 with library versions older than the pins; CI
  has not run on any commit of this branch). Engine suite on the S8 commit's tree: 1,151 tests passed in 199 s
  (1,132 at S7; 18 in the new file, 1 more in the interface's). ruff S (`desk_engine`) and F (`engine`, `e2e`,
  `fixtures`) clean. Translations: 2,562 of 2,562 in each language, none missing and none unused (138 written,
  2 that were no longer used removed). `npm test` in `ui/`: 38 passed (4 new). `python e2e/agent_studio.py`
  passed with a new journey: a result sent back once and then approved, an action rejected, an approval closed by
  the engine's own scheduler after a dataset was imported while it waited, the activity, a phone and Arabic.
  `python e2e/ui_smoke.py` passed. `python fixtures/validate.py`: 6 of 6. Not run here: the type check with
  React's own types, and the checks CI alone runs.
- **S8, each control removed in turn** (same day, same machine): 74 single changes that each break one rule of the
  step, applied to a working copy one at a time. In the first run a test failed for 68 of them. The six that no
  test noticed: a workflow's approval taken for an agent's; the abilities left out of what makes two versions
  the same work; the people an approval reaches only counted; the run's place left at the reading while the
  work is done again; a step that was sent back shown as under way; a page of the feed without an end. A test was
  written or widened for each, and the six were run again: 6 of 6. The others include: any editor decides, an
  admin or the owner does not, the approvals do not ask the Studio at a decision or at use, an approval given
  whatever changed, one that no longer stands left open or its run left waiting, nothing written beside it and
  given all the same, the agent, the result, the people or the data free to change under it, the data's mark
  blind to a rewrite or to an addition, a colleague's name not looked up again, the approver no longer needed to
  be able to, an approval void from the start left to wait, one nobody decided never closed, changes asked for
  without end, a request for changes taken for a plain rejection and the reverse, a person's words not held to
  an agent's rules, everybody reading the card, the list or a run's activity, an agent's action or result told
  in the approval's summary, every editor told, the start of a long result on the card, the feed telling of
  tests, and the scheduler asking its question on the event loop. The script is not in the repository.
- **S8, found by the suite and not by the step's own tests**: the first version asked the scheduler's question
  about waiting approvals on the event loop's own thread. `tests/test_loop_reads.py`, which was there before the
  Studio, failed. The question is now asked from the read pool through an index that holds only the approvals
  that wait (the plan was read: `SCAN a USING INDEX ix_approvals_pending`).
- **S8, the size of the interface**, same build: `app.js` 1,663,503 bytes (428,378 gzipped with `gzip -9`) and
  `app.css` 54,012 (10,719).

- **S9, local run of 12 December 2026**, same machine (Python 3.13.18 with library versions older than the pins; CI
  has not run on any commit of this branch). Engine suite on the S9 commit's tree: 1,166 tests passed and 400
  subtests in 217 s (1,151 at S8; 14 in the new file, 1 more in `test_approvals_and_audit.py`), counted by area in
  `18-regression-test-report.md`. ruff S (`desk_engine`) and F (`engine`, `e2e`, `fixtures`) clean. Translations:
  2,569 of 2,569 in each language, none missing and none unused (7 written). `npm test` in `ui/`: 39 passed (1 new).
  All eleven browser and server checks CI runs passed, one after another: `multi_tenant` 41 of 41, `ui_smoke`,
  `agent_studio`, `agent_studio_members` (new: four journeys, 14 screenshots), `bundle_cache`, `installable`,
  `install_sh` 21 of 21, `figures_fit`, `site_check`, `site_serving`, `session_browser` 22 passed and 4 recorded as
  not verified, as on every run. `python fixtures/validate.py`: 6 of 6. Not run here: the type check with React's
  own types, the secret scan, the dependency audits, the desktop app's tests and builds, the SDK's tests and the
  server image.
- **S9, each control removed in turn** (same day, same machine): 31 single changes that each break one control this
  step added or relies on, with `test_agent_studio_security`, `test_approvals_and_audit` and `test_data` run for
  each. 30 made a test fail at the first run. The one that did not was a second guard in `figures.with_a_reading`
  that no path reaches; it was removed from the code.
- **S9, found by calling every ability with arguments written from its schema**: a dataset query with an empty
  list of measures reached the database as `SELECT  FROM …`. Corrected in a commit of its own.
- **S9, the size of the interface**, same build: `app.js` 1,671,972 bytes (429,994 gzipped with `gzip -9`) and
  `app.css` 54,012 (10,719); 8,469 bytes of script more than at S8.

- **T1, local run of 12 December 2026**, same machine (Python 3.13.18 with library versions older than the pins; CI
  has not run on any commit of this branch), on commit `f18d949` with the step's changes on top. Engine suite as
  CI runs it (`python -m unittest discover -s tests -t .`): 1,206 tests, none failed, in 238 s. The same under
  pytest: 1,206 passed and 400 subtests in 243 s (1,166 at S9; 39 in the new file, 1 more in
  `test_agent_studio_interface.py`), counted by area in `18-regression-test-report.md`. ruff S (`desk_engine`) and
  F (`engine`, `e2e`, `fixtures`) clean. Translations: 2,711 of 2,711 in each language, none missing and none
  unused (142 written). `npm test` in `ui/`: 42 passed (3 new). All eleven browser and server checks CI runs
  passed, one after another: `multi_tenant` 41 of 41, `ui_smoke`, `agent_studio` (with the new journey `a_team`,
  nine screenshots of it), `agent_studio_members`, `bundle_cache`, `installable`, `install_sh` 21 of 21,
  `figures_fit`, `site_check`, `site_serving`, `session_browser` 22 passed and 4 recorded as not verified, as on
  every run. `python fixtures/validate.py`: 6 of 6. Not run here: the type check with React's own types, the secret
  scan, the dependency audits, the desktop app's tests and builds, the SDK's tests and the server image.
- **T1, each control removed in turn** (same day, same machine): 73 single changes that each break one rule of a
  team, with `test_agent_studio_teams` run for each as CI runs it. All 73 made a test fail, each one a test written
  for that rule. **This was the second pass, and the first is not counted.** The first reported 71 of 71 and was
  wrong in three ways that were found by reading which test had caught what: two tests of the file failed by
  themselves under `unittest` (they had passed under pytest), because each asserted something the engine does a
  moment later on its own loop, which the test's thread did not wait for; and one change left a file that could not
  be imported, which the script counted as a rule noticed. The script now runs the tests twice before it changes
  anything and stops if they fail, refuses a change that does not compile, and requires a failing run to name its
  test. Both tests were made to wait for what they assert, and which reading is asked first no longer depends on
  which step happens to end first. The script is not in the repository.
- **T1, found by taking controls away**: a team's steps are stopped a moment after the team's run has ended. A Desk
  that stopped in that moment left a step as it was, and one that was waiting for a person went on waiting. The
  scheduler's round now stops any step whose team's run has ended, and a step that was carrying out an approved
  action at that moment is stopped by the same round once it has finished it.
- **T1, found by its own tests while it was built**: a result longer than a task may be, handed to the next step,
  made that step impossible to start with an error of a kind the plan did not expect, and the run waited for ever.
  What is handed on is now kept with the step's run and not written into its task, a step that cannot be turned
  into a run is a step that did not finish, and a plan that cannot be looked at at all ends its run as failed.
- **T1, tests of earlier steps that were changed**: `test_backup.py` (the schema number, 30 became 31);
  `test_agent_studio_abilities.py` (the fields somebody who may not read a run is given are pinned by name, and two
  were added to them: `team` and `part_of`, both empty for an agent's own run); `test_agent_studio_interface.py`
  (22 reasons where there were 16, the codes that begin with `team_`, and the words for a reading in a plan);
  `test_agent_studio_security.py` (the journey `a_team` is among those the report must name). No assertion was
  loosened.
- **T1, the size of the interface**, same build: `app.js` 1,771,868 bytes (452,402 gzipped with `gzip -9`) and
  `app.css` 54,756 (10,813); 99,896 bytes of script more than at S9. The three dictionaries grew by 54,802 bytes
  of source for the 142 sentences.

- **T2, local run of 13 December 2026**, same machine (Python 3.13.18 with library versions older than the pins; CI
  has not run on any commit of this branch), on commit `4db336f` with the step's changes on top. Engine suite as
  CI runs it (`python -m unittest discover -s tests -t .`): 1,234 tests, none failed, in 241 s. The same under
  pytest: 1,234 passed and 418 subtests in 236 s (1,206 at T1; 26 in the new file, 1 more in
  `test_agent_studio_interface.py`, 1 more in `test_ui_cache.py`), counted by area in
  `18-regression-test-report.md`. ruff S (`desk_engine`) and F (`engine`, `e2e`, `fixtures`) clean. Translations:
  2,863 of 2,863 in each language, none missing and none unused (166 written, 14 that nothing used any more taken
  out). `npm test` in `ui/`: 48 passed (6 new). All eleven browser and server checks CI runs passed, one after
  another: `multi_tenant` 41 of 41, `ui_smoke`, `agent_studio` (with the new journey `a_flow`, eleven screenshots of
  it), `agent_studio_members`, `bundle_cache`, `installable`, `install_sh` 21 of 21, `figures_fit`, `site_check`,
  `site_serving`, `session_browser` 22 passed and 4 recorded as not verified, as on every run.
  `python fixtures/validate.py`: 6 of 6. Not run here: the type check with React's own types,
  the secret scan, the dependency audits, the desktop app's tests and builds, the SDK's tests and the server image.
- **T2, each control removed in turn** (same day, same machine): 93 single changes that each break one rule the
  flow added, with `test_agent_studio_flow`, `test_agent_studio_interface` and `test_ui_cache` run for each as CI
  runs them; and the 73 changes of T1 made again on this step's code, their places brought up to it, with
  `test_agent_studio_teams`. All 93 and all 73 made a test fail, each one a test written for that rule. **This was
  the fourth pass, and the first three are not counted.** The first reported 89 of 92: three changes went unnoticed (a condition about any step counting as error
  handling; a notification going out by e-mail too; a working copy that is not a configuration at all), each of
  which got a test, and one test of the file failed by itself now and then, because it asserted what a step had
  kept while that step could still be at work, so it was made to wait for both steps. The second and the third
  each reported every change caught, and reading which test had caught what showed changes of T1 "caught" also by
  tests that had nothing to do with them. The passes for the two steps ran side by side and kept both processors
  busy, and under that load two tests of teams failed by themselves:
  `test_nothing_is_lost_or_done_twice_when_the_desk_stops_in_the_middle` in 3 of 14 runs made to see it, and
  `test_stopping_a_run_reaches_every_step` in 1 of 6 runs of the whole file. Both read the database from the
  test's own thread at a moment the engine, on its thread, had not reached: the first wrote into a step's row as
  soon as the plan said the step was running, which the plan says while the step is still on its way to the model;
  the second read an approval in the moment between two statements of the function that ends a run. Two helpers
  of the tests were changed and no rule of the engine: `under_way` waits until the step's own run has come to its
  assistant and the model has heard from it, and `until` lets the engine's loop come round once more before the
  test reads on, so that the function which made the awaited thing true has run to its end. After the first
  change the first test passed 24 of 24 runs and the two files 8 of 8 with every processor kept busy; after the
  second, the fourth pass ran the tests of teams 75 times and those of the flow 95 times side by side, and no
  change was caught by a test that had nothing to do with it. On the engine's one thread neither pair of moments
  can fall apart: nothing but a test writes a run's row from another thread, and a decision on an approval is made
  on the engine's thread. The script is not in the repository.
- **T2, found while it was built** (each with its test in `test_agent_studio_flow.py`, and told in
  `15-security-test-report.md`, "What the flow added"): a step that delivers a communication was first handed its
  content by the code that starts it, and now reads what was kept with the team's run when the approval was asked
  for; a plan could ask for an approval on a condition and go on to a step that makes something with nobody asked
  where the condition did not hold; a figure one agent made up and the next repeated was shown as found at a
  decision in the middle of the plan; a KPI answered in a shape the reader of figures did not expect ended the
  reading with an error of the wrong kind instead of leaving the figure out; and a file of the build that is gone
  was answered with the app's page.
- **T2, a rule that was there and had no test**: a step the Desk does by itself is tried again after a wait inside
  its own run. That a run which ends in that wait takes the step with it (the engine cancels the step's task where
  it halts a run, `schedule.halt`) was shown by no test until this step, where such waits first exist; with the
  cancelling taken out, the new test fails.
- **T2, tests of earlier steps that were changed**: `test_backup.py` (the schema number, 31 became 32);
  `test_tenant_isolation.py` (`slot` is not a resource of its own); `test_ui_cache.py` (two more names that may be
  kept for a year, and the test of a file that is gone); `test_agent_studio_teams.py` (the code of a plan with no
  work in it is `team_no_work`, where it was `team_no_agent_step`; a condition has five fields where it had two,
  and what a comparison refuses was added beside them; a step with no heading and no agent is named by the
  interface, so the engine gives it no title; an approval in a plan says which kind it is, `as`; and the helper
  above); `test_agent_studio_interface.py` (the kinds of step, the sources and their figures, the audiences, the
  comparisons, the codes of a plan and the words for each are held to the engine's); `test_agent_studio_security.py`
  (the journey `a_flow` is among those the report must name); and the helper `until` of
  `test_agent_studio_approvals.py`, `test_agent_studio_timetable.py` and `test_workflow_cut_short.py`, which the
  tests of teams and of the flow use too (above). No assertion was loosened.
- **T2, the size of the interface**, same build. Three files of script where there was one: `app-….js` 743,669
  bytes (200,979 with `gzip -9`), `chunk-….js` 1,137,950 (277,811), which holds what the app shares with the part
  that is loaded later, and `Flow-….js` 6,123 (2,450); `app-….css` 58,532 (11,432). Together 1,887,742 bytes of
  script, 115,874 more than at T1, of which a browser fetches 1,881,619 when the app opens and 6,123 when the flow
  view is first opened. The three dictionaries grew by 58,395 bytes of source for the 166 sentences. In the one run
  of the journey on this machine, the flow view stood 65 ms after the click that first opened it, its file
  fetched from the same machine; that is one measurement and no study.

- **T3, local run of 13 December 2026**, same machine (Python 3.13.18 with library versions older than the pins; CI
  has not run on any commit of this branch), on commit `376cfcc` with the step's changes on top. Engine suite as
  CI runs it (`python -m unittest discover -s tests -t .`): 1,248 tests, none failed, in 229 s. The same under
  pytest: 1,248 passed and 418 subtests in 234 s (1,234 at T2; the 14 more are the new file), counted by area in
  `18-regression-test-report.md`. ruff S (`desk_engine`) and F (`engine`, `e2e`, `fixtures`) clean. Translations:
  2,882 of 2,882 in each language, none missing and none unused (19 written). `npm test` in `ui/`: 49 passed (1
  new). `python fixtures/validate.py`: 6 of 6. All eleven browser and server checks CI runs passed, one after
  another, at the third time (below): `multi_tenant` 41 of 41, `ui_smoke`, `agent_studio` (ten journeys, with the
  new `from_something_saved` and three screenshots of it), `agent_studio_members`, `bundle_cache`, `installable`,
  `install_sh` 21 of 21, `figures_fit`, `site_check`, `site_serving`, `session_browser` 22 passed and 4 recorded
  as not verified, as on every run. Not run here: the type check with React's own types, the secret scan, the
  dependency audits, the desktop app's tests and builds, the SDK's tests and the server image.
- **T3, each control removed in turn** (same day, same machine): 64 single changes that each break one rule of the
  step, with `test_agent_studio_saved` and `test_agent_studio_interface` run for each as CI runs them, on a copy of
  the step's final code. All 64 made a test fail, each one a test written for that rule. This was the second
  pass. The first, of 59 changes, reported 55: an agent's own row could be offered as a workflow, and be turned
  into an agent again, a forecast that had been put away could be offered or hide the version before it, and the
  number of things listed could be anything, without a test noticing. Each got a test: an agent's row shaped like
  a workflow that asks a question, a forecast whose newer version was put away, and more dashboards than are
  listed. Five changes were then added with a test that did not exist at the first pass
  (`test_what_is_read_is_what_was_saved_and_nothing_about_what_anybody_did`): the list or a draft made to look at
  the audit log, at sessions, at runs, at conversations and at a form that was not saved. The script is not in
  the repository.
- **T3, found while it was built**: the module's own first description of itself, and the documents written from
  it, said the Desk keeps no account of what a person opens, clicks or types. That is not so: the Desk keeps an
  audit log of what people do, the moment a session was last used, conversations and, since T2, a form that was
  not saved. What is true, and is what is now written and tested, is that none of it is read to offer a saved
  thing or to make a draft. A forecast was first offered once for each group, which hid its scenarios, though the
  ability that reads a forecast finds it by name and scenario; it is now offered once for each scenario. A
  dashboard's header button made the page 252 px wider than a phone's window, where it had been 68 px wider
  before (one measurement each, headless Chromium at 390 px), so the button is not shown under 640 px.
- **T3, two failures of the browser checks that were not this step's code.** The first sequence stopped in
  `on_its_timetable` (S7): the journey counts hours back from the hour the clock shows and writes that into the
  agent's row, and the scheduler, which comes round within fifteen seconds, counts the times that have passed
  from the hour it shows then. The journey did the first in the last seconds before 02:00 and the scheduler came
  at 02:00:08 (the run's own record), so the run that was left out said three later times had passed where the
  journey expects two. Nothing of the engine
  was wrong. The journey now waits for the turn of an hour that is less than 45 seconds away; before that it
  could fail in up to about fifteen seconds of every hour, in CI too. The tests of the engine that count hours the
  same way (`hour` in `test_agent_studio_timetable.py`, `comes` in `test_agent_studio_teams.py`) write the time
  and call the scheduler in the next statement, a few milliseconds apart, and were left as they are. The second
  sequence stopped with `from_something_saved` not defined: the journey had been written below the line that
  starts the script, and until then it had only been run from a wrapper that imports the file, where that makes
  no difference. It was moved, and the third sequence ran the script as CI does.
- **T3, tests of earlier steps that were changed**: `test_agent_studio_interface.py` (the kinds of saved thing,
  the three codes a draft from one can ask with, the code of a name that is refused and the limits of an id are
  held to the engine's, and a sentence for each is required); `test_agent_studio_security.py` (the journey
  `from_something_saved` is among those the report must name); `e2e/agent_studio.py` (the wait above). No
  assertion was loosened.
- **T3, the size of the interface**, same build: `app-….js` 746,207 bytes (201,629 with `gzip -9`), `chunk-….js`
  1,154,148 (281,686), `Flow-….js` 6,123 (2,448) and `app-….css` 58,935 (11,484). Together 1,906,478 bytes of
  script, 18,736 more than at T2, of which a browser fetches 1,900,355 when the app opens. The three dictionaries
  grew by 10,597 bytes of source for the 19 sentences.

- **T4, local run of 13 December 2026**, same machine (Python 3.13.18 with library versions older than the pins; CI
  has not run on any commit of this branch), on commit `b483287` with the step's changes on top. Engine suite as
  CI runs it (`python -m unittest discover -s tests -t .`): 1,266 tests, none failed, in 239 s. The same under
  pytest: 1,266 passed and 418 subtests in 240 s (1,248 at T3; 17 in the new file and 1 more in
  `test_agent_studio_interface.py`), counted by area in `18-regression-test-report.md`. ruff S (`desk_engine`)
  and F (`engine`, `e2e`, `fixtures`) clean. Translations: 2,939 of 2,939 in each language, none missing and none
  unused (57 written). `npm test` in `ui/`: 50 passed (1 new). `python fixtures/validate.py`: 6 of 6. All eleven
  browser and server checks CI runs passed, one after another, the first time: `multi_tenant` 41 of 41,
  `ui_smoke`, `agent_studio` (eleven journeys, with the new `a_policy_into_rules` and six screenshots of it),
  `agent_studio_members`, `bundle_cache`, `installable`, `install_sh` 21 of 21, `figures_fit`, `site_check`,
  `site_serving`, `session_browser` 22 passed and 4 recorded as not verified, as on every run. Not run here: the
  type check with React's own types, the secret scan, the dependency audits, the desktop app's tests and builds,
  the SDK's tests and the server image.
- **T4, each control removed in turn** (same day, same machine): 79 single changes that each break one rule of the
  step, with `test_agent_studio_policy` and `test_agent_studio_interface` run for each as CI runs them, on a copy
  of the step's final code. All 79 made a test fail, each one a test written for that rule. This was the second
  pass. The first, of 78 changes on code that changed afterwards, reported 71. The seven it left unnoticed: a new
  paragraph joined to a list item before it, and a list item read with the one after it (no test had a list
  without full stops); a heading carried unchecked (no heading held a placeholder); an extra key of one rule of a
  model's reply not reported (the test's reply had the same key at its top); a limit flagged although it has its
  figure, and the same figure taken for a disagreement (no test had either); and a line that reset two counts
  when the plain rules take over from a model, which nothing can have counted by then. Six got a test. The line
  was dead code and was taken out. The script is not in the repository.
- **T4, found while it was built**, each with its test in `test_agent_studio_policy.py`. A sentence that lay where
  the knowledge base ends one part of a document and begins the next was read twice, or was split and lost: the
  knowledge base repeats the last words of a part at the start of the next, and writes what is left of a
  paragraph it had to cut as if it were a new paragraph; the first test that sent a long paragraph through the
  knowledge base's own code lost its fifty-sixth sentence. Where a long document stops being read, the reading
  stopped in the middle of a sentence, and half a sentence was proposed as a rule. An agent's rules from
  policies, told to it with where each is from, could have made its task longer than the 8,000 characters the
  engine's step takes, which is only found out when the agent is switched on; they now share the 3,000 characters
  of the agent's own rules, and the largest agent that can be saved still compiles. The first interface showed
  the policy's name and heading inside one translated sentence, where an English heading that begins with a
  number was put in the wrong order in Arabic; each is now set apart from the words around it. And the journey's
  stand-in model counted sections from two where the Desk counts from one, so every rule it listed was dropped as
  resting on nothing, which is what the check is for.
- **T4, tests of earlier steps that were changed**: `test_agent_studio_interface.py` (the four lists of codes of a
  reading and a sentence for each, the limits of a rule, the refusals that begin with `policy_`, and the count of
  an agent's rules held to the interface's); `test_agent_studio_security.py` (the journey `a_policy_into_rules`
  is among those the report must name). No assertion was loosened.
- **T4, the size of the interface**, same build: `app-….js` 752,294 bytes (203,186 with `gzip -9`), `chunk-….js`
  1,195,373 (291,157), `Flow-….js` 6,123 (2,449) and `app-….css` 59,817 (11,611). Together 1,953,790 bytes of
  script, 47,312 more than at T3, of which a browser fetches 1,947,667 when the app opens. The three dictionaries
  grew by 26,484 bytes of source for the 57 sentences.
- **T5, local run of 13 December 2026**, same machine (Python 3.13.18 with library versions older than the pins; CI
  has not run on any commit of this branch), on commit `6812ec9` with the step's changes on top. Engine suite as
  CI runs it (`python -m unittest discover -s tests -t .`): 1,287 tests, none failed, in 248 s. The same under
  pytest: 1,287 passed and 462 subtests in 245 s (1,266 at T4; 20 in the new file and 1 more in
  `test_agent_studio_interface.py`), counted by area in `18-regression-test-report.md`. ruff S (`desk_engine`)
  and F (`engine`, `e2e`, `fixtures`) clean. Translations: 2,970 of 2,970 in each language, none missing and none
  unused (31 written). `npm test` in `ui/`: 52 passed (2 new). `python fixtures/validate.py`: 6 of 6. All eleven
  browser and server checks CI runs passed, one after another: `multi_tenant` 41 of 41, `ui_smoke`,
  `agent_studio` (twelve journeys, with the new `what_it_remembers` and six screenshots of it),
  `agent_studio_members`, `bundle_cache`, `installable`, `install_sh` 21 of 21, `figures_fit`, `site_check`,
  `site_serving`, `session_browser` 22 passed and 4 recorded as not verified, as on every run. This was the second
  time they were run (below). Not run here: the type check with React's own types, the secret scan, the
  dependency audits, the desktop app's tests and builds, the SDK's tests and the server image.
- **T5, what failed the first time the final checks were run, and why.** They were started beside the pass that
  removes each control in turn, on a machine with two processors. (1) Under `unittest`, one test of the existing
  product failed: `test_search.py`, `test_everything_search_and_cited_answer`, with the stand-in model's default
  answer where the scripted one was expected. The test creates a file, and the Desk has a model review a new file
  in the background (`files/review.py`); under load that call came after the test had scripted its next answer,
  and took it. The same test passed under pytest minutes later and in every run before. It is a race in a test
  of the product, which this branch does not touch; it is in the list of open matters below. (2) The journey
  `from_something_saved` (T3) timed out waiting for "Dashboard not found.": it gave the page the list's address
  and then the builder's, one after the other, so that the builder would open again and read its address; under
  load both reached the page as one change, the builder never closed, and it reads the address only when it
  opens. The journey now waits for the list in between. Run again with nothing beside them, everything passed;
  those are the numbers above, and the pass that removes controls ran on a copy and was not affected.
- **T5, each control removed in turn** (same day, same machine): 69 single changes that each break one rule of the
  step, with `test_agent_studio_memory`, `test_agent_studio_interface` and `test_memory` run for each as CI runs
  them, on a copy of the step's final code. All 69 made a test fail, each one a test written for that rule. This
  was the second pass. The first, of 67 changes on code that changed afterwards, reported 66: the decisions of an
  observation given as a list of the right codes, which could be given a sentence after it was checked, went
  unnoticed and got a test. Between the passes two mutations were added (a result with no figure from memory
  saying that it has none; a provider asked for something that is no answer) and one was made narrower, because
  it had broken the listing of models and failed fourteen tests for a reason that was not its own. The script is
  not in the repository.
- **T5, found while it was built**, each with its test in `test_agent_studio_memory.py`. A run of an agent was
  told its owner's personal memories, as a conversation of theirs is, so a result that goes to other people
  could repeat one; a run is now told the workspace's memory only. The first version of what a run is told
  did not carry a field the assistant's own record of an answer needs, and the first run that was told a memory
  failed when its result was kept: found by running one before any test was written. The list of figures that
  rest on memory was first added to every check of figures, empty where there were none, which changed what six
  tests of earlier steps compare exactly; it is now there only where there are some, and those six are as they
  were. And the sentence an agent is told with its memories first said that a memory gives it "no rule", which
  would have had it set aside a company's own rule saved as a memory; it now says that a memory gives it no tool
  and no reader and changes nothing its task says.
- **T5, tests of earlier steps that were changed**: `test_agent_studio_interface.py` (the limit of days, the codes
  of memory and a sentence for each, the shapes of the page and of a run's account);
  `test_agent_studio_security.py` (the journey `what_it_remembers` is among those the report must name). No
  assertion was loosened, and no test outside the Studio's files was changed.
- **T5, the size of the interface**, same build: `app-….js` 756,488 bytes (204,313 with `gzip -9`), `chunk-….js`
  1,221,134 (296,637), `Flow-….js` 6,123 (2,448) and `app-….css` 60,031 (11,649). Together 1,983,745 bytes of
  script, 29,955 more than at T4, of which a browser fetches 1,977,622 when the app opens. The three dictionaries
  grew by 17,071 bytes of source for the 31 sentences.

- **T6, local run of 13 December 2026**, same machine (Python 3.13.18 with library versions older than the pins; CI
  has not run on any commit of this branch), on commit `66fd397` with the step's changes on top. Engine suite as
  CI runs it (`python -m unittest discover -s tests -t .`): 1,307 tests, none failed, in 257 s. The same under
  pytest: 1,307 passed and 462 subtests in 258 s (1,287 at T5; 19 in the new file and 1 more in
  `test_agent_studio_interface.py`), counted by area in `18-regression-test-report.md`. ruff S (`desk_engine`)
  and F (`engine`, `e2e`, `fixtures`) clean. Translations: 3,022 of 3,022 in each language, none missing and none
  unused (52 written). `npm test` in `ui/`: 56 passed (4 new). `python fixtures/validate.py`: 6 of 6. All eleven
  browser and server checks CI runs passed, one after another and with nothing beside them: `multi_tenant` 41 of
  41, `ui_smoke`, `agent_studio` (thirteen journeys, with the new `how_it_has_done` and four screenshots of it),
  `agent_studio_members`, `bundle_cache`, `installable`, `install_sh` 21 of 21, `figures_fit`, `site_check`,
  `site_serving`, `session_browser` 22 passed and 4 recorded as not verified, as on every run. Not run here: the
  type check with React's own types, the secret scan, the dependency audits, the desktop app's tests and builds,
  the SDK's tests and the server image.
- **T6, what failed while the step was written, and why.** The whole engine suite was run by itself before the
  pass that removes each control, as the note from T5 says to. That run had one failure, in the product's own
  tests: `test_search.py`, `test_everything_search_and_cited_answer`, with the stand-in model's default answer
  where the scripted one was expected. It is the failure seen once at T5 and put down to the load; this time
  nothing ran beside it. A probe showed the cause: creating a file through `POST /files` makes the engine ask the
  model once, for the review of the new file, and when that call came after the test had scripted the search's
  answer it took it. The test now switches the automatic review off for its workspace before it creates the file
  (three lines; nothing it asserts changed, and the engine is as it was). Run eight times in a row afterwards, and
  in three runs of the whole suite, it passed. The same change is a commit on a branch of its own from `main`,
  `fix/search-test-background-review`.
- **T6, each control removed in turn** (same day, same machine): 94 single changes that each break one rule of the
  step, with `test_agent_studio_performance` and `test_agent_studio_interface` run for each as CI runs them, on a
  copy of the step's final code (the copy's engine and tests, and the two files of the interface the changes
  touch, were compared with the tree by their hashes before and after). All 94 made a test fail, each one a test
  written for that rule. This was the second pass. The first, of 93 changes on code that changed afterwards,
  reported 92: the hours of a slow decision rounded up went unnoticed, because the two decisions of the test had
  a middle just under 49 and a half hours, which reads 49 cut or rounded; the test now uses two whose middle is
  49 and three quarters. Between the passes one change was added (a result a person rejected not counted
  among those a person decided). Fourteen of the 94 change a file of the interface, which the tests read as text.
  The script is not in the repository.
- **T6, found while it was built**, each with its test in `test_agent_studio_performance.py`. The first version of
  the rule for "nobody decided in time" counted every approval that was closed; an approval is also closed when
  its run is stopped and when what it was asked for changed, so the rule now counts the runs the Desk ended for
  that reason. A team's plan can have a person read at more than one step, and these were one reading for the
  run. An action a person sent back was in the count of actions and in none of its parts. The hours of a slow
  decision were rounded to the nearest. The names of calls an agent asked for and was refused were shown as the
  model wrote them. The cost's sentence said it covered the tokens shown above it, which are those of every run,
  also where only some runs had a rate; it now says how many runs it covers. Three of the page's sentences read
  wrongly for one of something ("1 runs") and were rewritten so that the count stands after its noun; and three
  forms of a length of time that the page can never show (one minute, one hour, one day: a unit is used from one
  and a half of it up) were taken out again with their translations.
- **T6, tests of earlier steps that were changed**: `test_agent_studio_interface.py` (the test of this step's
  words and shapes, and a helper that reads the fields of a type); `test_agent_studio_security.py` (the journey
  `how_it_has_done` is among those the report must name); and, outside the Studio's files, `test_search.py` as
  told above. No assertion was loosened.
- **T6, the size of the interface**, same build: `app-….js` 763,520 bytes (206,005 with `gzip -9`), `chunk-….js`
  1,260,309 (306,237), `Flow-….js` 6,123 (2,449) and `app-….css` 60,158 (11,672). Together 2,029,952 bytes of
  script, 46,207 more than at T5, of which a browser fetches 2,023,829 when the app opens. The three dictionaries
  grew by 27,055 bytes of source for the 52 sentences.

- **T7, local run of 13 December 2026**, same machine (Python 3.13.18 with library versions older than the pins; CI
  has not run on any commit of this branch), on commit `04577b1` with the step's changes on top. Engine suite as
  CI runs it (`python -m unittest discover -s tests -t .`): 1,322 tests, none failed, in 266 s. The same under
  pytest: 1,322 passed and 462 subtests in 267 s (1,307 at T6; 11 in the new file
  `test_agent_studio_isolation.py` and 4 more in `test_figure_provenance.py`), counted by area in
  `18-regression-test-report.md`. ruff S (`desk_engine`) and F (`engine`, `e2e`, `fixtures`) clean. Translations:
  3,023 of 3,023 in each language, none missing and none unused (1 written, and the title of one ability in its
  four languages). `npm test` in `ui/`: 56 passed (none new). `python fixtures/validate.py`: 6 of 6. All eleven
  browser and server checks CI runs passed, one after another and with nothing beside them: `multi_tenant` 41 of
  41, `ui_smoke` (with its new step and one screenshot of it), `agent_studio` (thirteen journeys),
  `agent_studio_members`, `bundle_cache`, `installable`, `install_sh` 21 of 21, `figures_fit`, `site_check`,
  `site_serving`, `session_browser` 22 passed and 4 recorded as not verified, as on every run. Not run here: the
  type check with React's own types, the secret scan, the dependency audits, the desktop app's tests and builds,
  the SDK's tests and the server image.
- **T7, how it was done.** A probe for each question, run against the engine before anything was changed, and kept
  out of the repository: what an agent's search answers when its owner has private conversations, another agent
  and a personal memory; what the check of figures makes of a figure found that way; every route asked by four
  members; five words planted in a team's run and looked for in everything each member is given; a number that is
  not one sent where a number is kept. What each showed is in `15-security-test-report.md`, "What the pass at the
  end of phase 2 found": four findings (one high, two medium, one low, in the authors' own reading; none critical,
  none in anything released), each closed in this step with its test.
- **T7, what failed while the step was written, and why.** Three faults were in the changes themselves and were
  found before they were kept. Asked for conversations and nothing else, an agent's search was left with an empty
  list of places to look, which the search reads as "everywhere": found by the step's own test. A snippet of a
  conversation that runs over several lines had only its first line taken as said, and the rest as read from the
  books: found by the new step of `e2e/ui_smoke.py`, which failed the first time it ran. A snippet could hold a
  line written like something a search read: found by reading the correction, and given a test. Each thing a
  search finds is now one line. Two of the step's own tests were wrong when first written and were corrected, not
  the engine: the reference's table was read with a pattern that skipped a row with nothing under "also needed",
  and a second agent's fixture uploaded a document the first had uploaded.
- **T7, each control removed in turn** (same day, same machine): 43 single changes that each break one thing the
  step added, or one rule of an earlier step that the test of every route or the sweep of a team's run rests on,
  with `test_agent_studio_isolation` and `test_figure_provenance` run for each as CI runs them, on a copy of the
  step's final code (the copy's engine and tests were compared with the tree by their hashes before and after).
  All 43 made a test fail, each one a test written for that rule. This was the second pass. The first, of 41
  changes on code that changed afterwards, reported 40: looking a run up by its id alone, whatever its workspace,
  went unnoticed, and the test now moves a run's row to another workspace and asks. Three of the 43 change the
  reference (`09-api-reference.md`), which the test of every route reads as its rule. The script is not in the
  repository.
- **T7, tests of earlier steps that were changed**: none of the Studio's. Outside the Studio's files:
  `test_figure_provenance.py` (four tests added) and `e2e/ui_smoke.py` with `e2e/fake_llm.py` (one step added, and
  the stand-in model's answer for it). No assertion was loosened.
- **T7, the size of the interface**, same build: `app-….js` 763,740 bytes (206,063 with `gzip -9`), `chunk-….js`
  1,261,164 (306,433), `Flow-….js` 6,123 (2,448) and `app-….css` 60,158 (11,672). Together 2,031,027 bytes of
  script, 1,075 more than at T6, of which a browser fetches 2,024,904 when the app opens. The three dictionaries
  grew by 648 bytes of source for the one sentence.

- **E1, local run of 13 December 2026**, same machine (Python 3.13.18 with library versions older than the pins; CI
  has not run on any commit of this branch), on commit `619bf1e` with the step's changes on top. Engine suite as
  CI runs it (`python -m unittest discover -s tests -t .`): 1,336 tests, none failed, in 288 s. The same under
  pytest: 1,336 passed and 462 subtests in 292 s (1,322 at T7; 12 in the new file
  `test_agent_studio_portable.py`, 1 more in `test_agent_studio_interface.py` and 1 more in `test_adversarial.py`),
  counted by area in `18-regression-test-report.md`. ruff S (`desk_engine`) and F (`engine`, `e2e`, `fixtures`)
  clean. Translations: 3,046 of 3,046 in each language, none missing and none unused (23 written). `npm test` in
  `ui/`: 57 passed (1 new). `python fixtures/validate.py`: 6 of 6. All eleven browser and server checks CI runs
  passed, one after another and with nothing beside them: `multi_tenant` 41 of 41, `ui_smoke`, `agent_studio`
  (fourteen journeys, with the new `from_a_file` and four screenshots of it, one in Arabic),
  `agent_studio_members`, `bundle_cache`, `installable`, `install_sh` 21 of 21, `figures_fit`, `site_check`,
  `site_serving`, `session_browser` 22 passed and 4 recorded as not verified, as on every run. Not run here: the
  type check with React's own types, the secret scan, the dependency audits, the desktop app's tests and builds,
  the SDK's tests and the server image.
- **E1, how it was built.** From what must not happen: each way a file from outside could be used against the
  workspace it arrives in, or could carry out of the workspace it left what should have stayed, was written down
  first (`15-security-test-report.md`, "What an agent as a file added"), and the format was made as narrow as that
  list allows. A probe took an agent with everything a configuration can hold out of one workspace and into
  another before any test was written.
- **E1, what failed while the step was written, and why.** The probe's last request, a body nested a hundred
  thousand deep, ended in a server error with a traceback: the reader of request bodies caught a body that is
  malformed JSON and no other way of not being JSON. It is the product's code and not the Studio's; it is
  corrected in this step, where a file from outside arrives, with a test in `test_adversarial.py`, and as a
  commit on a branch of its own from `main`, `fix/body-that-is-not-json`. One of the step's own tests looked for
  Alpha's words in everything Beta's audit log holds and met the word "email" in the entry of an invitation: the
  test now reads the Studio's entries. The whole engine suite, run by itself before the pass that removes each
  control, had one failure, in a test of S1 that lists every action a member is told they may take on an agent:
  taking one out as a file was added to its list. Two sentences of the page read wrongly for one of something
  ("The file names 1 that … they were left out") and were rewritten before the run in a browser was kept.
  After the final sequence, nine characters that cannot be seen, which the step's new test file held as they
  are, were written as escapes instead (`\u202e` and the like); the strings the test uses are the same, and the
  file was run again by itself: 12 passed.
- **E1, each control removed in turn** (same day, same machine): 66 single changes that each break one rule of the
  step, with `test_agent_studio_portable`, `test_agent_studio_interface`, `test_adversarial`,
  `test_agent_studio_record` and the test of every route run for each as CI runs them, on a copy of the step's
  final code (the copy's engine and tests, the three files of the interface and the reference the changes touch
  were compared with the tree by their hashes before and after). All 66 made a test fail, each one a test written
  for that rule, in the first pass. Two of the 66 are two changes made together, because the role is asked twice,
  by the route and again by the service, and either alone changes nothing a caller can see: a viewer taking an
  agent out, and a viewer bringing a file in. Eleven change a file of the interface or the reference, which the
  tests read as text. The script is not in the repository.
- **E1, tests of earlier steps that were changed**: `test_agent_studio_record.py` (the action `export` in the two
  lists of what a member may do), `test_agent_studio_isolation.py` (a body for the new route, and 45 routes where
  there were 43), `test_agent_studio_interface.py` (the questions of a draft include a file's three, and a test
  for the step's own words) and `test_agent_studio_security.py` (the journey `from_a_file` is among those the
  report must name). Outside the Studio's files: `test_adversarial.py`, one test added. No assertion was
  loosened.
- **E1, the size of the interface**, same build: `app-….js` 766,896 bytes (206,985 with `gzip -9`), `chunk-….js`
  1,284,811 (311,867), `Flow-….js` 6,123 (2,449) and `app-….css` 60,158 (11,672). Together 2,057,830 bytes of
  script, 26,803 more than at T7, of which a browser fetches 2,051,707 when the app opens. The three dictionaries
  grew by 16,053 bytes of source for the 23 sentences.

- **E2, local run of 13 December 2026**, same machine (Python 3.13.18 with library versions older than the pins; CI
  has not run on any commit of this branch), on commit `584febb` with the step's changes on top. Engine suite as
  CI runs it (`python -m unittest discover -s tests -t .`): 1,347 tests, none failed, in 301 s. The same under
  pytest: 1,347 passed and 482 subtests in 309 s (1,336 at E1; 10 in the new file
  `test_agent_studio_catalog.py` and 1 more in `test_agent_studio_interface.py`), counted by area in
  `18-regression-test-report.md`. ruff S (`desk_engine`) and F (`engine`, `e2e`, `fixtures`) clean. Translations:
  3,082 of 3,082 in each language, none missing and none unused (36 written, and the words of five files in four
  languages). `npm test` in `ui/`: 58 passed (1 new). `python fixtures/validate.py`: 6 of 6. All eleven browser
  and server checks CI runs passed, one after another and with nothing beside them: `multi_tenant` 41 of 41,
  `ui_smoke`, `agent_studio` (fifteen journeys, with the new `from_the_catalog` and five screenshots of it, one
  on a phone and one in Arabic), `agent_studio_members`, `bundle_cache`, `installable`, `install_sh` 21 of 21,
  `figures_fit`, `site_check`, `site_serving`, `session_browser` 22 passed and 4 recorded as not verified, as on
  every run. Not run here: the type check with React's own types, the secret scan, the dependency audits, the
  desktop app's tests and builds, the SDK's tests and the server image. The desktop app's engine was not built
  here, so that it carries the new folder was read in `engine/packaging/build_engine.py` and is held by a test of
  that file's text, not by a build.
- **E2, what failed while the step was written, and why.** Nothing in the engine. The journey in a browser was
  wrong twice about the page and not the page about itself: it expected a list of languages joined the British
  way where the page joins them as the reader's locale does, and it expected one entry for "bank statement"
  where three of the ten say both words. The whole engine suite, run by itself before the pass that removes each
  control, had one failure, in a test of E1 that lists the parts a file may hold at its top; `about` and
  `translations` were added to its list. Reading the list of changes before the pass showed two rules of the
  catalog that could never apply (a file with the id of a built-in template, and two files with one id: an id
  is a file's name and cannot hold an underscore, so neither can happen) and one that was done twice (each
  language of a file checked in a loop that the reader already makes); the two were taken out and said in a
  comment, with a test for what does keep them from happening, and the loop was made one call.
- **E2, each control removed in turn** (same day, same machine): 55 single changes that each break one rule of the
  step, with `test_agent_studio_catalog`, `test_agent_studio_portable`, `test_agent_studio_interface` and the
  test of every route run for each as CI runs them, on a copy of the step's final code (the copy's engine, tests
  and bundled files, the two files that say what a build carries, the three files of the interface and the
  reference the changes touch were compared with the tree by their hashes before and after). All 55 made a test
  fail, each one a test written for that rule, in the first pass. Five change one of the bundled files, two what
  a build carries, and nine a file of the interface or the reference. The script is not in the repository.
- **E2, tests of earlier steps that were changed**: `test_agent_studio_portable.py` (the parts a file may hold at
  its top), `test_agent_studio_isolation.py` (47 routes where there were 45, and an entry's id for the new one),
  `test_agent_studio_interface.py` (a test for the step's own words and shapes) and
  `test_agent_studio_security.py` (the journey `from_the_catalog` is among those the report must name). None
  outside the Studio's files. No assertion was loosened.
- **E3 to E6 rebased onto `bdcef2a`, local run of 14 December 2026**, same machine. `main` had moved from `7e700a0`:
  table-aware chunking (#141), the optional reranker (#143, migration 33) and Arabic keyword search (#140,
  migration 34). The Studio's two migrations were renumbered: governance's is 35 and the gateway's 36; nothing else
  in them changed. `db.py`, `test_backup.py`, `CHANGELOG.md` and the Studio's documents met `main`'s changes and were
  joined by hand. Engine suite as CI runs it: 1,416 tests, none failed, in 468 s; under pytest 1,416 passed and 482
  subtests in 465 s (1,381 at E6 on `7e700a0`; the 35 more are #141's, #143's and #140's). ruff S and F clean.
  `python fixtures/validate.py`: 6 of 6. In `ui/`: 3,153 of 3,153 strings in each language, `npm test` 61 passed.
  In `sdk/agent-studio`: `npm test` 6 passed. All eleven browser and server checks passed the first time, one after
  another: `multi_tenant` 41 of 41, `install_sh` 21 of 21, `session_browser` 22 passed, 0 failed, 4 not verified.
  The engine's files hashed the same before and after the sequence.
- **E6, local run of 13 December 2026**, same machine, on `main` at `7e700a0` with E3, E4, E5 and the step's changes
  on top. Engine suite as CI runs it: 1,381 tests, none failed, in 389 s. The same under pytest: 1,381 passed and 482
  subtests in 380 s (1,380 at E5; 1 more in `test_embedded_studio.py`). ruff S and F clean. `python
  fixtures/validate.py`: 6 of 6. In `ui/`: translations 3,153 of 3,153 in each language, none missing or unused;
  `npm test` 61 passed. In `sdk/agent-studio`: `npm test` 6 passed. All eleven browser and server checks were run one
  after another and passed the first time: `multi_tenant` 41 of 41, `ui_smoke`, `agent_studio`,
  `agent_studio_members`, `bundle_cache`, `installable`, `install_sh` 21 of 21, `figures_fit`, `site_check`,
  `site_serving`, `session_browser` (22 passed, 0 failed, 4 not verified). The engine's files hashed the same before
  and after the sequence. The fix of the first finding was taken away in three ways (the call, the daily limit, the
  limit a minute), and each made `test_a_test_from_outside_counts_against_the_integrations_limits` fail. Not run
  here: the type check with React's own types, the secret scan, the dependency audits, the desktop app's tests and
  builds, the embedded agent's SDK's tests and the server image.
- **E5, local run of 13 December 2026**, same machine, on `main` at `7e700a0` with E3, E4 and the step's changes
  on top. Engine suite as CI runs it: 1,380 tests, none failed, in 437 s. The same under pytest: 1,380 passed and 482
  subtests in 397 s (1,372 at E4; 8 in the new file `test_embedded_studio.py`). ruff S and F clean.
  `python fixtures/validate.py`: 6 of 6. All eleven browser and server checks were run one after another and passed
  the first time: `multi_tenant` 41 of 41, `ui_smoke`, `agent_studio`, `agent_studio_members`, `bundle_cache`,
  `installable`, `install_sh` 21 of 21, `figures_fit`, `site_check`, `site_serving`, `session_browser` (22 passed,
  0 failed, 4 not verified). The engine's files hashed the same before and after the sequence. No file of the
  interface was changed. Not run here: the type check with React's own types, the secret scan, the dependency
  audits, the desktop app's tests and builds, the SDKs' tests and the server image.
- **E5, what failed while the step was written, and why.** The first agent of the tests named an ability that has
  nothing to work with in a new workspace, so it could be tested but not switched on, and the test that reads a run
  could not make one; the agent was given `calc_arithmetic` alone. Lifting a stop answers 200 with how things stand,
  where the test expected 204. Nothing in the product was changed for either.
- **E5, each control removed in turn** (same day, same machine): 22 single changes, made in the tree and undone
  after each (the tree compared before and after), with `test_embedded_studio` run for each. 21 made a test fail.
  The one that did not takes out the second check of the integration's workspace (`auth.bound`), which the key's
  own check (`integration_from_key`) has already made for a suspended integration and a sealed workspace: it is
  equivalent, and the second check is kept because it is what hands the route the workspace and the service user.
  The script is not in the repository.
- **E5, tests of earlier steps that were changed**: `test_backup.py` (the schema number, 36). No assertion was
  loosened.
- **E4, local run of 13 December 2026**, same machine, on `main` at `7e700a0` with E3 and the step's changes on
  top. Engine suite as CI runs it: 1,372 tests, none failed, in 382 s. The same under pytest: 1,372 passed and 482
  subtests in 394 s (1,367 at E3; 5 in the new file `test_agent_studio_sdk.py`). ruff S and F clean.
  `python fixtures/validate.py`: 6 of 6. `npm test` in `sdk/agent-studio`: 6 passed. All eleven browser and server
  checks were run one after another and passed the first time: `multi_tenant` 41 of 41, `ui_smoke`, `agent_studio`,
  `agent_studio_members`, `bundle_cache`, `installable`, `install_sh` 21 of 21, `figures_fit`, `site_check`,
  `site_serving`, `session_browser`. The engine's files hashed the same before and after the sequence. No file of
  the interface was changed, so its translations, tests and build were not measured again (E3's are below). The
  engine's reader (`portable.checked`) and the package's checker were each given all 21 files of the package: both
  accept the 3 examples and 2 valid fixtures in every language they are written in, and both refuse each of the 16
  invalid fixtures for the reason its name begins with. Validated against the shipped schema, the 5 are accepted
  and 15 of the 16 refused; the one it accepts is the timetable of four fields, which a JSON Schema cannot tell
  from a cron expression. Not run here: the type check with React's own types, the secret scan, the dependency
  audits, the desktop app's tests and builds, the embedded agent's SDK's tests and the server image.
- **E4, each control removed in turn** (same day, same machine): 38 single changes, made in the tree and undone
  after each (the tree compared before and after), with `test_agent_studio_sdk` and the package's own tests run
  for each: 16 to the package's constants, 15 to its checker, 4 to the schema (3 in the engine's function, 1 in the
  shipped file), and 3 to an example or a fixture. All 38 made a test fail the first time. The constants and the
  schema are caught by the engine's suite, the checker by the package's tests, and the examples and fixtures by
  both; so a change to the checker is caught only where the `sdk` job runs. The script is not in the repository.
- **E4, tests of earlier steps that were changed**: none.
- **E3, local run of 13 December 2026**, same machine, on `main` at `7e700a0` (where E2 was merged) with the step's
  changes on top. Engine suite as CI runs it: 1,367 tests, none failed, in 448 s. The same under pytest: 1,367
  passed and 482 subtests in 425 s (1,347 at E2; 19 in the new file `test_agent_studio_governance.py` and 1 more in
  `test_agent_studio_interface.py`). ruff S and F clean. Translations: 3,153 of 3,153 in each language, none
  missing and none unused (71 written). `npm test` in `ui/`: 61 passed (1 new, and two existing tests given the
  new reasons and the feed's new line). `python fixtures/validate.py`: 6 of 6. All eleven browser and server checks
  were run one after another; ten passed and `agent_studio` failed at once (below). After the correction it was
  run again with `agent_studio_members`, which reads the same page, and both passed: `agent_studio` (fifteen
  journeys) and `agent_studio_members` (five journeys, with the new `an_administrator_uses_the_stop` and four
  screenshots of it). The others: `multi_tenant` 41 of 41, `ui_smoke`, `bundle_cache`, `installable`, `install_sh`,
  `figures_fit`, `site_check`, `site_serving`, `session_browser`. Not run here: the type check with React's own
  types, the secret scan, the dependency audits, the desktop app's tests and builds, the SDK's tests and the server
  image.
- **E3, what failed while the step was written, and why.** The new tests were written against what a probe of the
  engine showed, and failed nine times on their own expectations while being written (a state named `draft` where
  the engine says `ready`, the list of abilities read as an object where the route answers a list, a person's
  approval counted twice). Two existing tests of the interface failed as expected, on the schema number (35) and on
  the list of reasons a run ends for, and were given the new ones. In the final sequence `agent_studio` failed in
  its first journey: the agent's page now has a second list of facts ("What it may do now"), and the journey read
  `.facts` expecting one. The new panel's list was given a class of its own with the same look, and nothing in the
  journey was changed.
- **E3, each control removed in turn** (same day, same machine): 49 single changes, four of them made in two places
  at once because a route's least role and the module's own check each hold alone, with
  `test_agent_studio_governance`, `test_agent_studio_interface`, `test_agent_studio_isolation` and
  `test_agent_studio_record` run for each on a copy of the step's final code (the copy's engine and interface
  compared with the tree by their hashes before and after). All 49 made a test fail in the second pass. The first,
  of 49 on code that changed afterwards, left seven unnoticed: three were the two-layer rules changed in one layer
  only, so a combined change was made for each and for the rule's fourth route; two were equivalent, because
  lifting a stop clears who made it and its note while the page also hid them, so the page's own hiding was taken
  out; one was a page of history with no upper size, which needed more than a hundred entries to show, and has a
  test now; and one was the operator's stop written down when what it found was only in the middle of a step,
  which has a test now. The script is not in the repository.
- **E3, tests of earlier steps that were changed**: `test_backup.py` (the schema number, 35),
  `test_agent_studio_interface.py` (24 reasons a run ends for where there were 22, the five refusals of governance,
  the feed's new lines, and a test for the step's own words), `test_agent_studio_isolation.py` (54 routes where
  there were 47), `test_agent_studio_record.py` (`history` among what a reader may do) and
  `test_agent_studio_security.py` (the journey `an_administrator_uses_the_stop`). In `ui/test/studio.test.mjs` two
  lists were given the new codes. No assertion was loosened.
- **E3, the size of the interface**, same build: `app-….js` 782,414 bytes (210,670 with `gzip -9`), `chunk-….js`
  1,341,897 (323,375), `Flow-….js` 6,123 (2,449) and `app-….css` 61,213 (11,829). A browser fetches 2,124,311 bytes
  of script when the app opens, 52,164 more than at E2.
- **E2, the size of the interface**, same build: `app-….js` 773,189 bytes (208,444 with `gzip -9`), `chunk-….js`
  1,298,958 (315,533), `Flow-….js` 6,123 (2,449) and `app-….css` 60,976 (11,790). Together 2,078,270 bytes of
  script, 20,440 more than at E1, of which a browser fetches 2,072,147 when the app opens. The three dictionaries
  grew by 9,861 bytes of source for the 36 sentences. The five bundled files are 26,610 bytes of data in all, and
  are not part of the interface.

## Notes from S1 that S2 acted on

Found while reading for S1; they decided how an agent is connected to the engine. All five were dealt with in S2
(`08-workflow-engine.md`).

- A run needs a row in `workflows` (`workflow_runs.workflow_id` is required and deleting the workflow deletes its
  runs). So an agent's compiled definition has to be a workflow row that belongs to the agent, and that row must
  not be reachable as a workflow. The places that list, read, change or start a workflow today:
  `routes/workflows.py` (list, read, save, delete, run, the webhook secret), `agent/collab_tools.py`
  (`list_workflows`, `run_workflow`), `routes/webhooks.py` (the list offered to an incoming webhook) and
  `webhooks.py` (its check and its start), `routes/public.py` (the public hook), `Workflows.match_channel_command`
  and `Workflows.poll_email`, `analysis/operations.py` (failed runs) and `routes/approvals.py` (the link of an
  approval). `Workflows._finish` and `Workflows._notify` write a link to `/workflows/{id}`.
- Deleting an agent must keep its runs, so it cannot simply delete that row.
- A run reads the workflow's definition again at every step, so a definition changed while a run is waiting changes
  that run. An agent's run should keep the version it started with.
- The assistant offers tools by group and loads more through `more_tools`; a run limited to a list should be
  offered that list.
- A schedule with a time zone that does not exist is accepted when a workflow is saved and fails later. An agent's
  configuration checks the time zone when it is saved.

## How to pick the work up

- One commit for each step, each on top of the one before. None of them is on `main` yet, so the newest
  step's branch holds them all; a correction to code that was there before the Studio is a commit of its own
  among them and a branch of its own from `main`.
- The checks CI runs, in the same order: in `engine/`, `python -m unittest discover -s tests -t .`,
  `ruff check --select S --ignore S101,S110,S314,S603,S608 desk_engine` and `ruff check --select F . ../e2e`; in
  `ui/`, `npm run typecheck`, `npm run i18n:check`, `npm test` and the build; then the browser checks in `e2e/`.
- A new table or column is a new migration at the end of `MIGRATIONS` in `engine/desk_engine/db.py`.
- A new string exists in English, Arabic, Spanish and French, or `npm run i18n:check` fails.
- A new route is added to `tests/test_tenant_isolation.py`, or that test fails.
- A limit, a problem code, a refusal code, a kind of ability, an audience or a channel that changes in the engine
  changes in `ui/src/lib/studio.ts` too, or `tests/test_agent_studio_interface.py` fails.
- The browser journey is `python e2e/agent_studio.py [out-dir]` after `node build.mjs` in `ui/`. It starts its own
  engine and fake model.
- The synthetic books are written by `python fixtures/agent-studio/generate.py` and never edited by hand; a test
  compares what is committed with what the script writes. A figure is never copied from the Desk's output into the
  script or into `expected.json`.
- A new template is held to the rules by `tests/test_agent_studio_templates.py` without being told about it; three
  tables in that file are filled in by hand for it (`11-template-contribution-guide.md`).
- A new tool is an ability that stands in for itself in a test. It reads the copy only once its name is added to
  `trial.ON_COPY`, and only if the copy holds everything it reads (`sandbox.py` says what that is);
  `test_the_list_of_what_reads_the_copy_names_only_what_the_copy_can_answer` holds the list to that.
- A new kind of conversation that the assistant's pages must not open gets its own value of `threads.visibility`;
  `conversations.py` closes every value it does not know.
- A new reason a run did not start, or was ended, is a code in `schedule.REASONS` with its words in
  `ui/src/lib/studio.ts`, or `tests/test_agent_studio_interface.py` fails. What a run tells of its place on the
  timetable (`_timing` in `studio/service.py`) is read by `RunRow` there.
- A test of the timetable stops the engine's own scheduler, writes the time into `workflows.next_run_at` and
  calls `tick` itself (`Case` in `tests/test_agent_studio_timetable.py`). The browser journey leaves the scheduler
  running and writes the time into the engine's database file.
- Whether a run that failed may be tried again depends on the kind of each ability it called. A new kind is
  treated as something done, so its runs are not tried again until `schedule.carried_out` says otherwise.
- `Workflows._finish` ends a run once and returns whether it was this call that ended it. Whatever follows the end
  of a run (a notification, a retry, an audit entry) belongs after a `True`.
- Whatever asks for an approval in a run of an agent calls `Studio.asked` right after, and ends the run when it
  answers with a reason. An approval of an agent's run with nothing written beside it cannot be given.
- A new ability that waits for approval is named in `review.CONSEQUENCES` with a code the interface has words for
  (`consequenceWords` in `ui/src/lib/studio.ts`), or `test_an_action_on_its_card` fails. One that reaches
  somebody says who in `review.reach`.
- A new reason for which an approval no longer stands is a code in `schedule.VOID` with a sentence in
  `schedule.WORDS`, a case in `stillWords` and one in `runReasonWords`.
- What the scheduler asks each round it asks from the read pool (`await engine.read(...)`), or
  `tests/test_loop_reads.py` fails.
- A new place that reads `approvals` must not serve `arguments` of an agent's approval to anybody but those
  `review.oversees` names. `summary` is safe to serve: an agent's says only that something waits.
- The second browser check is `python e2e/agent_studio_members.py [out-dir]`: a Team Server, six people, each in a
  browser context of their own. A journey that needs two people belongs there; one person's belongs in
  `e2e/agent_studio.py`.
- Anything new that gives somebody a part of a run decides which of the four readers they are (`Studio.run`): the
  owner, an admin, somebody it was delivered to, or any member. The sweep in `tests/test_agent_studio_security.py`
  plants a word for each kind of thing a run holds and fails when one turns up where it may not; a new kind of
  thing a run holds gets a word there.
- A line of the plan's list that a later step carries is moved from *open* to *carried* in
  `15-security-test-report.md` with its test; `TheReport` in the same test file fails when the report names a test
  that does not exist.
- A new reason for a result to be read although its agent delivers unread is a code in `figures.REASONS` with a
  sentence in `figures.WORDS`, and in `heldWords` and `runEventWords` of `ui/src/lib/studio.ts`.
- A new kind of step is a name in `config.STEP_KINDS` and in one of the four groups beside it, with what it must
  and may hold (`TeamStep`); `Teams.advance`, `_settle`, `reported`, `progress` and `Studio._own_step` each decide
  what it is; and `ui/src/lib/studio.ts` holds the same lists, or `test_what_a_flow_may_hold_is_the_engines` fails.
- A new financial data source is an entry of `sources.SOURCES` with its ability, its arguments, its figures with
  their units and where each is found in the ability's structured answer, and a title in four languages. Its
  figures are held to answers worked out apart from the engine on the synthetic books
  (`test_what_a_data_source_reads_is_what_was_worked_out_apart_from_the_engine`). A figure is read from `data`,
  never from the ability's words.
- A step the Desk does by itself reads what it does from the plan of its team's run and from that run's state,
  never from its trigger (`Studio._own_step`, `Teams.may_start`, `Teams.approved_content`). Anything new such a
  step needs to know is kept with the team's run before the step is started.
- A new ability that makes or changes something with no approval of its own is one a plan may call only after a
  person (`Teams.creating` reads that from the registry; nothing is listed by hand).
- A test reads the database from its own thread while the engine works on another. `until` waits for something
  the engine does and then lets its loop come round once, so that the function which did it has run to its end;
  `under_way` waits for a step's own run to have come to the model. A test that asserts something the engine
  does a moment later without one of the two passes on a quiet machine and fails on a busy one.
- A new kind of saved thing an agent can start from is a name in `saved.KINDS` with its rows in `saved.listing`,
  its builder in `saved._BUILD` and its words in four languages there, and its two sentences in
  `ui/src/lib/studio.ts` (`savedKindWords`, `savedThingWords`), or `tests/test_agent_studio_interface.py` fails.
  It reads rows somebody saved and nothing else: a table it reads is named in one of the three sets at the top of
  `tests/test_agent_studio_saved.py`, or
  `test_what_is_read_is_what_was_saved_and_nothing_about_what_anybody_did` fails, and none of the three is for a
  table that keeps what somebody did.
- A new comparison, measure or grain of a dataset query (`data/query.py`) gets words in four languages in
  `saved.py` (`_FILTER`, `_AGG`, `_BY_GRAIN`), or `test_every_way_a_widget_asks_has_words` fails.
- A new code a reading of a policy can answer with (`policy.UNCLEAR_CODES`, `CHECK_CODES`, `LEFT_OUT`, `READ_AS`)
  gets a sentence in `ui/src/lib/studio.ts` (`policyUnclearWords`, `policyCheckWords`, `policyLeftOutWords`,
  `policyReadWords`) in four languages, or `test_what_a_reading_of_a_policy_says_in_codes_has_words` fails. The
  words the plain rules know are tuples at the top of `studio/policy.py`; a word added there needs no other
  change.
- What an agent is told as rules is counted in one place, `config.rules_chars`, and the builder counts the same
  way (`rulesChars`). The two are held to the same number for the same three rules, in
  `test_agent_studio_interface.py` and in `ui/test/studio.test.mjs`. Anything new that is told to an agent as a
  rule is counted there, or the largest agent no longer fits the engine's step.
- A policy is read from `doc_chunks`, the text the knowledge base keeps. If the way it cuts a document into parts
  changes (`knowledge/base.py`, `chunk_sections`), `test_no_sentence_is_read_twice_or_lost_between_two_parts_of_a_document`
  is the test that says whether `policy.sections` still puts the text together.
- What a run of an agent is told from memory is decided in `studio/memory.py`, and by the same choosing rule as a
  conversation (`memory.pick`). A new reason for leaving a memory out, or for telling one, is a code in `LEFT_OUT`
  or `WHY` there and a sentence in `ui/src/lib/studio.ts` (`memoryLeftOutWords`, `memoryWhyWords`) in four
  languages, or `test_what_is_said_of_memory_in_codes_has_words` fails. The check of figures adds `from_memory`
  to what it found only where there are some, so that what it answered before memory was looked at is unchanged.
- `studio/learning.py` is a definition. If something is ever put behind it, `test_nothing_is_behind_the_learning_interface`
  fails, which is the moment to write what it learns from, where that goes and who agreed.
- A new route of the Studio gets a row in the table of `09-api-reference.md` with its least role and what else is
  needed, written as the other rows are ("owner", "owner or admin"), or
  `test_every_route_answers_each_member_as_the_reference_says` fails; the same test asks the route as each kind of
  member, with a body it finds in its own `bodies` table where the route needs one.
- A new ability that answers with what people or models wrote (a search of conversations, of notes, of comments)
  is not evidence of a figure. The loop takes `search_workspace`'s answer apart by its lines
  (`agent/knowledge_tools.py`, `what_a_search_read`); a new such ability needs the same, or the check of figures
  will count what was said as read. And what it reads in an agent's run is decided there too, by
  `Studio.memories_an_agent_may_find`, which says whether the call comes from an agent's run.
- How an agent has done is counted in `studio/performance.py`, from rows and from nothing else. A new count is a
  key of its answer and a field of `Performance` in `ui/src/lib/studio.ts`, or
  `test_what_is_said_of_how_an_agent_has_done_is_the_engines_and_never_accuracy` fails; the same test fails when a
  sentence of the panel says "accurate", "correct", "right", "score" or a percentage. A new suggestion is a code in
  `performance.SUGGESTIONS` with where it points and a `case` in `suggestionWords`, in four languages. A count
  that is worked out and not counted is named in `performance.ESTIMATED` and said to be on the page.
- The interface is built in parts (`ui/build.mjs`). A part that is loaded later is imported with `import()` behind
  a state that says when it could not be loaded (`useFlow` in `Builder.tsx`); `e2e/bundle_cache.py` fails when a
  file the app asks for was not built or is not named by its content.

## Decided

- The Studio is a section of its own beside Workflows. An agent is a record that compiles to a workflow; there is no
  second engine, no second approval mechanism and no second audit log.
- What an agent can call is an *ability*, a tool of the registry. *Skill* keeps its meaning: know-how in a `SKILL.md`.
- An agent runs as its owner and never holds more than that person.
- Four languages from the first screen.
- The editor of T2 is built without a library.
- The catalog of E2 is a folder in this repository, contributed to by pull request.
- Not part of this work: moving agents between workspaces in one action, governance across several workspaces,
  accepting a proposal without a person, and anything that moves money.

Decided while building S8 (`05-permissions-and-governance.md`, `08-workflow-engine.md`):

- An agent's approval is decided by the agent's owner or an admin of the workspace, and read by them alone. It
  settles the question S4 left open: a result is read before delivery by the people who may read it at all.
- The approval mechanism is the Desk's one. The Studio's rules are asked by it and add a row beside the approval;
  the approval's own row, its digest and its route are as they were.
- The approval's own row holds none of what an agent asked for. It is read more widely than it is decided.
- An approval that no longer stands ends its run, whichever of four moments finds it, and nothing is sent. The run
  is not kept waiting for a new approval: what it prepared belongs to things as they were.
- "The agent was changed" means another version is switched on that does other work or is for other people. A
  version that changes only the timetable is the same work. Saving a version without switching it on changes
  nothing.
- "The data changed" means a dataset of the workspace was written again, added or removed, whether or not the run
  read it and whether or not its rows differ. The engine does not record which datasets a run read.
- "The people changed" is asked of who they are, not of how many.
- Rejecting is always possible. Only approving is held to what the approval was asked for.
- Asking for changes is a rejection with words, counted in the run: three times at most. The words reach the
  agent as a person's, with the person's name, and are held to the rules of an agent's own words.
- An approval nobody decided ends its run at its expiry. Before S8 nothing closed an approval that ran out of
  time until somebody tried to decide it.
- A run that was still at work when its agent was changed goes on with the version it started with, as S2
  decided, until it asks for an approval. Then it is ended.
- What a run did is put together from what the engine kept. Nothing of it is the model's own account.
- A member who may not read a run's result may not read its activity either, beyond that it started and ended.

Decided while building S7 (`08-workflow-engine.md`, `05-permissions-and-governance.md`, `06-financial-integrity.md`):

- A time of a timetable is named by what the timetable's own clock showed, with the zone. There is one run for a
  time and a try, and it is the database that holds this, not the scheduler.
- One run of an agent at a time. A time that comes while the last run is working is passed over, and the agent's
  page says so. A run that only waits for somebody's decision gives way to the next time and is ended.
- A time the Desk could not start on runs once when it is back, as a workflow's does; the later times that had
  also passed are counted on the run and are not run. An agent's timetable can say that a late time is left out
  instead. The owner has not decided this: it is what the work started from, and it is under "Open".
- A run is tried again only when its timetable started it, only for a failure that may pass, three times at most,
  and never once it did anything a second try would do again. The kind of an ability decides that: reading and
  calculating can be done twice, nothing else can. A kind the engine does not know counts as something done.
- A try that waits is a row and not a timer. It starts from the version that is switched on when its time comes,
  and is dropped when a newer run starts or the agent is paused or archived.
- A run is ended a day after it started and a test after an hour, whatever it was doing.
- The owner and the workspace's admins stop a run or a test. An editor who is not the owner does not. A stop is
  refused in the moment an approved action is being carried out or the result is being delivered.
- An owner who can no longer act: nothing of theirs starts, what is under way stops when an admin removes them or
  makes them a viewer, and the agent itself is left as it is.
- "Today", for a run, is the workspace's day. A run that started late stands on the day it runs and says how late
  it is; it does not report the day it was due.
- A run says why it did not start or why it was ended with a code from a fixed list, each with words in the four
  languages. What the engine itself refused goes under one code, with its sentence beside it.
- Saving a configuration that says the same as the newest version adds no version.
- A defect of the workflow engine found on the way is corrected in a commit of its own, with its own test, before
  the step that relies on it.

Decided while building S5 (`07-agent-configuration-schema.md`, `06-financial-integrity.md`):

- A template is data in the engine, written in four languages. Opening one is a read that saves nothing; what the
  person then saves is an ordinary agent.
- A template ticks only abilities that read or calculate, and needs nothing but a general ledger, because an agent
  is not switched on while one of its abilities has nothing to work on. What needs more is ticked only where it
  exists; what creates or sends is offered as a question.
- No template ticks the ability that totals any column of any dataset. Each reads the ledger through an ability
  that answers one question.
- What the books are held to is written by the script that writes the books, from the events it made up, with no
  part of the engine. The books hold nothing near a line where two reasonable rules would differ.
- A workspace holds one of the two invented companies at most, and every dataset loaded from them is named
  "(synthetic)".
- A defect the books find in code that was there before the Studio is corrected in a commit of its own.

Decided while building S6 (`05-permissions-and-governance.md`, `06-financial-integrity.md`, `08-workflow-engine.md`):

- A test is not a run with a flag. It is handed other tools: an ability reads a copy through a stand-in for the
  engine, or stands in for itself and does nothing.
- The copy is a database in a file of its own for each test, deleted when the test ends and when the engine starts.
- A test of the workspace's own data stands on its last day and holds nothing dated later. Rows before the first
  day are kept, because a balance is made of them; the first day reaches the agent as the period to look at.
- A general ledger is cut on its posting date, any other dataset on the earliest date a row carries. A row with no
  date is kept and counted.
- An ability that only has nothing to work with in the workspace yet is still given to a test, and the report names
  it as something a real run could not use today.
- Only the owner starts a test, on the newest version saved. The owner and admins read it. It is delivered to
  nobody, its conversation is opened by nobody, and its audit entries are not sent to outgoing webhooks.
- The sample company's test stands on the day after its books end.
- The newest twenty tests of an agent are kept, and go with the agent when it is deleted. One test of an agent at a
  time; four on a Desk; at most 2,000,000 rows copied.
- How firm a figure is: looked for only when the agent read a month-end close, and given as figures only where each
  line of the statement kept its other reading. Otherwise the report says it cannot be worked out.

Decided while building S4 (`07-agent-configuration-schema.md`, `08-workflow-engine.md`):

- A proposal fills in seven fields and nothing else; what else a reply holds is left out and counted for the person.
- A proposal ticks only abilities that read or calculate, at most twelve. What creates, changes, sends or reads
  from outside is a question for the person.
- A proposal cannot turn off the reading before delivery, and its timetable is one of the builder's shapes in the
  workspace's time zone.
- Without a model, or where the workspace may not reach its model, plain rules fill in the form and the page says so.
- What a run produced is read by its owner, by admins, and by the people it was delivered to once it has been
  delivered. Everybody else sees that it ran and how it went.
- The conversation the work was done in is its owner's private conversation. S4 left it a workspace conversation,
  which let any member read in the assistant's pages what the run's route held back; this was found while building
  S6 and corrected in a commit of its own, before anything was released. An admin reads the run, not the
  conversation.

Decided while building S3 (each is in `12-user-guide.md`):

- The rail shows the section in the Accounting view, beside Workflows, and in the Finance view, which is the view an
  owner or an admin starts in. The Executive view does not show it.
- The working week is never guessed: the builder offers "Monday to Friday" and "Sunday to Thursday" by name, and a
  timetable starts as once a week.
- A timetable's next run is shown on the timetable's own clock, with the time zone named, and not on the reader's.
- While a newer version waits to be switched on, an agent's page describes the version that is at work.
- An ability that only has nothing to work with yet can be chosen, and the agent stays a draft until it has. One
  the person cannot use at all (their role, an admin's switch, a workspace that keeps its data inside) cannot.
- What a person typed and did not save is kept in the tab's memory and nowhere else.

Decided in the security pass, S9 (each is in `06-financial-integrity.md`, `08-workflow-engine.md` or
`15-security-test-report.md` with its test):

- A result that holds a figure found in nothing the agent read does not reach anybody but the agent's owner until
  a person who oversees the agent has read it, also where the owner set the agent to deliver without a reading.
  The owner's setting is overridden for that run only: the reading is written into the run's own steps.
- No check kept with a result is treated as a figure not found: it is read first.
- A result for its owner alone is not held. Its owner is the reader, and is told which figures.
- The Desk names a figure and never judges or changes it. The result is delivered as it was written or not at all.
- A run does not start while any one ability of the agent has nothing to work with. An ability an admin switched
  off, one a sealed workspace no longer allows and one the owner's role no longer reaches are taken off the run's
  list instead, as before.
- Somebody a result was delivered to is given the result and nothing else of the run. An admin is given the run
  and not where the conversation is.
- A message an agent sends says that an agent wrote it, with its owner's name beside the agent's.
- "A posted entry", in a product that does not post, is a row of a dataset a person imported.

Decided while building T2 (each is in `08-workflow-engine.md`, "Steps that no agent does", or in
`07-agent-configuration-schema.md`, with its test):

- The flow is the same record and the same plan as the list. There is no second format, and no position of a block
  is kept: the picture is drawn from what the steps wait for.
- The plan's blocks "start", "schedule" and "end" are the team's own timetable and delivery, shown at the two ends
  of the flow and set where they always were. "Generate a report" is the report every run of a team ends with.
- A step the Desk does by itself is a run of the team with one step, so it is stopped, counted, read and audited
  like any step. It asks no model.
- What may be such a step is read from the registry: an ability that reads, calculates or makes a record of the
  workspace, and needs no argument. One that sends, changes a file or reads an outside account stays with an
  agent, and keeps its approval.
- A plan asks the books through a list of sources with named figures, not through a query, an argument or an
  expression. A condition is one comparison of one such figure with a number a person typed.
- A step that makes or changes something comes after a person in every run that reaches it, and asks again when
  it starts. An approval that is only sometimes asked does not count unless the step runs only if it was given.
- A communication is approved as exactly what it says and whom it reaches, and is sent from what was kept then.
- A plan names an audience of the workspace, never a person or an address. A notification is its owner's own
  sentence, goes out in the app only and waits for nobody.
- At a decision in the middle of a plan, the check of the figures and the calls shown are of every step the
  decision rests on, not only of the steps it waits for.
- What a person typed and has not saved is kept on the server for that person alone, one copy for each record and
  each of the two new forms. It is never a version, and saving or discarding removes it.
- Undo and redo are of the plan in the builder, for as long as the builder is open. Versions are what is kept.
- The flow view is a file of its own that a browser fetches when the view is first opened, and a file of the
  build that is gone is answered as not found.

Decided while building E2 (each is in `11-template-contribution-guide.md` or in
`05-permissions-and-governance.md`, "The catalog", with its test):

- The catalog is what was shipped: the five built-in templates and the files of one folder inside the engine's
  package. There is no outside catalog, no setting for one and no address the Desk opens to read one. The plan
  allowed an outside catalog behind a setting that is off by default; none was built, so there is nothing to
  switch on and nothing to seal.
- A file of the folder is read by the reader a person's own file goes through and opened by the same code. What
  the Desk ships is not trusted more for having been shipped.
- An entry of the catalog is a file with two more parts, `about` and `translations`; any file may hold them. A
  translation is the agent's four kinds of words and nothing else, and every language of a file is held to the
  rules whichever is asked for, so a file cannot ask for something in one language only.
- An agent taken out of a workspace says nothing of itself: it is not a catalog's entry until somebody makes it
  one by hand and it is reviewed in a pull request.
- A file's id is its file's name and cannot hold an underscore, which every built-in template's id does: a file
  cannot take a template's place, and two files cannot share an id.
- Nothing is signed. The answer says so of every entry (`signature` is `none`), the page says "Not signed", and
  the interface has no word for a signature that was checked. A file's publisher is shown as the file's own word.
- What the Desk itself ships names only abilities that read or calculate, and only built-in skills: nothing a
  person would have to tick themselves. A file that asks for more is still listed when it is in the folder, with
  each ability shown for what it does; a test keeps such a file out of what the Desk ships.
- A built-in template keeps the Desk's own version; a file has its own.
- A file the Desk cannot read is not listed, and is named with the reason, so that a build carrying one fails a
  test. At run time it is left out and written to the log.
- The five built-in templates stay where they were (`templates.py`), with their tests on the synthetic books; the
  catalog shows them and does not change them. The builder's own list of them stays, and leads to the catalog.
- Search and the two filters are done in the page, over the ten entries the Desk answered with: there is no
  search route.

Decided while building E1 (each is in `07-agent-configuration-schema.md`, "An agent as a file", with its test):

- A file is the name of its format, the version of it, and nine named parts of a configuration. It is refused
  whole when it holds anything else: nothing of a file is read "as far as it can be".
- A file names abilities and gives none. What arrives ticked is what the Desk would tick for a proposal from a
  sentence: an ability that only reads the workspace's own data or calculates, usable by this person here. One
  that reaches an outside account is listed with those that create, change or send, and is never ticked.
- A file does not carry who is told the result, where, or whether a person reads it first, and a file that tries
  to is refused. A draft from a file goes to the person who brought it in.
- A file does not carry a rule approved from a policy, in either direction: where it arrives it would be shown
  with a policy's name and page that nobody there approved.
- A file names built-in skills only. The name of a skill a workspace wrote itself stays in that workspace.
- A file's timetable has no clock, and is read on the clock of the workspace it arrives in.
- A team has no file. Its plan names agents of its own workspace by their ids, and bringing one in would have to
  make several agents at once; each of its agents can be taken out.
- Reading a file saves nothing, like a template. "Arrives as a draft" is the builder's draft: it becomes an agent
  when a person saves it, and that agent is then a draft.
- Taking a file out is for the editor role, though every member can read an agent's configuration on its page: a
  file is a copy that leaves the Desk, and it is offered to those who could make a copy inside it.
- Both are written to the audit log, with the file's fingerprint and none of its words. A file that is refused
  is not written down.
- Characters nobody can see are taken out of a file's words, as from a person's own, and the person is told how
  many there were. A file that holds them is not refused: Arabic and other scripts need some of them.
- A file is not signed and nothing says who wrote one. The catalog (E2) says of every entry that it is not signed.

Decided in the security pass of phase 2, T7 (each is in `05-permissions-and-governance.md`, "What an agent's
search reads", or in `06-financial-integrity.md`, with its test):

- An agent searches no conversation: not its owner's private ones, not the one another agent worked in, not its
  own earlier runs, and not the workspace's shared ones either. The first three are its owner's alone or hold what
  another agent read. The shared ones were left out as well because a conversation is what people and models
  said, which is not something for an agent to report from; T5 had decided the same of an agent's own earlier
  results. Whether shared conversations should be searched is in the open matters.
- Of memory an agent's search finds what its run may be told, so that the three things T5 settled (no personal
  memory, the switch, the age) cannot be gone round by searching.
- Whether a call comes from an agent's run is decided from the conversation the call is made in, by the run it
  belongs to. Nothing the model sends is looked at, and a run whose agent was deleted is still an agent's run.
- What a search of conversations returns is not evidence of a figure, for an agent or for a person. It is a third
  thing between "read" and "found in nothing": said before. The chat says so in a line of its own, because the
  sentence it has for a figure found in nothing ("in no tool result or message") would not be true of it.
- Each thing the search finds is one line of its answer, and what a line is is told from how it starts. A snippet
  is the words of whoever wrote the conversation, so it must not be able to start a line.
- A memory found by searching is a memory: a figure in it is traced and named as from memory.
- The API reference's table of routes is the rule the engine is held to, and the reference is held to the router.
- A number in a working copy must be one a browser can read back. Nothing else of a working copy is validated,
  as before.

Decided while building T6 (each is in `08-workflow-engine.md`, "How an agent has done", with its test):

- No accuracy is stated, anywhere. The plan allows one where independent ground truth exists; the Desk has none
  for a real run, and a test of an agent holds no expected answers. The answer keeps a field for it, always empty,
  with the reason, so that a reader of the API is told the same as a reader of the page.
- What people decided is given as whole counts. No share, rate or percentage is worked out from them, on the page
  or in the answer: a share of results approved is the number a reader would take for accuracy.
- The exception rate the plan asks for is given as two counts (the runs that asked for a call, and those among
  them in which one failed or was refused), for the same reason and because a rate over three runs says little.
- Every number is counted when the page is asked for. Nothing is stored and no table was added: the rows are the
  record, and a count kept beside them could come to disagree with them.
- The periods are the last 7, 30 and 90 days, the three a test of an agent already offers. The newest 2,000 runs
  of a period are read, and the answer says when there were more.
- It is for those who oversee the agent, as the account of a run and a test's report are: it holds the cost and
  the words of errors.
- The cost is worked out as a run's account works it out: the tokens at the rate in force for the model when the
  run made its first call. It is given by currency and never added across currencies. A run whose model had no
  rate is counted apart; with no rate there is no amount.
- A suggestion is a code, where to look and the counts it rests on. There are seven, each a fixed rule, and
  something has to have happened twice. None is about giving an agent more abilities and none says to stop having
  results read; there is no rule that reads "every result was approved". None can be applied: the page has
  nothing to press, and there is no route.
- "Nobody decided in time" is counted from the runs the Desk ended for that reason, not from the approvals that
  were closed, which are also closed when a run is stopped or when what was asked for changed.
- The names of calls an agent asked for and was refused are shown only where they are plain names. Anything else
  a model wrote there is counted and not shown.
- For a team, what its runs used is what the runs of their steps used, and each step of its plan at which a
  person reads is a reading of its own.
- These rules are not the learning interface of T5, which still has nothing behind it.

Decided while building T5 (each is in `07-agent-configuration-schema.md`, "Memory", with its test):

- An agent's memory is the workspace's memory. There is no second memory and no memory that belongs to one agent:
  what one agent should be told and no other is its instructions, which are part of its version and change only
  when its owner saves and switches on a new one.
- A run is told no personal memory, its owner's included. What an agent writes is read by whoever reads it before
  delivery and by the people it is delivered to, and a personal memory is one person's own.
- The setting is a switch and a number of days, in the version. "How long it is kept" is how long ago a person
  may last have saved or changed a memory for this agent to be told it. Nothing is deleted by it: a memory is put
  away or deleted by a person, on the Memory page.
- An agent's owner does not choose memories one by one. Which ones a run is told is decided when it runs, by the
  rule a conversation is chosen for.
- A figure found in a memory stays traced, as it was: a person approved the memory. It is named apart, because
  nobody read it from the books in that run.
- An agent is not told what its earlier runs said. A result is a model's writing; told to the next run it would
  be that run's premise without a person having approved it. This is the one thing the plan lists under memory
  that was left out on purpose.
- The sentence an agent is told with its memories says that a memory gives it no tool and no reader and changes
  nothing its task says, and that where the two disagree the task is followed. It is a sentence to a model; what
  holds whatever the model does is the list of abilities, the people a result goes to and the reading before
  delivery.
- A memory that looks like a secret is not told, even though saving one is refused: a row can have been written
  before the detector knew its kind.
- The learning interface is a file that nothing imports. It says what a learner would be handed (codes and
  counts of a finished run) and what it could give back (a sentence). Nothing is behind it.
- "No model is trained on a customer's data" is said of what this repository's code does: it asks a model
  provider for the list of its models, for an answer and for an embedding. What a provider does with what it is
  sent is that provider's.

Decided while building T4 (each is in `07-agent-configuration-schema.md`, "Rules from a policy", with its test):

- A rule from a policy is a sentence the agent is told, kept in its configuration with where it is from. It is
  not a check the Desk carries out. A check by code exists where it existed: an agent's abilities, the reading
  before delivery, the approvals, and a condition of a team's plan on a figure of the books.
- "No rule works until a person approves it" is three acts of the agent's owner: approving the proposal in the
  builder, saving the agent, and switching that version on. Who approved a rule, and when, is the author and the
  time of the version that first holds it; a rule keeps no name of a person.
- Reading a policy is its own request, names no agent and saves nothing. Proposals are not kept on the server.
- Every rule points at words that are in the document. The plain rules propose the policy's own sentence. A
  model's rule is kept only when the passage it gives is found, letter for letter, in the section it names.
- A sentence is proposed whole or not at all, and one that looks like a secret is not shown, as everywhere a
  person's words are taken.
- The flags (unclear, may disagree, to confirm) are lists of words and a comparison of figures, said to be that
  in the interface and in the documents. They decide nothing.
- A policy is a document of the workspace, added as any document is. There is no second way to upload one, and
  the file is not opened again: the text extracted when it was added is read.
- An agent's own rules and its rules from policies share one size, counted as they are told to the agent.
- The audit log keeps that a policy was read, by whom and with what counts, and none of its words.

Decided while building T3 (each is in `07-agent-configuration-schema.md`, "A draft from something saved", with
its test):

- "What the Desk already saves and repeats" is six kinds of row a member saved. Nothing is inferred from use: the
  list and a draft read no table that keeps what somebody did, and write nothing, an audit entry included.
- The answer is a draft in the shape of a draft proposed from a sentence, so the builder, the checks and the
  questions are the ones that exist, and there is no second way to save an agent.
- A widget is said whole, in one sentence, or it is left out and named. Half a query is never said.
- A thing whose own name would be refused, cut or cleaned is not turned into an agent, and the person renames it:
  every sentence of the draft would carry the name, and an ability finds the thing by it.
- A workflow's timetable is carried only when the builder has a shape that says exactly the same times, on the
  workspace's clock. It is never moved to the nearest one.
- The abilities of each kind are the module's, and each reads or calculates. A workflow's question can have
  abilities suggested by its words, by the plain rules a sentence is read with; no model is asked.
- A draft from the close is the month-end close template: one set of words for one job.

Decided while building T1 (each is in `08-workflow-engine.md`, "A team", with its test):

- A team is a record like an agent whose configuration holds a plan and no work of its own. It has no table, no
  routes and no states of its own.
- A team is made of its owner's own agents. An admin is no exception: an admin who wants another person's agent
  in a team copies it. The reason is that a step hands its agent words to work on.
- A run of a team is one run. Each step is an ordinary run of its agent, so everything an agent's run is under
  holds for a step without being written a second time.
- A step that an agent does and a reading by a person are the two kinds of step. The plan's "review step" and
  "approval checkpoint" are the same thing here: one approval, decided by those who oversee the team.
- A condition is about what the engine recorded of a step. No word a model wrote is asked.
- Changes cannot be asked of a team's report or of a reading in its plan. It is approved or rejected.
- A team has no test of its own; each of its agents has.
- The report is put together by code and no model rewrites it.
- The limits of a run are the team's, over every step together. The bounds of what a plan may set are constants.

Decided while building S1 (each is in `07-agent-configuration-schema.md` with its test):

- Every save is a new version and no version is changed afterwards. What is switched on moves only when the owner
  switches a version on; saving and restoring never move it.
- Only the owner changes an agent or switches it on. An admin may pause, archive or delete it. Anyone with the
  editor role may copy it, and the copy is theirs.
- *Ready* is worked out when an agent is read and is not stored.
- An agent may be taken out of the archive; it comes back as a draft that is not switched on.
- A configuration holds no address, no credential, no identifier of a workspace or a person, and no way to remove
  an approval. What cannot be seen in a person's words is removed before they are kept.
- No agent runs before its list of abilities is enforced, which is why S1 connects nothing to the engine.

## Open

- Who may switch an agent on: an editor, as with workflows today, or only after an admin approved the version.
- The catalog, E2. Whether the five files should be tried on the synthetic books, as the five templates are
  (they are not; it needs worked answers for five more jobs). Who reads their Arabic, Spanish and French.
  Whether there should ever be a catalog outside the Desk, and if so who signs what is in it: none is built,
  and nothing is signed. Whether a workspace should be able to keep a catalog of its own.
- An agent as a file, E1. Whether an admin should be able to stop the editors of a workspace taking agents out or
  bringing files in (there is no such setting: an editor who can read an agent's words can also copy them by
  hand). Whether a team should have a file, with its agents inside it. Whether a file should carry who is told
  the result, as a wish the person who brings it in is asked about (it carries nothing of it). Whether files
  should be signed, and by whom: nothing is signed today, and the Desk says so.
- Whether outside catalogs are offered at all in the first release of E2.
- Who runs the usability study with accountants, and when. Until then no time to a first agent is stated.
- The section's name in Arabic, Spanish and French ("استوديو الوكلاء", "Estudio de agentes", "Studio d’agents"),
  and the word for an ability ("قدرة", "capacidad", "capacité"). They are the first translations written and have
  not been read by the owner.
- Whether the Executive view should show the section, for a reader who only reads what agents produce.
- Whether an admin should be able to read the runs of an agent that was deleted. Today they are kept and no route
  serves them.
- Whether a viewer should read an agent's instructions. Today every member reads them, as every member reads a
  workflow's steps.
- Whether an agent can be handed to another owner. Today it cannot; another member copies it.
- The templates' names and words in Arabic, Spanish and French. They are the first translations written and have
  not been read by the owner.
- Whether a result that holds a figure no ability gave should be held back, or marked on the run's panel. Today it
  is marked in the run's conversation and named in a test's report.
- Whether an admin should be able to try somebody else's agent. Today only its owner can, because a test works as
  the owner.
- Whether a test should read the approved plan and forecasts, cost centres and saved contacts. Today it does not,
  so figures "against plan" are absent from a test and the abilities that read them stand in.
- The limits of a test (twenty kept, four at once, two million rows) are constants. Nothing sets them for a
  workspace.
- The importer chooses how a file writes its dates in the same way a statement's reader does, and does not record
  that it did. "How firm" therefore says nothing about a dataset's dates.
- The words for a test in Arabic, Spanish and French ("اختبار", "prueba", "test"; "الشركة النموذجية", "la empresa de
  ejemplo", "la société d’exemple") are the first written and have not been read by the owner.
- Whether an ability that has nothing to work on should keep an agent from being switched on at all. It is why a
  template is kept to what a ledger alone makes possible.
- Whether the Desk should refuse to total a column that mixes currencies. Today that rule is an instruction.
- Whether the detector for secrets should be loosened for an agent's words. Today it is the one Memory uses, and it
  refuses a harmless sentence such as "anything described as a password manager".
- Whether a time the Desk could not start on should run once when it is back, which is what S7 does unless the
  agent's timetable says to leave it out, or be left out unless the timetable says to run it.
- Whether an agent whose runs keep failing should be paused by the engine. Today every time of its timetable is
  tried and its owner is told each time one finally fails.
- The numbers of S7 are constants: a day for a run, an hour for a test, five minutes for "late", three tries with
  five and thirty minutes between them. Nothing sets them for a workspace or an agent.
- Nothing limits how many agents a workspace has, how many run at the same moment, or how often a timetable comes.
- Whether an editor who is not the owner should be able to stop a run. Today the owner and admins can.
- The words for the timetable in Arabic, Spanish and French ("ستُعاد المحاولة", "se reintentará", "nouvel essai
  prévu"; "لم يُشغَّل", "no se ejecutó", "non exécutée"; and the sentence for each reason) are the first written and
  have not been read by the owner.
- Seen in the workflow engine while building S7 and left as it is: the table of running tasks keeps an entry for
  every run that has finished until the engine stops, and a person who wrote to the assistant from a messaging
  channel is not told when a restart cut the answer short.
- Whether the person who decides an agent's approval may be its own owner. Today the owner or an admin decides;
  a rule that it must be somebody else is not built.
- Whether an approval of a conversation or of a workflow should show its arguments to viewers. Today the
  workspace's list gives them to every member, as before; S8 changed that for an agent's approvals only.
- Whether "the data changed" should look only at the datasets a run read. Today any dataset of the workspace
  counts, so a refresh of one the agent never touched closes what waits.
- Whether an approval that no longer stands should have the agent do the work again by itself. Today the run ends
  and a person starts another.
- How long an approval waits (a day for a result, four hours for an action that leaves the Desk) is the
  approvals' own rule and is not set for an agent.
- The words for approvals and activity in Arabic, Spanish and French (137 strings, among them "أُعيد للتعديل",
  "devuelta para cambios", "renvoyée pour modification") are the first written and have not been read by the owner.
- Seen while building S8 and left as it is: the Inbox's four filter buttons ("Waiting", "Approved", "Rejected",
  "All") are not in the dictionaries, so they read in English in every language.
- Whether a run should be held by who its result would really reach. Today it is held by how the audience is
  written: anything but "only its owner", also when the owner turns out to be the only admin it names.
- Whether a run should start when only some of its abilities have nothing to work with. Today one is enough to
  pass the time over.
- Whether the person who lets a held result go may be the agent's own owner. Today the owner or an admin; the same
  question as for every approval of an agent's.
- The figures check reads what an ability answered as text. A figure an ability gave only inside a file it built
  (a workbook, a report) is not in that text and would be named.
- The engine's own sentence for why a run could not start names abilities by their names in the registry and is in
  English. The agent's page says the same by each ability's title in the reader's language.
- The words for the figures check and for missing data in Arabic, Spanish and French (7 strings, and the sentence a
  message ends with, which is in the engine: `studio/figures.py`) are the first written and have not been read by
  the owner.
- Whether a team may name another person's agent with that person's consent. Today it cannot: the team's owner
  copies the agent.
- Whether an agent that runs alone should have limits on calls and tokens of its own. Today only a team's run has
  them; an agent alone has 16 steps a turn and a day.
- A team's budget is counted in tokens. Nothing is counted in money, also where the workspace entered a rate.
- Whether a result handed to a later step should be cut at 20,000 characters, and a section of the report at
  40,000. They are constants.
- Whether a step's agent that is busy with a run of its own should be waited for without end. Today the step waits
  until the team's minutes run out.
- The words for teams in Arabic, Spanish and French (142 strings, among them "فريق", "equipo", "équipe"; "خطة",
  "plan"; "تنتظر القراءة", "espera lectura", "attend d’être lue") are the first written and have not been read by
  the owner. The states of a step reuse the words of a run's states, which are masculine in Arabic.
- Seen while building T1 and left as it is: a step's own run that waits for a person and whose team's run was
  ended is stopped a moment later, or at the scheduler's next round, not in the same transaction.
- Whether a plan should be able to ask the books for a month other than the latest, pass an argument to an
  ability, or compare two figures with each other. Today it cannot, which is what keeps a condition one question.
- Whether a step the Desk does by itself should be tried again by the rule an agent's step has (why it failed, and
  what it had already done) instead of the workflow engine's rule for a plain step, and whether one that was under
  way when the engine stopped should be done again. Today a notification, a communication or an ability that
  makes a record can be made twice if the engine stopped between doing it and writing that down.
- Whether a notification, which waits for nobody, should be limited in how often a plan may tell everybody. Today
  a plan of twelve steps can hold eleven.
- Whether what a person typed and has not saved should be given an age after which it is dropped. Today it is
  kept until it is saved, discarded or its record is deleted, or until the same person has forty newer ones, and
  is offered wherever that person opens the builder; where a newer version was saved meanwhile the builder says
  so, and the person chooses.
- Whether the code the app shares with its parts should be divided further. Today the flow view's own code is
  6,123 bytes and everything else is fetched when the app opens.
- The words for the flow in Arabic, Spanish and French (166 strings, among them "مخطط" for the flow view, "مراسلة"
  for a communication, "إشعار" for a notification, "مصدر بيانات مالية" for a financial data source) are the first
  written and have not been read by the owner.
- Seen while building T2 and left as it is: where the workflow engine goes on to the next step of a run after a
  step it waited for, it does not look again at whether the run has ended meanwhile. No run of the Studio has a
  step after one that is waited for, and a workflow's run cannot be stopped from outside, so nothing reaches it
  today.
- Whether a rule from a policy should be something the Desk checks by code, not only a sentence the agent is
  told: for example an amount in a rule compared with the books before a result is delivered. Today nothing
  compares a result with its agent's rules.
- Whether proposals should be kept between two visits to the builder. Today a reading is on the page until it is
  closed, and reading the same document again asks the model again.
- Whether the rules approved from a document should be marked when that document changes or is removed. Today
  they stay as they were approved, and nothing says the policy has moved on.
- Whether an admin, or a second person, should have to approve a rule besides the agent's owner. Today the owner
  approves by saving, as for every other word of the agent.
- Whether a copy of an agent should carry its rules from policies. Today it does, with where each is from, and
  the person who copies it is the one who switches the copy on.
- The lists of words the plain rules know (what obliges, what is vague, what points elsewhere, what people do) in
  Arabic, Spanish and French, and the 57 sentences of the interface for this step, are the first written and have
  not been read by the owner.
- Whether an agent should be told anything of its earlier runs, and if so what: a sentence its owner writes on a
  run, or what the Desk recorded of it (how it ended, what a reader wrote when asking for changes). Today it is
  told neither.
- Whether an admin should be able to say that no agent of the workspace is told its memory, or which categories
  of memory agents are told. Today each agent's owner decides for that agent.
- Whether a memory should ever be put away because of its age. Today nothing is: an agent can leave old ones
  out, and a person archives or deletes them.
- The 31 sentences of the interface for memory in Arabic, Spanish and French are the first written and have not
  been read by the owner. In Spanish and French a saved memory is called "recuerdo" and "souvenir", the words the
  Memory page already uses in places beside "memoria" and "mémoire".
- Whether an agent should be able to search the workspace's shared conversations. Since T7 it searches none. A
  shared conversation is no secret inside the workspace, so this is not about who may read it; it is about whether
  what was said in a chat is something an agent should report from.
- Whether a document, a built file or a dataset should count as evidence of a figure whoever wrote it. Today the
  check finds a figure in any of them. A file the assistant built from a made-up figure, read back later, would
  be its source. The independent review of built files and their links to sources stand in the way; nothing in the
  check of figures does.
- Whether other things in the product that take any JSON and keep it (a dashboard's widgets, a workflow's
  definition) should refuse a number that is not one, as a working copy now does. Not looked at in this pass.
- Whether an agent's page should ever state an accuracy. It would need something independent to hold results
  against: expected answers for a set of test cases a person wrote, or a person marking results right or wrong
  after the fact. Neither exists. Until one does, the field stays empty.
- Whether the three numbers behind the suggestions (twice, a third of what was decided, a day) are the right ones.
  They were chosen while writing the rules and were not tried on anybody's use.
- Whether an admin should have one page for how all the agents of a workspace have done, and whether the counts
  should be kept so that a period can be looked at as it stood earlier. Neither is built.
- Whether a workspace should be able to set an amount at which an agent stops. Today a cost is shown and nothing
  acts on it; a team's run has limits on calls, tokens and minutes, and an agent that runs alone has none.
- The 52 sentences of the interface for how an agent has done in Arabic, Spanish and French are the first written
  and have not been read by the owner. In Arabic a count is written after its noun ("عدد القرارات: 4") where the
  English sentence has it inside, so that the noun does not have to agree with the number.
- Seen while building T5 in the product's own tests, and corrected at T6: `test_search.py`,
  `test_everything_search_and_cited_answer` could fail. It creates a file, the Desk has a model review a new file
  in the background, and that call could arrive after the test had scripted its next answer and take it. It was
  first seen beside another job on two processors and put down to the load; at T6 it failed again in a run of the
  whole suite with nothing beside it. The test now switches the automatic review off for its workspace before it
  creates the file. Nothing in the engine is changed, and the same change is a commit on a branch of its own from
  `main` (`fix/search-test-background-review`).
- Seen while building T5 and left as it is: the builder reads `?from=` in its address when it opens. Given a new
  address while it is already open, it does not read it again. No page of the Desk does that; the journey that
  did now waits in between.
- Seen while building T5 and left as it is: the assistant's standing instructions tell every run, an agent's too,
  to propose a memory with `propose_memory` when the user states a lasting fact. An agent has no such tool and
  its task is not a person talking; where it is told memories, the sentence above them says that it cannot save
  one. The standing instructions are one text for every run, kept that way so that a provider can serve it from
  its cache.
- Seen while building T4 and left as it is: the knowledge base writes what is left of a paragraph it had to cut
  as if it were a new paragraph, and keeps a part of a document that holds only the words it repeats from the
  part before (`knowledge/base.py`, `chunk_sections`). Search is not harmed by either; the reader of a policy
  allows for both.
- Whether the pages of a forecast, the KPIs, the close and a workflow should have **Turn into an agent** too.
  Today the Dashboards and Cost centres pages have it, and the other four kinds are reached from the list where a
  new agent begins.
- Whether an agent drafted from a dashboard should be held to the datasets its widgets name. Today it is given
  `query_dataset`, which reaches every dataset of the workspace, as for any agent that is given it; a scope of
  data narrower than the abilities is not in the configuration.
- Whether an agent made from a saved thing should follow it. Today the draft is that thing in words at the moment
  it was asked for; a dashboard changed afterwards changes no agent.
- Whether asking for a draft from something saved should leave an audit entry, as proposing from a sentence does.
  Today it leaves none, by the rule that this step records nothing about anybody.
- The words of a draft from something saved in Arabic, Spanish and French (19 strings of the interface, and in
  the engine the sentences for a widget's measures, groupings, filters and orders and for each kind:
  `studio/saved.py`) are the first written and have not been read by the owner.
- Seen while building T3 and left as it is: the heading of a page of the Desk does not wrap in a narrow window,
  so a page with several buttons beside its title is wider than a phone. The Dashboards page was 68 px wider than
  a window of 390 px before this step. The new button is not shown under 640 px, so it adds nothing to that.
- Seen in the pass and left as it is: `Approvals.expire_stale` is never called (an approval is closed when
  somebody asks about it or when the Studio's own round finds it); the importer's assumed date order is still not
  recorded; no dependency on a time zone database is declared for systems that do not ship one.
