"""A schedule on a clock that is changed for summer: it runs once on the night the clock shows an hour twice, once
on the night the clock never shows an hour, and the next time it is given is never one that has passed.

The nights are found from the zone's own rules for the year, not written here, so the test follows the time zone
data of the machine it runs on. Riyadh's clock does not change and is here to show nothing is disturbed there.
"""

from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from desk_engine.workflows.cron import Cron

ZONES = ("Europe/London", "America/New_York", "Europe/Paris", "Australia/Lord_Howe", "America/Santiago", "Asia/Riyadh")
SCHEDULES = ("30 1 * * *", "30 2 * * *", "0 2 * * *", "15 0 * * *", "0 * * * *", "*/15 * * * *", "45 1,2,3 * * *")
YEAR = 2026


def changes(zone: str) -> list[datetime]:
    """The moments in the year at which the zone's clock is put forward or back, to the minute."""
    z = ZoneInfo(zone)
    found, t = [], datetime(YEAR, 1, 1, tzinfo=UTC)
    while t.year == YEAR:
        nxt = t + timedelta(hours=1)
        if t.astimezone(z).utcoffset() != nxt.astimezone(z).utcoffset():
            lo = t
            while nxt - lo > timedelta(minutes=1):
                mid = lo + (nxt - lo) / 2
                lo, nxt = (mid, nxt) if mid.astimezone(z).utcoffset() == lo.astimezone(z).utcoffset() else (lo, mid)
            found.append(nxt.replace(second=0, microsecond=0))
            t = nxt + timedelta(hours=1)
        else:
            t = nxt
    return found


class ClockChanges(unittest.TestCase):
    def test_the_zones_here_do_change_their_clocks(self) -> None:
        self.assertEqual([len(changes(z)) for z in ZONES], [2, 2, 2, 2, 2, 0])

    def test_the_next_time_is_never_one_that_has_passed(self) -> None:
        checked = 0
        for zone in ZONES:
            for at in changes(zone) or [datetime(YEAR, 10, 25, 1, tzinfo=UTC)]:
                for expr in SCHEDULES:
                    cron = Cron(expr)
                    asked = at - timedelta(hours=3)
                    while asked < at + timedelta(hours=3):
                        nxt = cron.next_after(asked, zone)
                        self.assertGreater(nxt.timestamp(), asked.timestamp(), (zone, expr, asked.isoformat(), nxt.isoformat()))
                        # and it is given as the clock really shows that moment
                        self.assertEqual(nxt.utcoffset(), nxt.astimezone(UTC).astimezone(ZoneInfo(zone)).utcoffset(), (zone, expr))
                        asked += timedelta(minutes=7)
                        checked += 1
        self.assertGreater(checked, 3000)

    def test_asked_during_the_second_showing_of_an_hour_it_does_not_answer_with_the_first(self) -> None:
        # London, 25 October 2026: 01:30 is shown at 00:30 UTC and again at 01:30 UTC
        cron = Cron("30 1 * * *")
        first = cron.next_after(datetime(YEAR, 10, 25, 0, 10, tzinfo=UTC), "Europe/London")
        self.assertEqual(first.astimezone(UTC), datetime(YEAR, 10, 25, 0, 30, tzinfo=UTC))
        for minute in (0, 10, 29, 31, 59):
            asked = datetime(YEAR, 10, 25, 1, minute, tzinfo=UTC)
            self.assertEqual(cron.next_after(asked, "Europe/London").astimezone(UTC), datetime(YEAR, 10, 26, 1, 30, tzinfo=UTC), minute)

    def test_a_daily_schedule_runs_once_on_every_day_of_the_year(self) -> None:
        for zone in ZONES:
            z = ZoneInfo(zone)
            for expr in ("30 1 * * *", "30 2 * * *", "0 2 * * *", "15 0 * * *"):
                cron = Cron(expr)
                t = datetime(YEAR, 1, 1, tzinfo=z) - timedelta(minutes=1)
                days, moments = [], []
                while True:
                    t = cron.next_after(t, zone)
                    if t.astimezone(z).year != YEAR:
                        break
                    days.append(t.astimezone(z).date())
                    moments.append(t.timestamp())
                self.assertEqual(len(days), 365, (zone, expr))
                self.assertEqual(len(set(days)), 365, (zone, expr))              # no day twice, so none missed
                self.assertEqual(moments, sorted(set(moments)), (zone, expr))
                # never less than 22 hours apart or more than 26: the two nights the clock moves, and no other
                gaps = [round((b - a) / 3600, 2) for a, b in zip(moments, moments[1:], strict=False)]
                self.assertTrue(all(22 <= g <= 26 for g in gaps), (zone, expr, sorted(set(gaps))))

    def test_a_time_the_clock_never_shows_is_met_when_the_clock_jumps_over_it(self) -> None:
        # New York, 8 March 2026: the clock goes from 02:00 to 03:00, so there is no 02:30
        nxt = Cron("30 2 * * *").next_after(datetime(YEAR, 3, 8, 5, 0, tzinfo=UTC), "America/New_York")
        self.assertEqual((nxt.isoformat(), nxt.astimezone(UTC).isoformat()), ("2026-03-08T03:30:00-04:00", "2026-03-08T07:30:00+00:00"))
        after = Cron("30 2 * * *").next_after(nxt, "America/New_York")
        self.assertEqual(after.isoformat(), "2026-03-09T02:30:00-04:00")

    def test_a_time_the_clock_shows_twice_is_met_the_first_time_only(self) -> None:
        # New York, 1 November 2026: 01:30 is shown at 05:30 UTC (summer time) and again at 06:30 UTC
        cron = Cron("30 1 * * *")
        t = datetime(YEAR, 10, 31, 12, 0, tzinfo=UTC)
        met = []
        for _ in range(3):
            t = cron.next_after(t, "America/New_York")
            met.append(t.astimezone(UTC).isoformat())
        self.assertEqual(met, ["2026-11-01T05:30:00+00:00", "2026-11-02T06:30:00+00:00", "2026-11-03T06:30:00+00:00"])
        # an hourly schedule shows each hour of the clock once that night, so it is two hours between two of its runs
        hourly, t, gaps = Cron("0 * * * *"), datetime(YEAR, 11, 1, 3, 30, tzinfo=UTC), []
        for _ in range(5):
            nxt = hourly.next_after(t, "America/New_York")
            gaps.append((nxt.timestamp() - max(t.timestamp(), 0)) / 3600)
            t = nxt
        self.assertEqual([round(g, 1) for g in gaps[1:]], [1.0, 2.0, 1.0, 1.0])


if __name__ == "__main__":
    unittest.main()
