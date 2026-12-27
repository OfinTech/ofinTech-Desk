- **Property-based tests for the ledger's figures.** Generated ledgers now check on every build that the balance
  sheet balances, cash reconciles, profit agrees with the balance sheet, the order of the lines does not matter and
  the assistant's tools give the figures the pages give. The four cases found where they do not are reported as
  issues (#209 to #212): three are fixed and kept as tests, and the one still open is kept as a test expected to
  fail (`docs/TESTING.md`).
