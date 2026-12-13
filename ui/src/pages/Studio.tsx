// Agent Studio: a section of its own beside Workflows. An agent is the assistant with a job: what it is responsible
// for, what it may read and do (its abilities), when it runs and who hears the result. The engine decides who may do
// what (docs/agent-studio); these pages show what it says and ask it again on every act.
import { type ReactNode } from "react";
import { ActivityPage } from "./studio/Activity";
import { AgentPage } from "./studio/Agent";
import { ApprovalsPage } from "./studio/Approvals";
import { Builder } from "./studio/Builder";
import { CatalogPage } from "./studio/Catalog";
import { AgentList } from "./studio/List";
import { RulesPage } from "./studio/Rules";

/** `#/agents`, `#/agents/new`, `#/agents/new-team`, `#/agents/{id}` (with `?run=` to open one run) and
 *  `#/agents/{id}/edit`; and the section's two other pages, `#/agents/approvals` (with `?approval=` to open one) and
 *  `#/agents/activity`, with `#/agents/catalog` and `#/agents/rules` (what the workspace decides for all of them). An agent's id is never one of those words: the engine makes it. A team is a record like an
 *  agent, read and changed on the same pages. */
export function StudioPage({ id, sub }: { id?: string; sub?: string }): ReactNode {
  if (!id) return <AgentList />;
  if (id === "new") return <Builder key="new" />;
  if (id === "new-team") return <Builder key="new-team" team />;
  if (id === "approvals") return <ApprovalsPage key={location.hash} />;
  if (id === "activity") return <ActivityPage />;
  if (id === "catalog") return <CatalogPage />;
  if (id === "rules") return <RulesPage />;
  if (sub === "edit") return <Builder key={id} id={id} />;
  return <AgentPage key={id} id={id} />;
}
