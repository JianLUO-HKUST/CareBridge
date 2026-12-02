/**
 * web/camera — 摄像头接入与后续识别入口
 */
import {
  isCameraSupported,
  isCameraActive,
  getActiveStream,
  startCameraStream,
  stopCameraStream,
  bindStreamToVideo,
  unbindVideo,
} from './stream.js'

export {
  isCameraSupported,
  isCameraActive,
  getActiveStream,
  startCameraStream,
  stopCameraStream,
  bindStreamToVideo,
  unbindVideo,
}

/**
 * 打开摄像头并显示到右侧预览区 (#sideCameraVideo)
 * @returns {Promise<{ ok: boolean, error?: string }>}
 */
export async function startSideCameraPreview() {
  const video = document.getElementById('sideCameraVideo')
  const frame = video?.closest('.side-camera__frame')
  const placeholder = frame?.querySelector('.side-camera__placeholder')

  const setPlaceholder = (text) => {
    if (placeholder) placeholder.innerHTML = text
    frame?.classList.remove('has-stream')
  }

  if (!video) {
    return { ok: false, error: '未找到预览 video' }
  }

  if (!isCameraSupported()) {
    setPlaceholder('摄像头预览区<br />（浏览器不支持）')
    return { ok: false, error: 'getUserMedia unsupported' }
  }

  try {
    const stream = await startCameraStream()
    await bindStreamToVideo(video, stream)
    frame?.classList.add('has-stream')
    return { ok: true }
  } catch (err) {
    const name = err && err.name ? err.name : 'Error'
    const msg = err && err.message ? err.message : String(err)
    console.warn('[camera] 开启失败', name, msg)

    if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
      setPlaceholder('摄像头预览区<br />（权限被拒绝）')
    } else if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
      setPlaceholder('摄像头预览区<br />（未检测到设备）')
    } else if (name === 'NotReadableError' || name === 'TrackStartError') {
      setPlaceholder('摄像头预览区<br />（设备被占用）')
    } else {
      setPlaceholder('摄像头预览区<br />（开启失败）')
    }
    return { ok: false, error: `${name}: ${msg}` }
  }
}

export function stopSideCameraPreview() {
  const video = document.getElementById('sideCameraVideo')
  const frame = video?.closest('.side-camera__frame')
  const placeholder = frame?.querySelector('.side-camera__placeholder')
  unbindVideo(video)
  frame?.classList.remove('has-stream')
  if (placeholder) placeholder.innerHTML = '摄像头预览区<br />（未开启）'
  stopCameraStream()
}
