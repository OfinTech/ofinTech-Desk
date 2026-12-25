// Agent Studio: what a workspace decides for all of its agents (desk_engine/studio/governance.py). Every member
// reads it; an admin stops every agent, lifts the stop, and decides whether a second person is asked for and how long
// the runs are kept, after reading how many are older than that. The
// operator's stop is a setting of the server, shown here and lifted nowhere on these pages.
import { useState, type ReactNode } from "react";
import { del, get, post, put } from "../../lib/api";
import { useApp, wsPath } from "../../lib/app";
import { fmtRelative } from "../../lib/format";
import { N, tr } from "../../lib/i18n";
import { Confirm, ErrorBox, Field, Loading, PageHead, useAction, useLoad } from "../../components/ui";
import { RUN_DAYS_MAX, RUN_DAYS_MIN, SECOND_PERSON_NEEDS, STOP_NOTE_CHARS, type Governance } from "../../lib/studio";
import { SectionTabs, filled, translated } from "./parts";

export function RulesPage(): ReactNode {
  const { ws } = useApp();
  const g = useLoad(() => get<Governance>(wsPath(ws, "/agent-governance")), [ws.id]);
  const { busy, run } = useAction();
  const [note, setNote] = useState("");
  const [asking, setAsking] = useState(false);
  const [days, setDays] = useState("");
  const [older, setOlder] = useState<{ days: number; runs: number } | null>(null);      // what is said before it is saved
  const d = g.data;
  const path = (p: string) => wsPath(ws, p);

  async function stop(): Promise<void> {
    const done = await run(() => translated(post<Governance>(path("/agent-stop"), { note: note.trim() })),
      tr("Every agent of this workspace is stopped."));
    if (done) { setAsking(false); setNote(""); g.reload(); }
  }
  async function lift(): Promise<void> {
    if (await run(() => translated(del<Governance>(path("/agent-stop"))), tr("The stop is lifted."))) g.reload();
  }
  async function second(on: boolean): Promise<void> {
    if (await run(() => translated(put<Governance>(path("/agent-governance"), { second_person: on })))) g.reload();
  }

  const wanted = /^[0-9]{1,5}$/.test(days) && Number(days) >= RUN_DAYS_MIN && Number(days) <= RUN_DAYS_MAX ? Number(days) : null;
  async function look(): Promise<void> {
    const found = await run(() => translated(get<{ days: number; runs: number }>(path(`/agent-retention?days=${wanted}`))));
    if (found) setOlder(found);
  }
  async function keepFor(n: number | null): Promise<void> {
    if (await run(() => translated(put<Governance>(path("/agent-retention"), { days: n })), tr("Saved"))) { setDays(""); g.reload(); }
  }

  return (
    <div className="page studio">
      <PageHead title={tr("Rules for every agent")}
        sub={tr("What this workspace decides for all of its agents at once: whether they may run, whether a second person reads what they do, and how long their runs are kept.")} />
      <SectionTabs at="agents" />
      <ErrorBox error={g.error} />
      {g.loading || !d ? <Loading /> : (
        <>
          <section className="panel panel-pad section" aria-labelledby="studio-stop">
            <h2 className="h3" id="studio-stop">{tr("Stop every agent")}</h2>
            {d.server_stopped && <p className="notice warn" role="note">{tr("The operator of this server has stopped every agent. Nothing runs until the operator lifts the stop, which is done on the server and not on this page.")}</p>}
            {d.stopped ? (
              <>
                <p className="notice warn" role="note">{d.stopped_by
                  ? filled(tr("{name} stopped every agent of this workspace {when}. Nothing runs until the stop is lifted."), { name: d.stopped_by, when: fmtRelative(d.stopped_at) })
                  : tr("Every agent of this workspace is stopped. Nothing runs until the stop is lifted.")}</p>
                {d.note && <p><span className="muted">{tr("Their note:")}</span>{" "}<bdi>{d.note}</bdi></p>}
                {d.can.stop && <button className="btn" disabled={busy} onClick={lift}>{tr("Lift the stop")}</button>}
                <p className="small muted">{tr("Lifted, nothing that was ended starts again, and the times that came during the stop are not made up for. Each agent runs again from its next time.")}</p>
              </>
            ) : (
              <>
                <p>{tr("A stop ends what waits for a person and what waits for its time, cuts what the assistant is doing, and lets nothing new start. What is in the middle of one step goes no further than that step. The agents themselves are left as they are.")}</p>
                {d.can.stop && (asking ? (
                  <div className="studio-rows">
                    <Field label={tr("A note for the members (optional)")} hint={filled(tr("At most {n} characters."), { n: STOP_NOTE_CHARS })}>
                      <input value={note} maxLength={STOP_NOTE_CHARS} onChange={(e) => setNote(e.target.value)} /></Field>
                    <div className="row">
                      <button className="btn danger" disabled={busy} onClick={stop}>{tr("Stop every agent now")}</button>
                      <button className="btn" disabled={busy} onClick={() => setAsking(false)}>{tr("Cancel")}</button>
                    </div>
                  </div>
                ) : <button className="btn danger" onClick={() => setAsking(true)}>{tr("Stop every agent")}</button>)}
                {!d.can.stop && <p className="small muted">{tr("An admin of the workspace can stop every agent.")}</p>}
              </>
            )}
          </section>
          <section className="panel panel-pad section" aria-labelledby="studio-second">
            <h2 className="h3" id="studio-second">{tr("A second person")}</h2>
            <p>{d.second_person
              ? tr("This workspace asks for a second person. A version of an agent is switched on only after an admin who is not its owner has reviewed it, and what an agent asks approval for is approved by an admin who is not its owner. Its owner can still reject.")
              : tr("This workspace does not ask for a second person. An agent's owner switches its versions on, and an agent's owner or an admin approves what it asks for.")}</p>
            {d.can.decide && (d.second_person
              ? <button className="btn" disabled={busy} onClick={() => second(false)}>{tr("Stop asking for a second person")}</button>
              : <button className="btn" disabled={busy || d.deciders < SECOND_PERSON_NEEDS} onClick={() => second(true)}>{tr("Ask for a second person")}</button>)}
            {d.can.decide && !d.second_person && d.deciders < SECOND_PERSON_NEEDS && <p className="small muted">{tr("This needs two admins in the workspace, so that somebody other than an agent's owner can be the second person.")}</p>}
          </section>
          <section className="panel panel-pad section" aria-labelledby="studio-kept">
            <h2 className="h3" id="studio-kept">{tr("How long runs are kept")}</h2>
            <p>{d.run_days === null
              ? tr("The runs of this workspace's agents are kept for as long as the workspace exists.")
              : tr("Runs are deleted once this many days have passed since they ended: {n}. Their results, conversations, approvals and comments go with them.", { n: d.run_days })}</p>
            <p className="small muted">{tr("A run that has not ended is not deleted, nor one that somebody marked on its page to keep. Files a run made, what was already delivered and the audit log stay. Tests are not part of this: the newest few of each agent are kept.")}</p>
            {d.can.decide && (
              <div className="studio-rows">
                <Field label={tr("Days to keep a run")} hint={tr("A whole number from {min} to {max}.", { min: RUN_DAYS_MIN, max: RUN_DAYS_MAX })}>
                  <input className="input" style={{ maxWidth: 160 }} inputMode="numeric" value={days} maxLength={5} onChange={(e) => setDays(e.target.value.trim())} /></Field>
                <p className="notice warn" role="note">{tr("A file that a run made stays, but its figures can then no longer be followed to their source: the conversation they were read in is deleted with the run.")}</p>
                <div className="row">
                  <button className="btn" disabled={busy || wanted === null || wanted === d.run_days} onClick={look}>{tr("Save")}</button>
                  {d.run_days !== null && <button className="btn" disabled={busy} onClick={() => keepFor(null)}>{tr("Keep runs for ever")}</button>}
                </div>
              </div>
            )}
            {older && <Confirm yes={N("Save and delete")} onClose={() => setOlder(null)} onYes={() => { void keepFor(older.days); }}
              text={tr("Days to keep a run: {n}. Runs that are older now and will be deleted: {runs}. Later runs follow when they reach that age. A deleted run cannot be brought back.", { n: older.days, runs: older.runs })} />}
          </section>
        </>
      )}
    </div>
  );
}
