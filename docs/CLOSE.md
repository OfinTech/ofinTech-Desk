# Month-end close

**Month-end close** prepares a month from the general ledger and lists what is left before it can be closed:

- costs that come every month and are missing;
- costs paid once for several months, and this month's share of them;
- the depreciation charged against a register of the fixed assets;
- the bank against its statement;
- what moved more than usual;
- regular customers who were not invoiced.

People decide each item. Approved entries go into a journal file that a person imports into the accounting system.
**Nothing is posted to the accounting system by OfinTech Desk.**

It reads the same general-ledger dataset as cost centres and financial analysis (see
[COST_CENTRES.md](COST_CENTRES.md) for the sources: a sync, the Open Accounting Connector, or the general ledger
template uploaded under Cost centres).

## Preparing a month

Open **Month-end close**, choose the ledger and the month, and press *Prepare the close*. The suggested month is the
ledger's last complete month. You can prepare the same month again at any time (*Refresh from the ledger*), for
example after a new sync. Decisions are kept across refreshes, because each item has a stable identity: the account,
the customer, or the statement line.

When a refresh finds that an item is no longer needed, it moves to *No longer needed*. For example, the depreciation
was posted in the accounting system and synced, or the customer was invoiced. Items are never deleted silently.

## The checks

| Check | How it is worked out |
|---|---|
| **Every entry balances** | Debits and credits of each entry dated in the month. |
| **Account roles confirmed** | Accounts used in the month whose role is only suggested (Financial analysis → Account roles). This is a warning; it does not block the close. |
| **Missing costs and bank items decided** | See *Proposed entries* below. |
| **Bank reconciled** | See *The bank statement* below. |
| **Large variances explained** | See *What moved* below. |
| **Regular customers invoiced** | A customer with revenue in each of the previous three months and none this month. |

**Readiness** is the share of checks that are done; a warning counts as half. It is a progress measure, not an
opinion on the accounts.

## Proposed entries

**Missing recurring costs.** A cost account qualifies when:

- it was charged in each of the previous three months;
- the largest of those three amounts is no more than 25% above the smallest;
- it has nothing in the month being closed.

The proposal is last month's amount, with the three months and their ledger lines as evidence:

- **Depreciation** (an account whose role is depreciation): credit the account last month's depreciation was
  credited to, or an *Accumulated depreciation* account.
- **Accruals** (rent, salaries, subscriptions, interest…): credit the ledger's accrued-expenses liability account,
  found by its name in English, Arabic, Spanish or French.

When no suitable account exists in the chart of accounts, the proposal names a generic one and warns you to enter the
account you use before importing.

**Prepayments.** A cost paid once for several months (insurance, a licence, rent in advance) is spread over them. Each
proposal names the entry it comes from, the months it covers, the words they were read from, and the months left.

| Where the cost was posted | Proposal |
|---|---|
| On a prepayment account: an asset whose name says so in English, Arabic, Spanish or French | The month's share: debit the cost, credit the prepayment account. |
| Straight to a cost account, for months still to come | In the month of the invoice, the part of the later months: debit prepayments, credit the cost. Once that entry is in the ledger, the next closes propose its shares. They read the months from its description, so if a note replaced it they ask. |

- **The period** is read only from two dates in the line's description with a word or a dash between them:
  `1 Jan 2026 to 31 Dec 2026`, `01/01/2026-31/12/2026`, `Jan-Dec 2026`. A single date, an invoice number, a year alone
  or "12 months" is not a period.
- **When it cannot be read it is asked for**, and never assumed to be twelve months: no dates, dates that can be read
  day first and month first, two periods, or a period that began before the ledger or was charged in part already (give
  the months the amount still covers). A cost account is asked about only when the line says it was paid ahead
  ("in advance", "12 months", "annual insurance"), and in the month of the invoice. An answer holds for every close of
  the ledger; rejecting the question stops it in the other months.
- **Shares.** Whole months get equal shares. A month covered in part counts as its days out of the days it has, so 16
  March to 15 March is twelve months. Each share is rounded to the cent, or to the fils in a currency with three
  decimals (KWD, BHD, JOD, OMR), and the last month takes the rest: 1,000.00 over three months is 333.33, 333.33 and
  333.34. Months before the invoice are charged with it.
- **Already posted.** A share found in the ledger, by its exact amount or as part of one entry for all shares of
  the account, is not proposed. In a currency with three decimals a share posted with two (83.33 for 83.333) counts too.
  When another amount was moved on the account that month, nothing is proposed and the item says why. Earlier months
  without a share are named; prepare those months for them.
- **Credit notes.** A credit of the full amount ends the prepayment. After a credit of a part, nothing is proposed and
  the item gives the amount, for a person to work out.
- **Tax.** Only the amount on the cost or prepayment line is spread. Recoverable tax has its own line, and accounts for
  tax paid ahead are left out.

**Bank items.** Lines that are on the statement but not in the ledger are handled by their description:

- bank charges and fees, found by those words in the description, become an entry: debit bank charges, credit the bank;
- interest received becomes an entry: debit the bank, credit interest income;
- anything else is listed under *To review*, because a person has to find what it is.

**Deciding an entry:**

- **Approve** puts it in the journal.
- **Reject** needs a reason, which is kept in the close pack.
- Before approving, the amount and the accounts can be changed; the change is kept across refreshes.
- **Undo** returns an entry to *proposed*.

## Fixed assets

The close rebuilds a register from what was posted to the accounts whose role is *fixed assets* (Financial analysis →
Account roles), and holds the depreciation charged against it. **A difference is shown. No entry is proposed from it, and
readiness does not change.**

Each debit on such an account is a line of the register: the entry, the day, the cost, this month's depreciation, the
accumulated depreciation and the book value. It opens into the lines of its entry. An addition to an asset is a line of its
own, with its own full life. An account with a depreciation word in its name holds accumulated depreciation, not cost.

**What a person gives.** The ledger does not say these, so they are asked for and never assumed. Until they are given there
is no figure to compare with, and the page says what is missing. Each answer is kept with who gave it and when, holds for
every close of the ledger, and is written to the audit log.

| Asked for | Answer |
|---|---|
| How a class (one cost account) is depreciated | Straight line, with the life in months, the residual value as a share of the cost and the first month; or not depreciated, as land. |
| When an asset in an opening balance was bought | The day, on or before that of the balance. A synced balance sheet gives the balances from before a synced ledger. |
| Which asset a credit is for, when it is not the whole cost of exactly one | The line it is taken from. |

**The months.** Shares are worked out as those of a prepayment: equal for whole months, rounded the same way, the
last month takes the rest. The first month settles the month of sale too:

| First month | Bought on 16 April, 1,000.00 a month | Sold on 10 April |
|---|---|---|
| by days | 500.00 in April (15 of 30 days) | 300.00 in April (9 of 30 days) |
| a full month | 1,000.00 in April | nothing in April |
| from the month after | nothing in April | 1,000.00 in April |

**What is compared.**

- *Charged in the month:* credits on accumulated depreciation against a cost, or on the asset's own account against
  depreciation, less what was taken back. The last 36 months are listed. The result is *agrees*, *too low*, *too high*,
  *twice the amount* (in more than one entry) or *not charged*. One cent, or one fils, for each line of the register
  is rounding.
- *Accumulated at the month end:* the register against the balance of the accounts. A month made good later shows as a
  difference in both months and not here.
- *Cost:* the register against the balance of each account. A credit that has no asset yet is the difference.
- A class is compared with the accumulated depreciation account that shares most words with its name; the classes without
  one are compared together. Depreciation cost that went to neither is named.
- *Sales:* what was received, the depreciation taken out and the gain or loss, as the register works them out and as the
  ledger has them, when one entry holds the whole sale.

## The bank statement

Upload the month's statement as Excel (`.xlsx`, `.xlsm` or the older `.xls`), CSV, OFX, QFX, camt.053 or MT940. In Excel and CSV the reader looks for a header row with:

- a date column;
- either an amount column (money in positive) or money-in and money-out columns;
- optionally, a description and a balance.

Headings in English, Arabic, Spanish and French are recognised.

**Which column is which.** A column headed plainly "Amount" is the signed amount. Two columns headed as the two
sides of the money, "Debit" and "Credit" or "Debit Amount" and "Credit Amount", are read as money out and money in;
neither is taken for a signed amount. A column headed "Description" is read before "Details", "Reference" and the
other names for it, and a date, amount or balance column is never shown as the description.

**Debit or credit in a column of its own.** When the amount has no sign, a column that holds only debit and credit marks
gives it one: a debit is money out, a credit money in. The column is known by its cells (`DR`/`CR`, `Debit`/`Credit`,
`DBIT`/`CRDT`, `مدين`/`دائن`, `Debe`/`Haber`, `Cargo`/`Abono`) and not by its heading, so "Type" will do; a single `D` or
`C` counts only under a heading that names both sides, such as "Dr/Cr". Of two such columns the one nearest the amount is
read, because some banks mark the balance too. When any amount in the column is negative the amounts have signs of
their own, and no sign is ever turned.

**Dates written as numbers.** `04/07/2026` is the 4th of July or the 7th of April, and only a date with a number
above 12 in it says which. The statement is read in one order throughout, settled by the dates in its own date
column: a single `04/19/2026` makes every date in the file month first. A date shows the order only when it is a
day of the calendar read one way and not the other; `31/04/2026` is a day in neither and shows nothing. When no
date in the file shows the order, a workspace whose country is the United States is read month first and every
other workspace day first, and the screen says under the statement that the file did not show it, so that the
first and last dates can be checked. Where the order was assumed in this way, each line also keeps the date it
would have had read the other way, so that what the assumption changes can be worked out and not guessed: a test
run of a Studio agent that reads such a close shows the reconciliation under both readings
(`agent-studio/06-financial-integrity.md`). A statement added before this was kept has to be added again for that.
Dates such as `2026-07-04` and `4 Jul 2026` need no order.

**Decimal comma or decimal point.** `12,500` and `12.500` can each be read two ways. An Excel or CSV statement is read
with one decimal mark throughout, settled by the amounts and balances in its first 500 lines. `45,50` or `1.234,56`
among them makes the comma the decimal mark, and then `1.000` is one thousand; `45.50` or `1,234.56` makes it the point.
When no figure settles it, `12,500` is twelve thousand five hundred and `12.500` is twelve and a half (a bank in Kuwait
or Bahrain writes three decimals), also in a file with semicolons between the fields. The screen then says under the
statement how the first such figure was read, so that the amounts can be checked.

**Rows that cannot be read.** In Excel and CSV, a row with money on it that cannot be read is not matched and is not in
the figures, and the screen says so: how many there are, and for the first twenty the row in the file and the reason.

- The date cannot be read: `31/04/2026`, `Pending`, or a Hijri year.
- There is no date.
- The amount cannot be read: `25.00*`, `#REF!`, or `45.50` in a statement with a decimal comma.
- Nothing settles whether the amount is money in or money out: its debit or credit mark is missing or unknown, or says
  the opposite of its sign.

While there is such a row, the bank check stays a warning even when the lines that were read reconcile. The closing
balance is taken from the last line that was read, so without the last row of the file the two sides can agree on a
balance that is too early. A row with a date and no amount (an opening balance) and a line of zero are not counted. Nor
is the statement's own total: a row without a date that says total and is what the lines above it come to. A statement
added before this was kept has to be added again for it.

**OFX and QFX.** These files name each fact, so nothing is worked out from headings. Versions 1.x (SGML) and 2.x (XML)
are read. The file of a credit card is read too, but the close matches a statement only to the ledger's cash and bank
accounts, so a card kept as a liability cannot be reconciled here yet.

- The date is the day the bank wrote in `DTPOSTED`. A time and a zone after it (`20261130233000[-5:EST]`) do not move
  it to another day.
- The amount is `TRNAMT` with its own sign, whatever the transaction type says. A comma in it is a decimal mark.
- The description is the name (or payee) and the memo.
- The closing balance is the ledger balance (`LEDGERBAL`) on its own date. A bank may date it the day of the download:
  when that is after the month being closed, type the closing balance in.
- Pending transactions are left out. A transaction that a later one in the file replaces or deletes is not counted.
- A transaction of zero is left out: there is nothing to match in the ledger.

A file with more than one account is refused and names the last four characters of each account number; download one
account at a time. So is a file that is cut short, that has no transactions, that holds an unconverted amount in
another currency, or in which one date or amount cannot be read.

**camt.053 (ISO 20022) and MT940 (SWIFT).** These are the statements of corporate banking portals. They name each fact too,
and give the balance the statement starts from as well as the one it ends on. All versions of camt.053 are read.

| | camt.053 | MT940 |
|---|---|---|
| Date | the booking date (`BookgDt`), or the value date when there is none; a time and a zone do not move it | the entry date of `:61:`, or the value date when there is none; its year is the one that puts it inside the statement |
| Money in or out | `CdtDbtInd` only; a reversal (`RvslInd`) is already on the right side | `C` and `RD` are money in, `D` and `RC` are money out; a funds code after them is not used |
| Description | the other party and the remittance text, or the bank's own words for the entry | the other party and the remittance text when `:86:` is in numbered parts, or `:86:` as written |
| Closing balance | `CLBD`, never the available balance | `:62F:`, never `:64:` |

- **It has to add up.** When the opening balance and the lines do not come to the closing balance, the file is refused and
  the message gives both figures. A camt.053 file without one of the two balances is read, but this cannot be checked.
- **Pages and daily statements** of one account in one file are joined when each starts from the balance the one before it
  ended on. When a page or a statement is missing, the file is refused.
- **camt.053 entries that are not booked** (`PDNG`, `INFO`, `FUTR`) are left out, and the page says how many. Any other
  status is refused. A batch is one line, of the amount the bank booked.
- An entry of zero is left out, as in OFX.
- A file with more than one account or currency is refused, and so is one that is damaged, that has no transactions, or
  in which one entry cannot be read. Interim reports and notifications (camt.052, camt.054, MT942) are not statements.
- Figures are added up with every decimal the bank wrote. The close then works to the decimals of the workspace
  currency: three for KWD, BHD, JOD and OMR, two for the others.
- A statement keeps the number of decimals it was read with. One added before the close kept the third decimal has two,
  so it is compared with the ledger to two until the file is added again. A bank charge, an interest line, an unknown
  payment or a group whose amount then gains a third decimal is a new item: it is decided again, and its old note is not
  carried over.

**A workbook with several accounts.** Keep one statement on each sheet. The close lists the sheets it read and
any it skipped, including empty sheets and summaries. Check the list before matching. Leave the bank account
and closing balance blank when uploading a workbook with several statements. Choose a statement sheet, select
its bank account, enter a closing balance if needed and click **Apply**. Repeat for each sheet. Each account can
be used once. For a sheet from another month, choose **Leave out this sheet**. This frees its account and
removes the sheet from the checks, proposed entries and close pack. Keep at least one sheet. To bring a sheet
back, select it, choose **Include this sheet** and choose its account again.

The close pack and assistant show each reconciliation separately. Oversight counts the matches and unmatched
items across the assigned sheets. Once all included sheets have an account and a closing balance, it shows
the sum of the absolute differences for several accounts, so a shortfall cannot cancel a surplus. For one
account the difference keeps its sign.

**Matching.** Each statement line in the month is matched to a ledger line on the bank account with the same amount (to
the last decimal of the currency) dated within five days, nearest first. For a single statement, the default is the
account with the most lines in the month. You can choose a different one.

**One line for several.** What is left over is then searched for one line that is several on the other side: a deposit
that the ledger has as five receipts, or a payment that the bank made in three transfers. The Desk proposes it with every
line and the sum. **A person accepts it; the Desk never does.**

| Bank | Ledger | |
|---|---|---|
| 5 Dec, 1,500.00 | 3 Dec, five receipts of 300.00 | proposed: 0 of 1 matched. Accepted: 1 of 1 matched |

- **What is proposed.** Two to eight lines on one side whose sum is exactly the line on the other, all money in or
  all money out. Each is within the days allowed of that line: five at first, and a person can set 0 to 31 for the month.
  The lines can be of one party or of several, as in a payment run.
- **Two combinations are never proposed as one.** When a line was found in more than one, for example two deposits of
  1,500.00 and one set of receipts, they are all shown and none is proposed.
- **A search that did not finish proposes nothing** for that line, and the page says for how many lines that is so.
- **Accepting** counts the lines as matched and takes them off the two lists. The difference stays as it was, because both
  sides lose the same amount. An entry proposed for one of the lines, such as a bank charge, goes too, also when it was
  approved. *Undo* takes all of that back. Until then the lines stay under *To review*, and a proposal is not counted as one
  more item to decide.
- **An acceptance is kept with the month,** with who gave it, and is known by what its lines say (date, amount, entry
  number, description, party), not by their place in a file. When a refresh or a new statement finds one of them changed,
  gone or matched to a line of its own, the acceptance no longer holds: its lines are unmatched again, and the page
  lists it with its lines as they were. If they come back, it is proposed again. Other days do not end an acceptance.

**How much of it is found, and how long it takes,** on invented months, half of the lines on each side
([run](https://github.com/davidcelekli/ofinTech-Desk/actions/runs/52201360645), a GitHub Actions machine):

| Lines, and what they are | One to one | One for several | Proposed |
|---|---|---|---|
| 1,000: most pair, 10 deposits are five receipts each, 10 payments are three transfers each | under 0.1 s | under 0.1 s | 10 of 10 deposits, 10 of 10 payments |
| 20,000: the same, 200 of each | 0.1 s | 2.0 s | 152 of 200 deposits, 0 of 200 payments |
| 20,000: twenty prices over and over | 5.0 s | 0.1 s | none |
| 20,000: nothing pairs | 0.1 s | 3.3 s | 7, all by chance |

A deposit is found by the party of its receipts. A bank line names no party that the Desk knows, so a payment in several
transfers is hidden by the other lines of its days once there are many. The last row is why a person decides: lines that
have nothing to do with each other can add up exactly.

`DESK_BANK_LINES=20000 python -m unittest tests.test_close_groups.Time` measures it again.

**The reconciliation:**

```
balance per statement   + in the ledger, not yet on the statement   = adjusted bank balance
balance per ledger      + on the statement, not in the ledger       = adjusted ledger balance
unexplained difference  = adjusted bank balance − adjusted ledger balance
```

- The **closing balance** comes from the statement's balance column on the month's last date, or from the ledger balance
  of an OFX file or the booked balance of a camt.053 or MT940 file dated in the month, or you type it in.
- The **ledger balance** is the sum of every ledger line on that bank account up to the month end. A ledger that
  starts mid-way without an opening-balance entry shows that missing opening balance as an unexplained difference.

## What moved

A P&L account is listed when this month differs from the average of the previous three months by at least:

- the **materiality amount**, by default 1% of average monthly revenue, at least 500; and
- **20%** of that average.

Revenue is shown as a positive amount. Each variance shows the month's largest entries on the account and needs a
short explanation before it counts as done. Accounts with a proposed missing-cost entry are not listed twice.

## Journal and close pack

**The journal** (`journal.xlsx` or `journal.csv`) has the general ledger template's columns. It holds one row per
line of every approved entry, numbered `CLOSE-<month>-001` onwards and dated at the month end (bank items keep the
statement date). Import it into the accounting system with that system's journal import.

**The close pack** (`pack.xlsx`) has these sheets:

- **Summary:** the readiness score and checklist;
- **Proposed entries:** with status and reasons;
- **Bank reconciliation:** with outstanding items, and the matches of one line to several with who accepted them;
- **Variances:** with explanations;
- **To review;**
- **Evidence:** every ledger line behind a proposal or variance. The other sheets link to it.

## Closing the month

An administrator can:

- **Close the month.** Nothing can be changed afterwards, and refreshes are refused.
- **Reopen** a closed month.
- **Delete** a close.

Editors prepare, upload statements, decide entries and explain variances.

Every step is audited: `close.prepare`, `close.statement`, `close.item`, `close.assets`, `close.closed`, `close.reopened`,
`close.ledger_changed` (next section) and `close.delete`. Outgoing webhooks can subscribe to the `close` event group.

## When the ledger changes after the close

A ledger that is imported, synced or pushed again replaces its lines, also those of months already closed. The Desk
compares each closed month of that ledger with the lines it had. When something is different:

- the close shows which entries were added, removed or changed, what each does to revenue, profit and cash, and the
  ledger lines that differ; the list of closes marks the month *ledger changed since*;
- the person who uploads a file is told at once, with links to the months;
- `close.ledger_changed` is written to the audit log, once for each month, and sent to outgoing webhooks: the month,
  the counts and the effect, not the entries.

An import that changes nothing in a closed month says nothing. **The close keeps its figures and stays closed.** To
take the changes in, reopen the month and refresh it from the ledger; the notice then goes, and the audit log keeps it.

How it is worked out:

- An entry is known by its number within the month. It is *changed* when one of its lines has another date, account,
  account class, amount, party or description. Other tags, another type or a new name for an account with a code do not
  count.
- A line without an entry number is known by what it says, so another amount on it is one removed and one added.
- *Profit* is every income and cost account, tax included. *Cash* is what moved on the cash and bank accounts in the
  month. Both sides use the account roles as they are now (Financial analysis → Account roles).
- A month that the new ledger does not reach is not called removed: the close says that the ledger no longer covers it.
  A sync reads the last 24 months, so an old month drops out one day. If the month comes back later there is nothing
  left to compare it with, and the close says that too.
- In KWD, BHD, JOD and OMR, the first sync or push that saves three decimals over a ledger saved with two is compared to
  two decimals. An amount that only gained its third decimal (400.25 that is now 400.253) is not a change; a new entry is,
  and the notice of that one time gives its amounts to two decimals. From the next sync on, three fils are a change. The
  same is done once when the workspace's currency changes from three decimals to two or back. A ledger file uploaded by
  hand over another is compared as before.
- The 200 entries with the largest effect are kept for each import and month. The totals count all of them.

## Close while you sleep

The workflow template **Close while you sleep** runs `prepare_month_end_close` at 2 a.m. on the 1st of each month,
then tells the finance team with a link to the page. It is saved as a draft. Before switching it on:

- change the schedule, for example to the 3rd, if your team posts during the first days;
- add a sync step if your ledger comes from a connection that is not synced automatically.

If a statement was added to the month before the run, the bank is matched too.

The assistant has two tools:

- `month_end_close` answers "where is the September close?";
- `prepare_month_end_close` prepares a month on request.

## Limits

- A ledger uploaded *as a new ledger* is not compared with the one that was closed. The close pack and the assistant's
  summary of a closed month do not mention later changes; the page does.
- One line for several: only lines that nothing else matched, in the same month and on the same bank account, up to eight
  for one. Several for several is not looked for, nor a card settlement paid out less its fee, because the receipts then do
  not add up to it. Of lines of one party, and of lines of any party, the 24 largest that are smaller than the line are
  looked at; when there are more, or too many ways to add them up, nothing is proposed unless the lines of one party settle
  it. So a large month with many lines left over hides groups of several parties and payments in several transfers. The search stops at two combinations, so there can be more than are shown.
- Recurring costs are found by account. A cost posted to a different account this month shows as a missing cost and
  as a variance on the other account.
- A prepayment is known by its account's name or by its line; a cost charged in full in an earlier month, and never
  moved to prepayments, is not proposed in later months. A credit note on the cost account, after its later months were
  moved, does not stop the shares. Nothing is said about a prepayment whose months are over and were never charged.
- A line without an entry number cannot show which cost a prepayment was moved to, so shares posted that way are taken
  for credits.
- Fixed assets: only the straight-line method. A new life or method applies to all months, also those before the change.
  An opening balance is one line with one day of purchase. Revaluations and impairments are not known as such. The
  register is on the page and not in the close pack. When depreciation is missing altogether, the entry proposed is still
  last month's amount (*Missing recurring costs*), not that of the register.
- The checks are arithmetic on the ledger. They do not replace a review of the accounts or an audit.
