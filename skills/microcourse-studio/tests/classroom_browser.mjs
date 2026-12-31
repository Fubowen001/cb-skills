// Offline integration test with a real media clock, pointer input and DOM animation.
// This silent WAV is built in memory. No classroom resources, network or speech.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {readFileSync} from 'node:fs'
import {resolve} from 'node:path'

const {chromium} = createRequire(resolve('package.json'))('playwright')
const source = readFileSync(new URL('../assets/classroom.mjs', import.meta.url))
const url = 'data:text/javascript;base64,' + source.toString('base64')
const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined})

async function exercise(touch, unattended = false, branch = false) {
  const page = await browser.newPage({offline:true, hasTouch:touch, isMobile:touch,
    viewport: touch ? {width:390, height:780} : {width:1280, height:720}})
  page.setDefaultTimeout(10000)
  const errors = []
  page.on('pageerror', err => errors.push(String(err)))
  await page.setContent(`
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <style>button{min-height:48px;margin:4px}output{display:block;width:22px}</style>
    <output>●</output>
    <button id="start">播放或继续</button><button id="hold">暂停</button>
    <button id="take">接管</button><button id="edit">变更落点</button>
    <button id="restore">保留作品，回到演示</button>
    <button id="cut">从动作位置接入</button><button id="phrase">从完整句接入</button>`)
  await page.evaluate(async moduleURL => {
    const {createClassroom} = await import(moduleURL)
    const bytes = new Uint8Array(44 + 8000 * 4)
    const wav = new DataView(bytes.buffer)
    for (const [offset, name] of [[0,'RIFF'],[8,'WAVEfmt '],[36,'data']])
      bytes.set(new TextEncoder().encode(name), offset)
    for (const [offset,n] of [[4,bytes.length-8],[16,16],[24,8000],[28,8000],[40,bytes.length-44]])
      wav.setUint32(offset,n,true)
    for (const [offset,n] of [[20,1],[22,1],[32,1],[34,8]]) wav.setUint16(offset,n,true)
    bytes.fill(128,44)
    const clock = new Audio(URL.createObjectURL(new Blob([bytes], {type:'audio/wav'})))
    clock.muted = true
    await new Promise((resolve,reject) => {
      clock.oncanplay = resolve
      clock.onerror = () => reject(Error('Cannot load silent WAV'))
      clock.load()
    })
    const dot = document.querySelector('output')
    let lane = 0, result = null, raf, resumedAt
    const render = () => {
      dot.style.transform = 'translate(' + Math.round(clock.currentTime * 60) + 'px,' + lane + 'px)'
    }
    const ctrl = createClassroom({
      freeze() { clock.pause(); cancelAnimationFrame(raf) },
      read() { return {time:clock.currentTime, lane} },
      async play(state, signal) {
        lane = state.lane
        if (clock.currentTime !== state.time) clock.currentTime = state.time
        resumedAt = clock.currentTime
        render()
        await clock.play()
        function tick() {
          if (signal.aborted) return
          render()
          raf = requestAnimationFrame(tick)
        }
        tick()
      },
      compatible: (a,b) => a.lane === b.lane,
      speech: {
        fps: 25, cues: [{cue_id:'question', start:0, end:45}, {cue_id:'proof', start:50, end:90}],
        read: s => ({audioMs: s.time * 1000, cueId:s.cue}),
      },
      branch: (name, before, now) => ({...now, time:name === 'cut' ? 2.25 : 2, cue:'proof'}),
    })
    clock.onended = () => { render(); ctrl.pause() }
    document.querySelector('#start').onclick = async () => { result = await ctrl.resume() }
    document.querySelector('#hold').onclick = () => ctrl.pause()
    document.querySelector('#take').onclick = () => ctrl.takeover()
    document.querySelector('#edit').onclick = () => {
      if (ctrl.mode === 'teacher') { lane = -6; render() }
    }
    document.querySelector('#restore').onclick = async () => { result = await ctrl.resume('restore') }
    for (const name of ['cut', 'phrase'])
      document.querySelector('#'+name).onclick = async () => { result = await ctrl.resume('branch', name) }
    window.measure = () => ({
      mode:ctrl.mode, at:clock.currentTime, paused:clock.paused, ended:clock.ended,
      x:dot.getBoundingClientRect().x, y:dot.getBoundingClientRect().y,
      lane, saved:ctrl.work?.lane, result, resumedAt,
    })
  }, url)
  const press = id => touch ? page.tap('#'+id) : page.click('#'+id)
  const sample = () => page.evaluate(() => window.measure())
  await press('start')
  if (unattended) {
    await page.waitForFunction(() => window.measure().ended && window.measure().mode === 'paused')
    const end = await sample()
    assert.equal(end.at, 4)
    assert.equal(end.x, 248)
    assert.equal(end.lane, 0)
    assert.equal(end.saved, undefined)
    assert.deepEqual(errors, [])
    await page.close()
    return
  }
  await page.waitForFunction(() => window.measure().at > 0.12 && window.measure().x > 10)
  if (touch) {
    await press('hold')
    const paused = await sample()
    assert.equal(paused.paused, true)
    assert.equal(paused.mode, 'paused')
    await press('edit')
    assert.deepEqual(await sample(), paused)
    await press('take')
    assert.equal((await sample()).x, paused.x)
  } else {
    await press('hold')
    const paused = await sample()
    await press('start')
    await page.waitForFunction(t => window.measure().at > t+0.08, paused.at)
    await press('take')
  }
  const taken = await sample()
  assert.equal(taken.mode, 'teacher')
  assert.ok(taken.paused && !taken.ended && taken.at > 0)
  await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))
  assert.deepEqual(await sample(), taken)
  await press('edit')
  assert.equal((await sample()).y, taken.y-6)
  await press('start')
  const conflicted = await sample()
  assert.equal(conflicted.mode, 'teacher')
  assert.equal(conflicted.result, false)
  assert.equal(conflicted.at, taken.at)
  if (branch) {
    await press('cut')
    assert.deepEqual(await sample(), conflicted)
    await press('phrase')
  } else await press('restore')
  await page.waitForFunction(() => window.measure().mode === 'playing')
  const resumed = await sample()
  assert.equal(resumed.saved, -6)
  assert.equal(resumed.lane, branch ? -6 : 0)
  if (branch) assert.equal(resumed.resumedAt, 2)
  else assert.ok(resumed.at >= taken.at-0.01 && resumed.at < taken.at+1)
  await page.waitForFunction(() => window.measure().ended && window.measure().mode === 'paused')
  const end = await sample()
  assert.equal(end.at, 4)
  assert.equal(end.x, 248)
  assert.deepEqual(errors, [])
  await page.close()
}

try {
  await Promise.all([exercise(false, true), exercise(false), exercise(true), exercise(false, false, true)])
  console.log('Classroom handoff and media clock passed in Chromium (mouse and touch emulation)')
} finally {
  await browser.close()
}
