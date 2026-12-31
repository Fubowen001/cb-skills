import assert from 'node:assert/strict'
import {createClassroom} from '../assets/classroom.mjs'

// A half-completed drawing and an unfinished explanation share one clock.
function setup(options = {}) {
  const live = {frame: 31, cue: 'compare', line: [1, 2.5], draft: '我认为'}
  let audio = false, starts = 0, freezes = 0, signal
  const controls = createClassroom({
    read: () => live,
    freeze() { freezes++; audio = false },
    play(state, token) {
      starts++
      signal = token
      Object.assign(live, state)
      audio = true
      return options.start?.(state, token)
    },
    compatible: (before, after) => before.cue === after.cue &&
      before.frame === after.frame && before.line.join() === after.line.join(),
    branch: (name, before, now) => name === 'proof' && now.line[1] === 4 ?
      {...now, frame: 88, cue: 'proof'} : null,
    ...options.adapter,
  })
  return {controls, live, status: () => ({audio, starts, freezes, signal})}
}

{
  const {controls: c, live, status} = setup()
  assert.equal(c.mode, 'paused')
  assert.equal(await c.resume('restore'), false)
  assert.equal(await c.resume(), true)
  const first = status().signal
  live.frame++
  assert.equal(c.pause(), true)
  assert.equal(c.pause(), false)
  assert.equal(c.mode, 'paused')
  assert.ok(first.aborted && !status().audio)
  assert.equal(c.takeover(), true)
  assert.equal(c.mode, 'teacher')
  assert.equal(live.frame, 32)
  assert.equal(live.line[1], 2.5)
  live.draft += '两条线一样长'
  assert.equal(c.takeover(), false)
  assert.equal(c.pause(), false)
  assert.equal(await c.resume(), true)
  assert.equal(c.mode, 'playing')
  assert.equal(live.draft, '我认为两条线一样长')
  assert.equal(status().freezes, 1)
  assert.equal(c.takeover(), true)
  assert.ok(!status().audio)
  live.line[1] = 5
  assert.equal(await c.resume(), false)
  assert.equal(await c.resume('branch', 'proof'), false)
  assert.equal(await c.resume('other'), false)
  assert.equal(c.mode, 'teacher')
  assert.equal(live.line[1], 5)
  assert.equal(status().starts, 2)
  assert.equal(await c.resume('restore'), true)
  assert.equal(live.line[1], 2.5)
  assert.equal(live.frame, 32)
  c.work.line[1] = 99
  assert.equal(c.work.line[1], 5)
  c.takeover()
  live.line[1] = 4
  assert.equal(await c.resume('branch', 'proof'), true)
  assert.deepEqual([live.frame, live.cue, live.line[1]], [88, 'proof', 4])
  assert.deepEqual([c.work.frame, c.work.cue, c.work.line[1]], [32, 'compare', 4])
}

{
  const {controls: c} = setup({adapter:{compatible:undefined}})
  c.takeover()
  assert.equal(await c.resume(), false) // No unverified narration.
  assert.equal(await c.resume('restore'), true)
}

{
  let rejectOld
  const {controls: c, status} = setup({start() {
    if (!rejectOld) return new Promise((_, reject) => { rejectOld = reject })
  }})
  const first = c.resume()
  assert.equal(c.mode, 'starting')
  assert.equal(await c.resume(), false)
  assert.equal(status().starts, 1)
  const old = status().signal
  assert.equal(c.takeover(), true)
  assert.equal(await first, false)
  assert.ok(old.aborted && !status().audio)
  assert.equal(await c.resume(), true)
  rejectOld(Error('迟到的旧请求'))
  await Promise.resolve()
  assert.equal(c.mode, 'playing')
  assert.ok(status().audio && !status().signal.aborted)
}

{
  let fail = true
  const {controls: c, live, status} = setup({async start(state) {
    if (fail) {
      fail = false
      state.frame = live.frame = 0
      throw Error('媒体尚未就绪')
    }
  }})
  c.takeover()
  live.line[1] = 4
  await assert.rejects(c.resume('branch', 'proof'), /媒体尚未就绪/)
  assert.equal(c.mode, 'paused')
  assert.ok(status().signal.aborted && !status().audio)
  assert.equal(c.work.line[1], 4)
  assert.equal(await c.resume(), true)
  assert.equal(live.frame, 88)
}
{
  const speech = {
    fps: 25,
    cues: [{cue_id:'A', start:5, end:26}, {cue_id:'B', start:30, end:50}],
    read: s => ({audioMs:s.at, cueId:s.cue}),
  }
  const {controls:c, live, status} = setup({adapter:{
    speech,
    branch: (name, before, now) => ({...now, at:Number(name), cue:'B'}),
  }})
  Object.assign(live, {cue:'A', at:880})
  assert.equal(await c.resume(), true)
  c.pause()
  assert.equal(await c.resume(), true) // exactly the same syllable
  c.takeover()
  live.line[1] = 6
  assert.equal(await c.resume('branch', '1350'), false) // inside B
  assert.equal(await c.resume('branch', '1020'), false) // tail of A
  assert.equal(c.mode, 'teacher')
  assert.equal(status().starts, 2)
  assert.equal(await c.resume('branch', '1100'), true)
  assert.equal(live.at, 1100)
  assert.equal(c.work.line[1], 6)
  c.takeover()
  live.at = 1340
  assert.equal(await c.resume(), false) // changed seek despite a compatible diagram
  speech.fps = 30
  speech.cues[1] = {cue_id:'B', start:125, end:180}
  assert.equal(await c.resume('branch', String(125000/30 + 1)), false)
  assert.equal(await c.resume('branch', String(125000/30)), true)
}
console.log('Classroom playback and handoff checks passed')
