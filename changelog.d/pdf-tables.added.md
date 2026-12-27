- **Tables inside text PDFs are read as tables.** A supplier statement, an aged list or a trial balance in a PDF
  that has a text layer is split into its prose and its tables: one row to a line, the header row repeated in every
  passage, and the short line above the table kept as its name. Amounts set to the right stay under their own
  heading whatever their length. Where the places on the page do not settle which column a figure is in (a column
  with no heading, cells that run over several lines, a turned page), the page stays the plain text it was
  (`docs/KNOWLEDGE.md`). Thanks to @devsumaiyask (#132).
