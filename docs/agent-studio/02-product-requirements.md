# Agent Studio: what it is for, and what it does

**What this file is.** The requirements of Agent Studio, written down as the product meets them at E6 (13 December
2026). Each requirement names where it is described and the tests that hold it. What is not built is said so, in
its own section. [`20-implementation-progress.md`](20-implementation-progress.md) has every step and its runs.

## Who it is for

- **An accountant with no technical experience**, who repeats the same finance work every week or month and wants
  the assistant to do it on its own, the same way each time, and to say what it found.
- **The finance lead or CFO**, who decides what agents may do in the workspace, reads what they did, and stops all
  of them when needed.
- **A firm with many clients**, one workspace for each, where nothing of one client reaches another.
- **A developer or a partner**, who writes agent files and catalog entries, or reads a workspace's agents from
  another application.

## What a person can do

| Requirement | As built | Where it is described | Held by |
|---|---|---|---|
| Describe a job without code | A builder in five steps (the job, what it may use, how it works, when, who hears), or one sentence that proposes a draft, or a template, a catalog entry, something saved, a policy, or a file | `12-user-guide.md`, `07-agent-configuration-schema.md` | `test_agent_studio_record.py`, `…propose.py`, `…templates.py`, `…catalog.py`, `…saved.py`, `…policy.py`, `…portable.py` |
| Know what an agent may do before it runs | Abilities are named one by one; what creates, changes, sends or reads from outside is never ticked for a person; the agent's page says what it may do now | `05-permissions-and-governance.md` | `test_agent_studio_abilities.py`, `…governance.py` |
| Try it without consequences | A test on the sample company or on a copy of the workspace's own data up to a day: nothing is sent, created or changed, and the report says what was read and what would have been done | `12-user-guide.md`, "Testing an agent" | `test_agent_studio_test_run.py` |
| Run it on a timetable or by hand | One run at a time; a time missed runs once or is left out as the timetable says; retries only where nothing would be done twice | `08-workflow-engine.md` | `test_agent_studio_timetable.py` |
| Decide before anything leaves | What an agent asks to do waits for a person; a result can be read before others hear it; an approval binds to what was approved and expires | `05-permissions-and-governance.md` | `test_agent_studio_approvals.py` |
| Trust the figures | A figure no ability or source answered is marked, and a result that holds one is read by a person before it reaches anybody else | `06-financial-integrity.md` | `test_agent_studio_security.py`, `test_figure_provenance.py` |
| Put agents together | A team of one's own agents, with a plan of steps, conditions, readings by a person and steps the Desk does by itself | `08-workflow-engine.md`, "A team" | `test_agent_studio_teams.py`, `…flow.py` |
| See how an agent has done | Counts of runs, decisions and calls for 7, 30 or 90 days; never shown as accuracy | `08-workflow-engine.md`, "How an agent has done" | `test_agent_studio_performance.py` |
| Govern all agents at once | An admin stops every agent of the workspace; the operator stops every agent of the server; a second person reviews a version before it is switched on | `05-permissions-and-governance.md`, "Governance" | `test_agent_studio_governance.py` |
| Take an agent elsewhere | An agent as a file of data, brought into another Desk as a draft | `07-agent-configuration-schema.md`, "An agent as a file" | `test_agent_studio_portable.py` |
| Write agents as a developer | The file format as a JSON Schema, constants, a checker, examples and fixtures | `10-developer-sdk.md` | `test_agent_studio_sdk.py`, `npm test` in `sdk/agent-studio` |
| Read agents from another application | A partner's server reads the agents an admin named and tests them on the sample company; it never runs one | `docs/embedded/STUDIO-API.md` | `test_embedded_studio.py` |
| Use it in four languages | English, Arabic (right to left), Spanish and French, with every string checked present | `12-user-guide.md`, `13-user-guide.ar.md` | `npm run i18n:check`, `ui/test/studio.test.mjs` |

## What an agent can never do

These are checked in the backend, by tests that fail without the control, and are listed with their tests in
[`15-security-test-report.md`](15-security-test-report.md): read another workspace's data; reach an account it was
not given; change its own permissions; change a posted entry; start a payment; get round an approval, reuse an
expired one or change who receives what was approved; let a test run send, change live data or change memory; run
code from an imported template; take an ability from a document; let an invoice's description override a policy;
continue for an owner who was disabled or lost the right; inherit another agent's permissions; make a path through
a team that its owner could not; run without end; repeat an approved action on a retry; run while stopped; be given
a forbidden ability by its configuration; pass off a figure a model produced as checked; point evidence at a record
the reader may not see; and let an API consumer go from reading to running.

## Not built

A payment or a posting by an agent (there is no such ability); a stop for one agent other than pausing it; limits on
calls, tokens or time for an agent that runs alone; a signed template, a catalog fetched from outside, or a
workspace's own catalog; a run, a save or an approval from outside the Desk; a test on the workspace's own data
from outside; a review of the Arabic, Spanish and French by native speakers. Each is said where it would be, in the
document of its part.
