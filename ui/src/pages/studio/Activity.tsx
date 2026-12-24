// Agent Studio: what the workspace's agents did and what was done to them, newest first. Every member reads it. It
// holds no words of a run or of an approval: each line leads to the run or the approval, where the engine decides
// what its reader may see.
import { useEffect, useState, type ReactNode } from "react";
import { get } from "../../lib/api";
import { useApp, wsPath } from "../../lib/app";
import { fmtDate, formatLocale } from "../../lib/format";
import { lang, tr } from "../../lib/i18n";
import { Empty, ErrorBox, Loading, PageHead } from "../../components/ui";
import { approvalStandsWords, feedWords, runReasonWords, type FeedItem } from "../../lib/studio";
import { RunTag, SectionTabs, filled } from "./parts";

type Page = { items: FeedItem[]; next_before: number | null };

export function ActivityPage(): ReactNode {
  const { ws } = useApp();
  const [items, setItems] = useState<FeedItem[]>([]);
  const [older, setOlder] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  async function load(before?: number) {
    try {
      const page = await get<Page>(wsPath(ws, `/agent-activity?lang=${lang()}${before ? `&before=${before}` : ""}`));
      setItems((old) => (before ? [...old, ...page.items] : page.items));
      setOlder(page.next_before);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    setItems([]); setLoading(true);
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ws.id]);

  // one heading for each day, on the reader's own clock
  const days: { day: string; rows: FeedItem[] }[] = [];
  for (const item of items) {
    const day = fmtDate(item.at);
    const last = days[days.length - 1];
    if (last && last.day === day) last.rows.push(item); else days.push({ day, rows: [item] });
  }
  const clock = new Intl.DateTimeFormat(formatLocale(), { hour: "2-digit", minute: "2-digit" });
  return (
    <div className="page studio">
      <PageHead title={tr("Agent Studio")} sub={tr("What the workspace's agents did, and what was done to them. Open a line to read more, where you may.")} />
      <SectionTabs at="activity" />
      <ErrorBox error={error} />
      {loading ? <Loading /> : items.length === 0 ? (
        <div className="panel"><Empty title={tr("Nothing has happened yet")}>{tr("When an agent runs, asks for approval or is changed, it is written here.")}</Empty></div>
      ) : (
        <div className="stack">
          {days.map((d) => (
            <section key={d.day} className="panel panel-pad">
              <h2 className="h3" style={{ marginTop: 0 }}>{d.day}</h2>
              <ol className="studio-events studio-feed">
                {d.rows.map((i, n) => <li key={`${i.at}-${n}`}><span className="xs muted">{clock.format(new Date(i.at * 1000))}</span><Line item={i} /></li>)}
              </ol>
            </section>
          ))}
          {older !== null && <div><button className="btn small" onClick={() => { void load(older); }}>{tr("Earlier")}</button></div>}
        </div>
      )}
    </div>
  );
}

/** One line: who did what to which agent, how it stands, and the way to it. */
function Line({ item: i }: { item: FeedItem }): ReactNode {
  const agent = i.agent?.name || tr("an agent that was deleted");
  const words = filled(feedWords(i, tr), { name: i.by || "—", agent, title: i.title || "" });
  // what was done to every agent at once leads to the page that says what the workspace decided
  const href = i.kind === "workspace" ? "#/agents/rules" : !i.agent || i.agent.deleted ? null
    : i.kind === "approval" ? `#/agents/approvals?approval=${i.approval_id}`
      : i.kind === "run" ? `#/agents/${i.agent.id}?run=${i.run_id}` : `#/agents/${i.agent.id}`;
  const why = i.kind === "run" ? runReasonWords(i.reason, tr, i.time_given) : i.kind === "approval" && i.void ? runReasonWords(i.void, tr) : null;
  return (
    <span className="small">
      {href ? <a href={href}>{words}</a> : words}
      {i.kind === "run" && i.status && <>{" "}<RunTag status={i.status} /></>}
      {i.kind === "approval" && i.status && <span className="muted">{" · "}{filled(approvalStandsWords(i.status, tr), { name: i.by || "—" })}</span>}
      {why && <span className="xs muted studio-why">{why}</span>}
    </span>
  );
}
