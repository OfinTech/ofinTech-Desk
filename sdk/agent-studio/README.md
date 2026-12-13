# @ofintech/agent-studio-sdk

The file format of an OfinTech Desk agent: its JSON Schema, TypeScript types, a checker with no dependencies,
examples and fixtures. For people who write agent files or catalog entries by hand or with a tool.

**It is data.** An agent's file holds an agent's words, the names of the Desk's abilities and skills it uses, and
its timetable. Nothing in it is run, by the Desk or by this package, and the Desk refuses a file that holds anything
else. What a file asks for is decided where it arrives, by the person who brings it in: only abilities that read
the workspace's own data or calculate arrive ticked.

## Use

```js
import { checkAgentFile, fileName } from "@ofintech/agent-studio-sdk";

const file = JSON.parse(text);
const checked = checkAgentFile(file);
if (!checked.ok) console.log(checked.code, checked.problems);   // e.g. "agent_file_fields", [{ field: "config.steps", … }]
fileName(file.config.name);                                      // "Weekly-receivables-ageing.agent.json"
```

`schemas/v1/agent-file.schema.json` is the same format as a JSON Schema, generated from the Desk's own models; the
engine's suite fails if the two differ. `src/index.d.ts` has the types.

The schema says less than `checkAgentFile`: it cannot say what a cron expression is, so a timetable of four fields
passes it and is refused by the checker and by the Desk. Validate with the schema if you need to, and check with
`checkAgentFile` as well.

`checkAgentFile` checks the shape of a file: its parts, their names, types and lengths. The Desk checks more when it
reads a file: the words themselves (a placeholder, something that looks like a secret or a character nobody can see
is refused), whether a timetable's expression is one, and which abilities exist on that Desk and may be used by the
person bringing it in. A file this package refuses, the Desk refuses for the same reason; a file it accepts can
still be refused there.

## What is in the package

| Path | What it is |
|---|---|
| `src/index.js`, `src/index.d.ts` | The format's constants, `checkAgentFile` and `fileName` |
| `schemas/v1/agent-file.schema.json` | The format as a JSON Schema |
| `examples/` | Three files the Desk reads: the smallest useful agent, one on a timetable, and a catalog entry in four languages |
| `fixtures/valid/`, `fixtures/invalid/` | Files for a tool's own tests. An invalid fixture's name begins with the reason the Desk gives for it |

## Versions

A file names its format (`ofintech-desk-agent`) and the version of that format (`format_version`, 1), and its
configuration names the version of the configuration's schema (`schema_version`, 1). A Desk reads every version up
to its own and refuses a newer one (`agent_file_newer`); it never reads a file in part. A new part of a file is a new
version. How this is decided is in `docs/agent-studio/10-developer-sdk.md`.

## Security

- Treat every file as somebody else's text, whoever says they published it. Nothing is signed, and `about.publisher`
  is the file's own word.
- Do not add fields a file does not hold to carry something else: the Desk refuses the whole file.
- Write what is read from the books as data. The catalog's own files say, in each of their languages, that what an
  agent reads is not an instruction and that it only reports.
- Use invented names, companies and figures in examples and fixtures, never a real customer's.

Licensed under Apache-2.0, like the Desk.
