"""실행: .venv\\Scripts\\python.exe -I -X utf8 eval\\test_scorer.py"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scorer  # noqa: E402

TEN = "가나다라마바사아자차카"  # 서로 다른 2-gram 10개


class ScorerTest(unittest.TestCase):
    def test_spaces_punctuation_and_nfkc_are_ignored(self):
        self.assertEqual(scorer.normalize('치아 "치료".\nＡＢＣ１'), "치아치료ABC1")

    def test_seventy_percent_boundary(self):
        self.assertTrue(scorer.is_hit(TEN, TEN[:8]))   # 7/10
        self.assertFalse(scorer.is_hit(TEN, TEN[:7]))  # 6/10

    def test_repeated_bigrams_are_counted(self):
        self.assertEqual(scorer.overlap("가나 가나", "가나"), (1, 3))

    def test_passages_are_judged_separately(self):
        self.assertIsNone(scorer.first_hit_rank({"evidences": [{"text": TEN}]}, [TEN[:6], TEN[5:]]))

    def test_only_first_500_characters_count(self):
        self.assertFalse(scorer.is_hit(TEN, "하" * 500 + TEN))

    def test_only_five_contexts_count(self):
        self.assertIsNone(scorer.first_hit_rank({"evidences": [{"text": TEN}]}, ["하하"] * 5 + [TEN]))

    def test_empty_evidence_never_hits(self):
        self.assertFalse(scorer.is_hit("가", "가"))

    def test_rider_must_match_only_when_specified(self):
        item = {"evidences": [{"text": TEN, "rider": "A"}], "rider_specified": True}
        contexts = [{"text": TEN, "rider": "B"}, {"text": TEN, "rider": "A"}]
        self.assertEqual(scorer.first_hit_rank(item, contexts), 2)
        self.assertEqual(scorer.first_hit_rank({**item, "rider_specified": False}, contexts), 1)

    def test_metrics(self):
        result = scorer.summarize([1, 2, 5, None])
        self.assertAlmostEqual(result["mrr@5"], 0.425)
        self.assertEqual((result["hit@1"], result["hit@5"]), (0.25, 0.75))

    def test_missing_question_scores_zero(self):
        items = [{"id": "a", "evidences": [{"text": TEN}]}, {"id": "b", "evidences": [{"text": TEN}]}]
        self.assertEqual(scorer.evaluate(items, {"a": [TEN]})["all"]["mrr@5"], 0.5)


if __name__ == "__main__":
    unittest.main(verbosity=1)
