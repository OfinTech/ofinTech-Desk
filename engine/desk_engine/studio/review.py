"""Agent Studio: an approval an agent asked for.

The Desk has one approval mechanism, ``desk_engine.approvals``: a row bound to the workspace, the person the run
acts as, the tool and a digest of the exact arguments, with an expiry, taken for execution once. An agent's
approvals are rows of it like any other, and that digest is not touched here.

What this module adds is what an agent's approval is held to beyond that, because an agent works alone and what it
asks for may be read hours later:

* **Who decides.** The agent's owner and the workspace's admins: the people who may read what the agent produced.
  Any other member sees that something waits, and not what.
* **What it was asked for.** Beside the approval a row (``agent_approvals``) says: the agent, the run and the
  version the run started with; a digest of what would be delivered or done; who it would reach, with a digest; and
  a mark of the workspace's datasets as they were. An approval is void, and its run is ended, when the agent that
  is switched on no longer does the same work for the same people, when the people it would reach are no longer the
  same, when a dataset was replaced, added or removed since, or when what would be delivered is not what the card
  showed. That is asked when somebody approves, again at the moment the approval is taken for execution, and
  every time the scheduler comes round.
* **What else a person can do with it.** Ask for changes: the agent does the work again with the person's words,
  three times at most in a run. Or leave a comment.
* **What happens when nobody decides.** At the approval's expiry the run is ended.

Nothing here makes anything possible. Every check of ``approvals`` and of the tool itself still applies afterwards:
the role, the expiry, the exact arguments, the one execution, a sealed workspace, a payment.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import TYPE_CHECKING, Any

from ..agent.collab_tools import the_member
from ..approvals import INTERNAL_TOOLS
from ..db import dumps, loads, new_id, now
from ..errors import Conflict, Forbidden, NotFound
from ..web import role_at_least
from ..workflows.engine import audience
from . import abilities, figures, governance, schedule
from .compile import DELIVER, WORK
from .config import RESULT_KINDS
from .scope import REAL
from .teams import of_a_team, plan_of_run, step_of_run

if TYPE_CHECKING:
    from ..app import Engine

REVIEW, ACTION = "review", "action"         # the result read before it is delivered; an action the agent proposed
REVIEW_TOOL = "workflow.approval"
MAX_ROUNDS = 3                              # how many times changes may be asked for in one run
NOTE_CHARS = 1000
FIELD_CHARS = 200_000                       # one part of what would be done, as the card carries it
NOTES_SHOWN = 200
PAGE, PAGE_MAX = 30, 100

# What an ability that waits for approval does when it is approved, as a code the interface has words for
# (ui/src/lib/studio.ts; tests/test_agent_studio_interface.py keeps the two the same). An ability that is not named
# here is described as "carries out this action", never left without words.
DELIVERS, ACTS, CONTINUES, SENDS = "delivers", "acts", "continues", "sends"
CONSEQUENCES = {
    "gmail_send": "sends_email",
    "gmail_create_draft": "prepares_draft",
    "message_colleague": "messages_member",
    "edit_file": "changes_file",
    "drive_add_document": "adds_document",
    "gmail_save_to_documents": "adds_document",
    "drive_import_spreadsheet": "adds_dataset",
    "gmail_import_attachment": "adds_dataset",
}
CONSEQUENCE_CODES = tuple(sorted({*CONSEQUENCES.values(), DELIVERS, ACTS, CONTINUES, SENDS}))

# Why an approval could not be decided as asked, as the code of the refusal.
NOT_YOURS = "approval_not_yours"
ROUNDS = "approval_rounds"
# changes were asked of a team's report, which is the work of several agents: there is no one of them to do it again
NO_CHANGES = "approval_no_changes"

SUMMARY_HIDDEN = "An agent asked for this. Its owner and the workspace's admins read and decide it."


def summary(agent_name: str | None, tool: str | None = None) -> str:
    """What the approval's own row says of an agent's request. That row is read more widely than the approval is
    decided (the workspace's overview lists what waits), so it says that something waits and nothing of what."""
    name = f"Agent '{agent_name}'" if agent_name else "An agent"
    if tool is None or tool == REVIEW_TOOL:
        return f"{name}: its result waits to be read before it is delivered."
    return f"{name}: “{abilities.title(tool, 'en')}” waits for approval."


def _digest(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def data_mark(engine: Engine, ws_id: str) -> str:
    """The workspace's datasets as they are: which exist, how many rows each holds and when each was last written.
    A dataset is only ever written whole, so any import, refresh, addition or removal changes the mark."""
    rows = engine.db.all("SELECT id, row_count, refreshed_at FROM datasets WHERE workspace_id = ? ORDER BY id", (ws_id,))
    return _digest([[r["id"], r["row_count"], r["refreshed_at"]] for r in rows])


def _result(run: dict[str, Any]) -> str:
    """What the agent produced in this run: the text its delivery step sends."""
    context = run["context"] if isinstance(run.get("context"), dict) else loads(run.get("context"), {})
    return str(((context or {}).get("steps") or {}).get(WORK, {}).get("output") or "")


def _delivery(engine: Engine, run: dict[str, Any]) -> dict[str, Any] | None:
    """The step of this run that delivers its result, from the run's own copy of its steps."""
    definition = run["definition"] if isinstance(run.get("definition"), dict) else loads(run.get("definition"), None)
    if definition is None:
        wf = engine.db.one("SELECT definition FROM workflows WHERE id = ?", (run["workflow_id"],))
        definition = loads(wf["definition"], {}) if wf else {}
    return next((s for s in definition.get("steps") or [] if s.get("id") == DELIVER and s.get("type") == "notify"), None)


def reach(engine: Engine, run: dict[str, Any], kind: str, tool: str, arguments: Any) -> list[dict[str, Any]]:
    """Who this would reach at this moment, and how. For a result: the members its delivery step names, as the
    engine would find them now. For an e-mail: the addresses written in it. For a message to a colleague: the
    member the name stands for now. Everything else reaches nobody."""
    ws_id = run["workspace_id"]
    part = checkpoint(arguments) if kind == REVIEW else None
    if part:
        # In the middle of a team's plan. A reading and an approval reach nobody: approving lets the plan go on.
        # A communication reaches the members its step names, the way the team's own results are delivered.
        told = step_of_run(run, part)
        delivery = _delivery(engine, run) or {}
        if told is None or told.kind != "message":
            return []
        step: dict[str, Any] | None = {"recipients": told.to, "channels": delivery.get("channels") or ["in_app"]}
    else:
        step = _delivery(engine, run) if kind == REVIEW else None
    if kind == REVIEW:
        if step is None:
            return []
        wf = engine.db.one("SELECT created_by FROM workflows WHERE id = ?", (run["workflow_id"],))
        roles = {m["user_id"]: m["role"] for m in engine.db.all("SELECT user_id, role FROM members WHERE workspace_id = ?",
                                                                 (ws_id,))}
        channels = [str(c) for c in step.get("channels") or []]
        people = audience(engine, ws_id, (wf or {}).get("created_by") or "", str(step.get("recipients")))
        # e-mail goes to an account that has an address of its own, as the delivery step itself decides
        return [{"id": u["id"], "name": u["name"], "email": u["email"], "role": roles.get(u["id"]),
                 "how": [c for c in channels if c != "email" or not u["is_local"]]}
                for u in sorted(people, key=lambda u: str(u["id"]))]
    args = arguments if isinstance(arguments, dict) else {}
    if tool in ("gmail_send", "gmail_create_draft"):
        return [{"address": address.strip(), "as": key, "how": ["email"], "outside": True}
                for key in ("to", "cc") for address in re.split(r"[,;]", str(args.get(key) or "")) if address.strip()]
    if tool == "message_colleague":
        member = the_member(engine, ws_id, str(args.get("member") or ""))
        return [{"id": member["id"], "name": member["name"], "email": member["email"],
                 "how": [str(args.get("channel") or "in_app")]}] if member else []
    return []


def _reach_digest(people: list[dict[str, Any]]) -> str:
    return _digest([[p.get("id") or p.get("address"), p.get("email"), p.get("as"), sorted(p.get("how") or [])] for p in people])


def checkpoint(arguments: Any) -> str | None:
    """The step of a team's plan an approval is the reading of, or None for any other approval."""
    name = arguments.get("checkpoint") if isinstance(arguments, dict) else None
    return name if isinstance(name, str) and name else None


def _content_digest(run: dict[str, Any], kind: str, tool: str, arguments: Any) -> str:
    return _digest({"result": _result(run)} if kind == REVIEW else {"tool": tool, "args": arguments})


# -- whose approval it is ------------------------------------------------------------------------------------
def belongs(engine: Engine, appr: dict[str, Any]) -> dict[str, Any] | None:
    """The run of an agent this approval was asked in, whatever asked for it: a step of the run, or the assistant
    inside one. None for every other approval. It does not read ``agent_approvals``, so an approval that was never
    given its row there is still known to be an agent's, and is refused."""
    ws_id = appr["workspace_id"]
    run_id = None
    if appr["source"] == "workflow":
        run_id = appr["source_id"]
    elif appr["source"] == "agent":
        turn = engine.db.one("SELECT state FROM agent_runs WHERE id = ? AND workspace_id = ?", (appr["source_id"], ws_id))
        parent = (loads(turn["state"], {}) or {}).get("parent") if turn else None
        if isinstance(parent, dict) and parent.get("type") == "workflow_run":
            run_id = parent.get("id")
    if not run_id:
        return None
    run = engine.db.one("SELECT * FROM workflow_runs WHERE id = ? AND workspace_id = ?", (run_id, ws_id))
    return run if run is not None and run.get("agent_id") else None


def binding(engine: Engine, approval_id: str) -> dict[str, Any] | None:
    row = engine.db.one("SELECT * FROM agent_approvals WHERE approval_id = ?", (approval_id,))
    if row is not None:
        row["recipients"] = loads(row["recipients"], [])
    return row


def _agent(engine: Engine, ws_id: str, agent_id: str | None) -> dict[str, Any] | None:
    return engine.db.one("SELECT * FROM agents WHERE id = ? AND workspace_id = ?", (agent_id, ws_id)) if agent_id else None


def oversees(agent: dict[str, Any] | None, user_id: str | None, role: str | None) -> bool:
    """Those who read what an agent produced before it is delivered, and so those who decide on it: the agent's
    owner, and the workspace's admins. Of an agent that was deleted, the admins."""
    return role_at_least(role or "viewer", "admin") or (agent is not None and agent["owner_id"] == user_id)


def rounds(engine: Engine, run_id: str) -> int:
    """How many times changes were asked for in this run."""
    return int(engine.db.scalar("SELECT COUNT(*) FROM approval_notes n JOIN agent_approvals b ON b.approval_id = "
                                "n.approval_id WHERE b.run_id = ? AND n.kind = 'changes'", (run_id,)) or 0)


# -- asked for -----------------------------------------------------------------------------------------------
def bind(engine: Engine, approval_id: str, run: dict[str, Any], kind: str, *, tool: str, arguments: Any) -> str | None:
    """Writes down what an approval of an agent's run was asked for, and tells the people who decide it. Called by
    the code that asked, right after the approval was made.

    Returns None, or why the approval is void from the start (the agent was changed while its run was working,
    say): it is closed here, so that nothing waits which could never be approved, and the caller ends the run."""
    ws_id = run["workspace_id"]
    people = reach(engine, run, kind, tool, arguments)
    engine.db.insert("agent_approvals", {
        "approval_id": approval_id, "workspace_id": ws_id, "agent_id": run["agent_id"], "run_id": run["id"],
        "version": int(run.get("agent_version") or 0), "kind": kind,
        "content_digest": _content_digest(run, kind, tool, arguments),
        "recipients": dumps(people), "recipients_digest": _reach_digest(people), "data_mark": data_mark(engine, ws_id),
        "round": rounds(engine, run["id"]), "void": None, "created_at": now()})
    appr = engine.db.one("SELECT * FROM approvals WHERE id = ?", (approval_id,))
    why = broken(engine, appr, binding(engine, approval_id)) if appr else schedule.UNVERIFIABLE
    if why:
        if appr:
            close(engine, appr, why)
        return why
    agent = _agent(engine, ws_id, run["agent_id"])
    title = f"Approval needed: agent '{(agent or {}).get('name') or 'deleted'}' – " + (
        "its result waits to be read" if kind == REVIEW else abilities.title(tool, "en"))
    told = {m["user_id"] for m in engine.db.all("SELECT user_id FROM members WHERE workspace_id = ? AND role IN "
                                                "('admin', 'owner')", (ws_id,))}
    if agent is not None:
        told.add(agent["owner_id"])
    for user_id in sorted(told):
        engine.notify(ws_id, user_id, "approval", title, f"/agents/approvals?approval={approval_id}")
    return None


def _same_work(engine: Engine, ws_id: str, agent_id: str, then: int, at_work: int | None) -> bool:
    """Whether the version that is switched on does the same work for the same people as the version a run started
    with: the same steps, word for word, and the same abilities. A timetable is not part of it. A version that
    cannot be read is not the same as anything."""
    if at_work is None:
        return False
    if then == at_work:
        return True
    from .compile import definition
    from .config import AgentConfig

    shapes = []
    for number in (then, at_work):
        row = engine.db.one("SELECT config FROM agent_versions WHERE agent_id = ? AND workspace_id = ? AND version = ?",
                            (agent_id, ws_id, number))
        try:
            config = AgentConfig.model_validate(loads(row["config"], None)) if row else None
        except ValueError:
            config = None
        if config is None:
            return False
        shapes.append((definition(config)["steps"], sorted(config.abilities)))
    return shapes[0] == shapes[1]


def broken(engine: Engine, appr: dict[str, Any], bound: dict[str, Any] | None) -> str | None:
    """Why this approval can no longer be given or used, as a code, or None while everything it was asked for is
    still so. An agent's approval with nothing written beside it cannot be checked, and that is a reason too."""
    if bound is None:
        return schedule.UNVERIFIABLE
    ws_id = bound["workspace_id"]
    run = engine.db.one("SELECT * FROM workflow_runs WHERE id = ? AND workspace_id = ?", (bound["run_id"], ws_id))
    if run is None or run.get("agent_id") != bound["agent_id"] or int(run.get("agent_version") or 0) != bound["version"]:
        return schedule.UNVERIFIABLE
    agent = _agent(engine, ws_id, bound["agent_id"])
    if agent is not None and agent["state"] == "active" and not _same_work(engine, ws_id, agent["id"], bound["version"],
                                                                           agent["active_version"]):
        # an agent that is paused, archived or deleted, or whose owner cannot act, is the engine's own matter: its
        # run stops with that reason (Studio.stop_cause). This is the agent that is at work, and has changed.
        return schedule.AGENT_CHANGED
    arguments = loads(appr["arguments"], {})
    if bound["content_digest"] != _content_digest(run, bound["kind"], appr["tool"], arguments):
        return schedule.CONTENT_CHANGED
    if bound["recipients_digest"] != _reach_digest(reach(engine, run, bound["kind"], appr["tool"], arguments)):
        return schedule.RECIPIENTS_CHANGED
    if bound["data_mark"] != data_mark(engine, ws_id):
        return schedule.DATA_CHANGED
    return None


def close(engine: Engine, appr: dict[str, Any], why: str, *, by: str | None = None) -> dict[str, Any] | None:
    """Closes an approval that is no longer what it was asked for, and writes down why. Returns its run."""
    engine.db.execute("UPDATE approvals SET status = 'expired' WHERE id = ? AND status IN ('pending', 'approved')",
                      (appr["id"],))
    engine.db.execute("UPDATE agent_approvals SET void = ? WHERE approval_id = ? AND void IS NULL", (why, appr["id"]))
    run = belongs(engine, appr)
    engine.audit(appr["workspace_id"], by, "approval.expired", appr["tool"],
                 {"reason": why, "agent_id": (run or {}).get("agent_id"), "run_id": (run or {}).get("id")},
                 resource_type="approval", decision="expired", approval_id=appr["id"], result="refused")
    return run


def void(engine: Engine, appr: dict[str, Any], why: str, *, by: str | None = None) -> None:
    """Closes an approval that is no longer what it was asked for and ends its run with the reason. Whatever else
    the run had open is closed with it."""
    run = close(engine, appr, why, by=by)
    if run is not None and run["status"] in schedule.UNDER_WAY:
        schedule.halt(engine, run, "stopped", why, schedule.WORDS[why])


# -- deciding ------------------------------------------------------------------------------------------------
def before_decision(engine: Engine, appr: dict[str, Any], user_id: str, role: str, approve: bool) -> None:
    """Asked by ``Approvals.decide`` for every approval, before a decision is written. An approval that is not an
    agent's passes untouched. An agent's is decided by those who oversee the agent, and is approved only while
    everything it was asked for is still so; otherwise it is closed, its run is ended, and the person is told why."""
    run = belongs(engine, appr)
    if run is None:
        return
    ws_id = appr["workspace_id"]
    if not oversees(_agent(engine, ws_id, run["agent_id"]), user_id, role):
        engine.audit(ws_id, user_id, "approval.denied", appr["tool"], {"reason": "not_the_owner_or_an_admin", "role": role},
                     resource_type="approval", decision="denied", approval_id=appr["id"], result="refused")
        raise Forbidden("An agent's approval is decided by the agent's owner or by an admin of the workspace.",
                        code=NOT_YOURS)
    if not approve:
        return                      # saying no is always possible
    if governance.owner_may_not_approve(engine, ws_id, _agent(engine, ws_id, run["agent_id"]), user_id):
        # where the workspace asks for a second person, what an agent asks for is not approved by its own owner
        engine.audit(ws_id, user_id, "approval.denied", appr["tool"], {"reason": "needs_another_person", "role": role},
                     resource_type="approval", decision="denied", approval_id=appr["id"], result="refused")
        raise Forbidden("This workspace asks for a second person: what an agent asks for is approved by an admin who is "
                        "not the agent's owner.", code=governance.NEEDS_ANOTHER)
    stop = governance.stopped(engine, ws_id)
    if stop:
        # nothing is approved into a stop: the approval is closed with its run, which the stop has ended or will
        void(engine, appr, stop, by=user_id)
        raise Conflict(schedule.WORDS[stop], code=governance.STOPPED)
    why = broken(engine, appr, binding(engine, appr["id"]))
    if why:
        void(engine, appr, why, by=user_id)
        raise Conflict(schedule.WORDS[why], code=f"approval_{why}")


def before_claim(engine: Engine, appr: dict[str, Any]) -> str | None:
    """Asked by ``Approvals.claim`` at the moment an approval is taken for execution. Returns None, or why an
    agent's approval may not be used after all (one of the reasons ``claim`` itself gives): what it was asked for
    changed between the decision and this moment, or the person who decided may no longer decide."""
    run = belongs(engine, appr) if appr["status"] == "approved" else None
    if run is None:
        return None                 # not an agent's; or not one that can be taken at all, which ``claim`` itself refuses
    ws_id = appr["workspace_id"]
    why = broken(engine, appr, binding(engine, appr["id"]))
    if why:
        void(engine, appr, why)
        return "changed"
    decider = engine.db.one("SELECT m.role FROM members m JOIN users u ON u.id = m.user_id WHERE m.workspace_id = ? AND "
                            "m.user_id = ? AND u.disabled = 0", (ws_id, appr.get("decided_by")))
    agent = _agent(engine, ws_id, run["agent_id"])
    # asked again at the moment something would leave: a stop made after the approval was given holds, and so does
    # the workspace's rule that the person who approved is not the agent's own owner
    if governance.stopped(engine, ws_id) or governance.owner_may_not_approve(engine, ws_id, agent, appr.get("decided_by")):
        engine.db.execute("UPDATE approvals SET status = 'expired' WHERE id = ? AND status IN ('pending', 'approved')",
                          (appr["id"],))
        return "permission"
    if decider is None or not oversees(agent, appr.get("decided_by"), decider["role"]):
        engine.db.execute("UPDATE approvals SET status = 'expired' WHERE id = ? AND status IN ('pending', 'approved')",
                          (appr["id"],))
        return "permission"
    return None


def lapse(engine: Engine, appr: dict[str, Any], *, written: bool = False) -> None:
    """An agent's approval ran out of time with nobody deciding: it is closed, its run is ended and the agent's
    owner is told. For any other approval this does nothing. ``written`` when the audit log has the expiry already."""
    run = belongs(engine, appr)
    if run is None:
        return
    ws_id = appr["workspace_id"]
    engine.db.execute("UPDATE approvals SET status = 'expired' WHERE id = ? AND status = 'pending'", (appr["id"],))
    if not written:
        engine.audit(ws_id, None, "approval.expired", appr["tool"],
                     {"reason": schedule.UNDECIDED, "agent_id": run["agent_id"], "run_id": run["id"]},
                     resource_type="approval", decision="expired", approval_id=appr["id"], result="expired")
    if run["status"] in schedule.UNDER_WAY and \
            schedule.halt(engine, run, "stopped", schedule.UNDECIDED, schedule.WORDS[schedule.UNDECIDED]):
        agent = _agent(engine, ws_id, run["agent_id"])
        if agent is not None:
            engine.notify(ws_id, agent["owner_id"], "workflow",
                          f"Agent '{agent['name']}': nobody decided in time, so its run was ended.",
                          f"/agents/{agent['id']}?run={run['id']}")


async def sweep(engine: Engine, ts: float) -> None:
    """Every time the scheduler comes round: an agent's approval that nobody decided before it expired is closed
    and its run ended; one that is no longer what it was asked for is closed the same way, with its own reason.

    What waits is asked from the read pool, like every question the scheduler asks when there may be nothing to do,
    and through an index that holds only the approvals that wait."""
    waiting = await engine.read(
        engine.db.all, "SELECT a.* FROM approvals a INDEXED BY ix_approvals_pending JOIN agent_approvals b ON "
                       "b.approval_id = a.id WHERE a.status = 'pending' ORDER BY a.created_at")
    for appr in waiting:
        try:
            if appr["expires_at"] is not None and appr["expires_at"] < ts:
                lapse(engine, appr)
                continue
            why = broken(engine, appr, binding(engine, appr["id"]))
            if why:
                void(engine, appr, why)
                run = belongs(engine, appr)
                agent = _agent(engine, appr["workspace_id"], (run or {}).get("agent_id"))
                if agent is not None and run is not None:
                    engine.notify(appr["workspace_id"], agent["owner_id"], "workflow",
                                  f"Agent '{agent['name']}': {schedule.WORDS[why]}", f"/agents/{agent['id']}?run={run['id']}")
        except Exception:            # noqa: BLE001 -- one approval that cannot be read does not hold up the others
            engine.background_failed("agent_approvals")


# -- changes, and comments -------------------------------------------------------------------------------------
def _row(engine: Engine, ws_id: str, approval_id: str) -> dict[str, Any]:
    appr = engine.db.one("SELECT a.*, u.name AS requested_by_name, d.name AS decided_by_name FROM approvals a "
                         "LEFT JOIN users u ON u.id = a.requested_by LEFT JOIN users d ON d.id = a.decided_by "
                         "WHERE a.id = ? AND a.workspace_id = ?", (approval_id, ws_id))
    if appr is None:
        raise NotFound("Approval not found.")
    return appr


def _an_agents(engine: Engine, ws_id: str, approval_id: str, user_id: str, role: str
               ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any] | None]:
    """The approval, the run it was asked in and the agent, for somebody who oversees that agent."""
    appr = _row(engine, ws_id, approval_id)
    run = belongs(engine, appr)
    if run is None:
        raise NotFound("Approval not found.")          # not an agent's: the Studio has nothing to say of it
    agent = _agent(engine, ws_id, run["agent_id"])
    if not oversees(agent, user_id, role):
        raise Forbidden("An agent's approval is decided by the agent's owner or by an admin of the workspace.",
                        code=NOT_YOURS)
    return appr, run, agent


def _note(engine: Engine, appr: dict[str, Any], user_id: str, kind: str, text: str) -> str:
    note_id = new_id("an_")
    engine.db.insert("approval_notes", {"id": note_id, "approval_id": appr["id"], "workspace_id": appr["workspace_id"],
                                        "user_id": user_id, "kind": kind, "text": text[:NOTE_CHARS], "created_at": now()})
    return note_id


def decided(engine: Engine, appr: dict[str, Any], user_id: str, status: str, note: str | None, changes: bool) -> None:
    """A decision was written. What the person wrote with it, on an agent's approval, is kept as a note of the kind
    of the decision: approved, rejected, or a request for changes."""
    if note and note.strip() and belongs(engine, appr) is not None:
        _note(engine, appr, user_id, "changes" if changes and status == "rejected" else status, note.strip())


async def ask_changes(engine: Engine, workspace: dict[str, Any], approval_id: str, user_id: str, role: str,
                      text: str) -> dict[str, Any]:
    """A person who read what an agent prepared wants it changed before anything happens. The approval is closed
    as rejected, through the one mechanism, and the agent is told the person's words: it does its work again and
    the result is read again, or it proposes the action again. Three times at most in a run."""
    ws_id = workspace["id"]
    appr, run, agent = _an_agents(engine, ws_id, approval_id, user_id, role)
    if of_a_team(run):
        raise Conflict("Changes cannot be asked of a team's report: it is the work of several agents. Reject it, or "
                       "approve it; to have one agent do its part differently, change that agent.", code=NO_CHANGES)
    if appr["status"] == "pending" and rounds(engine, run["id"]) >= MAX_ROUNDS:
        raise Conflict(f"Changes were asked for {MAX_ROUNDS} times in this run already. Approve it, reject it, or run "
                       "the agent again.", code=ROUNDS)
    # the decision itself: every rule of an approval applies (pending, not expired, decided once), and it is audited
    await engine.agent.decide(workspace, approval_id, user_id, role, False, text, changes=True)
    engine.audit(ws_id, user_id, "agent.approval.changes", run["agent_id"],
                 {"approval_id": approval_id, "run_id": run["id"], "round": rounds(engine, run["id"])},
                 resource_type="agent", result="ok")
    if agent is not None and agent["owner_id"] != user_id:
        who = engine.db.one("SELECT name FROM users WHERE id = ?", (user_id,))
        engine.notify(ws_id, agent["owner_id"], "approval",
                      f"{(who or {}).get('name') or 'An admin'} asked for changes to what agent '{agent['name']}' prepared.",
                      f"/agents/approvals?approval={approval_id}")
    return {"id": approval_id, "status": "rejected", "changes": True}


def comment(engine: Engine, workspace: dict[str, Any], approval_id: str, user_id: str, role: str, text: str) -> dict[str, Any]:
    """A comment on an agent's approval, by somebody who oversees the agent. It decides nothing."""
    ws_id = workspace["id"]
    appr, run, agent = _an_agents(engine, ws_id, approval_id, user_id, role)
    note_id = _note(engine, appr, user_id, "comment", text)
    engine.audit(ws_id, user_id, "agent.approval.comment", run["agent_id"], {"approval_id": approval_id, "run_id": run["id"]},
                 resource_type="agent", result="ok")
    if agent is not None and agent["owner_id"] != user_id:
        who = engine.db.one("SELECT name FROM users WHERE id = ?", (user_id,))
        engine.notify(ws_id, agent["owner_id"], "approval",
                      f"{(who or {}).get('name') or 'An admin'} commented on an approval of agent '{agent['name']}'.",
                      f"/agents/approvals?approval={approval_id}")
    return {"id": note_id}


def changes_words(appr: dict[str, Any] | None) -> str | None:
    """The words of the person who asked for changes, when that is how this approval was closed."""
    asked = loads((appr or {}).get("result"), None)
    if isinstance(asked, dict) and asked.get("changes") and isinstance(asked.get("note"), str) and asked["note"].strip():
        return asked["note"].strip()
    return None


# -- what a person reads ---------------------------------------------------------------------------------------
def _fields(tool: Any, arguments: Any) -> tuple[list[dict[str, str]], bool]:
    """The arguments of an action as a person reads them: every one of them, those the ability names first and in
    its own order. Nothing is left out; a part longer than the card carries is cut and the card says so."""
    args = arguments if isinstance(arguments, dict) else {"arguments": arguments}
    named = list(((getattr(tool, "parameters", None) or {}).get("properties") or {}))
    keys = [k for k in named if k in args] + [k for k in args if k not in named]
    out, cut = [], False
    for key in keys:
        value = args[key]
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=1, default=str)
        if len(text) > FIELD_CHARS:
            text, cut = text[:FIELD_CHARS], True
        out.append({"key": str(key)[:80], "text": text})
    return out, cut


def _history(engine: Engine, appr: dict[str, Any], bound: dict[str, Any] | None) -> list[dict[str, Any]]:
    """What happened to this approval, in the order it happened: asked, what people wrote, how it was decided or
    closed. A decision made with words is one of the notes; one made without is read from the approval itself."""
    events: list[dict[str, Any]] = [{"at": appr["created_at"], "kind": "asked", "by": None, "text": None}]
    for n in engine.db.all("SELECT n.kind, n.text, n.created_at, u.name FROM approval_notes n LEFT JOIN users u ON "
                           "u.id = n.user_id WHERE n.approval_id = ? ORDER BY n.created_at, n.rowid LIMIT ?",
                           (appr["id"], NOTES_SHOWN)):
        events.append({"at": n["created_at"], "kind": n["kind"], "by": n["name"], "text": n["text"]})
    said = {e["kind"] for e in events}
    if appr["status"] in ("approved", "executing", "executed") and "approved" not in said:
        events.append({"at": appr["decided_at"], "kind": "approved", "by": appr.get("decided_by_name"), "text": None})
    elif appr["status"] == "rejected" and not said & {"rejected", "changes"}:
        events.append({"at": appr["decided_at"], "kind": "rejected", "by": appr.get("decided_by_name"), "text": None})
    elif appr["status"] == "expired":
        events.append({"at": None, "kind": "closed", "by": None, "text": None, "reason": (bound or {}).get("void")})
    # what has no moment of its own (it was closed) is told last
    events.sort(key=lambda e: (e["at"] is None, e["at"] or 0))
    return events


def card(engine: Engine, appr: dict[str, Any], user_id: str, role: str, lang: str | None, *, whole: bool = True
         ) -> dict[str, Any] | None:
    """One approval of an agent, as this person may see it, or None for an approval that is not an agent's.

    Everybody in the workspace sees that it waits: the agent, what kind of thing is asked, when it was asked and
    when it expires. What it says, who it would reach, what it was worked out from and what was written on it are
    for those who decide it."""
    from . import activity

    run = belongs(engine, appr)
    if run is None:
        return None
    ws_id = appr["workspace_id"]
    bound = binding(engine, appr["id"])
    agent = _agent(engine, ws_id, run["agent_id"])
    kind = (bound or {}).get("kind") or (REVIEW if appr["tool"] == REVIEW_TOOL else ACTION)
    tool = None if kind == REVIEW else abilities.ability_tools(engine).get(appr["tool"])
    pending = appr["status"] == "pending"
    expired = appr["status"] == "expired" or (pending and appr["expires_at"] is not None and appr["expires_at"] < now())
    reads = oversees(agent, user_id, role)
    owner = engine.db.one("SELECT id, name FROM users WHERE id = ?", (agent["owner_id"],)) if agent else None
    asked_rounds = rounds(engine, run["id"])
    part = checkpoint(loads(appr["arguments"], {}))       # a decision in the middle of a team's plan, by its step
    team = of_a_team(run)
    asked_of = step_of_run(run, part) if part else None   # that step: a reading, an approval or a communication
    sends = asked_of is not None and asked_of.kind == "message"
    out: dict[str, Any] = {
        "id": appr["id"], "status": appr["status"], "kind": kind, "created_at": appr["created_at"],
        "expires_at": appr["expires_at"], "expired": expired, "decided_at": appr.get("decided_at"),
        "agent": {"id": run["agent_id"], "name": (agent or {}).get("name"), "version": (bound or {}).get("version"),
                  "owner": owner, "deleted": agent is None},
        "run_id": run["id"],
        "action": {"name": None if kind == REVIEW else appr["tool"],
                   "title": None if kind == REVIEW else abilities.title(appr["tool"], lang),
                   "does": SENDS if sends else CONTINUES if part else DELIVERS if kind == REVIEW
                   else CONSEQUENCES.get(appr["tool"], ACTS)},
        # approving something that leaves the Desk asks for a recent sign-in, as it does for any approval
        "needs": {"who": "owner_or_admin", "fresh": appr["tool"] not in INTERNAL_TOOLS},
        "round": asked_rounds, "rounds": MAX_ROUNDS, "void": (bound or {}).get("void"),
        "sent_back": appr["status"] == "rejected" and changes_words(appr) is not None,     # rejected by asking for changes
        "run": {"status": run["status"], "reason": run.get("reason"), "time_given": schedule.time_given(run)},
        "can": {"read": reads, "decide": reads and pending and not expired,
                # a team's report is the work of several agents: there is no one of them to send it back to
                "changes": reads and pending and not expired and asked_rounds < MAX_ROUNDS and not team, "comment": reads},
        "hidden": not reads,
    }
    if not reads:
        return out
    arguments = loads(appr["arguments"], {})
    if kind == REVIEW:
        text = _result(run)
        content, cut = [{"key": "result", "text": text[:FIELD_CHARS]}], len(text) > FIELD_CHARS
    else:
        content, cut = _fields(tool, arguments)
    context = run["context"] if isinstance(run.get("context"), dict) else loads(run.get("context"), {})
    out |= {
        "content": content, "content_cut": cut,
        "recipients": (bound or {}).get("recipients") or [],
        "context": {"today": (context or {}).get("today"), "asked_at": appr["created_at"],
                    "datasets": [{"name": d["name"], "rows": d["row_count"], "refreshed_at": d["refreshed_at"]}
                                 for d in engine.db.all("SELECT name, row_count, refreshed_at FROM datasets WHERE "
                                                        "workspace_id = ? ORDER BY name LIMIT 50", (ws_id,))]},
        # why it can no longer be approved as things are now; asked again, and acted on, when somebody approves
        "still": broken(engine, appr, bound) if pending and not expired else None,
        "history": _history(engine, appr, bound),
        "decided_by": appr.get("decided_by_name"),
        # why this result is read first although its agent delivers without a reading (desk_engine.studio.figures)
        "held": (context or {}).get("held") if kind == REVIEW else None,
        # a team's report, and for a decision in the middle of its plan the step of the plan it is, which of the
        # three it asks for, and the steps that wait for it, by what each is (the interface names them)
        "team": team, "checkpoint": part, "asks": asked_of.kind if asked_of is not None else None,
        "next": _waiting_for(engine, run, part, lang) if part else [],
    }
    if kind == REVIEW and pending:
        # what the check of the result's figures found, said where the result is read and before anybody decides:
        # the ones found in nothing the agent read, or None when no check is kept with the result
        out["figures"] = figures.of_run(engine, run)
    if whole and team:
        # a team calls nothing itself: what its report rests on is what its steps called, each under its step
        out["evidence"] = {"calls": engine.studio.teams.calls_seen(run, lang, until=appr["created_at"], checkpoint=part),
                           "figures": figures.of_run(engine, run) if pending else None}
    elif whole:
        seen = activity.of_run(engine, run, lang, until=appr["created_at"])
        out["evidence"] = {"calls": seen["calls"], "figures": seen["figures"] if kind == REVIEW else None}
    return out


def _waiting_for(engine: Engine, run: dict[str, Any], step_id: str, lang: str | None) -> list[dict[str, Any]]:
    """The steps of a team's plan that wait for this one, as what each is and nothing of any result. ``name`` is
    what a step goes by where it has a name of its own: the heading a person gave it, its agent's name as it was
    when the run began, the data it reads or the ability it calls, in the reader's language. A reading, an approval
    or a telling with no heading has none, and the interface says what it is."""
    plan = plan_of_run(run)
    context = run["context"] if isinstance(run.get("context"), dict) else loads(run.get("context"), {}) or {}
    states = (context.get("team") or {}).get("steps") or {}
    return [{"id": s.id, "kind": s.kind, "title": s.title, "agent_id": s.agent_id, "source": s.source,
             "ability": s.ability, "to": s.to,
             "name": engine.studio.teams.title(s, states.get(s.id), lang) if s.title or s.kind in RESULT_KINDS else ""}
            for s in (plan.steps if plan is not None else []) if step_id in s.needs]


def cards(engine: Engine, workspace: dict[str, Any], user_id: str, role: str, lang: str | None, *, status: str = "waiting",
          before: float | None = None, limit: int = PAGE) -> dict[str, Any]:
    """The approvals agents asked for in this workspace, newest first: those that wait, those that were decided or
    closed, or all of them."""
    limit = max(1, min(limit, PAGE_MAX))
    where = {"waiting": "a.status = 'pending'", "decided": "a.status != 'pending'"}.get(status, "1 = 1")
    rows = engine.db.all(
        "SELECT a.*, u.name AS requested_by_name, d.name AS decided_by_name FROM approvals a JOIN agent_approvals b ON "  # noqa: S608
        "b.approval_id = a.id LEFT JOIN users u ON u.id = a.requested_by LEFT JOIN users d ON d.id = a.decided_by "
        f"WHERE a.workspace_id = ? AND {where} AND a.created_at < ? ORDER BY a.created_at DESC LIMIT ?",
        (workspace["id"], before if before is not None else now() + 1, limit + 1))
    shown = [c for c in (card(engine, r, user_id, role, lang, whole=False) for r in rows[:limit]) if c is not None]
    return {"approvals": shown, "next_before": rows[limit - 1]["created_at"] if len(rows) > limit else None}


def one(engine: Engine, workspace: dict[str, Any], approval_id: str, user_id: str, role: str, lang: str | None) -> dict[str, Any]:
    shown = card(engine, _row(engine, workspace["id"], approval_id), user_id, role, lang)
    if shown is None:
        raise NotFound("Approval not found.")
    return shown


def shade(engine: Engine, rows: list[dict[str, Any]], user_id: str, role: str) -> None:
    """For the workspace's own list of approvals: says of each row whether this person may decide it, and takes
    the words out of an agent's approval for anybody who does not oversee that agent. The arguments of an agent's
    action and the summary made from them hold what the agent read with its owner's rights."""
    for r in rows:
        run = belongs(engine, r)
        if run is None:
            r["can_decide"] = role_at_least(role, "editor")
            continue
        reads = oversees(_agent(engine, r["workspace_id"], run["agent_id"]), user_id, role)
        r["agent_id"], r["run_id"], r["can_decide"] = run["agent_id"], run["id"], reads
        if not reads:
            r["summary"], r["arguments"], r["result"], r["hidden"] = SUMMARY_HIDDEN, {}, None, True


def section(engine: Engine, ws_id: str, user_id: str, role: str) -> dict[str, Any]:
    """What the section's tabs have to show: whether any agent's approval or run exists, and how many approvals
    wait for this person's decision."""
    waiting = engine.db.all("SELECT a.id, b.agent_id FROM approvals a JOIN agent_approvals b ON b.approval_id = a.id "
                            "WHERE a.workspace_id = ? AND a.status = 'pending' AND (a.expires_at IS NULL OR a.expires_at >= ?)",
                            (ws_id, now()))
    mine = sum(1 for w in waiting if oversees(_agent(engine, ws_id, w["agent_id"]), user_id, role))
    return {"approvals": engine.db.one("SELECT 1 FROM agent_approvals WHERE workspace_id = ? LIMIT 1", (ws_id,)) is not None,
            "waiting": len(waiting), "for_me": mine,
            "activity": engine.db.one("SELECT 1 FROM workflow_runs WHERE workspace_id = ? AND agent_id IS NOT NULL AND "
                                      "mode = ? LIMIT 1", (ws_id, REAL)) is not None}
