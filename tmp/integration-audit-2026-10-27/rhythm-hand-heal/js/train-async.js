/** 第二 / 第三关共用页面逻辑 */
import {
  Gesture,
  IMAGE_PATHS,
  getStoredSpeedRate,
  getRippleDuration,
} from './constants.js'
import { AudioManager } from './audio.js'
import { GameSession } from './phase1.js'
import { Phase2Async } from './phase2.js'
import { Phase3Random } from './phase3.js'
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

const KID_FADE_MS = 220

function basename(src) {
  return String(src || '').split('/').pop().split('?')[0]
}

export function kidSrcForCombo(leftType, rightType) {
  if (leftType === Gesture.PALM && rightType === Gesture.FIST) return IMAGE_PATHS.kidPalmFist
  if (leftType === Gesture.FIST && rightType === Gesture.FIST) return IMAGE_PATHS.kidFistFist
  if (leftType === Gesture.PALM && rightType === Gesture.PALM) return IMAGE_PATHS.kidPalmPalm
  if (leftType === Gesture.FIST && rightType === Gesture.PALM) return IMAGE_PATHS.kidFistPalm
  return IMAGE_PATHS.kid
}

/**
 * @param {{ mode: 'basic' | 'advanced', speedFrom: string }} options
 */
export function bootTrainAsync(options) {
  bootPhoneShell()

  const $ = (id) => document.getElementById(id)
  const ui = {
    app: $('app'),
    title: $('trainTitle'),
    rhythm: $('rhythmProgress'),
    startPanel: $('startPanel'),
    kidStack: $('kidStack'),
    kidBottom: $('kidBottom'),
    kidTop: $('kidTop'),
    gestureZone: $('gestureZone'),
    footer: $('trainFooter'),
    btnStart: $('btnStart'),
    btnPause: $('btnPause'),
    btnSpeed: $('btnSpeed'),
    btnEnd: $('btnEnd'),
    rewardModal: $('rewardModal'),
    rewardMessage: $('rewardMessage'),
    rewardEmoji: $('rewardEmoji'),
    btnRewardOk: $('btnRewardOk'),
    beatDots: Array.from(document.querySelectorAll('.beat-dot')),
    leftIcon: document.querySelector('[data-side="left"]'),
    rightIcon: document.querySelector('[data-side="right"]'),
  }

  const rewardEmoji = options.mode === 'advanced' ? '⭐' : '😊'
  const initialKid =
    options.mode === 'advanced'
      ? kidSrcForCombo(Gesture.PALM, Gesture.FIST)
      : kidSrcForCombo(Gesture.FIST, Gesture.PALM)

  let session = null
  let gameState = 'ready'
  let progressIndex = -1
  let activeIndex = -1
  let lastProgressIndex = -1
  let leftAccuracy = 0
  let rightAccuracy = 0
  let leftSuccessCount = 0
  let rightSuccessCount = 0
  let currentLeft = null
  let currentRight = null
  let skipComplete = false
  let pausedActiveIndex = -1
  let pausedProgressIndex = -1
  let rippleDuration = getRippleDuration(getStoredSpeedRate())

  let kidSwitching = false
  let kidPendingSrc = ''
  let pendingTopSrc = ''
  let kidFadeStarted = false
  let kidLoadToken = 0
  let kidFadeTimer = null
  let kidBottomSrc = initialKid
  const participantPicker = mountParticipantPicker(ui.startPanel)
  const trialRecorder = createTrialRecorder(
    options.mode === 'advanced' ? 'async-advanced' : 'async-basic',
  )

  function persistTrial(result, endReason) {
    trialRecorder.save(result, endReason, metrics.elapsedMs())
  }

  function show(el) {
    el?.classList.remove('is-hidden')
  }

  function hide(el) {
    el?.classList.add('is-hidden')
  }

  function clearKidFadeTimer() {
    if (kidFadeTimer) {
      clearTimeout(kidFadeTimer)
      kidFadeTimer = null
    }
  }

  function resetKidLayers(src) {
    clearKidFadeTimer()
    kidSwitching = false
    kidPendingSrc = ''
    pendingTopSrc = ''
    kidFadeStarted = false
    kidLoadToken += 1
    kidBottomSrc = src
    ui.kidBottom.src = src
    ui.kidTop.src = src
    ui.kidTop.style.opacity = '0'
  }

  function onKidTopReady(token, src) {
    if (!kidSwitching || kidFadeStarted) return
    if (token !== kidLoadToken) return
    if (src !== pendingTopSrc) return

    kidFadeStarted = true
    ui.kidTop.style.opacity = '1'
    clearKidFadeTimer()
    kidFadeTimer = setTimeout(() => {
      if (token !== kidLoadToken) return
      const shownSrc = pendingTopSrc
      kidBottomSrc = shownSrc
      ui.kidBottom.src = shownSrc
      ui.kidTop.style.opacity = '0'
      kidSwitching = false
      kidFadeStarted = false
      pendingTopSrc = ''
      const pending = kidPendingSrc
      kidPendingSrc = ''
      if (pending && basename(pending) !== basename(shownSrc)) {
        switchKidPose(pending)
      }
    }, KID_FADE_MS)
  }

  function switchKidPose(nextSrc) {
    if (!nextSrc) return
    if (basename(nextSrc) === basename(kidBottomSrc)) return
    if (kidSwitching) {
      kidPendingSrc = nextSrc
      return
    }

    kidSwitching = true
    kidPendingSrc = ''
    kidFadeStarted = false
    kidLoadToken += 1
    const token = kidLoadToken
    pendingTopSrc = nextSrc
    ui.kidTop.style.opacity = '0'
    ui.kidTop.onload = () => onKidTopReady(token, nextSrc)
    ui.kidTop.src = nextSrc
    if (ui.kidTop.complete) onKidTopReady(token, nextSrc)
  }

  function setPlayingChrome(playing) {
    if (playing) {
      ui.app.classList.add('is-play')
      hide(ui.title)
      hide(ui.startPanel)
      show(ui.rhythm)
      show(ui.btnSpeed)
      show(ui.kidStack)
      show(ui.gestureZone)
      show(ui.footer)
    } else {
      ui.app.classList.remove('is-play')
      show(ui.title)
      show(ui.startPanel)
      hide(ui.rhythm)
      hide(ui.btnSpeed)
      hide(ui.kidStack)
      hide(ui.gestureZone)
      hide(ui.footer)
    }
  }

  function applySpeed() {
    const rate = getStoredSpeedRate()
    AudioManager.getInstance().setPlaybackRate(rate)
    rippleDuration = getRippleDuration(rate)
  }

  function updateProgress(index) {
    progressIndex = index
    ui.beatDots.forEach((dot) => {
      const beat = Number(dot.dataset.beat)
      dot.classList.toggle('is-active', beat === index)
    })
  }

  function imgForSide(side, type) {
    if (side === 'left') {
      return type === 'fist' ? IMAGE_PATHS.fistLeft : IMAGE_PATHS.palmLeft
    }
    return type === 'fist' ? IMAGE_PATHS.fistRight : IMAGE_PATHS.palmRight
  }

  function renderCircle(iconEl, sideData, isActive, pulse) {
    if (!iconEl || !sideData) return
    const side = iconEl.dataset.side
    iconEl.classList.toggle('gesture-icon--palm', sideData.type === 'palm')
    iconEl.classList.toggle('gesture-icon--fist', sideData.type === 'fist')
    iconEl.classList.toggle('is-active', !!isActive)
    iconEl.classList.toggle('is-success', sideData.state === 'success')

    const ring = iconEl.querySelector('.gesture-icon__ring')
    if (ring) ring.classList.toggle('is-hidden', !isActive)

    const img = iconEl.querySelector('.gesture-icon__embed img')
    if (img) img.src = imgForSide(side, sideData.type)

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
    if (!data.left || !data.right) return
    currentLeft = data.left
    currentRight = data.right
    if (data.leftAccuracy != null) leftAccuracy = data.leftAccuracy
    if (data.rightAccuracy != null) rightAccuracy = data.rightAccuracy
    if (data.leftSuccessCount != null) leftSuccessCount = data.leftSuccessCount
    if (data.rightSuccessCount != null) rightSuccessCount = data.rightSuccessCount
    metrics.applyScore(data)

    renderCircle(ui.leftIcon, data.left, activeIndex === 0, false)
    renderCircle(ui.rightIcon, data.right, activeIndex === 3, false)
    switchKidPose(kidSrcForCombo(data.left.type, data.right.type))

    if (gameState !== 'paused') {
      gameState = 'playing'
      ui.btnPause.textContent = '暂停'
    }
  }

  function onBeat(data) {
    const beatInRound = data.beatInRound != null ? data.beatInRound : data.beatIndex % 4
    activeIndex = beatInRound
    const shouldPulse = beatInRound >= 0 && beatInRound !== lastProgressIndex
    if (shouldPulse) lastProgressIndex = beatInRound

    updateProgress(beatInRound)
    if (currentLeft) renderCircle(ui.leftIcon, currentLeft, activeIndex === 0, shouldPulse)
    if (currentRight) renderCircle(ui.rightIcon, currentRight, activeIndex === 3, shouldPulse)

    if (gameState !== 'paused') {
      gameState = 'playing'
      ui.btnPause.textContent = '暂停'
    }
  }

  function cleanup() {
    clearKidFadeTimer()
    kidSwitching = false
    kidPendingSrc = ''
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
    if (ui.rewardEmoji) ui.rewardEmoji.textContent = rewardEmoji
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
    metrics.reset(true)
    metrics.startClock()
    trialRecorder.begin()

    const phase = options.mode === 'advanced' ? new Phase3Random() : new Phase2Async()
    session = new GameSession(phase)
    session.on('update', onUpdate)
    session.on('beat', onBeat)
    session.on('complete', (result) => {
      // 无论正常结束还是点「结束」，侧栏都写入本关总准确率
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
    leftAccuracy = 0
    rightAccuracy = 0
    leftSuccessCount = 0
    rightSuccessCount = 0
    activeIndex = -1
    progressIndex = -1
    currentLeft = null
    currentRight = null
    resetKidLayers(initialKid)
    gameState = 'playing'
    setPlayingChrome(true)
    ui.btnPause.textContent = '暂停'
    updateProgress(-1)
    session.start()
  }

  function onPause() {
    if (!session || gameState !== 'playing') return
    pausedActiveIndex = activeIndex
    pausedProgressIndex = progressIndex
    session.pause()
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
    const hits = leftSuccessCount + rightSuccessCount
    const endMessage = `你已经跟着节奏完成了\n${hits}次动作，真棒！`
    const finalResult = cleanup()
    if (finalResult) metrics.applyScore(finalResult)
    persistTrial(finalResult, 'stopped')
    showReward(endMessage)
  }

  ui.btnStart.addEventListener('click', onStart)
  ui.btnPause.addEventListener('click', onPauseToggle)
  ui.btnEnd.addEventListener('click', onEnd)
  ui.btnRewardOk.addEventListener('click', () => {
    window.location.href = '../index.html'
  })

  window.addEventListener('pageshow', () => applySpeed())

  AudioManager.getInstance().unlock()
  applySpeed()
  metrics.reset(true)
  resetKidLayers(initialKid)
  setPlayingChrome(false)
}
