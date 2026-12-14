# Agent Studio: what was checked of the experience

**What this file is.** What was checked of how Agent Studio is used, by whom and how, at E6 (13 December 2026). The
checks are browser journeys the authors wrote and ran; nobody outside the project has used the Studio for this
report. It is not a usability study, and it says so where a study would say more.

## How it was checked

Two browser checks run the interface as people would, in headless Chromium, against the engine run from source with
a scripted model and the invented companies' books:

- `e2e/agent_studio.py`, fifteen journeys by one owner: `in_english`, `from_a_sentence`, `in_arabic`,
  `from_a_template`, `a_test`, `on_its_timetable`, `asked_and_decided`, `a_team`, `a_flow`, `from_something_saved`,
  `a_policy_into_rules`, `what_it_remembers`, `how_it_has_done`, `from_a_file`, `from_the_catalog`;
- `e2e/agent_studio_members.py`, five journeys of several people on a Team Server:
  `somebody_tries_what_is_not_theirs`, `a_role_is_taken_away_while_a_run_waits`,
  `the_data_is_gone_when_the_time_comes`, `the_books_hold_an_order`, `an_administrator_uses_the_stop`.

Both passed the first time in E5's run of the eleven checks (`20-implementation-progress.md`, "E5, local run"). On
the way, the pages they open are checked, where the journey asks, for two things a person meets at once: that
nothing is wider than the window, at a phone's width as well, and that every field and button has a name a screen
reader can say (`no_sideways_scroll`, `every_control_is_named` in `e2e/agent_studio.py`).

## What a person sees

The list of agents, in English:

![The list of agents](images/list-en.png)

The builder, at the step that says what an agent may read and do. Each ability says what it does and whether it
has anything to work with yet; what creates, changes or sends carries its own mark:

![The builder, step 3](images/builder-en.png)

A test's report:

![A test's report](images/test-report-en.png)

The list and an agent's page in Arabic, right to left:

![The list of agents, in Arabic](images/list-ar.png)

![An agent's page, in Arabic](images/agent-ar.png)

These are screenshots of E5's run, of the invented company "Studio E2E Ltd", reduced to 1,100 pixels wide.

## What the journeys hold

| A person … | is shown | Journey |
|---|---|---|
| with no technical experience, starting | a first visit that says what an agent is, then five short steps; nothing runs until it is switched on | `in_english` |
| writing one sentence | a draft in the same builder, with what was left out said | `from_a_sentence` |
| reading Arabic | the journey's pages right to left | `in_arabic` |
| trying before trusting | a test that says what it read and what it would have done | `a_test` |
| who must decide | a card with what was asked, by whom and what changes, in place | `asked_and_decided` |
| who is not the owner | refusals that say why, and nothing of what is not theirs | `somebody_tries_what_is_not_theirs` |
| who loses a role while a run waits | the run stopped, and the admin told | `a_role_is_taken_away_while_a_run_waits` |
| an admin who stops every agent | the stop on the rules page, and every member's pages saying so | `an_administrator_uses_the_stop` |
| on a phone | the builder, an agent's page, approvals, the catalog, a flow, memory, a policy's reading and the performance panel, nothing wider than the window | the journeys' screenshots ending in `-phone` |

## What was found and changed on the way

What a step's journeys found in the product is written in that step's entry of
`20-implementation-progress.md`. At E3 the agent's page gained a second list of facts ("What it may do now"), which
a journey read as the first: the new list was given a class of its own. E4 and E5 changed no page.

## Not checked

People who are not the authors using it, timed or observed; a screen reader end to end (only that every control is
named); colour contrast measured; keyboard-only use end to end; the Spanish and French pages in a browser journey
(they are checked present by `npm run i18n:check`, not read); and the Arabic, Spanish and French read by native
speakers.
