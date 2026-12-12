# Agent Studio: regression test report

**What this file is.** The Studio was added on top of a product that already worked. This file says what was run
of that product with the Studio in place as far as it is built, area by area as the plan names them, what it showed,
which tests that existed before were changed and why, where the product itself now behaves differently, and what
was not run on this machine. It says what was measured, with the run. It is written by the people who wrote the
code and is not an independent review.

State: step T1 (teams), on top of commit `57eaa2b` (12 December 2026). It was first written at S9, the end of phase
1, and every number in it was measured again for this step.

## What "as before" is measured against

The starting commit, `57eaa2b`, had 922 engine tests, all passing (the run described in
`01-architecture-assessment.md`). The Studio's work has added tests and has taken none away: no test file that
existed was removed, and no test in one was deleted. The engine suite as it stands, by the area each test file
belongs to:

| Area | Test files (`engine/tests/test_….py`) | Tests | Passed |
|---|---|---|---|
| Questions over the books: the assistant, its tools and the checks on what it answers | `assistant_knows_its_tools`, `assistant_reads_statements`, `assistant_reads_the_ledger_lines`, `ai_financial_assurance`, `ai_security`, `citations`, `figure_provenance`, `prompt_surfaces`, `tool_routing`, `response_lifecycle`, `scheduled_question`, `language`, `agent_resources`, `tokens`, `tokens_from_compatible_servers`, `provider_test`, `oci_provider`, `vision_invoice_extraction`, `vision_model_input`, `more` | 174 | 174 |
| Reconciliation, the close and statements | `assistant_reconciles_and_stops`, `close`, `statement_corpus`, `statement_date_order`, `check_invoice` | 53 | 53 |
| Analysis: statements, KPIs, forecasts, cost centres, anomalies, the overview | `finance`, `finance_edge_cases`, `financial_analysis`, `financial_regression`, `kpi_units`, `cash_runway`, `weekly_cash_forecast`, `overview`, `anomalies_entered_or_paid_twice`, `cost_centres`, `pricing`, `year_in_review`, `chart_corpus`, `data`, `demo_company`, `customer_contacts` | 207 | 207 |
| Scoring and measured probability (`desk_engine/decide`) | `calibration` | 14 | 14 |
| Integrations: accounting systems, Google, mail, chat apps, MCP, hooks, the embedded gateway | `connectors`, `daftra`, `odoo_books`, `odoo_open`, `mail`, `channels`, `mcp`, `webhooks`, `embedded_approvals`, `embedded_auth`, `embedded_financial`, `embedded_metering`, `embedded_protocol`, `embedded_tenant` | 109 | 109 |
| Sign-in and sessions | `accounts`, `team_server`, `session_inactivity`, `session_policy`, `client_address_and_sign_in_limits`, `site_auth` | 62 | 62 |
| Workspaces, isolation, files and storage | `isolation`, `tenant_isolation`, `backup`, `storage`, `storage_one_way_in`, `user_files`, `files`, `file_folders`, `built_files_folders_and_sources` | 77 | 77 |
| Permissions, approvals, the audit log and the security boundaries | `rbac`, `approvals_and_audit`, `guard_audit`, `security_boundaries`, `adversarial`, `audit_regressions`, `skill_authorization`, `production_readiness`, `conversations` | 130 | 130 |
| Workflows and the scheduler | `workflows`, `workflow_blocks`, `workflow_more`, `workflow_cut_short`, `cron_clock_changes`, `loop_reads` | 50 | 50 |
| Documents, search, memory and skills | `knowledge`, `knowledge_cache`, `search`, `memory` | 28 | 28 |
| The desktop app's engine and the served interface | `api_desktop`, `ui_cache` | 13 | 13 |
| Running a server: health, metrics, shutdown | `health`, `observability`, `shutdown_race` | 30 | 30 |
| Agent Studio | `agent_studio_abilities`, `agent_studio_approvals`, `agent_studio_interface`, `agent_studio_propose`, `agent_studio_record`, `agent_studio_security`, `agent_studio_teams`, `agent_studio_templates`, `agent_studio_test_run`, `agent_studio_timetable` | 259 | 259 |
| **All** | | **1,206** | **1,206** |

947 of these are outside the Studio's own ten files and 259 are in them. At S9 the two numbers were 947 and 219: teams added 40 tests to the Studio's files and none to any other. The 947 are the 922 of the starting commit and 25 added since to the areas above by the corrections listed below. None failed, none was skipped, and none is marked as expected to fail.

## Tests that existed before and were changed

Seven test files that were in the starting commit differ from it. Three lines in them were changed; everything else
is added.

| File | What changed | Why |
|---|---|---|
| `engine/tests/test_backup.py` | The schema number a backup reports: 26 became 31 | The Studio added migrations 27 to 31 |
| `engine/tests/test_tenant_isolation.py` | `version` was added to the path parameters that are not a resource of their own, and three families of routes were registered (`agents/{aid}`, a run of an agent, `agent-approvals/{approval}`) | The sweep refuses a route it does not know; every Studio route had to be put in it |
| `e2e/ui_smoke.py` | The number of entries in the navigation rail: 19 + 2 became 20 + 2 | The rail has one more entry, Agent Studio |
| `engine/tests/test_data.py` | Added: a quote written twice inside a CSV field is one quote and does not move the row's columns; a query that asks for nothing is refused | Two defects found while building the Studio, each corrected with its test (below) |
| `engine/tests/test_knowledge.py` | Added: the same quote, when the first such field comes late in a file | The same defect, in the reader of documents |
| `engine/tests/test_workflows.py` | Added: a schedule with no zone of its own follows the workspace when its time zone is changed | A defect found while building the timetable |
| `engine/tests/test_approvals_and_audit.py` | Added: a message to a colleague links to its conversation only when the colleague can open it | A defect found in the security pass |

No assertion of an existing test was removed, loosened or skipped. Four new test files cover code that existed
before the Studio: `test_anomalies_entered_or_paid_twice.py`, `test_conversations.py`,
`test_cron_clock_changes.py` and `test_workflow_cut_short.py`. The fake model the browser checks share
(`e2e/fake_llm.py`) gained answers for the Studio's journeys; the answers it had are unchanged.

## Where the product itself behaves differently

Each of these is a change to code the Studio did not add, made because building the Studio found it. Each has a
test that fails without it, and each fix that stands by itself is also a commit on a branch of its own from `main`,
so that it can be merged without the Studio.

| What a person would notice | Test |
|---|---|
| The Anomalies page and `ledger_anomalies` list a supplier paid the same amount twice within a week ("Possibly paid twice"), and no longer report a posting and its reversal as posted twice | `test_anomalies_entered_or_paid_twice.py` |
| A CSV row with a quote inside a field is imported into the right columns | `test_data.py`, `test_knowledge.py` |
| On the night the clocks go back, a schedule is not given a next run that has already passed | `test_cron_clock_changes.py` |
| A workflow whose assistant was cut short by a restart ends as failed instead of waiting for ever; a step that was in flight when its run was ended is shown as stopped | `test_workflow_cut_short.py` |
| A schedule with no time zone of its own moves with the workspace when its time zone is changed | `test_workflows.py` |
| Stopping or deleting the conversation of a workflow's step ends the run that was waiting for it | `test_workflow_cut_short.py` |
| Who may open a conversation is decided in one place, and a conversation of a kind the code does not know is closed to everybody | `test_conversations.py` |
| A bank statement added to a close keeps, for a date that reads both ways, the date it would have had read the other way. Statements already stored are not changed | `test_agent_studio_test_run.py`: `test_a_reading_the_engine_had_to_assume_is_worked_out_the_other_way_too`; the close's own tests are unchanged and pass |
| A message the assistant sends to a colleague from a private conversation no longer carries a link the colleague cannot open | `test_approvals_and_audit.py` |
| A dataset query with nothing to select is refused with the reason instead of answering with a server error | `test_data.py` |
| An approval **an agent** asked for shows its content to the agent's owner and to admins only. Approvals of conversations and of workflows are as they were, decided by any editor | `test_agent_studio_approvals.py`; the product's own `test_approvals_and_audit.py` is unchanged in what it asserts |

Nothing else of the existing product was changed on purpose. The workflow engine gained calls into the Studio at
the points where a run of an agent differs from a workflow's run (its abilities, its owner, its approvals, its
delivery); each of those is behind `run.get("agent_id")`, and a workflow's run takes none of them. Teams added one
kind of step to the engine, `team`, which a workflow a person writes is refused and which a run that is not a
team's does not carry out (`test_agent_studio_teams.py`: `test_a_workflow_cannot_hold_a_plan`), and one more
question to the scheduler's round, asked from the read pool like the others (`test_loop_reads.py` is unchanged and
passes).

## In a browser

The checks of the existing product that CI runs, run here against the built interface and a real engine:

| Check | What it does | Here |
|---|---|---|
| `e2e/multi_tenant.py` | Two organisations on one real server process, over HTTP: every scenario with its status, its audit entry and a fingerprint of both workspaces' tables | 41 of 41 checks passed |
| `e2e/ui_smoke.py` | The interface in Chromium against an engine in desktop mode and a fake model: the rail, a question over the books, a workbook, the pages | passed |
| `e2e/bundle_cache.py` | A change to the interface reaches a browser that had already loaded it | passed: 2 assets referenced, each named by its content and served as unchanging |
| `e2e/installable.py` | The app can be installed from the browser | passed |
| `e2e/install_sh.py` | The one-line installer for a self-hosted server does what it says | 21 of 21 checks passed |
| `e2e/figures_fit.py` | Money figures stay inside their cells | passed at 8 widths, left to right and right to left |
| `e2e/site_check.py`, `e2e/site_serving.py` | The public website: overflow, both languages, forms, error codes; and the same under the policy it is served with | passed: 5 pages in 2 languages at 5 widths |
| `e2e/session_browser.py` | The session policy in a browser, on a Team Server and in desktop mode | 22 passed, 0 failed, 4 recorded as not verified. Those four are the script's own on every run: the product has no WebSocket to test, and three scenarios need the desktop shell, which a headless run does not start |
| `e2e/agent_studio.py`, `e2e/agent_studio_members.py` | The Studio's own journeys (`15-security-test-report.md`, "In a browser") | passed |

## What was not run on this machine

These run in CI on every push and are the authority. None of them was run here, and nothing in this file claims
their result.

- **The type check of the interface** (`npx tsc --noEmit`): the packages it needs cannot be installed here. A
  stand-in with strict settings and hand-written type stubs was used instead, and it reports no error that the
  starting commit does not have. It is not the same check.
- **The secret scan** (gitleaks), **the dependency audits** (pip-audit, npm audit) and **the image scan** (Trivy).
- **The desktop app**: its type check, its tests and its packaging on three systems. No file of the desktop app
  was changed by the Studio. What the desktop app serves was run: the engine in desktop mode with the built
  interface, in `e2e/ui_smoke.py`, `e2e/agent_studio.py`, `e2e/bundle_cache.py` and `e2e/installable.py`.
- **The SDK's tests** (`sdk/embedded-agent`). No file of the SDK was changed.
- **The server image**: its build for two platforms and its tests. The engine was run in server mode from source,
  in `e2e/multi_tenant.py`, `e2e/session_browser.py` and `e2e/agent_studio_members.py`.
- **The engine suite on Python 3.12 with the pinned versions.** Here it ran on Python 3.13.18 with older library
  versions.

## The runs

Every number in this file is from these runs and from no other, all of 12 December 2026 on one machine (Python
3.13.18 with library versions older than the pins; Node for the interface; headless Chromium through Playwright),
on commit `f18d949` with the changes of T1 on top. CI has not run on any commit of this branch.

- `python -m pytest tests -q --junitxml=…` in `engine/`: 1,206 tests passed and 400 subtests, in 243 s. The table
  by area is counted from that file's test cases.
- `python -m unittest discover -s tests -t .` in `engine/`, which is how CI runs the same tests: 1,206 tests, none
  failed, in 238 s. The two are both run since T1, because a test that asserted something the engine does a moment
  later passed under the first and failed under the second.
- `ruff check --select S --ignore S101,S110,S314,S603,S608 desk_engine`, and `ruff check --select F` over `engine`,
  `e2e` and `fixtures`: clean.
- In `ui/`: translations 2,711 of 2,711 in each of three languages; `npm test`: 42 passed; the build: `app.js`
  1,771,868 bytes (452,402 with `gzip -9`) and `app.css` 54,756 (10,813). At the starting commit the Studio's pages
  did not exist; what they add to the bundle is in `20-implementation-progress.md`, step by step.
- The eleven checks of the table above, one after another, each with exit code 0: `multi_tenant` (41 of 41),
  `ui_smoke`, `agent_studio`, `agent_studio_members`, `bundle_cache`, `installable`, `install_sh` (21 of 21),
  `figures_fit`, `site_check`, `site_serving`, `session_browser` (22 passed, 0 failed, 4 not verified).
- `python fixtures/validate.py`: 6 of 6 fixtures read as expected.
