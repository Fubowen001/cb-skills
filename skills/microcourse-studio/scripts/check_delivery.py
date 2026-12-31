"""Bind measurements to the actual delivery before certifying it or requesting approval."""
import json
import math

from check_cues import validate as validate_cues, require
from check_expectations import check_states
from check_media import validate_media


def read(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(data, dict), f"{path.name} 需要 JSON 对象")
    return data


def align_events(data, links, beats):
    """Each spoken action must land on its own measured event, even in a multistep line."""
    cues = {c["cue_id"]: c for c in data["cues"]}
    require(set(links) == {e["kind"] for e in data["events"]}, "逐项登记事件的口播落点或无口播理由")
    covered = set()
    for event in data["events"]:
        label = event["kind"]
        link = links[label]
        if isinstance(link, str) and link.strip():
            continue
        require(isinstance(link, list) and len(link) == 2, f"{label} 缺台词编号与拍次")
        key, step = link
        require(key in beats and type(step) is int and 1 <= step <= beats[key], f"{label} 拍次无效")
        require(cues[key]["action_frames"][step-1] == event["frame"], f"{label} 事件帧和实测动作帧不符")
        covered.add((key, step))
    require(len(covered) == sum(beats.values()), "有口播动作未关联关键事件")


def observations(m, folder, files, hashes, combined, narration, captions):
    plan = read(files["expect"])
    # Freeze release conditions independently. Both players must implement the same plan.
    gates = plan.pop("allow_from", {})
    links = plan.pop("event_links", {})
    plan.pop("resume_routes", None)  # Checked against the actual classroom trace.
    tolerance = plan.pop("tolerance_frames", 0)
    require(type(tolerance) is int and 0 <= tolerance < m["fps"], "口播对时容差须为不足一秒的非负帧数")
    require(plan.get("events") and plan.get("states"), "缺关键事件或跨镜持续状态的独立预期")
    if narration:
        ids = plan.get("cue_ids")
        require(ids and set(plan.get("roles", {})) == set(ids), "逐句列出审定编号与说话人")
        if captions:
            require(set(plan.get("captions", {})) == set(ids), "缺逐句审定字幕")
        require(set(plan.get("beats", {})) <= set(plan.get("targets", {})), "指向动作须有对应目标")
    records = []
    for surface, key in [("video", "video_cues")] + ([("browser", "web_cues")] if combined else []):
        actual = read(files[key])
        require(actual["source_sha256"] == hashes[surface][1] and
                actual["scene_sha256"] == hashes["scene"][1], f"{surface} 实测版本或共用场景不符")
        require(actual.get("allow_from", {}) == gates, f"{surface} 改动了揭晓条件")
        require(bool(actual.get("cues")) == narration, f"{surface} 人声声明与实测不符")
        require(bool(actual.get("captions")) == captions, f"{surface} 字幕与文字角色声明不符")
        validate_cues(actual, folder, m, expected=plan, allow_cross_cut=True)
        require([e["kind"] for e in actual["events"]] == plan["events"],
                f"{surface} 缺少、重复或多出关键事件")
        if narration:
            align_events(actual, links, plan.get("beats", {}))
        for cue in actual.get("cues", []):
            require(cue.get("tolerance_frames", 0) <= tolerance, f"{cue['cue_id']} 放宽了对时容差")
        records.append(actual)
    video = records[0]
    if combined:
        web = records[1]
        # Bidirectional window coverage permits different splits of identical states.
        check_states(web, video["states"])
        check_states(video, web["states"])
        def timing(data):
            return [[tuple(r.get(k) for k in keys) for r in data.get(group, [])]
                    for group, keys in (
                        ("events", ("kind", "frame", "reveals")),
                        ("captions", ("cue_id", "text", "start", "end", "reveals")),
                        ("cues", ("cue_id", "role", "start", "end", "actual_target",
                                  "spoken_frames", "action_frames", "reveals")))]
        require(timing(web) == timing(video), "课堂和成片的揭晓、台词、动作或字幕时刻不同")
    return video


def validate_delivery(m, folder, checked, roles, narration, combined):
    hashes = checked["final"]
    prototype = checked["prototype"]
    require("expect" in prototype and "scene" in prototype, "缺初版独立预期和共用场景源")
    require("verification" in hashes and "video_cues" in hashes, "缺交付实测表或成片对时实测")
    require(all("visual" in shot for shot in m["shots"]), "旧版重制请补齐画面来源")
    files = {key: (folder / row[0]).resolve() for key, row in hashes.items()}
    require("expect" not in files, "预期仅取初版，不能在最终包重写")
    files["expect"] = (folder / prototype["expect"][0]).resolve()
    require(hashes["scene"][1] == prototype["scene"][1], "共用场景源与初版不一致，请重跑初版")
    proof = read(files["verification"])
    observed = observations(m, folder, files, hashes, combined, narration, "caption" in roles)
    fps, length = m["fps"], m["duration_frames"]
    result = {"events": len(observed["events"]), "cues": len(observed.get("cues", []))}
    if narration:
        from check_speech import validate_speech
        result["speech"] = validate_speech(proof["speech"], files, fps, length, combined)
    if roles:
        from check_fonts import validate_fonts
        captions = "".join(c["text"] for c in observed.get("captions", []))
        result["fonts"] = validate_fonts(proof["fonts"], files, m["brief"], roles, combined,
                                         duration_frames=length, caption_text=captions)
    if combined:
        from check_classroom import validate_classroom
        result["classroom"] = validate_classroom(proof["classroom"], files, fps, length, narration,
                                                  records_answers=m["brief"].get("records_answers", False))
    if combined or roles:
        from check_frames import compare_frames
        samples = read(files[proof["fonts"]["video"]])["samples"] if roles else []
        crops = [(row["frame"], row["box"], files[row["crop"]]) for row in samples]
        result["frames"] = compare_frames(m, files["video"], files["web_frames"] if combined else None,
                                           observed, crops)
    media = {k: m[k] for k in ("width", "height", "fps", "duration_frames")}
    media["video_sha256"] = observed["source_sha256"]
    if narration:
        media.update(audio_required=True, audio_end_tolerance_ms=math.ceil(1000 / fps) + 25)
    result["media"] = validate_media(files["video"], media)
    return result
