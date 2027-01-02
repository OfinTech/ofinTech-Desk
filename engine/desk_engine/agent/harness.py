"""The agent loop: model call → tool calls → results → model call, until the model answers.

* Read tools run immediately. Write tools (and MCP tools whose policy is "ask") pause the run and
  create approval requests; the run resumes when every pending request is decided.
* Every event is published on the thread channel and stored as messages, so the conversation can be
  rebuilt for the next turn and shown to everyone in the workspace.
* After the final answer the figure check lists numbers that do not appear in any tool result or
  user message, so reviewers know what to verify.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import logging
import os
import random
import re
import time
from typing import TYPE_CHECKING, Any

from .. import token_budget
from ..db import dumps, loads, new_id, now
from ..metrics import model_label, tool_label
from ..errors import AppError, Conflict, NotFound
from ..llm.arguments import fit_arguments
from ..llm.base import ChatMessage, ImageInput, ToolCall, Usage
from ..llm.registry import build_model, fallback_choice, resolve_choice
from ..skills.loader import enabled_index, get_enabled_skill
from .context import available_groups, choose_tools, compact, select_groups
from .prompts import system_parts, workspace_context
from .tools import Tool, ToolContext, ToolOutput

if TYPE_CHECKING:
    from ..app import Engine

log = logging.getLogger("desk.agent")

MAX_STEPS = 16
HISTORY_MESSAGES = 60
EARLIER_USER_MESSAGES = 20      # user messages older than the window, carried as one note: the first few (where a
EARLIER_USER_FIRST = 5          # conversation's standing facts are usually given) and the most recent
EARLIER_USER_CHARS = 300        # of each
EARLIER_NOTE_CHARS = 3000       # of the user part of the note in all
EARLIER_ANSWERS_FIRST, EARLIER_ANSWERS_LAST = 2, 4   # the assistant's own earlier answers, shortened
EARLIER_ANSWER_CHARS = 240
HISTORY_TOKENS = 30_000         # the history's share of a request, in tokens (DESK_LLM_HISTORY_TOKENS)
CHARS_PER_TOKEN = 4             # a deliberately rough estimate; it errs towards sending less
CHAR_BUCKETS = (5_000, 10_000, 20_000, 40_000, 80_000, 120_000, 160_000, 240_000, 400_000)
RATIO_BUCKETS = (0.1, 0.25, 0.5, 0.75, 0.9, 1.0, 1.25)
REPEAT_LIMIT = 2                # identical read-tool calls served from the run's own earlier result after this many
# Serving a repeated call from its earlier result bounds the load, not the loop: on 24 Nov 2026 a model asked the
# calculator for the same figure fifteen times in one turn, was told fifteen times that the result had not changed,
# and the turn ended at the step limit with no answer. After REPEAT_STOP such calls the next model call carries no
# tools and the instruction below, so the turn ends in an answer or in a plain statement of what is missing.
REPEAT_STOP = 2
ANSWER_NOW = ("\n\nYou have asked for the same result several times in this turn and it does not change. This step "
              "has no tools: answer now, in the language of the user's latest message, from the results above. If they "
              "do not answer the question, say exactly what is missing. Do not guess and do not compute anything "
              "yourself.")

# Model calls that failed for a reason that may pass are tried again, a bounded number of times, and only while
# nothing of the answer has been shown yet (a partial answer is never replayed). Tools are never retried here.
TRANSIENT_MODEL_ERRORS = {"llm_rate_limited", "llm_unavailable", "llm_timeout", "llm_network", "llm_incomplete",
                          "llm_malformed"}
# When those retries are used up on one of these, the provider is out or overloaded, and a run moves to the
# workspace's second model, if one is named, provided nothing of the answer was shown. An error about the request
# itself (a bad key, a refused prompt, a model that does not exist) never moves to another provider.
FALLBACK_MODEL_ERRORS = {"llm_rate_limited", "llm_unavailable", "llm_timeout", "llm_network"}

# what the switch notice says of the first model, by the error it ended with
SWITCH_REASONS = {"llm_rate_limited": "is rate-limited", "llm_unavailable": "is unavailable",
                  "llm_timeout": "did not answer in time", "llm_network": "could not be reached"}

VISION_POLICY_NOTE = (
    "[Note: Sending document images to cloud models is off by default for this workspace "
    "(Settings -> Data boundaries). Rely on any extracted/OCR text above; if no text layer was "
    "extracted, explain that cloud vision is disabled for this workspace or use a local model / "
    "Tesseract OCR.]"
)


def portable_ids(messages: list[ChatMessage]) -> list[ChatMessage]:
    """The messages with each tool call's id in a form every provider accepts: nine letters and digits (Mistral takes
    no other; Anthropic takes letters, digits, _ and -). A run that moved to the second model sends that model the
    first one's calls, with ids in the first provider's form, and the next turn on the first sends it the second's.
    The same id gives the same new one, so a call and its result still match; what is stored keeps the ids the
    providers gave."""
    def short(call_id: str | None) -> str | None:
        return None if call_id is None else hashlib.sha256(call_id.encode()).hexdigest()[:9]
    return [dataclasses.replace(m, tool_calls=[dataclasses.replace(c, id=short(c.id)) for c in m.tool_calls],
                                tool_call_id=short(m.tool_call_id)) if m.tool_calls or m.tool_call_id else m
            for m in messages]


def _count_by_model(state: dict[str, Any], provider_id: str, model: str, used: Usage) -> None:
    """Adds a call's tokens to the run's count by model, kept in its state beside the run's total: a run that moved to
    the second model is priced at each model's rate (desk_engine.studio.trial.priced_parts)."""
    rows = state.setdefault("usage_by_model", [])
    row = next((r for r in rows if r.get("provider_id") == provider_id and r.get("model") == model), None)
    if row is None:
        row = {"provider_id": provider_id, "model": model, **dict.fromkeys(used.__dict__, 0)}
        rows.append(row)
    for k, v in used.__dict__.items():
        row[k] = int(row.get(k) or 0) + int(v or 0)


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def model_retries() -> int:
    return max(0, min(5, int(_env_float("DESK_LLM_RETRIES", 2))))


def retry_delay(attempt: int, retry_after: float | None) -> float:
    """Exponential backoff with full jitter, or the provider's Retry-After, never above the cap."""
    cap = _env_float("DESK_LLM_RETRY_MAX_WAIT_S", 20.0)
    if retry_after is not None:
        return min(retry_after, cap)
    base = _env_float("DESK_LLM_RETRY_BASE_S", 1.0)
    return min(cap, random.uniform(0, base * (2 ** attempt)))  # noqa: S311 -- backoff jitter, not a secret


# How a run ended; stored in the run's state as ``outcome`` (the status column keeps its existing values)
OUTCOME_FOR_CODE = {"llm_timeout": "timed_out", "too_many_steps": "failed", "answer_incomplete": "incomplete",
                    "answer_empty": "failed", "repeated_calls": "failed", "tool_call_unusable": "failed",
                    "agent_stopped": "stopped"}


# --- figure check -----------------------------------------------------------------------------
# The answer check lives in figures.py (provenance-aware: tool, derived, memory, user, unsupported). The number
# reader below is kept unchanged for the workbook and report evidence in desk_engine/files.

_NUM_RE = re.compile(r"(?<![\w.])[-−(]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*(?:%|k|m|bn|million|billion)?(?![\w])",
                     re.I)


def _numbers(text: str) -> list[tuple[str, float]]:
    out = []
    for m in _NUM_RE.finditer(text):
        raw = m.group(0).strip()
        s = raw.lower().replace("−", "-").replace("(", "-").replace(",", "")
        mult = 1.0
        for suffix, factor in (("billion", 1e9), ("million", 1e6), ("bn", 1e9), ("%", 0.01), ("k", 1e3), ("m", 1e6)):
            if s.endswith(suffix):
                s = s[: -len(suffix)].strip()
                mult = factor
                break
        try:
            out.append((raw, float(s) * mult))
        except ValueError:
            continue
    return out


def unverified_figures(answer: str, evidence: list[str]) -> list[str]:
    """Figures in ``answer`` that match nothing in ``evidence`` (all of it treated as tool output). Kept for callers
    that have one undivided evidence list; the agent loop uses ``figures.report`` with the sources kept apart."""
    from .figures import report
    return report(answer, evidence, [], [])["unverified_figures"]


# --- conversation <-> storage -----------------------------------------------------------------


def history_budget_chars() -> int:
    """Characters of conversation history one request may carry. A fixed message window alone does not bound size:
    60 messages of 20,000 characters exceed most models' context (audit AI-11)."""
    tokens = int(_env_float("DESK_LLM_HISTORY_TOKENS", HISTORY_TOKENS))
    return max(4_000, tokens) * CHARS_PER_TOKEN


def _row_chars(r: dict[str, Any]) -> int:
    n = len(r["content"] or "")
    if r["role"] == "tool":
        from .context import MAX_TOOL_CHARS
        return min(n, MAX_TOOL_CHARS + 100)       # compact() never sends more than this of one result
    if r["role"] == "assistant":
        n += sum(len(dumps(c.get("arguments") or {})) for c in loads(r["payload"], {}).get("tool_calls", []))
    return n


def _ends(rows: list[dict[str, Any]], first: int, last: int) -> list[dict[str, Any]]:
    return rows if len(rows) <= first + last else rows[:first] + rows[-last:]


def _earlier_note(engine: Engine, thread_id: str, before: float) -> str | None:
    """What fell out of the request, in one user-role note: the user's own messages (their facts and constraints) and
    a shortened trace of the assistant's earlier answers, labelled as not re-checked. Tool results are not carried:
    the model calls the tool again when it needs a figure (and only then is the figure verified)."""
    q = ("SELECT content, payload FROM messages WHERE thread_id = ? AND role = ? AND created_at < ? "
         "ORDER BY created_at {} LIMIT ?")
    first = engine.db.all(q.format("ASC"), (thread_id, "user", before, EARLIER_USER_FIRST))
    recent = engine.db.all(q.format("DESC"), (thread_id, "user", before, EARLIER_USER_MESSAGES - EARLIER_USER_FIRST))
    seen, users = set(), []
    for r in first + list(reversed(recent)):
        key = id(r) if r["content"] is None else (r["content"], r["payload"])
        if key not in seen:
            seen.add(key)
            users.append(" ".join((r["content"] or "").split())[:EARLIER_USER_CHARS])
    while users and sum(len(u) for u in users) > EARLIER_NOTE_CHARS:
        users.pop(min(EARLIER_USER_FIRST, len(users) - 1))      # keep the first ones, drop the oldest of the recent
    replies = [r for r in engine.db.all(q.format("ASC"), (thread_id, "assistant", before, 200))
               if (r["content"] or "").strip() and not loads(r["payload"], {}).get("tool_calls")]
    answers = [" ".join(r["content"].split())[:EARLIER_ANSWER_CHARS]
               for r in _ends(replies, EARLIER_ANSWERS_FIRST, EARLIER_ANSWERS_LAST)]
    if not users and not answers:
        return None
    parts = ["[Earlier in this conversation, no longer sent in full. Oldest first.]"]
    if users:
        parts.append("The user's own messages (what the user said, not new requests):\n"
                     + "\n".join(f"- {u}" for u in users))
    if answers:
        parts.append("The assistant's earlier answers, shortened and not re-checked against the books (call the "
                     "tools again before relying on any figure in them):\n" + "\n".join(f"- {a}" for a in answers))
    return "\n".join(parts)


def history(engine: Engine, thread_id: str) -> list[ChatMessage]:
    rows = engine.db.all(
        "SELECT * FROM (SELECT * FROM messages WHERE thread_id = ? AND role IN ('user','assistant','tool') "
        "ORDER BY created_at DESC LIMIT ?) ORDER BY created_at", (thread_id, HISTORY_MESSAGES))
    windowed = len(rows) >= HISTORY_MESSAGES
    # the size budget: newest first; the current turn (from the latest user message on) is always kept whole
    users = [i for i, r in enumerate(rows) if r["role"] == "user"]
    floor = users[-1] if users else 0
    budget, used, cut = history_budget_chars(), 0, 0
    for i in range(len(rows) - 1, -1, -1):
        used += _row_chars(rows[i])
        if used > budget and i < floor:
            cut = i + 1
            break
    dropped = windowed or cut > 0
    rows = rows[cut:]
    msgs: list[ChatMessage] = []
    for r in rows:
        payload = loads(r["payload"], {})
        if r["role"] == "user":
            msgs.append(ChatMessage("user", r["content"]))
        elif r["role"] == "assistant":
            calls = [ToolCall(c["id"], c["name"], c.get("arguments") or {}) for c in payload.get("tool_calls", [])]
            msgs.append(ChatMessage("assistant", r["content"], calls))
        else:
            msgs.append(ChatMessage("tool", r["content"], tool_call_id=payload.get("tool_call_id"),
                                    name=payload.get("name")))
    # drop leading tool results whose assistant call fell outside the window
    while msgs and msgs[0].role == "tool":
        msgs.pop(0)
    if dropped and rows:
        note = _earlier_note(engine, thread_id, rows[0]["created_at"])
        if note:
            msgs.insert(0, ChatMessage("user", note))
    # every tool call must have a result (the model APIs require it)
    answered = {m.tool_call_id for m in msgs if m.role == "tool"}
    fixed: list[ChatMessage] = []
    for m in msgs:
        fixed.append(m)
        if m.role == "assistant":
            for c in m.tool_calls:
                if c.id not in answered:
                    fixed.append(ChatMessage("tool", "No result (the call was interrupted).", tool_call_id=c.id,
                                             name=c.name))
    return fixed


ATTACHED_MARK = "\n\n[Attached files]\n"


def attachment_note(docs: list[dict[str, Any]]) -> str:
    """The lines the model reads about files attached to a message (the app shows them as chips instead)."""
    lines = []
    has_visual = False
    for d in docs:
        mime = str(d.get("mime") or "")
        is_visual = d["status"] == "indexed" and (
            mime.startswith("image/") or (mime == "application/pdf" and not d.get("chunks"))
        )
        if is_visual:
            has_visual = True
        if d["status"] == "indexed":
            kind = "image, " if mime.startswith("image/") else ("scanned PDF, " if is_visual else "")
            what = kind + (f"{d['pages']} pages, " if d.get("pages") else "") + "readable"
        elif d["status"] == "processing":
            what = "still being processed"
        else:
            what = f"could not be read: {d.get('error') or 'unknown error'}"
        lines.append(f"- “{d['name']}” (document id {d['id']}; {what})")
    editable = any(str(d["name"]).lower().endswith((".xlsx", ".docx")) for d in docs)
    return (ATTACHED_MARK + "\n".join(lines) + "\nUse read_document for a whole file, or search_documents with "
            "document_ids to find passages; cite them as usual."
            + ("\nCall read_document to inspect attached images or scanned PDFs visually." if has_visual else "")
            + ("\nTo fill in or change an attached .xlsx/.docx itself, call open_file_for_editing, then inspect_file "
               "and edit_file." if editable else ""))


class Agent:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.tasks: dict[str, asyncio.Task[None]] = {}

    # -- public API ----------------------------------------------------------------------------
    def thread_busy(self, thread_id: str) -> bool:
        task = self.tasks.get(thread_id)
        if task and not task.done():
            return True
        return self.engine.db.one(
            "SELECT 1 FROM agent_runs WHERE thread_id = ? AND status IN ('running','waiting_approval')", (thread_id,)
        ) is not None

    def start_turn(self, workspace: dict[str, Any], user_id: str, thread_id: str, text: str, *,
                   parent: dict[str, Any] | None = None, source: str = "chat",
                   attachments: list[dict[str, Any]] | None = None,
                   state_extra: dict[str, Any] | None = None) -> str:
        """``state_extra`` adds keys to the run's persisted state (``tool_scope``, ``extra_instructions``); it never
        overrides ``step``, ``parent`` or ``source``."""
        if self.thread_busy(thread_id):
            raise Conflict("The assistant is still working on this conversation or waiting for an approval.",
                           code="thread_busy")
        if (parent or {}).get("type") != "workflow_run":      # a turn inside a workflow's run is part of that run
            token_budget.check(self.engine, workspace)
        ts = now()
        msg_id = new_id("m_")
        run_id = new_id("run_")
        with self.engine.db.tx() as c:
            c.execute("INSERT INTO messages (id, thread_id, role, author_id, content, payload, created_at) "
                      "VALUES (?,?,?,?,?,?,?)", (msg_id, thread_id, "user", user_id, text,
                                                 dumps({"source": source, **({"attachments": attachments}
                                                                             if attachments else {})}), ts))
            c.execute("INSERT INTO agent_runs (id, workspace_id, thread_id, user_id, status, state, created_at, "
                      "updated_at) VALUES (?,?,?,?,?,?,?,?)",
                      (run_id, workspace["id"], thread_id, user_id, "running",
                       dumps({**(state_extra or {}), "step": 0, "parent": parent, "source": source}), ts, ts))
            c.execute("UPDATE threads SET updated_at = ? WHERE id = ?", (ts, thread_id))
        self.engine.events.start_run(thread_id)
        self.engine.events.publish(thread_id, {"type": "message", "message": self._message_out(msg_id)})
        self._spawn(thread_id, run_id)
        return run_id

    def _spawn(self, thread_id: str, run_id: str) -> None:
        task = asyncio.get_running_loop().create_task(self._run_safely(run_id))
        self.tasks[thread_id] = task

        def release(done: asyncio.Task[None], tid: str = thread_id) -> None:
            # a finished run's task is dropped, so the registry holds running conversations only
            if self.tasks.get(tid) is done:
                del self.tasks[tid]
        task.add_done_callback(release)

    async def wait(self, thread_id: str) -> None:
        task = self.tasks.get(thread_id)
        if task:
            await task

    async def decide(self, workspace: dict[str, Any], approval_id: str, user_id: str, role: str,
                     approve: bool, note: str | None = None, *, changes: bool = False) -> dict[str, Any]:
        """A person decides (see ``desk_engine.approvals``); a run waiting on it resumes once nothing is pending.
        ``changes`` is a rejection that asks for the thing to be done again differently, in the words of ``note``."""
        appr = self.engine.approvals.decide(workspace, approval_id, user_id, role, approve, note, changes=changes)
        if appr["source"] == "agent":
            run = self.engine.db.one("SELECT * FROM agent_runs WHERE id = ?", (appr["source_id"],))
            if run:
                pending = self.engine.db.scalar(
                    "SELECT COUNT(*) FROM approvals WHERE source = 'agent' AND source_id = ? AND status = 'pending'",
                    (run["id"],))
                self.engine.events.publish(run["thread_id"], {"type": "approval", "approval": self.approval_out(approval_id)})
                if pending == 0 and run["status"] == "waiting_approval":
                    self.engine.db.execute("UPDATE agent_runs SET status = 'running', updated_at = ? WHERE id = ?",
                                           (now(), run["id"]))
                    self.engine.events.start_run(run["thread_id"])
                    self._spawn(run["thread_id"], run["id"])
        elif appr["source"] == "workflow":
            await self.engine.workflows.on_approval(appr, approve, changes=(note if changes and not approve else None),
                                                    by=user_id)
        return self.approval_out(approval_id)

    def approval_out(self, approval_id: str) -> dict[str, Any]:
        return self.engine.approvals.out(approval_id)

    def _message_out(self, msg_id: str) -> dict[str, Any]:
        m = self.engine.db.one("SELECT * FROM messages WHERE id = ?", (msg_id,))
        assert m is not None
        m["payload"] = loads(m["payload"], {})
        return m

    # -- the loop ------------------------------------------------------------------------------
    async def _run_safely(self, run_id: str) -> None:
        run = self.engine.db.one("SELECT * FROM agent_runs WHERE id = ?", (run_id,))
        if run is None:
            return
        thread_id = run["thread_id"]
        started = time.perf_counter()
        self.engine.metrics.inc("desk_agent_runs_started_total")
        try:
            await self._run(run)
        except AppError as exc:
            self._fail(run, exc.message, code=exc.code)
        except asyncio.CancelledError:
            self._set_outcome(run_id, "cancelled")
            raise
        except Exception as exc:  # pragma: no cover - logged
            log.exception("agent run %s failed", run_id)
            self._fail(run, f"Unexpected error: {type(exc).__name__}", code="internal")
        finally:
            out = self.run_out(run_id)
            self.engine.metrics.observe("desk_agent_run_seconds", time.perf_counter() - started,
                                        outcome=str(out.get("outcome") or out.get("status")))
            self.engine.events.publish(thread_id, {"type": "run", "run": out})
            self.engine.events.end_run(thread_id)
            final = self.engine.db.one("SELECT * FROM agent_runs WHERE id = ?", (run_id,))
            if final:
                await self.engine.on_agent_run_update(final)

    def run_out(self, run_id: str) -> dict[str, Any]:
        r = self.engine.db.one("SELECT id, thread_id, status, error, usage, created_at, updated_at, state "
                               "FROM agent_runs WHERE id = ?", (run_id,))
        assert r is not None
        r["usage"] = loads(r["usage"], {})
        state = loads(r.pop("state"), {})
        r["final_text"] = state.get("final_text")
        r["outcome"] = state.get("outcome") or {"done": "completed", "error": "failed"}.get(r["status"])
        r["error_code"] = state.get("error_code")
        return r

    def _set_outcome(self, run_id: str, outcome: str, code: str | None = None) -> None:
        row = self.engine.db.one("SELECT state FROM agent_runs WHERE id = ?", (run_id,))
        if row is None:
            return
        state = loads(row["state"], {})
        state["outcome"] = outcome
        self.engine.metrics.inc("desk_agent_runs_total", outcome=outcome)
        if code:
            state["error_code"] = code
        self.engine.db.execute("UPDATE agent_runs SET state = ? WHERE id = ?", (dumps(state), run_id))

    def _fail(self, run: dict[str, Any], message: str, code: str | None = None) -> None:
        ts = now()
        msg_id = new_id("m_")
        outcome = OUTCOME_FOR_CODE.get(code or "", "failed")
        self.engine.metrics.inc("desk_agent_run_errors_total", code=str(code or "error")[:40])
        with self.engine.db.tx() as c:
            c.execute("UPDATE agent_runs SET status = 'error', error = ?, updated_at = ? WHERE id = ?",
                      (message, ts, run["id"]))
            c.execute("INSERT INTO messages (id, thread_id, role, content, payload, created_at) VALUES (?,?,?,?,?,?)",
                      (msg_id, run["thread_id"], "event", message,
                       dumps({"kind": "error", "run_id": run["id"], "code": code, "outcome": outcome}), ts))
        self._set_outcome(run["id"], outcome, code)
        self.engine.events.publish(run["thread_id"], {"type": "message", "message": self._message_out(msg_id)})

    async def _run(self, run: dict[str, Any]) -> None:
        engine = self.engine
        thread = engine.db.one("SELECT * FROM threads WHERE id = ?", (run["thread_id"],))
        workspace = engine.db.one("SELECT * FROM workspaces WHERE id = ?", (run["workspace_id"],))
        if thread is None or workspace is None:
            raise NotFound("Conversation not found.")
        state = loads(run["state"], {})
        ctx = ToolContext(engine, workspace, run["user_id"], thread["id"], run["id"], state.get("source") or "chat")
        agent_scope = trial = None
        if "agent_scope" in state:
            # a turn of a Studio agent may call only the abilities of its version (desk_engine.studio.scope). The
            # list is part of the persisted run state, like the scope below; what was switched off since it was
            # stored is taken out, and a list that cannot be read allows nothing
            from ..studio.scope import TEST, AgentScope
            agent_scope = engine.studio.narrowed(workspace["id"], AgentScope.from_state(state["agent_scope"]))
            self._agent_may_go_on(workspace["id"], agent_scope)       # before an approved call is carried out
            if agent_scope.mode == TEST:
                trial = engine.studio.trial_of(workspace, state, agent_scope)
        if trial is not None:
            # A test is handed nothing of the registry's. Each of its abilities reads a copy or stands in for
            # itself (desk_engine.studio.trial), so there is no tool here that could send, create or change, and
            # no outside server is asked what it offers.
            tools = await engine.read(trial.tools, ctx)
        else:
            tools = await engine.tools.for_context(ctx)
            if state.get("tool_scope"):
                # a run started through the embedded gateway is limited to the read-only tool set of its agent;
                # the scope is part of the persisted run state, so it holds across approval pauses and restarts too
                from ..embedded.scope import ToolScope
                tools = ToolScope.from_state(state["tool_scope"]).apply(tools)
            if agent_scope is not None:
                tools = agent_scope.apply(tools)
        usage = Usage(**loads(run["usage"], {})) if run["usage"] and run["usage"] != "{}" else Usage()

        # 1. finish pending tool calls decided by approvers
        await self._resolve_pending(ctx, run, state, tools)

        model = None
        own = thread["provider_id"] or thread["model"]
        switched = state.get("model_switch")
        if switched and own:
            # a model was chosen for the conversation while the run waited (for an approval, say): it goes first, as
            # the second model stands in for the workspace's default only
            state.pop("model_switch")
            switched = None
        if switched:
            # the run moved to the workspace's second model earlier (see _switch_model) and stays on it, also after
            # an approval pause or a restart. If that model can no longer be used (its provider was deleted, the
            # workspace was sealed), the run goes back to its own model: an approved action has run by now, and the
            # run still owes an answer about it
            try:
                model = build_model(engine, workspace["id"], switched["provider_id"], switched["model"])
                provider_id, model_name, fallback = switched["provider_id"], switched["model"], None
            except AppError as refused:
                log.warning("second model no longer usable on resume (%s), back to the run's own model", refused.code)
                state.pop("model_switch")
        if model is None:
            provider_id, model_name = resolve_choice(engine, workspace, thread["provider_id"], thread["model"])
            # a conversation given its own model keeps it: the second model stands in for the workspace's default
            # only, because a model chosen for a conversation may have been chosen to keep its content where it is
            fallback = None if own else fallback_choice(workspace, provider_id, model_name)
            model = build_model(engine, workspace["id"], provider_id, model_name)
        # the prompt's context (skills, connections, datasets, memories) is a dozen reads: built in a worker thread
        system, dynamic, context, datasets, memories = await engine.read(
            self._prompt_context, run, thread, workspace, state, trial)

        step = int(state.get("step", 0))
        seen: dict[tuple[str, str], int] = {}          # identical read calls in this run segment
        last_output: dict[tuple[str, str], ToolOutput] = {}
        misfits: dict[str, int] = {}                   # wrong calls of a tool since its last good one, by reply
        turn_images: dict[str, list[ImageInput]] = {}
        vision_allowed = bool(getattr(model, "allow_images", True))
        vision_blocked_by_policy = not vision_allowed
        vision_fallback_note: str | None = None
        again: str | None = None                       # the message of a step that is asked again
        reused = ignored = 0                           # repeated calls served from an earlier result; calls made
        while step < MAX_STEPS:                        # in a step that offered no tools
            step += 1
            past = await engine.read(history, engine, thread["id"])
            groups = select_groups(past, tools, has_datasets=bool(datasets), extra=state.get("extra_instructions") or "")
            if agent_scope is not None:
                # an agent's list is short and it is the whole of what it may call: it is offered in full at every
                # step, and the agent is asked about again before each one
                self._agent_may_go_on(workspace["id"], agent_scope)
                groups = {t.category for t in tools.values()}
            chosen = choose_tools(tools, groups)
            answer_now = reused >= REPEAT_STOP
            specs = [] if answer_now else [t.spec() for t in chosen]
            more = {} if answer_now else available_groups(tools, groups)
            note = ("\n\nMore tool groups can be loaded with more_tools: " + ", ".join(more) + ".") if more else ""
            if answer_now:
                note += ANSWER_NOW
            messages = [ChatMessage("system", system), ChatMessage("system", dynamic + note),
                        *([ChatMessage("user", context)] if context else []), *compact(past)]
            if vision_fallback_note:
                messages.append(ChatMessage("user", vision_fallback_note))
            elif turn_images and vision_allowed:
                flat_imgs = [img for imgs in turn_images.values() for img in imgs][:6]
                if flat_imgs:
                    messages.append(ChatMessage(
                        "user",
                        "[Document image(s) from read_document above. Inspect every figure, date, tax rate, and "
                        "line item directly from the image(s).]",
                        images=flat_imgs,
                    ))
            # a step asked again (another model, no images) keeps its message: its start was already published
            msg_id, again = again or new_id("m_"), None
            try:
                sent = portable_ids(messages) if self._calls_of_another(thread["id"], provider_id, model_name) \
                    else messages
                result, timing = await self._call_model(model, sent, specs, thread["id"], msg_id, model_name)
            except AppError as exc:
                if exc.code == "vision_unsupported" and turn_images and vision_allowed:
                    # the images are kept: a second model may still read them
                    vision_allowed = False
                    vision_fallback_note = (
                        "[Note: The selected model does not support image input. Rely on any extracted/OCR text "
                        "above; if no text layer was extracted, explain that a vision-capable model or Tesseract OCR "
                        "is needed to read this image/scan.]"
                    )
                    step -= 1
                    again = msg_id
                    continue
                if fallback and exc.code in FALLBACK_MODEL_ERRORS and not getattr(exc, "answer_shown", True):
                    second = self._switch_model(run, state, workspace, (provider_id, model_name), fallback, exc)
                    if second is None:
                        raise
                    model, (provider_id, model_name), fallback = second, fallback, None
                    # what may be sent is the second model's to decide (Settings -> Data boundaries), either way: it
                    # may not be sent images the first could be, or be sent those the first could not take
                    vision_allowed = bool(getattr(model, "allow_images", True))
                    vision_blocked_by_policy = not vision_allowed
                    vision_fallback_note = VISION_POLICY_NOTE if turn_images and not vision_allowed else None
                    step -= 1
                    again = msg_id
                    continue
                raise
            usage.add(result.usage)
            _count_by_model(state, provider_id, model_name, result.usage)
            engine.record_usage(workspace["id"], provider_id, model_name, result.usage, "chat")
            self._observe_call(messages, past, result)
            self._repair_calls(result.tool_calls, tools, model_name)      # before anything stores or runs them
            payload: dict[str, Any] = {"run_id": run["id"], "model": model_name, "provider_id": provider_id,
                                       "tool_calls": [{"id": c.id, "name": c.name, "arguments": c.arguments}
                                                      for c in result.tool_calls],
                                       "timing": timing, "finish": result.finish_reason}
            if state.get("model_switch"):
                payload["switched_from"] = state["model_switch"]["from_model"]
            if not result.tool_calls and not result.text.strip():
                raise AppError("The model returned an empty answer. Nothing was stored as an answer; try again.",
                               code="answer_empty")
            if not result.tool_calls and result.finish_reason in ("length", "content_filter"):
                # the text is kept for reference, marked incomplete, and the run does not end as a finished answer
                payload.update(incomplete=True)
                engine.db.insert("messages", {"id": msg_id, "thread_id": thread["id"], "role": "assistant",
                                              "author_id": None, "content": result.text, "payload": dumps(payload),
                                              "created_at": now()})
                engine.events.publish(thread["id"], {"type": "message", "message": self._message_out(msg_id)})
                why = ("was cut off by the model's output limit" if result.finish_reason == "length"
                       else "was stopped by the provider's content filter")
                raise AppError(f"The answer {why} before it was finished. It is kept above, marked incomplete; do not "
                               "rely on it. Ask for a shorter answer or split the question.", code="answer_incomplete")
            if not result.tool_calls:
                from .figures import ECHO_TOOLS, TEXT_TOOLS, is_calculator, report, without_echo
                # a calculator's result is evidence only when what went into it has a source: its calls are passed
                # with their arguments, apart from the other tools' results
                asked = {c.id: c for m in past if m.role == "assistant" for c in m.tool_calls}
                calc_at = [i for i, m in enumerate(past)
                           if m.role == "tool" and m.tool_call_id in asked and is_calculator(asked[m.tool_call_id].name)]
                calcs = [(asked[past[i].tool_call_id].arguments, past[i].content) for i in calc_at]
                this_turn = max((i for i, m in enumerate(past) if m.role == "user"), default=-1)
                # what a search of the workspace returned is not all something read: the lines of earlier
                # conversations are what somebody said, and the lines of memories are memories. What a document or an
                # e-mail says is kept apart from what the books say, and what an answer only repeats of the question
                # it was asked is left out
                from .knowledge_tools import what_a_search_read
                read, said, remembered, written = [], [], [], []
                for m in past:
                    if m.role != "tool" or (m.tool_call_id in asked and is_calculator(asked[m.tool_call_id].name)):
                        continue
                    call = asked.get(m.tool_call_id)
                    name = call.name if call else ""
                    if name in ECHO_TOOLS:
                        continue
                    content = without_echo(m.content, call.arguments, name) if call else m.content
                    if name == "search_workspace":
                        found, heard, kept, filed = what_a_search_read(content)
                        read.append(found)
                        said += heard
                        remembered += kept
                        written += filed
                    elif name in TEXT_TOOLS:
                        written.append(content)
                    else:
                        read.append(content)
                payload.update(report(result.text, read, [m.content for m in past if m.role == "user"],
                                      [m["content"] for m in memories] + remembered, calcs=calcs,
                                      calcs_since=sum(1 for i in calc_at if i < this_turn), said_texts=said,
                                      document_texts=written))
                # citations: [n] refers to the passages of this turn's searches, or of the latest earlier one
                from .citations import check as check_citations, passages
                searches = [i for i, m in enumerate(past) if m.role == "tool" and m.tool_call_id in asked
                            and asked[m.tool_call_id].name == "search_documents"]
                recent = [i for i in searches if i > this_turn] or searches[-1:]
                not_in_passage = {p["figure"] for p in payload["figure_provenance"]
                                  if p["source"] in ("derived", "user") or "via" in p}
                cites = check_citations(result.text, passages([past[i].content for i in recent]), exempt=not_in_passage)
                if cites:
                    payload["citation_issues"] = cites
                self._observe_figures(payload)
                if memories:
                    payload["memories"] = [{"id": m["id"], "content": m["content"], "scope": m["scope"]} for m in memories]
                    engine.memory.mark_used([m["id"] for m in memories])
            ts = now()
            engine.db.insert("messages", {"id": msg_id, "thread_id": thread["id"], "role": "assistant",
                                          "author_id": None, "content": result.text, "payload": dumps(payload),
                                          "created_at": ts})
            engine.events.publish(thread["id"], {"type": "message", "message": self._message_out(msg_id)})

            if not result.tool_calls:
                state.update(step=step, final_text=result.text, pending=[], outcome="completed")
                engine.metrics.inc("desk_agent_runs_total", outcome="completed")
                engine.db.execute("UPDATE agent_runs SET status = 'done', state = ?, usage = ?, updated_at = ? "
                                  "WHERE id = ?", (dumps(state), dumps(usage.__dict__), now(), run["id"]))
                engine.db.execute("UPDATE threads SET updated_at = ? WHERE id = ?", (now(), thread["id"]))
                return

            if answer_now:
                # a model that calls a tool it was not offered: every call still gets a result (the model APIs
                # require one), nothing runs, and a second such step ends the turn rather than spend the rest of
                # the step limit on it
                ignored += 1
                for call in result.tool_calls:
                    self._tool_message(ctx, call, ToolOutput(
                        "Not run: this step has no tools. Answer from the results above, or say what is missing."),
                        "error")
                engine.metrics.inc("desk_tool_refusals_total", reason="repeated_calls")
                if ignored >= 2:
                    raise AppError("The assistant kept asking for the same result instead of answering, so the turn "
                                   "was stopped. Nothing was stored as an answer; ask again, or ask a narrower "
                                   "question.", code="repeated_calls")
                state["step"] = step
                engine.db.execute("UPDATE agent_runs SET state = ?, usage = ?, updated_at = ? WHERE id = ?",
                                  (dumps(state), dumps(usage.__dict__), now(), run["id"]))
                continue

            if agent_scope is not None:
                # The model may have taken a minute to answer. An agent that was paused meanwhile, or whose owner
                # can no longer act, calls nothing of what it has just asked for.
                self._agent_may_go_on(workspace["id"], agent_scope)
            self._check_calls(ctx, result.tool_calls, tools, misfits, model_name)
            pending: list[dict[str, Any]] = []
            for call in result.tool_calls:
                tool = tools.get(call.name)
                if tool is not None and not tool.needs_approval():
                    key = (call.name, dumps(call.arguments))
                    seen[key] = seen.get(key, 0) + 1
                    if seen[key] > REPEAT_LIMIT and key in last_output:
                        # the same read with the same arguments again in this run: answered from its own result,
                        # without running the tool again (bounded loops, no extra load); a write is never cached
                        prev = last_output[key]
                        self._tool_message(ctx, call, ToolOutput(
                            f"Same call with the same arguments as before in this turn (call {seen[key]}); the result is "
                            "unchanged and repeated below. Use it, or answer, instead of calling it again.\n\n" + prev.text,
                            prev.blocks, prev.data), "ok", ms=0.0)
                        engine.metrics.inc("desk_tool_calls_total", status="reused",
                                           tool=tool_label(tool.name, tool.category))
                        reused += 1
                        continue
                if tool is None:
                    engine.metrics.inc("desk_tool_refusals_total", reason="unknown_or_not_offered")
                    engine.audit(ctx.ws_id, ctx.user_id, "tool.denied", call.name[:120],
                                 {"reason": "unknown_or_not_offered"} | ({"source": ctx.source} if trial is not None else {}),
                                 resource_type="tool", decision="denied", result="refused", request_id=ctx.run_id)
                    self._tool_message(ctx, call, ToolOutput(f"Unknown tool '{call.name}'."), "error")
                    continue
                if tool.needs_approval():
                    approval_id = self._request_approval(ctx, tool, call, agent_scope, state.get("parent"))
                    pending.append({"call": {"id": call.id, "name": call.name, "arguments": call.arguments},
                                    "approval_id": approval_id})
                    continue
                out = await self._execute(ctx, tool, call)
                if not tool.needs_approval():
                    last_output[(call.name, dumps(call.arguments))] = out
                if out.images:
                    # kept also when this model may not see them: a second model may (see _switch_model)
                    img_key = str(call.arguments.get("document_id") or call.id)
                    turn_images[img_key] = out.images
                    if not vision_allowed and vision_blocked_by_policy and vision_fallback_note is None:
                        vision_fallback_note = VISION_POLICY_NOTE
            if pending:
                state.update(step=step, pending=pending)
                engine.db.execute("UPDATE agent_runs SET status = 'waiting_approval', state = ?, usage = ?, "
                                  "updated_at = ? WHERE id = ?", (dumps(state), dumps(usage.__dict__), now(), run["id"]))
                return
            state["step"] = step
            engine.db.execute("UPDATE agent_runs SET state = ?, usage = ?, updated_at = ? WHERE id = ?",
                              (dumps(state), dumps(usage.__dict__), now(), run["id"]))

        raise AppError(f"Stopped after {MAX_STEPS} steps without a final answer. Try a narrower request.",
                       code="too_many_steps")

    def _calls_of_another(self, thread_id: str, provider_id: str, model: str) -> bool:
        """Whether the conversation holds tool calls another model made: after a run moved to the second model, on
        the next turn back on the first, or when its model was changed. The model counts as well as the provider, as
        one provider entry (a gateway) may offer several companies' models. Their ids are then sent in a form every
        provider takes (see portable_ids)."""
        return self.engine.db.one(
            "SELECT 1 FROM messages WHERE thread_id = ? AND role = 'assistant' "
            "AND (json_extract(payload, '$.provider_id') != ? OR json_extract(payload, '$.model') != ?) "
            "AND json_array_length(payload, '$.tool_calls') > 0 LIMIT 1", (thread_id, provider_id, model)) is not None

    def _switch_model(self, run: dict[str, Any], state: dict[str, Any], workspace: dict[str, Any],
                      first: tuple[str, str], second: tuple[str, str], exc: AppError) -> Any:
        """Moves the run to the workspace's second model after the first failed with ``exc``. The second is built the
        same way as the first, so the workspace's data boundary applies to it unchanged; when it may not be used
        (a sealed workspace and a cloud model, no key), None, and the first model's error stands. The switch is kept
        in the run's state and told in the conversation, and the answer names the model that wrote it."""
        engine = self.engine
        try:
            model = build_model(engine, workspace["id"], *second)
        except AppError as refused:
            log.warning("second model not used after %s: %s", exc.code, refused.code)
            engine.metrics.inc("desk_llm_fallbacks_total", outcome=refused.code or "refused")
            return None
        engine.metrics.inc("desk_llm_fallbacks_total", outcome="switched")
        log.warning("model %s failed (%s), the run goes on with %s", model_label(first[1]), exc.code,
                    model_label(second[1]))

        switch = {"provider_id": second[0], "model": second[1], "from_provider_id": first[0], "from_model": first[1],
                  "code": exc.code}
        state["model_switch"] = switch
        engine.db.execute("UPDATE agent_runs SET state = ?, updated_at = ? WHERE id = ?",
                          (dumps(state), now(), run["id"]))
        msg_id = new_id("m_")
        # the notice is passed on as it is, also to the users of an embedded chat: it names no provider and quotes
        # nothing of its error; which models they were is in the payload
        text = f"The model {SWITCH_REASONS.get(exc.code or '', 'could not answer')}, so this run goes on with the " \
               "workspace's second model."
        engine.db.insert("messages", {"id": msg_id, "thread_id": run["thread_id"], "role": "event", "author_id": None,
                                      "content": text, "payload": dumps({"kind": "model_switch", "run_id": run["id"],
                                                                         **switch}),
                                      "created_at": now()})
        engine.events.publish(run["thread_id"], {"type": "message", "message": self._message_out(msg_id)})
        return model

    def _repair_calls(self, calls: list[ToolCall], tools: dict[str, Tool], model_name: str) -> None:
        """Puts the form of the arguments right where the tool's schema leaves no doubt. What is stored, shown to an
        approver and run is the repaired call."""
        for call in calls:
            if call.name in tools:
                call.arguments, fitted = fit_arguments(tools[call.name].parameters, call.arguments)
                call.repaired = call.repaired or fitted
            if call.repaired:
                self.engine.metrics.inc("desk_tool_call_form_total", model=model_label(model_name), result="repaired")

    def _check_calls(self, ctx: ToolContext, calls: list[ToolCall], tools: dict[str, Tool], misfits: dict[str, int],
                     model_name: str) -> None:
        """A call that does not fit its tool goes back to the model with the reason, once. When its next call of that
        tool is wrong too, whatever it called in between, the run ends before any call of that reply is run."""
        wrong = {c.name: p for c in calls if c.name in tools and (p := tools[c.name].problems(c.arguments))}
        for name in {c.name for c in calls}:
            misfits[name] = misfits.get(name, 0) + 1 if name in wrong else 0
        for name, problems in wrong.items():
            again = misfits[name] == 1
            self.engine.metrics.inc("desk_tool_call_form_total", model=model_label(model_name),
                                    result="asked_again" if again else "gave_up")
            if again:
                continue
            for call in calls:      # every call gets a result: the model APIs require one when the thread goes on
                self._tool_message(ctx, call, ToolOutput("Not run: the turn was stopped."), "error")
            raise AppError(f"The model {model_name} could not call the tool {name}, also after it was told what was "
                           f"wrong: {' '.join(problems[:3])} Nothing was stored as an answer. Try again, or choose "
                           "another model.", code="tool_call_unusable")

    async def _call_model(self, model: Any, messages: list[ChatMessage], specs: list[Any], thread_id: str, msg_id: str,
                          model_name: str) -> tuple[Any, dict[str, Any]]:
        """One model call, streamed to the thread. A transient failure before any text was shown is retried with
        backoff (``model_retries()`` times at most); after text was shown, or for a permanent error, it is raised.
        Returns the result and its timing (milliseconds to the first event and to the end, and attempts)."""
        attempts = 0
        started = time.perf_counter()
        while True:
            attempts += 1
            shown = False
            first: float | None = None
            result = None
            self.engine.events.publish(thread_id, {"type": "assistant_start", "message_id": msg_id, "model": model_name})
            try:
                async for ev in model.stream(messages, specs):
                    if first is None:
                        first = time.perf_counter()
                    if ev.type == "text":
                        shown = True
                        self.engine.events.publish(thread_id, {"type": "delta", "message_id": msg_id, "text": ev.delta})
                    else:
                        result = ev.result
            except AppError as exc:
                if exc.code in TRANSIENT_MODEL_ERRORS and not shown and attempts <= model_retries():
                    self.engine.metrics.inc("desk_llm_retries_total", code=exc.code or "llm_error")
                    wait = retry_delay(attempts - 1, (exc.details or {}).get("retry_after")
                                       if isinstance(exc.details, dict) else None)
                    log.warning("model call failed (%s), retry %d in %.1fs", exc.code, attempts, wait)
                    await asyncio.sleep(wait)
                    continue
                self.engine.metrics.inc("desk_llm_calls_total", outcome=exc.code or "llm_error")
                exc.answer_shown = shown    # type: ignore[attr-defined]  # read by _run: see FALLBACK_MODEL_ERRORS
                raise
            if result is None:
                raise AppError("The model's response ended without a result.", code="llm_incomplete")
            end = time.perf_counter()
            m = self.engine.metrics
            m.inc("desk_llm_calls_total", outcome="ok")
            m.observe("desk_llm_call_seconds", end - started)
            m.observe("desk_llm_ttfb_seconds", (first or end) - started)
            return result, {"ttfb_ms": round(((first or end) - started) * 1000, 1),
                            "total_ms": round((end - started) * 1000, 1), "attempts": attempts}

    def _agent_may_go_on(self, ws_id: str, scope: Any) -> None:
        """A Studio agent that was paused, archived or deleted stops what it has under way, including a call a
        person approved before that happened."""
        why = self.engine.studio.stop_reason(ws_id, scope.agent_id, scope.mode, team_run=scope.team_run)
        if why:
            raise AppError(why, code="agent_stopped")

    def _prompt_context(self, run: dict[str, Any], thread: dict[str, Any], workspace: dict[str, Any],
                        state: dict[str, Any], trial: Any = None
                        ) -> tuple[str, str, Any, list[dict[str, Any]], list[dict[str, Any]]]:
        """The run's instructions and workspace context. Read-only apart from auditing refused pins; it runs in a
        worker thread (with that thread's own SQLite connection), so it must not touch the event loop or publish.

        A test of a Studio agent (``trial``) is told of the copy it reads and of nothing else: the datasets of the
        copy, the company the copy is of, and the day the copy ends on as today. It is told of no document and of
        no memory, and it marks none as used. A run of a Studio agent is told what its version lets it be told of
        the workspace's memory, and no personal memory of anybody (``desk_engine.studio.memory``)."""
        engine = self.engine
        # a Studio agent cannot load a skill (that tool is not an ability), so it is not told of the ones it does
        # not pin; its pinned skills are loaded below like anybody's
        skills = [] if "agent_scope" in state else enabled_index(engine, workspace["id"])
        pinned = []
        for name in loads(thread["skills"], []):
            # deny by default: only a skill that is enabled in this workspace right now reaches the instructions; a
            # disabled, unapproved, deleted or unknown one is left out and the refusal is recorded
            skill = get_enabled_skill(engine, workspace["id"], str(name))
            if skill is None:
                engine.audit(workspace["id"], run["user_id"], "skill.pin_refused", str(name)[:120],
                             {"thread_id": thread["id"]}, resource_type="skill", decision="denied", result="refused",
                             request_id=run["id"])
                continue
            pinned.append(skill)
        from ..data.store import list_datasets

        connections = engine.db.all("SELECT id, provider, label FROM connections WHERE workspace_id = ? AND "
                                    "status = 'connected'", (workspace["id"],))
        language = engine.db.scalar("SELECT language FROM users WHERE id = ?", (run["user_id"],))
        if trial is not None:
            datasets = trial.datasets()
            connections = connections if trial.own_data else []       # the sample company has none
            system, dynamic = system_parts(trial.workspace, skills=skills, pinned=pinned, connections=connections,
                                           datasets=datasets, extra=state.get("extra_instructions"), knowledge=None,
                                           language=language, today=trial.today)
            return system, dynamic, workspace_context(connections=connections, datasets=datasets, collections=[]), \
                datasets, []
        datasets = list_datasets(engine, workspace["id"])
        system, dynamic = system_parts(workspace, skills=skills, pinned=pinned, connections=connections,
                                     datasets=datasets,
                                     extra=state.get("extra_instructions"), knowledge=self._knowledge_note(workspace["id"]),
                                     language=language)
        context = workspace_context(connections=connections, datasets=datasets, collections=[
            r["name"] for r in engine.db.all("SELECT name FROM doc_collections WHERE workspace_id = ? ORDER BY name",
                                             (workspace["id"],))])
        recent = [r["content"] or "" for r in engine.db.all(
            "SELECT content FROM messages WHERE thread_id = ? AND role = 'user' ORDER BY created_at DESC LIMIT 3",
            (thread["id"],))]
        if "agent_scope" in state:
            # a run of a Studio agent is told what its version says it may be told of the workspace's memory, and
            # never a personal one: what it writes is read by other people (desk_engine.studio.memory)
            from ..studio import memory as agent_memory
            memories = agent_memory.for_run(engine, workspace["id"], state["agent_scope"], recent)
            mem_block = agent_memory.block(memories)
        else:
            memories = engine.memory.relevant(workspace["id"], run["user_id"], recent)
            mem_block = engine.memory.prompt_block(memories)
        if mem_block:
            dynamic += "\n\n" + mem_block
        return system, dynamic, context, datasets, memories

    def _observe_call(self, messages: list[ChatMessage], past: list[ChatMessage], result: Any) -> None:
        """Tokens, finish reason and context use of one model call (counts and sizes only, never content)."""
        m = self.engine.metrics
        for kind in ("input_tokens", "output_tokens", "cache_read", "cache_write"):
            n = getattr(result.usage, kind, 0) or 0
            if n:
                m.inc("desk_llm_tokens_total", n, kind=kind.replace("_tokens", ""))
        m.inc("desk_llm_finish_total", reason=str(result.finish_reason or "unknown")[:20])
        m.observe("desk_llm_request_chars", sum(len(x.content) for x in messages), CHAR_BUCKETS)
        m.observe("desk_llm_history_budget_ratio", sum(len(x.content) for x in past) / history_budget_chars(),
                  RATIO_BUCKETS)

    def _observe_figures(self, payload: dict[str, Any]) -> None:
        m = self.engine.metrics
        prov = payload.get("figure_provenance") or []
        for f in prov:
            m.inc("desk_figures_total", provenance=str(f.get("source"))[:12])
        m.inc("desk_answers_total", figures="no_figures" if not prov else
              ("unsupported" if payload.get("unverified_figures") else "verified"))

    def _knowledge_note(self, ws_id: str) -> str | None:
        n = self.engine.db.scalar("SELECT COUNT(*) FROM documents WHERE workspace_id = ? AND status = 'indexed'", (ws_id,))
        if not n:
            return None
        colls = self.engine.db.scalar("SELECT COUNT(*) FROM doc_collections WHERE workspace_id = ?", (ws_id,))
        note = f"Knowledge base: {n} indexed documents"
        if colls:
            note += f" in {colls} collections (named in the workspace context message)"
        return note + ". Use search_documents for anything written in them."

    async def _resolve_pending(self, ctx: ToolContext, run: dict[str, Any], state: dict[str, Any],
                               tools: dict[str, Tool]) -> None:
        pending = state.get("pending") or []
        if not pending:
            return
        for item in pending:
            call = ToolCall(item["call"]["id"], item["call"]["name"], item["call"]["arguments"])
            appr = self.engine.db.one("SELECT status, result FROM approvals WHERE id = ?", (item["approval_id"],))
            status = appr["status"] if appr else "rejected"
            if status == "approved":
                tool = tools.get(call.name)
                if tool is None:
                    self._tool_message(ctx, call, ToolOutput("The tool is no longer available."), "error")
                    continue
                # the approval is taken atomically for this execution: once, unexpired, for this workspace, tool,
                # requester and exactly these arguments, by a requester who still holds the role
                refused = self.engine.approvals.claim(approval_id=item["approval_id"], workspace_id=ctx.ws_id,
                                                      tool=call.name, requested_by=ctx.user_id,
                                                      arguments=call.arguments, executor=ctx.user_id)
                if refused:
                    self._tool_message(ctx, call, ToolOutput(f"Refused: the approval for this action is {refused} "
                                                             "and cannot be used. Ask the user again if needed."),
                                       "rejected", approval_id=item["approval_id"])
                    continue
                approver_ctx = ToolContext(ctx.engine, ctx.workspace, ctx.user_id, ctx.thread_id, ctx.run_id, ctx.source)
                output = await self._execute(approver_ctx, tool, call, approval_id=item["approval_id"])
                self.engine.approvals.finish(item["approval_id"], ok=not output.text.startswith("Error:"), text=output.text)
            elif status == "expired":
                self._tool_message(ctx, call, ToolOutput("The approval for this action expired before anyone decided. "
                                                         "Ask the user again if it is still wanted."), "rejected",
                                   approval_id=item["approval_id"])
            elif "agent_scope" in state and self.engine.studio.changes_asked(appr):
                # a person who read what a Studio agent proposed wants it done differently: their words reach the
                # agent as the answer to its call, and what it proposes next waits for approval again
                self._tool_message(ctx, call, ToolOutput(
                    "Not done. A person read this before it happened and asked for changes:\n\n"
                    + self.engine.studio.changes_asked(appr) + "\n\nChange it as they ask and propose it again, or "
                    "say in your result why you cannot."), "rejected", approval_id=item["approval_id"])
            else:
                self._tool_message(ctx, call, ToolOutput("The user rejected this action. Do not retry it unless "
                                                         "they ask; offer an alternative."), "rejected",
                                   approval_id=item["approval_id"])
        state["pending"] = []
        self.engine.db.execute("UPDATE agent_runs SET state = ? WHERE id = ?", (dumps(state), run["id"]))

    def _request_approval(self, ctx: ToolContext, tool: Tool, call: ToolCall, agent_scope: Any = None,
                          parent: Any = None) -> str:
        # A Studio agent's action holds what the agent read with its owner's rights. Its summary, which the
        # workspace's overview shows to every member, therefore says only that something waits; the action itself
        # is in the arguments, which are served to those who decide it.
        summary = tool.describe_call(call.arguments) if agent_scope is None else \
            self.engine.studio.approval_summary(ctx.ws_id, agent_scope.agent_id, call.name)
        approval_id = self.engine.approvals.request(workspace_id=ctx.ws_id, source="agent", source_id=ctx.run_id or "",
                                                    tool=call.name, arguments=call.arguments, summary=summary,
                                                    requested_by=ctx.user_id, request_id=ctx.run_id)
        self.engine.events.publish(ctx.thread_id or "", {"type": "approval", "approval": self.approval_out(approval_id)})
        if agent_scope is not None:
            # what it was asked for is written beside it, and the people who decide it are told, and nobody else
            void = self.engine.studio.asked(approval_id, parent, tool=call.name, arguments=call.arguments)
            if void:
                raise AppError(void[1], code=f"approval_{void[0]}")
            return approval_id
        self.engine.notify_role(ctx.ws_id, "editor", "approval", f"Approval needed: {tool.describe_call(call.arguments)}",
                                f"/inbox?approval={approval_id}", exclude=None)
        return approval_id

    async def _execute(self, ctx: ToolContext, tool: Tool, call: ToolCall, approval_id: str | None = None) -> ToolOutput:
        self.engine.events.publish(ctx.thread_id or "", {"type": "tool_start", "call": {"id": call.id, "name": call.name,
                                                                                        "arguments": call.arguments}})
        started = time.perf_counter()
        output = await tool.run(ctx, call.arguments)
        took = time.perf_counter() - started
        refused = output.text.startswith("Refused:")
        status = "error" if output.text.startswith("Error:") else ("refused" if refused else "ok")
        label = tool_label(tool.name, tool.category)
        self.engine.metrics.inc("desk_tool_calls_total", status=status, tool=label)
        self.engine.metrics.observe("desk_tool_seconds", took, tool=label)
        tried = getattr(tool, "ran", None)      # set on the tools of a Studio agent's test (studio.trial.TrialTool)
        if tried:
            # Not ``tool.run``: nothing of the workspace's was run. The entry says the ability was tried in a test,
            # whether it read the copy or only stood in, and what it is in a real run.
            self.engine.audit(ctx.ws_id, ctx.user_id, "tool.denied" if refused else "tool.test", call.name,
                              {"source": ctx.source, "ran": tried, "kind": getattr(tool, "real_kind", None),
                               "error": output.text[:200] if status != "ok" else None},
                              resource_type="tool", decision="denied" if refused else "allowed", result=status,
                              request_id=ctx.run_id)
        else:
            self.engine.audit(ctx.ws_id, ctx.user_id, "tool.denied" if refused else "tool.run", call.name,
                              {"source": ctx.source, "effect": "write" if tool.needs_approval() else "read",
                               "min_role": tool.min_role, "error": output.text[:200] if status != "ok" else None},
                              resource_type="tool",
                              decision="denied" if refused else ("approved" if approval_id else "allowed"),
                              approval_id=approval_id, result=status, request_id=ctx.run_id)
        self._tool_message(ctx, call, output, status, approval_id=approval_id, ms=round(took * 1000, 1))
        return output

    def _tool_message(self, ctx: ToolContext, call: ToolCall, output: ToolOutput, status: str,
                      approval_id: str | None = None, ms: float | None = None) -> None:
        msg_id = new_id("m_")
        payload: dict[str, Any] = {"tool_call_id": call.id, "name": call.name, "arguments": call.arguments,
                                   "blocks": output.blocks, "status": status, "approval_id": approval_id,
                                   "run_id": ctx.run_id}
        if ms is not None:
            payload["ms"] = ms
        self.engine.db.insert("messages", {"id": msg_id, "thread_id": ctx.thread_id, "role": "tool", "author_id": None,
                                           "content": output.for_model(), "payload": dumps(payload, ),
                                           "created_at": now()})
        self.engine.events.publish(ctx.thread_id or "", {"type": "message", "message": self._message_out(msg_id)})

