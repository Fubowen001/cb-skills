import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_speech as speech


RATE = 8000
VOICE = np.tile([5000, -5000], RATE // 2)


class NarrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.files = dict(video=self.base/"film.mp4", browser=self.base/"page.html",
                          video_cues=self.base/"cues.json", mix=self.base/"mix.wav")
        self.files["browser"].write_text('<audio src="mix.wav"></audio>')
        self.files["mix"].write_bytes(b"delivery")
        self.files["video_cues"].write_text(json.dumps({"cues": [
            {"start": 0, "end": 25, "cue_id": "in"},
            {"start": 75, "end": 100, "cue_id": "out"}]}))
        self.wav("a", np.r_[VOICE, np.zeros(3*RATE)])
        self.wav("b", np.r_[np.zeros(3*RATE), VOICE])
        self.mix = np.r_[VOICE, np.zeros(2*RATE), VOICE].astype(np.float32)/32768

    def wav(self, key, samples, rate=RATE):
        path = self.base/f"{key}.wav"
        with wave.open(str(path), "wb") as stream:
            stream.setparams((1, 2, rate, 0, "NONE", "NONE"))
            stream.writeframes(samples.astype("<i2").tobytes())
        self.files[key] = path
        return path

    def check(self, *decoded, combined=True, keys=None):
        data = dict(stems=keys or ["a", "b"])
        if combined:
            data["web_audio"] = "mix"
        with patch.object(speech, "decode", side_effect=decoded or [self.mix, self.mix]):
            return speech.validate_speech(data, self.files, 25, 100, combined)

    def test_two_seconds_exactly_across_roles_passes(self):
        self.assertEqual(self.check()["longest_seconds"], 2)
        self.assertEqual(self.check(combined=False)["over_limit"], 0)
        payload = base64.b64encode(b"delivery").decode()
        self.files["browser"].write_text(f'<audio src="data:audio/mp4;base64,{payload}"></audio>')
        self.assertEqual(self.check()["over_limit"], 0)

    def test_one_sample_too_long_even_with_ambient_sound(self):
        self.wav("b", np.r_[np.zeros(3*RATE+1), VOICE[1:]])
        with self.assertRaisesRegex(ValueError, "超过 2 秒"):
            self.check(self.mix + .1, self.mix + .1)

    def test_opening_tail_and_within_one_line(self):
        for pcm in (np.r_[np.zeros(3*RATE), VOICE], np.r_[VOICE, np.zeros(3*RATE)],
                    np.r_[VOICE[:RATE//2], np.zeros(3*RATE), VOICE[:RATE//2]]):
            with self.subTest(), self.assertRaisesRegex(ValueError, "超过 2 秒"):
                self.wav("single", pcm)
                self.check(keys=["single"])

    def test_cli_reports_positions_and_ignores_click(self):
        pcm = np.r_[VOICE, np.zeros(3*RATE)]
        pcm[2*RATE] = 8192
        path = self.wav("single", pcm)
        run = subprocess.run([sys.executable, speech.__file__, path], capture_output=True)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(json.loads(run.stdout)["gaps"], [
            dict(start_sample=RATE, end_sample=4*RATE, seconds=3)])

    def test_no_voice_and_missing_tail(self):
        self.wav("silent", np.zeros(4*RATE))
        with self.assertRaisesRegex(ValueError, "无可测人声"):
            self.check(keys=["silent"])
        self.wav("short", VOICE)
        with self.assertRaisesRegex(ValueError, "长度"):
            self.check(keys=["short"])
        self.wav("b", VOICE)
        with self.assertRaisesRegex(ValueError, "整课长度"):
            self.check()
        self.files["a"].write_bytes(self.files["a"].read_bytes()[:-2])
        with self.assertRaisesRegex(ValueError, "截断"):
            self.check(keys=["a"])

    def test_click_across_an_analysis_window_does_not_reset_gap(self):
        for position in (2*RATE-1, 2*RATE):
            audio = np.r_[VOICE, np.zeros(3*RATE), VOICE].astype(np.float32)/32768
            audio[position:position+2] = .5
            self.assertEqual(speech.measure(speech.activity(audio, RATE), RATE)["longest_seconds"], 3)

    def test_short_cut_in_final_mix_extends_two_second_gap(self):
        for cut in (1, 80, RATE//8):
            mix = self.mix.copy()
            mix[RATE - cut:RATE] = 0
            with self.assertRaisesRegex(ValueError, "成片混音"):
                self.check(mix, mix)

    def test_different_or_unreferenced_mix(self):
        with self.assertRaisesRegex(ValueError, "成片混音"):
            self.check(np.zeros_like(self.mix))
        with self.assertRaisesRegex(ValueError, "Web 音源"):
            self.check(self.mix, np.roll(self.mix, RATE))
        self.files["browser"].write_text('<!-- mix.wav --><audio src="stale.wav"></audio>')
        with self.assertRaisesRegex(ValueError, "Web 入口"):
            self.check()

    def test_dynamic_playback_requires_full_matching_responses(self):
        self.files["browser"].write_text("<script>startLesson()</script>")
        self.files["trace"] = self.base/"trace.json"
        data = dict(stems=["a", "b"], web_trace="trace")
        trace = dict(rate=RATE, browser_sha256=hashlib.sha256(self.files["browser"].read_bytes()).hexdigest(),
                     segments=[dict(source=key, response_sha256=hashlib.sha256(self.files[key].read_bytes()).hexdigest(),
                                    start_sample=i*2*RATE, end_sample=(i+1)*2*RATE, playback_rate=1)
                               for i, key in enumerate(["a", "b"])])
        def run():
            self.files["trace"].write_text(json.dumps(trace))
            decoded = [self.mix, self.mix[:2*RATE], self.mix[2*RATE:]]
            with patch.object(speech, "decode", side_effect=decoded):
                return speech.validate_speech(data, self.files, 25, 100, True)
        self.assertEqual(run()["over_limit"], 0)
        for key, value in [("start_sample", 2*RATE+1), ("response_sha256", "stale"),
                           ("playback_rate", 1.1), ("playback_rate", True)]:
            with self.subTest(field=key), patch.dict(trace["segments"][1], {key: value}):
                with self.assertRaises(ValueError):
                    run()
        trace["segments"].pop()
        with self.assertRaisesRegex(ValueError, "未覆盖"):
            run()
        self.files["browser"].write_text("old")
        with self.assertRaisesRegex(ValueError, "版本"):
            run()

    @unittest.skipUnless(shutil.which(os.environ.get("FFMPEG", "ffmpeg")), "requires FFmpeg")
    def test_real_aac_roundtrip(self):
        pcm = np.cos(2*np.pi*430*np.arange(RATE)/RATE)*8000
        self.wav("dry", np.r_[pcm, np.zeros(2*RATE), pcm])
        self.files["mix"] = self.base/"mix.m4a"
        self.files["browser"].write_text('<audio src="mix.m4a"></audio>')
        ff = [os.environ.get("FFMPEG", "ffmpeg"), "-nostdin", "-v", "error"]
        subprocess.run(ff + ["-i", self.files["dry"], "-ar", "24000", "-c:a", "aac",
                             self.files["mix"]], check=True)
        subprocess.run(ff + ["-f", "lavfi", "-i", "color=black:s=32x32:d=4",
                             "-i", self.files["mix"], "-c:v", "mpeg4", "-c:a", "copy",
                             self.files["video"]], check=True)
        result = speech.validate_speech(dict(stems=["dry"], web_audio="mix"), self.files, 25, 100, True)
        self.assertEqual(result["over_limit"], 0)

    def test_cue_miss_and_unlisted_speech(self):
        path = self.files["video_cues"]
        for start, message in ((25, "未测到人声"), (75, "未落入")):
            path.write_text(json.dumps({"cues": [dict(start=start, end=start+25, cue_id="x")]}))
            with self.assertRaisesRegex(ValueError, message):
                self.check()

    def test_claimed_beat_inside_a_quiet_interval(self):
        cue = dict(start=0, end=100, cue_id="x", spoken_frames=[50])
        self.files["video_cues"].write_text(json.dumps({"cues": [cue]}))
        with self.assertRaisesRegex(ValueError, "口播落点"):
            self.check()


if __name__ == "__main__":
    unittest.main()
