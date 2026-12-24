# Agent Studio: performance and reliability

**What this file is.** What was measured of Agent Studio, on what, and what was not. Every number names the run that
produced it. No number of people using it at once is claimed: no load test was run that could be repeated.

## The machine and the runs

One machine, headless Chromium through Playwright, Python 3.13.18 with library versions older than the pins, the
engine run from source with a scripted model (it answers at once, so no time here includes a model's). The browser
timings are from the eleven checks run one after another for E5 on 13 December 2026
(`20-implementation-progress.md`, "E5, local run"); the interface's sizes from the build of E3 the same day, since
no file of the interface changed after it.

## In a browser

| What | Time | Check |
|---|---|---|
| Opening the section for the first time, to its first words | 79 ms | `e2e/agent_studio.py` |
| Opening the list with one agent | 71 ms | `e2e/agent_studio.py` |
| Saving an agent and switching it on, to its page | 134 ms | `e2e/agent_studio.py` |
| The flow view, from the click to its first block (its file is fetched then) | 63 ms | `e2e/agent_studio.py` |
| A test on the sample company, from starting it to its report | 2,346 ms | `e2e/agent_studio.py` |
| From "Run now" to being told what is missing | 75 ms | `e2e/agent_studio_members.py` |
| From a role taken away to the run stopped, as the admin's page is told | 17 ms | `e2e/agent_studio_members.py` |
| From the admin's stop to the page saying so | 87 ms | `e2e/agent_studio_members.py` |

Each is one measurement in one run, not a median, and another run gives other numbers: E4's run had 74 ms for the
list and 2,359 ms for the test, and E3's had 88 ms for the stop.

## The interface's size

The build of E3: `app-….js` 782,414 bytes (210,670 with `gzip -9`), the shared `chunk-….js` 1,341,897 (323,375),
`Flow-….js` 6,123 (2,449) and `app-….css` 61,213 (11,829). A browser fetches 2,124,311 bytes of script when the app
opens. The flow editor is its own file and is fetched only when the flow view is first opened, so it is not on the
first screen. What each step added is in `20-implementation-progress.md`, under each step's size.

## The engine's suite

1,380 tests in 437 s as CI runs them, and in 397 s under pytest (E5's run). This is the time of the suite on one
machine, not of the product.

## What is bounded, and where

| Bound | Value | Where | A setting? |
|---|---|---|---|
| Runs of one agent at a time | 1 | `studio/service.py`, the unique slot of `workflow_runs` (migration 29) | No |
| Tests under way on a Desk | 4 | `studio/service.py` | Yes: `DESK_STUDIO_TESTS_AT_ONCE` |
| Tests kept for an agent | 20 | `studio/service.py` | Yes: `DESK_STUDIO_TESTS_KEPT` |
| Steps of a team under way at once | 3 | `studio/teams.py` | Yes: `DESK_STUDIO_TEAM_STEPS_AT_ONCE` |
| A run's time | a day; a test's, an hour | `studio/schedule.py` | Yes: `DESK_STUDIO_RUN_SECONDS`, `DESK_STUDIO_TEST_SECONDS` |
| Tries after a failure | 3, after 5 and 30 minutes | `studio/schedule.py` | The waits: `DESK_STUDIO_RETRY_AFTER`. The number of tries, no |
| Calls of a model in a turn | the harness's `MAX_STEPS` | `agent/harness.py` | No |
| A page of runs, of history, of the feed | paged; history at most 100 a page | `studio/service.py`, `studio/activity.py` | No |
| An integration's tests from outside | its runs a minute and a day | `embedded/studio.py`, the integration's limits | Yes, per integration |
| Every agent of a server | stopped | `DESK_AGENTS_STOPPED` | Yes |

The plan asks that limits be settings. The Studio's own bounds are: each has the value above unless the operator
sets another, inside a range (`14-deployment.md`, "What an operator can set"). The others are constants in the
code, chosen and tested at their values.

## An interrupted run

A run cut by a restart is tried again where nothing would be done twice, and a test's copy is thrown away when the
engine starts (`test_agent_studio_timetable.py`, `test_agent_studio_test_run.py`). What the operator's stop finds
under way when the server comes up is ended (`test_the_operators_stop_reaches_what_was_under_way_when_the_server_came_up`).

## Not measured

Many people at once; many agents on one timetable minute; a large workspace's runs, history and feed over months;
the time of real model providers; memory used by the engine during tests; database query times one by one; the
desktop app and the server image. None of these is claimed.
