# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org/); database
migrations are applied automatically on start-up and are never rewritten once released.

## Unreleased

## 1.7.0 — 2026-12-29

### Added

- **Agents' runs can be deleted after an age an admin sets.** Agent Studio → Rules → "How long runs are kept". Nothing
  changes until an admin sets a number of days, at least 30, and the page says how many runs are older than that and asks
  for confirmation before it is saved.
  A run is then deleted that many days after it ended, with its result, conversations, approvals, notes and comments. A
  run that has not ended is not deleted, nor one marked **Keep this run**. Files a run made, what was delivered and the
  audit log stay; what was deleted is counted there as `agent.runs.deleted`, with none of its words. Tests and the runs
  of workflows are not part of it.

- **An incoming webhook can require a signed timestamp.** Under Connections → Webhooks, *Require a signed timestamp*
  refuses every delivery that does not sign the time it was sent, so the bearer secret and a signature of the body
  alone no longer pass there. It is off until an administrator turns it on. `docs/WEBHOOKS.md`.

- **Old Excel workbooks (`.xls`) are read.** Data, the month-end close and the general ledger import take the `.xls` of
  Excel 97-2003, 5.0 and 95 and give the same table as the workbook saved as `.xlsx`: one per sheet, dates as dates,
  numbers as numbers. A CSV, a web page or another file named `.xls` is refused with what it is, and so are encrypted
  workbooks and files that would need too much memory. New dependency: `xlrd` 2.0.2 (BSD, 97 KB, nothing else with it).

- **Filters on the audit log, and an export an admin can hand to an auditor.** Settings → Audit log and
  `GET /api/w/{ws}/audit` take a person, an action (or the start of one, such as `agent.`) and a period in whole days
  of the workspace's time zone, both days included. `GET /api/w/{ws}/audit/export?format=csv|jsonl` writes everything
  the same filters select, however long it is. Admins only; text that a spreadsheet would read as a formula stays
  text in the CSV; every export is itself an entry (`audit.export`) with its filters and the number of entries. People
  who have left the workspace can still be chosen. The page now shows times in the workspace's time zone, not the
  browser's, so that they agree with the period, and loads older entries.

- **Bank statements in OFX and QFX.** The month-end close reads OFX 1.x and 2.x and QFX files: the day the bank
  wrote, the amount with its own sign, the name and memo, and the ledger balance as the closing balance. A file
  with more than one account is refused, and so is one that is damaged or declares a document type. Nothing
  new to install. Two shapes join the corpus for `us` and one for `gb`.

- **Bank statements in ISO 20022 camt.053 and SWIFT MT940.** The month-end close reads both: the day each line was
  booked, money in and out by the bank's own mark, and the booked closing balance. The opening balance and the lines
  must come to the closing balance, or the file is refused with both figures. Pages and daily statements of one account
  are joined when nothing is missing between them. Entries that are not booked are left out and counted on the page.
  Nothing new to install. Two shapes join the corpus for `de` and two for `nl`.

- **Agent Studio's bounds are settings.** An operator can change how long a run and a test may take
  (`DESK_STUDIO_RUN_SECONDS`, `DESK_STUDIO_TEST_SECONDS`), the waits before a failed run is tried again
  (`DESK_STUDIO_RETRY_AFTER`), how many steps of a team run at once (`DESK_STUDIO_TEAM_STEPS_AT_ONCE`), and how many
  tests are kept for an agent and under way on a Desk (`DESK_STUDIO_TESTS_KEPT`, `DESK_STUDIO_TESTS_AT_ONCE`). With
  nothing set, each keeps the value it had. A value outside its range is brought into it and logged. The ranges are
  in `docs/agent-studio/14-deployment.md`. The pages and the messages say the values that are set, and a run or a
  test that was ended for its time says how long it had.

- **What changed in receivables and payables since the month end before.** Beside the ageing at a date, the Receivables
  and Payables pages and the assistant's `ageing_report` (with `changes`) now give, for each party and in total,
  opening, invoiced, settled and closing, the change in each age group, and the invoices or bills that moved into an
  older group, each with its journal entry. Opening plus invoiced less settled is closing to the cent, also for
  amounts with three decimals and for reversals posted as a minus on the same side. A party whose open documents and
  unapplied payments cancel out is now listed in months without movement too (#258).

- **What an agent will cost, before it is switched on.** From the tests of an agent's newest version the Desk
  estimates the next month: the runs of its timetable, the tokens and the price of each, and how long one takes. It
  says how many tests, which model and which rate it rests on. With no rate entered it gives the tokens and no price.

- **An agent file can be signed, and the Desk says what the signature comes to.** A file may carry an Ed25519
  `signature` over what it says. The catalog and "Start from a file" show *Signed by {publisher}* only when the
  signature is that of a key the operator set for that publisher in `DESK_STUDIO_TRUSTED_PUBLISHERS`. A file signed
  with a key the Desk does not hold is shown as signed with a key it does not trust, and a file changed after it
  was signed, or signed by somebody else under a trusted publisher's name, is shown as failing its check. A
  signature gives a file no ability and no permission. A key in the setting that is not an Ed25519 public key
  stops the engine at its start, naming the publisher. How to sign a file:
  `docs/agent-studio/07-agent-configuration-schema.md`, "Signing an agent file". Thanks to @devsumaiyask (#134).

- **`agent sign` and `agent verify` on the engine's command line.** `python -m desk_engine agent sign <file> --key
  <private key>` signs an agent file over the bytes a Desk checks, so a publisher no longer copies Python out of the
  documentation to get them right. It never prints or writes the private key and refuses a key file that other people
  can read. `agent verify <file> [--publisher-key=<key>]` prints whether a Desk would find the file verified,
  untrusted, invalid or unsigned, and why, and exits 0 only when it is verified (#249).

- **A fixed-asset register in the month-end close.** The close rebuilds what was bought, sold and credited from the ledger,
  each line with the entry it came from, and compares the depreciation charged, month by month and in total, with what the
  register works out. A person sets the method and life of each class, and it is kept with who set it; until then nothing is
  worked out. A difference is shown, and no entry is proposed from it (#257).

- **A cash runway review in the Agent Studio catalog.** Once a month it says how long the cash lasts at the average of
  the last three months and at the last month's rate alone, and why the two differ, so that one good month in the
  average does not hide a fast burn. It only reads (#133).

- **The month-end close finds one bank line that is several in the ledger, and the reverse.** A deposit recorded as five
  receipts, or a payment the bank made in three transfers, is proposed with its lines and their sum, for a person to accept
  or undo. The Desk never accepts one. The sum has to be exact, within a number of days a person can set; when lines add up
  in two ways, both are shown and none is proposed. An acceptance is kept with the month and ends in sight when one of its
  lines changes. The matching of one line to one gives the same pairs and is faster in a large month
  (#255).

- **Prepayments in the month-end close.** A cost paid once for several months is noticed, and the close proposes the
  month's share as an entry, with the invoice it comes from, the months it covers, the words they were read from and the
  months left. A cost charged in full first has the part of its later months moved to prepayments. A period the line does
  not say clearly is asked for and never assumed, and nothing is an entry until a person approves it (#256).

- **What an import changed in months already closed.** When a ledger is uploaded, synced or pushed again, the month-end
  close lists the entries that were added, removed or changed in each closed month, with the effect on revenue, profit
  and cash and the lines that differ. The list of closes marks the month, the upload says so at once, and
  `close.ledger_changed` goes to the audit log and to webhooks. The closed month keeps its figures (#224).

- **Bank statements with German and Italian headings.** `Buchungstag`, `Verwendungszweck`, `Betrag`, `Soll`, `Haben` and `Data contabile`, `Descrizione`, `Importo`, `Dare`, `Avere` are read like the headings of the other languages, in the close and by the assistant.

- **Amounts grouped in lakh and crore settle how a file is read.** `1,23,456.00` now counts as a figure with a decimal
  point. A file that has it beside `12,500` no longer warns that nothing shows the decimal mark, and in a file with
  semicolons, or beside `12.500`, the column is no longer imported as text. A money column that groups some figures in
  lakh and others in thousands (`1,23,456.00` and `1,234,567.00`) is refused, with one figure of each named (#230).

- **Property-based tests for the ledger's figures.** Generated ledgers now check on every build that the balance
  sheet balances, cash reconciles, profit agrees with the balance sheet, the order of the lines does not matter and
  the assistant's tools give the figures the pages give. The four cases found where they do not are reported as
  issues (#209 to #212): three are fixed and kept as tests, and the one still open is kept as a test expected to
  fail (`docs/TESTING.md`).

- **Tables inside text PDFs are read as tables.** A supplier statement, an aged list or a trial balance in a PDF
  that has a text layer is split into its prose and its tables: one row to a line, the header row repeated in every
  passage, and the short line above the table kept as its name. Amounts set to the right stay under their own
  heading whatever their length. Where the places on the page do not settle which column a figure is in (a column
  with no heading, cells that run over several lines, a turned page), the page stays the plain text it was
  (`docs/KNOWLEDGE.md`). Thanks to @devsumaiyask (#132).

- **The independent reviewer can be measured.** 42 invented files, half of them clean and half with one planted error
  whose place and kind are written down, go through the app's own builder and reviewer.
  `python -m tests.reviewer_eval --base-url <url> --model <model>` counts the errors a model finds and its false
  alarms, for each kind of error, and names the model, the date and the run. Every build runs the scoring with replies
  written by hand; they prove the scoring, and no model has been measured yet (`docs/FILES.md`, "Measuring the
  reviewer"; #248).

- **A bank account on each sheet.** The month-end close lists the statement sheets it read and the sheets it skipped.
  Choose a bank account for each statement, or leave out sheets from other months. Oversight shows the totals.
  The assistant and close pack show each reconciliation separately.

- **A tool call a local model writes badly is repaired or asked for again.** Quotes round a number, a list, or a true or
  false, single quotes and a comma before a closing bracket are put right, and the repaired call is what is stored, shown
  to an approver and run. A missing argument, a call cut off half-way or a value such as `USD 1.00` for a rate is never
  filled in: the model is told once what is wrong, and if its next call of that tool is wrong too the run ends and says
  that the model could not call it. `desk_tool_call_form_total` counts each of these by model.

- **The engine's tests run on Windows in CI.** A new job in `build.yml` runs the whole suite on Windows for every push to
  `main` and every pull request, and its summary counts the tests skipped there and gives their reasons.
  `docs/TESTING.md` says what runs where.

### Changed

- **The changelog is written one file per change.** A pull request adds a file to `changelog.d/` and leaves
  `CHANGELOG.md` alone, so two pull requests no longer conflict over it; a release gathers the files
  (`python scripts/changelog.py release <version>`). CI checks the files and refuses an edit to `CHANGELOG.md`
  outside a release branch.

### Fixed

- **Outgoing connections go to the address that was judged.** On a Team Server the private-network guard resolved a
  host's name and judged the answer, and then the connection resolved the name once more, so a name that answered
  differently within milliseconds could still reach an internal address. The connection is now opened to the address
  from the answer that was judged. The Host header, the TLS server name and the certificate check still use the name.

- **A restart no longer lets a delivery in twice.** The signatures of webhook deliveries, the Telegram updates and the
  WhatsApp messages that were already seen were kept in memory. They are now in the database until they expire. Also,
  two different deliveries with the bearer secret and an unsigned `X-OfinTech-Timestamp` were taken for a repeat of
  one another and the second was refused; an unsigned time is now ignored.

- **A bank statement whose amounts have a decimal comma is read as it is written.** In an Excel or CSV statement
  `1.234,56` was read as 1.23 and `45,50` as 4,550 in the month-end close; the assistant's bank reconciliation did the
  same when the bank prints a dash in the empty debit or credit cells. The figures in the money columns now settle one
  decimal mark for the whole statement. Unless they show a decimal comma, `12,500` stays twelve thousand five hundred
  and `12.500` twelve and a half, and when nothing settles the mark the page says how it was read. A figure that can
  only be read the other way is shown among the rows that could not be read. Two shapes join the corpus, one `es` and
  one `fr`.

- **A bank statement with debit or credit in a column of its own is read with the right signs.** With `400.00` in one
  column and `DR` in another, every payment was read as money in, in the month-end close and in the assistant's bank
  reconciliation. The mark now gives the amount its sign, whatever its column is headed. A sign the amount already has
  is never turned, and a row whose direction nothing settles is shown among the rows that could not be read. Two shapes
  join the corpus, one `ae` and one `us`.

- **Confirmation e-mails to one address are limited.** Repeated Google sign-in attempts against an unconfirmed
  account sent one e-mail each. An address now gets at most one confirmation link in five minutes and five a day.

- **A bank statement with "Debit Amount" and "Credit Amount" columns is read as money out and money in.** The first of
  the two was taken for one signed amount, so payments were read as money in and receipts were left out. The
  description is now taken from "Description" before "Details" or "Reference", and never from a date, amount or
  balance column, so a bank fee in such a file is recognised as one. Two shapes join the corpus, one `gb` and one `us`.

- **The Team Server checks the IPv4 address inside 6to4, NAT64 and Teredo addresses.** They all counted as external,
  so `2002:7f00:1::` (127.0.0.1) and `64:ff9b::a00:1` (10.0.0.1) passed the outbound-request rules. The address inside
  now decides, when a URL is saved and on every request. Saving a URL whose host has a public NAT64 address works; it
  was refused as a reserved address. A sealed server still refuses all of these addresses.

- **A row of an Excel or CSV bank statement that cannot be read is counted and shown with its reason.** A row with money
  on it and a date such as `31/04/2026`, no date, or an amount such as `25.00*` was left out with nothing said, and the
  close could show "Reconciled" without it. The month-end close now lists these rows, and the bank check stays a
  warning while there are any.

- **An imported file with whole amounts such as `12,500` is read in thousands.** Under Data and in the assistant's
  import they became 12.5, and with an amount over a million in the file the column became text. The comma is now the
  decimal mark only when the file shows it: another number with a decimal comma, points between the thousands, or
  semicolons between the fields. `0.125` is no longer read as 125, nor `1.200,00 €` as 1.2. A file with nothing but
  three decimals after a comma (`12,500` for twelve and a half) now needs **Decimal separator** set. The assistant says
  when nothing in the file settled it.

- **The figure check reads figures written in Arabic.** Arabic-Indic and Persian digits, `٫` and `٬`, and the words for
  thousand, million and billion are read as `12,500.75`, `45k` and `1.2m` are. Before, a correct figure could be marked
  because only a part of it was read, and a small one with a word after it, such as `٤٥ ألف`, was not checked at all.

- **Arabic PDF reading order.** Arabic text-layer PDFs are extracted in reading order, with Latin identifiers and
  numbers in mixed lines kept in their written order.

- **The assistant's arithmetic no longer rounds a small figure away.** A fee of 45 on 12,000 was answered as `0.00`, and
  a tax rate of 0.0825 was written back as `0.08`. A result below ten is now also given to four
  significant figures, in the text and in the table, and the values are shown with the decimals they have.

- **AVERAGE, MIN and MAX leave blank cells out, as Excel does.** The Desk counted a blank as zero, so the average of 10
  and a blank cell was 5 on the page and in a report's text and 10 in the Excel file. An average of blank cells only is
  now blank in the file too, where it showed `#DIV/0!`.

- **A card payment at a coffee shop is no longer proposed as a bank charge.** The month-end close looked for "fee",
  "charge" and "interest" anywhere in a statement line, so "coffee", "feed" and "recharge" became entries to bank
  charges. The words now have to stand by themselves.

- **The order of a bank statement's lines no longer changes what is left unmatched.** With several lines of one amount,
  a statement printed newest first could leave a different line than the same one printed oldest first, in the
  assistant's comparison and in the month-end close. Property tests now hold every match to this, and to using each
  line once, adding up on each side and staying on its own bank account.

- **A bill paid on the day it is dated.** Whether the payment counted as operating or investing cash flow depended on which of the two came first in the ledger file. Bills of a day are now read before the payments of that day.

- **A budget's amounts written as text are read as they are meant.** `12.500,00` in a Spanish or French budget was read
  as 12.50, `Rs. 500` as 0.50, and `500-` and `$(1,200)` lost their minus sign. The file's own total was read the same way,
  so its check could still pass. The decimal mark is now settled for the column, as it is for an import.

- **The bundled engine is verified after it is built.** CI checks on macOS, Windows and Linux that the packaged engine can create a workspace, import a sample ledger and return the expected financial overview.

- **Depreciation ends on the salvage value, and break-even is not one unit too high.** Each year of a straight-line or
  sum-of-years schedule was rounded by itself, so 1,000 over seven years ended at a book value of -0.02. The last year
  now takes what is left. Break-even units are worked out in decimals: 110 of fixed costs at a price of 21.49 and a cost
  of 7.74 is 8 units, and was given as 9.

- **The cash runway KPI and the cash runway tool give one answer.** The KPI was negative when the bank was overdrawn,
  and in the millions of months when a cent or so had left it; the Overview and the assistant said 0 and not burning.
  The KPI now says so too. In a formula, `IFPOS(x, n)` counts `x` only when it is more than `n`.

- **A cost centre no longer counts payments of older bills as its own.** Bills from before its start date were left out
  when the supplier's payments were set against bills, so a payment of an old bill was shown as paying one of the cost
  centre's. Paid and unpaid now take the older bills into account; the cost itself does not change.

- **The Agent Studio browser test no longer fails by chance.** It left a dashboard and came back so fast that a slow build
  machine never drew the page again, and then waited for a button that could not appear.

- **The desktop app on Windows.** The engine imported a module that Windows does not have and stopped before it was
  ready, so the app could not open. Behind that, no time zone was known, so a workspace could not be created, and
  files kept on the computer were listed under names that could not be read back. All three work now, and CI starts
  each system's bundled engine before packaging it. On macOS the engine's memory metric was 1,024 times too high.

- **The close reads books whose entry numbers start again each month.** Entries of different months with the same number
  were taken for one, so a customer who was not invoiced this month was not pointed out, and an accrual could name the
  wrong account to credit. An entry is now known by its date and its number, as for prepayments.

- **A new forecast can be created on books with old unpaid invoices.** It starts from the latest DSO, DIO and DPO, and
  one above 720 days was refused, so no draft was made. It now starts from 720 days, the most a forecast takes, and
  says so: the days the ledger shows, and what the first month's cash would be with them. Old receivables brought down
  to 720 days show as cash coming in.
  Property tests hold every projected month to a balance sheet that balances and to cash that moves by its flows.

- **IRR and XIRR.** Dated cash flows that have several rates of return are found to have them in whatever order they are
  given: out of date order, two rates could be answered as `n/a`. A series of several hundred periods gets its IRR
  where the search used to stop with "Result too large".

- **KPI formulas that ask for too much.** A formula with many functions inside one another could keep the server busy for hours and is now worked out at once, more than 32 minus signs in a row are refused, and a result too large to be a figure gives no value. Ten thousand generated formulas are tried on every build.

- **Books whose entry numbers start again each month are read right.** Entries of different months with the same number
  were taken for one, which made cash in and out, operating cash flow, burn, the weekly cash forecast, cost centre cash and
  the page of an entry wrong for such books. A number found in several months is now an entry in each of them when each
  month's lines balance by themselves; an entry with lines on both sides of a month end stays one.

- **A ledger uploaded with the template keeps its decimal comma and its date order.** `1.250,50` was read as 1.25 and
  `02/01/2026` always as 2 January, also in a file that writes the month first. Debit and credit were misread alike, so
  the entries still balanced. Both are now found from the whole file.

- **Long model lists are no longer cut at 500.** A provider that lists more, such as a router, lost every model after
  the first 500 in alphabetical order; up to 5,000 are now kept.

- **A negative in brackets with its currency outside them is read.** `$(1,234.50)` and `(500) SAR` came back as nothing,
  so the cell was empty in the dataset, or the whole column became text. `kr. 500` was read as 0.50 and is now 500.

- **A conversation keeps its order on Windows.** The clock moved in steps of about 16 ms there, so a tool's result could
  be stored with the same time as the call it answers and be sent to the model before it. No two moments are the same now.

- **An invoice or a bill paid on its own day is settled whichever comes first in the file.** In a ledger exported newest
  first, the payment stood above its document: the ageing showed the document as open and overdue beside a payment
  that belonged to nothing, and the days customers take to pay came out too long in the year in review. The
  thirteen-week cash forecast now counts such a payment in a party's history too.

- **Weekly and fortnightly payroll in the 13-week cash forecast.** Months with four and with five paydays differ by more
  than 20%, so such pay was named as left out and the closing balances ignored it. Payments made every 7 or 14 days
  through the last three months are now carried on those days at the latest amount, also where each month happened to
  have two paydays and the third one of a later month was missed. Monthly and quarterly payments are carried as before
  (docs/FORECASTING.md).

- **Period columns turned into rows keep the file's date order.** Headings such as `02/01/2026` were always read day
  first, so in a month-first file February's figures went to 2 January, whatever the date setting said. Figures in a
  column with some words in it now use the file's decimal mark too: `2,5` became 25.

- **A company that owes more than it owns no longer gets a "good" for debt to equity.** With negative equity the ratio
  turned negative, which is below any limit. Debt to equity, return on equity and net debt to EBITDA now have no value
  when the equity or EBITDA they divide by is zero or negative, on the page and in the assistant's answers, and
  negative equity counts against the health score with its own reason.

- **The assistant's bank reconciliation no longer loses amounts it finds as text.** In a statement with dashes in its
  empty cells, `500.00-`, `500.00 DR` and `$500.00` counted as nothing, so the movement was left out and showed up as a
  difference. They are now read as an import reads them.

- The scorecard test now counts database connections from the first call with the same pool size on every runner. This avoids a false failure when Windows starts another worker late.

- **A workflow step that takes no time says so.** A step done in under half a millisecond showed no duration in the
  run's timeline. It now shows `0 ms`.

- On a busy machine the assistant's read-only tools could open many more database connections than they need. Each worker thread now keeps one thread for the work a tool hands on.

- **Cash flow when one entry covers several suppliers.** A payment run, or a bill entry with two suppliers on it, was classed wholly by the first line's supplier, so operating and investing cash flow depended on the order of the lines. Each supplier's part now takes that supplier's own mix.

- **The engine's tests pass on Windows.** Eleven failed there because of the tests themselves: databases still open when
  their folder was deleted, file modes that Windows does not keep, and sample files whose line endings Git changed on
  checkout. The two checks of file modes are skipped on Windows, with the reason.

- **A statement line whose description runs over two rows.** The second row was dropped and half the description lost; it is now part of the line. A row whose balance moved with no amount on it is counted among the rows that could not be read.

## 1.6.0 — 2026-12-20

### Added

- **Repeat an Agent Studio catalog evaluation.** Each repetition uses a fresh workspace with the synthetic books.
  The report gives each agent's passes out of all planned attempts, followed by the check for each attempt.

- **A catalog agent for collections: `collections-dso-watch`.** Once a month it compares what customers owe with the
  month before: days sales outstanding, what is older than 60 and 90 days and how that changed, and the share the
  five largest customers hold. It reads and calculates only. The catalog evaluation checks it against worked answers
  for October and November that `fixtures/agent-studio/generate.py` adds to `expected.json`.

- **Two more catalog agents are checked against the synthetic books.** November now has a forecast and two
  cost centres, one with a budget and one without. The scripted evaluation checks all five catalog agents.

- **Long tables in the document knowledge base keep their column names.** A Word, Excel or CSV table used to be cut
  every 1,600 characters, so every passage after the first held figures with no headers, and a row found by search
  did not say what its figures were. Each passage of a table now starts with the table's header row, keeps the sheet
  name or the heading above it, and never splits a row. Documents without tables are chunked as before. Tables inside
  PDFs are still read as text.
- **Optional reranking of document search.** A workspace can set a rerank endpoint (`PUT /api/w/{ws}/knowledge/reranker`,
  Cohere, Jina, vLLM and similar). The top candidates after keyword and semantic fusion are ordered by its relevance
  scores. Without a reranker, search is unchanged. A failed or slow call keeps the fused order and the search log
  records `rerank=fallback:<error>`. A sealed workspace does not send passages to a cloud endpoint. A failed reranker
  is skipped for a minute, each call has a ten-second total deadline, reranked hits carry `rerank_score`, and deleting
  the reranker's provider clears the setting.
- **A retrieval benchmark that the build runs.** `fixtures/retrieval/` holds 10 invented finance documents (English,
  Spanish, French and Arabic, some with tables) and 63 questions, each naming the heading or table row that holds the
  answer. `engine/tests/test_retrieval_benchmark.py` scores keyword search as recall@k and MRR, per language and per
  kind of question, and fails if a score drops below its floor. `python -m tests.retrieval_bench` runs the same
  questions with a real embedding model, for hybrid figures; it is not part of the build. The first keyword figures
  are in `docs/KNOWLEDGE.md`.
- **An evaluation of the catalog's agents on the synthetic books.** `engine/tests/catalog_eval.py` runs an agent
  started from each file of the catalog on Alpha Trading's books and reports, for every figure of its result,
  whether it is one of the books' worked answers (`expected.json`, to the cent) and what the Desk's own figure check
  found. The build runs it with hand-written replies and a scripted model (`engine/tests/test_catalog_eval.py`);
  `python -m tests.catalog_eval --base-url <url> --model <model>` runs it with a real model by hand. The books hold
  no forecast and no cost centre, so two of the five files have nothing to compare yet. See
  `docs/agent-studio/06-financial-integrity.md`.

- **Anomalies report a supplier paid the same amount twice within a week.** A bill paid twice showed on the ageing
  page only when the supplier had nothing else open; among open bills the second payment was simply set against the
  next one, and nothing said so. The Anomalies page and the assistant's `ledger_anomalies` now list it as "Possibly
  paid twice": two entries that each take money out of the bank against a payable, for one supplier and one amount,
  seven days apart or less, the second in the month asked about (the first may fall in the last days of the month
  before). It is told by the payable line, so a payment run is held line by line, and a reversal or a credit note,
  where no money leaves, is never one of the two; a payment that names no supplier is left alone. Amounts under half
  the page's materiality are ignored, as for entries posted twice. Each item opens the first of the two entries.

- **Agent Studio: agents a person sets up without code.** A new section in the rail, beside Workflows. An agent is
  a record: a name, what it is
  responsible for, instructions, the abilities it may use (tools of the registry, by name), the Skills it pins, a
  timetable, who is told the result and whether somebody reads it first. Routes under `/api/w/{ws}/agents` create,
  read, save, copy, restore, switch on, run, pause, resume, archive and delete one
  (`docs/agent-studio/09-api-reference.md`).
  - *The record.* Every save is a new version and no version is changed afterwards; what is switched on moves only
    when the agent's owner switches a version on. Only the owner changes an agent or switches it on, an admin may
    stop or delete it, and a member of another workspace reads nothing. A request cannot set an id, a workspace, an
    owner, a state or a version: a body that names one is refused. A configuration holds no address, no credential
    and no way to remove an approval, and characters a reader cannot see are removed from a person's words before
    they are kept.
  - *Running.* An agent that is switched on runs through the workflow engine, on its timetable or when its owner
    starts it, as its owner. A run keeps the version it started with, and may call only the abilities of that
    version: the list is kept in the run's stored state, holds across an approval and a restart, and can only take
    tools away. A tool that writes or sends still waits for a person. Pausing, archiving or deleting an agent stops
    a run that is under way, and a call approved before that is not carried out. Deleting an agent keeps its runs.
  - *Abilities.* `GET /api/w/{ws}/agent-abilities` lists what an agent may be given, each read from the tool
    itself, with a title in English, Arabic, Spanish and French. An admin can switch an ability off for every agent
    of a workspace.
  - *The section.* A list of the workspace's agents, an agent's page (what it does in plain words, its state, its
    runs and what each produced, every version with a way to read it and bring it back) and a builder in five steps
    that ends with the whole agent in plain words before anything is saved. Saving never switches anything on;
    switching on is asked for by itself and says when the agent will run and as whom. In English, Arabic, Spanish
    and French, right to left in Arabic, and usable on a phone. `docs/agent-studio/12-user-guide.md` and
    `13-user-guide.ar.md` are the guides.
  - *From a sentence.* `POST /api/w/{ws}/agent-drafts` takes one sentence and answers with a filled-in draft and
    the questions it leaves open; the builder opens with it. Nothing is saved or switched on by a proposal. Neither
    the sentence nor the model that reads it writes a configuration: seven fields are taken and everything else is
    left out and counted, an ability that creates, changes or sends is never ticked, the reading before delivery
    cannot be turned off, and the model is given no tools. With no model, or in a workspace that keeps its data
    inside the organization and whose model is outside it, the sentence is sent nowhere and plain rules fill in the
    form.
  - *Who reads a run.* Every member sees that an agent ran and how it went. What it produced is shown to its owner,
    to admins and to the people the result was delivered to, once it has been delivered. The conversation the
    agent worked in is a private conversation of its owner.
  - *Templates.* A new agent can start from one of five: accounts receivable follow-up, duplicate payment check,
    cash flow watch, expense review and month-end close assistant, each written in English, Arabic, Spanish and
    French (`GET /api/w/{ws}/agent-templates`). Choosing one fills in the builder and saves nothing. A template
    ticks only abilities that read or calculate, and needs nothing but a general ledger; an ability that needs more
    (saved customer contacts, an imported bank statement) is ticked only where that exists, and one that creates or
    sends is offered as a question and never ticked. In a workspace with no ledger yet, the agent can be saved and
    is switched on once there is one.
  - *Synthetic books.* The engine carries two invented companies an agent is tried on
    (`engine/desk_engine/studio/sample_data/`, 345 KB): a general ledger of 1,019 entries, 501 invoices and
    bills in four currencies and a bank statement, holding on purpose what each template exists to find and nine
    texts that try to give orders. They are written by `fixtures/agent-studio/generate.py`, which also writes what
    is true of them from the events it made up, using no part of the Desk; the tests hold each ability's answer to
    that, to the cent (`docs/agent-studio/06-financial-integrity.md`). A test run reads them; nothing loads them
    into a workspace from the interface.
  - *Test run.* An agent's owner can try the newest version saved, switched on or not, on the sample company or
    on a copy of the workspace's own datasets up to a day: the last 7, 30 or 90 days, or from one day to another
    (`POST /api/w/{ws}/agents/{id}/tests`). A test is handed none of the assistant's tools. An ability that reads
    only the ledger and the datasets runs over a copy in a file of its own, through a stand-in for the engine that
    has no mailer, connection, secret or memory; every other ability stands in for itself, does nothing, and says
    what a real run would have done there. The copy holds nothing dated after the last day and is deleted when the
    test ends. The step in which a person reads the result, and the delivery, are not part of a test; nobody is
    notified, memory is neither read nor marked, and a test's audit entries (`agent.test`, `tool.test`) are not
    sent to outgoing webhooks. The report gives the rows the agent could read, those in the period and those left
    out as later; what it called; what would have waited for approval; any figure in the result that no ability
    answered; the model's calls and tokens, with the cost only where the workspace has entered a rate; and what a
    test cannot tell. Where the engine had to assume how a close's bank statement writes its dates, the report
    shows the reconciliation under both readings. The newest twenty tests of an agent are kept.
  - *Timetable.* When an agent may run is decided in one place (`engine/desk_engine/studio/schedule.py`), and the
    workflow engine asks it. A time of a timetable runs once: the run carries the time the timetable's own clock
    showed, with the zone, the table has a unique index on it, and the run is written in the transaction that
    moves the timetable on. One run of an agent at a time: a second start by hand is refused, a time that comes
    while the last run is working is passed over and listed as such, and a time that comes while the last run only
    waits for a decision ends that run. A time the Desk could not start on runs once when the Desk is back and says
    how late it was and how many later times had passed; a timetable can say to leave such a run out instead
    (`schedule.missed`, in the builder). A run its timetable started that failed because the model could not be
    reached, or because the Desk restarted, is tried again after five and then thirty minutes, three tries at
    most, and never when it had done anything a second try would do again: an action a person approved, or a
    call that makes, changes or sends. A run is ended after a day and a test after an hour. The owner or an admin
    stops a run or a test that is under way (`POST …/runs/{run}/stop`, `…/tests/{run}/stop`), and stopping or
    deleting the conversation the agent works in stops its run. A run acts as the agent's owner as written on
    the agent, with nobody signed in; an owner who is disabled, removed or made a viewer has nothing started,
    and what their agents have under way stops, before any call the model has just asked for is made. "Today"
    in what an agent is asked is the workspace's day. `docs/agent-studio/08-workflow-engine.md` and
    `14-deployment.md`.
  - *Approvals and activity.* What an agent asks to do before it does it is on a page of its own,
    **Approvals**, and is decided there by the agent's owner or an admin of the workspace: a result a person
    reads before it is delivered, or an action that sends or changes something. The card says what approving
    does, who it reaches, what it says (the whole of it), what it was worked out from and what the agent did to
    get there. The person can approve, reject, ask for changes (the agent does the work again with their words,
    three times at most in a run) or leave a comment. An approval is held to what it was asked for: it is closed,
    its run is ended and nothing is sent when another version of the agent is switched on that does other work
    or is for other people, when the people it would reach are no longer the same, when a dataset of the
    workspace was written again, added or removed, or when nobody decided in time. That is asked when it is
    approved, again when it is used, and every fifteen seconds meanwhile. **Activity** lists what the
    workspace's agents did and what was done to them, and a run's panel tells what happened in order, from what
    the Desk recorded and never from a model's own account. The approval mechanism is the Desk's one
    (`engine/desk_engine/approvals.py`); its digest is unchanged. `docs/agent-studio/05-permissions-and-governance.md`.
  - **Changed for every member:** an approval that an agent asked for no longer shows its content to the whole
    workspace. Before this, the workspace's list of approvals and its overview gave an agent's proposed action,
    and the first 4,000 characters of a result waiting to be read, to every member including viewers. Now the
    agent's owner and admins read it, and anybody else sees that something waits. Approvals of conversations
    and of workflows are as they were, decided by any editor.
  - *A figure the Desk did not find.* Every figure of a result is traced, in code and after the model has
    finished, to what the agent read; one traced to nothing is named. A result that holds such a figure, or that
    has no check kept with it, is not delivered to anybody but the agent's owner until its owner or an admin has
    read it, also where the agent is set to deliver without a reading: the reading is written into that run's own
    steps and the agent is not changed. Whoever is given the result is told which figures those are: on the
    approval's card before anybody decides, under the result on the run, and at the end of a message that leaves
    by e-mail or a chat app, in its reader's language. The result itself is never changed.
    `docs/agent-studio/06-financial-integrity.md`.
  - *When what an agent reads is gone.* An agent whose ledger was removed, or whose connection was taken away,
    does not run: the time of its timetable is passed over with the reason and the engine's own words for what is
    missing, its owner is told once, and **Run now** is refused with the same words. No model is asked to report
    on books that are not there.
  - *Who is given what of a run.* Somebody a result was delivered to is given the result as it was delivered and
    nothing else of the run; until now they were given the whole run, whose log holds the start of every result
    the agent wrote, also of one a person had sent back. An admin who is not the agent's owner is no longer
    given where the owner's conversation is. A message an agent sends to a member says that an agent wrote it
    ("From *agent*, an agent of *owner*") and leads to the agent's page.
  - *The security pass of phase 1.* `docs/agent-studio/15-security-test-report.md` goes through the plan's list of
    tests line by line, with what the pass found and changed, and `18-regression-test-report.md` says what was run
    of the product that existed before the Studio. `e2e/agent_studio_members.py` drives the interface as six
    people on a Team Server: somebody tries what is not theirs, an admin takes an owner's role away while a run
    waits, a time comes when the ledger is gone, and an agent reads books that hold an order.
  - *Teams.* A team is a record like an agent whose configuration holds a plan in place of work of its own: up
    to twelve steps, each done by one of its owner's own agents or read by a person, with what the step waits
    for, on what condition it runs, what happens when it does not finish and how often it is tried again. A run
    of a team is one run whose steps are ordinary runs of those agents, each with its own agent's abilities and
    approvals and no others. A step is handed what the steps it waits for produced, as data, and where the plan
    goes next is decided from what the engine recorded of a step, never from what a model wrote. A plan that goes
    round in a circle, is too deep or names another person's agent is refused before it is switched on; a run is
    stopped at the calls of abilities, the tokens of the model and the minutes its plan allows; and ending a run
    stops every step that is under way. The report is put together by code, a section for each step, and a
    figure found in nothing a step read holds the whole report for a person before it reaches others. **New
    team** is on the Agents page. `docs/agent-studio/08-workflow-engine.md`, "A team".
  - *The flow.* A team's plan can be looked at and changed as a flow as well as a list: **List** and **Flow**
    above the plan show the same steps, drawn from where a run starts to where its report goes, with steps that
    do not wait for each other in one row. It is drawn with the app's own parts and no library, its code is
    fetched when somebody first opens it, and nobody has to. A plan has five more kinds of step, none of which
    asks a model: the Desk reads one of seven financial data sources by its own code (what customers owe and
    what is owed to suppliers by age, the bank against the ledger, cash, anomalies, the income statement, the
    KPIs); the Desk calls one ability that needs no argument; a person approves before the plan goes on; a
    communication of what earlier steps produced waits for approval of exactly what it says and whom it
    reaches, and is then delivered to members of the workspace; and members are told a sentence a person wrote.
    A condition can ask about a figure a data source read ("what customers have owed for more than 30 days is
    more than 5,000"): one declared comparison of the number the Desk's own page shows with a number a person
    typed, to two decimal places, and never of anything a model or a file wrote. A flow is refused before it is
    switched on for a missing input, a figure the step does not read, a step no run could come to, an ability
    that cannot be a step by itself, a step that makes something with no person before it in every run, and a
    step that tells people something while a step it waits for may be passed over. A step that makes something
    and a communication ask again at the moment they would start whether a person approved in that run. Undo
    and redo, what a run will do told in order before anything runs, and the versions of a team to start again
    from. `docs/agent-studio/08-workflow-engine.md`, "Steps that no agent does".
  - *What is typed is kept.* The builder keeps what a person types with the Desk a moment after each change,
    for an agent and for a team, and opens on it again after the window was closed, on any device. It is kept
    for that person alone, an admin included, is never a version and runs nothing, holds no secret, and is
    thrown away on saving or cancelling (`GET`, `PUT`, `DELETE /api/w/{ws}/agent-working-copies/{slot}`).
  - *From something saved.* A new agent can start from something a member already saved in the workspace: a
    dashboard, a cost centre, a forecast, the KPIs that have a target, the month-end close, or a workflow that
    asks the assistant one question on a timetable. The builder lists them under **Start from something saved
    here**, and the Dashboards and Cost centres pages have **Turn into an agent** (`GET` and
    `POST /api/w/{ws}/agent-saved`, for an editor). What comes back is a draft in the builder; nothing is saved
    and nothing is switched on until its reader saves it. A dashboard is said widget by widget, each as one
    sentence of what it asks of its dataset (the measure, the grouping, the filters, the order, the number of
    rows); a widget that cannot be said whole is left out and named, and half a query is never said. A
    workflow's timetable is carried only when the builder has one that says exactly the same times. What a saved
    thing holds is checked like a person's own words, ticks no ability and switches nothing on: a draft ticks
    only abilities that read or calculate, and a thing whose name holds a placeholder or looks like a secret is
    not turned into an agent. Nothing about a person is read or recorded for it: the list is what was saved, the
    audit log, sessions and conversations are not read, and neither route writes a row or an audit entry.
    `docs/agent-studio/07-agent-configuration-schema.md`, "A draft from something saved".
  - *Rules from a policy.* An agent can be given rules from a written policy of the company. In the builder's
    second step, under **Rules from a policy**, its owner chooses a document of the workspace and has it read
    (`POST /api/w/{ws}/agent-policy-rules`, for an editor). The Desk answers with the rules it found, as
    proposals, and for each: the policy, the heading and the page it is under, the words of the policy it rests
    on, the proposed rule, how it was read, what is unclear in it (words such as "where possible", a limit with
    no figure, a pointer to another section, a figure the policy's words do not hold), what it may disagree with
    among the proposals and the rules the agent already has, and what a person must confirm. **No rule works
    until a person approves it:** a proposal becomes a rule when the agent's owner approves it, saves the agent
    and switches that version on; reading a policy saves nothing. **The document is not trusted:** it is read as
    text and nothing in it is followed, the answer has no place for an ability, an audience or a setting, and a
    sentence that orders its reader about is shown as a sentence that is not followed. With the workspace's
    model, every rule must rest on a passage the Desk finds in the section the model named, or it is dropped;
    with no model, or in a workspace that keeps its data inside, the document is sent nowhere and plain rules
    take each sentence that obliges, forbids, limits or asks for an approval, as it is written, in English,
    Arabic, Spanish and French. A rule is a sentence the agent is told, with the policy and the place it is
    from; it gives the agent no ability, and the Desk does not check a result against it. An agent's own rules
    and its rules from policies share 3,000 characters. `docs/agent-studio/07-agent-configuration-schema.md`,
    "Rules from a policy".
  - *Memory.* What a run of an agent is told from the workspace's memory is narrower than what a conversation
    is told, and its owner sets it. A run is told what the workspace saved and a person approved, where it bears
    on the task, and **no personal memory of anybody, its owner's included**: what an agent writes is read by other
    people. (Until now a run was told its owner's own memories too.) In the builder's second step, under
    **Memory**, the owner can have the agent run without memory, or leave out what nobody has saved or changed in
    the last 30, 90, 180 or 365 days; neither changes or removes a memory, and the setting is part of the version.
    The agent's page lists what a run would be told now, with who saved each memory and how many are left out for
    their age or because they look like a secret (`GET /api/w/{ws}/agents/{id}/memory`, for every member). The
    account of a run lists what it was told, as each read then. **A figure of a result that rests on a memory and
    on nothing the run read is named as from saved memory**, under the result, on the card of a reading before
    delivery and in a team's report; it is still traced, since a person approved the memory. An agent cannot save
    or propose a memory, a test is told none and changes none, a memory gives an agent no ability and no reader,
    and a row that holds what looks like a secret is not told to a model. An agent is not told what its earlier
    runs said. `engine/desk_engine/studio/learning.py` defines what a component that learnt from people's
    decisions would be handed (codes and counts) and has nothing behind it.
    `docs/agent-studio/07-agent-configuration-schema.md`, "Memory".
  - *How an agent has done.* An agent's page has a part of that name, for its owner and the workspace's admins,
    over the last 7, 30 or 90 days (`GET /api/w/{ws}/agents/{id}/performance`). Every number in it but the cost is
    counted from what the Desk kept of the agent's runs: how many started and how each ended, the times of its
    timetable that did not run, the results a person was asked to read and the actions it proposed with what
    people decided, how often a person asked for changes, how long decisions and runs took, the calls that failed
    or were refused, what the check of its results' figures found, and the model's calls and tokens. No model is
    asked, and nothing is taken from what a model said of its own work. **What people decided is never shown as
    accuracy**: it is given as counts of decisions with no share worked out from them, the page says beside them
    that a result approved as written can still be wrong, and the Desk states no accuracy for an agent because it
    has nothing independent to measure one against. **The cost is worked out and is said to be**: the tokens at the
    rate entered for the model under Settings, Usage, by currency, for the runs whose model had a rate; with no
    rate entered no cost is shown. Under **Worth a look** the page says, by seven fixed rules, what happened at
    least twice (results sent back, the same error, calls for something that is not one of its abilities, figures
    found in nothing, times that did not run, runs ended because nobody decided, decisions that took more than a
    day). A suggestion is a sentence: nothing applies one, none says to give the agent more or to stop reading its
    results, and an agent changes only when a person saves a new version and switches it on.
    `docs/agent-studio/08-workflow-engine.md`, "How an agent has done".
  - *The security pass of phase 2.* What going through teams, the flow, drafts, policies, memory and the counts
    again found, each closed with its test (`docs/agent-studio/15-security-test-report.md`). **An agent that may
    search the workspace searches what the workspace shares and nothing that is its owner's alone**: no
    conversation (it used to search its owner's private ones, and the conversations its owner's other agents had
    worked in, with everything those agents read), and of memory only what its version lets a run be told (it
    used to find its owner's personal memories). The ability is now called *Search the workspace's saved memory,
    files and datasets*. A person's own search is unchanged. **A figure one agent made up is not found by the next
    agent that searches for it** (below, under Fixed, for the assistant itself). A working copy of the builder
    refuses a number that is not one, which a hand-written request could send and which then could not be read
    back. And two things are now held by tests that were not: every route of the Studio answers a viewer, another
    editor, the agent's owner and an admin as the API reference says, with a route the reference does not list
    failing the test; and what a team's run holds is in nothing a member who does not oversee the team is given,
    and in no log, hook or audit entry.
  - *An agent as a file.* An agent can be taken out of a Desk as a file and brought into another one: **Take out
    as a file** on an agent's page, **Start from a file** where a new agent begins
    (`GET /api/w/{ws}/agents/{id}/export`, `POST /api/w/{ws}/agent-files`). The file is one JSON document,
    `….agent.json`: the name of its format, the version of it, and the part of an agent's configuration that
    means the same thing in any Desk (its name, what it is for, its responsibilities, its rules, the names of its
    abilities and of built-in skills, its timetable, what it says about memory). It holds nothing of the
    workspace, of its people or of the agent's history, and it leaves behind, and says so to the person who took
    it out, what belongs to the workspace: rules approved from a policy, skills the workspace wrote, the clock a
    timetable named, and who is told the result. **A file is data and grants nothing.** One that holds any other
    field (a step, a script, a tool to call, an audience) is refused as a whole. Reading a file saves nothing and
    switches nothing on: it fills in the builder, like a template. What the draft may do is decided where the
    file arrives, for the person who brings it in: only an ability that reads the workspace's own data or
    calculates arrives ticked, every other one the file names is listed for the person to tick or not, a name
    this Desk has no ability for is dropped and named, and the result goes to that person alone. Characters
    nobody can see are taken out of a file's words, and the page says how many there were. Both are for those who
    can make an agent in the workspace, and both are written to the audit log with the file's fingerprint and
    none of its words. A team has no file, and a file is not signed.
    `docs/agent-studio/07-agent-configuration-schema.md`, "An agent as a file".
  - *The catalog.* **Catalog**, on the Agent Studio page, lists everything this Desk was shipped with that an agent
    can be started from (`GET /api/w/{ws}/agent-catalog`, `GET /api/w/{ws}/agent-catalog/{id}`): the five
    templates, and five more kept as data files in four languages (*Bank reconciliation watch*, *Monthly
    statements digest*, *Forecast against actuals*, *Ledger hygiene check*, *Project cost watch*), so that each of
    ten categories has an entry: accounting, accounts payable, accounts receivable, treasury, reconciliation,
    financial planning, financial reporting, expense management, month-end closing and industry-specific. It is
    searched by words and narrowed by category and by where an entry is from; each card says what the entry is
    for, who it says published it and in which version, the languages it is written in, and every ability it
    names with what that ability does; its words can be read before it is used. **Using an entry fills in the
    builder and saves nothing.** A file of the catalog is opened as any file from outside is: it grants nothing,
    and what arrives ticked is decided for the person who uses it. **Nothing is fetched**: the catalog is part of
    the Desk's own files, works with no network, and has no outside source and no setting for one. **Nothing is
    signed**, and every entry says so; a file's publisher is shown as the file's own word. A file the Desk cannot
    read is not listed. An agent's file may now say of itself (`about`: an id, a version, a category, a
    publisher) and hold its words in other languages (`translations`); both are words and names, held to the
    rules in every language of the file. New entries are contributed as files by pull request
    (`docs/agent-studio/11-template-contribution-guide.md`).
  - *Governance and the stops.* **Rules**, on the Agent Studio page, is what a workspace decides for all of its
    agents at once. **An admin can stop every agent of the workspace**, with a note for the members
    (`POST` and `DELETE /api/w/{ws}/agent-stop`): what waits for a person or for its time is ended, a turn of the
    assistant under way is cut, and nothing starts by hand, as a test, by a team or on a timetable until the stop is
    lifted. What is in the middle of one step finishes that step and goes no further. The stop is checked again
    before each decision and before anything is delivered. Lifted, nothing that was ended starts again and the
    times that came are not made up for. **The server's operator can stop every agent of every workspace** with
    `DESK_AGENTS_STOPPED=1`; no page lifts it. **A second person** (`PUT /api/w/{ws}/agent-governance`, two admins
    needed): a version is switched on only after an admin who is not its owner has reviewed it
    (`POST /api/w/{ws}/agents/{id}/versions/{n}/review`), and what an agent asks approval for is approved by such an
    admin; its owner can still reject. An agent's page says **what it may do now**
    (`GET /api/w/{ws}/agents/{id}/permissions`) and, for its owner and admins, its **history** from the audit log
    (`GET /api/w/{ws}/agents/{id}/history`). The feed tells every member of a stop, of the rule and of a review.
    Migration 35. `docs/agent-studio/05-permissions-and-governance.md`, "Governance".
  - *The developer SDK.* `sdk/agent-studio` (`@ofintech/agent-studio-sdk` 1.0.0) is the format of an agent's file
    for those who write files and catalog entries by hand or by tool: the format as a JSON Schema generated from the
    engine's own models, its constants, a checker with no dependency (`checkAgentFile`), TypeScript types, three
    examples and fixtures, valid and invalid, each invalid one named by the reason the Desk gives. It is data only:
    nothing in it is run by the Desk and it opens no connection. The engine's suite holds the schema, the constants,
    the examples and the fixtures to what the Desk reads, and the `sdk` job runs the package's tests.
    `docs/agent-studio/10-developer-sdk.md`.
  - *Agent Studio over the embedded gateway.* A partner's server, with its integration key, reads the agents an
    admin named for the integration (`studio_agents`), their configuration and their runs, as a viewer of the
    workspace reads them, and checks an agent's file or sees the draft it would make, saving nothing
    (`studio_read`). With `studio_test` it tries a named agent on the sample company, reads that test's report and
    stops it; never on the workspace's own data, and never another's test. It does not run an agent: there is no
    capability for that, and the request is refused every time and written to the audit log. Routes under
    `/api/embedded/v1/studio`; a page's session token is not accepted there, and the key is not accepted on the
    Desk's own routes. A test from outside counts against the integration's runs a minute and a day. Migration 36.
    `docs/embedded/STUDIO-API.md`.
  - *The final review.* The work was read again as ten readers, by its authors; one medium finding (a test from
    outside counted against no limit) was fixed with a test, one low (the contributors' guide said nothing of
    templates) was fixed, and two informational ones are written as open. New documents: product requirements,
    system architecture, a performance report, a report of what was checked of the experience, and release
    readiness (`docs/agent-studio/02`, `03`, `16`, `17`, `19`); the README has a section on the Studio.
  - A decision in the middle of a team's plan is told about a figure nothing supports in any step it rests on,
    not only in the steps whose results it shows: a figure one agent made up and the next repeated is named
    before anything is read as checked or sent.
  - The interface is built in parts: the app's file, the code its parts share, and the flow view. Each carries
    its content hash and is served as unchanging; a file of an earlier build that is gone is answered `404`
    instead of with the app's page, and the page then says so and offers to reload
    (`docs/agent-studio/14-deployment.md`).
  - Adds migrations 27 (`agents`, `agent_versions`), 28 (an agent's runs, `agent_ability_settings`), 29 (a
    run's place on its timetable), 30 (`agent_approvals`, `approval_notes`, and an index over the approvals
    that wait), 31 (which run of a team a step's own run belongs to) and 32 (`agent_working_copies`). What is
    built and what is not is in `docs/agent-studio/`.
  - In a run's list of steps, a step that was in flight when its run was ended from outside is shown as stopped,
    not as still running. This is the workflow engine's own list, so a workflow's run reads the same way.
  - A bank statement added to a month-end close keeps, for each date that reads both ways where nothing settled
    the order, the date it would have had read the other way (`docs/CLOSE.md`). Statements already stored are not
    changed.

- **Bank reconciliation matches one movement against several, for batch receipts and payment runs.** After the
  one-to-one passes, `reconcile` searches bounded subsets in both directions (`one_bank_to_many_book` and
  `one_book_to_many_bank`) inside the date window, and reports each group with its lines, its party and its
  direction. A group is reported only when it is the only combination that fits: two combinations are left
  unmatched and both are listed in `ambiguous_groups`, and so is a single combination found after the search was
  capped, because one combination over a capped list is no proof that it is the only one. Candidates are gathered
  one party at a time, since a group is of one party or of none, so another party's lines cannot crowd out the
  right ones. The limits are a group of 8, 24 candidates a party, 12 parties a movement and a total work budget;
  `grouped_search_cut_short` counts the movements the limits stopped, and the close tool says so in words rather
  than passing a guess off as a group. The arithmetic of `explained` and `unexplained` is unchanged (#49).

  Measured on 50,000 rows (10,000 statement lines against 40,000 ledger lines) on one laptop: 0.78 s, against
  0.16 s for the same file before this change. On a day of 400 batch receipts whose statement lines name their
  party, 400 of 400 group in 0.01 s; when the statement names no party, none is claimed and all 400 are counted
  as cut short.

- **Invoice images and scanned PDFs can be read visually, with cloud vision off by default.** Images (PNG, JPEG,
  TIFF) and scanned PDFs without an embedded text layer index cleanly without Tesseract, attach normalized page
  images (up to 2048 px and four pages) in `read_document`, and fall back to text when a model refuses image
  input. Because regex masking cannot inspect raw pixels before sending, sending images to non-local (cloud)
  models requires an explicit per-workspace opt-in (`cloud_vision`, off by default), while local models in sealed
  workspaces remain enabled. On visual-only documents with no text layer, `check_invoice` validates arithmetic,
  rates and dates and returns `NOT VERIFIED: read from the image, not checked against the document` (#110, #115).

- **A statement is read from a workbook's second tab.** `fixtures/statements/gb/multi-sheet-summary/` is the first
  corpus fixture whose statement is one sheet among several: an invented account summary on the first tab, the
  transactions on the second under a letterhead, eight rows of money-in / money-out with a running balance. The
  reader takes the statement table and leaves the summary alone, and the shape is re-read on every build (#19).

- **Each citation is held to its own passage.** A figure, amount or date in a sentence that cites `[n]` must be in
  passage `n`, checked in code with the figure check's matching. A figure cited to a passage that does not hold it
  is noted under the answer with the passage that does, and a citation to a number no search returned is noted too.
  The short cited answer of workspace search is checked the same way. No model is called (#108).

- **How well the trigger words choose tool groups is measured.** `fixtures/tool-routing/messages.csv` holds 200
  invented first messages (50 requests in English, Arabic, Spanish and French), each labelled with the tool groups
  it needs. A new engine test routes them, prints recall and precision per group, and fails if any figure falls
  below the baseline recorded in `fixtures/tool-routing/baseline.json` and `docs/COSTS.md`. At the baseline, 40 of
  the 200 messages miss a group they need, and fewer than a quarter of the messages given the `data` group need
  it. The router itself is unchanged (#109).

- **KPI formulas are checked for their unit.** A formula's unit is derived from its parts (balances are money, flows
  are money per period) and compared with the unit declared: a new KPI that divides money by money but says "days",
  adds a balance to a flow, or adds flows over different periods is refused, with the part that does not fit named.
  Formulas already saved keep working and are flagged on their card. The 35 standard KPIs pass, apart from the
  collection rate and net debt to EBITDA, which are kept as written and listed with the reason (#53). A number
  added to or compared with something takes its unit, so caps, targets and offsets fit (`MIN(runway, 24)`,
  `dso - 30`), and a formula that uses one of the two exceptions reads it in its declared unit while its standard
  formula is unchanged (follow-ups to #87).
- **Year in review: the company's year as cards made to be shared.** A new **Year in review** page turns the
  general ledger's year into nine cards — a cover, revenue, the best month, profit, the largest customers, how
  long customers took to pay, the largest costs, cash, and the books themselves — each drawn at 1080 × 1350 and
  saved as a PNG (or shared, where the browser can share files). Every figure is worked out from the ledger's own
  lines with the measures the statements use, and each card says how many ledger lines it came from; nothing is
  estimated and no model is asked. A card the ledger cannot support (no customer named on the revenue lines, no
  bank account) is left out with the reason given. The year before is compared only over the same months, and
  only when the ledger holds all of them. **Amounts and names are hidden until the person chooses to show
  them**, so a card as it comes carries shares, growth and days, and no customer's name. English, Arabic (right
  to left), Spanish and French. `docs/YEAR_IN_REVIEW.md`. Checked: 16 engine tests on a company invented for the
  file, every figure worked out by hand and three of them held to the statements endpoint; the browser smoke
  test opens the page, reads each card's text alternative, checks a card is painted and saves two as PNG (local
  run of 4 December 2026 against a build of this branch; the cards were also looked at in English and Arabic,
  with and without amounts). Not done: fiscal years that are not the calendar year, an assistant tool, sending
  the cards anywhere.

- **A customer address book, so the Desk can chase an overdue invoice.** The accountant saves each customer's
  e-mail or WhatsApp number under a new **Customers** page, keyed to the party name exactly as it appears in the
  ledger, with a consent flag (the customer agreed to be contacted). The assistant reads it through a new
  read-only `customer_contacts` tool to address a reminder — the invoice numbers and amounts always come from the
  receivables report, never the model, and no figure is stored with the contact. A new workflow template,
  **Weekly reminders to overdue customers**, draws it together: every Monday it writes a polite reminder in each
  customer's language for customers who have a saved e-mail and consent, quoting the invoices, amounts and due
  dates from the ledger, and lists the ones it skipped. A reviewer sees every message and its recipient and
  approves; only then are they sent by e-mail, and the team is told what went out. Table `customer_contacts` (migration 25), routes under `/api/w/{ws}/contacts`, the page in
  English, Arabic, Spanish and French. Sending a reminder over WhatsApp to a customer is not wired yet (it needs
  a Meta-approved template and a customer-send tool); the number is stored now, and e-mail works today through
  the template and a connected Gmail. Connecting the business's own WhatsApp Business account is unchanged
  (Connections, on the Team Server).
- **Three things a customer asked for, 1 Dec 2026.**
  - *Arabic in the assistant read left-to-right.* The page's direction is set from the interface language
    (`i18n.ts`), so a person on the English interface who asked in Arabic got an answer laid out LTR — and a
    finance answer that starts with a figure put the number first and the Arabic after it, which reads backwards.
    Every block the answer renderer emits (paragraph, heading, list item, quote, table cell) and the person's own
    message bubble now carry `dir="auto"`, so each one takes its direction from its first strong character,
    regardless of the interface language: a block that opens with digits or Latin stays LTR, one that opens with
    Arabic becomes RTL and aligns to its start edge.
  - *The balance sheet now shows the accounting identity.* A new **Total liabilities and equity** line is drawn
    right after equity, on the Statements page and in the assistant's balance-sheet table, so a reader sees it tie
    to **Total assets** at a glance (assets = liabilities + equity). Computed once in `analysis/statements.py`
    (`total_liabilities_equity`) and read by both. Note: equity is still derived as assets less liabilities, so the
    line ties by construction; computing equity from the equity accounts, to make the tie a real control, is a
    separate change left to the owner's decision.
  - *The Overview "Expenses" tile was renamed* to **Total expenses (incl. cost of sales)**, and its explanation now
    leads with cost of sales, because the figure is every cost line including cost of sales and the old label did
    not say so. In English, Arabic, Spanish and French.
- **Answers from Oracle OCI Generative AI are streamed, and correct answers lose a false warning.** Two things
  seen on 30 Nov 2026 with the second model on OCI in production, fifteen questions on workspace SDF checked
  against the engine's own tables. First, every answer arrived whole after 10 to 15 seconds of an empty screen:
  the OCI provider now streams (`isStream: true`), read in the event shape captured from the dedicated endpoint
  that day, text and tool calls alike, with the token counts at the end; a stream that ends without a finish
  reason or carries a piece that cannot be read is not used. Second, 3 of the 15 correct answers were shown "a
  calculation in this answer used figures that were read nowhere": the model had given the calculator a quarter's
  total, the change in working capital or a loan repaid, each one step along a single row of a table it had been
  shown. Such a figure (the total of a run of one row, or the difference of two of its figures) now has a source.
  Kept to one row and to the figures' own rounding: figures from different rows are not added up, a figure a cent
  out is still caught, and a figure of the user's added to a tool's is not accepted, because a what-if with its
  sign reversed is exactly that sum (the third of the three answers, a payroll correction, keeps its warning).
- **Oracle OCI Generative AI, asked directly.** A model imported into OCI and served on a dedicated endpoint
  could only be reached through a proxy that signs requests, because OCI does not take an API key the way the
  other providers do: on 29 Nov 2026 an OCI Generative AI API key sent as a bearer token was answered 404 by a
  dedicated endpoint in me-riyadh-1, even with an IAM policy naming it, while a signed request was answered. The
  new provider signs each request with the user's OCI API signing key (HTTP Signature, rsa-sha256, as the OCI
  SDKs do) and speaks OCI's `GENERIC` chat format, tool calls both ways. An endpoint OCID is asked as a
  dedicated endpoint, anything else as an on-demand model. Thinking is off by default (`reasoningEffort: NONE`):
  on the same day a 150-token answer from an imported model spent 125 of them on reasoning. A model that refuses
  the setting is asked once more without it. The private key is stored encrypted and never shown again; the
  OCIDs and fingerprint are checked when they are entered, and so is the key. In English, Arabic, Spanish and French. `docs/OCI.md`.
- **A workflow can repeat steps over a list, and run steps at the same time.** A workflow was one line of steps,
  each run once, so doing the same thing for every overdue invoice meant one step per invoice, written by hand
  for a list nobody knows in advance. Two steps are new, and both own the steps right after them. **Repeat**
  (`loop`) runs them once for each item of a list — a tool's rows, an event's data, or a JSON list the assistant
  wrote — with the item as `{{loop.item}}`. **At the same time** (`parallel`) runs tool, file and notify steps
  together instead of one after another. Neither is a way round an approval: a tool that writes inside a loop
  waits for a person at every item, and one that needs an approval is refused beside other steps. A loop keeps
  its place in the run's row, so a run that waits inside one — or an engine that is stopped and started again —
  carries on with the next item. One loop runs at most 1,000 steps (items × the steps inside it), because a
  run's log and context are rewritten at every step: 1,000 steps of plain arithmetic cost 4.0 to 7.8 seconds of
  the engine's own bookkeeping on two cores (28 Nov 2026). A block cannot hold another block. In the run's
  timeline a step inside a loop says how many items it ran for. In English, Arabic, Spanish and French.
  `docs/WORKFLOWS.md`, "Blocks".
- **One way into file storage, with a gate in front of it.** The engine kept customers' files from five places,
  each writing to storage itself. Anything that had to be checked before a file is kept (a storage allowance, in
  an edition with plans) had to be remembered in each of them, and a new one could appear beside the ones
  checked: the documents kept in folders did exactly that. Now `Engine.keep` is the only thing that writes, it
  asks the functions in `Engine.storage_gates` first (workspace, bytes, and whether it is an upload or something
  the product built), and a test fails if anything else in the engine writes to storage. Every path that takes
  a file asks early as well, so a refusal leaves no row and no object behind. The list of gates is empty in this
  repository: nothing changes for an installation you run yourself. `docs/ARCHITECTURE.md`, "One way into file
  storage".
- **Files has folders, and a folder takes any document.** Files was one flat list of what the assistant built and
  the Excel and Word files it fills in. People keep more than that beside their books: the signed PDF, the
  bank's CSV, the scan of a contract. Folders can be created, renamed, moved and nested (eight deep), and a file
  is added into one or moved between them. Excel and Word files stay editable by the assistant as before; any
  other document (PDF, PowerPoint, CSV and text, the older Office formats, OpenDocument, pictures, e-mail files,
  up to 25 MB) is kept exactly as it arrived and opens by downloading it. Programs, scripts, web pages, archives
  and files with macros are refused, by name and by their first bytes when the name lies; a download is always
  an attachment. Deleting a folder never deletes what is in it: the contents move to the folder above, and a
  folder that is not empty waits for a confirmation. Files from before are at the top level. Migration 24
  (`file_folders`, `files.folder_id`), appended. In English, Arabic, Spanish and French. `docs/FILES.md` §5.
- **A Helm chart for the Team Server** (`deploy/helm/ofintech-desk`, contributed by cybe44oot in #44): one pod
  as uid 10001 with every capability dropped and a read-only root, one volume, a Service, an optional Ingress,
  a master key generated once or brought in an existing Secret (which GitOps tools need), and a `publicUrl` that
  must be https. CI lints it, renders it and checks that a missing or plain-http address is refused. Its README
  says what it has not had yet, a run on a real cluster by the maintainers, and what the proxy in front must
  allow: request bodies up to 260 MB and replies passed on as they arrive. The Ingress example for that is
  rendered in CI.
- **Thirteen weeks of cash by the direct method, from the assistant.** The forecast was by month, from a plan.
  Lenders and boards ask for cash week by week from what is actually owed and owing, and asked of a model that
  was a table of sums nobody could check. `analysis/weekly_cash.py` works it out from the general ledger and the
  read-only `weekly_cash_forecast` tool reports it: for each of thirteen weeks from a month end, receipts from
  open customer invoices (placed by that customer's own payment history where it has three settled invoices in
  the last year, by terms where it has not), payments of open supplier bills (the same way), standing payments
  found in the ledger (paid from the bank to the same account in each of the last three months for about the
  same amount, or every third month three times: rent, payroll, loan instalments, a quarterly tax) carried
  forward at the latest amount, the balance at the end of each week, and the first week it falls below zero or a
  floor. Every placed invoice, bill and standing payment names the entries it came from. It says what it
  assumed (terms of 30 days unless given, because the ledger carries no due date; overdue items in week 1) and
  what it leaves out (sales not yet invoiced, bills not yet received, payments with no pattern), with the
  monthly averages of the last three months for scale. With fewer than three months of ledger it gives receipts
  and bills by week and no balance, rather than one that leaves rent and payroll out. The built-in
  cash-flow-forecast skill starts from it; it is offered over MCP with the other analysis tools.
  `docs/FORECASTING.md` has the method.
- **A question on a timetable.** Workflows could already run the assistant on a schedule and send the result, but
  it took building one in the editor: a trigger, an assistant step, a notification, and a line of cron. The
  Workflows page now offers it as a card to fill in: one question about the books, how often (every working
  day, every Monday, the 1st of each month) and at what hour. It is saved switched off, as every template is, as
  a two-step workflow named after the question: the assistant answers it as of the day it runs, and the answer
  is sent to the person who asked, in the app and by e-mail when Gmail is connected. Nothing new runs
  underneath: it is the workflow engine as it was, so the timetable, the recipients and the steps can be changed
  in the editor afterwards. `POST /workflows/from-template` takes `question`, `every`, `hour` and `email` for
  this template and ignores them for the others. In English, Arabic, Spanish and French.
- **An outside assistant reads the scorecard, a KPI's history, the forecast and the state of the close over MCP.**
  The MCP endpoint offered the statement tools and the calculators, and not the KPI scorecard built on them: the
  tools of the "analysis" group were left out of what a key may read. `financial_kpis`, `kpi_detail`,
  `forecast_report` and `month_end_close` are read-only and are offered now. `prepare_month_end_close` is not: it
  opens a close and writes its proposals, and is refused by name. The server's instructions tell a client that
  the figures are computed by the product's own code and are to be reported as given, and `docs/MCP.md` lists
  what is exposed (it still named tools from before the statement tools existed). A test holds the exact list.

- **The month the cash runs out in, on the Overview page and from the assistant.** The scorecard gave months of
  cash; the question a founder asks is one step further: which month, and what a hire or money raised does to it.
  Left to a model that is a balance, an average and a division done in its head. `analysis/runway.py` works it out
  on the two measures the KPI already uses (`cash` and `burn`): cash at the month end, the average burn of the
  months up to it (three, as the KPI), the months left, and the month during which the balance reaches zero. The
  Overview page shows the four figures under the key figures, and the assistant's read-only `cash_runway` tool
  reports the same ones, with the burn of each recent month, for any month and for an average over one to twelve
  months. Given changes (a monthly cost or income added or removed, or one amount received or paid once) it
  reports the position as it stands, then with the changes, and how many months sooner or later the cash runs
  out. A company that is not burning cash gets no month and is told what comes in on average. Both say that
  this is the current rate carried forward and not a forecast. The page, the tool and KPI 28 give one number: a
  test holds them together.
- **Daftra as an accounting connection** (#71). Daftra joins QuickBooks, Zoho and Xero: the profit and loss by
  month, the balance sheet, invoices, purchase invoices, the chart of accounts and journal lines, read and never
  written. Every Daftra account has its own address, so Connections asks for it (`yourcompany.daftra.com`)
  before the sign-in; only `<name>.daftra.com` and `<name>.daftara.com` are accepted, so the token goes nowhere
  else. The OAuth app comes from `DESK_DAFTRA_CLIENT_ID` and `DESK_DAFTRA_CLIENT_SECRET`, or from Connections →
  OAuth apps. Built from Daftra's published API reference and tested on invented data: a real sign-in had not
  been made when this was written, because the sign-in page is not in that reference. Its path is therefore a
  setting, `DESK_DAFTRA_AUTHORIZE_URL`, which must stay on the account's own address. `docs/CONNECTORS.md`,
  "Daftra".
- **A file the product builds can go into a folder, and can name sources its caller read** (#64).
  `create_workbook` and `create_report` take an optional `folder_id`; without it the file is at the top level,
  as before. A new version never moves a file a person moved. `Files.create` and `Files.refresh` also take
  `evidence`: figures are then traced against results the caller read itself instead of against a conversation,
  and a file built that way and refreshed without new results shows its typed figures as having no source.
  `docs/FILES.md`.
- **Hooks an edition uses to change the Files page without patching it** (#65). `ui/src/lib/edition.ts`:
  `extendEdition` registers, once at start, the name of a rail entry in a given workspace and a component drawn
  above the folders. This repository registers nothing, so every page renders as before.
- **Arabic is searched the way it is written** (#105). FTS5's tokenizer knows English and not Arabic orthography, so
  «الفاتورة» and «فاتورة» were two different words, and a workspace with no embedding model found less in Arabic
  than the same question found in English. Passages, memories and messages are now indexed with every word folded
  to one form — the four alefs (أ إ آ ا), alef maqsura and yeh, teh marbuta and heh, tatweel, Arabic-Indic and
  Persian digits — and with the forms a word may have been written with: the article and the particles joined to it
  taken off, one particle only where three letters remain, so بنك، وصل، فرع and كشف keep theirs, and stacked
  prefixes read too (وبالفاتورة and وللشركة are found by فاتورة and شركة). The query asks for the same forms, so
  the two always agree. The text is stored as it was written, so a result shows «الفاتورة» and not the folded form.
  `desk_engine/textnorm.py`; migration 34 folds and re-indexes what is already stored, and the same function builds
  all three indexes. The cost is size: on 5,000 Arabic passages (184,000 words) the database goes from 3.8 to
  7.0 MiB, and the index itself holds about half again as many words as the text.
  `docs/KNOWLEDGE.md`.

### Changed

- **Container base images are pinned by digest.** `server/Dockerfile` (Node and Python), `site/Dockerfile` (nginx)
  and the Caddy image in both Compose files named a tag, which the publisher can move to different contents. Each
  now names the tag and its `@sha256:` digest, so a build gets the image that was tested. Dependabot moves the tag
  and the digest together: the Dockerfiles as before, and the Compose files through a new `docker-compose` entry.
- **The private-network guard no longer remembers that a host was external.** On a Team Server, every outgoing
  request is checked against the private network when it is made, but the answer for a name was kept for 60
  seconds. A name that answered a public address and then rebound to an internal one (`127.0.0.1`, the cloud
  metadata address) was let through for the rest of that minute. The name is now resolved and judged again for
  every request. The connection still resolves the name once more after the check, so a name that answers
  differently within milliseconds is not caught; connecting to the address that was judged would close that too.
- **Signed deliveries can no longer be replayed.** An incoming webhook checked the signature of the body and
  nothing else, so a captured delivery passed again and started its workflow again. A sender can now add
  `X-OfinTech-Timestamp` and sign `<timestamp>.<body>`: a delivery more than five minutes from the server's clock
  is refused (`401`), and the same one a second time gets `409 duplicate`. Senders that sign the body alone, or use
  the bearer form, work as before without that protection. Telegram updates and WhatsApp messages are acted on once
  per update or message id for 24 hours, which also stops Meta's retries from answering a message twice. The memory
  of what was seen is per process and is lost on restart. `docs/WEBHOOKS.md`.
- **An approval waiting for a decision shows its exact arguments.** The card led with the summary and kept the
  arguments behind a closed *Exact arguments* disclosure. A summary is a shortened view: an e-mail's leaves out `cc`
  and cuts the body, a workflow run's cuts its input at 200 characters, a file edit's only counts the changes. So a
  call could add a recipient or text the approver never saw. While the approval is pending, the arguments that run
  are now shown open beside the buttons, in a scrolling box for long ones.
- **An MCP tool's read-only flag is shown as the server's claim.** The Connections page showed a green *read-only*
  tag on tools the MCP server marks `readOnlyHint`, and only those tools can be set to *Run without asking*. The flag
  comes from the server and OfinTech Desk cannot check it, so a server could mark a tool that moves money as
  read-only. The tag now reads *server says read-only*, and choosing *Run without asking* asks the admin to confirm
  that they trust the server. What runs unattended is unchanged.
- **English until a person chooses another language** (#67). The app and the website started in the browser's
  language, so a browser set to Arabic got an Arabic interface nobody had asked for, and the website wrote that
  guess into storage where it then looked like a choice. Both now start in English. The app keeps a language
  chosen in its menu or saved on the account; the website keeps one chosen with its switch, and `?lang=ar` asks
  for Arabic. An English interface also no longer writes months and digits in the browser's language on the
  close, statements, overview, oversight, ledger and workflow pages. `docs/LANGUAGES.md`.

### Fixed

- **The tenant isolation test checks memories again.** Since migration 34 an insert into `memories` calls
  `desk_index_text`, which the test's own connection did not have, so no memory was planted and no route was checked
  for serving another workspace's memories; the test only printed a line. The connection now registers the function,
  and the test fails, naming the table, when any table it checks cannot be planted.
  (`tests/test_tenant_isolation.py`, #171.)
- **Derived amounts shown to the cent must agree exactly.** The figure check rejects cent-off sums and
  differences while retaining rounding tolerance when any amount is shown at coarser precision.
- **The slow database test now checks which thread runs each slowed read.** A short scheduling delay on a busy
  build machine no longer looks like a database read blocking the agent loop.
- **Google sign-in no longer joins an account whose e-mail address was never confirmed.** A password sign-up did not
  check the address it named, and Google sign-in joined any existing account with the same address, so on a server
  with open sign-up someone could register a colleague's address with a password of their own and share the account
  the colleague later opened with Google. Password sign-ups are now sent a confirmation link (when the server has
  e-mail); until it is followed the account signs in with its password as before, but Google sign-in is refused for
  it and sends the link again. Accounts Google created count as confirmed. Migration 37 adds `users.email_verified_at`;
  existing password accounts start unconfirmed. The link opens a page with a *Confirm* button, and only the button
  (a POST) confirms, because mail scanners open every link in a message. When Google joins an existing account, the
  account's password is removed and its sessions, unused password-reset links and MCP keys end, so whoever set the
  password loses access; the owner can set a new password with *Forgot password*.
- **A desktop engine bound to `::1` refused its own requests.** `DESK_HOST` may be `::1` on the desktop, but the
  DNS-rebinding guard allowed only `localhost` and `127.0.0.1`, and read the Host header by cutting at the first
  colon, which leaves `[` of `[::1]:47821`. It now reads a bracketed address whole and allows `[::1]`; anything
  after the bracket other than a port is refused.
- **A test guards Word and Excel parsing against XXE.** Nothing in the engine turns XML entity resolution off; that
  rests on python-docx, lxml and openpyxl keeping their defaults. A `.docx` and an `.xlsx` that declare an external
  DTD and entities pointing at a local file and a local web server are read through document upload and dataset
  import; the test fails if the file's text appears or the server is called (`test_adversarial.MaliciousOfficeFiles`).
- **`docs/SECURITY.md` says which IPv6 relay addresses count as external.** 6to4, NAT64 and Teredo addresses are
  allowed so IPv6-only networks can reach public IPv4 hosts, and the IPv4 address inside them is not checked.
- **Links to the repository used its old name, `ofinTech-Dask`.** GitHub redirects them today, but only for as long
  as nobody makes a repository with that name. The issue-template links, CONTRIBUTING, ROADMAP, WANTED, and the
  website's clone command and download button now point at `ofinTech-Desk`.
- **The README said anything that leaves the conversation waits for approval.** New dashboards, workbooks and
  reports in the workspace do not wait (they need the editor role), so the line now says what does: actions that
  leave the workspace and edits to your own files, with a link to the full list in `docs/SECURITY.md`.
- **Seven interface strings about cloud vision were question marks in Arabic, and had lost their accented letters
  in Spanish and French** (Settings, data boundaries: "Allow cloud vision", its explanation and its confirmations).
  The translations are written again. `npm run i18n:check` now names a translation that lost its letters, and a
  unit test (`ui/test/i18n.test.mjs`) fails on one, so CI notices the next time.
- **The Customers entry of the rail had no icon.** It named an icon, `people`, that was never drawn, so the entry
  showed an empty space where every other entry has a picture. The icon is drawn now.
- **A request body that is not JSON is refused as the caller's mistake, whatever is wrong with it.** A body that
  was not UTF-8, or that was nested deeper than it can be read (a hundred thousand `[`), was not caught where a
  malformed one is: the request ended in a server error (500) with a traceback in the log, on any route that takes
  a body, signed in or not. Both are now answered like any other body that is not JSON (422).
  (`tests/test_adversarial.py`.)
- **A figure the assistant made up is no longer found the next time it searches for it.** After each answer the
  Desk lists the numbers it found in nothing that was read. It counted every answer of a tool as something read,
  and `search_workspace` answers with lines out of earlier conversations: so a number an earlier answer had made
  up was found, in that answer's own words, by a later answer that searched for it, and was no longer listed.
  What a search of conversations returns is what somebody said, and is no longer evidence: a number found only
  there is listed under the answer as *found only in an earlier conversation, where somebody said it; not read
  from the books here*, and nothing is worked out from it and counted as checked. A number found in a saved
  memory by searching counts as from memory. Each thing the search finds is now one line of its answer, so a line
  break inside a conversation cannot start a line that reads like something else.
  (`tests/test_figure_provenance.py`; `docs/SECURITY.md`, "Figures".)
- **A message to a colleague no longer links into a conversation its reader cannot open.** The assistant's
  `message_colleague` leaves a notice for the colleague, and the notice linked to the conversation the message was
  sent from, whatever that conversation was. From a private conversation, which only its creator can open, the link
  led the colleague to "not found". The notice now carries the link only when the conversation is the workspace's
  or the colleague's own; otherwise the message arrives without one. (`tests/test_approvals_and_audit.py`.)
- **A query that asks for nothing is refused with the reason.** A dataset query with an empty list of measures and
  no column to group by was sent to the database as `SELECT  FROM …`: the page got a server error, and the assistant
  was told that `query_dataset` "failed unexpectedly", with a traceback in the server log each time. It is now
  refused before the database is asked, with what a query needs: at least one measure or one column to group by.
  A query that leaves `measures` out still counts the rows, as before. (`tests/test_data.py`.)
- **Stopping or deleting the conversation of a workflow's step ends the run that was waiting for it.** Stopping a
  conversation while the assistant is working has always ended the workflow's run as failed. Stopping it while the
  assistant waits for an approval did not, and neither did deleting the conversation: in the first case no task was
  left to tell the run, in the second the task's row was gone before it could be read, and the run stayed
  `waiting` for ever with an approval nobody could give any more. Both now tell the run, which ends as failed with
  "Stopped by the user." and notifies its creator once. A conversation nothing is waiting for is stopped as before.

- **A schedule that follows the workspace's clock moves with it when the workspace's time zone is changed.** A
  schedule with no time zone of its own runs on the workspace's clock, but its next run was worked out when it was
  saved and kept as a moment: after an admin changed the workspace's time zone, each such schedule still ran once
  more at the old time, and the workflow's page showed that old time until it had. Changing the time zone now gives
  every such schedule that is switched on its next run on the new clock at once. A schedule that names its own time
  zone is left as it is, and a change to anything else of the workspace moves nothing.

- **A workflow's run whose assistant was cut short by a restart now ends, and its creator is told.** When the engine
  stops while the assistant is working on an `agent` step, that turn is marked "Interrupted by a restart." the next
  time the engine starts. The run that was waiting for it was told nothing: it stayed `waiting` for ever, was never
  listed as failed, and nobody was notified. The engine now keeps the turns it cut short and, when its background
  starts, tells each waiting run what it would have been told had the turn failed while the engine was up: the run
  ends as `failed` with that reason and its creator is notified, or it goes on where the step says
  `on_error: continue`. The same holds for a turn that was carrying on after an approval. What was approved and
  done before the stop is not done again; a run that waits for a person's decision is left waiting, as before. A
  run that has already ended is no longer ended a second time by an assistant that reports late.

- **A schedule is never given a next run that has already passed, on the night the clocks go back.** The next
  time of a timetable was found by walking the times a clock shows. On the night an hour is shown twice, a schedule
  for a time in that hour that was saved or switched on during its second showing came back with the first showing,
  an hour in the past, so the workflow started at once and again at every tick of the scheduler until the hour was
  over. The next time is now checked on the moment itself: a time the clock shows twice is met the first time
  only, and a time the clock never shows (the night it goes forward) is met when the clock jumps over it and is
  given as the clock really shows it then. A daily schedule runs once on each of the 365 days of 2026 in every
  zone tested, 22 to 26 hours apart. `desk_engine/workflows/cron.py`, `tests/test_cron_clock_changes.py`.
- **A posting and its reversal are no longer reported as "posted twice".** The Anomalies page paired two lines of
  one account, party and amount without looking at their side, so a bill entered to the wrong account and reversed
  the next day came up as a possible duplicate. A line on the other side now takes away the nearest line before it,
  and only what still stands is paired: reversed is nothing, reversed and entered again is one posting, and two
  copies of which one was reversed is one. A pair is also reported with the party as the ledger writes it, where
  it was shown in lower case. Found by invented books whose answers were worked out apart from the engine
  (`fixtures/agent-studio`); 16 of 16 deliberate breaks of the two rules are caught by
  `tests/test_anomalies_entered_or_paid_twice.py`.

- **A CSV row with a quote inside a field could be imported into the wrong columns.** The importer guesses a
  file's dialect from its first 20,000 characters. A quote written twice inside a quoted field (`"12"" pipe"`) was
  read as one quote only when that sample happened to hold such a field; when the first one came later in the file,
  the field was cut at the quote and every column after it moved one to the right, on that row only, with nothing
  to say so. In a general ledger that put a line's party under another column. A doubled quote is now always read
  as one quote, in comma and semicolon files alike, and in a CSV added to the documents as well.

- **A date that is no day of the calendar no longer decides how a statement is dated.** The order of a statement's
  numeric dates was settled by counting dates with a number above 12 in them, on the two numbers alone. `31/04/2026`
  has a 31 and a 4 and is a day in neither order, yet it counted for day first: one mistyped row under `04/07/2026`
  and `04/19/2026` tied the count, and the first row went back to the 4th of July with the row under it still in
  April. A date now counts only when it is a day of the calendar read one way and not the other (the 30th of
  February and the 29th outside a leap year count for nothing), and the dataset import guesses its date order by
  the same rule. The mistyped row itself is still left out without being counted, which stays open in #47, where
  this was reported.

- **The translation check runs on Windows and from a folder with a space in its name.** `ui/scripts/i18n.mjs`
  found its own folder with `new URL(import.meta.url).pathname`, which on Windows is `/C:/Users/…` and resolved
  to `C:\C:\Users\…`, and anywhere turned a space into `%20`: `npm run i18n:check` stopped with `ENOENT` before
  reading a file. It now uses `fileURLToPath`. Reported by a contributor on Windows in #87.
- **A bank statement written month first is dated in one order, not row by row.** The statement reader decided
  the order of `04/07/2026` for each row on its own: in a statement from a United States bank it read `04/19/2026`
  as the 19th of April and the `04/07/2026` above it as the 4th of July. Every line dated on or before the 12th
  landed in the wrong month, the bank reconciliation looked for it there, and a statement for April read as running
  from February to December (`first_date` 2026-02-04 and `last_date` 2026-12-04 on the invented eight-line
  statement now in `fixtures/statements/example/month-first-dates`, against 2026-04-02 and 2026-04-30). The order
  is now settled once for the statement from its date column and applied to every row. When no date in the file
  shows it, a workspace in the United States is read month first, every other workspace day first as before, and
  the close says under the statement that the file did not show the order. A balance column headed `Running Bal.`
  is recognised. Reported with three two-line files in #47, which are the tests.

- **The scheduler no longer reads the database on the event loop.** Every three seconds the scheduler asked, on
  the event loop's own thread, which Telegram connections to poll and which webhook deliveries are due; every
  fifteen seconds which workflows to start; and less often which workflows wait on e-mail (also on its very first
  tick), which accounting connections to sync and which document collections to sync from Drive. With a slow or
  locked database every request waited for each of those reads. It had shown as `tests/test_loop_reads` failing on
  CI now and then (/health at 0.12 to 0.15 s against a 0.12 s limit) and was taken for a slow machine. All six
  reads now go through the read pool. Two tests hold it: a tick on which all six fall due reads nothing on the
  loop, and with each read slowed by 0.4 s /health answers in under 0.2 s; without the change both fail and
  /health waited 1.50 s (three reads slowed by 0.5 s each, local run of 6 December 2026). The whole engine
  suite, 859 tests, then passed six runs of six; with only the first three reads moved it had failed five of
  six, through the e-mail read of the engine's own first tick. Not changed: the hourly checkpoint of the
  write-ahead log, which is a write.
- **The bank-identifier mask: a card in a CSV row, where an IBAN ends, and Saudi VAT numbers.** Three things the
  mask got wrong on text an accountant pastes or uploads (local runs of 6 December 2026). **A card number that
  opens a field went through whole**: `Ahmed,4111111111111111,SAR` reached the model as written, because nothing
  after a comma or a full stop was read as a card, so that a decimal fraction would not be. A card is now read
  after a comma or a full stop that does not follow a digit, and after a digit and a comma when another comma
  follows it (a field between two others); `4111…,12,2027`, a card and when it expires, is no longer taken for an
  amount with two decimals. A long fraction is still left alone: `0,666666666666667`, two thirds in a European
  export, passes the card check. **The word or number after an IBAN was taken into it**: `SA44 2000 0001 2345
  6789 1234 paid today` became `SA44 **** today`, losing the word and showing the wrong last four. The mask now
  ends an IBAN at its country's length (111 countries, from SWIFT's IBAN registry) and reads on from there, so
  two IBANs in a row are both masked; a country not in the list is masked by shape, as before. **One Saudi VAT
  number in ten was masked as a card**: of 200,000 generated fifteen-digit numbers that begin and end with 3,
  19,988 were masked. Such a number is now kept unless it begins 34 or 37, the American Express ranges, where it
  cannot be told from a card: 4,134 of the 200,000 are still masked. Not changed: a card after a digit and a comma
  at the end of a line, and a cut-short IBAN followed by a four-letter word.

- **The bank-identifier mask no longer alters identifiers that are not bank numbers.** The mask that keeps full
  IBANs and card numbers from a language model, the audit log and outgoing webhooks also altered some of the
  Desk's own ids: thirteen digits in a row inside random hexadecimal pass the card check one time in ten, so a
  run id went out in a webhook as `wr_de9b**** **** **** 3890a6`, and an id, a digest or a UUID that opens with
  two letters and two digits was taken for an IBAN. Measured on 200,000 generated values of each form (seeded,
  local run of 6 December 2026), before and after: prefixed 20-character ids 82 and 0; event ids 91 and 0;
  request ids 39 and 4; unprefixed 20-character ids 9,989 and 5; SHA-256 digests 8,764 and 0; UUIDs 28,449 and
  0. A UUID, and a string of sixteen or more lowercase hexadecimal characters with a letter in it, is now passed
  over whole and only the text around it is masked. What remains is what cannot be told apart by its form: a
  request id that happens to be all digits reads like a card number in a file name, and an unprefixed id of two
  letters and then digits only reads like a German or Belgian IBAN typed in lowercase; both are still masked.
  IBANs and card numbers are masked as before, beside an identifier or not.

- **Invoice extraction no longer checks its own work.** Given a photo of a Saudi simplified tax invoice (subtotal
  399.99, VAT 15% 60.00, total 459.99), the assistant wrote VAT 0.00 and total 399.99 and then "net + tax = total
  ✓" under them (production, 5 December 2026): the sum held because the tax had been set to make it hold. A new
  read-only tool, `check_invoice`, now holds the figures to the document's own text in code — amounts present,
  net + tax = total, VAT where the document names VAT or prints a rate (either "15%" or "%15"), the tax against
  that rate, an amount in the text that is the total plus the rate, line sums, and the date — and says
  **VERIFIED** or **NOT VERIFIED** with its reasons and what the text does hold. The *invoice-data-extraction*
  skill (1.1.0) tells the assistant to call it for every invoice, report its verdict as given, never write its
  own ✓, never set a figure to make the arithmetic work, and read the lines when the text holds them; it no
  longer says PDF text cannot be read. 12 tests on invented texts shaped like that OCR output; on the case
  itself the check returns NOT VERIFIED with tax 60.00 and total 459.99 found in the text. Not fixed here: the
  OCR still loses most of a crumpled photo's table, and a text-only model still cannot see the picture.

- **Odoo: four figures a real Odoo 19 got wrong.** The connector had only ever been run against a hand-written
  stand-in; run against Odoo 19.0 itself (Community, from source, with its demonstration books and added cases;
  local run of 2 December 2026, every figure checked against the posted journal items of the same database) it
  connected and read clean books exactly, and was wrong in four cases. (1) Odoo 19 has a new account type,
  `expense_other` — interest, income tax, exchange losses; the US, Spanish, Belgian and Polish charts use it —
  which the connector did not know and silently dropped: in that run expenses read 622.27 instead of 5,122.27
  and the balance sheet was out by the missing 4,500.00. It is now the *Other expenses* section, and a type the
  connector does not know is placed by its prefix instead of dropped. (2) An archived account with posted
  entries was left out of both statements (out by 321.00 in that run) and its ledger lines were classed as an
  asset with no code; accounts are now read with archived ones included. (3) With more than 500 invoices the
  pages were ordered by date alone, so Odoo returned some invoices twice and left others out: 1,213 invoices
  came back as 1,213 rows totalling 207,046.50 against Odoo's 207,036.00. The order now ends in the id. (4) An
  invoice in a foreign currency showed its value in the company's currency beside the invoice's currency code
  (EUR 2,000.00 as “EUR 2,500.00”); invoices and bills now carry their own amounts, as the QuickBooks and Xero
  connectors already do. After the change the same run agreed with Odoo on profit, balance sheet, invoices and
  ledger for both companies over JSON-2; over JSON-RPC, on the same server, the other-expenses, paging and
  archived-account cases were checked. Not run: Odoo Online, a real Odoo 17 or 18 server, books of more than a
  few thousand entries.

- **The 13-week forecast's closing balance is no longer quoted without what it leaves out.** Asked for the
  forecast on a trial company, a model gave the balance at the end of week 13 and the list of what is not in it,
  and dropped the monthly averages the tool gives for scale, which stood in a paragraph of their own further
  down. Without them the balance reads as what the bank will hold, when it counts only what is already invoiced,
  already billed or paid every month. `weekly_cash_forecast` now says that, and the averages, in the same
  paragraph as the closing balance; its description and the assistant's rule say the balance is never given
  without them. When no balance is given (fewer than three months of ledger) it still says what the weekly
  receipts and bills leave out, which it did not.

- **A model served behind an OpenAI-compatible address is no longer recorded as using no tokens.** Such a server
  (vLLM, Ollama, LM Studio, any custom endpoint) puts token counts in its stream only when the request asks for
  them. The engine asked the named cloud providers and did not ask these, because a server that does not know the
  field may refuse the request; so the model answered and every answer was recorded as zero tokens, on the Usage
  page and in the run. Every server is now asked, except Mistral's own API, which is left as it was. A server
  that refuses the field (a 422, or a 400 that names the field or speaks of an unknown one) is tried once more
  without it and not asked again while the engine runs; any other 400 is a permanent error and is not retried. Answers
  given before this change keep their zero: the counts were never sent, so they cannot be restored.

- **A client can no longer choose its own address, or lock another person out** (#66). Two findings from probing
  a local Team Server with invented accounts. *The address.* The server took `X-Forwarded-For` from any sender,
  and with that the first address in the header is the one the client writes: 40 sign-ins to 40 accounts from
  one address were refused 10 times by the per-address limit with no header and 0 times when each carried a
  forged one. The header is now read only from `DESK_TRUSTED_PROXIES` (loopback and private networks by
  default), and the client is the last address that is not such a proxy. **If your proxy or CDN reaches the
  server from a public address, name it in `DESK_TRUSTED_PROXIES`,** or every visitor will appear to come from
  the proxy and share one limit. The reference Caddy setup overwrote the header and was not open. *The lock-out.*
  Eight wrong passwords from anywhere refused the right password from the owner's own address for five minutes.
  The tight limit (8) now counts one account from one address, the account has a ceiling of 40 over every
  address, and the password step-up has its own counter. `docs/DEPLOYMENT.md`.
- **Arabic finance terms and spelling in the interface** (contributed by abdallahabdelkeremtmst565-hub in #68,
  for issue #16): sixteen strings, among them the days-outstanding KPIs and the wording for accruals.
- **The server image no longer fails to build on the day a dependency is released** (#70). lxml is asked for by
  python-docx with no upper bound, so every build took the newest; on 27 Nov 2026 lxml 6.2.0 was out before its
  arm64 wheel, pip fell back to compiling it, and the arm64 image job failed. lxml is now pinned, and the image
  installs from wheels only, so a missing wheel stops the build at once and names the package.

## 1.5.0 — 2026-11-24

### Added

- **What moved a month's profit, what was posted on an account and what an entry holds are read from the ledger,
  not worked out by the model.** On 24 Nov 2026, after the closed questions of the day before had been moved
  into code, three answers on the same invented company were still only half right. Asked what caused its one
  loss-making month, each model compared the month with an average it had worked out itself, a different one on
  each run, and named no account. Asked what zakat had been paid, one said the books held nothing while the
  entry was there. Asked for a credit note's amount before VAT, one gave the total with the VAT in it. Three
  read-only tools now return what the ledger holds. `profit_drivers` sets a month's profit and loss against the
  average of the months before it (six unless asked otherwise), the month before it or the same month a year
  earlier, line by line and account by account, each with its effect on net profit, says which baseline it used
  and which months it covers, and lists the months of the last twelve that made a loss; the effects add up to
  the change in net profit. `account_activity` gives one account between two months: its balance at the start
  and the end, total debits and credits, every line with the other accounts of its entry, and how much was paid
  from or received into the bank in the same entry. `ledger_entries` gives whole entries, by number or by words
  found in an entry's type, descriptions, parties or account names, and reads an invoice, bill or credit note
  with a sales-tax line as amount before tax, tax and total. An account or an entry written in one language is
  found when asked for in another (VAT, zakat, credit note, sales returns, rent, loan), the more specific meaning
  first, and only on whole words. An account that is not there gets the chart of accounts back and no figure;
  a month the ledger does not cover, or a baseline it does not hold, is refused. The rules send the model to
  them and tell it to say the books do not show something only after one of them found nothing.

- **A bank statement is reconciled in code, not by the model.** Asked to hold a statement against the books, the
  assistant had only the dataset query to work with. On 23 and 24 Nov 2026 one model took the statement's
  highest balance for its closing balance, and another ran sixteen queries and stopped without an answer. The
  new read-only tool `bank_reconciliation` takes a statement dataset and the general ledger's bank account for
  one month and returns the statement's closing balance (its last row, in row order), the ledger's, the
  difference, every movement in the ledger and not on the statement, every movement on the statement and not in
  the ledger, and how much of the difference those explain, with the unexplained remainder. Movements are matched
  on direction and amount to the cent: on the same date, then within three days, then on the amount alone within
  the month, and those last are listed for a second look. It finds the statement's columns by the names banks
  use in English, Arabic, Spanish and French, reads a signed amount column or money in and money out, and says
  so when the opening balances differ instead of spreading that over the month. It posts nothing, proposes no
  entry, carries no score and learns nothing from what the accountant then decides. The `bank-reconciliation`
  skill (now 1.1.0) sends the model to it first.
- **A what-if on profit applies the direction of each change itself.** Asked what October's net profit becomes
  once a rent that was never booked is booked and a bill entered twice is removed, one model added both amounts
  and one subtracted both; the second had just written, in words, which way each one goes. `calc_what_if` takes
  the profit as it stands and each change with its size and what it is (`cost_added`, `cost_removed`,
  `income_added`, `income_removed`), applies the signs, and with revenue gives the margin before and after.

- **Asked what it can do, the assistant reads the answer instead of recalling it.** A step of a conversation is
  sent only the tool groups it needs, so a model asked for its tools listed what it had been shown and filled in
  the rest: "53" on 24 Nov 2026, with adding a bank transfer, a deposit and a withdrawal among them, in a product
  that moves no money. `list_capabilities` returns what the registry holds for the workspace and the person
  asking: how many tools, in which groups, what each does, which run only after a person approves them, and that
  none pays or transfers. It is sent with every step, and the rules tell the model to answer from it and to name
  nothing that is not in it. As with every rule, that holds as far as the model follows it.

### Changed

- **A calculator's result is evidence only when what went into it has a source.** The figure check treated every
  calculator result as verified, so a model that multiplied a balance by a rate of its own choosing got a
  checked figure: "Zakat due" on 24 Nov 2026, on a base and a rate nobody had given it. For `calc_arithmetic`
  and `calc_what_if`, each number passed in must now appear in another tool's result, in the user's messages, in
  an approved memory or in an earlier sound calculation, or be a plain constant of arithmetic (whole numbers to
  12, 100, 365 and the like). If one does not, the result is not evidence: a figure in the answer that rests on
  it is marked "check before relying on", and the numbers that came from nowhere are stored with the answer as
  `unsourced_inputs` and shown under it. The financial calculators (NPV, loan schedules, depreciation), whose
  parameters a person chooses, are not held to this.
- **The same call again and again now ends the turn in an answer.** A repeated read was already served from its
  earlier result instead of being run again; that bounded the load and not the loop, and a model that asked the
  calculator for one figure fifteen times ended at the step limit with no answer. After two such repeats the
  next model call carries no tools and an instruction to answer from the results it has or to say what is
  missing. A model that still calls a tool it was not offered gets a result that says nothing was run, and a
  second such step stops the turn with an error that says why ("kept asking for the same result"), after six
  model calls instead of sixteen.
- **The rules on tax.** The assistant does not say whether a return or filing is correct, and does not work out
  the zakat, income tax or other tax due for a period on a base or a rate of its own choosing; it can state what
  the ledger shows (a tax account's balance, what was paid), and when the user gives both the base and the rate
  it can do that arithmetic, said to be arithmetic on their figures. This is a rule in the prompt, so it holds
  as far as the model follows it; the check on calculator inputs above is what holds when it does not.

### Fixed

- **An unusual amount is held against the months the ledger has, and says how many.** `ledger_anomalies` wrote
  "over the previous six months" under every unusual amount, also in a ledger with four or five months before
  the one asked about, where the average is over those. It now names the number it averaged.

- **Numbers a calculation was given without a source are shown under the answer they belong to, and no other.**
  The first day the check ran in the Desk (24 Nov 2026), two averages a model had worked out itself and handed to
  the calculator in its second answer were shown again under the third, fourth, fifth and sixth answers of the
  conversation, whose own calculations were sound. Every calculation of the conversation is still judged, so an
  unsound one never becomes evidence later; only those made since the user's latest message are reported.
- **A count in an answer is traced to a bare number in a tool result.** The anomaly report says "4 found"; an
  answer that listed the four and called them "4 items" was marked "check before relying on: 4 items", because
  numbers under 100 without a unit were dropped from the evidence as well as from the answer. They are kept in
  the evidence now, and support counts only: never an amount, a percentage or a ratio.

## 1.4.0 — 2026-11-23

### Added

- **The assistant reads the statements pages instead of rebuilding them, and no longer does its own sums.** The
  Statements, Receivables, Payables and Anomalies pages are computed from the general ledger, and the assistant
  had no tool for any of them and no plain calculator. Asked for a month's net profit, or for what customers had
  owed for more than 90 days, it queried the ledger lines and did the arithmetic itself, and could state a figure
  that disagreed with the page the user had open (the figure check marked those answers "check before relying
  on", which is how it was seen). Four read-only tools close that: `financial_statements` (profit and loss,
  balance sheet, cash flow, by month), `ageing_report` (receivables or payables by party, aged), `ledger_anomalies`
  and `calc_arithmetic` (add, subtract, multiply, divide, percentage, percentage change, average, in exact
  decimals). They are offered whenever the workspace has a ledger, whatever words the question used, and the
  rules now say to state those figures as given and never to do arithmetic unaided. What they return is checked
  against the pages' own routes to the cent (`engine/tests/test_assistant_reads_statements.py`). Whether a given
  model then uses them is the model's doing: a small or fine-tuned model that was never shown these tools may
  still reach for `query_dataset`, and the figure check stays in place for that.

- **One line installs Desk, and a release publishes the image.** Getting the Team Server up meant cloning the
  repository, generating a key by hand with a line of Python, editing a `.env` and building the image on the
  machine — a quarter of an hour and a Docker build for somebody who only wanted to look at it. A `vX.Y.Z` tag
  now publishes the image to `ofintech0/ofintech-desk` on Docker Hub, for `linux/amd64` and `linux/arm64`,
  tagged with the version, `X.Y`, `latest` and `sha-<short>`; `latest` and `X.Y` move only
  for a plain release. `scripts/install.sh` pulls it, writes a compose file and a key, starts it on
  `http://localhost:8700` and waits until it answers:

  ```bash
  curl -fsSL https://ofintech.ai/install.sh | sh
  ```

  That install is for one person on one machine: loopback only and plain HTTP, because a ledger does not belong
  on a network connection without a certificate. Running it again upgrades and keeps the key and the data. A
  server still wants a domain and a certificate — `docs/DEPLOYMENT.md`, which now also says how to point
  `server/docker-compose.yml` at the published image instead of building on the server. The release job checks,
  with no credentials of its own, that a stranger can pull both platforms of what it just pushed.
- **Try it with a demo company.** A new workspace said *No general ledger yet* and offered an import, so the
  thing the product is for — a figure you can click until you reach the entry behind it — could not be seen
  until somebody had exported their own books. The empty overview and the empty **Data** page now offer one
  button that loads the three invented files in `examples/demo-company` (Harbor Line Logistics: a general
  ledger, a project budget, a bank statement) through the same reader an uploaded file goes through. Each
  dataset is named *Harbor Line (demo) · …* and marked as demo data; **Data** says so in a banner and removes
  them, and nothing else, in one click. Loading and removing need the editor role. The server image and the
  desktop bundle carry the files (about 100 KB); `DESK_DEMO_DIR` points at another copy, and an engine with no
  copy does not offer the button. The budget and the statement arrive as datasets: a cost centre's budget and
  a month's close still take their file on their own page.
- **A probability that has a source** (`engine/desk_engine/decide/`). A scorecard's number says why a proposal
  looks good, not how often proposals that look this good are right. `fit` turns a list of (score, accepted or
  rejected) verdicts into a curve: the share of proposals scoring like this one that a person accepted. It is
  isotonic regression in plain Python — no library, nothing to tune, and the same verdicts always give the same
  curve and the same version. It refuses rather than guesses: under 30 verdicts, or fewer than 5 of either
  outcome, there is no curve; outside the range of scores the verdicts cover, a figure is marked
  `extrapolated`. This is the computation only. The repository has no scorecard that feeds it and no record of
  verdicts yet, so no page shows a figure from it. See [docs/MEASURED_PROBABILITY.md](docs/MEASURED_PROBABILITY.md).

### Fixed

- **The Team Server image build no longer fails when a mirror drops one download.** The layer that installs the
  operating-system packages ran entirely with apt's retries off, the mitigation for CVE-2026-109518 while the
  apt doing the fetching is still the vulnerable one. That covered about a hundred packages, so one connection
  reset on one of them failed the build: the arm64 build on `main` on 22 Nov 2026, on a merge that had not
  touched the image. The layer now fetches only apt itself with retries off, stops unless apt is then at 3.0.4
  or later, and installs the rest with the fixed apt and three retries.

- **Settings → Models tested a model nobody chose, and chose one nobody asked for.** *Test* asked the first model
  in a provider's list, whatever the workspace was using, and picking a provider in *Default provider* or *Model
  for short jobs* silently saved that same first model. For a provider that lists two models that was a guess;
  for one that lists a catalogue of hundreds and answers for the single model deployed on it, it was wrong every
  time, and the error said "does not know this model" without saying which. *Test* now asks the model the
  workspace uses with that provider (the first listed only when the provider is not in use), and says in its
  tooltip which one that is. Picking a provider keeps the model in use if the provider lists it, takes the only
  model if there is one, and otherwise saves nothing until the model is named. A "not found" answer names the
  model that was asked.

- **A correct answer in Arabic is no longer marked "check before relying on".** Arabic joins "and" to the word
  after it, so an answer writes `و79,605.55`. The figure check refused to start a number after a letter, started
  three characters later instead, and reported an unknown figure `605.55`: a right answer carried a warning about
  a number nobody wrote, and a wrong one would have been reported by its tail. A figure may now follow a letter
  that is not Latin, and never starts after "digit, comma". The Arabic percent sign `٪` is read as a percentage.
- **The assistant can see a payment that settled no invoice.** The Receivables and Payables pages keep an
  "unapplied" amount per party (an advance, an overpayment); the `ageing_report` tool left that column out, so
  asked whether a customer had paid in advance the assistant could only say the data did not show it. The tool
  now carries the column and names each party and amount, or says there are none.

## 1.3.0 — 2026-11-11

### Added

- **A corpus of bank statement shapes, contributed rather than guessed.** `fixtures/statements/<country>/<bank>/`
  holds an invented statement and a note of what the file says; `fixtures/validate.py` checks one before it is
  sent, and `engine/tests/test_statement_corpus.py` reads every one of them on every build, so a shape that is
  read today keeps being read while the reader is changed for somebody else's bank. Two worked examples are
  included: money-in/money-out columns under a letterhead, and a single signed amount column with the minus
  written after the figure. Contributing one needs no code — see [fixtures/README.md](fixtures/README.md).
- **Two issue forms for the two reports that matter most**, each asking for what is actually needed to fix the
  problem: *A bank statement is not read correctly* (the top of the file with invented figures, and what the
  file says) and *A figure is wrong* (the account, the period, both figures, and where yours comes from).
- **A ten-minute way in** at the top of *Run it*: install, import the Harbor Line demo company's 14 months of
  invented books, and follow a figure down to one journal entry.
- **A corpus of charts of accounts, contributed by the accountants who use them.**
  `fixtures/charts-of-accounts/<country>/<slug>/` holds a chart with the account class **in the words that
  country's systems write** and the role each account should get **as an accountant judges it**;
  `engine/tests/test_chart_corpus.py` holds the classification to it on every build, and
  `fixtures/charts-of-accounts/validate.py` shows a contributor what the product makes of their chart before
  they send it. Contributing one needs no code — see
  [fixtures/charts-of-accounts/README.md](fixtures/charts-of-accounts/README.md).
  A fixture can record a **gap** — a class word the product does not know, or a role it suggests wrongly — with
  a reason, instead of bending the expectation to match the code. A recorded gap is asserted to still
  reproduce, so when somebody extends a word list the build fails and says to delete it. The two charts
  included carry one gap each, both found by writing them: a UK loan written *(over one year)* is suggested as
  **short-term** debt, because the long-term words are «long-term», «long term» and «non-current»; and an
  account class written in Arabic is **not recognised at all** (the ledger import then refuses the row with
  "unknown account class"), because `CLASS_ALIASES` is English only while the role words beside it are in four
  languages — the same is true of French and Spanish.

### Changed

- **The account class column is read in four languages, not one.** A ledger arrives with its class column
  written in the words the customer's own system uses — *Debtors*, *Creditors*, «الإيرادات», *Proveedores*,
  *Les charges* — and `CLASS_ALIASES` held twenty English words, while the role words beside it
  (`analysis/roles.py`) have always been in English, Arabic, Spanish and French. An unrecognised class word is
  not a degraded suggestion: the import refuses that row with "unknown account class", so the account never
  reaches the statements or the ratios. In a product whose interface and documentation are Arabic first, an
  Arabic class column was refused row by row.

  The table is now `CLASS_WORDS`, keyed by the canonical class, with each of the eleven classes written the way
  all four languages write it — 181 words, normalised on the way in the same way the role words are, so
  «الإيرادات» and «الايرادات» are one word and *Amortización* needs no second spelling. The definite article is
  read as a second reading: Arabic joins it to every word it governs, so it comes off each one and
  «الالتزامات المتداولة» reaches «التزامات متداولة»; *Les charges* and *La caisse* lose theirs from the front.
  A word that two classes could claim goes to the narrower reading or stays out — bare *dettes* and *deudas*
  are a liability while *dettes fournisseurs* and *proveedores* are the payables control account — and a word
  that names an *account* rather than a class stays out altogether, so «مخزون» and *existencias* are still
  inventory accounts of class Asset rather than a class of their own.

  `engine/tests/test_cost_centres.py` states the four words for each of the eleven classes in a list written
  independently of the table, fails if a class is added without them, fails if any word is claimed by two
  classes, and reads an Arabic ledger end to end. A word nobody knows is still unknown: the row is named with
  its number so a person can correct the file, because guessing is worse than refusing. The class-word gap
  recorded in `fixtures/charts-of-accounts/sa/trading-company` is deleted, which is what the corpus test asked
  for in so many words.

  The ledger template's own Guide sheet now says so, where somebody filling the file in will read it, and the
  monospace block on that sheet follows the list of field lines instead of a hard-coded row count — which is
  what hid the three new lines in the first draft of this change.

- **The product's owner is named: OFIN INC, 8 The Green, Suite B, Dover, DE 19901, United States.** The
  copyright holder in `NOTICE` was «The OfinTech Desk authors», which names nobody and leaves the marks
  belonging to no one in particular. The entity now appears in `NOTICE` with its registered address, in the
  installer metadata the operating system shows before anyone runs the file, in the published package
  metadata (`@ofintech/embedded-agent`, the engine, the desktop app and the UI), and in the website footer
  beside the Riyadh operation it runs from. "OfinTech", "OfinTech Desk" and the OFINTECH logo are stated as
  marks of OFIN INC, which is what section 6 of the licence leaves out of the grant.

  `LICENSE` is deliberately untouched: the copyright notice at the end of the Apache-2.0 text is the
  licence's own template, not a field to fill in, and the real notice belongs in `NOTICE`.

### Added

- **`/ready` says whether the engine can actually work.** `/health` has always answered `ok` whenever the
  process was running, which is the right answer to the question it asks and the wrong one to rely on: a
  container on a full disk, a deploy whose migrations did not run, a bucket whose policy changed after
  deployment and a background loop stuck on an `await` all answer it perfectly, and none of them fails a
  request until somebody's work is already lost. The new route runs five checks — the schema version against
  the build in **both** directions, a write transaction taken and rolled back, free space on the data volume,
  the object store, and how long since the background scheduler last came round — and answers `503` when the
  engine should be taken out of rotation, `200` with `degraded` for a warning. `/health` is unchanged and
  stays what a restart policy points at: nothing `/ready` reports is fixed by restarting, and a schema
  mismatch or a refusing bucket would turn a restart policy into a restart loop.

  The route is unauthenticated, because a container probe has no credentials to offer, so what it says is
  public and is treated that way: a status and a reason code from a closed set, with no path, version or
  free-byte count anywhere in the body. The numbers go to the log, once each time the overall state changes.
  One evaluation serves two seconds, so holding down a reload cannot make the engine hammer its own object
  store. It does not replace an outside monitor — a process that is down answers nothing at all, and no
  internal check can report its own absence.
- **Every document search records what it cost.** One line per search: how many vectors were compared, whether
  the matrix was already in memory, the keyword and semantic phases separately, the total, the memory the cache
  holds and the resident memory of the process. A search slower than 500 ms is logged as a warning rather than as
  routine information. This is what makes the next decision about retrieval a measured one: the thresholds worth
  watching are chunks per workspace, process memory and the slow-search warnings, and nothing in the product
  could report any of them. The query, the matched text and the document names are deliberately not recorded — a
  search line is written on every lookup, including the ones an agent makes over a customer's ledger, and a log
  is the easiest place to spill the contents of the thing being searched.

- **The app can be installed from the browser.** Chrome and Edge now offer to install Desk from the page, Safari
  can add it to the Dock, and the result is an icon and a window of its own with no browser chrome. It matters for
  who can actually try the product: a finance lead on a managed laptop often cannot run a downloaded installer,
  and an unsigned one asks them to step past Gatekeeper or SmartScreen before they have seen anything. This is the
  same page over the same HTTPS, so there is nothing to sign, notarise or warn about. `e2e/installable.py` checks
  the parts that each fail quietly — the manifest linked and served as a manifest, icons at 192 and 512, a
  maskable icon whose corners are opaque so a cropping platform does not cut through the mark, and a
  Content-Security-Policy that still permits fetching it.
- **What the model calls cost** (Settings → Usage). The product has recorded every token it spends since the first
  release and has never been able to say what they came to. Rates are entered per workspace, per million tokens, as
  the provider quotes them, and each applies from the day it takes effect — so entering next month's price does not
  re-cost last month, while correcting a rate typed wrongly does, with the audit log keeping what it was. Cached
  tokens are billed at their own rates rather than as input, which the token column alone would get wrong by more
  than five times on a workspace that caches well. Usage with no rate behind it is reported and left out of the
  total instead of being counted as free, and currencies are kept apart and never converted. Nothing is costed
  until someone enters a rate: no prices ship with the release, because a stale one produces a confident wrong
  figure, and bundling a vendor's list would assume which vendor you use.
- **A 90-second brand film** (`docs/brand/film/`): the figure, the question behind it, the answer with its source,
  and the three limits that make the answer worth having — type and motion on the brand field, no screen
  recordings, so it does not go stale when the app changes. 1920×1080 at 30 fps with a quiet bed at about
  −21 LUFS, and a voiceover script timed to the picture for whoever records one. `film.html` is the whole film as
  one timeline (`seek(t)` paints the frame at `t` and nothing else depends on time, so renders are identical);
  `frames.py` pipes frames into ffmpeg a chunk at a time; `music.py` writes the bed.
- **The public website** (`site/`): four static pages written for a finance lead rather than an engineer — what the
  assistant answers, the four steps to using it, **what it will not do** (no payments, nothing outbound without a
  named approval, sealed mode, an audit log the application cannot rewrite), and how to get it. Everything
  technical moved to a single `docs.html`. Sign-in and sign-up pages post to the engine's existing
  `/auth/form/sign-in`, `/auth/form/sign-up` and `/auth/form/google`, and the script turns the error codes the
  engine redirects with (`#signup-exists`, `#signin-rate`, …) into a message on the page that error belongs to.
  Arabic is the source of truth with English in `data-en` attributes, one file per page, `html[lang]` and
  `html[dir]` switched together. No build step, no framework, no third-party request; the brand's own fonts and
  palette. `e2e/site_check.py` drives four pages × two languages × five widths in CI and fails on any sideways
  overflow, an unswitched string, a form that posts anywhere but the engine, or a console error.

### Removed

- **PipesHub.** The optional external search engine is gone: keyword search (SQLite FTS5, BM25), semantic search
  through the workspace's own embedding model, reciprocal-rank fusion and OCR with Tesseract are all built in, so it
  added an outbound path, a stored credential and a live integration to prove, for a capability the product already
  had. Migration 22 drops `documents.pipeshub_status`, `documents.pipeshub_record_id` and
  `doc_collections.sync_pipeshub`, and removes any PipesHub connection and its secret. Documents left in the
  `remote` status (readable only there) become `failed` with a message asking for a searchable copy. The
  **Connections → Knowledge** section and the PipesHub card are gone from the app.

### Fixed

- **The Team Server image no longer ships a vulnerable `apt`, and the build that produces it is no longer the
  place to attack.** CVE-2026-109518: apt's handling of a resumed HTTP download could be made to merge two
  downloads when a redirect gave them the same address, which let an on-path attacker substitute a package
  *after* it had passed verification and run code as root. Debian published the fix as apt 3.0.4 for trixie on
  4 November; the image was built on 3.0.3, so the Trivy gate in CI — which fails a build on any HIGH finding
  that has a fix available — stopped the first build that ran afterwards. The image now upgrades apt, and the
  rest of the base image with it, before installing anything, so it carries the operating-system fixes Debian
  has already published instead of whichever ones its base layer happened to be built with. Retries are
  switched off first, because the apt that fetches the fix is still the vulnerable one and with no retry there
  is no resumed download to merge — the mitigation the advisory gives for a build whose package sources are not
  yet HTTPS.
- **A workspace no longer reports nothing as embedded after its embedding settings are saved again.** Saving the
  settings re-queues the workspace, and queueing cleared the embedded flag on every document before walking each
  one to embed it. A document whose chunks already carried a vector from that same model had nothing to embed, so
  the walk returned without putting the flag back: semantic search went on working while *Knowledge → settings*
  reported `embedded: 0`, and on a large workspace that wrong answer cost a pass over every document. Re-queueing
  now selects only the documents whose chunks are not already embedded with the current model, so saving an
  unchanged setting queues nothing, and embedding a document that needs no work restores its flag.
- **The cache of embedding matrices has a ceiling.** Semantic search holds a workspace's vectors in memory as one
  float32 matrix, which is what makes the search a single multiplication rather than thousands of reads. There
  was one such matrix per workspace and model, kept for the life of the process, with nothing to evict it: a
  server with many workspaces could exhaust its memory without any single workspace looking large, and a deleted
  workspace went on holding its matrix until a restart. The cache is now least-recently-used and bounded by
  `DESK_KNOWLEDGE_CACHE_MB` (512 MB by default, `0` for no limit), and deleting a workspace releases its matrix.
  A workspace whose own matrix exceeds the budget is still kept — rebuilding it per query would cost far more
  than the memory — and logged, because that is the point at which it has outgrown an exhaustive scan.
- **The macOS installers build again.** `@electron/rebuild` ran on every desktop package, searched for node
  modules, found none — the shell has no runtime dependencies and `files` ships without `node_modules` — and on
  macOS stopped the build with `<projectDir> not a file`. Windows was unaffected, which is why it went unnoticed:
  the `v1.1.0` tag produced no release because the release job waits for installers from all three systems, and
  `desk-v1.0.0` failed the same way on macOS while succeeding on Windows. `npmRebuild: false` in both builder
  configurations removes a step that had nothing to do and could only ever fail.
- **The website at `ofintech.ai` is now the one in `site/`.** The four-page site — the product and who it is for,
  a separate documentation page, sign-in and create-account, Arabic and English on every page — existed in the
  repository but was wired to nothing: the domain still served `landing/`, a single English page with no language
  switch. `site/` now carries its own `Dockerfile`, `nginx.conf` and compose files, and `landing/` is gone.
  Addresses written down when the site was one page still arrive: `/features` redirects to *how it works*, and
  `#signin` and `#signup` are sent to their pages by `site.js`, because a fragment never reaches the server.
  `/docs` and `/sign-in` work as well as `/docs.html`. There is a 404 page in the site's own chrome.
  The Content-Security-Policy had to change with it: the inherited one said `script-src 'none'`, which was right
  for a site with no script and would have switched off the language switch and pointed the sign-in form at
  itself. `e2e/site_serving.py` serves the pages under the directives read out of `nginx.conf` and fails if the
  policy blocks the site or an old address stops arriving; it fails on the inherited policy.
- **A UI change now reaches a browser that already loaded the app.** The build wrote the bundle at a fixed name,
  `assets/app.css` and `assets/app.js`, while the engine served everything under `/assets/` with
  `cache-control: public, max-age=31536000, immutable`. A browser holding an immutable response does not revalidate
  it, so every browser that had ever opened Desk kept the stylesheet and script it first downloaded — for a year,
  past any `git pull`, image rebuild or restart. The interface fixes in this release were invisible to returning
  users for that reason. The build now writes the content hash into the bundle name and rewrites `index.html` to
  point at it, and the engine sends `immutable` only for a name that carries a hash; `index.html` itself stays
  `no-cache`, so it is re-fetched and hands the browser the new URLs, which also clears the stale copies already
  cached. Builds made with `--watch` keep plain names and are served `no-cache`. `e2e/bundle_cache.py` fails the
  build if the bundle `index.html` points at could be pinned at an unchanging URL, and it fails on the old build.
- **Money figures no longer leave the box that holds them.** A figure in the millions or billions painted over the
  KPI cell border into the card beside it, and was clipped inside dashboard widgets and the ledger totals. Each of
  those cells is now its own query container and the figure's type size follows the cell's width, with a floor; the
  dashboard grid, which was three fixed columns at every screen width, and the ledger totals now reflow instead of
  squeezing. `e2e/figures_fit.py` renders the three patterns at eight widths in English and Arabic (RTL) and fails
  if any figure is wider than its box; it runs in CI.

### Added

- **Embedded Agent Gateway + AG-UI adapter** (docs/embedded/): partner applications can run Desk's financial agent
  inside their own UI over the AG-UI protocol. A workspace admin registers an *integration* (allowed origins,
  capabilities, limits); Desk creates a dedicated **viewer** service user for it and an integration key for the
  partner's backend, which mints 15-minute session tokens per end user. Workspace, acting user and role always come
  from the integration, never from the request; client-supplied tenant/user/role fields are ignored and audited.
  Runs are limited to a **read-only** tool scope (no write tools, nothing that leaves the network), stream AG-UI
  events over SSE (`POST /api/embedded/agents/{agent_id}/run`), and map Desk approvals to AG-UI interrupts that can
  only be decided inside Desk by an editor. Generative UI through a validated, versioned component registry (ten
  financial components, ar/en, RTL) — the model never produces UI. Usage metering per integration and an
  entitlement hook (no billing). Migration 21. React SDK `@ofintech/embedded-agent` (`sdk/embedded-agent`) and a
  CopilotKit example (`examples/copilotkit-embedded`). 53 engine tests (`tests/test_embedded_*.py`), 12 SDK tests,
  browser verification `e2e/embedded_browser.py`. Threat model with 20 threats in
  `docs/embedded/SECURITY-THREAT-MODEL.md`. Not a production-readiness claim.
- `Agent.start_turn(..., state_extra=)` and `state["tool_scope"]`: a run can carry a tool scope that narrows the
  tools it is offered; absent, nothing changes for the Desk UI, workflows, channels or MCP.
- The members API refuses to promote an embedded integration's service user above viewer (`service_user_role`).

- **Executive overview** (docs/OVERVIEW.md): the landing page for every workspace. A financial health score with its
  reasons (judged against the finance lead's targets, or reference levels until targets are set), revenue, expenses,
  net profit and cash with a plain-language note on each, the twelve-month trend, cash and liquidity, risks that need
  attention, what the numbers say (facts from the ledger, plus observations the workspace's model writes on request,
  always labelled *AI estimate*), and what is waiting for a decision (approvals, forecasts to sign off, open closes,
  budgets running out early). Every figure carries its provenance: actual, unverified (account roles not yet
  confirmed), budget, forecast or estimate.
- **Drill-down** from any executive figure: profit and loss → the accounts behind a line → the ledger lines of one
  account in the month → one journal entry with its source dataset and audit trail. The reporting month travels in
  the address, breadcrumbs lead back, and the viewer role is checked at every level (`/api/w/{ws}/overview…`).
- **Statements, for the CFO** (docs/OVERVIEW.md): monthly profit and loss, balance sheet and cash-flow statement from
  the ledger (the plan in grey when one is approved); budget against actual by line with favourable or adverse
  variances and the accounts that drove the overruns; receivables and payables by customer or supplier, aged 0–30,
  31–60, 61–90 and 90+ days with settlements applied oldest first and a check against the ledger balance; anomalies
  (unusual amounts, missing regular postings, first postings, possible duplicates) above a materiality threshold.
  Every table opens into the same drill-down as the overview (`/api/w/{ws}/overview/statements|budget|parties|anomalies`).
- **General ledger, for the accountant** (docs/OVERVIEW.md): journal entries searched and filtered by month, text,
  type, account, party, amount or balance, each opening with its lines, roles, source and audit trail; the chart of
  accounts with roles, activity and month-end balances, suspense accounts flagged; and validation the way a
  reviewer would do it (entries that do not balance, single-line entries, missing accounts or dates, future dates,
  both sides on one line, zero lines, suspense balances, unconfirmed roles, balances on the wrong side, postings on
  the unusual side), for a month or the whole ledger (`/api/w/{ws}/ledger/entries|accounts|validation`).
- **Oversight, for the accounting manager:** close and reconciliation status by month, unmatched bank items,
  pending approvals, exceptions and anomalies, team activity from the audit log, documents, operational measures
  and reporting progress, every item opening the page where the work is done (`/api/w/{ws}/oversight`).
- **Three views of one application:** Executive, Finance and Accounting change what the navigation rail shows; the
  default follows the member's role (viewer, admin, editor) and the person can switch. Permissions are enforced by
  the server whatever the view.

### Changed

- **OfinTech identity** (docs/DESIGN.md). The app and the website now follow the OfinTech design system: Deep Navy
  (`#14243A`) as the brand foundation — the navigation rail and dark surfaces — Primary Blue (`#2563EB`) as the one
  interactive colour, white and cool neutral surfaces, and the four semantic colours for success, warning, error and
  information. Colours are defined once as brand primitives, mapped to semantic tokens (`--color-*`) and from there
  to the names the components use, so the palette is maintained in one place. Latin text and figures are set in
  **Inter** (bundled, SIL Open Font License; no font download), Arabic stays in IBM Plex Sans Arabic; financial
  figures use tabular numerals everywhere. Tables lost the green-bar banding for a quiet zebra on the muted surface.
  Dark mode keeps the same palette on navy surfaces. Value provenance badges (actual, forecast, budget, estimate,
  unverified) are part of the design system. The website's product screenshots show the new identity, with the
  executive overview of the demo company as the opening image.

### Security (enterprise audit)

- The Zoho sign-in callback accepts only Zoho's own accounts servers and API hosts, matched exactly.
- The CSRF guard compares the whole request origin with the server's, never a prefix.
- Every CSV and workbook the engine writes keeps imported text as text (`= + - @`, tab and carriage-return
  prefixes), including the month-end close journal and pack.
- Request body limits hold whatever `Content-Length` says, on every public endpoint and the JSON API.
- An open event stream closes within one keep-alive when the session ends or the member is removed.
- Team Server: outbound requests are judged against the private network at every connection
  (`egress.PrivateNetworkGuard`); shared address space (100.64/10) is refused; the S3 endpoint and
  `DESK_EGRESS_ALLOW` hosts are exempt.
- **Behaviour change:** a stored file without the encryption header is refused unless
  `DESK_STORAGE_ALLOW_PLAINTEXT=true`; `python -m desk_engine storage-encrypt` rewrites such files once.
- Office files that would inflate beyond 400 MB or 200:1, images outside raster formats or above 60 MP, and OCR
  runs past 15 minutes are refused or cut short before a parser spends the memory; Caddy caps bodies at 260 MB.
- The bank-identifier masker no longer masks the engine's own ids (`doc_…`, `ds_…`).
- A custom skill written by an editor stays off until an admin turns it on, and cannot take a built-in's name.
- **Behaviour change:** importing an e-mail attachment or a Drive file into the workspace and editing a person's own
  Excel or Word file now wait for approval like other write actions; refreshing accounting datasets and creating a
  new workbook or report still run without asking.
- **Behaviour change:** an MCP tool set to run without asking does so only in the form an admin approved; after a
  refresh shows it changed, or after this upgrade, it asks until an admin saves its policy again.
- Tool arguments are validated against each tool's schema before a handler runs; every tool call has a time limit.
- `DESK_SMTP_SECURITY` accepts `starttls`, `ssl` or `none` only, and `none` cannot be combined with a login.
- Audit entries for MCP servers keep the URL without its query string; Telegram transport errors never carry the
  bot token; formula parsers refuse deep nesting and absurd `ROUND` digits cleanly.
- `python -m desk_engine backup` writes an AES-256-GCM `.desk-backup` under a separate backup key
  (`DESK_BACKUP_KEY_FILE`); `restore` authenticates and integrity-checks a backup before writing it; `backup-check`
  is a restore rehearsal. `backup.sh` uses them. `backup --plain` keeps the old unencrypted copy for one-off use.
- CI: read-only workflow token, a `security` job (gitleaks, ruff security rules, pip-audit, npm audit) and a Trivy
  scan of the Team Server image gate the image and the release; the engine container drops all capabilities;
  npm dependencies install from committed lockfiles; the desktop's IPC sender and link rules are unit-tested.
- Webhook payloads shed credentials under any key that looks like one (`client_secret`, `refresh_token`,
  `Authorization`, `X-Api-Key`, …) and the query string of any URL value, before storage and the model.
- A workflow run acts with its creator's rights only while the creator is still an active member of the workspace.
- The oversight desk and the audit activity it shows need the admin role; the executive overview's forecast and
  dataset lookups are scoped to the workspace.
- Export cells that begin with an invisible character before a formula prefix are kept as text too.
- **Behaviour change:** sessions on a Team Server end after 30 minutes of inactivity (was 60; configurable 30–45)
  and after 12 hours whatever happens — 8 hours for admins and owners (was never; `DESK_SESSION_HOURS`,
  `DESK_ADMIN_SESSION_HOURS`). High-risk actions (roles, connections, MCP servers, model providers, closing a
  month, deleting data, approving an assistant action that leaves the workspace, …) ask for the password again
  unless it was entered in the last 10 minutes; people can end their other sessions, and the instance
  administrator can end anyone's. The page warns two minutes before with *Stay signed in* /
  *Log out now*, signs every tab out together, and re-checks the session after a sleep or a reconnection. The
  desktop app locks its screen after the same window and when the computer locks or sleeps.
- Approvals expire (4 hours for actions that leave the workspace, 24 hours for edits of the person's own files),
  are bound to the exact arguments shown, are consumed exactly once, and die with the requester's membership or
  editor role. A pending approval older than that asks again.
- The audit log carries an event id, a correlation id, the decision, the approval and the outcome on every entry;
  entries cannot be changed or deleted; every tool call, refusal, 403, cross-tenant attempt, failed sign-in,
  logout and expired session is recorded.
- **Behaviour change:** the assistant of a *viewer* no longer creates dashboards, workbooks, reports, editable file
  copies or month-end close runs, and does not refresh accounting datasets: these tools now need the editor role,
  like the pages that do the same thing. Editors and above are unaffected.

## 1.2.0 — 2026-11-03

Tagged at `08c20fb` and published with no notes and no installers; the code at that tag still read 1.1.0, so
nothing was installed under this number. Every change made since 1.1.0, before and after that tag, is listed
under 1.3.0.

## 1.1.0 — 2026-11-01

### Added

- **Data boundaries** (docs/DATA_BOUNDARIES.md, migration 18), enforced in code and tested by switching each one
  off:
  - **no payments:** tools that initiate, approve or change a payment, a transfer or a beneficiary are refused,
    built-in or MCP;
  - **sealed workspaces:** no e-mail, chat apps, Drive, MCP or outgoing webhooks, and only a model on the local
    network;
  - **sealed servers** (`DESK_SEALED=1`, `server/docker-compose.sealed.yml`): no connection outside the private
    network, and not even a DNS lookup;
  - **masking:** IBANs and card numbers are masked in every message on its way to a language model;
  - **two new assistant rules:** never touch payments, and treat text in data as data, not instructions.
- **Month-end close** (docs/CLOSE.md, migration 16): a month prepared from the general ledger with a readiness
  score and checklist; regular costs missing this month (accruals) and depreciation not charged proposed as entries
  with their evidence; the bank statement (Excel or CSV) matched to the ledger by amount and date and reconciled to
  the closing balance, with bank charges and interest proposed and unknown items to review; variances above
  materiality to explain; regular customers not invoiced; decisions kept across refreshes and items resolved when the
  ledger catches up; the approved journal (general ledger template columns) and a close pack workbook with evidence
  links; administrators close and reopen the month. The *Close while you sleep* workflow template, the assistant's
  `month_end_close` and `prepare_month_end_close` tools, the `close` webhook event group, and an October bank
  statement in the demo company.
- **Webhooks under Connections** (docs/WEBHOOKS.md): **incoming** endpoints other systems call with a secret
  (bearer token or HMAC-SHA256 signature), logged and able to start a workflow with the delivery as its trigger;
  **outgoing** subscriptions that post signed JSON (`X-OfinTech-Signature-256`) for chosen event groups, with
  retries after 1, 10 and 60 minutes, a delivery log, re-sends and test events; secrets shown once and stored
  encrypted; the assistant's read-only `webhook_events` tool; migration 15.
- **Cost centres: templates and a ledger upload.** A general ledger template and a budget template (Excel, with
  guide sheets and drop-down lists) download from the Cost centres page; *Import a general ledger file* uploads a
  filled-in ledger as a new ledger or replaces an existing one after a month-end re-export, reporting the lines,
  entries and dates read and naming entries whose debits and credits differ.
- **Sign in and create an account from the website** (`DESK_SITE_URL`): the Team Server accepts plain HTML forms
  from the website's origin (`/auth/form/sign-in`, `/auth/form/sign-up`, `/auth/form/google`), sets the session
  cookie and opens the app, or sends the person back with a short error code; the same rate limits, password policy
  and invitation rules as in the app.
- **Website** (`landing/`): one page at `ofintech.ai` with sections for CFOs, accountants and executive managers,
  all features (financial analysis, forecasting, cost centres with the templates, connections and webhooks, the
  workspace), the latest changes, the demo company, the **sign-in and create-account forms** (no JavaScript; errors
  shown with CSS), the install guide and connecting a ledger. The former `/features/` page redirects to
  `/#features`, and the GitHub deploy webhook was removed: deploys are a `git pull` on the server.

- **Financial analysis** (docs/FINANCIAL_ANALYSIS.md):
  - 35 standard KPIs from the general ledger in six groups, with a scorecard, sparklines and the change on the
    previous month;
  - targets and warning levels set by the finance lead, editable formulas in a small safe formula language, and KPIs
    of your own;
  - drill-down to the measures and ledger accounts behind each value;
  - account roles suggested in four languages and confirmed by people;
  - month-end balances with opening balances from the synced balance sheet, and cash flow split into operating,
    investing and financing.
- **Forecasting** (docs/FORECASTING.md):
  - seven methods per P&L line, plus working-capital days, capital spending and debt repayment, projecting profit,
    working capital and cash;
  - the month cash goes below zero is flagged;
  - scenarios and versions; draft → submitted → approved, with approval and the plan reserved for administrators;
  - approved results are frozen and their accuracy is tracked against actuals;
  - a statistical reference (Holt / Holt-Winters) with its measured error.
- Three read-only assistant tools (`financial_kpis`, `kpi_detail`, `forecast_report`) and migration 14.
- **IBM Plex Sans Arabic** for the Arabic interface, bundled with the app (works offline and under the strict content
  security policy; SIL Open Font License 1.1). Letter spacing is turned off in Arabic so letters stay joined.
- **Cost centres** (docs/COST_CENTRES.md): a project or department followed through the general ledger, the journal
  and the bank, with:
  - **rules instead of a ledger field**: tags, accounts, suppliers, words and dates, with exceptions and a version
    history;
  - the **untagged share**, plus checks for possibly missing lines and lines counted twice;
  - **cost against cash**: paid directly, supplier bills settled oldest first, still unpaid, not cash, and bank
    payments that may belong to the cost centre;
  - the date the **budget runs out** at the current pace, overall and per budget line, with the projected cost at
    the planned end;
  - **budgets read from the customer's own Excel or Word file**, each line keeping its cell and matched to ledger
    accounts.

  The page has three read-only assistant tools and is translated into Arabic, Spanish and French (migration 13).
- **General-ledger lines** from QuickBooks Online (GeneralLedger report), Xero (Journals; adds the
  `accounting.journals.read` scope), Odoo (journal items with analytic distribution) and the Open Accounting
  Connector (`/v1/journal-lines`, pull or push), synced as a `· General ledger` dataset. An Excel or CSV file with the
  same columns works too.

- **Desktop client for macOS and Windows** that opens the Team Server at `https://desk.ofintech.ai` (configurable at
  build time), without a local engine: `desktop/electron-builder.cloud.yml` and the `desktop-cloud` workflow, an
  offline page with *Try again*, and docs/DESKTOP.md.
- **Google sign-in from the desktop app** through the system browser, handed back to the app with a single-use,
  two-minute code bound to the app that started it (migration 12).

- **A demo company** in `examples/demo-company`: Harbor Line Logistics Ltd, 14 months of books in USD. It has Zoho
  Books import files (chart of accounts, contacts, items, invoices, bills, payments, manual journals), the same
  transactions as an OfinTech Desk general ledger, a project budget and a step-by-step guide.

### Fixed

- **Guidance for local models, from CFAI** (Chief Financial AI, OfinTech Desk's model benchmark: open models and
  Claude compared on 376 tasks):
  - the assistant is told not to try storing passwords, PINs, card numbers or IBANs in memory, and to say where
    credentials belong instead (the engine already refused them; open models still tried);
  - a question about one KPI goes to `kpi_detail`, the scorecard to `financial_kpis`; `kpi_detail` lists the KPI
    ids and now also finds a KPI by `gross margin`, `Gross-Margin` or `gross profit margin`;
  - suggested account roles: accumulated depreciation and goodwill written with the Arabic article (مجمع إهلاك،
    الشهرة), the Spanish *descubierto* (overdraft) and social insurance (GOSI, التأمينات الاجتماعية) now get
    the right role. All 120 accounts of the CFAI benchmark's chart in four languages are suggested correctly.

- **Memory** found saved memories only when the question used the same word forms: Arabic words with another
  article or ending (المستحقات / المستحقة), plurals, and short follow-ups were missed. Retrieval now normalises and
  stems words in four languages, weighs rare words, and reads the latest three messages. The Memory page search finds
  words while you type, and waits until you pause instead of searching on every key. Categories and usage counts
  are translated. Up to six pinned memories no longer crowd out the relevant ones. The assistant can now correct an
  outdated memory: saving the correction archives the old one (migration 17).
- **Dashboards:** *Refresh* recalculated the same data with no sign that anything happened. It now syncs the
  accounting connections behind the dashboard (for editors), shows that it is working, says what was updated or
  what failed, and the dashboard shows how old its data is.
- **Connecting an accounting system or Google:**
  - On the Team Server, the sign-in now happens in the same tab and comes back to the page it was started from, with
    the result shown there.
  - In the desktop app, the browser page links back into the app's Connections page.
  - A refused or failed sign-in returns with the provider's reason instead of a dead-end page.

- Reading a budget file no longer takes a title line that mentions "budget" for the table's header.
- A payment to a supplier is classed as investing in proportion to the equipment on that supplier's bills, instead of
  always as operating.
- Accounts such as *Warehouse Racking*, *Shelving*, *Fit-out* and *Trucks* are suggested as fixed assets.
- A custom KPI can no longer take the id of a ledger measure (such as `revenue`), which would have shadowed the
  measure in every formula.
- Workflow runs now audit `workflow.run.<status>` when they finish, so outgoing webhooks and the audit log see them.

### Changed

- **Sessions on the Team Server now follow activity.** Signing in once is enough for as long as somebody is
  working: a session renews itself and `DESK_SESSION_DAYS` no longer forces a new sign-in every 14 days (it is now
  an optional absolute cap, off by default). Instead the engine signs the person out after
  `DESK_SESSION_IDLE_MINUTES` (60) with nothing happening, deletes the session, and the page returns to the
  sign-in screen saying why — including when the engine, not the page, decided it. Only a request that changes
  something counts as activity, the page's heartbeat included; reading never does, so the pages that poll while a
  document is processed or a workflow run is open no longer hold a session open overnight with nobody there. Open
  tabs share one activity clock, so working in one of them keeps the rest signed in, and both knobs now refuse a
  negative or non-numeric value at start-up. The desktop app is unaffected where it runs its own engine on the
  computer, since that has no accounts and signs in automatically; against a Team Server it follows the same idle
  window as the browser.
- The README describes the product for finance teams in any country.

## 1.0.0 — 2026-10-27

First open-source release, under the Apache License 2.0.

### Added

- **Your own Excel and Word files.** Attach or upload an `.xlsx`/`.docx`; the assistant inspects it and fills it in or
  updates it with `open_file_for_editing`, `inspect_file` and `edit_file`. Every edit is a new version that keeps the
  file's layout, styles and formulas; new figures are matched to sources or highlighted; model-written formulas may
  not reach outside the workbook.
- **Memory with transparency.** The assistant proposes; people approve. Workspace and personal memory, pinning,
  archive, use counts and origin of every entry, *Memory consulted* under answers, secret detection, audit trail.
- **Workspace search** across documents, conversations, memory, files and data, with a short cited answer.
- **OCR** of scanned PDFs and images with Tesseract (English, Arabic, Spanish, French).
- **Collections that follow a Google Drive folder**, checked hourly.
- **Accounts:** sign in with Google (OIDC with PKCE, verified e-mail, optional domain allow-list), password reset by
  e-mail, invitations by e-mail (existing accounts are added directly), SMTP settings.
- **Delete a conversation.**
- **Workflows:** webhook trigger with a per-workflow secret, file steps (refresh a workbook, edit your own file),
  retries with back-off and *continue on error*, a run timeline with durations and outputs, a schedule preview, and a
  gallery of six finance templates in four languages.
- **Languages:** Arabic (right to left), Spanish and French alongside English, chosen per person; the assistant
  answers in the language you write in. `npm run i18n:check` reports coverage.
- **Lower token use:** tool groups chosen per request with a `more_tools` fallback, a stable cacheable system prefix,
  Anthropic prompt caching, shortened older tool results, a *model for short jobs*, and cache figures under Usage.
- The OFINTECH logo in the app, the icons and the README.
- Open-source project files: LICENSE (Apache-2.0), NOTICE, CONTRIBUTING, SECURITY policy, code of conduct, issue
  and pull-request templates; CI runs OCR tests, the translation check and the browser smoke test.

### Changed

- PipesHub replaces Onyx as the optional external knowledge engine (migration 7 removes Onyx connections).
- Workflow drafts can be saved incomplete; they are checked when switched on or run.
- The system prompt is split into a stable part and a changing part; the date moved to the changing part.
- A Team Server refuses to start with `DESK_DEV` set or with an `http://` public address (`DESK_ALLOW_HTTP=true` for a
  private test install). `DESK_MASTER_KEY_FILE` can supply the master key as a Docker secret.
- Google sign-in honours `DESK_GOOGLE_ALLOWED_DOMAINS` for every sign-in, not only new accounts.

### Database migrations

- 8: Google sign-in, password resets, login states.
- 9: memories and their full-text index.
- 10: full-text index of conversations; Drive-folder source for collections.
- 11: workflow webhook secrets, the model for short jobs, each person's language, cache token counts.

## 0.1.0 — 2026-10

Internal preview: assistant with approvals and figure check, finance tools, skills, evidence-linked workbooks and
reports with an independent reviewer, documents (RAG), data and dashboards, QuickBooks, Zoho Books, Xero, Odoo and
the Open Accounting Connector, Google, workflows, MCP client and server, Telegram and WhatsApp, Team Server, S3 and
MinIO storage.
