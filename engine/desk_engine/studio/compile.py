"""Agent Studio: an agent's configuration, compiled to a workflow definition.

There is no second engine. An agent becomes the kind of definition ``desk_engine.workflows`` already validates and
runs: one step in which the assistant does the work, an approval step when a person reads the result first, and a
step that tells the people it is for. This module only builds that definition and has the workflow engine's own
models check it; nothing here runs anything.

The work step's text is put together by code from the person's words, in a fixed order, and it is what the owner
would otherwise have typed to the assistant: it is a message from a person, not a system instruction, so it has no
more authority than its owner has. The only placeholders in the definition are the ones written below; a person's
words cannot hold one (``config`` refuses ``{{``).
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from ..errors import Invalid
from ..workflows.engine import WorkflowDef, problems as workflow_problems
from .config import AgentConfig, Timetable, policy_rules_text

WORK, REVIEW, DELIVER = "work", "review", "deliver"

WORK_NAME = "Do the work"
TEAM_NAME = "Carry out the plan"
REVIEW_NAME = "Review before delivery"
DELIVER_NAME = "Deliver the result"

REVIEW_MESSAGE = ("Read what the agent prepared before it is delivered. Approving sends it to the people it is for; "
                  "rejecting stops the run and sends nothing.\n\n{{steps." + WORK + ".output}}")
DELIVER_MESSAGE = "{{steps." + WORK + ".output}}"
CLOSING = ("Today is {{today}}. Do this now, with the tools you have been given, and end with the result as the "
           "people it is for should read it. Where something you need is missing, say what is missing.")


def task_text(config: AgentConfig) -> str:
    """What the assistant is asked to do, written from the configuration and from nothing else."""
    parts = [f"You are working as the agent “{config.name}”." + (f" {config.description}" if config.description else "")]
    if config.responsibilities:
        parts.append("Your responsibilities:\n" + "\n".join(f"{i}. {text}" for i, text in
                                                               enumerate(config.responsibilities, start=1)))
    if config.instructions:
        parts.append("How to do it:\n" + config.instructions)
    if config.policy_rules:
        parts.append(policy_rules_text(config.policy_rules))
    parts.append(CLOSING)
    return "\n\n".join(parts)


def definition(config: AgentConfig) -> dict[str, Any]:
    """The workflow definition as plain data, before the engine's models have seen it."""
    if config.team is not None:
        # a team does no work itself: its first step is its plan, which ``desk_engine.studio.teams`` carries out
        # by having each step's own agent run
        steps: list[dict[str, Any]] = [{"id": WORK, "type": "team", "name": TEAM_NAME,
                                        "plan": config.team.model_dump(mode="json", by_alias=True)}]
    else:
        steps = [{"id": WORK, "type": "agent", "name": WORK_NAME, "prompt": task_text(config),
                  "skills": list(config.knowledge)}]
    if config.review.before_delivery:
        steps.append({"id": REVIEW, "type": "approval", "name": REVIEW_NAME, "message": REVIEW_MESSAGE})
    steps.append({"id": DELIVER, "type": "notify", "name": DELIVER_NAME, "recipients": config.output.recipients,
                  "channels": list(config.output.channels), "message": DELIVER_MESSAGE})
    trigger: dict[str, Any] = {"type": "manual"}
    if isinstance(config.schedule, Timetable):
        trigger = {"type": "schedule", "cron": config.schedule.cron, "timezone": config.schedule.timezone}
    return {"trigger": trigger, "steps": steps}


def compile_agent(config: AgentConfig) -> WorkflowDef:
    """The definition, accepted by the workflow engine's own validator, or ``Invalid`` saying what it refused."""
    try:
        compiled = WorkflowDef.model_validate(definition(config))
    except ValidationError as exc:
        issues = [{"field": ".".join(str(p) for p in err["loc"]), "message": err["msg"]}
                  for err in exc.errors(include_url=False)]
        raise Invalid("This agent cannot be turned into steps the engine accepts.", code="agent_not_compilable",
                      details=issues) from exc
    unfinished = workflow_problems(compiled)
    if unfinished:
        raise Invalid("This agent cannot be turned into steps the engine accepts.", code="agent_not_compilable",
                      details=unfinished)
    return compiled
