// Agent Studio: the guided builder. Five steps, each one question, and at the end the agent in plain words before
// anything is saved. The same pages open an agent again to change it; every save is a new version, and saving never
// switches anything on by itself. A team is built the same way in four steps: its plan takes the place of the
// agent's own work.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { get, post, put } from "../../lib/api";
import { can, useApp, wsPath } from "../../lib/app";
import { formatLocale } from "../../lib/format";
import { N, lang, tr } from "../../lib/i18n";
import { Empty, ErrorBox, Field, Icon, Loading, PageHead, go, useAction, useLoad } from "../../components/ui";
import {
  CHANNELS, EVERY, KINDS, KIND_WORDS, LIMITS, MINUTES, MONTH_DAYS, RECIPIENTS, SENTENCE_CHARS, channelWord, choiceOf, clock, cronOf,
  draftProblems, emptyConfig, emptyTeam, grouped, matches, questionWords, readConfig, reasonWords, recipientsWords, reviewedFirst,
  rulesWords, sameConfig, scheduleWords, teamProblems, toSave, weekdayName,
  type Ability, type AbilityKind, type Agent, type AgentConfig, type Choice, type Every, type Missed, type Proposal, type Recipients,
  type Schedule, type Template,
} from "../../lib/studio";
import { PlanEditor, limitsFit, planNames } from "./Plan";
import { Facts, Problems, translated, useAgents, useCatalog } from "./parts";

type StepKey = "job" | "how" | "abilities" | "plan" | "when" | "check";
const AGENT_STEPS: [StepKey, string][] = [["job", N("The job")], ["how", N("How it works")], ["abilities", N("What it may read and do")],
  ["when", N("When it runs and who hears")], ["check", N("Check and save")]];
const TEAM_STEPS: [StepKey, string][] = [["job", N("The team")], ["plan", N("The plan")], ["when", N("When it runs and who hears")],
  ["check", N("Check and save")]];

// What a person had typed when they left the builder without saving, so that coming back does not lose it. It is
// kept in this tab's memory only: an agent's words are the workspace's business and are not written to the browser.
const unsaved = new Map<string, AgentConfig>();

type Skill = { name: string; description: string; enabled: boolean };
type Show = "all" | "chosen" | AbilityKind;

export function Builder({ id, team = false }: { id?: string; team?: boolean }): ReactNode {
  const { ws, session } = useApp();
  const key = `${ws.id}:${id || (team ? "new-team" : "new")}`;
  const blank = team ? emptyTeam : emptyConfig;
  const loaded = useLoad<Agent | null>(() => (id ? get<Agent>(wsPath(ws, `/agents/${id}`)) : Promise.resolve(null)), [ws.id, id]);
  const catalog = useCatalog();
  const skills = useLoad(() => get<Skill[]>(wsPath(ws, "/skills")), [ws.id]);
  // the agents a person can start from, in the language of the interface; asked for only where a new agent begins
  const templates = useLoad<Template[]>(() => (id || team ? Promise.resolve([]) : get<Template[]>(wsPath(ws, `/agent-templates?lang=${lang()}`))), [ws.id, id, team]);
  const [draft, setDraft] = useState<AgentConfig | null>(id ? null : unsaved.get(key) || blank());
  const [brought, setBrought] = useState(Boolean(unsaved.get(key)));    // whether the form holds what was left unsaved
  const [step, setStep] = useState(0);
  const [note, setNote] = useState("");
  const [sentence, setSentence] = useState("");
  const [proposal, setProposal] = useState<Proposal | null>(null);       // the draft on the page came from a sentence or a template
  const [chosen, setChosen] = useState("");                               // the name of the template it came from
  const { busy, run } = useAction();
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (!id || !loaded.data) return;
    const stored = readConfig(loaded.data.config);
    const kept = unsaved.get(key);
    setBrought(Boolean(kept) && !sameConfig(kept as AgentConfig, stored));
    setDraft(kept || { ...stored, responsibilities: stored.responsibilities.length ? stored.responsibilities : [""] });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded.data]);

  const original = id ? (loaded.data ? readConfig(loaded.data.config) : null) : blank();
  const isTeam = Boolean(draft?.team);
  const agents = useAgents(isTeam);                 // a plan names agents of the workspace
  const dirty = Boolean(draft && original && !sameConfig(draft, original));
  useEffect(() => {
    if (!dirty) return undefined;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); };     // closing the tab would lose what was typed
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  useEffect(() => { heading.current?.focus(); }, [step]);

  if (!can(ws, "editor")) return <div className="page"><div className="panel"><Empty title={tr("Editors create and change agents")}>
    {tr("You can read every agent of this workspace in Agent Studio.")}</Empty></div></div>;
  if (loaded.error) return <div className="page"><ErrorBox error={loaded.error} /></div>;
  if (!draft || (id && !loaded.data)) return <div className="page"><Loading /></div>;
  const agent = loaded.data || null;
  if (agent && !agent.can.edit) return <div className="page"><div className="panel"><Empty title={tr("This agent cannot be changed here")}
    action={<button className="btn" onClick={() => go(`agents/${agent.id}`)}>{tr("Back to the agent")}</button>}>
    {agent.state === "archived" ? tr("This agent is in the archive. Take it out of the archive first.")
      : tr("Only the agent's owner changes it. You can make a copy, and the copy is yours.")}</Empty></div></div>;

  const abilities = catalog.data || [];
  const STEPS = isTeam ? TEAM_STEPS : AGENT_STEPS;
  const at = STEPS[Math.min(step, STEPS.length - 1)][0];
  const issues = isTeam ? teamProblems(draft, agents.data || [], session.user?.id) : draftProblems(draft, abilities);
  const has = (field: string) => issues.some((p) => p.field === field);
  const braces = (...words: string[]) => words.some((w) => w.includes("{{"));
  // which steps still have something to finish, so the list of steps can say so
  const unfinished: Record<StepKey, boolean> = {
    job: has("name") || has("responsibilities") || braces(draft.name, draft.description, ...draft.responsibilities),
    how: braces(draft.instructions), abilities: has("abilities"), plan: has("team") || !limitsFit(draft.team?.limits || { calls: 1, tokens: 10000, minutes: 5 }),
    when: false, check: false };
  // what the engine would not keep even as a draft: a team with no step, a step with no agent, a limit out of its range
  const keepable = !draft.team || (draft.team.steps.length > 0 && limitsFit(draft.team.limits)
    && draft.team.steps.every((s) => s.kind === "review" || Boolean(s.agent_id)));
  const stepNames = planNames(draft.team, agents.data || []);
  const set = (patch: Partial<AgentConfig>) => {
    const next = { ...draft, ...patch };
    unsaved.set(key, next);
    setDraft(next);
  };
  const back = () => go(agent ? `agents/${agent.id}` : "agents");

  /** A draft from the sentence. It replaces what is in the form and saves nothing: the person reads every step. */
  async function propose() {
    const out = await run(() => translated(post<Proposal>(wsPath(ws, "/agent-drafts"), { sentence: sentence.trim(), lang: lang() })));
    if (!out) return;
    const proposed = readConfig(out.config);
    set({ ...proposed, responsibilities: proposed.responsibilities.length ? proposed.responsibilities : [""] });
    setProposal(out);
    setStep(0);
  }

  /** A template as a draft. Like a proposal, it fills in the form and saves nothing. */
  async function start(template: Template) {
    const out = await run(() => translated(get<Proposal>(wsPath(ws, `/agent-templates/${template.id}?lang=${lang()}`))));
    if (!out) return;
    const filled = readConfig(out.config);
    set({ ...filled, responsibilities: filled.responsibilities.length ? filled.responsibilities : [""] });
    setChosen(template.name);
    setProposal(out);
    setStep(0);
  }

  async function save(switchOn: boolean) {
    const config = toSave(draft as AgentConfig);
    const path = wsPath(ws, "/agents");
    const saved = await run(() => translated(agent ? put<Agent>(`${path}/${agent.id}`, { config, note: note.trim() }) : post<Agent>(path, { config })),
      switchOn ? undefined : tr("Saved"));
    if (!saved) return;
    unsaved.delete(key);
    if (switchOn) await run(() => translated(post<Agent>(`${path}/${saved.id}/activate`)), tr("Saved and switched on"));
    go(`agents/${saved.id}`);   // if switching on was refused, its page says what is left to finish
  }

  return (
    <div className="page studio">
      <nav className="crumbs" aria-label={tr("You are here")}>
        <span className="crumb"><a href="#/agents">{tr("Agent Studio")}</a></span>
        {agent && <span className="crumb"><span className="crumb-sep" aria-hidden="true">›</span><a href={`#/agents/${agent.id}`}><bdi>{agent.name}</bdi></a></span>}
        <span className="crumb"><span className="crumb-sep" aria-hidden="true">›</span><span aria-current="page">
          {agent ? tr("Edit") : isTeam ? tr("New team") : tr("New agent")}</span></span>
      </nav>
      <PageHead title={agent ? tr("Edit “{name}”", { name: agent.name }) : isTeam ? tr("New team") : tr("New agent")}
        sub={agent ? (isTeam ? tr("Saving makes a new version. The team goes on working as before until you switch the new version on.")
          : tr("Saving makes a new version. The agent goes on working as before until you switch the new version on."))
          : isTeam ? tr("Four short steps. A team is a plan of steps, each done by one of your own agents, with one report at the end. Nothing runs until you switch the team on.")
            : tr("Five short steps. Nothing runs until you switch the agent on, and you can save a draft at any step.")}
        actions={<>
          <button className="btn" onClick={() => { unsaved.delete(key); back(); }}>{tr("Cancel")}</button>
          <button className="btn" disabled={busy || !draft.name.trim() || !keepable || (Boolean(agent) && !dirty)} onClick={() => save(false)}>
            {agent ? tr("Save") : tr("Save draft")}</button>
        </>} />
      {brought && (
        <div className="notice spread studio-notice" style={{ marginBottom: 12 }}>
          <span>{tr("This is what you had typed and not saved.")}</span>
          <button className="btn small" onClick={() => {
            unsaved.delete(key); setBrought(false);
            setDraft(original ? { ...original, responsibilities: original.responsibilities.length || original.team ? original.responsibilities : [""] } : blank());
          }}>{agent ? tr("Go back to what is saved") : tr("Start again")}</button>
        </div>
      )}
      {!agent && !isTeam && !proposal && !dirty && (
        <section className="panel panel-pad stack studio-sentence" aria-labelledby="sentence-heading">
          <h2 className="h3" id="sentence-heading">{tr("Start from a sentence")}</h2>
          <Field label={tr("What should the agent do?")} hint={<>{tr("The Desk fills in the five steps from it. Nothing is saved, and you read every step before you save. You can also skip this and fill in the steps yourself.")}{" "}
            <Room used={sentence.length} max={SENTENCE_CHARS} /></>}>
            <textarea className="textarea" rows={2} maxLength={SENTENCE_CHARS} value={sentence} dir="auto" onChange={(e) => setSentence(e.target.value)}
              placeholder={tr("For example: Every Monday, list the invoices that are more than 30 days overdue and tell the finance team.")} />
          </Field>
          <div><button className="btn primary" disabled={busy || !sentence.trim()} onClick={propose}>{tr("Propose a draft")}</button></div>
        </section>
      )}
      {!agent && !isTeam && !proposal && !dirty && Boolean(templates.data?.length) && (
        <section className="panel panel-pad stack studio-sentence" aria-labelledby="templates-heading">
          <h2 className="h3" id="templates-heading">{tr("Start from a template")}</h2>
          <p className="small muted" style={{ margin: 0 }}>{tr("Each of these reads and reports; none of them sends or changes anything. Choosing one fills in the five steps. Nothing is saved, and you can change every word.")}</p>
          <ul className="studio-templates">
            {(templates.data || []).map((t) => (
              <li key={t.id}>
                <strong><bdi>{t.name}</bdi></strong>
                <span className="small">{t.description}</span>
                <div className="xs muted">
                  <span>{tr("What it may read and do")}</span>
                  <ul>{t.abilities.map((a) => <li key={a.id}>{a.title}</li>)}</ul>
                </div>
                <span className="xs muted">{scheduleWords(t.schedule, tr, formatLocale())}</span>
                {/* named with the words the button shows first, so that saying them finds it */}
                <button className="btn small" disabled={busy} onClick={() => start(t)}
                  aria-label={`${tr("Use template")}: ${t.name}`}>{tr("Use template")}</button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {proposal && (
        <section className="notice studio-proposal" aria-labelledby="proposal-heading">
          <div className="spread">
            <strong id="proposal-heading">{proposal.source === "template"
              ? tr("From the template “{name}”. Nothing is saved yet.", { name: chosen }) : tr("Proposed from your sentence. Nothing is saved yet.")}</strong>
            <button className="btn small" onClick={() => { unsaved.delete(key); setProposal(null); setDraft(emptyConfig()); setStep(0); }}>
              {proposal.source === "template" ? tr("Discard the template") : tr("Discard the proposal")}</button>
          </div>
          {proposal.source === "rules" && <p className="small">{rulesWords(proposal.why_rules, tr)}</p>}
          <p className="small" style={{ margin: "6px 0 2px" }}>{tr("Read each step. These are the things to decide:")}</p>
          <ul className="to-finish">
            {proposal.questions.map((q) => {
              const to = Math.min(Math.max(q.step, 0), STEPS.length - 1);
              return (
                <li key={q.code}>{questionWords(q, new Map(abilities.map((a) => [a.id, a.title])), tr, formatLocale())}{" "}
                  <button type="button" className="linklike small" onClick={() => setStep(to)}
                    aria-label={tr("Open step {n}: {name}", { n: to + 1, name: tr(STEPS[to][1]) })}>{tr("Open step {n}", { n: to + 1 })}</button></li>
              );
            })}
          </ul>
        </section>
      )}
      <div className="wizard">
        <ol className="wizard-steps" aria-label={tr("Steps")}>
          {STEPS.map(([name, label], i) => (
            <li key={name}>
              <button type="button" aria-current={i === step ? "step" : undefined} onClick={() => setStep(i)}>
                <span className="n" aria-hidden="true">{i + 1}</span><span>{tr(label)}</span>
                {unfinished[name] && <span className="tag amber">{tr("to finish")}</span>}
              </button>
            </li>
          ))}
        </ol>
        <div className="stack">
          <section className="panel panel-pad stack" aria-labelledby="wizard-heading">
            <h2 className="h3" id="wizard-heading" tabIndex={-1} ref={heading}>
              {tr("Step {n} of {total}: {name}", { n: step + 1, total: STEPS.length, name: tr(STEPS[Math.min(step, STEPS.length - 1)][1]) })}</h2>
            {at === "job" && <TheJob draft={draft} set={set} />}
            {at === "how" && <HowItWorks draft={draft} set={set} skills={(skills.data || []).filter((s) => s.enabled || draft.knowledge.includes(s.name))} />}
            {at === "abilities" && (catalog.loading ? <Loading /> : <><ErrorBox error={catalog.error} /><Abilities draft={draft} set={set} abilities={abilities} /></>)}
            {at === "plan" && draft.team && (agents.loading && !agents.data ? <Loading /> : <><ErrorBox error={agents.error} />
              <PlanEditor plan={draft.team} set={(plan) => set({ team: plan })} agents={agents.data || []} me={session.user?.id} /></>)}
            {at === "when" && <WhenAndWho draft={draft} set={set} />}
            {at === "check" && (
              <>
                <p className="muted">{isTeam ? tr("Read it as a colleague would. This is everything the team does: each step is one of your agents, and no step can do more than its agent may.")
                  : tr("Read it as a colleague would. This is everything the agent is, and it cannot do more than this says.")}</p>
                <Problems items={issues} abilities={abilities} steps={stepNames} />
                <Facts config={toSave(draft)} abilities={abilities} mine agents={agents.data || []} />
                {agent && <Field label={tr("What changed (optional)")} hint={tr("Kept with the version, so that later you know why it was saved.")}>
                  <input className="input" maxLength={LIMITS.note} value={note} onChange={(e) => setNote(e.target.value)} dir="auto" /></Field>}
                {agent?.state === "active" && <p className="small muted">{isTeam
                  ? tr("“Save” keeps the team working as version {n} says. “Save and switch on” puts this version to work at once.", { n: agent.active_version ?? agent.current_version })
                  : tr("“Save” keeps the agent working as version {n} says. “Save and switch on” puts this version to work at once.", { n: agent.active_version ?? agent.current_version })}</p>}
              </>
            )}
          </section>
          <div className="spread">
            <button className="btn" disabled={step === 0} onClick={() => setStep(step - 1)}>{tr("Back")}</button>
            {step < STEPS.length - 1 ? <button className="btn primary" onClick={() => setStep(step + 1)}>{tr("Next")}</button> : (
              <span className="row">
                <button className="btn" disabled={busy || !draft.name.trim() || !keepable || (Boolean(agent) && !dirty)} onClick={() => save(false)}>
                  {agent ? tr("Save") : tr("Save draft")}</button>
                <button className="btn primary" disabled={busy || issues.length > 0 || !keepable} onClick={() => save(true)}>{tr("Save and switch on")}</button>
              </span>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

type StepProps = { draft: AgentConfig; set: (patch: Partial<AgentConfig>) => void };

/** How much of a field's room is used, said only when it is nearly full. */
function Room({ used, max }: { used: number; max: number }): ReactNode {
  return used >= max * 0.8 ? <small>{tr("{n} of {max} characters", { n: used, max })}</small> : null;
}

// ---- 1. the job --------------------------------------------------------------------------------------------
function TheJob({ draft, set }: StepProps): ReactNode {
  const rows = draft.responsibilities.length ? draft.responsibilities : [""];
  const setRow = (i: number, value: string) => set({ responsibilities: rows.map((r, j) => (j === i ? value : r)) });
  if (draft.team) {
    return (
      <>
        <Field label={tr("Name")} hint={tr("What you and your colleagues will call it.")}>
          <input className="input" maxLength={LIMITS.name} value={draft.name} onChange={(e) => set({ name: e.target.value })} dir="auto"
            placeholder={tr("For example: Month-end close")} /></Field>
        <Field label={tr("What it is for, in one sentence")} hint={<>{tr("Shown next to its name wherever the team is listed.")}{" "}<Room used={draft.description.length} max={LIMITS.description} /></>}>
          <input className="input" maxLength={LIMITS.description} value={draft.description} onChange={(e) => set({ description: e.target.value })} dir="auto"
            placeholder={tr("For example: Reconciles the bank, reviews expenses and revenue, and writes the closing report.")} /></Field>
        <p className="small muted">{tr("A team does no work of its own. What it does is its plan: the next step.")}</p>
      </>
    );
  }
  return (
    <>
      <Field label={tr("Name")} hint={tr("What you and your colleagues will call it.")}>
        <input className="input" maxLength={LIMITS.name} value={draft.name} onChange={(e) => set({ name: e.target.value })} dir="auto"
          placeholder={tr("For example: Receivables follow-up")} /></Field>
      <Field label={tr("What it is for, in one sentence")} hint={<>{tr("Shown next to its name wherever the agent is listed.")}{" "}<Room used={draft.description.length} max={LIMITS.description} /></>}>
        <input className="input" maxLength={LIMITS.description} value={draft.description} onChange={(e) => set({ description: e.target.value })} dir="auto"
          placeholder={tr("For example: Every Monday, lists what customers owe us and who is late.")} /></Field>
      <fieldset className="studio-rows">
        <legend>{tr("What it is responsible for")}</legend>
        <p className="xs muted">{tr("One on each line, as you would hand the job to a colleague.")}</p>
        {rows.map((r, i) => (
          <div className="row" key={i}>
            <input className="input" maxLength={LIMITS.responsibility} value={r} onChange={(e) => setRow(i, e.target.value)} dir="auto"
              aria-label={tr("Responsibility {n}", { n: i + 1 })}
              placeholder={i === 0 ? tr("For example: List the invoices that are more than 30 days overdue, largest first.") : ""} />
            <button type="button" className="btn ghost small" disabled={rows.length === 1 && !r} aria-label={tr("Remove responsibility {n}", { n: i + 1 })}
              onClick={() => set({ responsibilities: rows.length === 1 ? [""] : rows.filter((_, j) => j !== i) })}><Icon name="x" /></button>
          </div>
        ))}
        <button type="button" className="btn small" disabled={rows.length >= LIMITS.responsibilities} onClick={() => set({ responsibilities: [...rows, ""] })}>
          <Icon name="plus" />{tr("Add a responsibility")}</button>
      </fieldset>
    </>
  );
}

// ---- 2. how it works -----------------------------------------------------------------------------------------
function HowItWorks({ draft, set, skills }: StepProps & { skills: Skill[] }): ReactNode {
  const picked = new Set(draft.knowledge);
  const full = picked.size >= LIMITS.knowledge;
  return (
    <>
      <Field label={tr("Rules it follows")} hint={<>{tr("What it must always check, what it must never do, how the result should read. Leave this empty if the responsibilities say it all.")}{" "}
        <Room used={draft.instructions.length} max={LIMITS.instructions} /></>}>
        <textarea className="textarea" rows={7} maxLength={LIMITS.instructions} value={draft.instructions} dir="auto"
          onChange={(e) => set({ instructions: e.target.value })}
          placeholder={tr("For example: Use the figures of the ledger as they are; never estimate. Say which month each figure is from. Keep the result under one page.")} />
      </Field>
      <fieldset className="studio-rows">
        <legend>{tr("Skills it follows")}</legend>
        <p className="xs muted">{tr("A skill is know-how kept under Skills: a policy, a checklist, a method. The agent reads the ones you choose each time it runs. At most {n}.", { n: LIMITS.knowledge })}</p>
        {skills.length === 0 ? <p className="small muted">{tr("No skills are switched on in this workspace.")}</p> : (
          <ul className="studio-pick">
            {skills.map((s) => (
              <li key={s.name}>
                <label className="check"><input type="checkbox" checked={picked.has(s.name)} disabled={!picked.has(s.name) && full}
                  onChange={() => set({ knowledge: picked.has(s.name) ? draft.knowledge.filter((k) => k !== s.name) : [...draft.knowledge, s.name] })} />
                  <span><span className="pick-title">{s.name}</span>
                    {!s.enabled && <>{" "}<span className="tag red">{tr("switched off")}</span></>}
                    <span className="xs muted pick-why">{s.description}</span></span></label>
              </li>
            ))}
          </ul>
        )}
      </fieldset>
    </>
  );
}

// ---- 3. what it may read and do ------------------------------------------------------------------------------
/** Whether an ability cannot be chosen at all. One that only has nothing to work with yet (no ledger, no connection)
 *  can be chosen: the agent stays a draft until it has, and its page says so. A role, a sealed workspace or an
 *  admin's switch is not the person's to change, so those are not offered. */
const blocked = (a: Ability): boolean => Boolean(a.state) && a.state !== "not_available";

function Abilities({ draft, set, abilities }: StepProps & { abilities: Ability[] }): ReactNode {
  const [typed, setTyped] = useState("");
  const [show, setShow] = useState<Show>("all");
  const picked = new Set(draft.abilities);
  const full = picked.size >= LIMITS.abilities;
  const groups = grouped(abilities, (a) => (show === "all" || (show === "chosen" ? picked.has(a.id) : a.kind === show)) && matches(a, typed));
  const toggle = (id: string) => set({ abilities: picked.has(id) ? draft.abilities.filter((x) => x !== id) : [...draft.abilities, id] });
  const gone = draft.abilities.filter((x) => abilities.length > 0 && !abilities.some((a) => a.id === x));
  const chips: [Show, string][] = [["all", tr("All")], ["chosen", tr("Chosen")], ...KINDS.map((k): [Show, string] => [k, tr(KIND_WORDS[k])])];
  return (
    <>
      <p>{tr("Choose only what the job needs. The agent cannot use anything you leave out, and it never does more than you may do yourself.")}</p>
      <div className="row wrap">
        <input className="input" style={{ maxWidth: 300 }} value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={tr("Find an ability")}
          aria-label={tr("Find an ability")} />
        <span className="small muted" role="status">{tr("{n} chosen, {max} at most", { n: picked.size, max: LIMITS.abilities })}</span>
      </div>
      <div className="row wrap" role="group" aria-label={tr("Which abilities to show")}>
        {chips.map(([key, label]) => <button type="button" key={key} className="chip" aria-pressed={show === key} onClick={() => setShow(key)}>{label}</button>)}
      </div>
      {gone.length > 0 && (
        <div className="notice warn small">{tr("These are not abilities of this Desk any more:")}{" "}
          {gone.map((x) => <button type="button" key={x} className="chip" onClick={() => toggle(x)}><code>{x}</code>{" "}<span aria-hidden="true">×</span><span className="sr">{tr("Remove")}</span></button>)}
        </div>
      )}
      {groups.length === 0 && <p className="muted">{show === "chosen" && !typed ? tr("Nothing chosen yet.") : tr("Nothing matches.")}</p>}
      {groups.map((g) => (
        <fieldset className="studio-rows" key={g.group + g.items[0].id}>
          <legend>{g.title}</legend>
          <ul className="studio-pick">
            {g.items.map((a) => {
              const on = picked.has(a.id);
              return (
                <li key={a.id}>
                  <label className="check"><input type="checkbox" checked={on} disabled={!on && (full || blocked(a))} onChange={() => toggle(a.id)} />
                    <span><span className="pick-title">{a.title}</span>
                      {a.kind !== "read" && a.kind !== "calculate" && <>{" "}<span className="tag">{tr(KIND_WORDS[a.kind])}</span></>}
                      {a.needs_approval && <>{" "}<span className="tag amber">{tr("waits for approval")}</span></>}
                      {a.state && <span className="xs muted pick-why">{reasonWords(a.state, tr)}</span>}</span></label>
                </li>
              );
            })}
          </ul>
        </fieldset>
      ))}
    </>
  );
}

// ---- 4. when it runs and who hears ---------------------------------------------------------------------------
// What "On a timetable" starts as: once a week, Monday at eight. The working week is not the same everywhere, so
// the form does not guess one.
const FIRST: Choice = { every: "week", weekday: 1, monthDay: 1, hour: 8, minute: 0, cron: "" };
const TIMES = Array.from({ length: 24 }, (_, h) => MINUTES.map((m) => clock(h, m))).flat();

function WhenAndWho({ draft, set }: StepProps): ReactNode {
  const { ws } = useApp();
  const timed = draft.schedule.type === "schedule";
  const choice = draft.schedule.type === "schedule" ? choiceOf(draft.schedule.cron) : FIRST;
  const [own, setOwn] = useState(choice.every === "custom");      // "another timetable" stays open while it is typed
  const every: Every = own ? "custom" : choice.every;
  const zone = (draft.schedule.type === "schedule" && draft.schedule.timezone) || null;
  const missed: Missed = draft.schedule.type === "schedule" && draft.schedule.missed === "skip" ? "skip" : "run";
  const write = (c: Choice) => set({ schedule: { type: "schedule", cron: cronOf(c), timezone: zone, missed } });
  const at = clock(choice.hour, choice.minute);   // a time the list does not offer (08:05, set elsewhere) is still shown as it is
  const reviewed = reviewedFirst(draft);
  const others = draft.output.recipients !== "me";
  return (
    <>
      <fieldset className="studio-rows">
        <legend>{tr("When it runs")}</legend>
        <label className="check"><input type="radio" name="when" checked={!timed} onChange={() => set({ schedule: { type: "manual" } })} />
          <span>{tr("When I start it")}<span className="xs muted pick-why">{tr("With “Run now” on its page.")}</span></span></label>
        <label className="check"><input type="radio" name="when" checked={timed} onChange={() => { setOwn(false); write(FIRST); }} />
          <span>{tr("On a timetable")}<span className="xs muted pick-why">{tr("It starts by itself at the times you set, and you can still start it by hand.")}</span></span></label>
        {timed && (
          <div className="studio-when">
            <div className="row wrap">
              <select className="select" aria-label={tr("How often")} value={every} onChange={(e) => {
                const v = e.target.value as Every;
                setOwn(v === "custom");
                write(v === "custom" ? { ...choice, every: "custom", cron: cronOf(choice) } : { ...choice, every: v });
              }}>{EVERY.map(([k, label]) => <option key={k} value={k}>{tr(label)}</option>)}</select>
              {every === "week" && <select className="select" aria-label={tr("Which day")} value={choice.weekday}
                onChange={(e) => write({ ...choice, weekday: Number(e.target.value) })}>
                {[0, 1, 2, 3, 4, 5, 6].map((d) => <option key={d} value={d}>{weekdayName(d, formatLocale())}</option>)}</select>}
              {every === "month" && <select className="select" aria-label={tr("Which day of the month")} value={choice.monthDay}
                onChange={(e) => write({ ...choice, monthDay: Number(e.target.value) })}>
                {MONTH_DAYS.map((d) => <option key={d} value={d}>{tr("Day {n}", { n: d })}</option>)}</select>}
              {every !== "custom" && (
                <select className="select" aria-label={tr("At what time")} value={at}
                  onChange={(e) => { const [h, m] = e.target.value.split(":").map(Number); write({ ...choice, hour: h, minute: m }); }}>
                  {(TIMES.includes(at) ? TIMES : [...TIMES, at].sort()).map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
              )}
            </div>
            {every === "custom" && (
              <Field label={tr("Timetable (cron)")} hint={tr("minute hour day month weekday, e.g. 0 8 * * 1 = Mondays 08:00")}>
                <input className="input code-input" dir="ltr" value={draft.schedule.type === "schedule" ? draft.schedule.cron : ""} maxLength={100}
                  onChange={(e) => set({ schedule: { type: "schedule", cron: e.target.value, timezone: zone, missed } })} /></Field>
            )}
            <NextRuns schedule={draft.schedule} />
            <p className="xs muted">{zone ? tr("Times are in {zone}.", { zone }) : tr("Times are in the workspace's time zone, {zone}.", { zone: ws.timezone })}</p>
            <fieldset className="studio-rows studio-missed">
              <legend className="small">{tr("If the Desk is off when a run is due")}</legend>
              {(["run", "skip"] as Missed[]).map((rule) => (
                <label key={rule} className="check small"><input type="radio" name="missed" checked={missed === rule}
                  onChange={() => draft.schedule.type === "schedule" && set({ schedule: { ...draft.schedule, missed: rule } })} />
                  <span>{rule === "run" ? tr("Start it once when the Desk is back") : tr("Leave it out and wait for the next time")}
                    <span className="xs muted pick-why">{rule === "run"
                      ? tr("However many of its times had passed by then, it runs once, and its page says how late it started.")
                      : tr("A run that would start five minutes late or more does not start. Its page says that it was left out.")}</span></span></label>
              ))}
            </fieldset>
          </div>
        )}
      </fieldset>
      <div className="grid2">
        <Field label={tr("Who hears the result")}>
          <select className="select" value={draft.output.recipients}
            onChange={(e) => set({ output: { ...draft.output, recipients: e.target.value as Recipients }, review: { before_delivery: null } })}>
            {RECIPIENTS.map((r) => <option key={r} value={r}>{recipientsWords(r, true, tr)}</option>)}
          </select>
        </Field>
        <fieldset className="studio-rows">
          <legend>{tr("Through")}</legend>
          <div className="row wrap">{CHANNELS.map((c) => {
            const on = draft.output.channels.includes(c);
            return (
              <label key={c} className="check small"><input type="checkbox" checked={on} disabled={on && draft.output.channels.length === 1}
                onChange={() => set({ output: { ...draft.output, channels: on ? draft.output.channels.filter((x) => x !== c) : CHANNELS.filter((x) => x === c || draft.output.channels.includes(x)) } })} />
                {channelWord(c, tr)}</label>
            );
          })}</div>
          <p className="xs muted">{tr("Only workspace members receive notifications; chat apps must be linked by each member.")}</p>
        </fieldset>
      </div>
      <label className="check"><input type="checkbox" checked={reviewed} onChange={(e) => set({ review: { before_delivery: e.target.checked } })} />
        <span>{tr("A person reads the result before it is delivered")}
          <span className="xs muted pick-why">{tr("It waits in the Inbox. Approving delivers it; rejecting sends nothing.")}</span></span></label>
      {others && !reviewed && <div className="notice warn small" role="note">{tr("The result will go to other people without anyone reading it first.")}</div>}
    </>
  );
}

/** The next times a timetable starts the agent, asked of the engine so that the page shows what will happen. */
function NextRuns({ schedule }: { schedule: Schedule }): ReactNode {
  const { ws } = useApp();
  const cron = schedule.type === "schedule" ? schedule.cron : "";
  const timezone = (schedule.type === "schedule" && schedule.timezone) || null;
  const [out, setOut] = useState<{ next?: string[]; timezone?: string; error?: string }>({});
  useEffect(() => {
    let live = true;
    setOut({});                                  // the times of the timetable before this one are not shown beside it
    const t = setTimeout(() => {
      post<{ next: string[]; timezone: string }>(wsPath(ws, "/workflows/schedule-preview"), { cron, timezone })
        .then((r) => { if (live) setOut(r); }).catch(() => { if (live) setOut({ error: tr("This is not a timetable the Desk can read.") }); });
    }, 350);
    return () => { live = false; clearTimeout(t); };
  }, [cron, timezone, ws.id]);
  if (out.error) return <p className="xs neg" role="alert">{out.error}</p>;
  if (!out.next || !out.next.length) return null;
  const when = (x: string) => new Date(x).toLocaleString(formatLocale(), { weekday: "short", day: "numeric", month: "short", hour: "2-digit",
    minute: "2-digit", hourCycle: "h23", timeZone: out.timezone });
  return <p className="xs muted">{tr("Next: {times}", { times: out.next.slice(0, 3).map(when).join("; ") })}</p>;
}
