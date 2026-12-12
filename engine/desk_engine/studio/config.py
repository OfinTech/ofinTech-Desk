"""Agent Studio: the configuration of an agent, as a typed and versioned document (schema 1).

An agent's configuration is declarative. It holds words a person wrote, the names of things that already exist in
this Desk (an *ability* is a tool of the registry, *knowledge* is a Skill), and a few choices: when it runs, who
gets the result, and whether somebody reads the result first. It holds no code, no query, no address to send to, no
credential, and no identifier of a workspace or of a person.

What the server controls (the id, the workspace, the owner, the version, the state, the timestamps) is not in this
document at all, so a request has nowhere to put it: an unknown field is refused, never ignored.

Three things are done to a person's words before they are kept, because the same words are later read by a model
and by a colleague, and the two must be reading the same thing:

- characters that cannot be seen are removed (controls, direction overrides, tag characters);
- ``{{`` is refused, since the workflow engine would read it as a placeholder and not as the person's text;
- text that looks like a secret, a card number or a bank identifier is refused, with the detector Memory uses.
"""

from __future__ import annotations

import unicodedata
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..errors import Invalid
from ..memory import secret_in
from ..workflows.cron import Cron

SCHEMA_VERSION = 1

NAME_CHARS = 120
DESCRIPTION_CHARS = 600
RESPONSIBILITY_CHARS = 300
INSTRUCTIONS_CHARS = 3000
MAX_RESPONSIBILITIES = 12
MAX_ABILITIES = 40
MAX_KNOWLEDGE = 8

CHANNELS = ("in_app", "email", "telegram", "whatsapp")

# Format characters a script needs in order to be written correctly: the joiners (Arabic, Persian, Indic scripts,
# emoji sequences) and the three direction marks. Every other format character is removed.
_KEPT_FORMAT = frozenset("\u200c\u200d\u200e\u200f\u061c")
_LINE_BREAKS = frozenset("\n\u2028\u2029")


def visible(text: str, *, lines: bool = False) -> str:
    """``text`` without what a reader cannot see.

    Removed: control characters, lone surrogates, and format characters other than the joiners and direction marks
    (so no direction override, no zero-width space, no tag character, no byte-order mark). With ``lines`` the line
    breaks are kept and at most one empty line separates two paragraphs; without it the text becomes one line.
    """
    kept: list[str] = []
    for ch in text.replace("\r\n", "\n").replace("\r", "\n"):
        if ch in _LINE_BREAKS:
            kept.append("\n" if lines else " ")
        elif ch == "\t":
            kept.append(" ")
        else:
            category = unicodedata.category(ch)
            if category in ("Cc", "Cs") or (category == "Cf" and ch not in _KEPT_FORMAT):
                continue
            kept.append(ch)
    cleaned = "".join(kept)
    if not lines:
        return " ".join(cleaned.split())
    out: list[str] = []
    for line in (part.rstrip() for part in cleaned.split("\n")):
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


def words(value: Any, *, lines: bool = False) -> Any:
    """A person's words, cleaned and checked. Anything that is not text is left for the type check to refuse."""
    if not isinstance(value, str):
        return value
    text = visible(value, lines=lines)
    if "{{" in text:
        raise ValueError("remove “{{”: an agent's words are taken as they are written, so they cannot hold a placeholder")
    found = secret_in(text)
    if found:
        raise ValueError(f"this looks like {found}. An agent's definition never holds a secret, a card number or a "
                         "bank identifier; credentials belong in the connection settings, where they are encrypted")
    return text


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Manual(_Strict):
    """Runs when a person starts it."""
    type: Literal["manual"] = "manual"


class Timetable(_Strict):
    """Runs on a timetable: a five-field cron expression, read in ``timezone`` or, without one, in the workspace's.

    ``missed`` is what happens to a run whose time came while the Desk was off or could not start it: ``run`` starts
    it once when the Desk is back, however many of its times had passed by then; ``skip`` leaves it out and waits
    for the next one. Either way the list of runs says what happened (``desk_engine.studio.schedule``)."""
    type: Literal["schedule"]
    cron: str = Field(min_length=1, max_length=100)
    timezone: str | None = Field(default=None, max_length=64)
    missed: Literal["run", "skip"] = "run"

    @field_validator("cron")
    @classmethod
    def _cron(cls, value: str) -> str:
        value = " ".join(value.split())
        try:
            Cron(value)
        except Invalid as exc:
            raise ValueError(exc.message) from exc
        return value

    @field_validator("timezone")
    @classmethod
    def _zone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except Exception as exc:   # an unknown key and a malformed one raise different errors; both mean the same here
            raise ValueError("this is not a time zone the system knows (use a name such as Asia/Riyadh)") from exc
        return value


Schedule = Annotated[Manual | Timetable, Field(discriminator="type")]


class Output(_Strict):
    """Who is told the result, and where. Only members of the workspace: there is no field for an address."""
    recipients: Literal["me", "admins", "editors", "everyone"] = "me"
    channels: list[Literal["in_app", "email", "telegram", "whatsapp"]] = Field(default_factory=lambda: ["in_app"],
                                                                              min_length=1, max_length=len(CHANNELS))

    @field_validator("channels")
    @classmethod
    def _once_each(cls, value: list[str]) -> list[str]:
        return [c for c in CHANNELS if c in value]


class Review(_Strict):
    """A check by a person that is added on top of the approvals tools already need. There is no field that removes
    an approval. Left out, the result is reviewed before it is delivered whenever it goes to anybody but its owner."""
    before_delivery: bool | None = None


class AgentConfig(_Strict):
    schema_version: Literal[1] = SCHEMA_VERSION
    name: str = Field(min_length=1, max_length=NAME_CHARS)
    description: str = Field(default="", max_length=DESCRIPTION_CHARS)
    responsibilities: list[Annotated[str, Field(max_length=RESPONSIBILITY_CHARS)]] = Field(
        default_factory=list, max_length=MAX_RESPONSIBILITIES)
    instructions: str = Field(default="", max_length=INSTRUCTIONS_CHARS)
    abilities: list[Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")]] = Field(
        default_factory=list, max_length=MAX_ABILITIES)
    knowledge: list[Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{1,63}$")]] = Field(
        default_factory=list, max_length=MAX_KNOWLEDGE)
    schedule: Schedule = Field(default_factory=Manual)
    output: Output = Field(default_factory=Output)
    review: Review = Field(default_factory=Review)

    @field_validator("name", "description", mode="before")
    @classmethod
    def _one_line(cls, value: Any) -> Any:
        return words(value)

    @field_validator("instructions", mode="before")
    @classmethod
    def _paragraphs(cls, value: Any) -> Any:
        return words(value, lines=True)

    @field_validator("responsibilities", mode="before")
    @classmethod
    def _each_one_line(cls, value: Any) -> Any:
        if not isinstance(value, list):
            return value
        cleaned = [words(item) for item in value]
        return [item for item in cleaned if item != ""]      # an empty row of a form is not a responsibility

    @field_validator("abilities", "knowledge")
    @classmethod
    def _sorted_once(cls, value: list[str]) -> list[str]:
        return sorted(set(value))

    @model_validator(mode="after")
    def _review_when_it_goes_to_others(self) -> AgentConfig:
        if self.review.before_delivery is None:
            self.review.before_delivery = self.output.recipients != "me"
        return self

    def stored(self) -> dict[str, Any]:
        """The document as it is kept and returned: every field present, in the order of the schema."""
        return self.model_dump(mode="json")
