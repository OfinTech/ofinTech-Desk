"""The engine's clock: no two moments are the same, however coarse the system's clock is."""

from __future__ import annotations

import unittest
from unittest import mock

from desk_engine import db


class Clock(unittest.TestCase):
    def test_moments_within_one_step_of_the_system_clock_keep_their_order(self) -> None:
        at = db.now() + 10
        with mock.patch("desk_engine.db.time.time", return_value=at):
            seen = [db.now() for _ in range(50)]
        self.assertEqual(seen[0], at)
        self.assertEqual(seen, sorted(set(seen)))
        self.assertLess(seen[-1] - at, 0.001)

    def test_a_clock_that_is_set_back_is_followed(self) -> None:
        at = db.now()
        with mock.patch("desk_engine.db.time.time", return_value=at - 3600):
            self.assertEqual(db.now(), at - 3600)


if __name__ == "__main__":
    unittest.main()
