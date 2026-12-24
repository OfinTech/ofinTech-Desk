# Agent Studio: is it ready, and for what

**What this file is.** The state of Agent Studio against what a release needs, at E6 (13 December 2026), and one
recommendation. It is written by the people who wrote the code; it is a self-review, not an independent audit, and
it claims no certification and no compliance with any standard.

## The recommendation

**Ready for internal testing.** Not yet for a controlled beta, until the gates marked *open* below that a beta
needs are closed: CI green on the head of every step's branch, and the migrations carried to the private repository.
Not for production review: the Studio has not been used by anyone outside the project, its three translations have
not been read by native speakers, and no load test was run.

## The gates

| Gate | State | Evidence |
|---|---|---|
| Every step of the plan built | 23 of 23 (S0 to S9, T1 to T7, E1 to E6) | `20-implementation-progress.md` |
| The 28 lines of the security plan carried by a test that fails without the control | 28 of 28 | `15-security-test-report.md` |
| Critical or high findings open | None. Every finding of the security passes and of the final review is closed or written as a limit | `15-security-test-report.md` |
| The engine's suite, as CI runs it, on the final code | passed locally, 1,416 tests, on `main` at `bdcef2a` with E3 to E6 on top, 14 December 2026, one machine, Python 3.13.18 | `20-implementation-progress.md`, the run after the rebase |
| The eleven browser and server checks | passed locally, the first time, in E5's and E6's runs | the same |
| CI on the head of each branch | **open** for E3, E4, E5 and E6: their branches were not pushed. S0 to E2 were merged with CI green on their heads | GitHub Actions |
| Financial integrity | figures checked against what abilities answered; no posting or payment ability exists | `06-financial-integrity.md`, `15` |
| Authorisation, approvals and isolation | carried by tests at the backend, for each kind of member and across workspaces | `05`, `15`, `test_agent_studio_isolation.py` |
| Migrations 27 to 32, 35 and 36 | in this repository; **open**: to be carried to the private repository before it ships a build with them | `14-deployment.md` |
| Arabic, Spanish and French | every string present (`npm run i18n:check`, 0 missing at E3); **open**: not read by native speakers | `17-ux-validation-report.md` |
| Performance | measured on one machine with a scripted model; no load test | `16-performance-report.md` |
| Limits as settings | the Studio's bounds are settings with their old values as defaults; the harness's steps and the page sizes stay constants | `14-deployment.md`, `16-performance-report.md` |
| The type check with React's own types, the secret scan, the dependency audits, the desktop builds, the server image | run by CI only; not run locally for E3 to E6 | `18-regression-test-report.md` |
| Documents 01 to 20 and the README's section | written; each says what the code does | this folder, `README.md` |

## What the owner must do before a beta

1. Push the branches of E3, E4, E5 and E6 and open their pull requests, one after another, and see CI green on each
   head.
2. Carry the Studio's migrations 31, 32, 35 and 36, with 33 and 34 of the reranker and Arabic search, to the private
   repository, in this order.
3. Have a native speaker read the Arabic, and decide whether Spanish and French ship before they are read.
4. Decide whether the bounds in `16-performance-report.md` that are still constants stay so.

## Known limits

Every model in the tests is a script; no real provider was asked. No stop for one agent other than pausing it. No
limits on calls, tokens or time for an agent that runs alone, beyond those of a run. Runs are kept as long as the
workspace. A file or a catalog entry is not signed. A partner's tests count against its integration's runs, but
their tokens are counted with the workspace's usage. The screenshots and journeys are of invented companies.
