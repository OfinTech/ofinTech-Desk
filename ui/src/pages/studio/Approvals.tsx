// Agent Studio: what agents ask to do before they do it. An approval is decided here by the agent's owner or by an
// admin of the workspace; everybody else sees that something waits, and not what. The engine decides who may read
// and who may decide (docs/agent-studio/05-permissions-and-governance.md); this page shows what it says and asks it
// again on every act.
import { useEffect, useState, type ReactNode } from "react";
import { get, post } from "../../lib/api";
import { useApp, wsPath } from "../../lib/app";
import { fmtDate, fmtDateTime, fmtNumber, fmtRelative } from "../../lib/format";
import { Markdown } from "../../lib/markdown";
import { lang, tr } from "../../lib/i18n";
import { Empty, ErrorBox, Loading, PageHead, query, useAction, useLoad } from "../../components/ui";
import {
  APPROVAL_NOTE_CHARS, TELLING_KINDS, approvalEventWords, approvalTag, channelWord, consequenceWords, figuresWords, heldWords, kindWords,
  partWords, recipientsWords, roleWord, runReasonWords, stillWords, type ApprovalCard, type Channel, type Reached,
} from "../../lib/studio";
import { CallsSeen, FiguresLine, SectionTabs, filled, translated } from "./parts";

type Which = "waiting" | "decided";

export function ApprovalsPage(): ReactNode {
  const { ws, refreshCounts } = useApp();
  const [which, setWhich] = useState<Which>("waiting");
  const [stamp, setStamp] = useState(0);                      // counts what was done here, so the tabs count again
  const wanted = query().get("approval");                    // a notification leads to one approval
  const list = useLoad(() => get<{ approvals: ApprovalCard[]; next_before: number | null }>(
    wsPath(ws, `/agent-approvals?status=${which}&lang=${lang()}`)), [ws.id, which]);
  const one = useLoad<ApprovalCard | null>(
    () => (wanted ? get<ApprovalCard>(wsPath(ws, `/agent-approvals/${wanted}?lang=${lang()}`)) : Promise.resolve(null)), [ws.id, wanted]);
  const rows = (list.data?.approvals || []).filter((a) => a.id !== one.data?.id);
  function changed() {
    list.reload(); one.reload(); setStamp((n) => n + 1); refreshCounts();
  }
  // What waits is read again now and then: an agent that was sent back to do its work again asks anew when it is
  // done, and an approval that no longer stands is closed by the engine on its own. The cards stay as they are
  // meanwhile, with whatever a person has typed in them.
  useEffect(() => {
    if (which !== "waiting") return undefined;
    const t = setInterval(() => { list.reload(); }, 4000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [which, ws.id]);
  // the count on the tab is of the same list: when what waits changes under the page, the tab counts again
  const waiting = which === "waiting" && list.data ? list.data.approvals.length : -1;
  useEffect(() => {
    if (waiting >= 0) setStamp((n) => n + 1);
  }, [waiting]);
  return (
    <div className="page studio">
      <PageHead title={tr("Agent Studio")} sub={tr("What agents ask to do, before they do it. The agent's owner or an admin decides.")} />
      <SectionTabs at="approvals" stamp={stamp} />
      {wanted && <ErrorBox error={one.error} />}
      {one.data && <Card card={one.data} onChanged={changed} open />}
      <div className="seg" role="group" aria-label={tr("Which approvals to show")} style={{ margin: "12px 0" }}>
        <button aria-pressed={which === "waiting"} onClick={() => setWhich("waiting")}>{tr("Waiting for a decision")}</button>
        <button aria-pressed={which === "decided"} onClick={() => setWhich("decided")}>{tr("Decided or closed")}</button>
      </div>
      <ErrorBox error={list.error} />
      {list.loading && !list.data ? <Loading /> : rows.length === 0 && !one.data ? (
        <div className="panel"><Empty title={which === "waiting" ? tr("Nothing waits for a decision") : tr("Nothing here yet")}>
          {tr("When an agent wants to deliver a result that a person reads first, or to send or change something, it asks here and waits.")}</Empty></div>
      ) : <div className="stack">{rows.map((a) => <Card key={a.id} card={a} onChanged={changed} />)}</div>}
    </div>
  );
}

/** Who or what a thing would reach, one to a line. */
function Reach({ people }: { people: Reached[] }): ReactNode {
  if (!people.length) return <p className="small muted" style={{ margin: 0 }}>{tr("Nobody: it stays in this workspace.")}</p>;
  return (
    <ul className="studio-plain small">
      {people.map((p, i) => (
        <li key={p.id || `${p.address}-${i}`}>
          <bdi>{p.name || p.address}</bdi>
          {p.role && <span className="muted">{" "}({roleWord(p.role, tr)})</span>}
          {p.as && <span className="muted">{" "}({p.as === "cc" ? tr("Copy to") : tr("To")})</span>}
          <span className="muted">{" · "}{p.how.map((c) => channelWord(c as Channel, tr)).join(", ")}</span>
          {p.outside && <>{" "}<span className="tag amber">{tr("outside the Desk")}</span></>}
        </li>
      ))}
    </ul>
  );
}

function Card({ card: short, onChanged, open = false }: { card: ApprovalCard; onChanged: () => void; open?: boolean }): ReactNode {
  const { ws } = useApp();
  const { busy, run } = useAction();
  const [note, setNote] = useState("");
  const [words, setWords] = useState("");                     // the changes a person asks for
  const [asking, setAsking] = useState(false);
  const [comment, setComment] = useState("");
  const [whole, setWhole] = useState<ApprovalCard | null>(null);     // with what the agent did to get here
  const a = whole && whole.id === short.id ? { ...short, evidence: whole.evidence } : short;
  const path = wsPath(ws, `/agent-approvals/${a.id}`);
  useEffect(() => {
    if (open && a.can.read) get<ApprovalCard>(`${path}?lang=${lang()}`).then(setWhole).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a.id, open]);

  async function decide(approve: boolean) {
    const done = await run(() => translated(post(wsPath(ws, `/approvals/${a.id}/decide`), { approve, note: note.trim() || null })),
      approve ? tr("Approved") : tr("Rejected"));
    if (done !== undefined) setNote("");
    onChanged();
  }
  async function sendBack() {
    const done = await run(() => translated(post(`${path}/changes`, { text: words.trim() })), tr("Sent back to the agent"));
    if (done !== undefined) { setWords(""); setAsking(false); }
    onChanged();
  }
  async function say() {
    const done = await run(() => translated(post(`${path}/comments`, { text: comment.trim() })), tr("Comment added"));
    if (done !== undefined) setComment("");
    onChanged();
  }
  const name = a.agent.name || tr("an agent that was deleted");
  const [tagWord, tagClass] = approvalTag(a, tr);
  const still = stillWords(a.still, tr);
  const people = a.recipients || [];
  return (
    <section className="panel panel-pad stack studio-approval" aria-label={tr("Approval request")}>
      <div className="spread">
        <h2 className="h3" style={{ margin: 0 }}>
          {a.agent.deleted ? <bdi>{name}</bdi> : <a href={`#/agents/${a.agent.id}?run=${a.run_id}`}><bdi>{name}</bdi></a>}
          <span className="muted">{" · "}{a.action.does === "sends" ? tr("a communication waits for approval before it is sent")
            : a.asks === "approval" ? tr("its plan waits for approval before it goes on")
              : a.action.does === "continues" ? tr("what its plan has produced so far waits to be read before it goes on")
                : a.kind === "review" ? tr("its result waits to be read before it is delivered") : <bdi>{a.action.title}</bdi>}</span>
        </h2>
        <span className={`tag ${tagClass}`}>{tagWord}</span>
      </div>
      <p className="small muted studio-about" style={{ margin: 0 }}>
        <span>{filled(tr("Asked {when}."), { when: fmtRelative(a.created_at) })}</span>
        {a.status === "pending" && !a.expired && a.expires_at ? <span>{filled(tr("Waits until {when}."), { when: fmtDateTime(a.expires_at) })}</span> : null}
        {a.agent.owner && <span>{filled(tr("Owner: {name}"), { name: a.agent.owner.name })}</span>}
        {a.round > 0 && <span>{tr("Changes asked for in this run: {n} of {max}.", { n: a.round, max: a.rounds })}</span>}
      </p>
      {a.hidden ? <p className="small" style={{ margin: 0 }}>{tr("An agent asked for this. Its owner and the workspace's admins read and decide it.")}</p> : (
        <>
          {still && <div className="notice warn small">{still}{" "}{tr("It is closed and its run is ended the next time the Desk checks. Run the agent again for a new one.")}</div>}
          {a.status === "expired" && <div className="notice warn small">{runReasonWords(a.void || a.run.reason, tr, a.run.time_given) || tr("It was closed when its run ended.")}</div>}
          <div>
            <h3 className="small studio-part">{tr("What approving does")}</h3>
            <p className="small" style={{ margin: 0 }}>{consequenceWords(a.action.does, people.length, tr)}</p>
          </div>
          {(a.next || []).length > 0 && (
            <div>
              {/* a decision in the middle of a plan: the steps that start only once it is approved, by what each is */}
              <h3 className="small studio-part">{tr("What waits for this decision")}</h3>
              <ul className="studio-plain small">
                {(a.next || []).map((n) => (
                  <li key={n.id}>{n.name ? <><bdi>{n.name}</bdi><span className="muted">{" · "}{kindWords(n.kind, tr)}</span></> : kindWords(n.kind, tr)}
                    {TELLING_KINDS.includes(n.kind) && n.to && <span className="muted">{" · "}{recipientsWords(n.to, false, tr)}</span>}</li>
                ))}
              </ul>
            </div>
          )}
          <div>
            <h3 className="small studio-part">{tr("Who it reaches")}</h3>
            <Reach people={people} />
          </div>
          <div>
            <h3 className="small studio-part">{tr("What it says")}</h3>
            {a.checkpoint && (a.content || []).every((part) => !part.text.trim())
              && <p className="small muted" style={{ margin: 0 }}>{tr("Nothing: no step before it produced a result. It asks only whether the plan goes on.")}</p>}
            {(a.content || []).map((part) => (
              <div key={part.key} className="studio-said">
                {(a.content || []).length > 1 && <span className="xs muted">{partWords(part.key, tr)}</span>}
                {part.key === "result" ? <div className="answer studio-result" dir="auto"><Markdown text={part.text} /></div>
                  : <div className="studio-result" dir="auto" style={{ whiteSpace: "pre-wrap" }}>{part.text}</div>}
              </div>
            ))}
            {a.content_cut && <p className="notice warn small">{tr("This is too long to show whole. Read it in the agent's run before you decide.")}</p>}
            {/* what the Desk's own check of the figures found, said where the result is read and before it is decided */}
            {a.kind === "review" && a.status === "pending" && figuresWords(a.figures, tr)?.warn
              && <FiguresLine found={a.figures} style={{ margin: "6px 0 0" }} />}
            {heldWords(a.held, tr) && <p className="small muted" style={{ margin: "6px 0 0" }}>{heldWords(a.held, tr)}</p>}
          </div>
          {a.context && (
            <details className="small">
              <summary>{tr("What it was worked out from")}</summary>
              {a.context.today && <p style={{ margin: "6px 0" }}>{filled(tr("The agent was told that today is {day}."), { day: fmtDate(a.context.today) })}</p>}
              {a.context.datasets.length === 0 ? <p className="muted" style={{ margin: 0 }}>{tr("This workspace has no datasets.")}</p> : (
                <>
                  <p className="muted" style={{ margin: "0 0 4px" }}>{still ? tr("The workspace's datasets as they are now:")
                    : tr("The workspace's datasets. None has been written since this was asked for:")}</p>
                  <ul className="studio-plain">{a.context.datasets.map((d) => (
                    <li key={d.name}><bdi>{d.name}</bdi>{": "}{tr("{n} rows", { n: fmtNumber(d.rows, 0) })}
                      <span className="muted">{", "}{filled(tr("last written {when}"), { when: fmtDateTime(d.refreshed_at) })}</span></li>))}</ul>
                </>
              )}
            </details>
          )}
          <details className="small" onToggle={(e) => {
            if ((e.target as HTMLDetailsElement).open && !whole) get<ApprovalCard>(`${path}?lang=${lang()}`).then(setWhole).catch(() => undefined);
          }} open={open || undefined}>
            <summary>{a.team ? tr("What its steps did to get here") : tr("What the agent did to get here")}</summary>
            {!a.evidence ? <Loading /> : (
              <div style={{ marginTop: 6 }}>
                {a.evidence.calls.length === 0 ? <p className="muted" style={{ margin: 0 }}>{a.team
                  ? tr("These steps used no ability.") : tr("It used none of its abilities before it asked.")}</p>
                  : <CallsSeen items={a.evidence.calls} />}
                <FiguresLine found={a.evidence.figures || undefined} style={{ margin: "6px 0 0" }} />
              </div>
            )}
          </details>
          {(a.history || []).length > 1 && (
            <div>
              <h3 className="small studio-part">{tr("What happened to it")}</h3>
              <ol className="studio-events">
                {(a.history || []).map((e, i) => (
                  <li key={i}>
                    <span className="xs muted">{e.at ? fmtDateTime(e.at) : ""}</span>
                    <span className="small">{filled(approvalEventWords(e, tr), { name: e.by || "—" })}
                      {e.text && <span className="studio-quote" dir="auto">{e.text}</span>}</span>
                  </li>
                ))}
              </ol>
            </div>
          )}
          {a.can.decide && (
            <div className="stack" style={{ gap: 8 }}>
              <p className="xs muted" style={{ margin: 0 }}>{tr("The agent's owner or an admin of the workspace decides this.")}
                {a.needs.fresh && <>{" "}{tr("Approving something that leaves the Desk may ask you to confirm your password first.")}</>}</p>
              {asking ? (
                <div className="stack" style={{ gap: 6 }}>
                  <label className="small" htmlFor={`changes-${a.id}`}>{tr("What should be different? The agent reads your words and does it again; nothing is sent meanwhile.")}</label>
                  <textarea id={`changes-${a.id}`} className="input" rows={3} maxLength={APPROVAL_NOTE_CHARS} value={words}
                    onChange={(e) => setWords(e.target.value)} dir="auto" />
                  <div className="row wrap">
                    <button className="btn primary" disabled={busy || !words.trim()} onClick={sendBack}>{tr("Send back to the agent")}</button>
                    <button className="btn" disabled={busy} onClick={() => setAsking(false)}>{tr("Cancel")}</button>
                  </div>
                </div>
              ) : (
                <div className="row wrap">
                  <input className="input grow" placeholder={tr("Note (optional)")} aria-label={tr("Note")} value={note} maxLength={APPROVAL_NOTE_CHARS}
                    onChange={(e) => setNote(e.target.value)} style={{ maxWidth: 320 }} dir="auto" />
                  <button className="btn primary" disabled={busy || !!still} onClick={() => decide(true)}>{tr("Approve")}</button>
                  {a.can.changes && <button className="btn" disabled={busy} onClick={() => setAsking(true)}>{tr("Ask for changes")}</button>}
                  <button className="btn danger" disabled={busy} onClick={() => decide(false)}>{tr("Reject")}</button>
                </div>
              )}
              {a.team && <p className="xs muted" style={{ margin: 0 }}>{a.action.does === "sends"
                ? tr("Rejecting sends nothing. The plan then stops there or goes on without this communication, as it says.")
                : a.asks === "approval" ? tr("Rejecting ends the run: the steps that wait for this approval never start, and nothing is delivered.")
                  : a.action.does === "continues" ? tr("Rejecting ends the run: the steps that wait for this reading never start, and nothing is delivered.")
                : tr("This is a team's report, the work of several agents, so changes cannot be asked of it. To have one agent do its part differently, change that agent and run the team again.")}</p>}
            </div>
          )}
          {a.can.comment && (
            <div className="row wrap">
              <input className="input grow" placeholder={tr("A comment for the others who decide")} aria-label={tr("Comment")} value={comment}
                maxLength={APPROVAL_NOTE_CHARS} onChange={(e) => setComment(e.target.value)} style={{ maxWidth: 420 }} dir="auto" />
              <button className="btn small" disabled={busy || !comment.trim()} onClick={say}>{tr("Add a comment")}</button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
