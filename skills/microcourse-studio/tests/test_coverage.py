from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from check_coverage import preview, diff


def span(tag, a, b, version="cut-a"):
    return dict(id=tag, start=a, end=b, version=version)


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.spec = dict(version="cut-a", duration_frames=200, fps=30,
                         required=[span("读数", 30, 62), span("换盒", 61, 95)])

    def test_exact_bounds_and_single_frame_gap(self):
        take = span("甲", 30, 95)
        self.spec["captured"] = [take]
        self.assertEqual(preview(self.spec)["check"], "pass")
        take["end"] -= 1
        self.assertEqual(preview(self.spec)["missing"], ["换盒"])

    def test_cannot_stitch_adjacent_or_overlapping_clips(self):
        self.spec["captured"] = [span("第一段", 0, 61), span("第二段", 60, 200)]
        report = preview(self.spec)
        self.assertEqual(report["missing"], ["读数"])
        self.assertEqual(report["need_clip"], {"读数": (30, 62)})

    def test_prefer_complete_then_shorter_candidate_without_granting_credit(self):
        self.spec.update(captured=[span("旧", 0, 250, "cut-old")],
                         candidates=[span("短", 30, 62), span("完整", 30, 100),
                                     span("更长", 0, 200), span("旧短", 30, 95, "cut-old")])
        report = preview(self.spec)
        self.assertEqual(report["check"], "blocked")
        self.assertEqual(report["missing"], ["读数", "换盒"])
        self.assertEqual(report["recommend"], [dict(id="完整", covers=["换盒", "读数"])])
        self.assertEqual(len(report["ignored_versions"]), 2)

    def test_recommend_only_uncovered(self):
        self.spec.update(captured=[span("甲", 0, 62)], candidates=[span("乙", 0, 61)])
        report = preview(self.spec)
        self.assertEqual(report["recommend"], [])
        self.assertEqual(report["need_clip"], {"换盒": (61, 95)})

    def test_bad_ranges_or_ambiguous_records(self):
        for edit in [dict(fps=True), dict(required=[]), dict(captured=[span("甲", 30, 30)]),
                     dict(required=[span("甲", 0, 201)]), dict(required=[span("甲", False, 12)]),
                     dict(captured=[dict(id="甲", start=0, end=12)]),
                     dict(candidates=[span("甲", 0, 1), span("甲", 3, 4)]),
                     dict(required=[span("问", 0, 2, "other")]),
                     dict(captured=[dict(span("甲", 0, 200), fps=60)])]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                preview(dict(self.spec, **edit))

    def test_cli_reports_missing_without_writing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "coverage.json"
            path.write_text(json.dumps(self.spec), encoding="utf-8-sig")
            original = path.read_bytes()
            run = subprocess.run([sys.executable, str(SKILL / "scripts/check_coverage.py"),
                                  "preview", str(path)], capture_output=True, cwd=folder,
                                 encoding="utf8", env=dict(os.environ, PYTHONUTF8="1"))
            self.assertEqual(run.returncode, 2)
            self.assertEqual(json.loads(run.stdout)["missing"], ["读数", "换盒"])
            self.assertEqual(list(Path(folder).iterdir()), [path])
            self.assertEqual(path.read_bytes(), original)


class ImpactTests(unittest.TestCase):
    def setUp(self):
        self.old = json.loads((SKILL / "assets/lines.example.json").read_text(encoding="utf8"))
        self.new = deepcopy(self.old)

    def test_only_caption_splitting(self):
        self.new[1]["captions"] = ["一、二……三！"]
        result = diff(self.old, self.new)
        self.assertEqual(result["captions_only"], ["count"])
        self.assertEqual(result["rerecord"], [])
        self.assertIsNone(result["after"]["recheck_to_end_from"])

    def test_changed_voice_and_duration(self):
        for i, row in enumerate(self.old):
            row.update(start=10*i, end=10*i+10, shot_id=f"s{i}")
        self.new = deepcopy(self.old)
        self.new[1].update(voice="另一声线", end=25)
        self.new[2].update(start=25, end=35)
        result = diff(self.old, self.new)
        self.assertEqual(result["rerecord"], ["count"])
        self.assertEqual(result["after"]["shots"], ["s0", "s1", "s2"])
        self.assertEqual(result["after"]["recheck_to_end_from"], "count")
        self.assertEqual(result["frame_changes"]["count"]["duration_delta"], 5)
        self.assertEqual(result["frame_changes"]["answer"]["start_shift"], 5)

    def test_audio_change_without_text_change_needs_review(self):
        self.old[1]["audio"] = dict(cache_key="same", sha256="a"*64)
        self.new[1]["audio"] = dict(cache_key="same", sha256="b"*64)
        result = diff(self.old, self.new)
        self.assertEqual(result["verify_audio"], ["count"])
        self.assertEqual(result["rerecord"], [])
        self.assertEqual(result["before"]["lines"], ["ask", "count", "answer"])

    def test_removed_added_and_reordered(self):
        self.new[1]["id"] = "guess"
        result = diff(self.old, self.new)
        self.assertEqual(result["removed"], ["count"])
        self.assertEqual(result["added"], ["guess"])
        self.assertEqual(result["after"]["recheck_to_end_from"], "guess")
        self.assertEqual(result["reordered"], [])
        self.assertEqual(diff(self.old, self.old[::-1])["reordered"], ["answer", "ask"])

    def test_bad_id_and_partial_bounds(self):
        for edit in [dict(id="ask"), dict(start=0), dict(end=True, start=0)]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                diff(self.old, [self.old[0], dict(self.old[1], **edit)])
