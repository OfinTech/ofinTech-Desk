// What an import or a sync of the ledger changed in a month after it was closed: the effect on the month, the entries
// and, behind them, the lines that differ. The close keeps its figures; nothing here changes them.
import { type ReactNode } from "react";
import { fmtDate, fmtDateTime, fmtMoney } from "../lib/format";
import { N, tr } from "../lib/i18n";

const KIND: Record<string, string> = { added: N("added"), removed: N("removed"), changed: N("changed") };

function Effect({ value, cur }: { value: number; cur: string }): ReactNode {
  return <>{value > 0 ? "+" : ""}{fmtMoney(value, cur)}</>;
}

type Month = (m?: string | null) => string;

function OneImport({ x, cur, month }: { x: any; cur: string; month: Month }): ReactNode {
  const when = x.by_name ? tr("Ledger read on {0}, by {1}", { 0: fmtDateTime(x.at), 1: x.by_name }) : tr("Ledger read on {0}", { 0: fmtDateTime(x.at) });
  if (x.status === "left") return <p style={{ margin: "8px 0 0" }}><strong>{when}.</strong> {x.first
    ? tr("The ledger no longer covers this month; it now runs from {0} to {1}.", { 0: month(x.first), 1: month(x.last) })
    : tr("The ledger no longer covers this month.")}</p>;
  if (x.status === "back") return <p style={{ margin: "8px 0 0" }}><strong>{when}.</strong> {tr("The ledger covers this month again. The lines it had before are not kept, so there is nothing to compare these with.")}</p>;
  const lines = x.entries.flatMap((e: any) => e.lines.map((ln: any) => ({ ...ln, entry: e.entry })));
  const cut = x.more > 0 || x.entries.some((e: any) => e.more_lines > 0);
  return (
    <div style={{ marginTop: 10 }}>
      <p style={{ margin: "0 0 6px" }}><strong>{when}.</strong> {tr("Entries added: {0}, removed: {1}, changed: {2}.", { 0: x.added, 1: x.removed, 2: x.changed })}</p>
      <div className="table-wrap" style={{ maxHeight: 360 }}>
        <table className="ledger">
          <thead><tr><th>{tr("Entry")}</th><th>{tr("Change")}</th><th>{tr("Date")}</th><th>{tr("Party")}</th><th>{tr("Description")}</th>
            <th className="num">{tr("Revenue")}</th><th className="num">{tr("Profit")}</th><th className="num">{tr("Cash")}</th></tr></thead>
          <tbody>{x.entries.map((e: any, k: number) => (
            <tr key={k}><td>{e.entry || "—"}</td><td>{tr(KIND[e.change] || e.change)}</td><td>{fmtDate(e.date)}</td><td>{e.party || "—"}</td><td>{e.description || "—"}</td>
              <td className="num"><Effect value={e.revenue} cur={cur} /></td><td className="num"><Effect value={e.profit} cur={cur} /></td>
              <td className="num"><Effect value={e.cash} cur={cur} /></td></tr>))}
            {x.more > 0 && <tr><td colSpan={8} className="muted">{tr("and {0} more", { 0: x.more })}</td></tr>}</tbody>
          <tfoot><tr><td colSpan={5}>{tr("Effect on the month")}</td>
            <td className="num"><Effect value={x.revenue} cur={cur} /></td><td className="num"><Effect value={x.profit} cur={cur} /></td>
            <td className="num"><Effect value={x.cash} cur={cur} /></td></tr></tfoot>
        </table>
      </div>
      <details className="evidence">
        <summary className="small">{tr("Ledger lines that differ")}</summary>
        <div className="table-wrap" style={{ maxHeight: 320 }}>
          <table className="ledger">
            <thead><tr><th>{tr("Entry")}</th><th>{tr("Ledger")}</th><th>{tr("Date")}</th><th>{tr("Account")}</th><th>{tr("Party")}</th><th>{tr("Description")}</th>
              <th className="num">{tr("Debit")}</th><th className="num">{tr("Credit")}</th></tr></thead>
            <tbody>{lines.map((ln: any, k: number) => (
              <tr key={k}><td>{ln.entry || "—"}</td><td>{ln.side === "now" ? tr("now") : tr("before")}</td><td>{fmtDate(ln.date)}</td>
                <td>{ln.account_code ? `${ln.account_code} ` : ""}{ln.account}</td><td>{ln.party || "—"}</td><td>{ln.description || "—"}</td>
                <td className="num">{ln.debit ? fmtMoney(ln.debit, cur) : ""}</td><td className="num">{ln.credit ? fmtMoney(ln.credit, cur) : ""}</td></tr>))}</tbody>
          </table>
        </div>
        {cut && <p className="xs muted">{tr("Only the first lines are listed. The effect on the month counts every line.")}</p>}
      </details>
    </div>
  );
}

export function LedgerChanges({ changes, cur, month }: { changes: any; cur: string; month: Month }): ReactNode {
  if (!changes?.imports?.length) return null;
  return (
    <section className="notice warn small" style={{ marginBottom: 16 }}>
      <h2 className="h3" style={{ margin: "0 0 4px" }}>{tr("The ledger has changed since this month was prepared")}</h2>
      <p style={{ margin: 0 }}>{tr("The figures below are still those of the day it was prepared. Other pages read the ledger as it is now.")}
        {changes.imports[0].status !== "left" && <> {tr("To take the changes in, an administrator reopens the month and it is refreshed from the ledger.")}</>}</p>
      {changes.imports.map((x: any) => <OneImport key={x.id} x={x} cur={cur} month={month} />)}
      {changes.more > 0 && <p className="xs muted" style={{ margin: "8px 0 0" }}>{tr("Earlier imports that changed this month: {0}.", { 0: changes.more })}</p>}
    </section>
  );
}
