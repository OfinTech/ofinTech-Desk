// Agent Studio: the flow. The same plan the list shows, drawn from top to bottom: where a run starts, each row of
// steps that do not wait for each other, where the plan waits for a person, and where the report goes at the end.
//
// It is another way to look at the plan and to change it, and nothing more. A block is a step of the plan; adding,
// moving or removing a block changes the plan through the same door the list uses, so the two never disagree and
// the engine is sent the same document either way. It is drawn with the app's own elements: there is no drawing
// library, and the page that holds it loads this file only when somebody opens the flow.
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { tr } from "../../lib/i18n";
import { Icon } from "../../components/ui";
import {
  CHECKPOINT_KINDS, RESULT_KINDS, TEAM_LIMITS, kindWords, planCatalog, problemWords, recipientsWords, stepName,
  type Ability, type AgentSummary, type Problem, type Recipients, type StepKind, type TeamPlan, type TeamStep,
} from "../../lib/studio";
import { ADD_WORDS, KIND_ICON, StepFields, WhenSays, newStep, offered, planRows, tidy } from "./Plan";
import { filled } from "./parts";

type Props = { plan: TeamPlan; set: (plan: TeamPlan) => void; agents: AgentSummary[]; abilities: Ability[]; me: string | undefined;
  problems: Problem[]; scheduled: string | null; recipients: Recipients; reviewed: boolean };

/** One of the three blocks every flow has and nobody adds or removes: the start, the report, the end. */
function Fixed({ icon, title, children }: { icon: string; title: string; children: ReactNode }): ReactNode {
  return (
    <div className="flow-block fixed">
      <div className="flow-head"><span className="flow-icon"><Icon name={icon} /></span><span><strong>{title}</strong>
        <span className="small muted flow-says">{children}</span></span></div>
    </div>
  );
}

/** The place between two rows where a step can be put: a line, and on it the kinds that can be added there. */
function Between({ at, open, toggle, add, cannot }: { at: number; open: boolean; toggle: () => void; add: (kind: StepKind) => void;
  cannot: (kind: StepKind) => boolean }): ReactNode {
  return (
    <div className={`flow-link${open ? " open" : ""}`}>
      <button type="button" className="btn ghost small flow-add" aria-expanded={open} onClick={toggle}
        aria-label={tr("Add a step here, after row {n}", { n: at })}><Icon name={open ? "x" : "plus"} size={14} /></button>
      {open && (
        <div className="flow-menu" role="group" aria-label={tr("What to add")}>
          {ADD_WORDS.map(([kind, words]) => (
            <button key={kind} type="button" className="btn small" disabled={cannot(kind)} onClick={() => add(kind)}>
              <Icon name={KIND_ICON[kind]} size={14} />{words()}</button>
          ))}
        </div>
      )}
    </div>
  );
}

export default function FlowEditor({ plan, set, agents, abilities, me, problems, scheduled, recipients, reviewed }: Props): ReactNode {
  const steps = plan.steps;
  const mine = offered(agents, me);
  const catalog = planCatalog(agents, abilities);
  const names = new Map(steps.map((s, i) => [s.id, stepName(s, i, catalog, tr)]));
  const place = new Map(steps.map((s, i) => [s.id, i]));
  const rows = planRows(steps);
  const [open, setOpen] = useState<string | null>(null);            // the step whose form is shown
  const [adding, setAdding] = useState<number | null>(null);        // the place a step is being added at
  const [said, setSaid] = useState("");                              // what the last change did, for a screen reader
  const focusOn = useRef<string | null>(null);
  const full = steps.length >= TEAM_LIMITS.steps;
  const write = (list: TeamStep[]) => set({ ...plan, steps: tidy(list) });
  const patch = (id: string, change: Partial<TeamStep>) => write(steps.map((s) => (s.id === id ? { ...s, ...change } : s)));

  // after a step has moved, the keyboard stays on it
  useEffect(() => {
    if (!focusOn.current) return;
    document.getElementById(`flow-${focusOn.current}`)?.focus();
    focusOn.current = null;
  });

  const cannot = (kind: StepKind): boolean => full || (kind === "agent" && mine.length === 0)
    || ((kind === "review" || kind === "message") && !steps.some((s) => RESULT_KINDS.includes(s.kind)))
    || (kind === "data" && abilities.length > 0 && catalog.sources.size === 0);
  /** A new step after a row: it waits for the last step of that row and stands right below it in the plan. */
  const addAfter = (row: number, kind: StepKind) => {
    const after = row > 0 ? rows[row - 1][rows[row - 1].length - 1] : undefined;
    const made = newStep(kind, steps, after, mine, catalog);
    const at = after ? (place.get(after.id) as number) + 1 : 0;
    write([...steps.slice(0, at), made, ...steps.slice(at)]);
    setAdding(null);
    setOpen(made.id);
    focusOn.current = made.id;
    setSaid(tr("Added: {what}.", { what: kindWords(kind, tr) }));
  };
  const move = (id: string, by: number) => {
    const i = place.get(id) as number;
    if (i + by < 0 || i + by >= steps.length) return;
    const list = [...steps];
    [list[i], list[i + by]] = [list[i + by], list[i]];
    write(list);
    focusOn.current = id;
    setSaid(tr("Moved to place {n} of {total}.", { n: i + by + 1, total: steps.length }));
  };
  const remove = (id: string) => {
    write(steps.filter((s) => s.id !== id));
    setOpen(null);
    setSaid(tr("Removed “{name}”. Undo brings it back.", { name: names.get(id) || id }));
  };
  /** On a block: Alt with an arrow moves it, Delete takes it out. Enter and Space open it, as a button does. */
  const onKey = (e: KeyboardEvent, id: string) => {
    if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
      e.preventDefault();
      move(id, e.key === "ArrowUp" ? -1 : 1);
    } else if (e.key === "Delete" && !e.altKey && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      remove(id);
    }
  };

  return (
    <div className="flow" role="group" aria-label={tr("The flow")}>
      <p className="small muted">{tr("From top to bottom, in the order a run goes. Steps in the same row do not wait for each other. Open a block to change it; with the keyboard, Alt and an arrow moves it and Delete takes it out.")}</p>
      <Fixed icon="play" title={tr("Start")}>{scheduled ? filled(tr("On its timetable: {when}. Or when you press Run now."), { when: scheduled })
        : tr("When you press Run now.")}</Fixed>
      <Between at={0} open={adding === 0} toggle={() => setAdding(adding === 0 ? null : 0)} add={(kind) => addAfter(0, kind)} cannot={cannot} />
      {steps.length > 0 && rows.length === 0 && (
        <div className="notice warn small" role="note">{tr("The steps wait for each other in a way that has no beginning. Open the list to put them right.")}</div>
      )}
      {rows.map((row, r) => (
        <div key={row.map((s) => s.id).join("+")} className="flow-level">
          <div className={`flow-row${row.length > 1 ? " many" : ""}`}>
            {row.length > 1 && <span className="xs muted flow-together">{tr("At the same time")}</span>}
            {row.map((s) => {
              const i = place.get(s.id) as number;
              const wrong = problems.filter((p) => p.name === s.id);
              const shown = open === s.id;
              return (
                <div key={s.id} className={`flow-block ${s.kind}${shown ? " open" : ""}${wrong.length ? " unfinished" : ""}`}>
                  <button type="button" id={`flow-${s.id}`} className="flow-head" aria-expanded={shown} aria-controls={`flow-form-${s.id}`}
                    onClick={() => setOpen(shown ? null : s.id)} onKeyDown={(e) => onKey(e, s.id)}>
                    <span className="flow-icon"><Icon name={KIND_ICON[s.kind]} /></span>
                    <span>
                      <span className="xs muted">{tr("Step {n}", { n: i + 1 })}{" · "}{kindWords(s.kind, tr)}</span>
                      <strong><bdi>{names.get(s.id)}</bdi></strong>
                      {s.when && <span className="small flow-when"><WhenSays when={s.when} steps={steps} names={names} catalog={catalog} /></span>}
                      {s.needs.length > 0 && <span className="xs muted">{filled(tr("Waits for: {names}."), { names: s.needs.map((n) => `${(place.get(n) ?? 0) + 1}. ${names.get(n) || n}`).join("; ") })}</span>}
                      {CHECKPOINT_KINDS.includes(s.kind) || s.kind === "message" ? <span className="tag amber">{tr("waits for a person")}</span> : null}
                      {wrong.length > 0 && <span className="tag red">{tr("to finish")}</span>}
                    </span>
                  </button>
                  {shown && (
                    <div className="flow-form stack" id={`flow-form-${s.id}`}>
                      {wrong.length > 0 && (
                        <ul className="to-finish small">{wrong.map((p, k) => <li key={`${p.code}-${k}`}>{problemWords(p, names.get(s.id), tr)}</li>)}</ul>
                      )}
                      <StepFields step={s} index={i} steps={steps} patch={(change) => patch(s.id, change)} agents={agents} abilities={abilities} me={me} />
                      <div className="row wrap">
                        <button type="button" className="btn small" disabled={i === 0} onClick={() => move(s.id, -1)}><Icon name="up" size={14} />{tr("Move up")}</button>
                        <button type="button" className="btn small" disabled={i === steps.length - 1} onClick={() => move(s.id, 1)}><Icon name="down" size={14} />{tr("Move down")}</button>
                        <button type="button" className="btn small" onClick={() => remove(s.id)}><Icon name="trash" size={14} />{tr("Remove this step")}</button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
          <Between at={r + 1} open={adding === r + 1} toggle={() => setAdding(adding === r + 1 ? null : r + 1)}
            add={(kind) => addAfter(r + 1, kind)} cannot={cannot} />
        </div>
      ))}
      <Fixed icon="docs" title={tr("The report")}>{tr("The Desk puts it together from what the steps produced. No model rewrites it.")}</Fixed>
      <div className="flow-link plain" aria-hidden="true" />
      <Fixed icon="send" title={tr("End")}>{filled(reviewed ? tr("A person reads the report first. Then it is delivered: {who}.") : tr("The report is delivered: {who}."),
        { who: recipientsWords(recipients, true, tr) })}</Fixed>
      <span className="sr" role="status" aria-live="polite">{said}</span>
    </div>
  );
}
