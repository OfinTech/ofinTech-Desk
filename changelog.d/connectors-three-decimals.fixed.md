- **Synced and pushed books keep the third decimal.** In KWD, BHD, JOD and OMR the profit and loss, the balance sheet,
  the invoices, the bills and the journal lines that come from an accounting system are saved to the fils, and the
  assistant's report and invoice list show them so. An Odoo account with a balance of 0.003 is no longer left out. The
  next sync brings the third decimal by itself; a system that pushes its data has to send it again. Closed months are
  not reported as changed because of the third decimal alone. An approved prepayment share can go back to proposed when
  the close is refreshed, because its amount has gained a decimal. Other currencies are unchanged, except that the open
  balance of a Daftra invoice, when Daftra does not send it, is worked out to the decimals of the invoice's own currency.
