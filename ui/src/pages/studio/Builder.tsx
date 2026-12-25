// Agent Studio: the guided builder. Five steps, each one question, and at the end the agent in plain words before
// anything is saved. The same pages open an agent again to change it; every save is a new version, and saving never
// switches anything on by itself. A team is built the same way in four steps: its plan takes the place of the
// agent's own work.
import { useCallback, useEffect, useRef, useState, type ComponentType, type KeyboardEvent, type ReactNode } from "react";
import { ApiError, del, get, post, put } from "../../lib/api";
import { can, useApp, wsPath } from "../../lib/app";
import { fmtDateTime, formatLocale } from "../../lib/format";
import { N, lang, tr } from "../../lib/i18n";
import { Empty, ErrorBox, Field, Icon, Loading, PageHead, go, query, useAction, useLoad } from "../../components/ui";
import {
  CHANNELS, EVERY, KINDS, KIND_WORDS, LIMITS, MINUTES, MONTH_DAYS, RECIPIENTS, SENTENCE_CHARS, channelWord, choiceOf, clock, cronOf,
  draftProblems, emptyConfig, emptyTeam, grouped, matches, questionWords, readConfig, reasonWords, recipientsWords, reviewedFirst,
  rulesWords, sameConfig, scheduleWords, stepFinished, teamProblems, toSave, weekdayName,
  type Ability, type AbilityKind, type Agent, type AgentConfig, type AgentSummary, type Choice, type Every, type Missed, type Problem,
  type Proposal, type Recipients, type Schedule, type TeamPlan, type Template,
  SAVED_KINDS, savedFromAddress, savedKindWords, savedThingWords, type SavedKind, type SavedThing,
  POLICY_AGAINST, POLICY_LEFT_OUT, approvedRule, policyCheckWords, policyConflictWords, policyLeftOutWords,
  policyReadWords, policySourceWords, policyUnclearWords, rulesChars, type PolicyProposal, type PolicyReading,
  MEMORY_AGES, memoryAgeWords, memoryUse,
  AGENT_FILE, parseAgentFile, catalogFromAddress,
} from "../../lib/studio";
import { PlanEditor, PlanLimits, PlanPreview, limitsFit, planNames, usePlanHistory, type PlanUndo } from "./Plan";
import { Facts, PolicyPlace, Problems, said, translated, useAgents, useCatalog } from "./parts";

// The flow is another way to look at the plan and change it. Nobody has to open it, and its code is fetched only
// when somebody does: it is a file of its own that the app's first load does not carry.
type FlowProps = Parameters<typeof import("./Flow").default>[0];
type Loaded = { Flow: ComponentType<FlowProps> | null; failed: boolean };

/** The flow's own file, asked for when `wanted` first is true. It can fail to come: the connection, or a Desk that
 *  was updated after this page was opened, whose old files are gone. Then the page says so and the list still
 *  works; `again` asks once more. */
function useFlow(wanted: boolean): Loaded & { again: () => void } {
  const [got, setGot] = useState<Loaded>({ Flow: null, failed: false });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!wanted || got.Flow) return undefined;
    let alive = true;
    import("./Flow").then((m) => { if (alive) setGot({ Flow: m.default, failed: false }); })
      .catch(() => { if (alive) setGot({ Flow: null, failed: true }); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wanted, attempt]);
  return { ...got, again: () => { setGot({ Flow: null, failed: false }); setAttempt((n) => n + 1); } };
}

type StepKey = "job" | "how" | "abilities" | "plan" | "when" | "check";
type WorkingCopy = { slot: string; config: unknown; base_version: number | null; updated_at: number | null };
type Kept = { config: AgentConfig; base_version: number | null };

/** What is in the builder, kept with the Desk a moment after each change, so that closing the window loses nothing.
 *  It is this person's own scratch copy (the engine gives it to nobody else, and it is never a version).
 *
 *  `stored` is what was kept before this page opened (undefined until asked, null when there is none). Nothing is
 *  written or thrown away before the page has decided what the form opens on (`settled`). `keptAt` is when the Desk
 *  last took it, `behind` whether something typed has not reached the Desk yet, `error` why it could not be kept,
 *  and `forget` throws it away. Writes go one after another, so an older one never lands on a newer one. */
function useWorkingCopy(path: string, enabled: boolean, settled: boolean, draft: AgentConfig | null, dirty: boolean, baseVersion: number | null): {
  stored: WorkingCopy | null | undefined; keptAt: number | null; behind: boolean; error: string | null; forget: () => void } {
  const [stored, setStored] = useState<WorkingCopy | null | undefined>(enabled ? undefined : null);
  const [keptAt, setKeptAt] = useState<number | null>(null);
  const [behind, setBehind] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const held = useRef<string | null>(null);                    // what the Desk holds now, as it was sent; null for nothing
  const waiting = useRef<Kept | null>(null);                   // typed, and not sent yet
  const flight = useRef<Promise<unknown>>(Promise.resolve());  // the write that is under way, for the next to come after
  const after = (work: () => Promise<unknown>) => { flight.current = flight.current.then(work, work); };
  useEffect(() => {
    if (!enabled) return undefined;
    let alive = true;
    get<WorkingCopy>(path).then((copy) => {
      if (!alive) return;
      if (copy.config === null) { setStored(null); return; }    // asked, and nothing is kept
      held.current = JSON.stringify({ config: readConfig(copy.config), base_version: copy.base_version });
      setKeptAt(copy.updated_at);
      setStored(copy);
    }).catch(() => { if (alive) setStored(null); });           // it is not this person's to keep, or the Desk did not answer
    return () => { alive = false; };
  }, [path, enabled]);
  useEffect(() => {
    if (!enabled || !settled || !draft) return undefined;
    if (!dirty) {
      // back to what is saved: there is nothing to keep, so what was kept goes
      waiting.current = null;
      setBehind(false);
      if (held.current !== null) { held.current = null; setKeptAt(null); after(() => del(path).catch(() => undefined)); }
      return undefined;
    }
    const body: Kept = { config: draft, base_version: baseVersion };
    const text = JSON.stringify(body);
    if (text === held.current) { waiting.current = null; setBehind(false); return undefined; }
    waiting.current = body;
    setBehind(true);
    const timer = window.setTimeout(() => {
      waiting.current = null;
      after(() => put<{ updated_at: number }>(path, body).then((kept) => {
        held.current = text;
        setKeptAt(kept.updated_at);
        setError(null);
        if (!waiting.current) setBehind(false);                // unless something newer has been typed meanwhile
      }).catch((e: unknown) => setError(said(e))));
    }, 1200);
    return () => window.clearTimeout(timer);
  }, [draft, dirty, settled, baseVersion, path, enabled]);     // eslint-disable-line react-hooks/exhaustive-deps
  // leaving the page before the moment has passed: what was typed last is sent on the way out
  useEffect(() => () => {
    const body = waiting.current;
    if (body) put(path, body).catch(() => undefined);
  }, [path]);
  const forget = () => {
    waiting.current = null;
    held.current = null;
    setBehind(false);
    setKeptAt(null);
    setStored(null);
    after(() => del(path).catch(() => undefined));
  };
  return { stored, keptAt, behind, error, forget };
}
const AGENT_STEPS: [StepKey, string][] = [["job", N("The job")], ["how", N("How it works")], ["abilities", N("What it may read and do")],
  ["when", N("When it runs and who hears")], ["check", N("Check and save")]];
const TEAM_STEPS: [StepKey, string][] = [["job", N("The team")], ["plan", N("The plan")], ["when", N("When it runs and who hears")],
  ["check", N("Check and save")]];

// What a person had typed when they left the builder without saving, so that coming back does not lose it, with the
// version it was started from. It is kept in this tab's memory, and a moment later with the Desk (`useWorkingCopy`):
// an agent's words are the workspace's business and are not written to the browser's own storage.
const unsaved = new Map<string, AgentConfig>();
const unsavedBase = new Map<string, number | null>();
const dropUnsaved = (key: string) => { unsaved.delete(key); unsavedBase.delete(key); };
/** A stored document as the form opens it: an agent with no responsibility yet has one empty row to type into. */
const withARow = (c: AgentConfig): AgentConfig => ({ ...c, responsibilities: c.responsibilities.length || c.team ? c.responsibilities : [""] });

type Skill = { name: string; description: string; enabled: boolean };
const SAVED_SHOWN = 8;           // of each kind of saved thing, in the list a new agent can start from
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
  // what members saved in this workspace that a draft can be made from; asked for only where a new agent begins
  const savedThings = useLoad<SavedThing[]>(() => (id || team ? Promise.resolve([]) : get<SavedThing[]>(wsPath(ws, "/agent-saved"))), [ws.id, id, team]);
  // a page that shows one of them sends its reader here with it in the address: `#/agents/new?from=dashboard:…`
  const [asked] = useState(() => (id || team ? null : savedFromAddress(query().get("from"))));
  // the catalog sends its reader here with an entry in the address: `#/agents/new?catalog=…`
  const [wanted] = useState(() => (id || team ? null : catalogFromAddress(query().get("catalog"))));
  const openEntry = useRef<(entry: string) => void>(() => undefined);
  const openSaved = useRef<(thing: { kind: SavedKind; id: string }) => void>(() => undefined);
  const openedAsked = useRef(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState<AgentConfig | null>(id ? null : unsaved.get(key) || blank());
  const [brought, setBrought] = useState(Boolean(unsaved.get(key)));    // whether the form holds what was left unsaved
  const [step, setStep] = useState(0);
  const [note, setNote] = useState("");
  const [sentence, setSentence] = useState("");
  const [proposal, setProposal] = useState<Proposal | null>(null);       // the draft on the page came from a sentence or a template
  const [chosen, setChosen] = useState("");                               // the name of the template it came from
  const { busy, run } = useAction();
  const heading = useRef<HTMLHeadingElement>(null);
  const [settled, setSettled] = useState(false);                         // whether it is decided what the form opens on
  const [base, setBase] = useState<number | null | undefined>(undefined); // the version what is in the form was started from

  const original = id ? (loaded.data ? readConfig(loaded.data.config) : null) : blank();
  const isTeam = Boolean(draft?.team);
  const agents = useAgents(isTeam);                 // a plan names agents of the workspace
  const dirty = Boolean(draft && original && !sameConfig(draft, original));
  const newest = loaded.data?.current_version ?? null;
  // what was typed and not saved is kept in this tab at once, and with the Desk a moment later
  const working = useWorkingCopy(wsPath(ws, `/agent-working-copies/${id || (team ? "new-team" : "new")}`), can(ws, "editor"), settled,
    draft, dirty, base === undefined ? newest : base);
  // undo and redo of a team's plan, kept here so that going to another step of the builder and back does not lose it
  const writePlan = useRef<(plan: TeamPlan) => void>(() => undefined);
  const history = usePlanHistory(draft?.team, useCallback((plan: TeamPlan) => writePlan.current(plan), []));

  useEffect(() => {
    // The form opens on what was left unsaved, when there is any: what this tab still holds, or else what the Desk
    // kept. Decided once, when both the record and the kept copy have answered.
    if (settled || working.stored === undefined || (id && !loaded.data)) return;
    const saved = id && loaded.data ? readConfig(loaded.data.config) : blank();
    const inTab = unsaved.get(key);
    const kept = inTab || (working.stored ? readConfig(working.stored.config) : undefined);
    const typed = draft !== null && !sameConfig(draft, saved);          // somebody has started typing meanwhile
    // a team stays a team: what was kept for a new team is not opened as an agent, nor the reverse
    if (kept && !sameConfig(kept, saved) && Boolean(kept.team) === Boolean(saved.team) && (inTab || !typed)) {
      setBrought(true);
      setDraft(kept);
      setBase(inTab ? (unsavedBase.has(key) ? unsavedBase.get(key) : undefined) : working.stored?.base_version ?? null);
    } else if (id && !typed) {
      setBrought(false);
      setDraft(withARow(saved));
    }
    setSettled(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded.data, working.stored]);
  // closing the tab is asked about only while something typed has not reached the Desk
  const atRisk = dirty && (working.behind || Boolean(working.error) || !settled);
  useEffect(() => {
    if (!atRisk) return undefined;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [atRisk]);
  useEffect(() => { heading.current?.focus(); }, [step]);
  useEffect(() => {
    // Opened once, when it is decided what the form opens on, and only into an empty form: what a person had typed
    // and not saved is not replaced by a draft they asked for on another page.
    if ((!asked && !wanted) || openedAsked.current || !settled) return;
    openedAsked.current = true;
    window.history.replaceState(null, "", "#/agents/new"); // loading the page again does not ask for it a second time
    if (dirty) return;
    if (asked) openSaved.current(asked);
    else if (wanted) openEntry.current(wanted);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asked, wanted, settled]);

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
  const issues = isTeam ? teamProblems(draft, agents.data || [], session.user?.id, abilities) : draftProblems(draft, abilities);
  const has = (field: string) => issues.some((p) => p.field === field);
  const braces = (...words: string[]) => words.some((w) => w.includes("{{"));
  // which steps still have something to finish, so the list of steps can say so
  const unfinished: Record<StepKey, boolean> = {
    job: has("name") || has("responsibilities") || braces(draft.name, draft.description, ...draft.responsibilities),
    how: braces(draft.instructions, ...(draft.policy_rules || []).map((r) => r.text)), abilities: has("abilities"), plan: has("team") || !limitsFit(draft.team?.limits || { calls: 1, tokens: 10000, minutes: 5 }),
    when: false, check: false };
  // what the engine would not keep even as a draft: a team with no step, a step that does not hold what its kind
  // must name (an agent, what to read, who is told), a limit out of its range
  const keepable = !draft.team || (draft.team.steps.length > 0 && limitsFit(draft.team.limits) && draft.team.steps.every(stepFinished));
  const stepNames = planNames(draft.team, agents.data || [], abilities);
  const set = (patch: Partial<AgentConfig>) => {
    const next = { ...draft, ...patch };
    unsaved.set(key, next);
    if (!unsavedBase.has(key)) unsavedBase.set(key, base === undefined ? newest : base);
    setDraft(next);
  };
  writePlan.current = (plan) => set({ team: plan });
  // what is in the form was started from an older version than the newest one: saving it would stand above that one
  const startedFrom = base === undefined ? newest : base;
  const overtaken = Boolean(agent) && brought && startedFrom !== null && newest !== null && startedFrom < newest;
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

  /** An agent's file as a draft. Like a template, it fills in the form and saves nothing: the Desk reads the file,
   *  refuses the whole of one that holds anything but an agent's words and names, and decides what arrives ticked. */
  async function fromFile(file: File | undefined) {
    if (!file) return;
    const out = await run(async () => {
      // a file that is plainly not one is not read into the page at all
      const parsed = file.size > AGENT_FILE.chars * 4 ? null : parseAgentFile(await file.text());
      if (!parsed) throw new Error(tr("This is not an agent's file."));
      return translated(post<Proposal>(wsPath(ws, "/agent-files"), { file: parsed.document }));
    });
    if (!out) return;
    const filled = readConfig(out.config);
    set({ ...filled, responsibilities: filled.responsibilities.length ? filled.responsibilities : [""] });
    setChosen(file.name);
    setProposal(out);
    setStep(0);
  }

  /** Something a member saved as a draft. Like a template, it fills in the form and saves nothing. */
  async function fromSaved(thing: { kind: SavedKind; id: string }) {
    const out = await run(() => translated(post<Proposal>(wsPath(ws, "/agent-saved"), { kind: thing.kind, id: thing.id, lang: lang() })));
    if (!out) return;
    const filled = readConfig(out.config);
    set({ ...filled, responsibilities: filled.responsibilities.length ? filled.responsibilities : [""] });
    setProposal(out);
    setStep(0);
  }
  openSaved.current = (thing) => { void fromSaved(thing); };

  /** An entry of the catalog as a draft. Like a template, it fills in the form and saves nothing; a file of the
   *  catalog is opened as any file is, with what arrives ticked decided by the Desk. */
  async function fromCatalog(entry: string) {
    const out = await run(() => translated(get<Proposal>(wsPath(ws, `/agent-catalog/${entry}?lang=${lang()}`))));
    if (!out) return;
    const filled = readConfig(out.config);
    set({ ...filled, responsibilities: filled.responsibilities.length ? filled.responsibilities : [""] });
    setChosen(filled.name);
    setProposal(out);
    setStep(0);
  }
  openEntry.current = (entry) => { void fromCatalog(entry); };

  async function save(switchOn: boolean) {
    const config = toSave(draft as AgentConfig);
    const path = wsPath(ws, "/agents");
    const saved = await run(() => translated(agent ? put<Agent>(`${path}/${agent.id}`, { config, note: note.trim() }) : post<Agent>(path, { config })),
      switchOn ? undefined : tr("Saved"));
    if (!saved) return;
    dropUnsaved(key);
    working.forget();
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
          : isTeam ? tr("Four short steps. A team is a plan of steps with one report at the end: your own agents do some, the Desk reads the books by itself for others, and a person reads or approves where you say. Nothing runs until you switch the team on.")
            : tr("Five short steps. Nothing runs until you switch the agent on, and you can save a draft at any step.")}
        actions={<>
          <button className="btn" onClick={() => { dropUnsaved(key); working.forget(); back(); }}>{tr("Cancel")}</button>
          <button className="btn" disabled={busy || !draft.name.trim() || !keepable || (Boolean(agent) && !dirty)} onClick={() => save(false)}>
            {agent ? tr("Save") : tr("Save draft")}</button>
        </>} />
      {brought && (
        <div className="notice spread studio-notice" style={{ marginBottom: 12 }}>
          <span>{tr("This is what you had typed and not saved.")}
            {overtaken && <>{" "}{tr("You typed it when version {n} was the newest, and version {newest} has been saved since. Saving this makes a version from what you typed, without what version {newest} changed.",
              { n: startedFrom as number, newest: newest as number })}</>}</span>
          <button className="btn small" onClick={() => {
            dropUnsaved(key); working.forget(); setBrought(false); setBase(undefined);
            setDraft(original ? withARow(original) : blank());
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
      {!agent && !isTeam && !proposal && !dirty && Boolean(savedThings.data?.length) && (
        <section className="panel panel-pad stack studio-sentence" aria-labelledby="saved-heading">
          <h2 className="h3" id="saved-heading">{tr("Start from something saved here")}</h2>
          <p className="small muted" style={{ margin: 0 }}>{tr("These were saved in this workspace. Choosing one fills in the five steps for an agent that looks at the same thing. Nothing is saved, and you can change every word. The list is what was saved, by its name: nothing in it was worked out from what anybody opens or does.")}</p>
          <ul className="studio-saved">
            {SAVED_KINDS.filter((k) => (savedThings.data || []).some((s) => s.kind === k)).map((k) => (
              <li key={k}>
                <span className="small muted">{savedKindWords(k, tr)}</span>
                <ul>
                  {(savedThings.data || []).filter((s) => s.kind === k).slice(0, SAVED_SHOWN).map((s) => (
                    <li key={s.id}>
                      {/* named in full, so that saying it finds it: "The dashboard “Spend board”" */}
                      <button type="button" className="linklike" disabled={busy} onClick={() => fromSaved(s)} aria-label={savedThingWords(s, tr)}>
                        {s.kind === "kpis" || s.kind === "close" ? savedThingWords(s, tr) : <bdi>{s.name}</bdi>}</button>
                      {s.kind === "dashboard" && s.count ? <span className="xs muted"> · {tr("{n} widgets", { n: s.count })}</span> : null}
                    </li>
                  ))}
                </ul>
                {(savedThings.data || []).filter((s) => s.kind === k).length > SAVED_SHOWN && (
                  <span className="xs muted">{tr("The {n} changed last are listed.", { n: SAVED_SHOWN })}</span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      {!agent && !isTeam && !proposal && !dirty && Boolean(templates.data?.length) && (
        <section className="panel panel-pad stack studio-sentence" aria-labelledby="templates-heading">
          <h2 className="h3" id="templates-heading">{tr("Start from a template")}</h2>
          <p className="small muted" style={{ margin: 0 }}>{tr("Each of these reads and reports; none of them sends or changes anything. Choosing one fills in the five steps. Nothing is saved, and you can change every word.")}{" "}
            <a href="#/agents/catalog">{tr("See the whole catalog")}</a></p>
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
      {!agent && !isTeam && !proposal && !dirty && (
        <section className="panel panel-pad stack studio-sentence" aria-labelledby="file-heading">
          <h2 className="h3" id="file-heading">{tr("Start from a file")}</h2>
          <p className="small muted" style={{ margin: 0 }}>{tr("An agent that was taken out of a Desk as a file ({suffix}). Choosing one fills in the five steps. Nothing is saved and nothing is switched on. Whatever the file asks for, only what reads the workspace's own data or calculates arrives ticked, and the result goes to you alone until you say otherwise.", { suffix: AGENT_FILE.suffix })}</p>
          <div>
            <input ref={fileInput} type="file" accept=".json,application/json" className="hidden" aria-label={tr("Choose an agent's file")}
              onChange={(e) => { void fromFile(e.target.files?.[0]); e.target.value = ""; }} />
            <button className="btn" disabled={busy} onClick={() => fileInput.current?.click()}>{tr("Choose a file")}</button>
          </div>
        </section>
      )}
      {proposal && (
        <section className="notice studio-proposal" aria-labelledby="proposal-heading">
          <div className="spread">
            <strong id="proposal-heading">{proposal.catalog
              ? tr("From the catalog: “{name}”, by {publisher}, version {version}. Nothing is saved yet.",
                { name: chosen, publisher: proposal.catalog.publisher, version: proposal.catalog.version })
              : proposal.source === "template"
              ? tr("From the template “{name}”. Nothing is saved yet.", { name: chosen })
              : proposal.source === "file" ? tr("From the file “{name}”. Nothing is saved yet.", { name: chosen })
              : proposal.source === "saved" && proposal.from ? tr("{thing}, as a draft of an agent. Nothing is saved yet.", { thing: savedThingWords(proposal.from, tr) })
                : tr("Proposed from your sentence. Nothing is saved yet.")}</strong>
            <button className="btn small" onClick={() => { dropUnsaved(key); setProposal(null); setDraft(emptyConfig()); setStep(0); }}>
              {proposal.source === "template" ? tr("Discard the template") : proposal.source === "saved" || proposal.source === "file" ? tr("Discard the draft") : tr("Discard the proposal")}</button>
          </div>
          {proposal.source === "rules" && <p className="small">{rulesWords(proposal.why_rules, tr)}</p>}
          {proposal.source === "file" && (
            <p className="small">
              {proposal.signature === "verified" && proposal.about
                ? tr("Signed by {publisher}.", { publisher: proposal.about.publisher })
                : proposal.signature === "invalid"
                ? tr("Signature check failed.")
                : tr("Not signed.")}{" "}
              {tr("A file holds somebody else's words. What it may read and do was decided here, for you in this workspace, and not by the file. Read its rules as you would a stranger's.")}
            </p>
          )}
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
      {(working.error || (dirty && working.keptAt)) && (
        <p className={`small ${working.error ? "neg" : "muted"}`} role="status" style={{ margin: "0 0 8px" }}>
          {working.error ? tr("What you typed is not being kept: {why}", { why: working.error })
            : tr("What you typed is kept as you go, for you alone ({when}). It is not a version until you save.", { when: fmtDateTime(working.keptAt) })}</p>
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
              <ThePlan plan={draft.team} history={history} agents={agents.data || []} abilities={abilities}
                me={session.user?.id} problems={issues} draft={draft} agent={agent} /></>)}
            {at === "when" && <WhenAndWho draft={draft} set={set} />}
            {at === "check" && (
              <>
                <p className="muted">{isTeam ? tr("Read it as a colleague would. This is everything the team does. A step an agent does can do no more than that agent may, and a step the Desk does by itself does only what is written here.")
                  : tr("Read it as a colleague would. This is everything the agent is, and it cannot do more than this says.")}</p>
                <Problems items={issues} abilities={abilities} steps={stepNames} />
                <Facts config={toSave(draft)} abilities={abilities} mine agents={agents.data || []} />
                {draft.team && (
                  <details className="plan-preview-box" open>
                    <summary>{tr("What a run will do")}</summary>
                    <PlanPreview plan={toSave(draft).team as TeamPlan} agents={agents.data || []} abilities={abilities}
                      recipients={draft.output.recipients} reviewed={reviewedFirst(draft)} scheduled={draft.schedule.type === "schedule"} />
                  </details>
                )}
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
type VersionRow = { version: number; note: string | null; created_by_name: string | null; created_at: number; current: boolean; active: boolean };

/** The plan of a team as the builder shows it: written as a list or looked at as a flow, with undo and redo over
 *  both, what a run of it would do, and, for a team that was saved before, its earlier versions to start again from. */
function ThePlan({ plan, history, agents, abilities, me, problems, draft, agent }: { plan: TeamPlan; history: PlanUndo;
  agents: AgentSummary[]; abilities: Ability[]; me: string | undefined; problems: Problem[]; draft: AgentConfig; agent: Agent | null }): ReactNode {
  const { ws } = useApp();
  const [view, setView] = useState<"list" | "flow">("list");
  const flow = useFlow(view === "flow");
  const [versions, setVersions] = useState<VersionRow[] | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [took, setTook] = useState("");                         // what undo, redo or a version just did, for a screen reader
  const zone = draft.schedule.type === "schedule" ? scheduleWords(draft.schedule, tr, formatLocale()) : null;
  const undo = () => { history.undo(); setTook(tr("Taken back.")); };
  const redo = () => { history.redo(); setTook(tr("Done again.")); };
  /** Ctrl or ⌘ with Z goes back and with Shift, or Ctrl with Y, forth; inside a field the keys keep their own meaning. */
  const onKey = (e: KeyboardEvent) => {
    const field = (e.target as HTMLElement).closest("input, textarea, select");
    if (field || !(e.ctrlKey || e.metaKey) || e.altKey) return;
    const key = e.key.toLowerCase();
    if (key === "z" && !e.shiftKey && history.canUndo) { e.preventDefault(); undo(); }
    else if (((key === "z" && e.shiftKey) || key === "y") && history.canRedo) { e.preventDefault(); redo(); }
  };
  const openVersions = async () => {
    if (!agent || versions) return;
    try {
      setVersions((await get<{ versions: VersionRow[] }>(wsPath(ws, `/agents/${agent.id}/versions?limit=20`))).versions);
    } catch (e) { setFailed(said(e)); }
  };
  const startFrom = async (version: number) => {
    if (!agent) return;
    try {
      const kept = readConfig((await get<{ config: unknown }>(wsPath(ws, `/agents/${agent.id}/versions/${version}`))).config);
      if (!kept.team) return;
      history.set(kept.team);                                   // through the same door as any change, so undo brings back what was there
      setTook(tr("The plan of version {n} is in the editor. Nothing is saved.", { n: version }));
    } catch (e) { setFailed(e instanceof ApiError ? said(e) : String(e)); }
  };
  const Flow = flow.Flow;
  return (
    // eslint-disable-next-line jsx-a11y/no-static-element-interactions
    <div className="stack" onKeyDown={onKey}>
      <div className="spread wrap plan-tools">
        <div className="seg" role="group" aria-label={tr("How the plan is shown")}>
          <button type="button" aria-pressed={view === "list"} onClick={() => setView("list")}>{tr("List")}</button>
          <button type="button" aria-pressed={view === "flow"} onClick={() => setView("flow")}>{tr("Flow")}</button>
        </div>
        <span className="row">
          <button type="button" className="btn small" disabled={!history.canUndo} onClick={undo}>{tr("Undo")}</button>
          <button type="button" className="btn small" disabled={!history.canRedo} onClick={redo}>{tr("Redo")}</button>
        </span>
      </div>
      <span className="sr" role="status" aria-live="polite">{took}</span>
      {view === "list" ? <PlanEditor plan={plan} set={history.set} agents={agents} abilities={abilities} me={me} />
        : Flow ? (
          <>
            <Flow plan={plan} set={history.set} agents={agents} abilities={abilities} me={me} problems={problems} scheduled={zone}
              recipients={draft.output.recipients} reviewed={reviewedFirst(draft)} />
            <PlanLimits plan={plan} set={history.set} />
          </>
        ) : flow.failed ? (
          <div className="notice warn" role="alert">
            <p>{tr("The flow could not be loaded. The connection may have dropped, or the Desk was updated after you opened this page: reloading the page then brings the new one. The list shows the same plan and still works.")}</p>
            <div className="row wrap">
              <button type="button" className="btn small" onClick={flow.again}>{tr("Try again")}</button>
              <button type="button" className="btn small" onClick={() => window.location.reload()}>{tr("Reload the page")}</button>
            </div>
          </div>
        ) : <Loading />}
      <details className="plan-preview-box">
        <summary>{tr("What a run will do")}</summary>
        <PlanPreview plan={plan} agents={agents} abilities={abilities} recipients={draft.output.recipients} reviewed={reviewedFirst(draft)}
          scheduled={draft.schedule.type === "schedule"} />
      </details>
      {agent && (
        <details className="plan-preview-box" onToggle={(e) => { if ((e.target as HTMLDetailsElement).open) void openVersions(); }}>
          <summary>{tr("Version history")}</summary>
          <p className="small muted">{tr("Every save is a version, and none is changed afterwards. Starting from one puts its plan into the editor; nothing is saved until you save.")}</p>
          <ErrorBox error={failed} />
          {!versions ? !failed && <Loading /> : (
            <ul className="plan-versions">
              {versions.map((v) => (
                <li key={v.version} className="spread">
                  <span className="small">{tr("Version {n}", { n: v.version })}{" · "}{fmtDateTime(v.created_at)}
                    {v.created_by_name && <>{" · "}<bdi>{v.created_by_name}</bdi></>}
                    {v.active && <>{" "}<span className="tag green">{tr("switched on")}</span></>}
                    {v.note && <span className="muted">{" · "}<bdi>{v.note}</bdi></span>}</span>
                  <button type="button" className="btn small" onClick={() => void startFrom(v.version)}
                    aria-label={tr("Start from version {n}", { n: v.version })}>{tr("Start from this one")}</button>
                </li>
              ))}
            </ul>
          )}
        </details>
      )}
    </div>
  );
}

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
  // its own rules and its rules from policies are told to the agent together, and share one room
  const fromPolicies = rulesChars("", draft.policy_rules);
  return (
    <>
      <Field label={tr("Rules it follows")} hint={<>{tr("What it must always check, what it must never do, how the result should read. Leave this empty if the responsibilities say it all.")}{" "}
        <Room used={rulesChars(draft.instructions, draft.policy_rules)} max={LIMITS.instructions} /></>}>
        <textarea className="textarea" rows={7} maxLength={Math.max(draft.instructions.length, LIMITS.instructions - fromPolicies)} value={draft.instructions} dir="auto"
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
      <PolicyRules draft={draft} set={set} />
      <MemorySetting draft={draft} set={set} />
    </>
  );
}

/** What the agent's runs are told from the workspace's memory. The setting is a switch and an age: which memories
 *  there are and what they say is decided on the Memory page, by the people who saved them. */
function MemorySetting({ draft, set }: StepProps): ReactNode {
  const use = memoryUse(draft);
  const ages: (number | null)[] = [null, ...MEMORY_AGES];
  if (use.max_age_days !== null && !ages.includes(use.max_age_days)) ages.push(use.max_age_days);   // a setting made elsewhere
  return (
    <fieldset className="studio-rows studio-memory">
      <legend>{tr("Memory")}</legend>
      <p className="xs muted">{tr("What this workspace's people saved on the Memory page, each approved by a person. A run is told the ones that bear on its task. It is told nobody's personal memory, and it cannot save or change one.")}</p>
      <label className="check"><input type="checkbox" checked={use.use} onChange={(e) => set({ memory: { ...use, use: e.target.checked } })} />
        <span>{tr("Tell its runs what the workspace remembers")}</span></label>
      {use.use ? (
        <Field label={tr("How old a memory may be")} hint={tr("A memory nobody has saved or changed for longer than this is left out. It stays on the Memory page.")}>
          <select className="select" value={use.max_age_days ?? ""}
            onChange={(e) => set({ memory: { ...use, max_age_days: e.target.value ? Number(e.target.value) : null } })}>
            {ages.map((days) => <option key={days ?? "any"} value={days ?? ""}>{memoryAgeWords(days, tr)}</option>)}
          </select>
        </Field>
      ) : <p className="small muted">{tr("Its runs are told nothing from memory. A figure that only a memory holds is then named as not found in what was read.")}</p>}
    </fieldset>
  );
}

type PolicyDoc = { id: string; name: string; status: string };

/** Rules approved from a policy document of the workspace, and the place they are approved in. Reading a document
 *  answers with proposals and saves nothing. A proposal is a rule of this agent once its reader has approved it
 *  here and saved the agent, and it works from the version they then switch on. */
function PolicyRules({ draft, set }: StepProps): ReactNode {
  const { ws } = useApp();
  const docs = useLoad<PolicyDoc[]>(() => get<PolicyDoc[]>(wsPath(ws, "/documents")), [ws.id]);
  const [doc, setDoc] = useState("");
  const [reading, setReading] = useState<PolicyReading | null>(null);
  const [against, setAgainst] = useState<string[]>([]);     // the agent's own rules the reading was compared with
  const [decided, setDecided] = useState<number[]>([]);     // the proposals its reader approved or left out
  const { busy, run } = useAction();
  const rules = draft.policy_rules || [];
  const full = rules.length >= LIMITS.policyRules;
  // what is left of the room an agent's rules share, and whether one more rule would still fit in it
  const room = LIMITS.instructions - rulesChars(draft.instructions, rules);
  const fits = (p: PolicyProposal) => rulesChars(draft.instructions, [...rules, approvedRule(p)]) <= LIMITS.instructions;
  const readable = (docs.data || []).filter((d) => d.status === "indexed");
  const waiting = (reading?.rules || []).filter((p) => !decided.includes(p.n));

  async function read() {
    // what the agent already has as rules, so that a proposal that speaks of the same thing with another figure says so
    const having = [...rules.map((r) => r.text), ...draft.instructions.split("\n")].map((line) => line.trim()).filter(Boolean)
      .map((line) => line.slice(0, POLICY_AGAINST.chars)).slice(0, POLICY_AGAINST.rules);
    const out = await run(() => translated(post<PolicyReading>(wsPath(ws, "/agent-policy-rules"), { document: doc, lang: lang(), against: having })));
    if (!out) return;
    setReading(out);
    setAgainst(having);
    setDecided([]);
  }
  const approve = (p: PolicyProposal) => {
    set({ policy_rules: [...rules, approvedRule(p)] });
    setDecided([...decided, p.n]);
  };

  return (
    <fieldset className="studio-rows studio-policy">
      <legend>{tr("Rules from a policy")}</legend>
      <p className="xs muted">{tr("Rules you approved from a policy document of this workspace. Each keeps the policy and the place it is from. At most {n}.", { n: LIMITS.policyRules })}</p>
      {rules.length > 0 && (
        <ol className="studio-policy-rules">
          {rules.map((r, i) => (
            <li key={i}>
              <div className="row">
                <input className="input" maxLength={Math.min(LIMITS.responsibility, r.text.length + Math.max(0, room))} value={r.text} dir="auto"
                  onChange={(e) => set({ policy_rules: rules.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)) })}
                  aria-label={tr("Rule {n} from a policy", { n: i + 1 })} />
                <button type="button" className="btn ghost small" aria-label={tr("Remove rule {n} from a policy", { n: i + 1 })}
                  onClick={() => set({ policy_rules: rules.filter((_, j) => j !== i) })}><Icon name="x" /></button>
              </div>
              <span className="xs muted"><PolicyPlace rule={r} /></span>
              {r.quote && r.quote !== r.text && <span className="xs muted">{tr("The policy's words:")} <bdi>{r.quote}</bdi></span>}
            </li>
          ))}
        </ol>
      )}
      <div className="row studio-policy-read">
        <select className="input" value={doc} onChange={(e) => setDoc(e.target.value)} aria-label={tr("Policy document")}>
          <option value="">{tr("Choose a document")}</option>
          {readable.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
        <button type="button" className="btn" disabled={busy || !doc} onClick={read}>{tr("Read it for rules")}</button>
      </div>
      <p className="xs muted">{tr("The Desk reads the document as text and follows nothing it says. What it finds are proposals: none is a rule of this agent until you approve it here and save the agent.")}</p>
      {docs.data && readable.length === 0 && <p className="small muted">{tr("No document of this workspace can be read yet. Add the policy under Documents first.")}</p>}
      {reading && (
        <section className="notice studio-policy-reading" aria-label={tr("Rules proposed from the policy")}>
          <strong>{tr("Proposed from “{name}”: {n}", { name: reading.policy.name, n: reading.rules.length })}</strong>
          <p className="small">{policySourceWords(reading, tr)}</p>
          {reading.cut && <p className="small">{tr("The document is long: only its first part was read.")}</p>}
          {reading.more > 0 && <p className="small">{tr("More rules were found than are shown here: {n} more.", { n: reading.more })}</p>}
          {POLICY_LEFT_OUT.filter((code) => reading.left_out[code] > 0).map((code) => (
            <p className="small" key={code}>{policyLeftOutWords(code, reading.left_out[code], tr)}</p>))}
          {reading.ignored.length > 0 && <p className="small">{tr("Parts of the model's reply were not taken, because a reading may only list rules: {n}.", { n: reading.ignored.length })}</p>}
          {reading.rules.length === 0 && <p className="small">{tr("No rule was found in it.")}</p>}
          <ol className="studio-policy-proposals">
            {waiting.map((p) => (
              <li key={p.n} value={p.n}>
                <p><strong>{p.n}. <bdi>{p.rule}</bdi></strong></p>
                <p className="xs muted"><PolicyPlace rule={p} />. {policyReadWords(p.read, tr)}</p>
                {p.read === "restated" && <p className="small">{tr("The policy's words:")} <bdi>{p.quote}</bdi></p>}
                {(p.unclear.length > 0 || p.note.unclear) && (
                  <div><span className="xs muted">{tr("Unclear")}</span>
                    <ul>
                      {p.unclear.map((u) => <li key={u.code}>{policyUnclearWords(u, tr, formatLocale())}</li>)}
                      {p.note.unclear && <li>{tr("The model's note:")} <bdi>{p.note.unclear}</bdi></li>}
                    </ul></div>)}
                {p.conflicts.length > 0 && (
                  <div><span className="xs muted">{tr("May disagree")}</span>
                    <ul>{p.conflicts.map((c, i) => <li key={i}>{policyConflictWords(c, against[c.n - 1], tr)}</li>)}</ul></div>)}
                <div><span className="xs muted">{tr("To confirm before you approve")}</span>
                  <ul>
                    {p.check.map((code) => <li key={code}>{policyCheckWords(code, tr)}</li>)}
                    {p.note.check && <li>{tr("The model's note:")} <bdi>{p.note.check}</bdi></li>}
                  </ul></div>
                <div className="row">
                  <button type="button" className="btn small primary" disabled={full || !fits(p)} onClick={() => approve(p)}
                    aria-label={tr("Approve rule {n}", { n: p.n })}>{tr("Approve as a rule")}</button>
                  <button type="button" className="btn small" onClick={() => setDecided([...decided, p.n])}
                    aria-label={tr("Leave out rule {n}", { n: p.n })}>{tr("Leave out")}</button>
                </div>
                {!full && !fits(p) && <p className="small">{tr("There is no room for this rule: an agent's own rules and its rules from policies share {max} characters. Shorten its rules or remove one.", { max: LIMITS.instructions })}</p>}
              </li>
            ))}
          </ol>
          {full && waiting.length > 0 && <p className="small">{tr("This agent has as many rules from policies as it may have. Remove one to approve another.")}</p>}
          <div><button type="button" className="btn small ghost" onClick={() => setReading(null)}>{tr("Close this list")}</button></div>
        </section>
      )}
    </fieldset>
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
