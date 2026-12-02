/**
 * MediaPipe Hand Landmarker：持续识别双手拳/掌并写入 InputService
 * 应用内全程常开：主界面与各关卡共用同一路摄像头 + 识别循环
 */
import { InputService } from '../js/input.js'
import { HAND_CONNECTIONS, handsToSample } from './gesture.js'
import { startSideCameraPreview } from './index.js'

const WASM_URL = 'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm'
const MODEL_URL =
  'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task'

let landmarker = null
let loadPromise = null
let startPromise = null
let rafId = 0
let detecting = false
let paused = false
let lastVideoTime = -1

async function ensureLandmarker() {
  if (landmarker) return landmarker
  if (loadPromise) return loadPromise

  loadPromise = (async () => {
    const visionMod = await import(
      'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/+esm'
    )
    const { FilesetResolver, HandLandmarker } = visionMod
    const vision = await FilesetResolver.forVisionTasks(WASM_URL)
    const options = {
      baseOptions: {
        modelAssetPath: MODEL_URL,
        delegate: 'GPU',
      },
      runningMode: 'VIDEO',
      numHands: 2,
      minHandDetectionConfidence: 0.5,
      minHandPresenceConfidence: 0.5,
      minTrackingConfidence: 0.5,
    }
    try {
      landmarker = await HandLandmarker.createFromOptions(vision, options)
    } catch (e) {
      options.baseOptions.delegate = 'CPU'
      landmarker = await HandLandmarker.createFromOptions(vision, options)
    }
    return landmarker
  })().catch((err) => {
    loadPromise = null
    throw err
  })

  return loadPromise
}

function getOverlayCanvas(video) {
  const frame = video?.closest('.side-camera__frame')
  if (!frame) return null
  let canvas = frame.querySelector('#sideCameraOverlay')
  if (!canvas) {
    canvas = document.createElement('canvas')
    canvas.id = 'sideCameraOverlay'
    canvas.className = 'side-camera__overlay'
    frame.appendChild(canvas)
  }
  return canvas
}

function drawHands(canvas, video, landmarksList) {
  if (!canvas) return
  const rect = canvas.getBoundingClientRect()
  const w = Math.max(1, Math.round(rect.width))
  const h = Math.max(1, Math.round(rect.height))
  if (canvas.width !== w) canvas.width = w
  if (canvas.height !== h) canvas.height = h

  const ctx = canvas.getContext('2d')
  ctx.clearRect(0, 0, w, h)
  if (!landmarksList || !landmarksList.length) return

  ctx.lineWidth = Math.max(2, w / 240)
  ctx.strokeStyle = 'rgba(255, 176, 116, 0.95)'
  ctx.fillStyle = 'rgba(255, 255, 255, 0.9)'

  landmarksList.forEach((lm) => {
    HAND_CONNECTIONS.forEach(([a, b]) => {
      const pa = lm[a]
      const pb = lm[b]
      if (!pa || !pb) return
      ctx.beginPath()
      ctx.moveTo((1 - pa.x) * w, pa.y * h)
      ctx.lineTo((1 - pb.x) * w, pb.y * h)
      ctx.stroke()
    })
    lm.forEach((p) => {
      ctx.beginPath()
      ctx.arc((1 - p.x) * w, p.y * h, 3, 0, Math.PI * 2)
      ctx.fill()
    })
  })
}

function tick() {
  if (!detecting) return
  rafId = requestAnimationFrame(tick)

  if (paused || !landmarker) return
  const video = document.getElementById('sideCameraVideo')
  if (!video || video.readyState < 2) return
  if (video.currentTime === lastVideoTime) return
  lastVideoTime = video.currentTime

  let result
  try {
    result = landmarker.detectForVideo(video, performance.now())
  } catch (e) {
    return
  }

  const landmarks = result?.landmarks || []
  const scores = (result?.handedness || []).map((h) => {
    const cat = Array.isArray(h) ? h[0] : h
    return cat && cat.score != null ? cat.score : 0
  })
  const mapped = handsToSample(landmarks, scores)
  InputService.getInstance().setCameraSample(mapped.left.gesture, mapped.right.gesture)

  drawHands(getOverlayCanvas(video), video, landmarks)
}

export function isHandTrackingActive() {
  return detecting && !paused
}

/** 应用内启动摄像头+识别（幂等，已开启则直接成功） */
export async function startHandTracking() {
  if (detecting && landmarker) {
    paused = false
    const video = document.getElementById('sideCameraVideo')
    if (video && !video.srcObject) {
      await startSideCameraPreview()
    }
    return { ok: true }
  }
  if (startPromise) return startPromise

  startPromise = (async () => {
    const preview = await startSideCameraPreview()
    if (!preview.ok) return preview

    try {
      await ensureLandmarker()
    } catch (err) {
      console.warn('[camera] MediaPipe 加载失败', err)
      return { ok: false, error: err && err.message ? err.message : String(err) }
    }

    detecting = true
    paused = false
    lastVideoTime = -1
    cancelAnimationFrame(rafId)
    rafId = requestAnimationFrame(tick)
    return { ok: true }
  })().finally(() => {
    startPromise = null
  })

  return startPromise
}

/** 训练开始前确认摄像头可用；已常开则不再重新申请 */
export async function ensureCameraForTrain() {
  const res = await startHandTracking()
  if (!res.ok) {
    window.alert(
      '需要允许摄像头才能开始训练（仅摄像头输入，无压力垫）。\n请在 localhost 或 HTTPS 下授权后重试。',
    )
    return false
  }
  paused = false
  return true
}

export function pauseHandTracking() {
  paused = true
}

export function resumeHandTracking() {
  if (detecting) paused = false
}

/**
 * 仅清空当前手势样本，不关闭摄像头与识别循环（应用内常开）
 */
export function resetHandSample() {
  InputService.getInstance().reset()
}

/** 真正关闭摄像头（仅离开应用时使用；关卡切换不要调用） */
export function stopHandTracking() {
  detecting = false
  paused = false
  cancelAnimationFrame(rafId)
  rafId = 0
  const video = document.getElementById('sideCameraVideo')
  const canvas = getOverlayCanvas(video)
  if (canvas) {
    const ctx = canvas.getContext('2d')
    ctx.clearRect(0, 0, canvas.width, canvas.height)
  }
  InputService.getInstance().reset()
}
