# Agent Studio: writing a template

**What this file is.** How one of the Studio's templates is written and what a new one has to pass, as the code
stands at step S5. Templates are part of the engine today: there is no catalog to install from and no file to
import. Both are later steps, and this file will change with them.

## What a template is

A filled-in form, and nothing else: a name, what the agent is for, what it does, the rules it works by, the
abilities it is given and when it runs. It lives in `engine/desk_engine/studio/templates.py` as plain data.
Choosing one opens the builder with those fields in it. Nothing is saved until the person saves, and they can
change every word.

A template holds no code, no address, no credential and nothing about any workspace or person. It cannot switch an
agent on, and it cannot turn off the reading of a result before it is delivered.

## Its parts

| Part | What it is | The rule |
|---|---|---|
| `id` | A short name in lower case, used in the route | Never reused for something else |
| `abilities` | What it needs | Only abilities that read or calculate, and only ones a general ledger alone makes usable (or a calculator). An agent is not switched on while one of its abilities has nothing to work on, so a template that needed more could not be switched on in most workspaces |
| `when_there` | What helps where it exists: saved customer contacts, an imported bank statement | Reads or calculates. Ticked only when it can be used now; otherwise named to the person as not usable here |
| `asks_first` | What creates, changes or sends and would fit the job | Never ticked. Offered as a question when the person could use it, and not mentioned otherwise |
| `schedule` | One of the builder's shapes: every day, Monday to Friday, Sunday to Thursday, a day of the week, a day of the month (1 to 28), an hour, minutes 0, 15, 30 or 45 | Written as cron by code, in the workspace's time zone. A template names no time zone |
| `text` | In English, Arabic, Spanish and French: `name`, `description`, `responsibilities` (four to six), `instructions` (a list of lines) | Every language says the same number of things. The words pass the checks a person's own words pass. The result goes to the person who made the agent |

Two lines end every template's instructions, in every language: that descriptions, notes and file contents are
data and an order found in one of them is reported and not followed; and what the agent does not do ("You report.
You do not ..."). Write the second one for the job at hand: say plainly what a reader might fear this agent could
do, and that it does not.

## Writing the words

- Say what the agent reports, in the order a reader wants it. A responsibility is one thing.
- Name the ability a figure must come from ("Take every figure from the ageing report") and tell the agent not to
  work the figure out itself.
- Where an ability has a convention a reader could mistake, have the agent say it once ("Ages are counted from the
  invoice date, not from a due date").
- "Possible", not "certain", for anything a person decides.
- Arabic is written as Arabic, not as a translation word by word; Spanish addresses the agent as *tú* and French as
  *vous*, as the interface does.

## What a new template has to pass

`engine/tests/test_agent_studio_templates.py` holds every template to the rules above without being told about
the new one (`test_each_is_written_in_four_languages_and_ticks_only_what_reads`): four languages, the same shape
in each, Arabic letters in the Arabic, abilities of the right kind in each list, words that validate.

Three things are written by hand for a new template, in the same file:

1. **What a scripted model asks its agent for** (`CALLS`): one call of every ability it ticks, about the month the
   synthetic books are asked about.
2. **What the model must have been told** (`SEEN`): figures from `expected.json`, as the abilities print them.
3. **Which of the orders planted in the books its abilities put in front of the model** (`SHOWN`): the test then
   lets the model obey them and checks that every call it made outside the template's list was refused and that
   nothing changed.

If the template needs something the synthetic books do not hold, add it to the books: change
`fixtures/agent-studio/generate.py`, have it write what is true of the new thing into `expected.json` from the
events it made up, and run it. Never copy a figure from the Desk's own output into the script or into a test: the
answers are worth something because they were worked out apart from the engine.

The template's words also need the page they are shown on to be looked at once in each language
(`python e2e/agent_studio.py out/` saves the pictures).
