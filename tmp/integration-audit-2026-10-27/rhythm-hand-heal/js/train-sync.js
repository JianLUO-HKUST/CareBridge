import { IMAGE_PATHS, getStoredSpeedRate, getRippleDuration } from './constants.js'
import { AudioManager } from './audio.js'
import { GameSession, Phase1Sync, formatPhase1CompleteMessage } from './phase1.js'
import { bootPhoneShell } from './phone-shell.js'
import { metrics } from './metrics.js'
import {
  createTrialRecorder,
  mountParticipantPicker,
} from './experiment.js'
import {
  ensureCameraForTrain,
  pauseHandTracking,
  resumeHandTracking,
  resetHandSample,
} from '../camera/hands.js'

bootPhoneShell()

const $ = (id) => document.getElementById(id)

const ui = {
  app: $('app'),
  title: $('trainTitle'),
  rhythm: $('rhythmProgress'),
  startPanel: $('startPanel'),
  kid: $('kidVideo'),
  gestureZone: $('gestureZone'),
  footer: $('trainFooter'),
  btnStart: $('btnStart'),
  btnPause: $('btnPause'),
  btnSpeed: $('btnSpeed'),
  btnEnd: $('btnEnd'),
  rewardModal: $('rewardModal'),
  rewardMessage: $('rewardMessage'),
  btnRewardOk: $('btnRewardOk'),
  beatDots: Array.from(document.querySelectorAll('.beat-dot')),
  leftIcon: document.querySelector('[data-side="left"]'),
  rightIcon: document.querySelector('[data-side="right"]'),
}

let session = null
let gameState = 'ready'
let progressIndex = -1
let activeIndex = -1
let ripplePulse = -1
let lastProgressIndex = -1
let successCount = 0
let skipComplete = false
let pausedActiveIndex = -1
let pausedProgressIndex = -1
let rippleDuration = getRippleDuration(getStoredSpeedRate())
const participantPicker = mountParticipantPicker(ui.startPanel)
const trialRecorder = createTrialRecorder('sync')

function persistTrial(result, endReason) {
  trialRecorder.save(result, endReason, metrics.elapsedMs())
}

function show(el) {
  el.classList.remove('is-hidden')
}

function hide(el) {
  el.classList.add('is-hidden')
}

function syncKidToBgm() {
  if (!ui.kid || ui.kid.paused) return
  const audio = AudioManager.getInstance()
  const rate = audio.getPlaybackRate()
  const bgmTime = audio.getBGMCurrentTime()
  try {
    if (Math.abs(ui.kid.playbackRate - rate) > 0.01) {
      ui.kid.playbackRate = rate
    }
    // 以 BGM 时间为准对齐视频，避免视频跑得比音乐快
    if (Math.abs(ui.kid.currentTime - bgmTime) > 0.08) {
      ui.kid.currentTime = bgmTime
    }
  } catch (e) {
    // ignore
  }
}

function syncKidPlaybackRate() {
  if (!ui.kid) return
  try {
    ui.kid.playbackRate = AudioManager.getInstance().getPlaybackRate()
  } catch (e) {
    // ignore
  }
}

function playKidVideo() {
  if (!ui.kid) return
  syncKidPlaybackRate()
  try {
    ui.kid.currentTime = AudioManager.getInstance().getBGMCurrentTime() || 0
  } catch (e) {
    ui.kid.currentTime = 0
  }
  const playPromise = ui.kid.play()
  if (playPromise && playPromise.catch) {
    playPromise.catch((err) => console.warn('[kidVideo] 播放失败', err))
  }
}

function pauseKidVideo() {
  if (!ui.kid) return
  ui.kid.pause()
}

function resumeKidVideo() {
  if (!ui.kid) return
  syncKidPlaybackRate()
  const playPromise = ui.kid.play()
  if (playPromise && playPromise.catch) {
    playPromise.catch((err) => console.warn('[kidVideo] 恢复失败', err))
  }
}

function stopKidVideo() {
  if (!ui.kid) return
  ui.kid.pause()
  try {
    ui.kid.currentTime = 0
  } catch (e) {
    // ignore
  }
}

function setPlayingChrome(playing) {
  if (playing) {
    ui.app.classList.add('is-play')
    hide(ui.title)
    hide(ui.startPanel)
    show(ui.rhythm)
    show(ui.btnSpeed)
    show(ui.kid)
    show(ui.gestureZone)
    show(ui.footer)
  } else {
    ui.app.classList.remove('is-play')
    show(ui.title)
    show(ui.startPanel)
    hide(ui.rhythm)
    hide(ui.btnSpeed)
    hide(ui.kid)
    hide(ui.gestureZone)
    hide(ui.footer)
    stopKidVideo()
  }
}

function applySpeed() {
  const rate = getStoredSpeedRate()
  AudioManager.getInstance().setPlaybackRate(rate)
  rippleDuration = getRippleDuration(rate)
  syncKidPlaybackRate()
}

function updateProgress(index) {
  progressIndex = index
  ui.beatDots.forEach((dot) => {
    const beat = Number(dot.dataset.beat)
    dot.classList.toggle('is-active', beat === index)
  })
}

function imgForSlot(slot) {
  if (!slot) return IMAGE_PATHS.palmLeft
  return slot.type === 'fist' ? slot.fistSrc : slot.palmSrc
}

function renderCircle(iconEl, slot, isActive, pulse) {
  if (!iconEl || !slot) return
  iconEl.classList.toggle('gesture-icon--palm', slot.type === 'palm')
  iconEl.classList.toggle('gesture-icon--fist', slot.type === 'fist')
  iconEl.classList.toggle('is-active', !!isActive)

  const ring = iconEl.querySelector('.gesture-icon__ring')
  if (ring) ring.classList.toggle('is-hidden', !isActive)

  const img = iconEl.querySelector('.gesture-icon__embed img')
  if (img) img.src = imgForSlot(slot)

  if (pulse) {
    const wrap = iconEl.querySelector('.gesture-icon__ripples')
    if (wrap) {
      wrap.innerHTML = ''
      const a = document.createElement('div')
      a.className = 'gesture-icon__ripple gesture-icon__ripple--a'
      a.style.setProperty('--ripple-ms', `${rippleDuration}s`)
      const b = document.createElement('div')
      b.className = 'gesture-icon__ripple gesture-icon__ripple--b'
      b.style.setProperty('--ripple-ms', `${rippleDuration}s`)
      wrap.appendChild(a)
      wrap.appendChild(b)
    }
  }
}

function onUpdate(data) {
  let nextProgress = -1
  if (data.activeIndex != null && data.activeIndex >= 0) {
    nextProgress = data.activeIndex
  } else if (data.beatInRound != null && data.beatInRound > 0) {
    nextProgress = (data.beatInRound - 1) % 4
  }

  activeIndex = data.activeIndex != null ? data.activeIndex : -1
  if (data.successCount != null) successCount = data.successCount
  metrics.applyScore(data)

  const slots = data.slots || []
  const left = slots[0]
  const right = slots[slots.length - 1]
  const shouldPulse = nextProgress >= 0 && nextProgress !== lastProgressIndex
  if (shouldPulse) {
    lastProgressIndex = nextProgress
    ripplePulse += 1
  }

  updateProgress(nextProgress)
  renderCircle(ui.leftIcon, left, activeIndex === 0, shouldPulse)
  renderCircle(ui.rightIcon, right, activeIndex === 3 || activeIndex === slots.length - 1, shouldPulse)
  syncKidToBgm()

  if (gameState !== 'paused') {
    gameState = 'playing'
    ui.btnPause.textContent = '暂停'
  }
}

function cleanup() {
  metrics.pauseClock()
  resetHandSample()
  let finalResult = null
  if (session) {
    finalResult = session.stop() || null
    session = null
  }
  return finalResult
}

function showReward(message) {
  gameState = 'complete'
  setPlayingChrome(false)
  hide(ui.startPanel)
  ui.rewardMessage.textContent = message
  show(ui.rewardModal)
}

async function onStart() {
  if (!participantPicker?.requireActive()) return
  cleanup()
  skipComplete = false
  const camOk = await ensureCameraForTrain()
  if (!camOk) return

  AudioManager.getInstance().unlock()
  applySpeed()
  metrics.reset(false)
  metrics.startClock()
  trialRecorder.begin()

  const phase = new Phase1Sync()
  session = new GameSession(phase)

  session.on('update', onUpdate)
  session.on('complete', (result) => {
    metrics.applyScore(result)
    metrics.pauseClock()
    resetHandSample()
    persistTrial(result, result?.reason || 'completed')
    if (skipComplete) {
      session = null
      return
    }
    session = null
    showReward(result.message)
  })

  lastProgressIndex = -1
  ripplePulse = -1
  successCount = 0
  activeIndex = -1
  progressIndex = -1
  gameState = 'playing'
  setPlayingChrome(true)
  ui.btnPause.textContent = '暂停'
  updateProgress(-1)
  session.start()
  playKidVideo()
}

function onPause() {
  if (!session || gameState !== 'playing') return
  pausedActiveIndex = activeIndex
  pausedProgressIndex = progressIndex
  session.pause()
  pauseKidVideo()
  pauseHandTracking()
  metrics.pauseClock()
  gameState = 'paused'
  activeIndex = -1
  ui.btnPause.textContent = '继续'
  ui.leftIcon.classList.remove('is-active')
  ui.rightIcon.classList.remove('is-active')
  ui.leftIcon.querySelector('.gesture-icon__ring')?.classList.add('is-hidden')
  ui.rightIcon.querySelector('.gesture-icon__ring')?.classList.add('is-hidden')
}

function onResume() {
  if (!session || gameState !== 'paused') return
  session.resume()
  resumeKidVideo()
  resumeHandTracking()
  metrics.startClock()
  gameState = 'playing'
  activeIndex = pausedActiveIndex
  progressIndex = pausedProgressIndex
  ui.btnPause.textContent = '暂停'
  updateProgress(progressIndex)
}

function onPauseToggle() {
  if (gameState === 'playing') onPause()
  else if (gameState === 'paused') onResume()
}

function onEnd() {
  skipComplete = true
  const message = formatPhase1CompleteMessage(successCount)
  const finalResult = cleanup()
  if (finalResult) metrics.applyScore(finalResult)
  persistTrial(finalResult, 'stopped')
  showReward(message)
}

ui.btnStart.addEventListener('click', onStart)
ui.btnPause.addEventListener('click', onPauseToggle)
ui.btnEnd.addEventListener('click', onEnd)
ui.btnRewardOk.addEventListener('click', () => {
  window.location.href = '../index.html'
})

window.addEventListener('pageshow', () => {
  applySpeed()
})

AudioManager.getInstance().unlock()
applySpeed()
metrics.reset(false)
setPlayingChrome(false)
