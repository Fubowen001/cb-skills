"""Read-only preview coverage and dialogue impact reports. No rendering or synthesis."""
import argparse
import json
from pathlib import Path
import sys

from check_script import inspect, text


def interval(row, limit=None):
    a, b = row.get("start"), row.get("end")
    if not (type(a) is type(b) is int and 0 <= a < b and (limit is None or b <= limit)):
        raise ValueError(f"{row.get('id')} 区间须为有效的整数帧 [start, end)")
    return a, b


def preview(data):
    if not isinstance(data, dict) or not text(data.get("version")):
        raise ValueError("缺少全片 version")
    if any(type(data.get(k)) is not int or data[k] <= 0 for k in ("duration_frames", "fps")):
        raise ValueError("duration_frames 与 fps 应为正整数")
    stale = []

    def spans(key):
        rows = data.get(key, [])
        if not isinstance(rows, list):
            raise ValueError(f"{key} 须为数组")
        out, seen = {}, set()
        for row in rows:
            if not isinstance(row, dict) or not text(row.get("id")) or row["id"] in seen:
                raise ValueError(f"{key} 需要不重复的 id")
            tag = row["id"]
            seen.add(tag)
            if key != "required" and not text(row.get("version")):
                raise ValueError(f"{tag} 缺源片版本")
            if row.get("version", data["version"]) != data["version"]:
                if key == "required":
                    raise ValueError(f"{tag} 预期版本不一致")
                stale.append([key, tag])
                continue
            if "fps" in row and (type(row["fps"]) is not int or row["fps"] != data["fps"]):
                raise ValueError(f"{tag} 帧率不一致，需换算至源片时钟")
            out[tag] = interval(row, data["duration_frames"])
        return out

    required, taken, candidates = map(spans, ("required", "captured", "candidates"))
    if not required:
        raise ValueError("至少登记一个必测连续动作")

    def covers(clip, event):
        return clip[0] <= event[0] and event[1] <= clip[1]

    # One uninterrupted take must contain the entire action, even at a cut.
    hits = {e: [name for name, clip in taken.items() if covers(clip, span)]
            for e, span in required.items()}
    missing = [e for e in hits if not hits[e]]
    pending = set(missing)
    choices = {name: {e for e in missing if covers(span, required[e])}
               for name, span in candidates.items()}
    recommended = []
    while choices and pending:
        def rank(name):
            a, b = candidates[name]
            return -len(choices[name] & pending), b - a, name

        best = min(choices, key=rank)
        newly = choices.pop(best) & pending
        if not newly:
            break
        recommended.append(dict(id=best, covers=sorted(newly)))
        pending -= newly

    return dict(check="blocked" if missing else "pass", version=data["version"],
                captured_by=hits, missing=missing, ignored_versions=stale,
                recommend=recommended, need_clip={e: required[e] for e in missing if e in pending},
                scope="只比对同版已登记片段范围，候选片不计入实测，内容和实播另验。")


def lines_by_id(rows):
    inspect(rows)  # Same id, role, tts_text and one-to-many caption format.
    last = 0
    for row in rows:
        if "start" in row or "end" in row:
            start, _ = interval(row)
            if start < last:
                raise ValueError(f"{row['id']} 起始帧逆序")
            last = start
        for k in ("shot_id", "voice"):
            if k in row and not text(row[k]):
                raise ValueError(f"{row['id']} 的 {k} 应为非空文字")
    return {row["id"]: row for row in rows}


def context(rows, changed, timing):
    """Inspect both edits' neighborhoods, including deleted lines in the old cut."""
    ids, shots, marked, adjacent = list(rows), [], set(), set()
    for i, tag in enumerate(ids):
        shot = rows[tag].get("shot_id")
        if shot and (not shots or shots[-1] != shot):
            shots.append(shot)
        if tag in changed:
            adjacent.update(ids[max(i - 1, 0):i + 2])
            if shot:
                marked.add(len(shots) - 1)
    shot_ids = [s for i, s in enumerate(shots) if any(k in marked for k in (i-1, i, i+1))]
    return dict(lines=[tag for tag in ids if tag in adjacent],
                shots=list(dict.fromkeys(shot_ids)),
                recheck_to_end_from=next((tag for tag in ids if tag in timing), None))


def diff(before, after):
    old, new = lines_by_id(before), lines_by_id(after)
    deleted = [tag for tag in old if tag not in new]
    added = [tag for tag in new if tag not in old]
    common = [tag for tag in new if tag in old]
    prior = [tag for tag in old if tag in new]
    moved = [tag for tag, was in zip(common, prior) if tag != was]
    timing = set(added + deleted + moved)
    changed = set(timing)
    rerecord, caption_only, check_audio, other, offsets = [], [], [], {}, {}
    for tag in common:
        a, b = old[tag], new[tag]
        keys = {k for k in a.keys() | b.keys() if k not in a or k not in b or a[k] != b[k]}
        if not keys:
            continue
        changed.add(tag)
        if keys & {"tts_text", "role", "voice", "model", "provider", "speech_key", "rate"}:
            rerecord.append(tag)
        if "audio" in keys:
            check_audio.append(tag)
        if keys == {"captions"} and tag not in moved:
            caption_only.append(tag)
        else:
            other[tag] = sorted(keys)
            if keys != {"shot_id"}:
                timing.add(tag)
        if "start" in a and "start" in b and keys & {"start", "end"}:
            offsets[tag] = dict(start_shift=b["start"] - a["start"],
                                duration_delta=(b["end"] - b["start"]) - (a["end"] - a["start"]))

    # In both cuts, review the join beside each insertion or deletion.
    for rows, counterpart in ((old, new), (new, old)):
        ids = list(rows)
        for i, tag in enumerate(ids):
            if tag not in counterpart:
                changed.update(ids[max(i-1, 0):i+2])
                timing.update(ids[i+1:i+2])
    return dict(check="compared", added=added, removed=deleted, reordered=moved,
                rerecord=rerecord, captions_only=caption_only, verify_audio=check_audio,
                changed_fields=other, frame_changes=offsets,
                before=context(old, changed, timing), after=context(new, changed, timing),
                scope="台词表差异与复查范围。补录先查可用原声及授权，时长只按所填帧值比较。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("preview").add_argument("coverage", type=Path)
    compare = commands.add_parser("diff")
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    args = parser.parse_args()

    def load(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))

    try:
        result = (preview(load(args.coverage)) if args.mode == "preview"
                  else diff(load(args.before), load(args.after)))
    except (ValueError, OSError) as exc:
        result = dict(check="blocked", reason=str(exc))
    print(json.dumps(result, ensure_ascii=False))
    return 2 if result["check"] == "blocked" else 0


if __name__ == "__main__":
    sys.exit(main())
