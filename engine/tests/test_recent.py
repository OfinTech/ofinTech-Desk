"""Replay-window deduplication in desk_engine.security.Recent."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from desk_engine.db import Database
from desk_engine.security import Recent


class RecentTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "desk.db"
        self.db = self.opened()
        self.clock = 1000.0
        patched = mock.patch("desk_engine.security.time.time", side_effect=lambda: self.clock)
        patched.start()
        self.addCleanup(patched.stop)

    def opened(self) -> Database:
        db = Database(self.path)
        db.migrate()
        self.addCleanup(db.close)
        return db

    def test_a_key_is_first_once_in_its_window(self) -> None:
        recent = Recent(self.db, window=60.0)
        self.assertTrue(recent.first("a"))
        self.clock = 1010.0
        self.assertTrue(recent.first("b"))
        self.assertFalse(recent.first("a"))
        self.assertFalse(recent.first("b"))
        # a repeat does not start the window again: "a" is let go 60 seconds after it was first seen, "b" is not yet
        self.clock = 1060.0
        self.assertTrue(recent.first("a"))
        self.assertFalse(recent.first("b"))

    def test_many_newer_keys_do_not_push_out_an_older_one(self) -> None:
        recent = Recent(self.db, window=60.0)
        self.assertTrue(recent.first("a"))
        with self.db.tx() as c:
            c.executemany("INSERT INTO seen_deliveries (key, expires_at) VALUES (?, 1060.0)", [(str(n),) for n in range(20_000)])
        self.assertTrue(recent.first("b"))
        self.assertFalse(recent.first("a"))

    def test_what_was_seen_is_still_known_when_the_database_is_opened_again(self) -> None:
        self.assertTrue(Recent(self.db, window=60.0).first("a"))
        self.db.close()
        again = self.opened()
        self.assertFalse(Recent(again, window=60.0).first("a"))
        # and what has expired is not kept
        self.clock = 1061.0
        self.assertTrue(Recent(again, window=60.0).first("b"))
        self.assertEqual(again.scalar("SELECT COUNT(*) FROM seen_deliveries"), 1)


if __name__ == "__main__":
    unittest.main()
