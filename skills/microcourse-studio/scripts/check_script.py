"""Inspect a dialogue draft before synthesis. Read-only, standard library only."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import sys
import unicodedata


def han(char):
    return char == "〇" or unicodedata.name(char, "").startswith(
        ("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-"))


def text(value):
    return isinstance(value, str) and bool(value.strip())


def positive(value):
    return type(value) in (int, float) and 0 < value < math.inf


def inspect(lines, *, caption_limit=None, han_only=False, pace=None,
            budget_seconds=None, extra_seconds=0):
    if not isinstance(lines, list) or not lines:
        raise ValueError("逐字稿应为非空数组")
    if caption_limit is not None and (type(caption_limit) is not int or caption_limit < 1):
        raise ValueError("字幕字数上限须为正整数")
    if budget_seconds is not None and (not positive(budget_seconds) or pace is None):
        raise ValueError("估算时长须提供各角色实测速率和正数预算")
    if type(extra_seconds) not in (int, float) or not 0 <= extra_seconds < math.inf:
        raise ValueError("额外时长无效")
    if pace is not None and (not isinstance(pace, dict) or not pace or not han_only
                             or not all(text(k) and positive(v) for k, v in pace.items())):
        raise ValueError("按汉字估时需启用 --han-only 并提供每个角色的每秒汉字数")
    if extra_seconds and pace is None:
        raise ValueError("额外时长需与实测速率一起使用")
    seen, counts, lengths, issues = set(), Counter(), [], []
    for i, row in enumerate(lines, 1):
        if not isinstance(row, dict) or not all(text(row.get(k)) for k in ("id", "role", "tts_text")):
            raise ValueError(f"第 {i} 行须填 id、role、tts_text")
        tag, role, spoken = row["id"], row["role"], row["tts_text"]
        if tag in seen:
            raise ValueError(f"台词编号重复 {tag}")
        seen.add(tag)
        count = sum(map(han, spoken))
        counts[role] += count
        if han_only and (not count or any(not han(c) and c not in "，。！？、；：…—“”‘’《》"
                                          and not c.isspace() for c in spoken)):
            issues.append(f"{tag} 朗读稿缺汉字或有未转写的字符")
        cuts = row.get("captions")
        if not isinstance(cuts, list) or not all(map(text, cuts)):
            raise ValueError(f"{tag} 缺少字幕分句")
        if not cuts and not text(row.get("text")):
            raise ValueError(f"{tag} 无字幕时须填写原文 text")
        for j, cut in enumerate(cuts, 1):
            lengths.append(len(cut))
            if caption_limit and (len(cut) > caption_limit or cut.splitlines() != [cut]):
                issues.append(f"{tag} 字幕 {j} 共 {len(cut)} 字符，要求单行且不超过 {caption_limit}")
    result = dict(lines=len(lines), han=sum(counts.values()), roles=dict(counts),
                  captions=len(lengths), longest_caption=max(lengths, default=0), caption_limit=caption_limit,
                  han_only=han_only, issues=issues, check="blocked" if issues else "pass")
    if pace is not None:
        missing = counts.keys() - pace.keys()
        if missing:
            raise ValueError(f"缺角色实测速率 {sorted(missing)}")
        estimate = sum(n / pace[k] for k, n in counts.items()) + extra_seconds
        if not math.isfinite(estimate):
            raise ValueError("估时超出范围")
        result.update(estimated_seconds=round(estimate, 3), extra_seconds=extra_seconds,
                      budget_seconds=budget_seconds,
                      over_budget=None if budget_seconds is None else estimate > budget_seconds)
        if result["over_budget"]:
            result["check"] = "blocked"
            issues.append("估时超过预算，先复核原速样音和文稿。估时不能作为成片实测时长。")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lines", type=Path)
    parser.add_argument("--caption-limit", type=int)
    parser.add_argument("--han-only", action="store_true")
    parser.add_argument("--pace", type=Path, help="JSON object of measured Han characters/second per speaker")
    parser.add_argument("--budget-seconds", type=float)
    parser.add_argument("--extra-seconds", type=float, default=0)
    options = vars(parser.parse_args())
    try:
        for key in ("lines", "pace"):
            if options[key] is not None:
                options[key] = json.loads(options[key].read_text(encoding="utf-8-sig"))
                if options[key] is None:
                    raise ValueError(f"{key} 文件不能为 null")
        result = inspect(**options)
    except (OSError, ValueError, OverflowError) as exc:
        result = dict(check="blocked", reason=str(exc))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["check"] == "pass" else 2


if __name__ == "__main__":
    sys.exit(main())
