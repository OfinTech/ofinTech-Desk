import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, api } from "../lib/api";
import { LANGUAGES, N, lang, setLang, tr, type Lang } from "../lib/i18n";
import { BRAND } from "../lib/brand";

// ---- icons (1.6px strokes, 24px grid) ------------------------------------------------------------
const paths: Record<string, string> = {
  chat: "M4 5h16v11H8l-4 4z",
  folder: "M3 6h6l2 2h10v11H3z",
  dash: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  data: "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zm0 0v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
  flow: "M6 3v6m0 0a3 3 0 1 0 0 6 3 3 0 0 0 0-6zm0 6h6a6 6 0 0 1 6 6v6M18 15l-3 3m3-3 3 3",
  skill: "M4 4h11l5 5v11H4zM15 4v5h5M8 13h8M8 17h5",
  inbox: "M3 13h5l2 3h4l2-3h5M5 5h14l2 8v6H3v-6z",
  plug: "M9 2v5m6-5v5M6 7h12v4a6 6 0 0 1-12 0zm6 10v5",
  gear: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm7.4-3a7.4 7.4 0 0 0-.1-1.3l2-1.6-2-3.4-2.4 1a7.4 7.4 0 0 0-2.2-1.3L14.4 3h-4l-.3 2.4a7.4 7.4 0 0 0-2.2 1.3l-2.4-1-2 3.4 2 1.6a7.4 7.4 0 0 0 0 2.6l-2 1.6 2 3.4 2.4-1a7.4 7.4 0 0 0 2.2 1.3l.3 2.4h4l.3-2.4a7.4 7.4 0 0 0 2.2-1.3l2.4 1 2-3.4-2-1.6c.1-.4.1-.9.1-1.3z",
  plus: "M12 5v14M5 12h14",
  send: "M4 12 20 4l-6 16-3-7z",
  stop: "M7 7h10v10H7z",
  x: "M6 6l12 12M18 6 6 18",
  team: "M16 20v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm13 9v-1a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8",
  upload: "M12 16V4m0 0-5 5m5-5 5 5M4 20h16",
  download: "M12 4v12m0 0-5-5m5 5 5-5M4 20h16",
  review: "M8 3h9a2 2 0 0 1 2 2v13H6V5a2 2 0 0 1 2-2zM9 21h7M9.5 13.5v-2M12.5 13.5V8M15.5 13.5v-4",
  refresh: "M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7",
  trash: "M4 7h16M10 11v6m4-6v6M6 7l1 13h10l1-13M9 7V4h6v3",
  link: "M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1m-2 6a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1",
  play: "M7 4l13 8-13 8z",
  edit: "M4 20h4L19 9l-4-4L4 16zm10-14 4 4",
  docs: "M7 3h8l4 4v14H7zM15 3v4h4M10 12h6M10 16h6M4 7v14h11",
  sheet: "M4 4h16v16H4zM4 9h16M4 14h16M10 4v16",
  memory: "M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 6 1V4.5A2.5 2.5 0 0 0 9 4zm6 0a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-6 1",
  clip: "M21 11.5 12.4 20a5.5 5.5 0 0 1-7.8-7.8l8.9-8.9a3.7 3.7 0 0 1 5.2 5.2l-8.9 8.9a1.8 1.8 0 0 1-2.6-2.6L15.4 6.6",
  trend: "M3 17l6-6 4 4 8-8M15 7h6v6",
  centre: "M12 3a9 9 0 1 0 9 9h-9zM15 3.2A9 9 0 0 1 20.8 9H15z",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zm5-2 5 5",
  close: "M4 5h16v15H4zM4 9h16M8 3v4M16 3v4M9 14.5l2 2 4-4",
  pulse: "M2 12h4l3-7 4 14 3-7h6",
  ledger: "M5 3h14v18H5zM9 3v18M12 8h4M12 12h4M12 16h4",
  book: "M4 4h7a3 3 0 0 1 3 3v13a2 2 0 0 0-2-2H4zm16 0h-7a3 3 0 0 0-3 3v13a2 2 0 0 1 2-2h8z",
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6zM9 12l2 2 4-4",
};

export function Icon({ name, size = 18 }: { name: string; size?: number }): ReactNode {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.6}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name] || ""} /></svg>
  );
}

/** The Mezgeb "M" mark: three navy strokes and one gold bar, drawn on a 244-unit square (docs/brand/mezgeb-mark.svg). */
export const MARK_STROKES = [
  "13,27 44,52 44,230 13,204",
  "47,12 122,74 197,12 197,52 99,134 99,204 68,230 68,120 97,96 47,54",
  "199,149 230,124 230,204 199,230",
];
export const MARK_ACCENT = "122,144 229,55 229,95 122,183";
/** The same mark as SVG path data, for canvas drawing (lib/reviewDraw.ts). */
const toPath = (pts: string): string => "M" + pts.split(" ").map((xy) => xy.replace(",", " ")).join(" L") + " Z";
export const MONO = MARK_STROKES.map(toPath).join(" ");
export const MONO_ACCENT = toPath(MARK_ACCENT);
export const MARK_TRANSFORM = "translate(67 67) scale(1.55)";
export const MONO_TRANSFORM = MARK_TRANSFORM;
export const WORDMARK = BRAND.wordmark;

/** The Mezgeb mark on a rounded square. */
export function BrandMark(): ReactNode {
  return (
    <svg className="brand-mark" viewBox="0 0 512 512" aria-hidden="true">
      <rect width="512" height="512" rx="112" fill="var(--brand-tile)" />
      <g transform={MARK_TRANSFORM}>
        {MARK_STROKES.map((pts) => <polygon key={pts} fill="var(--brand-tile-ink)" points={pts} />)}
        <polygon fill="var(--brand-accent)" points={MARK_ACCENT} />
      </g>
    </svg>
  );
}

/** The MEZGEB wordmark in the current text colour. */
export function Wordmark({ height = 16 }: { height?: number }): ReactNode {
  return (
    <svg className="wordmark" viewBox="0 0 132 20" height={height} role="img" aria-label={BRAND.wordmark}>
      <text x="0" y="17" fill="currentColor" fontFamily="Inter, system-ui, sans-serif" fontWeight="700" fontSize="20"
        letterSpacing="1.5" textLength="130" lengthAdjust="spacingAndGlyphs">{BRAND.wordmark}</text>
    </svg>
  );
}

// ---- router (hash based: works from file:// in the desktop app and over http) ---------------------
export function useRoute(): string[] {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const on = () => setHash(location.hash);
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const path = hash.replace(/^#\/?/, "").split("?")[0];
  return path ? path.split("/").map(decodeURIComponent) : [];
}

export function query(): URLSearchParams {
  return new URLSearchParams(location.hash.split("?")[1] || "");
}

export function go(path: string): void {
  location.hash = "#/" + path.replace(/^\//, "");
}

// ---- toasts ---------------------------------------------------------------------------------------
type Toast = { id: number; text: string; kind: "info" | "error" };
const ToastCtx = createContext<(text: string, kind?: "info" | "error") => void>(() => undefined);

export function ToastProvider({ children }: { children: ReactNode }): ReactNode {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((text: string, kind: "info" | "error" = "info") => {
    const id = Date.now() + Math.random();
    setItems((xs) => [...xs, { id, text, kind }]);
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), kind === "error" ? 8000 : 4000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => <div key={t.id} className={`toast ${t.kind === "error" ? "error" : ""}`}>{t.text}</div>)}
      </div>
    </ToastCtx.Provider>
  );
}

export function useToast() {
  return useContext(ToastCtx);
}

export function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    if (Array.isArray(e.details) && e.details.length) {
      const extra = (e.details as { field: string; message: string }[]).filter((d) => d && !e.message.includes(d.message));
      return extra.length ? e.message + " " + extra.map((d) => `${d.field}: ${d.message}`).join("; ") : e.message;
    }
    return e.message;
  }
  return e instanceof Error ? e.message : String(e);
}

/** Wraps an async action: busy flag + error toast. */
export function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const run = useCallback(async <T,>(fn: () => Promise<T>, ok?: string): Promise<T | undefined> => {
    setBusy(true);
    try {
      const r = await fn();
      if (ok) toast(ok);
      return r;
    } catch (e) {
      toast(errorText(e), "error");
      return undefined;
    } finally {
      setBusy(false);
    }
  }, [toast]);
  return { busy, run };
}

/** Loads data on mount and when deps change. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[]): { data: T | undefined; error: string | null;
  reload: () => void; loading: boolean } {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    setLoading(true);
    fn().then((d) => { if (alive.current) { setData(d); setError(null); } })
      .catch((e) => { if (alive.current) setError(errorText(e)); })
      .finally(() => { if (alive.current) setLoading(false); });
    return () => { alive.current = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, loading, reload: () => setTick((t) => t + 1) };
}

// ---- small components -----------------------------------------------------------------------------
export function Modal({ title, onClose, children, footer, wide }: { title: string; onClose: () => void; children: ReactNode;
  footer?: ReactNode; wide?: boolean }): ReactNode {
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={`modal ${wide ? "wide" : ""}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head"><h2>{title}</h2>
          <button className="btn ghost small" onClick={onClose} aria-label={tr("Close")}><Icon name="x" /></button></div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }): ReactNode {
  return <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>;
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }): ReactNode {
  return <div className="empty"><h3>{title}</h3>{children && <p>{children}</p>}{action}</div>;
}

export function Loading(): ReactNode {
  return <p className="muted" role="status">{tr("Loading…")}</p>;
}

export function ErrorBox({ error }: { error: string | null }): ReactNode {
  return error ? <div className="notice error" role="alert">{error}</div> : null;
}

/** Citations an answer's passages do not bear out (the engine's citation check). */
export function CitationIssues({ issues }: { issues?: any[] }): ReactNode {
  const cited = (c: any): string => c.cited.map((n: number) => `[${n}]`).join("");
  return (issues || []).map((c, i) => (
    <div key={i} className="figcheck" dir="auto">{
      c.problem === "no_such_passage" ? tr("[{n}] is cited, but no passage has that number.", { n: c.citation })
        : c.found_in ? tr("{figure} is cited to {cited} but is in passage [{found}].", { figure: c.figure, cited: cited(c), found: c.found_in })
          : tr("{figure} is cited to {cited} but is in none of the passages.", { figure: c.figure, cited: cited(c) })
    }</div>));
}

export function PageHead({ title, sub, actions }: { title: string; sub?: ReactNode; actions?: ReactNode }): ReactNode {
  return <div className="page-head"><div><h1>{title}</h1>{sub && <p>{sub}</p>}</div>{actions && <div className="row">{actions}</div>}</div>;
}

/** Status words shown by StatusTag (listed so they are translated). */
export const STATUS_WORDS = [N("done"), N("indexed"), N("processing"), N("connected"), N("approved"), N("ok"),
  N("running"), N("waiting"), N("waiting approval"), N("pending"), N("stopped"), N("failed"), N("error"), N("rejected"),
  N("expired"), N("needs ocr"), N("disconnected"), N("none"), N("ready")];

export function StatusTag({ status }: { status: string }): ReactNode {
  const cls: Record<string, string> = {
    done: "green", indexed: "green", processing: "blue", connected: "green", approved: "green", ok: "green", running: "blue", waiting: "blue",
    waiting_approval: "amber", pending: "amber", stopped: "", failed: "red", error: "red", rejected: "red", expired: "",
  };
  return <span className={`tag ${cls[status] ?? ""}`}>{tr(status.replace(/_/g, " "))}</span>;
}

export function Confirm({ text, onYes, onClose, yes = "Delete" }: { text: string; onYes: () => void; onClose: () => void;
  yes?: string }): ReactNode {
  return (
    <Modal title={tr("Are you sure?")} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{tr("Cancel")}</button>
      <button className="btn danger" onClick={() => { onYes(); onClose(); }}>{tr(yes)}</button></>}>
      <p>{text}</p>
    </Modal>
  );
}

/** Choose the interface language; signed-in people keep the choice on their account. */
export function LanguagePicker({ compact = false }: { compact?: boolean }): ReactNode {
  const current = lang();
  async function pick(l: Lang) {
    try { await api("PATCH", "/api/me", { language: l }); } catch { /* signed out: this browser only */ }
    setLang(l);
  }
  return compact ? (
    <select className="select lang-select" aria-label="Language / اللغة" value={current} onChange={(e) => void pick(e.target.value as Lang)}>
      {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
    </select>
  ) : (
    <div className="seg" role="radiogroup" aria-label="Language / اللغة">
      {LANGUAGES.map((l) => <button key={l.code} lang={l.code} aria-pressed={current === l.code} onClick={() => void pick(l.code)}>{l.name}</button>)}
    </div>
  );
}
