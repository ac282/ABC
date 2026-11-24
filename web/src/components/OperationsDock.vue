<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import {
  Activity,
  Camera,
  ChevronDown,
  ChevronUp,
  CircleDot,
  Pause,
  Play,
  Plus,
  Route,
  Send,
  Square,
  SquareTerminal,
} from 'lucide-vue-next'
import { useRobot } from '../stores/robot'
import CameraView from './CameraView.vue'
import JointTrace from './JointTrace.vue'

const store = useRobot()
const { state, bootstrap, history, logs, actions, busy, ui, activeProgram, hardwareMode } = store

const command = ref('')
const terminalEl = ref(null)
const commandInput = ref(null)

const isOpen = computed({
  get: () => ui.dockOpen,
  set: (value) => (ui.dockOpen = value),
})

const tabs = [
  { id: 'teach', label: '轨迹示教', icon: Route },
  { id: 'data', label: '实时数据', icon: Activity },
  { id: 'camera', label: '摄像头', icon: Camera },
  { id: 'console', label: '通信终端', icon: SquareTerminal },
]

const activeSteps = computed(() => activeProgram.value?.steps || [])
const programLockedByRun = computed(() => ['running', 'paused'].includes(state.program?.status))
const selectedProgramId = computed({
  get: () => ui.selectedProgramId,
  set: (value) => (ui.selectedProgramId = value),
})

const runStatus = computed(() => {
  if (state.safety.estop) return '急停'
  if (!state.program) return '待命'
  if (state.program.status === 'running') return '运行中'
  if (state.program.status === 'paused') return '已暂停'
  if (state.program.status === 'completed') return '已完成'
  if (state.program.status === 'stopped') return '已停止'
  return '待命'
})

const anyProgramActive = computed(() => ['running', 'paused'].includes(state.program?.status))
const selectedProgramRunning = computed(
  () => state.program?.id === activeProgram.value?.id && state.program?.status === 'running',
)
const selectedProgramPaused = computed(
  () => state.program?.id === activeProgram.value?.id && state.program?.status === 'paused',
)
const anotherProgramActive = computed(
  () => anyProgramActive.value && state.program?.id !== activeProgram.value?.id,
)
const canStart = computed(() => {
  if (!activeProgram.value || !activeSteps.value.length) return false
  if (state.safety.estop) return false
  if (hardwareMode.value && !state.safety.driveEnabled) return false
  return true
})
const runDisabled = computed(() => {
  if (selectedProgramRunning.value || selectedProgramPaused.value) return false
  return !canStart.value || anotherProgramActive.value || !!busy.programRun
})
const activeStepIndex = computed(() => {
  if (state.program?.id !== activeProgram.value?.id) return -1
  if (!['running', 'paused', 'completed', 'stopped'].includes(state.program.status)) return -1
  return state.program.index
})

const consoleDisabledReason = computed(() => {
  if (!state.connection.open) return '仿真模式不产生串口输出'
  if (state.connection.protocol === 'monitor') return '只读监听链路不允许写入'
  if (!state.safety.driveEnabled) return '物理输出未使能'
  return ''
})
const canSend = computed(() => !consoleDisabledReason.value)
const protocolIsWritable = computed(() => state.connection.writable)

function selectProgram(event) {
  ui.selectedProgramId = event.target.value
}

function formatTime(value) {
  if (!value) return '--:--:--'
  return new Date(value).toLocaleTimeString('zh-CN', { hour12: false })
}

function formatBytes(value) {
  const number = Number(value) || 0
  if (number > 1024 * 1024) return (number / 1024 / 1024).toFixed(1) + ' MB'
  if (number > 1024) return (number / 1024).toFixed(1) + ' KB'
  return number + ' B'
}

function statusLabel() {
  if (anotherProgramActive.value) return '其他程序运行中'
  if (state.safety.estop) return '急停锁定'
  if (hardwareMode.value && !state.safety.driveEnabled) return '输出未使能'
  return ''
}

async function recordCurrent() {
  if (!activeProgram.value || busy.saveProgram) return
  const joints = state.joints.map((value) => Number(value.toFixed(2)))
  const baseProgram = activeProgram.value
  const isSample = Boolean(baseProgram.sample)
  const now = new Date().toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
  const timestamp = new Date().toISOString()
  const newStep = {
    id: 'step-' + Date.now().toString(36),
    name: '示教点 ' + (isSample ? 1 : activeSteps.value.length + 1),
    joints,
    speed: Number(state.speed) || 30,
    dwell: 0.4,
    enabled: true,
  }
  const payload = isSample
    ? {
        id: null,
        name: '示教轨迹 ' + now,
        description: '从当前孪生姿态记录的示教轨迹。',
        steps: [newStep],
        sample: false,
      }
    : {
        id: baseProgram.id,
        name: baseProgram.name,
        description: baseProgram.description || '',
        createdAt: baseProgram.createdAt,
        sample: false,
        steps: [...activeSteps.value, newStep],
      }
  const result = await actions.saveProgram(payload)
  if (result) {
    ui.selectedProgramId = result.id
    ui.sequenceHint = '已记录 ' + newStep.name + '。可进入轨迹程序继续编辑。'
    if (!isOpen.value) isOpen.value = true
  }
}

function toggleRun() {
  if (selectedProgramRunning.value) {
    actions.pauseProgram()
    return
  }
  if (selectedProgramPaused.value) {
    actions.resumeProgram()
    return
  }
  if (activeProgram.value) actions.runProgram(activeProgram.value.id)
}

function stopProgram() {
  actions.stopProgram()
}

watch(
  () => ui.dockTab,
  (tab) => {
    if (tab === 'console') {
      nextTick(() => {
        if (terminalEl.value) terminalEl.value.scrollTop = terminalEl.value.scrollHeight
      })
    }
  },
)

watch(
  () => logs.length,
  () => {
    if (ui.dockTab !== 'console' || !isOpen.value) return
    nextTick(() => {
      if (terminalEl.value) terminalEl.value.scrollTop = terminalEl.value.scrollHeight
    })
  },
)

async function sendCommand() {
  const text = command.value.trim()
  if (!text || !canSend.value) return
  const result = await actions.sendConsole(text)
  if (result) {
    command.value = ''
    commandInput.value?.focus()
  }
}

function focusTerminal() {
  if (ui.dockTab !== 'console') ui.dockTab = 'console'
  if (!isOpen.value) isOpen.value = true
  nextTick(() => commandInput.value?.focus())
}
</script>

<template>
  <section class="operations-dock" :class="{ collapsed: !isOpen }" aria-label="操作与诊断区">
    <header class="dock-tabs">
      <div class="dock-tab-list" role="tablist" aria-label="操作面板">
        <button
          v-for="tab in tabs"
          :key="tab.id"
          type="button"
          role="tab"
          class="dock-tab"
          :class="{ active: ui.dockTab === tab.id }"
          :aria-selected="ui.dockTab === tab.id"
          @click="ui.dockTab = tab.id; isOpen = true"
        >
          <component :is="tab.icon" :size="14" :stroke-width="1.7" />
          {{ tab.label }}
          <span v-if="tab.id === 'console'" class="tab-count mono">{{ logs.length }}</span>
        </button>
      </div>

      <div class="dock-head-meta">
        <span class="program-state" :class="state.program?.status || 'idle'">
          <i></i>
          {{ runStatus }}
        </span>
        <span v-if="state.program" class="running-title">{{ state.program.name }}</span>
        <button
          class="icon-btn dock-toggle"
          type="button"
          :title="isOpen ? '收起操作区' : '展开操作区'"
          :aria-label="isOpen ? '收起操作区' : '展开操作区'"
          :aria-expanded="isOpen"
          @click="isOpen = !isOpen"
        >
          <component :is="isOpen ? ChevronDown : ChevronUp" :size="16" :stroke-width="1.7" />
        </button>
      </div>
    </header>

    <div v-if="isOpen" class="dock-body">
      <div v-if="ui.dockTab === 'teach'" class="teach-content">
        <div class="program-picker">
          <span class="micro">PROGRAM</span>
          <select class="select program-select" :value="selectedProgramId" @change="selectProgram">
            <option v-for="program in bootstrap.programs" :key="program.id" :value="program.id">
              {{ program.name }}
            </option>
          </select>
          <div class="program-sub">
            <span>{{ activeSteps.length }} 步</span>
            <span class="dot-sep">·</span>
            <span>{{ activeProgram?.sample ? '示例' : '已保存' }}</span>
          </div>
        </div>

        <div class="step-rail">
          <button
            v-for="(step, index) in activeSteps"
            :key="step.id || index"
            class="step-chip"
            :class="{ active: activeStepIndex === index }"
            type="button"
            :title="step.name + ' · ' + step.speed + '% · 停留 ' + step.dwell + 's'"
            @click="ui.mode = 'sequence'; ui.sequenceHint = '在轨迹程序中编辑步骤 ' + (index + 1)"
          >
            <span class="step-index mono">{{ String(index + 1).padStart(2, '0') }}</span>
            <span class="step-name">{{ step.name }}</span>
            <span class="step-time mono">{{ Number(step.dwell).toFixed(1) }}s</span>
          </button>
          <button
            class="record-chip"
            type="button"
            :disabled="!activeProgram || programLockedByRun"
            :title="activeProgram?.sample ? '将从当前位姿新建一条示教程序' : '将当前位姿追加为步骤'"
            @click="recordCurrent"
          >
            <Plus :size="13" :stroke-width="1.8" />
            记录当前位姿
          </button>
        </div>

        <div class="teach-controls">
          <div class="run-controls">
            <button
              class="run-button"
              type="button"
              :disabled="runDisabled || !!busy.programPause || !!busy.programResume"
              :title="statusLabel() || (selectedProgramRunning ? '暂停程序' : selectedProgramPaused ? '继续程序' : '运行程序')"
              @click="toggleRun"
            >
              <component
                :is="selectedProgramRunning ? Pause : Play"
                :size="15"
                :stroke-width="1.8"
                fill="currentColor"
              />
              {{
                selectedProgramRunning ? '暂停' : selectedProgramPaused ? '继续' : '运行'
              }}
            </button>
            <button
              class="btn sm stop-button"
              type="button"
              :disabled="!anyProgramActive || !!busy.programStop"
              @click="stopProgram"
            >
              <Square :size="11" :stroke-width="1.9" fill="currentColor" />
              停止
            </button>
          </div>
          <button
            class="btn sm edit-link"
            type="button"
            @click="ui.mode = 'sequence'; ui.sequenceHint = '编辑轨迹与步骤参数'"
          >
            编辑轨迹
          </button>
        </div>
      </div>

      <div v-else-if="ui.dockTab === 'data'" class="data-content">
        <div class="dock-chart">
          <JointTrace :samples="history.samples" compact :initial="[0, 1, 2, 3, 4, 5]" />
        </div>
        <div class="dock-data-side">
          <div class="data-stat">
            <span>控制环路</span>
            <b class="mono">{{ state.loopHz.toFixed(1) }}<small>Hz</small></b>
          </div>
          <div class="data-stat">
            <span>姿态源</span>
            <b :class="{ live: state.safety.syncSource === 'hardware' }">
              {{ state.safety.syncSource === 'hardware' ? '硬件回传' : '运动学模型' }}
            </b>
          </div>
          <div class="data-stat">
            <span>RX / TX</span>
            <b class="mono bytes">{{ formatBytes(state.connection.bytesRx) }}<small>/</small>{{ formatBytes(state.connection.bytesTx) }}</b>
          </div>
          <div class="data-live-line">
            <span class="status-dot" :class="state.connection.open ? 'monitor' : 'sim'"></span>
            {{ state.connection.open ? state.connection.port + ' · ' + state.connection.baudrate : '无活动串口' }}
          </div>
        </div>
      </div>

      <div v-else-if="ui.dockTab === 'camera'" class="camera-content">
        <CameraView />
      </div>

      <div v-else class="console-content">
        <div class="console-main">
          <div class="console-toolbar">
            <div class="console-status">
              <span class="status-dot" :class="state.connection.protocol === 'monitor' ? 'monitor' : state.connection.open ? 'live' : 'sim'"></span>
              <span class="mono">
                {{ state.connection.open ? state.connection.port + ' / ' + state.connection.baudrate + ' / ' + state.connection.protocolLabel : 'NO SERIAL LINK' }}
              </span>
            </div>
            <span class="console-mode">{{ protocolIsWritable ? (canSend ? 'TX ENABLED' : 'TX LOCKED') : 'READ ONLY' }}</span>
          </div>
          <div ref="terminalEl" class="terminal-scroll">
            <div v-if="!logs.length" class="terminal-empty">
              暂无串口数据。连接设备后，收发记录会出现在这里。
            </div>
            <div
              v-for="entry in logs.slice(-160)"
              :key="entry.id"
              class="terminal-line"
              :class="'level-' + entry.level"
            >
              <span class="log-time mono">{{ entry.time }}</span>
              <span class="log-level mono">{{ entry.level.toUpperCase() }}</span>
              <span class="log-source">{{ entry.source }}</span>
              <span class="log-message">{{ entry.message }}</span>
            </div>
          </div>
        </div>
        <form class="console-input-row" @submit.prevent="sendCommand">
          <span class="prompt mono">›</span>
          <input
            ref="commandInput"
            v-model="command"
            type="text"
            class="console-input"
            :disabled="!canSend"
            :placeholder="canSend ? '输入要发送的 ASCII 指令，按 Enter 发送' : consoleDisabledReason"
            spellcheck="false"
            autocomplete="off"
            aria-label="串口指令输入"
          />
          <button class="send-btn" type="submit" :disabled="!canSend || !command.trim() || !!busy.console">
            <Send :size="13" :stroke-width="1.8" />
            发送
          </button>
        </form>
      </div>
    </div>
  </section>
</template>

<style scoped>
.operations-dock {
  flex: 0 0 216px;
  height: 216px;
  min-height: 0;
  border-top: 1px solid var(--line-strong);
  background: var(--panel);
  display: flex;
  flex-direction: column;
  transition: height 220ms var(--ease), flex-basis 220ms var(--ease);
  position: relative;
  z-index: 4;
}

.operations-dock.collapsed {
  flex-basis: 42px;
  height: 42px;
}

.dock-tabs {
  flex: 0 0 42px;
  height: 42px;
  display: flex;
  align-items: stretch;
  justify-content: space-between;
  border-bottom: 1px solid var(--line);
  background: var(--panel-raised);
}

.dock-tab-list {
  display: flex;
  align-items: stretch;
  min-width: 0;
}

.dock-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 0;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: var(--muted);
  font-size: 10.5px;
  font-weight: 600;
  padding: 0 14px;
  margin-bottom: -1px;
  transition: color 140ms ease, border-color 140ms ease;
  white-space: nowrap;
}

.dock-tab:hover {
  color: var(--ink);
}

.dock-tab.active {
  color: var(--ink);
  border-bottom-color: var(--orange);
}

.tab-count {
  color: var(--muted-soft);
  font-size: 8px;
  background: var(--paper-deep);
  padding: 1px 4px;
  line-height: 1.3;
}

.dock-head-meta {
  display: flex;
  align-items: center;
  gap: 11px;
  padding-right: 10px;
}

.program-state {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--muted);
  font-size: 9px;
  white-space: nowrap;
}

.program-state i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--muted-soft);
}

.program-state.running {
  color: var(--green);
}

.program-state.running i {
  background: var(--green);
}

.program-state.paused {
  color: var(--amber);
}

.program-state.paused i {
  background: var(--amber);
}

.program-state.completed {
  color: var(--green);
}

.program-state.completed i {
  background: var(--green);
}

.running-title {
  max-width: 160px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--ink-soft);
  font-size: 9.5px;
}

.dock-toggle {
  width: 26px;
  height: 26px;
}

.dock-body {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  padding: 9px 13px 10px;
}

.teach-content {
  height: 100%;
  display: grid;
  grid-template-columns: 172px minmax(0, 1fr) auto;
  gap: 13px;
  align-items: stretch;
}

.program-picker {
  border-right: 1px solid var(--line);
  padding-right: 12px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 4px;
  min-width: 0;
}

.program-picker .micro {
  color: var(--muted-soft);
  font-size: 8px;
}

.program-select {
  width: 100%;
  height: 29px;
  font-size: 11px;
  font-weight: 600;
  padding-left: 7px;
}

.program-sub {
  display: flex;
  align-items: center;
  gap: 5px;
  color: var(--muted);
  font-size: 8.5px;
  white-space: nowrap;
}

.dot-sep {
  color: var(--line-strong);
}

.step-rail {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  overflow-x: auto;
  overflow-y: hidden;
  padding: 3px 1px 5px;
}

.step-chip {
  flex: 0 0 103px;
  height: 70px;
  border: 1px solid var(--line);
  background: var(--panel-raised);
  padding: 7px 7px 6px;
  text-align: left;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 4px;
  position: relative;
  transition: border-color 140ms ease, background 140ms ease;
}

.step-chip:hover {
  border-color: var(--line-strong);
  background: var(--white);
}

.step-chip.active {
  border-color: var(--orange);
  background: #fdf4ef;
}

.step-chip.active::after {
  content: '';
  position: absolute;
  top: -1px;
  left: -1px;
  right: -1px;
  height: 2px;
  background: var(--orange);
}

.step-index {
  color: var(--muted-soft);
  font-size: 8px;
  line-height: 1;
}

.step-name {
  color: var(--ink-soft);
  font-size: 9.5px;
  font-weight: 600;
  line-height: 1.25;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.step-time {
  color: var(--muted-soft);
  font-size: 7.5px;
  line-height: 1;
}

.record-chip {
  flex: 0 0 105px;
  height: 70px;
  border: 1px dashed var(--line-strong);
  background: transparent;
  color: var(--muted);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font-size: 9px;
  font-weight: 550;
  transition: background 140ms ease, color 140ms ease, border-color 140ms ease;
}

.record-chip:hover:not(:disabled) {
  background: var(--paper-deep);
  color: var(--ink);
  border-color: var(--orange);
}

.record-chip:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.teach-controls {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 7px;
  border-left: 1px solid var(--line);
  padding-left: 13px;
}

.run-controls {
  display: flex;
  align-items: stretch;
  gap: 4px;
}

.run-button {
  height: 35px;
  min-width: 76px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid var(--ink);
  background: var(--ink);
  color: var(--panel-raised);
  font-size: 10.5px;
  font-weight: 600;
  transition: background 140ms ease, border-color 140ms ease;
}

.run-button:hover:not(:disabled) {
  background: #30342c;
  border-color: #30342c;
}

.run-button:disabled {
  opacity: 0.38;
  cursor: not-allowed;
}

.stop-button {
  width: 61px;
  padding: 0 6px;
  gap: 4px;
}

.edit-link {
  color: var(--muted);
  background: transparent;
  box-shadow: none;
}

.camera-content {
  flex: 1;
  min-width: 0;
  min-height: 0;
  height: 100%;
  overflow: hidden;
}

.data-content {
  height: 100%;
  min-height: 0;
  display: flex;
  gap: 16px;
  align-items: stretch;
}

.dock-chart {
  flex: 1;
  min-width: 0;
  min-height: 0;
  padding-right: 14px;
  border-right: 1px solid var(--line);
  overflow: hidden;
}

.dock-data-side {
  flex: 0 0 228px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 6px;
}

.data-stat {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  font-size: 9px;
  color: var(--muted);
}

.data-stat b {
  color: var(--ink-soft);
  font-weight: 500;
  font-size: 10px;
}

.data-stat b.live {
  color: var(--green);
}

.data-stat b small {
  color: var(--muted-soft);
  font-size: 8px;
  margin-left: 2px;
}

.data-stat b.bytes {
  font-size: 9px;
}

.data-live-line {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 3px;
  padding-top: 6px;
  border-top: 1px solid var(--line);
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 8px;
}

.console-content {
  /* Fill the dock body including the 9px top / 10px bottom padding that
     the negative margins pull the console across. */
  height: calc(100% + 19px);
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: var(--ink);
  color: #d6d3c7;
  margin: -9px -13px -10px;
}

.console-main {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.console-toolbar {
  flex: 0 0 30px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 12px;
  border-bottom: 1px solid #3a3e35;
}

.console-status {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 8px;
  color: #999d8e;
  white-space: nowrap;
}

.console-mode {
  font-family: var(--font-mono);
  font-size: 7.5px;
  color: #878b7d;
  letter-spacing: 0.04em;
}

.terminal-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 5px 12px 4px;
  font-family: var(--font-mono);
  font-size: 9px;
  line-height: 1.5;
}

.terminal-empty {
  color: #777c6f;
  padding: 12px 0;
  font-family: var(--font-ui);
  font-size: 10px;
}

.terminal-line {
  display: grid;
  grid-template-columns: 56px 39px 59px minmax(0, 1fr);
  gap: 7px;
  align-items: baseline;
  min-height: 15px;
  white-space: nowrap;
}

.log-time {
  color: #757a6d;
  font-size: 8px;
}

.log-level {
  color: #999d8e;
  font-size: 7.5px;
}

.level-error .log-level,
.level-error .log-message {
  color: #e49b90;
}

.level-warn .log-level,
.level-warn .log-message {
  color: #d7b77b;
}

.level-ok .log-level {
  color: #8bbd9b;
}

.level-tx .log-level {
  color: #e68b62;
}

.log-source {
  color: #84897b;
  font-size: 8px;
}

.log-message {
  color: #b4b6a9;
  overflow: hidden;
  text-overflow: ellipsis;
}

.console-input-row {
  flex: 0 0 34px;
  display: flex;
  align-items: center;
  border-top: 1px solid #3a3e35;
  padding: 0 8px 0 12px;
  gap: 7px;
}

.prompt {
  color: #e3784d;
  font-size: 13px;
  line-height: 1;
}

.console-input {
  flex: 1;
  height: 26px;
  border: 0;
  outline: 0;
  background: transparent;
  color: #e7e2d5;
  font-family: var(--font-mono);
  font-size: 9.5px;
  padding: 0;
}

.console-input::placeholder {
  color: #6c7164;
}

.send-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 1px solid #4a4e44;
  background: #2d3129;
  color: #ddd7c9;
  height: 23px;
  padding: 0 7px;
  font-size: 8.5px;
}

.send-btn:hover:not(:disabled) {
  background: #3c4137;
  border-color: #737767;
}

.send-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

@media (max-width: 1180px) {
  .teach-content {
    grid-template-columns: 150px minmax(0, 1fr) auto;
    gap: 10px;
  }
  .step-chip,
  .record-chip {
    flex-basis: 92px;
  }
  .dock-data-side {
    flex-basis: 190px;
  }
  .running-title {
    display: none;
  }
}

@media (max-width: 900px) {
  .operations-dock {
    flex-basis: 206px;
    height: 206px;
  }
  .teach-content {
    grid-template-columns: 150px minmax(0, 1fr);
  }
  .teach-controls {
    flex-direction: row;
    border-left: 0;
    border-top: 1px solid var(--line);
    padding: 7px 0 0;
    grid-column: 1 / -1;
    justify-content: flex-end;
  }
  .program-picker {
    border-right: 0;
  }
}

@media (max-width: 640px) {
  .operations-dock {
    flex-basis: 264px;
    height: 264px;
  }
  .dock-tab {
    padding: 0 9px;
    font-size: 9.5px;
  }
  .dock-head-meta {
    padding-right: 4px;
  }
  .program-state,
  .tab-count {
    display: none;
  }
  .dock-body {
    padding-left: 9px;
    padding-right: 9px;
  }
  .teach-content {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .program-picker {
    flex-direction: row;
    align-items: center;
    gap: 8px;
    padding-right: 0;
  }
  .program-picker .micro,
  .program-sub {
    display: none;
  }
  .program-select {
    width: 170px;
  }
  .step-rail {
    flex: 1;
    min-height: 0;
  }
  .step-chip,
  .record-chip {
    height: 58px;
    flex-basis: 88px;
  }
  .teach-controls {
    display: flex;
    flex-direction: row;
    align-items: center;
    justify-content: space-between;
    border-top: 1px solid var(--line);
    border-left: 0;
    padding: 6px 0 0;
    gap: 8px;
  }
  .teach-controls .run-controls {
    flex: 1;
  }
  .teach-controls .run-button {
    flex: 1;
  }
  .teach-controls .edit-link {
    display: none;
  }
  .dock-data-side {
    flex-basis: 150px;
  }
  .data-content {
    gap: 8px;
  }
  .dock-chart {
    padding-right: 8px;
  }
  .console-content {
    margin: -9px -9px -10px;
  }
}
</style>
