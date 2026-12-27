# A table in a PDF from a real renderer

`wkhtmltopdf-statement.pdf` is an invented supplier statement: a sentence, a heading, a table of six columns with
amounts set to the right, and a closing sentence. It was made from a short HTML page with wkhtmltopdf 0.12.6 (Qt
5.15.13), which draws every letter as a piece of its own and the space between words as a letter of the font. The
hand-built PDFs in `test_knowledge.py` do neither, so this file is what holds the reader to a real one.

It embeds a subset of DejaVu Sans, which may be embedded and passed on freely under its own licence
(https://dejavu-fonts.github.io/License.html).

No real statement, customer or figure is in it.
