"""Check observed handoffs, media seeks and first-answer archives from one browser build."""
import hashlib
import json
import math


def require(ok, why):
    if not ok:
        raise ValueError(why)


def named(value):
    return isinstance(value, str) and bool(value.strip())


def check_attempts(rows):
    require(isinstance(rows, list), "缺少首答实测")
    covered = set()
    for row in rows:
        history = row["events"]
        require(isinstance(history, list) and history, "缺少本题操作记录")
        origin, first, ids = set(), None, set()
        for event in history:
            if isinstance(event, str):
                require(event in ("edit", "demo", "teacher", "hint", "undo", "retry"), "未知首答操作")
                if event != "undo" or "demo" in origin:
                    origin.add(event)
                continue
            require(isinstance(event, dict) and set(event) == {"submit"} and named(event["submit"])
                    and event["submit"] not in ids, "缺少独立的提交编号")
            if not ids:
                if "demo" in origin:
                    covered.add("undo" if "undo" in origin else "demo")
                elif not origin.intersection({"teacher", "hint"}):
                    require("edit" in origin, "没有学生输入就记录首答")
                    first = event["submit"]
                    covered.add("independent")
            ids.add(event["submit"])
        require(ids and row["first"] == first, "独立首答与实际输入、示范或提示记录不符")
    require(covered == {"independent", "demo", "undo"}, "分别实测独立首答、接手示范和示范后撤回")


def check_handoff(row, fps, duration, narration, timeline):
    route = row["route"]
    require(route in ("pause", "restore", "continue", "branch"), "未知续讲路径")
    before, frozen, resumed = (row[k] for k in ("before", "frozen", "resumed"))
    for sample in (before, frozen, resumed):
        frame = sample["frame"]
        require(type(frame) is int and 0 <= frame < duration and named(sample["work"]), "缺有效帧或现场作品")
        if narration:
            ms = sample["audio_ms"]
            require(type(ms) in (float, int) and math.isfinite(ms) and 0 <= ms * fps < duration * 1000
                    and abs(ms * fps - frame * 1000) <= 1000, "媒体起点与画面偏差超过一帧")
    require(before["frame"] > 0 and before == frozen, "接管或暂停未原位冻结")
    require(type(row["advance"]) is int and resumed["frame"] < row["advance"] <= duration, "续播后未推进")
    if route != "pause":
        require(named(row["first_edit"]) and row["first_edit"] != before["work"], "首次输入未改变作品")
        require(row["saved"] == row["first_edit"], "本班方案未保留")
        if route != "restore":
            require(resumed["work"] == row["saved"], "现场续讲丢失本班方案")
    if route in ("pause", "restore"):
        require(before == resumed, "没有从原位置恢复")
    if route == "continue":
        require(before["frame"] == resumed["frame"] and before.get("audio_ms") == resumed.get("audio_ms"),
                "变更讲解位置须实测 branch 续讲")
    if narration and route == "branch":
        # A pause may resume within a word. A changed route must start a whole sentence.
        at = round(resumed["audio_ms"] * 1000)
        cue = next((c for c in timeline["cues"] if round(c["end"] * 1_000_000 / fps) > at), None)
        require(cue and 0 <= round(cue["start"] * 1_000_000 / fps) - at <= 2_000_000,
                "变更方案后截入句中或等候超过两秒")
        key = cue["cue_id"]
        require(named(key) and key == row["expected_cue"] == row["heard_cue"], "实际续讲与本班方案不符")
        if any(c.get("cue_id") == key for c in timeline.get("captions", [])) or "caption_cue" in row:
            require(row["caption_cue"] == key, "续讲字幕与第一句人声不一致")
    return route


def validate_classroom(data, files, fps, duration_frames, narration, records_answers=None):
    """Use manifest-resolved file keys only. Do not execute application code."""
    try:
        trace = json.loads(files[data["trace"]].read_text(encoding="utf-8-sig"))
        with files["browser"].open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        require(trace["browser_sha256"] == digest, "课堂实测与交付入口版本不符")
        auto = trace["autoplay"]
        require(all(type(auto[k]) is int and auto[k] == v for k, v in
                    (("start", 0), ("end", duration_frames), ("interruptions", 0))), "自动播放未连续走完全课")
        timeline = None
        if narration:
            timeline = json.loads(files["video_cues"].read_text(encoding="utf-8-sig"))
            require(timeline["fps"] == fps and timeline["duration_frames"] == duration_frames
                    and timeline["cues"], "缺少匹配的逐句时间轴")
        handoffs = trace["handoffs"]
        require(isinstance(handoffs, list), "缺少接管过程实测")
        routes = {check_handoff(row, fps, duration_frames, narration, timeline) for row in handoffs}
        require("pause" in routes and len(routes) >= 2, "须分别实测暂停原位继续和接手改动后续讲")
        if "expect" in files:
            plan = json.loads(files["expect"].read_text(encoding="utf-8-sig"))
            required = plan.get("resume_routes", ["restore"])
            require(isinstance(required, list) and required and
                    all(path in ("restore", "continue", "branch") for path in required), "初版续讲路径无效")
            require(set(required) <= routes, f"缺少初版续讲实测 {sorted(set(required) - routes)}")
        rows = trace["attempts"]
        if records_answers is not None:
            require(records_answers is (rows is not None), "首答记录能力与课堂实测不符")
        if rows is not None:
            check_attempts(rows)
        return {"handoffs": len(handoffs), "routes": sorted(routes), "attempts": len(rows or [])}
    except (KeyError, AttributeError, TypeError, OSError, OverflowError) as exc:
        raise ValueError(f"课堂证据缺失或格式错误 {exc}") from exc
