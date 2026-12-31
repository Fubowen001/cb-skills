// 在已到达目标帧的 Chromium 页面调用。targets 的每个选择器须指向一处可见的叶级文字。
export async function probeFonts(page, targets) {
  const cdp = await page.context().newCDPSession(page)
  try {
    await cdp.send('DOM.enable')
    await cdp.send('CSS.enable')
    await page.evaluate(() => document.fonts.ready.then(() => true))
    const {root} = await cdp.send('DOM.getDocument')
    const rows = []
    for (const [role, selector] of Object.entries(targets)) {
      const {nodeIds} = await cdp.send('DOM.querySelectorAll', {nodeId: root.nodeId, selector})
      if (nodeIds.length !== 1) throw new Error('需唯一文字节点 ' + selector)
      const element = page.locator(selector)
      const read = () => element.evaluate(el => {
        if (el.childElementCount || !el.checkVisibility({opacityProperty: true, visibilityProperty: true})) return ''
        const r = el.getBoundingClientRect()
        if (!r.width || !r.height || r.right <= 0 || r.bottom <= 0 ||
            r.left >= innerWidth || r.top >= innerHeight) return ''
        return el.textContent.trim()
      })
      const text = await read()
      const {fonts} = await cdp.send('CSS.getPlatformFontsForNode', {nodeId: nodeIds[0]})
      if (!text || !fonts.length || text !== await read())
        throw new Error('未取得稳定可见的字形 ' + selector)
      const characters = [...new Set(text.replace(/\s/gu, ''))].join('')
      rows.push({role, characters, fonts: fonts.map(({postScriptName, glyphCount}) =>
        ({postScriptName, glyphCount}))})
    }
    return rows
  } finally {
    await cdp.detach()
  }
}
