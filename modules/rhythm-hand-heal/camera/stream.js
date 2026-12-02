/**
 * 电脑摄像头流管理（getUserMedia）
 * 后续手势识别相关代码也放在 web/camera/ 下。
 */

let activeStream = null
let startPromise = null

const DEFAULT_CONSTRAINTS = {
  audio: false,
  video: {
    facingMode: 'user',
    width: { ideal: 1280 },
    height: { ideal: 720 },
  },
}

export function isCameraSupported() {
  return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)
}

export function getActiveStream() {
  return activeStream
}

export function isCameraActive() {
  return !!(activeStream && activeStream.active)
}

/**
 * 打开摄像头并返回 MediaStream
 * @param {MediaStreamConstraints} [constraints]
 */
export async function startCameraStream(constraints = DEFAULT_CONSTRAINTS) {
  if (activeStream && activeStream.active) {
    return activeStream
  }
  if (startPromise) return startPromise

  if (!isCameraSupported()) {
    throw new Error('当前浏览器不支持摄像头（需要 mediaDevices.getUserMedia）')
  }

  startPromise = navigator.mediaDevices
    .getUserMedia(constraints)
    .then((stream) => {
      activeStream = stream
      startPromise = null
      return stream
    })
    .catch((err) => {
      startPromise = null
      throw err
    })

  return startPromise
}

/** 关闭摄像头并释放设备 */
export function stopCameraStream() {
  if (startPromise) {
    // 启动中途关闭：等拿到流再停
    startPromise
      .then((stream) => {
        stream.getTracks().forEach((t) => t.stop())
      })
      .catch(() => {})
    startPromise = null
  }
  if (activeStream) {
    activeStream.getTracks().forEach((t) => t.stop())
    activeStream = null
  }
}

/**
 * 将流绑定到 video 元素
 * @param {HTMLVideoElement} videoEl
 * @param {MediaStream} stream
 */
export async function bindStreamToVideo(videoEl, stream) {
  if (!videoEl) throw new Error('缺少 video 元素')
  videoEl.srcObject = stream
  videoEl.muted = true
  videoEl.playsInline = true
  try {
    await videoEl.play()
  } catch (e) {
    // 部分浏览器需用户手势；预览 muted 一般可自动播放
    console.warn('[camera] video.play() 被拦截', e)
  }
}

export function unbindVideo(videoEl) {
  if (!videoEl) return
  videoEl.pause()
  videoEl.srcObject = null
}
