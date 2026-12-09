"""Ethiopian demo companies for Mezgeb: three invented businesses, one per sector, in Ethiopian birr (ETB).

* Tana Ridge Bank S.C.          -- a bank, seen from its finance and treasury desk (branches as cost centres)
* Lalibela Gate Microfinance S.C. -- a microfinance institution (loan portfolio, compulsory savings, branches)
* Merkato Bridge Trading PLC    -- an importer and wholesaler (VAT 15%, withholding 2%, credit sales, mobile wallet)

Every name, figure and account here is invented. No real customer, supplier, account number or person appears.

Each company gets a general ledger in the column layout ``connectors.accounting.GL_COLUMNS`` (the shape the
"Try it with a demo company" button loads through the same importer a person's own file goes through) and the
October 2026 statement of its main bank account for the month-end close. ``companies.json`` lists them for
``desk_engine/demo.py``. The books run from 1 July 2025 to 30 October 2026, so they cover the whole Ethiopian
fiscal year 2018 EC (Hamle 1 = 8 July 2025) and a July-June year for the bank and the MFI.

Deterministic: a fixed seed per company. Run:  python examples/demo-company-et/generate.py
"""

from __future__ import annotations

import calendar
import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).parent
START, END = date(2025, 7, 1), date(2026, 10, 30)
STATEMENT_MONTH = "2026-10"


def r2(x: float) -> float:
    return round(x + 1e-9, 2)


def months() -> list[date]:
    out, d = [], START
    while d <= END:
        out.append(d)
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def last_day(d: date) -> date:
    return min(date(d.year, d.month, calendar.monthrange(d.year, d.month)[1]), END)


def biz(d: date) -> date:
    """The next working day (Monday to Friday) on or after ``d``, never after the end of the books."""
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return min(d, END)


class Books:
    """One company's general ledger, written one balanced entry at a time."""

    def __init__(self, accounts: list[tuple[str, str, str]], seed: int) -> None:
        self.acc = {name: (code, name, cls) for code, name, cls in accounts}
        self.lines: list[dict] = []
        self.rnd = random.Random(seed)
        self.n = 0

    def entry(self, day: date, typ: str, legs: list[tuple[str, float, float, str, str | None, str | None]],
              ref: str | None = None) -> str:
        """legs: (account, debit, credit, description, party, cost-centre tag)."""
        dr = sum(r2(d) for _, d, _, _, _, _ in legs)
        cr = sum(r2(c) for _, _, c, _, _, _ in legs)
        assert abs(dr - cr) < 0.005, (ref, dr, cr)
        self.n += 1
        ref = ref or f"JV-{self.n:05d}"
        for account, d, c, desc, party, tag in legs:
            code, name, cls = self.acc[account]
            self.lines.append({"Date": day, "Entry": ref, "Type": typ, "Account code": code, "Account": name,
                               "Account class": cls, "Debit": r2(d), "Credit": r2(c), "Description": desc,
                               "Party": party, "Cost centre tags": tag})
        return ref

    def write_ledger(self, path: Path) -> None:
        from openpyxl import Workbook
        from openpyxl.styles import Font
        self.lines.sort(key=lambda x: (x["Date"], x["Entry"]))
        wb = Workbook()
        ws = wb.active
        ws.title = "General ledger"
        cols = list(self.lines[0])
        ws.append(cols)
        for c in ws[1]:
            c.font = Font(bold=True)
        for x in self.lines:
            ws.append([x[c] for c in cols])
        for col, w in zip("ABCDEFGHIJK", (12, 12, 18, 13, 40, 14, 16, 16, 48, 34, 22), strict=True):
            ws.column_dimensions[col].width = w
        ws.freeze_panes = "A2"
        wb.save(path)

    def write_statement(self, account: str, path: Path, bank_name: str, *, extra: list[tuple[date, str, float]]) -> None:
        """The bank's own statement of ``account`` for STATEMENT_MONTH, as Ethiopian banks commonly export it:
        a short letterhead, day-first dates and separate debit and credit columns. Most lines clear the same day,
        the last payment out has not cleared yet, and the bank adds lines nobody booked (``extra``)."""
        name = self.acc[account][1]
        mine = [x for x in self.lines if x["Account"] == name]
        opening = r2(sum(x["Debit"] - x["Credit"] for x in mine if x["Date"].isoformat()[:7] < STATEMENT_MONTH))
        rows = sorted((x for x in mine if x["Date"].isoformat()[:7] == STATEMENT_MONTH), key=lambda x: (x["Date"], x["Entry"]))
        outs = [x for x in rows if x["Credit"] > 0]
        outstanding = max(outs, key=lambda x: (x["Date"], x["Entry"])) if outs else None
        lines = []
        for i, x in enumerate(rows):
            if x is outstanding:
                continue
            amount = r2(x["Debit"] - x["Credit"])
            cleared = x["Date"] + timedelta(days=1 if amount < 0 and i % 3 == 1 else 0)
            lines.append((min(cleared, END), (x["Party"] or x["Description"] or "").upper()[:60], amount))
        lines += extra
        lines.sort(key=lambda x: x[0])
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow([f"{bank_name} (invented) - Account statement"])
            w.writerow([f"Account: {name}", "", "", "", ""])
            w.writerow([f"Period: 01/10/2026 to 31/10/2026", "", "", "", ""])
            w.writerow([])
            w.writerow(["Transaction Date", "Particulars", "Debit", "Credit", "Balance"])
            w.writerow(["01/10/2026", "BALANCE BROUGHT FORWARD", "", "", f"{opening:,.2f}"])
            bal = opening
            for d, text, amount in lines:
                bal = r2(bal + amount)
                w.writerow([d.strftime("%d/%m/%Y"), text, f"{-amount:,.2f}" if amount < 0 else "",
                            f"{amount:,.2f}" if amount > 0 else "", f"{bal:,.2f}"])


# =====================================================================================================================
# Deposit-taking institutions: a bank and an MFI share one shape, at different sizes
# =====================================================================================================================

def lender(*, seed: int, cash: str, branches: list[str], scale: float, loan_rate: float, savings_rate: float,
           time_rate: float, fee_share: float, mfi: bool, vendors: list[tuple[str, str, float]]) -> Books:
    deposits_main = "Compulsory savings" if mfi else "Demand deposits"
    accounts = [
        ("1000", cash, "Bank"),
        ("1100", "Loans to customers", "Asset"),
        ("1110", "Loan loss allowance", "Asset"),
        ("1200", "Investment in NBE bills and government bonds", "Asset"),
        ("1300", "Interest receivable on loans", "Asset"),
        ("1500", "Property and equipment", "Asset"),
        ("1510", "Accumulated depreciation - property and equipment", "Asset"),
        ("2000", deposits_main, "Liability"),
        ("2010", "Voluntary savings deposits", "Liability"),
        ("2020", "Time deposits", "Liability"),
        ("2100", "Interest payable on deposits", "Liability"),
        ("2200", "Accounts payable", "Payable"),
        ("2300", "Income tax payable", "Liability"),
        ("2310", "Pension contributions payable", "Liability"),
        ("3000", "Paid-up capital", "Equity"),
        ("3100", "Legal reserve", "Equity"),
        ("3200", "Retained earnings", "Equity"),
        ("4000", "Interest income on loans", "Income"),
        ("4010", "Interest income on NBE bills and bonds", "Income"),
        ("4100", "Loan service charges and commissions", "Income"),
        ("4200", "Other operating income", "Other income"),
        ("5000", "Interest expense on savings deposits", "Cost of sales"),
        ("5010", "Interest expense on time deposits", "Cost of sales"),
        ("6000", "Staff salaries and benefits", "Expense"),
        ("6010", "Employer pension contribution", "Expense"),
        ("6100", "Branch rent", "Expense"),
        ("6200", "Utilities and telecom", "Expense"),
        ("6300", "Core banking and IT licences", "Expense"),
        ("6400", "Professional fees", "Expense"),
        ("6500", "Depreciation - property and equipment", "Expense"),
        ("6600", "Loan impairment charge", "Expense"),
        ("6700", "Advertising and promotion", "Expense"),
        ("7000", "Income tax expense", "Other expense"),
    ]
    b = Books(accounts, seed)
    rnd = b.rnd
    S = scale
    weights = [rnd.uniform(0.7, 1.4) for _ in branches]
    wsum = sum(weights)
    share = {br: w / wsum for br, w in zip(branches, weights, strict=True)}
    tag = {br: f"Branch: {br}" for br in branches}

    loans0, inv0, ppe0 = 0.62 * S, 0.12 * S, 0.035 * S
    dep_main0, dep_vol0, dep_time0 = 0.30 * S, 0.33 * S, 0.17 * S
    capital0 = 0.11 * S
    cash0 = r2(dep_main0 + dep_vol0 + dep_time0 + capital0 + 0.02 * S - loans0 - inv0 - ppe0)
    b.entry(START, "Journal", [
        (cash, cash0, 0, "Opening balance", None, None),
        ("Loans to customers", loans0, 0, "Opening loan portfolio", None, None),
        ("Investment in NBE bills and government bonds", inv0, 0, "Opening investments", None, None),
        ("Property and equipment", ppe0, 0, "Opening property and equipment at cost", None, None),
        ("Accumulated depreciation - property and equipment", 0, 0.2 * ppe0, "Depreciation to 30 June 2025", None, None),
        ("Loan loss allowance", 0, 0.03 * loans0, "Opening loan loss allowance", None, None),
        (deposits_main, 0, dep_main0, "Opening deposits", None, None),
        ("Voluntary savings deposits", 0, dep_vol0, "Opening deposits", None, None),
        ("Time deposits", 0, dep_time0, "Opening deposits", None, None),
        ("Paid-up capital", 0, capital0, "Paid-up capital", None, None),
        ("Legal reserve", 0, 0.012 * S, "Legal reserve", None, None),
        ("Retained earnings", 0, r2(cash0 + loans0 + inv0 + ppe0 - 0.2 * ppe0 - 0.03 * loans0 - dep_main0 - dep_vol0
                                   - dep_time0 - capital0 - 0.012 * S), "Retained earnings at 30 June 2025", None, None),
    ], ref="JV-OPEN")

    loans, growth = loans0, 0.012 if mfi else 0.009
    for m in months():
        me = last_day(m)
        ym = m.strftime("%b %Y")
        season = 1.08 if m.month in (9, 10, 1) else (0.94 if m.month in (7, 8) else 1.0)   # Meskel and Timket months
        # disbursements and repayments, by branch
        for br in branches:
            disb = r2(loans * growth * 2.4 * share[br] * season * rnd.uniform(0.85, 1.15))
            rep = r2(disb * rnd.uniform(0.55, 0.75))
            b.entry(biz(m + timedelta(days=rnd.randint(3, 20))), "Loan disbursement", [
                ("Loans to customers", disb, 0, f"Loans disbursed - {br} - {ym}", None, tag[br]),
                (cash, 0, disb, f"Loans disbursed - {br} - {ym}", None, tag[br])])
            b.entry(biz(m + timedelta(days=rnd.randint(10, 26))), "Loan repayment", [
                (cash, rep, 0, f"Principal repaid - {br} - {ym}", None, tag[br]),
                ("Loans to customers", 0, rep, f"Principal repaid - {br} - {ym}", None, tag[br])])
            loans += disb - rep
            # deposits in, net
            for acct, base in ((deposits_main, dep_main0), ("Voluntary savings deposits", dep_vol0)):
                net = r2(base * 0.011 * share[br] * season * rnd.uniform(0.6, 1.4))
                b.entry(biz(m + timedelta(days=rnd.randint(1, 27))), "Deposit", [
                    (cash, net, 0, f"Net deposits - {acct.lower()} - {br}", None, tag[br]),
                    (acct, 0, net, f"Net deposits - {br} - {ym}", None, tag[br])])
            # interest on loans: accrued at month end, collected the next month (mostly)
            accr = r2(loans * share[br] * loan_rate / 12 * rnd.uniform(0.97, 1.03))
            b.entry(me, "Journal", [
                ("Interest receivable on loans", accr, 0, f"Interest accrued on loans - {br} - {ym}", None, tag[br]),
                ("Interest income on loans", 0, accr, f"Interest on loans - {br} - {ym}", None, tag[br])])
            if m.month != 10 or m.year != 2026:
                coll = r2(accr * rnd.uniform(0.9, 0.98))
                b.entry(biz(me + timedelta(days=rnd.randint(3, 12))), "Loan repayment", [
                    (cash, coll, 0, f"Interest collected - {br}", None, tag[br]),
                    ("Interest receivable on loans", 0, coll, f"Interest collected - {br} - {ym}", None, tag[br])])
            fees = r2(accr * fee_share * rnd.uniform(0.8, 1.2))
            b.entry(biz(m + timedelta(days=rnd.randint(5, 25))), "Journal", [
                (cash, fees, 0, f"Service charges - {br}", None, tag[br]),
                ("Loan service charges and commissions", 0, fees, f"Loan service charges - {br} - {ym}", None, tag[br])])
            # deposit interest
            sav = r2((dep_main0 + dep_vol0) * share[br] * savings_rate / 12 * rnd.uniform(0.97, 1.05))
            tim = r2(dep_time0 * share[br] * time_rate / 12 * rnd.uniform(0.97, 1.05))
            b.entry(me, "Journal", [
                ("Interest expense on savings deposits", sav, 0, f"Interest on savings - {br} - {ym}", None, tag[br]),
                ("Interest expense on time deposits", tim, 0, f"Interest on time deposits - {br} - {ym}", None, tag[br]),
                ("Interest payable on deposits", 0, r2(sav + tim), f"Interest credited to depositors - {br} - {ym}", None, tag[br])])
            b.entry(me, "Journal", [
                ("Interest payable on deposits", r2(sav + tim), 0, f"Interest capitalised to accounts - {br}", None, tag[br]),
                ("Voluntary savings deposits", 0, r2(sav + tim), f"Interest capitalised - {br} - {ym}", None, tag[br])])
            # payroll and rent per branch
            gross = r2(S * (0.00085 if mfi else 0.0006) * share[br] * len(branches) / 5 * rnd.uniform(0.98, 1.03))
            paye, pen_emp, pen_er = r2(gross * 0.16), r2(gross * 0.07), r2(gross * 0.11)
            b.entry(biz(date(m.year, m.month, 25)), "Payroll", [
                ("Staff salaries and benefits", gross, 0, f"Salaries - {br} - {ym}", None, tag[br]),
                ("Employer pension contribution", pen_er, 0, f"Employer pension 11% - {br} - {ym}", None, tag[br]),
                (cash, 0, r2(gross - paye - pen_emp), f"Net salaries paid - {br}", None, tag[br]),
                ("Income tax payable", 0, paye, f"Employee income tax withheld - {br} - {ym}", None, tag[br]),
                ("Pension contributions payable", 0, r2(pen_emp + pen_er), f"Pension 7% + 11% - {br} - {ym}", None, tag[br])])
            rent = r2(S * 0.00012 * share[br] * len(branches) / 5)
            b.entry(biz(m + timedelta(days=4)), "Vendor payment", [
                ("Branch rent", rent, 0, f"Branch rent - {br} - {ym}", f"{br} landlord", tag[br]),
                (cash, 0, rent, f"Branch rent - {br}", f"{br} landlord", tag[br])])
        # payroll liabilities settled to the revenue office and the pension agency the next month
        paye_due = r2(sum(x["Credit"] for x in b.lines if x["Account"] == "Income tax payable" and x["Date"].month == m.month and x["Date"].year == m.year and x["Type"] == "Payroll"))
        pen_due = r2(sum(x["Credit"] for x in b.lines if x["Account"] == "Pension contributions payable" and x["Date"].month == m.month and x["Date"].year == m.year))
        if me < END:
            pay_day = biz(me + timedelta(days=12))
            b.entry(pay_day, "Journal", [
                ("Income tax payable", paye_due, 0, f"Employee income tax remitted - {ym}", "Revenue office", None),
                ("Pension contributions payable", pen_due, 0, f"Pension remitted - {ym}", "Pension agency", None),
                (cash, 0, r2(paye_due + pen_due), f"Payroll taxes and pension - {ym}", "Revenue office", None)])
        # treasury: NBE bills and bonds
        inv_int = r2(inv0 * 0.095 / 12 * rnd.uniform(0.98, 1.02))
        b.entry(me, "Journal", [
            (cash, inv_int, 0, "Coupon and discount on NBE bills", None, "Department: Treasury"),
            ("Interest income on NBE bills and bonds", 0, inv_int, f"Interest on NBE bills and bonds - {ym}", None, "Department: Treasury")])
        # head-office vendors (billed, paid later)
        for vendor, account, monthly in vendors:
            amt = r2(S * monthly * rnd.uniform(0.9, 1.12))
            if account == "Advertising and promotion" and m.month in (9, 1):
                amt = r2(amt * 2.5)
            bill_day = biz(m + timedelta(days=rnd.randint(1, 10)))
            num = f"BILL-{b.n + 1:05d}"
            b.entry(bill_day, "Bill", [
                (account, amt, 0, f"{account} - {ym}", vendor, "Department: Head office"),
                ("Accounts payable", 0, amt, f"Bill from {vendor}", vendor, "Department: Head office")], ref=num)
            pay = bill_day + timedelta(days=30)
            if pay <= END:
                b.entry(biz(pay), "Vendor payment", [
                    ("Accounts payable", amt, 0, f"Paid {num}", vendor, None),
                    (cash, 0, amt, f"Paid {vendor}", vendor, None)])
        # depreciation, impairment, income tax provision
        b.entry(me, "Journal", [
            ("Depreciation - property and equipment", r2(ppe0 * 0.1 / 12), 0, f"Depreciation - {ym}", None, "Department: Head office"),
            ("Accumulated depreciation - property and equipment", 0, r2(ppe0 * 0.1 / 12), f"Depreciation - {ym}", None, None)])
        ecl = r2(loans * (0.0016 if mfi else 0.0011) * rnd.uniform(0.6, 1.6))
        if m.month == 2 and m.year == 2026:
            ecl = r2(ecl * 3.2)       # a sector downgrade in the quarterly ECL review: the anomaly worth a question
        b.entry(me, "Journal", [
            ("Loan impairment charge", ecl, 0, f"Expected credit loss charge - {ym}", None, "Department: Credit risk"),
            ("Loan loss allowance", 0, ecl, f"Expected credit loss - {ym}", None, None)])
        pbt = sum(x["Credit"] - x["Debit"] for x in b.lines if x["Account class"] in ("Income", "Other income", "Cost of sales", "Expense")
                  and x["Date"].year == m.year and x["Date"].month == m.month)
        tax = r2(max(pbt, 0) * 0.30)
        if tax:
            b.entry(me, "Journal", [
                ("Income tax expense", tax, 0, f"Income tax provision 30% - {ym}", None, None),
                ("Income tax payable", 0, tax, f"Income tax provision - {ym}", None, None)])
    return b


# =====================================================================================================================
# Merkato Bridge Trading PLC: importer and wholesaler
# =====================================================================================================================

def trader(seed: int) -> Books:
    accounts = [
        ("1000", "Main bank current account", "Bank"),
        ("1010", "Mobile wallet settlement account", "Bank"),
        ("1100", "Accounts receivable", "Receivable"),
        ("1200", "Inventory - electronics and household goods", "Asset"),
        ("1210", "Goods in transit", "Asset"),
        ("1300", "VAT receivable (input tax)", "Asset"),
        ("1310", "Withholding tax receivable", "Asset"),
        ("1500", "Delivery vehicles", "Asset"),
        ("1510", "Accumulated depreciation - delivery vehicles", "Asset"),
        ("2000", "Accounts payable", "Payable"),
        ("2100", "VAT payable (output tax)", "Liability"),
        ("2110", "Withholding tax payable", "Liability"),
        ("2120", "Employee income tax payable", "Liability"),
        ("2130", "Pension contributions payable", "Liability"),
        ("2500", "Bank loan - long term", "Liability"),
        ("3000", "Paid-up capital", "Equity"),
        ("3100", "Retained earnings", "Equity"),
        ("4000", "Sales - electronics", "Income"),
        ("4010", "Sales - household goods", "Income"),
        ("5000", "Cost of goods sold", "Cost of sales"),
        ("6000", "Staff salaries", "Expense"),
        ("6010", "Employer pension contribution", "Expense"),
        ("6100", "Shop and warehouse rent", "Expense"),
        ("6200", "Utilities and telecom", "Expense"),
        ("6300", "Mobile wallet merchant fees", "Expense"),
        ("6400", "Professional fees", "Expense"),
        ("6500", "Depreciation - delivery vehicles", "Expense"),
        ("6600", "Fuel and vehicle running costs", "Expense"),
        ("7000", "Loan interest", "Other expense"),
        ("7100", "Foreign exchange loss", "Other expense"),
    ]
    b = Books(accounts, seed)
    rnd = b.rnd
    BANK, WALLET = "Main bank current account", "Mobile wallet settlement account"
    customers = [  # name, terms, share, days paid after due (min, max), withholds 2%
        ("Bole Light Electronics", 30, 0.20, (-3, 6), True),
        ("Adama Home Center", 30, 0.15, (0, 10), True),
        ("Hawassa Lakeside Traders", 30, 0.13, (2, 12), True),
        ("Dire Dawa Junction Wholesale", 45, 0.12, (0, 15), True),
        ("Mekelle Gateway Supplies", 30, 0.10, (5, 20), True),
        ("Jimma Coffee Road Stores", 30, 0.09, (-2, 8), False),
        ("Gondar Castle Retail", 30, 0.08, (60, 95), False),       # pays very late: the unpaid credit sales story
        ("Shashemene Crossroads Trading", 30, 0.07, (25, 45), False),
    ]
    suppliers = [("Shenzhen Brightway Electronics Co. (invented)", "electronics"),
                 ("Guangzhou Homeline Manufacturing (invented)", "household")]
    locals_ = [  # vendor, account, monthly ETB, withhold 2%, VAT
        ("Merkato Arcade Properties", "Shop and warehouse rent", 185000, True, True),
        ("Addis Power and Water Utility (invented)", "Utilities and telecom", 38000, False, True),
        ("Selam Accounting Advisors", "Professional fees", 45000, True, True),
        ("Kality Fuel Station", "Fuel and vehicle running costs", 62000, False, True),
    ]
    b.entry(START, "Journal", [
        (BANK, 14_350_000, 0, "Opening balance", None, None),
        (WALLET, 240_000, 0, "Opening balance", None, None),
        ("Inventory - electronics and household goods", 18_400_000, 0, "Opening stock count", None, None),
        ("Delivery vehicles", 7_600_000, 0, "Two Isuzu trucks and one pickup at cost", None, None),
        ("Accumulated depreciation - delivery vehicles", 0, 1_900_000, "Depreciation to 30 June 2025", None, None),
        ("Bank loan - long term", 0, 9_000_000, "Term loan for working capital", None, None),
        ("Paid-up capital", 0, 15_000_000, "Paid-up capital", None, None),
        ("Retained earnings", 0, 14_690_000, "Retained earnings at 30 June 2025", None, None),
    ], ref="JV-OPEN")
    inv_no = 0
    open_items: list[tuple[date, str, str, float, float]] = []   # (due, number, customer, gross, wht)
    for m in months():
        me = last_day(m)
        ym = m.strftime("%b %Y")
        season = {9: 1.25, 10: 1.1, 12: 1.05, 1: 1.2, 4: 1.15, 7: 0.85, 8: 0.8}.get(m.month, 1.0)  # New Year, Timket, Fasika
        # one import shipment a month, paid by letter of credit through the bank, landed 3-5 weeks later
        for sup, line in suppliers:
            fob = r2((2_950_000 if line == "electronics" else 1_600_000) * season * rnd.uniform(0.9, 1.1))
            day = biz(m + timedelta(days=rnd.randint(2, 8)))
            b.entry(day, "Vendor payment", [
                ("Goods in transit", fob, 0, f"LC settlement - {line} shipment - {ym}", sup, f"Line: {line.title()}"),
                (BANK, 0, fob, f"LC settlement - {sup}", sup, None)])
            land = biz(day + timedelta(days=rnd.randint(24, 35)))
            if land <= END:
                duty = r2(fob * (0.30 if line == "electronics" else 0.20))
                vat_in = r2((fob + duty) * 0.15)
                freight = r2(fob * 0.045)
                b.entry(land, "Journal", [
                    ("Inventory - electronics and household goods", fob, 0, f"Goods received - {line}", sup, f"Line: {line.title()}"),
                    ("Goods in transit", 0, fob, f"Goods received - {line}", sup, None)])
                # duty and freight are part of the landed cost of the stock (IAS 2), so they reach cost of sales
                # through the goods as they are sold, not in the month the ship docks
                b.entry(land, "Vendor payment", [
                    ("Inventory - electronics and household goods", duty, 0, f"Customs duty and clearing - {line} - {ym}", "Customs clearing agent", f"Line: {line.title()}"),
                    ("VAT receivable (input tax)", vat_in, 0, "Import VAT paid at customs", "Customs clearing agent", None),
                    ("Inventory - electronics and household goods", freight, 0, f"Truck freight Djibouti-Addis - {line}", "Red Sea Transit Agents (invented)", f"Line: {line.title()}"),
                    (BANK, 0, r2(duty + vat_in + freight), f"Customs, VAT and freight - {line}", "Customs clearing agent", None)])
        if m.month in (11, 3, 7):
            fx = r2(rnd.uniform(180_000, 420_000))
            b.entry(me, "Journal", [
                ("Foreign exchange loss", fx, 0, f"Birr depreciation on LC settlements - {ym}", None, None),
                (BANK, 0, fx, "Exchange difference charged by the bank", None, None)])
        # credit sales to wholesale customers
        for name, terms, share_, (lo, hi), wht in customers:
            for k in range(rnd.randint(2, 4)):
                inv_no += 1
                net = r2(7_400_000 * share_ * season / 3 * rnd.uniform(0.7, 1.3))
                vat = r2(net * 0.15)
                day = biz(m + timedelta(days=rnd.randint(1, 27)))
                if day > END:
                    continue
                number = f"INV-{inv_no:05d}"
                line = "Electronics" if rnd.random() < 0.62 else "Household"
                sales_acct = "Sales - electronics" if line == "Electronics" else "Sales - household goods"
                cogs = r2(net * rnd.uniform(0.70, 0.75))
                b.entry(day, "Invoice", [
                    ("Accounts receivable", r2(net + vat), 0, f"{number} - {line.lower()} wholesale", name, f"Line: {line}"),
                    (sales_acct, 0, net, f"{number} - {line.lower()} wholesale", name, f"Line: {line}"),
                    ("VAT payable (output tax)", 0, vat, f"{number} - VAT 15%", name, None)], ref=number)
                b.entry(day, "Journal", [
                    ("Cost of goods sold", cogs, 0, f"Cost of goods - {number}", name, f"Line: {line}"),
                    ("Inventory - electronics and household goods", 0, cogs, f"Cost of goods - {number}", name, None)])
                due = day + timedelta(days=terms)
                paid = due + timedelta(days=rnd.randint(lo, hi))
                if paid <= END:
                    w = r2(net * 0.02) if wht else 0.0
                    legs = [(BANK, r2(net + vat - w), 0, f"Receipt {number}", name, None)]
                    if w:
                        legs.append(("Withholding tax receivable", w, 0, f"2% withheld by customer - {number}", name, None))
                    legs.append(("Accounts receivable", 0, r2(net + vat), f"Receipt {number}", name, None))
                    b.entry(biz(paid), "Customer payment", legs)
        # walk-in retail through the mobile wallet, settled daily in a weekly batch, merchant fee 1%
        for wk in range(4):
            day = biz(m + timedelta(days=7 * wk + 5))
            if day > END:
                continue
            gross = r2(520_000 * season * rnd.uniform(0.8, 1.2))
            net = r2(gross / 1.15)
            fee = r2(gross * 0.01)
            cogs = r2(net * 0.72)
            b.entry(day, "Invoice", [
                (WALLET, r2(gross - fee), 0, "Mobile wallet settlement batch", "Mobile wallet operator", "Line: Retail"),
                ("Mobile wallet merchant fees", fee, 0, "Merchant fee 1%", "Mobile wallet operator", "Line: Retail"),
                ("Sales - household goods", 0, net, "Retail sales via mobile wallet", "Walk-in customers", "Line: Retail"),
                ("VAT payable (output tax)", 0, r2(gross - net), "VAT 15% on retail sales", "Walk-in customers", None)])
            b.entry(day, "Journal", [
                ("Cost of goods sold", cogs, 0, "Cost of retail sales", None, "Line: Retail"),
                ("Inventory - electronics and household goods", 0, cogs, "Cost of retail sales", None, None)])
        sweep = r2(sum(x["Debit"] - x["Credit"] for x in b.lines if x["Account"] == WALLET) - 250_000)
        if sweep > 0:
            b.entry(biz(me - timedelta(days=1)), "Transfer", [
                (BANK, sweep, 0, "Sweep from mobile wallet", None, None),
                (WALLET, 0, sweep, "Sweep to main bank account", None, None)])
        # local suppliers: VAT invoices, we withhold 2% where required
        for vendor, account, monthly, wht, vat_ in locals_:
            net = r2(monthly * rnd.uniform(0.92, 1.1))
            vat = r2(net * 0.15) if vat_ else 0.0
            day = biz(m + timedelta(days=rnd.randint(1, 8)))
            num = f"BILL-{b.n + 1:05d}"
            b.entry(day, "Bill", [
                (account, net, 0, f"{account} - {ym}", vendor, None),
                ("VAT receivable (input tax)", vat, 0, "Input VAT 15%", vendor, None),
                ("Accounts payable", 0, r2(net + vat), f"Bill from {vendor}", vendor, None)], ref=num)
            pay = biz(day + timedelta(days=rnd.randint(10, 25)))
            if pay <= END:
                w = r2(net * 0.02) if wht else 0.0
                legs = [("Accounts payable", r2(net + vat), 0, f"Paid {num}", vendor, None),
                        (BANK, 0, r2(net + vat - w), f"Paid {vendor}", vendor, None)]
                if w:
                    legs.append(("Withholding tax payable", 0, w, f"2% withheld from {vendor}", vendor, None))
                b.entry(pay, "Vendor payment", legs)
        # payroll: 38 staff
        gross = r2(640_000 * rnd.uniform(0.99, 1.02))
        paye, pen_emp, pen_er = r2(gross * 0.17), r2(gross * 0.07), r2(gross * 0.11)
        b.entry(biz(date(m.year, m.month, 28)), "Payroll", [
            ("Staff salaries", gross, 0, f"Salaries - {ym}", None, None),
            ("Employer pension contribution", pen_er, 0, f"Employer pension 11% - {ym}", None, None),
            (BANK, 0, r2(gross - paye - pen_emp), f"Net salaries - {ym}", None, None),
            ("Employee income tax payable", 0, paye, f"Employee income tax withheld - {ym}", None, None),
            ("Pension contributions payable", 0, r2(pen_emp + pen_er), f"Pension 7% + 11% - {ym}", None, None)])
        # monthly VAT, withholding and payroll filings, paid by the end of the next month
        if me < END:
            def bal(acct: str, cutoff: date) -> float:
                return r2(sum(x["Debit"] - x["Credit"] for x in b.lines if x["Account"] == acct and x["Date"] <= cutoff))
            out_vat, in_vat = -bal("VAT payable (output tax)", me), bal("VAT receivable (input tax)", me)
            wht_p, paye_p, pen_p = -bal("Withholding tax payable", me), -bal("Employee income tax payable", me), -bal("Pension contributions payable", me)
            day = biz(me + timedelta(days=rnd.randint(18, 26)))
            legs = [("VAT payable (output tax)", out_vat, 0, f"VAT return - {ym}: output tax", "Ministry of Revenues", None),
                    ("VAT receivable (input tax)", 0, in_vat, f"VAT return - {ym}: input tax credited", "Ministry of Revenues", None)]
            net_vat = r2(out_vat - in_vat)
            if net_vat >= 0:
                legs.append((BANK, 0, net_vat, f"VAT paid - {ym}", "Ministry of Revenues", None))
            else:
                legs.append(("VAT receivable (input tax)", -net_vat, 0, f"VAT credit carried forward - {ym}", "Ministry of Revenues", None))
            b.entry(day, "Tax payment", legs)
            b.entry(day, "Tax payment", [
                ("Withholding tax payable", wht_p, 0, f"Withholding tax remitted - {ym}", "Ministry of Revenues", None),
                ("Employee income tax payable", paye_p, 0, f"Employee income tax remitted - {ym}", "Ministry of Revenues", None),
                ("Pension contributions payable", pen_p, 0, f"Pension remitted - {ym}", "Pension agency", None),
                (BANK, 0, r2(wht_p + paye_p + pen_p), f"Withholding, income tax and pension - {ym}", "Ministry of Revenues", None)])
        # loan, depreciation
        interest = r2(9_000_000 * 0.17 / 12)
        b.entry(biz(me - timedelta(days=2)), "Journal", [
            ("Loan interest", interest, 0, f"Loan interest 17% - {ym}", None, None),
            ("Bank loan - long term", 250_000, 0, f"Loan principal - {ym}", None, None),
            (BANK, 0, r2(interest + 250_000), f"Loan instalment - {ym}", None, None)])
        b.entry(me, "Journal", [
            ("Depreciation - delivery vehicles", r2(7_600_000 * 0.20 / 12), 0, f"Depreciation - {ym}", None, None),
            ("Accumulated depreciation - delivery vehicles", 0, r2(7_600_000 * 0.20 / 12), f"Depreciation - {ym}", None, None)])
    return b


# =====================================================================================================================

COMPANIES = [
    {"key": "tana-ridge-bank", "name": "Tana Ridge Bank (demo)", "sector": "Bank",
     "about": "Tana Ridge Bank S.C. is an invented commercial bank with five branches, seen from its finance and treasury desk. Its books run on a July to June year.",
     "fiscal_year_start_month": 7, "statement_bank": "National Bank of Ethiopia"},
    {"key": "lalibela-gate-mfi", "name": "Lalibela Gate Microfinance (demo)", "sector": "Microfinance",
     "about": "Lalibela Gate Microfinance S.C. is an invented microfinance institution with five branches in the Amhara region: group loans, compulsory and voluntary savings. Its books run on a July to June year.",
     "fiscal_year_start_month": 7, "statement_bank": "Commercial bank"},
    {"key": "merkato-bridge-trading", "name": "Merkato Bridge Trading (demo)", "sector": "Importer and wholesaler",
     "about": "Merkato Bridge Trading PLC is an invented importer and wholesaler of electronics and household goods in Addis Ababa: VAT at 15%, 2% withholding, credit sales to regional shops and mobile-wallet retail sales. Its tax year runs Hamle 1 to Sene 30.",
     "fiscal_year_start_month": 7, "statement_bank": "Commercial bank"},
]


def main() -> dict:
    out: dict = {}
    books = {
        "tana-ridge-bank": lender(seed=20260701, cash="Balance with National Bank of Ethiopia",
                                  branches=["Bole", "Piassa", "Merkato", "Hawassa", "Bahir Dar"], scale=9_000_000_000,
                                  loan_rate=0.155, savings_rate=0.07, time_rate=0.09, fee_share=0.12, mfi=False,
                                  vendors=[("Entoto Data Systems PLC", "Core banking and IT licences", 0.00009),
                                           ("Sheba Facilities Management", "Utilities and telecom", 0.00003),
                                           ("Yeka Audit and Advisory", "Professional fees", 0.000025),
                                           ("Blue Nile Media Agency", "Advertising and promotion", 0.00002)]),
        "lalibela-gate-mfi": lender(seed=20260702, cash="Operating account at commercial bank",
                                    branches=["Lalibela", "Woldia", "Dessie", "Debre Tabor", "Kobo"], scale=1_100_000_000,
                                    loan_rate=0.21, savings_rate=0.07, time_rate=0.09, fee_share=0.08, mfi=True,
                                    vendors=[("Highland Microfinance Software PLC", "Core banking and IT licences", 0.00012),
                                             ("Woldia Telecom Reseller", "Utilities and telecom", 0.00005),
                                             ("Dessie Audit Partners", "Professional fees", 0.00004),
                                             ("Amhara Radio Spots Agency", "Advertising and promotion", 0.00002)]),
        "merkato-bridge-trading": trader(seed=20260703),
    }
    extras = {
        "tana-ridge-bank": [(date(2026, 10, 29), "NBE CHARGE - RTGS SETTLEMENT FEES OCT", -18_400.00),
                            (date(2026, 10, 30), "EATS INWARD CLEARING - UNIDENTIFIED", 2_750_000.00)],
        "lalibela-gate-mfi": [(date(2026, 10, 28), "SERVICE CHARGE - LEDGER FEE", -350.00),
                              (date(2026, 10, 30), "TRANSFER IN - KOBO BRANCH COLLECTIONS", 184_600.00)],
        "merkato-bridge-trading": [(date(2026, 10, 29), "TRANSFER FROM GONDAR CASTLE RETAIL REF PART PAYMENT", 400_000.00),
                                   (date(2026, 10, 30), "SMS BANKING AND STATEMENT FEE", -115.00)],
    }
    cash_account = {"tana-ridge-bank": "Balance with National Bank of Ethiopia",
                    "lalibela-gate-mfi": "Operating account at commercial bank",
                    "merkato-bridge-trading": "Main bank current account"}
    manifest = []
    for c in COMPANIES:
        key = c["key"]
        b = books[key]
        folder = HERE / key
        folder.mkdir(parents=True, exist_ok=True)
        stem = "".join(p.title() for p in key.split("-"))
        gl_file, st_file = f"{stem}_General_Ledger.xlsx", f"{stem}_Bank_Statement_{STATEMENT_MONTH}.csv"
        b.write_ledger(folder / gl_file)
        b.write_statement(cash_account[key], folder / st_file, c["statement_bank"], extra=extras[key])
        dr, cr = r2(sum(x["Debit"] for x in b.lines)), r2(sum(x["Credit"] for x in b.lines))
        assert abs(dr - cr) < 0.01, (key, dr, cr)
        manifest.append({**{k: v for k, v in c.items() if k != "statement_bank"}, "currency": "ETB", "country": "ET",
                         "files": [[gl_file, "General ledger"], [st_file, "Bank statement"]]})
        out[key] = {"gl_lines": len(b.lines), "debits": dr, "credits": cr}
    (HERE / "companies.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
