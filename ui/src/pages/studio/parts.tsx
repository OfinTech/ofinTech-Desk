// Agent Studio: what its pages share. How an agent is described in plain words (the same on its own page, in an
// earlier version and at the end of the builder), how its state and its problems are shown, and how the engine's
// refusals are said in the reader's language.
import { Fragment, type CSSProperties, type ReactNode } from "react";
import { ApiError, get } from "../../lib/api";
import { useApp, wsPath } from "../../lib/app";
import { formatLocale } from "../../lib/format";
import { lang, tr } from "../../lib/i18n";
import { StatusTag, errorText, useLoad } from "../../components/ui";
import {
  KINDS, KIND_WORDS, RUN_PASSED_OVER, RUN_WAITING, STATE_WORDS, callSeenWords, channelWord, chosen, clockIn, figuresFromMemoryWords,
  figuresWords, listed, memoryUse, memoryUseWords, missedWords, policyPlace, problemWords, recipientsWords, refusalWords, reviewedFirst,
  scheduleWords, stopWords, zoneOf,
  type Ability, type AgentConfig, type AgentState, type AgentSummary, type CallSeen, type Figures, type Governance, type Problem,
  type Section, type StopReason,
} from "../../lib/studio";
import { PlanFacts } from "./Plan";

/** What the Desk's check of a result's figures found, in one line. The Desk writes it, never a model: a figure it
 *  did not find in what the agent read is named, and a result with no check kept beside it says so. */
export function FiguresLine({ found, style }: { found: Figures | null | undefined; style?: CSSProperties }): ReactNode {
  const said = figuresWords(found, tr);
  if (!said) return null;
  const remembered = figuresFromMemoryWords(found, tr);
  return (
    <>
      <p className={said.warn ? "notice warn small" : "xs muted"} style={style}>{filled(said.text, { list: said.list })}</p>
      {remembered && <p className="xs muted" style={{ margin: "4px 0 0" }}>{filled(remembered.text, { list: remembered.list })}</p>}
    </>
  );
}

/** The abilities an agent may be given, titled in the reader's language, with what stands in this reader's way. */
export function useCatalog(): { data: Ability[] | undefined; error: string | null; loading: boolean; reload: () => void } {
  const { ws } = useApp();
  return useLoad(() => get<Ability[]>(wsPath(ws, `/agent-abilities?lang=${lang()}`)), [ws.id]);
}

/** The agents of the workspace, as its list gives them: a team's plan names some of them. Asked for only where a
 *  team is on the page (`wanted`). */
export function useAgents(wanted: boolean): { data: AgentSummary[] | undefined; error: string | null; loading: boolean; reload: () => void } {
  const { ws } = useApp();
  return useLoad<AgentSummary[]>(() => (wanted ? get<AgentSummary[]>(wsPath(ws, "/agents")) : Promise.resolve([])), [ws.id, wanted]);
}

/** A refusal in the reader's language where the Studio knows its code; the engine's own message otherwise. */
export function said(e: unknown): string {
  return (e instanceof ApiError && refusalWords(e.code, tr)) || errorText(e);
}

/** For `useAction().run`, which shows whatever message the error carries. */
export function translated<T>(p: Promise<T>): Promise<T> {
  return p.catch((e: unknown) => { throw new Error(said(e)); });
}

/** A translated sentence with something of another direction inside it: a person's name, a date, a clock time.
 *  Each value is set apart from the words around it (`<bdi>`), so a Latin name beside a date in an Arabic sentence
 *  keeps its own order instead of being rearranged with its neighbours. `{key}` in `text` is where a value goes. */
export function filled(text: string, values: Record<string, string | number>): ReactNode {
  return text.split(/(\{[a-z0-9]+\})/).map((part, i) => {
    const key = /^\{([a-z0-9]+)\}$/.exec(part)?.[1];
    return key !== undefined && key in values ? <bdi key={i}>{values[key]}</bdi> : <Fragment key={i}>{part}</Fragment>;
  });
}

/** The section's own pages: its agents, what agents asked to do, and what they did. A page is listed when it has
 *  something to show, and the page a person is on is always listed. */
export function SectionTabs({ at, stamp = 0 }: { at: "agents" | "approvals" | "activity"; stamp?: number }): ReactNode {
  const { ws } = useApp();
  const s = useLoad(() => get<Section>(wsPath(ws, "/agent-section")), [ws.id, stamp]);
  const d = s.data;
  if (!d || (!d.approvals && !d.activity && at === "agents")) return null;
  const tabs: ["agents" | "approvals" | "activity", string, string, boolean][] = [
    ["agents", "#/agents", tr("Agents"), true], ["approvals", "#/agents/approvals", tr("Approvals"), d.approvals],
    ["activity", "#/agents/activity", tr("Activity"), d.activity]];
  return (
    <nav className="studio-tabs" aria-label={tr("Pages of Agent Studio")}>
      {tabs.filter(([key, , , shown]) => shown || key === at).map(([key, href, label]) => (
        <a key={key} href={href} aria-current={key === at ? "page" : undefined}>{label}
          {key === "approvals" && d.for_me > 0 && <>{" "}<span className="tag amber" title={tr("Waiting for your decision")}>{d.for_me}</span></>}</a>))}
    </nav>
  );
}

/** Whether every agent is stopped, by an admin of the workspace or by the server's operator, in one line with a
 *  link to the page that says more. Nothing when they run. */
export function StopNotice({ reason }: { reason: StopReason | null | undefined }): ReactNode {
  if (!reason) return null;
  return (
    <p className="notice warn" role="note">{stopWords(reason, tr)}{" "}{tr("Nothing runs until the stop is lifted.")}{" "}
      <a href="#/agents/rules">{tr("Rules for every agent")}</a></p>
  );
}

/** Why every agent of the workspace is stopped, as the rules page reads it: the operator's stop first. */
export function useStopped(): StopReason | null {
  const { ws } = useApp();
  const g = useLoad(() => get<Governance>(wsPath(ws, "/agent-governance")), [ws.id]);
  return g.data?.server_stopped ? "server_stopped" : g.data?.stopped ? "workspace_stopped" : null;
}

/** A moment as the clock showed it, to the second: the events of one run are seconds apart. */
export function clockTime(ts: number | null | undefined): string {
  if (!ts) return "";
  return new Intl.DateTimeFormat(formatLocale(), { hour: "2-digit", minute: "2-digit", second: "2-digit" }).format(new Date(ts * 1000));
}

/** The calls of a run, as the engine recorded them: the ability, what it says of the call, how it went. */
export function CallsSeen({ items }: { items: CallSeen[] }): ReactNode {
  return (
    <ol className="studio-calls">
      {items.map((c, i) => (
        <li key={i}>
          <div className="spread"><span className="small">{c.step && <span className="muted"><bdi>{c.step}</bdi>{" · "}</span>}<bdi>{c.title}</bdi></span>
            <span className="xs muted">{callSeenWords(c.status, tr)}{typeof c.ms === "number" && c.status === "ok" ? ` · ${Math.round(c.ms)} ms` : ""}</span></div>
          {c.what ? <div className="xs muted" dir="auto">{c.what}</div>
            : Object.keys(c.arguments).length > 0 && <div className="xs muted" dir="auto">
              {Object.entries(c.arguments).map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`).join(" · ")}</div>}
          {c.error && <div className="xs neg" dir="auto">{c.error}</div>}
        </li>
      ))}
    </ol>
  );
}

const STATE_CLASS: Record<AgentState, string> = { draft: "", ready: "blue", active: "green", paused: "amber", archived: "" };

export function StateTag({ state }: { state: AgentState }): ReactNode {
  return <span className={`tag ${STATE_CLASS[state] ?? ""}`}>{tr(STATE_WORDS[state] || state)}</span>;
}

/** How a run stands, in the Studio's own words for the two states only an agent's run has: a try that waits for
 *  its time, and a time of the timetable that was passed over. */
export function RunTag({ status }: { status: string }): ReactNode {
  if (status === RUN_WAITING) return <span className="tag amber">{tr("will try again")}</span>;
  if (status === RUN_PASSED_OVER) return <span className="tag">{tr("did not run")}</span>;
  return <StatusTag status={status} />;
}

/** What stands between an agent and being switched on. A problem of a team's plan is about one of its steps:
 *  `steps` gives the name each step goes by. */
export function Problems({ items, abilities, steps }: { items: Problem[]; abilities: Ability[]; steps?: Map<string, string> }): ReactNode {
  if (!items.length) return null;
  const titles = new Map(abilities.map((a) => [a.id, a.title]));
  return (
    <div className="notice warn" role="note">
      <strong>{tr("To finish:")}</strong>
      <ul className="to-finish">
        {items.map((p, i) => <li key={`${p.code}-${p.name || i}`}>
          {problemWords(p, p.name ? (p.field === "team" ? steps?.get(p.name) : titles.get(p.name)) : undefined, tr)}</li>)}
      </ul>
    </div>
  );
}

/** Where a rule from a policy is from. The policy's name and its heading are another person's words, often in
 *  another script than the page: each is set apart, so that it keeps its own order inside the sentence. */
export function PolicyPlace({ rule }: { rule: { policy: string; section: string; page: number | null } }): ReactNode {
  const [words, values] = policyPlace(rule);
  return <>{filled(tr(words), values)}</>;
}

/** An agent in plain words: what it is responsible for, how it works, what it may read and do, when it runs and
 *  who hears the result. A team: its plan, step by step, and the same last three. `mine` is whether the reader is its
 *  owner; `nextRun` is given only for one that is on; `agents` are the workspace's, for the names in a plan. */
export function Facts({ config, abilities, mine, nextRun, agents = [] }: { config: AgentConfig; abilities: Ability[]; mine: boolean;
  nextRun?: number | null; agents?: AgentSummary[] }): ReactNode {
  const { ws } = useApp();
  const { found, gone } = chosen(config.abilities, abilities);
  const reviewed = reviewedFirst(config);
  const zone = zoneOf(config.schedule, ws.timezone);
  const team = config.team;
  return (
    <dl className="facts">
      {team && <PlanFacts plan={team} agents={agents} abilities={abilities} mine={mine} />}
      {!team && <div>
        <dt>{tr("Responsible for")}</dt>
        <dd>{config.responsibilities.length ? <ol>{config.responsibilities.map((r, i) => <li key={i}><bdi>{r}</bdi></li>)}</ol>
          : <span className="muted">{tr("Nothing written yet.")}</span>}</dd>
      </div>}
      {!team && config.instructions && (
        <div>
          <dt>{tr("How it works")}</dt>
          <dd dir="auto" style={{ whiteSpace: "pre-wrap" }}>{config.instructions}</dd>
        </div>
      )}
      {!team && Boolean(config.policy_rules?.length) && (
        <div>
          <dt>{tr("Rules from policies")}</dt>
          <dd>
            <ol className="facts-policy">{(config.policy_rules || []).map((r, i) => (
              <li key={i}><bdi>{r.text}</bdi>
                <span className="xs muted"><PolicyPlace rule={r} /></span>
                {r.quote && r.quote !== r.text && <span className="xs muted">{tr("The policy's words:")} <bdi>{r.quote}</bdi></span>}</li>))}
            </ol>
          </dd>
        </div>
      )}
      {!team && <div>
        <dt>{tr("May read and do")}</dt>
        <dd>
          {!config.abilities.length && <span className="muted">{tr("Nothing chosen yet, so it can do nothing.")}</span>}
          {KINDS.map((kind) => {
            const items = found.filter((a) => a.kind === kind);
            return items.length ? (
              <div key={kind} className="facts-kind">
                <span className="xs muted">{tr(KIND_WORDS[kind])}</span>
                <ul>{items.map((a) => (
                  <li key={a.id}>{a.title}{a.needs_approval && <>{" "}<span className="tag amber">{tr("waits for approval")}</span></>}
                    {a.state && <>{" "}<span className="tag red">{tr("cannot be used now")}</span></>}</li>))}</ul>
              </div>
            ) : null;
          })}
          {gone.length > 0 && (
            <div className="facts-kind">
              <span className="xs muted">{abilities.length ? tr("No longer abilities of this Desk") : tr("Abilities")}</span>
              <ul>{gone.map((id) => <li key={id}><code>{id}</code></li>)}</ul>
            </div>
          )}
        </dd>
      </div>}
      {!team && config.knowledge.length > 0 && (
        <div>
          <dt>{tr("Skills it follows")}</dt>
          <dd><ul>{config.knowledge.map((k) => <li key={k}><a href={`#/skills/${k}`}>{k}</a></li>)}</ul></dd>
        </div>
      )}
      {!team && <div>
        <dt>{tr("From memory")}</dt>
        <dd>{memoryUseWords(memoryUse(config), tr)}</dd>
      </div>}
      <div>
        <dt>{tr("When it runs")}</dt>
        <dd>{scheduleWords(config.schedule, tr, formatLocale())}
          {config.schedule.type === "schedule" && <div className="small muted">
            {nextRun ? filled(tr("Next run: {when}, {zone} time"), { when: clockIn(nextRun, zone, formatLocale()), zone })
              : filled(tr("Times are in {zone}."), { zone })}</div>}
          {config.schedule.type === "schedule" && <div className="small muted">{missedWords(config.schedule, tr)}</div>}</dd>
      </div>
      <div>
        <dt>{tr("Result goes to")}</dt>
        <dd>{recipientsWords(config.output.recipients, mine, tr)}
          <div className="small muted">{listed(config.output.channels.map((c) => channelWord(c, tr)), formatLocale())}</div></dd>
      </div>
      <div>
        <dt>{tr("Before it is delivered")}</dt>
        <dd>{reviewed ? tr("A person reads the result and approves it. Rejecting it sends nothing.")
          : tr("Nobody reads it first. A step that changes or sends something still waits for approval.")}</dd>
      </div>
    </dl>
  );
}
