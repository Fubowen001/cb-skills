"""Compare observed cues with a separate, approved checklist. No media inference."""
from collections import defaultdict


def require(ok, why):
    if not ok:
        raise ValueError(why)


def name(value):
    return isinstance(value, str) and bool(value.strip())


def names(seq):
    return isinstance(seq, list) and seq and all(map(name, seq)) and len(set(seq)) == len(seq)


def measured_boxes(data):
    # Compare only named pairs. It is valid for the stage to contain a nested diagram.
    boxes = defaultdict(list)
    for c in data.get("captions", []):
        boxes["$captions"].append(c)
    for obj in data.get("protected", []):
        if "name" in obj:
            key = obj["name"]
            require(name(key) and key != "$captions", "保护区域名称无效")
            boxes[key].append(obj)
    for records in boxes.values():
        records.sort(key=lambda r: r["start"])
        require(all(a["end"] <= b["start"] for a, b in zip(records, records[1:])),
                "同名区域在同一帧有多个框，请区分对象")
    return boxes


def check_clearances(boxes, rules):
    hits = 0
    for rule in rules:
        require(isinstance(rule, list) and len(rule) == 3, "净距需填两个区域名和最小像素数")
        a, b, margin = rule
        require(names([a, b]) and type(margin) is int and margin >= 0, "净距规则无效")
        left, right = boxes[a], boxes[b]
        i = j = matched = 0
        while i < len(left) and j < len(right):
            x, y = left[i], right[j]
            start = max(x["start"], y["start"])
            if start < min(x["end"], y["end"]):
                l, t, w, h = x["box"]
                r, u, v, z = y["box"]
                gap = max(r-l-w, l-r-v, u-t-h, t-u-z)
                require(gap >= margin,
                        f"第 {start} 帧 {a} / {b} 重叠或净距不足，要求 {margin} px")
                matched += 1
            i += x["end"] <= y["end"]
            j += y["end"] <= x["end"]
        require(matched, f"{a} / {b} 缺少同帧测量")
        hits += matched
    return hits


def interval(row, limit):
    a, b = row["start"], row["end"]
    require(type(a) is int and type(b) is int and 0 <= a < b <= limit, "检查区间无效")
    return a, b


def coverage(rows, key, start, end):
    """Require observations for the whole requested window, including both edges."""
    cursor = start
    for row in rows:
        if row["end"] <= cursor:
            continue
        require(row["start"] <= cursor, f"{key} 第 {cursor} 帧缺少实测")
        stop = min(end, row["end"])
        yield cursor, stop, row
        cursor = stop
        if cursor == end:
            return
    raise ValueError(f"{key} 第 {cursor} 帧缺少实测")


def check_contains(boxes, rules, limit):
    require(isinstance(rules, list) and rules, "包含关系为空")
    for row in rules:
        require(isinstance(row, dict) and set(row) == {"outer", "inner", "start", "end"},
                "包含关系需指定外框、内容及区间")
        outer, inner = row["outer"], row["inner"]
        require(names([outer, inner]), "包含关系的区域名无效")
        start, end = interval(row, limit)
        # Split on changes to either box, without expanding long holds into frames.
        outside = coverage(boxes[outer], outer, start, end)
        inside = coverage(boxes[inner], inner, start, end)
        a, b, window = next(outside)
        u, v, content = next(inside)
        while True:
            x, y, w, h = window["box"]
            l, t, width, height = content["box"]
            require(x <= l and y <= t and l+width <= x+w and t+height <= y+h,
                    f"第 {max(a, u)} 帧 {outer} 裁切 {inner}")
            split = min(b, v)
            if split == end:
                break
            if b == split:
                a, b, window = next(outside)
            if v == split:
                u, v, content = next(inside)
    return len(rules)


def check_states(data, rules):
    """Match observed constant runs to independently required state windows."""
    observed = data.get("states", [])
    require(isinstance(observed, list) and isinstance(rules, list) and rules, "状态需提供实测和预期列表")
    runs = defaultdict(list)
    for group in (observed, rules):
        for row in group:
            require(isinstance(row, dict) and set(row) == {"name", "value", "start", "end"}
                    and name(row["name"]) and (type(row["value"]) in (int, bool) or name(row["value"])),
                    "状态需填名称、起止帧和整数、布尔或非空文本值")
            interval(row, data["duration_frames"])
    for row in observed:
        runs[row["name"]].append(row)
    for key, rows in runs.items():
        rows.sort(key=lambda r: r["start"])
        require(all(a["end"] <= b["start"] for a, b in zip(rows, rows[1:])),
                f"{key} 同帧有多条实测状态")
    for rule in rules:
        key, wanted = rule["name"], rule["value"]
        for start, _, row in coverage(runs[key], key, rule["start"], rule["end"]):
            actual = row["value"]
            require(type(actual) is type(wanted) and actual == wanted,
                    f"第 {start} 帧 {key} 应为 {wanted}，实测 {actual}")
    return len(rules)


def compare(data, expected):
    """Called after basic interval, target, beat, disclosure and rectangle validation."""
    known = {"cue_ids", "one_speaker", "beats", "captions", "events", "clearances",
             "wav_ids", "sync", "roles", "targets", "states", "contains"}
    require(isinstance(expected, dict) and expected and set(expected) <= known,
            "预期表为空或有未知字段")
    cues = {c["cue_id"]: c for c in data.get("cues", [])}
    stats = {}
    for key in ("cue_ids", "events", "wav_ids"):
        if key in expected:
            require(names(expected[key]), key + " 需非空、不重复的名称列表")
    for key in ("beats", "captions", "roles", "targets"):
        if key in expected:
            require(isinstance(expected[key], dict) and expected[key] and set(expected[key]) <= cues.keys(),
                    key + " 缺少对应的台词编号")
    if "cue_ids" in expected:
        require(list(cues) == expected["cue_ids"], "台词清单缺失、多出或乱序")
        starts = [cue["start"] for cue in cues.values()]
        require(starts == sorted(starts), "台词实际开口顺序与审定顺序不符")
        stats["cue_ids"] = len(cues)
    for key, field in (("roles", "role"), ("targets", "actual_target")):
        if key in expected:
            for tag, wanted in expected[key].items():
                require(name(wanted) and cues[tag].get(field) == wanted,
                        f"{tag} {field} 与审定值 {wanted} 不符")
            stats[key] = len(expected[key])
    if "one_speaker" in expected:
        require(expected["one_speaker"] is True and cues, "独白或对话互斥检查需要台词和 true")
        ordered = sorted(cues.values(), key=lambda c: c["start"])
        for a, b in zip(ordered, ordered[1:]):
            require(a["end"] <= b["start"], f"{a['cue_id']} 与 {b['cue_id']} 口播重叠")
        stats["one_speaker"] = True
    for key in expected.get("wav_ids", []):
        require(key in cues and "audio" in cues[key], f"{key} 未核对指定录音")
    stats["wav_ids"] = len(expected.get("wav_ids", []))
    for key, n in expected.get("beats", {}).items():
        require(type(n) is int and n > 0 and len(cues[key].get("spoken_frames", [])) == n,
                f"{key} 应有 {n} 拍")
    stats["beat_groups"] = len(expected.get("beats", {}))
    if "captions" in expected:
        groups = defaultdict(list)
        for c in data.get("captions", []):
            key = c.get("cue_id")
            require(key in cues, "字幕缺台词编号或编号未知")
            line = cues[key]
            require(line["start"] <= c["start"] < c["end"] <= line["end"],
                    f"{key} 字幕超出口播区间")
            if "role" in line:
                require(name(line["role"]) and line["role"] == c.get("role"), f"{key} 字幕角色不符")
            groups[key].append(c)
        for key, cuts in expected["captions"].items():
            require(isinstance(cuts, list) and cuts and len(cuts) == len(groups[key]),
                    f"{key} 字幕缺失或分段数不符")
            for ref, actual in zip(cuts, groups[key]):
                if isinstance(ref, str):
                    ref = {"text": ref}
                require(isinstance(ref, dict) and set(ref) <= {"text", "min_frame", "max_frame"}
                        and ref.get("text") == actual["text"], f"{key} 字幕与审定分句不符")
                gate = ref.get("min_frame", 0)
                require(type(gate) is int and 0 <= gate <= actual["start"], f"{key} 字幕提前揭晓")
                latest = ref.get("max_frame", data["duration_frames"] - 1)
                require(type(latest) is int and actual["start"] <= latest < data["duration_frames"],
                        f"{key} 字幕起点过晚或最迟帧无效")
        stats["caption_lines"] = len(expected["captions"])
    found = defaultdict(list)
    for e in data.get("events", []):
        found[e["kind"]].append(e["frame"])
    if "events" in expected:
        last = -1
        for event in expected["events"]:
            require(len(found[event]) == 1, f"关键事件 {event} 缺失或重名")
            at = found[event][0]
            require(at >= last, f"关键事件顺序错误，{event} 在第 {at} 帧过早出现")
            last = at
        stats["ordered_events"] = len(expected["events"])
    if "sync" in expected:
        groups = expected["sync"]
        require(isinstance(groups, list) and groups, "同步组为空")
        for rule in groups:
            require(isinstance(rule, list) and len(rule) >= 3 and type(rule[0]) is int
                    and rule[0] >= 0 and names(rule[1:]), "同步组需帧容差及至少两个不同事件")
            times = {}
            for event in rule[1:]:
                require(len(found[event]) == 1, f"同步事件 {event} 缺失或重名")
                times[event] = found[event][0]
            span = max(times.values()) - min(times.values())
            require(span <= rule[0], f"各处首次出现相差 {span} 帧，超过 {rule[0]} 帧，{times}")
        stats["sync_groups"] = len(groups)
    if "states" in expected:
        stats["state_windows"] = check_states(data, expected["states"])
    if "clearances" in expected or "contains" in expected:
        boxes = measured_boxes(data)
    if "clearances" in expected:
        rules = expected["clearances"]
        require(isinstance(rules, list) and rules, "净距列表为空")
        stats["compared_intervals"] = check_clearances(boxes, rules)
    if "contains" in expected:
        stats["containment_windows"] = check_contains(boxes, expected["contains"], data["duration_frames"])
    return stats
