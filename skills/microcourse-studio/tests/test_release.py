"""Verify version selection, recursive dependencies and read-only behavior."""
import copy
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from check_release import snapshot


class CourseIndex(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.versions = {
            "课堂": {"state": "selected", "entry": "site/index.html", "site": "site",
                     "film": "a.mp4", "source": "src", "evidence": "qa.txt"},
            "最终版": {"state": "candidate", "film": "b.mp4"},
            "旧版": {"state": "backup", "archive": "old.zip"}}
        self.index = {"courses": {"甲": self.versions, "乙": {
            "一页教案": {"state": "selected", "source": "lesson.md"}}}}
        for name in ("a.mp4", "b.mp4", "old.zip", "src/scene.js", "qa.txt", "site/index.html",
                     "site/assets/theme.css", "lesson.md"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())
        self.before = self.take()

    def take(self):
        return snapshot(copy.deepcopy(self.index), self.root)

    def compare(self):
        return snapshot(self.index, self.root, self.before)

    def test_same_html_css_changed(self):
        (self.root / "site/assets/theme.css").write_bytes(b"body{}")
        diff, = self.compare()["changes"]
        self.assertEqual((diff["course"], diff["version"]), ("甲", "课堂"))
        self.assertEqual(diff["modified"], ["site/assets/theme.css"])
        self.assertEqual(diff["review"], "旧证据待复核")

    def test_paths_added_and_removed_even_when_bytes_match(self):
        (self.root / "src/scene.js").rename(self.root / "src/next.js")
        diff, = self.compare()["changes"]
        self.assertEqual(diff["removed"], ["src/scene.js"])
        self.assertEqual(diff["added"], ["src/next.js"])

    def test_no_guess_for_final_name(self):
        self.versions["课堂"]["state"] = "backup"
        result = self.compare()
        self.assertEqual(result["unselected"], ["甲"])
        self.assertEqual(result["courses"]["甲"]["最终版"]["spec"]["state"], "candidate")
        self.versions["最终版"]["state"] = "selected"
        self.assertEqual([c["fields"] for c in self.compare()["changes"]], [["state"], ["state"]])

    def test_dual_selection_is_ambiguous(self):
        self.versions["最终版"]["state"] = "selected"
        with self.assertRaises(ValueError):
            self.take()

    def test_unavailable_and_empty_evidence(self):
        (self.root / "a.mp4").unlink()
        (self.root / "qa.txt").write_bytes(b"")
        rows = self.compare()["unavailable"]
        self.assertEqual({row[2] for row in rows}, {"film", "evidence"})

    def test_entry_must_cover_dependencies(self):
        for site in ("site/assets", "src", None):
            self.versions["课堂"]["site"] = site
            with self.assertRaises(ValueError):
                self.take()

    def test_removed_course_and_new_candidate(self):
        del self.index["courses"]["乙"]
        self.versions["v4"] = {"state": "candidate", "source": "src"}
        changes = {r["version"]: r for r in self.compare()["changes"]}
        self.assertEqual(changes["一页教案"]["removed"], ["lesson.md"])
        self.assertEqual(changes["v4"]["added"], ["src/scene.js"])

    def test_reject_unsafe_and_unknown_fields(self):
        for value in ("../a", "/a", "D:media", "D:/film", "//host/data", "x/../y", ".", "CON"):
            self.versions["最终版"]["film"] = value
            with self.assertRaises(ValueError, msg=value):
                self.take()
        self.versions["最终版"] = {"state": "candidate", "source": "src", "vidoe": "a.mp4"}
        with self.assertRaises(ValueError):
            self.take()

    def test_nested_link_and_windows_reparse_point(self):
        target = self.root / "site/assets/theme.css"
        real = Path.lstat
        for kind, flag in [(stat.S_IFLNK, 0), (stat.S_IFREG, stat.FILE_ATTRIBUTE_REPARSE_POINT)]:
            def metadata(path):
                if path == target:
                    return SimpleNamespace(st_mode=kind, st_file_attributes=flag)
                return real(path)
            with patch.object(Path, "lstat", metadata), self.assertRaises(ValueError):
                self.take()

    def test_cli_snapshot_and_comparison(self):
        index = self.root / "index.json"
        index.write_text(json.dumps(self.index), encoding="utf8")
        args = [sys.executable, str(SCRIPTS / "check_release.py"), str(index)]
        original = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        first = subprocess.run(args, capture_output=True, check=True)
        self.assertFalse(json.loads(first.stdout)["compared"])
        self.assertEqual(original, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        old = self.root / "frozen.json"
        old.write_bytes(first.stdout)
        args.extend(["--previous", str(old)])
        same = subprocess.run(args, capture_output=True, check=True)
        self.assertFalse(json.loads(same.stdout)["changes"])
        (self.root / "src/scene.js").write_bytes(b"new")
        self.assertEqual(subprocess.run(args, capture_output=True).returncode, 1)
        old.write_bytes(b"null")
        self.assertEqual(subprocess.run(args, capture_output=True).returncode, 2)
        index.write_bytes(b'{"courses":{},"courses":{}}')
        self.assertEqual(subprocess.run(args[:3], capture_output=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
