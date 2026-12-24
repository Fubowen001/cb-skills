// Exercise the exported measurement function with predictable CSS-space boxes.
// A real browser pass is still required for fonts, paint, masks and animation.
import assert from 'node:assert/strict'
import {probeOverlay} from '../scripts/probe_overlay.mjs'

function rect(left, top, width, height) {
  const box = {left, top, width, height, right:left+width, bottom:top+height}
  return {checkVisibility:()=>true, getBoundingClientRect:()=>box}
}
const label = rect(20, 130, 20, 20)
const hidden = {...rect(105, 112, 8, 8), checkVisibility:()=>false}
const line = {
  checkVisibility:()=>true,
  getScreenCTM:()=>({a:2, b:0, c:0, d:2, is2D:true}),
  getTotalLength:()=>160,
  getPointAtLength(t) {
    return {matrixTransform:m=>({x:m.a*(t+20), y:m.d*this.y(t)})}
  },
  y:()=>40,
  style:{stroke:'teal', strokeWidth:'4px', strokeOpacity:'1'}
}
const dom = {panel:[rect(60,100,200,60)], text:[rect(100,110,120,40)],
  labels:[label,hidden], board:[rect(0,0,500,300)], arc:[line], tip:[rect(114,74,12,12)]}
globalThis.document = {querySelectorAll:key=>dom[key] || []}
globalThis.getComputedStyle = el=>el.style
const read = ()=>probeOverlay({panel:'panel', text:'text', targets:'labels', bounds:'board',
  arc:'arc', tip:'tip', arcPad:1.5, tipPad:2})

assert.deepEqual(read(), {targets:1, panelGap:20, textGap:60, edgeGap:60,
  inset:10, arcGap:24, arcPanelGap:14, tipGap:22, tipPanelGap:12})
line.style.vectorEffect = 'non-scaling-stroke'
assert.equal(read().arcGap, 26)
// Both endpoints are outside the protected text but the middle cuts across it.
line.y = t=>65-(t-80)**2/256
assert.ok(read().arcGap < 0)
dom.tip=[rect(150,108,6,6)]
assert.ok(read().tipGap < 0)
dom.arc=[hidden]
assert.equal(read().arcGap,null)
dom.labels=[hidden]
assert.throws(read, /保护对象/)
