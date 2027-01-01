// Agent Studio: what its pages share that is not a page. The shapes the engine returns, the limits it enforces
// (repeated here so a field can say how much room is left; the engine remains the one that refuses), the choices
// behind a timetable, and the plain words for a schedule, an audience and a problem.
//
// Nothing here imports the app, so it is tested without a browser (ui/test/studio.test.mjs). Where a function
// needs the interface's language it is handed the translator, which is why the parameter is called `tr`: the
// translation check finds interface strings by that name.

export type Tr = (text: string, vars?: Record<string, string | number>) => string;

/** Marks a string in a table as translatable; it is translated where it is shown. */
const N = (text: string): string => text;

// ---- what the engine returns ---------------------------------------------------------------------------------
export type Manual = { type: "manual" };
/** `missed`: what happens to a run whose time came while the Desk was off or could not start it. */
export type Missed = "run" | "skip";
export type Timetable = { type: "schedule"; cron: string; timezone?: string | null; missed?: Missed };
export type Schedule = Manual | Timetable;
export type Recipients = "me" | "admins" | "editors" | "everyone";
export type Channel = "in_app" | "email" | "telegram" | "whatsapp";

/** What the engine itself knows of a step that has ended, and so what a condition may be asked of. */
export type Outcome = "done" | "failed" | "exceptions" | "no_exceptions" | "figures_not_traced";
/** One declared comparison of a figure the Desk read from the books with a number a person wrote. */
export type Comparison = "gt" | "gte" | "lt" | "lte";
/** When a step runs: by how another step went, or by one figure a financial data source read. */
export type When = { step: string; is: Outcome } | { step: string; figure: string; op: Comparison; value: number };
/** What a step of a plan is: an agent's work, a reading of the books or an ability used by the Desk's own code, a
 *  person's reading or approval, a communication that waits for approval, or a sentence people are told. */
export type StepKind = "agent" | "data" | "ability" | "review" | "approval" | "message" | "notify";
/** One step of a plan. Beside what every step has, it holds what its kind holds: the agent, the financial data
 *  source, the ability, or who is told (an audience of the workspace, never an address) and in what words. */
export type TeamStep = { id: string; kind: StepKind; agent_id: string | null; source?: string | null; ability?: string | null;
  to?: Recipients | null; text?: string; title: string; needs: string[];
  when: When | null; on_error: "stop" | "continue"; retries: number };
export type TeamLimits = { calls: number; tokens: number; minutes: number };
export type TeamPlan = { steps: TeamStep[]; limits: TeamLimits };

/** A rule a person approved from a policy document of the workspace, with where it is from: the document's name,
 *  the heading and the page it was under, and the words of the policy it rests on (config.PolicyRule). */
export type PolicyRule = { text: string; policy: string; section: string; page: number | null; quote: string };

/** What a run is told from the workspace's memory (config.MemoryUse): not at all, or leaving out what no person has
 *  saved or changed in so many days. It is a switch and a number of days: it names no memory and holds no words. */
export type MemoryUse = { use: boolean; max_age_days: number | null };

export type AgentConfig = {
  schema_version: 1;
  name: string;
  description: string;
  responsibilities: string[];
  instructions: string;
  abilities: string[];
  knowledge: string[];
  schedule: Schedule;
  output: { recipients: Recipients; channels: Channel[] };
  review: { before_delivery: boolean | null };   // null: the engine decides (a result for other people is reviewed)
  policy_rules?: PolicyRule[];                   // rules approved from a policy document; left out when there are none
  memory?: MemoryUse;                            // left out where it says what an agent does without it: told what bears on its task
  team?: TeamPlan;                               // a team: a plan of steps, and no work of its own
};

export type Problem = { field: string; code: string; message: string; name?: string };
export type AgentState = "draft" | "ready" | "active" | "paused" | "archived";
export type RunBrief = { id: string; status: string; started_at: number; finished_at: number | null };
export type Action = "edit" | "activate" | "pause" | "resume" | "archive" | "unarchive" | "delete" | "duplicate" | "export" | "run"
  | "stop" | "test" | "tests" | "history";

export type AgentSummary = {
  id: string; name: string; description: string; state: AgentState; kind: "agent" | "team";
  owner: { id: string; name: string | null };
  current_version: number; active_version: number | null; pending_changes: boolean;
  schedule: Schedule | null; next_run_at: number | null; last_run: RunBrief | null; problems_count: number;
  created_at: number; updated_at: number;
};
export type Agent = AgentSummary & { config: unknown; problems: Problem[]; can: Record<Action, boolean>;
  in_teams?: { id: string; name: string }[];     // the teams whose newest plan names this agent
  review?: Review;                               // of its newest version, where the workspace asks for a second person
  stopped?: StopReason | null };                 // why no agent of the workspace runs now, or null

export type AbilityKind = "calculate" | "read" | "read_outside" | "create" | "write";
/** What a figure of a financial data source is counted in (desk_engine/studio/sources.py UNITS). */
export type Unit = "money" | "count" | "months" | "days" | "percent" | "ratio" | "number";
/** A financial data source a plan can read by the Desk's own code, with the figures a condition may ask about. A
 *  KPI goes by the name the KPIs page gives it (`name`); every other figure has its words here (`figureWords`). */
export type Source = { id: string; title: string; order?: number; figures: { id: string; unit: Unit; name?: string }[] };
export type Ability = {
  id: string; title: string; group: string; group_title: string; description: string; kind: AbilityKind;
  needs_approval: boolean; sends_out: boolean; min_role: string; enabled: boolean;
  state?: string | null;   // why the person asking could not switch an agent on with it now; null when they could
  direct?: boolean;        // a plan may have the Desk call it by itself, as a step with no arguments
  sources?: Source[];      // the financial data sources that stand on it
};

// ---- the engine's limits (desk_engine/studio/config.py; engine/tests keeps the two the same) -------------------
export const LIMITS = {
  name: 120, description: 600, responsibility: 300, responsibilities: 12, instructions: 3000, abilities: 40,
  knowledge: 8, note: 300, policyRules: 12, policyName: 120, policySection: 120, policyQuote: 400, memoryDays: 3650,
} as const;

/** What a team's plan may hold (config.py, teams.py), and what one run of it may use: the least, the most and what
 *  the engine takes when a plan says nothing (config.TeamLimits). engine/tests keeps all of them the same. How many
 *  steps run at once is set by the operator, so it comes with the session (`team_steps_at_once`). */
export const TEAM_LIMITS = { steps: 12, needs: 6, title: 80, retries: 2, depth: 6, agents: 8 } as const;
export const TEAM_RUN_LIMITS = { calls: [1, 400, 120], tokens: [10000, 5000000, 1500000], minutes: [5, 1440, 240] } as const;
export const OUTCOMES: Outcome[] = ["done", "failed", "exceptions", "no_exceptions", "figures_not_traced"];
/** The kinds of step, and which of them produce a result, wait for a person or tell people (config.py). */
export const STEP_KINDS: StepKind[] = ["agent", "data", "ability", "review", "approval", "message", "notify"];
export const RESULT_KINDS: StepKind[] = ["agent", "data", "ability"];
export const CHECKPOINT_KINDS: StepKind[] = ["review", "approval"];
export const TELLING_KINDS: StepKind[] = ["message", "notify"];
export const COMPARISONS: Comparison[] = ["gt", "gte", "lt", "lte"];
export const UNITS: Unit[] = ["money", "count", "months", "days", "percent", "ratio", "number"];
export const MESSAGE_CHARS = 500;

export const CHANNELS: Channel[] = ["in_app", "email", "telegram", "whatsapp"];
export const RECIPIENTS: Recipients[] = ["me", "admins", "editors", "everyone"];

export function emptyConfig(): AgentConfig {
  return {
    schema_version: 1, name: "", description: "", responsibilities: [""], instructions: "", abilities: [], knowledge: [],
    schedule: { type: "manual" }, output: { recipients: "me", channels: ["in_app"] }, review: { before_delivery: null },
  };
}

/** A team that has no step yet. */
export function emptyTeam(): AgentConfig {
  return { ...emptyConfig(), responsibilities: [], team: { steps: [], limits: usualLimits() } };
}

export function usualLimits(): TeamLimits {
  return { calls: TEAM_RUN_LIMITS.calls[2], tokens: TEAM_RUN_LIMITS.tokens[2], minutes: TEAM_RUN_LIMITS.minutes[2] };
}

const text = (v: unknown): string => (typeof v === "string" ? v : "");
const names = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
const within = (v: unknown, [least, most, usual]: readonly [number, number, number]): number =>
  (typeof v === "number" && Number.isFinite(v) ? Math.min(most, Math.max(least, Math.round(v))) : usual);

/** A stored condition, of either kind, or null for anything else. */
export function readWhen(w: any): When | null {
  if (!w || typeof w.step !== "string") return null;
  if (OUTCOMES.includes(w.is)) return { step: w.step, is: w.is };
  if (typeof w.figure === "string" && COMPARISONS.includes(w.op)) {
    // a number still to be typed (a working copy keeps it as nothing) is read as not a number, not as no condition
    return { step: w.step, figure: w.figure, op: w.op, value: typeof w.value === "number" && Number.isFinite(w.value) ? w.value : NaN };
  }
  return null;
}

/** Whether a step holds what its kind must name, so that the engine would take it as a step at all. A plan with a
 *  step that does not cannot be saved, also as a draft; the form says which. */
export function stepFinished(s: TeamStep): boolean {
  if (s.when && "figure" in s.when && !Number.isFinite(s.when.value)) return false;
  switch (s.kind) {
    case "agent": return Boolean(s.agent_id);
    case "data": return Boolean(s.source);
    case "ability": return Boolean(s.ability);
    case "message": return Boolean(s.to);
    case "notify": return Boolean(s.to) && Boolean((s.text || "").trim());
    default: return true;
  }
}

/** A stored plan as the pages can use it, read as carefully as the rest of a stored document; null for an agent. */
export function readPlan(stored: unknown): TeamPlan | null {
  if (!stored || typeof stored !== "object" || !Array.isArray((stored as any).steps)) return null;
  const s = stored as Record<string, any>;
  const steps: TeamStep[] = s.steps.filter((x: unknown) => x && typeof x === "object" && typeof (x as any).id === "string").map((x: any) => {
    const kind: StepKind = STEP_KINDS.includes(x.kind) ? x.kind : "agent";
    return {
      id: x.id, kind, agent_id: kind === "agent" && typeof x.agent_id === "string" ? x.agent_id : null,
      ...(kind === "data" ? { source: typeof x.source === "string" ? x.source : null } : {}),
      ...(kind === "ability" ? { ability: typeof x.ability === "string" ? x.ability : null } : {}),
      ...(TELLING_KINDS.includes(kind) ? { to: RECIPIENTS.includes(x.to) ? x.to : null, text: text(x.text) } : {}),
      title: text(x.title), needs: names(x.needs), when: readWhen(x.when),
      on_error: x.on_error === "continue" ? "continue" : "stop",
      retries: within(x.retries, [0, TEAM_LIMITS.retries, 0]),
    };
  });
  return { steps, limits: { calls: within(s.limits?.calls, TEAM_RUN_LIMITS.calls), tokens: within(s.limits?.tokens, TEAM_RUN_LIMITS.tokens),
    minutes: within(s.limits?.minutes, TEAM_RUN_LIMITS.minutes) } };
}

/** The rules of a stored document that were approved from a policy: each a sentence and where it is from. */
function readPolicyRules(v: unknown): PolicyRule[] {
  if (!Array.isArray(v)) return [];
  return v.filter((x): x is Record<string, any> => Boolean(x) && typeof x === "object" && typeof x.text === "string" && typeof x.policy === "string")
    .map((x) => ({ text: x.text, policy: x.policy, section: text(x.section),
      page: Number.isInteger(x.page) && x.page > 0 ? x.page : null, quote: text(x.quote) }));
}

/** A stored document as the pages can use it. A version this Desk cannot read still has to be shown, and opened
 *  for editing, so every field is taken only if it is what it should be; anything else becomes its empty value. */
export function readConfig(stored: unknown): AgentConfig {
  const base = emptyConfig();
  if (!stored || typeof stored !== "object") return { ...base, responsibilities: [] };
  const s = stored as Record<string, any>;
  const schedule: Schedule = s.schedule && s.schedule.type === "schedule" && typeof s.schedule.cron === "string"
    ? { type: "schedule", cron: s.schedule.cron, timezone: typeof s.schedule.timezone === "string" ? s.schedule.timezone : null,
      missed: s.schedule.missed === "skip" ? "skip" : "run" }
    : { type: "manual" };
  const recipients: Recipients = RECIPIENTS.includes(s.output?.recipients) ? s.output.recipients : "me";
  const channels = CHANNELS.filter((c) => names(s.output?.channels).includes(c));
  const team = readPlan(s.team);
  const rules = readPolicyRules(s.policy_rules);
  const memory = readMemoryUse(s.memory);
  return {
    schema_version: 1, name: text(s.name), description: text(s.description), responsibilities: names(s.responsibilities),
    instructions: text(s.instructions), abilities: names(s.abilities), knowledge: names(s.knowledge), schedule,
    output: { recipients, channels: channels.length ? channels : ["in_app"] },
    review: { before_delivery: typeof s.review?.before_delivery === "boolean" ? s.review.before_delivery : null },
    ...(rules.length && !team ? { policy_rules: rules } : {}),
    ...(memory && !team ? { memory } : {}),
    ...(team ? { team } : {}),
  };
}

/** The setting for memory as it was kept, or nothing where it says what an agent does without one. A number of
 *  days that is not a whole number the engine takes is read as no limit, and the engine says so when it is saved. */
function readMemoryUse(raw: unknown): MemoryUse | null {
  if (!raw || typeof raw !== "object") return null;
  const m = raw as Record<string, unknown>;
  const days = typeof m.max_age_days === "number" && Number.isInteger(m.max_age_days) && m.max_age_days >= 1
    && m.max_age_days <= LIMITS.memoryDays ? m.max_age_days : null;
  const use = m.use !== false;
  return use && days === null ? null : { use, max_age_days: days };
}

/** What an agent's runs are told from memory, said or not: with no setting, whatever bears on the task, however old. */
export function memoryUse(config: AgentConfig): MemoryUse {
  return config.memory ?? { use: true, max_age_days: null };
}

/** The ages the builder offers, in days; a setting made elsewhere with another number is shown beside them. */
export const MEMORY_AGES = [30, 90, 180, 365] as const;

/** What is sent when the person saves: their words with the edges trimmed and the empty rows of the form left out.
 *  The engine cleans and checks them again; this only keeps an untouched row from being sent as a responsibility. */
export function toSave(draft: AgentConfig): AgentConfig {
  const { team, policy_rules, memory, ...rest } = draft;
  // the setting for memory is sent only where it says something: an agent without it is told what bears on its task
  const told = memory && (!memory.use || memory.max_age_days !== null) ? { use: memory.use, max_age_days: memory.max_age_days } : null;
  // a rule whose words were emptied in the form is a rule taken out; an agent with none is sent without the field
  const rules = (policy_rules || []).map((r) => ({ ...r, text: r.text.trim().split(/\s+/).join(" ") })).filter((r) => r.text);
  const out: AgentConfig = {
    ...rest, name: draft.name.trim(), description: draft.description.trim(),
    responsibilities: draft.responsibilities.map((r) => r.trim()).filter(Boolean),
    instructions: draft.instructions.trim(), abilities: [...new Set(draft.abilities)].sort(),
    knowledge: [...new Set(draft.knowledge)].sort(),
    schedule: draft.schedule.type === "schedule"
      ? { type: "schedule", cron: draft.schedule.cron.trim().split(/\s+/).join(" "), timezone: draft.schedule.timezone || null,
        missed: draft.schedule.missed === "skip" ? "skip" : "run" }
      : { type: "manual" },
  };
  if (!team) return { ...out, ...(rules.length ? { policy_rules: rules } : {}), ...(told ? { memory: told } : {}) };
  // a team has a plan and nothing else to do: the engine refuses a team with work of its own
  const ids = new Set(team.steps.map((s) => s.id));
  return {
    ...out, responsibilities: [], instructions: "", abilities: [], knowledge: [],
    team: {
      // each step is sent with what its kind holds and nothing else: the engine refuses a field of another kind
      steps: team.steps.map((s) => ({
        id: s.id, kind: s.kind, agent_id: s.kind === "agent" ? s.agent_id : null,
        ...(s.kind === "data" ? { source: s.source ?? null } : {}),
        ...(s.kind === "ability" ? { ability: s.ability ?? null } : {}),
        ...(TELLING_KINDS.includes(s.kind) ? { to: s.to ?? null } : {}),
        ...(TELLING_KINDS.includes(s.kind) && (s.text || "").trim() ? { text: (s.text || "").trim() } : {}),
        title: s.title.trim().split(/\s+/).join(" "),
        needs: [...new Set(s.needs)].filter((n) => ids.has(n) && n !== s.id),
        when: s.when && ids.has(s.when.step) ? { ...s.when } : null,
        on_error: CHECKPOINT_KINDS.includes(s.kind) ? "stop" : s.on_error,
        retries: CHECKPOINT_KINDS.includes(s.kind) ? 0 : s.retries,
      })),
      limits: { ...team.limits },
    },
  };
}

/** Whether two drafts would be saved as the same thing (so an untouched form is not "unsaved changes"). */
export function sameConfig(a: AgentConfig, b: AgentConfig): boolean {
  return JSON.stringify(toSave(a)) === JSON.stringify(toSave(b));
}

/** Whether a person reads the result before it is delivered, as the engine will decide it. */
export function reviewedFirst(config: AgentConfig): boolean {
  return config.review.before_delivery ?? config.output.recipients !== "me";
}

// ---- a timetable, as choices ----------------------------------------------------------------------------------
// The engine keeps a five-field cron expression (minute hour day month weekday; weekday 0 is Sunday). A person
// chooses from a few ordinary timetables; what they choose is written as cron, and a cron expression that is one of
// those shapes is read back as the choice. Anything else is shown as it is, under "Another timetable".
export type Every = "day" | "mon_fri" | "sun_thu" | "week" | "month" | "custom";
export type Choice = { every: Every; weekday: number; monthDay: number; hour: number; minute: number; cron: string };

export const EVERY: [Every, string][] = [
  ["day", N("Every day")], ["mon_fri", N("Monday to Friday")], ["sun_thu", N("Sunday to Thursday")],
  ["week", N("Once a week")], ["month", N("Once a month")], ["custom", N("Another timetable")],
];
export const MINUTES = [0, 15, 30, 45];
export const MONTH_DAYS = Array.from({ length: 28 }, (_, i) => i + 1);   // every month has these days

export function cronOf(c: Choice): string {
  const at = `${c.minute} ${c.hour}`;
  switch (c.every) {
    case "day": return `${at} * * *`;
    case "mon_fri": return `${at} * * 1-5`;
    case "sun_thu": return `${at} * * 0-4`;
    case "week": return `${at} * * ${c.weekday}`;
    case "month": return `${at} ${c.monthDay} * *`;
    default: return c.cron.trim().split(/\s+/).join(" ");
  }
}

const whole = (s: string, lo: number, hi: number): number | null =>
  (/^\d{1,2}$/.test(s) && Number(s) >= lo && Number(s) <= hi ? Number(s) : null);

export function choiceOf(cron: string): Choice {
  const custom: Choice = { every: "custom", weekday: 1, monthDay: 1, hour: 8, minute: 0, cron: cron.trim().split(/\s+/).join(" ") };
  const f = custom.cron.split(" ");
  if (f.length !== 5) return custom;
  const minute = whole(f[0], 0, 59), hour = whole(f[1], 0, 23);
  if (minute === null || hour === null || f[3] !== "*") return custom;
  const at = { ...custom, hour, minute };
  if (f[2] === "*") {
    if (f[4] === "*") return { ...at, every: "day" };
    if (f[4] === "1-5") return { ...at, every: "mon_fri" };
    if (f[4] === "0-4") return { ...at, every: "sun_thu" };
    const weekday = whole(f[4], 0, 7);
    if (weekday !== null) return { ...at, every: "week", weekday: weekday % 7 };
    return custom;
  }
  // days 29 to 31 are not in every month, so the form does not offer them; a timetable that names one is kept as it is
  const monthDay = whole(f[2], 1, MONTH_DAYS.length);
  if (monthDay !== null && f[4] === "*") return { ...at, every: "month", monthDay };
  return custom;
}

export function clock(hour: number, minute: number): string {
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

/** A moment as the clock of a time zone shows it, so that a timetable and its next run are read on one clock.
 *  A zone the browser does not know falls back to the browser's own clock. */
export function clockIn(ts: number, zone: string, locale: string): string {
  const shape = { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" } as const;
  try {
    return new Intl.DateTimeFormat(locale, { ...shape, timeZone: zone }).format(new Date(ts * 1000));
  } catch {
    return new Intl.DateTimeFormat(locale, shape).format(new Date(ts * 1000));
  }
}

/** The time zone a schedule's times are in: its own, or the workspace's when it names none. */
export function zoneOf(schedule: Schedule | null | undefined, workspaceZone: string): string {
  return (schedule && schedule.type === "schedule" && schedule.timezone) || workspaceZone || "UTC";
}

/** The name of a weekday (0 is Sunday) in the interface's language. 1 January 2023 was a Sunday. */
export function weekdayName(day: number, locale: string): string {
  return new Intl.DateTimeFormat(locale, { weekday: "long", timeZone: "UTC" }).format(new Date(Date.UTC(2023, 0, 1 + (day % 7))));
}

/** When the agent runs, in a sentence. */
export function scheduleWords(schedule: Schedule | null | undefined, tr: Tr, locale: string): string {
  if (!schedule || schedule.type !== "schedule") return tr("When its owner starts it");
  const c = choiceOf(schedule.cron);
  const time = clock(c.hour, c.minute);
  const words = c.every === "day" ? tr("Every day at {time}", { time })
    : c.every === "mon_fri" ? tr("Monday to Friday at {time}", { time })
      : c.every === "sun_thu" ? tr("Sunday to Thursday at {time}", { time })
        : c.every === "week" ? tr("Every {day} at {time}", { day: weekdayName(c.weekday, locale), time })
          : c.every === "month" ? tr("On day {day} of every month at {time}", { day: c.monthDay, time })
            : tr("On a timetable of its own: {cron}", { cron: c.cron });
  return schedule.timezone ? `${words} (${schedule.timezone})` : words;
}

/** What a timetable does with a run it could not start on time, in a sentence. */
export function missedWords(schedule: Schedule | null | undefined, tr: Tr): string {
  return schedule && schedule.type === "schedule" && schedule.missed === "skip"
    ? tr("A run the Desk could not start on time is left out.")
    : tr("A run the Desk could not start on time is started once when the Desk is back.");
}

// ---- a run and its place on the timetable (desk_engine/studio/schedule.py) --------------------------------------
export type RunRow = {
  id: string; status: string; mode: string; agent_version: number | null; trigger: string | null; error: string | null;
  started_at: number; finished_at: number | null; team_run_id?: string | null;
  slot: string | null; attempt: number; tries: number | null; retry_of: string | null; start_after: number | null;
  due: number | null; late: number | null; missed: number | null; reason: string | null;
};

/** A run that is under way, and a try that waits for its time: the two a person can stop. */
export const RUN_WORKING = ["running", "waiting", "waiting_approval"];
export const RUN_WAITING = "scheduled";
export const RUN_PASSED_OVER = "skipped";

/** Every reason the engine gives for passing a time over or ending a run (schedule.REASONS; engine/tests keeps the
 *  two the same). */
export const RUN_REASONS = ["busy", "owner_cannot_act", "missed", "superseded", "not_active", "deleted", "deadline",
  "cancelled", "undecided", "cannot_start", "missing_data", "budget_reached", "agent_changed", "recipients_changed", "data_changed",
  "content_changed", "unverifiable", "team_ended", "team_step_failed", "team_limit_calls", "team_limit_budget",
  "team_limit_time", "team_path", "workspace_stopped", "server_stopped"] as const;

/** A length of time that was set, said exactly: in the largest unit it holds two or more whole ones of. */
export function lengthWords(seconds: number, tr: Tr): string {
  const whole = (unit: number) => seconds >= 2 * unit && seconds % unit === 0;
  if (whole(86400)) return tr("{n} days", { n: seconds / 86400 });
  if (whole(3600)) return tr("{n} hours", { n: seconds / 3600 });
  if (whole(60)) return tr("{n} minutes", { n: seconds / 60 });
  return tr("{n} seconds", { n: seconds });
}

/** Why the Studio passed a time over or ended a run, said to a person; null for a reason this page has no words
 *  for, where the engine's own sentence is shown. `given` is how many seconds the run had: an operator sets it, so
 *  the engine says it with the run, and where it is not known no length is said. */
export function runReasonWords(reason: string | null | undefined, tr: Tr, given?: number | null): string | null {
  switch (reason) {
    case "busy": return tr("Its last run was still under way when this one was due, so it did not start.");
    case "owner_cannot_act": return tr("Its owner can no longer act in this workspace, so it did not go on.");
    case "missed": return tr("The Desk could not start it on time, and its timetable says to leave such a run out.");
    case "superseded": return tr("A newer run started before this try's time came, so it was not made.");
    case "not_active": return tr("The agent was paused, put in the archive or switched off, so it did not go on.");
    case "deleted": return tr("The agent was deleted, so it did not go on.");
    case "deadline": return given ? tr("It had not finished {time} after it started, so it was ended.", { time: lengthWords(given, tr) })
      : tr("It had not finished in the time it was given, so it was ended.");
    case "cancelled": return tr("A person stopped it.");
    case "undecided": return tr("Nobody decided on it in time, so it was ended.");
    case "cannot_start": return tr("It could not start. Its owner and the workspace's admins can read why.");
    case "missing_data": return tr("Something it reads or connects to was missing when its time came, so it did not run. What is missing now is listed on the agent's page.");
    case "budget_reached": return tr("The workspace had used its budget for language models for the month, so it did not run.");
    case "agent_changed": return tr("The agent was changed while this waited for approval, so the approval no longer stood. Nothing was sent.");
    case "recipients_changed": return tr("The people it would have reached changed while it waited for approval, so the approval no longer stood. Nothing was sent.");
    case "data_changed": return tr("The workspace's data changed while it waited for approval, so what it prepared might no longer be right. Nothing was sent.");
    case "content_changed": return tr("What it would have done was no longer what the approval was asked for. Nothing was sent.");
    case "unverifiable": return tr("What its approval was asked for could no longer be checked, so it was closed. Nothing was sent.");
    case "team_ended": return tr("The team's run this step was part of ended, so it stopped.");
    case "team_step_failed": return tr("A step of the plan did not finish, so the run ended there. Nothing was delivered.");
    case "team_limit_calls": return tr("It reached the number of calls its plan allows, so it was stopped.");
    case "team_limit_budget": return tr("It reached the tokens its plan allows, so it was stopped.");
    case "team_limit_time": return tr("It reached the time its plan allows, so it was stopped.");
    case "team_path": return tr("An agent of the plan was gone or no longer its owner's own, so the run stopped before that step. Nothing was handed on.");
    case "workspace_stopped": return tr("An admin stopped every agent of this workspace, so it did not go on.");
    case "server_stopped": return tr("The operator of this server stopped every agent, so it did not go on.");
    default: return null;
  }
}

/** The same for a test, which has a time of its own. */
export function testReasonWords(reason: string | null | undefined, tr: Tr, given?: number | null): string | null {
  if (reason !== "deadline") return runReasonWords(reason, tr);
  return given ? tr("The test had not finished {time} after it started, so it was ended.", { time: lengthWords(given, tr) })
    : tr("The test had not finished in the time it was given, so it was ended.");
}

/** The time of the timetable a run was for, as its own clock showed it. The engine keeps it as that clock's
 *  time with the zone (2026-10-25T01:30[Europe/London]), so it is shown as written and never moved to the reader's
 *  own clock. Null when it is not a slot this page can read. */
export function slotParts(slot: string | null | undefined): { year: number; month: number; day: number; hour: number;
  minute: number; zone: string } | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})\[([^\]]+)\]$/.exec(slot || "");
  if (!m) return null;
  return { year: Number(m[1]), month: Number(m[2]), day: Number(m[3]), hour: Number(m[4]), minute: Number(m[5]), zone: m[6] };
}

export function slotWords(slot: string | null | undefined, locale: string): string | null {
  const p = slotParts(slot);
  if (!p) return null;
  const shape = { weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
    hourCycle: "h23", timeZone: "UTC" } as const;
  const shown = new Intl.DateTimeFormat(locale, shape).format(new Date(Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute)));
  return `${shown} (${p.zone})`;
}

/** A moment on the clock a run's slot is written on, with that clock's zone beside it: when a run on a timetable
 *  really started, said on the timetable's own clock and not the reader's, so the two times of one run are read
 *  on one clock. Null for a run that has no slot. */
export function onSlotClock(ts: number, slot: string | null | undefined, locale: string): string | null {
  const p = slotParts(slot);
  return p ? `${clockIn(ts, p.zone, locale)} (${p.zone})` : null;
}

// ---- words ----------------------------------------------------------------------------------------------------
export const KIND_WORDS: Record<AbilityKind, string> = {
  calculate: N("Calculates"), read: N("Reads"), read_outside: N("Reads from outside the Desk"), create: N("Creates"),
  write: N("Changes or sends"),
};
/** The order the kinds are listed in: what only reads first, what changes something last. */
export const KINDS: AbilityKind[] = ["read", "calculate", "read_outside", "create", "write"];

export const STATE_WORDS: Record<AgentState, string> = {
  draft: N("draft"), ready: N("ready"), active: N("active"), paused: N("paused"), archived: N("in the archive"),
};

/** Who is told the result. `mine` is whether the reader is the agent's owner ("me" is theirs to say). */
export function recipientsWords(r: Recipients, mine: boolean, tr: Tr): string {
  return r === "me" ? (mine ? tr("Only me") : tr("Only its owner")) : r === "admins" ? tr("Admins and owners")
    : r === "editors" ? tr("Editors and above") : tr("Everyone in the workspace");
}

export function channelWord(c: Channel, tr: Tr): string {
  return c === "in_app" ? tr("In the app") : c === "email" ? tr("E-mail") : c === "telegram" ? tr("Telegram") : tr("WhatsApp");
}

/** A few names as one phrase in the reader's language ("the app, e-mail and Telegram"). */
export function listed(items: string[], locale: string): string {
  try {
    return new Intl.ListFormat(locale, { style: "long", type: "conjunction" }).format(items);
  } catch {
    return items.join(", ");
  }
}

/** Why an ability cannot be used now, said to the person choosing it. */
export function reasonWords(state: string, tr: Tr): string {
  return state === "role_too_low" ? tr("Needs a higher role than yours")
    : state === "ability_off" ? tr("Switched off for agents by an admin")
      : state === "sealed" ? tr("Sends data outside, and this workspace keeps its data inside the organization")
        : state === "not_available" ? tr("Nothing to work with yet: a connection or its data is missing")
          : tr("Not an ability of this Desk any more");
}

/** Every code the engine's check can give (desk_engine/studio/service.py), and the two only the form gives. */
export const PROBLEM_CODES = ["unreadable", "owner_cannot_act", "no_work", "no_abilities", "unknown_ability", "role_too_low",
  "ability_off", "sealed", "not_available", "skill_off", "no_name", "placeholder",
  // a team's plan (desk_engine/studio/teams.py PLAN_CODES and LIVE_CODES), and the one only the form gives
  "team_unknown_step", "team_cycle", "team_too_deep", "team_too_many_agents", "team_reading_needs_nothing",
  "team_condition_not_before", "team_unreachable", "team_no_work", "team_missing_input", "team_unknown_source",
  "team_incompatible", "team_missing_approval", "team_missing_error_handling", "team_agent_missing", "team_agent_is_a_team",
  "team_agent_not_active", "team_agent_not_yours", "team_ability_not_direct", "team_step_no_agent", "team_step_unfinished"] as const;

/** One thing that stands between an agent and being switched on, in the reader's language. `title` is the name
 *  the catalog gives the ability the problem is about. A code this page does not know keeps the engine's words. */
export function problemWords(p: Problem, title: string | undefined, tr: Tr): string {
  const name = title || p.name || "";
  switch (p.code) {
    case "unreadable": return tr("This version cannot be read by this Desk. Save the agent again.");
    case "owner_cannot_act": return tr("The agent's owner can no longer act in this workspace.");
    case "no_name": return tr("Give the agent a name.");
    case "no_work": return tr("Say what the agent is responsible for.");
    case "no_abilities": return tr("Choose at least one thing the agent may read or do.");
    case "placeholder": return tr("Remove “{{” from the agent's words: they are taken exactly as written.");
    case "unknown_ability": return tr("“{name}” is not an ability of this Desk any more. Remove it.", { name });
    case "role_too_low": return tr("“{name}” needs a role the agent's owner does not hold.", { name });
    case "ability_off": return tr("An admin has switched “{name}” off for the agents of this workspace.", { name });
    case "sealed": return tr("“{name}” sends data outside, and this workspace keeps its data inside the organization.", { name });
    case "not_available": return tr("“{name}” has nothing to work with here yet: a connection or the data it reads is missing.", { name });
    case "skill_off": return tr("The skill “{name}” is not switched on in this workspace.", { name });
    // a team's plan: `name` is the step the problem is about, by the name the plan shows it under
    case "team_no_work": return tr("Add at least one step that does work: an agent, a financial data source or an ability.");
    case "team_step_no_agent": return tr("Choose the agent that does “{name}”.", { name });
    case "team_step_unfinished": return tr("“{name}” is not finished: something it needs is still empty.", { name });
    case "team_missing_input": return tr("“{name}” has nothing to read or send: have it wait for a step that produces a result.", { name });
    case "team_unknown_source": return tr("“{name}” reads financial data this Desk does not have.", { name });
    case "team_incompatible": return tr("The condition of “{name}” asks about a figure that the step it is about does not read.", { name });
    case "team_missing_approval": return tr("“{name}” makes or changes something in the workspace. Put a reading or an approval by a person before it that every run comes to, or have “{name}” run only if that reading or approval finished.", { name });
    case "team_missing_error_handling": return tr("“{name}” waits for a step that the plan goes on without when it does not finish. Give “{name}” a condition about that step, or have the plan stop there.", { name });
    case "team_ability_not_direct": return tr("“{name}” uses an ability that cannot be a step by itself: it needs a person's approval of exactly what it sends or changes, or it has to be told what to work on. Give it to an agent of the plan instead.", { name });
    case "team_unknown_step": return tr("“{name}” waits for a step that is not in this plan.", { name });
    case "team_cycle": return tr("The steps of this plan wait for each other in a circle, so none of them could start.");
    case "team_too_deep": return tr("The longest chain of steps that wait for each other is longer than {n}.", { n: TEAM_LIMITS.depth });
    case "team_too_many_agents": return tr("A plan holds {n} different agents at most.", { n: TEAM_LIMITS.agents });
    case "team_reading_needs_nothing": return tr("“{name}” is a reading by a person, and nothing comes before it to read.", { name });
    case "team_condition_not_before": return tr("The condition of “{name}” is about a step that does not end before it.", { name });
    case "team_unreachable": return tr("“{name}” can never run: two conditions on the way to it cannot both hold.", { name });
    case "team_agent_missing": return tr("The agent that does “{name}” is no longer in this workspace.", { name });
    case "team_agent_is_a_team": return tr("“{name}” names a team. A step is done by one agent.", { name });
    case "team_agent_not_active": return tr("The agent that does “{name}” is not switched on. A team puts to work the version of an agent that is switched on.", { name });
    case "team_agent_not_yours": return tr("The agent that does “{name}” belongs to somebody else. A team is made of its owner's own agents: make a copy of it, and the copy works as you.", { name });
    default: return p.message;
  }
}

/** What the form can already see is missing, before anything is sent. The engine's check, made when the agent is
 *  saved and again when it is switched on, is the one that counts; this only saves the person a round trip. */
export function draftProblems(draft: AgentConfig, abilities: Ability[]): Problem[] {
  const out: Problem[] = [];
  const add = (field: string, code: string, name?: string) => out.push({ field, code, message: "", ...(name ? { name } : {}) });
  const c = toSave(draft);
  if (!c.name) add("name", "no_name");
  if ([c.name, c.description, c.instructions, ...c.responsibilities, ...(c.policy_rules || []).map((r) => r.text)].some((w) => w.includes("{{"))) add("words", "placeholder");
  if (!c.responsibilities.length && !c.instructions) add("responsibilities", "no_work");
  if (!c.abilities.length) add("abilities", "no_abilities");
  const known = new Map(abilities.map((a) => [a.id, a]));
  for (const id of c.abilities) {
    const a = known.get(id);
    if (!a) { if (abilities.length) add("abilities", "unknown_ability", id); } else if (a.state) add("abilities", a.state, id);
  }
  return out;
}

/** The abilities an agent names, as the catalog describes them and in the catalog's order; a name the catalog
 *  does not have is kept, so the page can say that it is gone. */
export function chosen(ids: string[], abilities: Ability[]): { found: Ability[]; gone: string[] } {
  const want = new Set(ids);
  const found = abilities.filter((a) => want.has(a.id));
  const have = new Set(found.map((a) => a.id));
  return { found, gone: ids.filter((id) => !have.has(id)) };
}

/** Abilities by group, in the catalog's order, keeping only those that pass `keep`. */
export function grouped(abilities: Ability[], keep: (a: Ability) => boolean = () => true): { group: string; title: string; items: Ability[] }[] {
  const out: { group: string; title: string; items: Ability[] }[] = [];
  for (const a of abilities) {
    if (!keep(a)) continue;
    const last = out[out.length - 1];
    if (last && last.group === a.group) last.items.push(a);
    else out.push({ group: a.group, title: a.group_title, items: [a] });
  }
  return out;
}

/** Whether an ability matches what the person typed: every word they typed is in its title or its group's. */
export function matches(a: Ability, typed: string): boolean {
  const hay = `${a.title} ${a.group_title}`.toLocaleLowerCase();
  return typed.toLocaleLowerCase().split(/\s+/).filter(Boolean).every((w) => hay.includes(w));
}

/** The engine's refusals a person can meet in the Studio, by code, in the reader's language. */
export function refusalWords(code: string, tr: Tr): string | null {
  switch (code) {
    case "not_agent_owner": return tr("Only the agent's owner can do this. An admin can pause it, archive it or delete it.");
    case "agent_incomplete": return tr("The agent is not finished yet. See what is left under “To finish”.");
    case "agent_archived": return tr("This agent is in the archive. Take it out of the archive first.");
    case "agent_not_active": return tr("Switch the agent on first.");
    case "agent_not_paused": return tr("Only a paused agent can be resumed.");
    case "agent_not_archived": return tr("This agent is not in the archive.");
    case "agent_changed": return tr("The agent was changed while you were working. Open it again and try once more.");
    case "agent_unknown_names": return tr("The agent names an ability or a skill that does not exist here any more. Remove it and save again.");
    case "agent_unreadable": return tr("This version cannot be read by this Desk. Save the agent again.");
    case "agent_performance_days": return tr("Choose the last 7, 30 or 90 days.");
    case "agent_not_compilable": return tr("This agent cannot be turned into steps the Desk can run. Shorten its words and save again.");
    case "agent_running": return tr("This agent is already running. Wait for that run to end, or stop it.");
    case "agent_missing_data": return tr("This agent cannot run now: something it reads or connects to is missing. What is missing is listed on this page.");
    case "budget_reached": return tr("This month's budget for language models is used up, so nothing new starts. An admin of this workspace can raise it.");
    case "run_ended": return tr("It has already ended.");
    case "run_busy": return tr("It is in the middle of a step that cannot be interrupted. Try again in a moment.");
    case "test_running": return tr("A test of this agent is still under way. Wait for it to end.");
    case "tests_busy": return tr("Too many tests are under way on this Desk. Try again in a moment.");
    case "test_period": return tr("Choose the last 7, 30 or 90 days, or a first and a last day that is not after today.");
    case "test_too_large": return tr("This workspace's datasets hold more rows than a test can copy. Try the agent on the sample company.");
    case "no_sample": return tr("This build of the Desk does not carry the sample company.");
    case "approval_not_yours": return tr("An agent's approval is decided by the agent's owner or by an admin of the workspace.");
    case "approval_rounds": return tr("Changes were asked for three times in this run already. Approve it, reject it, or run the agent again.");
    case "approval_decided": return tr("This was decided or closed already.");
    case "approval_expired": return tr("Its time ran out before anybody decided, so it was closed and its run was ended.");
    case "approval_no_changes": return tr("Changes cannot be asked of a team's report: it is the work of several agents. Approve it or reject it; to have one agent do its part differently, change that agent.");
    case "team_not_ready": return tr("This team cannot run now. What stands in its way is listed on this page.");
    case "team_in_team": return tr("A team is not a step of a team.");
    case "team_ability_not_direct": return tr("This ability cannot be a step by itself. Give it to an agent of the plan instead.");
    case "team_not_approved": return tr("Nobody had read or approved what this step needs a person for in this run, so it did not start.");
    case "test_team": return tr("A team has no test of its own. Test each of its agents.");
    case "policy_not_ready": return tr("This document has not been read yet, or could not be read. Open it under Documents.");
    case "policy_no_text": return tr("No text was found in this document.");
    case "policy_name_refused": return tr("The document's name cannot be used in an agent's words as it is: it is too long, or it holds a placeholder or something that looks like a secret. Remove it under Documents and add it again under another name.");
    case "agent_file_not_one": return tr("This is not an agent's file.");
    case "agent_file_newer": return tr("This file was written by a newer Desk, in a form this one does not read. Update this Desk, or ask for the file again from a Desk of this version.");
    case "agent_file_large": return tr("This file is larger than an agent's file can be.");
    case "agent_file_fields": return tr("This file holds something an agent's file never holds, so none of it was read.");
    case "agent_file_team": return tr("A team has no file: its plan names agents of its own workspace. Take out each of its agents instead.");
    case "agent_file_invalid": return tr("Some of this file cannot be kept as an agent, so none of it was read: a word too long, a placeholder, something that looks like a secret, or a name that is not one.");
    case "agents_stopped": return tr("Agents are stopped, so this was not done. Nothing runs until the stop is lifted.");
    case "agent_run_days": return tr("Runs are kept for ever, or for a whole number of days from {min} to {max}.", { min: RUN_DAYS_MIN, max: RUN_DAYS_MAX });
    case "agent_governance_needs_two": return tr("A second person needs two admins in this workspace. Make another member an admin first.");
    case "agent_version_not_reviewed": return tr("This version has not been reviewed. An admin who is not the agent's owner reads it first.");
    case "agent_review_own": return tr("A version is reviewed by an admin who is not the agent's owner.");
    case "approval_needs_another": return tr("This workspace asks for a second person: an admin who is not the agent's owner approves this. You can still reject it.");
    case "saved_name_refused": return tr("Its name cannot be used in an agent's words as it is: it is too long, or it holds a placeholder, something that looks like a secret or a character nobody can see. Rename it and try again.");
    default:
      // an approval that no longer stands is refused with the reason its run ended for
      return code.startsWith("approval_") ? runReasonWords(code.slice("approval_".length), tr) : null;
  }
}

// ---- a draft proposed from a sentence, opened from a template, or made from something saved --------------------
// (desk_engine/studio/propose.py, templates.py, saved.py)
export type Question = { code: string; step: number; names?: string[]; count?: number };
export type Proposal = { signature?: string; config: unknown; questions: Question[]; ignored: string[]; source: "model" | "rules" | "template" | "saved" | "file";
  why_rules: string | null; template?: string; from?: { kind: SavedKind; id: string; name: string };
  // a draft from a file: what the file says of itself, as its own word, and the language its words were taken in
  about?: { id: string; version: string; category: string; publisher: string; language: string } | null; language?: string;
  // a draft opened from the catalog: which entry, and where that entry is from
  catalog?: { id: string; source: CatalogSource; publisher: string; version: string } };

/** The kinds of thing a member saved that a draft can be made from (saved.py), in the order they are offered. */
export const SAVED_KINDS = ["dashboard", "workflow", "cost_centre", "forecast", "kpis", "close"] as const;
export type SavedKind = (typeof SAVED_KINDS)[number];
/** One of them. Its name is the words of whoever saved it; `count` is a dashboard's widgets, or the KPIs with a target. */
export type SavedThing = { kind: SavedKind; id: string; name: string; count: number | null; updated_at: number | null };

/** A kind of saved thing, as the heading its things are offered under. */
export function savedKindWords(kind: SavedKind, tr: Tr): string {
  switch (kind) {
    case "dashboard": return tr("Dashboards");
    case "workflow": return tr("Workflows that ask the assistant one question on a timetable");
    case "cost_centre": return tr("Cost centres");
    case "forecast": return tr("Forecasts");
    case "kpis": return tr("KPIs");
    default: return tr("Month-end close");
  }
}

/** One saved thing, said in full: what a draft says it was made from, and what the two things with no name of their
 *  own are offered as. */
export function savedThingWords(thing: { kind: SavedKind; name: string }, tr: Tr): string {
  switch (thing.kind) {
    case "dashboard": return tr("The dashboard “{name}”", { name: thing.name });
    case "workflow": return tr("The workflow “{name}”", { name: thing.name });
    case "cost_centre": return tr("The cost centre “{name}”", { name: thing.name });
    case "forecast": return tr("The forecast “{name}”", { name: thing.name });
    case "kpis": return tr("The KPIs that have a target or a warning level");
    default: return tr("The month-end close, last opened for {name}", { name: thing.name });
  }
}

/** A saved thing asked for in the address of the new-agent page, as `kind:id` (`#/agents/new?from=dashboard:…`). */
export function savedFromAddress(value: string | null): { kind: SavedKind; id: string } | null {
  const [kind, id] = (value || "").split(":", 2);
  return (SAVED_KINDS as readonly string[]).includes(kind) && /^[A-Za-z0-9_-]{1,80}$/.test(id || "") ? { kind: kind as SavedKind, id } : null;
}
/** An agent a person can start from, in their language (desk_engine/studio/templates.py). */
export type Template = { id: string; name: string; description: string; responsibilities: string[];
  abilities: { id: string; title: string }[]; asks_first: { id: string; title: string }[]; schedule: Schedule };
export const SENTENCE_CHARS = 600;

/** One thing a proposed draft leaves for the person to decide. `titles` gives the catalog's name for an ability. */
export function questionWords(q: Question, titles: Map<string, string>, tr: Tr, locale: string): string {
  const names = listed((q.names || []).map((n) => titles.get(n) || n), locale);
  switch (q.code) {
    case "check_abilities": return tr("These were ticked for it, and each one only reads or calculates. Untick any the job does not need: {names}.", { names });
    case "choose_abilities": return tr("Nothing was ticked for it. Choose what it may read and do.");
    case "abilities_to_choose": return tr("The job may also need these, which create, change or send something. They are not ticked; tick them yourself if you want them: {names}.", { names });
    case "abilities_not_usable": return tr("These fit the job but cannot be used here now: {names}.", { names });
    case "abilities_not_yet": return tr("These are ticked but have nothing to work on here yet: {names}. You can save the agent now and switch it on once the data is there.", { names });
    case "check_timetable": return tr("A timetable was proposed. Check when it runs.");
    case "no_timetable": return tr("No timetable was proposed, so it runs only when you start it.");
    case "result_for_others": return tr("The result would go to other people. A person reads it first unless you change that.");
    case "not_taken": return tr("Parts of the proposal were not taken, because a proposal may only fill in this form: {n}.", { n: q.count ?? 0 });
    case "saved_left_out": return names
      ? tr("{n} of its widgets could not each be said whole in one sentence and were left out, among them: {names}. Write what the agent reports for them yourself.", { n: q.count ?? 0, names })
      : tr("{n} of its widgets could not each be said whole in one sentence and were left out. Write what the agent reports for them yourself.", { n: q.count ?? 0 });
    case "saved_words_not_taken": return tr("Its question was not carried over: it is longer than an agent's rules may be, or it holds a placeholder or something that looks like a secret. Write what the agent does yourself.");
    case "saved_timetable_not_taken": return tr("Its timetable was not carried over: none of the builder's timetables says exactly the same times, or it keeps a clock other than the workspace's. Set when the agent runs.");
    case "file_abilities_unknown": return tr("Left out, because this Desk has no ability by that name ({n}): {names}.", { n: q.count ?? 0, names });
    case "file_knowledge_not_here": return tr("Left out, because no skill by that name is switched on in this workspace: {names}.", { names });
    case "file_hidden_removed": return tr("The file's words held characters nobody can see, and they were taken out: {n}. Read its words with care.", { n: q.count ?? 0 });
    default: return q.code;
  }
}

/** Why the form was filled in by plain rules and not by a model. */
export function rulesWords(why: string | null, tr: Tr): string {
  return why === "no_model" || why === "no_api_key" ? tr("No model is set up, so your sentence was sorted into the form by plain rules.")
    : why === "sealed" ? tr("This workspace keeps its data inside the organization and its model is outside it, so your sentence was sent nowhere. It was sorted into the form by plain rules.")
      : tr("The model did not answer in a form the Desk could read, so your sentence was sorted into the form by plain rules.");
}

// ---- an agent as a file (desk_engine/studio/portable.py) --------------------------------------------------------
/** What an agent's file is: the name of its format and the version of it this Desk writes and reads, how its name
 *  ends, and how large one may be. engine/tests keeps these the same as the engine's. */
export const AGENT_FILE = { format: "ofintech-desk-agent", version: 1, suffix: ".agent.json", chars: 200000 } as const;
export type LeftOut = { code: string; count?: number };
/** An agent taken out as a file: the document itself, what to call it, and what of the agent it does not carry. */
export type AgentFile = { file: unknown; name: string; left_out: LeftOut[] };
/** Every part of an agent its file leaves behind (portable.py LEFT_OUT). */
export const FILE_LEFT_OUT = ["delivery", "own_skills", "policy_rules", "timezone"];

/** One part of an agent that its file does not carry, said to the person who took the file out. */
export function fileLeftOutWords(item: LeftOut, tr: Tr): string {
  switch (item.code) {
    case "delivery": return tr("Who is told the result, where, and whether a person reads it first. Where the file is brought in, the result goes to the person who brings it in until they say otherwise.");
    case "own_skills": return tr("Skills this workspace wrote or imported itself: {n}. A file names only the skills every Desk has.", { n: item.count ?? 0 });
    case "policy_rules": return tr("Rules approved from this workspace's policies: {n}. Each rests on a document that stays here.", { n: item.count ?? 0 });
    case "timezone": return tr("The clock its timetable keeps. The timetable is read on the clock of the workspace the file is brought into.");
    default: return item.code;
  }
}

/** What a person chose from their disk, read as the one JSON document an agent's file is. Nothing when it is not
 *  JSON at all; what it holds is for the Desk to refuse or take, not for the browser. */
export function parseAgentFile(text: string): { document: unknown } | null {
  try {
    return { document: JSON.parse(text) };
  } catch {
    return null;
  }
}

// ---- the catalog (desk_engine/studio/catalog.py) ----------------------------------------------------------------
/** What the catalog sorts its entries by (portable.py CATEGORIES); engine/tests keeps these the same. */
export const CATALOG_CATEGORIES = ["accounting", "accounts_payable", "accounts_receivable", "treasury", "reconciliation",
  "financial_planning", "financial_reporting", "expense_management", "month_end_closing", "industry_specific"] as const;
export type CatalogCategory = (typeof CATALOG_CATEGORIES)[number];
/** Where an entry is from: one of the templates the Desk was built with, or a file of the bundled folder. */
export const CATALOG_SOURCES = ["built_in", "file"] as const;
export type CatalogSource = (typeof CATALOG_SOURCES)[number];
/** One thing a person can start from. Its words are in `language`, which is the reader's where the entry has it.
 *  `unknown` are names it holds that this Desk has no ability for; `signature` is "none" for every entry. */
export type CatalogEntry = { id: string; source: CatalogSource; category: CatalogCategory; publisher: string; version: string;
  languages: string[]; language: string; signature: string; name: string; description: string; responsibilities: string[];
  instructions: string; abilities: { id: string; title: string; kind: AbilityKind }[];
  asks_first: { id: string; title: string; kind: AbilityKind }[]; unknown: string[]; knowledge: string[]; schedule: Schedule };
export type Catalog = { categories: string[]; entries: CatalogEntry[] };

/** A category of the catalog, in the reader's words. */
export function categoryWords(category: string, tr: Tr): string {
  switch (category) {
    case "accounting": return tr("Accounting");
    case "accounts_payable": return tr("Accounts payable");
    case "accounts_receivable": return tr("Accounts receivable");
    case "treasury": return tr("Treasury");
    case "reconciliation": return tr("Reconciliation");
    case "financial_planning": return tr("Financial planning");
    case "financial_reporting": return tr("Financial reporting");
    case "expense_management": return tr("Expense management");
    case "month_end_closing": return tr("Month-end closing");
    case "industry_specific": return tr("Industry-specific");
    default: return category;
  }
}

/** Where an entry is from, said so that nobody takes a file's own word for more than it is. */
export function catalogSourceWords(source: string, tr: Tr): string {
  return source === "built_in" ? tr("Written with the Desk, and tried on its sample books.")
    : tr("A file of the catalog folder, shipped with this Desk. Who it says published it is the file's own word.");
}

/** What the Desk can say of who wrote an entry. "Signed by" is said only of a signature that checked against a key this
 *  Desk trusts for that publisher; a key the file brings itself proves nothing of who wrote it. */
export function signatureWords(signature: string, tr: Tr, publisher = ""): string {
  return signature === "none" ? tr("Not signed")
    : signature === "verified" ? tr("Signed by {publisher}", { publisher })
    : signature === "untrusted" ? tr("Signed, with a key this Desk does not trust")
    : tr("Signature check failed");
}

/** The languages an entry's words are written in, by their own names. */
export const LANGUAGE_NAMES: Record<string, string> = { en: "English", ar: "العربية", es: "Español", fr: "Français" };

export type CatalogFilter = { text: string; category: string; source: string };
/** The entries that fit what a person typed and chose: every word typed is in its name, what it is for, what it does,
 *  its category's name or its publisher; and it is of the category and from the source chosen, where one is. */
export function catalogShown(entries: CatalogEntry[], filter: CatalogFilter, tr: Tr): CatalogEntry[] {
  const typed = filter.text.toLocaleLowerCase().split(/\s+/).filter(Boolean);
  return entries.filter((e) => {
    if (filter.category && e.category !== filter.category) return false;
    if (filter.source && e.source !== filter.source) return false;
    const hay = [e.name, e.description, ...e.responsibilities, categoryWords(e.category, tr), e.publisher,
      ...e.abilities.map((a) => a.title)].join(" ").toLocaleLowerCase();
    return typed.every((w) => hay.includes(w));
  });
}

/** How many entries each category holds, for the list a person chooses a category from. */
export function catalogCounts(entries: CatalogEntry[]): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const e of entries) counts[e.category] = (counts[e.category] || 0) + 1;
  return counts;
}

/** An entry asked for in the address of the new-agent page (`#/agents/new?catalog=…`): an id as the catalog writes one. */
export function catalogFromAddress(value: string | null): string | null {
  return value && /^[a-z0-9][a-z0-9_-]{1,63}$/.test(value) ? value : null;
}

// ---- a policy read for rules (desk_engine/studio/policy.py) -----------------------------------------------------
export type PolicyUnclear = { code: string; words?: string[] };
export type PolicyProposal = { n: number; policy: string; section: string; page: number | null; quote: string; rule: string;
  read: "as_written" | "restated"; note: { unclear?: string; check?: string }; unclear: PolicyUnclear[]; check: string[];
  conflicts: { with: "proposed" | "existing"; n: number }[] };
export type PolicyReading = { policy: { id: string; name: string; pages: number }; source: "model" | "rules"; why_rules: string | null;
  rules: PolicyProposal[]; left_out: Record<string, number>; ignored: string[]; more: number; cut: boolean };
/** Every code a reading can hold (policy.py); engine/tests keeps these the same and asks for a sentence for each. */
export const POLICY_READ_AS = ["as_written", "restated"];
export const POLICY_UNCLEAR = ["vague_words", "limit_without_figure", "refers_elsewhere", "figure_added"];
export const POLICY_CHECK = ["meaning", "figure", "people_act", "restating", "not_followed"];
export const POLICY_LEFT_OUT = ["long", "not_words", "not_in_text", "not_read"];
/** What a reading is asked with: the rules the agent in the form already has, which the proposals are compared with. */
export const POLICY_AGAINST = { rules: 40, chars: 600 } as const;

/** Where a rule is from, as a sentence to translate and what goes into it: the policy, and the heading and the page
 *  where the document has them. A page shows the names set apart from the words around them, since a policy's
 *  name and its headings are often in another script than the reader's (`filled` in pages/studio/parts.tsx). */
export function policyPlace(r: { policy: string; section: string; page: number | null }): [string, Record<string, string | number>] {
  if (r.section && r.page) return [N("From “{policy}”, under “{section}”, page {page}"), { policy: r.policy, section: r.section, page: r.page }];
  if (r.section) return [N("From “{policy}”, under “{section}”"), { policy: r.policy, section: r.section }];
  if (r.page) return [N("From “{policy}”, page {page}"), { policy: r.policy, page: r.page }];
  return [N("From “{policy}”"), { policy: r.policy }];
}

/** The same as one string, for where a sentence is all that can be given. */
export function policyPlaceWords(r: { policy: string; section: string; page: number | null }, tr: Tr): string {
  const [words, values] = policyPlace(r);
  return tr(words, values);
}

/** How a proposed rule was read from the policy. */
export function policyReadWords(read: string, tr: Tr): string {
  return read === "restated"
    ? tr("Restated by the workspace's model from the words of the policy shown under it. The Desk found those words in the document; it did not check the restating.")
    : tr("Taken word for word from the policy. Nothing was interpreted.");
}

/** What the policy's words leave unclear about a rule, as the Desk found it by lists of words and by the figures. */
export function policyUnclearWords(u: PolicyUnclear, tr: Tr, locale: string): string {
  const named = listed((u.words || []).map((w) => `“${w}”`), locale);
  switch (u.code) {
    case "vague_words": return tr("These words leave the measure to whoever reads them: {words}.", { words: named });
    case "limit_without_figure": return tr("It names a limit and gives no figure.");
    case "refers_elsewhere": return tr("It points at another section or another document, which is not part of this rule.");
    case "figure_added": return tr("The rule names a figure that the policy's words under it do not: {words}.", { words: named });
    default: return u.code;
  }
}

/** What a person must confirm before approving a rule. */
export function policyCheckWords(code: string, tr: Tr): string {
  switch (code) {
    case "meaning": return tr("That it says what the policy means, and that it applies to this agent's job.");
    case "figure": return tr("Every figure in it, with its currency or its unit.");
    case "people_act": return tr("It is about what people do. An agent can check it and report on it; it does not approve, pay or post anything.");
    case "restating": return tr("That the rule says no more and no less than the policy's words under it.");
    case "not_followed": return tr("It tells its reader to do something, or speaks of abilities, permissions or settings. The Desk follows nothing a document says: approving this keeps a sentence, gives the agent no ability and changes no setting.");
    default: return code;
  }
}

/** A rule that may disagree with this one. `existing` is the words of the agent's own rule, when it is one of those. */
export function policyConflictWords(c: { with: string; n: number }, existing: string | undefined, tr: Tr): string {
  return c.with === "existing"
    ? tr("A rule this agent already has speaks of the same thing with a different figure: “{text}”. Check that both can hold.", { text: existing || "" })
    : tr("Rule {n} of this list speaks of the same thing with a different figure. Check that both can hold.", { n: c.n });
}

/** What of a policy was not turned into a proposal, and why. */
export function policyLeftOutWords(code: string, n: number, tr: Tr): string {
  switch (code) {
    case "long": return tr("Sentences too long to be a rule, left out whole: {n}.", { n });
    case "not_words": return tr("Sentences that hold a placeholder or something that looks like a secret, not shown: {n}.", { n });
    case "not_in_text": return tr("Rules the model listed whose words were not found in the document, dropped: {n}.", { n });
    case "not_read": return tr("Parts of the model's reply that were not rules, not read: {n}.", { n });
    default: return code;
  }
}

/** Who read the policy, and why it was the plain rules when it was. */
export function policySourceWords(reading: { source: string; why_rules: string | null }, tr: Tr): string {
  const plain = tr("It was read by plain rules: every sentence that obliges, forbids, limits or asks for an approval, as it is written.");
  if (reading.source === "model") return tr("Read by the workspace's model. Under each rule are the words of the policy it rests on, which the Desk found in the document.");
  const why = reading.why_rules;
  return (why === "no_model" || why === "no_api_key" ? tr("No model is set up.")
    : why === "sealed" ? tr("This workspace keeps its data inside the organization and its model is outside it, so the policy was sent nowhere.")
      : tr("The model did not answer in a form the Desk could read.")) + " " + plain;
}

/** The length of the sentence the engine puts before an agent's rules from policies (config.POLICY_RULES_HEADING). */
export const POLICY_RULES_HEADING_CHARS = 119;

/** How much of the room for rules an agent's own rules and its rules from policies take together, as the engine
 *  counts it (config.rules_chars): its own rules, and each rule from a policy as the agent is told it, with the
 *  policy and the place it is from. They are told in one message, so they share `LIMITS.instructions`. */
export function rulesChars(instructions: string, rules: PolicyRule[] = []): number {
  if (!rules.length) return instructions.length;
  const told = rules.map((r, i) => `${i + 1}. ${r.text} (${[`policy “${r.policy}”`, r.section ? `section “${r.section}”` : "",
    r.page ? `page ${r.page}` : ""].filter(Boolean).join(", ")})`).join("\n");
  return instructions.length + POLICY_RULES_HEADING_CHARS + 1 + told.length + 2;
}

/** A proposal as it is kept once its reader has approved it. */
export function approvedRule(p: PolicyProposal): PolicyRule {
  return { text: p.rule, policy: p.policy, section: p.section, page: p.page, quote: p.quote };
}

/** The steps of an agent's run, by the id the engine gives each. */
export const STEP_WORDS: Record<string, string> = {
  work: N("The agent does the work"), review: N("A person reads the result first"), deliver: N("The result is delivered"),
};
/** The first step of a team's run, which is its plan. */
export const PLAN_STEP_WORDS = N("Its plan is carried out, step by step");

// ---- a team's plan, and a run of it (desk_engine/studio/teams.py) -----------------------------------------------
/** How a step of a plan stands in a run. No word of any result is part of it. */
export type TeamStepRun = { id: string; kind: StepKind; title: string; agent_id: string | null; agent_name: string | null;
  source?: string | null; ability?: string | null; to?: Recipients | null;
  needs: string[]; when: When | null; status: string; reason: string | null; attempt: number; run_id: string | null;
  started_at: number | null; finished_at: number | null; waits_for_agent: boolean; not_before: number | null };
export type TeamProgress = { steps: TeamStepRun[]; limits: TeamLimits; started_at: number | null;
  used: { calls: number; tokens: number } | null };          // what it used is for those who oversee the team
/** For a step's own run: the team's run it is part of. */
export type PartOf = { run_id: string; step: string | null; team: { id: string; name: string } | null };

/** How a step of a plan stands (teams.py), in a word. */
export const TEAM_STEP_STATES = ["pending", "running", "asking", "done", "failed", "stopped", "skipped"] as const;
export function teamStepWords(status: string, tr: Tr): string {
  switch (status) {
    case "pending": return tr("not started");
    case "running": return tr("running");
    case "asking": return tr("waits for a person");
    case "done": return tr("done");
    case "failed": return tr("failed");
    case "stopped": return tr("stopped");
    case "skipped": return tr("not run");
    default: return status;
  }
}

/** Why a step was not run or did not finish, where this page has words for it: the plan's own reasons, the reasons a
 *  run ends for, and the refusals a run can meet when it starts. Null for anything else (a failure of the model, say),
 *  which the step's own run says to those who may read it. */
export const TEAM_STEP_REASONS = ["condition_not_met", "condition_not_asked", "run_missing"] as const;
export function teamStepReasonWords(reason: string | null | undefined, tr: Tr): string | null {
  switch (reason) {
    case "condition_not_met": return tr("Its condition did not hold.");
    case "condition_not_asked": return tr("The step its condition is about was not run, so there was nothing to ask.");
    case "run_missing": return tr("Its run is no longer there.");
    default: return reason ? runReasonWords(reason, tr) || refusalWords(reason, tr) : null;
  }
}

/** What a condition asks of a step, as the choice in the form. */
export function outcomeWords(outcome: Outcome, tr: Tr): string {
  switch (outcome) {
    case "done": return tr("It finished");
    case "failed": return tr("It did not finish");
    case "exceptions": return tr("One of its calls failed or was refused");
    case "no_exceptions": return tr("None of its calls failed or was refused");
    default: return tr("It wrote a figure that was not found in what it read");
  }
}

/** A comparison as the choice in the form. */
export function comparisonWords(op: Comparison, tr: Tr): string {
  switch (op) {
    case "gt": return tr("is more than");
    case "gte": return tr("is at least");
    case "lt": return tr("is less than");
    default: return tr("is at most");
  }
}

/** A condition as a sentence. `{name}` is left for the page to fill with the step it is about; for a condition on
 *  a figure, `{figure}` and `{value}` with the figure's name and the number as a person reads it (`figureParts`). */
export function whenWords(when: When, tr: Tr): string {
  if ("figure" in when) {
    switch (when.op) {
      case "gt": return tr("Only if “{figure}” is more than {value}.");
      case "gte": return tr("Only if “{figure}” is at least {value}.");
      case "lt": return tr("Only if “{figure}” is less than {value}.");
      default: return tr("Only if “{figure}” is at most {value}.");
    }
  }
  switch (when.is) {
    case "done": return tr("Only if “{name}” finished.");
    case "failed": return tr("Only if “{name}” did not finish.");
    case "exceptions": return tr("Only if a call of “{name}” failed or was refused.");
    case "no_exceptions": return tr("Only if no call of “{name}” failed or was refused.");
    default: return tr("Only if “{name}” wrote a figure that was not found in what it read.");
  }
}

/** The names of the figures a financial data source reads, by source and figure (desk_engine/studio/sources.py
 *  SOURCES; engine/tests keeps the two the same). A KPI is not here: it goes by the name the KPIs page gives it. */
export const FIGURE_WORDS: Record<string, Record<string, string>> = {
  receivables: {
    total: N("What customers owe in all"), over_30: N("What customers have owed for more than 30 days"),
    over_90: N("What customers have owed for more than 90 days"), paid_ahead: N("What customers paid that matches no invoice"),
  },
  payables: {
    total: N("What is owed to suppliers in all"), over_30: N("What has been owed to suppliers for more than 30 days"),
    over_90: N("What has been owed to suppliers for more than 90 days"), paid_ahead: N("What was paid to suppliers that matches no bill"),
  },
  bank_reconciliation: {
    difference: N("The difference between the bank statement and the ledger"),
    unexplained: N("The part of that difference no unmatched line accounts for"),
    only_in_books: N("Lines in the ledger that are not on the statement"),
    only_at_bank: N("Lines on the statement that are not in the ledger"),
  },
  cash: { cash: N("Cash at the end of the month"), monthly_burn: N("Cash used in a month, on average"), months_left: N("Months the cash lasts") },
  anomalies: { found: N("Postings that break the usual pattern") },
  income: { revenue: N("Revenue of the month"), expenses: N("Expenses of the month"), net_profit: N("Net profit of the month") },
};

/** What a plan's steps are named from, and what its conditions may ask: the agents of the workspace, and the
 *  catalogue of abilities with the financial data sources that stand on them. */
export type PlanCatalog = { agents: Map<string, string>; sources: Map<string, Source>; abilities: Map<string, Ability> };

export function planCatalog(agents: { id: string; name: string }[], abilities: Ability[]): PlanCatalog {
  return {
    agents: new Map(agents.map((a) => [a.id, a.name])),
    // in the order the engine offers them, whichever ability each stands on
    sources: new Map(abilities.flatMap((a) => (a.sources || []).map((s) => [s.id, s] as [string, Source]))
      .sort((a, b) => (a[1].order ?? 0) - (b[1].order ?? 0))),
    abilities: new Map(abilities.map((a) => [a.id, a])),
  };
}

/** The name of a figure in the reader's language, or the figure's own id where this page has no words for it. */
export function figureWords(source: Source | undefined, figure: string, tr: Tr): string {
  const known = source?.figures.find((f) => f.id === figure);
  if (known?.name) return tr(known.name);
  const words = source ? FIGURE_WORDS[source.id]?.[figure] : undefined;
  return words ? tr(words) : figure;
}

/** What a figure is counted in, as the word that stands after the number in the form; nothing for a plain count. */
export function unitWords(unit: Unit | undefined, currency: string, tr: Tr): string {
  switch (unit) {
    case "money": return currency;
    case "percent": return "%";
    case "days": return tr("days");
    case "months": return tr("months");
    default: return "";
  }
}

/** The step a condition is about reads this source, when it reads one. */
export function sourceOf(steps: { id: string; kind: string; source?: string | null }[], stepId: string, catalog: PlanCatalog): Source | undefined {
  const about = steps.find((s) => s.id === stepId);
  return about && about.kind === "data" && about.source ? catalog.sources.get(about.source) : undefined;
}

/** The name a step goes by: its own title; or its agent, the financial data it reads or the ability it uses; or
 *  what it is and its place in the plan. A map of the agents' names is enough for a plan that has only agents. */
export function stepName(step: { id: string; kind: string; title: string; agent_id: string | null; source?: string | null; ability?: string | null },
  index: number, names: Map<string, string> | PlanCatalog, tr: Tr): string {
  const catalog = names instanceof Map ? null : names;
  const agents = names instanceof Map ? names : names.agents;
  if (step.title) return step.title;
  const n = index + 1;
  switch (step.kind) {
    case "data": return (step.source && catalog?.sources.get(step.source)?.title) || tr("Financial data {n}", { n });
    case "ability": return (step.ability && catalog?.abilities.get(step.ability)?.title) || tr("Ability {n}", { n });
    case "review": return tr("Reading {n}", { n });
    case "approval": return tr("Approval {n}", { n });
    case "message": return tr("Communication {n}", { n });
    case "notify": return tr("Notification {n}", { n });
    default: return (step.agent_id && agents.get(step.agent_id)) || tr("Step {n}", { n });
  }
}

/** What a step is, in a few words, for its heading in the list and its block in the flow. */
export function kindWords(kind: StepKind, tr: Tr): string {
  switch (kind) {
    case "data": return tr("The Desk reads financial data");
    case "ability": return tr("The Desk uses an ability");
    case "review": return tr("A person reads");
    case "approval": return tr("A person approves");
    case "message": return tr("A communication is prepared");
    case "notify": return tr("People are told");
    default: return tr("An agent does it");
  }
}

/** An id for a new step that no step of the plan has: the engine asks for a plain lower-case word. */
export function newStepId(steps: { id: string }[]): string {
  const taken = new Set(steps.map((s) => s.id));
  let n = steps.length + 1;
  while (taken.has(`s${n}`)) n += 1;
  return `s${n}`;
}

/** Every step that has to have ended before this one, directly or through others; null when the plan goes round in a
 *  circle on the way, or names a step that is not there. */
export function stepsBefore(steps: TeamStep[], id: string): Set<string> | null {
  const needs = new Map(steps.map((s) => [s.id, s.needs]));
  const seen = new Set<string>();
  const walk = (at: string, path: string[]): boolean => {
    for (const n of needs.get(at) || []) {
      if (n === id || path.includes(n) || !needs.has(n)) return false;
      if (seen.has(n)) continue;
      seen.add(n);
      if (!walk(n, [...path, n])) return false;
    }
    return true;
  };
  return needs.has(id) && walk(id, [id]) ? seen : null;
}

/** How many steps the longest chain of a plan is; 0 for a plan that goes round in a circle. */
export function planDepth(steps: TeamStep[]): number {
  const needs = new Map(steps.map((s) => [s.id, s.needs]));
  const known = new Map<string, number>();
  const of = (id: string, path: string[]): number => {
    if (known.has(id)) return known.get(id) as number;
    if (path.includes(id) || !needs.has(id)) return NaN;
    const deepest = Math.max(0, ...(needs.get(id) || []).map((n) => of(n, [...path, id])));
    known.set(id, 1 + deepest);
    return 1 + deepest;
  };
  const all = steps.map((s) => of(s.id, []));
  return all.some(Number.isNaN) ? 0 : Math.max(0, ...all);
}

/** The steps of a plan in the rows they would start in: a step is in the row after the last step it waits for, so
 *  the steps of one row do not wait for each other. A plan that goes round in a circle, or that has a step wait for
 *  one below it or one that is not there, has no rows. */
export function planRows<T extends { id: string; needs: string[] }>(steps: T[]): T[][] {
  const row = new Map<string, number>();
  for (const s of steps) {
    const known = s.needs.map((n) => row.get(n));
    if (known.some((r) => r === undefined)) return [];
    row.set(s.id, known.length ? Math.max(...(known as number[])) + 1 : 0);
  }
  const rows: T[][] = [];
  for (const s of steps) (rows[row.get(s.id) as number] ||= []).push(s);
  return rows;
}

/** The steps with every wait and every condition that points at a step which is not above its own taken out: what
 *  the list and the flow do after a step was moved or removed, so that a plan written in the form cannot go round
 *  in a circle and never asks about a step that does not end before the asking one. */
export function tidySteps(list: TeamStep[]): TeamStep[] {
  const out: TeamStep[] = [];
  for (const s of list) {
    const above = new Set(out.map((x) => x.id));
    const needs = s.needs.filter((n) => above.has(n));
    const reach = stepsBefore([...out, { ...s, needs }], s.id);
    out.push({ ...s, needs, when: s.when && reach?.has(s.when.step) ? s.when : null });
  }
  return out;
}

/** How many times a run of a plan can wait for a person: once at each reading, approval and communication. */
export function planWaits(steps: { kind: string }[]): number {
  return steps.filter((s) => CHECKPOINT_KINDS.includes(s.kind as StepKind) || s.kind === "message").length;
}

/** Two conditions that cannot both hold (teams._against, sources.against): what makes a step one no run could come
 *  to. On a figure: one says it is above a number and the other that it is below a number that is not higher, to
 *  two decimal places as the engine compares. A step that did not finish read no figure. */
export function conditionsAgainst(a: When, b: When): boolean {
  if (a.step !== b.step) return false;
  const fa = "figure" in a ? a : null;
  const fb = "figure" in b ? b : null;
  if (fa && fb) {
    if (fa.figure !== fb.figure) return false;
    const above = [fa, fb].filter((w) => w.op === "gt" || w.op === "gte");
    const below = [fa, fb].filter((w) => w.op === "lt" || w.op === "lte");
    if (above.length !== 1 || below.length !== 1) return false;
    const cents = (n: number) => Math.round(n * 100);
    const [low, high] = [cents(above[0].value), cents(below[0].value)];
    return low > high || (low === high && (above[0].op === "gt" || below[0].op === "lt"));
  }
  const outcomes = [a, b].map((w) => ("figure" in w ? null : w.is));
  if (fa || fb) return outcomes.includes("failed");
  const has = (o: Outcome) => outcomes.includes(o);
  return (has("done") && has("failed")) || (has("exceptions") && has("no_exceptions"))
    || (has("failed") && (has("exceptions") || has("no_exceptions") || has("figures_not_traced")));
}

// ---- undo and redo of a plan ---------------------------------------------------------------------------------------
/** What was before and what was undone, newest last, with when the last change was made and over which steps. */
export type PlanHistory = { past: TeamPlan[]; future: TeamPlan[]; at: number; shape: string };
export const HISTORY_KEPT = 100;          // changes that can be taken back
export const HISTORY_TYPING_MS = 1000;    // changes to the same steps closer together than this are one change

export function emptyHistory(): PlanHistory {
  return { past: [], future: [], at: 0, shape: "" };
}

/** A change from `current` to `next` at the time `now`. What was typed into the same steps in one go (a heading, a
 *  number) is one change to take back, not one for each letter; adding, removing or moving a step always is one. */
export function historyChange(h: PlanHistory, current: TeamPlan, next: TeamPlan, now: number): PlanHistory {
  const shape = next.steps.map((s) => `${s.id}:${s.kind}`).join(",");
  const typing = h.past.length > 0 && shape === h.shape && now - h.at < HISTORY_TYPING_MS && h.future.length === 0;
  return { past: typing ? h.past : [...h.past.slice(-(HISTORY_KEPT - 1)), current], future: [], at: now, shape };
}

/** One change back: the history after it and the plan to show, or null when there is nothing to take back. */
export function historyUndo(h: PlanHistory, current: TeamPlan): [PlanHistory, TeamPlan] | null {
  if (!h.past.length) return null;
  return [{ past: h.past.slice(0, -1), future: [...h.future, current], at: 0, shape: "" }, h.past[h.past.length - 1]];
}

/** One undone change forth again, or null when there is none. */
export function historyRedo(h: PlanHistory, current: TeamPlan): [PlanHistory, TeamPlan] | null {
  if (!h.future.length) return null;
  return [{ past: [...h.past, current], future: h.future.slice(0, -1), at: 0, shape: "" }, h.future[h.future.length - 1]];
}

/** What the form can already see is wrong with a team, before anything is sent: the same questions the engine asks
 *  of a plan and of what it names (teams.plan_problems, teams.live_problems). The engine's check is the one that
 *  counts. `agents` are the workspace's agents as the list gives them; `me` is who the team belongs to; `abilities`
 *  is the catalogue, which says what a plan may have the Desk do by itself and what each data source reads. */
export function teamProblems(draft: AgentConfig, agents: AgentSummary[], me: string | undefined, abilities: Ability[] = []): Problem[] {
  const out: Problem[] = [];
  const add = (code: string, name?: string, field = "team") => {
    if (!out.some((p) => p.code === code && p.name === name)) out.push({ field, code, message: "", ...(name ? { name } : {}) });
  };
  const c = toSave(draft);
  const steps = c.team?.steps || [];
  if (!c.name) add("no_name", undefined, "name");
  if ([c.name, c.description, ...steps.map((s) => s.title), ...steps.map((s) => s.text || "")].some((w) => w.includes("{{"))) {
    add("placeholder", undefined, "words");
  }
  if (!steps.some((s) => RESULT_KINDS.includes(s.kind))) add("team_no_work");
  const known = new Map(agents.map((a) => [a.id, a]));
  const catalog = planCatalog(agents, abilities);
  const listed = abilities.length > 0;              // until the catalogue has come, nothing is said about what it holds
  const typed = draft.team?.steps || [];
  const byId = new Map(typed.map((s) => [s.id, s]));
  const ids = new Set(typed.map((s) => s.id));
  for (const s of typed) {
    // asked of the draft as it is typed: what `toSave` would drop (a step that is gone) is said, not dropped in silence
    if (s.needs.some((n) => !ids.has(n) || n === s.id) || (s.when && !ids.has(s.when.step))) add("team_unknown_step", s.id);
    const gives = s.needs.filter((n) => RESULT_KINDS.includes(byId.get(n)?.kind as StepKind));
    if (s.kind === "review" && !s.needs.length) add("team_reading_needs_nothing", s.id);
    else if ((s.kind === "review" || s.kind === "message") && !gives.length) add("team_missing_input", s.id);
    if (s.when && "figure" in s.when) {
      const source = sourceOf(typed, s.when.step, catalog);
      const figure = s.when.figure;
      if (!Number.isFinite(s.when.value)) add("team_step_unfinished", s.id);
      else if (listed && !source?.figures.some((f) => f.id === figure)) add("team_incompatible", s.id);
    }
    if (s.kind === "data") {
      if (!s.source) add("team_step_unfinished", s.id);
      else if (listed && !catalog.sources.has(s.source)) add("team_unknown_source", s.id);
    }
    const called = s.kind === "ability" ? s.ability : s.kind === "data" && s.source ? abilities.find((a) => (a.sources || []).some((x) => x.id === s.source))?.id : null;
    if (s.kind === "ability" && !s.ability) add("team_step_unfinished", s.id);
    else if (called && listed) {
      const ability = catalog.abilities.get(called);
      if (!ability) add("unknown_ability", s.id);
      else if (s.kind === "ability" && !ability.direct) add("team_ability_not_direct", s.id);
      else if (ability.state) add(ability.state, s.id);
    }
    if (TELLING_KINDS.includes(s.kind) && (!s.to || (s.kind === "notify" && !(s.text || "").trim()))) add("team_step_unfinished", s.id);
    if (s.kind !== "agent") continue;
    const agent = s.agent_id ? known.get(s.agent_id) : undefined;
    if (!s.agent_id) add("team_step_no_agent", s.id);
    else if (!agent) { if (agents.length) add("team_agent_missing", s.id); }
    else if (agent.kind === "team") add("team_agent_is_a_team", s.id);
    else if (me && agent.owner.id !== me) add("team_agent_not_yours", s.id);
    else if (agent.state !== "active") add("team_agent_not_active", s.id);
  }
  if (new Set(steps.map((s) => s.agent_id).filter(Boolean)).size > TEAM_LIMITS.agents) add("team_too_many_agents");
  if (out.some((p) => p.code === "team_unknown_step")) return out;
  const depth = planDepth(steps);
  if (steps.length && depth === 0) add("team_cycle");
  else if (depth > TEAM_LIMITS.depth) add("team_too_deep");
  else {
    for (const s of steps) {
      const before = stepsBefore(steps, s.id);
      if (s.when && !before?.has(s.when.step)) add("team_condition_not_before", s.id);
      // every condition that must hold for this step to run: its own, and those of every step it waits for
      const held = [s, ...steps.filter((x) => before?.has(x.id))].map((x) => x.when).filter((w): w is When => Boolean(w));
      if (held.some((a, i) => held.slice(i + 1).some((b) => conditionsAgainst(a, b)))) add("team_unreachable", s.id);
      // a step that makes or changes something by itself has a person's reading or approval before it in every run:
      // one that is asked whatever happened, or one this step runs only after (teams.agreed_before)
      const makes = s.kind === "ability" && catalog.abilities.get(s.ability || "")?.kind === "create";
      const agreed = [...(before || [])].map((id) => byId.get(id)).some((c) => c && CHECKPOINT_KINDS.includes(c.kind)
        && (!c.when || (s.when && !("figure" in s.when) && s.when.step === c.id && s.when.is === "done")));
      if (makes && !agreed) add("team_missing_approval", s.id);
      // and one that makes something or tells people says what happens when a step it waits for is passed over
      if (!makes && !TELLING_KINDS.includes(s.kind)) continue;
      for (const n of s.needs) {
        const need = byId.get(n);
        if (need && need.on_error === "continue" && !CHECKPOINT_KINDS.includes(need.kind) && !(s.when && s.when.step === n)) {
          add("team_missing_error_handling", s.id);
        }
      }
    }
  }
  return out;
}

// ---- a test run (desk_engine/studio/trial.py, sandbox.py) --------------------------------------------------------
export type TestDataset = { name: string; rows: number; kept: number; later: number; undated: number; in_period: number | null;
  by: "posting_date" | "earliest_date" | "no_date" | null; first?: string | null; last?: string | null };
export type TestData = { kind: "sample" | "workspace"; company: string | null; from: string | null; to: string | null;
  today?: string | null; datasets?: TestDataset[]; closes?: number };
export type TestRow = { id: string; status: string; agent_version: number; error: string | null; reason: string | null;
  started_at: number; finished_at: number | null; data: TestData };
export type TestCall = { name: string; title: string; status: string; ran: "copy" | "stand_in" | null; kind: AbilityKind | null;
  arguments: Record<string, unknown>; what: string | null; error: string | null; ms: number | null };
export type BankFigures = { statement_lines: number; matched: number; statement_only: number; statement_only_total: number;
  ledger_only: number; ledger_only_total: number; difference: number | null };
export type Firmness = { what: string; month: string; read_as: "DMY" | "MDY"; other: "DMY" | "MDY"; dates_either_way: number;
  measured: boolean; as_read: BankFigures | null; other_reading: BankFigures | null };
export type Named = { name: string; title: string };
export type TestReport = TestRow & { time_given: number | null; result: string | null; calls: TestCall[]; held: TestCall[]; at_once: TestCall[];
  not_read: TestCall[]; refused: TestCall[]; errors: TestCall[]; unused: Named[]; left_out: (Named & { reason: string })[];
  not_today: Named[]; figures: { in_result: number; not_traced: string[] } | null; firmness: Firmness[] | null;
  cost: { model: string | null; model_calls: number; money: { amount: number; currency: string } | null;
    tokens: { input_tokens: number; output_tokens: number; cache_read: number; cache_write: number } }; limits: string[] };
type Spread = { mean: number; least: number; most: number };
/** What the next month of an agent would cost and how long a run takes, worked out from the tests of its newest
 *  version (studio/estimate.py). `money` is null where no rate is entered, `month` where a person starts it. */
export type Estimate = {
  estimated: true; version: number; tests: number; left_out: number; model: string | null;
  month: { from: string; to: string; timezone: string; runs: number } | null;
  tokens: { input_tokens: number; output_tokens: number; cache_read: number; cache_write: number } | null;
  seconds: Span | null;
  money: { currency: string; run: Spread; month: Spread | null; rate: { input_per_m: number; output_per_m: number; effective_from: string } } | null };
export type TestAsk = { data: "sample" } | { data: "workspace"; days: number } | { data: "workspace"; from: string; to: string };

export const TEST_DAYS = [7, 30, 90];
/** A test that is still being read again by the page. */
export const TEST_WORKING = ["running", "waiting", "waiting_approval"];

/** What a test was tried on, in a few words. `day` writes a date (YYYY-MM-DD) the reader's way. */
export function testDataWords(data: TestData, tr: Tr, day: (iso: string) => string): string {
  if (data.kind === "sample") return tr("the sample company");
  return tr("this workspace's data, {from} to {to}", { from: data.from ? day(data.from) : "—", to: data.to ? day(data.to) : "—" });
}

/** What a row of a dataset was cut on when the copy was made. */
export function cutWords(d: TestDataset, tr: Tr): string {
  return d.by === "posting_date" ? tr("cut on the posting date")
    : d.by === "earliest_date" ? tr("cut on the earliest date in each row")
      : d.by === "no_date" ? tr("kept whole: it has no date column") : "";
}

/** How one call went in a test: read from the copy, stood in for, refused or failed. */
export function callWords(c: TestCall, tr: Tr): string {
  if (c.status === "refused") return tr("Refused: not one of its abilities");
  if (c.status === "error") return tr("Failed");
  if (c.ran === "copy") return c.kind === "create" ? tr("Done on the copy only") : c.kind === "calculate" ? tr("Calculated") : tr("Read from the copy");
  return c.kind === "write" ? tr("Held: a real run waits for approval here")
    : c.kind === "create" ? tr("Not done: a real run does this at once") : tr("Not read in a test");
}

/** Every reason an ability on the agent's list is not given to a test (desk_engine/studio/trial.py, LEFT_OUT). */
export const LEFT_OUT = ["unknown_ability", "role_too_low", "ability_off", "sealed", "nothing_in_copy"] as const;

export function leftOutWords(reason: string, tr: Tr): string {
  switch (reason) {
    case "unknown_ability": return tr("Not an ability of this Desk any more");
    case "role_too_low": return tr("Needs a higher role than its owner holds");
    case "ability_off": return tr("Switched off for agents by an admin");
    case "sealed": return tr("Sends data outside, and this workspace keeps its data inside the organization");
    case "nothing_in_copy": return tr("Nothing for it to read in this test's data");
    default: return reason;
  }
}

/** Every limit a test's report can state (desk_engine/studio/trial.py, LIMITS). */
export const TEST_LIMITS = ["one_run", "invented", "as_it_is_now", "earlier_rows_kept", "not_copied", "no_memory",
  "not_delivered"] as const;

/** What a test cannot tell its reader, one sentence each. */
export function limitWords(code: string, tr: Tr): string {
  switch (code) {
    case "one_run": return tr("This is one run. The model may word its result differently the next time, and may call its abilities in another order.");
    case "invented": return tr("The sample company is invented. Its figures say nothing about your own books.");
    case "as_it_is_now": return tr("The copy is your data as it stands today, less every row dated after the last day. It is not your data as it stood on that day: a correction entered since then and dated earlier is in it.");
    case "earlier_rows_kept": return tr("Rows dated before the first day are kept, because a balance on a day is made of everything before it. The first day only tells the agent which period to look at.");
    case "not_copied": return tr("A test reads the datasets, the roles of the accounts, the KPI definitions and the month-end closes. It does not read the approved plan or forecasts, cost centres and budgets, documents, files, e-mail, contacts or connected systems.");
    case "no_memory": return tr("What the assistant remembers is neither read nor changed by a test.");
    case "not_delivered": return tr("Nothing was delivered and nobody was notified. The step in which a person reads the result first is not part of a test.");
    default: return code;
  }
}

/** The two orders a statement's numeric dates can be read in. */
export function orderWords(order: string, tr: Tr): string {
  return order === "MDY" ? tr("month first") : tr("day first");
}

// ---- an approval an agent asked for (desk_engine/studio/review.py) ------------------------------------------------
/** Somebody or somewhere a thing would reach: a member of the workspace, or an address written in an e-mail. */
export type Reached = { id?: string; name?: string; email?: string; role?: string | null; address?: string; as?: string;
  how: string[]; outside?: boolean };
export type ApprovalEvent = { at: number | null; kind: string; by: string | null; text: string | null; reason?: string | null };
/** One call of an ability in a run, as the engine recorded it. */
export type CallSeen = { at: number; name: string; title: string; kind: string | null; status: string; what: string | null;
  arguments: Record<string, unknown>; error: string | null; ms: number | null; approval_id: string | null;
  step?: string };          // on a team's card: the step of its plan the call was made in
/** What the check of a result's figures found: how many it holds and the ones found in nothing the agent read. */
/** What the Desk's check of a result's figures found (studio/figures.py). `from_memory` are the figures found in a
 *  memory the run was told and in nothing it read: a person approved them once, and no ability read them now. */
export type Figures = { in_result: number; not_traced: string[]; not_traced_count?: number; from_memory?: string[] };
/** An approval as its reader may see it. Everything after `hidden` is there for those who decide it, and only them. */
export type ApprovalCard = {
  id: string; status: string; kind: "review" | "action"; created_at: number; expires_at: number | null; expired: boolean;
  decided_at: number | null;
  agent: { id: string; name: string | null; version: number | null; owner: { id: string; name: string } | null; deleted: boolean };
  run_id: string; action: { name: string | null; title: string | null; does: string };
  needs: { who: string; fresh: boolean }; round: number; rounds: number; void: string | null; sent_back: boolean;
  run: { status: string; reason: string | null; time_given: number | null };
  can: { read: boolean; decide: boolean; changes: boolean; comment: boolean }; hidden: boolean;
  content?: { key: string; text: string }[]; content_cut?: boolean; recipients?: Reached[];
  context?: { today: string | null; asked_at: number; datasets: { name: string; rows: number; refreshed_at: number }[] };
  still?: string | null; history?: ApprovalEvent[]; decided_by?: string | null;
  evidence?: { calls: CallSeen[]; figures: Figures | null };
  /** Why this result is read first although its agent delivers without a reading (HELD_REASONS), or null. */
  held?: string | null;
  /** On a result that waits to be read: what the check of its figures found; null when no check is kept with it. */
  figures?: Figures | null;
  /** Whether it is a team's report; and for a reading in the middle of a team's plan, the step of the plan it is. */
  team?: boolean; checkpoint?: string | null;
  // for a decision in the middle of a plan: which of the three it asks for, and the steps that wait for it
  asks?: StepKind | null;
  next?: { id: string; kind: StepKind; title: string; name?: string; agent_id: string | null; source?: string | null; ability?: string | null;
    to?: Recipients | null }[];
};
export type Section = { approvals: boolean; waiting: number; for_me: number; activity: boolean };

/** The engine's limits for what a person writes on an approval and how often changes may be asked for
 *  (review.NOTE_CHARS, review.MAX_ROUNDS; engine/tests keeps them the same). */
export const APPROVAL_NOTE_CHARS = 1000;
export const APPROVAL_ROUNDS = 3;

/** Why an approval no longer stands (schedule.VOID). Each is also a reason a run ended, so each is in RUN_REASONS. */
export const VOID_REASONS = ["agent_changed", "recipients_changed", "data_changed", "content_changed", "unverifiable"] as const;

/** Why an approval that still waits can no longer be given, said before anybody presses anything. */
export function stillWords(reason: string | null | undefined, tr: Tr): string | null {
  switch (reason) {
    case "agent_changed": return tr("This can no longer be approved: the agent has been changed since it was asked for.");
    case "recipients_changed": return tr("This can no longer be approved: the people it would reach are no longer the same.");
    case "data_changed": return tr("This can no longer be approved: the workspace's data has changed since it was asked for.");
    case "content_changed": return tr("This can no longer be approved: what it would do is no longer what was asked for.");
    case "unverifiable": return tr("This can no longer be approved: what it was asked for can no longer be checked.");
    default: return null;
  }
}

/** How an approval stands, as the word on its tag and the tag's colour. */
export function approvalTag(a: { status: string; expired: boolean; sent_back: boolean }, tr: Tr): [string, string] {
  if (a.status === "pending") return a.expired ? [tr("its time ran out"), ""] : [tr("waiting"), "amber"];
  if (a.status === "approved" || a.status === "executing" || a.status === "executed") return [tr("approved"), "green"];
  if (a.status === "rejected") return a.sent_back ? [tr("sent back for changes"), "amber"] : [tr("rejected"), "red"];
  return [tr("closed"), ""];
}

/** A member's role in a word. */
export function roleWord(role: string, tr: Tr): string {
  return role === "owner" ? tr("owner") : role === "admin" ? tr("admin") : role === "editor" ? tr("editor") : tr("viewer");
}

/** Every code for what approving does (review.CONSEQUENCE_CODES). */
export const CONSEQUENCE_CODES = ["acts", "adds_dataset", "adds_document", "changes_file", "continues", "delivers",
  "messages_member", "prepares_draft", "sends", "sends_email"] as const;

/** What happens when this is approved. `n` is how many people or addresses it reaches. */
export function consequenceWords(does: string, n: number, tr: Tr): string {
  switch (does) {
    case "delivers": return tr("Approving delivers the result to the members named below: {n}.", { n });
    case "continues": return tr("Approving lets the plan go on to the steps that wait for this decision. Nothing is delivered by it.");
    case "sends": return tr("Approving sends this, as it is written here, to the members named below: {n}. The plan then goes on.", { n });
    case "sends_email": return tr("Approving sends an e-mail from the connected Gmail account to addresses outside the Desk: {n}. It cannot be taken back.", { n });
    case "prepares_draft": return tr("Approving puts a draft in the connected Gmail account. Nothing is sent.");
    case "messages_member": return tr("Approving sends a message to one member of this workspace.");
    case "changes_file": return tr("Approving changes a file of this workspace.");
    case "adds_document": return tr("Approving adds a document to this workspace's documents.");
    case "adds_dataset": return tr("Approving adds a dataset to this workspace.");
    default: return tr("Approving carries out the action described below.");
  }
}

/** The name a part of an action goes by on the card. A part this page has no name for keeps the ability's own. */
export function partWords(key: string, tr: Tr): string {
  switch (key) {
    case "result": return tr("The result");
    case "to": return tr("To");
    case "cc": return tr("Copy to");
    case "subject": return tr("Subject");
    case "body": case "message": return tr("Message");
    case "member": return tr("Member");
    case "channel": return tr("Sent through");
    case "note": return tr("Note");
    default: return key;
  }
}

/** One thing that happened to an approval. The sentence keeps `{name}` for the page to fill with the person's name. */
export function approvalEventWords(e: ApprovalEvent, tr: Tr): string {
  switch (e.kind) {
    case "asked": return tr("The agent asked for it.");
    case "comment": return tr("{name} commented.");
    case "changes": return tr("{name} asked for changes.");
    case "approved": return tr("{name} approved it.");
    case "rejected": return tr("{name} rejected it.");
    default: return runReasonWords(e.reason, tr) || tr("It was closed when its run ended.");
  }
}

// ---- what an agent did (desk_engine/studio/activity.py) -----------------------------------------------------------
export type RunEvent = { at: number; kind: string; how?: string; attempt?: number; late?: number | null; by?: string | null;
  name?: string; title?: string | null; status?: string; ms?: number | null; approval_id?: string; what?: string;
  reason?: string | null; count?: number; ways?: string[]; run_id?: string; start_after?: number | null };
export type Decision = { approval_id: string; what: string; title: string | null; status: string; outcome: string | null;
  asked_at: number; decided_at: number | null; by: string; note: string | null; void: string | null; round: number;
  comments: { at: number; by: string; text: string }[] };
export type RunActivity = { hidden: boolean; events: RunEvent[]; calls?: CallSeen[]; decisions?: Decision[]; figures?: Figures | null;
  inputs?: { version: number | null; today: string | null; abilities: { name: string; title: string }[];
    // what its version let it be told from memory, and what its results were told, as each read at that moment
    memory?: { use: boolean; max_age_days: number | null; told: { id: string; content: string }[] } };
  exceptions?: CallSeen[]; error?: string | null; reason?: string | null; duration?: number | null;
  usage?: { model: string | null; model_calls: number; tokens: Record<string, number>; money: { amount: number; currency: string } | null } };
export type FeedItem = { at: number; kind: "run" | "approval" | "agent" | "workspace";
  agent: { id: string | null; name: string | null; deleted: boolean } | null;      // null for what was done to all of them at once
  run_id?: string; approval_id?: string; status?: string; reason?: string | null; how?: string; attempt?: number;
  late?: number | null; finished_at?: number | null; time_given?: number | null; by?: string | null; what?: string; title?: string | null;
  void?: string | null; did?: string };

/** What an approval was asked for, as a run's account and the feed tell it (activity.ASKED): a result read before
 *  it is delivered, a reading in the middle of a team's plan, or an action the agent proposed. */
export const ASKED_FOR = ["review", "reading", "go_ahead", "sending", "action"] as const;

/** Every kind of event in a run's activity (activity.EVENTS). */
export const RUN_EVENTS = ["started", "called", "asked", "approved", "rejected", "changes", "closed", "result", "held",
  "delivered", "retry", "ended"] as const;

/** Why a result is read by a person although its agent delivers without a reading (studio/figures.py REASONS). */
export const HELD_REASONS = ["figures_not_traced", "figures_not_checked"] as const;

/** The same reason as a sentence for the person who reads the result, or nothing for a code this page does not know. */
export function heldWords(code: string | null | undefined, tr: Tr): string {
  if (code === "figures_not_traced") {
    return tr("This agent delivers without a reading. This result waits for one because it holds figures that were not found in what the agent read.");
  }
  if (code === "figures_not_checked") {
    return tr("This agent delivers without a reading. This result waits for one because its figures could not be checked against what the agent read.");
  }
  return "";
}

/** What the check of a result's figures found, as the sentence shown under the result. `{list}` is left for the page
 *  to fill; `warn` says whether it is a warning. Nothing when the result holds no figure. */
export function figuresWords(found: Figures | null | undefined, tr: Tr): { text: string; warn: boolean; list: string } | null {
  if (found === undefined) return null;
  if (found === null) return { text: tr("The figures of this result could not be checked against what the agent read."), warn: true, list: "" };
  if (found.in_result <= 0) return null;
  if (found.not_traced.length === 0) {
    // a figure found in a memory was not read in this run: the sentence does not say that it was
    return { text: found.from_memory?.length
      ? tr("Figures in the result: {n}. Each was found in what was read to produce it or in saved memory.", { n: found.in_result })
      : tr("Figures in the result: {n}. Each was found in what was read to produce it.", { n: found.in_result }), warn: false, list: "" };
  }
  const more = (found.not_traced_count ?? found.not_traced.length) - found.not_traced.length;
  return { text: tr("Figures in the result: {n}. Not found in anything that was read to produce it: {list}.", { n: found.in_result }), warn: true,
    list: found.not_traced.join(", ") + (more > 0 ? ` (+${more})` : "") };
}

/** The figures of a result that rest on saved memory, as the sentence shown under the one above. They are traced: a
 *  person approved the memory. They are named apart because no ability read them in this run. Nothing when there are none. */
export function figuresFromMemoryWords(found: Figures | null | undefined, tr: Tr): { text: string; list: string } | null {
  if (!found || !found.from_memory?.length) return null;
  return { text: tr("From saved memory, and not read from the books in this run: {list}. A person approved each memory, and a memory may be out of date."),
    list: found.from_memory.join(", ") };
}

// ---- memory ---------------------------------------------------------------------------------------------------
/** One memory a run would be told (studio/memory.py `view`): why it is told, who saved it, and when it was last saved
 *  or changed. */
export type MemoryTold = { id: string; category: string; content: string; why: string; saved_by: string | null; changed_at: number;
  last_used_at: number | null; use_count: number };
/** What a run of an agent would be told from memory if it started now, for the agent's page. */
export type MemoryView = { version: number | null; team: boolean; use: boolean; max_age_days: number | null; saved: number;
  left_out: Record<string, number>; told: MemoryTold[] };
/** Why a saved memory is not told to an agent, and why one is told (studio/memory.py LEFT_OUT, WHY). */
export const MEMORY_LEFT_OUT = ["old", "secret"] as const;
export const MEMORY_WHY = ["pinned", "matches"] as const;

/** What an agent does with memory, in one sentence: on its page, in an earlier version and at the end of the builder. */
export function memoryUseWords(use: MemoryUse, tr: Tr): string {
  if (!use.use) return tr("It runs without memory: its runs are told nothing of what this workspace saved.");
  return use.max_age_days === null
    ? tr("Its runs are told what this workspace saved as memory, where it bears on the task.")
    : tr("Its runs are told what this workspace saved as memory, where it bears on the task: only what somebody saved or changed in the last {n} days.", { n: use.max_age_days });
}

/** Why a memory is told, as the tag beside it. One that is told always is called what the Memory page calls it. */
export function memoryWhyWords(why: string, tr: Tr): string {
  return why === "pinned" ? tr("always included") : tr("bears on its task");
}

/** How many saved memories are not told, and why. */
export function memoryLeftOutWords(code: string, n: number, days: number | null, tr: Tr): string {
  switch (code) {
    case "old": return tr("Left out, since nobody has saved or changed them in the last {days} days: {n}.", { days: days ?? 0, n });
    case "secret": return tr("Left out, since they look like a secret: {n}. A person should correct or delete them on the Memory page.", { n });
    default: return tr("Left out: {n}.", { n });
  }
}

/** What an age the builder offers is called. */
export function memoryAgeWords(days: number | null, tr: Tr): string {
  return days === null ? tr("However old it is") : tr("Saved or changed in the last {n} days", { n: days });
}

/** What the page says where it lists no memory, or null where it lists some. */
export function memoryNothingWords(view: MemoryView, tr: Tr): string | null {
  if (view.team) return tr("A team asks no model and is told nothing from memory. Each of its agents has its own setting.");
  if (!view.use) return tr("This agent runs without memory.");
  if (view.told.length) return null;
  return view.saved ? tr("Nothing this workspace saved bears on its task.") : tr("This workspace has saved no memory yet.");
}

// ---- how an agent has done (studio/performance.py) -------------------------------------------------------------
/** How long something took over the times it happened: how many times, the median and the longest, in seconds. */
export type Span = { count: number; median: number | null; longest: number | null };
/** What the Desk counted of an agent's runs over a period. Every number is a count of rows it kept, but the cost,
 *  which is worked out (`estimated`). `accuracy` is always empty: nothing independent says what a result should
 *  have been, and what people decided is not that. */
export type Performance = {
  days: number; from: number; to: number; kind: "agent" | "team"; cut: boolean;
  runs: { started: number; done: number; failed: number; stopped: number; rejected: number; under_way: number; undecided: number;
    passed_over: number; waiting_to_try: number; tried_again: number; how: { schedule: number; manual: number; team: number } };
  decisions: {
    readings: { asked: number; approved_as_written: number; approved_after_changes: number; rejected: number; sent_back: number;
      closed: number; waiting: number };
    actions: { asked: number; approved: number; rejected: number; sent_back: number; closed: number; waiting: number };
    changes_asked: number; time_to_decide: Span };
  duration: Span;
  calls: { made: number; failed: number; refused: number; refused_names: string[]; runs_with: number; runs_with_exceptions: number };
  figures: { results: number; not_checked: number; all_found: number; with_not_found: number; with_from_memory: number };
  usage: { model_calls: number; tokens: Record<string, number> };
  cost: { by_currency: { currency: string; amount: number; runs: number }[]; priced_runs: number; unpriced_runs: number };
  errors: { what: string; code: boolean; count: number }[];
  accuracy: null; accuracy_why: string; estimated: string[];
  by_version: { version: number; started: number; done: number; failed: number; readings: number; approved_as_written: number;
    sent_back: number }[];
  previous: { started: number; done: number; failed: number; readings: number; approved_as_written: number };
  suggestions: Suggestion[];
};
/** Something the counts give a person reason to look at: a code, where to look, and the counts it rests on. */
export type Suggestion = { code: string; about: string; facts: { n?: number; of?: number; what?: string; coded?: boolean; names?: string[];
  hours?: number } };
/** The periods that can be asked for, in days; what a suggestion can be, and where it points (performance.py). */
export const PERFORMANCE_DAYS = [7, 30, 90] as const;
export const PERFORMANCE_SUGGESTIONS = ["sent_back", "same_error", "refused_calls", "figures_not_found", "passed_over", "nobody_decided",
  "slow_decisions"] as const;
export const PERFORMANCE_ABOUT = ["instructions", "schedule", "review", "runs"] as const;

/** A length of time in the largest unit that says it plainly, rounded to the nearest whole one. A unit is used
 *  from one and a half of it up, so that only a second can be one of something. */
export function spanWords(seconds: number, tr: Tr): string {
  if (seconds < 90) return Math.round(seconds) === 1 ? tr("1 second") : tr("{n} seconds", { n: Math.round(seconds) });
  if (seconds < 90 * 60) return tr("{n} minutes", { n: Math.round(seconds / 60) });
  if (seconds < 36 * 3600) return tr("{n} hours", { n: Math.round(seconds / 3600) });
  return tr("{n} days", { n: Math.round(seconds / 86400) });
}

/** How long something took over the times it happened, as a sentence: nothing where it never happened, the one
 *  time where it happened once, and otherwise the median and the longest. `what` says which of the two it is. */
export function tookWords(span: Span, what: "decisions" | "runs", tr: Tr): string | null {
  if (span.count < 1 || span.median === null || span.longest === null) return null;
  const median = spanWords(span.median, tr), longest = spanWords(span.longest, tr);
  if (what === "decisions") {
    return span.count === 1 ? tr("One decision, made {median} after it was asked.", { median })
      : tr("Half of the {n} decisions were made within {median} of being asked. The longest took {longest}.", { n: span.count, median, longest });
  }
  return span.count === 1 ? tr("One run ended. It took {median} from start to end, the time it waited for a person included.", { median })
    : tr("Half of the {n} runs that ended took {median} or less from start to end, the time they waited for a person included. The longest took {longest}.",
      { n: span.count, median, longest });
}

/** The same for the tests an estimate rests on. */
export function testsTookWords(span: Span, tr: Tr): string | null {
  if (span.count < 1 || span.median === null || span.longest === null) return null;
  const median = spanWords(span.median, tr), longest = spanWords(span.longest, tr);
  return span.count === 1 ? tr("The test took {median}.", { median })
    : tr("Half of the tests took {median} or less. The longest took {longest}.", { median, longest });
}

/** What ended more than one run the same way: the Studio's own reason in the reader's words where it gave one, the
 *  error's first words otherwise. */
export function repeatedErrorWords(e: { what: string; code: boolean }, tr: Tr): string {
  return (e.code && runReasonWords(e.what, tr)) || e.what;
}

/** What people decided about the results they read, as counts. Never a share and never a word for being right: a
 *  result approved as written is a result somebody approved. */
export function decisionsWords(r: Performance["decisions"]["readings"], tr: Tr): string {
  return tr("Approved as written: {a}. Approved after changes were asked: {b}. Rejected: {c}. Sent back and not read again: {d}. Closed without a decision: {e}. Waiting: {f}.",
    { a: r.approved_as_written, b: r.approved_after_changes, c: r.rejected, d: r.sent_back, e: r.closed, f: r.waiting });
}

/** Why no accuracy is shown, said wherever what people decided is shown. */
export function noAccuracyWords(tr: Tr): string {
  return tr("These are decisions people made, not a measure of how accurate the agent is. Nothing independent says what each result should have been, so the Desk states no accuracy. A result that was approved as written can still be wrong.");
}

/** What the model's calls cost, and that it is worked out and not a bill: one sentence for each currency a rate was
 *  entered in, one for the runs whose model had no rate, or that no cost can be stated at all. `{amount}` is left
 *  for the page to fill with the amount in its currency. */
export function costWords(cost: Performance["cost"], tr: Tr): { text: string; amount?: { amount: number; currency: string } }[] {
  const out: { text: string; amount?: { amount: number; currency: string } }[] = cost.by_currency.map((c) => ({
    text: tr("Worked out, not a bill: {amount}. It is the tokens of the runs whose model had a rate entered, at that rate. Runs it covers: {n}.", { n: c.runs }),
    amount: c }));
  if (cost.unpriced_runs > 0) {
    out.push({ text: out.length ? tr("Runs whose model had no rate entered, so that their cost is not stated: {n}.", { n: cost.unpriced_runs })
      : tr("No rate is entered for its model, so no cost is stated.") });
  }
  return out;
}

/** A suggestion as a sentence. It says what was counted and where to look, and never to take a control away. */
export function suggestionWords(s: Suggestion, tr: Tr): string {
  const f = s.facts;
  switch (s.code) {
    case "sent_back": return tr("{n} of the {of} results a person decided were sent back or rejected. Its rules may not say what its readers expect.", { n: f.n ?? 0, of: f.of ?? 0 });
    case "same_error": return tr("{n} runs ended the same way: {what}", { n: f.n ?? 0, what: repeatedErrorWords({ what: f.what || "", code: Boolean(f.coded) }, tr) });
    case "refused_calls": return tr("It asked {n} times for something that is not one of its abilities ({names}). Its rules may describe work it was not given the means for.", { n: f.n ?? 0, names: (f.names || []).join(", ") || "—" });
    case "figures_not_found": return tr("{n} of its {of} results held a figure found in nothing. Its rules may ask for a figure that none of its abilities reads.", { n: f.n ?? 0, of: f.of ?? 0 });
    case "passed_over": return tr("{n} times of its timetable did not run. The list of runs says why each was passed over.", { n: f.n ?? 0 });
    case "nobody_decided": return tr("{n} runs were ended with nothing delivered, because nobody decided in time.", { n: f.n ?? 0 });
    case "slow_decisions": return tr("Half of the {n} decisions took {hours} hours or more. A run waits for as long as nobody has decided.", { hours: f.hours ?? 0, n: f.n ?? 0 });
    default: return s.code;
  }
}

/** One event of a run, as a sentence. `{name}` and `{title}` are left for the page to fill. */
export function runEventWords(e: RunEvent, tr: Tr): string {
  switch (e.kind) {
    case "started":
      if (e.how === "team") return tr("Started as a step of a team's plan.");
      if (e.how === "try") return tr("Started again: try {n}.", { n: e.attempt || 2 });
      if (e.how === "timetable") return e.late ? tr("Started on its timetable, late.") : tr("Started on its timetable.");
      return e.by ? tr("Started by {name}.") : tr("Started by its owner.");
    case "called":
      // a call that went through is told by the ability's own title, which the engine gives in the reader's language
      return e.status === "ok" ? "{title}." : e.status === "refused" ? tr("{title}: not one of its abilities, so nothing ran.")
        : e.status === "rejected" ? tr("{title}: not done.") : tr("{title}: it failed.");
    case "asked": return e.what === "review" ? tr("It asked for its result to be read before delivery.")
      : e.what === "reading" ? tr("It asked for what its plan had produced so far to be read before it went on.")
        : e.what === "go_ahead" ? tr("It asked for a person's approval before its plan went on.")
          : e.what === "sending" ? tr("It asked for approval of a communication before sending it.")
            : tr("Asked for approval: {title}.");
    case "approved": return tr("{name} approved it.");
    case "rejected": return tr("{name} rejected it.");
    case "changes": return tr("{name} asked for changes.");
    case "closed": return runReasonWords(e.reason, tr) || tr("The approval was closed when the run ended.");
    case "result": return tr("It ended its work with a result.");
    case "held": return e.reason === "figures_not_checked"
      ? tr("The figures of its result could not be checked, so it waited to be read before delivery.")
      : tr("Its result held figures that were not found in what it read, so it waited to be read before delivery.");
    case "delivered": return tr("Delivered to the people it is for: {n}.", { n: e.count ?? 0 });
    case "retry": return tr("It will be tried again.");
    default:
      return e.status === "done" ? tr("Done.") : e.status === "failed" ? tr("It failed.") : e.status === "rejected"
        ? tr("Rejected: nothing was delivered.") : e.status === "skipped" ? tr("It did not run.") : tr("It was stopped.");
  }
}

/** How a call went, in a word. */
export function callSeenWords(status: string, tr: Tr): string {
  return status === "ok" ? tr("Done") : status === "refused" ? tr("Refused: not one of its abilities")
    : status === "rejected" ? tr("Not done") : tr("Failed");
}

/** Everything the feed says was done to an agent (activity.LIFECYCLE). */
export const LIFECYCLE = ["created", "changed", "restored", "switched_on", "paused", "resumed", "archived", "unarchived", "deleted",
  "reviewed", "run_stopped"] as const;
/** What the feed says was done to every agent of the workspace at once (activity.WORKSPACE). */
export const FEED_WORKSPACE = ["stopped", "lifted", "stopped_by_operator", "second_person_on", "second_person_off"] as const;

/** One line of the workspace's feed. `{name}` is the person, `{agent}` the agent, `{title}` an ability. */
export function feedWords(i: FeedItem, tr: Tr): string {
  if (i.kind === "run") {
    if (i.how === "team") return tr("{agent} ran as a step of a team's plan.");
    if (i.how === "try") return tr("{agent} was started again: try {n}.", { n: i.attempt || 2 });
    if (i.how === "timetable") return tr("{agent} ran on its timetable.");
    return i.by ? tr("{name} ran {agent}.") : tr("{agent} ran.");
  }
  if (i.kind === "approval") {
    return i.what === "review" ? tr("{agent} asked for its result to be read before delivery.")
      : i.what === "reading" ? tr("{agent} asked for what its plan had produced so far to be read before it went on.")
        : i.what === "go_ahead" ? tr("{agent} asked for a person's approval before its plan went on.")
          : i.what === "sending" ? tr("{agent} asked for approval of a communication before sending it.")
            : tr("{agent} asked for approval: {title}.");
  }
  if (i.kind === "workspace") {
    return i.did === "stopped" ? tr("{name} stopped every agent of this workspace.")
      : i.did === "lifted" ? tr("{name} lifted the stop. Agents run again from their next time.")
        : i.did === "stopped_by_operator" ? tr("The operator of this server stopped every agent, which ended what was under way here.")
          : i.did === "second_person_on" ? tr("{name} decided that this workspace asks for a second person.")
            : tr("{name} decided that this workspace no longer asks for a second person.");
  }
  switch (i.did) {
    case "created": return tr("{name} created {agent}.");
    case "changed": return tr("{name} saved a new version of {agent}.");
    case "restored": return tr("{name} brought back an earlier version of {agent}.");
    case "switched_on": return tr("{name} switched {agent} on.");
    case "paused": return tr("{name} paused {agent}.");
    case "resumed": return tr("{name} resumed {agent}.");
    case "archived": return tr("{name} put {agent} in the archive.");
    case "unarchived": return tr("{name} took {agent} out of the archive.");
    case "deleted": return tr("{name} deleted {agent}.");
    case "reviewed": return tr("{name} reviewed a version of {agent}.");
    default: return tr("{name} stopped a run of {agent}.");
  }
}

/** How an approval in the feed stands, in a word or two. `{name}` is who decided. */
export function approvalStandsWords(status: string, tr: Tr): string {
  switch (status) {
    case "pending": return tr("waiting for a decision");
    case "approved": case "executing": case "executed": return tr("approved by {name}");
    case "rejected": return tr("rejected by {name}");
    case "changes": return tr("{name} asked for changes");
    default: return tr("closed");
  }
}

// ---- what a workspace decides for all of its agents, and the stops (desk_engine/studio/governance.py) -----------
/** Why no agent of a workspace runs now: an admin stopped them all, or the server's operator did (schedule.STOPS). */
export const STOP_REASONS = ["workspace_stopped", "server_stopped"] as const;
export type StopReason = (typeof STOP_REASONS)[number];

/** The stops and the rule as every member reads them (`GET agent-governance`); `can` is whether this member may
 *  change them. The operator's stop is a setting of the server: no page lifts it. */
export type Governance = { stopped: boolean; stopped_by: string | null; stopped_at: number | null; note: string;
  server_stopped: boolean; second_person: boolean; run_days: number | null; deciders: number; can: { stop: boolean; decide: boolean } };
/** For how many days a workspace can keep its agents' runs, where it does not keep them for ever (retention.DAYS_MIN,
 *  retention.DAYS_MAX). */
export const RUN_DAYS_MIN = 30;
export const RUN_DAYS_MAX = 36500;
/** As long as the note left with a stop may be (governance.NOTE_CHARS). */
export const STOP_NOTE_CHARS = 200;
/** How many people who could be the second one a workspace needs before it can ask for one. */
export const SECOND_PERSON_NEEDS = 2;

/** The review of an agent's newest version: whether the workspace asks for one, whether it was given and by whom,
 *  and whether this reader may give it (an admin who is not the agent's owner). */
export type Review = { needed: boolean; reviewed: boolean; by: string | null; at: number | null; can: boolean };

/** What stops every agent, in a sentence for the page that meets the stop. */
export function stopWords(reason: StopReason, tr: Tr): string {
  return reason === "server_stopped" ? tr("The operator of this server has stopped every agent.")
    : tr("Every agent of this workspace is stopped.");
}

/** What an agent may do as things stand now (`GET agents/{id}/permissions`): worked out when asked, from the
 *  version that is at work (or the newest where none is) and from the workspace as it is. */
export type Permissions = {
  version: number; of: "active" | "newest";
  runs_as: { id: string; name: string | null; role: string | null; can_act: boolean };
  abilities: { id: string; title: string; kind: AbilityKind | null; state: string | null; needs_approval: boolean; sends_out: boolean }[];
  knowledge: { name: string; on: boolean }[];
  memory: MemoryUse | null;
  hears: { recipients: Recipients; channels: Channel[]; read_first: boolean };
  decides: Decides;
  limits: { steps_a_turn: number; run_seconds: number; test_seconds: number; team: TeamLimits | null };
  stops: { agent: boolean; workspace: boolean; server: boolean };
  review: Review;
};
/** Who decides what an agent asks approval for. */
export const DECIDES = ["owner_or_admin", "another_admin"] as const;
export type Decides = (typeof DECIDES)[number];

export function decidesWords(who: Decides, tr: Tr): string {
  return who === "another_admin" ? tr("An admin who is not its owner. Its owner can still reject.")
    : tr("Its owner or an admin of the workspace.");
}

/** Why an ability this agent was given cannot be used at this moment, said of the agent's owner and not of the
 *  reader; null when it can. */
export function abilityStandsWords(state: string | null, tr: Tr): string | null {
  if (state === null) return null;
  return state === "role_too_low" ? tr("Needs a higher role than its owner has") : reasonWords(state, tr);
}

/** One entry of an agent's history (`GET agents/{id}/history`): what the audit log holds of it. The log keeps none
 *  of an agent's words, so neither does an entry. */
export type HistoryItem = { at: number; action: string; by: { id: string; name: string | null } | null;
  detail: Record<string, unknown> | null };
/** What of the audit log an agent's history shows (governance.HISTORY_ACTIONS). */
export const HISTORY_ACTIONS = ["agent.create", "agent.update", "agent.restore", "agent.activate", "agent.pause", "agent.resume",
  "agent.archive", "agent.unarchive", "agent.run.stop", "agent.test.stop", "agent.export", "agent.version.review",
  "agent.run.keep", "agent.run.unkeep"] as const;

/** One entry in words. `{name}` is the person; the version is the entry's own. Null for an action this page has no
 *  words for, which is then shown by its name. */
export function historyWords(item: HistoryItem, tr: Tr): string | null {
  const n = typeof item.detail?.version === "number" ? item.detail.version : "?";
  switch (item.action) {
    case "agent.create": return tr("{name} created it.");
    case "agent.update": return tr("{name} saved version {n}.", { n });
    case "agent.restore": return tr("{name} brought back version {from} as version {n}.",
      { n, from: typeof item.detail?.restored_from === "number" ? item.detail.restored_from : "?" });
    case "agent.activate": return tr("{name} switched version {n} on.", { n });
    case "agent.pause": return tr("{name} paused it.");
    case "agent.resume": return tr("{name} resumed it.");
    case "agent.archive": return tr("{name} put it in the archive.");
    case "agent.unarchive": return tr("{name} took it out of the archive.");
    case "agent.run.stop": return tr("{name} stopped a run of it.");
    case "agent.test.stop": return tr("{name} stopped a test of it.");
    case "agent.export": return tr("{name} took version {n} out as a file.", { n });
    case "agent.version.review": return tr("{name} reviewed version {n}.", { n });
    case "agent.run.keep": return tr("{name} marked a run of it to keep.");
    case "agent.run.unkeep": return tr("{name} took the mark to keep off a run of it.");
    default: return null;
  }
}
