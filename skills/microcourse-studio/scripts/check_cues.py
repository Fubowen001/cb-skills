"""Read-only checks of declared lesson timings, screen rectangles and approved PCM WAVs."""
import argparse
import hashlib
import json
import sys
import wave
from fractions import Fraction
from pathlib import Path

from check_expectations import compare


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(n, low=0):
    return type(n) is int and n >= low


def text(s):
    return isinstance(s, str) and bool(s.strip())


def rect(box, boundary, label):
    require(isinstance(box, list) and len(box) == 4 and all(number(n) for n in box),
            f"{label} 需要 [左, 上, 宽, 高] 整数像素")
    x, y, w, h = box
    l, t, r, b = boundary
    require(l <= x < x+w <= r and t <= y < y+h <= b, f"{label} 越界或尺寸为空")
    return x, y, x+w, y+h


def audio_check(a, folder, fps, start, end, label):
    if "cache_key" in a or "expected_key" in a:
        require(text(a.get("expected_key")) and a.get("cache_key") == a["expected_key"],
                f"{label} 缓存键与本轮任务不符")
    root = folder.resolve()
    name = Path(a["wav"])
    require(not name.anchor, f"{label} WAV 缺失或超出项目")
    path = (root / name).resolve()
    require(root in path.parents and path.is_file(),
            f"{label} WAV 缺失或超出项目")
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    require(h.hexdigest() == a["sha256"], f"{label} WAV 摘要与审定稿不同")
    with wave.open(str(path), "rb") as wav:
        samples, rate = wav.getnframes(), wav.getframerate()
        size = wav.getsampwidth() * wav.getnchannels()
        count = sum(len(chunk) for chunk in iter(lambda: wav.readframes(65536), b""))
        require(rate > 0 and count == samples * size, f"{label} WAV 采样数据不完整")
        if "start_sample" in a:
            # Round both absolute boundaries, not each clip length in isolation.
            offset = a["start_sample"]
            require(number(offset), f"{label} 起始采样位置无效")
            bounds = tuple((n * fps + rate - 1) // rate for n in (offset, offset + samples))
            require(bounds == (start, end), f"{label} 原速采样对应帧区间 {bounds}，当前 {(start, end)}")
        else:
            expected = (samples * fps + rate - 1) // rate
            require(expected == end-start, f"{label} 原速需 {expected} 帧，当前占 {end-start} 帧")
    return samples, rate


def validate(data, folder, manifest=None, *, expected=None, allow_cross_cut=False):
    keys = ("fps", "width", "height", "duration_frames")
    require(all(number(data[k], 1) for k in keys), "画幅、帧率和总帧数须为正整数")
    if manifest is not None:
        require(all(number(manifest[k], 1) and manifest[k] == data[k] for k in keys), "规格与 manifest 不一致")
        require(isinstance(manifest["shots"], list) and all(
            text(s["id"]) and number(s["start"]) and number(s["end"]) and
            s["start"] < s["end"] <= data["duration_frames"] for s in manifest["shots"]
        ), "manifest 镜号或帧区间无效")
        shots = {s["id"]: s for s in manifest["shots"]}
        require(len(shots) == len(manifest["shots"]), "manifest 镜号重复")
    limit = data["duration_frames"]
    screen = [0, 0, data["width"], data["height"]]
    zone = rect(data.get("caption_zone", screen), screen, "字幕区")

    def interval(obj, label):
        start, end = obj["start"], obj["end"]
        require(number(start) and number(end) and start < end <= limit, f"{label} 帧区间无效")
        return start, end

    gates = data.get("allow_from", {})
    seen = set()
    for key, frame in gates.items():
        require(text(key) and number(frame) and frame < limit, "揭晓时刻无效")

    def reveal(obj, frame, label):
        if "reveals" in obj:
            key = obj["reveals"]
            require(key in gates, f"{label} 未定义 {key} 的允许揭晓帧")
            require(frame >= gates[key], f"{label} 提前揭晓 {key}，{frame} < {gates[key]}")
            seen.add(key)

    cues, captions, events, protected = (data.get(k, []) for k in
                                          ("cues", "captions", "events", "protected"))
    require(all(isinstance(v, list) for v in (cues, captions, events, protected)), "记录须为数组")
    plan = expected or {}
    require(cues or captions or events or plan.get("states")
            or (protected and (plan.get("contains") or plan.get("clearances"))),
            "缺少可检查记录")
    counts = dict(cues=len(cues), targets=0, beats=0, wav=0, captions=len(captions),
                  events=len(events), protected=len(protected), answers=len(gates))
    ids = set()
    recorded = []
    for cue in cues:
        tag = cue["cue_id"]
        require(text(tag) and tag not in ids, f"台词 ID 为空或重复 {tag}")
        ids.add(tag)
        start, end = interval(cue, tag)
        if manifest is not None:
            shot = shots.get(cue.get("shot_id"))
            require(shot and shot["start"] <= start < shot["end"] and
                    (allow_cross_cut or end <= shot["end"]), f"{tag} 镜号或区间不符")
        reveal(cue, start, tag)
        if "expected_target" in cue or "actual_target" in cue:
            wanted = cue.get("expected_target")
            require(text(wanted) and wanted == cue.get("actual_target"), f"{tag} 指向应为 {wanted}")
            counts["targets"] += 1
        if "spoken_frames" in cue or "action_frames" in cue:
            speech, action = cue["spoken_frames"], cue["action_frames"]
            tolerance = cue.get("tolerance_frames", 0)
            require(number(tolerance) and isinstance(speech, list) and isinstance(action, list)
                    and speech and len(speech) == len(action), f"{tag} 节拍个数或容差无效")
            for seq in (speech, action):
                require(all(number(f) and start <= f < end for f in seq)
                        and seq == sorted(set(seq)), f"{tag} 节拍须在区间内严格递增")
            for i, (word, move) in enumerate(zip(speech, action), 1):
                require(abs(word-move) <= tolerance, f"{tag} 第 {i} 拍偏差 {move-word} 帧")
            counts["beats"] += len(speech)
        if "audio" in cue:
            audio = cue["audio"]
            samples, rate = audio_check(audio, folder, data["fps"], start, end, tag)
            if plan.get("one_speaker") is True and "start_sample" in audio:
                offset = audio["start_sample"]
                recorded.append((Fraction(offset, rate), Fraction(offset + samples, rate), tag))
            counts["wav"] += 1

    recorded.sort()
    for a, b in zip(recorded, recorded[1:]):
        require(a[1] <= b[0], f"{a[2]} 与 {b[2]} 原声采样重叠")

    obstacles = []
    for i, obj in enumerate(protected):
        label = f"protected[{i}]"
        obstacles.append((*interval(obj, label), *rect(obj["box"], screen, label), label))
    last = 0
    for i, obj in enumerate(captions):
        label = f"captions[{i}]"
        start, end = interval(obj, label)
        require(text(obj["text"]) and start >= last, f"{label} 空字幕、乱序或时间重叠")
        last = end
        reveal(obj, start, label)
        l, t, r, b = rect(obj["box"], zone, label)
        for a, z, x, y, u, v, name in obstacles:
            require(end <= a or z <= start or r <= x or u <= l or b <= y or v <= t,
                    f"{label} 遮挡 {name}")
    for i, obj in enumerate(events):
        frame = obj["frame"]
        label = f"events[{i}]"
        require(number(frame) and frame < limit and text(obj["kind"]), f"{label} 事件无效")
        reveal(obj, frame, label)
    require(seen == set(gates), f"缺少揭晓记录 {sorted(set(gates) - seen)}")
    return {"check": "pass", "coverage": counts, "manifest": manifest is not None,
            "expectations": compare(data, expected) if expected is not None else None,
            "scope": "仅核对所填记录及指定 WAV，计数为 0 的项目未检查。实际画面与听感待人工复核。"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cues", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--expect", type=Path, help="独立审定的预期表")
    args = parser.parse_args()
    try:
        data = json.loads(args.cues.read_text(encoding="utf-8-sig"))
        manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig")) if args.manifest else None
        require(not args.manifest or isinstance(manifest, dict), "项目清单须为对象")
        expected = json.loads(args.expect.read_text(encoding="utf-8-sig")) if args.expect else None
        require(not args.expect or isinstance(expected, dict), "预期表须为对象")
        result = validate(data, args.cues.parent, manifest, expected=expected)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, EOFError, wave.Error, RuntimeError) as e:
        print(json.dumps({"check": "blocked", "reason": str(e) or type(e).__name__}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
