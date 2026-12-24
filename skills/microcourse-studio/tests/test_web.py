"""Behavior tests for the independent web checklist and browser measurements."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from check_web import check


class WebChecks(unittest.TestCase):
    def setUp(self):
        self.actual, self.plan = (json.loads((SKILL / "assets" / name).read_text(encoding="utf8"))
                                  for name in ("web.example.json", "web.expected.json"))
        self.run = self.actual["runs"][0]
        self.frames = self.run["overlay"]
        self.steps = self.run["retry"]

    def reject(self, why):
        with self.assertRaisesRegex(ValueError, why):
            check(self.actual, self.plan)

    def test_motion_minimum_not_just_endpoints(self):
        measured = check(self.actual, self.plan)["runs"][self.run["id"]]
        self.assertEqual(measured["overlay"]["minimum_css_px"]["tipPanelGap"], 4)
        self.assertEqual(measured["overlay"]["first_minimum_frame"]["tipPanelGap"], 6)
        self.assertEqual(measured["retry"], {"steps": 6, "from_trace": True})
        for key in ("panelGap", "textGap", "arcGap", "tipGap", "arcPanelGap",
                    "tipPanelGap", "edgeGap", "inset"):
            with self.subTest(key=key):
                original = self.frames[3][key]
                self.frames[3][key] = -0.25
                self.reject("第 6 帧 motion " + key)
                self.frames[3][key] = original

    def test_required_motion_is_actually_measured(self):
        for invalid in (None, False, "8", float("nan"), float("inf"), 3.999):
            with self.subTest(value=invalid):
                self.frames[3]["arcGap"] = invalid
                self.reject("arcGap")
        del self.frames[3]["arcGap"]
        self.reject("arcGap")

    def test_missing_and_repeated_samples(self):
        self.frames[3]["frame"] = 5
        self.reject("严格递增")
        self.frames.pop(3)
        self.reject("缺帧")
        del self.frames[2:4]
        self.reject("阶段缺失")
        self.plan["overlay"]["motion"] = []
        check(self.actual, self.plan)
        self.frames[1]["arcGap"] = -3
        self.reject("press arcGap")

    def test_hidden_marker_and_missing_press(self):
        self.frames[0]["targets"] = 1
        self.reject("保护对象")
        self.frames[0]["targets"] = 2
        self.frames.pop(1)
        self.reject("阶段缺失")

    def test_one_screenshot_does_not_prove_motion(self):
        del self.frames[2:4]
        self.reject("连续三帧")

    def test_retry_fails_if_previous_success_still_visible(self):
        for i in (1, 2, 3, 5):
            with self.subTest(step=i):
                self.steps[i]["success"] = True
                self.reject("仍显示本次成功")
                self.steps[i]["success"] = False

    def test_edit_can_label_or_clear_previous_result(self):
        self.steps[1]["feedback"] = "neutral"
        self.reject("改填")
        self.steps[1].update(board="origin", trail=False)
        check(self.actual, self.plan)

    def test_invalid_needs_visible_recovery_and_input(self):
        for change, why in (({"values": ["", ""]}, "输入值"), ({"trail": True}, "轨迹"),
                            ({"board": "goal"}, "越界"), ({"feedback": "success"}, "越界")):
            with self.subTest(change=change):
                old = self.steps[2].copy()
                self.steps[2].update(change)
                self.reject(why)
                self.steps[2] = old

    def test_retry_requires_real_second_success_and_reset(self):
        self.steps[4]["board"] = "origin"
        self.reject("retry")
        self.steps[4]["board"] = "goal"
        self.steps[5]["feedback"] = "previous"
        self.reject("重置")
        self.steps.pop()
        self.reject("步骤缺失")

    def test_trace_must_have_existed(self):
        self.steps[0]["trail"] = False
        self.reject("未验证有轨迹")

    def test_invalid_and_ordinary_error_are_different(self):
        self.steps[3]["feedback"] = "invalid"
        self.reject("普通错答")
        self.plan["retry"]["wrong"] = self.plan["retry"]["invalid"]
        self.reject("不同的输入")

    def test_screen_and_mode_cannot_substitute_for_each_other(self):
        self.plan["runs"].append("large-record")
        self.reject("数量不符")
        other = copy.deepcopy(self.run)
        self.actual["runs"].append(other)
        self.reject("编号")
        other["id"] = "large-record"
        self.assertEqual(len(check(self.actual, self.plan)["runs"]), 2)
        other["overlay"][3]["tipGap"] = -1
        self.reject("large-record .*tipGap")

    def test_optional_checks_and_bad_spec(self):
        del self.run["overlay"]
        self.reject("实测项目")
        del self.plan["overlay"]
        check(self.actual, self.plan)
        self.plan["retry"]["bad"] = 1
        self.reject("retry")
        del self.plan["retry"]
        self.reject("至少一类")

    def test_cli_nonzero_for_missing_measurement(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / "test.json"
            del self.frames[3]["tipGap"]
            f.write_text(json.dumps(self.actual), encoding="utf8")
            r = subprocess.run([sys.executable, str(SKILL / "scripts/check_web.py"), str(f),
                                "--expect", str(SKILL / "assets/web.expected.json")], capture_output=True)
            self.assertEqual(r.returncode, 2)
            self.assertIn("tipGap", json.loads(r.stdout)["reason"])

    @unittest.skipUnless(shutil.which("node"), "Node is optional for the browser probe")
    def test_svg_geometry(self):
        subprocess.run(["node", str(SKILL / "tests/overlay_geometry.mjs")], check=True, timeout=15)


if __name__ == "__main__":
    unittest.main()
