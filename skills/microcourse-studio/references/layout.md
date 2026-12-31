# 关键画面与控件布局实测

只在有网页或录屏页面时使用。用交付入口的实际文案、字体和最拥挤的反馈。新开一页测首次进入，再从前一个状态真实操作到下一步。首屏、需要滚动才能到达的区域分开取证，先拍原位再滚动。不要为截图改动页面布局。

用已有 Playwright 环境导入[布局探针](../scripts/probe_layout.mjs)。下例的 page 已打开对应课程。用真实版本、选择器、状态和浏览器配置替换示例。每个选择器只匹配一个本步应可见的控件、题干或读数。嵌套的标签可能单独隐藏或溢出，给它独立选择器。

```js
import {probeLayout} from './scripts/probe_layout.mjs'

async function inspect(page, id, mode, targets) {
  await page.evaluate(() => document.fonts.ready.then(() => true))
  const measurement = await page.evaluate(probeLayout, {
    id, mode, viewport: page.viewportSize(), targets
  })
  const image = await page.screenshot()
  return {measurement, image}
}
// 先在真实页面等待本步控件出现并稳定。按版本与状态分别保留测量 JSON 和视口截图。
const first = await inspect(page, 'v2/初入', 'mobile-sim', ['#question', '#submit'])
await page.locator('#submit').click()
await page.locator('#feedback').waitFor({state:'visible'})
const next = await inspect(page, 'v2/首次提交', 'mobile-sim', ['#feedback', '#retry'])
```

- 选窄屏、宽屏和实际布局断点两侧，分别测首次载入和缩放往返。桌面窗口和移动模拟采用各自的浏览器上下文，在相同宽度下对照。手动填入真实模式名，触点数无法判断设备。无固定视口时传入事先约定的测试宽高，不从已经撑宽的页面反推。
- `viewport` 是配置值。`layout` 分开列出根元素可用宽度、窗口内宽、页面滚动宽度和滚动位置。`visual` 记录可见视口与缩放。`screen` 记录屏幕、像素比和触点。单位为 CSS 像素，默认容差 1。页面过宽看 `page-overflow`，布局视口超过设定宽度看 `expanded-viewport`。
- `review` 为真时，按页面或各元素的 `issues` 定位缺失、多匹配、隐藏、超出视口、文字越界、父容器裁切和遮挡风险。检查实拍位置，确认该状态是否允许滚动。点击前后分别核对操作对象、读数和手势结果。修补后沿原路径复测。
- 探针只读当前帧，按文行边框和命中点筛查。透明层、禁用指针事件、旋转、遮罩、输入框内容、画布和视频仍需看实际画面。截图与采样逐次执行，运动段另做[动态避让与重试检查](web.md)。这里的记录单独留存，不能当作 check_web.py 的输入。未采样或未使用真机时写清范围。

有 Playwright 和 Chromium 的环境可在技能目录运行 `node tests/layout_probe.mjs`。测试用内存页面检查正常与异常状态，不能代替课程验收。
