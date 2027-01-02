// Agent Studio: one agent. What it does in plain words, its state, the acts its reader may take, its runs and its
// versions. What a person may do here is what the engine says they may (`can`); the engine decides again on each act.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { del, get, post } from "../../lib/api";
import { useApp, wsPath } from "../../lib/app";
import { fmtDateTime, fmtMoney, fmtNumber, fmtRelative, formatLocale } from "../../lib/format";
import { Markdown } from "../../lib/markdown";
import { lang, tr } from "../../lib/i18n";
import { Confirm, ErrorBox, Icon, Loading, Modal, PageHead, go, query, useAction, useLoad } from "../../components/ui";
import {
  MEMORY_LEFT_OUT, PERFORMANCE_DAYS, PLAN_STEP_WORDS, RUN_PASSED_OVER, RUN_WAITING, RUN_WORKING, STEP_WORDS, costWords, decisionsWords,
  fileLeftOutWords, memoryLeftOutWords, memoryNothingWords, memoryWhyWords, noAccuracyWords, onSlotClock, readConfig, repeatedErrorWords, runEventWords,
  KIND_WORDS, abilityStandsWords, channelWord, decidesWords, historyWords, listed, recipientsWords, runReasonWords, scheduleWords, slotWords,
  suggestionWords, tookWords,
  type Ability, type Agent, type AgentConfig, type AgentFile, type AgentSummary, type HistoryItem, type MemoryView, type PartOf, type Performance,
  type Permissions, type RunActivity, type RunRow, type TeamProgress,
} from "../../lib/studio";
import { PlanProgress, planNames } from "./Plan";
import { CallsSeen, Facts, FiguresLine, Problems, RunTag, StateTag, StopNotice, clockTime, filled, translated, useAgents, useCatalog } from "./parts";
import { Estimated, TestStart, Tests } from "./Test";

type VersionRow = { version: number; note: string; restored_from: number | null; created_by: { id: string; name: string | null };
  created_at: number; activated_at: number | null; current: boolean; active: boolean;
  reviewed: { by: string | null; at: number | null } | null };   // who read it as the second person, where somebody has
type Ask = "on" | "archive" | "delete" | "test" | null;

export function AgentPage({ id }: { id: string }): ReactNode {
  const { ws, session } = useApp();
  const agent = useLoad(() => get<Agent>(wsPath(ws, `/agents/${id}`)), [ws.id, id]);
  const catalog = useCatalog();
  const others = useAgents(agent.data?.kind === "team");          // a team's plan names agents of the workspace
  const [runList, setRunList] = useState<{ rows: RunRow[]; older: number | null }>({ rows: [], older: null });
  const [versions, setVersions] = useState<VersionRow[]>([]);
  const [olderVersions, setOlderVersions] = useState<number | null>(null);
  const [runId, setRunId] = useState<string | null>(query().get("run"));
  const [testId, setTestId] = useState<string | null>(query().get("test"));
  const [tested, setTested] = useState(0);                        // counts the tests started here, so their list is read again
  useEffect(() => {
    // a link to a run or a test of this agent, followed while this page is already open: the address changes and
    // the page stays, so what the address names is opened here
    const follow = () => {
      const at = query();
      if (at.get("run")) setRunId(at.get("run"));
      if (at.get("test")) setTestId(at.get("test"));
    };
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);
  const [ask, setAsk] = useState<Ask>(null);
  const [taken, setTaken] = useState<AgentFile | null>(null);        // the file it was last taken out as, on this visit
  const [seen, setSeen] = useState<number | null>(null);          // an earlier version being read
  const [restore, setRestore] = useState<number | null>(null);    // an earlier version about to be restored
  const { busy, run } = useAction();
  const base = wsPath(ws, `/agents/${id}`);
  const newestRun = useRef<string | null | undefined>(undefined);      // the newest run when the list was last read

  /** The newest page of runs, or with `before` the page after the ones shown. Reading the newest page again (a run
   *  is under way) keeps the earlier pages the person has already opened. */
  async function loadRuns(before?: number) {
    const page = await get<{ runs: RunRow[]; next_before: number | null }>(`${base}/runs${before ? `?before=${before}` : ""}`);
    if (!before) {
      // a row the list did not have when it was last read (a time that was passed over, say) moved the agent's next
      // run too, so the agent is read again
      const first = page.runs[0]?.id ?? null;
      if (newestRun.current !== undefined && newestRun.current !== first) agent.reload();
      newestRun.current = first;
    }
    setRunList((old) => {
      if (before) return { rows: [...old.rows, ...page.runs], older: page.next_before };
      const fresh = new Set(page.runs.map((r) => r.id));
      const last = page.runs[page.runs.length - 1];
      const kept = last ? old.rows.filter((r) => !fresh.has(r.id) && r.started_at < last.started_at) : [];
      return { rows: [...page.runs, ...kept], older: kept.length ? old.older : page.next_before };
    });
  }
  async function loadVersions(before?: number) {
    const page = await get<{ versions: VersionRow[]; next_before: number | null }>(`${base}/versions${before ? `?before=${before}` : ""}`);
    setVersions((old) => (before ? [...old, ...page.versions] : page.versions));
    setOlderVersions(page.next_before);
  }
  function reload() {
    agent.reload();
    loadRuns().catch(() => undefined);
    loadVersions().catch(() => undefined);
  }
  useEffect(() => {
    setRunList({ rows: [], older: null }); setVersions([]);
    newestRun.current = undefined;
    loadRuns().catch(() => undefined);
    loadVersions().catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ws.id, id]);
  // While a run is under way its row is read again; when the last one settles, so is the agent (its last run, its
  // next). A try that waits for its time is minutes away, and so is the next time of an agent that is on with a
  // timetable: while only one of those is ahead the list is asked for less often, so that a run its timetable
  // starts shows up on a page that was already open.
  const working = runList.rows.some((r) => RUN_WORKING.includes(r.status));
  const ahead = !working && (runList.rows.some((r) => r.status === RUN_WAITING)
    || (agent.data?.state === "active" && !!agent.data?.next_run_at));
  const settled = useRef(true);
  useEffect(() => {
    if (!working) {
      if (!settled.current) { settled.current = true; agent.reload(); }
      if (!ahead) return undefined;
    } else settled.current = false;
    const t = setInterval(() => { loadRuns().catch(() => undefined); }, working ? 2500 : 20000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [working, ahead, ws.id, id]);

  if (agent.error) return <div className="page"><Crumbs /><ErrorBox error={agent.error} /></div>;
  if (!agent.data) return <div className="page"><Loading /></div>;
  const a = agent.data;
  const config = readConfig(a.config);
  const abilities = catalog.data || [];
  const mine = a.owner.id === session.user?.id;
  const isTeam = a.kind === "team";
  const agents = others.data || [];

  async function act(verb: string, ok: string): Promise<boolean> {
    const done = await run(() => translated(post(`${base}/${verb}`)), ok);
    reload();
    return done !== undefined;
  }
  async function runNow() {
    const started = await run(() => translated(post<{ run_id: string }>(`${base}/run`)));
    if (started) { setRunId(started.run_id); reload(); }
  }
  async function copy() {
    const made = await run(() => translated(post<Agent>(`${base}/duplicate`, {})), tr("Copied. The copy is yours, as a draft."));
    if (made) go(`agents/${made.id}`);
  }
  /** The agent as a file, saved by the browser. What the file does not carry is then said on the page. */
  async function takeOut() {
    const out = await run(() => translated(get<AgentFile>(`${base}/export`)));
    if (!out) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(out.file, null, 2) + "\n"], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = out.name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    setTaken(out);
  }

  async function review(): Promise<void> {
    const done = await run(() => translated(post(`${base}/versions/${a.current_version}/review`)),
      tr("Reviewed. Its owner can switch version {n} on.", { n: a.current_version }));
    if (done !== undefined) { reload(); loadVersions().catch(() => undefined); }
  }

  const stateLine = a.state === "active" ? tr("Switched on. It runs version {n}.", { n: a.active_version ?? a.current_version })
    : a.state === "paused" ? tr("Paused. Nothing starts it until its owner resumes it.")
      : a.state === "archived" ? tr("In the archive. It cannot run or be changed until its owner takes it out.")
        : a.state === "ready" ? tr("Ready. Nothing runs until its owner switches it on.")
          : tr("A draft. It cannot be switched on until it is finished.");

  return (
    <div className="page studio">
      <Crumbs name={a.name} />
      <PageHead title={a.name} sub={a.description ? <bdi>{a.description}</bdi> : undefined} actions={<>
        {a.can.test && <button className="btn" disabled={busy} onClick={() => setAsk("test")}>{tr("Test")}</button>}
        {a.can.run && <button className="btn" disabled={busy} onClick={runNow}><Icon name="play" />{tr("Run now")}</button>}
        {a.can.pause && <button className="btn" disabled={busy} onClick={() => act("pause", tr("Paused"))}>{tr("Pause")}</button>}
        {a.can.resume && <button className="btn primary" disabled={busy} onClick={() => act("resume", tr("Switched on again"))}>{tr("Resume")}</button>}
        {a.can.activate && a.state !== "paused" && a.state !== "active" && (
          <button className="btn primary" disabled={busy || a.problems.length > 0} onClick={() => setAsk("on")}>{tr("Switch on")}</button>)}
        {a.can.edit && <button className="btn" onClick={() => go(`agents/${a.id}/edit`)}><Icon name="edit" />{tr("Edit")}</button>}
      </>} />

      <p className="row wrap studio-state"><StateTag state={a.state} /><span>{stateLine}</span>
        <span className="muted">{isTeam ? (mine ? tr("It is yours, and so is every agent of its plan.")
          : filled(tr("It belongs to {name}, and so does every agent of its plan."), { name: a.owner.name || "—" }))
          : mine ? tr("It is yours and works as you.") : filled(tr("It belongs to {name} and works as them."), { name: a.owner.name || "—" })}</span></p>
      {(a.in_teams || []).length > 0 && (
        <p className="small muted" style={{ marginTop: -8 }}>{tr("A step in the plan of:")}{" "}
          {(a.in_teams || []).map((t, i) => <span key={t.id}>{i > 0 && "; "}<a href={`#/agents/${t.id}`}><bdi>{t.name}</bdi></a></span>)}
          {". "}{tr("Pausing, changing or deleting this agent is felt by each of them.")}</p>
      )}

      {a.pending_changes && (
        <div className="notice warn spread studio-notice" style={{ marginBottom: 12 }}>
          <span>{tr("Version {new} is saved but not switched on. The agent still works as version {old} says.",
            { new: a.current_version, old: a.active_version ?? "—" })}</span>
          <span className="row">
            <button className="btn small" onClick={() => setSeen(a.current_version)}>{tr("Read version {n}", { n: a.current_version })}</button>
            {a.can.activate && <button className="btn small" disabled={busy || a.problems.length > 0} onClick={() => setAsk("on")}>
              {tr("Switch on version {n}", { n: a.current_version })}</button>}
          </span>
        </div>
      )}
      <StopNotice reason={a.stopped} />
      {a.review?.needed && !a.review.reviewed && (
        <div className="notice warn spread studio-notice" style={{ marginBottom: 12 }}>
          <span>{tr("This workspace asks for a second person: version {n} is switched on only after an admin who is not its owner has reviewed it.", { n: a.current_version })}</span>
          {a.review.can && <span className="row">
            <button className="btn small" onClick={() => setSeen(a.current_version)}>{tr("Read version {n}", { n: a.current_version })}</button>
            <button className="btn small primary" disabled={busy} onClick={review}>{tr("I have reviewed version {n}", { n: a.current_version })}</button></span>}
        </div>
      )}
      <Problems items={a.problems} abilities={abilities} steps={planNames(config.team, agents, abilities)} />

      <div className="studio-cols">
        <div className="stack">
          <Described agent={a} newest={config} abilities={abilities} mine={mine} agents={agents} />
          {!isTeam && <Remembered agent={a} stamp={runList.rows[0]?.id ?? ""} />}
          <section className="panel">
            <div className="panel-pad spread"><h2 className="h3" style={{ margin: 0 }}>{tr("Versions")}</h2>
              <span className="xs muted">{tr("Every save is kept. An earlier one can be read and brought back.")}</span></div>
            <ul className="list">
              {versions.map((v) => (
                <li key={v.version}>
                  <div className="spread">
                    <span><strong>{tr("Version {n}", { n: v.version })}</strong>{" "}
                      {v.active && <span className="tag green">{tr("switched on")}</span>}{" "}
                      {v.current && !v.active && <span className="tag">{tr("newest")}</span>}</span>
                    <span className="row">
                      <button className="btn ghost small" onClick={() => setSeen(v.version)}>{tr("Read")}</button>
                      {a.can.edit && !v.current && <button className="btn ghost small" disabled={busy} onClick={() => setRestore(v.version)}>{tr("Restore")}</button>}
                    </span>
                  </div>
                  <div className="xs muted">{filled(tr("Saved by {name}, {when}"), { name: v.created_by.name || "—", when: fmtDateTime(v.created_at) })}
                    {v.restored_from ? tr(", a copy of version {n}", { n: v.restored_from }) : ""}</div>
                  {v.reviewed && <div className="xs muted">{filled(tr("Reviewed by {name}, {when}"), { name: v.reviewed.by || "—", when: fmtDateTime(v.reviewed.at) })}</div>}
                  {v.note && <div className="small"><bdi>{v.note}</bdi></div>}
                </li>
              ))}
            </ul>
            {olderVersions !== null && <div className="panel-pad"><button className="btn small" onClick={() => loadVersions(olderVersions).catch(() => undefined)}>{tr("Show earlier versions")}</button></div>}
          </section>
        </div>

        <div className="stack">
          <section className="panel">
            <div className="panel-pad"><h2 className="h3" style={{ margin: 0 }}>{tr("Runs")}</h2></div>
            {runList.rows.length === 0 ? <p className="panel-pad small muted" style={{ paddingTop: 0 }}>{a.state === "active" ? tr("No runs yet.")
              : isTeam ? tr("No runs yet. A team runs only while it is switched on.") : tr("No runs yet. An agent runs only while it is switched on.")}</p> : (
              <ul className="list">
                {runList.rows.map((r) => (
                  <li key={r.id}>
                    <button className="btn ghost studio-run" aria-pressed={runId === r.id} onClick={() => setRunId(r.id)}>
                      <span className="small">{filled(r.trigger === "schedule" ? tr("{when}, on its timetable")
                        : r.trigger === "team" ? tr("{when}, as a step of a team's plan") : tr("{when}, started by hand"),
                        { when: fmtRelative(r.started_at) })}
                        {r.agent_version !== null && <span className="muted">{" "}{tr("(version {n})", { n: r.agent_version })}</span>}
                        {r.attempt > 1 && <span className="muted">{" "}{tr("(try {n})", { n: r.attempt })}</span>}</span>
                      <RunTag status={r.status} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {runList.older !== null && <div className="panel-pad"><button className="btn small" onClick={() => loadRuns(runList.older ?? undefined).catch(() => undefined)}>{tr("Show earlier runs")}</button></div>}
          </section>
          {runId && <RunPanel agentId={a.id} runId={runId} mine={mine} mayStop={a.can.stop} abilities={abilities} onClose={() => setRunId(null)}
            onChanged={() => { reload(); }} />}
        </div>
      </div>
      {!isTeam && <MayDoNow agent={a} stamp={`${a.current_version}-${a.state}`} />}
      {a.can.history && <History agent={a} stamp={`${a.current_version}-${a.state}`} />}
      {a.can.tests && <HowItHasDone agent={a} stamp={runList.rows[0]?.id ?? ""} />}
      {a.can.tests && <Tests agent={a} open={testId} onOpen={setTestId} stamp={tested} />}

      {taken && (
        <div className="notice studio-notice section" role="status">
          <div className="spread">
            <strong>{tr("Saved as the file “{name}”.", { name: taken.name })}</strong>
            <button className="btn small" onClick={() => setTaken(null)}>{tr("Close")}</button>
          </div>
          <p className="small" style={{ margin: "6px 0 2px" }}>{tr("The file holds the agent's name, what it is for, its responsibilities, its rules, the names of its abilities and of the built-in skills it follows, and its timetable. It holds nothing of this workspace, of its people or of the agent's history. Whoever brings it into a Desk gets a draft, and decides there what it may read and do.")}</p>
          {taken.left_out.length > 0 && <>
            <p className="small" style={{ margin: "6px 0 2px" }}>{tr("Not in the file:")}</p>
            <ul className="to-finish">{taken.left_out.map((item) => <li key={item.code}>{fileLeftOutWords(item, tr)}</li>)}</ul>
          </>}
        </div>
      )}
      {(a.can.duplicate || a.can.export || a.can.archive || a.can.unarchive || a.can.delete) && (
        <div className="section row wrap">
          {a.can.duplicate && <button className="btn small" disabled={busy} onClick={copy}>{tr("Make a copy")}</button>}
          {a.can.export && <button className="btn small" disabled={busy} onClick={takeOut}><Icon name="download" />{tr("Take out as a file")}</button>}
          {a.can.unarchive && <button className="btn small" disabled={busy} onClick={() => act("unarchive", tr("Out of the archive, as a draft"))}>{tr("Take out of the archive")}</button>}
          {a.can.archive && <button className="btn small" disabled={busy} onClick={() => setAsk("archive")}>{tr("Put in the archive")}</button>}
          {a.can.delete && <button className="btn small danger" disabled={busy} onClick={() => setAsk("delete")}><Icon name="trash" />{tr("Delete")}</button>}
        </div>
      )}

      {ask === "on" && <SwitchOn agent={a} config={config} count={config.team ? config.team.steps.length : config.abilities.length} onClose={() => setAsk(null)}
        onYes={async () => { setAsk(null); await act("activate", tr("Switched on")); }} />}
      {ask === "test" && <TestStart agent={a} onClose={() => setAsk(null)}
        onStarted={(started) => { setAsk(null); setTestId(started); setTested((n) => n + 1); }} />}
      {ask === "archive" && <Confirm yes="Put in the archive" onClose={() => setAsk(null)}
        text={isTeam ? tr("Put this team in the archive? It stops running, and a run that is under way stops with every step of it. Its owner can take it out again.")
          : tr("Put this agent in the archive? It stops running, and a run that is under way stops at its next step. Its owner can take it out again.")}
        onYes={() => { void act("archive", tr("In the archive")); }} />}
      {ask === "delete" && <Confirm onClose={() => setAsk(null)}
        text={isTeam ? tr("Delete this team and all its versions? This cannot be undone. Its runs and what the audit log says about it are kept, and so are its agents.")
          : tr("Delete this agent and all its versions? This cannot be undone. Its runs and what the audit log says about it are kept.")}
        onYes={async () => { const gone = await run(() => translated(del(base)), tr("Deleted")); if (gone !== undefined) go("agents"); }} />}
      {restore !== null && <Confirm yes="Restore" onClose={() => setRestore(null)}
        text={isTeam ? tr("Bring back version {n}? It is saved as a new version, so nothing is lost. A team that is switched on keeps working as before until you switch the new version on.", { n: restore })
          : tr("Bring back version {n}? It is saved as a new version, so nothing is lost. An agent that is switched on keeps working as before until you switch the new version on.", { n: restore })}
        onYes={() => { void act(`versions/${restore}/restore`, tr("Brought back as a new version")); }} />}
      {seen !== null && <VersionModal agentId={a.id} version={seen} mine={mine} agents={agents} onClose={() => setSeen(null)} />}
    </div>
  );
}

/** What the agent does, in plain words. While a newer version waits to be switched on, this is the version that is
 *  at work, not the one that was saved last: the page must not describe something the agent is not yet doing. */
function Described({ agent: a, newest, abilities, mine, agents }: { agent: Agent; newest: AgentConfig; abilities: Ability[]; mine: boolean;
  agents: AgentSummary[] }): ReactNode {
  const { ws } = useApp();
  const atWork = a.pending_changes && a.active_version ? a.active_version : null;
  const earlier = useLoad<{ config: unknown } | null>(
    () => (atWork ? get<{ config: unknown }>(wsPath(ws, `/agents/${a.id}/versions/${atWork}`)) : Promise.resolve(null)), [a.id, atWork]);
  const heading = a.kind === "team"
    ? (atWork ? tr("What this team does (version {n}, switched on)", { n: atWork }) : tr("What this team does"))
    : (atWork ? tr("What this agent does (version {n}, switched on)", { n: atWork }) : tr("What this agent does"));
  return (
    <section className="panel panel-pad">
      <h2 className="h3">{heading}</h2>
      <ErrorBox error={earlier.error} />
      {atWork && !earlier.data ? (earlier.error ? null : <Loading />)
        : <Facts config={atWork && earlier.data ? readConfig(earlier.data.config) : newest} abilities={abilities} mine={mine} nextRun={a.next_run_at}
          agents={agents} />}
    </section>
  );
}

/** What a run of the agent would be told from the workspace's memory if it started now: each memory with who saved
 *  it, and how many are left out and why. It shows what every member reads on the Memory page, where a memory is
 *  corrected, put away or deleted; nothing is changed here. `stamp` changes when a run was added, so the list is
 *  read again after one. */
function Remembered({ agent: a, stamp }: { agent: Agent; stamp: string }): ReactNode {
  const { ws } = useApp();
  const seen = useLoad(() => get<MemoryView>(wsPath(ws, `/agents/${a.id}/memory`)), [ws.id, a.id, a.active_version, a.current_version, a.state, stamp]);
  const v = seen.data;
  const nothing = v ? memoryNothingWords(v, tr) : null;
  return (
    <section className="panel panel-pad studio-memory-view">
      <h2 className="h3">{tr("What it would be told from memory")}</h2>
      <ErrorBox error={seen.error} />
      {!v ? (seen.error ? null : <Loading />) : (
        <>
          {v.told.length > 0 && <p className="xs muted">{tr("If it ran now, as version {n} says. Each of these was saved in this workspace and approved by a person; none is anybody's personal memory.", { n: v.version ?? 0 })}</p>}
          {nothing && <p className="small muted">{nothing}</p>}
          {v.told.length > 0 && (
            <ul className="studio-plain">
              {v.told.map((m) => (
                <li key={m.id}>
                  <a href={`#/memory?id=${m.id}`}><bdi>{m.content}</bdi></a>{" "}
                  <span className={m.why === "pinned" ? "tag blue" : "tag"}>{memoryWhyWords(m.why, tr)}</span>
                  <span className="xs muted studio-memory-by">{filled(tr("Saved by {name}. Last saved or changed {when}."), { name: m.saved_by || "—", when: fmtDateTime(m.changed_at) })}</span>
                </li>
              ))}
            </ul>
          )}
          {v.use && MEMORY_LEFT_OUT.filter((code) => (v.left_out[code] || 0) > 0).map((code) => (
            <p key={code} className={code === "secret" ? "notice warn small" : "xs muted"}>{memoryLeftOutWords(code, v.left_out[code], v.max_age_days, tr)}</p>))}
          {v.use && (a.in_teams || []).length > 0 && <p className="xs muted">{tr("As a step of a team's plan it is also told what bears on what it is handed.")}</p>}
          <p className="xs muted" style={{ marginBottom: 0 }}><a href="#/memory">{tr("A memory is corrected, put away or deleted on the Memory page.")}</a></p>
        </>
      )}
    </section>
  );
}

/** How the agent has done over a period, for its owner and the workspace's admins: counts of what the Desk kept of
 *  its runs. What people decided is shown as what they decided, with the sentence that it is not accuracy; the cost
 *  is marked as worked out; and what is worth a look is said in sentences that change nothing. `stamp` changes when
 *  a run was added, so the counts are read again after one. */
function HowItHasDone({ agent: a, stamp }: { agent: Agent; stamp: string }): ReactNode {
  const { ws } = useApp();
  const [days, setDays] = useState<number>(30);
  const seen = useLoad(() => get<Performance>(wsPath(ws, `/agents/${a.id}/performance?days=${days}`)), [ws.id, a.id, days, stamp]);
  const p = seen.data;
  const read = p?.decisions.readings;
  const acts = p?.decisions.actions;
  const tokens = p?.usage.tokens || {};
  const decidedIn = p ? tookWords(p.decisions.time_to_decide, "decisions", tr) : null;
  const lasted = p ? tookWords(p.duration, "runs", tr) : null;
  return (
    <section className="panel panel-pad studio-performance section" aria-label={tr("How it has done")}>
      <div className="spread">
        <h2 className="h3" style={{ margin: 0 }}>{tr("How it has done")}</h2>
        <label className="row small"><span className="muted">{tr("Period")}</span>
          <select className="select" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {PERFORMANCE_DAYS.map((d) => <option key={d} value={d}>{tr("The last {n} days", { n: d })}</option>)}
          </select></label>
      </div>
      <p className="xs muted">{tr("Counted from what the Desk kept of its runs. No model was asked, and nothing is taken from what a model said of its own work.")}</p>
      <ErrorBox error={seen.error} />
      {!p ? (seen.error ? null : <Loading />) : p.runs.started === 0 && p.runs.passed_over === 0 ? (
        <p className="small muted">{tr("No runs in this period.")}{p.previous.started > 0 ? <>{" "}{tr("In the {days} days before it: {n} started, {failed} failed.", { days: p.days, n: p.previous.started, failed: p.previous.failed })}</> : null}</p>
      ) : (
        <dl className="facts">
          <div>
            <dt>{tr("Runs")}</dt>
            <dd>
              {tr("Started: {n}. Finished: {done}. Failed: {failed}. Stopped: {stopped}. Rejected by the person who read the result: {rejected}. Under way: {under}.",
                { n: p.runs.started, done: p.runs.done, failed: p.runs.failed, stopped: p.runs.stopped, rejected: p.runs.rejected, under: p.runs.under_way })}
              {p.runs.undecided > 0 && <div className="small muted">{tr("Stopped by the Desk because nobody decided in time: {n}.", { n: p.runs.undecided })}</div>}
              <div className="small muted">{tr("Started by its timetable: {a}. By a person: {b}. As a step of a team: {c}.", { a: p.runs.how.schedule, b: p.runs.how.manual, c: p.runs.how.team })}</div>
              {p.runs.passed_over > 0 && <div className="small muted">{tr("Times of its timetable that did not run: {n}.", { n: p.runs.passed_over })}</div>}
              {p.runs.tried_again > 0 && <div className="small muted">{tr("Tried again after a failure: {n}.", { n: p.runs.tried_again })}</div>}
              {p.runs.waiting_to_try > 0 && <div className="small muted">{tr("Waiting to be tried again: {n}.", { n: p.runs.waiting_to_try })}</div>}
              <div className="small muted">{tr("In the {days} days before it: {n} started, {failed} failed.", { days: p.days, n: p.previous.started, failed: p.previous.failed })}</div>
              {p.cut && <div className="small muted">{tr("Only the newest runs of the period were read: there were more than this page counts.")}</div>}
            </dd>
          </div>
          {read && acts && (read.asked > 0 || acts.asked > 0) && (
            <div>
              <dt>{tr("What people decided")}</dt>
              <dd>
                {read.asked > 0 && <>{p.kind === "team"
                  ? tr("Times a person was asked to read what the plan had produced, at one of its steps or before its report was delivered: {n}.", { n: read.asked })
                  : tr("Results a person was asked to read before delivery: {n}.", { n: read.asked })}{" "}{decisionsWords(read, tr)}</>}
                {p.decisions.changes_asked > 0 && <div className="small muted">{tr("Times a person asked for changes: {n}.", { n: p.decisions.changes_asked })}</div>}
                {acts.asked > 0 && <div>{tr("Actions it proposed: {n}. Approved: {a}. Rejected: {b}. Sent back for changes: {e}. Closed without a decision: {c}. Waiting: {d}.",
                  { n: acts.asked, a: acts.approved, b: acts.rejected, e: acts.sent_back, c: acts.closed, d: acts.waiting })}</div>}
                {decidedIn && <div className="small muted">{decidedIn}</div>}
                <p className="notice small" style={{ margin: "6px 0 0" }}>{noAccuracyWords(tr)}</p>
              </dd>
            </div>
          )}
          {lasted && (
            <div>
              <dt>{tr("How long a run took")}</dt>
              <dd>{lasted}</dd>
            </div>
          )}
          {p.calls.made > 0 && (
            <div>
              <dt>{tr("Calls of abilities")}</dt>
              <dd>{tr("Asked for: {n}. Of these, failed: {failed}. Refused, because what it asked for is not one of its abilities: {refused}.",
                { n: p.calls.made, failed: p.calls.failed, refused: p.calls.refused })}
                <div className="small muted">{tr("Runs that asked for a call: {of}. Runs in which a call failed or was refused: {n}.", { of: p.calls.runs_with, n: p.calls.runs_with_exceptions })}</div>
                {p.calls.refused_names.length > 0 && <div className="small muted">{tr("It asked for:")}{" "}<bdi>{p.calls.refused_names.join(", ")}</bdi></div>}</dd>
            </div>
          )}
          {p.figures.results > 0 && (
            <div>
              <dt>{tr("Figures in its results")}</dt>
              <dd>{tr("Results: {n}. Every figure found in what was read or in saved memory: {a}. With a figure found in nothing: {b}. With a figure from saved memory: {c}.",
                { n: p.figures.results, a: p.figures.all_found, b: p.figures.with_not_found, c: p.figures.with_from_memory })}
                {p.figures.not_checked > 0 && <div className="small muted">{tr("With no check kept beside them: {n}.", { n: p.figures.not_checked })}</div>}</dd>
            </div>
          )}
          {p.usage.model_calls > 0 && (
            <div>
              <dt>{tr("What it used")}</dt>
              <dd>{tr("Calls to the model: {calls}. Tokens in: {in}. Tokens out: {out}.",
                { calls: p.usage.model_calls, in: fmtNumber(tokens.input_tokens || 0, 0), out: fmtNumber(tokens.output_tokens || 0, 0) })}
                {costWords(p.cost, tr).map((c, i) => (
                  <div key={i} className="small muted">{c.amount ? filled(c.text, { amount: fmtMoney(c.amount.amount, c.amount.currency, 2) }) : c.text}</div>))}</dd>
            </div>
          )}
          {p.errors.length > 0 && (
            <div>
              <dt>{tr("What ended more than one run")}</dt>
              <dd><ul className="studio-plain">{p.errors.map((e, i) => (
                <li key={i}>{tr("{n} runs:", { n: e.count })}{" "}<bdi>{repeatedErrorWords(e, tr)}</bdi></li>))}</ul></dd>
            </div>
          )}
          {p.by_version.length > 1 && (
            <div>
              <dt>{tr("By version")}</dt>
              <dd><ul className="studio-plain">{p.by_version.map((v) => (
                <li key={v.version}>{tr("Version {v}. Runs: {n}. Failed: {failed}. Results a person decided: {read}. Approved as written: {written}.",
                  { v: v.version, n: v.started, failed: v.failed, read: v.readings, written: v.approved_as_written })}</li>))}</ul></dd>
            </div>
          )}
          {p.suggestions.length > 0 && (
            <div>
              <dt>{tr("Worth a look")}</dt>
              <dd>
                <ul className="studio-plain">{p.suggestions.map((s) => <li key={s.code}>{suggestionWords(s, tr)}</li>)}</ul>
                <p className="xs muted" style={{ margin: "6px 0 0" }}>{tr("These are read from the counts above by fixed rules. Nothing is changed by them: an agent changes when a person saves a new version of it and switches it on.")}</p>
              </dd>
            </div>
          )}
        </dl>
      )}
    </section>
  );
}

/** What the agent may do as things stand now, as the engine works it out when asked: whose role it runs with, each
 *  ability and whether it can be used, who hears it and who decides what it asks. */
function MayDoNow({ agent: a, stamp }: { agent: Agent; stamp: string }): ReactNode {
  const { ws } = useApp();
  const p = useLoad(() => get<Permissions>(wsPath(ws, `/agents/${a.id}/permissions?lang=${lang()}`)), [ws.id, a.id, stamp]);
  const d = p.data;
  if (!d) return null;
  const mine = d.runs_as.id === a.owner.id;
  return (
    <section className="panel panel-pad section studio-may" aria-labelledby="studio-may">
      <h2 className="h3" id="studio-may">{tr("What it may do now")}</h2>
      <p className="small muted">{d.of === "active" ? tr("Of version {n}, which is switched on, and the workspace as it is at this moment.", { n: d.version })
        : tr("Of version {n}, the newest, and the workspace as it is at this moment.", { n: d.version })}</p>
      <dl className="studio-may-facts">
        <div><dt>{tr("It works as")}</dt><dd><bdi>{d.runs_as.name || "—"}</bdi>{d.runs_as.role ? ` (${tr(d.runs_as.role)})` : ""}
          {!d.runs_as.can_act && <div className="small">{tr("Its owner can no longer act in this workspace, so it does not run.")}</div>}</dd></div>
        <div><dt>{tr("Who hears it")}</dt><dd>{recipientsWords(d.hears.recipients, mine, tr)}{": "}{listed(d.hears.channels.map((c) => channelWord(c, tr)), lang())}
          {d.hears.read_first && <div className="small">{tr("A person reads each result before it is delivered.")}</div>}</dd></div>
        <div><dt>{tr("Who decides what it asks")}</dt><dd>{decidesWords(d.decides, tr)}</dd></div>
      </dl>
      <ul className="list studio-may-abilities">
        {d.abilities.map((x) => {
          const why = abilityStandsWords(x.state, tr);
          return (
            <li key={x.id}>
              <div className="spread"><bdi>{x.title}</bdi>
                <span className="xs muted">{x.kind ? tr(KIND_WORDS[x.kind]) : ""}</span></div>
              <div className="xs muted">{why ?? tr("Can be used now.")}
                {x.needs_approval && <>{" "}{tr("Waits for a person's approval each time.")}</>}
                {x.sends_out && <>{" "}{tr("Can send something outside the workspace.")}</>}</div>
            </li>
          );
        })}
      </ul>
      {(d.stops.workspace || d.stops.server) && <p className="small">{d.stops.server ? tr("The operator of this server has stopped every agent.") : tr("Every agent of this workspace is stopped.")}</p>}
    </section>
  );
}

/** What the audit log holds of the agent, newest first, for its owner and admins. None of its words. */
function History({ agent: a, stamp }: { agent: Agent; stamp: string }): ReactNode {
  const { ws } = useApp();
  const [older, setOlder] = useState<HistoryItem[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const h = useLoad(async () => {
    const page = await get<{ items: HistoryItem[]; next_before: number | null }>(wsPath(ws, `/agents/${a.id}/history?limit=20`));
    setOlder([]); setNext(page.next_before);
    return page.items;
  }, [ws.id, a.id, stamp]);
  async function more(): Promise<void> {
    if (next === null) return;
    const page = await get<{ items: HistoryItem[]; next_before: number | null }>(wsPath(ws, `/agents/${a.id}/history?limit=20&before=${next}`));
    setOlder((o) => [...o, ...page.items]); setNext(page.next_before);
  }
  const items = [...(h.data || []), ...older];
  if (!items.length) return null;
  return (
    <section className="panel section" aria-labelledby="studio-history">
      <div className="panel-pad"><h2 className="h3" id="studio-history" style={{ margin: 0 }}>{tr("History")}</h2>
        <span className="xs muted">{tr("What was done to it and by whom, as the audit log keeps it.")}</span></div>
      <ul className="list">
        {items.map((i, n) => (
          <li key={n} className="spread"><span className="small">{filled(historyWords(i, tr) ?? i.action, { name: i.by?.name || "—" })}</span>
            <span className="xs muted">{fmtDateTime(i.at)}</span></li>))}
      </ul>
      {next !== null && <div className="panel-pad"><button className="btn small" onClick={() => { more().catch(() => undefined); }}>{tr("Show earlier entries")}</button></div>}
    </section>
  );
}

function Crumbs({ name }: { name?: string }): ReactNode {
  return (
    <nav className="crumbs" aria-label={tr("You are here")}>
      <span className="crumb"><a href="#/agents">{tr("Agent Studio")}</a></span>
      {name && <span className="crumb"><span className="crumb-sep" aria-hidden="true">›</span><span aria-current="page"><bdi>{name}</bdi></span></span>}
    </nav>
  );
}

/** Switching an agent on is its owner's own act, so it is asked for in full: what will run, when, and as whom. */
function SwitchOn({ agent, config, count, onYes, onClose }: { agent: Agent; config: AgentConfig; count: number; onYes: () => void;
  onClose: () => void }): ReactNode {
  return (
    <Modal title={tr("Switch on “{name}”?", { name: agent.name })} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{tr("Cancel")}</button>
      <button className="btn primary" onClick={onYes}>{tr("Switch on")}</button></>}>
      <p>{config.team ? tr("Each step is done by one of your agents, with that agent's abilities and no others. Steps: {n}.", { n: count })
        : tr("It works as you, and it may use only what you chose for it. Abilities chosen: {n}.", { n: count })}</p>
      <p><span className="small muted">{tr("When it runs")}</span><br />{scheduleWords(config.schedule, tr, formatLocale())}</p>
      {!config.team && agent.can.tests && <Estimated agent={agent} />}
      <p className="muted">{tr("You can pause it at any moment, and so can an admin.")}</p>
    </Modal>
  );
}

function VersionModal({ agentId, version, mine, agents, onClose }: { agentId: string; version: number; mine: boolean; agents: AgentSummary[];
  onClose: () => void }): ReactNode {
  const { ws } = useApp();
  const v = useLoad(() => get<{ config: unknown; note: string }>(wsPath(ws, `/agents/${agentId}/versions/${version}`)), [agentId, version]);
  const catalog = useCatalog();
  return (
    <Modal wide title={tr("Version {n}", { n: version })} onClose={onClose}>
      <ErrorBox error={v.error} />
      {v.loading ? <Loading /> : v.data && <Facts config={readConfig(v.data.config)} abilities={catalog.data || []} mine={mine} agents={agents} />}
    </Modal>
  );
}

/** One run: how it went, step by step, and what it produced. It is read again while the run is under way. */
function RunPanel({ agentId, runId, mine, mayStop, abilities, onClose, onChanged }: { agentId: string; runId: string; mine: boolean;
  mayStop: boolean; abilities: Ability[]; onClose: () => void; onChanged: () => void }): ReactNode {
  const { ws } = useApp();
  const path = wsPath(ws, `/agents/${agentId}/runs/${runId}`);
  const r = useLoad(() => get<any>(path), [agentId, runId]);
  // what it did, in the order it happened; read again whenever the run is
  const did = useLoad(() => get<RunActivity>(`${path}/activity?lang=${lang()}`), [agentId, runId]);
  const { busy, run } = useAction();
  useEffect(() => {
    // a run that is under way is read again soon; a try that waits for its time, minutes away, now and then
    const again = !r.data ? 0 : RUN_WORKING.includes(r.data.status) ? 1500 : r.data.status === RUN_WAITING ? 20000 : 0;
    if (!again) return undefined;
    const t = setTimeout(() => { r.reload(); did.reload(); }, again);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [r.data]);
  useEffect(() => {
    if (r.data && !RUN_WORKING.includes(r.data.status)) did.reload();       // once more when it has ended
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [r.data?.status]);
  if (r.error) return <div className="panel panel-pad"><ErrorBox error={r.error} /></div>;
  if (!r.data) return <div className="panel panel-pad"><Loading /></div>;
  const d = r.data;
  const plan: TeamProgress | null = d.team || null;
  const partOf: PartOf | null = d.part_of || null;
  // a step of a team's plan that the Desk did by itself is a run of the team with one step: a call of one ability
  // by the Desk's own code, or a telling of the people the plan names
  const ownStep = partOf && partOf.team?.id === agentId ? ((d.timeline || []).some((s: any) => s.type === "notify") ? "tells" : "direct") : null;
  const result = String(d.context?.steps?.work?.output || "");
  const thread = (d.timeline || []).find((s: any) => s.thread_id)?.thread_id;
  const open = RUN_WORKING.includes(d.status) || d.status === RUN_WAITING;
  const started = d.status !== RUN_PASSED_OVER && d.status !== RUN_WAITING;      // the other two never ran
  const why = runReasonWords(d.reason, tr, d.time_given);
  const slot = slotWords(d.slot, formatLocale());
  const a = did.data;
  // the approval it waits for now: the last one asked for that nobody has decided
  const decidedIds = new Set((a?.events || []).filter((e) => ["approved", "rejected", "changes", "closed"].includes(e.kind)).map((e) => e.approval_id));
  const waitsFor = [...(a?.events || [])].reverse().find((e) => e.kind === "asked" && !decidedIds.has(e.approval_id))?.approval_id;
  async function stop() {
    await run(() => translated(post(`${path}/stop`)), d.status === RUN_WAITING ? tr("It will not be tried again") : tr("Stopped"));
    r.reload();
    onChanged();
  }
  async function keep(on: boolean) {
    await run(() => translated(on ? post(`${path}/keep`) : del(`${path}/keep`)), on ? tr("This run is kept") : tr("This run is no longer marked"));
    r.reload();
  }
  return (
    <section className="panel panel-pad stack" aria-label={tr("Run")}>
      <div className="spread"><h3>{tr("Run")}{" "}{fmtDateTime(d.started_at)}</h3><span className="row"><RunTag status={d.status} />
        <button className="btn ghost small" onClick={onClose} aria-label={tr("Close run")}><Icon name="x" /></button></span></div>
      {why ? <div className={`notice small ${d.status === "failed" ? "error" : "warn"}`}>{why}
        {/* why it could not start, in the engine's words, for those the engine gives them to */}
        {d.reason === "cannot_start" && d.error ? <div className="xs" dir="auto" style={{ marginTop: 4 }}>{d.error}</div> : null}</div>
        : d.status === "stopped" ? <div className="notice warn small">{tr("This run stopped because the agent was paused, put in the archive or deleted.")}</div>
          : d.status === "rejected" ? <div className="notice warn small">{tr("The person who read the result rejected it, so nothing was delivered.")}</div>
            : d.error && <div className="notice error small" dir="auto">{d.error}</div>}
      {d.status === "waiting_approval" && <div className="notice warn small">{tr("It waits for a decision.")}{" "}
        <a href={waitsFor ? `#/agents/approvals?approval=${waitsFor}` : "#/agents/approvals"}>{tr("Open what it asks for")}</a></div>}
      {partOf && <p className="small" style={{ margin: 0 }}>{partOf.team
        ? filled(tr("This run is a step of a run of the team {name}."), { name: partOf.team.name })
        : tr("This run was a step of a run of a team that has been deleted.")}{" "}
        {ownStep === "tells" ? tr("The Desk did it by its own code: it told the people the plan names, and no model was asked.")
          : ownStep === "direct" ? tr("The Desk did it by its own code, and no model was asked. What it produced went to the steps of the plan that wait for it.")
            : tr("What it produced went into the team's report; it was not delivered by itself.")}
        {partOf.team && <>{" "}<a href={`#/agents/${partOf.team.id}?run=${partOf.run_id}`}>{tr("Open the team's run")}</a></>}</p>}
      {(slot || d.attempt > 1 || d.status === RUN_WAITING) && (
        <ul className="studio-plain small">
          {slot && <li>{filled(tr("On its timetable, for {when}."), { when: slot })}</li>}
          {slot && d.late && started ? <li>{filled(tr("It started late, at {when}: the Desk was off or could not start it on time."),
            { when: onSlotClock(d.started_at, d.slot, formatLocale()) || fmtDateTime(d.started_at) })}</li> : null}
          {d.missed ? <li>{tr("Later times of the timetable that had passed by then and were not run: {n}", { n: d.missed })}</li> : null}
          {d.tries && (d.attempt > 1 || d.status === RUN_WAITING) ? <li>{tr("Try {n} of {max}: the try before it failed for a reason that may pass.",
            { n: d.attempt, max: d.tries })}</li> : null}
          {d.status === RUN_WAITING && d.start_after ? <li>{filled(tr("It starts at {when}."), { when: fmtDateTime(d.start_after) })}</li> : null}
        </ul>
      )}
      {open && mayStop && <div><button className="btn small" disabled={busy} onClick={stop}><Icon name="stop" />
        {d.status === RUN_WAITING ? tr("Do not try again") : tr("Stop this run")}</button></div>}
      {mayStop && <div className="row"><button className="btn small" disabled={busy} onClick={() => keep(!d.kept_at)}>
        {d.kept_at ? tr("Do not keep this run any longer") : tr("Keep this run")}</button>
        <span className="xs muted">{d.kept_at ? tr("It is not deleted, however old it gets.") : tr("Then it is not deleted when the workspace deletes old runs.")}</span></div>}
      {(d.timeline || []).length > 0 && <ol className="timeline">
        {(d.timeline || []).map((s: any) => (
          <li key={s.id} className={`tl tl-${String(s.status).replace(" ", "-")}`}>
            <div className="spread">
              <strong className="small">{s.type === "team" ? tr(PLAN_STEP_WORDS) : ownStep === "direct" ? tr("The Desk reads or does this by its own code")
                : ownStep === "tells" ? tr("The people it is for are told") : STEP_WORDS[s.id] ? tr(STEP_WORDS[s.id]) : s.name}</strong>
              <span className="xs muted">{tr(RUN_STEP_WORD[s.status] || s.status)}</span>
            </div>
            {s.error && <div className="xs neg" dir="auto">{s.error}</div>}
          </li>
        ))}
      </ol>}
      {plan && <PlanProgress team={plan} abilities={abilities} teamId={agentId} />}
      {a && !a.hidden && a.events.length > 0 && (
        <div>
          <h4 className="small studio-part">{tr("What happened")}</h4>
          <ol className="studio-events">
            {a.events.map((e, i) => (
              <li key={i}><span className="xs muted">{clockTime(e.at)}</span>
                <span className="small">{filled(runEventWords(e, tr), { name: e.by || "—", title: e.title || "" })}</span></li>))}
          </ol>
        </div>
      )}
      {result && (
        <div>
          <h4 className="small" style={{ margin: "0 0 4px" }}>{tr("What it produced")}</h4>
          <div className="answer studio-result" dir="auto"><Markdown text={result} /></div>
          <FiguresLine found={d.figures} style={{ margin: "6px 0 0" }} />
        </div>
      )}
      {a && !a.hidden && <RunDetails a={a} />}
      {d.result_hidden && d.status !== RUN_PASSED_OVER && d.status !== RUN_WAITING
        && <p className="small muted">{tr("What it produced is shown to its owner, to admins and to the people it was delivered to.")}</p>}
      {mine && thread && <a className="small" href={`#/chat/${thread}`}>{tr("Open the conversation")}</a>}
    </section>
  );
}

/** What an authorised reader can open about a run: what it was given, the calls it made, what was decided, how
 *  long it took and what the model's calls came to. Nothing here was written by a model. */
function RunDetails({ a }: { a: RunActivity }): ReactNode {
  const tokens = a.usage?.tokens || {};
  return (
    <details className="small">
      <summary>{tr("The details of this run")}</summary>
      <div className="stack" style={{ gap: 10, marginTop: 8 }}>
        {a.inputs && (
          <div>
            <h4 className="small studio-part">{tr("What it was given")}</h4>
            <p style={{ margin: 0 }}>{tr("Version {n}.", { n: a.inputs.version ?? 0 })}{a.inputs.today ? <>{" "}{filled(tr("It was told that today is {day}."), { day: a.inputs.today })}</> : null}</p>
            <p className="muted" style={{ margin: "2px 0 0" }}>{tr("Abilities:")}{" "}{a.inputs.abilities.map((x) => x.title).join("; ") || "—"}</p>
          </div>
        )}
        {a.inputs?.memory && (
          <div>
            <h4 className="small studio-part">{tr("What it was told from memory")}</h4>
            {!a.inputs.memory.use ? <p className="muted" style={{ margin: 0 }}>{tr("It ran without memory.")}</p>
              : a.inputs.memory.told.length === 0 ? <p className="muted" style={{ margin: 0 }}>{tr("None is kept with a result of this run.")}</p> : (
                <>
                  <ul className="studio-plain">{a.inputs.memory.told.map((m) => <li key={m.id}><bdi>{m.content}</bdi></li>)}</ul>
                  <p className="xs muted" style={{ margin: "2px 0 0" }}>{tr("As each read when the run was told it. A person approved each one; no ability read them in this run.")}</p>
                </>
              )}
          </div>
        )}
        {(a.calls || []).length > 0 && (
          <div>
            <h4 className="small studio-part">{tr("What it called")}</h4>
            <CallsSeen items={a.calls || []} />
          </div>
        )}
        {(a.decisions || []).length > 0 && (
          <div>
            <h4 className="small studio-part">{tr("What was decided")}</h4>
            <ul className="studio-plain">
              {(a.decisions || []).map((x) => (
                <li key={x.approval_id}>
                  <a href={`#/agents/approvals?approval=${x.approval_id}`}>{x.what === "review" ? tr("The result, before delivery")
                    : x.what === "reading" ? tr("What the plan had produced so far") : x.what === "go_ahead" ? tr("Going on with the plan")
                      : x.what === "sending" ? tr("A communication, before it is sent") : <bdi>{x.title}</bdi>}</a>
                  {": "}{x.outcome === "approved" ? filled(tr("approved by {name}"), { name: x.by || "—" })
                    : x.outcome === "rejected" ? filled(tr("rejected by {name}"), { name: x.by || "—" })
                      : x.outcome === "changes" ? filled(tr("{name} asked for changes"), { name: x.by || "—" })
                        : x.outcome === "closed" ? tr("closed") : tr("waiting for a decision")}
                  {x.note && <span className="studio-quote" dir="auto">{x.note}</span>}
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="muted" style={{ margin: 0 }}>
          {typeof a.duration === "number" && <>{tr("It took {n} seconds.", { n: fmtNumber(a.duration, 1) })}{" "}</>}
          {a.usage && a.usage.model_calls > 0 && <>{filled(tr("Calls to the model {model}: {calls}. Tokens in: {in}. Tokens out: {out}."),
            { model: a.usage.model || "—", calls: a.usage.model_calls, in: fmtNumber(tokens.input_tokens || 0, 0), out: fmtNumber(tokens.output_tokens || 0, 0) })}{" "}</>}
          {a.usage?.money ? filled(tr("Cost at the rate entered for this model: {amount}."), { amount: fmtMoney(a.usage.money.amount, a.usage.money.currency, 2) })
            : a.usage && a.usage.model_calls > 0 ? tr("No rate is entered for this model, so what the run cost is not stated.") : null}
        </p>
      </div>
    </details>
  );
}

const RUN_STEP_WORD: Record<string, string> = { done: "done", failed: "failed", running: "running", waiting: "waiting",
  pending: "not started", skipped: "skipped", "not run": "not run", stopped: "stopped" };
