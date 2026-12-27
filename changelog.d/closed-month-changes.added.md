- **What an import changed in months already closed.** When a ledger is uploaded, synced or pushed again, the month-end
  close lists the entries that were added, removed or changed in each closed month, with the effect on revenue, profit
  and cash and the lines that differ. The list of closes marks the month, the upload says so at once, and
  `close.ledger_changed` goes to the audit log and to webhooks. The closed month keeps its figures (#224).
