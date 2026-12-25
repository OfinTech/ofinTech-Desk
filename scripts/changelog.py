#!/usr/bin/env python3
"""The changelog, written one file per change so that two pull requests never edit the same lines.

A pull request adds a file to ``changelog.d/``; it does not touch ``CHANGELOG.md``. The file's name says what kind
of change it is, and its text is the entry itself::

    changelog.d/ofx-statements.added.md
    changelog.d/webhook-replays.fixed.md

    - **Bank statements in OFX and QFX.** The month-end close reads both ...

Kinds: added, changed, fixed, security, removed. At a release the files are gathered under the new version in
``CHANGELOG.md`` and removed (docs/RELEASING.md).

    python scripts/changelog.py check              every file is well formed (run by CI)
    python scripts/changelog.py preview            what the next release's section would say
    python scripts/changelog.py release 1.7.0      write it into CHANGELOG.md and remove the files
"""

from __future__ import annotations

import argparse
import datetime as dt
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
KINDS = ("added", "changed", "fixed", "security", "removed")       # the order of the sections
NAME = re.compile(r"^[a-z0-9][a-z0-9-]*\.(" + "|".join(KINDS) + r")\.md$")
UNRELEASED = "## Unreleased"
KEEP = {"README.md"}


def fragments(root: pathlib.Path) -> list[pathlib.Path]:
    folder = root / "changelog.d"
    return sorted(p for p in folder.iterdir() if p.is_file() and p.name not in KEEP) if folder.is_dir() else []


def problems(root: pathlib.Path) -> list[str]:
    found = []
    for path in fragments(root):
        where = f"changelog.d/{path.name}"
        if not NAME.match(path.name):
            found.append(f"{where}: name it <short-name>.<{'|'.join(KINDS)}>.md, in small letters, digits and hyphens")
            continue
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            found.append(f"{where}: it is empty")
        elif not text.lstrip().startswith("- "):
            found.append(f"{where}: begin the entry with '- ', as a line of the changelog")
        elif re.search(r"^#{1,6} ", text, re.M):
            found.append(f"{where}: no headings; the file's name says which section it goes under")
    return found


def _sections(text: str) -> dict[str, list[str]]:
    """The entries under each '### Kind' heading of a piece of the changelog."""
    out: dict[str, list[str]] = {}
    kind = None
    for block in re.split(r"\n(?=### )", "\n" + text.strip("\n")):
        block = block.strip("\n")
        if not block:
            continue
        head, _, body = block.partition("\n")
        kind = head[4:].strip().lower() if head.startswith("### ") else kind
        body = body if head.startswith("### ") else block
        if body.strip() and kind:
            out.setdefault(kind, []).append(body.strip("\n"))
    return out


def gathered(root: pathlib.Path) -> str:
    """The body of the next release's section: what CHANGELOG.md already holds under Unreleased, then the files."""
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    already = _unreleased(changelog)[1]
    by_kind = _sections(already)
    for path in fragments(root):
        by_kind.setdefault(path.name.split(".")[-2], []).append(path.read_text(encoding="utf-8").strip("\n"))
    order = [k for k in KINDS if k in by_kind] + sorted(k for k in by_kind if k not in KINDS)
    return "\n\n".join(f"### {kind.capitalize()}\n\n" + "\n\n".join(by_kind[kind]) for kind in order)


def _unreleased(changelog: str) -> tuple[str, str, str]:
    """CHANGELOG.md as (everything up to and including the Unreleased heading, its body, the released versions)."""
    start = changelog.index(UNRELEASED) + len(UNRELEASED)
    rest = changelog[start:]
    nxt = re.search(r"^## ", rest, re.M)
    end = nxt.start() if nxt else len(rest)
    return changelog[:start], rest[:end].strip("\n"), rest[end:]


def release(root: pathlib.Path, version: str, day: str) -> int:
    found = problems(root)
    if found:
        print("\n".join(found), file=sys.stderr)
        return 1
    body = gathered(root)
    if not body:
        print("Nothing to release: no file in changelog.d/ and nothing under Unreleased.", file=sys.stderr)
        return 1
    path = root / "CHANGELOG.md"
    head, _, tail = _unreleased(path.read_text(encoding="utf-8"))
    if re.search(rf"^## {re.escape(version)}\b", tail, re.M):
        print(f"CHANGELOG.md already has a section for {version}.", file=sys.stderr)
        return 1
    path.write_text(f"{head}\n\n## {version} — {day}\n\n{body}\n\n{tail.lstrip()}", encoding="utf-8")
    for fragment in fragments(root):
        fragment.unlink()
    print(f"{version} — {day} written to CHANGELOG.md; changelog.d/ is empty again.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    sub.add_parser("preview")
    rel = sub.add_parser("release")
    rel.add_argument("version")
    rel.add_argument("--date", default=dt.date.today().isoformat())
    parser.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    root = pathlib.Path(args.root)
    if args.command == "check":
        found = problems(root)
        print("\n".join(found) if found else f"changelog.d: {len(fragments(root))} file(s), all well formed")
        return 1 if found else 0
    if args.command == "preview":
        print(gathered(root) or "Nothing yet.")
        return 0
    return release(root, args.version, args.date)


if __name__ == "__main__":
    sys.exit(main())
