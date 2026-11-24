<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import {
  Activity,
  Cable,
  CircleAlert,
  Cpu,
  Gauge,
  RefreshCw,
  Send,
  ShieldCheck,
  SquareTerminal,
  Wifi,
  WifiOff,
} from 'lucide-vue-next'
import { useRobot } from '../stores/robot'
import JointTrace from './JointTrace.vue'

const store = useRobot()
const { state, bootstrap, history, logs, actions, busy, ui } = store

const filter = ref('all')
const command = ref('')
const terminalEl = ref(null)
const refreshing = ref(false)

const canSend = computed(
  () => state.connection.open && state.connection.writable && state.safety.driveEnabled,
)
const sendBlockReason = computed(() => {
  if (!state.connection.open) return '未连接串口，不能发送指令'
  if (!state.connection.writable) return '只读监听链路不允许发送'
  if (!state.safety.driveEnabled) return '物理输出未使能'
  return ''
})

const filteredLogs = computed(() => {
  const items = logs.slice(-220)
  if (filter.value === 'all') return items
  if (filter.value === 'tx') return items.filter((entry) => entry.level === 'tx')
  if (filter.value === 'rx') return items.filter((entry) => entry.level === 'rx')
  if (filter.value === 'error') return items.filter((entry) => ['error', 'warn'].includes(entry.level))
  return items
})

const connectionInfo = computed(() => [
  { label: '端口', value: state.connection.open ? state.connection.port : '—' },
  { label: '波特率', value: state.connection.open ? state.connection.baudrate + ' baud' : '—' },
  { label: '协议', value: state.connection.protocolLabel || '—' },
  { label: '芯片识别', value: state.device?.chip ? state.device.chip + ' · ' + (state.device.firmwareReady ? '固件已启动' : '初始化中') : '未识别' },
  { label: '模式', value: state.connection.open ? (state.connection.writable ? '可写' : '只读') : '仿真' },
  { label: '设备总线', value: state.device?.busTrafficSeen ? '输出中 · ' + (state.device.busFrames || 0) + ' 帧' : '未检测到' },
  { label: '最近接收', value: state.connection.lastRxAge != null ? state.connection.lastRxAge + ' s 前' : '无数据' },
  { label: '载入 / 发送', value: formatBytes(state.connection.bytesRx) + ' / ' + formatBytes(state.connection.bytesTx) },
])

const hardwareInfo = computed(() => {
  const port = bootstrap.ports.find((item) => item.device === state.connection.port)
  return port || bootstrap.ports[0] || null
})

const geometry = computed(() => bootstrap.geometry || {})
const system = computed(() => bootstrap.system || {})
const jointRows = computed(() =>
  state.joints.map((value, index) => ({
    index,
    name: state.limits.jointNames[index] || 'J' + (index + 1),
    label: state.limits.jointLabels[index] || '',
    value,
    target: state.targets[index],
    error: state.targets[index] - value,
    velocity: state.velocity[index],
    min: state.limits.joints[index]?.[0],
    max: state.limits.joints[index]?.[1],
  })),
)

function formatBytes(value) {
  const number = Number(value) || 0
  if (number > 1024 * 1024) return (number / 1024 / 1024).toFixed(1) + ' MB'
  if (number > 1024) return (number / 1024).toFixed(1) + ' KB'
  return number + ' B'
}

function formatUptime(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0))
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  return (h ? h + 'h ' : '') + String(m).padStart(2, '0') + 'm ' + String(s).padStart(2, '0') + 's'
}

function logTime(value) {
  if (!value) return '--:--:--'
  return new Date(value).toLocaleTimeString('zh-CN', { hour12: false })
}

async function refresh() {
  if (refreshing.value) return
  refreshing.value = true
  try {
    await actions.refreshPorts()
    store.showToast('串口列表已刷新', 'success')
  } finally {
    refreshing.value = false
  }
}

async function sendCommand() {
  const text = command.value.trim()
  if (!text || !canSend.value) return
  const result = await actions.sendConsole(text)
  if (result) command.value = ''
}

function scrollTerminal() {
  nextTick(() => {
    if (terminalEl.value) terminalEl.value.scrollTop = terminalEl.value.scrollHeight
  })
}

watch(() => filteredLogs.value.length, scrollTerminal)
watch(filter, scrollTerminal)

onMounted(() => {
  if (!bootstrap.ports.length) actions.refreshPorts()
  scrollTerminal()
})
</script>

<template>
  <section class="diagnostics-workspace">
    <div class="diagnostics-main">
      <div class="diag-top">
        <div class="diag-title">
          <span class="diag-mark"></span>
          <div>
            <h2>系统诊断</h2>
            <p>链路观测 · 关节遥测 · 串口收发</p>
          </div>
        </div>
        <div class="diag-actions">
          <span class="diag-live">
            <span class="status-dot" :class="state.connection.open ? 'monitor' : 'sim'"></span>
            {{ state.connection.open ? '链路在线' : '仿真会话' }}
          </span>
          <button class="btn sm" type="button" :disabled="refreshing" @click="refresh">
            <RefreshCw :size="13" :stroke-width="1.7" :class="{ spin: refreshing }" />
            刷新端口
          </button>
          <button class="btn sm dark" type="button" @click="ui.connectionOpen = true">
            <Cable :size="13" :stroke-width="1.7" />
            链路设置
          </button>
        </div>
      </div>

      <div class="metric-strip">
        <div class="metric">
          <span class="micro">CONTROL LOOP</span>
          <b class="mono">{{ state.loopHz.toFixed(1) }}<small>Hz</small></b>
        </div>
        <div class="metric">
          <span class="micro">SERIAL PORT</span>
          <b class="mono">{{ state.connection.open ? state.connection.port : 'SIM' }}</b>
        </div>
        <div class="metric">
          <span class="micro">PROTOCOL</span>
          <b>{{ state.connection.protocolLabel }}</b>
        </div>
        <div class="metric">
          <span class="micro">RX / TX</span>
          <b class="mono small">{{ formatBytes(state.connection.bytesRx) }} <em>/</em> {{ formatBytes(state.connection.bytesTx) }}</b>
        </div>
        <div class="metric">
          <span class="micro">SYNC SOURCE</span>
          <b :class="{ green: state.safety.syncSource === 'hardware' }">
            {{ state.safety.syncSource === 'hardware' ? '硬件回传' : '运动学模型' }}
          </b>
        </div>
        <div class="metric">
          <span class="micro">UPTIME</span>
          <b class="mono small">{{ formatUptime(state.uptime) }}</b>
        </div>
      </div>

      <div class="diag-grid">
        <section class="diag-panel chart-panel">
          <header class="diag-panel-head">
            <div>
              <span class="section-label">JOINT TELEMETRY</span>
              <strong>关节角度趋势</strong>
            </div>
            <div class="panel-head-meta">
              <span class="mono">{{ history.samples.length }} samples</span>
              <span class="legend-note">最近 40 秒</span>
            </div>
          </header>
          <div class="trace-wrap">
            <JointTrace :samples="history.samples" :initial="[0, 1, 2, 4]" />
          </div>
          <div class="joint-readout">
            <div class="joint-readout-head">
              <span>轴 / JOINT</span>
              <span>当前</span>
              <span>目标</span>
              <span>误差</span>
              <span>速度</span>
            </div>
            <div v-for="joint in jointRows" :key="joint.index" class="joint-readout-row">
              <span class="joint-readout-name">
                <b class="mono">{{ joint.name }}</b>
                <small>{{ joint.label }}</small>
              </span>
              <span class="mono">{{ Number(joint.value).toFixed(1) }}°</span>
              <span class="mono">{{ Number(joint.target).toFixed(1) }}°</span>
              <span class="mono" :class="{ offset: Math.abs(joint.error) > 0.2 }">
                {{ joint.error >= 0 ? '+' : '' }}{{ Number(joint.error).toFixed(1) }}°
              </span>
              <span class="mono">{{ Number(joint.velocity).toFixed(1) }}°/s</span>
            </div>
          </div>
        </section>

        <section class="diag-panel terminal-panel">
          <header class="diag-panel-head">
            <div class="terminal-title">
              <SquareTerminal :size="16" :stroke-width="1.6" />
              <div>
                <span class="section-label">SERIAL MONITOR</span>
                <strong>串口收发终端</strong>
              </div>
            </div>
            <div class="terminal-filters" role="group" aria-label="日志过滤">
              <button
                v-for="item in [
                  { id: 'all', label: '全部' },
                  { id: 'rx', label: '接收' },
                  { id: 'tx', label: '发送' },
                  { id: 'error', label: '告警' },
                ]"
                :key="item.id"
                type="button"
                :class="{ active: filter === item.id }"
                @click="filter = item.id"
              >
                {{ item.label }}
              </button>
            </div>
          </header>

          <div class="diag-terminal">
            <div class="terminal-toolbar">
              <span class="terminal-link">
                <span class="status-dot" :class="state.connection.open ? 'monitor' : 'sim'"></span>
                <span class="mono">
                  {{ state.connection.open ? state.connection.port + ' / ' + state.connection.baudrate + ' / ' + state.connection.protocolLabel : 'NO ACTIVE SERIAL LINK' }}
                </span>
              </span>
              <span class="terminal-write" :class="{ enabled: canSend }">
                {{ canSend ? 'TX ENABLED' : 'TX LOCKED' }}
              </span>
            </div>
            <div ref="terminalEl" class="diag-terminal-scroll">
              <div v-if="!filteredLogs.length" class="diag-terminal-empty">
                <CircleAlert :size="16" :stroke-width="1.4" />
                <span>当前过滤条件下没有数据。连接设备并选择可写协议后可发送测试指令。</span>
              </div>
              <div
                v-for="entry in filteredLogs"
                :key="entry.id"
                class="diag-log-line"
                :class="'level-' + entry.level"
              >
                <span class="diag-log-time">{{ entry.time }}</span>
                <span class="diag-log-level">{{ entry.level.toUpperCase() }}</span>
                <span class="diag-log-source">{{ entry.source }}</span>
                <span class="diag-log-text">{{ entry.message }}</span>
              </div>
            </div>
            <form class="diag-command" @submit.prevent="sendCommand">
              <span class="diag-prompt mono">›</span>
              <input
                v-model="command"
                class="diag-command-input"
                type="text"
                :disabled="!canSend"
                :placeholder="canSend ? '输入 ASCII 指令并按 Enter 发送…' : sendBlockReason"
                autocomplete="off"
                spellcheck="false"
                aria-label="诊断串口指令"
              />
              <button class="diag-send" type="submit" :disabled="!canSend || !command.trim() || !!busy.console">
                <Send :size="13" :stroke-width="1.8" />
                发送
              </button>
            </form>
          </div>
        </section>
      </div>
    </div>

    <aside class="diagnostics-aside">
      <div class="aside-head">
        <div>
          <h2>设备链路</h2>
          <span>HARDWARE / LINK</span>
        </div>
        <component :is="state.connection.open ? Wifi : WifiOff" :size="17" :stroke-width="1.6" class="aside-link-icon" />
      </div>

      <div class="aside-scroll">
        <section class="aside-section">
          <div class="aside-section-head">
            <span class="section-label">ACTIVE LINK</span>
            <span class="chip" :class="state.connection.open ? 'amber' : ''">
              {{ state.connection.open ? 'OPEN' : 'OFFLINE' }}
            </span>
          </div>
          <div class="device-ident">
            <div class="device-port mono">{{ state.connection.open ? state.connection.port : 'SIMULATION' }}</div>
            <p>{{ hardwareInfo?.description || '内置六轴运动学模型' }}</p>
            <div v-if="hardwareInfo" class="device-ids mono">
              VID:PID {{ hardwareInfo.vid?.toString(16).toUpperCase() || '—' }}:{{ hardwareInfo.pid?.toString(16).toUpperCase() || '—' }}
              <span>·</span>
              {{ hardwareInfo.manufacturer || '未知厂商' }}
              <span v-if="state.device?.chip">·</span>
              <b v-if="state.device?.chip" class="chip-inline">{{ state.device.chip }} · {{ state.device.firmwareReady ? 'READY' : 'BOOT' }}</b>
            </div>
            <div v-if="state.device?.bootSeen" class="device-detected">
              已捕获启动日志，固件未声明控制协议。链路保持只读。
            </div>
            <div v-if="state.device?.busTrafficSeen" class="device-motion-warning">
              设备端正在主动输出总线舵机帧；应用 TX {{ formatBytes(state.connection.bytesTx) }}，不参与设备动作。请确认现场并使用物理急停/断电。
            </div>
          </div>
          <dl class="info-list">
            <div v-for="info in connectionInfo" :key="info.label">
              <dt>{{ info.label }}</dt>
              <dd class="mono">{{ info.value }}</dd>
            </div>
          </dl>
          <button class="btn sm full-btn" type="button" @click="ui.connectionOpen = true">
            <Cable :size="13" :stroke-width="1.7" />
            配置串口与协议
          </button>
          <p v-if="state.connection.lastError" class="link-error">
            <CircleAlert :size="13" :stroke-width="1.7" />
            {{ state.connection.lastError }}
          </p>
        </section>

        <section class="aside-section">
          <div class="aside-section-head">
            <span class="section-label">DETECTED PORTS</span>
            <button class="icon-btn" type="button" title="刷新端口" aria-label="刷新端口" @click="refresh">
              <RefreshCw :size="13" :stroke-width="1.7" />
            </button>
          </div>
          <div v-if="!bootstrap.ports.length" class="aside-empty">未发现串口设备</div>
          <div v-for="port in bootstrap.ports" :key="port.device" class="port-row" :class="{ active: port.device === state.connection.port }">
            <div class="port-row-head">
              <span class="mono">{{ port.device }}</span>
              <span v-if="port.device === state.connection.port" class="chip green">已连接</span>
            </div>
            <p>{{ port.description || '串行设备' }}</p>
            <span class="mono port-hwid">{{ port.hwid }}</span>
          </div>
        </section>

        <section class="aside-section">
          <div class="aside-section-head">
            <span class="section-label">SAFETY POSTURE</span>
            <ShieldCheck :size="14" :stroke-width="1.6" class="safe-icon" />
          </div>
          <dl class="info-list">
            <div>
              <dt>物理输出</dt>
              <dd :class="{ green: state.safety.physicalOutput }">{{ state.safety.physicalOutput ? '已使能' : '关闭' }}</dd>
            </div>
            <div>
              <dt>软件急停</dt>
              <dd :class="{ red: state.safety.estop }">{{ state.safety.estop ? '已触发' : '未触发' }}</dd>
            </div>
            <div>
              <dt>软件限位</dt>
              <dd>启用 · 六轴</dd>
            </div>
            <div>
              <dt>位姿源</dt>
              <dd>{{ state.safety.syncSource === 'hardware' ? '硬件回传' : '模型估算' }}</dd>
            </div>
          </dl>
          <p class="safety-caption">
            本系统为监督控制层，不替代设备物理急停或安全联锁。接入真实设备前请确认限位与安全距离。
          </p>
        </section>

        <section class="aside-section">
          <div class="aside-section-head">
            <span class="section-label">MACHINE PROFILE</span>
            <Cpu :size="14" :stroke-width="1.6" />
          </div>
          <dl class="info-list">
            <div><dt>参考机型</dt><dd>AXIS A6 · 6R</dd></div>
            <div><dt>底座高度</dt><dd class="mono">{{ geometry.base_height || '—' }} mm</dd></div>
            <div><dt>大臂</dt><dd class="mono">{{ geometry.link_1 || '—' }} mm</dd></div>
            <div><dt>小臂</dt><dd class="mono">{{ geometry.link_2 || '—' }} mm</dd></div>
            <div><dt>工作半径</dt><dd class="mono">≈ 950 mm</dd></div>
            <div><dt>Python</dt><dd class="mono">{{ system.python || '—' }}</dd></div>
          </dl>
        </section>

        <div class="diag-footer">
          <div>
            <Gauge :size="13" :stroke-width="1.6" />
            <span>遥测缓冲 {{ history.samples.length }} 帧</span>
          </div>
          <span class="mono">AXIS / 0.1.0</span>
        </div>
      </div>
    </aside>
  </section>
</template>

<style scoped>
.diagnostics-workspace {
  height: 100%;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) var(--inspector-w);
  background: var(--paper);
}

.diagnostics-main {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.diag-top {
  flex: 0 0 67px;
  min-height: 67px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 0 20px;
  background: var(--panel-raised);
  border-bottom: 1px solid var(--line-strong);
}

.diag-title {
  display: flex;
  align-items: center;
  gap: 11px;
}

.diag-mark {
  width: 3px;
  height: 29px;
  background: var(--green);
}

.diag-title h2 {
  font-size: 17px;
  line-height: 1.1;
  font-weight: 720;
}

.diag-title p {
  margin-top: 4px;
  color: var(--muted);
  font-size: 9.5px;
}

.diag-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.diag-live {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--muted);
  font-size: 9.5px;
  margin-right: 5px;
  white-space: nowrap;
}

.spin {
  animation: spin 900ms linear infinite;
}

.metric-strip {
  flex: 0 0 70px;
  min-height: 70px;
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  border-bottom: 1px solid var(--line-strong);
  background: var(--paper);
}

.metric {
  padding: 13px 14px 10px;
  border-right: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}

.metric:last-child {
  border-right: 0;
}

.metric .micro {
  color: var(--muted-soft);
  font-size: 7.5px;
  letter-spacing: 0.08em;
  white-space: nowrap;
}

.metric b {
  color: var(--ink);
  font-size: 15px;
  font-weight: 500;
  line-height: 1.1;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.metric b.small {
  font-size: 11px;
  line-height: 1.4;
}

.metric b em {
  color: var(--line-strong);
  font-style: normal;
  margin: 0 2px;
}

.metric b small {
  font-size: 8px;
  color: var(--muted);
  margin-left: 2px;
}

.metric b.green {
  color: var(--green);
}

.diag-grid {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr);
  gap: 12px;
  padding: 12px;
}

.diag-panel {
  min-height: 0;
  display: flex;
  flex-direction: column;
  border: 1px solid var(--line);
  background: var(--panel-raised);
}

.diag-panel-head {
  flex: 0 0 51px;
  min-height: 51px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 0 13px;
  border-bottom: 1px solid var(--line);
}

.diag-panel-head .section-label {
  display: block;
  color: var(--muted-soft);
  font-size: 7.5px;
}

.diag-panel-head strong {
  display: block;
  margin-top: 3px;
  font-size: 12px;
  font-weight: 650;
}

.panel-head-meta {
  display: flex;
  align-items: center;
  gap: 9px;
  color: var(--muted-soft);
  font-size: 8px;
}

.panel-head-meta .mono {
  font-size: 7.5px;
}

.legend-note {
  font-family: var(--font-ui);
}

.trace-wrap {
  flex: 1 1 auto;
  min-height: 220px;
  padding: 8px 12px 6px;
}

.chart-panel {
  overflow: hidden;
}

.joint-readout {
  flex: 0 0 auto;
  border-top: 1px solid var(--line-strong);
  padding: 0 12px 7px;
}

.joint-readout-head,
.joint-readout-row {
  display: grid;
  grid-template-columns: minmax(104px, 1.5fr) 0.9fr 0.9fr 0.9fr 1.05fr;
  align-items: center;
  gap: 8px;
}

.joint-readout-head {
  height: 27px;
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 7.5px;
  letter-spacing: 0.03em;
}

.joint-readout-head span:not(:first-child) {
  text-align: right;
}

.joint-readout-row {
  min-height: 26px;
  border-top: 1px solid var(--line);
  color: var(--ink-soft);
  font-size: 8.5px;
}

.joint-readout-row > span:not(:first-child) {
  text-align: right;
  white-space: nowrap;
}

.joint-readout-name {
  display: flex;
  align-items: baseline;
  gap: 6px;
  min-width: 0;
}

.joint-readout-name b {
  min-width: 22px;
  color: var(--ink);
  font-size: 8.5px;
  font-weight: 500;
}

.joint-readout-name small {
  color: var(--muted);
  font-size: 8px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.joint-readout-row .offset {
  color: var(--orange-dark);
}

.terminal-panel {
  overflow: hidden;
}

.terminal-title {
  display: flex;
  align-items: center;
  gap: 9px;
}

.terminal-title > svg {
  color: var(--muted);
}

.terminal-filters {
  display: inline-flex;
  align-items: center;
  gap: 1px;
  border: 1px solid var(--line);
  padding: 2px;
}

.terminal-filters button {
  border: 0;
  background: transparent;
  color: var(--muted);
  height: 21px;
  padding: 0 6px;
  font-size: 8.5px;
}

.terminal-filters button.active {
  background: var(--paper-deep);
  color: var(--ink);
}

.diag-terminal {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--ink);
  margin: 0;
  color: #d6d3c7;
}

.terminal-toolbar {
  flex: 0 0 27px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 0 11px;
  border-bottom: 1px solid #3a3e35;
  font-size: 8px;
  color: #828779;
}

.terminal-link {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.terminal-link .mono {
  font-size: 7.5px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.terminal-write {
  color: #777c6e;
  font-family: var(--font-mono);
  font-size: 7px;
  letter-spacing: 0.05em;
  white-space: nowrap;
}

.terminal-write.enabled {
  color: #e2a27e;
}

.diag-terminal-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 7px 11px;
  font-family: var(--font-mono);
  font-size: 9.2px;
  line-height: 1.58;
  user-select: text;
}

.diag-terminal-empty {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  padding: 12px 0;
  color: #7f8476;
  font-family: var(--font-ui);
  font-size: 9.5px;
  line-height: 1.55;
}

.diag-log-line {
  display: grid;
  grid-template-columns: 55px 37px 53px minmax(0, 1fr);
  gap: 6px;
  min-height: 15px;
  white-space: nowrap;
}

.diag-log-time {
  color: #757a6d;
  font-size: 7.5px;
}

.diag-log-level {
  color: #999d8e;
  font-size: 7px;
}

.diag-log-source {
  color: #7c8173;
  font-size: 7.5px;
}

.diag-log-text {
  color: #afb2a5;
  overflow: hidden;
  text-overflow: ellipsis;
}

.diag-log-line.level-tx .diag-log-level {
  color: #dd8a65;
}

.diag-log-line.level-ok .diag-log-level {
  color: #8cb99b;
}

.diag-log-line.level-warn .diag-log-level,
.diag-log-line.level-warn .diag-log-text {
  color: #d5b77e;
}

.diag-log-line.level-error .diag-log-level,
.diag-log-line.level-error .diag-log-text {
  color: #e09488;
}

.diag-command {
  flex: 0 0 39px;
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 0 8px 0 11px;
  border-top: 1px solid #555a4d;
  background: #22251f;
}

.diag-prompt {
  color: #df825b;
  font-size: 13px;
}

.diag-command-input {
  flex: 1;
  min-width: 0;
  border: 0;
  background: transparent;
  color: #e2ddcf;
  outline: 0;
  font-family: var(--font-mono);
  font-size: 9px;
  padding: 0;
}

.diag-command-input::placeholder {
  color: #a0a497;
}

.diag-send {
  height: 25px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 1px solid #666b5d;
  background: #34382f;
  color: #eee8da;
  font-size: 9px;
  padding: 0 8px;
}

.diag-send:hover:not(:disabled) {
  background: #3b4036;
}

.diag-send:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.diagnostics-aside {
  min-width: 0;
  min-height: 0;
  border-left: 1px solid var(--line-strong);
  background: var(--panel);
  display: flex;
  flex-direction: column;
}

.aside-head {
  flex: 0 0 53px;
  min-height: 53px;
  border-bottom: 1px solid var(--line);
  padding: 0 15px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  background: var(--panel-raised);
}

.aside-head h2 {
  font-size: 14px;
  line-height: 1.1;
  font-weight: 720;
}

.aside-head span {
  display: block;
  margin-top: 4px;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 7.5px;
  letter-spacing: 0.08em;
}

.aside-link-icon {
  color: var(--muted);
}

.aside-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.aside-section {
  padding: 12px 15px 13px;
  border-bottom: 1px solid var(--line);
}

.aside-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 20px;
  margin-bottom: 8px;
}

.aside-section-head .section-label {
  color: var(--muted);
  font-size: 8px;
}

.aside-section-head .safe-icon {
  color: var(--green);
}

.device-ident {
  padding: 9px 10px;
  background: var(--paper);
  border: 1px solid var(--line);
}

.device-port {
  font-size: 16px;
  font-weight: 500;
  letter-spacing: -0.02em;
}

.device-ident p {
  margin-top: 2px;
  color: var(--muted);
  font-size: 9px;
}

.device-ids {
  margin-top: 5px;
  padding-top: 5px;
  border-top: 1px solid var(--line);
  color: var(--muted-soft);
  font-size: 7.5px;
  line-height: 1.35;
}

.device-ids span {
  color: var(--line-strong);
  margin: 0 2px;
}

.chip-inline {
  font-weight: 500;
  color: var(--amber);
}

.device-detected {
  margin-top: 6px;
  color: var(--amber);
  font-size: 8px;
  line-height: 1.5;
  border-top: 1px solid var(--line);
  padding-top: 5px;
}

.device-motion-warning {
  margin-top: 6px;
  color: var(--red);
  font-size: 8px;
  line-height: 1.5;
  border-top: 1px solid #e2bbb4;
  padding-top: 5px;
}

.info-list {
  margin: 9px 0 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.info-list div {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.info-list dt {
  color: var(--muted);
  font-size: 8.5px;
}

.info-list dd {
  margin: 0;
  color: var(--ink-soft);
  font-size: 9px;
  text-align: right;
}

.info-list dd.green {
  color: var(--green);
}

.info-list dd.red {
  color: var(--red);
}

.full-btn {
  width: 100%;
  margin-top: 10px;
}

.link-error {
  display: flex;
  align-items: flex-start;
  gap: 5px;
  margin-top: 7px;
  color: var(--red);
  font-size: 8.5px;
  line-height: 1.45;
}

.aside-empty {
  padding: 10px;
  border: 1px dashed var(--line);
  color: var(--muted);
  font-size: 9.5px;
}

.port-row {
  padding: 8px 9px;
  border: 1px solid var(--line);
  background: var(--panel-raised);
  margin-bottom: 5px;
}

.port-row.active {
  border-color: #c4bca9;
  background: var(--paper);
}

.port-row-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 10px;
  font-weight: 600;
}

.port-row p {
  margin-top: 2px;
  color: var(--muted);
  font-size: 8.5px;
}

.port-hwid {
  display: block;
  margin-top: 4px;
  color: var(--muted-soft);
  font-size: 7px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.port-row .chip {
  height: 17px;
  font-size: 7.5px;
}

.safety-caption {
  margin-top: 9px;
  padding-top: 8px;
  border-top: 1px solid var(--line);
  color: var(--muted);
  font-size: 8.5px;
  line-height: 1.6;
}

.diag-footer {
  padding: 11px 15px 14px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  color: var(--muted-soft);
  font-size: 8px;
}

.diag-footer div {
  display: flex;
  align-items: center;
  gap: 5px;
}

@media (max-width: 1180px) {
  .diagnostics-workspace {
    grid-template-columns: minmax(0, 1fr) 330px;
  }
  .metric {
    padding-left: 10px;
    padding-right: 10px;
  }
  .metric b {
    font-size: 13px;
  }
  .metric b.small {
    font-size: 9.5px;
  }
  .metric-strip {
    grid-template-columns: repeat(4, 1fr);
    flex-basis: auto;
    min-height: 0;
  }
  .metric:nth-child(n + 5) {
    display: none;
  }
  .diag-grid {
    gap: 9px;
    padding: 9px;
  }
}

@media (max-width: 900px) {
  .diagnostics-workspace {
    display: flex;
    flex-direction: column;
    height: auto;
  }
  .diagnostics-main {
    min-height: 700px;
  }
  .diag-grid {
    grid-template-columns: 1fr;
  }
  .chart-panel {
    min-height: 330px;
  }
  .terminal-panel {
    min-height: 320px;
  }
  .diagnostics-aside {
    border-left: 0;
    border-top: 1px solid var(--line-strong);
  }
  .aside-scroll {
    overflow: visible;
  }
}

@media (max-width: 640px) {
  .diag-top {
    padding: 0 12px;
  }
  .diag-title p,
  .diag-live {
    display: none;
  }
  .diag-actions .btn:first-of-type {
    display: none;
  }
  .metric-strip {
    grid-template-columns: repeat(2, 1fr);
  }
  .metric:nth-child(n + 5) {
    display: none;
  }
  .diag-grid {
    padding: 9px;
  }
  .diag-panel-head {
    padding: 0 10px;
  }
  .panel-head-meta {
    display: none;
  }
  .terminal-filters {
    gap: 0;
  }
  .terminal-filters button {
    padding: 0 4px;
    font-size: 8px;
  }
  .diag-aside {
    padding: 0;
  }
  .diag-log-line {
    grid-template-columns: 48px 31px 45px minmax(0, 1fr);
    gap: 4px;
  }
}
</style>
