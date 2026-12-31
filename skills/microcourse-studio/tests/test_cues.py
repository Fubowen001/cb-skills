import hashlib
import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from check_cues import validate


class CueTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((SKILL / "assets/cues.example.json").read_text(encoding="utf8"))
        self.folder = SKILL

    def blocked(self, reason):
        with self.assertRaisesRegex(ValueError, reason):
            validate(self.data, self.folder)

    def test_example_and_optional_sections(self):
        coverage = validate(self.data, self.folder)["coverage"]
        self.assertEqual((coverage["beats"], coverage["wav"]), (3, 0))
        for k in ("cues", "captions", "protected", "caption_zone"):
            self.data.pop(k)
        self.assertEqual(validate(self.data, self.folder)["coverage"]["captions"], 0)

    def test_shot(self):
        m = {k: self.data[k] for k in ("width", "height", "fps", "duration_frames")}
        m["shots"] = [{"id": "S01", "start": 0, "end": 180}]
        self.assertTrue(validate(self.data, self.folder, m)["manifest"])
        m["shots"][0]["end"] = 179
        with self.assertRaisesRegex(ValueError, "镜号"):
            validate(self.data, self.folder, m)

    def test_invalid_manifest_intervals(self):
        m = {k: self.data[k] for k in ("width", "height", "fps", "duration_frames")}
        for start, end in [(False, 180), (0, 181), (10, 0)]:
            m["shots"] = [{"id": "S01", "start": start, "end": end}]
            with self.assertRaisesRegex(ValueError, "帧区间"):
                validate(self.data, self.folder, m)

    def test_wrong_object(self):
        self.data["cues"][0]["actual_target"] = "Q"
        self.blocked("指向应为 P")

    def test_hint_or_caption_leaks(self):
        self.data["events"][-1]["frame"] = 119
        self.blocked("提前揭晓")
        self.data["events"][-1]["frame"] = 120
        self.data["captions"][1]["reveals"] = "distance"
        self.blocked("提前揭晓")

    def test_missing_reveal(self):
        self.data["allow_from"]["other"] = 90
        self.blocked("缺少揭晓记录")

    def test_beat_and_tolerance(self):
        cue = self.data["cues"][1]
        cue["action_frames"][1] += 1
        self.blocked("第 2 拍偏差 1 帧")
        cue["tolerance_frames"] = 1
        validate(self.data, self.folder)
        cue["action_frames"].pop()
        self.blocked("节拍个数")

    def test_bad_caption_bounds(self):
        c = self.data["captions"][-1]
        c["start"] -= 1
        self.blocked("时间重叠")
        c["start"] += 1
        c["box"][0] = 1200
        self.blocked("越界")
        c["box"][0] = 159
        self.blocked("遮挡")
        c["box"][0] = 160
        validate(self.data, self.folder)

    def test_wav_origin_and_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.folder = Path(tmp)
            wav = self.folder / "silent.wav"
            # Inert PCM fixture with a fractional final frame.
            with wave.open(str(wav), "wb") as out:
                out.setparams((1, 2, 8000, 0, "NONE", ""))
                out.writeframes(bytes(15999 * 2))
            cue = self.data["cues"][0]
            cue["audio"] = a = dict(wav=wav.name, sha256=hashlib.sha256(wav.read_bytes()).hexdigest(),
                                    cache_key="take2", expected_key="take2")
            self.assertEqual(validate(self.data, self.folder)["coverage"]["wav"], 1)
            a["cache_key"] = "take1"
            self.blocked("缓存键")
            a["cache_key"] = "take2"
            cue["end"] = 59
            self.blocked("原速需 60 帧")
            cue["end"] = 60
            wav.write_bytes(wav.read_bytes()[:-2])
            self.blocked("摘要")
            a["sha256"] = hashlib.sha256(wav.read_bytes()).hexdigest()
            self.blocked("不完整")
            a["wav"] = str(wav)
            self.blocked("超出项目")


if __name__ == "__main__":
    unittest.main()
