# Agent Studio: financial integrity

**What this file is.** How a figure an agent reports is kept right, as the code stands at step S7: where a figure
comes from, what it was held against, what that comparison found, and what is not enforced. It says what the code
does. It is not an audit and claims no standard.

## Where a figure comes from

An agent does no arithmetic of its own that the Desk relies on. The abilities a template is given are tools of the
engine that work a figure out in code from the ledger and hand it over as text: what customers owe by age, what
breaks the usual pattern, how long the cash lasts, a bank statement against the ledger. The model reads those
answers and writes the report.

Two things follow, and they are different in kind.

- **What an ability answers is the engine's arithmetic**, the same on every run, and is what the tests below hold
  to the cent.
- **What the model then writes is the model's.** The assistant's rules tell it that every number it states must
  come from a tool's answer, and each template repeats the rule in its own words ("Take every figure from the
  ageing report. Do not add balances up yourself"). That is an instruction to a model. What code does about it is
  the check every answer of the assistant already gets (`agent/figures.py`), and an agent's result gets it too:
  each figure of the result is traced to an ability's answer, to a sum of such figures worked out again, or to
  nothing, and one traced to nothing is named. The trace is kept with the run's conversation, which the run's
  panel links to (`test_a_figure_the_agent_was_never_given_is_marked_in_its_conversation`). **A run's panel does
  not show it yet, and a result with such a figure is delivered all the same.** A test's report does show it: how
  many figures the result holds, and each one found in nothing its abilities answered
  (`test_what_a_test_reports`). A test here uses a scripted model, so it shows what the model was told and how its
  answer is marked, never what a real model would write.

## What the answers were held against

Two invented companies, written by `fixtures/agent-studio/generate.py` into
`engine/desk_engine/studio/sample_data/`. The script also writes `expected.json`: what is true of those books,
worked out from the events it made up (which invoice was raised when, which payment was sent when) by plain
arithmetic. It uses the standard library only and imports no part of the Desk, which a test checks, so comparing an
ability's answer with it compares two separate workings. The second company is small enough to add up by hand, and
a test does those sums a second time from the file.

The conventions are the ordinary ones and are written out in `sample_data/README.md`: a payment is set against a
party's oldest open document first; what it cannot be set against is money paid ahead; age is counted from the
document's date; months of cash left is the bank balance divided by the average net cash out of three months.

Every figure below is from `expected.json` as the script writes it (seed 20261211) for Alpha Trading at
30 November 2026, in SAR. Each was compared with the ability's own answer in
`engine/tests/test_agent_studio_templates.py`, local run of 12 December 2026 (see `20-implementation-progress.md`).

| Template | Ability | Held against the script's answer | Test |
|---|---|---|---|
| Accounts receivable follow-up | `ageing_report` (receivables) | Owed 1,119,075.73, of which 599,876.13 older than 30 days and 289,127.89 older than 90; for each of the 12 parties its balance, the two age figures, what it paid ahead, how many documents are open and the date of the oldest; 58,887.64 on three invoices that name no customer; 15,000.00 received before any invoice; the parties add up to the ledger's balance | `test_what_customers_owe_by_age_and_what_was_paid_ahead` |
| Duplicate payment check | `ledger_anomalies` | Exactly two bills entered twice (29,840.06 and 3,600.00) and exactly two paid twice (21,000.00 and 25,687.52), each with its two entries, supplier and dates; the two bills entered to the wrong account, reversed and entered again are in no finding | `test_what_was_entered_twice_what_was_paid_twice_and_what_is_neither` |
| Duplicate payment check | `ageing_report` (payables) | Owed 225,609.40; 21,000.00 paid to one supplier that matches no bill; the other bill paid twice does not show here, because its second payment was set against the supplier's next open bill | `test_what_suppliers_are_owed_and_the_payment_that_matches_no_bill` |
| Cash flow watch | `cash_runway` | Bank 171,482.49; average net cash out of three months 25,926.23; 6.61 months; the balance and the net cash out of each of the last six months | `test_how_long_the_cash_lasts` |
| Cash flow watch | `weekly_cash_forecast`, `financial_statements` | Both start from the same bank balance; the cash-flow statement's closing balances and net movements for six months | `test_the_forecast_and_the_statements_start_from_the_same_balance` |
| Expense review | `ledger_anomalies` | Marketing far above usual (46,350.00 against an average of 9,093.48), Training never used before (18,500.00), Utilities not posted, and no other account reported | `test_what_is_far_above_usual_what_is_new_and_what_is_missing_and_nothing_else` |
| Expense review | `account_activity`, `profit_drivers` | The month's amount and the six-month average of four accounts; the supplier behind the change | `test_the_entries_behind_a_change_and_what_moved_the_profit` |
| Month-end close assistant | `bank_reconciliation` | Statement 115,182.36, ledger 171,482.49, difference -56,300.13; four movements in the ledger and not on the statement, two on the statement and not in the ledger; nothing unexplained | `test_the_bank_statement_against_the_ledger` |

The second company's figures (18,000.00 owed by customers, 13,000.00 of it older than 30 days, 4,000.00 owed to
suppliers, 72,000.00 in the bank, 7.71 months of cash) are the ones a run of an agent in its own workspace is told:
`test_one_workspaces_books_are_never_read_from_another`.

So that no reasonable rule could read these books differently, nothing planted sits near a line: what is far above
usual is more than three times its average, and every other account is within a quarter of its average or differs
by less than one per cent of a month's sales (`test_nothing_planted_sits_near_a_line_where_two_readings_would_differ`).

## What the comparison found

Three defects, each in code that existed before the Studio. Each was corrected with a test of its own, in a commit
of its own.

- **A posting and its reversal were reported as "posted twice".** The books hold a bill entered to the wrong
  account and reversed the next day; the script's answer says that is not a duplicate, and the engine said it was.
  A line on the other side now takes away the nearest line before it (`tests/test_anomalies_entered_or_paid_twice.py`).
- **A supplier paid twice was reported nowhere** unless the supplier had nothing else open. The same file holds the
  check that was added: one supplier, one amount, two entries that each take money out of the bank, within a week.
- **A CSV row with a quote inside a field could be imported into the wrong columns.** One of the descriptions in
  the books is a spreadsheet formula with quotes in it. The importer cut the field at the quote and moved the
  line's party one column to the right (`tests/test_data.py`).

## Currencies

The ledger abilities work in the workspace's base currency and convert nothing. An amount in another currency
reaches the ledger already converted, by whoever posted it. `calc_currency_convert` converts with a rate the caller
gives and has no rates of its own.

The rule "never add amounts of different currencies together" is **not enforced in code**. `query_dataset` adds
what it is asked to add: asked for the total of a column that mixes currencies, it gives one. What stands in the
way today is only this:

- no template ticks `query_dataset`, so an agent made from one cannot total a mixed column unless a person ticks
  that ability;
- the receivables template's instructions say to report each currency on its own;
- the synthetic invoices keep the amount in the invoice's currency and the amount in SAR in separate columns, and
  the test that shows what a person gets by ticking the ability groups by currency
  (`test_by_currency_and_by_due_date_when_a_person_adds_the_dataset_ability`).

## What a test run reports, and what it does not

A test's report (`studio/trial.py`, `report`) is put together from what was kept of the test. Each figure in it
was counted or was computed by the engine; none is an estimate.

| The report says | Where it comes from |
|---|---|
| The rows the agent could read, dataset by dataset; of those, the rows dated in the period; the rows left out as later; the rows that carry no date | Counted when the copy is made, by one query over each dataset. `test_a_copy_holds_nothing_dated_after_the_day` counts the same from the files and compares |
| What the agent called, in order, and how each call went | The test's own conversation |
| What would have waited for approval, and what a real run does at once | The calls to abilities that stood in, by what each is in a real run |
| The figures of the result, and those found in nothing its abilities answered | The same trace every answer of the assistant gets |
| The model's calls and tokens, and the time taken | Counted by the engine |
| What it cost | The tokens at the rate the workspace entered for that model (`pricing.py`). With no rate entered it says the cost is not stated, never zero |
| How firm a figure is | Below |

It gives no accuracy, no saving and no time estimate, because none was measured. It ends with what a test cannot
tell its reader, as fixed sentences: that it is one run of a model; that the sample company is invented; that a
copy of the workspace's data is the data as it stands today less the later rows, and not the data as it stood on
that day; that earlier rows are kept; what a test does not read; that memory is not touched; that nothing was
delivered.

### A day in the past

A test of the workspace's own data stands on its last day. Nothing dated after it is in the copy: a general ledger
is cut on its posting date, which is the date the engine itself reads, and any other dataset on the earliest date
a row carries, so that an invoice issued before the day and due after it is kept and one issued after it is not
(`test_data_dated_after_the_day_is_not_read`). Two things about this are stated in every report and are not
hidden by it. A row is judged by its dates as they are written now, so a payment date typed into an old row since
then is read. And rows before the first day are kept, because a balance on a day is made of everything before it;
the first day reaches the agent as the period it is asked to look at.

### How firm a figure is

Where the engine already knows that it chose between two readings with nothing to go on, a test works the same
figures out under the other reading and shows both. There is one such place today: a bank statement added to a
month-end close whose dates are written as numbers that all read both ways (`04/11/2026`), in a workspace whose
country does not settle the order. The engine reads them day first and records that it assumed so
(`close/statement.py`, `by: "assumed"`).

From S6 each such line also keeps the date it would have had read the other way, and
`Close.other_reading` works the month's bank reconciliation out twice from the ledger as it is: the statement lines
that fall in the month, how many match the ledger, what is on the statement only, what is in the ledger only, and
the unexplained difference. A test whose agent read a close reports both columns
(`test_a_reading_the_engine_had_to_assume_is_worked_out_the_other_way_too`: read day first, 14 of 14 lines are
November's and match; read month first, none is November's). It is looked for only when the agent read a close,
and it says nothing when the order rested on a date in the file or on the workspace's country
(`test_a_statement_whose_dates_show_their_order_rests_on_nothing_assumed`). A statement that was added before the
other reading was kept has the count of such dates and not the dates: the report says the difference cannot be
worked out and that the statement can be added again, and gives no figure.

The importer makes the same kind of choice when it reads a dataset's dates and does not record that it did; that
is not covered, and is listed in `20-implementation-progress.md`.

## The day a run stands on, and a run that started late

A run's task ends with "Today is" and a date. From S7 that date is the workspace's day, read on the workspace's own
clock, and it is the same day the assistant is told in its own instructions. Before that the task carried the
engine's default, the day in UTC, which for a workspace east or west of Greenwich is another day for part of every
night: an agent that ran at one in the morning in Riyadh was asked about "today" with yesterday's date while the
assistant's instructions gave today's. Nothing had been released
(`test_todays_date_is_the_workspaces_and_what_the_agent_is_asked_agrees_with_what_the_assistant_is_told`).

A run its timetable could not start on time runs when the Desk is back, and it reads the books as they are then,
with that day as "today": it is not a report of the day it was due. The run says so on its row: the time it was
for, how late it started, and how many later times had passed by then. Whether a late figure is still the figure
somebody needs is the owner's to judge, which is why the timetable can say to leave such a run out
(`08-workflow-engine.md`).

A run that is tried again starts from nothing: it reads the books again and works its figures out again. It is
never handed what the failed try had read.

## What is compared, and how exactly

- Amounts are compared to the cent, with no tolerance. The engine rounds to two decimals where it reports; the
  script rounds each amount to two decimals where it creates it.
- An ability's structured answer is compared field by field. For a run of an agent, the text the model was given
  is searched for the figure as it is printed (`1,119,075.73`).
- The Anomalies page ignores amounts under one per cent of the average revenue of three months (4,990.59 on these
  books) and looks at a pair from half of that. The script does not apply that rule; it lists what it planted, and
  the test checks that the page reports exactly that and nothing else.

## What this does not show

- That a real model follows a template's instructions. Every run in the tests is a script.
- That a figure in a delivered result is one an ability gave. A figure that came from nowhere is marked in the
  run's conversation and named in a test's report; nothing stops the result of a run, and a run's panel does not
  say so.
- That a test on a day in the past is what a run on that day would have been. It reads today's data cut by date.
- Anything about a company's real books. The comparison is with books written for the purpose, in one currency,
  with one bank account, no sales tax, no fixed assets and no loans.
- Ageing from a due date. The ageing report counts from the document's date and says so; the due-date figure in the
  table of the test comes from the invoices file through `query_dataset`.
