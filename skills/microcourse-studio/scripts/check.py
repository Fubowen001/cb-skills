"""Read-only preflight. Paths are relative to the project manifest."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from check_delivery import validate_delivery

# Only editable delivery needs editor sources. A film still needs final approval.
LEVELS = {"content": 0, "storyboard": 1, "prototype": 2, "refine": 3, "paid": 3,
          "final": 4, "import": 4, "deliver": 5}
STAGES = tuple(LEVELS)
REQUIRED = {
    "content": ("outline", "script", "transcript"),
    "board": ("frames", "shot_script", "transcript", "design", "tech_audio_plan"),
    "prototype": ("browser", "timeline"),
    "final": ("browser", "video", "transcript", "qa"),
    "editor": ("draft", "sources", "import_qa"),
}

def require(condition, message):
    if not condition:
        raise ValueError(message)

def string(value):
    return isinstance(value, str) and bool(value.strip())

def positive(value):
    return type(value) is int and value > 0

def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode()).hexdigest()

def fingerprint(folder, files):
    require(isinstance(files, dict) and bool(files), "empty bundle")
    hashes = {}
    for key, rel in files.items():
        require(string(rel) and not Path(rel).is_absolute(), "expected relative path")
        path = (folder / rel).resolve()
        require(folder.resolve() in path.parents and path.is_file()
                and path.stat().st_size > 0, f"missing or external: {rel}")
        with path.open("rb") as stream:
            h = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1048576), b""):
                h.update(chunk)
        hashes[key] = [rel, h.hexdigest()]
    return hashes

def timeline(m):
    cursor = 0
    paid_frames = 0
    ids = set()
    for s in m["shots"]:
        require(string(s["id"]) and s["id"] not in ids, "duplicate/empty shot ID")
        ids.add(s["id"])
        require(type(s["start"]) is int and s["start"] == cursor and positive(s["end"])
                and s["end"] > cursor, "gap/overlap/invalid frame boundary")
        require(s["route"] in ("local","external","still"), "unknown route")
        if s["route"] == "external":
            require(string(m["brief"].get("animation_request")) and s.get("visual") == "commissioned",
                    "默认禁止外部动画，只有用户明确另行指定才可规划")
            paid_frames += s["end"] - cursor
        elif m["version"] == 2 or "visual" in s:
            choices = ("still",) if s["route"] == "still" else ("web", "geometry", "footage")
            require(s.get("visual") in choices, f"{s['id']} 画面来源不合规，使用静帧、教学图形或实录")
        cursor = s["end"]
    require(cursor == m["duration_frames"], "timeline duration mismatch")
    return {"external_seconds": paid_frames / m["fps"], "external_ratio": paid_frames / cursor}

def brief_scope(b):
    """Resolve timeline defaults without changing any previously signed data."""
    require(isinstance(b, dict), "brief must be an object")
    roles = b.get("text_roles", ["title", "body", "caption"])
    require(isinstance(roles, list) and all(string(r) and r == r.strip() and r != "group" for r in roles)
            and len(set(roles)) == len(roles), "invalid or duplicate text_roles")
    narration = b.get("narration", True)
    require(type(narration) is bool, "narration must be a boolean")
    presentation = b.get("presentation", "combined")
    require(presentation in ("combined", "film"), "unsupported presentation")
    return roles, narration, presentation

def validate(m, folder, action, inspect=None):
    require(type(m["version"]) is int and m["version"] in (1, 2), "unsupported manifest version")
    current = m["version"] == 2
    b = m["brief"]
    require(all(string(b[k]) for k in ("subject","audience","topic","theme","style","objective")), "incomplete brief")
    roles, narration, presentation = brief_scope(b)
    fonts = b.get("fonts", {})
    require(isinstance(fonts, dict) and all(string(fonts.get(r)) for r in roles), "missing font role")
    if current and roles:
        group = fonts.get("group")
        require(string(group) and (group.isdecimal() or
                (group == "custom" and string(fonts.get("reason")))), "请记录实测字体组或指定字体依据")
    require(type(b.get("records_answers", False)) is bool, "records_answers must be boolean")
    if narration and (current or "voice" in m):
        voice = m["voice"]
        require(voice.get("provider") == "online-qwen" and string(voice.get("model"))
                and voice["model"].lower().startswith("qwen"), "新配音仅使用阿里云在线千问")
    require(all(positive(m[k]) for k in ("width","height","fps","duration_frames")), "invalid media spec")
    require(isinstance(m["open_issues"],list), "invalid issue list")
    require(action in STAGES, "unknown action")
    # V2 freezes pedagogy and visual choices before actual speech determines frame positions.
    signature = digest([b, m["width"],m["height"],m["fps"],
                        {"version": 2} if current else m["duration_frames"]])
    count = list(REQUIRED).index(inspect)+1 if inspect else LEVELS[action]
    metrics = {}
    checked = {}
    for stage in list(REQUIRED)[:count]:
        files = m["bundles"][stage]
        required = set(REQUIRED[stage])
        if current and stage == "board":
            required.add("sample")
        if current and stage == "prototype":
            required.update(("scene", "expect"))
        # Keep all stages, and fingerprint even optional files if provided.
        if not narration:
            required.difference_update(("transcript", "tech_audio_plan"))
        if presentation == "film" and stage in ("prototype", "final"):
            required.remove("browser")
            if stage == "prototype":
                required.add("preview")
        require(required <= files.keys(), f"incomplete {stage} bundle")
        if stage == "board":
            metrics = timeline(m)
        hashes = fingerprint(folder, files)
        checked[stage] = hashes
        if stage == "final" and presentation == "combined":
            require(hashes["browser"][1] != hashes["video"][1],
                    "the live classroom and standalone film need distinct artifacts")
        if stage == "final":
            metrics["quality"] = validate_delivery(m, folder, checked, roles, narration, presentation == "combined")
        scope = None
        if stage == "board":
            scope = m["shots"] if not current else [
                {k:v for k,v in s.items() if k not in ("start", "end")} for s in m["shots"]]
        if stage == "prototype" and current:
            scope = [m["duration_frames"], m["shots"], m.get("voice")]
        signature = digest([signature, stage, hashes, scope])
        if stage == inspect:
            return {"stage":stage, "fingerprint":signature, **metrics}
        if stage in ("content","board","final"):
            a = m["approvals"][stage]
            require(a.get("fingerprint") == signature and string(a.get("user_message")), f"missing/stale {stage} approval")
    if action in ("final","import","deliver"):
        require(not m["open_issues"], "resolve issues or explicitly accept and archive them")
    if action == "paid":
        q = m["batch"]
        require(q["status"] == "prepared", "pending/uncertain/submitted: inspect existing operation")
        plan = q["plan"]
        require(string(plan["batch_id"]) and string(plan["model"]) and string(plan["resolution"]) and string(plan["operation"]), "incomplete batch")
        require(isinstance(plan["items"], list) and plan["items"], "empty batch")
        ids = {s["id"] for s in m["shots"] if s["route"] == "external"}
        for item in plan["items"]:
            require(item["shot"] in ids and positive(item["seconds"]) and positive(item["count"]), "invalid batch item")
        cap = plan["quote_max"]
        a = q["approval"]
        require(string(a.get("user_message")) and a.get("fingerprint") == digest([signature,plan]), "missing/stale batch approval")
        if cap is None:
            require(a.get("accept_actual") is True and len(plan["items"]) == 1 and plan["items"][0]["count"] == 1, "unknown cost needs explicit single-item approval")
        else:
            limit = a.get("ceiling")
            require(type(cap) is int and type(limit) is int and 0 <= cap <= limit, "quote exceeds ceiling or invalid")
    return {"action":action,"check":"pass",**metrics}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--action",choices=STAGES)
    group.add_argument("--fingerprint",choices=REQUIRED)
    group.add_argument("--batch-fingerprint",action="store_true")
    args=parser.parse_args()
    try:
        m=json.loads(args.manifest.read_text(encoding="utf-8-sig"))
        if args.batch_fingerprint:
            result=validate(m,args.manifest.parent,"refine","prototype")
            result={"batch_fingerprint":digest([result["fingerprint"],m["batch"]["plan"]])}
        else:
            result=validate(m,args.manifest.parent,args.action or "content",args.fingerprint)
        print(json.dumps(result,ensure_ascii=False))
    except (ValueError,KeyError,TypeError,AttributeError,IndexError,ImportError,OSError,subprocess.SubprocessError) as error:
        print(json.dumps({"check":"blocked","reason":str(error)},ensure_ascii=False))
        return 2
    return 0

if __name__ == "__main__":
    sys.exit(main())
