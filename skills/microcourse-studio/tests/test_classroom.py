import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from check_classroom import validate_classroom


class ClassroomTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.files = {key: Path(work.name) / key for key in ("browser", "video_cues", "live")}
        self.files["browser"].write_bytes(b"<main>demo</main>")
        self.files["video_cues"].write_bytes((SKILL / "assets" / "cues.example.json").read_bytes())
        anchor = {"frame": 45, "work": "P", "audio_ms": 1500}
        self.trace = {
            "browser_sha256": hashlib.sha256(self.files["browser"].read_bytes()).hexdigest(),
            "autoplay": {"start": 0, "end": 180, "interruptions": 0},
            "handoffs": [
                dict(route="pause", before=anchor, frozen=anchor, resumed=anchor, advance=49),
                dict(route="restore", before=anchor, frozen=anchor, resumed=anchor, advance=46,
                     first_edit="Q", saved="Q"),
                dict(route="branch", before=anchor, frozen=anchor, advance=93,
                     first_edit="R", saved="R", resumed={"frame": 90, "work": "R", "audio_ms": 3000},
                     expected_cue="count", heard_cue="count", caption_cue="count"),
            ],
            "attempts": [
                {"events": ["edit", {"submit": "i1"}, "hint", "edit", {"submit": "i2"}], "first": "i1"},
                {"events": ["demo", {"submit": "d1"}], "first": None},
                {"events": ["demo", "undo", "edit", {"submit": "d2"}], "first": None},
            ],
        }

    def check(self, narration=True, answers=True):
        self.files["live"].write_text(json.dumps(self.trace), encoding="utf8")
        return validate_classroom({"trace": "live"}, self.files, 30, 180, narration, answers)

    def test_mid_sentence_pause_and_independent_before_help(self):
        result = self.check()
        self.assertEqual(result["handoffs"], 3)
        self.assertEqual(result["attempts"], 3)

    def test_exact_sentence_start_in_fractional_milliseconds(self):
        path = self.files["video_cues"]
        timeline = json.loads(path.read_text(encoding="utf8"))
        timeline["cues"][1]["start"] = 125
        path.write_text(json.dumps(timeline), encoding="utf8")
        step = self.trace["handoffs"][-1]
        step.update(advance=128, resumed=dict(frame=125, work="R", audio_ms=125000/30))
        self.check()
        step["resumed"]["audio_ms"] += 1
        with self.assertRaisesRegex(ValueError, "句中"):
            self.check()
        timeline["cues"][1]["start"] = 92
        path.write_text(json.dumps(timeline), encoding="utf8")
        step["resumed"].update(frame=92, audio_ms=(92/30)*1000)
        self.check()
        timeline["cues"] = [dict(cue_id="count", start=64, end=150)]
        path.write_text(json.dumps(timeline), encoding="utf8")
        step["resumed"].update(frame=4, audio_ms=(4/30)*1000)
        self.check()

    def test_changed_plan_must_not_cut_in_or_read_wrong_cue(self):
        sample = self.trace["handoffs"][-1]
        for change in (dict(resumed=dict(frame=91, work="R", audio_ms=3033)),
                       dict(resumed=dict(frame=90, work="R", audio_ms=3001)),
                       dict(expected_cue="ask"), dict(heard_cue="ask"), dict(caption_cue="answer")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.trace["handoffs"][-1] = dict(sample, **change)
                self.check()

    def test_first_input_state_saved_and_restored(self):
        sample = self.trace["handoffs"][1]
        for change in (dict(first_edit="P"), dict(saved="P"), dict(advance=45),
                       dict(frozen=dict(sample["before"], frame=46)),
                       dict(resumed=dict(sample["before"], audio_ms=1520))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.trace["handoffs"][1] = dict(sample, **change)
                self.check()

    def test_auto_completed_work_never_enters_independent_archive(self):
        for events in (["demo"], ["demo", "undo", "edit"], ["teacher", "edit"], ["hint", "retry", "edit"]):
            bad = dict(events=events + [{"submit": "f"}], first="f")
            self.trace["attempts"].append(bad)
            with self.subTest(events=events), self.assertRaises(ValueError):
                self.check()
            self.trace["attempts"].pop()
        self.trace["attempts"][0]["first"] = "i2"
        with self.assertRaises(ValueError):
            self.check()

    def test_no_voice_no_records(self):
        self.trace["attempts"] = None
        self.trace["handoffs"].pop()
        for step in self.trace["handoffs"]:
            for field in ("before", "frozen", "resumed"):
                step[field].pop("audio_ms", None)
        self.files.pop("video_cues")
        self.check(False, False)
        with self.assertRaises(ValueError):
            self.check(False, True)

    def test_declared_branch_cannot_be_skipped(self):
        self.files["expect"] = self.files["live"].with_name("expect")
        self.files["expect"].write_text('{"resume_routes":["restore","branch"]}', encoding="utf8")
        self.check()
        self.trace["handoffs"].pop()
        with self.assertRaisesRegex(ValueError, "branch"):
            self.check()
        self.files["expect"].write_text('{}', encoding="utf8")
        self.check()

    def test_missing_coverage_or_other_browser(self):
        self.trace["autoplay"]["end"] = 179
        with self.assertRaises(ValueError):
            self.check()
        self.trace["autoplay"]["end"] = 180
        handoffs = self.trace["handoffs"]
        self.trace["handoffs"] = handoffs[:1]
        with self.assertRaises(ValueError):
            self.check()
        self.trace["handoffs"] = handoffs
        self.files["browser"].write_bytes(b"<main>changed</main>")
        with self.assertRaises(ValueError):
            self.check()
