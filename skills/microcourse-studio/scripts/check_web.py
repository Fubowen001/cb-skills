"""Compare observed interactions and optional specialist measurements with a scenario."""
import argparse
import json
import math
from pathlib import Path


def require(ok, why):
    if not ok:
        raise ValueError(why)


def finite(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def flow(samples, spec):
    """Check observable milestones without imposing a particular UI or answer key."""
    def named(s):
        return isinstance(s, str) and bool(s.strip())

    def same(a, b):
        if isinstance(a, list):
            return (isinstance(b, list) and len(a) == len(b)
                    and all(same(x, y) for x, y in zip(a, b)))
        if finite(a):
            return finite(b) and a == b
        return (a is None or isinstance(a, (str, bool))) and type(a) is type(b) and a == b

    require(isinstance(spec, list) and spec, "flow 至少需一个预期步骤")
    require(isinstance(samples, list), "flow 实测须为数组")
    seen = set()
    for i, expected in enumerate(spec):
        require(isinstance(expected, dict) and set(expected) == {"step", "action", "state"}
                and named(expected["step"]) and named(expected["action"]),
                f"flow 第 {i+1} 步需填写 step、action、state")
        step, action, fields = expected["step"], expected["action"], expected["state"]
        where = f"flow 第 {i+1} 步 {step}"
        require(step not in seen, f"{where} 编号重复")
        seen.add(step)
        require(isinstance(fields, dict) and fields and all(named(k) for k in fields),
                f"{where} 须指定至少一个可核对的状态字段")
        require(i < len(samples), f"{where} 缺少实测")
        row = samples[i]
        require(isinstance(row, dict) and row.get("step") == step, f"{where} 缺失或乱序")
        require(row.get("action") == action, f"{where} 应执行 {action}")
        state = row.get("state")
        require(isinstance(state, dict), f"{where} 缺少实测状态")
        for key, value in fields.items():
            require(same(value, value), f"{where} {key} 预期值无效")
            require(key in state, f"{where} 缺少 {key}")
            require(same(value, state[key]), f"{where} {key} 状态与预期不符")
    require(len(samples) == len(spec), f"flow 第 {len(spec)+1} 步为未约定的额外记录")
    return {"steps": len(spec)}


def overlay(samples, spec):
    require(isinstance(spec, dict) and set(spec) == {"targets", "gap", "motion"},
            "overlay 需指定 targets、gap、motion")
    count, gap, motion = spec["targets"], spec["gap"], spec["motion"]
    require(type(count) is int and count > 0 and finite(gap) and gap >= 0,
            "保护对象数或最小净距无效")
    require(isinstance(motion, list) and all(x in ("arc", "tip") for x in motion)
            and len(set(motion)) == len(motion), "motion 只允许 arc 和 tip，各一次")
    require(isinstance(samples, list) and samples, "缺少提示采样")
    phases, minima, at = [], {}, {}
    last = -1
    moving = 0
    for sample in samples:
        require(isinstance(sample, dict), "提示采样应为对象")
        frame, phase = sample.get("frame"), sample.get("phase")
        require(type(frame) is int and frame > last, "提示采样帧必须从非负数严格递增")
        where = f"第 {frame} 帧 {phase}"
        if phase == "motion":
            require(not moving or frame == last + 1, f"{where} 引导动画中途缺帧")
            moving += 1
        last = frame
        if not phases or phase != phases[-1]:
            phases.append(phase)
        require(type(sample.get("targets")) is int and sample["targets"] >= count,
                f"{where} 可见保护对象不足 {count} 个")
        checks = {"panelGap": gap, "textGap": gap, "edgeGap": 0, "inset": 0}
        for effect in ("arc", "tip"):
            keys = (effect + "Gap", effect + "PanelGap")
            if any(sample.get(k) is not None for k in keys) or (phase == "motion" and effect in motion):
                checks.update(dict.fromkeys(keys, gap))
        for key, threshold in checks.items():
            value = sample.get(key)
            require(finite(value), f"{where} 缺少有效的 {key} 测量")
            require(value >= threshold, f"{where} {key} 为 {value} px，要求至少 {threshold} px")
            if key not in minima or value < minima[key]:
                minima[key], at[key] = value, frame
    required = ["hover", "press"] + (["motion"] if motion else []) + ["settled"]
    require(phases == required, f"提示阶段缺失或乱序，应为 {required}")
    require(not motion or moving >= 3, "动画至少要有连续三帧，包含中间态")
    return {"samples": len(samples), "motion_frames": moving,
            "minimum_css_px": minima, "first_minimum_frame": at}


def retry(states, spec):
    fields = {"success", "invalid", "wrong", "reset"}
    require(isinstance(spec, dict) and fields <= spec.keys() <= fields | {"from_trace"},
            "retry 需指定 success、invalid、wrong、reset 输入，另可指定 from_trace")
    require(type(spec.get("from_trace", False)) is bool, "from_trace 须为布尔值")
    for field in fields:
        values = spec[field]
        require(isinstance(values, list) and values and all(isinstance(x, str) for x in values),
                f"{field} 需要按字段顺序填写字符串数组")
    n = len(spec["success"])
    require(all(len(spec[k]) == n for k in fields), "各次输入字段数量不一致")
    require(len({tuple(spec[k]) for k in ("success", "invalid", "wrong")}) == 3,
            "成功、越界、普通错答需要不同的输入")
    sequence = ["success", "edit", "invalid", "wrong", "retry", "reset"]
    require(isinstance(states, list) and all(isinstance(s, dict) for s in states)
            and [s.get("step") for s in states] == sequence, f"重试步骤缺失或乱序，应为 {sequence}")
    for s in states:
        step = s["step"]
        key = {"edit": "invalid", "retry": "success"}.get(step, step)
        require(s.get("values") == spec[key], f"{step} 输入值与预期不符")
        require(type(s.get("success")) is bool and type(s.get("trail")) is bool,
                f"{step} 缺少本次成功标识或旧轨迹的可见状态")
        board, feedback = s.get("board"), s.get("feedback")
        if step in ("success", "retry"):
            require(s["success"] and (board, feedback) == ("goal", "success"),
                    f"{step} 未实际完成或反馈不一致")
            if step == "success" and spec.get("from_trace"):
                require(s["trail"], "未验证有轨迹的成功状态")
            continue
        require(not s["success"], f"{step} 仍显示本次成功")
        if step == "edit":
            require((board, feedback) == ("goal", "previous")
                    or ((board, feedback) == ("origin", "neutral") and not s["trail"]),
                    "改填后应标明上次结果或清空旧结果")
            continue
        require(not s["trail"], f"{step} 仍有上次成功轨迹")
        if step == "invalid":
            require((board, feedback) == ("origin", "invalid"), "越界提交未回到起点或缺少纠偏")
        elif step == "wrong":
            require(board in ("other", "origin") and feedback == "wrong", "普通错答未正确处理")
        else:
            require((board, feedback) == ("origin", "neutral"), "重置后仍有旧结果或提示")
    return {"steps": len(states), "from_trace": states[0]["trail"]}


def check(data, plan):
    checks = {"flow": flow, "overlay": overlay, "retry": retry}
    require(isinstance(plan, dict) and {"runs"} < plan.keys() <= {"runs", *checks},
            "预期须有 runs 和至少一类网页检查")
    names = plan["runs"]
    require(isinstance(names, list) and names and all(isinstance(x, str) and x.strip() for x in names)
            and len(set(names)) == len(names), "场景编号应非空且不重复")
    runs = data.get("runs") if isinstance(data, dict) else None
    require(isinstance(runs, list) and len(runs) == len(names), "实测场景数量不符")
    results = {}
    for run in runs:
        require(isinstance(run, dict) and run.get("id") in names and run["id"] not in results,
                "场景编号缺失、未知或重复")
        label = run["id"]
        require(set(run) == {"id"} | (plan.keys() - {"runs"}), f"{label} 实测项目与预期不一致")
        try:
            results[label] = {k: fn(run[k], plan[k]) for k, fn in checks.items() if k in plan}
        except ValueError as error:
            raise ValueError(f"{label} / {error}") from error
    return {"check": "pass", "runs": results, "scope": "仅核对已登记的浏览器测量与操作状态"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observed", type=Path)
    parser.add_argument("--expect", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = check(*(json.loads(p.read_text(encoding="utf-8-sig"))
                         for p in (args.observed, args.expect)))
    except (ValueError, OSError) as error:
        print(json.dumps({"check": "blocked", "reason": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
