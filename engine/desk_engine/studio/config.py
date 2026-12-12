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
# A team's plan (the ``team`` part of a configuration). What a plan may hold at all; what makes one unfit to be
# switched on (a cycle, a path that is not allowed) is asked in ``desk_engine.studio.teams``.
MAX_TEAM_STEPS = 12
MAX_NEEDS = 6
TITLE_CHARS = 80
MAX_RETRIES = 2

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


StepId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")]


class When(_Strict):
    """When a step of a plan runs, beyond the steps it needs having ended: by what the engine itself knows of one of
    them. Never by anything a model wrote, so that neither a model nor a text in the books decides where a plan
    goes: ``done`` and ``failed`` are how that step ended, ``exceptions`` is that one of its calls failed or was
    refused, ``figures_not_traced`` is that the check of its result found a figure in nothing it read."""
    step: StepId
    outcome: Literal["done", "failed", "exceptions", "no_exceptions", "figures_not_traced"] = Field(alias="is")

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class TeamStep(_Strict):
    """One step of a team's plan: an agent that does its work, or a person who reads what has been produced so far
    before the plan goes on. ``needs`` are the steps that must have ended first; an agent is handed what they
    produced. ``on_error`` is what the plan does when this step does not finish: stop there, or go on without it.
    ``retries`` is how many more times a step that failed for a reason that may pass is made, and never when it
    had already done something a second try would do again."""
    id: StepId
    kind: Literal["agent", "review"] = "agent"
    agent_id: Annotated[str, Field(pattern=r"^ag_[0-9a-f]{20}$")] | None = None
    title: str = Field(default="", max_length=TITLE_CHARS)
    needs: list[StepId] = Field(default_factory=list, max_length=MAX_NEEDS)
    when: When | None = None
    on_error: Literal["stop", "continue"] = "stop"
    retries: int = Field(default=0, ge=0, le=MAX_RETRIES)

    @field_validator("title", mode="before")
    @classmethod
    def _one_line(cls, value: Any) -> Any:
        return words(value)

    @field_validator("needs")
    @classmethod
    def _once_each(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))

    @model_validator(mode="after")
    def _an_agent_or_a_reading(self) -> TeamStep:
        if self.kind == "agent" and self.agent_id is None:
            raise ValueError("a step of this kind names the agent that does it")
        if self.kind == "review" and self.agent_id is not None:
            raise ValueError("a reading by a person names no agent")
        return self


class TeamLimits(_Strict):
    """What one run of the plan may use in all, over every step: calls of abilities, tokens of the model, and
    minutes. A run that reaches one of them is stopped."""
    calls: int = Field(default=120, ge=1, le=400)
    tokens: int = Field(default=1_500_000, ge=10_000, le=5_000_000)
    minutes: int = Field(default=240, ge=5, le=1440)


class TeamPlan(_Strict):
    steps: list[TeamStep] = Field(min_length=1, max_length=MAX_TEAM_STEPS)
    limits: TeamLimits = Field(default_factory=TeamLimits)

    @field_validator("steps")
    @classmethod
    def _each_named_once(cls, value: list[TeamStep]) -> list[TeamStep]:
        ids = [step.id for step in value]
        if len(set(ids)) != len(ids):
            raise ValueError("two steps of a plan cannot have the same id")
        return value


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
    # A team: a plan of steps, each done by an agent of its own. A team does no work itself, so it has no
    # responsibilities, instructions, abilities or knowledge; each of its agents has its own.
    team: TeamPlan | None = None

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

    @model_validator(mode="after")
    def _a_team_does_no_work_of_its_own(self) -> AgentConfig:
        if self.team is not None and (self.responsibilities or self.instructions or self.abilities or self.knowledge):
            raise ValueError("a team has a plan and nothing else to do: its responsibilities, instructions, abilities "
                             "and knowledge are those of its agents")
        return self

    def stored(self) -> dict[str, Any]:
        """The document as it is kept and returned: every field present, in the order of the schema. ``team`` is
        there only for a team, so that an agent's document is what it was before there were teams."""
        document = self.model_dump(mode="json", by_alias=True)
        if document.get("team") is None:
            document.pop("team", None)
        return document
