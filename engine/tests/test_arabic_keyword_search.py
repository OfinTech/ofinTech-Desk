"""Arabic keyword search: a word written one way is found when it is asked for another way (issue #105).

FTS5's porter/unicode61 tokenizer knows English and not Arabic orthography, so «الفاتورة» and «فاتورة» used to be two
different words. The passages here are invented, and each case the issue names is asked for on its own: the forms of
alef, alef maqsura and yeh, teh marbuta and heh, tatweel, Arabic-Indic digits, the article and the joined particles.
"""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from desk_engine.db import MIGRATIONS, Database
from desk_engine.knowledge.base import fts_query
from desk_engine.textnorm import fold, forms, index_text, query_forms
from tests.helpers import Harness

# Invented invoices, invented committee minutes and an invented sentence about a family, written the way the same
# words are written in a real workspace: with the article, with a joined particle, with an alef maqsura, with a teh
# marbuta, with a tatweel drawn, and with Arabic-Indic digits.
INVOICES = (
    "الفاتورة الضريبية رقم ١٢٣٤ صادرة عن شركة الخليج للنقل.\n\n"
    "المبلغ الإجمالي ١٨٤٠٠ ريال، والفاتورة مستحقة خلال ثلاثين يوماً من تاريخ الإصدار.\n\n"
    "بالفاتورة مرفق كشف حساب، وأكد بنك الرياض أن الفرع استلم صورة الفاتورة.\n"
)
MINUTES = "اجتمعت لجنة المراجعة وناقشت الكشف الشهري، ثم وصل المبلغ إلى الحساب.\n"
FAMILY = "صلة القرابة ليست شرطاً في عضوية الجمعية.\n"
GARDEN = "جنة المنزل واسعة وفيها شجر.\n"
FRENCH = "Le café ferme à midi, et la facture arrive lundi.\n"
PROSE = ("الفاتورة الضريبية رقم ١٢٣٤ صادرة عن شركة الخليج للنقل. المبلغ الإجمالي ١٨٤٠٠ ريال، "
         "والفاتورة مستحقة خلال ثلاثين يوماً من تاريخ الإصدار. وقد وصلت الفاتورة إلى قسم الحسابات، "
         "وبلغت لجنة المراجعة أن الكشف الشهري يطابق الدفاتر، وأكد بنك الرياض أن الفرع استلم صورة الفاتورة.")


class Words(unittest.TestCase):
    """The one function the index and the query are both written with."""

    def test_the_forms_of_alef_yeh_and_teh_marbuta_are_one(self) -> None:
        self.assertEqual(fold("أحمد"), fold("احمد"))
        self.assertEqual(fold("إجمالي"), fold("اجمالي"))
        self.assertEqual(fold("مصطفى"), fold("مصطفي"))
        self.assertEqual(fold("الفاتورة"), fold("الفاتوره"))
        self.assertEqual(fold("فـاتورة"), "فاتوره")          # a tatweel drawn in the middle of the word

    def test_arabic_indic_and_persian_digits_are_ascii_digits(self) -> None:
        self.assertEqual(fold("١٢٣٤"), "1234")
        self.assertEqual(fold("۱۲۳۴"), "1234")
        self.assertEqual(fold("١٨٤٠٠ ريال"), "18400 ريال")

    def test_a_word_carries_the_article_and_the_particle_it_may_have_been_written_with(self) -> None:
        self.assertEqual(forms("الفاتورة"), ["الفاتوره", "فاتوره"])
        self.assertEqual(forms("بالفاتورة"), ["بالفاتوره", "الفاتوره", "فاتوره"])
        self.assertEqual(forms("وفاتورة"), ["وفاتوره", "فاتوره"])
        self.assertEqual(forms("للفاتورة")[0], "للفاتوره")
        self.assertIn("فاتوره", forms("للفاتورة"))    # ل + ال, the alef assimilated

    def test_a_stacked_prefix_is_read_too(self) -> None:
        # و + ب + ال, and و + ل + ال with the alef assimilated: the maintainer's two examples
        self.assertIn("فاتوره", forms("وبالفاتورة"))
        self.assertIn("شركه", forms("وللشركة"))
        self.assertIn("شركه", forms("والشركة"))

    def test_a_particle_is_taken_off_only_when_three_letters_are_left(self) -> None:
        # و ف ب ل ك are also the first letters of ordinary words: with two letters left the word keeps its own
        for word in ("بنك", "وصل", "فرع", "كشف", "صلة", "بيت", "و", "ال"):
            self.assertEqual(forms(word), [fold(word)], word)

    def test_a_word_is_never_replaced_by_its_shortened_form(self) -> None:
        # لجنة loses its ل in the shortened form (جنة is three letters), so both go into the index: a search for
        # «لجنة» still finds the word as it was written, and one for «جنة» finds it too
        self.assertEqual(forms("لجنة"), ["لجنه", "جنه"])

    def test_the_index_holds_about_half_again_as_many_words_on_arabic_prose(self) -> None:
        # the cost the issue asked to be stated, and the figure docs/KNOWLEDGE.md and CHANGELOG.md quote: 1.53x on
        # this paragraph, held here so that a change to the rule shows up as a number on the build rather than as a
        # surprise on somebody's disk
        words, indexed = len(PROSE.split()), len(index_text(PROSE).split())
        self.assertLess(indexed / words, 2.0)
        self.assertGreater(indexed / words, 1.2)

    def test_english_spanish_and_french_words_are_left_alone(self) -> None:
        for word in ("invoice", "factura", "facture", "audit"):
            self.assertEqual(forms(word), [word], word)


class Search(unittest.TestCase):
    """Each case the issue names, asked for against passages that hold it."""

    def setUp(self) -> None:
        self.h = Harness()
        self.ws = self.h.setup_workspace()
        self.upload({"invoices.md": INVOICES, "minutes.md": MINUTES, "family.md": FAMILY, "cafe.md": FRENCH,
                     "garden.md": GARDEN})

    def tearDown(self) -> None:
        self.h.close()

    def upload(self, files: dict[str, str]) -> None:
        self.h.api("POST", f"/api/w/{self.ws}/documents",
                   files=[("files", (name, text.encode())) for name, text in files.items()])
        self.h.settle()

    def found(self, query: str) -> list[str]:
        hits = self.h.api("POST", f"/api/w/{self.ws}/documents/search", json={"query": query})
        return [hit["name"] for hit in hits]

    def test_a_word_is_found_however_it_was_written(self) -> None:
        # the bare word and the article reach every form the passage holds, the particle included
        for query in ("فاتورة", "الفاتورة", "الفاتوره", "فاتوره"):
            self.assertIn("invoices.md", self.found(query), query)
        # and a query written with a particle finds the passage written with it
        self.assertIn("invoices.md", self.found("بالفاتورة"))
        self.assertIn("invoices.md", self.found("والفاتورة"))

    def test_a_teh_marbuta_and_a_heh_are_one_word(self) -> None:
        self.assertIn("invoices.md", self.found("الفاتورة الضريبية"))
        self.assertIn("invoices.md", self.found("الفاتوره الضريبيه"))

    def test_a_word_with_a_joined_particle_is_found_by_the_bare_word(self) -> None:
        # «بالفاتورة» in the passage, «فاتورة» asked for: the case the issue opens with
        self.assertEqual(self.found("فاتورة"), ["invoices.md"])

    def test_digits_are_the_same_number_in_either_alphabet(self) -> None:
        self.assertIn("invoices.md", self.found("1234"))
        self.assertIn("invoices.md", self.found("١٢٣٤"))
        self.assertIn("invoices.md", self.found("18400"))

    def test_a_search_does_not_reach_a_word_that_only_begins_with_the_particle(self) -> None:
        # «وصل» keeps its و (two letters would be left), so it cannot reach «صلة» in another document
        self.assertIn("minutes.md", self.found("وصل"))
        self.assertNotIn("family.md", self.found("وصل"))
        self.assertIn("family.md", self.found("صلة"))

    def test_a_search_keeps_the_particle_the_word_was_written_with(self) -> None:
        # the maintainer's case: «لجنة» must not reach a passage that only says «جنة», and the article is still
        # taken off on the query side, so «اللجنة» reaches «لجنة»
        self.assertNotIn("garden.md", self.found("لجنة"))
        self.assertIn("garden.md", self.found("جنة"))
        self.assertIn("minutes.md", self.found("لجنة"))
        self.assertIn("minutes.md", self.found("اللجنة"))
        self.assertEqual(query_forms("لجنة"), ["لجنه"])
        self.assertEqual(query_forms("اللجنة"), ["اللجنه", "لجنه"])

    def test_the_article_is_found_and_the_word_under_it_is_found_too(self) -> None:
        self.assertIn("minutes.md", self.found("لجنة"))
        self.assertIn("minutes.md", self.found("اللجنة"))

    def test_french_accents_are_folded_the_way_the_index_always_folded_them(self) -> None:
        self.assertIn("cafe.md", self.found("café"))
        self.assertIn("cafe.md", self.found("cafe"))
        self.assertIn("cafe.md", self.found("facture"))

    def test_the_passage_keeps_the_spelling_the_document_used(self) -> None:
        doc = {d["name"]: d for d in self.h.api("GET", f"/api/w/{self.ws}/documents")}["invoices.md"]
        stored = self.h.engine.db.all("SELECT text, text_norm FROM doc_chunks WHERE document_id = ?", (doc["id"],))
        self.assertTrue(stored)
        for row in stored:
            self.assertEqual(row["text_norm"], index_text(row["text"]))   # the same words, folded, and nothing else
        self.assertIn("الفاتورة", " ".join(r["text"] for r in stored))
        self.assertIn("الفاتوره", " ".join(r["text_norm"] for r in stored))

    def test_a_saved_memory_is_found_the_same_way(self) -> None:
        self.h.api("POST", f"/api/w/{self.ws}/memories",
                   json={"content": "الفاتورة الضريبية تُحفظ سبع سنوات.", "category": "policy"})
        match = fts_query("فاتورة")
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM memories_fts WHERE memories_fts MATCH ?",
                                                 (match,)), 1)
        found = self.h.api("POST", f"/api/w/{self.ws}/search", json={"query": "فاتورة", "sources": ["memory"]})
        self.assertEqual(len(found["results"]["memory"]), 1)

    def test_an_earlier_message_is_found_the_same_way_and_shown_as_it_was_written(self) -> None:
        self.h.llm.script = ["حاضر."]
        thread = self.h.api("POST", f"/api/w/{self.ws}/threads", json={})
        self.h.api("POST", f"/api/w/{self.ws}/threads/{thread['id']}/messages",
                   json={"text": "هل وصلت الفاتورة الضريبية إلى قسم الحسابات؟"})
        self.h.wait_run(thread["id"])
        self.assertEqual(self.h.engine.db.scalar("SELECT COUNT(*) FROM messages_fts WHERE messages_fts MATCH ?",
                                                 (fts_query("الفاتورة"),)), 1)
        found = self.h.api("POST", f"/api/w/{self.ws}/search",
                           json={"query": "الفاتورة", "sources": ["conversations"]})
        self.assertEqual([c["id"] for c in found["results"]["conversations"]], [thread["id"]])
        # the passage is shown as it was written: a teh marbuta, not the ه the index holds
        self.assertIn("«الفاتورة»", found["results"]["conversations"][0]["snippet"])


class Migration(unittest.TestCase):
    def test_a_database_from_before_this_folds_what_it_already_stored(self) -> None:
        # the migration is found by what it does, not by its number: an edition that adds migrations of its own
        # places this one after them (they are applied by position, and a position never changes once a database
        # has run it), so a number written here would be true in one edition only
        at = [i for i, script in enumerate(MIGRATIONS) if "ADD COLUMN text_norm" in script]
        self.assertEqual(len(at), 1, "exactly one migration adds the folded column")
        passage = "الفاتورة الضريبية رقم ١٢٣٤ صادرة عن شركة الخليج للنقل."
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "desk.db"
            old = sqlite3.connect(path)
            for script in MIGRATIONS[:at[0]]:
                old.executescript(script)
            old.execute(f"PRAGMA user_version={at[0]}")
            old.execute("INSERT INTO workspaces (id, name, created_at) VALUES ('ws_old', 'Old Co', 1)")
            old.execute("INSERT INTO documents (id, workspace_id, name, mime, size, sha256, status, created_at, "
                        "updated_at) VALUES ('d_old', 'ws_old', 'invoices.md', 'text/markdown', 1, 'x', 'indexed', "
                        "1, 1)")
            old.execute("INSERT INTO doc_chunks (id, document_id, workspace_id, ord, page, text) "
                        "VALUES (1, 'd_old', 'ws_old', 1, 1, ?)", (passage,))
            old.execute("INSERT INTO messages (id, thread_id, role, content, created_at) "
                        "VALUES ('m_old', 't_old', 'user', ?, 1)", (passage,))
            old.execute("INSERT INTO memories (id, workspace_id, scope, content, status, created_at, updated_at) "
                        "VALUES ('mem_old', 'ws_old', 'workspace', ?, 'active', 1, 1)", (passage,))
            old.commit()
            old.close()
            database = Database(path)
            self.assertEqual(database.migrate(), len(MIGRATIONS))
            # the text itself is untouched, and the folded form sits beside it
            self.assertEqual(database.scalar("SELECT text FROM doc_chunks WHERE id = 1"), passage)
            self.assertEqual(database.scalar("SELECT text_norm FROM doc_chunks WHERE id = 1"), index_text(passage))
            # all three indexes were filled from the column, and each one answers the folded question
            match = fts_query("فاتورة")
            for table in ("doc_chunks_fts", "messages_fts", "memories_fts"):
                self.assertEqual(database.scalar(f"SELECT COUNT(*) FROM {table} WHERE {table} MATCH ?", (match,)), 1,
                                 table)
            # a row written afterwards is folded by the trigger, so no write path can index an unfolded text
            with database.tx() as conn:
                conn.execute("INSERT INTO doc_chunks (document_id, workspace_id, ord, text) "
                             "VALUES ('d_old', 'ws_old', 2, ?)", ("خطاب جديد عن الفاتورة",))
            self.assertEqual(database.scalar("SELECT text_norm FROM doc_chunks WHERE ord = 2"),
                             index_text("خطاب جديد عن الفاتورة"))
            self.assertEqual(database.scalar("SELECT COUNT(*) FROM doc_chunks_fts WHERE doc_chunks_fts MATCH ?",
                                             (match,)), 2)
            # and removing the row takes its words out of the index with it
            with database.tx() as conn:
                conn.execute("DELETE FROM doc_chunks WHERE ord = 2")
            self.assertEqual(database.scalar("SELECT COUNT(*) FROM doc_chunks_fts WHERE doc_chunks_fts MATCH ?",
                                             (match,)), 1)
            database.close()


if __name__ == "__main__":
    unittest.main()
