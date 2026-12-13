"""A UI fix has to be able to reach a browser that has already loaded the app.

The engine sends `cache-control: public, max-age=31536000, immutable` for a hashed asset name. A browser holding an
immutable response does not revalidate it, so the only thing that lets a new build through is a new URL. Before this
check existed, the build wrote dist/assets/app.css at a fixed name and index.html pointed at it, which meant every
returning browser kept the stylesheet it had cached -- for a year, past any redeploy, image rebuild or restart.

This reads a built ui/dist and fails if the bundle index.html points at could be pinned at an unchanging URL.

The app also loads files after the page has opened: the code its parts share, and a part that is fetched when
somebody first opens it (the flow view of Agent Studio). Each of those is asked for by the name the build wrote into
the file that asks, so the same rule holds for it: the name carries its content hash, the file was built, and the
engine serves it immutable. A file that is asked for and was not built would be a part of the app nobody can open.

    node ui/build.mjs && python e2e/bundle_cache.py
"""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
DIST = ROOT / "ui" / "dist"
REFERENCE = re.compile(r"""(?:href|src)=["'](\./assets/[^"']+)["']""")
HASHED = re.compile(r"-[0-9A-Z]{8,}\.[0-9a-zA-Z]+$")
# what a built file asks for by name: `from"./chunk-ABCDEFGH.js"` and `import("./Flow-ABCDEFGH.js")`
ASKED = re.compile(r"""(?:\bfrom|\bimport\()\s*["'](\./[A-Za-z0-9_.-]+\.js)["']""")


def loaded_later(first: list[str]) -> dict[str, str]:
    """Every file the app's own files ask for by name, directly or through another, with the file that asks."""
    found: dict[str, str] = {}
    queue = list(first)
    while queue:
        rel = queue.pop()
        file = DIST / rel
        if not file.is_file():
            continue
        for name in ASKED.findall(file.read_text(encoding="utf-8")):
            asked = f"assets/{name.removeprefix('./')}"
            if asked not in found and asked not in first:
                found[asked] = rel
                queue.append(asked)
    return found


def main() -> int:
    index = DIST / "index.html"
    if not index.is_file():
        print(f"no build at {DIST}; run `node ui/build.mjs` first", file=sys.stderr)
        return 2

    sys.path.insert(0, str(ROOT / "engine"))
    from desk_engine.app import _is_hashed_asset

    html = index.read_text(encoding="utf-8")
    references = REFERENCE.findall(html)
    problems: list[str] = []

    for ext in ("css", "js"):
        if not any(ref.endswith(f".{ext}") for ref in references):
            problems.append(f"index.html references no .{ext} bundle at all")

    for ref in references:
        rel = ref.removeprefix("./")
        if not (DIST / rel).is_file():
            problems.append(f"{ref} is referenced but was not built")
            continue
        if not HASHED.search(rel):
            problems.append(f"{ref} has no content hash in its name, so a new build reuses its URL")
            continue
        if not _is_hashed_asset(rel):
            problems.append(f"{ref} is hashed but the engine would still serve it no-cache, losing the caching")

    later = loaded_later([ref.removeprefix("./") for ref in references if ref.endswith(".js")])
    for rel, asker in sorted(later.items()):
        if not (DIST / rel).is_file():
            problems.append(f"{rel} is asked for by {asker} but was not built")
        elif not HASHED.search(rel) or not _is_hashed_asset(rel):
            problems.append(f"{rel} (asked for by {asker}) has no content hash the engine recognises")
    # the page preloads what the app's first file imports, so that the two are fetched side by side
    for rel in sorted(later):
        if f'"./{rel}"' in html:
            continue
        asker = DIST / later[rel]
        if re.search(r"""\bfrom\s*["']\./""" + re.escape(rel.removeprefix("assets/")) + r"""["']""", asker.read_text(encoding="utf-8")) \
                and later[rel] in [ref.removeprefix("./") for ref in references]:
            problems.append(f"{rel} is imported by {later[rel]} at once and index.html does not preload it")

    # and the other side of the rule: a plain name must never be served as immutable
    for plain in ("assets/app.css", "assets/app.js", "assets/style.css"):
        if _is_hashed_asset(plain):
            problems.append(f"the engine would pin {plain} for a year although its URL never changes")

    for ref in references:
        print(f"ok   {ref}")
    for rel, asker in sorted(later.items()):
        print(f"ok   ./{rel}  (asked for by {asker})")
    for problem in problems:
        print(f"FAIL {problem}", file=sys.stderr)
    if problems:
        print(f"\n{len(problems)} problem(s): a UI change would not reach a browser that already loaded the app, or a "
              "part of the app could not be loaded at all.", file=sys.stderr)
        return 1
    print(f"\n{len(references)} referenced asset(s), each content-hashed and each served immutable; "
          f"{len(later)} file(s) loaded later, each built and each content-hashed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
