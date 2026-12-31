"""Read an explicit course index, hash its dependencies and compare a prior snapshot."""
import argparse
import hashlib
import json
import ntpath
from pathlib import Path, PureWindowsPath
import stat
import sys


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def pairs(items):
    result = {}
    for key, value in items:
        require(key not in result and key.strip() == key and key, f"重复或无效的键 {key!r}")
        result[key] = value
    return result


def load(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=pairs)
    require(isinstance(data, dict), "清单或快照应为对象")
    return data


def reserved(part):
    return (ntpath.isreserved(part) if hasattr(ntpath, "isreserved")
            else PureWindowsPath(part).is_reserved())


def relative(value):
    require(isinstance(value, str) and value.strip() and not PureWindowsPath(value).anchor
            and ":" not in value and "\\" not in value and "\x00" not in value
            and all(p not in ("", ".", "..") and not p.endswith((" ", ".")) and
                    not reserved(p) for p in value.split("/")),
            f"请用项目内相对路径 {value!r}")
    return Path(value)


def mode(path):
    s = path.lstat()
    require(not stat.S_ISLNK(s.st_mode) and not (getattr(s, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT), f"请直接登记原件，不跟随链接 {path.name}")
    return s.st_mode


def inventory(root, rel, role, cache):
    path = root
    for part in rel.parts:
        path = path / part
        kind = mode(path)
    if role in ("entry", "film", "archive"):
        require(stat.S_ISREG(kind), f"{role} 应指向文件 {rel}")
    if role == "site":
        require(stat.S_ISDIR(kind), f"site 应指向目录 {rel}")
    files = {}

    def visit(item, kind):
        if stat.S_ISDIR(kind):
            for child in sorted(item.iterdir()):
                visit(child, mode(child))
            return
        require(stat.S_ISREG(kind), f"无法核对非常规文件 {item.name}")
        name = item.relative_to(root).as_posix()
        if name not in cache:
            before = item.stat()
            hasher = hashlib.sha256()
            with item.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    hasher.update(chunk)
            after = item.stat()
            require((before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns),
                    f"核对期间文件已变化 {name}")
            cache[name] = {"bytes": after.st_size, "sha256": hasher.hexdigest()}
        files[name] = cache[name]

    visit(path, kind)
    return files


def snapshot(index, folder, previous=None):
    root = folder.resolve(strict=True)
    require(set(index) == {"courses"} and isinstance(index["courses"], dict)
            and index["courses"], "需要非空 courses 对象")
    result = {"schema": "course-index-1", "courses": {}, "unavailable": [],
              "unselected": [], "changes": [], "compared": previous is not None}
    cache = {}
    for course, versions in index["courses"].items():
        require(isinstance(versions, dict) and versions, f"{course} 缺版本")
        records = result["courses"][course] = {}
        for version, spec in versions.items():
            require(isinstance(spec, dict) and spec.get("state") in ("selected", "candidate", "backup"),
                    f"{course} / {version} 缺选版依据")
            assets = {k: relative(v) for k, v in spec.items() if k != "state"}
            require(assets.keys() <= {"entry", "site", "film", "source", "archive", "evidence"}
                    and assets.keys() & {"entry", "film", "source", "archive"}, "请核对产物字段")
            if "entry" in assets or "site" in assets:
                require("entry" in assets and assets.get("site") in assets["entry"].parents,
                        "entry 必须位于登记的 site 目录内")
            row = records[version] = {"spec": spec, "files": {}}
            for role, path in assets.items():
                try:
                    files = inventory(root, path, role, cache)
                except (FileNotFoundError, NotADirectoryError):
                    files = {}
                if not files or not any(f["bytes"] for f in files.values()):
                    result["unavailable"].append([course, version, role, path.as_posix()])
                row["files"].update(files)
        selected = sum(row["spec"]["state"] == "selected" for row in records.values())
        require(selected <= 1, f"{course} 有多个选用版，请先核对")
        if not selected:
            result["unselected"].append(course)
    if previous is not None:
        require(previous.get("schema") == result["schema"] and isinstance(previous.get("courses"), dict)
                and previous["courses"], "需要本工具生成的旧快照")
        for course in sorted(previous["courses"].keys() | result["courses"].keys()):
            old, new = (x["courses"].get(course, {}) for x in (previous, result))
            for version in sorted(old.keys() | new.keys()):
                if old.get(version) == new.get(version):
                    continue
                a, b = (x.get(version, {"spec": {}, "files": {}}) for x in (old, new))
                fields = sorted(p for p in a["spec"].keys() | b["spec"].keys()
                                if a["spec"].get(p) != b["spec"].get(p))
                result["changes"].append({
                    "course": course, "version": version, "fields": fields,
                    "added": sorted(b["files"].keys() - a["files"].keys()),
                    "removed": sorted(a["files"].keys() - b["files"].keys()),
                    "modified": sorted(p for p in a["files"].keys() & b["files"].keys()
                                       if a["files"][p] != b["files"][p]),
                    "review": "旧证据待复核" if "evidence" in a["spec"] else "无旧证据",
                })
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("index", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    try:
        result = snapshot(load(args.index), args.index.parent,
                          load(args.previous) if args.previous else None)
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["changes"] or result["unavailable"] or result["unselected"]))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf8")
    sys.exit(main())
