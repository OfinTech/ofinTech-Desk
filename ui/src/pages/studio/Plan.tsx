// Agent Studio: a team's plan. The list a person writes it in, the one form of a step that the list and the flow
// share, the same plan in plain words, what a run of it will do in order, and how the plan of one run stands.
//
// A step is one of seven things: one of the person's own agents does its work; the Desk reads a financial data
// source or uses one ability by its own code; a person reads what has been produced, or approves before the plan
// goes on; a communication of what earlier steps produced waits for approval and is then delivered; or members of
// the workspace are told a sentence the person wrote.
//
// The engine decides what a plan may be and carries it out (docs/agent-studio/08-workflow-engine.md). The form keeps
// a person from writing what could not be kept: a step waits only for steps above it, so a plan written here cannot
// go round in a circle, and a condition is only about a step that ends before the one it belongs to.
import { useCallback, useRef, useState, type ReactNode } from "react";
import { fmtDateTime, fmtNumber } from "../../lib/format";
import { tr } from "../../lib/i18n";
import { useApp } from "../../lib/app";
import { Field, Icon } from "../../components/ui";
import {
  CHECKPOINT_KINDS, COMPARISONS, MESSAGE_CHARS, OUTCOMES, RECIPIENTS, RESULT_KINDS, TEAM_LIMITS, TEAM_RUN_LIMITS, TELLING_KINDS,
  comparisonWords, emptyHistory, figureWords, historyChange, historyRedo, historyUndo, kindWords, newStepId, outcomeWords, planCatalog,
  planRows, planWaits, recipientsWords, sourceOf, stepName, stepsBefore, teamStepReasonWords, teamStepWords, tidySteps as tidy, unitWords,
  whenWords,
  type Ability, type AgentSummary, type Comparison, type Outcome, type PlanCatalog, type PlanHistory, type Recipients, type StepKind,
  type TeamLimits, type TeamPlan, type TeamProgress, type TeamStep, type When,
} from "../../lib/studio";
import { filled } from "./parts";

/** The name each step of a plan goes by, for a sentence that is about one of them. */
export function planNames(plan: TeamPlan | undefined, agents: AgentSummary[], abilities: Ability[] = []): Map<string, string> {
  const catalog = planCatalog(agents, abilities);
  return new Map((plan?.steps || []).map((s, i) => [s.id, stepName(s, i, catalog, tr)]));
}

/** The agents a person may put into a plan of theirs: their own, that are not teams and not in the archive. */
export function offered(agents: AgentSummary[], me: string | undefined): AgentSummary[] {
  return agents.filter((a) => a.owner.id === me && a.kind !== "team" && a.state !== "archived");
}

const TAG: Record<string, string> = { done: "green", failed: "red", stopped: "", running: "amber", asking: "amber", pending: "", skipped: "" };
/** The picture each kind of step goes by, in the list, in the flow and on a run. */
export const KIND_ICON: Record<StepKind, string> = { agent: "agent", data: "ledger", ability: "plug", review: "review", approval: "shield",
  message: "send", notify: "inbox" };
/** The kinds in the order they are offered, each with the words of its button. */
export const ADD_WORDS: [StepKind, () => string][] = [
  ["agent", () => tr("Add a step an agent does")], ["data", () => tr("Add financial data")], ["ability", () => tr("Add an ability")],
  ["review", () => tr("Add a reading by a person")], ["approval", () => tr("Add an approval by a person")],
  ["message", () => tr("Add a communication")], ["notify", () => tr("Add a notification")],
];

export { planRows, tidy };

/** A new step of a kind, as it stands before a person has filled it in. It waits for the step it is put after. */
export function newStep(kind: StepKind, steps: TeamStep[], after: TeamStep | undefined, mine: AgentSummary[], catalog: PlanCatalog): TeamStep {
  const first = <T,>(values: Iterable<T>): T | undefined => values[Symbol.iterator]().next().value;
  return {
    id: newStepId(steps), kind, agent_id: kind === "agent" ? mine[0]?.id ?? null : null,
    ...(kind === "data" ? { source: first(catalog.sources.keys()) ?? null } : {}),
    ...(kind === "ability" ? { ability: first([...catalog.abilities.values()].filter((a) => a.direct && !a.state))?.id ?? null } : {}),
    ...(TELLING_KINDS.includes(kind) ? { to: "me" as Recipients, text: "" } : {}),
    title: "", needs: after ? [after.id] : [], when: null, on_error: "stop", retries: 0,
  };
}

export type PlanUndo = { set: (plan: TeamPlan) => void; undo: () => void; redo: () => void; canUndo: boolean; canRedo: boolean };

/** Undo and redo for a plan (lib/studio.ts has the rules): every change made through `set` can be taken back, and
 *  going back and forth changes the plan through the same door. A plan that is replaced from elsewhere (a draft
 *  restored, another record opened) starts the history again. */
export function usePlanHistory(plan: TeamPlan | null | undefined, write: (plan: TeamPlan) => void): PlanUndo {
  const history = useRef<PlanHistory>(emptyHistory());
  const last = useRef<TeamPlan | null | undefined>(plan);
  const [, redraw] = useState(0);
  if (last.current !== plan) {
    history.current = emptyHistory();
    last.current = plan;
  }
  const put = useCallback((next: TeamPlan) => {
    last.current = next;
    write(next);
    redraw((n) => n + 1);
  }, [write]);
  const set = useCallback((next: TeamPlan) => {
    if (last.current) history.current = historyChange(history.current, last.current, next, Date.now());
    put(next);
  }, [put]);
  const undo = useCallback(() => {
    const back = last.current ? historyUndo(history.current, last.current) : null;
    if (!back) return;
    history.current = back[0];
    put(back[1]);
  }, [put]);
  const redo = useCallback(() => {
    const forth = last.current ? historyRedo(history.current, last.current) : null;
    if (!forth) return;
    history.current = forth[0];
    put(forth[1]);
  }, [put]);
  return { set, undo, redo, canUndo: history.current.past.length > 0, canRedo: history.current.future.length > 0 };
}

// ---- one step, as a form: what the list and the flow both show ----------------------------------------------------
export function StepFields({ step: s, index: i, steps, patch, agents, abilities, me }: { step: TeamStep; index: number; steps: TeamStep[];
  patch: (change: Partial<TeamStep>) => void; agents: AgentSummary[]; abilities: Ability[]; me: string | undefined }): ReactNode {
  const { ws, session } = useApp();
  const mine = offered(agents, me);
  const known = new Map(agents.map((a) => [a.id, a]));
  const catalog = planCatalog(agents, abilities);
  const names = new Map(steps.map((x, j) => [x.id, stepName(x, j, catalog, tr)]));
  const above = steps.slice(0, i);
  const before = stepsBefore(steps, s.id) || new Set<string>();
  const about = above.filter((x) => before.has(x.id));
  const agent = s.agent_id ? known.get(s.agent_id) : undefined;
  const usable = !s.agent_id || mine.some((a) => a.id === s.agent_id);
  const direct = [...catalog.abilities.values()].filter((a) => a.direct);
  const chosen = s.ability ? catalog.abilities.get(s.ability) : undefined;
  const source = s.when ? sourceOf(steps, s.when.step, catalog) : undefined;
  const asked = s.when && "figure" in s.when ? source?.figures.find((f) => f.id === (s.when as { figure: string }).figure) : undefined;
  const why = (state: string | null | undefined): string | null =>
    state === "role_too_low" ? tr("needs a higher role") : state === "ability_off" ? tr("switched off by an admin")
      : state === "sealed" ? tr("not in a sealed workspace") : state === "not_available" ? tr("nothing to read yet") : null;
  const standsOn = (id: string): Ability | undefined => abilities.find((a) => (a.sources || []).some((x) => x.id === id));
  /** What is asked of the step a condition is about: how it went, or one of the figures it read. */
  const question = (value: string, stepId: string): When => {
    if (value.startsWith("figure:")) {
      const was = s.when && "figure" in s.when ? s.when : null;
      return { step: stepId, figure: value.slice(7), op: was?.op ?? "gt", value: was?.value ?? 0 };
    }
    return { step: stepId, is: value as Outcome };
  };
  const figures = (stepId: string) => sourceOf(steps, stepId, catalog)?.figures || [];
  return (
    <>
      {s.kind === "agent" && (
        <div className="grid2">
          <Field label={tr("Agent")}>
            <select className="select" value={s.agent_id || ""} onChange={(e) => patch({ agent_id: e.target.value || null })}>
              {!s.agent_id && <option value="">{tr("Choose an agent")}</option>}
              {!usable && <option value={s.agent_id || ""}>{agent ? tr("{name} (not yours to put here)", { name: agent.name }) : tr("An agent that is no longer here")}</option>}
              {mine.map((a) => <option key={a.id} value={a.id}>{a.state === "active" ? a.name : tr("{name} (not switched on)", { name: a.name })}</option>)}
            </select>
          </Field>
          <Field label={tr("Heading in the report (optional)")} hint={tr("Left empty, its result stands under the agent's name.")}>
            <input className="input" maxLength={TEAM_LIMITS.title} value={s.title} dir="auto" onChange={(e) => patch({ title: e.target.value })}
              placeholder={agent?.name || ""} /></Field>
        </div>
      )}
      {s.kind === "data" && (
        <>
          <p className="small muted">{tr("The Desk reads this from the books by its own code, for the latest month of the ledger. No model is asked. What it reads is handed to the steps that wait for it, and a condition can ask about its figures.")}</p>
          <div className="grid2">
            <Field label={tr("Financial data")}>
              <select className="select" value={s.source || ""} onChange={(e) => patch({ source: e.target.value || null })}>
                {!s.source && <option value="">{tr("Choose what to read")}</option>}
                {s.source && !catalog.sources.has(s.source) && <option value={s.source}>{s.source}</option>}
                {[...catalog.sources.values()].map((x) => {
                  const off = why(standsOn(x.id)?.state);
                  return <option key={x.id} value={x.id}>{off ? `${x.title} (${off})` : x.title}</option>;
                })}
              </select>
            </Field>
            <Field label={tr("Heading (optional)")}>
              <input className="input" maxLength={TEAM_LIMITS.title} value={s.title} dir="auto" onChange={(e) => patch({ title: e.target.value })}
                placeholder={(s.source && catalog.sources.get(s.source)?.title) || ""} /></Field>
          </div>
        </>
      )}
      {s.kind === "ability" && (
        <>
          <p className="small muted">{tr("The Desk uses this ability by its own code, with nothing to fill in. An ability that sends or changes something with a person's approval is not offered here: give it to an agent of the plan.")}</p>
          <div className="grid2">
            <Field label={tr("Ability")}>
              <select className="select" value={s.ability || ""} onChange={(e) => patch({ ability: e.target.value || null })}>
                {!s.ability && <option value="">{tr("Choose an ability")}</option>}
                {s.ability && !direct.some((a) => a.id === s.ability) && <option value={s.ability}>{chosen?.title || s.ability}</option>}
                {direct.map((a) => {
                  const off = why(a.state);
                  return <option key={a.id} value={a.id}>{off ? `${a.title} (${off})` : a.title}</option>;
                })}
              </select>
            </Field>
            <Field label={tr("Heading (optional)")}>
              <input className="input" maxLength={TEAM_LIMITS.title} value={s.title} dir="auto" onChange={(e) => patch({ title: e.target.value })}
                placeholder={chosen?.title || ""} /></Field>
          </div>
          {chosen?.kind === "create" && <p className="small" role="note">{tr("This ability makes or changes something in the workspace. A reading or an approval by a person has to come before it in the plan, in every run.")}</p>}
        </>
      )}
      {s.kind === "review" && (
        <>
          <p className="small muted">{tr("The plan waits here until the team's owner or an admin has read what the steps it waits for produced. Approving lets the plan go on; rejecting ends the run, and nothing is delivered.")}</p>
          <Field label={tr("What is read (optional)")}>
            <input className="input" maxLength={TEAM_LIMITS.title} value={s.title} dir="auto" onChange={(e) => patch({ title: e.target.value })}
              placeholder={tr("For example: Read the reconciliation")} /></Field>
        </>
      )}
      {s.kind === "approval" && (
        <>
          <p className="small muted">{tr("The plan waits here until the team's owner or an admin approves going on. They are shown the steps that wait for this approval and what the plan has produced so far. Rejecting ends the run.")}</p>
          <Field label={tr("What is approved (optional)")}>
            <input className="input" maxLength={TEAM_LIMITS.title} value={s.title} dir="auto" onChange={(e) => patch({ title: e.target.value })}
              placeholder={tr("For example: Go ahead with the close")} /></Field>
        </>
      )}
      {TELLING_KINDS.includes(s.kind) && (
        <>
          <p className="small muted">{s.kind === "message"
            ? tr("What the steps it waits for produced is prepared for the people you choose. It is not sent until the team's owner or an admin has approved exactly what it says and whom it reaches. Only members of this workspace can be chosen.")
            : tr("The people you choose are told this sentence in the Desk. It carries nothing of any result, so it waits for nobody. Only members of this workspace can be chosen.")}</p>
          <div className="grid2">
            <Field label={s.kind === "message" ? tr("Who it is for") : tr("Who is told")}>
              <select className="select" value={s.to || "me"} onChange={(e) => patch({ to: e.target.value as Recipients })}>
                {RECIPIENTS.map((r) => <option key={r} value={r}>{recipientsWords(r, true, tr)}</option>)}
              </select>
            </Field>
            <Field label={tr("Heading (optional)")}>
              <input className="input" maxLength={TEAM_LIMITS.title} value={s.title} dir="auto" onChange={(e) => patch({ title: e.target.value })} /></Field>
          </div>
          <Field label={s.kind === "message" ? tr("Covering words (optional)") : tr("What they are told")}
            hint={tr("{n} of {max} characters", { n: (s.text || "").length, max: MESSAGE_CHARS })}>
            <textarea className="input" rows={2} maxLength={MESSAGE_CHARS} value={s.text || ""} dir="auto" onChange={(e) => patch({ text: e.target.value })}
              placeholder={s.kind === "message" ? tr("For example: For your reading before Thursday.") : tr("For example: The morning check is done.")} /></Field>
        </>
      )}
      <fieldset className="studio-rows">
        <legend>{tr("Waits for")}</legend>
        {above.length === 0 ? <p className="small muted">{tr("Nothing: it starts when the run starts.")}</p> : (
          <div className="row wrap">
            {above.map((x, j) => {
              const on = s.needs.includes(x.id);
              return (
                <label key={x.id} className="check small"><input type="checkbox" checked={on}
                  disabled={!on && s.needs.length >= TEAM_LIMITS.needs}
                  onChange={() => patch({ needs: on ? s.needs.filter((n) => n !== x.id) : [...s.needs, x.id] })} />
                  <span>{j + 1}. <bdi>{names.get(x.id)}</bdi></span></label>
              );
            })}
          </div>
        )}
        {above.length > 0 && s.needs.length === 0 && !CHECKPOINT_KINDS.includes(s.kind)
          && <p className="xs muted">{tr("It waits for nothing, so it runs side by side with the steps before it. At most {n} steps run at once.", { n: session.team_steps_at_once })}</p>}
      </fieldset>
      {about.length > 0 && (
        <div className="grid2">
          <Field label={tr("When it runs")}>
            <select className="select" value={s.when ? "if" : "always"}
              onChange={(e) => patch({ when: e.target.value === "if" ? { step: about[about.length - 1].id, is: "done" } : null })}>
              <option value="always">{tr("Whenever the steps it waits for have ended")}</option>
              <option value="if">{tr("Only on a condition")}</option>
            </select>
          </Field>
          {s.when && (
            <Field label={tr("The step the condition is about")}>
              <select className="select" value={s.when.step} onChange={(e) => patch({ when: { step: e.target.value, is: "done" } })}>
                {about.map((x) => <option key={x.id} value={x.id}>{steps.indexOf(x) + 1}. {names.get(x.id)}</option>)}
              </select>
            </Field>
          )}
          {s.when && (
            <Field label={tr("What must be true of it")} hint={tr("The Desk answers this from what it recorded of that step, never from what an agent wrote.")}>
              <select className="select" value={"figure" in s.when ? `figure:${s.when.figure}` : s.when.is}
                onChange={(e) => patch({ when: question(e.target.value, (s.when as When).step) })}>
                {OUTCOMES.map((o) => <option key={o} value={o}>{outcomeWords(o, tr)}</option>)}
                {figures(s.when.step).length > 0 && (
                  <optgroup label={tr("A figure it read")}>
                    {figures(s.when.step).map((f) => <option key={f.id} value={`figure:${f.id}`}>{figureWords(sourceOf(steps, (s.when as When).step, catalog), f.id, tr)}</option>)}
                  </optgroup>
                )}
              </select>
            </Field>
          )}
          {s.when && "figure" in s.when && (
            <div className="plan-compare">
              <Field label={tr("Compared how")}>
                <select className="select" value={s.when.op} onChange={(e) => patch({ when: { ...(s.when as When & { figure: string }), op: e.target.value as Comparison } })}>
                  {COMPARISONS.map((op) => <option key={op} value={op}>{comparisonWords(op, tr)}</option>)}
                </select>
              </Field>
              <Field label={unitWords(asked?.unit, ws.base_currency, tr) ? tr("The number, in {unit}", { unit: unitWords(asked?.unit, ws.base_currency, tr) }) : tr("The number")}>
                <input className="input" type="number" inputMode="decimal" step="any" dir="ltr" value={Number.isFinite(s.when.value) ? s.when.value : ""}
                  onChange={(e) => patch({ when: { ...(s.when as When & { figure: string }), value: e.target.value === "" ? NaN : Number(e.target.value) } })} /></Field>
            </div>
          )}
        </div>
      )}
      {!CHECKPOINT_KINDS.includes(s.kind) && (
        <div className="grid2">
          <Field label={s.kind === "message" ? tr("If it is rejected or does not go out") : tr("If it does not finish")}>
            <select className="select" value={s.on_error} onChange={(e) => patch({ on_error: e.target.value === "continue" ? "continue" : "stop" })}>
              <option value="stop">{tr("The plan stops there, and nothing is delivered")}</option>
              <option value="continue">{tr("The plan goes on without it, and the report says so")}</option>
            </select>
          </Field>
          <Field label={tr("Try it again")} hint={s.kind === "agent"
            ? tr("Only after a failure that may pass, such as a model that did not answer, and never when the step had already sent or changed something.")
            : tr("After half a minute, and then after a minute.")}>
            <select className="select" value={s.retries} onChange={(e) => patch({ retries: Number(e.target.value) })}>
              <option value={0}>{tr("Not at all")}</option>
              <option value={1}>{tr("Once more")}</option>
              <option value={2}>{tr("Twice more")}</option>
            </select>
          </Field>
        </div>
      )}
    </>
  );
}

// ---- the list a plan is written in ---------------------------------------------------------------------------------
export function PlanEditor({ plan, set, agents, abilities = [], me }: { plan: TeamPlan; set: (plan: TeamPlan) => void; agents: AgentSummary[];
  abilities?: Ability[]; me: string | undefined }): ReactNode {
  const mine = offered(agents, me);
  const catalog = planCatalog(agents, abilities);
  const names = planNames(plan, agents, abilities);
  const steps = plan.steps;
  const full = steps.length >= TEAM_LIMITS.steps;
  const write = (list: TeamStep[]) => set({ ...plan, steps: tidy(list) });
  const patch = (i: number, change: Partial<TeamStep>) => write(steps.map((s, j) => (j === i ? { ...s, ...change } : s)));
  const add = (kind: StepKind) => write([...steps, newStep(kind, steps, steps[steps.length - 1], mine, catalog)]);
  const move = (i: number, by: number) => {
    const list = [...steps];
    [list[i], list[i + by]] = [list[i + by], list[i]];
    write(list);
  };
  /** Whether a kind can be added now: an agent's step needs an agent of one's own, a reading something to read. */
  const cannot = (kind: StepKind): boolean => full || (kind === "agent" && mine.length === 0)
    || ((kind === "review" || kind === "message") && !steps.some((s) => RESULT_KINDS.includes(s.kind)))
    || (kind === "data" && abilities.length > 0 && catalog.sources.size === 0);
  return (
    <>
      <p>{tr("A step is done by one of your own agents, with that agent's abilities and no others, or by the Desk's own code, or it waits for a person. A step is handed what the steps it waits for produced, and nothing else.")}</p>
      {mine.length === 0 && (
        <div className="notice small" role="note">{tr("You have no agents of your own yet, so no step can be given to one. The Desk can still read financial data and tell people by itself.")}{" "}
          <a href="#/agents/new">{tr("Create an agent")}</a></div>
      )}
      {steps.length === 0 ? <p className="muted">{tr("No steps yet.")}</p> : (
        <ol className="plan-steps">
          {steps.map((s, i) => (
            <li key={s.id} className="plan-step">
              <div className="spread">
                <strong>{tr("Step {n}", { n: i + 1 })}{" · "}<span className="muted">{kindWords(s.kind, tr)}</span></strong>
                <span className="row">
                  <button type="button" className="btn ghost small" disabled={i === 0} onClick={() => move(i, -1)}
                    aria-label={tr("Move step {n} up", { n: i + 1 })}><Icon name="up" /></button>
                  <button type="button" className="btn ghost small" disabled={i === steps.length - 1} onClick={() => move(i, 1)}
                    aria-label={tr("Move step {n} down", { n: i + 1 })}><Icon name="down" /></button>
                  <button type="button" className="btn ghost small" onClick={() => write(steps.filter((_, j) => j !== i))}
                    aria-label={tr("Remove step {n}", { n: i + 1 })}><Icon name="x" /></button>
                </span>
              </div>
              <StepFields step={s} index={i} steps={steps} patch={(change) => patch(i, change)} agents={agents} abilities={abilities} me={me} />
              <span className="sr" role="status">{names.get(s.id) || s.id}</span>
            </li>
          ))}
        </ol>
      )}
      <div className="row wrap">
        {ADD_WORDS.map(([kind, words]) => (
          <button key={kind} type="button" className="btn small" disabled={cannot(kind)} onClick={() => add(kind)}><Icon name="plus" />{words()}</button>
        ))}
        <span className="small muted" role="status">{tr("{n} steps, {max} at most", { n: steps.length, max: TEAM_LIMITS.steps })}</span>
      </div>
      <PlanLimits plan={plan} set={set} />
    </>
  );
}

/** What one run of a plan may use, as the three numbers a person sets. */
export function PlanLimits({ plan, set }: { plan: TeamPlan; set: (plan: TeamPlan) => void }): ReactNode {
  const limit = (key: keyof TeamLimits, value: string) => {
    const n = Number(value);
    if (Number.isFinite(n)) set({ ...plan, limits: { ...plan.limits, [key]: Math.round(n) } });
  };
  return (
    <fieldset className="studio-rows plan-limits">
      <legend>{tr("What one run may use")}</legend>
      <p className="xs muted">{tr("Over every step together. A run that reaches one of these is stopped, and every step that is under way with it. Nothing is delivered.")}</p>
      <div className="grid3">
        {([["calls", tr("Calls of abilities")], ["tokens", tr("Tokens of the model")], ["minutes", tr("Minutes")]] as [keyof TeamLimits, string][]).map(([key, label]) => (
          <Field key={key} label={label} hint={tr("{least} to {most}", { least: fmtNumber(TEAM_RUN_LIMITS[key][0], 0), most: fmtNumber(TEAM_RUN_LIMITS[key][1], 0) })}>
            <input className="input" type="number" inputMode="numeric" min={TEAM_RUN_LIMITS[key][0]} max={TEAM_RUN_LIMITS[key][1]} step={1}
              value={plan.limits[key]} onChange={(e) => limit(key, e.target.value)} /></Field>
        ))}
      </div>
    </fieldset>
  );
}

/** Whether what one run may use is within what the engine takes: asked before saving, where the form says it. */
export function limitsFit(limits: TeamLimits): boolean {
  return (Object.keys(TEAM_RUN_LIMITS) as (keyof TeamLimits)[]).every(
    (k) => Number.isInteger(limits[k]) && limits[k] >= TEAM_RUN_LIMITS[k][0] && limits[k] <= TEAM_RUN_LIMITS[k][1]);
}

// ---- the same plan in plain words ------------------------------------------------------------------------------------
/** What one step does, as a sentence under its name. */
function StepSays({ step: s, catalog, known, mine }: { step: TeamStep; catalog: PlanCatalog; known: Map<string, AgentSummary>; mine: boolean }): ReactNode {
  const agent = s.agent_id ? known.get(s.agent_id) : undefined;
  switch (s.kind) {
    case "data": return <div className="small">{tr("The Desk reads this from the books by its own code. No model is asked.")}</div>;
    case "ability": return <div className="small">{catalog.abilities.get(s.ability || "")?.kind === "create"
      ? tr("The Desk uses this ability by its own code. It makes or changes something in the workspace.")
      : tr("The Desk uses this ability by its own code.")}</div>;
    case "review": return <div className="small">{tr("A person reads what the steps it waits for produced before the plan goes on.")}</div>;
    case "approval": return <div className="small">{tr("A person approves before the plan goes on to the steps that wait for it.")}</div>;
    case "message": return (
      <div className="small">{filled(tr("Prepared for: {who}. It is not sent before a person has approved it."), { who: recipientsWords(s.to || "me", mine, tr) })}
        {s.text && <blockquote className="plan-words" dir="auto">{s.text}</blockquote>}</div>
    );
    case "notify": return (
      <div className="small">{filled(tr("Told in the Desk: {who}."), { who: recipientsWords(s.to || "me", mine, tr) })}
        <blockquote className="plan-words" dir="auto">{s.text}</blockquote></div>
    );
    default: return (
      <div className="small">{agent ? <>{tr("Done by the agent")}{" "}<a href={`#/agents/${agent.id}`}><bdi>{agent.name}</bdi></a>
        {agent.state !== "active" && <>{" "}<span className="tag red">{tr("not switched on")}</span></>}</>
        : <span className="neg">{tr("Its agent is no longer in this workspace.")}</span>}</div>
    );
  }
}

/** A condition as a sentence with its names filled in. */
export function WhenSays({ when, steps, names, catalog }: { when: When; steps: { id: string; kind: string; source?: string | null }[];
  names: Map<string, string>; catalog: PlanCatalog }): ReactNode {
  const { ws } = useApp();
  if (!("figure" in when)) return filled(whenWords(when, tr), { name: names.get(when.step) || when.step });
  const source = sourceOf(steps, when.step, catalog);
  const unit = unitWords(source?.figures.find((f) => f.id === when.figure)?.unit, ws.base_currency, tr);
  const number = fmtNumber(when.value, Number.isInteger(when.value) ? 0 : 2);
  return filled(whenWords(when, tr), { figure: figureWords(source, when.figure, tr), value: unit === "%" ? `${number}%` : unit ? `${number} ${unit}` : number });
}

export function PlanFacts({ plan, agents, abilities = [], mine = true }: { plan: TeamPlan; agents: AgentSummary[]; abilities?: Ability[];
  mine?: boolean }): ReactNode {
  const names = planNames(plan, agents, abilities);
  const catalog = planCatalog(agents, abilities);
  const known = new Map(agents.map((a) => [a.id, a]));
  const called = (ids: string[]) => ids.map((id) => names.get(id) || id).join("; ");
  return (
    <>
      <div>
        <dt>{tr("The plan")}</dt>
        <dd>
          {plan.steps.length === 0 ? <span className="muted">{tr("No steps yet.")}</span> : (
            <ol className="plan-read">
              {plan.steps.map((s) => (
                <li key={s.id}>
                  <strong><bdi>{names.get(s.id)}</bdi></strong>
                  <StepSays step={s} catalog={catalog} known={known} mine={mine} />
                  <div className="small muted">
                    {s.needs.length ? filled(tr("Waits for: {names}."), { names: called(s.needs) }) : tr("Starts when the run starts.")}
                    {s.when && <>{" "}<WhenSays when={s.when} steps={plan.steps} names={names} catalog={catalog} /></>}
                    {!CHECKPOINT_KINDS.includes(s.kind) && <>{" "}{s.on_error === "continue" ? tr("If it does not finish, the plan goes on without it.")
                      : tr("If it does not finish, the plan stops there.")}</>}
                    {!CHECKPOINT_KINDS.includes(s.kind) && s.retries > 0 && <>{" "}{s.kind === "agent"
                      ? tr("Tried again after a failure that may pass: {n} more times at most.", { n: s.retries })
                      : tr("Tried again after a failure: {n} more times at most.", { n: s.retries })}</>}
                  </div>
                </li>
              ))}
            </ol>
          )}
        </dd>
      </div>
      <div>
        <dt>{tr("One run may use")}</dt>
        <dd>{tr("Calls of abilities: {calls}. Tokens of the model: {tokens}. Minutes: {minutes}.",
          { calls: fmtNumber(plan.limits.calls, 0), tokens: fmtNumber(plan.limits.tokens, 0), minutes: fmtNumber(plan.limits.minutes, 0) })}
          <div className="small muted">{tr("Over every step together. A run that reaches one of these is stopped.")}</div></dd>
      </div>
    </>
  );
}

// ---- what a run of the plan will do, in the order it will do it ---------------------------------------------------------
/** What a run will do, told in order, before anything runs: nothing here is carried out or sent anywhere. */
export function PlanPreview({ plan, agents, abilities = [], recipients, reviewed, scheduled }: { plan: TeamPlan; agents: AgentSummary[];
  abilities?: Ability[]; recipients: Recipients; reviewed: boolean; scheduled: boolean }): ReactNode {
  const { session } = useApp();
  const names = planNames(plan, agents, abilities);
  const catalog = planCatalog(agents, abilities);
  const rows = planRows(plan.steps);
  if (!rows.length) return <p className="small muted">{plan.steps.length ? tr("The steps wait for each other in a way that has no beginning, so there is nothing to show yet.") : tr("No steps yet.")}</p>;
  const waits = planWaits(plan.steps) + (reviewed ? 1 : 0);
  return (
    <div className="plan-preview">
      <p className="small muted">{tr("This is what one run would do, in order. Nothing is run or sent by looking at it.")}</p>
      <ol className="plan-read">
        <li><span className="small">{scheduled ? tr("It starts on its timetable, or when you press Run now.") : tr("It starts when you press Run now.")}</span></li>
        {rows.map((row, i) => (
          <li key={i}>
            <span className="small">{row.length > 1 ? tr("At the same time, {n} at most:", { n: session.team_steps_at_once }) : tr("Then:")}</span>
            <ul className="plan-preview-row">
              {row.map((s) => (
                <li key={s.id} className="small">
                  <Icon name={KIND_ICON[s.kind]} size={14} />{" "}<strong><bdi>{names.get(s.id)}</bdi></strong>{" "}
                  <span className="muted">{kindWords(s.kind, tr)}{"."}</span>
                  {s.when && <>{" "}<WhenSays when={s.when} steps={plan.steps} names={names} catalog={catalog} />{" "}{tr("Otherwise it is left out.")}</>}
                  {(CHECKPOINT_KINDS.includes(s.kind) || s.kind === "message") && <>{" "}<span className="tag amber">{tr("waits for a person")}</span></>}
                </li>
              ))}
            </ul>
          </li>
        ))}
        <li><span className="small">{filled(reviewed ? tr("At the end the Desk puts the report together. A person reads it first, and then it is delivered: {who}.")
          : tr("At the end the Desk puts the report together and delivers it: {who}."), { who: recipientsWords(recipients, true, tr) })}</span></li>
      </ol>
      <p className="small muted" role="status">{waits === 0 ? tr("A run of this plan waits for nobody.")
        : waits === 1 ? tr("A run of this plan waits for a person once at most.")
          : tr("A run of this plan waits for a person {n} times at most.", { n: waits })}</p>
    </div>
  );
}

// ---- how the plan of one run stands ---------------------------------------------------------------------------------
export function PlanProgress({ team, abilities = [], teamId }: { team: TeamProgress; abilities?: Ability[]; teamId?: string }): ReactNode {
  const catalog = planCatalog([], abilities);
  const named = (s: TeamProgress["steps"][number], i: number): string => s.title || stepName({ ...s, title: "" }, i, catalog, tr);
  const names = new Map(team.steps.map((s, i) => [s.id, named(s, i)]));
  return (
    <div>
      <h4 className="small studio-part">{tr("The plan, step by step")}</h4>
      <ol className="plan-run">
        {team.steps.map((s, i) => {
          const why = s.status === "failed" || s.status === "stopped" || s.status === "skipped" ? teamStepReasonWords(s.reason, tr) : null;
          const own = RESULT_KINDS.includes(s.kind) && s.kind !== "agent" || TELLING_KINDS.includes(s.kind);       // a step the Desk did by itself
          return (
            <li key={s.id}>
              <div className="spread">
                <span className="small"><bdi>{names.get(s.id)}</bdi>
                  {s.attempt > 1 && <span className="muted">{" "}{tr("(try {n})", { n: s.attempt })}</span>}</span>
                <span className={`tag ${TAG[s.status] ?? ""}`}>{teamStepWords(s.status, tr)}</span>
              </div>
              {/* who does it: a link to the step's own run once there is one; its agent's name where that is not its title */}
              {s.kind === "review" ? <div className="xs muted">{tr("A person reads what has been produced so far.")}</div>
                : s.kind === "approval" ? <div className="xs muted">{tr("A person approves before the plan goes on.")}</div>
                  : s.kind === "message" && s.status === "asking" ? <div className="xs muted">{tr("It waits for a person to approve what it says and whom it reaches.")}</div>
                  : s.run_id && s.agent_id ? <div className="xs"><a href={`#/agents/${s.agent_id}?run=${s.run_id}`}>{filled(tr("The run of {name}"), { name: s.agent_name || "—" })}</a></div>
                    : own ? <div className="xs muted">{kindWords(s.kind, tr)}{"."}
                      {/* a step the Desk did by itself is a run of the team with one step, which can be opened */}
                      {s.run_id && teamId && <>{" "}<a href={`#/agents/${teamId}?run=${s.run_id}`}>{tr("Open this step")}</a></>}</div>
                      : s.agent_name && s.agent_name !== s.title ? <div className="xs muted"><bdi>{s.agent_name}</bdi></div> : null}
              {(s.when || why || (s.status === "pending" && (s.waits_for_agent || s.not_before))) && (
                <div className="xs muted">
                  {s.when && <><WhenSays when={s.when} steps={team.steps} names={names} catalog={catalog} />{" "}</>}
                  {s.status === "pending" && s.waits_for_agent && <>{tr("It waits for its agent, which is busy with another run.")}{" "}</>}
                  {s.status === "pending" && s.not_before ? <>{filled(tr("Its next try starts at {when}."), { when: fmtDateTime(s.not_before) })}{" "}</> : null}
                  {why}
                </div>
              )}
            </li>
          );
        })}
      </ol>
      {team.used && (
        <p className="xs muted" style={{ margin: "6px 0 0" }}>
          {tr("Used so far, over every step: calls of abilities {calls} of {max_calls}; tokens {tokens} of {max_tokens}.",
            { calls: fmtNumber(team.used.calls, 0), max_calls: fmtNumber(team.limits.calls, 0), tokens: fmtNumber(team.used.tokens, 0),
              max_tokens: fmtNumber(team.limits.tokens, 0) })}{" "}
          {tr("Minutes allowed: {n}.", { n: fmtNumber(team.limits.minutes, 0) })}
        </p>
      )}
    </div>
  );
}
