// The file format of an OfinTech Desk agent (engine/desk_engine/studio/portable.py), for people who write agent
// files and catalog entries by hand or by tool. It has no dependency and opens no network connection.
//
// What this module checks is the shape of a file: its parts, their names, their types and their lengths. The Desk
// checks more when it reads a file (the words themselves, a timetable's expression, which abilities exist on that
// Desk, and what the person bringing it in may use), so a file this module accepts can still be refused there. A
// file this module refuses is refused by the Desk too.

export const FORMAT = "ofintech-desk-agent";
export const FORMAT_VERSION = 1;
export const SCHEMA_VERSION = 1;
export const SUFFIX = ".agent.json";
export const FILE_CHARS = 200000;

/** What a file holds at its top, and nothing else. */
export const TOP = ["format", "format_version", "config", "about", "translations", "signature"];
/** What a file's configuration may hold, and nothing else. */
export const CARRIED = ["schema_version", "name", "description", "responsibilities", "instructions", "abilities", "knowledge",
  "schedule", "memory"];
/** What a timetable may hold. */
export const TIMETABLE = ["type", "cron", "missed"];
/** What a translation holds, and nothing else. */
export const WORDS = ["name", "description", "responsibilities", "instructions"];
/** The languages of the Desk's interface. */
export const LANGUAGES = ["en", "ar", "es", "fr"];
/** What a catalog sorts its entries by. */
export const CATEGORIES = ["accounting", "accounts_payable", "accounts_receivable", "treasury", "reconciliation",
  "financial_planning", "financial_reporting", "expense_management", "month_end_closing", "industry_specific"];
/** The reasons the Desk gives when it refuses a file, as `error` in its answer. */
export const REFUSALS = ["agent_file_not_one", "agent_file_newer", "agent_file_large", "agent_file_fields", "agent_file_team",
  "agent_file_invalid"];

export const LIMITS = {
  name: 120, description: 600, responsibility: 300, responsibilities: 12, instructions: 3000, abilities: 40, knowledge: 8,
  cron: 100, memoryDays: 3650, publisher: 80,
};

const ABILITY = /^[a-z][a-z0-9_]{1,63}$/;
const SKILL = /^[a-z0-9][a-z0-9-]{1,63}$/;
const ID = /^[a-z0-9][a-z0-9-]{1,63}$/;
const VERSION = /^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$/;

const isObject = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const isWhole = (v) => Number.isInteger(v) && v >= 1;

/**
 * Checks the shape of an agent's file. Returns `{ ok, code, problems }`: `code` is the reason the Desk would give
 * (one of REFUSALS) for the first thing wrong, and `problems` lists each part that is wrong as `{ field, message }`.
 */
export function checkAgentFile(document) {
  const problems = [];
  const refuse = (code, field, message) => ({ ok: false, code, problems: [...problems, ...(field ? [{ field, message }] : [])] });
  if (!isObject(document) || document.format !== FORMAT || !isWhole(document.format_version)) {
    return refuse("agent_file_not_one", "format", `a file names its format (“${FORMAT}”) and its version`);
  }
  if (document.format_version > FORMAT_VERSION) return refuse("agent_file_newer", "format_version", "written by a newer Desk");
  let size;
  try { size = JSON.stringify(document).length; } catch { return refuse("agent_file_not_one", "", ""); }
  if (size > FILE_CHARS) return refuse("agent_file_large", "", `at most ${FILE_CHARS} characters`);
  const unknown = Object.keys(document).filter((k) => !TOP.includes(k));
  if (unknown.length) return refuse("agent_file_fields", unknown[0], "not a part of an agent's file");
  const config = document.config;
  if (!isObject(config)) return refuse("agent_file_not_one", "config", "a file holds a configuration");
  if ("team" in config) return refuse("agent_file_team", "config.team", "a team has no file");
  const extra = [...Object.keys(config).filter((k) => !CARRIED.includes(k)).map((k) => `config.${k}`),
    ...(isObject(config.schedule) ? Object.keys(config.schedule).filter((k) => !TIMETABLE.includes(k)).map((k) => `config.schedule.${k}`) : [])];
  if (extra.length) return refuse("agent_file_fields", extra[0], "not a part of an agent's file");
  if (isWhole(config.schema_version) && config.schema_version > SCHEMA_VERSION) return refuse("agent_file_newer", "config.schema_version", "written by a newer Desk");
  if (config.schema_version !== SCHEMA_VERSION) problems.push({ field: "config.schema_version", message: `a file's configuration says schema_version ${SCHEMA_VERSION}` });

  const about = document.about;
  const base = isObject(about) && LANGUAGES.includes(about.language) ? about.language : "en";
  if (about !== undefined) problems.push(...aboutProblems(about));
  const translations = document.translations ?? {};
  if (!isObject(translations)) problems.push({ field: "translations", message: "translations are an object, by language" });
  else {
    const wrong = [...Object.keys(translations).filter((k) => !LANGUAGES.includes(k) || k === base).map((k) => `translations.${k}`),
      ...Object.entries(translations).flatMap(([k, said]) => (isObject(said) ? Object.keys(said).filter((p) => !WORDS.includes(p)).map((p) => `translations.${k}.${p}`) : []))];
    if (wrong.length) return refuse("agent_file_fields", wrong[0], "not a part of an agent's file");
  }
  problems.push(...wordsProblems(config, "config.", true));
  problems.push(...namesProblems(config));
  if (isObject(translations)) {
    for (const [lang, said] of Object.entries(translations)) {
      if (!isObject(said) || typeof said.name !== "string" || !said.name.trim()) {
        problems.push({ field: `translations.${lang}`, message: "a translation holds the agent's words, with its name" });
      } else problems.push(...wordsProblems(said, `translations.${lang}.`, false));
    }
  }
  return problems.length ? { ok: false, code: "agent_file_invalid", problems } : { ok: true, code: null, problems: [] };
}

function aboutProblems(about) {
  if (!isObject(about)) return [{ field: "about", message: "what a file says of itself is an object" }];
  const out = [];
  for (const key of Object.keys(about)) if (!["id", "version", "category", "publisher", "language"].includes(key)) out.push({ field: `about.${key}`, message: "not a part of `about`" });
  if (typeof about.id !== "string" || !ID.test(about.id)) out.push({ field: "about.id", message: "lower-case letters, digits and hyphens, 2 to 64" });
  if (typeof about.version !== "string" || !VERSION.test(about.version)) out.push({ field: "about.version", message: "three numbers, such as 1.0.0" });
  if (!CATEGORIES.includes(about.category)) out.push({ field: "about.category", message: "one of the ten categories" });
  if (typeof about.publisher !== "string" || !about.publisher.trim() || about.publisher.length > LIMITS.publisher) out.push({ field: "about.publisher", message: `1 to ${LIMITS.publisher} characters` });
  if (about.language !== undefined && !LANGUAGES.includes(about.language)) out.push({ field: "about.language", message: "en, ar, es or fr" });
  return out;
}

function wordsProblems(said, where, required) {
  const out = [];
  const text = (key, max) => {
    const v = said[key];
    if (v === undefined) return;
    if (typeof v !== "string") out.push({ field: where + key, message: "words" });
    else if (v.length > max) out.push({ field: where + key, message: `at most ${max} characters` });
  };
  if (required && (typeof said.name !== "string" || !said.name.trim())) out.push({ field: `${where}name`, message: "an agent has a name" });
  text("name", LIMITS.name);
  text("description", LIMITS.description);
  text("instructions", LIMITS.instructions);
  const duties = said.responsibilities;
  if (duties !== undefined) {
    if (!Array.isArray(duties) || duties.length > LIMITS.responsibilities) out.push({ field: `${where}responsibilities`, message: `a list of at most ${LIMITS.responsibilities}` });
    else duties.forEach((d, i) => { if (typeof d !== "string" || d.length > LIMITS.responsibility) out.push({ field: `${where}responsibilities.${i}`, message: `words, at most ${LIMITS.responsibility} characters` }); });
  }
  return out;
}

function namesProblems(config) {
  const out = [];
  const list = (key, pattern, max) => {
    const v = config[key];
    if (v === undefined) return;
    if (!Array.isArray(v) || v.length > max) out.push({ field: `config.${key}`, message: `a list of at most ${max}` });
    else v.forEach((n, i) => { if (typeof n !== "string" || !pattern.test(n)) out.push({ field: `config.${key}.${i}`, message: "a name as the Desk writes it" }); });
  };
  list("abilities", ABILITY, LIMITS.abilities);
  list("knowledge", SKILL, LIMITS.knowledge);
  const s = config.schedule;
  if (s !== undefined) {
    if (!isObject(s) || !["manual", "schedule"].includes(s.type)) out.push({ field: "config.schedule", message: "{\"type\": \"manual\"} or a timetable" });
    else if (s.type === "schedule") {
      if (typeof s.cron !== "string" || !s.cron.trim() || s.cron.length > LIMITS.cron || s.cron.trim().split(/\s+/).length !== 5) out.push({ field: "config.schedule.cron", message: "five fields of a cron expression" });
      if (s.missed !== undefined && !["run", "skip"].includes(s.missed)) out.push({ field: "config.schedule.missed", message: "run or skip" });
    } else if (Object.keys(s).some((k) => k !== "type")) out.push({ field: "config.schedule", message: "a manual timetable holds its type only" });
  }
  const m = config.memory;
  if (m !== undefined) {
    if (!isObject(m) || Object.keys(m).some((k) => !["use", "max_age_days"].includes(k))) out.push({ field: "config.memory", message: "{\"use\", \"max_age_days\"}" });
    else {
      if (m.use !== undefined && typeof m.use !== "boolean") out.push({ field: "config.memory.use", message: "true or false" });
      if (m.max_age_days !== undefined && m.max_age_days !== null && !(Number.isInteger(m.max_age_days) && m.max_age_days >= 1 && m.max_age_days <= LIMITS.memoryDays)) out.push({ field: "config.memory.max_age_days", message: `a whole number of days, 1 to ${LIMITS.memoryDays}` });
    }
  }
  return out;
}

/** What an agent's file is called: the letters and digits of its name, in any script, and the format's ending. */
export function fileName(name) {
  const kept = [...String(name)].map((ch) => (/[\p{L}\p{N}]/u.test(ch) ? ch : " ")).join("");
  const joined = kept.trim().split(/\s+/).filter(Boolean).join("-").slice(0, 60).replace(/-+$/, "");
  return (joined || "agent") + SUFFIX;
}
