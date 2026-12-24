"""Exercise the FFmpeg protocol without media, a sound device or FFmpeg."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_media


class AudioTests(unittest.TestCase):
    def inspect(self, pts=950, peak="-1.25", tolerance=0, code=0, packets=True):
        data = "#tb 0: 1/24000\n0, 0, 0, 1024, 2048, 0xffffff\n"
        data += f"0, {pts * 24}, {pts * 24}, 1200, 2400, 0x002122\n"
        result = subprocess.CompletedProcess([], code, data if packets else "",
                                             f"[Parsed_astats_0] Peak level dB: {peak}\n")
        with patch.object(subprocess, "run", return_value=result) as run:
            end = check_media.check_audio(["ffmpeg"], 1000, tolerance)
        self.assertIn("0:a:0", run.call_args.args[0])
        return end

    def test_last_packet_counts_including_duration(self):
        self.assertEqual(self.inspect(), 1000)
        self.assertEqual(self.inspect(pts=990, tolerance=40), 1040)
        self.assertEqual(self.inspect(pts=910, tolerance=40), 960)

    def test_early_and_late_audio(self):
        for pts in (909, 991):
            with self.subTest(pts=pts), self.assertRaisesRegex(ValueError, "audio end"):
                self.inspect(pts=pts, tolerance=40)
        self.assertEqual(self.inspect(pts=150, tolerance=None), 200)

    def test_missing_empty_and_silent_audio(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            self.inspect(code=1)
        with self.assertRaisesRegex(ValueError, "determine"):
            self.inspect(packets=False)
        for peak in ("-inf", "nan", ""):
            with self.subTest(peak=peak), self.assertRaisesRegex(ValueError, "silent"):
                self.inspect(peak=peak)

    def test_invalid_tolerance_blocks_before_decode(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "media.json"
            argv = ["check_media.py", "clip.mp4", "--manifest", str(path)]
            for flag, value in ((False, 5), (True, -1), (True, True), (True, None), (True, 0.5)):
                path.write_text(json.dumps(dict(audio_required=flag, audio_end_tolerance_ms=value)),
                                encoding="utf8")
                with patch.object(sys, "argv", argv), self.assertRaisesRegex(ValueError, "tolerance"):
                    check_media.main()


if __name__ == "__main__":
    unittest.main()
