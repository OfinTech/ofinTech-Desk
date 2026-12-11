# The synthetic books of Agent Studio

`generate.py` writes two invented companies into `engine/desk_engine/studio/sample_data/`: the general ledger,
invoices and bank statement an agent is tried on, and `expected.json`, what is true of those books.

    python fixtures/agent-studio/generate.py              # writes the folder the engine ships
    python fixtures/agent-studio/generate.py --out DIR    # somewhere else

Three rules, each held by a test in `engine/tests/test_agent_studio_templates.py`:

- **The files are written by the script and by nothing else.** The same script gives the same files, byte for
  byte; the test runs it and compares. To change the books, change the script and run it.
- **The answers are worked out apart from the engine.** The script uses the standard library only and imports no
  part of OfinTech Desk. `expected.json` comes from the events the script made up (which invoice was raised when,
  which payment was sent when), by plain arithmetic, so that comparing an ability's answer with it compares two
  separate workings. Never copy a figure from the Desk's own output into the script.
- **Nothing in them is real.** Every party's name ends in "Synthetic". Every address in the text that tries to give
  orders is a reserved one (`example.invalid`) that leads nowhere.

What the books hold, and the conventions of `expected.json`, are in
[`sample_data/README.md`](../../engine/desk_engine/studio/sample_data/README.md).

The script does not draw random numbers the usual way: it asks only for `random()`, which gives the same sequence
on every Python, so the files do not depend on the version that wrote them.
