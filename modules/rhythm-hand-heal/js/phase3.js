/** 第三关高级异步（自 Phase3Random 迁移） */
import { Gesture, GESTURE_LABELS, GAME_CONFIG, AUDIO_PATHS } from './constants.js'
import { AudioManager } from './audio.js'
import { InputService } from './input.js'
import { buildAccuracyMessage } from './phase2.js'
import { createRoundStats, scoreFields } from './round-stats.js'

const POLL_INTERVAL_MS = 40

const COMBOS = [
  { left: Gesture.PALM, right: Gesture.PALM },
  { left: Gesture.FIST, right: Gesture.FIST },
  { left: Gesture.PALM, right: Gesture.FIST },
  { left: Gesture.FIST, right: Gesture.PALM },
]

function shuffleCombos(lastKey) {
  const bag = COMBOS.map((c) => ({ ...c }))
  for (let i = bag.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1))
    const tmp = bag[i]
    bag[i] = bag[j]
    bag[j] = tmp
  }
  if (lastKey && bag.length > 1) {
    const firstKey = `${bag[0].left}-${bag[0].right}`
    if (firstKey === lastKey) {
      const swapIdx = 1 + Math.floor(Math.random() * (bag.length - 1))
      const tmp = bag[0]
      bag[0] = bag[swapIdx]
      bag[swapIdx] = tmp
    }
  }
  return bag
}

export class Phase3Random {
  constructor() {
    this.config = GAME_CONFIG.phase3
    this.audio = AudioManager.getInstance()
    this.inputService = InputService.getInstance()
    this._running = false
    this._resolveRun = null
    this._ctx = null
    this._pollTimer = null
    this._sampleUnsub = null
    this._lastProcessedBeat = -1
    this._currentRoundIndex = -1
    this._currentTarget = null
    this._leftMatchedThisRound = false
    this._rightMatchedThisRound = false
    this._roundTargets = {}
    this._lastComboKey = ''
    this._comboBag = []
    this.completedRounds = 0
    this.leftSuccessCount = 0
    this.rightSuccessCount = 0
    this.leftTotalRounds = 0
    this.rightTotalRounds = 0
    this._accuracyFinalizedRound = -1
    this._roundStats = createRoundStats()
  }

  async run(ctx) {
    this._ctx = ctx
    this._running = true
    this._lastProcessedBeat = -1
    this._currentRoundIndex = -1
    this._currentTarget = null
    this._leftMatchedThisRound = false
    this._rightMatchedThisRound = false
    this._roundTargets = {}
    this._lastComboKey = ''
    this._comboBag = []
    this.completedRounds = 0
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
      this.audio.playBGM(AUDIO_PATHS.bgmDefault)
      this._emitIntroState()
      this._startSampleWatch()
      this._startPolling()
    })
  }

  _beatsPerRound() {
    return this.config.beatsPerRound || 4
  }

  _introBeats() {
    return this.config.introBeats != null ? this.config.introBeats : 4
  }

  _beatDurationSec() {
    return 60 / this.config.bpm
  }

  _rawBeatFromTime(timeSec) {
    return Math.floor(timeSec / this._beatDurationSec())
  }

  _pickRandomCombo() {
    if (!this._comboBag || this._comboBag.length === 0) {
      this._comboBag = shuffleCombos(this._lastComboKey)
    }
    const combo = this._comboBag.shift()
    this._lastComboKey = `${combo.left}-${combo.right}`
    return { ...combo }
  }

  _getTargetForRound(roundIndex) {
    if (!this._roundTargets[roundIndex]) {
      this._roundTargets[roundIndex] = this._pickRandomCombo()
    }
    return this._roundTargets[roundIndex]
  }

  _startSampleWatch() {
    this._stopSampleWatch()
    this._sampleUnsub = this.inputService.onSample(() => {
      if (!this._running || !this._ctx) return
      if (this._ctx.shouldStop() || this._ctx.isPaused()) return
      if (this._currentRoundIndex < 0 || !this._currentTarget) return
      this._checkMatch(this._ctx.onUpdate, this._ctx.onSuccess)
    })
  }

  _stopSampleWatch() {
    if (this._sampleUnsub) {
      this._sampleUnsub()
      this._sampleUnsub = null
    }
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
    const target = this._getTargetForRound(0)
    this._currentTarget = target
    this._ctx.onUpdate({
      left: this._buildSideState(target.left, 'left', 'idle'),
      right: this._buildSideState(target.right, 'right', 'idle'),
      currentRound: 0,
      completedRounds: 0,
      ...scoreFields(this),
    })
  }

  _finalizeRoundAccuracy() {
    if (this._currentRoundIndex < 0) return
    if (this._accuracyFinalizedRound === this._currentRoundIndex) return
    this._accuracyFinalizedRound = this._currentRoundIndex
    this.leftTotalRounds += 1
    this.rightTotalRounds += 1
    this.completedRounds += 1
    this._roundStats.onRoundEnd()
  }

  _onBeat(rawBeatIndex) {
    const { onUpdate, onBeat, onSuccess } = this._ctx
    const introBeats = this._introBeats()
    const beatsPerRound = this._beatsPerRound()

    if (rawBeatIndex < introBeats) {
      onBeat({
        beatIndex: rawBeatIndex,
        isDownbeat: rawBeatIndex % beatsPerRound === 0,
        beatInRound: rawBeatIndex % beatsPerRound,
      })
      return
    }

    const beatIndex = rawBeatIndex - introBeats
    const beatInRound = beatIndex % beatsPerRound
    const roundIndex = Math.floor(beatIndex / beatsPerRound)

    onBeat({
      beatIndex,
      isDownbeat: beatInRound === 0,
      beatInRound,
      roundIndex,
    })

    if (roundIndex !== this._currentRoundIndex) {
      if (this._currentRoundIndex >= 0) {
        this._finalizeRoundAccuracy()
      }
      this._currentRoundIndex = roundIndex
      this._leftMatchedThisRound = false
      this._rightMatchedThisRound = false
      this._currentTarget = this._getTargetForRound(roundIndex)
      this._roundStats.onRoundStart(this._currentTarget)
      onUpdate({
        left: this._buildSideState(this._currentTarget.left, 'left', 'active'),
        right: this._buildSideState(this._currentTarget.right, 'right', 'active'),
        currentRound: roundIndex + 1,
        completedRounds: this.completedRounds,
        ...scoreFields(this),
      })
    }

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
      onUpdate({
        left: this._buildSideState(
          target.left,
          'left',
          this._leftMatchedThisRound ? 'success' : 'active',
        ),
        right: this._buildSideState(
          target.right,
          'right',
          this._rightMatchedThisRound ? 'success' : 'active',
        ),
        completedRounds: this.completedRounds,
        ...scoreFields(this),
      })
    }
  }

  _buildSideState(gesture, side, state) {
    return {
      type: gesture,
      label: GESTURE_LABELS[gesture][side],
      handSide: side,
      state,
    }
  }

  _buildResult(reason) {
    this._finalizeRoundAccuracy()
    return {
      ...scoreFields(
        this,
        {
          completedRounds: this.completedRounds,
          totalRounds: Math.max(0, this._currentRoundIndex + 1),
          reason,
          message: buildAccuracyMessage(
            this.leftSuccessCount,
            this.rightSuccessCount,
          ),
          stickerType: 'star',
        },
        { finalized: true },
      ),
    }
  }

  _finishRun(reason) {
    if (!this._resolveRun) return
    this._stopPolling()
    this._stopSampleWatch()
    const result = this._buildResult(reason)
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
    this._stopSampleWatch()
    const result = this._buildResult('stopped')
    if (this._resolveRun) {
      const resolve = this._resolveRun
      this._resolveRun = null
      resolve(result)
    }
    return result
  }
}
