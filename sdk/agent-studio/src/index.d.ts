// Types of an OfinTech Desk agent's file (format "ofintech-desk-agent", version 1).

export declare const FORMAT: "ofintech-desk-agent";
export declare const FORMAT_VERSION: 1;
export declare const SCHEMA_VERSION: 1;
export declare const SUFFIX: ".agent.json";
export declare const FILE_CHARS: number;
export declare const TOP: readonly string[];
export declare const CARRIED: readonly string[];
export declare const TIMETABLE: readonly string[];
export declare const WORDS: readonly string[];
export declare const LANGUAGES: readonly Language[];
export declare const CATEGORIES: readonly Category[];
export declare const REFUSALS: readonly Refusal[];
export declare const LIMITS: Readonly<Record<"name" | "description" | "responsibility" | "responsibilities" | "instructions" | "abilities"
  | "knowledge" | "cron" | "memoryDays" | "publisher", number>>;

export type Language = "en" | "ar" | "es" | "fr";
export type Category = "accounting" | "accounts_payable" | "accounts_receivable" | "treasury" | "reconciliation"
  | "financial_planning" | "financial_reporting" | "expense_management" | "month_end_closing" | "industry_specific";
export type Refusal = "agent_file_not_one" | "agent_file_newer" | "agent_file_large" | "agent_file_fields" | "agent_file_team"
  | "agent_file_invalid";

/** When the agent runs: when a person starts it, or on a timetable read on the clock of the workspace it is in. */
export type Schedule = { type: "manual" } | { type: "schedule"; cron: string; missed?: "run" | "skip" };

/** The part of an agent's configuration a file carries. */
export interface AgentFileConfig {
  schema_version: 1;
  name: string;
  description?: string;
  responsibilities?: string[];
  instructions?: string;
  /** Abilities by the name the Desk's registry gives them. Only those that read or calculate arrive ticked. */
  abilities?: string[];
  /** Built-in skills it follows, by name. */
  knowledge?: string[];
  schedule?: Schedule;
  memory?: { use?: boolean; max_age_days?: number | null };
}

/** What a file says of itself in a catalog. All of it is the file's own word; nothing is signed. */
export interface About {
  id: string;
  version: string;
  category: Category;
  publisher: string;
  language?: Language;
}

export type Translation = Pick<AgentFileConfig, "name" | "description" | "responsibilities" | "instructions">;

export interface AgentFile {
  format: "ofintech-desk-agent";
  format_version: 1;
  config: AgentFileConfig;
  about?: About;
  translations?: Partial<Record<Language, Translation>>;
}

export interface Checked {
  ok: boolean;
  /** The reason the Desk would give for the first thing wrong, or null. */
  code: Refusal | null;
  problems: { field: string; message: string }[];
}

export declare function checkAgentFile(document: unknown): Checked;
export declare function fileName(name: string): string;
