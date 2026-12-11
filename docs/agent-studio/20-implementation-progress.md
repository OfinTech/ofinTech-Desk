# Agent Studio: progress

**What this file is.** The state of the work, step by step, kept in the same pull request as each step. A status is
one of *Not started*, *In progress*, *Implemented*, *Verified*, *Blocked*, *Failed*. A step is *Verified* only when
this file names the test or the run that shows it; *Implemented* means the code or the document exists and that is
all that is claimed.

## Where the work stands

Step S0 is done: the repository was read, the tests of the starting commit were recorded, and three documents were
written. **No product code exists.** Nothing below S0 has started.

## The steps

Each step is one pull request. It carries its tests, its documents and this file.

### Phase 1: the core

| Step | Delivers | Status | Files | Tests | Threats it closes | Result, risks and limits |
|---|---|---|---|---|---|---|
| S0 | The assessment, the threat model's first version, this file | Implemented | `docs/agent-studio/01-architecture-assessment.md`, `04-security-threat-model.md`, `20-implementation-progress.md` | None added. Baseline on `57eaa2b`: CI green; engine suite 922 passed (11 December 2026, the run described in the assessment) | None | Documents only. The assessment's table of proposed tables is a proposal until S1 |
| S1 | The agent record: tables, typed and versioned configuration, states, create, edit as a new version, duplicate, restore, switch on, pause, resume, archive, delete; compiling to a workflow | Not started | | A payload cannot set a server field; another workspace reads nothing; a viewer creates nothing; restore gives back the earlier version | 1, 2, 5, 26, 30, 31 | Adds a migration |
| S2 | Abilities: the catalog over the tool registry in four languages, and an allowlist for each agent kept in the run's stored state | Not started | | An agent cannot call outside its allowlist; an allowlist cannot add what its owner may not use; a configuration cannot enable a forbidden ability; one agent does not inherit another's | 12, 14 | Changes the scope the embedded gateway uses: its tests must stay green |
| S3 | The section: the rail entry, My agents, an agent's page, first-visit and empty states, the guided builder | Not started | | Browser journeys: create in English, create in Arabic, edit, pause | 4, 25 | First performance numbers are taken here |
| S4 | An agent from a sentence, and the interview | Not started | | A sentence cannot enable an ability or a permission; unknown fields are refused; an identifier from a model is ignored | 7 | The summary a person reads is written by code from the saved configuration |
| S5 | Five templates that run (receivables, duplicate payments, cash flow, expense review, month-end), and a synthetic data set with results written independently | Not started | | Each template's scenarios against the expected results; hostile text in descriptions changes nothing | 8, 10, 11, 18 | The duplicate-payments template reads the ledger (assessment, finding 8) |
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

## How to pick the work up

- One branch for each step, from `main`.
- The checks CI runs, in the same order: in `engine/`, `python -m unittest discover -s tests -t .`,
  `ruff check --select S --ignore S101,S110,S314,S603,S608 desk_engine` and `ruff check --select F . ../e2e`; in
  `ui/`, `npm run typecheck`, `npm run i18n:check`, `npm test` and the build; then the browser checks in `e2e/`.
- A new table or column is a new migration at the end of `MIGRATIONS` in `engine/desk_engine/db.py`.
- A new string exists in English, Arabic, Spanish and French, or `npm run i18n:check` fails.
- A new route is added to `tests/test_tenant_isolation.py`, or that test fails.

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

## Open

- Who may switch an agent on: an editor, as with workflows today, or only after an admin approved the version.
- What a schedule does when it was due while the engine was off: run once on return, as workflows do today, or skip.
- Whether outside catalogs are offered at all in the first release of E2.
- Who runs the usability study with accountants, and when. Until then no time to a first agent is stated.
