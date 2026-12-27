"""Tool-call arguments as a model wrote them, read when only their form is wrong.

Small local models often send a call whose values are all there and whose writing is not: single quotes, a comma
before a closing bracket, a number or a whole list inside quotes. That much is put right here. A value is never
supplied, changed or guessed: arguments that stop half-way, a missing one, "6.5%" or "1,200" for a number are left
as they are, and the caller asks the model again.
"""

from __future__ import annotations

import json
import re
from typing import Any

INVALID = "_invalid_json"       # the key under which arguments nobody could read are kept, as they were written

_NUMBER = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?")
# a string in double or in single quotes, or a comma with nothing after it but a closing bracket. A string that is
# never closed is matched to the end of the text: otherwise every later quote starts another search as far as there
_FORM = re.compile(r'''("(?:[^"\\]|\\.)*(?:"|\\?\Z)|'(?:[^'\\]|\\.)*\\?\Z)|'((?:[^'\\]|\\.)*)'|,(?=\s*[}\]])''', re.S)
_IN_SINGLE = re.compile(r'''\\(.)|"''', re.S)


def _rewrite(m: re.Match[str]) -> str:
    if m[1] is not None:
        return m[1]
    if m[2] is None:
        return ""
    return '"' + _IN_SINGLE.sub(lambda e: "'" if e[1] == "'" else ('\\"' if e[1] is None else e[0]), m[2]) + '"'


def _read(text: str) -> tuple[Any, bool]:
    """The value and whether its form had to be repaired; ValueError when it is not JSON even then."""
    try:
        return json.loads(text), False
    except json.JSONDecodeError:
        return json.loads(_FORM.sub(_rewrite, text)), True


def parse_arguments(text: str) -> tuple[dict[str, Any], bool]:
    """The arguments of a call and whether they were repaired. What cannot be read is kept under ``INVALID``."""
    try:
        value, repaired = _read(text or "{}")
        if isinstance(value, str):      # the object itself inside quotes
            value, repaired = _read(value)[0], True
    except (ValueError, RecursionError):
        value = text
    if value is None:                   # "null": some servers send it for a call without arguments
        return {}, False
    return (value, repaired) if isinstance(value, dict) else ({INVALID: text[:2000]}, False)


def fit_arguments(schema: dict[str, Any], value: Any) -> tuple[Any, bool]:
    """``value`` with the quotes taken off a number, a true or false, a list or an object that ``schema`` asks for,
    and whether anything changed. Where the schema also allows text, or names no type, text stays text."""
    kinds = schema.get("type")
    kinds = [kinds] if isinstance(kinds, str) else kinds or []
    changed = False
    if isinstance(value, str) and "string" not in kinds:
        text = value.strip()
        new: Any = value
        if ("number" in kinds or "integer" in kinds) and _NUMBER.fullmatch(text):
            new = json.loads(text)
        elif "boolean" in kinds and text.lower() in ("true", "false"):
            new = text.lower() == "true"
        elif ("array" in kinds and text.startswith("[")) or ("object" in kinds and text.startswith("{")):
            try:
                new = _read(text)[0]
            except (ValueError, RecursionError):
                pass
        changed = not isinstance(new, str)
        value = new
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        fitted = {k: fit_arguments(props[k], v) if isinstance(props.get(k), dict) else (v, False)
                  for k, v in value.items()}
        return {k: v for k, (v, _) in fitted.items()}, changed or any(c for _, c in fitted.values())
    items = schema.get("items")
    if isinstance(value, list) and isinstance(items, dict):
        each = [fit_arguments(items, v) for v in value]
        return [v for v, _ in each], changed or any(c for _, c in each)
    return value, changed
