"""Check font selection with temporary files, independent of installed fonts."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from font_groups import catalog, inspect_group, resolve


BUILTINS = {
    "2": ("字体2", {"title": "字魂画报体(1).ttf", "heading": "字魂童年快乐体(2).ttf",
                   "body": "字小魂温暖童稚体(3).ttf"}),
    "4": ("fonts-group4", {"title": "01-H1-ZCOOL-KuaiLe.ttf", "heading": "02-H2-ChillRoundF.ttf",
                           "body": "03-Body-Xiaolai.ttf"}),
}


class FontGroupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.extra = self.root / "extra.json"
        self.group = {"label": "新组", "folder": "组六",
                      "files": {"title": "a.ttf", "heading": "b.otf", "body": "c.ttf"}}

    def write_extra(self, group, number="6"):
        self.extra.write_text(json.dumps({number: group}, ensure_ascii=False), encoding="utf8")
        return self.extra

    def install(self, root, folder, files, missing=None):
        (root / folder).mkdir(parents=True)
        paths = {role: root / folder / name for role, name in files.items()}
        for role, path in paths.items():
            if role != missing:
                path.write_bytes(b"placeholder")
        return dict(paths, caption=paths["body"])

    def test_builtin_roles_and_captions(self):
        self.assertTrue(BUILTINS.keys() <= catalog().keys())
        for number, (folder, files) in BUILTINS.items():
            with self.subTest(number=number):
                expected = self.install(self.root, folder, files)
                self.assertEqual(resolve(number, [self.root])["paths"], expected)

    def test_first_root_with_requested_group_wins(self):
        other, first, second = [self.root / name for name in ("other", "first", "second")]
        self.install(other, *BUILTINS["4"])
        expected = self.install(first, *BUILTINS["2"])
        self.install(second, *BUILTINS["2"])
        self.assertEqual(resolve("2", [other, first, second])["paths"], expected)

    def test_incomplete_first_group_blocks_fallback_and_mixing(self):
        folder, files = BUILTINS["4"]
        self.install(self.root, folder, files)
        for missing in files:
            partial = self.root / missing
            self.install(partial, folder, files, missing=missing)
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                resolve("4", [partial, self.root])

    def test_missing_and_unknown_groups_do_not_select_another_group(self):
        self.install(self.root, *BUILTINS["2"])
        for number in ("4", "99999"):
            with self.subTest(number=number), self.assertRaises(ValueError):
                resolve(number, [self.root])

    def test_extra_group_is_available_only_when_requested(self):
        self.write_extra(self.group)
        expected = self.install(self.root, self.group["folder"], self.group["files"])
        self.assertTrue({"2", "4", "6"} <= catalog(self.extra).keys())
        self.assertEqual(resolve("6", [self.root], self.extra)["paths"], expected)
        self.assertNotIn("6", catalog())

    def test_extra_group_requires_a_new_valid_number(self):
        for number in ("2", "4", "", "six", "-6", "6.5", "0", "06"):
            with self.subTest(number=number), self.assertRaises(ValueError):
                catalog(self.write_extra(self.group, number))

    def test_extra_group_requires_all_fields_and_roles(self):
        for key in self.group:
            with self.subTest(key=key), self.assertRaises(ValueError):
                catalog(self.write_extra({k: v for k, v in self.group.items() if k != key}))
        for role in self.group["files"]:
            files = dict(self.group["files"])
            del files[role]
            with self.subTest(role=role), self.assertRaises(ValueError):
                catalog(self.write_extra(dict(self.group, files=files)))

    def test_folder_and_file_names_must_be_single_components(self):
        for name in ("..", "../a.ttf", r"..\a.ttf", "sub/a.ttf", r"sub\a.ttf", "/a.ttf", r"C:\a.ttf"):
            with self.subTest(folder=name), self.assertRaises(ValueError):
                catalog(self.write_extra(dict(self.group, folder=name)))
            files = dict(self.group["files"], title=name)
            with self.subTest(title=name), self.assertRaises(ValueError):
                catalog(self.write_extra(dict(self.group, files=files)))

    def test_duplicate_json_keys_are_rejected_even_inside_files(self):
        entry = json.dumps(self.group)
        repeated_title = entry.replace('"title":', '"title": "old.ttf", "title":')
        for raw in (f'{{"6": {entry}, "6": {entry}}}', f'{{"6": {repeated_title}}}'):
            self.extra.write_text(raw, encoding="utf8")
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                catalog(self.extra)

    def test_bad_header_and_unknown_role_cannot_pass(self):
        self.install(self.root, *BUILTINS["4"])
        group = resolve("4", [self.root])
        with self.assertRaisesRegex(ValueError, "无法识别"):
            inspect_group(group)
        with self.assertRaisesRegex(ValueError, "title"):
            inspect_group(group, {"misspelled": "字"})

    def test_no_parser_means_unmeasured(self):
        self.install(self.root, *BUILTINS["4"])
        group = resolve("4", [self.root])
        for path in group["paths"].values():
            path.write_bytes(b"OTTO")
        with patch.dict(sys.modules, {"fontTools.ttLib": None}):
            result = inspect_group(group, {"title": "课"})
        self.assertEqual(result["coverage"], "未测")
        self.assertFalse(result["checked"])

    def test_heading_and_caption_keep_separate_coverage(self):
        self.install(self.root, *BUILTINS["2"])
        group = resolve("2", [self.root])
        for path in group["paths"].values():
            path.write_bytes(b"OTTO")
        parser = MagicMock()
        font = parser.TTFont.return_value.__enter__.return_value
        font.getBestCmap.return_value = {ord("课"): "uni8BFE", ord("²"): ".notdef"}
        with patch.dict(sys.modules, {"fontTools.ttLib": parser}):
            gaps = inspect_group(group, {"heading": "课", "caption": "课²²\n′"})
            ok = inspect_group(group, {"heading": "课"})
        self.assertEqual(gaps["coverage"], "缺字")
        self.assertEqual(gaps["checked"]["caption"]["missing"], "²′")
        self.assertEqual(ok["coverage"], "所给文字有映射")
        self.assertEqual(set(ok["checked"]), {"heading"})


if __name__ == "__main__":
    unittest.main()
