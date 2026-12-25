"""The changelog is written one file per change (scripts/changelog.py), so pull requests do not conflict over it."""

from __future__ import annotations

import importlib.util
import pathlib
import tempfile
import unittest

_SPEC = importlib.util.spec_from_file_location(
    "changelog_script", pathlib.Path(__file__).resolve().parents[2] / "scripts" / "changelog.py")
changelog = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(changelog)

BEFORE = """# Changelog

Notes.

## Unreleased

### Added

- **An earlier entry.** Written into the file before the change.

## 1.6.0 — 2026-12-20

### Added

- **Released.** Stays where it is.
"""


class Fragments(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        (self.root / "changelog.d").mkdir()
        (self.root / "changelog.d" / "README.md").write_text("how", encoding="utf-8")
        (self.root / "CHANGELOG.md").write_text(BEFORE, encoding="utf-8")
        self.addCleanup(self.tmp.cleanup)

    def write(self, name: str, text: str) -> None:
        (self.root / "changelog.d" / name).write_text(text, encoding="utf-8")

    def test_the_readme_is_not_an_entry_and_an_empty_folder_is_well_formed(self):
        self.assertEqual(changelog.problems(self.root), [])
        self.assertEqual(changelog.fragments(self.root), [])

    def test_a_file_is_refused_for_its_name_its_emptiness_its_first_mark_or_a_heading(self):
        self.write("Bad Name.md", "- x")
        self.write("no-kind.md", "- x")
        self.write("empty.fixed.md", "\n")
        self.write("prose.fixed.md", "It was fixed.")
        self.write("heading.fixed.md", "- x\n\n### Fixed\n")
        self.write("good.fixed.md", "- **Good.** It is.\n")
        said = "\n".join(changelog.problems(self.root))
        for name in ("Bad Name.md", "no-kind.md", "empty.fixed.md", "prose.fixed.md", "heading.fixed.md"):
            self.assertIn(name, said)
        self.assertNotIn("good.fixed.md", said)

    def test_a_release_gathers_the_files_by_kind_after_what_was_there_and_removes_them(self):
        self.write("b-second.added.md", "- **Second.** Two.\n")
        self.write("a-first.added.md", "- **First.** One.\n  On two lines.\n")
        self.write("repair.fixed.md", "- **Repaired.** Three.\n")
        self.write("hole.security.md", "- **Closed.** Four.\n")
        self.assertEqual(changelog.release(self.root, "1.7.0", "2026-12-25"), 0)
        text = (self.root / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual(text, """# Changelog

Notes.

## Unreleased

## 1.7.0 — 2026-12-25

### Added

- **An earlier entry.** Written into the file before the change.

- **First.** One.
  On two lines.

- **Second.** Two.

### Fixed

- **Repaired.** Three.

### Security

- **Closed.** Four.

## 1.6.0 — 2026-12-20

### Added

- **Released.** Stays where it is.
""")
        self.assertEqual(changelog.fragments(self.root), [])
        self.assertTrue((self.root / "changelog.d" / "README.md").exists())

    def test_nothing_is_written_when_a_file_is_malformed_or_there_is_nothing_or_the_version_exists(self):
        self.assertEqual(changelog.release(self.root, "1.6.0", "2026-12-25"), 1)        # the version is there
        self.write("prose.fixed.md", "It was fixed.")
        self.assertEqual(changelog.release(self.root, "1.7.0", "2026-12-25"), 1)
        self.assertEqual((self.root / "CHANGELOG.md").read_text(encoding="utf-8"), BEFORE)
        (self.root / "changelog.d" / "prose.fixed.md").unlink()
        (self.root / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n\n## 1.6.0 — 2026-12-20\n", encoding="utf-8")
        self.assertEqual(changelog.release(self.root, "1.7.0", "2026-12-25"), 1)        # nothing to release


if __name__ == "__main__":
    unittest.main()
