<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { Cable, Info, RefreshCw, RotateCcw, ShieldAlert, Usb, X } from 'lucide-vue-next'
import { useRobot } from '../stores/robot'

const store = useRobot()
const { state, bootstrap, actions, busy, ui, refreshPorts } = store

const dialogRef = ref(null)
const selectedPort = ref('')
const mirrorPorts = ref([])
const dualEnabled = ref(false)
const baudrate = ref(115200)
const protocol = ref('monitor')
const refreshing = ref(false)
const restoreArmed = ref(false)
let restoreTimer = null

const currentPort = computed(() => state.connection.port)
const isConnected = computed(() => state.connection.open)
const selectedProtocol = computed(
  () => bootstrap.protocols.find((item) => item.id === protocol.value) || bootstrap.protocols[0],
)
const protocolWritable = computed(() => Boolean(selectedProtocol.value?.writable))
const portOptions = computed(() => (bootstrap.ports || []).filter((port) => isArmPort(port)))

function isArmPort(port) {
  const vid = Number(port?.vid)
  if (vid === 0x303a) return false
  if ([0x1a86, 0x10c4, 0x0403].includes(vid)) return true
  const text = String(port?.description || '') + ' ' + String(port?.hwid || '')
  return /CH340|CP210|FTDI|USB.?SERIAL/i.test(text) && !String(port?.description || '').includes('USB 串行设备')
}

const mirrorOptions = computed(() =>
  portOptions.value.filter((port) => port.device !== selectedPort.value && isArmPort(port)),
)
const canConnect = computed(
  () =>
    Boolean(selectedPort.value) &&
    (!dualEnabled.value || mirrorPorts.value.length > 0) &&
    !busy.connect,
)
const statusText = computed(() => {
  if (!isConnected.value) return '未连接'
  if (state.connection.mode === 'monitor') return '只读监听中'
  if (state.safety.physicalOutput) return '可写 · 已使能'
  return '可写 · 待使能'
})

watch(
  () => ui.connectionOpen,
  async (open) => {
    if (open) {
      syncForm()
      await nextTick()
      if (dialogRef.value && !dialogRef.value.open) dialogRef.value.showModal()
      refreshList()
    } else if (dialogRef.value?.open) {
      dialogRef.value.close()
    }
  },
)

watch(portOptions, (ports) => {
  if (!selectedPort.value && ports.length) selectedPort.value = ports[0].device
  ensureMirrorPorts()
})

watch(selectedPort, () => ensureMirrorPorts())

function ensureMirrorPorts() {
  const available = mirrorOptions.value.map((port) => port.device)
  mirrorPorts.value = mirrorPorts.value.filter((device) => available.includes(device))
  if (dualEnabled.value && !mirrorPorts.value.length && available.length) {
    mirrorPorts.value = [available[0]]
  }
}

function syncForm() {
  selectedPort.value = state.connection.port || portOptions.value[0]?.device || ''
  const connectedMirrors = state.connection.mirrors || (state.connection.mirror?.enabled ? [state.connection.mirror] : [])
  dualEnabled.value = connectedMirrors.length > 0
  mirrorPorts.value = connectedMirrors.map((mirror) => mirror.port).filter(Boolean)
  ensureMirrorPorts()
  baudrate.value = state.connection.baudrate || 115200
  protocol.value = state.connection.protocol || 'monitor'
}

async function refreshList() {
  if (refreshing.value) return
  refreshing.value = true
  try {
    const ports = await refreshPorts()
    if (!selectedPort.value && ports.length) selectedPort.value = ports[0].device
    if (!ports.length) store.showToast('未发现串口设备。请检查 USB 连接与驱动。', 'warning')
  } finally {
    refreshing.value = false
  }
}

function choosePort(port) {
  selectedPort.value = port.device
}

function chooseProtocol(item) {
  protocol.value = item.id
}

async function connect() {
  if (!canConnect.value) return
  if (state.safety.physicalOutput) {
    await actions.disableDrive()
  }
  await actions.connect({
    port: selectedPort.value.trim(),
    baudrate: Number(baudrate.value),
    protocol: protocol.value,
    mirrorPorts: dualEnabled.value ? [...mirrorPorts.value] : [],
  })
}

async function disconnect() {
  if (state.safety.physicalOutput) {
    await actions.disableDrive()
  }
  const result = await actions.disconnect()
  if (result) {
    ui.connectionOpen = false
  }
}

async function restoreOriginalFirmware() {
  if (!isConnected.value || state.connection.protocol !== 'micropython' || busy.restoreFirmware) return
  if (!restoreArmed.value) {
    restoreArmed.value = true
    window.clearTimeout(restoreTimer)
    restoreTimer = window.setTimeout(() => (restoreArmed.value = false), 4500)
    return
  }
  restoreArmed.value = false
  window.clearTimeout(restoreTimer)
  const result = await actions.restoreFirmware()
  if (result) ui.connectionOpen = false
}

function close() {
  ui.connectionOpen = false
}

function onDialogClose() {
  ui.connectionOpen = false
}

function onDialogClick(event) {
  if (event.target === dialogRef.value) close()
}
</script>

<template>
  <dialog
    ref="dialogRef"
    class="connection-dialog"
    aria-labelledby="connection-title"
    @close="onDialogClose"
    @click="onDialogClick"
  >
    <div class="dialog-inner">
      <header class="dialog-head">
        <div class="dialog-head-copy">
          <div class="dialog-kicker">
            <Cable :size="14" :stroke-width="1.7" />
            <span>DEVICE LINK</span>
          </div>
          <h2 id="connection-title">设备链路</h2>
        </div>
        <button class="icon-btn" type="button" aria-label="关闭" @click="close">
          <X :size="17" :stroke-width="1.7" />
        </button>
      </header>

      <div class="dialog-body connection-body">
        <div class="link-summary">
          <div class="link-summary-icon" :class="{ open: isConnected }">
            <Usb :size="18" :stroke-width="1.5" />
          </div>
          <div class="link-summary-copy">
            <div class="link-summary-line">
              <b class="mono">{{ isConnected ? currentPort : 'SIMULATION' }}</b>
              <span v-if="isConnected && state.connection.mirrors?.length" class="mirror-badge mono">
                + {{ state.connection.mirrors.filter((mirror) => mirror.isOpen).map((mirror) => mirror.port).join(' + ') }}
              </span>
              <span class="chip" :class="isConnected ? (state.connection.writable ? 'amber' : 'green') : ''">
                {{ statusText }}
              </span>
            </div>
            <p>
              {{ isConnected ? state.connection.protocolLabel + ' · ' + state.connection.baudrate + ' baud' : '未建立硬件链路，所有动作仅作用于孪生模型' }}
              <template v-if="state.device?.chip"> · {{ state.device.chip }} {{ state.device.firmwareReady ? '固件已启动' : '启动中' }}</template>
            </p>
            <p
              v-for="mirror in state.connection.mirrors || []"
              :key="mirror.port"
              class="mirror-status"
              :class="{ bad: !mirror.isOpen }"
            >
              副机 {{ mirror.port }} ·
              {{ mirror.isOpen ? '多机同步中' : '未连接：' + (mirror.lastError || '写入超时') }}
            </p>
          </div>
        </div>

        <section class="dialog-section">
          <div class="section-head">
            <div>
              <span class="section-label">AVAILABLE PORTS</span>
              <strong>串口设备</strong>
            </div>
            <button class="btn sm" type="button" :disabled="refreshing" @click="refreshList">
              <RefreshCw :size="12" :stroke-width="1.8" :class="{ spin: refreshing }" />
              刷新
            </button>
          </div>
          <div v-if="!portOptions.length" class="no-ports">
            <Usb :size="16" :stroke-width="1.4" />
            <div>
              <b>未发现串口</b>
              <span>请确认 USB 数据线、驱动与设备供电。仿真模式不依赖串口。</span>
            </div>
          </div>
          <div v-else class="port-list" role="radiogroup" aria-label="串口选择">
            <button
              v-for="port in portOptions"
              :key="port.device"
              type="button"
              class="port-option"
              :class="{ selected: selectedPort === port.device }"
              role="radio"
              :aria-checked="selectedPort === port.device"
              @click="choosePort(port)"
            >
              <span class="radio-mark"><i></i></span>
              <span class="port-option-copy">
                <span class="port-option-top">
                  <b class="mono">{{ port.device }}</b>
                  <span class="port-desc">{{ port.description || '串行设备' }}</span>
                  <span v-if="!isArmPort(port)" class="port-tag">小智/非机械臂</span>
                </span>
                <span class="port-hwid mono">{{ port.hwid }}</span>
              </span>
            </button>
          </div>
          <div v-if="!portOptions.length" class="manual-port">
            <label for="manual-port">手动指定端口</label>
            <input id="manual-port" v-model="selectedPort" class="field" placeholder="例如 COM10" />
          </div>
        </section>

        <section v-if="mirrorOptions.length || dualEnabled" class="dialog-section">
          <div class="section-head">
            <div>
              <span class="section-label">MULTI ARM</span>
              <strong>多机同步</strong>
            </div>
            <span class="section-note">{{ mirrorOptions.length ? '第二台已发现' : '未发现第二台' }}</span>
          </div>
          <label class="dual-toggle">
            <input v-model="dualEnabled" type="checkbox" :disabled="!mirrorOptions.length" />
            <span>同时控制其他机械臂</span>
          </label>
          <div class="mirror-list">
            <label v-for="port in mirrorOptions" :key="port.device" class="mirror-option">
              <input v-model="mirrorPorts" type="checkbox" :value="port.device" :disabled="!dualEnabled" />
              <span>
                <b class="mono">{{ port.device }}</b>
                <em>{{ port.description || '串行设备' }}</em>
              </span>
            </label>
          </div>
          <p class="dual-note">
            可勾选多台副机。所有 S1–S6、夹爪、停止和程序指令会同时发给主机与每台副机；界面显示主机状态。
          </p>
        </section>

        <section class="dialog-section">
          <div class="section-head">
            <div>
              <span class="section-label">TRANSPORT</span>
              <strong>波特率</strong>
            </div>
            <span class="section-note mono">8N1 · ASCII / JSON LINES</span>
          </div>
          <div class="baud-row">
            <label class="baud-field">
              <span>BAUD RATE</span>
              <input
                v-model.number="baudrate"
                class="field"
                type="number"
                min="1200"
                max="3000000"
                step="1"
                inputmode="numeric"
              />
            </label>
            <div class="baud-presets">
              <button
                v-for="value in [9600, 57600, 115200, 230400, 250000]"
                :key="value"
                type="button"
                :class="{ active: Number(baudrate) === value }"
                @click="baudrate = value"
              >
                {{ value }}
              </button>
            </div>
          </div>
        </section>

        <section class="dialog-section">
          <div class="section-head">
            <div>
              <span class="section-label">PROTOCOL</span>
              <strong>通信协议</strong>
            </div>
            <span class="section-note">默认只读</span>
          </div>
          <div class="protocol-list" role="radiogroup" aria-label="串口协议">
            <button
              v-for="item in bootstrap.protocols"
              :key="item.id"
              type="button"
              class="protocol-option"
              :class="{ selected: protocol === item.id }"
              role="radio"
              :aria-checked="protocol === item.id"
              @click="chooseProtocol(item)"
            >
              <span class="radio-mark"><i></i></span>
              <span class="protocol-copy">
                <span class="protocol-title">
                  <b>{{ item.label }}</b>
                  <span class="chip" :class="item.writable ? 'amber' : 'green'">
                    {{ item.writable ? '可写' : '只读' }}
                  </span>
                </span>
                <span class="protocol-desc">{{ item.description }}</span>
              </span>
            </button>
          </div>

          <div v-if="protocol === 'custom'" class="protocol-note">
            <Info :size="14" :stroke-width="1.6" />
            <p>
              自定义模板保存在 <code>data/settings.json</code> 的 <code>customProtocol</code> 字段。支持
              <code>{j1}</code>–<code>{j6}</code>、<code>{x}</code>、<code>{y}</code>、<code>{z}</code>、
              <code>{speed}</code> 等占位符。修改后重启控制服务。
            </p>
          </div>

          <div v-if="protocol === 'micropython'" class="write-warning repl-warning">
            <ShieldAlert :size="15" :stroke-width="1.7" />
            <p>
              此模式会发送 Ctrl-C 接管 ESP32 的 MicroPython REPL，并暂停设备上的原动作循环；开放 S1–S6 六路舵机（S1 为 PWM 底座，S2–S6 为 UART2 总线 ID1–ID5，S6 为夹爪）。重新给机械臂上电即可恢复原固件。连接后仍需手动使能物理输出。
            </p>
          </div>
          <div v-else-if="protocolWritable" class="write-warning">
            <ShieldAlert :size="15" :stroke-width="1.7" />
            <p>
              该协议允许向机械臂写入。连接后物理输出仍处于关闭状态，必须在控制面板手动使能。系统不会发送自动握手或回零动作。
            </p>
          </div>
        </section>

        <div class="connection-footnote">
          <Info :size="13" :stroke-width="1.6" />
          <span>未确认固件协议时保持只读监听。不要用运动指令试探未知设备；串口可能被其他厂商软件占用。</span>
        </div>
      </div>

      <footer class="dialog-foot connection-foot">
        <button
          v-if="isConnected && state.connection.protocol === 'micropython'"
          class="btn sm restore-btn"
          :class="{ armed: restoreArmed }"
          type="button"
          :disabled="busy.restoreFirmware"
          @click="restoreOriginalFirmware"
        >
          <RotateCcw :size="12" :stroke-width="1.8" />
          {{ restoreArmed ? '确认重启原固件' : '恢复原固件' }}
        </button>
        <button v-if="isConnected" class="btn sm disconnect-btn" type="button" :disabled="busy.disconnect" @click="disconnect">
          断开链路
        </button>
        <span class="foot-spacer"></span>
        <button class="btn sm" type="button" @click="close">取消</button>
        <button class="btn primary" type="button" :disabled="!canConnect" :class="{ loading: busy.connect }" @click="connect">
          <Cable :size="14" :stroke-width="1.7" />
          {{ isConnected ? '重新连接' : '连接所选端口' }}
        </button>
      </footer>
    </div>
  </dialog>
</template>

<style scoped>
.connection-dialog {
  width: min(560px, calc(100vw - 28px));
  max-height: calc(100dvh - 36px);
  padding: 0;
  border: 1px solid var(--ink);
  border-radius: 6px;
  background: var(--panel);
  color: var(--ink);
  box-shadow: var(--shadow-float);
  overflow: hidden;
}

.connection-dialog::backdrop {
  background: rgba(25, 28, 24, 0.48);
  backdrop-filter: blur(2px);
}

.connection-dialog[open] {
  animation: dialog-in 190ms var(--ease);
}

.dialog-inner {
  display: flex;
  flex-direction: column;
  max-height: calc(100dvh - 36px);
}

.dialog-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 15px 17px 13px;
  border-bottom: 1px solid var(--line);
  background: var(--panel-raised);
}

.dialog-kicker {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 7.5px;
  letter-spacing: 0.08em;
}

.dialog-head h2 {
  margin-top: 5px;
  font-size: 18px;
  line-height: 1.1;
  font-weight: 720;
}

.dialog-body {
  padding: 15px 17px;
  overflow-y: auto;
}

.connection-body {
  display: flex;
  flex-direction: column;
  gap: 17px;
}

.link-summary {
  display: flex;
  align-items: center;
  gap: 11px;
  border: 1px solid var(--line);
  background: var(--paper);
  padding: 11px;
}

.link-summary-icon {
  width: 35px;
  height: 35px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--line-strong);
  color: var(--muted);
  flex: 0 0 35px;
}

.link-summary-icon.open {
  color: var(--green);
  border-color: #b9cdbf;
  background: var(--green-soft);
}

.link-summary-copy {
  min-width: 0;
  flex: 1;
}

.link-summary-line {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.link-summary-line b {
  font-size: 14px;
  font-weight: 500;
  letter-spacing: -0.01em;
}

.link-summary-copy p {
  margin-top: 3px;
  color: var(--muted);
  font-size: 9px;
}

.dialog-section {
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.section-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 10px;
}

.section-label {
  display: block;
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 7.5px;
  letter-spacing: 0.06em;
}

.section-head strong {
  display: block;
  margin-top: 3px;
  font-size: 12px;
  font-weight: 650;
}

.section-note {
  color: var(--muted);
  font-family: var(--font-ui);
  font-size: 8.5px;
  white-space: nowrap;
}

.port-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.port-option,
.protocol-option {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  width: 100%;
  text-align: left;
  border: 1px solid var(--line);
  background: var(--panel-raised);
  color: var(--ink);
  padding: 9px 10px;
  transition: border-color 140ms ease, background 140ms ease;
}

.port-option:hover,
.protocol-option:hover {
  border-color: var(--line-strong);
  background: var(--white);
}

.port-option.selected,
.protocol-option.selected {
  border-color: var(--ink);
  background: var(--white);
}

.radio-mark {
  width: 13px;
  height: 13px;
  border: 1px solid var(--line-strong);
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-top: 2px;
  flex: 0 0 13px;
}

.selected .radio-mark {
  border-color: var(--orange);
}

.selected .radio-mark i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--orange);
}

.port-option-copy {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.port-option-top {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
}

.port-option-top b {
  font-size: 11px;
  font-weight: 500;
}

.port-desc {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--muted);
  font-size: 9px;
}

.port-tag {
  flex: none;
  padding: 1px 5px;
  border: 1px solid #c9b27e;
  background: #f4ecd9;
  color: #7a6033;
  font-family: var(--font-mono);
  font-size: 7px;
  white-space: nowrap;
}

.port-hwid {
  color: var(--muted-soft);
  font-size: 7.5px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.no-ports {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 12px;
  border: 1px dashed var(--line-strong);
  color: var(--muted);
}

.no-ports div {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.no-ports b {
  color: var(--ink);
  font-size: 11px;
}

.no-ports span {
  font-size: 9px;
  line-height: 1.5;
}

.manual-port {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: 9px;
}

.manual-port .field {
  max-width: 150px;
  height: 29px;
}

.mirror-badge {
  display: inline-flex;
  align-items: center;
  height: 18px;
  padding: 0 6px;
  border: 1px solid #b8cdb9;
  background: var(--green-soft);
  color: #3e6140;
  font-size: 8px;
  white-space: nowrap;
}

.dual-toggle {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 9px;
  border: 1px solid var(--line);
  background: var(--paper);
  color: var(--ink-soft);
  font-size: 10px;
  cursor: pointer;
}

.dual-toggle input {
  width: 14px;
  height: 14px;
  accent-color: var(--orange);
}

.mirror-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 8px;
}

.mirror-option {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border: 1px solid var(--line);
  background: var(--paper);
  cursor: pointer;
}

.mirror-option input {
  width: 14px;
  height: 14px;
  accent-color: var(--orange);
  flex: none;
}

.mirror-option span {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.mirror-option b {
  color: var(--ink-soft);
  font-size: 9px;
  font-weight: 500;
}

.mirror-option em {
  overflow: hidden;
  color: var(--muted);
  font-size: 8px;
  font-style: normal;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mirror-option:has(input:disabled) {
  opacity: 0.55;
  cursor: not-allowed;
}

.dual-row {
  margin-top: 8px;
}

.dual-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 8px;
  letter-spacing: 0.04em;
}

.dual-field .field {
  width: 100%;
  height: 31px;
}

.dual-note {
  margin: 7px 0 0;
  color: var(--muted);
  font-size: 8.5px;
  line-height: 1.55;
}

.mirror-status {
  margin: 4px 0 0;
  color: #3e6140;
  font-family: var(--font-mono);
  font-size: 8px;
}

.mirror-status.bad {
  color: #a14a2a;
}

.baud-row {
  display: flex;
  align-items: flex-end;
  gap: 11px;
}

.baud-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex: 0 0 140px;
}

.baud-field > span {
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 7px;
  letter-spacing: 0.04em;
}

.baud-field .field {
  height: 31px;
}

.baud-presets {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 3px;
  padding-bottom: 1px;
}

.baud-presets button {
  height: 24px;
  padding: 0 7px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 8px;
}

.baud-presets button:hover {
  border-color: var(--line-strong);
  color: var(--ink);
}

.baud-presets button.active {
  background: var(--ink);
  border-color: var(--ink);
  color: var(--panel-raised);
}

.protocol-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.protocol-option {
  align-items: flex-start;
}

.protocol-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  flex: 1;
}

.protocol-title {
  display: flex;
  align-items: center;
  gap: 7px;
}

.protocol-title b {
  font-size: 10.5px;
  font-weight: 650;
}

.protocol-title .chip {
  height: 17px;
  font-size: 7.5px;
}

.protocol-desc {
  color: var(--muted);
  font-size: 9px;
  line-height: 1.5;
}

.protocol-note {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  border: 1px solid var(--line);
  border-left: 0;
  background: var(--paper);
  padding: 9px 10px;
  color: var(--muted);
  font-size: 8.5px;
  line-height: 1.55;
}

.protocol-note svg {
  flex: 0 0 auto;
  margin-top: 1px;
}

.protocol-note p {
  margin: 0;
}

.protocol-note code,
.connection-footnote code {
  font-family: var(--font-mono);
  color: var(--ink-soft);
  background: var(--paper-deep);
  padding: 0 2px;
}

.write-warning {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  background: var(--amber-soft);
  border: 1px solid #dfcda6;
  color: var(--amber);
  padding: 9px 10px;
  font-size: 8.5px;
  line-height: 1.55;
}

.write-warning svg {
  flex: 0 0 auto;
  margin-top: 1px;
}

.write-warning p {
  margin: 0;
}

.connection-footnote {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  color: var(--muted);
  font-size: 8.5px;
  line-height: 1.5;
  padding-top: 10px;
  border-top: 1px solid var(--line);
}

.connection-footnote svg {
  flex: 0 0 auto;
  margin-top: 1px;
}

.connection-foot {
  justify-content: flex-end;
  padding: 11px 17px;
  background: var(--panel-raised);
}

.restore-btn {
  color: var(--amber);
  border-color: #ddcda8;
  background: var(--amber-soft);
  box-shadow: none;
}

.restore-btn.armed {
  color: #fff;
  background: var(--red);
  border-color: var(--red);
}

.restore-btn.armed:hover {
  background: var(--red-deep);
}

.disconnect-btn {
  color: var(--red);
  border-color: var(--line);
  background: transparent;
  box-shadow: none;
}

.disconnect-btn:hover {
  border-color: #d8b1aa;
  background: var(--red-soft);
}

.foot-spacer {
  flex: 1;
}

.spin {
  animation: spin 900ms linear infinite;
}

@keyframes dialog-in {
  from {
    opacity: 0;
    transform: translateY(8px) scale(0.99);
  }
}

@media (max-width: 560px) {
  .dialog-body {
    padding: 12px;
  }
  .connection-body {
    gap: 13px;
  }
  .baud-row {
    flex-direction: column;
    align-items: stretch;
  }
  .baud-field {
    flex-basis: auto;
  }
  .baud-presets {
    padding-top: 2px;
  }
  .connection-foot {
    padding: 10px 12px;
  }
}
</style>
