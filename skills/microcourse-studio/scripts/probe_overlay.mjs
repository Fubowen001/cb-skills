// 可直接传给 page.evaluate。每次采一帧，以 CSS 像素返回净距，负值表示相交风险。
export function probeOverlay({panel, text, targets, bounds, arc, tip, arcPad = 0, tipPad = 0}) {
  if (![arcPad, tipPad].every(p => Number.isFinite(p) && p >= 0))
    throw new Error('额外留白须为非负数')

  function visible(selector) {
    if (typeof selector !== 'string' || !selector.trim()) throw new Error('缺少选择器')
    return [...document.querySelectorAll(selector)].filter(el =>
      el.checkVisibility({opacityProperty: true, visibilityProperty: true}))
  }
  function one(selector, optional = false) {
    if (optional && selector == null) return null
    const nodes = visible(selector)
    if (optional && !nodes.length) return null
    if (nodes.length !== 1) throw new Error(`需要一个可见元素，${selector} 匹配 ${nodes.length} 个`)
    return nodes[0]
  }
  function box(el) {
    const b = el.getBoundingClientRect()
    if (!(b.width > 0 && b.height > 0)) throw new Error('测量框无面积')
    return b
  }
  const gap = (a, b) => Math.max(a.left - b.right, b.left - a.right, a.top - b.bottom, b.top - a.bottom)
  const inside = (a, b) => Math.min(a.left - b.left, b.right - a.right, a.top - b.top, b.bottom - a.bottom)
  const badge = box(one(panel)), reading = box(one(text)), board = box(one(bounds))
  const labels = visible(targets).map(box)
  if (!labels.length) throw new Error('未测到可见的保护对象')
  const nearest = b => Math.min(...labels.map(label => gap(b, label)))

  // 保守检查整条曲线，包含虚线空隙和遮罩尚未揭开的部分。不能用外接矩形代替路径。
  function pathGaps(path) {
    const m = path.getScreenCTM()
    const length = path.getTotalLength()
    const style = getComputedStyle(path)
    if (style.stroke === 'none' || Number(style.strokeOpacity) === 0) return null
    if (!m || m.is2D === false || !Number.isFinite(length) || length <= 0)
      throw new Error('引导线须有可测量的二维路径')
    // 每一轴的位移上界用于换算笔画半径及相邻采样点间的最大误差。
    const scale = Math.max(Math.hypot(m.a, m.c), Math.hypot(m.b, m.d))
    const width = parseFloat(style.strokeWidth)
    if (!(scale > 0 && width > 0 && style.strokeWidth.endsWith('px')))
      throw new Error('引导线的变换或笔画宽度不可测')
    const radius = width / 2 * (style.vectorEffect === 'non-scaling-stroke' ? 1 : scale)
    const steps = Math.ceil(length * scale)
    let arcGap = Infinity, arcPanelGap = Infinity
    const distance = (p, b) => Math.max(b.left-p.x, p.x-b.right, b.top-p.y, p.y-b.bottom)
    for (let i = 0; i <= steps; i++) {
      const p = path.getPointAtLength(length * i / steps).matrixTransform(m)
      arcGap = Math.min(arcGap, distance(p, reading))
      arcPanelGap = Math.min(arcPanelGap, distance(p, badge))
    }
    const pad = radius + arcPad + length * scale / (2 * steps)
    return {arcGap: arcGap-pad, arcPanelGap: arcPanelGap-pad}
  }
  const line = one(arc, true), head = one(tip, true)
  const path = line && pathGaps(line), spark = head && box(head)
  return {
    panelGap: nearest(badge), textGap: nearest(reading), targets: labels.length,
    edgeGap: inside(badge, board), inset: inside(reading, badge),
    arcGap: path?.arcGap ?? null, arcPanelGap: path?.arcPanelGap ?? null,
    tipGap: spark ? gap(spark, reading)-tipPad : null,
    tipPanelGap: spark ? gap(spark, badge)-tipPad : null
  }
}
