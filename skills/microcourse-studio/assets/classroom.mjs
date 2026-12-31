// One controller per live classroom. The adapter owns the scene and the media clock.
export function createClassroom({read, freeze, play, compatible = () => false, branch}) {
  if (![read, freeze, play, compatible].every(f => typeof f === 'function') ||
      (branch !== undefined && typeof branch !== 'function')) throw Error('请核对课堂适配器')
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
