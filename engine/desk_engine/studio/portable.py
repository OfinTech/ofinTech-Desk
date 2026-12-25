"""Agent Studio: an agent as a file, to take out of one Desk and bring into another.

The file is data and nothing else: one JSON document that names its format and the version of that format, and
holds the part of an agent's configuration that means the same thing in any Desk. Nothing in it is run, here or
anywhere. It has no step, no query, no address and no script, and a file that holds a field this module does not
know is refused as a whole, never read in part.

What a file carries: the agent's name, what it is for, its responsibilities and its rules (a person's words, checked
when the file is read as a person's own words are); the abilities it names, by the name the Desk's registry gives
them; the built-in skills it follows, by name; its timetable; and what it says about being told from memory.

What a file never carries:

- anything the server controls: the agent's id, its workspace, its owner, its versions and their notes, its state,
  its runs, its tests and its approvals. They are not in a configuration at all (``config.py``), so a file has
  nowhere to hold them;
- a team's plan, which names agents of its own workspace by their ids;
- rules approved from a policy: each rests on a document of the workspace it was approved in, and quotes it;
- the names of skills the workspace wrote or imported itself;
- the clock a timetable keeps, where the agent named one: a file's timetable is read on the clock of the
  workspace it is brought into;
- who is told the result, where, and whether a person reads it first.

A file in a catalog (``catalog.py``) holds two more parts, and any file may: ``about`` (an id, a version, one of
ten categories, who published it, and the language its words are written in) and ``translations`` (its name, what
it is for, its responsibilities and its rules in other languages of the interface). Both are words and names and
are checked as such. Neither is written when an agent is taken out: an agent of a workspace is not a catalog's
entry. Who a file says published it is the file's own word; no file is signed.

Reading a file gives a draft in the shape of a draft proposed from a sentence (``propose.py``), so the builder opens
it like one. Nothing is saved and nothing is switched on. What the draft may do is decided here, for this person in
this workspace, and never by the file:

- an ability that only reads the workspace's own data or calculates, and that this person can use here, arrives
  ticked;
- one that creates, changes, sends or reaches outside is never ticked: it is named, for the person to tick;
- one this person cannot use here is named and left out, and so is a name this Desk has no ability for;
- a skill is kept only where it is switched on in this workspace;
- the result goes to the person who brought the file in, and to nobody else.
"""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
import re
from typing import TYPE_CHECKING, Annotated, Any, Literal

from cryptography.exceptions import InvalidSignature
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from ..errors import Invalid
from ..publisher_keys import base64url, public_key
from ..skills.loader import builtin_skills, enabled_index
from .abilities import LANGUAGES, ability_tools, kind
from .config import SCHEMA_VERSION, AgentConfig, MemoryUse, Output, Timetable, unseen, words
from .propose import ABILITIES, HOW, JOB, TICKED_KINDS, WHEN

if TYPE_CHECKING:
    from ..app import Engine

FORMAT = "ofintech-desk-agent"
FORMAT_VERSION = 1
SUFFIX = ".agent.json"
FILE_CHARS = 200_000                 # what a file may be at most, written as JSON
NAME_PART = 60                       # how much of an agent's name its file is called by
NAMES_SHOWN = 20

# What a file holds, and nothing else. A field that is not named here is refused, with the whole file.
UNSIGNED = "none"
SIGNED_VERIFIED = "verified"
SIGNED_UNTRUSTED = "untrusted"
SIGNED_INVALID = "invalid"
SIGNATURE_STATUSES = (UNSIGNED, SIGNED_VERIFIED, SIGNED_UNTRUSTED, SIGNED_INVALID)

TOP = ("format", "format_version", "config", "about", "translations", "signature")
WORDS = ("name", "description", "responsibilities", "instructions")      # what a translation holds, and nothing else
PUBLISHER_CHARS = 80
# What a catalog sorts its entries by (``catalog.py``). The interface has a name for each in its four languages.
CATEGORIES = ("accounting", "accounts_payable", "accounts_receivable", "treasury", "reconciliation", "financial_planning",
              "financial_reporting", "expense_management", "month_end_closing", "industry_specific")
CARRIED = ("schema_version", "name", "description", "responsibilities", "instructions", "abilities", "knowledge",
           "schedule", "memory")
TIMETABLE = ("type", "cron", "missed")

# Every part of an agent a file can be said to have left behind, every question a draft from a file can ask beyond
# what any draft asks (``propose.QUESTION_CODES``), and every reason a file is refused. The interface has a
# sentence for each in its four languages (ui/src/lib/studio.ts).
LEFT_OUT = ("delivery", "own_skills", "policy_rules", "timezone")
QUESTION_CODES = ("file_abilities_unknown", "file_knowledge_not_here", "file_hidden_removed")
REFUSALS = ("agent_file_not_one", "agent_file_newer", "agent_file_large", "agent_file_fields", "agent_file_team",
            "agent_file_invalid")

_NOT_A_NAME = re.compile(r"[^A-Za-z0-9_.]")


class About(BaseModel):
    """What a file says of itself where it is one of many: an id that is its file's name, a version, a category, who
    published it, and the language its configuration's words are written in. All of it is the file's own word."""
    model_config = ConfigDict(extra="forbid")
    id: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{1,63}$")]
    version: Annotated[str, Field(pattern=r"^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$")]
    category: Literal["accounting", "accounts_payable", "accounts_receivable", "treasury", "reconciliation",
                      "financial_planning", "financial_reporting", "expense_management", "month_end_closing",
                      "industry_specific"]
    publisher: str = Field(min_length=1, max_length=PUBLISHER_CHARS)
    language: Literal["en", "ar", "es", "fr"] = "en"

    @field_validator("publisher", mode="before")
    @classmethod
    def _one_line(cls, value: Any) -> Any:
        return words(value)


# -- taking an agent out ----------------------------------------------------------------------------------------------
def as_file(config: AgentConfig) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """An agent's configuration as a file, and what of it the file does not carry."""
    if config.team is not None:
        raise Invalid("A team is not taken out as a file: its plan names agents of this workspace. Take out each of "
                      "its agents.", code="agent_file_team")
    stored = config.stored()
    left: list[dict[str, Any]] = []
    carried: dict[str, Any] = {key: stored[key] for key in ("schema_version", "name", "description", "responsibilities",
                                                            "instructions", "abilities")}
    built_in = builtin_skills()
    carried["knowledge"] = [name for name in config.knowledge if name in built_in]
    if len(carried["knowledge"]) < len(config.knowledge):
        left.append({"code": "own_skills", "count": len(config.knowledge) - len(carried["knowledge"])})
    if config.policy_rules:
        left.append({"code": "policy_rules", "count": len(config.policy_rules)})
    if isinstance(config.schedule, Timetable):
        carried["schedule"] = {"type": "schedule", "cron": config.schedule.cron, "missed": config.schedule.missed}
        if config.schedule.timezone:
            left.append({"code": "timezone"})
    else:
        carried["schedule"] = {"type": "manual"}
    if config.memory != MemoryUse():
        carried["memory"] = config.memory.model_dump(mode="json")
    if config.output != Output() or config.review.before_delivery:
        left.append({"code": "delivery"})
    return {"format": FORMAT, "format_version": FORMAT_VERSION, "config": carried}, left


def file_name(name: str) -> str:
    """What an agent's file is called: the letters and digits of its name, in any script, and the format's ending."""
    kept = "".join(ch if ch.isalnum() else " " for ch in name)
    return ("-".join(kept.split())[:NAME_PART].rstrip("-") or "agent") + SUFFIX


def canonical_bytes(document: Any) -> bytes:
    """The bytes a signature is made over: the file without its ``signature``, as JSON with its keys sorted, nothing
    between them, and every letter written as itself in UTF-8. What a file says, whatever order or spacing it was
    written with, so that signing it twice gives one answer."""
    payload = {key: value for key, value in document.items() if key != "signature"} if isinstance(document, dict) else document
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def digest(document: Any) -> str:
    """A file's fingerprint, as the audit record keeps it: of what it says, whatever order its fields are written in.
    It is of the whole file as it always was, a signature included, and is not the bytes a signature is made over
    (``canonical_bytes``): a fingerprint already recorded for a file stays the fingerprint of that file."""
    return hashlib.sha256(json.dumps(document, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def verify_signature(document: Any, trusted_publishers: Mapping[str, str] | None = None) -> str:
    """What a file's ``signature`` comes to on this Desk.

    - ``none``: the file has no signature.
    - ``verified``: the Desk trusts a key for the publisher the file names, and the signature is that key's over what
      the file says.
    - ``untrusted``: the Desk trusts no key for that publisher. Nothing is known of who signed it, whether or not the
      file brings a key of its own that the signature checks against: anybody can write both.
    - ``invalid``: the signature is not one (its shape, its algorithm, its length), or it is not the trusted key's,
      or it is not the file's own key's. The file was changed after it was signed, or was never signed by them.

    A signature gives a file nothing: what it may read and do is decided where it is brought in, as for any file."""
    if not isinstance(document, dict) or "signature" not in document or document["signature"] is None:
        return UNSIGNED
    sig_obj = document.get("signature")
    if not isinstance(sig_obj, dict) or set(sig_obj) - {"algorithm", "value", "public_key"}:
        return SIGNED_INVALID
    if sig_obj.get("algorithm") != "ed25519":
        return SIGNED_INVALID
    raw_value = sig_obj.get("value")
    if not isinstance(raw_value, str):
        return SIGNED_INVALID
    try:
        sig_bytes = base64url(raw_value)
    except ValueError:
        return SIGNED_INVALID
    if len(sig_bytes) != 64:
        return SIGNED_INVALID
    try:
        about = described(document)
    except Invalid:
        return SIGNED_INVALID
    if about is None:
        return SIGNED_INVALID                 # a signature says who signed, and this file names nobody
    payload = canonical_bytes(document)
    trusted = (trusted_publishers or {}).get(about["publisher"])
    embedded = sig_obj.get("public_key")
    if embedded is not None and not isinstance(embedded, str):
        return SIGNED_INVALID
    for held, answer in ((trusted, SIGNED_VERIFIED), (embedded, SIGNED_UNTRUSTED)):
        if held is None:
            continue
        try:
            public_key(held).verify(sig_bytes, payload)
        except (InvalidSignature, ValueError, TypeError):
            return SIGNED_INVALID
        return answer
    return SIGNED_UNTRUSTED


# -- bringing one in ----------------------------------------------------------------------------------------------------
def _plain(name: Any) -> str:
    """A field's name as it may be said back: a file's own field names are somebody else's text."""
    return _NOT_A_NAME.sub("?", str(name))[:80]


def _not_one() -> Invalid:
    return Invalid("This is not an agent's file.", code="agent_file_not_one")


def _fields(names: list[str]) -> Invalid:
    return Invalid("This file holds something an agent's file never holds, so none of it was read.", code="agent_file_fields",
                   details=[{"field": name, "message": "not a part of an agent's file"} for name in sorted(names)[:NAMES_SHOWN]])


def _newer() -> Invalid:
    return Invalid("This file was written by a newer Desk, in a form this one does not read. Update this Desk, or ask "
                   "for the file again from a Desk of this version.", code="agent_file_newer")


def _whole(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 1 else None


def _invalid(details: list[dict[str, str]]) -> Invalid:
    return Invalid("Some of this file cannot be kept as an agent, so none of it was read.", code="agent_file_invalid",
                   details=details[:NAMES_SHOWN])


def described(document: Any) -> dict[str, Any] | None:
    """What a file says of itself (``about``), or nothing when it says nothing. Refused when it is not what a file
    may say of itself."""
    held = document.get("about") if isinstance(document, dict) else None
    if held is None:
        return None
    if not isinstance(held, dict):
        raise _invalid([{"field": "about", "message": "what a file says of itself is an object"}])
    try:
        return About.model_validate(held).model_dump(mode="json")
    except ValidationError as exc:
        raise _invalid([{"field": "about." + ".".join(_plain(part) for part in err["loc"]), "message": err["msg"]}
                        for err in exc.errors(include_url=False)]) from exc


def languages(document: Any) -> list[str]:
    """The languages a file's words are written in: the one of its configuration first, then its translations."""
    about = described(document) or {}
    base = about.get("language", "en")
    held = document.get("translations") if isinstance(document, dict) else None
    return [base, *(lang for lang in LANGUAGES if lang != base and isinstance(held, dict) and lang in held)]


def checked(document: Any, lang: str | None = None) -> tuple[AgentConfig, int]:
    """What a file says, as a configuration, and how many characters nobody can see were taken out of its words.
    With ``lang``, its words are those of that translation where the file has one. Refused as a whole when it is not
    a file of this format, or holds anything such a file never holds, in any of its languages."""
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise _not_one()
    version = _whole(document.get("format_version"))
    if version is None:
        raise _not_one()
    if version > FORMAT_VERSION:
        raise _newer()
    try:
        size = len(json.dumps(document, ensure_ascii=False))          # as it is written, in whatever script
    except (RecursionError, TypeError, ValueError) as exc:
        raise _not_one() from exc
    if size > FILE_CHARS:
        raise Invalid(f"An agent's file is at most {FILE_CHARS:,} characters, and this one is larger.", code="agent_file_large")
    unknown = [_plain(key) for key in document if key not in TOP]
    if unknown:
        raise _fields(unknown)
    held = document.get("config")
    if not isinstance(held, dict):
        raise _not_one()
    if "team" in held:
        raise Invalid("A team is not brought in from a file: its plan names agents of the workspace it was made in.",
                      code="agent_file_team")
    unknown = ["config." + _plain(key) for key in held if key not in CARRIED]
    schedule = held.get("schedule")
    if isinstance(schedule, dict):
        unknown += ["config.schedule." + _plain(key) for key in schedule if key not in TIMETABLE]
    if unknown:
        raise _fields(unknown)
    schema = _whole(held.get("schema_version"))
    if schema is not None and schema > SCHEMA_VERSION:
        raise _newer()
    if schema is None:
        raise _invalid([{"field": "config.schema_version", "message": "a file says which schema its configuration is written in"}])
    about = described(document) or {}
    translations = document.get("translations", {})
    if not isinstance(translations, dict):
        raise _invalid([{"field": "translations", "message": "translations are an object, by language"}])
    unknown = ["translations." + _plain(key) for key in translations
               if key not in LANGUAGES or key == about.get("language", "en")]
    unknown += [f"translations.{key}.{_plain(part)}" for key, said in translations.items() if isinstance(said, dict)
                for part in said if part not in WORDS]
    if unknown:
        raise _fields(unknown)
    hidden = 0
    read: dict[str, AgentConfig] = {}
    # every language of a file is held to the rules, whichever one is asked for: a file is refused or read whole
    for key, said in [("", held), *translations.items()]:
        if not isinstance(said, dict) or (key and not said.get("name")):
            raise _invalid([{"field": f"translations.{key}", "message": "a translation holds the agent's words, with its name"}])
        texts = [said.get("name"), said.get("description"), said.get("instructions")]
        duties = said.get("responsibilities")
        texts += duties if isinstance(duties, list) else []
        hidden += sum(unseen(text) for text in texts if isinstance(text, str))
        where = f"translations.{key}." if key else "config."
        try:
            read[key] = AgentConfig.model_validate(held | {part: said[part] for part in WORDS if part in said} if key else held)
        except ValidationError as exc:
            raise _invalid([{"field": where + ".".join(_plain(part) for part in err["loc"]), "message": err["msg"]}
                            for err in exc.errors(include_url=False)]) from exc
    return read.get(lang or "", read[""]), hidden


def draft(engine: Engine, workspace: dict[str, Any], user_id: str, document: Any, lang: str | None = None) -> dict[str, Any]:
    """A file as a draft for this person in this workspace, with what it leaves for them to decide. Saves nothing.
    Its words are those of ``lang`` where the file has them, and of its own language otherwise.

    The answer has the shape of a draft proposed from a sentence (``propose.py``), so the builder opens both alike."""
    config, hidden = checked(document, lang)
    about = described(document)
    kinds = {name: kind(tool) for name, tool in ability_tools(engine).items()}
    usable = engine.studio.live(workspace, user_id).abilities
    ticked: list[str] = []
    not_yet: list[str] = []
    to_choose: list[str] = []
    not_usable: list[str] = []
    unknown: list[str] = []
    for name in config.abilities:
        if name not in kinds:
            unknown.append(name)
            continue
        state = usable.get(name, "unknown_ability")
        if state is not None and state != "not_available":
            not_usable.append(name)                      # a role too low, switched off here, or sealed
        elif kinds[name] in TICKED_KINDS:
            ticked.append(name)
            if state is not None:
                not_yet.append(name)                     # ticked, with nothing to work on here yet
        else:
            to_choose.append(name)
    on = {skill["name"] for skill in enabled_index(engine, workspace["id"])}
    not_here = [name for name in config.knowledge if name not in on]
    kept = AgentConfig.model_validate(config.stored() | {"abilities": ticked,
                                                         "knowledge": [name for name in config.knowledge if name in on]})
    questions: list[dict[str, Any]] = [{"code": "check_abilities", "step": ABILITIES, "names": ticked}] if ticked \
        else [{"code": "choose_abilities", "step": ABILITIES}]
    if not_yet:
        questions.append({"code": "abilities_not_yet", "step": ABILITIES, "names": not_yet})
    if to_choose:
        questions.append({"code": "abilities_to_choose", "step": ABILITIES, "names": to_choose})
    if not_usable:
        questions.append({"code": "abilities_not_usable", "step": ABILITIES, "names": not_usable})
    if unknown:
        questions.append({"code": "file_abilities_unknown", "step": ABILITIES, "names": unknown[:NAMES_SHOWN],
                          "count": len(unknown)})
    if not_here:
        questions.append({"code": "file_knowledge_not_here", "step": HOW, "names": not_here})
    questions.append({"code": "check_timetable" if isinstance(kept.schedule, Timetable) else "no_timetable", "step": WHEN})
    if hidden:
        questions.append({"code": "file_hidden_removed", "step": JOB, "count": hidden})
    sig_status = verify_signature(document, engine.settings.studio_trusted_publishers)
    return {"config": kept.stored(), "questions": questions, "ignored": [], "source": "file", "why_rules": None,
            # what the file says of itself, as its own word, and the language its words were taken in
            "about": about, "signature": sig_status,
            "language": lang if lang in languages(document) else languages(document)[0]}


# -- the format as a JSON Schema ------------------------------------------------------------------------------------------
def json_schema() -> dict[str, Any]:
    """The format of an agent's file as a JSON Schema (draft 2020-12), made from the same models ``checked`` reads a
    file with. It is what the developer SDK ships (``sdk/agent-studio/schemas/v1/agent-file.schema.json``), and the
    engine's suite compares the two. It says the shape of a file; the words themselves, a timetable's expression and
    which abilities exist are checked when a Desk reads it."""
    whole = AgentConfig.model_json_schema(mode="validation")
    defs = whole.get("$defs", {})
    timetable = json.loads(json.dumps(defs["Timetable"]))
    timetable["properties"] = {key: value for key, value in timetable["properties"].items() if key in TIMETABLE}
    timetable["additionalProperties"] = False
    kept_defs = {"Manual": defs["Manual"] | {"additionalProperties": False}, "Timetable": timetable,
                 "MemoryUse": defs["MemoryUse"] | {"additionalProperties": False}}
    carried = {key: whole["properties"][key] for key in CARRIED}
    configuration = {"type": "object", "title": "The part of an agent's configuration a file carries",
                     "properties": carried, "required": ["schema_version", "name"], "additionalProperties": False}
    translation = {"type": "object", "properties": {key: whole["properties"][key] for key in WORDS}, "required": ["name"],
                   "additionalProperties": False}
    about = About.model_json_schema(mode="validation")
    about.pop("description", None)
    about["additionalProperties"] = False
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "An OfinTech Desk agent's file",
        "description": f"Format {FORMAT}, version {FORMAT_VERSION}. Data only: nothing in a file is run.",
        "type": "object",
        "properties": {
            "format": {"const": FORMAT},
            "format_version": {"type": "integer", "minimum": 1, "maximum": FORMAT_VERSION},
            "config": configuration,
            "about": about,
            "translations": {"type": "object", "propertyNames": {"enum": list(LANGUAGES)},
                             "additionalProperties": translation},
            "signature": {
                "type": "object",
                "properties": {
                    "algorithm": {"const": "ed25519"},
                    "value": {"type": "string", "minLength": 1},
                    "public_key": {"type": "string", "minLength": 1},
                },
                "required": ["algorithm", "value"],
                "additionalProperties": False,
            },
        },
        "required": ["format", "format_version", "config"],
        "additionalProperties": False,
        "$defs": kept_defs,
    }
