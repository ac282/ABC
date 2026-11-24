<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRobot } from '../stores/robot'
import SortingPanel from './SortingPanel.vue'
import {
  Camera,
  CircleAlert,
  ImageDown,
  Link2,
  RefreshCw,
  Settings2,
  Usb,
  Video,
  X,
} from 'lucide-vue-next'

const { ui } = useRobot()
const inStage = computed(() => ui.dockTab === 'camera')

const STORAGE_KEY = 'axis6.camera.v1'
const mode = ref('stream')
const streamUrl = ref('')
const activeUrl = ref('')
const videoEl = ref(null)
const usbDevices = ref([])
const selectedDeviceId = ref('')
const usbStream = ref(null)
const loading = ref(false)
const error = ref('')
const streamReady = ref(false)
const showSettings = ref(true)
const saved = ref(false)
const cameraPaused = ref(false)
const visionBox = ref(null)
let snapshotTimer = null
let visionTimer = null

const active = computed(() => Boolean(usbStream.value || activeUrl.value))
const sourceLabel = computed(() => {
  if (usbStream.value) {
    const device = usbDevices.value.find((item) => item.deviceId === selectedDeviceId.value)
    return 'USB · ' + (device?.label || '本机摄像头')
  }
  if (activeUrl.value) return 'MJPEG · 网络流'
  return '未接入'
})

function loadSaved() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return
    const savedState = JSON.parse(raw)
    if (savedState.mode === 'usb' || savedState.mode === 'stream') mode.value = savedState.mode
    if (typeof savedState.streamUrl === 'string') streamUrl.value = savedState.streamUrl
    if (typeof savedState.deviceId === 'string') selectedDeviceId.value = savedState.deviceId
    saved.value = mode.value === 'stream' && Boolean(streamUrl.value)
    showSettings.value = !saved.value
  } catch {
    /* ignore malformed local settings */
  }
}

function persist() {
  try {
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({
        mode: mode.value,
        streamUrl: streamUrl.value.trim(),
        deviceId: selectedDeviceId.value,
      }),
    )
    saved.value = true
  } catch {
    /* storage may be unavailable */
  }
}

async function listUsbDevices() {
  if (!navigator.mediaDevices?.enumerateDevices) return
  try {
    const devices = await navigator.mediaDevices.enumerateDevices()
    usbDevices.value = devices.filter((device) => device.kind === 'videoinput')
    if (!selectedDeviceId.value && usbDevices.value[0]) selectedDeviceId.value = usbDevices.value[0].deviceId
  } catch (err) {
    error.value = '无法枚举摄像头：' + (err?.message || err)
  }
}

function stopUsb() {
  if (usbStream.value) {
    for (const track of usbStream.value.getTracks()) track.stop()
    usbStream.value = null
  }
  if (videoEl.value) videoEl.value.srcObject = null
}

function stopSnapshotPolling() {
  if (snapshotTimer) {
    window.clearInterval(snapshotTimer)
    snapshotTimer = null
  }
}

function stopAll() {
  stopSnapshotPolling()
  stopUsb()
  activeUrl.value = ''
  streamReady.value = false
  error.value = ''
}

async function toggleCamera() {
  if (active.value && !cameraPaused.value) {
    cameraPaused.value = true
    stopAll()
    return
  }
  cameraPaused.value = false
  if (mode.value === 'usb') {
    await startUsb()
  } else {
    connectStream()
  }
}

async function startUsb() {
  if (!navigator.mediaDevices?.getUserMedia) {
    error.value = '当前浏览器不支持摄像头采集；请使用现代浏览器并允许摄像头权限。'
    return
  }
  stopSnapshotPolling()
  stopUsb()
  loading.value = true
  error.value = ''
  activeUrl.value = ''
  streamReady.value = false
  try {
    const constraints = selectedDeviceId.value
      ? { video: { deviceId: { exact: selectedDeviceId.value } }, audio: false }
      : { video: true, audio: false }
    const media = await navigator.mediaDevices.getUserMedia(constraints)
    usbStream.value = media
    mode.value = 'usb'
    persist()
    showSettings.value = false
    await nextTick()
    if (videoEl.value) {
      videoEl.value.srcObject = media
      await videoEl.value.play().catch(() => {})
    }
    await listUsbDevices()
  } catch (err) {
    error.value = '摄像头打开失败：' + (err?.message || err)
  } finally {
    loading.value = false
  }
}

function connectStream() {
  const url = streamUrl.value.trim()
  if (!/^https?:\/\//i.test(url)) {
    error.value = '请输入 http:// 或 https:// 开头的 MJPEG 地址。'
    return
  }
  stopSnapshotPolling()
  stopUsb()
  error.value = ''
  streamReady.value = false
  activeUrl.value = url
  mode.value = 'stream'
  persist()
  showSettings.value = false
  if (/\/snapshot(?:\?|$)/i.test(url)) {
    const separator = url.includes('?') ? '&' : '?'
    snapshotTimer = window.setInterval(() => {
      if (!activeUrl.value) return
      activeUrl.value = url + separator + 't=' + Date.now()
    }, 150)
  }
}

function useOpenMV() {
  mode.value = 'stream'
  streamUrl.value = 'http://127.0.0.1:8101/snapshot'
  connectStream()
}

const isOpenMV = computed(() => /8101\/snapshot/i.test(streamUrl.value))

function retryStream() {
  if (!activeUrl.value) return
  const url = activeUrl.value
  activeUrl.value = ''
  streamReady.value = false
  nextTick(() => {
    activeUrl.value = url
  })
}

function onStreamLoad() {
  streamReady.value = true
  error.value = ''
}

function onStreamError() {
  streamReady.value = false
  error.value = '视频流加载失败。请检查地址、端口和 MJPEG 服务是否在运行。'
}

function openSettings() {
  showSettings.value = true
  listUsbDevices()
}

function snapshot() {
  try {
    let source = null
    if (usbStream.value && videoEl.value?.videoWidth) source = videoEl.value
    const img = document.querySelector('.camera-feed-image')
    if (!source && img?.naturalWidth) source = img
    if (!source) {
      error.value = '当前没有可截图的视频帧。'
      return
    }
    const canvas = document.createElement('canvas')
    canvas.width = source.videoWidth || source.naturalWidth
    canvas.height = source.videoHeight || source.naturalHeight
    const context = canvas.getContext('2d')
    context.drawImage(source, 0, 0, canvas.width, canvas.height)
    const link = document.createElement('a')
    link.download = 'axis6-camera-' + Date.now() + '.png'
    link.href = canvas.toDataURL('image/png')
    link.click()
  } catch (err) {
    error.value = '截图失败（跨域流可能禁止读取画面）：' + (err?.message || err)
  }
}

async function refreshVisionBox() {
  if (!/8101\/snapshot/i.test(activeUrl.value)) {
    visionBox.value = null
    return
  }
  try {
    const response = await fetch('/api/auto/status')
    if (!response.ok) return
    const payload = await response.json()
    const last = payload?.last
    if (last?.found && Array.isArray(last.bbox) && last.bbox.length === 4) {
      visionBox.value = { ...last, target: payload.target }
    } else {
      visionBox.value = null
    }
  } catch {
    visionBox.value = null
  }
}

onMounted(async () => {
  loadSaved()
  await listUsbDevices()
  if (mode.value === 'stream' && streamUrl.value.trim() && !showSettings.value) {
    connectStream()
  }
  refreshVisionBox()
  visionTimer = window.setInterval(refreshVisionBox, 700)
})

onBeforeUnmount(() => {
  if (visionTimer) window.clearInterval(visionTimer)
  stopAll()
})
</script>

<template>
  <div class="camera-dock">
    <div v-if="showSettings || !active" class="camera-setup">
      <div class="camera-setup-head">
        <div>
          <span class="micro">VISION / CAMERA</span>
          <strong>接入摄像头</strong>
        </div>
        <span class="camera-source-pill">{{ sourceLabel }}</span>
      </div>

      <div class="camera-source-tabs" role="tablist" aria-label="摄像头来源">
        <button type="button" :class="{ active: mode === 'usb' }" @click="mode = 'usb'; error = ''">
          <Usb :size="12" :stroke-width="1.8" />
          USB 摄像头
        </button>
        <button type="button" :class="{ active: mode === 'stream' }" @click="mode = 'stream'; error = ''">
          <Link2 :size="12" :stroke-width="1.8" />
          MJPEG 网络流
        </button>
      </div>

      <div v-if="mode === 'usb'" class="camera-form-row">
        <select v-model="selectedDeviceId" class="camera-select" aria-label="选择 USB 摄像头">
          <option value="">默认摄像头</option>
          <option v-for="device in usbDevices" :key="device.deviceId" :value="device.deviceId">
            {{ device.label || 'USB 视频设备' }}
          </option>
        </select>
        <button class="btn sm primary" type="button" :disabled="loading" @click="startUsb">
          <Video :size="12" :stroke-width="1.8" />
          {{ loading ? '打开中…' : '启用' }}
        </button>
      </div>

      <div v-else class="camera-form-row">
        <input
          v-model="streamUrl"
          class="camera-url"
          type="url"
          spellcheck="false"
          placeholder="http://192.168.1.50:8080/?action=stream"
          aria-label="MJPEG 视频流地址"
          @keydown.enter="connectStream"
        />
        <button class="btn sm primary" type="button" @click="connectStream">
          <Link2 :size="12" :stroke-width="1.8" />
          连接
        </button>
      </div>

      <div class="camera-preset-row">
        <button class="btn sm" type="button" @click="useOpenMV">
          <Camera :size="12" :stroke-width="1.8" />
          使用 OpenMV 第一路
        </button>
        <span class="mono">http://127.0.0.1:8101/snapshot</span>
      </div>

      <div class="camera-help">
        <Camera :size="12" :stroke-width="1.6" />
        <span v-if="mode === 'stream'">
          浏览器可播放 MJPEG（multipart/x-mixed-replace）。树莓派可用 ustreamer（:8080/stream）或 mjpg-streamer（:8080/?action=stream）；RTSP 需先转码。
        </span>
        <span v-else>
          将 USB 摄像头插到本机，允许浏览器权限后选择设备。机载 CSI 摄像头需先由树莓派输出网络视频流。
        </span>
      </div>

      <p v-if="error" class="camera-error">
        <CircleAlert :size="12" :stroke-width="1.8" />
        {{ error }}
      </p>
    </div>

    <Teleport v-else to="#stage-camera-slot" :disabled="!inStage">
      <div class="camera-live">
      <video
        ref="videoEl"
        v-show="usbStream"
        class="camera-feed-video"
        autoplay
        playsinline
        muted
      ></video>
      <img
        v-if="activeUrl"
        :key="activeUrl"
        class="camera-feed-image"
        :src="activeUrl"
        alt="机械臂摄像头实时画面"
        @load="onStreamLoad"
        @error="onStreamError"
      />

      <svg
        v-if="visionBox"
        class="vision-overlay"
        viewBox="0 0 640 480"
        preserveAspectRatio="xMidYMid meet"
        aria-hidden="true"
      >
        <polygon
          v-if="visionBox.polygon"
          :points="visionBox.polygon.map((p) => p.join(',')).join(' ')"
          fill="rgba(255, 66, 48, 0.08)"
          stroke="#ff4230"
          stroke-width="3"
        />
        <rect
          v-else
          :x="visionBox.bbox[0]"
          :y="visionBox.bbox[1]"
          :width="visionBox.bbox[2] - visionBox.bbox[0]"
          :height="visionBox.bbox[3] - visionBox.bbox[1]"
          fill="rgba(255, 66, 48, 0.08)"
          stroke="#ff4230"
          stroke-width="3"
        />
        <line
          :x1="visionBox.center[0] * 640 - 10"
          :y1="visionBox.center[1] * 480"
          :x2="visionBox.center[0] * 640 + 10"
          :y2="visionBox.center[1] * 480"
          stroke="#ffd36b"
          stroke-width="2"
        />
        <line
          :x1="visionBox.center[0] * 640"
          :y1="visionBox.center[1] * 480 - 10"
          :x2="visionBox.center[0] * 640"
          :y2="visionBox.center[1] * 480 + 10"
          stroke="#ffd36b"
          stroke-width="2"
        />
        <text
          :x="visionBox.bbox[0] + 6"
          :y="Math.max(16, visionBox.bbox[1] - 6)"
          fill="#ffd36b"
          font-size="13"
          font-family="monospace"
        >
          {{ visionBox.color }} · area {{ visionBox.area }}
        </text>
      </svg>

      <SortingPanel v-if="inStage" />

      <div class="camera-live-bar">
        <span class="camera-live-dot"></span>
        <span class="camera-live-label">{{ sourceLabel }}</span>
        <span class="camera-live-state mono">{{ streamReady || usbStream ? 'LIVE' : 'WAIT' }}</span>
        <button class="camera-icon-btn" type="button" title="刷新视频流" aria-label="刷新视频流" @click="retryStream">
          <RefreshCw :size="12" :stroke-width="1.8" />
        </button>
        <button class="camera-icon-btn" type="button" title="截取当前画面" aria-label="截取当前画面" @click="snapshot">
          <ImageDown :size="12" :stroke-width="1.8" />
        </button>
        <button class="camera-icon-btn" type="button" title="摄像头设置" aria-label="摄像头设置" @click="openSettings">
          <Settings2 :size="12" :stroke-width="1.8" />
        </button>
        <button class="camera-icon-btn" type="button" title="断开摄像头" aria-label="断开摄像头" @click="stopAll">
          <X :size="12" :stroke-width="1.8" />
        </button>
      </div>

      <div v-if="error" class="camera-live-error">
        <CircleAlert :size="12" :stroke-width="1.8" />
        {{ error }}
      </div>
      </div>
    </Teleport>

    <div v-if="inStage && !showSettings" class="camera-stage-dock">
      <div class="camera-stage-copy">
        <span class="micro">CAMERA IN MAIN VIEW</span>
        <strong>{{ sourceLabel }}</strong>
      </div>
      <span class="camera-live-state mono">{{ streamReady || usbStream ? 'LIVE' : 'WAIT' }}</span>
      <div class="camera-stage-actions">
        <button class="btn sm camera-toggle" type="button" @click="toggleCamera">
          {{ active && !cameraPaused ? '关闭摄像头' : '打开摄像头' }}
        </button>
        <button v-if="!isOpenMV" class="btn sm" type="button" @click="useOpenMV">
          <Camera :size="12" :stroke-width="1.8" />切到 OpenMV
        </button>
        <button class="btn sm" type="button" @click="retryStream">
          <RefreshCw :size="12" :stroke-width="1.8" />刷新
        </button>
        <button class="btn sm" type="button" @click="snapshot">
          <ImageDown :size="12" :stroke-width="1.8" />截图
        </button>
        <button class="btn sm" type="button" @click="openSettings">
          <Settings2 :size="12" :stroke-width="1.8" />设置
        </button>
        <button class="btn sm" type="button" @click="stopAll">
          <X :size="12" :stroke-width="1.8" />断开
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.camera-dock {
  height: 100%;
  min-height: 0;
  overflow: hidden;
  position: relative;
  background: var(--paper);
}

.camera-stage-dock {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 42px;
  padding: 8px 12px;
  border-top: 1px solid var(--line);
  background: var(--panel);
}

.camera-stage-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.camera-stage-copy .micro {
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 7px;
  letter-spacing: 0.04em;
}

.camera-stage-copy strong {
  overflow: hidden;
  color: var(--ink-soft);
  font-size: 9px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.camera-stage-actions {
  display: flex;
  gap: 5px;
  margin-left: auto;
}

.camera-stage-actions .btn {
  gap: 4px;
  padding: 0 7px;
  font-size: 9px;
}

.camera-setup {
  height: 100%;
  padding: 10px 14px 8px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  overflow: auto;
}

.camera-setup-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.camera-setup-head .micro {
  display: block;
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 7.5px;
  letter-spacing: 0.06em;
}

.camera-setup-head strong {
  display: block;
  margin-top: 2px;
  font-size: 12px;
}

.camera-source-pill {
  border: 1px solid var(--line);
  background: var(--panel-raised);
  color: var(--muted);
  font-size: 8.5px;
  padding: 3px 7px;
  white-space: nowrap;
}

.camera-source-tabs {
  display: flex;
  gap: 0;
  border-bottom: 1px solid var(--line);
}

.camera-source-tabs button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border: 0;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: var(--muted);
  font-size: 9.5px;
  padding: 6px 10px 5px;
}

.camera-source-tabs button.active {
  color: var(--ink);
  border-bottom-color: var(--orange);
}

.camera-form-row {
  display: flex;
  align-items: center;
  gap: 7px;
}

.camera-select,
.camera-url {
  flex: 1;
  min-width: 0;
  height: 28px;
  border: 1px solid var(--line-strong);
  background: var(--white);
  color: var(--ink);
  font-size: 10px;
  padding: 0 8px;
}

.camera-url {
  font-family: var(--font-mono);
  font-size: 9px;
}

.camera-form-row .btn {
  height: 28px;
  white-space: nowrap;
}

.camera-preset-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 3px 0 9px;
}

.camera-preset-row .btn {
  gap: 4px;
  font-size: 9px;
}

.camera-preset-row .mono {
  overflow: hidden;
  color: var(--muted-soft);
  font-size: 8px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.camera-help {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  color: var(--muted);
  font-size: 8.5px;
  line-height: 1.5;
}

.camera-help svg {
  flex: 0 0 auto;
  margin-top: 1px;
  color: var(--muted-soft);
}

.camera-error {
  display: flex;
  align-items: flex-start;
  gap: 5px;
  margin: 0;
  padding: 5px 7px;
  border: 1px solid #dfc2bb;
  background: var(--red-soft);
  color: var(--red);
  font-size: 8.5px;
  line-height: 1.4;
}

.camera-live {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 0;
  background: #171a15;
  overflow: hidden;
}

.vision-overlay {
  position: absolute;
  inset: 0;
  z-index: 5;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.camera-feed-video,
.camera-feed-image {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: #0f110d;
}

.camera-feed-image {
  min-height: 120px;
}

.camera-live-bar {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 6px 9px;
  background: linear-gradient(to bottom, rgba(15, 17, 13, 0.85), rgba(15, 17, 13, 0.05));
  color: #e7e1d4;
}

.camera-live-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: #ef6a3d;
  box-shadow: 0 0 0 3px rgba(239, 106, 61, 0.16);
}

.camera-live-label {
  font-size: 9px;
  font-weight: 600;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.camera-live-state {
  font-size: 7.5px;
  color: #a8ae9d;
}

.camera-live-bar .camera-icon-btn:first-of-type {
  margin-left: auto;
}

.camera-icon-btn {
  width: 22px;
  height: 22px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid rgba(231, 225, 212, 0.18);
  background: rgba(15, 17, 13, 0.45);
  color: #d9d3c6;
  padding: 0;
}

.camera-icon-btn:hover {
  background: rgba(239, 106, 61, 0.18);
  border-color: rgba(239, 106, 61, 0.5);
}

.camera-live-error {
  position: absolute;
  left: 9px;
  right: 9px;
  bottom: 9px;
  display: flex;
  align-items: flex-start;
  gap: 5px;
  padding: 6px 8px;
  background: rgba(60, 28, 22, 0.92);
  border: 1px solid rgba(223, 122, 100, 0.55);
  color: #ffd8cd;
  font-size: 8.5px;
  line-height: 1.4;
}
</style>
