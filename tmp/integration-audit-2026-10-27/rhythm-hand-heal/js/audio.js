/** Web 音频管理：BGM + 倍速 */
import { AUDIO_PATHS, getStoredSpeedRate, clampSpeedRate } from './constants.js'

const BGM_INTENT = {
  PLAYING: 'playing',
  PAUSED: 'paused',
  IDLE: 'idle',
}

export class AudioManager {
  constructor() {
    this.playbackRate = getStoredSpeedRate()
    this._bgm = null
    this._bgmIntent = BGM_INTENT.IDLE
    this._onBgmEnded = null
    this.unlocked = false
  }

  static getInstance() {
    if (!AudioManager._instance) {
      AudioManager._instance = new AudioManager()
    }
    return AudioManager._instance
  }

  unlock() {
    this.unlocked = true
  }

  onBgmEnded(callback) {
    this._onBgmEnded = callback
  }

  setPlaybackRate(rate) {
    this.playbackRate = clampSpeedRate(rate)
    if (this._bgm) {
      try {
        this._bgm.playbackRate = this.playbackRate
      } catch (e) {
        console.warn('[AudioManager] 设置倍速失败', e)
      }
    }
    return this.playbackRate
  }

  getPlaybackRate() {
    return this.playbackRate
  }

  playBGM(src = AUDIO_PATHS.bgmPhase1) {
    if (!this.unlocked) return
    this.stopBGM()
    this.playbackRate = getStoredSpeedRate()
    this._bgmIntent = BGM_INTENT.PLAYING
    this._bgm = new Audio(src)
    this._bgm.loop = false
    this._bgm.playbackRate = this.playbackRate
    this._bgm.addEventListener('ended', () => {
      this._bgmIntent = BGM_INTENT.IDLE
      if (this._onBgmEnded) this._onBgmEnded()
    })
    const playPromise = this._bgm.play()
    if (playPromise && playPromise.catch) {
      playPromise.catch((err) => console.warn('[AudioManager] 播放失败', err))
    }
  }

  pauseBGM() {
    if (this._bgmIntent !== BGM_INTENT.PLAYING || !this._bgm) return
    this._bgmIntent = BGM_INTENT.PAUSED
    this._bgm.pause()
  }

  resumeBGM() {
    if (this._bgmIntent !== BGM_INTENT.PAUSED || !this._bgm) return
    this._bgmIntent = BGM_INTENT.PLAYING
    this._bgm.playbackRate = this.playbackRate
    const playPromise = this._bgm.play()
    if (playPromise && playPromise.catch) {
      playPromise.catch((err) => console.warn('[AudioManager] 恢复失败', err))
    }
  }

  stopBGM() {
    this._bgmIntent = BGM_INTENT.IDLE
    if (this._bgm) {
      this._bgm.pause()
      this._bgm.src = ''
      this._bgm = null
    }
  }

  isBGMPlaying() {
    return this._bgmIntent === BGM_INTENT.PLAYING
  }

  isBGMActive() {
    return this._bgmIntent === BGM_INTENT.PLAYING || this._bgmIntent === BGM_INTENT.PAUSED
  }

  getBGMCurrentTime() {
    if (!this._bgm) return 0
    return this._bgm.currentTime || 0
  }

  playDing(_side) {
    // Web 端暂无独立 ding 音效；保留接口对齐小程序
  }
}
