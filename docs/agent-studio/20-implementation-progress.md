# Agent Studio: progress

**What this file is.** The state of the work, step by step, kept in the same pull request as each step. A status is
one of *Not started*, *In progress*, *Implemented*, *Verified*, *Blocked*, *Failed*. A step is *Verified* only when
this file names the test or the run that shows it; *Implemented* means the code or the document exists and that is
all that is claimed.

## Where the work stands

Steps S0 to S5 are done. S0 read the repository, recorded the tests of the starting commit and wrote three
documents. S1 added the agent record: two tables, a typed and versioned configuration, the states, who may do what,
and compiling a version to a workflow definition. S2 added the catalog of abilities and connected an agent to the
engine: an agent that is switched on runs on its timetable or when its owner starts it, and a run may call only the
abilities of its version. S3 added the section itself: the rail entry, the list, an agent's page and a builder in
five steps, in English, Arabic, Spanish and French. S4 added a draft proposed from one sentence, which the person
reads in the same builder before saving anything. S5 added five templates a new agent can start from, and two
invented companies whose books the templates' abilities are held against, with the answers worked out apart from
the engine.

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
| S6 | The test run: a read-only policy on the server, sample and past data, what it found, what would wait for approval, how firm the result is | Not started | | A test run cannot send, cannot change live data, cannot change memory; data dated later is not read | 3, 16, 22 | "How firm" starts with the one choice the engine already marks as assumed: a statement's date order |
| S7 | Scheduling: presets, one key for each slot, one run at a time, a deadline, cancelling, the missed-run rule, daylight-saving changes | Not started | | A disabled owner's agent does not run; a revoked role stops a sensitive step; a retry does not repeat an approved side effect; a slot does not run twice | 6, 21, 33, 35, 38, 39, 40 | Must not change when existing workflows fire |
| S8 | Approvals and activity: what an approval shows, request changes, what it is bound to, the timeline of a run | Not started | | An approval cannot be bypassed, reused after it expires, or kept after the recipient changes | 19, 20, 32 | Must not change the digest of approvals that exist |
| S9 | The phase 1 security pass, the security test report, the regression report | Not started | | Every test of the threat model that phase 1 can carry | | |

### Phase 2: teams

| Step | Delivers | Status | Files | Tests | Threats it closes | Result, risks and limits |
|---|---|---|---|---|---|---|
| T1 | Teams: several agents in one run, each under its own abilities and its own owner; limits; cycle detection | Not started | | A team cannot make an unauthorised path; an endless plan cannot exhaust the system | 13, 15, 34 | |
| T2 | The editor: a vertical flow with the list editor, no library; validation before switching on; undo, autosave, versions | Not started | | An invalid flow is refused with the reason; the keyboard and a phone can do everything | 24 | Loaded only when opened |
| T3 | Turn this into an agent, from things the Desk already saves and repeats | Not started | | Nothing is recorded but the saved thing itself | | No recording of the person |
| T4 | A policy into rules, each approved by a person | Not started | | A document cannot grant an ability; a description cannot override a policy | 9, 29 | |
| T5 | Agent memory: a view for one agent, a switch to run without it, how long it is kept | Not started | | A secret is not stored; a test run writes nothing | 16 | |
| T6 | Performance: measured figures for an agent over time | Not started | | Acceptance is never shown as accuracy | | Accuracy only where ground truth exists |
| T7 | The phase 2 security pass | Not started | | | | |

### Phase 3: the ecosystem

| Step | Delivers | Status | Files | Tests | Threats it closes | Result, risks and limits |
|---|---|---|---|---|---|---|
| E1 | Export and import of a definition as one data-only file | Not started | | An imported template cannot run code; an import carries nothing from where it came | 3, 17, 28, 29, 30, 31 | An import is always a draft |
| E2 | The catalog, bundled in the repository; browse, search, preview, versions, compatibility | Not started | | It works with no network | 23, 37 | Outside catalogs are a setting, off by default and off when sealed |
| E3 | Governance: effective permissions, review of a version, limits, retention, and stopping an agent or a workspace | Not started | | A stop blocks pending runs; an agent cannot change its own permissions | 2, 6 | |
| E4 | The developer SDK: interfaces, types, schemas, examples, fixtures | Not started | | The examples run in CI | 37 | |
| E5 | Studio agents over the embedded gateway: reading and test runs first | Not started | | A caller cannot go from reading to running | 13 | |
| E6 | The final review, the reports, the README section | Not started | | | | A review by the authors, not an audit |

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

- One branch for each step, from `main` (S1 was built on top of S0's branch, which was not merged yet).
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
- What a schedule does when it was due while the engine was off: run once on return, as workflows do today, or skip.
- Whether outside catalogs are offered at all in the first release of E2.
- Who runs the usability study with accountants, and when. Until then no time to a first agent is stated.
- The section's name in Arabic, Spanish and French ("استوديو الوكلاء", "Estudio de agentes", "Studio d’agents"),
  and the word for an ability ("قدرة", "capacidad", "capacité"). They are the first translations written and have
  not been read by the owner.
- Whether the Executive view should show the section, for a reader who only reads what agents produce.
- Who may read a result before it is delivered. Today the review is an approval of the workflow engine, which any
  editor may open and decide; S8 is where this is settled.
- Whether an admin should be able to read the runs of an agent that was deleted. Today they are kept and no route
  serves them.
- Whether a viewer should read an agent's instructions. Today every member reads them, as every member reads a
  workflow's steps.
- Whether an agent can be handed to another owner. Today it cannot; another member copies it.
- The templates' names and words in Arabic, Spanish and French. They are the first translations written and have
  not been read by the owner.
- Whether a result that holds a figure no ability gave should be held back, or marked on the run's panel. Today it
  is marked in the run's conversation only.
- Whether an ability that has nothing to work on should keep an agent from being switched on at all. It is why a
  template is kept to what a ledger alone makes possible.
- Whether the Desk should refuse to total a column that mixes currencies. Today that rule is an instruction.
- Whether the detector for secrets should be loosened for an agent's words. Today it is the one Memory uses, and it
  refuses a harmless sentence such as "anything described as a password manager".
