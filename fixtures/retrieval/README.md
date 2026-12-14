# Retrieval fixtures

A small corpus of **invented** finance documents and the questions asked about them. The build searches the corpus
with keyword search and fails if the scores drop below the floors in `engine/tests/test_retrieval_benchmark.py`.

**Invented documents only.** No real contract, policy, customer, supplier or figure, not even with the names
changed. Use invented names and round, obviously made-up numbers.

## Layout

```
fixtures/retrieval/
    documents/          the invented documents: Markdown with headings, or CSV tables
    questions.json      one entry per question
```

Each question says:

| Field | Meaning |
|---|---|
| `question` | what a person asks |
| `language` | the language of the question: `en`, `es`, `fr` or `ar` |
| `kind` | `keyword` (shares distinctive words with the passage), `paraphrase` (few shared words), `table_row` (a row in the middle of a table) or `cross_language` (asked in one language about a document in another) |
| `document` | the file in `documents/` that holds the answer |
| `locator` | `{"heading": "..."}` for a Markdown section, or `{"row": "..."}` for a CSV row (the first cell) |
| `answer` | a phrase copied word for word from that passage |

A search finds an answer when a hit from that document contains `answer`. The test checks that every `answer` sits
under the `locator` it names, so a question cannot quietly point at the wrong passage.

## Adding a question

1. Add the passage to a document, or write a new invented document.
2. Add the question with the `locator` and an `answer` copied exactly from that passage.
3. Run `cd engine && python -m unittest tests.test_retrieval_benchmark`. The scores are printed; the floors do not
   move on their own. If a change makes the scores better, raise the floors in the same pull request.
