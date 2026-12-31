"""Locate registered font sets and compare glyph coverage on actual course text."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

PRESETS = Path(__file__).resolve().parents[1] / "assets" / "font-groups.json"
ROLES = ("title", "heading", "body")


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"重复字段 {key}")
        result[key] = value
    return result


def obj(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(data, dict) or not data:
        raise ValueError("需要非空 JSON 对象")
    return data


def component(value):
    return (isinstance(value, str) and value.strip() == value and value
            and not value.endswith(".") and not re.search(r'[\\/:*?"<>|\x00-\x1f]', value))


def catalog(extra=None):
    result = obj(PRESETS)
    if extra is not None:
        added = obj(extra)
        if result.keys() & added.keys():
            raise ValueError("已有组号不可覆盖，请追加新编号")
        result.update(added)
    for key, record in result.items():
        if not re.fullmatch("[1-9][0-9]*", key) or not isinstance(record, dict):
            raise ValueError("组号须为正整数")
        label, files = record.get("label"), record.get("files")
        if not isinstance(label, str) or not label.strip() or not component(record.get("folder")):
            raise ValueError(f"第 {key} 组缺名称或文件夹名不合法")
        if not isinstance(files, dict) or set(files) != set(ROLES):
            raise ValueError(f"第 {key} 组须指定大标题、小标题和正文")
        if not all(component(v) and Path(v).suffix.lower() in {".ttf", ".otf"}
                   for v in files.values()):
            raise ValueError(f"第 {key} 组只接受单个 TTF 或 OTF 文件名")
    return result


def resolve(group, roots, extra=None):
    record = catalog(extra).get(group)
    if not record:
        raise ValueError(f"未知字体组 {group}")
    for root in roots:
        folder = root / record["folder"]
        if not folder.exists() and not folder.is_symlink():
            continue
        if not folder.is_dir() or folder.resolve().parent != root.resolve():
            raise ValueError("字体目录不可用或超出指定根目录")
        paths = {role: folder / record["files"][role] for role in ROLES}
        missing = [p.name for p in paths.values()
                   if not p.is_file() or p.resolve().parent != folder.resolve()]
        if missing:
            raise ValueError("该组不完整或文件超出目录，不能混组补齐：" + "、".join(missing))
        paths["caption"] = paths["body"]
        return {"group": group, "label": record["label"], "paths": paths}
    raise ValueError("未找到字体目录 " + record["folder"])


def inspect_group(found, texts=None):
    paths = found["paths"]
    custom = found["group"] == "custom"
    if texts is not None and (not isinstance(texts, dict) or not texts or texts.keys() - paths.keys()
                              or not all(isinstance(t, str) and t.strip() for t in texts.values())):
        raise ValueError("请按 title、heading、body 或 caption 提供非空实测文字")
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        TTFont = None
    files = {}
    measured = {}
    for role in paths if custom else ROLES:
        path = paths[role]
        with path.open("rb") as stream:
            if stream.read(4) not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
                raise ValueError("无法识别字体 " + path.name)
            stream.seek(0)
            digest = hashlib.sha256()
            for block in iter(lambda: stream.read(65536), b""):
                digest.update(block)
        entry = {"file": path.name, "sha256": digest.hexdigest()}
        files[role] = entry
        if TTFont is None:
            continue
        try:
            with TTFont(path, lazy=True) as font:
                entry["family"] = font["name"].getBestFamilyName()
                entry["postscript"] = font["name"].getDebugName(6)
                cmap = font.getBestCmap()
                if not cmap:
                    raise ValueError("无字符映射表")
                for key, text in (texts or {}).items():
                    if key == role or (not custom and role == "body" and key == "caption"):
                        chars = "".join(dict.fromkeys(c for c in text if not c.isspace()))
                        missing = "".join(c for c in chars if cmap.get(ord(c)) in (None, ".notdef"))
                        measured[key] = {"missing": missing, "characters": chars}
        except Exception as exc:
            raise ValueError("无法解析字体 " + path.name) from exc
    coverage = "未测"
    if measured:
        coverage = "缺字" if any(item["missing"] for item in measured.values()) else "所给文字有映射"
    return {"group": found["group"], "label": found["label"], "files": files,
            "caption_role": "caption" if custom else "body", "checked": measured,
            "coverage": coverage}


def compare(roots, texts, extra=None):
    candidates = {}
    for group in catalog(extra):
        try:
            candidates[group] = inspect_group(resolve(group, roots, extra), texts)
        except ValueError as exc:
            candidates[group] = {"error": str(exc)}
        except OSError as exc:
            candidates[group] = {"error": type(exc).__name__}
    return {"candidates": candidates, "covered": [
        key for key, record in candidates.items() if record.get("coverage") == "所给文字有映射"]}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("group", nargs="?")
    cli.add_argument("--root", type=Path, action="append")
    cli.add_argument("--extra", type=Path)
    cli.add_argument("--text", type=Path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--compare", action="store_true", help="对照各组的实际文字覆盖")
    mode.add_argument("--custom", type=Path, help="单独指定或补字的角色到字体文件映射")
    args = cli.parse_args()
    saved = Path.home() / ".config" / "microcourse-studio" / "font-groups.json"
    extra = args.extra or (saved if saved.is_file() else None)
    try:
        roots = args.root or [Path.cwd() / "fonts", Path.home() / "Downloads"]
        if args.compare or args.custom:
            if args.group or not args.text:
                cli.error("比较或自选字体时请提供 --text 并省略组号")
            texts = obj(args.text)
            if args.compare:
                result = compare(roots, texts, extra)
            else:
                config = obj(args.custom)
                if not all(isinstance(v, str) and v.strip() for v in config.values()):
                    cli.error("请按文字用途列出字体文件")
                paths = {key: args.custom.parent / value for key, value in config.items()}
                result = inspect_group({"group": "custom", "label": "自选", "paths": paths}, texts)
        elif args.group is None:
            if args.text or args.root:
                cli.error("指定目录或实测文字时须选组")
            result = catalog(extra)
        else:
            result = inspect_group(resolve(args.group, roots, extra),
                                   obj(args.text) if args.text else None)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.compare:
            return 0 if result["covered"] else 2
        if args.text and result["coverage"] != "所给文字有映射":
            return 2
    except (OSError, ValueError) as exc:
        cli.error(str(exc))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf8")
    sys.exit(main())
