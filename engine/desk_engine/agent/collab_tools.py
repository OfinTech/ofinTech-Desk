"""Agent tools that reach colleagues and start workflows (all require approval)."""

from __future__ import annotations

from typing import Any

from ..db import loads
from .tools import ToolContext, ToolOutput, registry, schema


def _has_workflows(ctx: ToolContext) -> bool:
    return ctx.engine.db.one("SELECT 1 FROM workflows WHERE workspace_id = ? AND enabled = 1 AND agent_id IS NULL "
                             "LIMIT 1", (ctx.ws_id,)) is not None


@registry.tool("list_workflows", "List the workspace's workflows (id, name, trigger).", schema({}),
               category="workflows", available=_has_workflows, offload=True)
async def _list(ctx: ToolContext, a: dict[str, Any]) -> ToolOutput:
    rows = ctx.engine.db.all("SELECT id, name, description, definition FROM workflows WHERE workspace_id = ? AND "
                             "enabled = 1 AND agent_id IS NULL ORDER BY name", (ctx.ws_id,))
    lines = [f"- {r['name']} (id {r['id']}, trigger {loads(r['definition'], {}).get('trigger', {}).get('type')}): "
             f"{r['description']}" for r in rows]
    return ToolOutput("\n".join(lines) or "No workflows.", [], rows)


@registry.tool("run_workflow", "Start one of the workspace's workflows now.",
               schema({"workflow_id": {"type": "string"}, "input": {"type": "string",
                                                                    "description": "text passed as {{trigger.text}}"}},
                      ["workflow_id"]),
               effect="write", category="workflows", available=_has_workflows,
               summarize=lambda a: f"Run workflow {a.get('workflow_id')}" + (f" with input: {a['input'][:200]}"
                                                                              if a.get("input") else ""))
async def _run(ctx: ToolContext, a: dict[str, Any]) -> ToolOutput:
    wf = ctx.engine.workflows.get(ctx.ws_id, a["workflow_id"])
    run_id = ctx.engine.workflows.start(ctx.workspace, wf, {"type": "agent", "text": a.get("input") or ""}, ctx.user_id)
    return ToolOutput(f"Started workflow '{wf['name']}' (run {run_id}).",
                      [{"type": "link", "kind": "workflow_run", "id": run_id, "workflow_id": wf["id"],
                        "label": wf["name"]}], {"run_id": run_id})


def members_of(engine: Any, ws_id: str) -> list[dict[str, Any]]:
    return engine.db.all("SELECT u.id, u.email, u.name FROM users u JOIN members m ON m.user_id = u.id "
                         "WHERE m.workspace_id = ?", (ws_id,))


def the_member(engine: Any, ws_id: str, needle: str) -> dict[str, Any] | None:
    """The one member a name or an e-mail address stands for, or nobody when none or several answer to it. Written
    once: it is how ``message_colleague`` finds who to write to, and how an approval of that message says who it
    would reach."""
    needle = str(needle).strip().lower()
    matches = [m for m in members_of(engine, ws_id) if needle in (m["email"].lower(), m["name"].lower())]
    return matches[0] if len(matches) == 1 else None


def _members(ctx: ToolContext) -> list[dict[str, Any]]:
    return members_of(ctx.engine, ctx.ws_id)


@registry.tool("message_colleague", "Send a short message to a workspace member through the app's inbox and, if they "
               "linked one, Telegram or WhatsApp.",
               schema({"member": {"type": "string", "description": "member e-mail or name"},
                       "message": {"type": "string"},
                       "channel": {"type": "string", "enum": ["in_app", "telegram", "whatsapp"], "default": "in_app"}},
                      ["member", "message"]),
               effect="write", category="collaboration",
               summarize=lambda a: f"Message {a.get('member')} via {a.get('channel', 'in_app')}: {a.get('message', '')[:500]}")
async def _message(ctx: ToolContext, a: dict[str, Any]) -> ToolOutput:
    member = the_member(ctx.engine, ctx.ws_id, a["member"])
    if member is None:
        return ToolOutput("Member not found (or ambiguous). Members: " + ", ".join(m["name"] for m in _members(ctx)))
    channel = a.get("channel") or "in_app"
    sender = ctx.engine.db.one("SELECT name FROM users WHERE id = ?", (ctx.user_id,))
    who = sender["name"] if sender else "a colleague"
    # a message an agent wrote says so: it acts as its owner, and its reader should know which of the two wrote
    agent = ctx.engine.studio.agent_of_conversation(ctx.ws_id, ctx.thread_id)
    text = f"From {agent['name']}, an agent of {who}: {a['message']}" if agent else f"From {who}: {a['message']}"
    if channel == "in_app":
        # the notice leads to the conversation the message came from only when its reader can open that one: a
        # private conversation is its creator's alone, and a link there would lead to "not found"
        thread = ctx.engine.db.one("SELECT visibility, created_by FROM threads WHERE id = ? AND workspace_id = ?",
                                   (ctx.thread_id, ctx.ws_id)) if ctx.thread_id else None
        opens = thread is not None and (thread["visibility"] == "workspace" or thread["created_by"] == member["id"])
        ctx.engine.notify(ctx.ws_id, member["id"], "message", text[:300], f"/chat/{ctx.thread_id}" if opens
                          else f"/agents/{agent['id']}" if agent else None)
        return ToolOutput(f"Sent to {member['name']} in the app.")
    n = await ctx.engine.channels.send_to_member(ctx.ws_id, member["id"], channel, text)
    if not n:
        return ToolOutput(f"{member['name']} has not linked {channel}. Sent nothing.")
    return ToolOutput(f"Sent to {member['name']} on {channel}.")
