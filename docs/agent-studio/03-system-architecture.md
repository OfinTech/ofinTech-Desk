# Agent Studio: how it is built

**What this file is.** The architecture of Agent Studio as the code stands at E6 (13 December 2026). The reasons for
each choice are in [`20-implementation-progress.md`](20-implementation-progress.md), under *Decided*; what the
repository had before the Studio is in [`01-architecture-assessment.md`](01-architecture-assessment.md).

## The one idea

An agent is a **record** that compiles to a **workflow the Desk already runs**. The Studio adds no second engine,
no second scheduler, no second approval system and no second gateway. What it adds is what decides, before and
during a run, what an agent may do, and what a person reads afterwards.

```mermaid
flowchart LR
  person[A member, in the interface] -->|routes/studio.py, 54 routes| service[studio/service.py]
  partner[A partner's server] -->|embedded/studio.py, key, read and test only| service
  service --> config[config.py: typed, versioned configuration]
  service --> governance[governance.py: stops, second person]
  service --> compile[compile.py: a version to a workflow]
  compile --> engine[workflows/engine.py: the Desk's workflow engine]
  engine --> harness[agent/harness.py: the assistant, with the run's scope]
  harness --> abilities[abilities.py: registry tools, by name]
  harness --> figures[figures.py: the check of a result's figures]
  engine --> review[review.py: approvals and readings]
  engine --> schedule[schedule.py: timetable, retries, ends]
  service --> trial[trial.py and sandbox.py: tests on a copy]
```

## The parts

| Part | Files | What it does |
|---|---|---|
| The record | `studio/config.py`, `studio/service.py`, tables `agents`, `agent_versions` (migration 27) | A configuration typed by pydantic, kept as a new version on every save and never changed afterwards. States, who may do what, the problems that stand between a version and being switched on |
| Compiling | `studio/compile.py`, `studio/scope.py` | A version becomes the steps of a workflow: the work, a reading where asked, the delivery. The run carries its own copy of its steps and a scope that names its abilities; the harness offers nothing outside it |
| Abilities | `studio/abilities.py` | The registry's tools by name, sorted by what they do (read, calculate, create, change, send, reach outside). An admin switches one off for every agent; a person's role and the workspace's sealing decide the rest |
| Running | `workflows/engine.py` (reused), `studio/schedule.py` | Runs by hand, on a timetable and as tries; one run of an agent at a time; ends by time, by a person, by a stop, by an owner who can no longer act |
| A person first | `studio/review.py`, `approvals` (reused), `agent_approvals` (migration 30) | What an agent asks to do, and a result to read before others hear it, wait for a person; an approval is bound to what was asked and to who may decide |
| Figures | `studio/figures.py`, `agent/figures.py` | Every figure of a result is looked for in what the abilities answered; one that is found nowhere is marked and holds the result for a reading |
| Tests | `studio/trial.py`, `studio/sandbox.py`, `studio/sample.py` | A test runs the same steps on a copy of the sample company or of the workspace's own data up to a day; abilities that send, create or reach outside stand in for themselves; the copy is thrown away |
| Teams and flows | `studio/teams.py`, `studio/sources.py`, `studio/working.py` | A plan of one's own agents and of steps the Desk does by itself, with conditions decided by code |
| Drafts | `studio/propose.py`, `templates.py`, `catalog.py`, `saved.py`, `policy.py`, `portable.py` | Every way to start: a sentence, a template, a catalog entry, something saved, a policy, a file. Each gives a draft and saves nothing |
| Memory | `studio/memory.py`, `studio/learning.py` | What a run is told from the workspace's approved memory, as its version says; nothing is learned from runs |
| How it has done | `studio/performance.py` | Counts from the runs the Desk keeps, never asked of a model |
| How long runs are kept | `studio/retention.py`, `agent_governance.run_days` and `workflow_runs.kept_at` (migration 39) | Which runs are older than the workspace keeps them, and deleting them with everything they kept |
| Governance | `studio/governance.py`, `agent_governance` (migration 35) | The workspace's stop, the operator's stop (`DESK_AGENTS_STOPPED`), the second person, what an agent may do now, its history |
| Activity | `studio/activity.py` | The workspace's feed, with no word of a run or an approval |
| From outside | `embedded/studio.py`, `embedded_integrations.studio_agents` (migration 36) | A partner's server reads the agents an admin named and tests them on the sample company, with its integration key, as a viewer |
| The interface | `ui/src/pages/Studio.tsx`, `ui/src/pages/studio/` (11 files), `ui/src/lib/studio.ts`, `ui/src/i18n/` | The list, the builder, an agent's page, tests, approvals, the catalog, teams and flows, activity, the rules page; four languages |
| For developers | `sdk/agent-studio/` | The file format as data: schema, constants, checker, types, examples, fixtures |

The engine's Studio is 9,484 lines of Python in `engine/desk_engine/studio/`, and the interface's 5,683 lines in
`ui/src/pages/studio/` and `ui/src/lib/studio.ts` (counted with `wc -l` on the E6 branch).

## Where the decisions are made

Every decision that limits an agent is made in the backend, at the moment it matters, and again where a moment
later could differ:

- **when a version is switched on**: its problems for its owner, the second person where the rule is on;
- **when a run starts**: the stops, the owner's right to act, the abilities the owner may use now;
- **before each step and each turn**: the stops, the owner, the run's own scope;
- **before a decision and before anything leaves**: the stops, the approval's binding, the figures' check.

The interface shows what the backend answers and decides nothing.

## Data

Eight migrations, 27 to 32, 35 and 36, each listed in [`14-deployment.md`](14-deployment.md). No table of the Desk that existed
before the Studio lost or changed a column: the Studio added columns to `workflows` (28), `workflow_runs` (28, 29,
31) and `embedded_integrations` (36), and tables of its own, to which it later added columns (`agents` in 28,
`agent_versions` in 35).
