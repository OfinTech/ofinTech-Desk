# Evidence-linked files

When asked for a workbook, a schedule, a pack or a report, the assistant produces an Excel workbook, and for a
report also a Word document. Every figure in these files can be traced. A reviewer who is not part of the
conversation then checks the file before anyone shares it.

## 1. Every figure has a source or a formula

| What the figure is | How it was produced | What you see |
|---|---|---|
| **Input from a dataset query** | The table's rows come from a query of an imported spreadsheet or of data synced from QuickBooks, Zoho Books, Xero, Odoo or another connected system. | Blue in Excel. Its note names the dataset, the system and the filters, for example *Account = Rent · Period = Mar 2026 · sum of Amount over 14 rows*. In the app you can drill down to those 14 rows. |
| **Input typed into a table** | The engine looks for the number in the conversation's tool results and the user's messages. It prefers a line that also mentions the row's label. | Blue, with the line it was found in, for example a row of an accounting report or a passage of a contract. |
| **Input with no source** | The number appears nowhere in the conversation. | Shaded yellow, with a note and an automatic *high* finding. It stays in the file, but nobody can mistake it for a checked figure. |
| **Formula** | Computed columns, totals and KPIs. | A live Excel formula (black), for example `=B5-C5` or `=IFERROR((B8-C8)/C8,"")`. Totals of ratio columns are ratios of the totals, not sums of ratios. |

Every row also has a **Ref** column. It links to the **Sources** sheet, which lists each source with its system,
the time it was retrieved, what was used, and a link that opens the source in OfinTech Desk. The desktop app
registers `ofintech-desk://` links for this; on a Team Server the links are the server's own addresses.

In **reports**, the narrative quotes figures from the tables through placeholders such as `{{pl.total.variance}}`
or `{{[pl:Revenue:actual] / [pl:total:actual] | percent}}`, so a sentence cannot drift from its table. Each
figure carries a marker:

- `[S2]` links to source S2.
- `[C1]` links to calculation C1, shown with its formula and the workbook cell it refers to.

Literal numbers in the text are traced the same way as typed inputs, and highlighted with a Word comment when they
have no source.

**Decimals.** A file keeps the currency it was built in. In KWD, BHD, JOD and OMR an amount always shows three
decimals (`400.250`), and another number shows its third only when it has one; whole numbers, percentages and dates are
as in any other currency. In these four currencies a figure is also traced more closely:

- an amount in a table must agree with its source to the fils, so 400.25 is not 400.253;
- another number, and a number written into a workbook someone uploaded, must agree to three decimals when it has a
  third one, and to two when it does not;
- a figure written in the text of a report or in a Word document must agree to the decimals it is written with:
  `400.250` is traced to three, `400.25` to two;
- whole numbers, percentages and short forms such as `1.25m` are traced as in any other currency.

Everything in the other currencies is shown with two decimals and traced to the cent. A new version lists an amount or a
number that changed by one fils.

**Figures read outside a conversation.** Code that builds a file from figures it read itself (a scheduled job, an
edition's own workflow) passes those results to `Files.create(..., evidence=Evidence.from_results(results))`.
Each result is the tool's name, its arguments, what it returned and when it was read; a typed figure found in them
is traced and named exactly as a conversation's tool result would be. Without evidence and without a conversation,
every typed figure is *without source*. A refresh traces against the file's conversation, or against fresh results
given to `Files.refresh(..., evidence=...)`; a file that had only supplied results is built again rather than
refreshed without them.

## 2. Live formulas, not pasted values

The assistant never writes Excel formulas itself. It writes short expressions over column names:

```
variance      actual - budget
variance %    (actual - budget) / budget          (format: percent)
with VAT      ROUND(amount * 1.15, 2)
KPI           ([pl:Rent:actual] + [pl:Travel:actual]) / pl.Revenue.actual
```

The engine parses each expression (there is no `eval`) and compiles it to an Excel formula with the right cell
references. It also calculates the value itself, using Excel's rules:

- an empty cell counts as zero in arithmetic, and `SUM`, `AVERAGE`, `MIN` and `MAX` leave it out;
- a division by zero shows blank;
- `ROUND` rounds half away from zero at 15 significant digits.

The app therefore shows the same numbers Excel will. The tests recalculate every generated workbook in LibreOffice
and compare each formula cell with the engine's value.

Available functions: `ABS`, `ROUND`, `MIN`, `MAX`, `SUM` and `AVERAGE`, with `+ - * /` and brackets.

You can refer to a cell as `[table:row:column]`, where the row is `total` or the label in the table's first
column. `table.row.column` also works when the row is a single word. Pivot tables (for example months as columns)
get a row-total column automatically.

## 3. An independent reviewer (maker and checker)

Each new file and each new version goes through two checks.

1. **Automatic checks**, run instantly:
   - figures without a source;
   - formulas left blank by a division by zero;
   - tables whose query returned no rows;
   - report figures without a source.
2. **The reviewer.** This is a separate model call. You can choose a different model under **Settings → Files and
   review**, which makes the check more independent.
   - **What it sees:** only the file (every cell with its address, value, formula and source), the list of sources,
     and read-only tools to re-query datasets, search documents or recalculate. It never sees the conversation that
     produced the file.
   - **What it looks for:** figures that disagree with their sources or with each other; arithmetic, sign, period,
     unit and currency errors; formulas that do not match their labels; statements the tables do not support; and
     tax or regulatory claims stated as definitive.
   - **How it reports:** it records each finding against a cell (`P&L!C7`), a paragraph (`P3`) or the whole file,
     with a severity of high, medium or low.

**Where findings appear:**

| Place | Form |
|---|---|
| Excel | A note on the cell and a row on the **Review** sheet |
| Word | A comment from *OfinTech Reviewer* on the paragraph |
| App | The finding is listed next to the cell or paragraph it concerns |

**Handling findings:**

- **Resolve or dismiss.** Editors can resolve or dismiss a finding, and the files are rewritten without it. Every
  decision is audited.
- **Revise.** The assistant can read the open findings (`get_file_review`) and save a corrected version.
- **Refresh.** *Refresh data* runs the queries again, saves a new version, and lists the figures that changed since
  the previous version.

The reviewer's findings help a person review the file. They are not an audit opinion and do not replace one.

### Measuring the reviewer

How many errors a reviewer finds depends on the model and on the instructions it is given, so it has to be measured,
and measured again when either changes. `engine/tests/reviewer_eval.py` does that on 42 invented files: 21 pairs of a
clean file and its twin with exactly one error. There are three pairs for each of seven kinds: a total that does not
add up, a figure that disagrees with its source, a wrong period, a reversed sign, a wrong unit or currency, a
percentage on the wrong base, and a sentence the table does not support. Some clean files hold something unusual that
is right, such as a rounding difference with its note. The files, with each error's place and kind, are in
`engine/tests/fixtures/reviewer_eval_files.json`. The app builds them, and its own reviewer reviews them.

```bash
cd engine && python -m tests.reviewer_eval --base-url http://localhost:11434/v1 --model <model>
```

The key, where the endpoint needs one, is read from `DESK_EVAL_API_KEY` (or the variable named by `--api-key-env`).
`--repetitions 3` reviews every file three times. One review of the set is at least 42 model calls, and up to ten for
each file.

| Word in the report | Meaning |
|---|---|
| Found | A finding names the planted error at its place: by a word for that kind of error, or with the right figure. On the whole file, or on another cell, its words must also say which place is meant |
| Repeat | A second finding of the same error. It counts for nothing |
| False alarm | Every other finding, whatever its severity, on a clean or a planted file |
| Not scored | The review failed, was cut off or reached the step limit. It is never read as "found nothing" |
| Pair right | Both files scored, the error found, and no false alarm in either |

The verdict is one line that starts with the pairs. A reviewer that records nothing and one that flags everything both
have none right. The line names the model, the date and the run: **quote no figure without the three.** Severity is
reported beside the counts and does not change them. The automatic checks find none of these errors, so all that is
counted is the model's own.

What to keep in mind when reading a score:

- **The scorer knows few words, and only English ones.** A finding at the right place in words it does not know is
  listed as a false alarm marked "right place". Read those before quoting a figure.
- **21 errors are few.** One more or less is 5 points, and three of a kind show only that a kind is missed altogether.
  Compare two models or two sets of instructions on the same files, pair by pair and over several repetitions.
- **The files are small, and each figure shows its own source line.** In a file built from one long report the reviewer
  sees only the first line used from it, and has to read the rest with its tools. This set does not measure that.

Every build runs the scoring with replies written by hand: a reviewer that finds everything, one that records nothing,
one that flags everything, one at the right place with the wrong error, an uneven one, and one that breaks off. They
prove the scoring and are no model's result. `python -m tests.reviewer_eval` prints their scores.

## 4. Your own Excel and Word files

The assistant can also work **in a file you already have**: a company template, last month's management pack, a
reconciliation, an engagement letter. Your layout, styles, number formats and formulas are kept.

1. **Add the file.** Attach it in a conversation (paperclip) or use **Files → Add your Excel or Word file**. It is kept
   as version 1, untouched.
2. **The assistant reads it** with `inspect_file`: for a workbook, the non-empty cells of a sheet or range with
   formulas and their last saved values; for a document, numbered paragraphs (P0, P1, …), tables (T0 with rows R0,
   R1, …) and placeholders such as `{{client_name}}`, `[[fee]]` or `<<date>>`.
3. **It edits** with `edit_file`, and each call saves a new version:

| Workbook (.xlsx) | Document (.docx) |
|---|---|
| `set_cell` with a value or a formula | `fill` placeholders by name |
| `append_row` (at the end or below a row, copying the row's style) | `replace_text` |
| `add_sheet` with rows | `set_paragraph`, `insert_paragraph` (with a style such as *Heading 2*) |
| `rename_sheet` | `set_table_cell`, `add_table_row` |

**Every new figure is checked.** A number written into a cell or text is matched to the conversation's evidence (tool
results, documents, your messages, saved memory). A match is recorded in the version's change list and, in Excel, as
a cell note *Source: …*. A number without a source is shaded yellow (Excel) or highlighted (Word), listed as *without
a source*, and becomes a finding to resolve. Formulas are written as live formulas, after a check that they stay
inside the workbook.

The file page shows the contents, the changes of each version with the source of every new figure, the checks, and
all versions for download. **Ask the assistant** opens a conversation about the file.

Limits: `.xlsx` and `.docx` up to 25 MB. Macro-enabled (`.xlsm`), old (`.xls`, `.doc`) and password-protected files
are refused; save a copy as `.xlsx`/`.docx` first. Charts, images and pivot tables in an existing workbook are not
kept by the Excel library used here; the app warns before the first edit of such a file, and version 1 keeps them.

## 5. Folders, and documents kept as they are

Files has folders. A folder can sit inside another, eight deep at most, and a file sits in one folder or at the
top level. Files that existed before folders are at the top level, where they were.

A folder takes any document, up to 25 MB each:

| What you add | What happens to it |
|---|---|
| Excel `.xlsx`, Word `.docx` | As in section 4: the assistant can read it and fill it in, and every edit is a new version |
| PDF, PowerPoint, CSV and other text, the older Office formats (`.xls`, `.doc`, `.ppt`), OpenDocument, pictures of documents, e-mail files | Kept exactly as it arrived, with one version. It opens by downloading it. The assistant does not read it; to have a PDF searched and quoted, add it under Documents as well |
| A program, a script, a web page, an archive, a file with macros | Refused |

A file is refused by its name, and by its first bytes when the name lies: a program renamed `invoice.pdf` does
not get in. A download is always sent as an attachment and never shown in the page.

**Tidying never destroys.** Deleting a folder moves what is in it, files and folders, to the folder above, and
removes the one folder. A folder that is not empty is not deleted until you confirm that. Moving, renaming and
deleting are on the audit log. A viewer reads; an editor changes.

**A file the assistant builds can go into a folder.** `create_workbook` and `create_report` take a `folder_id`, and
so does `Files.create`; without one the file is at the top level. A folder of another workspace is refused. A new
version stays in the folder its file is in now, so revising a file never moves one a person has moved.

## In the app

The **Files** page lists every file with its verification count, for example *46 traced · 30 formulas · 2 without
source*, and its review status. Open a file to see each sheet with column letters and row numbers. Select any figure
to see its evidence:

- for an input: the source, the quoted line and the underlying dataset rows;
- for a formula: its readable and Excel forms;
- any review findings on it.

Files can be downloaded as Excel or Word for any version and can be commented on. They are stored in the
workspace's file storage: the local folder, or MinIO / S3, encrypted.

## API

`POST /api/w/{ws}/files` takes the same JSON definition the assistant uses. Workflows and integrations can call it
to produce evidence-linked files without a conversation. Without a conversation there is nothing to trace typed
figures against, so prefer query tables there. The other endpoints:

- `GET /api/w/{ws}/files/{id}` returns the model, versions and findings.
- `GET …/cell?a=Sheet!C7` returns the evidence of one figure.
- `GET …/download?format=xlsx|docx&version=n` downloads a file.
- `POST …/refresh` and `POST …/review` refresh the data and start a review.
- `PATCH …/findings/{id}` resolves, dismisses or reopens a finding.
- `GET /api/w/{ws}/files` lists every file with its `folder_id` and `folder_path`; `?folder=<id>` gives one folder
  and `?folder=root` the top level.
- `GET /api/w/{ws}/files/folders` lists the folders with their paths and what each holds; `POST` creates one
  (`{"name": "Bank", "parent_id": null}`); `PATCH …/folders/{id}` renames (`name`) or moves
  (`{"parent_id": …, "move": true}`; the top level is `null`); `DELETE …/folders/{id}` removes an empty folder,
  and with `?confirm=1` one that is not, moving its contents up.
- `POST /api/w/{ws}/files/{id}/move` (`{"folder_id": …}`) puts a file in a folder.
- `POST /api/w/{ws}/files/upload` (multipart `file`, and `folder` for a folder's id) keeps your own `.xlsx`/`.docx`,
  or stores any other document as it is; `GET …/inspect?sheet=&range=`
  lists its contents; `POST …/edit` with `{"edits": [...], "note": "…"}` applies the same edits as the assistant (used
  by workflow file steps).
