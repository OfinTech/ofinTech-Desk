// Agent Studio: trying an agent. Its owner starts a test of the newest version, on the sample company or on a copy
// of the workspace's own data, and this page shows what the test did. Nothing here decides what a test may do: the
// engine does (desk_engine/studio/trial.py, sandbox.py), and the page says what the engine reported, part by part,
// with what it could not tell.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { get, post } from "../../lib/api";
import { useApp, wsPath } from "../../lib/app";
import { fmtDate, fmtDateTime, fmtMoney, fmtNumber, fmtRelative } from "../../lib/format";
import { lang, tr } from "../../lib/i18n";
import { Markdown } from "../../lib/markdown";
import { ErrorBox, Icon, Loading, Modal, StatusTag, useAction, useLoad } from "../../components/ui";
import {
  TEST_DAYS, TEST_WORKING, callWords, cutWords, leftOutWords, limitWords, orderWords, testDataWords, testReasonWords, testsTookWords,
  type Agent, type BankFigures, type Estimate, type Firmness, type TestAsk, type TestCall, type TestReport, type TestRow,
} from "../../lib/studio";
import { FiguresLine, filled, translated } from "./parts";

type Period = "7" | "30" | "90" | "range";

/** What to try the agent on. Starting is the owner's own act; the page says first what a test does and does not do. */
export function TestStart({ agent, onStarted, onClose }: { agent: Agent; onStarted: (runId: string) => void; onClose: () => void }): ReactNode {
  const { ws } = useApp();
  const [data, setData] = useState<"sample" | "workspace">("sample");
  const [period, setPeriod] = useState<Period>("30");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const { busy, run } = useAction();
  const ranged = data === "workspace" && period === "range";
  const ready = !ranged || (from !== "" && to !== "" && from <= to);

  async function start() {
    const ask: TestAsk = data === "sample" ? { data } : period === "range" ? { data, from, to } : { data, days: Number(period) };
    const started = await run(() => translated(post<{ run_id: string }>(wsPath(ws, `/agents/${agent.id}/tests`), ask)));
    if (started) onStarted(started.run_id);
  }

  return (
    <Modal title={tr("Test “{name}”", { name: agent.name })} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{tr("Cancel")}</button>
      <button className="btn primary" disabled={busy || !ready} onClick={start}>{tr("Start the test")}</button></>}>
      <p>{tr("A test runs version {n}, the newest one saved, once. It sends nothing, creates nothing and changes nothing, and nobody is notified.",
        { n: agent.current_version })}</p>
      <fieldset className="studio-rows">
        <legend>{tr("What to try it on")}</legend>
        <label className="check"><input type="radio" name="test-data" checked={data === "sample"} onChange={() => setData("sample")} />
          <span>{tr("The sample company")}<span className="xs muted pick-why">{tr("An invented company with fourteen months of books. Your own data is not read.")}</span></span></label>
        <label className="check"><input type="radio" name="test-data" checked={data === "workspace"} onChange={() => setData("workspace")} />
          <span>{tr("This workspace's own data")}<span className="xs muted pick-why">{tr("A copy of your datasets that holds nothing dated after the last day. The copy is deleted when the test ends.")}</span></span></label>
        {data === "workspace" && (
          <div className="studio-when">
            <div className="row wrap">
              <select className="select" aria-label={tr("Period")} value={period} onChange={(e) => setPeriod(e.target.value as Period)}>
                {TEST_DAYS.map((n) => <option key={n} value={String(n)}>{tr("The last {n} days", { n })}</option>)}
                <option value="range">{tr("From one day to another")}</option>
              </select>
              {ranged && <>
                <input type="date" className="input" style={{ width: 160 }} aria-label={tr("First day")} value={from} max={to || undefined}
                  onChange={(e) => setFrom(e.target.value)} />
                <input type="date" className="input" style={{ width: 160 }} aria-label={tr("Last day")} value={to} min={from || undefined}
                  onChange={(e) => setTo(e.target.value)} />
              </>}
            </div>
            <p className="xs muted">{tr("The agent is told that the last day is today. Rows dated before the first day stay in the copy, because a balance is made of everything before it.")}</p>
          </div>
        )}
      </fieldset>
    </Modal>
  );
}

/** The tests that are kept, newest first, and the report of the one that is open. */
export function Tests({ agent, open, onOpen, stamp }: { agent: Agent; open: string | null; onOpen: (id: string | null) => void;
  stamp: number }): ReactNode {
  const { ws } = useApp();
  const list = useLoad(() => get<{ tests: TestRow[]; kept: number }>(wsPath(ws, `/agents/${agent.id}/tests`)), [ws.id, agent.id, stamp]);
  const rows = list.data?.tests || [];
  const working = rows.some((t) => TEST_WORKING.includes(t.status));
  useEffect(() => {
    if (!working) return undefined;
    const t = setInterval(list.reload, 2500);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [working, agent.id]);
  return (
    <div className="studio-tests">
      <section className="panel">
        <div className="panel-pad spread"><h2 className="h3" style={{ margin: 0 }}>{tr("Tests")}</h2>
          <span className="xs muted">{tr("A test does nothing for real.")}{list.data && <>{" "}{tr("Kept: the newest {n}.", { n: list.data.kept })}</>}</span></div>
        <ErrorBox error={list.error} />
        {rows.length > 0 && agent.kind !== "team" && <div className="panel-pad" style={{ paddingTop: 0 }}>
          <Estimated agent={agent} stamp={rows.filter((t) => t.status === "done").map((t) => t.id).join()} /></div>}
        {rows.length === 0 ? <p className="panel-pad small muted" style={{ paddingTop: 0 }}>{tr("No tests yet.")}</p> : (
          <ul className="list">
            {rows.map((t) => (
              <li key={t.id}>
                <button className="btn ghost studio-run" aria-pressed={open === t.id} onClick={() => onOpen(t.id)}>
                  <span className="small">{filled(tr("{when}, on {what}"), { when: fmtRelative(t.started_at), what: testDataWords(t.data, tr, fmtDate) })}
                    <span className="muted">{" "}{tr("(version {n})", { n: t.agent_version })}</span></span>
                  <StatusTag status={t.status} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
      {open && <TestPanel agentId={agent.id} runId={open} mayStop={agent.can.stop} onClose={() => onOpen(null)} onSettled={list.reload} />}
    </div>
  );
}

/** An amount too small for two decimals is written with the ones it has, and not as nothing. */
function amount(v: number, currency: string): string {
  return v > 0 && v < 0.005 ? `${fmtNumber(v, 6)} ${currency}` : fmtMoney(v, currency, 2);
}

/** What a month of the newest version would cost, worked out from its tests. It is shown before the agent is
 *  switched on and beside its tests, always as an estimate and with what it rests on. */
export function Estimated({ agent, stamp = "" }: { agent: Agent; stamp?: string }): ReactNode {
  const { ws } = useApp();
  const seen = useLoad(() => get<Estimate>(wsPath(ws, `/agents/${agent.id}/estimate`)), [ws.id, agent.id, agent.current_version, stamp]);
  const e = seen.data;
  if (!e) return seen.error ? <ErrorBox error={seen.error} /> : null;
  const { money, month, tokens } = e;
  const took = e.seconds && testsTookWords(e.seconds, tr);
  const leftOut = e.left_out > 0 && <>{" "}{tr("Tests left out, because they used another model or reported no tokens: {n}.", { n: e.left_out })}</>;
  return (
    <div className="studio-estimate">
      <h4 className="small studio-part">{month ? tr("Estimate for next month") : tr("Estimate for one run")}</h4>
      {!tokens ? <p className="small muted" style={{ margin: 0 }}>{tr("Nothing to work it out from yet: version {n} has no finished test that says how many tokens it used.", { n: e.version })}</p> : <>
        <p className="small" style={{ margin: 0 }}>
          {money && money.month && <><strong>{filled(tr("About {amount}."), { amount: amount(money.month.mean, money.currency) })}</strong>{" "}</>}
          {money && money.month && e.tests > 1 && <>{filled(tr("{least} if every run were like the cheapest test, {most} if every run were like the dearest."),
            { least: amount(money.month.least, money.currency), most: amount(money.month.most, money.currency) })}{" "}</>}
          {month && <>{filled(tr("Runs on its timetable from {from} to {to}: {n}."), { from: fmtDate(month.from), to: fmtDate(month.to), n: fmtNumber(month.runs, 0) })}{" "}</>}
          {money ? filled(tr("One run: about {amount}."), { amount: amount(money.run.mean, money.currency) })
            : filled(tr("No rate is entered for the model {model}, so no price can be given."), { model: e.model || "—" })}{" "}
          {filled(tr("Tokens of one run: about {in} in and {out} out."), { in: fmtNumber(tokens.input_tokens, 0), out: fmtNumber(tokens.output_tokens, 0) })}
          {took && <>{" "}{took}</>}</p>
        <p className="xs muted" style={{ margin: "2px 0 0" }}>
          {tr("An estimate, not a figure from your books.")}{" "}
          {filled(tr("Tests of version {version} it rests on: {n}, with the model {model}."), { version: e.version, n: e.tests, model: e.model || "—" })}{leftOut}
          {money && <>{" "}{filled(tr("Rate for a million tokens, entered from {date}: {in} in, {out} out."), { date: fmtDate(money.rate.effective_from),
            in: fmtMoney(money.rate.input_per_m, money.currency, 2), out: fmtMoney(money.rate.output_per_m, money.currency, 2) })}</>}{" "}
          {tr("A real run may use more: a test only stands in for some abilities, and nobody asks it for changes.")}</p>
      </>}
    </div>
  );
}

function Calls({ items }: { items: TestCall[] }): ReactNode {
  return (
    <ol className="studio-calls">
      {items.map((c, i) => (
        <li key={i}>
          <div className="spread"><span className="small"><bdi>{c.title}</bdi></span><span className="xs muted">{callWords(c, tr)}</span></div>
          {Object.keys(c.arguments).length > 0 && <div className="xs muted" dir="auto">
            {Object.entries(c.arguments).map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`).join(" · ")}</div>}
          {c.error && <div className="xs neg" dir="auto">{c.error}</div>}
        </li>
      ))}
    </ol>
  );
}

function Would({ title, hint, items }: { title: string; hint: string; items: TestCall[] }): ReactNode {
  if (!items.length) return null;
  return (
    <div>
      <h4 className="small studio-part">{title}</h4>
      <p className="xs muted" style={{ margin: "0 0 4px" }}>{hint}</p>
      <ul className="studio-plain">{items.map((c, i) => <li key={i} className="small" dir="auto">{c.what || c.title}</li>)}</ul>
    </div>
  );
}

function Named({ title, items }: { title: string; items: { name: string; title: string; reason?: string }[] }): ReactNode {
  if (!items.length) return null;
  return (
    <p className="small" style={{ margin: 0 }}><span className="muted">{title}</span>{" "}
      {items.map((x, i) => <span key={x.name + i}>{i > 0 ? "; " : ""}<bdi>{x.title}</bdi>{x.reason ? ` (${leftOutWords(x.reason, tr)})` : ""}</span>)}</p>
  );
}

/** One place where a figure rests on a reading the Desk had to assume, with the same figures under the other reading. */
function Firm({ f, currency }: { f: Firmness; currency: string }): ReactNode {
  const row = (label: string, pick: (b: BankFigures) => ReactNode): ReactNode => (
    <tr><td>{label}</td><td className="num">{f.as_read ? pick(f.as_read) : "—"}</td><td className="num">{f.other_reading ? pick(f.other_reading) : "—"}</td></tr>
  );
  return (
    <div className="stack" style={{ gap: 6 }}>
      <p className="small" style={{ margin: 0 }}>{filled(tr("The bank statement of the {month} close writes {n} dates that read both ways, and nothing in the file says which. The Desk read them {as}."),
        { month: f.month, n: f.dates_either_way, as: orderWords(f.read_as, tr) })}</p>
      {!f.measured ? <p className="small muted" style={{ margin: 0 }}>{tr("This statement was read before the Desk kept the other reading of each date, so the difference cannot be worked out. Add the statement again to have it measured.")}</p> : (
        <table className="ledger compact">
          <thead><tr><th>{tr("Bank reconciliation")}</th><th className="num">{filled(tr("Read {as}"), { as: orderWords(f.read_as, tr) })}</th>
            <th className="num">{filled(tr("Read {as}"), { as: orderWords(f.other, tr) })}</th></tr></thead>
          <tbody>
            {row(tr("Statement lines in the month"), (b) => fmtNumber(b.statement_lines, 0))}
            {row(tr("Matched to the ledger"), (b) => fmtNumber(b.matched, 0))}
            {row(tr("On the statement only"), (b) => `${fmtNumber(b.statement_only, 0)} · ${fmtMoney(b.statement_only_total, currency)}`)}
            {row(tr("In the ledger only"), (b) => `${fmtNumber(b.ledger_only, 0)} · ${fmtMoney(b.ledger_only_total, currency)}`)}
            {row(tr("Unexplained difference"), (b) => (b.difference === null ? tr("no closing balance") : fmtMoney(b.difference, currency)))}
          </tbody>
        </table>
      )}
    </div>
  );
}

/** What one test did. It is read again while the test is under way. */
function TestPanel({ agentId, runId, mayStop, onClose, onSettled }: { agentId: string; runId: string; mayStop: boolean;
  onClose: () => void; onSettled: () => void }): ReactNode {
  const { ws } = useApp();
  const path = wsPath(ws, `/agents/${agentId}/tests/${runId}`);
  const r = useLoad(() => get<TestReport>(`${path}?lang=${lang()}`), [agentId, runId]);
  const { busy, run } = useAction();
  const top = useRef<HTMLDivElement>(null);
  const shown = r.data?.id;
  // the report opens under the lists, which may be below what is on screen: it is brought into view once it is there
  useEffect(() => { if (shown) top.current?.scrollIntoView({ block: "nearest" }); }, [shown]);
  useEffect(() => {
    if (r.data && TEST_WORKING.includes(r.data.status)) {
      const t = setTimeout(r.reload, 1500);
      return () => clearTimeout(t);
    }
    if (r.data) onSettled();
    return undefined;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [r.data]);
  if (r.error) return <div className="panel panel-pad"><ErrorBox error={r.error} /></div>;
  if (!r.data) return <div className="panel panel-pad"><Loading /></div>;
  const d = r.data;
  const working = TEST_WORKING.includes(d.status);
  const ended = testReasonWords(d.reason, tr, d.time_given);
  const sets = d.data.datasets || [];
  const own = d.data.kind === "workspace";
  const seconds = d.finished_at ? Math.max(0, d.finished_at - d.started_at) : null;
  const notTried = d.not_read.length + d.unused.length + d.left_out.length + d.not_today.length + d.refused.length;
  return (
    <section className="panel panel-pad stack studio-test" aria-label={tr("Test report")}>
      <div className="spread" ref={top}><h3>{filled(tr("Test of {when}"), { when: fmtDateTime(d.started_at) })}</h3><span className="row"><StatusTag status={d.status} />
        <button className="btn ghost small" onClick={onClose} aria-label={tr("Close test")}><Icon name="x" /></button></span></div>
      {working && <p className="small muted row wrap" style={{ margin: 0 }}><span>{tr("The test is under way. This page reads it again by itself.")}</span>
        {mayStop && <button className="btn small" disabled={busy} onClick={async () => {
          await run(() => translated(post(`${path}/stop`)), tr("Stopped"));
          r.reload();
        }}><Icon name="stop" />{tr("Stop the test")}</button>}</p>}
      {ended ? <div className="notice warn small">{ended}</div> : d.error && <div className="notice error small" dir="auto">{d.error}</div>}

      <div className="studio-test-cols">
      <div className="stack">
      <div>
        <h4 className="small studio-part">{tr("What it was tried on")}</h4>
        <p className="small" style={{ margin: "0 0 6px" }}>
          {own ? filled(tr("A copy of this workspace's datasets with nothing dated after {to}. The agent was told that today is {to} and that the period to look at is {from} to {to}."),
            { from: fmtDate(d.data.from), to: fmtDate(d.data.to) })
            : filled(tr("The sample company “{name}”, which is invented. The agent was told that today is {today}."),
              { name: d.data.company || "", today: fmtDate(d.data.today) })}</p>
        {sets.length > 0 && (
          <div className="studio-wide">
            <table className="ledger compact">
              <thead><tr><th>{tr("Dataset")}</th><th className="num">{tr("Rows it could read")}</th>
                {own && <><th className="num">{tr("In the period")}</th><th className="num">{tr("Left out as later")}</th><th className="num">{tr("Without a date")}</th></>}</tr></thead>
              <tbody>{sets.map((s) => (
                <tr key={s.name}><td><bdi>{s.name}</bdi>{own && s.by && <div className="xs muted">{cutWords(s, tr)}</div>}</td>
                  <td className="num">{fmtNumber(s.kept, 0)}</td>
                  {own && <><td className="num">{s.in_period === null ? "—" : fmtNumber(s.in_period, 0)}</td>
                    <td className="num">{fmtNumber(s.later, 0)}</td><td className="num">{fmtNumber(s.undated, 0)}</td></>}</tr>))}</tbody>
            </table>
          </div>
        )}
        {own && sets.length === 0 && <p className="small muted" style={{ margin: 0 }}>{tr("This workspace has no datasets, so there was nothing to copy.")}</p>}
        {own && (d.data.closes || 0) > 0 && <p className="xs muted" style={{ margin: "6px 0 0" }}>{tr("Month-end closes copied with them: {n}.", { n: d.data.closes || 0 })}</p>}
      </div>

      {d.result !== null && (
        <div>
          <h4 className="small studio-part">{tr("What it produced")}</h4>
          <div className="answer studio-result" dir="auto"><Markdown text={d.result} /></div>
          <FiguresLine found={d.figures || undefined} style={{ margin: "6px 0 0" }} />
        </div>
      )}

      </div>
      <div className="stack">
      {d.calls.length > 0 && (
        <div>
          <h4 className="small studio-part">{tr("What it called, in order")}</h4>
          <Calls items={d.calls} />
        </div>
      )}

      <Would title={tr("What would wait for approval")} hint={tr("In a real run each of these stops and waits for a person. In this test nothing was sent or changed.")} items={d.held} />
      <Would title={tr("What a real run does at once")} hint={tr("These need no approval in a real run. In this test nothing was created in your workspace.")} items={d.at_once} />

      {notTried > 0 && (
        <div className="stack" style={{ gap: 4 }}>
          <h4 className="small studio-part">{tr("What this test did not try")}</h4>
          <Named title={tr("Asked for and not read, because a test reads only its copy:")} items={d.not_read} />
          <Named title={tr("Asked for and refused, because it is not one of the agent's abilities:")} items={d.refused} />
          <Named title={tr("Given to the agent and not used:")} items={d.unused} />
          <Named title={tr("On the agent's list and not given to this test:")} items={d.left_out} />
          <Named title={tr("A real run today could not use these, because a connection or their data is missing:")} items={d.not_today} />
        </div>
      )}

      {d.firmness !== null && d.firmness !== undefined && !working && (
        <div className="stack" style={{ gap: 8 }}>
          <h4 className="small studio-part">{tr("How firm the figures are")}</h4>
          {d.firmness.length === 0
            ? <p className="small muted" style={{ margin: 0 }}>{tr("Nothing the agent read rests on a reading the Desk had to assume.")}</p>
            : d.firmness.map((f, i) => <Firm key={i} f={f} currency={ws.base_currency} />)}
        </div>
      )}

      {!working && (
        <div>
          <h4 className="small studio-part">{tr("What it used")}</h4>
          <p className="small" style={{ margin: 0 }}>
            {filled(tr("Calls to the model {model}: {calls}. Tokens in: {in}. Tokens out: {out}."), { model: d.cost.model || "—", calls: d.cost.model_calls,
              in: fmtNumber(d.cost.tokens.input_tokens, 0), out: fmtNumber(d.cost.tokens.output_tokens, 0) })}
            {seconds !== null && <>{" "}{tr("Time taken: {n} s.", { n: fmtNumber(seconds, 1) })}</>}</p>
          <p className="small muted" style={{ margin: "2px 0 0" }}>{d.cost.money
            ? filled(tr("Cost at the rate entered for this model: {amount}."), { amount: fmtMoney(d.cost.money.amount, d.cost.money.currency, 2) })
            : tr("No rate is entered for this model, so what the test cost is not stated.")}</p>
        </div>
      )}

      <div>
        <h4 className="small studio-part">{tr("What this test cannot tell you")}</h4>
        <ul className="studio-plain">{d.limits.map((code) => <li key={code} className="xs muted">{limitWords(code, tr)}</li>)}</ul>
      </div>
      </div>
      </div>
    </section>
  );
}
