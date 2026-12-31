# Search and the document knowledge base (RAG)

The assistant answers questions about policies, contracts, board minutes, audit letters and statements by searching
the workspace's documents. It quotes the passages it used and cites them as [1], [2] with the document name and page.

## Workspace search

The **Search** page (Ctrl/Cmd + K from anywhere) runs one query over:

| Source | What is searched | Permissions |
|---|---|---|
| Documents | passages (keyword + semantic), including scans read with OCR | the workspace |
| Conversations | every user and assistant message (SQLite FTS5) | shared conversations, and your own private ones |
| Memory | saved memories | workspace memories, and your personal ones |
| Files | names and row labels of workbooks, reports and your own files | the workspace |
| Data | dataset names and columns | the workspace |

**Answer** adds a short reply (at most about 120 words) written only from the numbered results, citing them as [n].
It is one model call with no tools, made with the workspace's *model for short jobs* if one is set (Settings →
Models). The assistant has the same search as the `search_workspace` tool, without the documents, which it searches
with `search_documents`. Each thing found is one line of the tool's answer. A line from a conversation is what
somebody said: a figure found only there is listed under the assistant's answer as said before, not as read from
the books. A line from a memory counts as that memory.

An agent of Agent Studio that is given this ability searches less than a person does: no conversation, and of
memory what its version lets a run be told, never a personal memory. Files and data are searched as for anybody
(`docs/agent-studio/05-permissions-and-governance.md`, "What an agent's search reads").

## How it works

```
upload / chat attachment / Gmail attachment / Google Drive (single files or a followed folder)
   → text extraction (PDF text layer, Word, Excel, CSV, text, Markdown, HTML, e-mail, JSON)
   → OCR with Tesseract for images and scanned PDFs (English, Arabic, Spanish, French)
   → passages of about 1,600 characters with a small overlap, keeping page numbers and headings
   → full-text index (SQLite FTS5, BM25, English stemming, Arabic folded to one form)   always on, local
   → embeddings via your model provider (optional)                 semantic search
search_documents: keyword ranking + semantic ranking merged with reciprocal rank fusion
```

- **Keyword search** works with no set-up and keeps everything on the device or server.
- **Text-layer PDFs.** Arabic lines are read in their written order. English identifiers and numbers in a mixed line
  stay in their written order too. Scanned pages still use OCR.
- **Arabic is folded to one form, before it is indexed and before it is asked** (#105). The four forms of alef
  (أ إ آ ا), alef maqsura and yeh (ى ي), teh marbuta and heh (ة ه), a tatweel drawn in the middle of a word, and
  Arabic-Indic or Persian digits are each one thing to the index. A word is kept both as it was written and with
  its article and the particles joined to it taken off, so «الفاتورة»، «فاتورة»، «بالفاتورة»، «وفاتورة» and
  «وبالفاتورة» find one another, and «وللشركة» is reached by «شركة». A particle comes off only when three letters
  remain, so «بنك»، «وصل»، «فرع» and «كشف» keep theirs, and a search for «وصل» cannot reach a passage that says
  «صلة». The passage itself is stored as it was written, so a result shows the spelling the document used. The cost
  is disk: the folded text is kept beside the original, and the index holds about half again as many words on
  Arabic prose. The folding is applied by the triggers through a function the engine registers on its connection
  (`desk_index_text`), so a change to `messages`, `memories` or `doc_chunks` made from an outside sqlite3 tool,
  without that function registered, fails rather than storing a row the index cannot find.
- **Semantic search** turns on when an admin chooses an embedding model under **Documents → Search settings**. Any
  provider with an OpenAI-compatible `/embeddings` endpoint works: OpenAI (`text-embedding-3-small`), Gemini
  (`gemini-embedding-001`), Mistral, Together, Azure OpenAI, or Ollama locally (`nomic-embed-text`, so nothing
  leaves the computer). Changing the model re-embeds every document in the background.
- **Tables.** A table in a Word, Excel or CSV file is split between whole rows. Every passage that holds rows
  starts with the table's header row and carries the sheet name or the heading above the table, so a row found on
  its own still names its columns. Prose without a table is split as before.
- **Tables inside a text PDF.** A PDF holds no table, only pieces of text at places on a page. Where rows of pieces
  line up into columns, the Desk reads them as a table: one row to a line, the first line the headings, the short
  line above it kept as the table's name. Amounts set to the right stay under their heading whatever their length,
  and a heading set to one side of its amounts is still theirs. A figure under the wrong heading would be worse
  than no table, so the page stays the plain text it was whenever the places do not settle it: a column with no
  heading, cells that run over several lines, a page that is turned, two columns of prose, text the reader cannot
  place piece by piece, and Arabic tables written in reading order. A scanned PDF has no places and is read by OCR
  as text. Putting a line's text back with the pieces it was drawn as takes a bounded amount of work for a line
  and for a page, however the page is written; past it the page is plain text. Measured before and after this
  change, on `main` at `e299e11` with pypdf 7.4.1 (the version the build pins), on PDFs made with reportlab in
  Helvetica 9pt, best of 30 runs, three rounds, on a two-core Linux machine: 50 pages of 40 table rows take 0.268 to
  0.269 s where they took 0.211 to 0.222 s, and 50 pages of 40 lines of prose 0.125 to 0.128 s where they took 0.113
  to 0.115 s.
- **Reranking (optional).** A workspace can point its search at a rerank endpoint (Cohere, Jina, vLLM and similar,
  `POST <base>/rerank`), set with `PUT /api/w/{ws}/knowledge/reranker`. The endpoint scores the top candidates
  against the question and they are ordered by that score. Without one, search is as before. If the call fails or
  takes longer than ten seconds in total, the search keeps the fused order, and its log line says `rerank=fallback:<error>`.
  After such a failure the reranker is skipped for that workspace for a minute (`rerank=paused`), so one dead endpoint
  does not add its wait to every search. Reranked hits carry a `rerank_score` next to the fused `score`. Deleting the
  provider clears the setting. For now it is set through the API only, with no settings screen.
  A sealed workspace never sends passages to a cloud endpoint, the same rule embeddings follow.
- **Collections** group documents, for example Contracts, Policies or Board. The assistant can search one collection,
  and the system prompt lists the collections.
- **A collection can follow a Google Drive folder** (Documents → collection → *Follow a Drive folder*, paste the
  folder's address). Files in the folder are added, files changed in Drive are replaced and files removed from the
  folder are removed, checked every hour and on *Check now*. Google Docs are exported as Word; other Google files
  (Sheets, Slides) are skipped, so import Sheets under Data instead.
  It needs the Google connection with Drive access.
- **OCR.** PNG, JPEG and TIFF images and PDFs without a text layer are read with Tesseract, page by page,
  when it is installed (it is in the Team Server image). `DESK_OCR=off` turns it off; `DESK_OCR_LANGS` picks the
  languages (default `eng+ara+spa+fra`, whichever are installed). Without Tesseract these files are refused with a
  clear message.
- **Citations.** Search results come back numbered. The answer cites them, and the app shows the sources under the
  answer; clicking one opens the document at that page. The figure check counts numbers taken from passages as
  found, and lists the ones that are in no other source under the answer as from a document or a message and not
  from the books. Each citation is then held to its own passage, in code and with the figure check's tolerances: a
  figure, amount or date in a sentence that cites `[n]` must be in passage `n`. Under the answer the app notes a
  figure cited to a passage that does not hold it (naming the passage that does, when one does) and a citation to a
  number no search returned. The figures you gave and figures recomputed from others are not held to a passage. The
  short cited answer of workspace search is checked the same way. Whether a sentence without figures is supported by
  its passage is not checked.

## Files attached in the assistant

Attach files with the paperclip in the chat box, by dragging them onto it, or by pasting them. You can attach up to
10 files per message, and you can also send a message that has files but no text.

- **Where they go.** Attached files are added to the knowledge base in a collection called **Chat attachments**.
  Attaching the same file again reuses the copy already there. Viewers can attach files too.
- **When the assistant replies.** The assistant starts once the files are processed. Its message lists each file
  with its document id and whether it could be read.
- **How the assistant uses them.** It reads a whole file with `read_document`, or searches only the attached files
  with `search_documents` and `document_ids`, and cites passages as usual. In the app the files appear as chips on
  your message; each chip opens the document.
- **Invoices.** Figures read off an invoice are checked by `check_invoice`, in code, against the text the
  document was read into: every amount present, net + tax = total, VAT where the document names VAT or prints a
  rate, the tax against that rate, line sums and the date. The assistant reports its verdict — **VERIFIED** or
  **NOT VERIFIED** with the reasons — and does not write a check of its own. A photo is read by OCR, so a figure
  the OCR did not read stays missing and the check says so; it cannot read what the text does not hold.

## Measured retrieval quality

`engine/tests/test_retrieval_benchmark.py` searches an invented corpus in `fixtures/retrieval/` (10 documents in
English, Spanish, French and Arabic, 63 questions) and scores where the answer lands.

Keyword search, measured 2026-12-14 with `cd engine && python -m unittest tests.test_retrieval_benchmark`. No
network and no embedding model, so the figures are the same on every run:

| Group | n | recall@1 | recall@3 | recall@5 | recall@10 | MRR |
|---|---:|---:|---:|---:|---:|---:|
| all | 63 | 0.841 | 0.889 | 0.889 | 0.889 | 0.865 |
| language en | 37 | 0.865 | 0.919 | 0.919 | 0.919 | 0.892 |
| language es | 6 | 0.667 | 0.667 | 0.667 | 0.667 | 0.667 |
| language fr | 6 | 0.833 | 0.833 | 0.833 | 0.833 | 0.833 |
| language ar | 14 | 0.857 | 0.929 | 0.929 | 0.929 | 0.893 |
| kind keyword | 28 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| kind paraphrase | 12 | 0.667 | 0.833 | 0.833 | 0.833 | 0.750 |
| kind table_row | 15 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| kind cross_language | 8 | 0.250 | 0.375 | 0.375 | 0.375 | 0.312 |

The keyword numbers are what the build enforces. Keyword search does not read meaning, so paraphrases and questions
asked in another language are where it falls short; those are the rows that hybrid search with an embedding model
is meant to improve.

Hybrid search (keyword plus embeddings) is **not measured here yet**. It needs a real embedding model, and this
figure is recorded only when someone runs it:

```
cd engine && python -m tests.retrieval_bench --embed-base-url <OpenAI-compatible base URL> --embed-model <model>
```

The command runs the same questions against a keyword workspace and a hybrid workspace and prints both tables. It is
not part of the build. Put the model, the date and the table in this section when you run it.

## Limits

- Files up to 50 MB and 3,000 pages, with at most 20 files per upload.
- OCR quality depends on the scan; check figures read from a scan against the original before relying on them.
- Old binary formats (.doc, .xls) must be saved as .docx or .xlsx.
- Original files are kept under the engine's data folder with owner-only permissions, so they can be downloaded and
  re-indexed. Deleting a workspace deletes its files.
- Semantic search uses an exact (brute-force) similarity search over the workspace's passages. That is fine for tens
  of thousands of passages; a much larger collection would need an index the engine does not have yet.
