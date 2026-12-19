"""Replay-window deduplication in desk_engine.security.Recent."""

from __future__ import annotations

import unittest
from unittest import mock

from desk_engine.security import Recent


class RecentTests(unittest.TestCase):
    def test_replaying_oldest_key_at_capacity_is_rejected(self) -> None:
        clock = [100.0]
        with mock.patch("desk_engine.security.time.monotonic", side_effect=lambda: clock[0]):
            recent = Recent(window=60.0, limit=2)
            self.assertTrue(recent.first("a"))
            self.assertTrue(recent.first("b"))
            # At capacity, replaying "a" must still be detected as a duplicate, not evicted first.
            self.assertFalse(recent.first("a"))

    def test_replaying_newer_key_at_capacity_does_not_evict_oldest_key(self) -> None:
        clock = [100.0]
        with mock.patch("desk_engine.security.time.monotonic", side_effect=lambda: clock[0]):
            recent = Recent(window=60.0, limit=2)
            self.assertTrue(recent.first("a"))
            self.assertTrue(recent.first("b"))
            # Replaying "b" adds nothing new, so "a" must remain remembered.
            self.assertFalse(recent.first("b"))
            self.assertFalse(recent.first("a"))

    def test_new_key_at_capacity_evicts_oldest_and_expired_keys_are_accepted_again(self) -> None:
        clock = [100.0]
        with mock.patch("desk_engine.security.time.monotonic", side_effect=lambda: clock[0]):
            recent = Recent(window=60.0, limit=2)
            self.assertTrue(recent.first("a"))
            clock[0] = 110.0
            self.assertTrue(recent.first("b"))
            # A genuinely new key evicts the oldest live key ("a").
            self.assertTrue(recent.first("c"))
            self.assertFalse(recent.first("b"))
            self.assertFalse(recent.first("c"))
            # Once "b" expires, it is accepted again.
            clock[0] = 171.0
            self.assertTrue(recent.first("b"))


if __name__ == "__main__":
    unittest.main()
