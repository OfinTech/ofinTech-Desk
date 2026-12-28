// One bank line that is several lines on the other side, in the month-end close: what the Desk found, line by line with
// the sum, for a person to accept or take back. What fits in two ways is shown and not proposed.
import { useEffect, useState, type ReactNode } from "react";
import { fmtDate, fmtMoney, fmtRelative } from "../lib/format";
import { tr } from "../lib/i18n";
import { iso } from "../lib/reviewSpec";
import { Field } from "./ui";

const SHOWN = 50;

function heading(g: any, cur: string): string {
  const what = { 0: iso(fmtDate(g.date)), 1: iso(fmtMoney(g.amount, cur)), 2: Math.max(g.statement.length, g.ledger.length) };
  return g.statement.length === 1 ? tr("{0}, {1}: one line on the statement, {2} in the ledger", what)
    : tr("{0}, {1}: one line in the ledger, {2} on the statement", what);
}

function Lines({ g, cur }: { g: any; cur: string }): ReactNode {
  const oneFirst = g.statement.length === 1 ? ["statement", "ledger"] : ["ledger", "statement"];
  const many: any[] = g[oneFirst[1]];
  return (
    <div className="table-wrap" style={{ maxHeight: "none" }}><table className="ledger compact">
      <thead><tr><th>{tr("Where")}</th><th>{tr("Date")}</th><th>{tr("Entry")}</th><th>{tr("Description")}</th><th className="num">{tr("Amount")}</th></tr></thead>
      <tbody>{oneFirst.flatMap((side) => g[side].map((x: any) => (
        <tr key={x.id}><td>{side === "ledger" ? tr("Ledger") : tr("Statement")}</td><td>{fmtDate(x.date)}</td><td><bdi>{x.entry || "—"}</bdi></td>
          <td><bdi>{[x.party, x.description].filter(Boolean).join(" · ") || "—"}</bdi></td><td className="num">{fmtMoney(x.amount, cur)}</td></tr>)))}</tbody>
      <tfoot><tr><td colSpan={4}>{tr("Sum of the {0} lines", { 0: many.length })}</td>
        <td className="num">{fmtMoney(many.reduce((sum, x) => sum + x.amount, 0), cur)}</td></tr></tfoot>
    </table></div>
  );
}

function Group({ item, cur, busy, canEdit, onSet }: { item: any; cur: string; busy: boolean; canEdit: boolean; onSet: (status: string) => void }): ReactNode {
  const accepted = item.status === "accepted";
  return (
    <div className={`close-item ${accepted ? "approved" : "proposed"}`}>
      <div className="spread"><strong>{heading(item.data, cur)}</strong><span className={`tag ${accepted ? "green" : "amber"}`}>{accepted ? tr("accepted") : tr("proposed")}</span></div>
      <Lines g={item.data} cur={cur} />
      {canEdit && <div className="row" style={{ marginTop: 8 }}>{accepted
        ? <button className="btn small ghost" disabled={busy} onClick={() => onSet("proposed")}>{tr("Undo")}</button>
        : <button className="btn small primary" disabled={busy} onClick={() => onSet("accepted")}>{tr("Accept")}</button>}</div>}
      {accepted && <p className="xs muted" style={{ margin: "6px 0 0" }}>{tr("{0} by {1}, {2}", { 0: tr("accepted"), 1: iso(item.decided_by_name || "—"), 2: fmtRelative(item.decided_at) })}</p>}
    </div>
  );
}

function Days({ value, busy, onSave }: { value: number; busy: boolean; onSave: (days: number) => void }): ReactNode {
  const [days, setDays] = useState(String(value));
  useEffect(() => setDays(String(value)), [value]);
  return (
    <form className="row wrap" style={{ alignItems: "end", margin: "8px 0" }} onSubmit={(e) => { e.preventDefault(); onSave(Number(days)); }}>
      <Field label={tr("Days allowed between the line and each of the others")}><input className="input" style={{ width: 110 }} type="number" required min={0} max={31} step={1}
        value={days} onChange={(e) => setDays(e.target.value)} /></Field>
      <button className="btn small" disabled={busy || days === "" || days === String(value)}>{tr("Search again")}</button>
    </form>
  );
}

/** Accepted matches that no longer hold: said as long as the close keeps them, whatever sheet they were on. */
export function LostGroups({ items, cur }: { items: any[]; cur: string }): ReactNode {
  const lost = items.filter((i) => i.kind === "bank_group" && i.status === "resolved");
  if (!lost.length) return null;
  return (
    <div className="notice warn small" style={{ marginBottom: 12 }}>
      {tr("Accepted matches that no longer hold, because one of their lines was changed, removed or matched to another line. The lines that are left are unmatched again:")}
      <ul className="plain">{lost.map((i) => <li key={i.id}>{i.data.sheet && <><bdi>{i.data.sheet}</bdi> · </>}{heading(i.data, cur)}
        <details className="evidence"><summary className="small">{tr("The lines as they were accepted by {0}", { 0: iso(i.decided_by_name || "—") })}</summary><Lines g={i.data} cur={cur} /></details></li>)}</ul>
    </div>
  );
}

export function BankGroups({ items, search, cur, busy, canEdit, onSet, onDays }: { items: any[]; search: any; cur: string; busy: boolean; canEdit: boolean;
  onSet: (item: any, status: string) => void; onDays: (days: number) => void }): ReactNode {
  if (!search) return null;           // a close prepared before the Desk looked for these
  const [proposed, accepted] = ["proposed", "accepted"].map((s) => items.filter((i) => i.kind === "bank_group" && i.status === s));
  const card = (i: any) => <Group key={i.id} item={i} cur={cur} busy={busy} canEdit={canEdit} onSet={(status) => onSet(i, status)} />;
  return (
    <div className="bank-groups" style={{ marginTop: 16 }}>
      <h3 className="small" style={{ margin: 0 }}>{tr("One line for several")}</h3>
      <p className="small muted" style={{ maxWidth: "75ch", margin: "4px 0" }}>{tr("A deposit that the ledger has as several receipts, or a payment that the bank made in several transfers. Lines left over that add up to the cent are proposed here; they count as matched once a person accepts them.")}</p>
      {canEdit && <Days value={search.days} busy={busy} onSave={onDays} />}
      {proposed.length + accepted.length + search.unclear_count === 0 && <p className="small">{tr("No line was found that is several on the other side.")}</p>}
      {proposed.slice(0, SHOWN).map(card)}
      {proposed.length > SHOWN && <p className="small muted">{tr("and {0} more", { 0: proposed.length - SHOWN })}</p>}
      {accepted.length > 0 && (accepted.length <= 3 ? accepted.map(card)
        : <details className="evidence"><summary className="small">{tr("Accepted: {0}", { 0: accepted.length })}</summary>{accepted.map(card)}</details>)}
      {search.unclear_count > 0 && <>
        <p className="small" style={{ margin: "8px 0 4px" }}>{tr("These lines add up in more than one way. Nothing says which is right, so none is proposed:")}</p>
        {search.unclear.map((u: any, k: number) => (
          <details key={k} className="evidence"><summary className="small">{heading(u.combinations[0], cur)} · {tr("{0} combinations found", { 0: u.count })}</summary>
            {u.combinations.map((g: any, n: number) => <div key={n} style={{ margin: "6px 0 12px" }}><Lines g={g} cur={cur} /></div>)}</details>))}
        {search.unclear_count > search.unclear.length && <p className="small muted">{tr("and {0} more", { 0: search.unclear_count - search.unclear.length })}</p>}
      </>}
      {search.unfinished > 0 && <p className="xs muted">{tr("Lines with more possible combinations than the search goes through, so nothing is proposed for them: {0}. Fewer days leave fewer to try.", { 0: search.unfinished })}</p>}
    </div>
  );
}
