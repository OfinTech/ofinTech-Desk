// Number, money and date formatting with the user's locale and the workspace currency.

import { decimals } from "./currency";
import { locale as uiLocale } from "./i18n";

/** The locale numbers and dates are written in: the interface language's, with Western digits in every language.
 *  In English the browser's own English (en-US, en-GB, …) sets the order of day and month; a browser set to another
 *  language does not turn an English interface's dates and digits into that language. */
export function formatLocale(): string {
  const ui = uiLocale();
  if (!ui.startsWith("en") || typeof navigator === "undefined") return ui;
  const nav = navigator.language || "";
  return /^en(-|$)/i.test(nav) ? nav : ui;
}
const locales = formatLocale;

export function fmtNumber(v: unknown, digits = 2): string {
  if (v === null || v === undefined || v === "") return "—";
  const n = typeof v === "number" ? v : Number(v);
  if (!Number.isFinite(n)) return String(v);
  return new Intl.NumberFormat(locales(), { minimumFractionDigits: 0, maximumFractionDigits: digits }).format(n);
}

export function fmtFixed(v: unknown, digits = 2): string {
  if (v === null || v === undefined || v === "") return "—";
  const n = typeof v === "number" ? v : Number(v);
  if (!Number.isFinite(n)) return String(v);
  return new Intl.NumberFormat(locales(), { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(n);
}

/** An amount with its currency. `digits` is given when it is shown without the currency's sign, or when it is not an
 *  amount of the books: what a model costs has two decimals in every currency. */
export function fmtMoney(v: unknown, currency?: string, digits = decimals(currency)): string {
  if (v === null || v === undefined || v === "") return "—";
  const n = typeof v === "number" ? v : Number(v);
  if (!Number.isFinite(n)) return String(v);
  const opts: Intl.NumberFormatOptions = { minimumFractionDigits: digits, maximumFractionDigits: digits };
  if (currency && /^[A-Z]{3}$/.test(currency)) {
    try {
      return new Intl.NumberFormat(locales(), { ...opts, style: "currency", currency, currencySign: "accounting" }).format(n);
    } catch { /* unknown currency code: fall through */ }
  }
  const s = new Intl.NumberFormat(locales(), opts).format(Math.abs(n));
  return n < 0 ? `(${s})` : s;
}

export function fmtCompact(v: number, currency?: string): string {
  try {
    return new Intl.NumberFormat(locales(), {
      notation: "compact", maximumFractionDigits: 1,
      ...(currency && /^[A-Z]{3}$/.test(currency) ? { style: "currency", currency } : {}),
    }).format(v);
  } catch {
    return fmtNumber(v, 1);
  }
}

export function fmtPercent(v: unknown, digits = 1): string {
  if (v === null || v === undefined || v === "") return "—";
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  return new Intl.NumberFormat(locales(), { style: "percent", minimumFractionDigits: digits, maximumFractionDigits: digits }).format(n);
}

export function fmtDate(v: unknown): string {
  if (!v) return "—";
  const d = typeof v === "number" ? new Date(v * 1000) : new Date(String(v).length === 10 ? `${v}T00:00:00` : String(v));
  if (Number.isNaN(d.getTime())) return String(v);
  return new Intl.DateTimeFormat(locales(), { dateStyle: "medium" }).format(d);
}

/** In the reader's own time zone, or in `timeZone` (a name such as "Asia/Riyadh") where the page says so. */
export function fmtDateTime(ts: number | null | undefined, timeZone?: string): string {
  if (!ts) return "—";
  const opts: Intl.DateTimeFormatOptions = { dateStyle: "medium", timeStyle: "short" };
  const at = new Date(ts * 1000);
  try {
    return new Intl.DateTimeFormat(locales(), { ...opts, timeZone }).format(at);
  } catch {   // a zone this browser does not know: the engine falls back to UTC, and so does this
    return new Intl.DateTimeFormat(locales(), { ...opts, timeZone: "UTC" }).format(at);
  }
}

export function fmtRelative(ts: number | null | undefined): string {
  if (!ts) return "—";
  const diff = ts * 1000 - Date.now();
  const rtf = new Intl.RelativeTimeFormat(locales(), { numeric: "auto" });
  const abs = Math.abs(diff);
  if (abs < 60_000) return rtf.format(Math.round(diff / 1000), "second");
  if (abs < 3_600_000) return rtf.format(Math.round(diff / 60_000), "minute");
  if (abs < 86_400_000) return rtf.format(Math.round(diff / 3_600_000), "hour");
  if (abs < 30 * 86_400_000) return rtf.format(Math.round(diff / 86_400_000), "day");
  return fmtDateTime(ts);
}

/** A cell of a table. The currency sets the decimals and is not written: the amounts of a column share one. */
export function formatCell(v: unknown, format: string | undefined, currency?: string): string {
  if (v === null || v === undefined) return "—";
  switch (format) {
    case "money": return fmtMoney(v, undefined, decimals(currency));
    case "percent": return fmtPercent(v);
    case "number": return fmtNumber(v, decimals(currency));
    case "exact": return fmtNumber(v, 12);   // rounded by the engine already: 0.00375 is not 0
    case "date": return fmtDate(v);
    case "days": return `${fmtNumber(v, 1)} days`;
    case "ratio": return fmtNumber(v, 2);
    default: return typeof v === "number" ? fmtNumber(v) : String(v);
  }
}

/** A figure of a workbook or a report, as the Excel number formats show it: an amount always with all the decimals of
 *  the file's currency and in brackets when negative, another number with a third one only when it has it. */
export function fmtFig(v: any, f?: string, currency?: string): string {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v !== "number") return String(v);
  if (f === "percent") return fmtPercent(v);
  if (f === "integer") return fmtNumber(v, 0);
  const most = decimals(currency);
  const shown = (x: number) => x.toLocaleString("en-US", { minimumFractionDigits: f === "money" ? most : 2, maximumFractionDigits: most });
  return f === "money" && v < 0 ? `(${shown(-v)})` : shown(v);
}

export function isNegative(v: unknown): boolean {
  return typeof v === "number" && v < 0;
}

export const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
  "November", "December"];

export const CURRENCIES = ["USD", "EUR", "GBP", "JPY", "CNY", "INR", "AUD", "CAD", "CHF", "SGD", "HKD", "AED", "SAR", "QAR",
  "KWD", "BHD", "OMR", "EGP", "ZAR", "NGN", "KES", "BRL", "MXN", "ARS", "CLP", "COP", "PEN", "SEK", "NOK", "DKK", "PLN",
  "CZK", "HUF", "TRY", "ILS", "KRW", "IDR", "MYR", "THB", "PHP", "VND", "PKR", "BDT", "NZD"];
