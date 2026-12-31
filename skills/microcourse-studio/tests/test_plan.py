"""Check the scope selected from an assistant's interpretation of a request."""
from pathlib import Path
import sys
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from plan import plan


class PlanningTests(unittest.TestCase):
    def selected(self, products, features=(), mode="create"):
        result = plan(products, features, mode)
        ids = [row["id"] for row in result["checks"]]
        self.assertEqual(len(ids), len(set(ids)), "同一验收项只选一次")
        self.assertEqual(result["stages"], sorted(set(result["stages"])))
        for row in result["checks"]:
            self.assertIn(row["stage"], result["stages"])
            self.assertTrue(row["text"].strip())
            self.assertEqual(row["status"], "未测")
        return set(ids)

    def test_topic_alone_starts_with_content(self):
        self.assertEqual(plan([])["stages"], ["00", "01"])
        self.assertEqual(self.selected([]), self.selected(["draft"]))
        self.assertTrue({"01", "05", "06"} <= self.selected([]))

    def test_course_expands_to_one_film_and_live_classroom(self):
        result = plan(["course"])
        self.assertEqual(result["products"], ["video", "web"])
        self.assertEqual(result, plan(["web", "video"], ["flow", "handoff"]))
        self.assertEqual(result, plan(["course", "web", "video"], ["flow"]))
        self.assertEqual(result["web_checks"], ["flow"])
        ids = self.selected(["course"])
        self.assertTrue({"01", "增1", "19", "21", "增5", "27", "32", "34", "36"} <= ids)
        self.assertTrue({"14", "增4", "29"} <= ids)
        self.assertFalse({"23", "24", "25", "38", "39"} & ids)
        self.assertNotIn("experiment", result["features"])
        self.assertNotIn("capture", result["features"])

    def test_course_respects_signed_scope_and_limited_requests(self):
        with self.assertRaisesRegex(ValueError, "combined"):
            plan(["course"], brief={"presentation": "film"})
        combined = {"presentation":"combined", "narration":False}
        review = plan(["course"], mode="review", brief=combined)
        self.assertTrue(review["read_only"])
        self.assertNotIn("narration", review["features"])
        self.assertIn("handoff", review["features"])
        self.assertNotIn("增5", self.selected(["video"]))
        self.assertNotIn("增5", self.selected(["draft"]))
        self.assertNotIn("34", self.selected(["web"], ["handoff"]))
        self.assertIn("38", self.selected(["course", "editor"]))

    def test_script_has_learning_checks_without_production(self):
        self.assertEqual(plan(["script"])["stages"], ["00", "01"])
        self.assertTrue({"01", "05", "06", "07"} <= self.selected(["script"]))

    def test_experiment_can_stop_at_design(self):
        self.assertIn("增2", self.selected(["draft"], ["experiment"]))
        self.assertEqual(plan(["draft"], ["experiment"])["stages"], ["00", "01"])

    def test_guide_does_not_start_course_production(self):
        self.assertFalse({"02", "03", "04", "05", "06", "07"} &
                         set(plan(["guide"])["stages"]))

    def test_web_feature_checks_are_independent(self):
        specific = {"10", "22", "23", "24", "25", "增5"}
        base = self.selected(["web"])
        self.assertTrue({"18", "19", "20", "21"} <= base)
        self.assertFalse(specific & base)
        self.assertFalse({"03", "05", "06"} & set(plan(["web"])["stages"]))
        for feature, expected in (("overlay", {"10", "22", "23"}),
                                  ("retry", {"24", "25"}), ("handoff", {"增5"})):
            with self.subTest(feature=feature):
                ids = self.selected(["web"], [feature])
                self.assertEqual(ids & specific, expected)
                self.assertTrue(base <= ids)
        self.assertIn("增1", self.selected(["web"], ["handoff"]))

    def test_web_with_voice_does_not_require_film(self):
        ids = self.selected(["web"], ["narration", "retry"])
        self.assertTrue({"15", "24", "25"} <= ids)
        self.assertFalse({"05", "06"} & set(plan(["web"], ["narration"])["stages"]))

    def test_silent_video_and_explicit_narration(self):
        for features in ([], ["silent"]):
            with self.subTest(features=features):
                self.assertNotIn("03", plan(["video"], features)["stages"])
                self.assertTrue({"32", "33", "34"} <= self.selected(["video"], features))
        self.assertTrue({"14", "15", "16", "增4"} <=
                        self.selected(["video"], ["narration"]))

    def test_voice_alone_and_preview_are_terminal_deliverables(self):
        self.assertIn("15", self.selected(["voice"]))
        self.assertFalse({"02", "04", "05", "06"} & set(plan(["voice"])["stages"]))
        preview = self.selected(["preview"], ["capture", "detail"])
        self.assertTrue({"27", "增6", "30"} <= preview)
        self.assertNotIn("06", plan(["preview"])["stages"])
        self.assertNotIn("38", preview)

    def test_editable_project_and_migration_are_distinct(self):
        self.assertNotIn("38", self.selected(["video"], ["archive"]))
        self.assertIn("39", self.selected(["web"], ["archive"]))
        self.assertIn("38", self.selected(["editor"]))
        self.assertFalse({"02", "03", "04", "05"} & set(plan(["editor"])["stages"]))

    def test_multiple_outputs_retain_checks_without_duplicates(self):
        result = self.selected(["web", "video", "editor", "web"],
                               ["retry", "detail", "capture", "retry"])
        self.assertTrue({"20", "24", "25", "27", "增6", "34", "38"} <= result)
        self.assertEqual(result, self.selected(["editor", "video", "web"],
                                               ["detail", "retry", "capture"]))

    def test_existing_course_review_cannot_sign_off(self):
        for mode in ("review", "retro"):
            with self.subTest(mode=mode):
                self.assertIs(plan(["video"], mode=mode)["read_only"], True)
                self.assertIn("34", self.selected(["video"], mode=mode))
        changed = plan(["web"], ["overlay"], mode="repair")
        self.assertIs(changed["read_only"], False)
        self.assertIn("23", self.selected(["web"], ["overlay"], mode="repair"))

    def test_complete_retrospective_reaches_every_stage_and_id(self):
        products = ["web", "video", "editor"]
        features = ["overlay", "retry", "handoff", "experiment", "archive",
                    "narration", "detail", "capture"]
        expected = {f"{i:02d}" for i in range(1, 40)} | {f"增{i}" for i in range(1, 8)}
        self.assertEqual(self.selected(products, features, "retro"), expected)
        rows = plan(products, features, "retro")["checks"]
        by_id = {row["id"]: row["stage"] for row in rows}
        # Adding checks inside a stage must not renumber existing project records.
        for stage, (start, end) in enumerate(((1, 4), (5, 8), (9, 13), (14, 17),
                                              (18, 26), (27, 31), (32, 35), (36, 39))):
            with self.subTest(stage=stage):
                for number in range(start, end + 1):
                    self.assertEqual(by_id[f"{number:02d}"], f"{stage:02d}")
                if stage < 7:
                    self.assertEqual(by_id[f"增{stage + 1}"], f"{stage:02d}")

    def test_unknown_or_conflicting_inputs_cannot_expand_scope(self):
        for args in [(["unknown"],), (["web"], ["unknown"]), (["video"], [], "unknown"),
                     (["video"], ["silent", "narration"]), (["voice"], ["silent"])]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                plan(*args)

    def test_review_of_one_reading_keeps_timing_without_new_course(self):
        result = plan(["video"], ["narration"], "review", "speech")
        ids = {row["id"] for row in result["checks"]}
        self.assertTrue(result["read_only"])
        self.assertTrue({"15", "17", "增4", "29", "33", "34"} <= ids)
        self.assertFalse({"02", "04"} & set(result["stages"]))
        self.assertNotIn("38", ids)

    def test_hint_only_does_not_require_a_nonexistent_arc(self):
        ids = self.selected(["web"], ["hint"])
        self.assertTrue({"10", "22"} <= ids)
        self.assertFalse({"23", "24", "25", "26"} & ids)
        self.assertIn("26", self.selected(["web"], ["motion"]))

    def test_only_repair_web_interactions(self):
        result = plan(["web"], ["overlay", "retry", "handoff"], "repair", "interaction")
        ids = {row["id"] for row in result["checks"]}
        self.assertTrue({"04", "22", "23", "24", "25", "增5"} <= ids)
        self.assertFalse({"01", "14", "34", "38"} & ids)

    def test_repair_path_checks_opening_and_migration(self):
        scope = plan(["editor"], ["archive"], "repair", "delivery")
        self.assertEqual(scope["stages"], ["00", "07"])
        self.assertIn("39", {row["id"] for row in scope["checks"]})

    def test_bad_focus_is_not_silently_dropped(self):
        for products, features, mode, focus in [
            (["draft"], [], "create", "interaction"),
            (["video"], ["silent"], "review", "speech"),
            (["web"], [], "repair", "unknown"),
            (["voice"], [], "review", "layout"),
            (["guide", "web"], [], "create", None),
            (["web"], ["capture"], "create", None),
        ]:
            with self.subTest(focus=focus), self.assertRaises(ValueError):
                plan(products, features, mode, focus)

    def test_open_ended_task_without_numeric_grading(self):
        result = plan(["web"], ["flow"])
        self.assertEqual(result["web_checks"], ["flow"])
        ids = {row["id"] for row in result["checks"]}
        self.assertIn("19", ids)
        self.assertFalse(ids & {"22", "23", "24", "25"})
        self.assertEqual(plan(["script"], ["flow"])["web_checks"], [])
        self.assertEqual(plan(["video"], ["capture", "flow", "retry"])["web_checks"],
                         ["flow", "retry"])
        self.assertEqual(plan(["web"], ["flow"], "repair", "layout")["web_checks"], [])

    def test_animation_without_voice_or_text_keeps_visible_event_checks(self):
        brief = {"presentation": "film", "text_roles": [], "narration": False}
        result = plan(["video"], brief=brief)
        self.assertNotIn("silent", result["features"])  # Sound effects may remain.
        ids = {row["id"] for row in result["checks"]}
        self.assertFalse(ids & {"08", "11", "14", "19", "29"})
        self.assertTrue({"09", "18", "27", "31", "33", "34"} <= ids)
        self.assertEqual(plan(["video"], ["silent"], brief=brief)["checks"], result["checks"])
        self.assertNotIn("fonts", brief)

    def test_standalone_web_does_not_inherit_film_tracks(self):
        for brief in ({}, {"text_roles": [], "narration": True}):
            self.assertEqual(plan(["web"], ["flow"], brief=brief), plan(["web"], ["flow"]))
        page = plan(["web"], ["narration"], brief={"narration": False})
        self.assertIn("15", {r["id"] for r in page["checks"]})

    def test_manifest_respects_authored_scope_and_old_defaults(self):
        for brief in ({}, {"text_roles":["title"], "narration":True}):
            ids = {r["id"] for r in plan(["video"], brief=brief)["checks"]}
            self.assertTrue({"08", "11", "15", "29"} <= ids)
        self.assertFalse({"08", "29"} & self.selected(["video"], ["silent"]))
        for features, brief in [(["narration"], {"narration":False}),
                                (["silent"], {"narration":True}),
                                ([], {"text_roles":"title"}), ([], {"narration":"false"})]:
            with self.subTest(brief=brief), self.assertRaises(ValueError):
                plan(["video"], features, brief=brief)

    def test_plan_does_not_inherit_earlier_evidence(self):
        earlier = plan(["web"], ["retry"])
        earlier["checks"][0]["status"] = "通过"
        later = plan(["web"], ["handoff"])
        self.assertTrue(all(row["status"] == "未测" for row in later["checks"]))
        self.assertNotIn("24", {row["id"] for row in later["checks"]})


if __name__ == "__main__":
    unittest.main()
