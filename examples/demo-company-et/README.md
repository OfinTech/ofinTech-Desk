# Ethiopian demo companies (Mezgeb)

Three invented companies, one per sector, offered by **Try it with a demo company** on an empty workspace. They are
in Ethiopian birr (ETB) and run from 1 July 2025 to 30 October 2026.

| Company | Sector | What it shows |
| --- | --- | --- |
| Tana Ridge Bank S.C. | Bank (finance and treasury desk) | Loan book, deposits, NBE bills, five branches as cost-centre tags, a February spike in loan impairment |
| Lalibela Gate Microfinance S.C. | Microfinance | Group loans, compulsory and voluntary savings, five Amhara-region branches |
| Merkato Bridge Trading PLC | Importer and wholesaler | Imports landed at cost, VAT 15%, 2% withholding, monthly filings, mobile-wallet retail sales, one customer paying very late |

Each folder holds a general ledger (`*_General_Ledger.xlsx`, columns as `connectors.accounting.GL_COLUMNS`) and
the October 2026 statement of the main bank account (`*_Bank_Statement_2026-10.csv`): day-first dates, separate
debit and credit columns, an uncleared payment and two lines the books do not have yet, for the month-end close.

**Everything here is invented.** No real customer, supplier, account number or person appears. Tax rates and
payroll deductions are used only to make the books look plausible. They are not tax advice and are not checked
against current law.

Regenerate (deterministic) with:

```bash
python examples/demo-company-et/generate.py
```

`companies.json` is the catalogue `engine/desk_engine/demo.py` reads. The desktop build and the server image copy
this folder (`engine/packaging/build_engine.py`, `server/Dockerfile`).
