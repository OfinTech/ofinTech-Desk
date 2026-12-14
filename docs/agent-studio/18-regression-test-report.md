# Agent Studio: regression test report

**What this file is.** The Studio was added on top of a product that already worked. This file says what was run
of that product with the Studio in place as far as it is built, area by area as the plan names them, what it showed,
which tests that existed before were changed and why, where the product itself now behaves differently, and what
was not run on this machine. It says what was measured, with the run. It is written by the people who wrote the
code and is not an independent review.

State: steps E3 to E6, rebased onto commit `bdcef2a` of `main` (14 December 2026), which holds since `7e700a0` table-aware
chunking (#141), the optional reranker (#143) and Arabic keyword search (#140). It was first written at S9, the end of
phase 1, and every number in it was measured again for this step.

## What "as before" is measured against

The starting commit, `57eaa2b`, had 922 engine tests, all passing (the run described in
`01-architecture-assessment.md`). The Studio's work has added tests and has taken none away: no test file that
existed was removed, and no test in one was deleted. The engine suite as it stands, by the area each test file
belongs to:

| Area | Test files (`engine/tests/test_….py`) | Tests | Passed |
|---|---|---|---|
| Questions over the books: the assistant, its tools and the checks on what it answers | `assistant_knows_its_tools`, `assistant_reads_statements`, `assistant_reads_the_ledger_lines`, `ai_financial_assurance`, `ai_security`, `citations`, `figure_provenance`, `prompt_surfaces`, `tool_routing`, `response_lifecycle`, `scheduled_question`, `language`, `agent_resources`, `tokens`, `tokens_from_compatible_servers`, `provider_test`, `oci_provider`, `vision_invoice_extraction`, `vision_model_input`, `more` | 178 | 178 |
| Reconciliation, the close and statements | `assistant_reconciles_and_stops`, `close`, `statement_corpus`, `statement_date_order`, `check_invoice` | 53 | 53 |
| Analysis: statements, KPIs, forecasts, cost centres, anomalies, the overview | `finance`, `finance_edge_cases`, `financial_analysis`, `financial_regression`, `kpi_units`, `cash_runway`, `weekly_cash_forecast`, `overview`, `anomalies_entered_or_paid_twice`, `cost_centres`, `pricing`, `year_in_review`, `chart_corpus`, `data`, `demo_company`, `customer_contacts` | 207 | 207 |
| Scoring and measured probability (`desk_engine/decide`) | `calibration` | 14 | 14 |
| Integrations: accounting systems, Google, mail, chat apps, MCP, hooks, the embedded gateway | `connectors`, `daftra`, `odoo_books`, `odoo_open`, `mail`, `channels`, `mcp`, `webhooks`, `embedded_approvals`, `embedded_auth`, `embedded_financial`, `embedded_metering`, `embedded_protocol`, `embedded_tenant` | 109 | 109 |
| Sign-in and sessions | `accounts`, `team_server`, `session_inactivity`, `session_policy`, `client_address_and_sign_in_limits`, `site_auth` | 62 | 62 |
| Workspaces, isolation, files and storage | `isolation`, `tenant_isolation`, `backup`, `storage`, `storage_one_way_in`, `user_files`, `files`, `file_folders`, `built_files_folders_and_sources` | 77 | 77 |
| Permissions, approvals, the audit log and the security boundaries | `rbac`, `approvals_and_audit`, `guard_audit`, `security_boundaries`, `adversarial`, `audit_regressions`, `skill_authorization`, `production_readiness`, `conversations` | 131 | 131 |
| Workflows and the scheduler | `workflows`, `workflow_blocks`, `workflow_more`, `workflow_cut_short`, `cron_clock_changes`, `loop_reads` | 50 | 50 |
| Documents, search, memory and skills | `knowledge`, `knowledge_cache`, `search`, `memory`, `arabic_keyword_search`, `reranker` | 63 | 63 |
| The desktop app's engine and the served interface | `api_desktop`, `ui_cache` | 14 | 14 |
| Running a server: health, metrics, shutdown | `health`, `observability`, `shutdown_race` | 30 | 30 |
| Agent Studio | `agent_studio_abilities`, `agent_studio_approvals`, `agent_studio_catalog`, `agent_studio_flow`, `agent_studio_governance`, `agent_studio_interface`, `agent_studio_isolation`, `agent_studio_memory`, `agent_studio_performance`, `agent_studio_policy`, `agent_studio_portable`, `agent_studio_propose`, `agent_studio_record`, `agent_studio_sdk`, `embedded_studio`, `agent_studio_saved`, `agent_studio_security`, `agent_studio_teams`, `agent_studio_templates`, `agent_studio_test_run`, `agent_studio_timetable` | 428 | 428 |
| **All** | | **1,416** | **1,416** |

988 of these are outside the Studio's own twenty-one files and 428 are in them. On `7e700a0` the first number was 953:
#141, #143 and #140 added 35 tests between them, all outside the Studio's files. `test_embedded_studio.py` is
counted with the Studio: it is the Studio's API on the gateway. E6 added one test to it. At E4 the two numbers were
953 and 419: E5 added 8 tests, in that new file, and none outside the Studio's files. At E3 they were 953 and 414: the developer SDK added
5 tests, in a new file, `test_agent_studio_sdk.py`. (At E2 they were 953 and 394; governance added 20, 19 in `test_agent_studio_governance.py` and one in
`test_agent_studio_interface.py`.) The 953 are the 922 of the starting commit
and 31 added since to the areas above by the corrections and the changes listed below. None failed, none was
skipped, and none is marked as expected to fail.

## Tests that existed before and were changed

Twelve files of tests and checks that were in the starting commit differ from it. Eight lines in them were changed:
one in each of the first four below, and four lines of what the fifth says of itself and prints. Everything else
is added.

| File | What changed | Why |
|---|---|---|
| `engine/tests/test_backup.py` | The schema number a backup reports: 26 became 36 | The Studio added migrations 27 to 32, 35 and 36; 33 and 34 are the reranker's and Arabic search's |
| `engine/tests/test_tenant_isolation.py` | `version` and `slot` were added to the path parameters that are not a resource of their own, and three families of routes were registered (`agents/{aid}`, a run of an agent, `agent-approvals/{approval}`) | The sweep refuses a route it does not know; every Studio route had to be put in it. A working copy's `slot` is found by the workspace and the person of the session as well, and `test_agent_studio_flow.py` asks for it as somebody else |
| `e2e/ui_smoke.py` | The number of entries in the navigation rail: 19 + 2 became 20 + 2. Added at T7: in a new conversation the assistant is asked what was said before, searches the workspace and repeats a table out of the earlier conversation, and the page lists its figures as found only in an earlier conversation | The rail has one more entry, Agent Studio. The added step is for the correction to the check of figures (below); it found that a snippet of several lines was only half taken as said |
| `engine/tests/test_ui_cache.py` | Two names were added to the files that may be kept for a year: a part of the app that is loaded later and the code the parts share. Added: a file under `assets/` that the build does not have is answered as not found, in plain text, and is not kept | The interface is built in more than one file since the flow (below) |
| `e2e/bundle_cache.py` | Added: every file the app's own files ask for by name was built, carries its content hash and is served as unchanging, and the page preloads what the app's first file imports. The sentences it ends with say so | The same |
| `engine/tests/test_data.py` | Added: a quote written twice inside a CSV field is one quote and does not move the row's columns; a query that asks for nothing is refused | Two defects found while building the Studio, each corrected with its test (below) |
| `engine/tests/test_knowledge.py` | Added: the same quote, when the first such field comes late in a file | The same defect, in the reader of documents |
| `engine/tests/test_workflows.py` | Added: a schedule with no zone of its own follows the workspace when its time zone is changed | A defect found while building the timetable |
| `engine/tests/test_approvals_and_audit.py` | Added: a message to a colleague links to its conversation only when the colleague can open it | A defect found in the security pass |
| `engine/tests/test_figure_provenance.py` | Added: four tests. What was said in an earlier conversation is not evidence of a figure; an answer of the workspace search is taken apart by what its lines are; a figure an earlier answer made up is not found by searching for it; each thing a search finds is one line whatever it held | A defect found in the security pass of phase 2 (below) |
| `engine/tests/test_adversarial.py` | Added: a request body that is malformed, is not UTF-8 or is nested a hundred thousand deep is refused as the caller's mistake (422) on a route for anybody and on a route for members, and the server answers afterwards | A defect found while building export and import (below) |
| `engine/tests/test_search.py` | Added to one test: the workspace's automatic review of the files it builds is switched off before the test builds one. Nothing it asserts was changed | The test builds a file for the search to find, and that starts a review by the model in the background. When the review asked the model before the search did, it took the answer scripted for the search, and the test failed. Seen twice in runs of the whole suite here (below, "The runs"); the engine was not at fault and is not changed |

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
| A request whose body is not UTF-8, or is nested deeper than it can be read, is refused as any body that is not JSON is (422). It used to end in a server error, on every route that takes a body, for a caller who is signed in or not | `test_adversarial.py`: `test_a_body_that_is_not_json_is_refused_whatever_is_wrong_with_it` |
| Under an answer of the assistant, a figure found only in what a search of earlier conversations returned is listed as *found only in an earlier conversation, where somebody said it; not read from the books here*. It used to count as read, so a figure an earlier answer had made up was not listed when a later answer found it by searching. A figure found in a saved memory by searching counts as from memory. Each thing the `search_workspace` tool finds is one line of its answer; a snippet that ran over several lines is joined into one | `test_figure_provenance.py`; `e2e/ui_smoke.py` |
| An approval **an agent** asked for shows its content to the agent's owner and to admins only. Approvals of conversations and of workflows are as they were, decided by any editor | `test_agent_studio_approvals.py`; the product's own `test_approvals_and_audit.py` is unchanged in what it asserts |
| The interface is built as three files of script where it was one: the app, the code the app shares with its parts, and the flow view of Agent Studio, which a browser fetches when that view is first opened. The page names the first two, and every file still carries its content hash | `e2e/bundle_cache.py` |
| A request for a file under `/assets/` that the build does not have is answered 404 in plain text and is not kept by the browser. It used to be answered with the app's page, like any address of the app. Every other address is as it was | `test_ui_cache.py`: `test_a_file_of_the_build_that_is_gone_is_not_answered_with_the_app` |

Two pages the Studio did not add were changed for it, and not because of a defect. The Dashboards page, for a
dashboard that has widgets, and the Cost centres page, for a cost centre that is not closed, show an editor one
more button, **Turn into an agent**, which opens Agent Studio's builder on a draft
(`12-user-guide.md`, "Starting from something saved here"). It is not shown in a window narrower than 640 px,
where the heading of a page does not wrap, so that the page is no wider than it was. Nothing else on either page
changed: `e2e/agent_studio.py` (`from_something_saved`) presses the button and measures the page on a phone with
and without it, and `e2e/ui_smoke.py`, which visits both pages, is unchanged and passes.

What an agent is told from memory (T5) changed two things that were there before the Studio, neither because of
a defect and neither in what they do. In `desk_engine/memory.py`, the rule by which the memories for a conversation
are chosen (the pinned ones, then the best matches) was taken out of `Memory.relevant` into a function of its own,
`pick`, so that a run of an agent chooses by the same rule; what a conversation is told is what it was, and the
memory's own tests (`test_memory.py`) are unchanged and pass. And the Memory page has one more sentence under its
heading, which says that an agent of Agent Studio is told workspace memory too and never a memory saved as "Only
me". `e2e/ui_smoke.py`, which visits the page, is unchanged and passes. What did change in behaviour is the
Studio's own, of code that no release has carried: a run of an agent is no longer told its owner's personal
memories (`04-security-threat-model.md`, row 4).

The pass at the end of phase 2 (T7) changed one thing that was there before the Studio, told in the table above:
what the check of figures makes of a search of conversations, with the line the chat shows for it. The other
change of that pass is to the same tool, `search_workspace`, and only where an agent of the Studio calls it: in an
agent's run it searches no conversation and of memory what the agent's version lets a run be told. Called by a
person's own conversation, by a workflow or through MCP it searches what it searched
(`test_agent_studio_isolation.py`: `test_a_persons_own_search_is_what_it_was`; the product's own
`test_isolation.py`, `test_ai_financial_assurance.py`, `test_mcp.py` and `test_search.py` are unchanged and pass).

Governance (E3) changed no page and no code that was there before the Studio. Its stop is asked at points the
Studio already had in the workflow engine and the assistant (`Studio.stop_cause`, `Studio.run_header`, and the
Studio's checks before a decision and before a claim), and it adds migration 35 and one setting,
`DESK_AGENTS_STOPPED`, which is off unless set. A plain workflow and the assistant run as they did.

The developer SDK (E4) changed no page and nothing the engine runs. It adds one function to `portable.py`,
`json_schema()`, which only the suite calls, and a package of data under `sdk/agent-studio` that nothing of the
engine opens (`test_agent_studio_sdk.py`: `test_nothing_in_the_package_is_run_by_the_desk_or_names_a_real_company`).

Agent Studio over the gateway (E5) changed no route of the gateway that was there and no page. It adds routes under
`/api/embedded/v1/studio`, two capabilities, migration 36 (a column that is empty for every integration that
exists), a method of the gateway's authentication that returns what it already checked, and in the Studio's
service a test started by an integration, with its report and its stop read by the one who started it. A person's
own test, report and stop go through the same code as before: the authorisation that was in `test` was kept there
unchanged and the rest of it moved into `_test`, and stopping a test and reading its report ask it unless the
caller is the one who started the test. The six suites of the gateway and the Studio's test suite pass as they did.

The catalog (E2) changed no page and no code that was there before the Studio. It adds two routes that read the
Desk's own files, a page, and ten files of data to what a build carries (`engine/pyproject.toml` and
`engine/packaging/build_engine.py` name the folder).

An agent as a file (E1) changed one thing that was there before the Studio, told in the table above: how a body
that is not JSON is refused. Everything else of that step is the Studio's own: two routes, a part of an agent's
page and a part of the page where a new agent begins.

How an agent has done (T6) changed no page and no code that was there before the Studio. It adds one route,
which reads the rows of runs, approvals, conversations and token rates and writes none, and one part to an agent's
own page. The Usage page, where an admin enters the rates, and `desk_engine/pricing.py`, which works a cost out
from them, are as they were; `test_pricing.py` is unchanged and passes.

A policy turned into rules (T4) changed no page and no code that was there before the Studio. It reads the text
of a document from the knowledge base's own table (`doc_chunks`) and changes nothing there; the Documents page,
the search and the assistant's reading of documents are as they were, and their tests (`test_knowledge.py`,
`test_knowledge_cache.py`, `test_search.py`) are unchanged and pass.

Nothing else of the existing product was changed on purpose. The workflow engine gained calls into the Studio at
the points where a run of an agent differs from a workflow's run (its abilities, its owner, its approvals, its
delivery); each of those is behind `run.get("agent_id")`, and a workflow's run takes none of them. Teams added one
kind of step to the engine, `team`, which a workflow a person writes is refused and which a run that is not a
team's does not carry out (`test_agent_studio_teams.py`: `test_a_workflow_cannot_hold_a_plan`), and one more
question to the scheduler's round, asked from the read pool like the others (`test_loop_reads.py` is unchanged and
passes). The flow added no kind of step to the engine: a step of a plan that the Desk does by itself is a run with
one `tool` step or one `notify` step, which the engine had. One thing was changed where a run starts
(`Workflows.start`): the stored trigger of a run that is a step of a team's plan keeps where the run came from and
nothing else, whatever it was started with (`test_agent_studio_flow.py`:
`test_a_step_the_desk_does_by_itself_calls_what_its_plan_names_and_nothing_else`). That branch is behind
`team_run_id`, which no workflow's run has.

## In a browser

The checks of the existing product that CI runs, run here against the built interface and a real engine:

| Check | What it does | Here |
|---|---|---|
| `e2e/multi_tenant.py` | Two organisations on one real server process, over HTTP: every scenario with its status, its audit entry and a fingerprint of both workspaces' tables | 41 of 41 checks passed |
| `e2e/ui_smoke.py` | The interface in Chromium against an engine in desktop mode and a fake model: the rail, a question over the books, a workbook, the pages | passed |
| `e2e/bundle_cache.py` | A change to the interface reaches a browser that had already loaded it, and every part of the app that is loaded later was built | passed: 3 assets referenced, each named by its content and served as unchanging, and 1 file loaded later, built and named by its content |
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
  interface, in `e2e/ui_smoke.py`, `e2e/agent_studio.py`, `e2e/bundle_cache.py` and `e2e/installable.py`. The
  package and the server image each take the whole of `ui/dist`, so the files the build now writes go with it;
  that was read in `desktop/electron-builder.yml` and `server/Dockerfile`, and neither was built here.
- **The embedded agent's SDK's tests** (`sdk/embedded-agent`). No file of it was changed. The Agent Studio's SDK
  (`sdk/agent-studio`) has no dependency and its tests were run here (below).
- **The server image**: its build for two platforms and its tests. The engine was run in server mode from source,
  in `e2e/multi_tenant.py`, `e2e/session_browser.py` and `e2e/agent_studio_members.py`.
- **The engine suite on Python 3.12 with the pinned versions.** Here it ran on Python 3.13.18 with older library
  versions.

## The runs

Every number in this file is from these runs and from no other, all on one machine (Python 3.13.18 with library
versions older than the pins; Node for the interface; headless Chromium through Playwright), of 14 December 2026,
on `main` at `bdcef2a` with the changes of E3, E4, E5 and E6 on top, except the build of the interface, which is
E3's. CI has not run on this branch.

- `python -m pytest tests -q --junitxml=…` in `engine/`: 1,416 tests passed and 482 subtests, in 465 s. The table
  by area is counted from that file's test cases.
- `python -m unittest discover -s tests -t .` in `engine/`, which is how CI runs the same tests: 1,416 tests, none
  failed, in 468 s. The two are both run since T1, because a test that asserted something the engine does a moment
  later passed under the first and failed under the second.
- `ruff check --select S --ignore S101,S110,S314,S603,S608 desk_engine`, and `ruff check --select F` over `engine`,
  `e2e` and `fixtures`: clean.
- In `sdk/agent-studio`: `npm test`, 6 passed. No file of `sdk/embedded-agent` was changed, and its tests were not
  run here.
- In `ui/`: translations 3,153 of 3,153 in each of three languages and `npm test` 61 passed, run again on `bdcef2a`; no
  file of the interface changed after E3, on either side, so the build was not made again, and these are E3's: the build: three files
  of script, `app-….js` 782,414 bytes (210,670 with `gzip -9`), the shared `chunk-….js` 1,341,897 (323,375) and
  `Flow-….js` 6,123 (2,449), and `app-….css` 61,213 (11,829). A browser fetches the first two and the stylesheet
  when the app opens, which is 2,124,311 bytes of script where E2 had 2,072,147; the third is fetched when the
  flow view is first opened. What each step added is in `20-implementation-progress.md`.
- The eleven checks of the table above, one after another, each with exit code 0: `multi_tenant` (41 of 41),
  `ui_smoke`, `agent_studio`, `agent_studio_members`, `bundle_cache`, `installable`, `install_sh` (21 of 21),
  `figures_fit`, `site_check`, `site_serving`, `session_browser` (22 passed, 0 failed, 4 not verified). On `bdcef2a`, and for E6, E5 and E4, all
  eleven passed in the sequence, the first time. For E3 ten
  passed in the sequence and `agent_studio` failed at its first journey, which read the agent's page's list of
  facts where the page now has two; the new list was given a class of its own, and `agent_studio` and
  `agent_studio_members` were run again and passed. (For E2 they
  were run once, with nothing beside them, and passed. Before that sequence the engine suite had been run by
  itself once, and one test of E1 failed: it lists the parts a file may hold at its top, and the catalog added two
  (`about`, `translations`); the list was extended. (For E1 the sequence passed the first time; before it, one
  test of S1 that lists every action a member may take on an agent had failed, and taking an agent out as a file
  was added to its list. For T7 the sequence passed the first time; before it `ui_smoke` had failed once at the
  step that pass added to it, which is how a fault in the change was found. For T6 the sequence passed the first
  time; before it, the engine suite had one failure, `test_search.py`,
  `test_everything_search_and_cited_answer`, a test that shared the model's scripted answer with a review the
  Desk starts in the background, and it was corrected. For T5 the final sequence was run twice: the first time
  beside another job that kept the machine's two processors busy, when that test and the Studio's journey
  `from_something_saved` failed; the second time, with nothing beside it, everything passed. For T4 they passed
  the first time. For T3 it took three times, for two reasons that were not the engine's: a journey of the
  timetable that counted hours back from the clock in the last seconds of an hour, which now waits for the hour
  to turn, and a journey written below the line that starts the script. What each failure was is told in
  `20-implementation-progress.md`.))
- `python fixtures/validate.py`: 6 of 6 fixtures read as expected.
