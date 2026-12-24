import json
from pathlib import Path
import sys
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from check_script import inspect


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads((SKILL / "assets/lines.example.json").read_text(encoding="utf8"))

    def test_speech_and_caption_use_different_rules(self):
        first = self.rows[0]
        first.update(tts_text="一立方厘米。", captions=["1 cm³"])
        self.assertEqual(inspect(self.rows, han_only=True, caption_limit=7)["check"], "pass")
        for phrase in ("一加1", "一加１", "一x", "一×二", "一²", "……"):
            first["tts_text"] = phrase
            with self.subTest(phrase=phrase):
                self.assertEqual(inspect(self.rows, han_only=True)["check"], "blocked")
                self.assertEqual(inspect(self.rows)["check"], "pass")

    def test_all_overflows_are_reported(self):
        self.rows[0]["captions"] = ["1234", "甲\n乙", "甲 乙。"]
        result = inspect(self.rows[:1], caption_limit=3)
        self.assertEqual((result["captions"], len(result["issues"])), (3, 3))

    def test_forecast_is_per_role_including_only_explicit_extra(self):
        rates = {"学生": 3, "助教": 2}
        result = inspect(self.rows[1:], han_only=True, pace=rates, budget_seconds=5, extra_seconds=1)
        self.assertEqual((result["han"], result["estimated_seconds"], result["over_budget"]), (9, 5, False))
        self.assertTrue(inspect(self.rows[1:], han_only=True, pace=rates, budget_seconds=3.9)["over_budget"])
        self.assertNotIn("estimated_seconds", inspect(self.rows))

    def test_no_unverified_rate(self):
        for opts in (dict(pace={"老师": 2}), dict(pace={"老师": True}), dict(pace=[]),
                     dict(pace={"老师": float("nan")}), dict(extra_seconds=-1), dict(budget_seconds=30)):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                inspect(self.rows, han_only=True, **opts)

    def test_empty_or_duplicate_lines(self):
        for lines in ([], [None], self.rows * 2, [dict(self.rows[0], captions=[""])]):
            with self.assertRaises(ValueError):
                inspect(lines)
