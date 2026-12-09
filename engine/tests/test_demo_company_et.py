"""Mezgeb's Ethiopian demo companies (examples/demo-company-et, desk_engine/demo.py).

Each company has to load through the same importer and pass the same general-ledger predicate as a customer's own
file, balance, and come with a bank statement the month-end close can read. Everything in them is invented.
"""

from __future__ import annotations

import unittest

from desk_engine import demo
from desk_engine.close.statement import read_statement
from desk_engine.costcentres.service import is_ledger
from desk_engine.data import store

from .helpers import Harness

ET = ("tana-ridge-bank", "lalibela-gate-mfi", "merkato-bridge-trading")


class EthiopianDemoCompaniesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness()
        self.ws = self.h.setup_workspace(with_model=False)

    def tearDown(self) -> None:
        self.h.close()

    def test_the_catalogue_offers_the_three_ethiopian_companies_first(self) -> None:
        state = self.h.api("GET", f"/api/w/{self.ws}/demo")
        keys = [c["key"] for c in state["companies"]]
        self.assertEqual(tuple(keys[:3]), ET)
        self.assertIn(demo.DEFAULT, keys, "Harbor Line stays available")
        for c in state["companies"][:3]:
            self.assertEqual(c["currency"], "ETB")
            self.assertEqual(c["fiscal_year_start_month"], 7)

    def test_each_company_loads_as_a_balanced_general_ledger_and_a_readable_statement(self) -> None:
        for key in ET:
            with self.subTest(key):
                ws = self.h.setup_workspace(with_model=False)
                loaded = self.h.api("POST", f"/api/w/{ws}/demo", json={"company": key})["loaded"]
                chosen = demo.company(key)
                self.assertEqual(len(loaded), len(chosen["files"]))
                ledger = store.get_dataset(self.h.engine, ws, loaded[0]["id"])
                self.assertTrue(is_ledger(ledger), f"{key}: the ledger should be accepted as a general ledger")
                self.assertGreater(loaded[0]["row_count"], 2000, f"{key}: sixteen months of entries")
                for ds in store.list_datasets(self.h.engine, ws):
                    self.assertTrue(ds["source_ref"].get("demo"))
                    self.assertEqual(ds["source_ref"].get("company_key"), key)
                    self.assertIn("(demo)", ds["name"])
                statement = next(f for f, label in chosen["files"] if label == "Bank statement")
                read = read_statement((chosen["folder"] / statement).read_bytes(), statement, "ET")
                self.assertGreater(len(read["lines"]), 10, f"{key}: the statement should be read")
                self.assertEqual(read["first_date"][:7], "2026-10")
                self.assertIsNotNone(read["closing"])

    def test_one_demo_company_per_workspace(self) -> None:
        first = self.h.api("POST", f"/api/w/{self.ws}/demo", json={"company": ET[2]})["loaded"]
        again = self.h.api("POST", f"/api/w/{self.ws}/demo", json={"company": ET[0]})["loaded"]
        self.assertEqual([d["id"] for d in first], [d["id"] for d in again])
        self.assertIn("Merkato Bridge Trading", self.h.api("GET", f"/api/w/{self.ws}/demo")["company"])
        self.assertEqual(self.h.api("DELETE", f"/api/w/{self.ws}/demo")["removed"], len(first))

    def test_an_unknown_company_is_refused(self) -> None:
        refused = self.h.api("POST", f"/api/w/{self.ws}/demo", json={"company": "no-such-bank"}, expect=422)
        self.assertEqual(refused["error"], "no_demo")
        self.assertEqual(store.list_datasets(self.h.engine, self.ws), [])


if __name__ == "__main__":
    unittest.main()
