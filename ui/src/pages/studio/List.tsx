// Agent Studio: the agents of the workspace. Every member reads them; an editor creates one, and it is theirs.
import { useState, type ReactNode } from "react";
import { get } from "../../lib/api";
import { can, useApp, wsPath } from "../../lib/app";
import { fmtRelative, formatLocale } from "../../lib/format";
import { tr } from "../../lib/i18n";
import { Empty, ErrorBox, Icon, Loading, PageHead, go, useLoad } from "../../components/ui";
import { clockIn, scheduleWords, zoneOf, type AgentSummary } from "../../lib/studio";
import { RunTag, SectionTabs, StateTag, StopNotice, filled, useStopped } from "./parts";

type Tab = "mine" | "all" | "archive";

export function AgentList(): ReactNode {
  const { ws, session } = useApp();
  const list = useLoad(() => get<AgentSummary[]>(wsPath(ws, "/agents")), [ws.id]);
  const editor = can(ws, "editor");
  const [tab, setTab] = useState<Tab>(editor ? "mine" : "all");
  const me = session.user?.id;
  const stopped = useStopped();
  const all = list.data || [];
  const live = all.filter((a) => a.state !== "archived");
  const mine = live.filter((a) => a.owner.id === me);
  const archived = all.filter((a) => a.state === "archived");
  const shown = tab === "archive" ? archived : tab === "mine" ? mine : live;
  const tabs: [Tab, string, number][] = [["mine", tr("My agents"), mine.length], ["all", tr("All agents"), live.length],
    ["archive", tr("In the archive"), archived.length]];

  return (
    <div className="page studio">
      <PageHead title={tr("Agent Studio")}
        sub={tr("Give the assistant a job of its own: what it is responsible for, what it may read and do, when it runs and who hears the result.")}
        actions={<>
          <button className="btn" onClick={() => go("agents/rules")}>{tr("Rules")}</button>
          {all.length > 0 && <>
          <button className="btn" onClick={() => go("agents/catalog")}>{tr("Catalog")}</button>
          {editor && <>
          {/* a team is made of a person's own agents, so it is offered once they have one */}
          {mine.some((a) => a.kind !== "team") && <button className="btn" onClick={() => go("agents/new-team")}><Icon name="team" />{tr("New team")}</button>}
          <button className="btn primary" onClick={() => go("agents/new")}><Icon name="plus" />{tr("New agent")}</button></>}</>}</>} />
      <SectionTabs at="agents" />
      <StopNotice reason={stopped} />
      <ErrorBox error={list.error} />
      {list.loading ? <Loading /> : all.length === 0 ? <FirstVisit editor={editor} /> : (
        <>
          <div className="seg" role="group" aria-label={tr("Which agents to show")} style={{ marginBottom: 12 }}>
            {tabs.filter(([key, , n]) => (key === "mine" ? editor : key !== "archive" || n > 0)).map(([key, label, n]) => (
              <button key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{label}{" "}<span className="muted">{n}</span></button>))}
          </div>
          {shown.length === 0 ? (
            <div className="panel">
              {tab === "mine" ? (
                <Empty title={tr("You have no agents yet")}>
                  {tr("Your colleagues' agents are under “All agents”. You can read any of them and copy one to make it yours.")}</Empty>
              ) : <Empty title={tr("Nothing here")} />}
            </div>
          ) : (
            <ul className="list panel">
              {shown.map((a) => <li key={a.id}><Row agent={a} mine={a.owner.id === me} /></li>)}
            </ul>
          )}
        </>
      )}
    </div>
  );
}

function Row({ agent: a, mine }: { agent: AgentSummary; mine: boolean }): ReactNode {
  const { ws } = useApp();
  // the next run is said on the timetable's own clock, so "at 08:00" and the next run agree whatever the reader's
  const next = a.next_run_at ? clockIn(a.next_run_at, zoneOf(a.schedule, ws.timezone), formatLocale()) : null;
  return (
    <a className="item" href={`#/agents/${a.id}`}>
      <div className="spread">
        <strong><bdi>{a.name}</bdi></strong>
        <span className="row">
          {a.kind === "team" && <span className="tag info">{tr("team")}</span>}
          {a.pending_changes && <span className="tag amber">{tr("changes not switched on")}</span>}
          <StateTag state={a.state} />
        </span>
      </div>
      {a.description && <div className="small"><bdi>{a.description}</bdi></div>}
      <div className="small muted">{scheduleWords(a.schedule, tr, formatLocale())}{next && filled(tr(", next run {0}"), { 0: next })}</div>
      <div className="xs muted row wrap" style={{ marginTop: 2 }}>
        <span>{mine ? tr("Yours") : filled(tr("Owner: {name}"), { name: a.owner.name || "—" })}</span>
        {a.state === "draft" && a.problems_count > 0 && <span>{tr("To finish: {n}", { n: a.problems_count })}</span>}
        {a.last_run && <span className="row"><span>{filled(tr("Last run {when}"), { when: fmtRelative(a.last_run.started_at) })}</span><RunTag status={a.last_run.status} /></span>}
      </div>
    </a>
  );
}

/** Nobody in the workspace has made an agent yet: say what one is before asking for one. */
function FirstVisit({ editor }: { editor: boolean }): ReactNode {
  return (
    <div className="panel panel-pad studio-first">
      <h2>{tr("No agents yet")}</h2>
      <p>{tr("An agent is the assistant with a job of its own. You say what it is responsible for, choose what it may read and do, and decide when it runs and who hears the result.")}</p>
      <ul>
        <li>{tr("It uses only what you chose for it, and never more than you may do yourself.")}</li>
        <li>{tr("Anything that sends or changes something waits for a person's approval, as it does everywhere in the Desk.")}</li>
        <li>{tr("You can pause it at any moment. A run that is under way stops at its next step.")}</li>
      </ul>
      {editor ? <div className="row wrap"><button className="btn primary" onClick={() => go("agents/new")}><Icon name="plus" />{tr("Create your first agent")}</button>
        <button className="btn" onClick={() => go("agents/catalog")}>{tr("Catalog")}</button></div>
        : <p className="muted">{tr("Editors create agents. The ones they create appear here for everyone in the workspace to read.")}</p>}
    </div>
  );
}
