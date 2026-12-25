// Agent Studio: the catalog. What a person can start from, as it was shipped with this Desk: the templates it was
// built with and the files of its catalog folder, shown alike. Nothing is fetched from anywhere. Every member reads
// it; an editor opens an entry in the builder, where nothing is saved until they save.
import { useState, type ReactNode } from "react";
import { get } from "../../lib/api";
import { can, useApp, wsPath } from "../../lib/app";
import { formatLocale } from "../../lib/format";
import { lang, tr } from "../../lib/i18n";
import { Empty, ErrorBox, Field, Loading, PageHead, go, useLoad } from "../../components/ui";
import {
  CATALOG_SOURCES, KIND_WORDS, LANGUAGE_NAMES, catalogCounts, catalogShown, catalogSourceWords, categoryWords, listed, scheduleWords,
  signatureWords, type Catalog, type CatalogEntry, type CatalogFilter,
} from "../../lib/studio";

export function CatalogPage(): ReactNode {
  const { ws } = useApp();
  const loaded = useLoad(() => get<Catalog>(wsPath(ws, `/agent-catalog?lang=${lang()}`)), [ws.id]);
  const [filter, setFilter] = useState<CatalogFilter>({ text: "", category: "", source: "" });
  const [open, setOpen] = useState<string | null>(null);          // the entry whose words are shown in full
  const editor = can(ws, "editor");
  const entries = loaded.data?.entries || [];
  const categories = loaded.data?.categories || [];
  const shown = catalogShown(entries, filter, tr);
  const counts = catalogCounts(entries);

  return (
    <div className="page studio">
      <nav className="crumbs" aria-label={tr("You are here")}>
        <span className="crumb"><a href="#/agents">{tr("Agent Studio")}</a></span>
        <span className="crumb"><span className="crumb-sep" aria-hidden="true">›</span><span aria-current="page">{tr("Catalog")}</span></span>
      </nav>
      <PageHead title={tr("Catalog")}
        sub={tr("Agents to start from, as they were shipped with this Desk. Nothing here is fetched from anywhere. Using one fills in the builder: nothing is saved until you save, and nothing runs until you switch it on.")} />
      <ErrorBox error={loaded.error} />
      {loaded.loading ? <Loading /> : (
        <>
          <div className="panel panel-pad studio-catalog-filters">
            <Field label={tr("Search the catalog")}>
              <input className="input" type="search" value={filter.text} dir="auto" onChange={(e) => setFilter({ ...filter, text: e.target.value })} />
            </Field>
            <Field label={tr("Category")}>
              <select className="select" value={filter.category} onChange={(e) => setFilter({ ...filter, category: e.target.value })}>
                <option value="">{tr("All categories")} ({entries.length})</option>
                {categories.map((c) => <option key={c} value={c}>{categoryWords(c, tr)} ({counts[c] || 0})</option>)}
              </select>
            </Field>
            <Field label={tr("Where it is from")}>
              <select className="select" value={filter.source} onChange={(e) => setFilter({ ...filter, source: e.target.value })}>
                <option value="">{tr("Anywhere")}</option>
                {CATALOG_SOURCES.map((s) => <option key={s} value={s}>{s === "built_in" ? tr("Written with the Desk") : tr("A file of the catalog folder")}</option>)}
              </select>
            </Field>
          </div>
          <p className="small muted" role="status" style={{ margin: "0 0 8px" }}>{tr("Shown: {n} of {total}.", { n: shown.length, total: entries.length })}</p>
          {shown.length === 0 ? (
            <div className="panel"><Empty title={tr("Nothing in the catalog fits")}>{tr("Type fewer words, or choose another category.")}</Empty></div>
          ) : (
            <ul className="studio-catalog">
              {shown.map((e) => <li key={e.id} className="panel panel-pad">
                <Entry entry={e} open={open === e.id} onOpen={() => setOpen(open === e.id ? null : e.id)} editor={editor} /></li>)}
            </ul>
          )}
        </>
      )}
    </div>
  );
}

/** One entry: what it is for, who it says published it, and what it would be allowed to read, before anybody uses it. */
function Entry({ entry: e, open, onOpen, editor }: { entry: CatalogEntry; open: boolean; onOpen: () => void; editor: boolean }): ReactNode {
  const more = e.abilities.filter((a) => a.kind !== "read" && a.kind !== "calculate");
  return (
    <article aria-labelledby={`catalog-${e.id}`}>
      <div className="spread">
        <h2 className="h3" id={`catalog-${e.id}`} style={{ margin: 0 }}><bdi>{e.name}</bdi></h2>
        <span className="tag">{categoryWords(e.category, tr)}</span>
      </div>
      <p className="small" style={{ margin: "6px 0" }}>{e.description}</p>
      <p className="xs muted" style={{ margin: 0 }}>
        {tr("By {publisher}, version {version}.", { publisher: e.publisher, version: e.version })}{" "}
        {signatureWords(e.signature, e.publisher, tr)}.{" "}{catalogSourceWords(e.source, tr)}
      </p>
      <p className="xs muted" style={{ margin: "2px 0 6px" }}>
        {tr("Written in: {languages}.", { languages: listed(e.languages.map((l) => LANGUAGE_NAMES[l] || l), formatLocale()) })}{" "}
        {scheduleWords(e.schedule, tr, formatLocale())}
      </p>
      <div className="xs">
        <span className="muted">{tr("What it names, and what each one does")}</span>
        <ul className="studio-catalog-abilities">
          {e.abilities.map((a) => <li key={a.id}>{a.title} <span className="tag">{tr(KIND_WORDS[a.kind])}</span></li>)}
        </ul>
      </div>
      <p className="xs muted" style={{ margin: "4px 0" }}>
        {more.length > 0
          ? tr("Only what reads this workspace's own data or calculates arrives ticked. The others it names are listed for you to tick or not: {n}.", { n: more.length })
          : tr("Each of these reads or calculates. What arrives ticked is still decided for you, here, when you use it.")}
      </p>
      {e.unknown.length > 0 && <p className="xs neg" style={{ margin: "4px 0" }}>
        {tr("It names what this Desk has no ability for, which is left out: {names}.", { names: listed(e.unknown, formatLocale()) })}</p>}
      {open && (
        <div className="studio-catalog-words">
          <h3>{tr("What it is responsible for")}</h3>
          <ul>{e.responsibilities.map((r, i) => <li key={i} dir="auto">{r}</li>)}</ul>
          <h3>{tr("The rules it works by")}</h3>
          <ul>{e.instructions.split("\n").filter(Boolean).map((r, i) => <li key={i} dir="auto">{r}</li>)}</ul>
          {e.knowledge.length > 0 && <p className="xs muted">{tr("Skills it follows: {names}.", { names: listed(e.knowledge, formatLocale()) })}</p>}
        </div>
      )}
      <div className="row wrap" style={{ marginTop: 8 }}>
        <button className="btn small" aria-expanded={open} onClick={onOpen} aria-label={`${open ? tr("Hide its words") : tr("Read its words")}: ${e.name}`}>
          {open ? tr("Hide its words") : tr("Read its words")}</button>
        {editor && <button className="btn small primary" onClick={() => go(`agents/new?catalog=${e.id}`)}
          aria-label={`${tr("Use")}: ${e.name}`}>{tr("Use")}</button>}
      </div>
    </article>
  );
}
