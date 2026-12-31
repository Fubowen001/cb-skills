function canEnter(speech, anchor, target, route) {
  const {audioMs, cueId} = speech.read(target)
  if (!Number.isFinite(audioMs) || audioMs < 0) return false
  if (route !== 'branch') {
    const held = speech.read(anchor)
    return audioMs === held.audioMs && cueId === held.cueId
  }
  const at = Math.round(audioMs * 1000)
  const next = speech.cues.find(c => Math.round(c.end * 1e6 / speech.fps) > at)
  if (!next || !cueId || next.cue_id !== cueId) return false
  const wait = Math.round(next.start * 1e6 / speech.fps) - at
  return wait >= 0 && wait <= 2000000
}

// One controller per live classroom. The adapter owns the scene and the media clock.
export function createClassroom({read, freeze, play, compatible = () => false, branch, speech}) {
  if (![read, freeze, play, compatible].every(f => typeof f === 'function') ||
      (branch !== undefined && typeof branch !== 'function')) throw Error('请核对课堂适配器')
  if (speech !== undefined && (!Number.isInteger(speech?.fps) || speech.fps <= 0 ||
      !Array.isArray(speech.cues) || !speech.cues.length || typeof speech.read !== 'function'))
    throw Error('请核对原声时间轴')
  let mode = 'paused', run = null
  let anchor, work = null, retry = null
  function snapshot(value) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw Error('缺少场景快照')
    return structuredClone(value)
  }

  function pause() {
    if (!run) return false
    const old = run
    run = null
    mode = 'paused'
    old.abort()
    freeze() // Synchronous. Leave the actual intermediate frame on screen.
    return true
  }

  function takeover() {
    if (mode === 'teacher') return false
    pause()
    anchor = snapshot(read())
    retry = null
    mode = 'teacher'
    return true
  }

  async function resume(route = 'continue', name) {
    if (run || (mode !== 'teacher' && route !== 'continue')) return false
    let target = retry ?? snapshot(read())
    if (mode === 'teacher') {
      const live = target
      if (route === 'continue') {
        if (compatible(snapshot(anchor), snapshot(live)) !== true) return false
      } else if (route === 'restore') {
        target = anchor
      } else if (route === 'branch' && branch && typeof name === 'string' && name.trim()) {
        const matched = branch(name, snapshot(anchor), snapshot(live))
        if (matched == null || matched === false) return false
        target = snapshot(matched)
      } else return false
      if (speech && !canEnter(speech, anchor, target, route)) return false
      work = live
    }
    const current = new AbortController()
    const {signal} = current
    const cancelled = new Promise(resolve => signal.addEventListener('abort', resolve, {once:true}))
    run = current
    retry = null
    mode = 'starting'
    try {
      await Promise.race([play(snapshot(target), signal), cancelled])
      if (run !== current) return false
      mode = 'playing'
      return true
    } catch (error) {
      if (run !== current) return false
      // A failed seek may have applied only part of a branch. Retry the approved target.
      retry = target
      pause()
      throw error
    }
  }

  return {
    get mode() { return mode },
    get work() { return structuredClone(work) },
    pause, takeover, resume,
  }
}
