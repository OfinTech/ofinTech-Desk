import unittest

from desk_engine.knowledge.extract import extract
from tests.helpers import Harness
from tests.retrieval_bench import (
    KINDS,
    LANGUAGES,
    document_paths,
    format_table,
    index,
    load_questions,
    score,
    search_ranks,
)

# Keyword-only scores measured on the invented corpus. The search is deterministic, so a drop below these
# means a change made retrieval worse for these questions; raise the floors when a change makes it better.
# Each floor is today's score rounded down to three decimals, so the floors sit at the current measurement.
FLOORS = {
    "all": {"recall@1": 0.841, "recall@5": 0.888, "recall@10": 0.888, "mrr": 0.865},
    "language en": {"recall@10": 0.918, "mrr": 0.891},
    "language es": {"recall@10": 0.666, "mrr": 0.666},
    "language fr": {"recall@10": 0.833, "mrr": 0.833},
    "language ar": {"recall@10": 0.928, "mrr": 0.892},
    "kind keyword": {"recall@10": 1.000},
    "kind paraphrase": {"recall@10": 0.833},
    "kind table_row": {"recall@10": 1.000},
    "kind cross_language": {"recall@10": 0.375},
}


class RetrievalBenchmark(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.h = Harness()
        cls.ws = cls.h.setup_workspace(with_model=False)
        index(cls.h, cls.ws)
        cls.questions = load_questions()
        cls.ranks = search_ranks(cls.h, cls.ws, cls.questions)
        cls.scores = score(cls.questions, cls.ranks)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.h.close()

    def test_every_answer_sits_under_the_heading_or_row_the_question_names(self) -> None:
        sections = {p.name: extract(p.read_bytes(), p.name) for p in document_paths()}
        for q in self.questions:
            with self.subTest(q["id"]):
                found = sections[q["document"]]
                phrase = q["answer"].lower()
                if "heading" in q["locator"]:
                    ok = any(s.heading == q["locator"]["heading"] and phrase in s.text.lower() for s in found)
                else:
                    ok = any(line.split(" | ")[0] == q["locator"]["row"] and phrase in line.lower()
                             for s in found for line in s.text.split("\n"))
                self.assertTrue(ok, f"{q['id']}: '{q['answer']}' is not under {q['locator']} in {q['document']}")

    def test_the_questions_cover_every_language_and_kind(self) -> None:
        self.assertEqual({q["language"] for q in self.questions}, set(LANGUAGES))
        self.assertEqual({q["kind"] for q in self.questions}, set(KINDS))
        self.assertEqual(len({q["id"] for q in self.questions}), len(self.questions))

    def test_keyword_scores_do_not_fall(self) -> None:
        print("\n" + format_table(self.scores))
        for group, floors in FLOORS.items():
            for metric, floor in floors.items():
                with self.subTest(group=group, metric=metric):
                    self.assertGreaterEqual(self.scores[group][metric], floor)


if __name__ == "__main__":
    unittest.main()
