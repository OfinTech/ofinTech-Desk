// Agent Studio: what a workspace decides for all of its agents (desk_engine/studio/governance.py). Every member
// reads it; an admin stops every agent, lifts the stop, and decides whether a second person is asked for. The
// operator's stop is a setting of the server, shown here and lifted nowhere on these pages.
import { useState, type ReactNode } from "react";
import { del, get, post, put } from "../../lib/api";
import { useApp, wsPath } from "../../lib/app";
import { fmtRelative } from "../../lib/format";
import { tr } from "../../lib/i18n";
import { ErrorBox, Field, Loading, PageHead, useAction, useLoad } from "../../components/ui";
import { SECOND_PERSON_NEEDS, STOP_NOTE_CHARS, type Governance } from "../../lib/studio";
import { SectionTabs, filled, translated } from "./parts";

export function RulesPage(): ReactNode {
  const { ws } = useApp();
  const g = useLoad(() => get<Governance>(wsPath(ws, "/agent-governance")), [ws.id]);
  const { busy, run } = useAction();
  const [note, setNote] = useState("");
  const [asking, setAsking] = useState(false);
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

  return (
    <div className="page studio">
      <PageHead title={tr("Rules for every agent")}
        sub={tr("What this workspace decides for all of its agents at once: whether they may run, and whether a second person reads what they do.")} />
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
        </>
      )}
    </div>
  );
}
