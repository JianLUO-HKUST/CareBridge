/** 训练侧栏指标：时长、准确率、节拍偏差 */

function $(metric) {
  return document.querySelector(`[data-metric="${metric}"]`)
}

function formatDuration(ms) {
  const total = Math.max(0, Math.floor(ms / 1000))
  const m = Math.floor(total / 60)
  const s = total % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

function formatPct(value) {
  if (value == null || Number.isNaN(value)) return '—'
  return `${Math.round(value)}%`
}

function formatBias(ms) {
  if (ms == null || Number.isNaN(ms)) return '—'
  return `${Math.round(ms)} ms`
}

export class TrainMetrics {
  constructor() {
    this.showAsync = true
    this._playing = false
    this._elapsedMs = 0
    this._tickStartedAt = 0
    this._timer = null
    this._snapshot = {
      leftAccuracy: null,
      rightAccuracy: null,
      overallAccuracy: null,
      asyncAccuracy: null,
      avgTimingBiasMs: null,
    }
  }

  reset(showAsync = true) {
    this.stopClock(true)
    this.showAsync = showAsync
    this._elapsedMs = 0
    this._snapshot = {
      leftAccuracy: 0,
      rightAccuracy: 0,
      overallAccuracy: 0,
      asyncAccuracy: showAsync ? 0 : null,
      avgTimingBiasMs: null,
    }
    this.render()
  }

  startClock() {
    if (this._playing) return
    this._playing = true
    this._tickStartedAt = performance.now()
    this._timer = setInterval(() => this.render(), 250)
    this.render()
  }

  pauseClock() {
    if (!this._playing) return
    this._elapsedMs += performance.now() - this._tickStartedAt
    this._playing = false
    this._tickStartedAt = 0
    if (this._timer) {
      clearInterval(this._timer)
      this._timer = null
    }
    this.render()
  }

  stopClock(resetElapsed = false) {
    if (this._playing) {
      this._elapsedMs += performance.now() - this._tickStartedAt
      this._playing = false
    }
    this._tickStartedAt = 0
    if (this._timer) {
      clearInterval(this._timer)
      this._timer = null
    }
    if (resetElapsed) this._elapsedMs = 0
    this.render()
  }

  applyScore(data = {}) {
    if (data.leftAccuracy != null) this._snapshot.leftAccuracy = data.leftAccuracy
    if (data.rightAccuracy != null) this._snapshot.rightAccuracy = data.rightAccuracy
    if (data.overallAccuracy != null) this._snapshot.overallAccuracy = data.overallAccuracy
    if ('asyncAccuracy' in data) this._snapshot.asyncAccuracy = data.asyncAccuracy
    if ('avgTimingBiasMs' in data) this._snapshot.avgTimingBiasMs = data.avgTimingBiasMs
    this.render()
  }

  elapsedMs() {
    if (!this._playing) return this._elapsedMs
    return this._elapsedMs + (performance.now() - this._tickStartedAt)
  }

  render() {
    const durationEl = $('duration')
    const leftEl = $('leftAccuracy')
    const rightEl = $('rightAccuracy')
    const overallEl = $('overallAccuracy')
    const asyncEl = $('asyncAccuracy')
    const biasEl = $('timingBias')
    if (durationEl) durationEl.textContent = formatDuration(this.elapsedMs())
    if (leftEl) leftEl.textContent = formatPct(this._snapshot.leftAccuracy)
    if (rightEl) rightEl.textContent = formatPct(this._snapshot.rightAccuracy)
    if (overallEl) overallEl.textContent = formatPct(this._snapshot.overallAccuracy)
    if (asyncEl) {
      asyncEl.textContent = this.showAsync
        ? formatPct(this._snapshot.asyncAccuracy)
        : '—'
    }
    if (biasEl) biasEl.textContent = formatBias(this._snapshot.avgTimingBiasMs)
  }
}

export const metrics = new TrainMetrics()
