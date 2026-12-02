import { bootPhoneShell } from './phone-shell.js'
import {
  clearTrials,
  downloadTrialsCsv,
  getActiveParticipant,
  listParticipants,
  listTrials,
  removeParticipant,
  setActiveParticipantId,
} from './experiment.js'

bootPhoneShell()

const $ = (id) => document.getElementById(id)

const participantList = $('participantList')
const trialList = $('trialList')
const trialSummary = $('trialSummary')
const activeHint = $('activeHint')

function formatTime(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function formatPct(v) {
  if (v == null || Number.isNaN(Number(v))) return '—'
  return `${Math.round(Number(v))}%`
}

function renderParticipants() {
  const list = listParticipants()
  const active = getActiveParticipant()
  activeHint.textContent = active
    ? `当前：${active.participantId} · ${active.name}`
    : '尚未选择当前被试'

  if (!list.length) {
    participantList.innerHTML =
      '<div class="exp-empty">暂无被试，请到「设置」中登记</div>'
    return
  }

  participantList.innerHTML = ''
  for (const p of list) {
    const row = document.createElement('div')
    row.className = `exp-row${active && active.id === p.id ? ' is-active' : ''}`
    row.innerHTML = `
      <div class="exp-row__main">
        <span class="exp-row__id">${p.participantId}</span>
        <span>${p.name}</span>
        ${p.note ? `<div class="exp-row__meta">${p.note}</div>` : ''}
      </div>
      <div class="exp-row__actions">
        <button class="exp-mini-btn" type="button" data-act="select">设为当前</button>
        <button class="exp-mini-btn exp-mini-btn--danger" type="button" data-act="remove">删除</button>
      </div>
    `
    row.querySelector('[data-act="select"]').addEventListener('click', () => {
      setActiveParticipantId(p.id)
      renderAll()
    })
    row.querySelector('[data-act="remove"]').addEventListener('click', () => {
      if (!confirm(`删除被试 ${p.participantId} ${p.name}？\n（不会删除已有训练记录）`)) return
      removeParticipant(p.id)
      renderAll()
    })
    participantList.appendChild(row)
  }
}

function renderTrials() {
  const trials = listTrials()
  trialSummary.textContent = `共 ${trials.length} 条`
  if (!trials.length) {
    trialList.innerHTML = '<div class="exp-empty">尚无训练记录。完成关卡后会自动写入。</div>'
    return
  }

  trialList.innerHTML = ''
  for (const t of trials.slice(0, 40)) {
    const row = document.createElement('div')
    row.className = 'exp-row'
    row.innerHTML = `
      <div class="exp-row__main">
        <span class="exp-row__id">${t.participant_id}</span>
        <span>${t.phase_label}</span>
        <div class="exp-row__meta">
          ${formatTime(t.ended_at)} · 总准确率 ${formatPct(t.overall_accuracy)}
          · 偏差 ${t.avg_timing_bias_ms == null ? '—' : `${Math.round(t.avg_timing_bias_ms)}ms`}
          · ${t.end_reason}
        </div>
      </div>
    `
    trialList.appendChild(row)
  }
}

function renderAll() {
  renderParticipants()
  renderTrials()
}

$('btnExport').addEventListener('click', () => {
  const n = listTrials().length
  if (!n) {
    alert('暂无训练记录可导出')
    return
  }
  downloadTrialsCsv()
})

$('btnClearTrials').addEventListener('click', () => {
  if (!listTrials().length) return
  if (!confirm('确认清空全部训练记录？此操作不可恢复。')) return
  clearTrials()
  renderAll()
})

$('btnBack').addEventListener('click', () => {
  window.location.href = '../index.html'
})

renderAll()
