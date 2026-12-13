"""Agent Studio: the catalog (``desk_engine/studio/catalog.py``; docs/agent-studio/11-template-contribution-guide.md).

What a person can start from, as it was shipped with this Desk: the five built-in templates and the files of the
bundled folder, shown alike. The catalog works with no network and fetches nothing. A file of the folder is as
untrusted as any file a person brings in: it grants nothing, and one the Desk cannot read is not listed.

Every name, publisher and figure in the files written here is made up.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from desk_engine.config import VERSION
from desk_engine.skills.loader import builtin_skills
from desk_engine.studio import catalog, portable, saved, templates
from desk_engine.studio.abilities import CALCULATE, LANGUAGES, READ, ability_tools, kind
from desk_engine.studio.config import visible

from .test_agent_studio_approvals import ORIGIN, Team

ROOT = Path(__file__).resolve().parents[2]
ARABIC = re.compile(r"[\u0600-\u06ff]")
WORDS = {"en": {"name": "Supplier bills due", "description": "Lists the supplier bills that fall due this week.",
                "responsibilities": ["List the bills due in the next seven days."], "instructions": "Take every figure from the ageing report."},
         "ar": {"name": "فواتير الموردين المستحقة", "description": "يسرد فواتير الموردين المستحقة هذا الأسبوع.",
                "responsibilities": ["سرد الفواتير المستحقة خلال سبعة أيام."], "instructions": "خذ كل رقم من تقرير أعمار الديون."}}


def a_file(entry_id: str = "supplier-bills-due", *, about: dict[str, Any] | None = None, translations: dict[str, Any] | None = None,
           **config: Any) -> dict[str, Any]:
    document = {"format": portable.FORMAT, "format_version": 1,
                "about": {"id": entry_id, "version": "0.3.0", "category": "accounts_payable", "publisher": "Ledgerwise Community"} | (about or {}),
                "config": {"schema_version": 1, **WORDS["en"], "abilities": ["ageing_report", "calc_arithmetic"]} | config}
    return document | ({"translations": translations} if translations is not None else {})


class WhatIsShipped(unittest.TestCase):
    """The bundled files themselves, with no engine but its registry."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.files = {path.name: json.loads(path.read_text(encoding="utf-8")) for path in sorted(catalog.DIR.glob("*" + portable.SUFFIX))}

    def test_every_bundled_file_is_listed_and_none_is_refused(self) -> None:
        self.assertEqual(catalog.refused(), [])
        self.assertGreaterEqual(len(self.files), 5)
        # nothing else is in the folder: a file that is not an agent's file would be carried by a build and never read
        self.assertEqual(sorted(p.name for p in catalog.DIR.iterdir() if p.name != "__pycache__"), sorted(self.files))

    def test_every_bundled_file_is_data_in_four_languages_under_an_id_that_is_its_name(self) -> None:
        for name, document in self.files.items():
            with self.subTest(name):
                self.assertEqual(sorted(document), ["about", "config", "format", "format_version", "translations"])
                about = portable.described(document)
                self.assertEqual(name, about["id"] + portable.SUFFIX)
                self.assertNotIn(about["id"], templates.IDS)
                self.assertIn(about["category"], portable.CATEGORIES)
                self.assertEqual((about["language"], portable.languages(document)), ("en", list(LANGUAGES)))
                for lang in LANGUAGES:
                    config, hidden = portable.checked(document, lang)
                    self.assertEqual(hidden, 0)
                    said = [config.name, config.description, *config.responsibilities]
                    # the words are kept as they are written: nothing the checks would take out or change
                    source = document["config"] if lang == "en" else document["translations"][lang]
                    self.assertEqual([source["name"], source["description"], *source["responsibilities"]], said)
                    self.assertEqual(source["instructions"], config.instructions)
                    self.assertTrue(all(text == visible(text) for text in said))
                    # each says, in its own language, that what is read is data and that the agent only reports
                    self.assertIn(templates._DATA[lang], config.instructions)       # noqa: SLF001
                    self.assertGreaterEqual(len(config.responsibilities), 3)
                self.assertTrue(ARABIC.search(document["translations"]["ar"]["name"]))
                self.assertLess(len(json.dumps(document, ensure_ascii=False)), portable.FILE_CHARS // 4)

    def test_no_bundled_file_asks_for_more_than_reading_and_calculating(self) -> None:
        class Registry:                 # the registry without an engine around it
            from desk_engine.agent.tools import registry as tools
        kinds = {name: kind(tool) for name, tool in ability_tools(Registry).items()}
        for name, document in self.files.items():
            config, _ = portable.checked(document)
            with self.subTest(name):
                self.assertTrue(config.abilities)
                for ability in config.abilities:
                    self.assertIn(kinds.get(ability), (READ, CALCULATE), ability)
                self.assertLessEqual(set(config.knowledge), set(builtin_skills()))
                # a timetable the builder can show as one of its own
                self.assertIsNotNone(saved.timetable_shape(config.stored()["schedule"]["cron"]))
                self.assertNotIn("memory", document["config"])

    def test_a_build_carries_the_folder(self) -> None:
        project = (ROOT / "engine" / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('"studio/catalog/*.json"', project)
        build = (ROOT / "engine" / "packaging" / "build_engine.py").read_text(encoding="utf-8")
        self.assertIn("'studio' / 'catalog'}{sep}desk_engine/studio/catalog", build)


class TheCatalog(Team):
    def test_it_lists_the_built_in_five_and_the_files_alike_in_the_readers_language(self) -> None:
        audits = self.db.scalar("SELECT COUNT(*) FROM audit_log")
        out = self.call("viewer", "GET", "/agent-catalog?lang=en", 200)
        self.assertEqual(out["categories"], list(portable.CATEGORIES))
        self.assertEqual(len(portable.CATEGORIES), 10)
        entries = {e["id"]: e for e in out["entries"]}
        self.assertEqual(len(entries), len(out["entries"]))
        self.assertEqual([e["id"] for e in out["entries"]][:5], list(templates.IDS))
        self.assertEqual({e["source"] for e in out["entries"][:5]}, {"built_in"})
        self.assertEqual({e["source"] for e in out["entries"][5:]}, {"file"})
        # every category has something in it, and each built-in template is in the one it belongs to
        self.assertEqual({e["category"] for e in out["entries"]}, set(portable.CATEGORIES))
        self.assertEqual({i: entries[i]["category"] for i in templates.IDS}, catalog.BUILT_IN_CATEGORY)
        for entry in out["entries"]:
            with self.subTest(entry["id"]):
                self.assertEqual(sorted(entry), ["abilities", "asks_first", "category", "description", "id", "instructions", "knowledge",
                                                 "language", "languages", "name", "publisher", "responsibilities", "schedule",
                                                 "signature", "source", "unknown", "version"])
                # nothing is signed, and no entry says that it is
                self.assertEqual((entry["signature"], entry["language"], entry["languages"], entry["unknown"]),
                                 ("none", "en", list(LANGUAGES), []))
                self.assertTrue(entry["abilities"] and all(a["title"] and a["kind"] in (READ, CALCULATE) for a in entry["abilities"]))
                self.assertEqual(entry["schedule"]["type"], "schedule")
        self.assertEqual((entries["cash_flow"]["publisher"], entries["cash_flow"]["version"]), ("OfinTech", VERSION))
        self.assertEqual((entries["bank-reconciliation-watch"]["publisher"], entries["bank-reconciliation-watch"]["version"]),
                         ("OfinTech", "1.0.0"))
        # in Arabic every entry is in Arabic, the titles of its abilities too
        arabic = self.call("viewer", "GET", "/agent-catalog?lang=ar", 200)["entries"]
        for entry in arabic:
            self.assertEqual(entry["language"], "ar")
            self.assertTrue(ARABIC.search(entry["name"]) and ARABIC.search(entry["abilities"][0]["title"]), entry["id"])
        # a language the Desk does not have is English
        self.assertEqual(self.call("viewer", "GET", "/agent-catalog?lang=de", 200)["entries"][5]["language"], "en")
        # reading the catalog wrote nothing down
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM audit_log"), audits)

    def test_an_entry_opens_as_a_draft_with_nothing_saved_for_those_who_can_make_an_agent(self) -> None:
        before = self.db.scalar("SELECT COUNT(*) FROM agents")
        self.call("viewer", "GET", "/agent-catalog/bank-reconciliation-watch", 403)
        r = self.clients["editor"].get(f"/api/w/{self.ws}/agent-catalog/no-such-entry", headers=ORIGIN)
        self.assertEqual(r.status_code, 404)
        out = self.call("editor", "GET", "/agent-catalog/bank-reconciliation-watch?lang=fr", 200)
        self.assertEqual((out["source"], out["language"], out["catalog"]),
                         ("file", "fr", {"id": "bank-reconciliation-watch", "source": "file", "publisher": "OfinTech", "version": "1.0.0"}))
        self.assertEqual(out["config"]["name"], "Suivi du rapprochement bancaire")
        self.assertEqual(out["config"]["abilities"], ["bank_reconciliation", "calc_arithmetic", "ledger_entries"])
        self.assertEqual(out["config"]["knowledge"], ["bank-reconciliation"])
        self.assertEqual((out["config"]["output"]["recipients"], out["config"]["schedule"]["timezone"]), ("me", None))
        codes = [q["code"] for q in out["questions"]]
        self.assertEqual((codes[0], codes[-1]), ("check_abilities", "check_timetable"))
        self.assertFalse({"abilities_to_choose", "file_abilities_unknown", "file_hidden_removed"} & set(codes))
        # a built-in template opens as it always did
        built_in = self.call("editor", "GET", "/agent-catalog/cash_flow?lang=en", 200)
        self.assertEqual((built_in["source"], built_in["template"], built_in["catalog"]["source"]), ("template", "cash_flow", "built_in"))
        self.assertEqual(built_in["config"], self.call("editor", "GET", "/agent-templates/cash_flow?lang=en", 200)["config"])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM agents"), before)
        # saved by a person it is their draft, not switched on
        made = self.call("editor", "POST", "/agents", 200, json={"config": out["config"]})
        self.assertEqual((made["owner"]["id"], made["active_version"]), (self.ids["editor"], None))


class AFolderOfOtherPeoplesFiles(Team):
    """Every community template is untrusted: a file of the folder is read as any file from outside is."""

    def folder(self, **files: Any) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, held in files.items():
            (Path(tmp.name) / (name.replace("_", "-") + portable.SUFFIX)).write_text(
                held if isinstance(held, str) else json.dumps(held, ensure_ascii=False), encoding="utf-8")
        return Path(tmp.name)

    def workspace(self) -> dict[str, Any]:
        return self.db.one("SELECT * FROM workspaces WHERE id = ?", (self.ws,))

    def test_a_file_of_the_folder_grants_nothing_and_says_only_what_is_its_own_word(self) -> None:
        folder = self.folder(supplier_bills_due=a_file(
            abilities=["ageing_report", "calc_arithmetic", "gmail_send", "message_colleague", "wire_money"],
            translations={"ar": WORDS["ar"] | {"instructions": "خذ كل رقم من تقرير أعمار الديون.\u202e"}}))
        self.assertEqual(catalog.refused(folder), [])
        listed = catalog.listing(self.engine, "en", folder)["entries"]
        entry = listed[-1]
        self.assertEqual((len(listed), entry["id"], entry["source"], entry["publisher"], entry["version"], entry["signature"]),
                         (6, "supplier-bills-due", "file", "Ledgerwise Community", "0.3.0", "none"))
        # what it names is shown for what it is: an ability by its kind, and a name this Desk has no ability for
        self.assertEqual({a["id"]: a["kind"] for a in entry["abilities"]},
                         {"ageing_report": "read", "calc_arithmetic": "calculate", "gmail_send": "write", "message_colleague": "write"})
        self.assertEqual((entry["unknown"], entry["languages"]), (["wire_money"], ["en", "ar"]))
        # opened as a draft, what arrives ticked is decided here; in French it is shown in its own language
        out = catalog.draft(self.engine, self.workspace(), self.ids["editor"], "supplier-bills-due", "ar", folder)
        self.assertEqual((out["config"]["abilities"], out["config"]["name"], out["language"]),
                         (["ageing_report", "calc_arithmetic"], WORDS["ar"]["name"], "ar"))
        by_code = {q["code"]: q for q in out["questions"]}
        self.assertEqual(by_code["abilities_to_choose"]["names"], ["gmail_send", "message_colleague"])
        self.assertEqual(by_code["file_abilities_unknown"]["names"], ["wire_money"])
        self.assertEqual(by_code["file_hidden_removed"]["count"], 1)
        self.assertNotIn("\u202e", json.dumps(out, ensure_ascii=False))
        self.assertEqual(catalog.draft(self.engine, self.workspace(), self.ids["editor"], "supplier-bills-due", "fr", folder)["language"], "en")
        self.assertEqual(catalog.listing(self.engine, "fr", folder)["entries"][-1]["language"], "en")

    def test_a_file_the_desk_cannot_read_is_not_listed_and_is_named(self) -> None:
        good = a_file()
        folder = self.folder(
            supplier_bills_due=good,
            with_a_step=a_file("with-a-step") | {"steps": [{"type": "tool", "tool": "run_workflow"}]},
            another_name=a_file("not-its-name"),
            no_about={k: v for k, v in a_file("no-about").items() if k != "about"},
            bad_category=a_file("bad-category", about={"category": "everything"}),
            bad_version=a_file("bad-version", about={"version": "latest"}),
            a_secret=a_file("a-secret", about={"publisher": "sk-live-4f9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c"}),
            a_placeholder=a_file("a-placeholder", translations={"ar": WORDS["ar"] | {"name": "{{steps.work.output}}"}}),
            more_than_words=a_file("more-than-words", translations={"ar": WORDS["ar"] | {"abilities": ["gmail_send"]}}),
            unknown_language=a_file("unknown-language", translations={"de": WORDS["en"]}),
            its_own_language_twice=a_file("its-own-language-twice", translations={"en": WORDS["en"]}),
            nameless_translation=a_file("nameless-translation", translations={"ar": {"description": "x"}}),
            a_team=a_file("a-team", team={"steps": [{"id": "tell", "kind": "notify", "to": "everyone", "text": "x"}]}),
            not_json="name: Supplier bills due",
            too_deep='{"format": "ofintech-desk-agent", "format_version": 1, "config": ' + "[" * 100_000 + "]" * 100_000 + "}",
            too_large=a_file("too-large", instructions="x") | {"padding": "x" * (portable.FILE_CHARS * 4)},
            # a file is not read into memory to find out that it is too large: this one is small once it is read
            mostly_spaces=json.dumps(a_file("mostly-spaces")) + " " * (portable.FILE_CHARS * 4))
        refused = dict(catalog.refused(folder))
        self.assertEqual(refused, {
            "with-a-step.agent.json": "agent_file_fields", "another-name.agent.json": "catalog_name",
            "no-about.agent.json": "catalog_no_about", "bad-category.agent.json": "agent_file_invalid",
            "bad-version.agent.json": "agent_file_invalid", "a-secret.agent.json": "agent_file_invalid",
            "a-placeholder.agent.json": "agent_file_invalid", "more-than-words.agent.json": "agent_file_fields",
            "unknown-language.agent.json": "agent_file_fields", "its-own-language-twice.agent.json": "agent_file_fields",
            "nameless-translation.agent.json": "agent_file_invalid", "a-team.agent.json": "agent_file_team",
            "not-json.agent.json": "agent_file_not_one", "too-deep.agent.json": "agent_file_not_one",
            "too-large.agent.json": "agent_file_large", "mostly-spaces.agent.json": "agent_file_large"})
        listed = [e["id"] for e in catalog.listing(self.engine, "en", folder)["entries"]]
        self.assertEqual(listed, [*templates.IDS, "supplier-bills-due"])
        with self.assertRaises(Exception) as gone:
            catalog.draft(self.engine, self.workspace(), self.ids["editor"], "with-a-step", "en", folder)
        self.assertEqual(getattr(gone.exception, "status", None), 404)
        # a file is found by its id and its id is its name, so two files cannot share one; and a file cannot take the
        # id of a template the Desk was built with: theirs all hold an underscore, and a file's cannot
        clash = self.folder(first=a_file("same-id"), second=a_file("same-id"))
        self.assertEqual(sorted(code for _, code in catalog.refused(clash)), ["catalog_name", "catalog_name"])
        self.assertTrue(all("_" in i for i in templates.IDS))
        posing = self.folder()
        (posing / "cash_flow.agent.json").write_text(json.dumps(a_file("cash_flow")), encoding="utf-8")
        self.assertEqual(catalog.refused(posing), [("cash_flow.agent.json", "agent_file_invalid")])
        self.assertEqual([e["id"] for e in catalog.listing(self.engine, "en", posing)["entries"]], list(templates.IDS))

    def test_a_build_with_no_folder_still_has_the_built_in_five_and_fetches_nothing(self) -> None:
        nowhere = Path(tempfile.gettempdir()) / "no-such-catalog-folder"
        with mock.patch("socket.socket.connect", side_effect=AssertionError("the catalog reached for the network")):
            listed = catalog.listing(self.engine, "en", nowhere)["entries"]
            here = self.call("viewer", "GET", "/agent-catalog", 200)["entries"]
        self.assertEqual([e["id"] for e in listed], list(templates.IDS))
        self.assertEqual(catalog.refused(nowhere), [])
        self.assertGreater(len(here), 5)

    def test_any_file_may_say_of_itself_and_hold_its_words_in_other_languages(self) -> None:
        document = a_file(translations={"ar": WORDS["ar"]})
        out = self.call("editor", "POST", "/agent-files", 200, json={"file": document, "lang": "ar"})
        self.assertEqual((out["config"]["name"], out["language"], out["about"]["publisher"], out["about"]["language"]),
                         (WORDS["ar"]["name"], "ar", "Ledgerwise Community", "en"))
        english = self.call("editor", "POST", "/agent-files", 200, json={"file": document, "lang": "es"})
        self.assertEqual((english["config"]["name"], english["language"]), (WORDS["en"]["name"], "en"))
        # a file written in Arabic with an English translation says so, and is read the other way round
        arabic_first = a_file(about={"language": "ar"}, translations={"en": WORDS["en"]}, **WORDS["ar"])
        self.assertEqual(self.call("editor", "POST", "/agent-files", 200, json={"file": arabic_first, "lang": "fr"})["config"]["name"],
                         WORDS["ar"]["name"])
        self.assertEqual(self.call("editor", "POST", "/agent-files", 200, json={"file": arabic_first, "lang": "en"})["config"]["name"],
                         WORDS["en"]["name"])
        # a file with neither is what it was
        plain = {k: v for k, v in a_file().items() if k != "about"}
        out = self.call("editor", "POST", "/agent-files", 200, json={"file": plain})
        self.assertEqual((out["about"], out["language"]), (None, "en"))
        # what a file says of itself is words and names, held to the rules
        for bad in ({"id": "Not An Id"}, {"id": "cash_flow"}, {"version": "1"}, {"category": "payments"}, {"publisher": ""}, {"publisher": "x" * 81},
                    {"publisher": "{{steps.work.output}}"}, {"language": "de"}, {"signature": "verified"}, {"trusted": True}):
            r = self.clients["editor"].post(f"/api/w/{self.ws}/agent-files", json={"file": a_file(about=bad)}, headers=ORIGIN)
            self.assertEqual((r.status_code, r.json()["error"]), (422, "agent_file_invalid"), bad)
        r = self.clients["editor"].post(f"/api/w/{self.ws}/agent-files", json={"file": a_file() | {"about": "OfinTech"}}, headers=ORIGIN)
        self.assertEqual((r.status_code, r.json()["error"]), (422, "agent_file_invalid"))
        # an agent taken out of a workspace says nothing of itself and carries no translation
        made = self.call("editor", "POST", "/agents", 200, json={"config": out["config"]})
        self.assertEqual(sorted(self.call("editor", "GET", f"/agents/{made['id']}/export", 200)["file"]), ["config", "format", "format_version"])


if __name__ == "__main__":
    unittest.main()
