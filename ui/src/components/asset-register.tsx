// The fixed assets of a ledger in the month-end close: each class with its method and life, the depreciation charged
// against the register, and the register line by line. What the ledger does not say is asked for here; a difference is
// shown and proposes nothing.
import { Fragment, useState, type ComponentType, type FormEvent, type ReactNode } from "react";
import { decimals } from "../lib/currency";
import { fmtDate, fmtMoney, fmtNumber } from "../lib/format";
import { N, dir, tr } from "../lib/i18n";
import { iso } from "../lib/reviewSpec";
import { Field } from "./ui";

type Save = (body: any) => Promise<any>;
type Shared = { cur: string; busy: boolean; canEdit: boolean; save: Save };

const STATE: Record<string, [string, string]> = {
  agrees: [N("agrees"), "green"], low: [N("too low"), "amber"], high: [N("too high"), "amber"], twice: [N("twice the amount"), "amber"],
  none: [N("not charged"), "amber"], unknown: [N("cannot be checked yet"), ""],
};
const STARTS: Record<string, string> = {
  day: N("The month of purchase by days"), month: N("A full month in the month of purchase"), next: N("From the month after the purchase"),
};

function State({ s }: { s: string }): ReactNode {
  const [word, tone] = STATE[s] || [s, ""];
  return <span className={`tag ${tone}`}>{tr(word)}</span>;
}

function money(v: number | null | undefined, cur: string): string {
  return v == null ? "—" : fmtMoney(v, cur);
}

/** An entry number, a date and names in one line, each kept in one piece whatever the direction of the page. */
function Named({ parts }: { parts: (string | null | undefined)[] }): ReactNode {
  return <div>{parts.filter(Boolean).map((p, i) => <Fragment key={i}>{i > 0 && " · "}<bdi>{p}</bdi></Fragment>)}</div>;
}

/** The register's figure and the ledger's, in the order the heading has them in the reader's language. */
function Pair({ a, b, cur }: { a: number | null; b: number | null; cur: string }): ReactNode {
  return <bdi dir={dir()}><bdi>{money(a, cur)}</bdi> / <bdi>{money(b, cur)}</bdi></bdi>;
}

function Diff({ v, cur }: { v: number | null; cur: string }): ReactNode {
  return <>{v != null && v > 0 ? "+" : ""}{money(v, cur)}</>;
}

function ClassForm({ c, busy, onSave, onClose }: { c: any; busy: boolean; onSave: (setting: any) => void; onClose: () => void }): ReactNode {
  const s = c.setting || {};
  const [method, setMethod] = useState<string>(s.method || "");
  const [life, setLife] = useState<string>(s.life_months ? String(s.life_months) : "");
  const [residual, setResidual] = useState<string>(s.residual_pct != null ? String(s.residual_pct) : "");
  const [starts, setStarts] = useState<string>(s.starts || "");
  function submit(e: FormEvent) {
    e.preventDefault();
    onSave(method === "none" ? { key: c.key, method } : { key: c.key, method, life_months: Number(life), residual_pct: Number(residual), starts });
  }
  return (
    <form className="row wrap" style={{ alignItems: "end" }} onSubmit={submit}>
      <Field label={tr("Method")}><select className="select" required value={method} onChange={(e) => setMethod(e.target.value)}>
        <option value="">{tr("Choose")}</option><option value="straight_line">{tr("Straight line")}</option><option value="none">{tr("Not depreciated")}</option></select></Field>
      {method === "straight_line" && <>
        <Field label={tr("Useful life in months")}><input className="input" style={{ width: 110 }} type="number" required min={1} max={1200} step={1} value={life} onChange={(e) => setLife(e.target.value)} /></Field>
        <Field label={tr("Residual value, % of cost")}><input className="input" style={{ width: 110 }} type="number" required min={0} max={100} step="any" value={residual} onChange={(e) => setResidual(e.target.value)} /></Field>
        <Field label={tr("First month")}><select className="select" required value={starts} onChange={(e) => setStarts(e.target.value)}>
          <option value="">{tr("Choose")}</option>{Object.entries(STARTS).map(([k, v]) => <option key={k} value={k}>{tr(v)}</option>)}</select></Field>
      </>}
      <button className="btn primary" disabled={busy || !method}>{tr("Save")}</button>
      <button type="button" className="btn ghost" onClick={onClose}>{tr("Cancel")}</button>
    </form>
  );
}

function settingText(s: any): string {
  if (!s) return tr("Method and life not set yet");
  if (s.method === "none") return tr("Not depreciated");
  return [tr("Straight line over {0} months", { 0: s.life_months }), tr("residual value {0}%", { 0: fmtNumber(s.residual_pct, s.residual_pct % 1 ? 2 : 0) }), tr(STARTS[s.starts])].join(" · ");
}

function Classes({ a, cur, busy, canEdit, save }: Shared & { a: any }): ReactNode {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <div className="table-wrap" style={{ maxHeight: "none" }}>
      <table className="ledger">
        <thead><tr><th>{tr("Class")}</th><th>{tr("Method and life")}</th><th className="num">{tr("In the register")}</th>
          <th className="num">{tr("Balance in the ledger")}</th><th className="num">{tr("Difference")}</th></tr></thead>
        <tbody>{a.classes.map((c: any) => (
          <tr key={c.key}><td>{c.code ? `${c.code} ` : ""}{c.name}</td>
            <td>{open === c.key ? <ClassForm c={c} busy={busy} onClose={() => setOpen(null)} onSave={(x) => save({ classes: [x] }).then((r) => r && setOpen(null))} /> : <>
              {settingText(c.setting)}
              {c.setting && <span className="xs muted"> · {tr("set by {0}, {1}", { 0: iso(c.setting.by || "—"), 1: iso(fmtDate(c.setting.at)) })}</span>}
              {canEdit && <> <button className="btn small" disabled={busy} onClick={() => setOpen(c.key)}>{c.setting ? tr("Change") : tr("Set")}</button></>}</>}</td>
            <td className="num">{money(c.register, cur)}</td><td className="num">{money(c.ledger, cur)}</td><td className="num"><Diff v={c.difference} cur={cur} /></td></tr>))}</tbody>
      </table>
    </div>
  );
}

function Check({ c, cur, month, Evidence }: { c: any; cur: string; month: (m?: string | null) => string; Evidence: ComponentType<{ rows: any[]; cur: string }> }): ReactNode {
  const now = c.months[c.months.length - 1];
  const earlier = c.months.slice(0, -1);
  const off = earlier.filter((m: any) => m.state !== "agrees" && m.state !== "unknown");
  const missing = [
    c.missing.asset > 0 && tr("Depreciation is charged for an asset that this ledger does not show."),
    c.missing.life > 0 && tr("Classes without a method and life: {0}.", { 0: c.missing.life }),
    c.missing.date > 0 && tr("Assets without a day of purchase: {0}.", { 0: c.missing.date }),
    c.missing.of > 0 && tr("Credits whose asset is not known: {0}.", { 0: c.missing.of }),
  ].filter(Boolean);
  const row = (label: string, worked: number | null, charged: number, diff: number | null, state?: string) => (
    <tr key={label}><td>{label}</td><td className="num">{money(worked, cur)}</td><td className="num">{money(charged, cur)}</td>
      <td className="num"><Diff v={diff} cur={cur} /></td><td>{state && <State s={state} />}</td></tr>);
  return (
    <div className={`close-item ${now?.state === "agrees" ? "reviewed" : ""}`}>
      <strong><bdi>{c.classes.join(", ") || tr("No class")}</bdi></strong>
      <span className="small muted"> · <bdi>{c.accounts.length ? c.accounts.map((x: any) => `${x.code ? `${x.code} ` : ""}${x.name}`).join(", ") : tr("no accumulated depreciation account of its own")}</bdi></span>
      {missing.length > 0 && <p className="small" style={{ margin: "4px 0" }}>{missing.join(" ")}</p>}
      <div className="table-wrap" style={{ maxHeight: "none" }}><table className="ledger compact">
        <thead><tr><th>{tr("Depreciation")}</th><th className="num">{tr("Worked out")}</th><th className="num">{tr("In the ledger")}</th><th className="num">{tr("Difference")}</th><th /></tr></thead>
        <tbody>
          {now ? row(tr("Charged in {0}", { 0: month(now.month) }), now.expected, now.charged, now.difference, now.state) : null}
          {row(tr("Accumulated at the month end"), c.to_date.expected, c.to_date.ledger, c.to_date.difference)}
        </tbody>
      </table></div>
      {earlier.length > 0 && <details className="evidence"><summary className="small">{off.length
        ? tr("Earlier months, {0} with a difference", { 0: off.length }) : tr("Earlier months")}</summary>
        <div className="table-wrap" style={{ maxHeight: "none" }}><table className="ledger compact"><tbody>{[...earlier].reverse().map((m: any) => row(month(m.month), m.expected, m.charged, m.difference, m.state))}</tbody></table></div></details>}
      <Evidence rows={c.evidence} cur={cur} />
    </div>
  );
}

function Bought({ r, busy, canEdit, save }: { r: any; busy: boolean; canEdit: boolean; save: Save }): ReactNode {
  const [day, setDay] = useState<string>("");
  if (!r.opening) return fmtDate(r.bought);
  if (r.bought) return <>{fmtDate(r.bought)}<div className="xs muted">{tr("given by {0}", { 0: iso(r.given?.by || "—") })}</div>
    {canEdit && <button className="btn small ghost" disabled={busy} onClick={() => save({ bought: [{ key: r.key, date: null }] })}>{tr("Undo")}</button>}</>;
  if (!canEdit) return <span className="muted">{tr("not known")}</span>;
  return (
    <form className="row" onSubmit={(e) => { e.preventDefault(); if (day) save({ bought: [{ key: r.key, date: day }] }); }}>
      <input className="input small-input" type="date" required max={r.date} value={day} aria-label={tr("Day of purchase")} onChange={(e) => setDay(e.target.value)} />
      <button className="btn small" disabled={busy || !day}>{tr("Save")}</button>
    </form>
  );
}

function Taken({ x, cur, busy, canEdit, save }: Shared & { x: any }): ReactNode {
  if (x.line) return <>{tr("From {0}", { 0: iso(x.line_entry || tr("before the ledger")) })}{x.given && <>
    <div className="xs muted">{tr("given by {0}", { 0: iso(x.given.by || "—") })}</div>
    {canEdit && <button className="btn small ghost" disabled={busy} onClick={() => save({ taken_from: [{ key: x.key, line: null }] })}>{tr("Undo")}</button>}</>}</>;
  if (!canEdit || !x.fits.length) return <span className="muted">{tr("not known")}</span>;
  return (
    <select className="select small-input" value="" disabled={busy} aria-label={tr("Which asset was it?")} onChange={(e) => e.target.value && save({ taken_from: [{ key: x.key, line: e.target.value }] })}>
      <option value="">{tr("Which asset was it?")}</option>
      {x.fits.map((f: any) => <option key={f.key} value={f.key}>{[f.entry || tr("before the ledger"), fmtDate(f.date), f.description, fmtMoney(f.left, cur)].filter(Boolean).map(iso).join(" · ")}</option>)}
    </select>
  );
}

export function AssetRegister({ a, month, Evidence, ...shared }: Shared & { a: any; month: (m?: string | null) => string; Evidence: ComponentType<{ rows: any[]; cur: string }> }): ReactNode {
  if (!a) return null;
  const { cur, busy, canEdit, save } = shared;
  const scale = 10 ** decimals(cur);
  const elsewhere = Math.round((a.cost_accounts - a.compared) * scale) / scale;
  return (
    <section className="cc-section asset-register">
      <h2 className="h3">{tr("Fixed assets")}</h2>
      <p className="small muted" style={{ maxWidth: "75ch" }}>{tr("A register rebuilt from what was posted to the fixed-asset accounts, and the depreciation charged against it. A person sets the method and life of each class. A difference is shown here and is not proposed as an entry.")}</p>
      {!a.has_opening && <p className="notice small">{tr("No opening balance of fixed assets was found. An asset bought before {0} is not in this register, and its depreciation shows as charged too high.", { 0: iso(fmtDate(a.first_date)) })}</p>}
      {a.classes.length > 0 && <Classes a={a} {...shared} />}
      <h3 className="small" style={{ margin: "16px 0 0" }}>{tr("Depreciation charged against the register")}</h3>
      {a.checks.map((c: any, k: number) => <Check key={k} c={c} cur={cur} month={month} Evidence={Evidence} />)}
      {elsewhere !== 0 && <p className="small">{tr("This month the depreciation cost accounts hold {0} and the accounts compared here {1}. The difference, {2}, is for something this register does not hold.", { 0: iso(fmtMoney(a.cost_accounts, cur)), 1: iso(fmtMoney(a.compared, cur)), 2: iso(fmtMoney(elsewhere, cur)) })}</p>}
      {a.rows.length > 0 && <>
        <h3 className="small" style={{ margin: "16px 0 6px" }}>{tr("Bought")}</h3>
        <div className="table-wrap" style={{ maxHeight: 520 }}>
          <table className="ledger">
            <thead><tr><th>{tr("Entry")}</th><th>{tr("Day of purchase")}</th><th className="num">{tr("Cost")}</th><th className="num">{tr("Still held")}</th>
              <th className="num">{tr("This month")}</th><th className="num">{tr("Accumulated")}</th><th className="num">{tr("Book value")}</th></tr></thead>
            <tbody>{a.rows.map((r: any) => (
              <tr key={r.key}><td><Named parts={[r.entry || tr("before the ledger"), r.class, r.description, r.party]} />
                {r.end && <div className="xs muted">{tr("Depreciated from {0} to {1}", { 0: iso(fmtDate(r.start)), 1: iso(fmtDate(r.end)) })}</div>}
                {r.entry && <Evidence rows={r.evidence} cur={cur} />}</td>
                <td><Bought r={r} busy={busy} canEdit={canEdit} save={save} /></td>
                <td className="num">{money(r.cost, cur)}</td><td className="num">{money(r.left, cur)}</td>
                <td className="num">{money(r.month, cur)}</td><td className="num">{money(r.to_date, cur)}</td><td className="num">{money(r.book, cur)}</td></tr>))}
              {a.more > 0 && <tr><td colSpan={7} className="muted">{tr("and {0} more", { 0: a.more })}</td></tr>}</tbody>
          </table>
        </div>
      </>}
      {a.credits.length > 0 && <>
        <h3 className="small" style={{ margin: "16px 0 6px" }}>{tr("Sold, scrapped or credited")}</h3>
        <div className="table-wrap" style={{ maxHeight: 400 }}>
          <table className="ledger">
            <thead><tr><th>{tr("Entry")}</th><th>{tr("Asset")}</th><th className="num">{tr("Cost")}</th><th className="num">{tr("Received")}</th>
              <th className="num">{tr("Depreciation: register / ledger")}</th><th className="num">{tr("Gain or loss: register / ledger")}</th></tr></thead>
            <tbody>{a.credits.map((x: any) => (
              <tr key={x.key}><td><Named parts={[x.entry || tr("before the ledger"), fmtDate(x.date), x.class, x.description]} />{x.entry && <Evidence rows={x.evidence} cur={cur} />}</td>
                <td><Taken x={x} {...shared} /></td><td className="num">{money(x.amount, cur)}</td><td className="num">{money(x.received, cur)}</td>
                <td className="num"><Pair a={x.to_date} b={x.removed} cur={cur} /></td><td className="num"><Pair a={x.gain_register} b={x.gain} cur={cur} /></td></tr>))}</tbody>
          </table>
        </div>
      </>}
    </section>
  );
}
