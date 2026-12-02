import { Gesture } from '../js/constants.js'

const WRIST = 0
const INDEX_MCP = 5
const INDEX_PIP = 6
const INDEX_TIP = 8
const MIDDLE_MCP = 9
const MIDDLE_PIP = 10
const MIDDLE_TIP = 12
const RING_MCP = 13
const RING_PIP = 14
const RING_TIP = 16
const PINKY_MCP = 17
const PINKY_PIP = 18
const PINKY_TIP = 20

function dist(a, b) {
  const dx = a.x - b.x
  const dy = a.y - b.y
  const dz = (a.z || 0) - (b.z || 0)
  return Math.hypot(dx, dy, dz)
}

function isFingerExtended(lm, tip, pip) {
  return dist(lm[tip], lm[WRIST]) > dist(lm[pip], lm[WRIST]) * 1.12
}

/**
 * 用指尖相对手腕/PIP 距离判定拳或掌。
 * >=3 指伸展 → palm；<=1 指伸展 → fist；其余 → none
 */
export function classifyFistOrPalm(landmarks) {
  if (!landmarks || landmarks.length < 21) return Gesture.NONE

  const extended = [
    isFingerExtended(landmarks, INDEX_TIP, INDEX_PIP),
    isFingerExtended(landmarks, MIDDLE_TIP, MIDDLE_PIP),
    isFingerExtended(landmarks, RING_TIP, RING_PIP),
    isFingerExtended(landmarks, PINKY_TIP, PINKY_PIP),
  ].filter(Boolean).length

  const palmWidth = dist(landmarks[INDEX_MCP], landmarks[PINKY_MCP]) || 0.08
  const avgTip = (
    dist(landmarks[INDEX_TIP], landmarks[WRIST]) +
    dist(landmarks[MIDDLE_TIP], landmarks[WRIST]) +
    dist(landmarks[RING_TIP], landmarks[WRIST]) +
    dist(landmarks[PINKY_TIP], landmarks[WRIST])
  ) / 4

  if (extended >= 3 && avgTip > palmWidth * 1.35) return Gesture.PALM
  if (extended <= 1 || avgTip < palmWidth * 1.55) return Gesture.FIST
  return Gesture.NONE
}

/**
 * 前置摄像头原始画面：使用者右手出现在画面左侧。
 * 镜像语义：画面左侧 → 右手，画面右侧 → 左手。
 */
export function assignSideByMirror(centerX) {
  return centerX < 0.5 ? 'right' : 'left'
}

export function wristCenterX(landmarks) {
  const wrist = landmarks && landmarks[WRIST]
  return wrist ? Number(wrist.x) || 0 : 0.5
}

/**
 * 将 MediaPipe 双手结果映射为左右拳/掌。
 * landmarks 使用未镜像的视频坐标。
 */
export function handsToSample(landmarksList, scores = []) {
  const result = {
    left: { gesture: Gesture.NONE, score: 0 },
    right: { gesture: Gesture.NONE, score: 0 },
  }
  if (!landmarksList || !landmarksList.length) return result

  landmarksList.forEach((lm, i) => {
    const gesture = classifyFistOrPalm(lm)
    const score = Number(scores[i]) || 0
    const side = assignSideByMirror(wristCenterX(lm))
    if (score >= result[side].score) {
      result[side] = { gesture, score }
    }
  })

  return result
}

export const HAND_CONNECTIONS = [
  [0, 1], [1, 2], [2, 3], [3, 4],
  [0, 5], [5, 6], [6, 7], [7, 8],
  [0, 9], [9, 10], [10, 11], [11, 12],
  [0, 13], [13, 14], [14, 15], [15, 16],
  [0, 17], [17, 18], [18, 19], [19, 20],
  [5, 9], [9, 13], [13, 17],
]
