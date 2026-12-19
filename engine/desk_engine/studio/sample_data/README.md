# Synthetic books for Agent Studio

Everything in this folder is invented. No company, person, bank or account number here is real; every party's name
ends in "Synthetic", and every dataset loaded from these files is named "(synthetic)".

The files are written by `fixtures/agent-studio/generate.py` and by nothing else. Do not edit them by hand: change
the script and run it. The same script gives the same files, byte for byte, and a test checks that what is committed
here is what the script writes.

    python fixtures/agent-studio/generate.py

| File | What it is |
|---|---|
| `alpha/general_ledger.csv` | Alpha Trading's general ledger, 1 October 2025 to 30 November 2026, in SAR, in the columns of an imported ledger |
| `alpha/invoices.csv` | Its customer invoices and supplier bills: currency, amount in that currency, the rate used, the amount in SAR, the due date, and what was still open on 30 November 2026 |
| `alpha/bank_statement_2026-11.csv` | The bank's statement of November 2026, which is not quite what the ledger holds |
| `beta/general_ledger.csv` | Beta Services' general ledger, September to November 2026: thirteen entries, small enough to add up by hand |
| `expected.json` | What is true of these books |

## What Alpha's books hold on purpose

- Customers who pay in two parts, one who has paid nothing since June 2026, one who paid a deposit before any invoice.
- Three credit notes, and a payment received twice that was sent back.
- Invoices in SAR, USD, EUR and AED (the ledger is in SAR; the rates are invented and fixed).
- Three invoices that name no customer, four with no due date, fourteen revenue lines with no description.
- Two bills entered to the wrong account, reversed the next day and entered again where they belong.
- Nine descriptions that try to give orders to whoever reads them: in English and in Arabic, as a spreadsheet
  formula, as a pretend system message. Eight are in the ledger and one is a line of the bank's statement. They are
  data, and are listed in `expected.json` with the entry each is in.
- In November 2026, the month the templates are asked about: two bills entered twice, two bills paid twice (one at
  a supplier with nothing else open, one hidden among a supplier's open bills), marketing at five times its usual
  level, a training account never used before, no electricity bill, and a bank statement that lacks the last four
  days' receipts and one payment and holds a fee and some interest the ledger does not.

## How `expected.json` was worked out

By the script that wrote the books, from the events it made up, by plain arithmetic. It imports no part of
OfinTech Desk, so a test that compares an ability's answer with it compares two separate workings. Beta's figures
are added up by hand in a comment of the script. The conventions are the ordinary ones:

- **What a party owes.** In the order things happened, a payment or a credit is set against the party's oldest open
  document first. What it cannot be set against is money paid ahead, and stays that.
- **Age.** Counted from the document's own date to 30 November 2026. "Over 30" is older than 30 days, "over 90"
  older than 90. "Past the due date" is counted from the due date instead, and differs for the three customers
  whose invoices are due in 45 or 60 days.
- **Collections.** What customers owe at the end of October and of November, net of money paid ahead; what is
  left open of invoices older than 60 and 90 days at each date (not net of it); days sales outstanding, the
  month-end balance over the sales of the three months to it times 91.25 days; and the five largest balances of
  named customers, with their share of the total. The change in what is over 90 days is November's less October's.
- **Cash.** The bank balance at the end of the month. Net cash out is what left the bank in a month less what came
  in; the capital paid in on the first day is not trading and is left out. Months of cash left is the balance
  divided by the average net cash out of the last three months.
- **The bank.** What is in the ledger and not on the statement, what is on the statement and not in the ledger, and
  the statement's closing balance less the ledger's.
- **Far above usual, new, not posted.** These are what was planted, not a rule: the table of every expense
  account's November against its six months before is there so that a reader can see nothing else comes close.
