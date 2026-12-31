// 本机已有 Playwright + Chromium 时单独运行。只载入内存中的人工测试页面。
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {resolve} from 'node:path'
import {probeLayout} from '../scripts/probe_layout.mjs'

const {chromium} = createRequire(resolve('package.json'))('playwright')
const browser = await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE || undefined})
try {
  for (const mobile of [false, true]) {
    const mode = mobile ? 'mobile-sim' : 'desktop'
    const page = await browser.newPage({
      viewport:{width:400, height:700}, isMobile:mobile, hasTouch:mobile, offline:true
    })
    const measure = (id, ...targets) =>
      page.evaluate(probeLayout, {id, mode, viewport:page.viewportSize(), targets})
    const viewport = '<meta name="viewport" content="width=device-width, initial-scale=1">'
    await page.setContent(viewport + `
      <style>
        button {display:block; width:140px; height:44px; font:16px sans-serif}
        #clip {width:25px; overflow:hidden; white-space:nowrap; transform:scale(.8)}
        #wrap {width:32px; overflow:hidden}
        #mask {position:absolute; inset:0 auto auto 0; width:165px; height:54px}
        @media(max-width:399px){#go{display:none}}
      </style>
      <button id="go" onclick="this.hidden=true;this.style.display='none'">Next</button>
      <button id="clip">Read 1000</button>
      <div id="wrap"><button id="nested">Read</button></div>
      <button id="blank"><span hidden>Keep</span></button>
      <div id="mask" hidden></div>
    `)
    const first = await measure('initial', '#go')
    assert.equal(first.mode, mode)
    assert.equal(first.screen.touchPoints, await page.evaluate(() => navigator.maxTouchPoints))
    assert.equal(first.visual.width, 400)
    assert.equal(first.review, false)
    assert.ok(first.elements[0].textFragments > 0)
    const local = await measure('local', '#clip', '#nested', 'button', '#none')
    assert.deepEqual(local.issues, [])
    assert.ok(local.elements[0].issues.includes('text-clipped'))
    assert.ok(local.elements[1].issues.includes('clipped'))
    assert.deepEqual(local.elements[2].issues, ['ambiguous'])
    assert.deepEqual(local.elements[3].issues, ['missing'])
    assert.ok((await measure('blank', '#blank')).elements[0].issues.includes('no-visible-text'))
    await page.evaluate(() => { document.querySelector('#mask').hidden = false })
    assert.ok((await measure('covered', '#go')).elements[0].issues.includes('possibly-covered'))
    await page.evaluate(() => { document.querySelector('#mask').hidden = true })
    await page.setViewportSize({width:399,height:700})
    assert.deepEqual((await measure('resize', '#go')).elements[0].issues, ['hidden'])
    await page.setViewportSize({width:400,height:700})
    assert.equal((await measure('restore', '#go')).review, false)
    await page.click('#go')
    assert.deepEqual((await measure('after-click', '#go')).elements[0].issues, ['hidden'])
    await page.setContent(viewport + '<div id="wide" style="width:580px">Wide</div>')
    const wide = await measure('wide', '#wide')
    assert.ok(wide.issues.includes('page-overflow'))
    assert.ok(wide.elements[0].issues.includes('outside-viewport'))
    await assert.rejects(measure('empty'), /选择器/)
    if (mobile) {
      await page.goto('data:text/html,<button>Next</button>')
      assert.ok((await measure('no-viewport', 'button')).issues.includes('expanded-viewport'))
    }
    await page.close()
  }
  console.log('Layout probe checked in Chromium',browser.version(),'(desktop and mobile emulation)')
} finally {
  await browser.close()
}
