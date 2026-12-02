import {
  getStoredSpeedRate,
  setStoredSpeedRate,
  clampSpeedRate,
} from './constants.js'
import { AudioManager } from './audio.js'
import { bootPhoneShell } from './phone-shell.js'

bootPhoneShell()

const slider = document.getElementById('speedSlider')
const current = document.getElementById('speedCurrent')
const btnBack = document.getElementById('btnBack')
const btnConfirm = document.getElementById('btnConfirm')

function tickToRate(tick) {
  return clampSpeedRate(Number(tick) / 10)
}

function rateToTick(rate) {
  return Math.round(clampSpeedRate(rate) * 10)
}

function formatRate(rate) {
  return clampSpeedRate(rate).toFixed(1)
}

function applyLocal(rate) {
  const value = clampSpeedRate(rate)
  slider.value = String(rateToTick(value))
  current.textContent = `当前 ${formatRate(value)} 倍速`
  return value
}

function commit(rate) {
  const value = setStoredSpeedRate(rate)
  AudioManager.getInstance().setPlaybackRate(value)
  applyLocal(value)
  return value
}

function goBack() {
  const params = new URLSearchParams(window.location.search)
  const from = params.get('from')
  const map = {
    'train-sync': './train-sync.html',
    'train-async-basic': './train-async-basic.html',
    'train-async-advanced': './train-async-advanced.html',
  }
  window.location.href = map[from] || '../index.html'
}

slider.addEventListener('input', () => {
  applyLocal(tickToRate(slider.value))
})

slider.addEventListener('change', () => {
  commit(tickToRate(slider.value))
})

btnConfirm.addEventListener('click', () => {
  commit(tickToRate(slider.value))
  goBack()
})

btnBack.addEventListener('click', () => {
  commit(tickToRate(slider.value))
  goBack()
})

applyLocal(getStoredSpeedRate())
