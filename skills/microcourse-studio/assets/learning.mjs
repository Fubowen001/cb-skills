// One local activity per instance. Only a committed answer is a first attempt.
// No DOM, storage, network or automatic grading of free responses.
export function learningTask(id, hints = []) {
  const text = v => typeof v === 'string' && v.trim().length > 0
  if (!text(id) || !Array.isArray(hints) || !hints.every(text)) throw Error('任务编号或提示无效')
  const steps = hints.slice()
  let draft = '', evidence = '', level = 0, completed = false
  const attempts = [], help = new Set()
  let author = 'student'
  let current = null
  function view() {
    const first = attempts[0] ?? null
    return {id, draft, evidence, level, completed, first,
      independentFirst: first?.source === 'student' ? first : null,
      attempts: attempts.slice(), current}
  }
  // Assistance belongs to this task, not to a snapshot that can be undone.
  function assist(kind) {
    if (!['demo', 'teacher', 'hint'].includes(kind)) throw Error('帮助来源无效')
    help.add(kind)
    current = null
  }
  function source() {
    if (author === 'demo') return 'demo'
    if (help.has('demo')) return 'revision'
    if (help.has('teacher')) return 'teacher'
    return help.has('hint') ? 'hint' : 'student'
  }
  return {
    view, assist,
    edit(answer, reason = '', by = 'student') {
      if (typeof answer !== 'string' || typeof reason !== 'string') throw Error('答案和理由须为文字')
      if (!['student', 'teacher', 'demo'].includes(by)) throw Error('答题来源无效')
      if (by !== 'student') assist(by)
      if (draft !== answer || evidence !== reason || author !== by) current = null
      author = by
      draft = answer
      evidence = reason
      return view()
    },
    hint() {
      if (level >= steps.length) return null
      assist('hint')
      return steps[level++]
    },
    // Distinguish completing an operation from submitting a claim and its evidence.
    completeAction() { completed = true },
    submit({correct = null, justified = null} = {}) {
      if (!text(draft)) throw Error('请先写下你的判断')
      if (![correct, justified].every(v => v === null || typeof v === 'boolean') ||
          (justified === true && !text(evidence))) throw Error('请核对反馈与证据')
      const record = Object.freeze({answer: draft, evidence, hints: level, correct, justified,
        source: source(), help: Object.freeze([...help])})
      if (record.source === 'demo') return record
      current = record
      attempts.push(record)
      return record
    },
    // Clear the workspace for another try on the same problem. Keep all prior help.
    retry() {
      current = null
      draft = evidence = ''
      completed = false
      return view()
    }
  }
}

// The caller verifies that the probe is a different task testing the same objective.
// Null = no defensible decision, false = insufficient on this attempt.
export function learningEvidence(activity, probe) {
  if (probe && probe.id === activity.id) throw Error('换题须有独立编号')
  function explained(r) {
    if (!r) return null
    if (r.correct === false || r.justified === false) return false
    return r.correct === true && r.justified === true && r.evidence.trim() ? true : null
  }
  const first = probe?.first
  return {action:activity.completed, first:activity.first, explained:explained(activity.current),
    probeFirst:first ?? null, independent:first?.source === 'student' && first.hints === 0 ? explained(first) : null}
}
