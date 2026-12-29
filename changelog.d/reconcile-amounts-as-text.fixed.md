- **The assistant's bank reconciliation no longer loses amounts it finds as text.** In a statement with dashes in its
  empty cells, `500.00-`, `500.00 DR` and `$500.00` counted as nothing, so the movement was left out and showed up as a
  difference. They are now read as an import reads them.
