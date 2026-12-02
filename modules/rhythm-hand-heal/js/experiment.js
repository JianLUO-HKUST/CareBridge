/** 用户实验：被试登记、训练记录、CSV 导出 */

import {
  COGNITIVE_LEVEL_OPTIONS,
  DIFFICULTY_LEVEL_OPTIONS,
  MOTOR_ABILITY_OPTIONS,
  getStoredSpeedRate,
  getStoredUserSettings,
  resolveDifficultyBeatRate,
} from './constants.js'

const PARTICIPANTS_KEY = 'carebridgeV0_handHealExperimentParticipants'
const ACTIVE_PARTICIPANT_KEY = 'carebridgeV0_handHealActiveParticipantId'
const TRIALS_KEY = 'carebridgeV0_handHealExperimentTrials'

const PHASE_META = {
  sync: { phase: 1, phase_code: 'sync', phase_label: '同步训练' },
  'async-basic': { phase: 2, phase_code: 'async-basic', phase_label: '初级异步' },
  'async-advanced': { phase: 3, phase_code: 'async-advanced', phase_label: '高级异步' },
}

function optionLabel(options, value) {
  const hit = options.find((o) => o.value === value)
  return hit ? hit.label : value || ''
}

function settingsSnapshot() {
  const settings = getStoredUserSettings()
  const resolvedRate = resolveDifficultyBeatRate(settings)
  return {
    cognitive_level: settings.cognitive_level,
    cognitive_level_label: optionLabel(COGNITIVE_LEVEL_OPTIONS, settings.cognitive_level),
    motor_ability: settings.motor_ability,
    motor_ability_label: optionLabel(MOTOR_ABILITY_OPTIONS, settings.motor_ability),
    difficulty_level: settings.difficulty_level,
    difficulty_level_label: optionLabel(DIFFICULTY_LEVEL_OPTIONS, settings.difficulty_level),
    target_duration_min: settings.target_duration,
    speed_rate: getStoredSpeedRate(),
    resolved_beat_rate: resolvedRate,
  }
}

function uid(prefix) {
  return `${prefix}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`
}

function readJson(key, fallback) {
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return fallback
    const parsed = JSON.parse(raw)
    return parsed == null ? fallback : parsed
  } catch (e) {
    return fallback
  }
}

function writeJson(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch (e) {
    console.warn('[experiment] localStorage 写入失败', e)
  }
}

function normalizeParticipantId(raw) {
  const text = String(raw || '')
    .trim()
    .toUpperCase()
    .replace(/\s+/g, '')
  return text
}

export function listParticipants() {
  const list = readJson(PARTICIPANTS_KEY, [])
  return Array.isArray(list) ? list.slice().sort((a, b) => a.participantId.localeCompare(b.participantId)) : []
}

export function getParticipantById(id) {
  return listParticipants().find((p) => p.id === id) || null
}

export function getActiveParticipant() {
  if (sessionStorage.getItem('carebridgeRhythmRun') !== sessionStorage.getItem('carebridgeRhythmReady')) return null;
  const id = localStorage.getItem(ACTIVE_PARTICIPANT_KEY) || ''
  if (!id) return null
  const active = getParticipantById(id);
  const expected = sessionStorage.getItem('carebridgeRhythmParticipantId');
  return active && (!expected || active.participantId === expected) ? active : null;
}

export function setActiveParticipantId(id) {
  if (!id) {
    localStorage.removeItem(ACTIVE_PARTICIPANT_KEY)
    return null
  }
  const p = getParticipantById(id)
  if (!p) return null
  localStorage.setItem(ACTIVE_PARTICIPANT_KEY, id)
  return p
}

export function getParticipantByCode(participantId) {
  const pid = normalizeParticipantId(participantId)
  if (!pid) return null
  return listParticipants().find((p) => p.participantId === pid) || null
}

export function addParticipant({ participantId, name, note = '' }) {
  const pid = normalizeParticipantId(participantId)
  const displayName = String(name || '').trim()
  if (!pid) throw new Error('请填写被试编号')
  if (!displayName) throw new Error('请填写姓名')

  const list = listParticipants()
  if (list.some((p) => p.participantId === pid)) {
    throw new Error(`被试编号 ${pid} 已存在`)
  }

  const item = {
    id: uid('p'),
    participantId: pid,
    name: displayName,
    note: String(note || '').trim(),
    createdAt: new Date().toISOString(),
  }
  list.push(item)
  writeJson(PARTICIPANTS_KEY, list)
  return item
}

/** 新增或更新被试（按编号） */
export function upsertParticipant({ participantId, name, note = '' }) {
  const pid = normalizeParticipantId(participantId)
  const displayName = String(name || '').trim()
  if (!pid) throw new Error('请填写被试编号')
  if (!displayName) throw new Error('请填写姓名')

  const list = listParticipants()
  const idx = list.findIndex((p) => p.participantId === pid)
  if (idx >= 0) {
    list[idx] = {
      ...list[idx],
      name: displayName,
      note: String(note || '').trim(),
    }
    writeJson(PARTICIPANTS_KEY, list)
    return list[idx]
  }

  const item = {
    id: uid('p'),
    participantId: pid,
    name: displayName,
    note: String(note || '').trim(),
    createdAt: new Date().toISOString(),
  }
  list.push(item)
  writeJson(PARTICIPANTS_KEY, list)
  return item
}

export function removeParticipant(id) {
  const list = listParticipants().filter((p) => p.id !== id)
  writeJson(PARTICIPANTS_KEY, list)
  if (localStorage.getItem(ACTIVE_PARTICIPANT_KEY) === id) {
    localStorage.removeItem(ACTIVE_PARTICIPANT_KEY)
  }
}

export function listTrials() {
  const list = readJson(TRIALS_KEY, [])
  return Array.isArray(list)
    ? list.slice().sort((a, b) => String(b.ended_at).localeCompare(String(a.ended_at)))
    : []
}

export function clearTrials() {
  writeJson(TRIALS_KEY, [])
}

export function recordTrial({
  phaseKey,
  result = {},
  endReason = 'completed',
  startedAt,
  durationMs,
}) {
  const participant = getActiveParticipant()
  if (!participant) {
    console.warn('[experiment] 未选择被试，跳过记录')
    return null
  }

  const meta = PHASE_META[phaseKey] || {
    phase: 0,
    phase_code: phaseKey || 'unknown',
    phase_label: phaseKey || 'unknown',
  }
  const settings = settingsSnapshot()
  const endedAt = new Date().toISOString()
  const started = startedAt ? new Date(startedAt).toISOString() : endedAt

  const leftHits = result.leftSuccessCount ?? 0
  const rightHits = result.rightSuccessCount ?? 0
  const leftTotal = result.leftTotalRounds ?? 0
  const rightTotal = result.rightTotalRounds ?? 0

  const trial = {
    trial_id: uid('t'),
    participant_id: participant.participantId,
    participant_name: participant.name,
    participant_note: participant.note || '',
    phase: meta.phase,
    phase_code: meta.phase_code,
    phase_label: meta.phase_label,
    started_at: started,
    ended_at: endedAt,
    duration_ms: Math.max(0, Math.round(durationMs || 0)),
    end_reason: endReason || result.reason || 'completed',
    left_accuracy: result.leftAccuracy ?? null,
    right_accuracy: result.rightAccuracy ?? null,
    overall_accuracy: result.overallAccuracy ?? null,
    async_accuracy: result.asyncAccuracy ?? null,
    avg_timing_bias_ms: result.avgTimingBiasMs ?? null,
    left_hits: leftHits,
    right_hits: rightHits,
    left_total: leftTotal,
    right_total: rightTotal,
    success_count: leftHits + rightHits,
    ...settings,
  }

  trial.carebridge_session_id = sessionStorage.getItem('carebridgeRhythmRun');
  const list = listTrials()
  list.unshift(trial)
  writeJson(TRIALS_KEY, list)
  window.dispatchEvent(new CustomEvent('carebridge:rhythm-trial', {detail:trial}));
  return trial
}

/** CSV 列：键 → 中文表头（覆盖设置页全部字段） */
const CSV_COLUMNS = [
  ['trial_id', '记录ID'],
  ['participant_id', '被试编号'],
  ['participant_name', '姓名'],
  ['participant_note', '备注'],
  ['phase', '关卡序号'],
  ['phase_code', '关卡代码'],
  ['phase_label', '关卡名称'],
  ['started_at', '开始时间'],
  ['ended_at', '结束时间'],
  ['duration_ms', '训练时长_ms'],
  ['end_reason', '结束原因'],
  ['left_accuracy', '左手准确率'],
  ['right_accuracy', '右手准确率'],
  ['overall_accuracy', '总准确率'],
  ['async_accuracy', '异步准确率'],
  ['avg_timing_bias_ms', '平均时序偏差_ms'],
  ['left_hits', '左手命中次数'],
  ['right_hits', '右手命中次数'],
  ['left_total', '左手总轮次'],
  ['right_total', '右手总轮次'],
  ['success_count', '做对次数'],
  ['cognitive_level', '认知障碍分级_代码'],
  ['cognitive_level_label', '认知障碍分级'],
  ['motor_ability', '上肢运动能力_代码'],
  ['motor_ability_label', '上肢运动能力'],
  ['difficulty_level', '训练难度_代码'],
  ['difficulty_level_label', '训练难度'],
  ['target_duration_min', '目标训练时长_分钟'],
  ['speed_rate', '实际节拍倍速'],
  ['resolved_beat_rate', '设置解析倍速'],
]

function enrichTrialForExport(row) {
  const out = { ...row }
  if (!out.cognitive_level_label && out.cognitive_level) {
    out.cognitive_level_label = optionLabel(COGNITIVE_LEVEL_OPTIONS, out.cognitive_level)
  }
  if (!out.motor_ability_label && out.motor_ability) {
    out.motor_ability_label = optionLabel(MOTOR_ABILITY_OPTIONS, out.motor_ability)
  }
  if (!out.difficulty_level_label && out.difficulty_level) {
    out.difficulty_level_label = optionLabel(DIFFICULTY_LEVEL_OPTIONS, out.difficulty_level)
  }
  if (out.resolved_beat_rate == null && out.speed_rate != null) {
    out.resolved_beat_rate = out.speed_rate
  }
  return out
}

function csvEscape(value) {
  if (value == null) return ''
  const text = String(value)
  if (/[",\n\r]/.test(text)) return `"${text.replace(/"/g, '""')}"`
  return text
}

export function trialsToCsv(trials = listTrials()) {
  const lines = [CSV_COLUMNS.map(([, header]) => csvEscape(header)).join(',')]
  for (const raw of trials) {
    const row = enrichTrialForExport(raw)
    lines.push(CSV_COLUMNS.map(([key]) => csvEscape(row[key])).join(','))
  }
  return `\uFEFF${lines.join('\n')}`
}

export function downloadTrialsCsv(filename) {
  const csv = trialsToCsv()
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')
  const name = filename || `hand-heal-trials-${stamp}.csv`
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

/**
 * 在训练开始面板挂载被试选择；返回控制器。
 * @param {HTMLElement} startPanelRoot .start-panel 或含其的节点
 * @param {{ manageHref?: string }} options
 */
export function mountParticipantPicker(startPanelRoot, options = {}) {
  const panel =
    startPanelRoot?.classList?.contains('start-panel')
      ? startPanelRoot
      : startPanelRoot?.querySelector?.('.start-panel')
  if (!panel) return null

  const manageHref = options.manageHref || './experiment.html'
  let wrap = panel.querySelector('[data-exp-picker]')
  if (!wrap) {
    wrap = document.createElement('div')
    wrap.className = 'exp-picker'
    wrap.dataset.expPicker = '1'
    wrap.innerHTML = `
      <label class="exp-picker__label">当前被试</label>
      <select class="exp-picker__select" data-exp-select></select>
      <a class="exp-picker__link" href="${manageHref}">我的 · 导出数据</a>
      <div class="exp-picker__warn is-hidden" data-exp-warn>请先选择被试后再开始训练</div>
    `
    const hint = panel.querySelector('.start-panel__hint')
    if (hint) hint.after(wrap)
    else panel.prepend(wrap)
  }

  const select = wrap.querySelector('[data-exp-select]')
  const warn = wrap.querySelector('[data-exp-warn]')

  function refresh() {
    const list = listParticipants()
    const active = getActiveParticipant()
    select.innerHTML = ''
    const placeholder = document.createElement('option')
    placeholder.value = ''
    placeholder.textContent = list.length ? '请选择被试' : '暂无被试，请先到设置登记'
    select.appendChild(placeholder)
    for (const p of list) {
      const opt = document.createElement('option')
      opt.value = p.id
      opt.textContent = `${p.participantId} · ${p.name}`
      select.appendChild(opt)
    }
    select.value = active ? active.id : ''
    warn.classList.toggle('is-hidden', !!active)
  }

  select.addEventListener('change', () => {
    setActiveParticipantId(select.value || null)
    warn.classList.toggle('is-hidden', !!getActiveParticipant())
  })

  window.addEventListener('carebridge:rhythm-ready', refresh);
  select.disabled = true;
  refresh()

  return {
    refresh,
    requireActive() {
      const active = getActiveParticipant()
      if (!active) {
        warn.classList.remove('is-hidden')
        return null
      }
      return active
    },
  }
}

/**
 * 训练页记录助手：开始时打点，结束时写一条（防重复）。
 * @param {string} phaseKey sync | async-basic | async-advanced
 */
export function createTrialRecorder(phaseKey) {
  let startedAt = 0
  let saved = false

  return {
    begin() {
      startedAt = Date.now()
      saved = false
    },
    save(result, endReason, durationMs) {
      if (saved) return null
      if (!getActiveParticipant()) return null
      saved = true
      return recordTrial({
        phaseKey,
        result: result || {},
        endReason: endReason || result?.reason || 'completed',
        startedAt,
        durationMs,
      })
    },
  }
}
