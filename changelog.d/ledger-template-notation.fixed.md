- **A ledger uploaded with the template keeps its decimal comma and its date order.** `1.250,50` was read as 1.25 and
  `02/01/2026` always as 2 January, also in a file that writes the month first. Debit and credit were misread alike, so
  the entries still balanced. Both are now found from the whole file, as for an import.
