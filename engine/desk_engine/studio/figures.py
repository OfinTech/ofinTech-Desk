"""Agent Studio: a figure nothing supports is not delivered as if it were checked.

The Desk checks the figures of every finished answer (``desk_engine.agent.figures``): each is traced to what a tool
answered, to a sum worked out again from such figures, to an approved memory or to the person's own words, and one
traced to none of them is named. That check is made in the assistant's loop and kept with the answer. This module
is what an agent's run does with it, in code and whatever the agent's instructions say:

* **A result that holds such a figure does not reach anybody but the agent's owner unread.** Where the agent is set
  to deliver without a reading, the run is given a reading all the same: the step is written into the run's own
  copy of its steps, and from there it is an approval like any other of an agent's (``review``). The same when no
  check is kept with the result at all: what could not be checked is not passed on as if it had been.
* **Whoever reads the result is told.** The run gives the count of its figures and the ones found in nothing to
  everybody it gives the result to, and a message that leaves by e-mail or a chat app ends with the same sentence.
* **A figure from memory is named as that.** A figure found in a memory the run was told, and in nothing it read,
  is traced: a person approved that memory. It is listed apart for the same readers, because it was not read from
  the books in this run.

It does not judge whether a figure is right. A figure that is named here may be correct and come from somewhere the
check does not read; a person decides. And it changes no figure: the result is delivered as it was written or not
at all.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..db import loads
from .compile import DELIVER, REVIEW, REVIEW_MESSAGE, REVIEW_NAME, WORK

if TYPE_CHECKING:
    from ..app import Engine

NOT_TRACED, NOT_CHECKED = "figures_not_traced", "figures_not_checked"
REASONS = (NOT_TRACED, NOT_CHECKED)
WORDS = {
    NOT_TRACED: "The result holds figures that were not found in what the agent read, so it waits to be read before "
                "it is delivered.",
    NOT_CHECKED: "The figures of the result could not be checked, so it waits to be read before it is delivered.",
}
SHOWN = 50                 # how many figures are named; the count says how many there were
FIGURE_CHARS = 60

# What a message that leaves by e-mail or a chat app ends with, in the reader's language. The interface says the
# same in its own words where the result is read in the app (ui/src/pages/studio).
NOTICE = {
    "en": "Checked by the Desk: these figures were not found in anything the agent read: {list}. Check them before "
          "relying on them.",
    "ar": "تحقّق Desk: هذه الأرقام لم يُعثر عليها في أي مما قرأه الوكيل: {list}. راجعها قبل الاعتماد عليها.",
    "es": "Comprobado por Desk: estas cifras no se encontraron en nada de lo que leyó el agente: {list}. "
          "Compruébalas antes de fiarte de ellas.",
    "fr": "Vérifié par Desk : ces chiffres sont introuvables dans ce que l’agent a lu : {list}. Vérifiez-les avant "
          "de vous y fier.",
}
UNCHECKED_NOTICE = {
    "en": "Checked by the Desk: the figures of this result could not be checked against what the agent read.",
    "ar": "تحقّق Desk: تعذّر التحقق من أرقام هذه النتيجة مقابل ما قرأه الوكيل.",
    "es": "Comprobado por Desk: las cifras de este resultado no se pudieron comprobar con lo que leyó el agente.",
    "fr": "Vérifié par Desk : les chiffres de ce résultat n’ont pas pu être vérifiés avec ce que l’agent a lu.",
}


def of_thread(engine: Engine, thread_id: str | None) -> dict[str, Any] | None:
    """What the check found in the last finished answer of a conversation: how many figures it holds and the ones
    traced to nothing. None when the conversation has no finished answer or the answer carries no check."""
    if not thread_id:
        return None
    rows = engine.db.all("SELECT payload FROM messages WHERE thread_id = ? AND role = 'assistant' ORDER BY created_at "
                         "DESC, rowid DESC LIMIT 20", (thread_id,))
    for r in rows:
        p = loads(r["payload"], {}) or {}
        if p.get("tool_calls") or p.get("incomplete"):
            continue
        if not isinstance(p.get("figure_provenance"), list) or not isinstance(p.get("unverified_figures"), list):
            return None
        # a figure that was only said in an earlier conversation has no source either. An agent's search reads
        # no conversation, so there is none; were there ever one, it is named with the ones found in nothing
        said = p.get("said_figures") if isinstance(p.get("said_figures"), list) else []
        named = [str(f)[:FIGURE_CHARS] for f in [*p["unverified_figures"], *said]]
        return {"in_result": len(p["figure_provenance"]), "not_traced": named[:SHOWN], "not_traced_count": len(named)} \
            | from_memory(p["figure_provenance"])
    return None


def from_memory(provenance: Any) -> dict[str, list[str]]:
    """The figures of a result that the check found in a memory the run was told and in nothing the run read, as
    what is added to the check's findings: ``from_memory``, and nothing where there are none. They are traced,
    since a person approved the memory; they are named apart all the same, because nobody read them from the books
    in this run and a memory may be out of date."""
    found = [str(f.get("figure"))[:FIGURE_CHARS] for f in provenance or []
             if isinstance(f, dict) and f.get("source") == "memory" and f.get("figure") is not None]
    return {"from_memory": list(dict.fromkeys(found))[:SHOWN]} if found else {}


def of_run(engine: Engine, run: dict[str, Any]) -> dict[str, Any] | None:
    """The same for a run: the check of the result its own step last produced."""
    context = run["context"] if isinstance(run.get("context"), dict) else loads(run.get("context"), {}) or {}
    work = (context.get("steps") or {}).get(WORK) or {}
    if work.get("checked"):
        # a team's report: what the checks of its steps' results found, taken together (``teams.figures``)
        return work.get("figures")
    return of_thread(engine, work.get("thread_id"))


def why_read(found: dict[str, Any] | None) -> str | None:
    """Why a result has to be read by a person before it goes to others, or None when the check found nothing."""
    if found is None:
        return NOT_CHECKED
    return NOT_TRACED if found["not_traced_count"] else None


def with_a_reading(steps: list[dict[str, Any]], index: int) -> list[dict[str, Any]] | None:
    """The steps of a run with a reading put in after the step at ``index``, where the next step would deliver the
    result to anybody but the agent's owner without one. None when nothing has to be added."""
    after = steps[index + 1] if index + 1 < len(steps) else None
    if after is None or after.get("id") != DELIVER or after.get("type") != "notify" or after.get("recipients") == "me":
        return None
    reading = {"id": REVIEW, "type": "approval", "name": REVIEW_NAME, "message": REVIEW_MESSAGE}
    return [*steps[:index + 1], reading, *steps[index + 1:]]


def notice(found: dict[str, Any] | None, lang: str | None) -> str:
    """The sentence a delivered message ends with: the figures found in nothing, or that no check could be made.
    Nothing when every figure was found."""
    lang = lang if lang in NOTICE else "en"
    if found is None:
        return UNCHECKED_NOTICE[lang]
    if not found["not_traced_count"]:
        return ""
    named = ", ".join(found["not_traced"])
    more = found["not_traced_count"] - len(found["not_traced"])
    return NOTICE[lang].format(list=named + (f" (+{more})" if more > 0 else ""))
