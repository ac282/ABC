import { computed, reactive, ref } from 'vue'

const state = reactive({
  ready: false,
  wsConnected: false,
  bootError: '',
  connection: {
    port: null,
    baudrate: 115200,
    protocol: 'monitor',
    protocolLabel: '只读监听',
    open: false,
    mode: 'simulation',
    writable: false,
    lastError: null,
    bytesRx: 0,
    bytesTx: 0,
    lastRxAge: null,
  },
  safety: {
    estop: false,
    physicalOutput: false,
    driveEnabled: true,
    writable: false,
    syncSource: 'model',
    feedbackAge: null,
  },
  joints: [24, -34, 68, 12, 46, 0],
  targets: [24, -34, 68, 12, 46, 0],
  velocity: [0, 0, 0, 0, 0, 0],
  pose: { x: 0, y: 0, z: 0, rx: 0, ry: 0, rz: 0 },
  targetPose: { x: 0, y: 0, z: 0, rx: 0, ry: 0, rz: 0 },
  speed: 42,
  gripper: { position: 68, target: 68, state: 'holding', mode: 'twin' },
  busServos: { pulses: [1500, 1500, 1500, 1500, 1500, 1500], available: false, center: 1500 },
  program: null,
  limits: {
    joints: [[-170, 170], [-110, 110], [-145, 145], [-180, 180], [-125, 125], [-330, 330]],
    jointNames: ['J1', 'J2', 'J3', 'J4', 'J5', 'J6'],
    jointLabels: ['底座旋转', '大臂俯仰', '小臂俯仰', '腕部回旋', '腕部俯仰', '末端旋转'],
    maxSpeed: [110, 95, 105, 210, 190, 260],
  },
  telemetry: { source: 'model', loopHz: 0 },
  device: {
    chip: null,
    bootSeen: false,
    firmwareReady: false,
    lastLine: null,
    updatedAt: null,
    busTrafficSeen: false,
    busFrames: 0,
    lastBusCommand: null,
    busUpdatedAt: null,
  },
  loopHz: 0,
  uptime: 0,
  serverNow: '',
})

const bootstrap = reactive({
  ports: [],
  protocols: [],
  programs: [],
  geometry: {},
  system: {},
  settings: {},
})

const logs = reactive([])
const history = reactive({ samples: [] })
const toasts = reactive([])
const ui = reactive({
  mode: 'manual',
  activeTab: 'joints',
  selectedJoint: 0,
  jogStep: 1,
  dockTab: 'teach',
  dockOpen: true,
  selectedProgramId: '',
  connectionOpen: false,
  helpOpen: false,
  sequenceHint: '',
})

const busy = reactive({})
const socket = ref(null)
const reconnectTimer = ref(null)
const logPollTimer = ref(null)
const statePollTimer = ref(null)
let lastLogId = 0
let lastHistoryAt = 0
let toastCounter = 0
let retryDelay = 900

function showToast(message, type = 'info') {
  if (toasts.some((item) => item.message === message && item.type === type)) return
  const toast = { id: ++toastCounter, message, type }
  toasts.push(toast)
  window.setTimeout(() => {
    const index = toasts.findIndex((item) => item.id === toast.id)
    if (index >= 0) toasts.splice(index, 1)
  }, type === 'error' ? 5200 : 3600)
}

async function request(path, options = {}) {
  const response = await fetch('/api' + path, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  })
  const text = await response.text()
  let payload = null
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      payload = { detail: text }
    }
  }
  if (!response.ok) {
    const error = new Error(payload?.detail || '请求失败')
    error.detail = payload?.extra
    error.status = response.status
    throw error
  }
  return payload
}

function clearLinkToasts() {
  const needles = [
    '总线舵机指令发送失败',
    '总线舵机控制需要',
    '写入失败',
    'SerialException',
    'PermissionError',
    '物理输出已使能',
  ]
  for (let index = toasts.length - 1; index >= 0; index -= 1) {
    if (needles.some((needle) => toasts[index].message.includes(needle))) {
      toasts.splice(index, 1)
    }
  }
}

function applyState(next) {
  if (!next || next.type !== 'state') return
  const wasOpen = Boolean(state.connection?.open)
  const wasHardware = state.connection?.mode === 'hardware'
  for (const key of Object.keys(next)) {
    if (key === 'limits') {
      Object.assign(state.limits, next.limits || {})
    } else if (key === 'connection' || key === 'safety' || key === 'pose' || key === 'targetPose' || key === 'telemetry' || key === 'device' || key === 'gripper' || key === 'busServos') {
      Object.assign(state[key], next[key] || {})
    } else if (key !== 'type') {
      state[key] = next[key]
    }
  }
  if ((wasOpen && !state.connection.open) || (wasHardware && state.mode === 'simulation')) {
    clearLinkToasts()
  }
  recordHistory(next)
}

function recordHistory(next) {
  const now = Date.now()
  if (now - lastHistoryAt < 190) return
  lastHistoryAt = now
  const sample = {
    t: next.serverEpochMs || now,
    joints: [...(next.joints || [])],
    pose: { ...(next.pose || {}) },
  }
  history.samples.push(sample)
  if (history.samples.length > 220) history.samples.splice(0, history.samples.length - 220)
}

function ingestLogs(items) {
  if (!Array.isArray(items) || !items.length) return
  for (const item of items) {
    if (item.id > lastLogId) {
      logs.push(item)
      lastLogId = item.id
    }
  }
  if (logs.length > 400) logs.splice(0, logs.length - 400)
}

async function fetchLogs() {
  try {
    const payload = await request('/logs?after=' + lastLogId + '&limit=200')
    ingestLogs(payload.logs)
  } catch {
    // Logs polling is non-critical; the state indicator covers lost backend access.
  }
}

async function refreshState() {
  try {
    const next = await request('/state')
    applyState(next)
    state.ready = true
  } catch {
    // A transient failure is surfaced by the websocket reconnect badge.
  }
}

function connectWebSocket() {
  if (socket.value && [WebSocket.OPEN, WebSocket.CONNECTING].includes(socket.value.readyState)) return
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  try {
    const ws = new WebSocket(protocol + '//' + window.location.host + '/ws')
    socket.value = ws
    ws.addEventListener('open', () => {
      state.wsConnected = true
      retryDelay = 900
      if (statePollTimer.value) {
        window.clearInterval(statePollTimer.value)
        statePollTimer.value = null
      }
    })
    ws.addEventListener('message', (event) => {
      try {
        applyState(JSON.parse(event.data))
        state.ready = true
      } catch {
        // Ignore malformed frames; health polling remains available.
      }
    })
    ws.addEventListener('close', () => {
      state.wsConnected = false
      socket.value = null
      if (!statePollTimer.value) {
        statePollTimer.value = window.setInterval(refreshState, 900)
      }
      window.clearTimeout(reconnectTimer.value)
      reconnectTimer.value = window.setTimeout(connectWebSocket, retryDelay)
      retryDelay = Math.min(retryDelay * 1.6, 6000)
    })
    ws.addEventListener('error', () => {
      try {
        ws.close()
      } catch {
        // Closing an already closed socket is harmless.
      }
    })
  } catch {
    state.wsConnected = false
    reconnectTimer.value = window.setTimeout(connectWebSocket, 2000)
  }
}

async function boot() {
  state.bootError = ''
  busy.boot = true
  try {
    const payload = await request('/bootstrap')
    applyState(payload.state)
    bootstrap.ports = payload.ports || []
    bootstrap.protocols = payload.protocols || []
    bootstrap.programs = payload.programs || []
    bootstrap.geometry = payload.geometry || {}
    bootstrap.system = payload.system || {}
    bootstrap.settings = payload.settings || {}
    if (!ui.selectedProgramId && bootstrap.programs.length) {
      ui.selectedProgramId = bootstrap.programs[0].id
    }
    logs.splice(0, logs.length)
    lastLogId = 0
    ingestLogs(payload.logs || [])
    state.ready = true
    connectWebSocket()
    if (!logPollTimer.value) logPollTimer.value = window.setInterval(fetchLogs, 1250)
  } catch (error) {
    state.bootError = error.message || '无法连接控制服务'
  } finally {
    busy.boot = false
  }
}

async function perform(key, task, successMessage) {
  if (busy[key]) return null
  busy[key] = true
  try {
    const result = await task()
    if (result?.state) {
      applyState(result.state)
      if (result.ik && !result.ik.converged) {
        showToast('目标未完全收敛，请检查可达性', 'warning')
      }
    } else if (result && result.type === 'state') {
      applyState(result)
    }
    if (successMessage) showToast(successMessage, 'success')
    return result
  } catch (error) {
    const suffix = error.detail?.positionErrorMm
      ? '（位置误差 ' + error.detail.positionErrorMm + ' mm）'
      : ''
    showToast((error.message || '操作失败') + suffix, 'error')
    return null
  } finally {
    busy[key] = false
  }
}

async function refreshPrograms() {
  try {
    const payload = await request('/programs')
    bootstrap.programs = payload.programs || []
    if (!bootstrap.programs.some((program) => program.id === ui.selectedProgramId)) {
      ui.selectedProgramId = bootstrap.programs[0]?.id || ''
    }
  } catch (error) {
    showToast(error.message || '读取程序失败', 'error')
  }
}

async function refreshPorts() {
  try {
    const payload = await request('/ports')
    bootstrap.ports = payload.ports || []
    return bootstrap.ports
  } catch (error) {
    showToast(error.message || '扫描串口失败', 'error')
    return []
  }
}

const actions = {
  connect: (payload) =>
    perform('connect', async () => {
      const result = await request('/device/connect', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
      await refreshState()
      await refreshPorts()
      if (result.ok) {
        showToast(result.mode === 'monitor' ? '已建立只读监听链路' : '硬件链路已连接，物理输出未使能', 'success')
        ui.connectionOpen = false
      } else {
        showToast('串口连接失败：' + (result.error || '未知错误'), 'error')
      }
      return result
    }),
  autoConnect: () =>
    perform('connect', async () => {
      const result = await request('/device/auto-connect', { method: 'POST' })
      await refreshState()
      await refreshPorts()
      if (result?.connected === false || result?.ok === false) {
        showToast(result.reason === 'no serial ports' ? '未发现串口设备，保持仿真模式' : '自动连接未建立', 'warning')
      }
      return result
    }),
  disconnect: () =>
    perform('disconnect', async () => {
      await request('/device/disconnect', { method: 'POST' })
      await refreshState()
      showToast('链路已断开，切换为仿真模式', 'success')
      return true
    }),
  enableDrive: () => perform('drive', () => request('/drive/enable', { method: 'POST' }), '物理输出已使能'),
  disableDrive: () =>
    perform('drive', () => request('/drive/disable', { method: 'POST' }), '物理输出已关闭'),
  restoreFirmware: () =>
    perform('restoreFirmware', async () => {
      await request('/device/restore-firmware', { method: 'POST' })
      await refreshState()
      showToast('ESP32 已重启，原固件已恢复', 'success')
      ui.connectionOpen = false
      return true
    }),
  estop: async () => {
    const result = await perform('estop', () => request('/safety/estop', { method: 'POST' }))
    if (result) showToast('急停已触发，运动被锁定', 'error')
    return result
  },
  resetEstop: () =>
    perform('estopReset', () => request('/safety/estop/reset', { method: 'POST' }), '急停已复位'),
  setSpeed: (speed) =>
    perform('speed', () => request('/motion/speed', { method: 'POST', body: JSON.stringify({ speed }) })),
  moveJoints: (joints, speed) =>
    perform('motion', () =>
      request('/motion/joints', {
        method: 'POST',
        body: JSON.stringify({ joints, ...(speed ? { speed } : {}) }),
      }),
    ),
  jogJoint: (joint, delta) =>
    perform('jog', () =>
      request('/motion/jog-joint', {
        method: 'POST',
        body: JSON.stringify({ joint, delta }),
      }),
    ),
  moveCartesian: (pose) =>
    perform('motion', () =>
      request('/motion/cartesian', {
        method: 'POST',
        body: JSON.stringify(pose),
      }),
    ),
  jogCartesian: (axis, delta) =>
    perform('jogCart', () =>
      request('/motion/jog-cartesian', {
        method: 'POST',
        body: JSON.stringify({ axis, delta }),
      }),
    ),
  preset: (name) =>
    perform('preset', () => request('/motion/preset/' + name, { method: 'POST' })),
  stopMotion: () =>
    perform('stop', () => request('/motion/stop', { method: 'POST' }), '已请求平滑停止'),
  runProgram: (id) =>
    perform('programRun', () => request('/programs/' + encodeURIComponent(id) + '/run', { method: 'POST' })),
  pauseProgram: () => perform('programPause', () => request('/programs/pause', { method: 'POST' })),
  resumeProgram: () => perform('programResume', () => request('/programs/resume', { method: 'POST' })),
  stopProgram: () =>
    perform('programStop', () => request('/programs/stop', { method: 'POST' }), '程序已停止'),
  setGripper: (action, value) =>
    perform('gripper', () =>
      request('/gripper', {
        method: 'POST',
        body: JSON.stringify({ action, ...(value === undefined ? {} : { value }) }),
      }),
    ),
  setServo: (channel, pulse, timeMs = 600) => {
    if (!state.connection.open || state.connection.mode !== 'hardware' || !state.busServos?.available) {
      return Promise.resolve(null)
    }
    return perform('servo', () =>
      request('/servo', {
        method: 'POST',
        body: JSON.stringify({ channel, pulse, timeMs }),
      }),
    )
  },
  setServos: (servos, timeMs = 220) => {
    if (!state.connection.open || state.connection.mode !== 'hardware' || !state.busServos?.available) {
      return Promise.resolve(null)
    }
    return perform('servos', () =>
      request('/servos', {
        method: 'POST',
        body: JSON.stringify({ servos, timeMs }),
      }),
    )
  },
  stopServos: () => {
    if (!state.connection.open || state.connection.mode !== 'hardware' || !state.busServos?.available) {
      return Promise.resolve(null)
    }
    return perform('stopServos', () => request('/servo/stop', { method: 'POST' }))
  },
  sendConsole: (command) =>
    perform('console', async () => {
      await request('/console', { method: 'POST', body: JSON.stringify({ command }) })
      await fetchLogs()
      showToast('指令已发送', 'success')
      return true
    }),
  saveProgram: (program) =>
    perform('saveProgram', async () => {
      const method = program.id ? 'PUT' : 'POST'
      const path = program.id ? '/programs/' + encodeURIComponent(program.id) : '/programs'
      const result = await request(path, { method, body: JSON.stringify(program) })
      await refreshPrograms()
      ui.selectedProgramId = result.id
      showToast('程序已保存', 'success')
      return result
    }),
  deleteProgram: (id) =>
    perform('deleteProgram', async () => {
      await request('/programs/' + encodeURIComponent(id), { method: 'DELETE' })
      await refreshPrograms()
      showToast('程序已删除', 'success')
      return true
    }),
  refreshPorts: () => refreshPorts(),
}

const derived = {
  activeProgram: computed(() => bootstrap.programs.find((program) => program.id === ui.selectedProgramId) || null),
  connectionLabel: computed(() => {
    if (!state.connection.open) return '仿真模式'
    return state.connection.port + ' · ' + (state.connection.protocol === 'monitor' ? '只读' : '可写')
  }),
  physicalOutput: computed(() => Boolean(state.safety.physicalOutput)),
  hardwareMode: computed(() => state.connection.mode === 'hardware'),
  canCommand: computed(() => {
    if (!state.ready || state.safety.estop) return false
    if (state.connection.mode === 'hardware' && !state.safety.driveEnabled) return false
    return true
  }),
  programRunning: computed(() => state.program?.status === 'running'),
  programPaused: computed(() => state.program?.status === 'paused'),
  linkTone: computed(() => {
    if (!state.connection.open) return 'sim'
    if (state.connection.mode === 'hardware' && state.safety.physicalOutput) return 'live'
    return 'monitor'
  }),
  syncLabel: computed(() => (state.safety.syncSource === 'hardware' ? '硬件回传' : '运动学模型')),
}

async function init() {
  await boot()
}

export function useRobot() {
  return {
    state,
    bootstrap,
    logs,
    history,
    toasts,
    ui,
    busy,
    actions,
    ...derived,
    init,
    retryBoot: boot,
    refreshPrograms,
    refreshPorts,
    showToast,
    request,
    fetchLogs,
  }
}
