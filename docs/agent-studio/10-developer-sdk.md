# Agent Studio: the developer SDK

**What this file is.** What a developer can build against in Agent Studio, as the code stands at step E4: which
interfaces are written down and versioned, which are code of the engine that is changed by pull request, and what
is trusted. The package is `sdk/agent-studio/` (`@ofintech/agent-studio-sdk`); its tests run in CI with the
engine's own (`engine/tests/test_agent_studio_sdk.py`, and `npm test` in the package).

## The one interface that is data: an agent's file

An agent's file (`07-agent-configuration-schema.md`, "An agent as a file") is the format a person or a tool writes
and the Desk reads: a template from elsewhere, an entry of the catalog (`11-template-contribution-guide.md`), or an
agent taken out of another Desk. It is JSON, it holds words and names, and nothing in it is run.

| What the package has | Where | Held to the engine by |
|---|---|---|
| The format as a JSON Schema, generated from the engine's own models | `sdk/agent-studio/schemas/v1/agent-file.schema.json` | `test_the_schema_is_the_engines_own` (it is generated again and compared) |
| The format's constants: its name, versions, parts, categories, languages, limits and reasons for refusal | `sdk/agent-studio/src/index.js` | `test_the_packages_constants_are_the_engines` |
| A checker of a file's shape, with no dependency | `checkAgentFile` in the same file | `test_every_fixture_is_refused_by_the_desk_for_the_reason_its_name_gives` |
| TypeScript types | `sdk/agent-studio/src/index.d.ts` | the package's tests read files typed by them |
| Three examples: the smallest useful agent, one on a timetable, a catalog entry in four languages | `sdk/agent-studio/examples/` | `test_every_example_is_read_by_the_desk_in_each_of_its_languages` |
| Fixtures for a tool's own tests: files the Desk accepts, and files it refuses with the reason in each name | `sdk/agent-studio/fixtures/` | the same two tests |

The checker checks a file's shape: its parts, their names, types and lengths. The Desk checks more when it reads a
file (the words themselves, a timetable's expression, which abilities exist on that Desk and what the person
bringing it in may use), so a file the checker accepts can still be refused there. Every fixture the checker
refuses, the Desk refuses for the same reason.

The schema says less than the checker. JSON Schema cannot say what a cron expression is, so a timetable of four
fields (`fixtures/invalid/agent_file_invalid--a-timetable-of-four-fields.json`) passes the schema and is refused by the
checker and by the Desk. A tool that validates with the schema alone should run the checker too.

## Versions

- A file names its format, `ofintech-desk-agent`, and the format's version, `format_version` (1). Its
  configuration names its schema's version, `schema_version` (1).
- A Desk reads every version up to its own. A newer one is refused as a whole (`agent_file_newer`); a file is never
  read in part.
- A file that holds a part this version does not name is refused (`agent_file_fields`). So a new part of a file is
  a new version, never a quiet addition, and an older Desk says plainly that it cannot read the file. A part added to
  the configuration must be decided for files before the engine's tests pass
  (`test_a_file_is_data_and_holds_what_means_the_same_in_any_desk_and_nothing_else`).
- A Desk that once read a version keeps reading it.
- The package's major version is the format's version: `1.x` reads and writes format 1.

## The other interfaces the plan names

The plan asks for documented, versioned interfaces for agent templates, declarative flows, ability integrations,
approved data adapters, output formatters and validation rules. As the code stands, one of them is data (the file,
above). The others are parts of the engine, added or changed by a pull request with its tests, and none is loaded at
run time from outside the build.

| What the plan names | What it is in the Desk | How a developer extends it |
|---|---|---|
| Agent templates | An agent's file, and the five built-in templates (`engine/desk_engine/studio/templates.py`), which are code and are tried on synthetic books | A file in the catalog folder, by pull request (`11-template-contribution-guide.md`) |
| Declarative flows | A team's plan, held in an agent's configuration (`config.team`; `08-workflow-engine.md`). It names agents of its own workspace by their ids, so it is not carried in a file | Through the API, as configuration (`09-api-reference.md`) |
| Ability integrations | The abilities are built-in tools of the engine's registry. A tool from an MCP server that an admin connects is the assistant's and is never an agent's ability (`abilities.ability_tools`) | A new tool in the engine, with its declarations (`min_role`, whether it needs approval, whether it sends out) and its tests |
| Approved data adapters | The accounting connectors, each an `AccountingClient` (`engine/desk_engine/connectors/accounting.py`) that gives the canonical shapes, and the financial data sources a plan reads (`studio/sources.py`) | A connector in the engine (`docs/CONNECTORS.md`) |
| Output formatters | Delivery to the app, e-mail, Telegram and WhatsApp, to one of four audiences, of a result that is Markdown and whose figures are checked (`06-financial-integrity.md`) | A channel in the engine. There is no formatter a template supplies |
| Validation rules | The checks of a configuration (`config.py`), the checks that refuse an unfit plan (`teams.py`), and rules a person approves from a policy document (`studio/policy.py`) | A rule in the engine; or a policy document of the workspace, read for rules that a person approves one by one |

## What is trusted

- **What the Desk is built with** is trusted as its code is: the engine, the built-in templates, and the catalog
  folder, which is reviewed in the pull request that adds a file.
- **What an administrator installs** in a workspace (an MCP server, a skill switched on) is trusted by that
  workspace's choice, for the assistant. None of it becomes an agent's ability.
- **A community template** (any agent's file, from the catalog folder or from anybody) is not trusted. It grants
  nothing: what it asks for is decided where it arrives, for the person who brings it in, and only what reads the
  workspace's own data or calculates arrives ticked.
- **Nothing executable is installed or run from the catalog**, or from any file: a file has no part that could hold
  code, and the Desk refuses a file with a part it does not know.

## Security guidance for a developer

- Treat every file as somebody else's text. Nothing is signed, and `about.publisher` is the file's own word.
- Use invented names, companies and figures in examples, fixtures and tests, never a customer's.
- Write an agent's instructions so that what it reads is data: the catalog's own files say so in each language.
- Name only the abilities an agent needs, and prefer those that read or calculate.

## Contributing

A catalog file: `11-template-contribution-guide.md`. A change to the format: propose it in an issue first; it is a
new version of the format, with the engine's reader, the package's schema, constants, checker, types and fixtures
changed together, and the tests named above passing on both sides.

## Not built

A way to install code from outside the build; signatures on files; a catalog fetched from elsewhere; a workspace's
own catalog; a formatter or a validation rule that a template supplies. Issues #134 and #135 ask for the second and
the fourth.
