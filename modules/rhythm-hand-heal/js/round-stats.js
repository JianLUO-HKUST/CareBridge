export function formatAccuracy(hits, total) {
  if (!total || total <= 0) return 0
  const pct = Math.round((hits / total) * 100)
  if (!Number.isFinite(pct) || pct < 0) return 0
  return Math.min(100, pct)
}

export function createRoundStats() {
  return {
    asyncRounds: 0,
    asyncHits: 0,
    timingBiasSum: 0,
    timingBiasCount: 0,
    roundDownbeatAt: 0,
    currentIsAsync: false,
    leftHitThisRound: false,
    rightHitThisRound: false,

    onRoundStart(target) {
      this.roundDownbeatAt = performance.now()
      this.currentIsAsync = !!(target && target.left && target.right && target.left !== target.right)
      this.leftHitThisRound = false
      this.rightHitThisRound = false
    },

    onSideHit(side) {
      if (side === 'left') {
        if (this.leftHitThisRound) return
        this.leftHitThisRound = true
      } else if (side === 'right') {
        if (this.rightHitThisRound) return
        this.rightHitThisRound = true
      } else {
        return
      }
      this.timingBiasSum += Math.abs(performance.now() - this.roundDownbeatAt)
      this.timingBiasCount += 1
    },

    onRoundEnd() {
      if (!this.currentIsAsync) return
      this.asyncRounds += 1
      if (this.leftHitThisRound && this.rightHitThisRound) this.asyncHits += 1
    },

    snapshot() {
      return {
        asyncRounds: this.asyncRounds,
        asyncHits: this.asyncHits,
        asyncAccuracy: this.asyncRounds
          ? formatAccuracy(this.asyncHits, this.asyncRounds)
          : null,
        avgTimingBiasMs: this.timingBiasCount
          ? Math.round(this.timingBiasSum / this.timingBiasCount)
          : null,
      }
    },
  }
}

export function scoreFields(phase, extra = {}, options = {}) {
  const finalized = !!options.finalized
  const snap = phase._roundStats ? phase._roundStats.snapshot() : {}
  const leftHits = phase.leftSuccessCount || 0
  const rightHits = phase.rightSuccessCount || 0
  const leftTotal = phase.leftTotalRounds || 0
  const rightTotal = phase.rightTotalRounds || 0
  // 训练中：进行中的轮次计入分母，避免 >100%
  // 结算时：只用已完结轮次，得到本关总准确率
  const inOpenRound =
    !finalized &&
    phase._currentRoundIndex >= 0 &&
    phase._accuracyFinalizedRound !== phase._currentRoundIndex
  const leftDenom = leftTotal + (inOpenRound ? 1 : 0)
  const rightDenom = rightTotal + (inOpenRound ? 1 : 0)
  return {
    leftSuccessCount: leftHits,
    rightSuccessCount: rightHits,
    leftTotalRounds: leftTotal,
    rightTotalRounds: rightTotal,
    leftAccuracy: formatAccuracy(leftHits, leftDenom),
    rightAccuracy: formatAccuracy(rightHits, rightDenom),
    overallAccuracy: formatAccuracy(leftHits + rightHits, leftDenom + rightDenom),
    asyncAccuracy: snap.asyncAccuracy,
    avgTimingBiasMs: snap.avgTimingBiasMs,
    ...extra,
  }
}
