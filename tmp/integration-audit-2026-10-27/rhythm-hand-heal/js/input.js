/** Web 输入：仅摄像头持续样本（无压力垫、无点击模拟） */
import { Gesture } from './constants.js'

function emptySample() {
  return {
    left: { gesture: Gesture.NONE },
    right: { gesture: Gesture.NONE },
  }
}

export class InputService {
  constructor() {
    this._sample = emptySample()
    this._listeners = []
  }

  static getInstance() {
    if (!InputService._instance) {
      InputService._instance = new InputService()
    }
    return InputService._instance
  }

  getLatestSample() {
    return this._sample
  }

  setCameraSample(leftGesture, rightGesture) {
    this._sample = {
      left: { gesture: leftGesture || Gesture.NONE },
      right: { gesture: rightGesture || Gesture.NONE },
    }
    this._listeners.forEach((cb) => {
      try {
        cb(this._sample)
      } catch (e) {
        // ignore
      }
    })
  }

  onSample(callback) {
    this._listeners.push(callback)
    return () => {
      this._listeners = this._listeners.filter((cb) => cb !== callback)
    }
  }

  reset() {
    this._sample = emptySample()
  }
}
