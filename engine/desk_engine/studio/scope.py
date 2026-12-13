"""Agent Studio: what a run of an agent may call.

The assistant offers a run every tool its user may use. A run of an agent is narrower: only the abilities its
owner chose for it. The list is kept in the run's stored state, so it holds across an approval's pause and across
a restart, and it is applied after the registry's own filters (the person's role, sealing, what is connected): it
can only take tools away, never add one. A scope that cannot be read allows nothing.

This is the same shape as ``desk_engine.embedded.scope.ToolScope``, which narrows by category for the embedded
gateway; an agent's list is by name.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..agent.tools import Tool
from .abilities import NOT_ABILITY_CATEGORIES

REAL, TEST = "real", "test"
# Where a call made in a test says it came from, in the conversation and in the audit log.
TEST_SOURCE = "agent_test"


@dataclass(frozen=True)
class AgentScope:
    agent_id: str
    agent_version: int
    allow: frozenset[str]
    mode: str = REAL
    team_run: str | None = None        # for a step of a team's plan: the team's run, whose limits and end it shares

    def to_state(self) -> dict[str, Any]:
        return {"version": 1, "agent_id": self.agent_id, "agent_version": self.agent_version,
                "allow": sorted(self.allow), "mode": self.mode} | ({"team_run": self.team_run} if self.team_run else {})

    @classmethod
    def nothing(cls) -> AgentScope:
        return cls("", 0, frozenset())

    @classmethod
    def from_state(cls, raw: Any) -> AgentScope:
        """The scope as it was stored. Anything damaged or of another shape falls closed: it allows nothing."""
        if not isinstance(raw, dict) or raw.get("version") != 1:
            return cls.nothing()
        allow, agent_id, number = raw.get("allow"), raw.get("agent_id"), raw.get("agent_version")
        if not isinstance(allow, list) or not all(isinstance(a, str) for a in allow) or not isinstance(agent_id, str) \
                or not isinstance(number, int):
            return cls.nothing()
        team_run = raw.get("team_run")
        return cls(agent_id, number, frozenset(allow), TEST if raw.get("mode") == TEST else REAL,
                   team_run if isinstance(team_run, str) and team_run else None)

    def allows(self, tool: Tool) -> bool:
        # a tool of an outside server and the assistant's own plumbing are never an agent's, whatever the list says
        return tool.name in self.allow and tool.category != "mcp" and tool.category not in NOT_ABILITY_CATEGORIES

    def apply(self, tools: dict[str, Tool]) -> dict[str, Tool]:
        return {name: tool for name, tool in tools.items() if self.allows(tool)}
