import {
  getStoredUserSettings,
  setStoredUserSettings,
  resolveDifficultyBeatRate,
  DIFFICULTY_LEVEL_OPTIONS,
} from './constants.js'
import { bootPhoneShell } from './phone-shell.js'
import {
  getActiveParticipant,
  setActiveParticipantId,
  upsertParticipant,
} from './experiment.js'

bootPhoneShell()

const form = document.getElementById('settingsForm')
const btnBack = document.getElementById('btnBack')
const btnSave = document.getElementById('btnSave')
const difficultyHint = document.getElementById('difficultyHint')
const formMsg = document.getElementById('formMsg')
const participantIdInput = document.getElementById('participantId')
const participantNameInput = document.getElementById('participantName')
const participantNoteInput = document.getElementById('participantNote')

const fields = {
  cognitive_level: document.getElementById('cognitive_level'),
  motor_ability: document.getElementById('motor_ability'),
  difficulty_level: document.getElementById('difficulty_level'),
  target_duration: document.getElementById('target_duration'),
}

const RATE_LABEL = {
  0.8: '慢速',
  0.9: '偏慢',
  1.0: '标准',
  1.1: '偏快',
  1.2: '快速',
}

function fillForm(settings) {
  fields.cognitive_level.value = settings.cognitive_level
  fields.motor_ability.value = settings.motor_ability
  fields.difficulty_level.value = settings.difficulty_level
  fields.target_duration.value = String(settings.target_duration)
  updateHint()
}

function readForm() {
  return {
    cognitive_level: fields.cognitive_level.value,
    motor_ability: fields.motor_ability.value,
    difficulty_level: fields.difficulty_level.value,
    target_duration: Number(fields.target_duration.value),
  }
}

function updateHint() {
  if (!difficultyHint) return
  const draft = readForm()
  const rate = resolveDifficultyBeatRate(draft)
  const label = RATE_LABEL[rate] || ''
  if (draft.difficulty_level === 'auto') {
    difficultyHint.textContent = `自动匹配：${rate.toFixed(1)} 倍速（${label}）`
  } else {
    const opt = DIFFICULTY_LEVEL_OPTIONS.find((o) => o.value === draft.difficulty_level)
    difficultyHint.textContent = opt ? `固定：${rate.toFixed(1)} 倍速（${label}）` : ''
  }
}

function showParticipantMsg(text, isError = false) {
  if (!formMsg) return
  formMsg.textContent = text || ''
  formMsg.classList.toggle('is-error', !!isError)
}

function fillParticipantFields(p) {
  if (!p) return
  participantIdInput.value = p.participantId
  participantNameInput.value = p.name || ''
  participantNoteInput.value = p.note || ''
}

function goHome() {
  window.location.href = '../index.html'
}

function saveAndBack() {
  setStoredUserSettings(readForm())

  const pid = String(participantIdInput.value || '').trim()
  const name = String(participantNameInput.value || '').trim()
  const note = String(participantNoteInput.value || '').trim()

  if (pid || name) {
    try {
      const item = upsertParticipant({ participantId: pid, name, note })
      setActiveParticipantId(item.id)
    } catch (err) {
      showParticipantMsg(err.message || '被试保存失败', true)
      return
    }
  }

  goHome()
}

fillForm(getStoredUserSettings())

const active = getActiveParticipant()
if (active) fillParticipantFields(active)

;['cognitive_level', 'motor_ability', 'difficulty_level'].forEach((key) => {
  fields[key].addEventListener('change', updateHint)
})

btnBack.addEventListener('click', goHome)
btnSave.addEventListener('click', (e) => {
  e.preventDefault()
  saveAndBack()
})

form.addEventListener('submit', (e) => {
  e.preventDefault()
  saveAndBack()
})
