# 网页交互回归

适用于有悬浮提示、引导动画或可重复提交的课堂活动。只做对应项目。两类检查可以独立运行，均不修改课件。录屏制品的字幕与特写另用[对时检查](cues.md)。

## 先定预期，再取实测

1. 按[工作表](../assets/review.md)阶段 02 圈出已显示且必须可读的内容。准备边缘、密集区域、最宽读数、换行和反向操作。留一组未揭晓目标作对照，提示应只避让可见对象，别让它的移动暴露答案。
2. 阶段 04 为每种视口、模式、操作路径分配独立编号。按交付范围覆盖普通、录屏、离线等版本。先复制[预期表](../assets/web.expected.json)写好场景编号、阈值与输入，再从实际浏览器采集[实测表](../assets/web.example.json)。同一份预期可列多个编号，输入或阈值不同就分表运行。
3. 在技能目录运行下列示例，第二行换成项目副本。只查一类时，从预期及每条实测记录中同时去掉另一类。场景不能遗漏、重复或互相顶替。

```bash
python scripts/check_web.py assets/web.example.json --expect assets/web.expected.json
python scripts/check_web.py PROJECT/observed.json --expect PROJECT/expected.json
```

成功返回 0 并报告最小净距、首次达到该值的帧和测量范围。失败返回 2，按编号和第一处异常复现。工具只比对输入记录，不会自动打开页面。示例数据不能充当本课验收记录。

## 提示框能读，动画经过时也要能读

- 测 `hover` 悬停、`press` 按下、`motion` 引导经过、`settled` 动画结束仍不挪动。最后移开检查提示按设计消失或归位。全页无滚动仍须测框内文字、邻近标记和画板边缘。优先换侧或移到空处，避免把点名隐藏、把提示推到弧线上。
- 预期的 `targets` 是受保护的可见对象最少数量。用精确选择器限定本题，另外核实对象身份。净距 `gap` 由本课设定，单位为 CSS 像素，0 允许贴边。必测运动元素填 `"motion":["arc","tip"]`，只测其一就只写该项。没有引导动画时写空数组，省去运动段。
- 参考下例在 Playwright 里采样。将选择器替换为页面中的真实对象，先等待字体加载。引导弧应选真实 SVG 路径，端点应选整个星芒组。为描边、光晕和盒外尾迹按实际大小设置额外留白。画板、提示框和读数各匹配一个可见元素，点名可匹配多个。浏览器需支持 `Element.checkVisibility`。

```js
import {probeOverlay} from './scripts/probe_overlay.mjs'

const options = {
  bounds: '.board', panel: '.hint-box', text: '.reading', targets: '.point-name',
  arc: 'path.guide', tip: '.spark', arcPad: 1, tipPad: 2
}
// page 为本课的 Playwright 标签页。把鼠标移到待测位置后调用。
const hover = await page.evaluate(probeOverlay, options)
```

要连续采样，在导航前用 `await page.addInitScript({content: 'window.measureHint = ' + probeOverlay.toString()})` 注册函数。在页面内用 `requestAnimationFrame` 从操作前到特效结束连续调用 `window.measureHint(options)`。每条加 `frame` 与 `phase`，保留原始采样序号，不能删掉坏帧再编号。运动段至少连续三帧且覆盖开始、中间、结束。实际验收保存整个过程和最险帧，三帧只是一条防止仅报首尾的最低检查。未触发、零可见对象和必要测量缺失均不能算通过。

|实测字段|如何判读|
|---|---|
|`panelGap`、`textGap`|提示框、读数分别到所有可见保护对象的最小净距。两个都须达到 gap。|
|`edgeGap`、`inset`|提示框在画板内、读数在提示框内的最小余量，负值表示越界。|
|`arcGap`、`arcPanelGap`|引导弧到读数、提示框的最小净距。考虑变换、半个笔画宽度、采样误差与额外留白。|
|`tipGap`、`tipPanelGap`|动态端点外框到读数、提示框的最小净距。即使静止时安全，也要检查端点放大或回弹的一帧。|

同一帧统一用视口 CSS 像素。矩形取横纵轴有符号间隙中的较大值。探针沿 SVG 路径采样，保守计入虚线间隙及尚未被遮罩揭示的部分。出现风险时看原帧确认。Canvas、滤镜外溢、遮罩和原生视频需补充实际画面证据。阶段 05 再从录制结果检查一次。

## 成功后改填、越界和重试

只对采用“越界后回到初态，保留待改输入”规则的任务使用本自动检查。其它规则先按产品约定填写[记录表](../assets/records.md)，不要为了检查器改变课堂行为。首次就越界另测。各字段分别取合法边界、刚越界及明显越界，手动完成与带追踪完成分测。

按下表顺序实操，不刷新或用教师预设跳过中间步骤。每步从输入框读出 `values` 字符串数组，从实际画面位置、反馈文案、当前成功标记和轨迹分别读出 `board`、`feedback`、`success`、`trail`。用布尔值记录后两项。排除历史奖章与未完成路径，不能只从一个内部状态推导四个字段。

|step|输入来源|画面及反馈|
|---|---|---|
|success|审定正确输入|goal 与 success，确有当前成功标记。指定 `from_trace: true` 时必须能看见轨迹。|
|edit|改填 invalid，暂不提交|保留旧图须标明 previous，或清空回 origin 与 neutral。本次成功标记撤下。|
|invalid|提交同一越界值|origin 与 invalid，保留可编辑的输入，旧成功标记、路径、计数和粒子提示应清除。|
|wrong|范围内的普通错答|other 或 origin，反馈为 wrong，不能沿用越界提示。|
|retry|再次输入正确值|物体实际回到 goal，显示 success，历史奖励不重复发放。|
|reset|约定的默认输入|origin 与 neutral，旧成功标识、轨迹和纠偏消失。|

保留修前修后同一操作和各版截图。浏览器错误、资源失败、滚动、键盘或触摸、移开后的清理、未重复奖励及动画自然度另外实测。并发超时与单独复跑分开记录，按钮若会自动收起，先交互再等待其它长动画。
