- **A figure that comes from a document and not from the books is named under the answer.** When the assistant repeats
  a figure it read only in a document, an e-mail, your own file or a webhook's delivery, the chat now says "From a
  document or a message, not from the books". It used to count as checked, so a figure planted by an instruction hidden
  in a document looked like one from the ledger. A memory the assistant proposes, a file it writes and the words of its
  own search ("No entry matches “50,543.90”") are no longer the source of a figure either. Fifty invented documents,
  e-mails and spreadsheets that try to instruct the assistant are now run on every build (`docs/SECURITY.md`).
