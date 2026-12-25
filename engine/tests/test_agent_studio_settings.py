"""The bounds of the Agent Studio an operator may set (docs/agent-studio/14-deployment.md): read from the
environment, with the value the Studio was built with when nothing is set, and kept inside a range.

That a changed value is the one the Studio then goes by is held where each bound is tested: the tests kept and
under way in ``test_agent_studio_test_run.py``, a run's and a test's time and the waits between tries in
``test_agent_studio_timetable.py``, the steps of a team under way at once in ``test_agent_studio_teams.py``.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from typing import Any
from unittest import mock

from desk_engine import config
from desk_engine.config import Settings, load_settings
from desk_engine.errors import ConfigError
from desk_engine.studio import schedule
from desk_engine.studio.config import MAX_TEAM_STEPS

MASTER_KEY = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="
NAMES = ("DESK_STUDIO_TESTS_AT_ONCE", "DESK_STUDIO_TESTS_KEPT", "DESK_STUDIO_RUN_SECONDS", "DESK_STUDIO_TEST_SECONDS",
         "DESK_STUDIO_RETRY_AFTER", "DESK_STUDIO_TEAM_STEPS_AT_ONCE")


def bounds(s: Settings | type[Settings]) -> tuple[Any, ...]:
    return (s.studio_tests_at_once, s.studio_tests_kept, s.studio_run_seconds, s.studio_test_seconds,
            s.studio_retry_after, s.studio_team_steps_at_once)


class TheStudiosBounds(unittest.TestCase):
    def load(self, **env: str) -> Settings:
        with mock.patch.dict(os.environ, env), tempfile.TemporaryDirectory() as tmp:
            for name in set(NAMES) - set(env):
                os.environ.pop(name, None)
            os.environ.update(DESK_MODE="desktop", DESK_DATA_DIR=tmp, DESK_MASTER_KEY=MASTER_KEY, DESK_LOCAL_TOKEN="t" * 40)
            return load_settings()

    def test_with_nothing_set_they_are_what_the_studio_was_built_with(self) -> None:
        self.assertEqual(bounds(self.load()), (4, 20, 24 * 3600, 3600, (300, 1800), 3))
        self.assertEqual(bounds(self.load()), bounds(Settings))               # and what an engine made in code has

    def test_what_the_operator_sets_is_read(self) -> None:
        s = self.load(DESK_STUDIO_TESTS_AT_ONCE="2", DESK_STUDIO_TESTS_KEPT="50", DESK_STUDIO_RUN_SECONDS="7200",
                      DESK_STUDIO_TEST_SECONDS="600", DESK_STUDIO_RETRY_AFTER="60, 900", DESK_STUDIO_TEAM_STEPS_AT_ONCE="5")
        self.assertEqual(bounds(s), (2, 50, 7200, 600, (60, 900), 5))

    def test_a_value_outside_its_range_is_brought_to_the_nearer_end_of_it(self) -> None:
        with self.assertLogs("desk", level="WARNING") as logged:
            low = self.load(DESK_STUDIO_TESTS_AT_ONCE="0", DESK_STUDIO_TESTS_KEPT="-3", DESK_STUDIO_RUN_SECONDS="1",
                            DESK_STUDIO_TEST_SECONDS="0", DESK_STUDIO_RETRY_AFTER="0,5", DESK_STUDIO_TEAM_STEPS_AT_ONCE="0")
        self.assertEqual(bounds(low), (config.STUDIO_TESTS_AT_ONCE[0], config.STUDIO_TESTS_KEPT[0], config.STUDIO_RUN_SECONDS[0],
                                       config.STUDIO_TEST_SECONDS[0], (config.STUDIO_RETRY_AFTER[0],) * 2,
                                       config.STUDIO_TEAM_STEPS_AT_ONCE[0]))
        self.assertEqual(len(logged.output), len(NAMES))                      # each is said, by its name
        for name in NAMES:
            self.assertTrue(any(name in line for line in logged.output), name)
        with self.assertLogs("desk", level="WARNING"):
            high = self.load(DESK_STUDIO_TESTS_AT_ONCE="1000", DESK_STUDIO_TESTS_KEPT="100000",
                             DESK_STUDIO_RUN_SECONDS="99999999", DESK_STUDIO_TEST_SECONDS="99999999",
                             DESK_STUDIO_RETRY_AFTER="99999999,99999999", DESK_STUDIO_TEAM_STEPS_AT_ONCE="99")
        self.assertEqual(bounds(high), (config.STUDIO_TESTS_AT_ONCE[1], config.STUDIO_TESTS_KEPT[1], config.STUDIO_RUN_SECONDS[1],
                                        config.STUDIO_TEST_SECONDS[1], (config.STUDIO_RETRY_AFTER[1],) * 2,
                                        config.STUDIO_TEAM_STEPS_AT_ONCE[1]))
        # no more steps at once than a plan can hold, and a wait for each try after the first
        self.assertEqual(config.STUDIO_TEAM_STEPS_AT_ONCE[1], MAX_TEAM_STEPS)
        self.assertEqual(len(Settings.studio_retry_after), schedule.MAX_ATTEMPTS - 1)

    def test_what_is_not_a_number_stops_the_engine_with_a_reason(self) -> None:
        for name in NAMES:
            for wrong in ("many", "1.5", "5m"):
                with self.subTest(name=name, value=wrong), self.assertRaises(ConfigError) as refused:
                    self.load(**{name: wrong})
                self.assertIn(name, str(refused.exception))
        # the waits are two numbers: one for each try after the first
        for wrong in ("300", "300,1800,3600", "300;1800", ","):
            with self.subTest(value=wrong), self.assertRaises(ConfigError):
                self.load(DESK_STUDIO_RETRY_AFTER=wrong)


class ThePublishersADeskTrusts(unittest.TestCase):
    """``DESK_STUDIO_TRUSTED_PUBLISHERS``: read once, and a key that is not one stops the engine there."""

    NAME = "DESK_STUDIO_TRUSTED_PUBLISHERS"

    def load(self, value: str | None) -> Settings:
        with mock.patch.dict(os.environ), tempfile.TemporaryDirectory() as tmp:
            os.environ.pop(self.NAME, None)
            if value is not None:
                os.environ[self.NAME] = value
            os.environ.update(DESK_MODE="desktop", DESK_DATA_DIR=tmp, DESK_MASTER_KEY=MASTER_KEY, DESK_LOCAL_TOKEN="t" * 40)
            return load_settings()

    @staticmethod
    def keys() -> tuple[str, str]:
        import base64
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        public = Ed25519PrivateKey.generate().public_key()
        return (base64.urlsafe_b64encode(public.public_bytes_raw()).decode("ascii"),
                public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode())

    def test_nobody_is_trusted_until_the_operator_names_them(self) -> None:
        self.assertEqual(self.load(None).studio_trusted_publishers, {})
        self.assertEqual(self.load("").studio_trusted_publishers, {})

    def test_publishers_are_read_as_json_or_as_pairs(self) -> None:
        import json

        raw, pem = self.keys()
        self.assertEqual(self.load(json.dumps({"Acme Treasury": raw, "Other Co": pem})).studio_trusted_publishers,
                         {"Acme Treasury": raw, "Other Co": pem.strip()})
        self.assertEqual(self.load(f" Acme Treasury = {raw} , Other Co={raw.rstrip('=')},").studio_trusted_publishers,
                         {"Acme Treasury": raw, "Other Co": raw.rstrip("=")})

    def test_what_is_not_a_key_stops_the_engine_by_the_publishers_name(self) -> None:
        import json
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec

        raw, _ = self.keys()
        another = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
        for value in (f"Acme Treasury={raw[:-6]}", "Acme Treasury=not a key", json.dumps({"Acme Treasury": another}),
                      json.dumps({"Acme Treasury": "-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----"})):
            with self.subTest(value=value[:30]), self.assertRaises(ConfigError) as refused:
                self.load(value)
            self.assertIn(self.NAME, str(refused.exception))
            self.assertIn("Acme Treasury", str(refused.exception))
        for value in ("Acme Treasury", f"={raw}", "Acme Treasury=", "{not json", json.dumps([raw]), json.dumps({"Acme Treasury": 7}),
                      json.dumps({"": raw}), f"Acme Treasury={raw},Acme Treasury={raw}"):
            with self.subTest(value=value[:30]), self.assertRaises(ConfigError) as refused:
                self.load(value)
            self.assertIn(self.NAME, str(refused.exception))


if __name__ == "__main__":
    unittest.main()
