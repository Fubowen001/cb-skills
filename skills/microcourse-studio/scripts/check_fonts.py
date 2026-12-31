"""Check recorded glyph usage against the chosen faces, actual text and delivered files."""
import hashlib
import re

from font_groups import catalog, component, obj


def require(ok, message):
    if not ok:
        raise ValueError(message)


def named(value):
    return isinstance(value, str) and value.strip()


def face(record, role, filename=None):
    font = record["files"][role]
    name = font["file"]
    require(component(name) and (not filename or name == filename), f"未用选定组的字体文件 {role}")
    require(named(font["family"]) and named(font["postscript"])
            and re.fullmatch("[0-9a-f]{64}", font["sha256"]), f"字体名称或摘要缺失 {role}")
    return font


def check_sample(row, faces, measured, renderer):
    chars = row["characters"]
    require(named(chars) and set(chars) <= set(measured["characters"]), "实测字形未纳入缺字检查")
    missing = set(measured["missing"])
    needed = set()
    for char in chars:
        needed.add(faces[int(char in missing)]["postscript"])
    used = set()
    for font in row["fonts"]:
        ps = font["postScriptName"]
        require(ps in needed and type(font["glyphCount"]) is int and font["glyphCount"] > 0,
                f"发生字体回退或字形无效 {row['role']} / {ps}")
        if renderer:
            require(any(ps == ref["postscript"] and font["sha256"] == ref["sha256"] for ref in faces),
                    "渲染字体摘要与选定字体不符")
        used.add(ps)
    require(used == needed, f"实际字形与该段文字不符 {row['role']}")
    return set(chars)


def validate_fonts(data, files, brief, roles, combined, duration_frames=None, caption_text=None):
    """All evidence references are keys in the already verified final bundle."""
    if not roles:
        return {}
    try:
        config = brief["fonts"]
        group = config.get("group")
        require(named(group), "有字画面缺字体组和实际选用依据")
        if group == "custom":
            require(named(config.get("reason")), "自选或沿用旧版须记录给定依据")
            presets = {}
        else:
            extra = files[data["catalog"]] if "catalog" in data else None
            presets = catalog(extra)[group]["files"]
        report = obj(files[data["coverage"]])
        candidates = report.get("candidates", {})
        coverage = candidates[group] if candidates else report
        require(coverage["group"] == group, "缺字检查与所选组不一致")
        if not named(config.get("reason")):
            for number in ("2", "4"):
                other = candidates.get(number, {})
                if named(other.get("error")):
                    continue
                require(other.get("group") == number and other.get("checked"),
                        f"新课须先对照第 {number} 组或记录缺组诊断")
                for key, item in coverage["checked"].items():
                    measured = other["checked"][key]
                    require(isinstance(measured["missing"], str)
                            and set(measured["characters"]) == set(item["characters"]),
                            f"第 {number} 组须用相同文字试排")
        supplement = obj(files[data["supplement"]]) if "supplement" in data else None
        expected = {}
        for role in roles:
            source = data.get("aliases", {}).get(role, role)
            if role in ("title", "heading", "body", "caption"):
                require(source == role, f"不能改写内置字体用途 {role}")
            slot = "body" if presets and source == "caption" else source
            primary = face(coverage, slot, presets[slot] if presets else None)
            require(config[role] == primary["family"], f"未按审定字体渲染 {role}")
            measured = coverage["checked"][source]
            chars, missing = measured["characters"], measured["missing"]
            require(named(chars) and isinstance(missing, str) and set(missing) <= set(chars),
                    f"缺少实测文字清单 {role}")
            if role == "caption" and caption_text is not None:
                untested = set("".join(caption_text.split())) - set(chars)
                require(not untested, "实际字幕未测字形 " + "".join(sorted(untested)))
            faces = [primary]
            if missing:
                require(supplement and named(config.get("supplement_reason")), f"{role} 缺字 {missing}")
                check = supplement["checked"][role]
                require(check["missing"] == "" and set(check["characters"]) == set(missing),
                        f"补字应只覆盖缺字 {role}")
                fallback = face(supplement, role)
                require(fallback["postscript"] != primary["postscript"], f"补字未切换字体 {role}")
                faces.append(fallback)
            expected[role] = (faces, measured)
        counts = {}
        for surface in (("browser", "video") if combined else ("video",)):
            trace = obj(files[data[surface]])
            with files[surface].open("rb") as source_file:
                actual = hashlib.file_digest(source_file, "sha256").hexdigest()
            require(trace["sha256"] == actual, f"{surface} 字体采样与交付版本不符")
            require(trace["method"] in ("chromium", "renderer"), "需要实际字形或渲染器记录")
            samples = trace["samples"]
            require(isinstance(samples, list) and samples, f"{surface} 缺实测字形")
            seen = {role: set() for role in roles}
            for row in samples:
                role = row["role"]
                seen[role].update(check_sample(row, *expected[role], trace["method"] == "renderer"))
                if surface == "video":
                    from PIL import Image
                    require(type(row["frame"]) is int and row["frame"] >= 0
                            and (duration_frames is None or row["frame"] < duration_frames),
                            "成片字体缺少有效抽帧位置")
                    with Image.open(files[row["crop"]], formats=["JPEG", "PNG"]) as crop:
                        crop.load()
                        require(crop.convert("RGB").getcolors(1) is None, "成片字体取样为纯色")
            for role, (_, measured) in expected.items():
                require(seen[role] - set(measured["missing"]), f"{surface} 缺主字体实测 {role}")
                require(set(measured["missing"]) <= seen[role], f"{surface} 缺补字实测 {role}")
            counts[surface] = len(samples)
        return {"group": group, "samples": counts}
    except (KeyError, TypeError, AttributeError, OSError, IndexError, ImportError) as exc:
        raise ValueError(f"字体记录不完整，请核对清单键与实测数据 {exc}") from exc
