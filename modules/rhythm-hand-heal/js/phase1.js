/** 第一关同步训练逻辑（自 Phase1Sync 迁移） */
import { Gesture, GESTURE_LABELS, GAME_CONFIG, IMAGE_PATHS } from './constants.js'
import { AudioManager } from './audio.js'
import { InputService } from './input.js'
import { createRoundStats, scoreFields } from './round-stats.js'

const POLL_INTERVAL_MS = 40

function slotImagePaths(index, total) {
  if (index === 0) {
    return { palmSrc: IMAGE_PATHS.palmLeft, fistSrc: IMAGE_PATHS.fistLeft }
  }
  if (index === total - 1) {
    return { palmSrc: IMAGE_PATHS.palmRight, fistSrc: IMAGE_PATHS.fistRight }
  }
  return { palmSrc: '', fistSrc: '' }
}

function gesturesToSlots(gestures) {
  return gestures.map((gesture, index) => ({
    type: gesture,
    label: GESTURE_LABELS[gesture].both,
    handSide: 'both',
    state: 'idle',
    ...slotImagePaths(index, gestures.length),
  }))
}

/** 每四拍一轮；每轮双手同势，按此顺序循环：掌、掌、拳、掌 */
const ROUND_GESTURE_CYCLE = [
  Gesture.PALM,
  Gesture.PALM,
  Gesture.FIST,
  Gesture.PALM,
]

function gesturesForRound(roundIndex) {
  const gesture = ROUND_GESTURE_CYCLE[roundIndex % ROUND_GESTURE_CYCLE.length]
  return [gesture, gesture, gesture, gesture]
}

export function formatPhase1CompleteMessage(successCount) {
  return `你已经跟着节奏完成了\n${successCount}次动作，真棒！`
}

export class GameSession {
  constructor(phaseHandler) {
    this.phaseHandler = phaseHandler
    this.isPaused = false
    this.isRunning = false
    this._callbacks = {}
  }

  on(event, callback) {
    this._callbacks[event] = callback
  }

  _emit(event, data) {
    if (this._callbacks[event]) this._callbacks[event](data)
  }

  async start() {
    this.isRunning = true
    this.isPaused = false
    try {
      const result = await this.phaseHandler.run({
        onUpdate: (data) => this._emit('update', data),
        onBeat: (data) => this._emit('beat', data),
        onSuccess: (data) => this._emit('success', data),
        isPaused: () => this.isPaused,
        shouldStop: () => !this.isRunning,
      })
      this._emit('complete', result)
      return result
    } catch (err) {
      this._emit('error', err)
      throw err
    } finally {
      this.isRunning = false
    }
  }

  pause() {
    this.isPaused = true
    AudioManager.getInstance().pauseBGM()
    if (this.phaseHandler.pause) this.phaseHandler.pause()
    this._emit('pause', {})
  }

  resume() {
    this.isPaused = false
    AudioManager.getInstance().resumeBGM()
    if (this.phaseHandler.resume) this.phaseHandler.resume()
    this._emit('resume', {})
  }

  stop() {
    this.isRunning = false
    this.isPaused = false
    let result = null
    if (this.phaseHandler.destroy) {
      result = this.phaseHandler.destroy() || null
    }
    AudioManager.getInstance().stopBGM()
    this._emit('stop', result || {})
    return result
  }
}

export class Phase1Sync {
  constructor() {
    this.config = GAME_CONFIG.phase1
    this.audio = AudioManager.getInstance()
    this._running = false
    this._successCount = 0
    this._resolveRun = null
    this._ctx = null
    this._pollTimer = null
    this._lastProcessedBeat = -1
    this._currentRoundIndex = -1
    this._currentTarget = null
    this._leftMatchedThisRound = false
    this._rightMatchedThisRound = false
    this.leftSuccessCount = 0
    this.rightSuccessCount = 0
    this.leftTotalRounds = 0
    this.rightTotalRounds = 0
    this._accuracyFinalizedRound = -1
    this._roundStats = createRoundStats()
    this.inputService = InputService.getInstance()
  }

  _getSlotsForRound(roundIndex) {
    return gesturesToSlots(gesturesForRound(roundIndex))
  }

  async run(ctx) {
    this._ctx = ctx
    this._running = true
    this._successCount = 0
    this._lastProcessedBeat = -1
    this._currentRoundIndex = -1
    this._currentTarget = null
    this._leftMatchedThisRound = false
    this._rightMatchedThisRound = false
    this.leftSuccessCount = 0
    this.rightSuccessCount = 0
    this.leftTotalRounds = 0
    this.rightTotalRounds = 0
    this._accuracyFinalizedRound = -1
    this._roundStats = createRoundStats()
    this.inputService.reset()

    return new Promise((resolve) => {
      this._resolveRun = resolve
      this.audio.onBgmEnded(() => this._finishRun('music_ended'))
      this.audio.playBGM()
      this._emitIntroState()
      this._startPolling()
    })
  }

  _beatDurationSec() {
    return 60 / this.config.bpm
  }

  _rawBeatFromTime(timeSec) {
    return Math.floor(timeSec / this._beatDurationSec())
  }

  _startPolling() {
    this._stopPolling()
    this._pollTimer = setInterval(() => this._pollBeat(), POLL_INTERVAL_MS)
  }

  _stopPolling() {
    if (this._pollTimer) {
      clearInterval(this._pollTimer)
      this._pollTimer = null
    }
  }

  _pollBeat() {
    if (!this._running || this._ctx.shouldStop()) {
      this._finishRun('stopped')
      return
    }
    if (!this.audio.isBGMActive()) {
      this._finishRun('music_ended')
      return
    }
    if (this._ctx.isPaused() || !this.audio.isBGMPlaying()) return

    const rawBeat = this._rawBeatFromTime(this.audio.getBGMCurrentTime())
    if (rawBeat === this._lastProcessedBeat) {
      if (this._currentRoundIndex >= 0) {
        this._checkMatch(this._ctx.onUpdate, this._ctx.onSuccess)
      }
      return
    }
    this._lastProcessedBeat = rawBeat
    this._onBeat(rawBeat)
  }

  _emitIntroState() {
    this._ctx.onUpdate({
      slots: this._getSlotsForRound(0),
      activeIndex: -1,
      currentSmallRound: 0,
      beatInRound: 0,
      successCount: this._successCount,
      ...scoreFields(this),
    })
  }

  _finalizeRoundAccuracy() {
    if (this._currentRoundIndex < 0) return
    if (this._accuracyFinalizedRound === this._currentRoundIndex) return
    this._accuracyFinalizedRound = this._currentRoundIndex
    this.leftTotalRounds += 1
    this.rightTotalRounds += 1
    this._roundStats.onRoundEnd()
    this._successCount = this.leftSuccessCount + this.rightSuccessCount
  }

  _onBeat(rawBeatIndex) {
    const introBeats = this.config.introBeats || 0
    const { onUpdate, onBeat, onSuccess } = this._ctx

    if (rawBeatIndex < introBeats) {
      onUpdate({
        slots: this._getSlotsForRound(0),
        activeIndex: -1,
        currentSmallRound: 0,
        beatInRound: rawBeatIndex + 1,
        successCount: this._successCount,
        ...scoreFields(this),
      })
      return
    }

    const beatIndex = rawBeatIndex - introBeats
    const beatInRound = beatIndex % 4
    const roundIndex = Math.floor(beatIndex / 4)
    const slots = this._getSlotsForRound(roundIndex)
    const gesture = slots[0].type

    onBeat({
      beatIndex,
      isDownbeat: beatInRound === 0,
      activeIndex: beatInRound,
    })

    if (roundIndex !== this._currentRoundIndex) {
      if (this._currentRoundIndex >= 0) this._finalizeRoundAccuracy()
      this._currentRoundIndex = roundIndex
      this._leftMatchedThisRound = false
      this._rightMatchedThisRound = false
      this._currentTarget = { left: gesture, right: gesture }
      this._roundStats.onRoundStart(this._currentTarget)
    }

    onUpdate({
      slots,
      activeIndex: beatInRound,
      currentSmallRound: roundIndex + 1,
      beatInRound: beatInRound + 1,
      successCount: this._successCount,
      ...scoreFields(this),
    })

    this._checkMatch(onUpdate, onSuccess)
  }

  _checkMatch(onUpdate, onSuccess) {
    if (!this._currentTarget || this._currentRoundIndex < 0) return
    const sample = this.inputService.getLatestSample()
    const target = this._currentTarget
    let updated = false

    if (!this._leftMatchedThisRound && sample.left.gesture === target.left) {
      this._leftMatchedThisRound = true
      this.leftSuccessCount += 1
      this._roundStats.onSideHit('left')
      this.audio.playDing('left')
      onSuccess({ side: 'left', round: this._currentRoundIndex })
      updated = true
    }
    if (!this._rightMatchedThisRound && sample.right.gesture === target.right) {
      this._rightMatchedThisRound = true
      this.rightSuccessCount += 1
      this._roundStats.onSideHit('right')
      this.audio.playDing('right')
      onSuccess({ side: 'right', round: this._currentRoundIndex })
      updated = true
    }
    if (updated) {
      this._successCount = this.leftSuccessCount + this.rightSuccessCount
      onUpdate({
        slots: this._getSlotsForRound(this._currentRoundIndex),
        successCount: this._successCount,
        ...scoreFields(this),
      })
    }
  }

  _finishRun(reason) {
    if (!this._resolveRun) return
    this._stopPolling()
    this._finalizeRoundAccuracy()
    const result = {
      successCount: this._successCount,
      reason,
      message: formatPhase1CompleteMessage(this._successCount),
      ...scoreFields(this, {}, { finalized: true }),
    }
    const resolve = this._resolveRun
    this._resolveRun = null
    this._running = false
    resolve(result)
  }

  pause() {}

  resume() {
    const rawBeat = this._rawBeatFromTime(this.audio.getBGMCurrentTime())
    this._lastProcessedBeat = rawBeat - 1
    this._pollBeat()
  }

  destroy() {
    this._running = false
    this._stopPolling()
    this._finalizeRoundAccuracy()
    const result = {
      successCount: this._successCount,
      reason: 'stopped',
      message: formatPhase1CompleteMessage(this._successCount),
      ...scoreFields(this, {}, { finalized: true }),
    }
    if (this._resolveRun) {
      const resolve = this._resolveRun
      this._resolveRun = null
      resolve(result)
    }
    return result
  }
}
