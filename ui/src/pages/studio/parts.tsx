// Agent Studio: what its pages share. How an agent is described in plain words (the same on its own page, in an
// earlier version and at the end of the builder), how its state and its problems are shown, and how the engine's
// refusals are said in the reader's language.
import { Fragment, type ReactNode } from "react";
import { ApiError, get } from "../../lib/api";
import { useApp, wsPath } from "../../lib/app";
import { formatLocale } from "../../lib/format";
import { lang, tr } from "../../lib/i18n";
import { StatusTag, errorText, useLoad } from "../../components/ui";
import {
  KINDS, KIND_WORDS, RUN_PASSED_OVER, RUN_WAITING, STATE_WORDS, channelWord, chosen, clockIn, listed, missedWords, problemWords,
  recipientsWords, refusalWords, reviewedFirst, scheduleWords, zoneOf,
  type Ability, type AgentConfig, type AgentState, type Problem,
} from "../../lib/studio";

/** The abilities an agent may be given, titled in the reader's language, with what stands in this reader's way. */
export function useCatalog(): { data: Ability[] | undefined; error: string | null; loading: boolean; reload: () => void } {
  const { ws } = useApp();
  return useLoad(() => get<Ability[]>(wsPath(ws, `/agent-abilities?lang=${lang()}`)), [ws.id]);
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

/** What stands between an agent and being switched on. */
export function Problems({ items, abilities }: { items: Problem[]; abilities: Ability[] }): ReactNode {
  if (!items.length) return null;
  const titles = new Map(abilities.map((a) => [a.id, a.title]));
  return (
    <div className="notice warn" role="note">
      <strong>{tr("To finish:")}</strong>
      <ul className="to-finish">
        {items.map((p, i) => <li key={`${p.code}-${p.name || i}`}>{problemWords(p, p.name ? titles.get(p.name) : undefined, tr)}</li>)}
      </ul>
    </div>
  );
}

/** An agent in plain words: what it is responsible for, how it works, what it may read and do, when it runs and
 *  who hears the result. `mine` is whether the reader is its owner; `nextRun` is given only for an agent that is on. */
export function Facts({ config, abilities, mine, nextRun }: { config: AgentConfig; abilities: Ability[]; mine: boolean;
  nextRun?: number | null }): ReactNode {
  const { ws } = useApp();
  const { found, gone } = chosen(config.abilities, abilities);
  const reviewed = reviewedFirst(config);
  const zone = zoneOf(config.schedule, ws.timezone);
  return (
    <dl className="facts">
      <div>
        <dt>{tr("Responsible for")}</dt>
        <dd>{config.responsibilities.length ? <ol>{config.responsibilities.map((r, i) => <li key={i}><bdi>{r}</bdi></li>)}</ol>
          : <span className="muted">{tr("Nothing written yet.")}</span>}</dd>
      </div>
      {config.instructions && (
        <div>
          <dt>{tr("How it works")}</dt>
          <dd dir="auto" style={{ whiteSpace: "pre-wrap" }}>{config.instructions}</dd>
        </div>
      )}
      <div>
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
      </div>
      {config.knowledge.length > 0 && (
        <div>
          <dt>{tr("Skills it follows")}</dt>
          <dd><ul>{config.knowledge.map((k) => <li key={k}><a href={`#/skills/${k}`}>{k}</a></li>)}</ul></dd>
        </div>
      )}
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
