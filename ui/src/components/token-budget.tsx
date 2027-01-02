import { useState, type ReactNode } from "react";
import { del, get, put } from "../lib/api";
import { can, useApp, wsPath } from "../lib/app";
import { fmtDate, fmtMoney, fmtNumber } from "../lib/format";
import { tr } from "../lib/i18n";
import { Confirm, Field, Loading, Modal, useAction, useLoad } from "./ui";

/** What every member may read; the engine gives the amounts to admins only. */
type Progress = { level: "ok" | "warning" | "reached"; percent: number; warn_percent: number; resets_on: string };
type Budget = Progress & { unit: "tokens" | "money"; amount: number; used: number; currency: string | null;
  unpriced?: { calls: number }; other_currencies?: Record<string, number> };

/** Shown where people start things, from the share the admin chose onwards. `when` reads it again as it changes. */
export function TokenBudgetNotice({ when, className }: { when?: unknown; className?: string }): ReactNode {
  const { ws } = useApp();
  const b = useLoad(() => get<{ budget: Progress | null }>(wsPath(ws, "/token-budget")), [ws.id, when]).data?.budget;
  if (!b || b.level === "ok") return null;
  return (
    <div className={className}><div className={b.level === "reached" ? "notice error small" : "notice warn small"} role="status">
      {b.level === "reached"
        ? tr("This month's budget for language models is used up. Nothing new starts until {0}; what is already running finishes.", { 0: fmtDate(b.resets_on) })
        : tr("{0}% of this month's budget for language models is used. At 100% nothing new starts until {1}.", { 0: b.percent, 1: fmtDate(b.resets_on) })}{" "}
      {can(ws, "admin") ? <a href="#/settings/usage">{tr("Change the budget")}</a> : tr("An admin of this workspace can raise it.")}
    </div></div>
  );
}

/** Settings → Usage. `currencies` are those the workspace has entered rates in: only they can have a budget. */
export function TokenBudgetPanel({ currencies }: { currencies: string[] }): ReactNode {
  const { ws } = useApp();
  const budget = useLoad(() => get<{ budget: Budget | null }>(wsPath(ws, "/token-budget")), [ws.id, currencies.join()]);
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const { run } = useAction();
  if (!budget.data) return <Loading />;
  const b = budget.data.budget;
  const said = (v: number) => b?.unit === "money" ? fmtMoney(v, b.currency || undefined) : tr("{0} tokens", { 0: fmtNumber(v, 0) });
  const others = Object.entries(b?.other_currencies || {});
  return (
    <div className="panel panel-pad stack">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
        <h3 style={{ margin: 0 }}>{tr("Monthly budget")}</h3>
        <div className="row" style={{ gap: 6 }}>
          <button className="btn small" onClick={() => setEditing(true)}>{b ? tr("Edit") : tr("Set a budget")}</button>
          {b && <button className="btn small danger" onClick={() => setRemoving(true)}>{tr("Remove")}</button>}
        </div>
      </div>
      <p className="small muted" style={{ margin: 0 }}>{tr("Counts every call from conversations, workflows and agents in a calendar month. Members are warned on the way, and at the limit nothing new starts. What is already running finishes, so the month can end a little above the budget.")}</p>
      {b && <>
        <p style={{ margin: 0 }}><strong>{tr("{0} of {1} used ({2}%)", { 0: said(b.used), 1: said(b.amount), 2: b.percent })}</strong>{" "}
          <span className="small muted">{tr("Warning at {0}%. Starts again on {1}.", { 0: b.warn_percent, 1: fmtDate(b.resets_on) })}</span></p>
        {b.level === "reached" && <div className="notice error small">{tr("The budget is used up. Raise it or remove it to start new conversations, workflows and agents.")}</div>}
        {(b.unpriced?.calls || 0) > 0 && <div className="notice warn small">
          {tr("{0} calls this month have no rate behind them, so they do not count towards this budget.", { 0: fmtNumber(b.unpriced!.calls, 0) })}</div>}
        {others.length > 0 && <div className="notice warn small">
          {tr("Cost in another currency does not count towards this budget: {0}.", { 0: others.map(([c, v]) => fmtMoney(v, c)).join(", ") })}</div>}
      </>}
      {editing && <BudgetForm existing={b} currencies={currencies} onClose={() => setEditing(false)}
        onSaved={() => { setEditing(false); budget.reload(); }} />}
      {removing && <Confirm text={tr("Remove the monthly budget? Nothing will stop new runs any more.")} onClose={() => setRemoving(false)}
        onYes={async () => { await run(() => del(wsPath(ws, "/token-budget")), tr("Budget removed")); budget.reload(); }} />}
    </div>
  );
}

function BudgetForm({ existing, currencies, onClose, onSaved }:
  { existing: Budget | null; currencies: string[]; onClose: () => void; onSaved: () => void }): ReactNode {
  const { ws } = useApp();
  // the value of the unit: "tokens", or the currency of a budget in money
  const [unit, setUnit] = useState(existing?.currency || "tokens");
  const [amount, setAmount] = useState(existing ? String(existing.amount) : "");
  const [warn, setWarn] = useState(String(existing?.warn_percent ?? 80));
  const { busy, run } = useAction();
  const choices = [...new Set([...currencies, ...(existing?.currency ? [existing.currency] : [])])];
  async function save() {
    const money = unit !== "tokens";
    const body = { unit: money ? "money" : "tokens", currency: money ? unit : undefined, amount: Number(amount), warn_percent: Number(warn) };
    if (await run(() => put(wsPath(ws, "/token-budget"), body), tr("Saved"))) onSaved();
  }
  return (
    <Modal title={tr("Monthly budget")} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{tr("Cancel")}</button>
      <button className="btn primary" disabled={busy || !(Number(amount) > 0)} onClick={save}>{tr("Save")}</button></>}>
      <div className="stack">
        <Field label={tr("Count in")} hint={currencies.length ? undefined : tr("Add a token rate to set a budget in money.")}>
          <select className="select" value={unit} onChange={(e) => setUnit(e.target.value)}>
            <option value="tokens">{tr("Tokens")}</option>
            {choices.map((c) => <option key={c} value={c}>{c}</option>)}</select></Field>
        <Field label={tr("Amount a month")}><input className="input" inputMode="decimal" value={amount}
          onChange={(e) => setAmount(e.target.value)} /></Field>
        <Field label={tr("Warn members at (% of the budget)")}><input className="input" type="number" min={1} max={99} value={warn}
          onChange={(e) => setWarn(e.target.value)} /></Field>
      </div>
    </Modal>
  );
}
