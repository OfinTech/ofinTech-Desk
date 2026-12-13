"""Agent Studio: the developer SDK (``sdk/agent-studio``; docs/agent-studio/10-developer-sdk.md) held to the engine.

The package ships the format of an agent's file as a JSON Schema, its constants, a checker, examples and fixtures.
Each is compared here with what the engine itself reads: the schema is generated again from the engine's models,
the constants are read out of the package's source, every example is read by the Desk in each of its languages, and
every invalid fixture is refused by the Desk for the reason its file's name begins with. The package's own tests
(``npm test`` in ``sdk/agent-studio``) hold its checker to the same fixtures, so the two cannot drift apart.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from desk_engine.errors import Invalid
from desk_engine.studio import catalog, config, portable
from desk_engine.studio.abilities import LANGUAGES

ROOT = Path(__file__).resolve().parents[2]
SDK = ROOT / "sdk" / "agent-studio"


def files(where: str) -> list[tuple[str, object]]:
    return [(p.name, json.loads(p.read_text(encoding="utf-8"))) for p in sorted((SDK / where).glob("*.json"))]


class TheSdk(unittest.TestCase):
    def test_the_schema_is_the_engines_own(self) -> None:
        shipped = json.loads((SDK / "schemas" / "v1" / "agent-file.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(shipped, portable.json_schema(),
                         "the SDK's schema is not what the engine generates: write portable.json_schema() to the file again")
        # it says the format and its version, refuses what a file never holds, and carries the configuration's parts
        self.assertEqual(shipped["properties"]["format"], {"const": portable.FORMAT})
        self.assertEqual(shipped["properties"]["format_version"]["maximum"], portable.FORMAT_VERSION)
        self.assertEqual((shipped["additionalProperties"], shipped["properties"]["config"]["additionalProperties"]), (False, False))
        self.assertEqual(sorted(shipped["properties"]["config"]["properties"]), sorted(portable.CARRIED))
        self.assertEqual(sorted(shipped["$defs"]["Timetable"]["properties"]), sorted(portable.TIMETABLE))
        self.assertEqual(sorted(shipped["properties"]), sorted(portable.TOP))

    def test_the_packages_constants_are_the_engines(self) -> None:
        source = (SDK / "src" / "index.js").read_text(encoding="utf-8")

        def listed(name: str) -> tuple[str, ...]:
            block = re.search(rf"export const {name} = \[(.*?)\];", source, re.DOTALL)
            self.assertIsNotNone(block, name)
            return tuple(re.findall(r'"([a-z_]+)"', block.group(1)))

        def number(name: str) -> int:
            return int(re.search(rf"export const {name} = (\d+);", source).group(1))

        self.assertIn(f'export const FORMAT = "{portable.FORMAT}";', source)
        self.assertIn(f'export const SUFFIX = "{portable.SUFFIX}";', source)
        self.assertEqual((number("FORMAT_VERSION"), number("SCHEMA_VERSION"), number("FILE_CHARS")),
                         (portable.FORMAT_VERSION, config.SCHEMA_VERSION, portable.FILE_CHARS))
        self.assertEqual(listed("TOP"), portable.TOP)
        self.assertEqual(listed("CARRIED"), portable.CARRIED)
        self.assertEqual(listed("TIMETABLE"), portable.TIMETABLE)
        self.assertEqual(listed("WORDS"), portable.WORDS)
        self.assertEqual(listed("LANGUAGES"), tuple(LANGUAGES))
        self.assertEqual(listed("CATEGORIES"), portable.CATEGORIES)
        self.assertEqual(listed("REFUSALS"), portable.REFUSALS)
        limits = dict(re.findall(r"(\w+): (\d+)", re.search(r"export const LIMITS = \{(.*?)\};", source, re.DOTALL).group(1)))
        self.assertEqual({k: int(v) for k, v in limits.items()}, {
            "name": config.NAME_CHARS, "description": config.DESCRIPTION_CHARS, "responsibility": config.RESPONSIBILITY_CHARS,
            "responsibilities": config.MAX_RESPONSIBILITIES, "instructions": config.INSTRUCTIONS_CHARS,
            "abilities": config.MAX_ABILITIES, "knowledge": config.MAX_KNOWLEDGE, "cron": 100,
            "memoryDays": config.MEMORY_DAYS_MAX, "publisher": portable.PUBLISHER_CHARS})

    def test_every_example_is_read_by_the_desk_in_each_of_its_languages(self) -> None:
        examples = files("examples")
        self.assertGreaterEqual(len(examples), 3)
        for name, document in [*examples, *files("fixtures/valid")]:
            for lang in portable.languages(document):
                configured, hidden = portable.checked(document, lang)
                self.assertEqual(hidden, 0, name)
                self.assertTrue(configured.name, name)
        # a catalog entry among them is one the catalog would list, under its own name
        entries = [(name, doc) for name, doc in examples if isinstance(doc, dict) and "about" in doc]
        self.assertTrue(entries)
        for name, document in entries:
            self.assertEqual(name, document["about"]["id"] + portable.SUFFIX)
            self.assertEqual(portable.languages(document), ["en", "ar", "es", "fr"])
            self.assertFalse((catalog.DIR / name).exists(), name)       # not one the Desk already lists
        # and a catalog folder holding them lists every one: none is refused
        with tempfile.TemporaryDirectory() as folder:
            for name, document in entries:
                (Path(folder) / name).write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(catalog.refused(Path(folder)), [])

    def test_every_fixture_is_refused_by_the_desk_for_the_reason_its_name_gives(self) -> None:
        invalid = files("fixtures/invalid")
        self.assertGreaterEqual(len(invalid), 10)
        seen = set()
        for name, document in invalid:
            reason = name.split("--")[0]
            self.assertIn(reason, portable.REFUSALS, name)
            with self.assertRaises(Invalid, msg=name) as caught:
                portable.checked(document)
            self.assertEqual(caught.exception.code, reason, name)
            seen.add(reason)
        # every reason a file is refused for has a fixture, but a file too large, which is not kept as a fixture
        self.assertEqual(seen | {"agent_file_large"}, set(portable.REFUSALS))

    def test_nothing_in_the_package_is_run_by_the_desk_or_names_a_real_company(self) -> None:
        # the package is a folder of the repository and nothing of the engine opens it at run time: its path is
        # named in prose (portable.json_schema's docstring) and never as a string the engine reads
        engine = ROOT / "engine" / "desk_engine"
        for path in engine.rglob("*.py"):
            said = path.read_text(encoding="utf-8")
            for written in ('"sdk', "'sdk", '"agent-studio', "'agent-studio"):
                self.assertNotIn(written, said, path)
        for name, document in [*files("examples"), *files("fixtures/valid"), *files("fixtures/invalid")]:
            said = json.dumps(document, ensure_ascii=False).lower()
            for word in ("@gmail", "iban", "password"):
                self.assertNotIn(word, said, name)
            # an address appears only in a fixture that must be refused, and only on a name reserved for examples
            for address in re.findall(r"https?://[^'\"\s)]+", said):
                self.assertTrue(name.startswith("agent_file_") and address.startswith("https://example.invalid"), name)


if __name__ == "__main__":
    unittest.main()
