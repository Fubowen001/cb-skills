"""Exercise check.py through the actual package boundary, including a real FFmpeg export."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from check import REQUIRED, validate
from check_frames import landmarks, verify_crop
from check_delivery import align_events, observations

FFMPEG = os.environ.get("FFMPEG", "ffmpeg")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Delivery(unittest.TestCase):
    def put(self, key, data):
        path = self.root / key
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.m = m = json.loads((SKILL / "assets/project.example.json").read_text("utf8"))
        m["brief"].update(subject="科学", topic="观察光斑", text_roles=[], narration=False)
        m.update(width=96, height=64, duration_frames=12, fps=6, shots=[
            dict(id="start", route="still", visual="still", start=0, end=5),
            dict(id="after", route="local", visual="web", start=5, end=12)])
        self.expect = dict(events=["spot"], states=[dict(name="lit", start=0, end=6, value=False)],
                           allow_from={"answer": 6})
        self.obs = dict(width=96, height=64, duration_frames=12, fps=6, allow_from={"answer": 6},
                        events=[dict(kind="spot", frame=7, reveals="answer")], states=self.expect["states"])
        for stage, roles in REQUIRED.items():
            m["bundles"][stage] = {role: self.put(stage+role, role).name for role in roles}
        m["bundles"]["board"]["sample"] = self.put("sample", 1).name
        m["bundles"]["prototype"].update(expect=self.put("expected", self.expect).name,
                                          scene=self.put("shared", "single scene").name)
        final = m["bundles"]["final"]
        final.update(scene="shared", video_cues="video.json", web_cues="web.json",
                     verification="proof", classroom_trace="trace", web_frames="frames.zip")
        self.files = {k: self.root / v for k, v in final.items()}
        self.files["expect"] = self.root / "expected"
        self.put("proof", {"classroom": {"trace": "classroom_trace"}})
        self.observe()
        for stage in ("content", "board"):
            ticket = validate(m, self.root, "content", stage)
            m["approvals"][stage] = dict(fingerprint=ticket["fingerprint"], user_message="fixture")

    def observe(self):
        self.hashes = {k: [p.name, sha(p)] for k, p in self.files.items() if p.is_file()}
        for kind, name in (("video", "video.json"), ("browser", "web.json")):
            self.put(name, dict(self.obs, source_sha256=self.hashes[kind][1],
                                scene_sha256=self.hashes["scene"][1]))
        s = dict(frame=1, work="a")
        handoff = dict(route="pause", before=s, frozen=s, resumed=s, advance=2)
        self.put("trace", dict(browser_sha256=self.hashes["browser"][1], attempts=None,
            autoplay=dict(start=0, end=12, interruptions=0),
            handoffs=[handoff, dict(handoff, route="restore", first_edit="b", saved="b")]))

    def check(self):
        return observations(self.m, self.root, self.files, self.hashes, True, False, False)

    def change_web(self, **edits):
        path = self.files["web_cues"]
        self.put(path.name, dict(json.loads(path.read_text()), **edits))

    def test_continuity_even_when_both_implementations_are_wrong(self):
        self.check()
        self.obs["states"] = [dict(name="lit", start=0, end=5, value=False)]
        self.observe()
        with self.assertRaisesRegex(ValueError, "第 5 帧"):
            self.check()

    def test_cannot_skip_or_mislabel_a_spoken_action(self):
        data = dict(events=[dict(kind="on", frame=2), dict(kind="off", frame=8)],
                    cues=[dict(cue_id="explain", action_frames=[2, 8])])
        links = dict(on=["explain", 1], off=["explain", 2])
        align_events(data, links, {"explain":2})
        for bad in (dict(on=links["on"]), dict(links, off=["explain", 1]),
                    dict(links, off="无口播")):
            with self.assertRaises(ValueError):
                align_events(data, bad, {"explain":2})

    def test_cannot_backdate_or_omit_reveal(self):
        self.change_web(events=[dict(kind="spot", frame=5, reveals="answer")])
        with self.assertRaisesRegex(ValueError, "提前揭晓"):
            self.check()
        self.change_web(allow_from={"answer": 4})
        with self.assertRaisesRegex(ValueError, "揭晓条件"):
            self.check()
        self.change_web(allow_from={"answer": 6}, events=[dict(kind="spot", frame=6, reveals="answer")])
        with self.assertRaisesRegex(ValueError, "时刻不同"):
            self.check()

    def test_no_stale_sources(self):
        for field in ("scene_sha256", "source_sha256"):
            self.observe()
            self.change_web(**{field:"stale"})
            with self.assertRaisesRegex(ValueError, "实测版本"):
                self.check()

    def test_unregistered_caption_and_a_brief_early_reveal(self):
        self.obs.update(captions=[dict(text="answer", start=0, end=4, box=[1,1,64,20])])
        self.observe()
        with self.assertRaisesRegex(ValueError, "字幕"):
            self.check()
        del self.obs["captions"]
        self.obs["states"] = self.obs["states"] + [dict(name="answer", start=7, end=12, value=True)]
        self.observe()
        self.change_web(states=self.obs["states"] + [dict(name="answer", start=1, end=2, value=True)])
        with self.assertRaisesRegex(ValueError, "answer"):
            self.check()

    def test_sentence_can_span_a_camera_cut_without_losing_its_onset(self):
        self.obs["cues"] = [dict(cue_id="c", role="speaker", shot_id="start", start=3, end=11)]
        self.observe()
        self.put("expected", dict(self.expect, cue_ids=["c"], roles={"c":"speaker"},
                                  event_links={"spot":"先自行判断"}))
        observations(self.m,self.root,self.files,self.hashes,True,True,False)

    def test_missing_evidence_blocks_fingerprint(self):
        del self.m["bundles"]["final"]["verification"]
        self.files["web_frames"].write_bytes(b"incomplete")
        with self.assertRaisesRegex(ValueError, "实测表"):
            validate(self.m, self.root, "content", "final")

    def test_region_must_match_decoded_frame(self):
        from PIL import Image, ImageDraw
        frame = Image.new("RGB", (96,64), "white")
        ImageDraw.Draw(frame).text((10, 5), "word", fill="black")
        path = self.root / "region.png"
        frame.crop((10, 5, 60, 30)).save(path)
        verify_crop(frame, [10,5,50,25], path, 1)
        with self.assertRaisesRegex(ValueError, "画面不符"):
            verify_crop(frame, [15,5,50,25], path, 1)
        with self.assertRaisesRegex(ValueError, "越界"):
            verify_crop(frame, [90,5,50,25], path, 1)

    @unittest.skipUnless(shutil.which(FFMPEG), "requires ffmpeg")
    def test_real_decode_and_wrong_classroom_frame(self):
        from PIL import Image
        subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=gray:s=96x64:r=6:d=2",
                        "-c:v", "libx264", "-f", "mp4", "-y", str(self.files["video"])], check=True)
        self.observe()
        def capture(bad):
            with ZipFile(self.files["web_frames"], "w") as archive:
                for frame in landmarks(self.m["shots"], self.obs):
                    with archive.open(f"{frame}.png", "w") as fp:
                        Image.new("RGB", (96,64), "black" if frame == bad else "gray").save(fp,"PNG")
        capture(None)
        ticket = validate(self.m, self.root, "content", "final")
        self.m["approvals"]["final"] = dict(fingerprint=ticket["fingerprint"], user_message="fixture")
        result = validate(self.m, self.root, "final")
        self.assertEqual(result["quality"]["media"]["frames"], 12)
        capture(4)
        with self.assertRaisesRegex(ValueError, "第 4 帧"):
            validate(self.m, self.root, "content", "final")
