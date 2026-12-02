import { bootCareBridge } from './carebridge-bridge.js'
/** 左侧画布尽量放大，右侧栏占满剩余宽度贴齐右边缘 */

const SIDE_PANEL_HTML = `
<aside class="side-panel" aria-label="摄像头与训练数据">
  <section class="side-camera">
    <div class="side-camera__label">摄像头画面</div>
    <div class="side-camera__frame">
      <video id="sideCameraVideo" class="side-camera__video" playsinline muted></video>
      <canvas id="sideCameraOverlay" class="side-camera__overlay"></canvas>
      <div class="side-camera__placeholder">摄像头预览区<br />（未开启）</div>
    </div>
  </section>
  <section class="side-metrics">
    <div class="side-metrics__title">训练数据</div>
    <div class="side-metrics__list">
      <div class="side-metrics__row">
        <span class="side-metrics__name">实际训练总时长</span>
        <span class="side-metrics__value" data-metric="duration">00:00</span>
      </div>
      <div class="side-metrics__row">
        <span class="side-metrics__name">左手动作准确率</span>
        <span class="side-metrics__value" data-metric="leftAccuracy">—</span>
      </div>
      <div class="side-metrics__row">
        <span class="side-metrics__name">右手动作准确率</span>
        <span class="side-metrics__value" data-metric="rightAccuracy">—</span>
      </div>
      <div class="side-metrics__row">
        <span class="side-metrics__name">整体动作准确率</span>
        <span class="side-metrics__value" data-metric="overallAccuracy">—</span>
      </div>
      <div class="side-metrics__row">
        <span class="side-metrics__name">异步对抗任务准确率</span>
        <span class="side-metrics__value" data-metric="asyncAccuracy">—</span>
      </div>
      <div class="side-metrics__row">
        <span class="side-metrics__name">动作与节拍平均时间偏差</span>
        <span class="side-metrics__value" data-metric="timingBias">—</span>
      </div>
    </div>
  </section>
</aside>
`

function ensureSidePanel() {
  const stage = document.querySelector('.desktop-stage')
  if (!stage || stage.querySelector('.side-panel')) return
  stage.insertAdjacentHTML('beforeend', SIDE_PANEL_HTML)
}

function ensurePhoneSlot(shell) {
  if (shell.parentElement?.classList.contains('phone-shell-slot')) {
    return shell.parentElement
  }
  const slot = document.createElement('div')
  slot.className = 'phone-shell-slot'
  shell.parentNode.insertBefore(slot, shell)
  slot.appendChild(shell)
  return slot
}

export function fitPhoneShell() {
  const shell = document.querySelector('.phone-shell')
  if (!shell) return

  ensureSidePanel()
  const slot = ensurePhoneSlot(shell)

  const frame = 20
  const designW = 812 + frame
  const designH = 375 + frame

  const rootStyle = getComputedStyle(document.documentElement)
  const gap = parseFloat(rootStyle.getPropertyValue('--stage-gap')) || 16
  const padL = parseFloat(rootStyle.getPropertyValue('--stage-pad-left')) || 8
  const padR = parseFloat(rootStyle.getPropertyValue('--stage-pad-right')) || 0
  const padY = parseFloat(rootStyle.getPropertyValue('--stage-pad-y')) || 12
  const compact = window.innerWidth < 1100;
  const minSideW =
    parseFloat(rootStyle.getPropertyValue('--side-panel-min-w')) || 420

  const availH = Math.max(120, window.innerHeight - padY * 2 - (window.innerWidth < 1100 ? 60 : 0))
  // 左侧画布可用宽 = 总宽 - 侧栏最小宽 - 间距 - 边距；尽量用满高度放大
  const availW = Math.max(160, window.innerWidth - padL - padR - (compact ? 0 : minSideW + gap))

  const scale = Math.min(availW / designW, availH / designH)
  shell.style.transform = `scale(${scale})`
  slot.style.width = `${designW * scale}px`
  slot.style.height = `${designH * scale}px`
}

export function bootPhoneShell() {
  bootCareBridge();
  ensureSidePanel()
  fitPhoneShell()
  window.addEventListener('resize', fitPhoneShell)

  // 主界面与各关卡全程开启摄像头 + 手势识别（幂等）
  import('../camera/hands.js')
    .then(({ startHandTracking }) => startHandTracking())
    .catch((err) => console.warn('[camera] 启动失败', err))
}
