"""Select internal checks from the assistant's interpretation. No project writes or approvals."""
import argparse
import json
from pathlib import Path
import re
import sys

from check import brief_scope

REVIEW = Path(__file__).resolve().parents[1] / "assets" / "review.md"
PRODUCTS = {"course", "draft", "script", "board", "web", "voice", "preview", "video", "editor", "guide"}
FEATURES = {"flow", "overlay", "hint", "retry", "handoff", "experiment", "archive",
            "silent", "narration", "detail", "capture", "props", "motion", "existing"}
MODES = {"create", "review", "repair", "retro"}
# A focused request limits the work, never the approval and evidence requirements.
FOCUS = {
    "speech": "04 05 08 增2 14 15 16 17 增4 29 31 33 34 35 36",
    "layout": "04 09 10 11 12 18 20 22 23 26 28 增6 30 33 34 35 36",
    "interaction": "04 增1 07 10 增3 11 18 19 20 21 22 23 24 25 26 增5 27 28 增6 29 31 33 34 35 增7 36",
    "delivery": "04 34 35 36 37 38 39",
}


def checklist():
    stage = None
    seen = set()
    result = []
    for line in REVIEW.read_text(encoding="utf8").splitlines():
        if line.startswith("## "):
            stage = line.split()[1]
        if not line.startswith("- [ ]"):
            continue
        match = re.fullmatch(r"- \[ \] \*\*(\d{2}|增\d+)\*\*\s+(.+)", line)
        if not match or not stage or match[1] in seen:
            raise ValueError(f"检查项缺失编号、重复或未归类 {line}")
        seen.add(match[1])
        text = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", match[2])
        result.append(dict(id=match[1], stage=stage, text=text, status="未测"))
    return result


def choices(values, allowed):
    if isinstance(values, str):
        raise ValueError("请用列表指定范围")
    supplied = set(values)
    if supplied - allowed:
        raise ValueError(f"未知选项 {supplied - allowed}")
    return supplied


def plan(products, features=(), mode="create", focus=None, brief=None):
    """Inputs are selected by the assistant, never inferred by matching a teacher's keywords."""
    p = choices(products, PRODUCTS) or {"draft"}
    f = choices(features, FEATURES)
    if mode not in MODES or (focus and (focus not in FOCUS or mode not in {"review", "repair"})):
        raise ValueError("任务或局部复查范围无效")
    if "guide" in p and (len(p) > 1 or f or focus):
        raise ValueError("模板单独选用，不触发制作")
    # A course defaults to spoken teaching. Do not infer a genre, recorder or editor.
    course = "course" in p
    if course:
        p.remove("course")
        p.update(("video", "web"))
        f.update(("flow", "handoff"))
    film = bool(p & {"preview", "video"})
    web = "web" in p or "capture" in f
    visual = film or web or "board" in p
    if brief is not None and not (visual or "voice" in p):
        raise ValueError("本轮不使用时间轴，无需导入项目声明")
    has_text = True
    if brief is None and film and web and "handoff" in f and "silent" not in f:
        f.add("narration")
    if brief is not None:
        roles, declared_voice, presentation = brief_scope(brief)
        if course and presentation == "film":
            raise ValueError("整课包含可接管的 Web 课堂，纯影片请用 video，改版请另存 combined 声明")
        # A separate classroom page may have different text and audio from the film.
        if film or "board" in p:
            has_text = bool(roles)
        if declared_voice and film:
            f.add("narration")
        if not declared_voice and ("voice" in p or (film and "narration" in f)):
            raise ValueError("本次人声与项目声明冲突，请按版本分别规划")
    speak = "voice" in p or "narration" in f
    old = mode != "create" or "existing" in f or "editor" in p
    if speak and "silent" in f:
        raise ValueError("无声与人声要求冲突，按交付件分别规划")
    if "capture" in f and not film:
        raise ValueError("录制操作仅用于试片或成片，单独验网页请用 web")
    if f & {"flow", "hint", "overlay", "retry", "handoff"} and not web and "board" not in p:
        # Design-only briefs can describe a future handoff without making a web page.
        if not p <= {"draft", "script"}:
            raise ValueError("确认交互来自网页还是录屏，避免误启网页制作")
    if "narration" in f and not (film or web or "voice" in p):
        raise ValueError("实际配音需有语音、网页或影片任务")
    if "detail" in f and not visual:
        raise ValueError("放大窗需有对应画面")

    ids = set()

    def include(keys):
        ids.update(keys.split())

    if "guide" not in p:
        if not p <= {"draft", "script"}:
            include("03")
        if old:
            include("04")
    if p & {"draft", "script", "board", "web", "preview", "video"}:
        include("01 02 05 06 07")
    if "script" in p or speak:
        include("08")
    if "experiment" in f or speak:
        include("增2")
    if f & {"props", "experiment", "handoff"}:
        include("增1")
    if visual:
        include("09 12")
        if has_text:
            include("11")
        if f & {"overlay", "hint"}:
            include("10")
        if f & {"experiment", "props", "capture", "handoff"}:
            include("增3")
        if film or "board" in p:
            include("13")
    if speak:
        include("05 14 15 16")
        if old:
            include("17")
        if film or web:
            include("增4")
    if film or web:
        include("18")
    if film or (web and f & {"motion", "overlay", "handoff", "capture"}):
        include("26")
    if web:
        include("19 20 21")
        if f & {"overlay", "hint"}:
            include("22")
        if "overlay" in f:
            include("23")
        if "retry" in f:
            include("24 25")
        if "handoff" in f:
            include("增5")
    if film:
        include("27 28 30 31")
        if speak:
            include("29")
    if (web or film) and "detail" in f:
        include("增6")
    if "video" in p:
        include("32 33 34")
        if old:
            include("35")
        if f & {"experiment", "props", "capture", "handoff"}:
            include("增7")
    if p & {"web", "video", "voice", "preview", "editor"} or "archive" in f:
        include("36 37")
    if "editor" in p:
        include("38")
    if "archive" in f:
        include("39")
    if focus:
        if focus == "speech" and not speak:
            raise ValueError("检查读音需要实际人声")
        if focus == "interaction" and not web:
            raise ValueError("交互复查需要网页或录屏")
        if focus == "layout" and not visual:
            raise ValueError("版式复查需要可见画面")
        if focus == "delivery" and "36" not in ids:
            raise ValueError("交付复查需要具体交付物")
        ids.intersection_update(FOCUS[focus].split())

    selected = [row for row in checklist() if row["id"] in ids]
    if len(selected) != len(ids):
        raise ValueError("检查库与所选规则不匹配")
    # A special-purpose checker is appropriate only when its interaction is present.
    web_checks = [name for name, item in (("flow", "19"), ("overlay", "23"), ("retry", "24"))
                  if web and name in f and item in ids]
    return dict(web_checks=web_checks, mode=mode, products=sorted(p), features=sorted(f), focus=focus,
                read_only=mode in {"review", "retro"} or "guide" in p,
                stages=sorted({row["stage"] for row in selected}), checks=selected)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("products", nargs="*", metavar="PRODUCT", help="无参数只拟首稿，course 规划单条完整影片与同课可接管 Web")
    cli.add_argument("--features", nargs="+", default=[])
    cli.add_argument("--mode", choices=sorted(MODES), default="create")
    cli.add_argument("--focus", choices=sorted(FOCUS))
    cli.add_argument("--manifest", type=Path, help="只读现有时间轴的 brief，沿用文字和人声约定")
    try:
        args = vars(cli.parse_args())
        manifest = args.pop("manifest")
        if manifest:
            project = json.loads(manifest.read_text(encoding="utf-8-sig"))
            if not isinstance(project, dict) or not isinstance(project.get("brief"), dict):
                raise ValueError("项目缺少 brief 对象")
            args["brief"] = project["brief"]
        print(json.dumps(plan(**args), ensure_ascii=False, indent=2))
    except (ValueError, OSError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf8")
    main()
