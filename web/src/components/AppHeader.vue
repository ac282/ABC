<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { OctagonX, Usb } from 'lucide-vue-next'
import { useRobot } from '../stores/robot'
import BrandMark from './BrandMark.vue'

const store = useRobot()
const { state, actions, busy, linkTone, ui } = store

const now = ref(new Date())
let timer = null
onMounted(() => {
  timer = window.setInterval(() => {
    now.value = new Date()
  }, 1000)
})
onUnmounted(() => window.clearInterval(timer))

const timeText = computed(() =>
  new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(now.value),
)
const dateText = computed(() =>
  new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    month: '2-digit',
    day: '2-digit',
  }).format(now.value),
)

const modeTitle = computed(() => {
  if (ui.mode === 'sequence') return '轨迹编程'
  if (ui.mode === 'diagnostics') return '系统诊断'
  return '手动操控'
})

const modeCaption = computed(() => {
  if (ui.mode === 'sequence') return 'SEQUENCE'
  if (ui.mode === 'diagnostics') return 'DIAGNOSTICS'
  return 'MANUAL'
})

const pillPrimary = computed(() => {
  if (state.connection.open) return state.connection.port
  return '仿真模式'
})

const pillSecondary = computed(() => {
  if (!state.connection.open) return '未连接'
  if (state.connection.mode === 'monitor') return '只读链路'
  if (state.safety.physicalOutput) return '输出已使能'
  return '待使能'
})

const estopDisabled = computed(() => state.safety.estop || busy.estop)
</script>

<template>
  <header class="app-header">
    <div class="brand">
      <BrandMark />
      <div class="brand-copy">
        <div class="brand-name">AXIS A6</div>
        <div class="brand-sub"><i></i>六轴机械臂操控系统</div>
      </div>
    </div>

    <div class="header-context">
      <div class="context-path">
        <b>CELL 07</b>
        <span class="context-slash">/</span>
        <span>A6 数字孪生</span>
        <span class="context-slash">/</span>
        <span class="current-mode">{{ modeTitle }}</span>
        <span class="context-slash">/</span>
        <span class="mono" style="font-size: 9px; letter-spacing: 0.06em">{{ modeCaption }}</span>
      </div>
      <div class="context-note">
        <span class="ws-state" :class="{ offline: !state.wsConnected }">
          <i></i>
          {{ state.wsConnected ? '遥测在线' : '遥测重连' }}
        </span>
        <span class="mono" style="color: var(--line-strong)">|</span>
        <span>环路 <span class="mono">{{ state.loopHz.toFixed(1) }}</span> Hz</span>
      </div>
    </div>

    <div class="header-actions">
      <button
        class="device-pill"
        type="button"
        :title="state.connection.open ? '查看设备链路' : '配置设备链路'"
        @click="ui.connectionOpen = true"
      >
        <Usb :size="14" :stroke-width="1.7" />
        <span class="status-dot" :class="linkTone"></span>
        <span class="pill-label mono">{{ pillPrimary }}</span>
        <span class="pill-sub">· {{ pillSecondary }}</span>
      </button>

      <div class="header-clock" aria-label="当前时间">
        <b>{{ timeText }}</b>
        <span>{{ dateText }} · CST</span>
      </div>

      <button
        class="estop-button"
        :class="{ 'is-active': state.safety.estop }"
        type="button"
        :disabled="estopDisabled"
        :aria-label="state.safety.estop ? '急停已触发' : '触发急停，立即停止运动'"
        @click="actions.estop"
      >
        <OctagonX :size="17" :stroke-width="1.8" />
        <span class="estop-label">
          <span>E-STOP</span>
          {{ state.safety.estop ? '急停锁定' : '急停' }}
        </span>
      </button>
    </div>
  </header>
</template>

<style scoped>
.current-mode {
  color: var(--ink);
  font-weight: 600;
}
</style>
