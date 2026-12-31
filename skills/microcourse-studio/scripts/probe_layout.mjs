// 作为独立函数传给 page.evaluate。只读当前帧，不滚动、不改样式，不导出正文或表单值。
export function probeLayout({id, mode, viewport, targets, tolerance = 1}) {
  const named = value => typeof value === 'string' && value.trim().length > 0
  if (!named(id) || !named(mode) || ![viewport?.width, viewport?.height].every(n => Number.isFinite(n) && n > 0))
    throw new Error('需指定状态编号、设备模式与测试视口')
  if (!Number.isFinite(tolerance) || tolerance < 0 || !Array.isArray(targets) ||
      !targets.length || !targets.every(named) || new Set(targets).size !== targets.length)
    throw new Error('请检查关键元素选择器与像素容差')

  const root = document.documentElement
  const {clientWidth, clientHeight, scrollWidth, scrollHeight} = root
  const v = window.visualViewport
  const x = v?.offsetLeft ?? 0, y = v?.offsetTop ?? 0
  const width = v?.width ?? clientWidth, height = v?.height ?? clientHeight
  const issues = []
  if (clientWidth > viewport.width + tolerance) issues.push('expanded-viewport')
  if (scrollWidth > clientWidth + tolerance) issues.push('page-overflow')
  const outside = (r, b, xClip = true, yClip = true) =>
    (xClip && (r.left < b.left - tolerance || r.right > b.right + tolerance)) ||
    (yClip && (r.top < b.top - tolerance || r.bottom > b.bottom + tolerance))
  const frame = {left:x, top:y, right:x+width, bottom:y+height}
  const visible = el => el.checkVisibility({opacityProperty:true, visibilityProperty:true})

  // 文字可能已经挤出按钮，或被上级固定高度裁去，即使整页宽度正常。
  function textBoxes(el) {
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT)
    const range = document.createRange(), boxes = []
    while (walker.nextNode()) {
      const node = walker.currentNode
      if (!node.data.trim() || !visible(node.parentElement)) continue
      range.selectNodeContents(node)
      for (const b of range.getClientRects())
        if (b.width > 0 && b.height > 0) boxes.push({box:b, owner:node.parentElement})
    }
    return boxes
  }

  function clipped(r, start) {
    for (let a = start; a && a !== root; a = a.parentElement) {
      const style = getComputedStyle(a)
      const cx = style.overflowX !== 'visible', cy = style.overflowY !== 'visible'
      if ((!cx && !cy) || !a.offsetWidth || !a.offsetHeight || style.display === 'inline') continue
      const b = a.getBoundingClientRect()
      const sx = b.width / a.offsetWidth, sy = b.height / a.offsetHeight
      const left = b.left + a.clientLeft*sx, top = b.top + a.clientTop*sy
      if (outside(r, {left, top, right:left+a.clientWidth*sx, bottom:top+a.clientHeight*sy}, cx, cy))
        return true
    }
    return false
  }

  function measure(selector) {
    const all = document.querySelectorAll(selector)
    if (all.length !== 1) return {selector, count:all.length, issues:[all.length ? 'ambiguous' : 'missing']}
    const el = all[0], rect = el.getBoundingClientRect()
    if (!visible(el) || !rect.width || !rect.height) return {selector, issues:['hidden']}
    const problems = new Set(), lines = textBoxes(el)
    if (outside(rect, frame)) problems.add('outside-viewport')
    if (clipped(rect, el.parentElement)) problems.add('clipped')
    if (!lines.length && el.textContent.trim()) problems.add('no-visible-text')
    for (const {box, owner} of lines) {
      if (outside(box, rect)) problems.add('text-overflow')
      if (clipped(box, owner)) problems.add('text-clipped')
    }
    // 沿文行取点。遮挡只标为待复看，不能由命中测试证明像素可见性。
    for (const {box, owner} of lines.length ? lines : [{box:rect,owner:el}]) {
      const py = box.top + box.height/2
      for (const fraction of [0.1, 0.5, 0.9]) {
        const px = box.left + box.width*fraction
        if (px < frame.left || px >= frame.right || py < frame.top || py >= frame.bottom) continue
        const top = document.elementFromPoint(px, py)
        if (!top || (!owner.contains(top) && !top.contains(owner))) problems.add('possibly-covered')
      }
    }
    return {selector, rect:rect.toJSON(), textFragments:lines.length, issues:[...problems]}
  }

  const elements = targets.map(measure)
  return {
    id, mode, viewport, tolerance, issues, elements,
    review:issues.length > 0 || elements.some(el => el.issues.length),
    layout:{clientWidth, clientHeight, innerWidth, innerHeight, scrollWidth, scrollHeight, scrollX, scrollY},
    visual:{x, y, width, height, scale:v?.scale ?? 1},
    screen:{width:screen.width, height:screen.height, dpr:devicePixelRatio, touchPoints:navigator.maxTouchPoints}
  }
}
