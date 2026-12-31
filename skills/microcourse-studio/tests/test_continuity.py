import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from check_cues import validate


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.data, self.plan = (json.loads((SKILL / "assets" / filename).read_text(encoding="utf8"))
                                for filename in ("cues.example.json", "expected.example.json"))

    def check(self):
        return validate(self.data, SKILL, expected=self.plan)["expectations"]

    def test_wrong_role_in_both_records(self):
        self.data["cues"][-1]["role"] = self.data["captions"][-1]["role"] = "讲师"
        with self.assertRaisesRegex(ValueError, "role"):
            self.check()

    def test_late_caption_even_when_event_log_looks_right(self):
        self.data["captions"][2]["start"] = 149
        with self.assertRaisesRegex(ValueError, "字幕起点过晚"):
            self.check()
        self.plan["captions"]["count"][1]["max_frame"] = 149
        self.check()

    def test_explicit_null_file_is_not_an_omitted_option(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.json"
            path.write_text("null", encoding="utf8")
            for tool, example, option in (("cues", "cues", "--manifest"), ("cues", "cues", "--expect"),
                                          ("script", "lines", "--pace")):
                cmd = [sys.executable, "-X", "utf8", str(SKILL / "scripts" / f"check_{tool}.py"),
                       str(SKILL / "assets" / f"{example}.example.json"), option, str(path)]
                result = subprocess.run(cmd, capture_output=True)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(json.loads(result.stdout)["check"], "blocked")

    def test_same_wrong_target(self):
        self.data["cues"][0].update(actual_target="Q", expected_target="Q")
        with self.assertRaisesRegex(ValueError, "actual_target"):
            self.check()

    def test_timestamp_order_not_file_order(self):
        self.data["cues"][0].update(start=151, end=180)
        with self.assertRaisesRegex(ValueError, "开口顺序"):
            self.check()

    def test_coverage(self):
        self.data["states"][1]["end"] = 140
        self.data["states"].insert(0, dict(self.data["states"][1], start=140, end=180))
        stats = self.check()
        self.assertEqual(stats["state_windows"], 2)
        self.assertEqual(stats["containment_windows"], 1)
        self.data["states"][0]["start"] = 141
        with self.assertRaisesRegex(ValueError, "第 140 帧缺少"):
            self.check()

    def test_measurements_only_need_a_rule(self):
        for data_key, plan_key in [("states", "states"), ("protected", "contains")]:
            sample = {k: self.data[k] for k in ("width", "height", "duration_frames", "fps", data_key)}
            with self.assertRaisesRegex(ValueError, "可检查记录"):
                validate(sample, SKILL)
            validate(sample, SKILL, expected={plan_key: self.plan[plan_key]})

    def test_reset_one_frame_too_soon(self):
        state = self.data["states"][1]
        state["end"] = 179
        self.data["states"].append(dict(state, start=179, end=180, value=0))
        with self.assertRaisesRegex(ValueError, "第 179 帧.*实测 0"):
            self.check()

    def test_missing_and_ambiguous_evidence(self):
        self.data["states"].append(self.data["states"][0])
        with self.assertRaisesRegex(ValueError, "多条"):
            self.check()
        del self.data["states"]
        with self.assertRaisesRegex(ValueError, "缺少实测"):
            self.check()

    def test_strict_types_and_contract(self):
        self.data["states"][-1]["value"] = 1
        with self.assertRaisesRegex(ValueError, "应为 True"):
            self.check()
        self.data["states"][-1]["value"] = True
        valid = self.plan["states"][0]
        for update in ({"start": False}, {"end": 181}, {"end": 120}, {"name": ""},
                       {"value": None}, {"value": 3.0}, {"typo": True}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.plan["states"][0] = dict(valid, **update)
                self.check()

    def test_moving_window_and_content(self):
        inner, outer = self.data["protected"][-2:]
        inner["end"], outer["end"] = 29, 30
        self.data["protected"].extend([dict(inner, start=29, end=40, box=[155, 60, 72, 36]),
                                       dict(outer, start=30, end=40, box=[155, 60, 140, 60])])
        self.check()
        self.data["protected"][-1]["box"][0] += 1
        with self.assertRaisesRegex(ValueError, "第 30 帧.*裁切"):
            self.check()

    def test_content_missing_at_edges_or_outside(self):
        inner = self.data["protected"][-2]
        for update in ({"start": 21}, {"end": 39}, {"box": [166, 100, 72, 36]}):
            with self.subTest(update=update), self.assertRaisesRegex(ValueError, "缺少实测|裁切"):
                self.data["protected"][-2] = dict(inner, **update)
                self.check()

    def test_missing_window_or_ambiguous_rule(self):
        self.data["protected"].pop()
        del self.plan["clearances"]
        with self.assertRaisesRegex(ValueError, "浮窗.*缺少"):
            self.check()
        self.plan["contains"][0]["outer"] = "放大刻度"
        with self.assertRaisesRegex(ValueError, "区域名"):
            self.check()

    def test_absolute_sample_boundaries(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "empty-test-pcm.wav"
            # At 30 fps, 801 samples at 24 kHz can span one or two displayed frames.
            with wave.open(str(path), "wb") as out:
                out.setparams((1, 2, 24000, 0, "NONE", ""))
                out.writeframes(bytes(2 * 801))
            audio = dict(wav=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            first = dict(cue_id="first", start=0, end=2, audio=dict(audio, start_sample=0))
            second = dict(cue_id="second", start=2, end=3, audio=dict(audio, start_sample=801))
            self.data["cues"] = [first, second]
            validate(self.data, path.parent)
            first["audio"]["start_sample"] = False
            with self.assertRaisesRegex(ValueError, "采样位置"):
                validate(self.data, path.parent)
            first["audio"]["start_sample"] = 0
            second.update(start=3, end=4)
            with self.assertRaisesRegex(ValueError, "采样对应帧"):
                validate(self.data, path.parent)
            first.update(start=1, end=2, audio=dict(audio, start_sample=1))
            second.update(start=2, end=3)
            validate(self.data, path.parent)
            with self.assertRaisesRegex(ValueError, "采样重叠"):
                validate(self.data, path.parent, expected={"one_speaker": True})


if __name__ == "__main__":
    unittest.main()
