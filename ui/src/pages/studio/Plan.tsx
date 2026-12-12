// Agent Studio: a team's plan. The list a person writes it in (each step one of their own agents, or a reading by a
// person; what each waits for; when it runs; what the plan does when it does not finish), the same plan in plain
// words, and how the plan of one run stands, step by step.
//
// The engine decides what a plan may be and carries it out (docs/agent-studio/08-workflow-engine.md). The form keeps
// a person from writing what could not be kept: a step waits only for steps above it, so a plan written here cannot
// go round in a circle, and a condition is only about a step that ends before the one it belongs to.
import { type ReactNode } from "react";
import { fmtDateTime, fmtNumber } from "../../lib/format";
import { tr } from "../../lib/i18n";
import { Field, Icon } from "../../components/ui";
import {
  OUTCOMES, TEAM_LIMITS, TEAM_RUN_LIMITS, newStepId, outcomeWords, stepName, stepsBefore, teamStepReasonWords, teamStepWords, whenWords,
  type AgentSummary, type Outcome, type TeamLimits, type TeamPlan, type TeamProgress, type TeamStep,
} from "../../lib/studio";
import { filled } from "./parts";

/** The name each step of a plan goes by, for a sentence that is about one of them. */
export function planNames(plan: TeamPlan | undefined, agents: AgentSummary[]): Map<string, string> {
  const known = new Map(agents.map((a) => [a.id, a.name]));
  return new Map((plan?.steps || []).map((s, i) => [s.id, stepName(s, i, known, tr)]));
}

/** The agents a person may put into a plan of theirs: their own, that are not teams and not in the archive. */
export function offered(agents: AgentSummary[], me: string | undefined): AgentSummary[] {
  return agents.filter((a) => a.owner.id === me && a.kind !== "team" && a.state !== "archived");
}

const TAG: Record<string, string> = { done: "green", failed: "red", stopped: "", running: "amber", asking: "amber", pending: "", skipped: "" };

// ---- the list a plan is written in ---------------------------------------------------------------------------------
export function PlanEditor({ plan, set, agents, me }: { plan: TeamPlan; set: (plan: TeamPlan) => void; agents: AgentSummary[];
  me: string | undefined }): ReactNode {
  const mine = offered(agents, me);
  const known = new Map(agents.map((a) => [a.id, a]));
  const names = planNames(plan, agents);
  const steps = plan.steps;
  const full = steps.length >= TEAM_LIMITS.steps;

  /** The steps with every wait and every condition that points at a step which is not above its own taken out. */
  const tidy = (list: TeamStep[]): TeamStep[] => list.map((s, i) => {
    const above = new Set(list.slice(0, i).map((x) => x.id));
    const needs = s.needs.filter((n) => above.has(n));
    const reach = stepsBefore(list.map((x) => (x.id === s.id ? { ...x, needs } : x)), s.id);
    return { ...s, needs, when: s.when && reach?.has(s.when.step) ? s.when : null };
  });
  const write = (list: TeamStep[]) => set({ ...plan, steps: tidy(list) });
  const patch = (i: number, change: Partial<TeamStep>) => write(steps.map((s, j) => (j === i ? { ...s, ...change } : s)));
  const add = (kind: "agent" | "review") => {
    const last = steps[steps.length - 1];
    write([...steps, { id: newStepId(steps), kind, agent_id: kind === "agent" ? mine[0]?.id ?? null : null, title: "",
      needs: last ? [last.id] : [], when: null, on_error: "stop", retries: 0 }]);
  };
  const move = (i: number, by: number) => {
    const list = [...steps];
    [list[i], list[i + by]] = [list[i + by], list[i]];
    write(list);
  };
  const limit = (key: keyof TeamLimits, value: string) => {
    const n = Number(value);
    if (Number.isFinite(n)) set({ ...plan, limits: { ...plan.limits, [key]: Math.round(n) } });
  };

  return (
    <>
      <p>{tr("Each step is done by one of your own agents, with that agent's abilities and no others. A step is handed what the steps it waits for produced, and nothing else.")}</p>
      {mine.length === 0 && (
        <div className="notice warn small" role="note">{tr("You have no agents yet. A team is made of your own agents: create them first, then come back.")}{" "}
          <a href="#/agents/new">{tr("Create an agent")}</a></div>
      )}
      {steps.length === 0 ? <p className="muted">{tr("No steps yet.")}</p> : (
        <ol className="plan-steps">
          {steps.map((s, i) => {
            const above = steps.slice(0, i);
            const before = stepsBefore(steps, s.id) || new Set<string>();
            const about = above.filter((x) => before.has(x.id));
            const agent = s.agent_id ? known.get(s.agent_id) : undefined;
            const usable = !s.agent_id || mine.some((a) => a.id === s.agent_id);
            const name = names.get(s.id) || s.id;
            return (
              <li key={s.id} className="plan-step">
                <div className="spread">
                  <strong>{tr("Step {n}", { n: i + 1 })}{" · "}<span className="muted">{s.kind === "review" ? tr("A person reads") : tr("An agent does it")}</span></strong>
                  <span className="row">
                    <button type="button" className="btn ghost small" disabled={i === 0} onClick={() => move(i, -1)}
                      aria-label={tr("Move step {n} up", { n: i + 1 })}><Icon name="up" /></button>
                    <button type="button" className="btn ghost small" disabled={i === steps.length - 1} onClick={() => move(i, 1)}
                      aria-label={tr("Move step {n} down", { n: i + 1 })}><Icon name="down" /></button>
                    <button type="button" className="btn ghost small" onClick={() => write(steps.filter((_, j) => j !== i))}
                      aria-label={tr("Remove step {n}", { n: i + 1 })}><Icon name="x" /></button>
                  </span>
                </div>
                {s.kind === "review" ? (
                  <>
                    <p className="small muted">{tr("The plan waits here until the team's owner or an admin has read what the steps it waits for produced. Approving lets the plan go on; rejecting ends the run, and nothing is delivered.")}</p>
                    <Field label={tr("What is read (optional)")}>
                      <input className="input" maxLength={TEAM_LIMITS.title} value={s.title} dir="auto" onChange={(e) => patch(i, { title: e.target.value })}
                        placeholder={tr("For example: Read the reconciliation")} /></Field>
                  </>
                ) : (
                  <div className="grid2">
                    <Field label={tr("Agent")}>
                      <select className="select" value={s.agent_id || ""} onChange={(e) => patch(i, { agent_id: e.target.value || null })}>
                        {!s.agent_id && <option value="">{tr("Choose an agent")}</option>}
                        {!usable && <option value={s.agent_id || ""}>{agent ? tr("{name} (not yours to put here)", { name: agent.name }) : tr("An agent that is no longer here")}</option>}
                        {mine.map((a) => <option key={a.id} value={a.id}>{a.state === "active" ? a.name : tr("{name} (not switched on)", { name: a.name })}</option>)}
                      </select>
                    </Field>
                    <Field label={tr("Heading in the report (optional)")} hint={tr("Left empty, its result stands under the agent's name.")}>
                      <input className="input" maxLength={TEAM_LIMITS.title} value={s.title} dir="auto" onChange={(e) => patch(i, { title: e.target.value })}
                        placeholder={agent?.name || ""} /></Field>
                  </div>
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
                            onChange={() => patch(i, { needs: on ? s.needs.filter((n) => n !== x.id) : [...s.needs, x.id] })} />
                            <span>{j + 1}. <bdi>{names.get(x.id)}</bdi></span></label>
                        );
                      })}
                    </div>
                  )}
                  {above.length > 0 && s.needs.length === 0 && s.kind === "agent"
                    && <p className="xs muted">{tr("It waits for nothing, so it runs side by side with the steps before it. At most {n} steps run at once.", { n: TEAM_LIMITS.at_once })}</p>}
                </fieldset>
                {about.length > 0 && (
                  <div className="grid2">
                    <Field label={tr("When it runs")}>
                      <select className="select" value={s.when ? "if" : "always"}
                        onChange={(e) => patch(i, { when: e.target.value === "if" ? { step: about[about.length - 1].id, is: "done" } : null })}>
                        <option value="always">{tr("Whenever the steps it waits for have ended")}</option>
                        <option value="if">{tr("Only on a condition")}</option>
                      </select>
                    </Field>
                    {s.when && (
                      <Field label={tr("The step the condition is about")}>
                        <select className="select" value={s.when.step} onChange={(e) => patch(i, { when: { step: e.target.value, is: s.when?.is || "done" } })}>
                          {about.map((x) => <option key={x.id} value={x.id}>{steps.indexOf(x) + 1}. {names.get(x.id)}</option>)}
                        </select>
                      </Field>
                    )}
                    {s.when && (
                      <Field label={tr("What must be true of it")} hint={tr("The Desk answers this from what it recorded of that step, never from what an agent wrote.")}>
                        <select className="select" value={s.when.is} onChange={(e) => patch(i, { when: { step: s.when?.step || "", is: e.target.value as Outcome } })}>
                          {OUTCOMES.map((o) => <option key={o} value={o}>{outcomeWords(o, tr)}</option>)}
                        </select>
                      </Field>
                    )}
                  </div>
                )}
                {s.kind === "agent" && (
                  <div className="grid2">
                    <Field label={tr("If it does not finish")}>
                      <select className="select" value={s.on_error} onChange={(e) => patch(i, { on_error: e.target.value === "continue" ? "continue" : "stop" })}>
                        <option value="stop">{tr("The plan stops there, and nothing is delivered")}</option>
                        <option value="continue">{tr("The plan goes on without it, and the report says so")}</option>
                      </select>
                    </Field>
                    <Field label={tr("Try it again")} hint={tr("Only after a failure that may pass, such as a model that did not answer, and never when the step had already sent or changed something.")}>
                      <select className="select" value={s.retries} onChange={(e) => patch(i, { retries: Number(e.target.value) })}>
                        <option value={0}>{tr("Not at all")}</option>
                        <option value={1}>{tr("Once more")}</option>
                        <option value={2}>{tr("Twice more")}</option>
                      </select>
                    </Field>
                  </div>
                )}
                <span className="sr" role="status">{name}</span>
              </li>
            );
          })}
        </ol>
      )}
      <div className="row wrap">
        <button type="button" className="btn small" disabled={full || mine.length === 0} onClick={() => add("agent")}><Icon name="plus" />{tr("Add a step an agent does")}</button>
        <button type="button" className="btn small" disabled={full || steps.length === 0} onClick={() => add("review")}><Icon name="plus" />{tr("Add a reading by a person")}</button>
        <span className="small muted" role="status">{tr("{n} steps, {max} at most", { n: steps.length, max: TEAM_LIMITS.steps })}</span>
      </div>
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
    </>
  );
}

/** Whether what one run may use is within what the engine takes: asked before saving, where the form says it. */
export function limitsFit(limits: TeamLimits): boolean {
  return (Object.keys(TEAM_RUN_LIMITS) as (keyof TeamLimits)[]).every(
    (k) => Number.isInteger(limits[k]) && limits[k] >= TEAM_RUN_LIMITS[k][0] && limits[k] <= TEAM_RUN_LIMITS[k][1]);
}

// ---- the same plan in plain words ------------------------------------------------------------------------------------
export function PlanFacts({ plan, agents }: { plan: TeamPlan; agents: AgentSummary[] }): ReactNode {
  const names = planNames(plan, agents);
  const known = new Map(agents.map((a) => [a.id, a]));
  const called = (ids: string[]) => ids.map((id) => names.get(id) || id).join("; ");
  return (
    <>
      <div>
        <dt>{tr("The plan")}</dt>
        <dd>
          {plan.steps.length === 0 ? <span className="muted">{tr("No steps yet.")}</span> : (
            <ol className="plan-read">
              {plan.steps.map((s) => {
                const agent = s.agent_id ? known.get(s.agent_id) : undefined;
                return (
                  <li key={s.id}>
                    <strong><bdi>{names.get(s.id)}</bdi></strong>
                    {s.kind === "review" ? <div className="small">{tr("A person reads what the steps it waits for produced before the plan goes on.")}</div>
                      : <div className="small">{agent ? <>{tr("Done by the agent")}{" "}<a href={`#/agents/${agent.id}`}><bdi>{agent.name}</bdi></a>
                        {agent.state !== "active" && <>{" "}<span className="tag red">{tr("not switched on")}</span></>}</>
                        : <span className="neg">{tr("Its agent is no longer in this workspace.")}</span>}</div>}
                    <div className="small muted">
                      {s.needs.length ? filled(tr("Waits for: {names}."), { names: called(s.needs) }) : tr("Starts when the run starts.")}
                      {s.when && <>{" "}{filled(whenWords(s.when, tr), { name: names.get(s.when.step) || s.when.step })}</>}
                      {s.kind === "agent" && <>{" "}{s.on_error === "continue" ? tr("If it does not finish, the plan goes on without it.")
                        : tr("If it does not finish, the plan stops there.")}</>}
                      {s.kind === "agent" && s.retries > 0 && <>{" "}{tr("Tried again after a failure that may pass: {n} more times at most.", { n: s.retries })}</>}
                    </div>
                  </li>
                );
              })}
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

// ---- how the plan of one run stands -------------------------------------------------------------------------------------
export function PlanProgress({ team }: { team: TeamProgress }): ReactNode {
  const names = new Map(team.steps.map((s) => [s.id, s.title]));
  return (
    <div>
      <h4 className="small studio-part">{tr("The plan, step by step")}</h4>
      <ol className="plan-run">
        {team.steps.map((s) => {
          const why = s.status === "failed" || s.status === "stopped" || s.status === "skipped" ? teamStepReasonWords(s.reason, tr) : null;
          return (
            <li key={s.id}>
              <div className="spread">
                <span className="small"><bdi>{s.title}</bdi>
                  {s.attempt > 1 && <span className="muted">{" "}{tr("(try {n})", { n: s.attempt })}</span>}</span>
                <span className={`tag ${TAG[s.status] ?? ""}`}>{teamStepWords(s.status, tr)}</span>
              </div>
              {/* who does it: a link to the step's own run once there is one; its agent's name where that is not its title */}
              {s.kind === "review" ? <div className="xs muted">{tr("A person reads what has been produced so far.")}</div>
                : s.run_id && s.agent_id ? <div className="xs"><a href={`#/agents/${s.agent_id}?run=${s.run_id}`}>{filled(tr("The run of {name}"), { name: s.agent_name || "—" })}</a></div>
                  : s.agent_name && s.agent_name !== s.title ? <div className="xs muted"><bdi>{s.agent_name}</bdi></div> : null}
              {(s.when || why || (s.status === "pending" && (s.waits_for_agent || s.not_before))) && (
                <div className="xs muted">
                  {s.when && <>{filled(whenWords(s.when, tr), { name: names.get(s.when.step) || s.when.step })}{" "}</>}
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
