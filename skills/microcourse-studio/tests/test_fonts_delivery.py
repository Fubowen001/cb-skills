"""Delivery checks consume real files and measured rendering records, not CSS declarations."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_fonts import validate_fonts
from font_groups import compare


class FontDeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.files = {}
        self.data = {"coverage": "scan", "browser": "webTrace", "video": "movieTrace"}
        self.brief = {"fonts": {"group": "4", "caption": "Xiaolai"}}
        self.scan = {"group": "4", "files": {"body": {
            "file": "03-Body-Xiaolai.ttf", "sha256": "1" * 64,
            "family": "Xiaolai", "postscript": "Xiaolai"}},
            "checked": {"caption": {"characters": "word", "missing": ""}}}
        self.write("scan", {"candidates": {"2": {"error": "未找到字体目录"}, "4": self.scan}})
        self.files["still"] = self.root / "crop.png"
        image = Image.new("RGB", (80, 35))
        ImageDraw.Draw(image).text((2, 2), "word")
        image.save(self.files["still"])
        for medium in ("video", "browser"):
            self.files[medium] = self.root / medium
            content = medium.encode()
            self.files[medium].write_bytes(content)
            self.write(self.data[medium], {
                "sha256": hashlib.sha256(content).hexdigest(),
                "method": "chromium", "samples": [{
                    "role": "caption", "frame": 10, "crop": "still", "characters": "word",
                    "fonts": [{"postScriptName": "Xiaolai", "glyphCount": 4}]}]})

    def write(self, key, value):
        self.files[key] = self.root / (key + ".json")
        self.files[key].write_text(json.dumps(value), encoding="utf8")

    def validate(self, combined=True):
        return validate_fonts(self.data, self.files, self.brief, ["caption"], combined, 11)

    def test_read_actual_coverage_and_postscript_for_both_surfaces(self):
        self.assertEqual(self.validate()["samples"], {"browser": 1, "video": 1})
        self.data.pop("browser")
        self.assertEqual(self.validate(False)["group"], "4")
        with self.assertRaises(ValueError):
            self.validate()
        self.assertEqual(validate_fonts({}, {}, {}, [], True), {})

    def test_artifact_changed_after_measurement(self):
        for medium in ("video", "browser"):
            path = self.files[medium]
            before = path.read_bytes()
            path.write_bytes(b"changed")
            with self.subTest(medium=medium), self.assertRaises(ValueError):
                self.validate()
            path.write_bytes(before)

    def test_each_medium_rejects_fallback_unchecked_text_and_empty_runs(self):
        for key in ("webTrace", "movieTrace"):
            original = self.files[key].read_text(encoding="utf8")
            for update in [{"fonts": [{"postScriptName": "fallback", "glyphCount": 4}]},
                           {"fonts": []}, {"characters": "wrote"}, {"role": "body"},
                           {"fonts": [{"postScriptName": "Xiaolai", "glyphCount": 0}]}]:
                trace = json.loads(original)
                trace["samples"][0].update(update)
                self.write(key, trace)
                with self.subTest(key=key, update=update), self.assertRaises(ValueError):
                    self.validate()
            self.files[key].write_text(original, encoding="utf8")

    def test_video_must_use_actual_frame_and_renderer_digest(self):
        trace = json.loads(self.files["movieTrace"].read_text(encoding="utf8"))
        trace["method"] = "renderer"
        row = trace["samples"][0]
        row["fonts"][0]["sha256"] = "2" * 64
        self.write("movieTrace", trace)
        with self.assertRaises(ValueError):
            self.validate()
        row["fonts"][0]["sha256"] = "1" * 64
        self.write("movieTrace", trace)
        self.validate()
        for update in [{"frame": 11}, {"frame": 0, "crop": "video"}]:
            row.update(update)
            self.write("movieTrace", trace)
            with self.assertRaises(ValueError):
                self.validate()

    def test_no_implicit_default_or_unexplained_substitution(self):
        for change in [{"group": None}, {"group": "2"}, {"caption": "other"}]:
            with self.subTest(change=change), patch.dict(self.brief["fonts"], change):
                with self.assertRaises(ValueError):
                    self.validate()
        self.brief["fonts"]["group"] = "custom"
        self.scan.update(group="custom", files={"caption": self.scan["files"]["body"]})
        self.write("scan", self.scan)
        with self.assertRaises(ValueError):
            self.validate()
        self.brief["fonts"]["reason"] = "沿用审定的旧版字幕"
        self.validate()

    def test_explicit_glyph_supplement_must_be_covered_and_rendered(self):
        self.scan["checked"]["caption"].update(characters="word²", missing="²")
        self.write("scan", {"candidates": {"2": {"error": "未找到字体目录"}, "4": self.scan}})
        with self.assertRaises(ValueError):
            self.validate()
        self.brief["fonts"]["supplement_reason"] = "已审定的数学符号专用字体"
        self.data["supplement"] = "symbols"
        self.write("symbols", {"files": {"caption": {"family": "Math", "postscript": "Math-Regular",
                    "file": "math.ttf", "sha256": "9" * 64}},
                    "checked": {"caption": {"characters": "²", "missing": ""}}})
        for key in ("movieTrace", "webTrace"):
            with self.assertRaises(ValueError):
                self.validate()
            trace = json.loads(self.files[key].read_text(encoding="utf8"))
            row = trace["samples"][0]
            row["characters"] += "²"
            row["fonts"].append({"postScriptName": "Math-Regular", "glyphCount": 1})
            self.write(key, trace)
        self.validate()

    def test_compare_missing_sets_does_not_claim_coverage(self):
        report = compare([self.root], {"caption": "字"})
        self.assertEqual(report["covered"], [])
        self.assertTrue(all("error" in r for r in report["candidates"].values()))

    def test_new_course_compares_same_text_and_checks_real_captions(self):
        self.write("scan", self.scan)
        with self.assertRaises(ValueError):
            self.validate()
        with patch.dict(self.brief["fonts"], {"reason": "教师指定第四组"}):
            self.validate()
        alternative = {"group": "2", "checked": {"caption": {"characters": "wor", "missing": ""}}}
        self.write("scan", {"candidates": {"2": alternative, "4": self.scan}})
        with self.assertRaises(ValueError):
            self.validate()
        alternative["checked"]["caption"]["characters"] = "word"
        self.write("scan", {"candidates": {"2": alternative, "4": self.scan}})
        self.validate()
        with self.assertRaisesRegex(ValueError, "²"):
            validate_fonts(self.data, self.files, self.brief, ["caption"], True, 11, "word²")


if __name__ == "__main__":
    unittest.main()
