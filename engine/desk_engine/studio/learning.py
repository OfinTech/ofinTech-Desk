"""Agent Studio: the interface a learner would have. Nothing is behind it.

A deployment may one day want a component that learns from how people decide on an agent's work: which results
were approved as they were, which were sent back, how many figures the check could not trace. This module says
what such a component would be handed and what it could give back, so that the question is answered before anybody
builds one. No learner is part of this repository, none is registered, nothing in the engine imports this module,
and it imports nothing of the engine: it cannot reach the database, a model or the network.

What a learner would be handed (``Observation``) is what the Desk itself recorded about one finished run, as codes
and counts: how it ended, what people decided, how many of its figures the check traced. It would be handed no
word a model wrote, no word of a person, no figure, no name and no record of the books: an observation refuses
anything that is not one of its codes or a count, so it has nowhere to carry one. Nothing a customer's data says
can be learnt from through this interface, and it trains no model.

What a learner could give back (``Suggestion``) is a sentence for a person to read. A suggestion changes nothing:
an agent works as its version says, a version is made when its owner saves one, and it is at work only when its
owner switches it on.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

OUTCOMES = ("done", "failed", "stopped", "rejected")            # how a run ended
DECISIONS = ("approved", "rejected", "changes", "closed")       # what people did with what the run asked for
ABOUT = ("responsibilities", "instructions", "abilities", "review", "memory", "schedule")      # what a suggestion is about
SUGGESTION_CHARS = 300


def _count(value: object, what: str) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{what} is a count")


@dataclass(frozen=True)
class Observation:
    """One finished run of an agent, as a learner would be handed it."""
    agent_version: int
    outcome: str                        # one of OUTCOMES
    decisions: tuple[str, ...] = ()     # each one of DECISIONS, in the order they were made
    figures: int = 0                    # figures in the result
    not_traced: int = 0                 # of them, found in nothing the run read
    from_memory: int = 0                # of them, found in a memory and in nothing the run read
    exceptions: int = 0                 # calls that failed or were refused
    seconds: int = 0                    # from its start to its end, in whole seconds

    def __post_init__(self) -> None:
        if self.outcome not in OUTCOMES:
            raise ValueError("how a run ended is one of " + ", ".join(OUTCOMES))
        if type(self.decisions) is not tuple or any(d not in DECISIONS for d in self.decisions):
            raise ValueError("a decision is one of " + ", ".join(DECISIONS))
        for name in ("agent_version", "figures", "not_traced", "from_memory", "exceptions", "seconds"):
            _count(getattr(self, name), name)


@dataclass(frozen=True)
class Suggestion:
    """Something a learner would have a person read about an agent. It is a sentence and it does nothing."""
    about: str                          # one of ABOUT
    text: str

    def __post_init__(self) -> None:
        if self.about not in ABOUT:
            raise ValueError("a suggestion is about one of " + ", ".join(ABOUT))
        if type(self.text) is not str or not self.text.strip() or len(self.text) > SUGGESTION_CHARS:
            raise ValueError(f"a suggestion is a sentence of at most {SUGGESTION_CHARS} characters")


class Learner(Protocol):
    """What a learner would be: it is told of finished runs, and asked what it would have a person read."""
    name: str

    def observe(self, workspace_id: str, agent_id: str, seen: Observation) -> None: ...

    def suggest(self, workspace_id: str, agent_id: str) -> list[Suggestion]: ...


# The learners of this Desk. There are none, and there is no setting, route or file that adds one.
LEARNERS: tuple[Learner, ...] = ()
