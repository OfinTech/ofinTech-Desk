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
export type When = { step: string; is: Outcome };
/** One step of a team's plan: an agent that does its work, or a person who reads what has been produced so far. */
export type TeamStep = { id: string; kind: "agent" | "review"; agent_id: string | null; title: string; needs: string[];
  when: When | null; on_error: "stop" | "continue"; retries: number };
export type TeamLimits = { calls: number; tokens: number; minutes: number };
export type TeamPlan = { steps: TeamStep[]; limits: TeamLimits };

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
  team?: TeamPlan;                               // a team: a plan of steps, and no work of its own
};

export type Problem = { field: string; code: string; message: string; name?: string };
export type AgentState = "draft" | "ready" | "active" | "paused" | "archived";
export type RunBrief = { id: string; status: string; started_at: number; finished_at: number | null };
export type Action = "edit" | "activate" | "pause" | "resume" | "archive" | "unarchive" | "delete" | "duplicate" | "run"
  | "stop" | "test" | "tests";

export type AgentSummary = {
  id: string; name: string; description: string; state: AgentState; kind: "agent" | "team";
  owner: { id: string; name: string | null };
  current_version: number; active_version: number | null; pending_changes: boolean;
  schedule: Schedule | null; next_run_at: number | null; last_run: RunBrief | null; problems_count: number;
  created_at: number; updated_at: number;
};
export type Agent = AgentSummary & { config: unknown; problems: Problem[]; can: Record<Action, boolean>;
  in_teams?: { id: string; name: string }[] };   // the teams whose newest plan names this agent

export type AbilityKind = "calculate" | "read" | "read_outside" | "create" | "write";
export type Ability = {
  id: string; title: string; group: string; group_title: string; description: string; kind: AbilityKind;
  needs_approval: boolean; sends_out: boolean; min_role: string; enabled: boolean;
  state?: string | null;   // why the person asking could not switch an agent on with it now; null when they could
};

// ---- the engine's limits (desk_engine/studio/config.py; engine/tests keeps the two the same) -------------------
export const LIMITS = {
  name: 120, description: 600, responsibility: 300, responsibilities: 12, instructions: 3000, abilities: 40,
  knowledge: 8, note: 300,
} as const;

/** What a team's plan may hold (config.py, teams.py), and what one run of it may use: the least, the most and what
 *  the engine takes when a plan says nothing (config.TeamLimits). engine/tests keeps all of them the same. */
export const TEAM_LIMITS = { steps: 12, needs: 6, title: 80, retries: 2, depth: 6, agents: 8, at_once: 3 } as const;
export const TEAM_RUN_LIMITS = { calls: [1, 400, 120], tokens: [10000, 5000000, 1500000], minutes: [5, 1440, 240] } as const;
export const OUTCOMES: Outcome[] = ["done", "failed", "exceptions", "no_exceptions", "figures_not_traced"];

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

/** A stored plan as the pages can use it, read as carefully as the rest of a stored document; null for an agent. */
export function readPlan(stored: unknown): TeamPlan | null {
  if (!stored || typeof stored !== "object" || !Array.isArray((stored as any).steps)) return null;
  const s = stored as Record<string, any>;
  const steps: TeamStep[] = s.steps.filter((x: unknown) => x && typeof x === "object" && typeof (x as any).id === "string").map((x: any) => ({
    id: x.id, kind: x.kind === "review" ? "review" : "agent", agent_id: x.kind !== "review" && typeof x.agent_id === "string" ? x.agent_id : null,
    title: text(x.title), needs: names(x.needs),
    when: x.when && typeof x.when.step === "string" && OUTCOMES.includes(x.when.is) ? { step: x.when.step, is: x.when.is } : null,
    on_error: x.on_error === "continue" ? "continue" : "stop",
    retries: within(x.retries, [0, TEAM_LIMITS.retries, 0]),
  }));
  return { steps, limits: { calls: within(s.limits?.calls, TEAM_RUN_LIMITS.calls), tokens: within(s.limits?.tokens, TEAM_RUN_LIMITS.tokens),
    minutes: within(s.limits?.minutes, TEAM_RUN_LIMITS.minutes) } };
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
  return {
    schema_version: 1, name: text(s.name), description: text(s.description), responsibilities: names(s.responsibilities),
    instructions: text(s.instructions), abilities: names(s.abilities), knowledge: names(s.knowledge), schedule,
    output: { recipients, channels: channels.length ? channels : ["in_app"] },
    review: { before_delivery: typeof s.review?.before_delivery === "boolean" ? s.review.before_delivery : null },
    ...(team ? { team } : {}),
  };
}

/** What is sent when the person saves: their words with the edges trimmed and the empty rows of the form left out.
 *  The engine cleans and checks them again; this only keeps an untouched row from being sent as a responsibility. */
export function toSave(draft: AgentConfig): AgentConfig {
  const { team, ...rest } = draft;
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
  if (!team) return out;
  // a team has a plan and nothing else to do: the engine refuses a team with work of its own
  const ids = new Set(team.steps.map((s) => s.id));
  return {
    ...out, responsibilities: [], instructions: "", abilities: [], knowledge: [],
    team: {
      steps: team.steps.map((s) => ({
        id: s.id, kind: s.kind, agent_id: s.kind === "agent" ? s.agent_id : null, title: s.title.trim().split(/\s+/).join(" "),
        needs: [...new Set(s.needs)].filter((n) => ids.has(n) && n !== s.id),
        when: s.when && ids.has(s.when.step) ? { step: s.when.step, is: s.when.is } : null,
        on_error: s.kind === "agent" ? s.on_error : "stop", retries: s.kind === "agent" ? s.retries : 0,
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
  "cancelled", "undecided", "cannot_start", "missing_data", "agent_changed", "recipients_changed", "data_changed",
  "content_changed", "unverifiable", "team_ended", "team_step_failed", "team_limit_calls", "team_limit_budget",
  "team_limit_time", "team_path"] as const;

/** Why the Studio passed a time over or ended a run, said to a person; null for a reason this page has no words
 *  for, where the engine's own sentence is shown. */
export function runReasonWords(reason: string | null | undefined, tr: Tr): string | null {
  switch (reason) {
    case "busy": return tr("Its last run was still under way when this one was due, so it did not start.");
    case "owner_cannot_act": return tr("Its owner can no longer act in this workspace, so it did not go on.");
    case "missed": return tr("The Desk could not start it on time, and its timetable says to leave such a run out.");
    case "superseded": return tr("A newer run started before this try's time came, so it was not made.");
    case "not_active": return tr("The agent was paused, put in the archive or switched off, so it did not go on.");
    case "deleted": return tr("The agent was deleted, so it did not go on.");
    case "deadline": return tr("It had not finished a day after it started, so it was ended.");
    case "cancelled": return tr("A person stopped it.");
    case "undecided": return tr("Nobody decided on it in time, so it was ended.");
    case "cannot_start": return tr("It could not start. Its owner and the workspace's admins can read why.");
    case "missing_data": return tr("Something it reads or connects to was missing when its time came, so it did not run. What is missing now is listed on the agent's page.");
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
    default: return null;
  }
}

/** The same for a test, which has an hour and not a day. */
export function testReasonWords(reason: string | null | undefined, tr: Tr): string | null {
  return reason === "deadline" ? tr("The test had not finished an hour after it started, so it was ended.") : runReasonWords(reason, tr);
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
  "team_condition_not_before", "team_unreachable", "team_no_agent_step", "team_agent_missing", "team_agent_is_a_team",
  "team_agent_not_active", "team_agent_not_yours", "team_step_no_agent"] as const;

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
    case "team_no_agent_step": return tr("Add at least one step that an agent does.");
    case "team_step_no_agent": return tr("Choose the agent that does “{name}”.", { name });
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
  if ([c.name, c.description, c.instructions, ...c.responsibilities].some((w) => w.includes("{{"))) add("words", "placeholder");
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
    case "agent_not_compilable": return tr("This agent cannot be turned into steps the Desk can run. Shorten its words and save again.");
    case "agent_running": return tr("This agent is already running. Wait for that run to end, or stop it.");
    case "agent_missing_data": return tr("This agent cannot run now: something it reads or connects to is missing. What is missing is listed on this page.");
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
    case "test_team": return tr("A team has no test of its own. Test each of its agents.");
    default:
      // an approval that no longer stands is refused with the reason its run ended for
      return code.startsWith("approval_") ? runReasonWords(code.slice("approval_".length), tr) : null;
  }
}

// ---- a draft proposed from a sentence, or opened from a template (desk_engine/studio/propose.py, templates.py) --
export type Question = { code: string; step: number; names?: string[]; count?: number };
export type Proposal = { config: unknown; questions: Question[]; ignored: string[]; source: "model" | "rules" | "template";
  why_rules: string | null; template?: string };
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
    default: return q.code;
  }
}

/** Why the form was filled in by plain rules and not by a model. */
export function rulesWords(why: string | null, tr: Tr): string {
  return why === "no_model" || why === "no_api_key" ? tr("No model is set up, so your sentence was sorted into the form by plain rules.")
    : why === "sealed" ? tr("This workspace keeps its data inside the organization and its model is outside it, so your sentence was sent nowhere. It was sorted into the form by plain rules.")
      : tr("The model did not answer in a form the Desk could read, so your sentence was sorted into the form by plain rules.");
}

/** The steps of an agent's run, by the id the engine gives each. */
export const STEP_WORDS: Record<string, string> = {
  work: N("The agent does the work"), review: N("A person reads the result first"), deliver: N("The result is delivered"),
};
/** The first step of a team's run, which is its plan. */
export const PLAN_STEP_WORDS = N("Its agents carry out the plan");

// ---- a team's plan, and a run of it (desk_engine/studio/teams.py) -----------------------------------------------
/** How a step of a plan stands in a run. No word of any result is part of it. */
export type TeamStepRun = { id: string; kind: "agent" | "review"; title: string; agent_id: string | null; agent_name: string | null;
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
    case "asking": return tr("waits to be read");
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

/** A condition as a sentence. `{name}` is left for the page to fill with the step it is about. */
export function whenWords(when: When, tr: Tr): string {
  switch (when.is) {
    case "done": return tr("Only if “{name}” finished.");
    case "failed": return tr("Only if “{name}” did not finish.");
    case "exceptions": return tr("Only if a call of “{name}” failed or was refused.");
    case "no_exceptions": return tr("Only if no call of “{name}” failed or was refused.");
    default: return tr("Only if “{name}” wrote a figure that was not found in what it read.");
  }
}

/** The name a step goes by: its own title, the name of its agent, or its place in the plan. */
export function stepName(step: { id: string; kind: string; title: string; agent_id: string | null }, index: number,
  agentNames: Map<string, string>, tr: Tr): string {
  return step.title || (step.agent_id && agentNames.get(step.agent_id)) || (step.kind === "review"
    ? tr("Reading {n}", { n: index + 1 }) : tr("Step {n}", { n: index + 1 }));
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

/** What the form can already see is wrong with a team, before anything is sent: the same questions the engine asks
 *  of a plan and of the agents it names (teams.plan_problems, teams.live_problems). The engine's check is the one
 *  that counts. `agents` are the workspace's agents as the list gives them; `me` is who the team belongs to. */
export function teamProblems(draft: AgentConfig, agents: AgentSummary[], me: string | undefined): Problem[] {
  const out: Problem[] = [];
  const add = (code: string, name?: string, field = "team") => out.push({ field, code, message: "", ...(name ? { name } : {}) });
  const c = toSave(draft);
  const steps = c.team?.steps || [];
  if (!c.name) add("no_name", undefined, "name");
  if ([c.name, c.description, ...steps.map((s) => s.title)].some((w) => w.includes("{{"))) add("placeholder", undefined, "words");
  if (!steps.some((s) => s.kind === "agent")) add("team_no_agent_step");
  const known = new Map(agents.map((a) => [a.id, a]));
  const ids = new Set(steps.map((s) => s.id));
  for (const s of draft.team?.steps || []) {
    // asked of the draft as it is typed: what `toSave` would drop (a step that is gone) is said, not dropped in silence
    if (s.needs.some((n) => !ids.has(n) || n === s.id) || (s.when && !ids.has(s.when.step))) add("team_unknown_step", s.id);
    if (s.kind === "review") { if (!s.needs.length) add("team_reading_needs_nothing", s.id); continue; }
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
  else for (const s of steps) if (s.when && !stepsBefore(steps, s.id)?.has(s.when.step)) add("team_condition_not_before", s.id);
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
export type TestReport = TestRow & { result: string | null; calls: TestCall[]; held: TestCall[]; at_once: TestCall[];
  not_read: TestCall[]; refused: TestCall[]; errors: TestCall[]; unused: Named[]; left_out: (Named & { reason: string })[];
  not_today: Named[]; figures: { in_result: number; not_traced: string[] } | null; firmness: Firmness[] | null;
  cost: { model: string | null; model_calls: number; money: { amount: number; currency: string } | null;
    tokens: { input_tokens: number; output_tokens: number; cache_read: number; cache_write: number } }; limits: string[] };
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
export type Figures = { in_result: number; not_traced: string[]; not_traced_count?: number };
/** An approval as its reader may see it. Everything after `hidden` is there for those who decide it, and only them. */
export type ApprovalCard = {
  id: string; status: string; kind: "review" | "action"; created_at: number; expires_at: number | null; expired: boolean;
  decided_at: number | null;
  agent: { id: string; name: string | null; version: number | null; owner: { id: string; name: string } | null; deleted: boolean };
  run_id: string; action: { name: string | null; title: string | null; does: string };
  needs: { who: string; fresh: boolean }; round: number; rounds: number; void: string | null; sent_back: boolean;
  run: { status: string; reason: string | null };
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
  "messages_member", "prepares_draft", "sends_email"] as const;

/** What happens when this is approved. `n` is how many people or addresses it reaches. */
export function consequenceWords(does: string, n: number, tr: Tr): string {
  switch (does) {
    case "delivers": return tr("Approving delivers the result to the members named below: {n}.", { n });
    case "continues": return tr("Approving lets the plan go on to the steps that wait for this reading. Nothing is delivered by it.");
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
  inputs?: { version: number | null; today: string | null; abilities: { name: string; title: string }[] };
  exceptions?: CallSeen[]; error?: string | null; reason?: string | null; duration?: number | null;
  usage?: { model: string | null; model_calls: number; tokens: Record<string, number>; money: { amount: number; currency: string } | null } };
export type FeedItem = { at: number; kind: "run" | "approval" | "agent"; agent: { id: string | null; name: string | null; deleted: boolean };
  run_id?: string; approval_id?: string; status?: string; reason?: string | null; how?: string; attempt?: number;
  late?: number | null; finished_at?: number | null; by?: string | null; what?: string; title?: string | null;
  void?: string | null; did?: string };

/** What an approval was asked for, as a run's account and the feed tell it (activity.ASKED): a result read before
 *  it is delivered, a reading in the middle of a team's plan, or an action the agent proposed. */
export const ASKED_FOR = ["review", "reading", "action"] as const;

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
    return { text: tr("Figures in the result: {n}. Each was found in what its abilities answered.", { n: found.in_result }), warn: false, list: "" };
  }
  const more = (found.not_traced_count ?? found.not_traced.length) - found.not_traced.length;
  return { text: tr("Figures in the result: {n}. Not found in anything its abilities answered: {list}.", { n: found.in_result }), warn: true,
    list: found.not_traced.join(", ") + (more > 0 ? ` (+${more})` : "") };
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
  "run_stopped"] as const;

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
        : tr("{agent} asked for approval: {title}.");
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
