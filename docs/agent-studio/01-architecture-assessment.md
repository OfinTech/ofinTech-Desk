# Agent Studio: what is already here, and what has to be added

**What this file is.** The first document of Agent Studio, written before any product code. It says what the
repository already does that the Studio reuses, what is missing, the tables proposed, and what the tests said on the
commit the work starts from. It promises nothing: [`20-implementation-progress.md`](20-implementation-progress.md)
says what has been built, and a step is there as *Verified* only with the test that shows it.

Read on commit `57eaa2b` (11 December 2026).

## What Agent Studio is

A section of its own, beside Workflows, where an accountant describes a finance task they repeat, reads back what the
agent will and will not do, tests it on sample or past data, and switches it on. An agent is a record (who owns it,
what it may read and do, when it runs, what needs approval) that compiles to a workflow, and the workflow engine that
exists runs it. Three rules of the product hold for every agent and are enforced in code: a model reasons, code
calculates every figure, and a person approves anything that leaves the workspace or has consequences.

## The stack as found

- **Engine.** Python (3.11 or later; CI and the server image run 3.12), Starlette and uvicorn, pydantic, SQLite, one
  process. 36,346 lines under `engine/desk_engine/`, 26 migrations, 98 Python files under `engine/tests/`.
- **Interface.** React with two runtime dependencies, `react` and `react-dom`, bundled with esbuild. 10,113 lines
  under `ui/src/` (pages, components, lib, `main.tsx`) and one stylesheet. English in the code, and Arabic, Spanish
  and French dictionaries of 2,071 strings each.
- **Where it runs.** A desktop app (Electron, with the engine packaged by PyInstaller), a Team Server image, and a
  browser. One code base for the three.
- **Beside it.** `sdk/embedded-agent/` and the embedded gateway, for a partner's page; an MCP server and client.

## Compatibility matrix

*Reuse* is what the Studio takes as it is. *To add* is what a step of the work adds, named by its step.

| Capability | Where it is today | Reuse | To add | Security | What could regress |
|---|---|---|---|---|---|
| Sign-in and sessions | `routes/auth.py`: password or Google; a session cookie that is `HttpOnly`, `SameSite=Strict`, and `Secure` over HTTPS; step-up before a high-risk action | As it is | Nothing | Cookie writes must come from the server's own origin (`web.check_origin`) | Nothing touched |
| Roles and the route guard | `web.py`: `viewer`, `editor`, `admin`, `owner`; every route declares the least role | Every Studio route declares its role | Nothing | A role is read from the membership at the call, never from a body | A new route without a role |
| Workspace isolation | Workspace routes are under `/api/w/{ws}`; `tests/test_tenant_isolation.py` walks every route and parameter, `tests/test_isolation.py` and `e2e/multi_tenant.py` use two organisations | New routes and tables join those tests | Rows for the new tables in the isolation tests (S1) | The test fails on a route parameter that is not declared | A table without a workspace column |
| Declarative runs | `workflows/engine.py`: a trigger (manual, cron schedule with a time zone, e-mail, channel command, webhook) and 1 to 30 steps (`agent`, `tool`, `approval`, `condition`, `notify`, `file`, `loop`, `parallel`); retries 0 to 5 with a doubling delay; runs stored with step index, context and log | An agent compiles to a definition this validates and runs | A column that says which agent and version a workflow and a run belong to (S1) | A draft cannot run or be switched on until it is complete | The Workflows page listing an agent's workflow as if it were the person's own |
| Scheduling | `app.py` beats every 3 seconds and asks `workflows.tick()` every 15; `Cron` in a time zone; `upcoming()` previews five runs | As it is | One key for each agent and scheduled slot, one run of an agent at a time, a deadline, cancelling a run (S7) | See finding 3 | A change in when existing workflows fire |
| Run identity | A scheduled run starts as the workflow's creator; `_may_act` checks before every step that the creator is still an active member with the editor role or higher | An agent runs as its owner | Changing the owner as an explicit, audited act (E3) | An agent never holds more than a person | Nothing |
| Approvals | `approvals.py`: bound to the workspace, the requester, the tool and a SHA-256 digest of the exact arguments; valid 4 hours for anything that leaves and 24 for an edit of the person's own file or a workflow's approval step; claimed once, atomically; the role is checked again at the decision and at the claim; a decision carries a note | The Studio's approvals are these rows, shown in the Inbox as today | Request changes; the configuration version and the freshness of the source data inside what is bound (S8) | `tests/test_approvals_and_audit.py`, 10 tests | The digest of existing approvals |
| Abilities (tools) | `agent/tools.py`: 67 tools in 13 categories. 9 write, and all 9 wait for approval; 10 send data out; 7 need a role above viewer. A payment tool is refused at registration and at the call, a tool that sends out is refused in a sealed workspace, a role too low is refused, and each refusal is audited | The catalog of abilities is a view over this registry | Names and descriptions in four languages; what each ability rests on (S2) | `tests/test_security_boundaries.py` (28), `tests/test_guard_audit.py` (6) | Nothing: the registry is read, not changed |
| Narrowing a run | `embedded/scope.py`, `ToolScope`: categories, read-only, no egress, a deny list; kept in the run's stored state; applied after the registry's filters; can only remove; falls closed | The mechanism | Narrowing by tool name, and applying it to an agent's runs and to the test run (S2, S6) | It cannot add a tool | Embedded runs, which use it today |
| The model loop | `agent/harness.py`: 16 steps a turn, a timeout for each tool (300 seconds by default), repeated identical calls end sooner | As it is | Limits for a team (T1) | `tests/test_ai_security.py` (14), among them a run that cannot loop for ever | Nothing |
| Evidence | `agent/figures.py` sorts every figure in an answer by where it can be traced to (a tool result, a recomputed sum or ratio of verified figures, an approved memory, the person's own message) and names the ones with no support; `agent/citations.py` holds each cited figure to the passage it names | An agent's output passes through both | A structured result for what an agent reports (S6) | A figure a model wrote is not passed as a finding | Nothing |
| Know-how | Skills, the `SKILL.md` convention: 15 built in (`ar-collections`, `ap-review`, `cash-flow-forecast`, `expense-audit`, `month-end-close` among them); a skill an editor writes or imports stays off until an admin turns it on; scripts in an archive are ignored | A template pins skills | Nothing | `tests/test_skill_authorization.py` (10) | Nothing |
| Memory | `memory.py`: the assistant proposes, a person approves; audited; edited, pinned, archived or deleted on the Memory page; secrets refused; an answer lists the memory it used | As it is | A view for one agent and a switch to run without memory (T5) | A test run must not write it (S6) | Nothing |
| Audit | `audit.py`: append-only (database triggers abort an update or a delete), sanitised, read by an admin | Every Studio action is written here | Nothing | A refusal's entry never carries the tool's arguments, and every detail is sanitised | Nothing |
| What leaves | Gmail tools, `message_colleague`, notifications to members by app, e-mail, Telegram or WhatsApp; a message to an outside party goes through a tool, which needs approval | As it is | Nothing new leaves in phase 1 | Sealing, `PrivateNetworkGuard` and `SealedTransport` in `egress.py` | Nothing |
| Accounting data | `list_invoices` and `accounting_report` read a connected system (QuickBooks Online, Zoho Books, Xero, Odoo, or the Open Accounting Connector); `ageing_report`, `ledger_entries`, `ledger_anomalies`, `weekly_cash_forecast` and the rest read the imported ledger | Templates use these | Nothing | An agent reads through the same tools a person's question does | Nothing |
| Secrets | `security.py` and the secret store: AES-GCM under the master key | An agent's definition holds no credential | A check that refuses one (S1, E1) | Nothing secret in a definition, a prompt or a response | Nothing |
| Background work | asyncio tasks in the engine's process, and a pool of reader threads (`Engine.read`) so a long read does not stop the loop | As it is | Nothing | One process: see finding 3 | A read on the loop in new code |
| Templates | `workflows/templates.py`: nine, in English, Arabic, Spanish and French | The first agent templates are built from them | Five agent templates with test scenarios and expected results (S5) | A template is data, never code | Nothing |
| Partner pages | `embedded/` (an integration, a viewer service user, session tokens, AG-UI, a read-only scope, metering), `docs/embedded/`, `sdk/embedded-agent/` | The gateway and its authentication | Studio agents over it, reading and test runs first (E5) | `tests/test_embedded_*.py` | The three embedded agents |
| Sample data | `demo.py`, Harbor Line Logistics: three invented files loaded through the importer | The test run's sample data | A larger synthetic set for tests, with results written independently (S5) | Synthetic data says it is synthetic wherever it is shown | Nothing |
| Interface | The rail in `ui/src/main.tsx`; `docs/DESIGN.md`; strings looked up by their English text; `npm run i18n:check` | The shell, the components, the tokens | A rail entry and the Studio's pages (S3) | The app never renders HTML a model produced | The bundle's size; the translation check |
| Tests and CI | `build.yml`: `test` (engine tests, typecheck, translations, build, two organisations on one server, browser checks), `security` (gitleaks, ruff S and F, pip-audit, npm audit), `sdk`, three desktop builds, the server image | New tests join these | Browser journeys for the Studio in `e2e/` (S3 onwards) | Nothing is skipped to pass | A slower `test` job |
| Licence | Apache-2.0; `LICENSES.md` lists every runtime dependency and its licence | As it is | No new runtime dependency is planned | pip-audit and npm audit stay green | Nothing |

### What is not there

| Needed | Today | Step |
|---|---|---|
| An agent as a record, with versions and a state | A workflow has one definition, overwritten when it is saved | S1 |
| An agent limited to the abilities it was given | An `agent` step is offered every tool its owner's role allows | S2 |
| An agent made from a sentence | The assistant can list workflows and run one, not write one | S4 |
| A test run that cannot change or send anything | Nothing; the scope that would enforce it exists | S6 |
| Cancelling a run; a slot that runs once | No route and no method cancels a workflow run; see finding 3 | S7 |
| Sending an approval back with changes | Approve or reject, with a note | S8 |
| Several agents in one run, each with its own limits | `loop` and `parallel` blocks inside one workflow | T1 |
| An editor other than the step list | The step list of the Workflows page | T2 |
| A definition as a file; a catalog | Skills can be imported; workflow templates are bundled | E1, E2 |
| Stopping every agent at once | Sealing stops what leaves; nothing stops runs | E3 |
| How an agent has done over time | Run logs, usage, and the Oversight page for the workspace | T6 |

## Findings: what the code says that the plan must respect

1. **"Skills" is taken.** In this product a skill is know-how in a `SKILL.md`. What an agent can call is a tool. The
   Studio says "abilities" in code and documents, and in its ordinary screens uses no noun at all: *what it can read*,
   *what it can do*.
2. **A run belongs to a person.** A scheduled workflow runs as the member who created it, and stops when that member
   is disabled, removed or demoted. An agent therefore has an owner, and an agent whose owner leaves stops until
   somebody takes it over on purpose.
3. **A scheduled slot is not keyed.** `tick()` writes the next run time and then starts the run. In one process that
   runs a slot once. Two engine processes on one database would each start it, and a crash between the two statements
   loses the run. The Studio adds a key for each agent and slot before it relies on schedules.
4. **A missed schedule runs once when the engine is back.** That is what happens today for workflows. The Studio keeps
   it, says so on the screen, and lets an agent choose to skip instead.
5. **Nothing narrows an agent step.** The assistant inside a workflow may call any tool its owner may. Least
   privilege for an agent is new work, and it is the first thing built after the record.
6. **The scope narrows by category.** `ToolScope` keeps or drops whole categories and a deny list. An agent needs a
   list of named abilities, so the scope gains names. It stays a filter that can only remove.
7. **A run cannot be cancelled.** A conversation can be stopped; a workflow run cannot.
8. **Duplicates are found in the ledger.** `ledger_anomalies` reports a possible duplicate as the same account, party
   and amount within seven days in different entries. The duplicate-payments template rests on that and says so; it
   does not claim to read a bank's payment file.
9. **Receivables have two sources.** `list_invoices` needs a connected accounting system; `ageing_report` needs the
   imported ledger. A receivables agent says which one it reads, and its test run on the sample company uses the
   ledger.
10. **Every tool that writes already waits for a person.** Nine tools write and all nine are approval-bound, so no
    Studio feature has to add an approval to make an existing action safe. It has to make sure none is removed.
11. **The interface has two dependencies.** The editor of T2 is built without a library.
12. **Four languages are checked.** A string that exists in English only fails `npm run i18n:check`.

## Proposed tables

*As built:* S1 created `agents` and `agent_versions` with migration 27, with three differences from the proposal
below. `agents` has `active_version` (the version its owner switched on) and no `workflow_id`; `agent_versions` has
`restored_from`, `activated_at` and `activated_by`; and the columns on `workflows` and `workflow_runs` are left to
S2, which connects an agent to the engine. `07-agent-configuration-schema.md` describes the tables as they are.
What follows is the proposal as it was written in S0.

One migration, appended at the end of `MIGRATIONS`.

| Table | Columns | Notes |
|---|---|---|
| `agents` | `id`, `workspace_id`, `owner_id`, `name`, `description`, `state`, `current_version`, `workflow_id`, `created_by`, `created_at`, `updated_at` | `state` is one of draft, ready, active, paused, disabled, archived. `workflow_id` is the workflow the agent compiles to. The server sets every column except `name` and `description` |
| `agent_versions` | `id`, `agent_id`, `workspace_id`, `version`, `config`, `note`, `created_by`, `created_at` | `config` is the typed configuration as JSON. `(agent_id, version)` is unique. A version is never edited; an edit is a new one |
| `workflows` | adds `agent_id` | Empty for a person's own workflow. The Workflows page lists only those |
| `workflow_runs` | adds `agent_id`, `agent_version`, `mode` | `mode` is `real` or `test`. A run keeps the version it started with |

The configuration (`config`) holds: responsibilities, instructions, the abilities allowed, the data it may read,
the schedule and time zone, what it produces, what needs approval, its limits, and the know-how it pins. It holds no
credential, no token and no identifier of another workspace, and a definition that carries one is refused.

## The tests on the starting commit

| Check | Result | Run |
|---|---|---|
| CI on `57eaa2b` | `test`, `security`, `sdk`, the three desktop builds and the server image all succeeded | GitHub Actions, 11 December 2026, finished between 16:41 and 17:05 UTC |
| Engine suite | 922 tests, all passed, in 166 seconds | `python -m unittest discover -s tests -t .` in `engine/`, 11 December 2026, Python 3.13.18, on a machine whose installed libraries are older than the pinned ones; CI above ran the pinned versions on 3.12 |
| Static checks | No finding | `ruff 0.16.9`: `--select S --ignore S101,S110,S314,S603,S608` on `desk_engine`, and `--select F` on `engine` and `e2e`, as CI runs them |
| Translations | 2,071 of 2,071 in Arabic, Spanish and French; none missing, none unused | `node scripts/i18n.mjs` in `ui/` |
| Interface unit tests | 14 passed | `node --experimental-strip-types --test "test/*.test.mjs"` in `ui/`, Node 22.23.5 |
| Fixtures | 6 of 6 read as expected | `python fixtures/validate.py` |

Not run outside CI: the TypeScript check, the interface build, the browser checks in `e2e/`, the desktop builds and
the server image. CI ran all of them on this commit.

**Not measured yet.** How long the Studio's first screen takes to load, how long a configuration takes to save, how
long a test run takes, what the section adds to the bundle. There is nothing to measure until S3; the first numbers
are taken there, before any tuning, and go in `16-performance-report.md` with their run.

## Not part of this work

- Moving money, or any tool that starts, approves or changes a payment. `ROADMAP.md` lists it under *Not planned*, and
  the registry refuses it.
- Any claim of certification, of regulatory compliance or of accessibility conformance.
- Moving agents between workspaces in one action, governance across several workspaces, and accepting a proposal
  without a person. Export and import (E1) carry one definition from one workspace to another by hand, as a draft.
