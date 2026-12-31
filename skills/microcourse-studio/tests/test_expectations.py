import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import check_media
from check_cues import validate
from check_expectations import compare


class ExpectedTests(unittest.TestCase):
    def setUp(self):
        self.data, self.plan = (json.loads((SKILL / "assets" / filename).read_text(encoding="utf8"))
                                for filename in ("cues.example.json", "expected.example.json"))

    def run_checks(self):
        validate(self.data, SKILL)
        return compare(self.data, self.plan)

    def rejects(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            self.run_checks()

    def test_example(self):
        self.assertEqual(self.run_checks()["compared_intervals"], 5)

    def test_label_hit(self):
        self.data["protected"][-1]["box"][0] = 139
        self.rejects("点名 / 浮窗")
        self.data["protected"][-1]["box"][0] = 140
        self.run_checks()
        self.data["protected"][-1]["start"] = 40
        self.rejects("缺少同帧测量")

    def test_gap(self):
        self.data["captions"][0]["box"][1] = 640
        self.rejects("10 px")

    def test_silent_interval_and_role(self):
        c = self.data["captions"][0]
        c.update(start=61, end=89)
        self.rejects("口播区间")
        c.update(start=0, end=60, role="one")
        self.data["cues"][0]["role"] = "two"
        self.rejects("角色")

    def test_both_streams_incomplete(self):
        for field in ("spoken_frames", "action_frames"):
            self.data["cues"][1][field].pop()
        self.rejects("应有 3 拍")

    def test_incomplete_end(self):
        for field in ("cues", "captions", "events"):
            self.data[field].pop()
        self.rejects("台词清单|对应的台词编号")

    def test_feedback(self):
        self.data["events"][2]["frame"] = 179
        self.rejects("关键事件顺序")
        self.data["events"].pop()
        self.rejects("缺失或重名")

    def test_overlapping_dialogue(self):
        self.data["cues"][0]["end"] = 100
        self.rejects("口播重叠")
        del self.plan["one_speaker"]
        self.run_checks()

    def test_early_unmarked_text(self):
        self.data["captions"][1]["text"] = "一、二、三！"
        self.rejects("分句")
        self.data["captions"][1].update(text="一、二……", end=119)
        self.data["captions"][2].pop("reveals")
        self.data["captions"][2]["start"] = 119
        self.rejects("字幕提前揭晓")

    def test_missing_captions(self):
        del self.data["captions"]
        self.rejects("字幕缺失")

    def test_independent_timestamps(self):
        self.data["events"][3]["frame"] += 13
        self.rejects("相差 13 帧")
        self.plan["sync"][0][0] = 13
        self.run_checks()

    def test_unchecked_wav(self):
        self.plan["wav_ids"] = ["ask"]
        self.rejects("未核对指定录音")

    def test_misspelled_key(self):
        self.plan["caption"] = {}
        self.rejects("未知字段")


class MediaTests(unittest.TestCase):
    def test_audio_policy_and_exact_file(self):
        # Check the FFmpeg mapping and verify an incorrect file never reaches FFmpeg.
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "fixture.mp4"
            video.write_bytes(b"fixture")
            spec = Path(folder) / "manifest.json"
            argv = ["check_media.py", str(video), "--manifest", str(spec)]
            config = dict(width=80, height=60, fps=30, duration_frames=10,
                          video_sha256=hashlib.sha256(video.read_bytes()).hexdigest())
            with patch.object(sys, "argv", argv), patch.object(subprocess, "check_output") as run, \
                    patch.object(check_media, "check_audio", return_value=333.333) as audio:
                for flag, mapping in ((True, "0:a"), (False, "0:a?")):
                    audio.reset_mock()
                    config["audio_required"] = flag
                    spec.write_text(json.dumps(config), encoding="utf8")
                    run.side_effect = [b"YUV4MPEG2 W80 H60 F30:1", "frame=10\nprogress=end"]
                    check_media.main()
                    self.assertIn(mapping, run.call_args.args[0])
                    self.assertEqual(audio.called, flag)
                run.reset_mock()
                video.write_bytes(b"other")
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    check_media.main()
                run.assert_not_called()
                audio.assert_not_called()


if __name__ == "__main__":
    unittest.main()
