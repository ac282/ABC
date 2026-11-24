<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { CircleAlert, RotateCcw, ShieldAlert } from 'lucide-vue-next'
import { useRobot } from './stores/robot'
import BrandMark from './components/BrandMark.vue'
import AppHeader from './components/AppHeader.vue'
import ToolRail from './components/ToolRail.vue'
import TwinStage from './components/TwinStage.vue'
import ControlPanel from './components/ControlPanel.vue'
import OperationsDock from './components/OperationsDock.vue'
import SequenceWorkspace from './components/SequenceWorkspace.vue'
import DiagnosticsWorkspace from './components/DiagnosticsWorkspace.vue'
import DualWorkspace from './components/DualWorkspace.vue'
import ConnectionDialog from './components/ConnectionDialog.vue'
import HelpDialog from './components/HelpDialog.vue'

const store = useRobot()
const { state, ui, actions, busy, toasts, retryBoot } = store
const resetArmed = ref(false)
let resetTimer = null

const validModes = ['manual', 'dual', 'sequence', 'diagnostics']

function initialMode() {
  const hash = window.location.hash.replace('#', '')
  return validModes.includes(hash) ? hash : 'manual'
}

onMounted(() => {
  ui.mode = initialMode()
  store.init()
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('hashchange', onHashChange)
})

onUnmounted(() => {
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('hashchange', onHashChange)
  window.clearTimeout(resetTimer)
})

function onHashChange() {
  const mode = initialMode()
  if (validModes.includes(mode)) ui.mode = mode
}

watch(
  () => ui.mode,
  (mode) => {
    if (!validModes.includes(mode)) return
    const next = '#' + mode
    if (window.location.hash !== next) window.history.replaceState(null, '', next)
    document.title = mode === 'sequence' ? '轨迹程序 · AXIS A6' : mode === 'diagnostics' ? '系统诊断 · AXIS A6' : 'AXIS A6 · 机械臂操控系统'
  },
)

function requestResetEstop() {
  if (!resetArmed.value) {
    resetArmed.value = true
    window.clearTimeout(resetTimer)
    resetTimer = window.setTimeout(() => (resetArmed.value = false), 5000)
    return
  }
  resetArmed.value = false
  window.clearTimeout(resetTimer)
  actions.resetEstop()
}

function onKeydown(event) {
  if (event.key === 'Escape') {
    resetArmed.value = false
  }
}

const booting = computed(() => !state.ready && !state.bootError)
</script>

<template>
  <div class="app-shell">
    <template v-if="booting">
      <main class="boot-screen" aria-live="polite">
        <div class="boot-brand">
          <BrandMark style="width: 40px; height: 40px" />
          <div>
            <div class="brand-name">AXIS A6</div>
            <div class="boot-sub">六轴机械臂操控系统</div>
          </div>
        </div>
        <div class="boot-bar" aria-hidden="true"></div>
        <div class="boot-status">
          <span class="status-dot monitor"></span>
          建立本地控制链路
        </div>
        <div class="boot-spec mono">CONTROL SERVICE · LOCALHOST:8765</div>
      </main>
    </template>

    <template v-else-if="state.bootError && !state.ready">
      <main class="boot-screen">
        <div class="boot-brand">
          <BrandMark style="width: 40px; height: 40px" />
          <div>
            <div class="brand-name">AXIS A6</div>
            <div class="boot-sub">六轴机械臂操控系统</div>
          </div>
        </div>
        <div class="boot-error" role="alert">
          <CircleAlert :size="22" :stroke-width="1.5" />
          <strong>控制服务未响应</strong>
          <p>{{ state.bootError }}</p>
          <p>
            在项目目录启动后端：<code>.\.venv\Scripts\python.exe -m uvicorn server.main:app --port 8765</code>，
            或双击 <code>启动系统.bat</code>。
          </p>
          <button class="btn primary" type="button" :class="{ loading: busy.boot }" @click="retryBoot">重试连接</button>
        </div>
      </main>
    </template>

    <template v-else>
      <AppHeader />

      <div v-if="state.safety.estop" class="alert-banner" role="alert" aria-live="assertive">
        <ShieldAlert :size="17" :stroke-width="1.8" />
        <span><strong>急停锁定</strong> · 运动目标已冻结，物理输出已关闭。请排除危险后复位。</span>
        <span class="banner-spacer"></span>
        <button class="btn sm" type="button" :disabled="!!busy.estopReset" @click="requestResetEstop">
          <RotateCcw :size="13" :stroke-width="1.8" />
          {{ resetArmed ? '确认复位急停' : '复位急停' }}
        </button>
      </div>

      <div class="app-body">
        <ToolRail />
        <main class="workspace">
          <div v-if="ui.mode === 'manual'" class="manual-layout">
            <div class="manual-center">
              <div class="twin-slot">
                <TwinStage />
                <div
                  id="stage-camera-slot"
                  v-show="ui.dockTab === 'camera'"
                  class="stage-camera-slot"
                  aria-live="polite"
                >
                  <span class="stage-camera-placeholder">接入摄像头后，画面显示在这里</span>
                </div>
              </div>
              <OperationsDock />
            </div>
            <ControlPanel />
          </div>
          <DualWorkspace v-else-if="ui.mode === 'dual'" />
      <SequenceWorkspace v-else-if="ui.mode === 'sequence'" />
          <DiagnosticsWorkspace v-else />
        </main>
      </div>
    </template>

    <ConnectionDialog />
    <HelpDialog />

    <div class="toast-stack" aria-live="polite" aria-atomic="false">
      <div v-for="toast in toasts" :key="toast.id" class="toast" :class="toast.type" role="status">
        {{ toast.message }}
      </div>
    </div>
  </div>
</template>

<style scoped>
.boot-screen {
  flex: 1;
  min-height: 100dvh;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 18px;
  background: var(--paper);
}

.boot-brand {
  display: flex;
  align-items: center;
  gap: 14px;
}

.boot-brand .brand-name {
  font-size: 20px;
  font-weight: 780;
  letter-spacing: 0.22em;
  line-height: 1;
}

.boot-sub {
  margin-top: 6px;
  color: var(--muted);
  font-size: 10px;
  letter-spacing: 0.04em;
}

.boot-spec {
  color: var(--muted-soft);
  font-size: 8px;
  letter-spacing: 0.08em;
}

.manual-layout {
  height: 100%;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) var(--inspector-w);
}

.manual-center {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.twin-slot {
  position: relative;
  flex: 1;
  min-height: 0;
}

.stage-camera-slot {
  position: absolute;
  inset: 0;
  z-index: 30;
  display: flex;
  align-items: stretch;
  justify-content: stretch;
  overflow: hidden;
  background: #0f110d;
}

.stage-camera-placeholder {
  position: absolute;
  z-index: 0;
  color: #8f9787;
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.04em;
  pointer-events: none;
}

.workspace {
  overflow: hidden;
}

@media (max-width: 900px) {
  .app-shell {
    min-height: 100dvh;
  }
  .manual-layout {
    display: flex;
    flex-direction: column;
    height: auto;
  }
  .manual-center {
    display: flex;
    flex-direction: column;
  }
  .twin-slot {
    flex: 0 0 auto;
    height: 470px;
  }
  .workspace {
    overflow: visible;
  }
}

@media (max-width: 640px) {
  .twin-slot {
    height: 390px;
  }
  .alert-banner {
    padding: 8px 10px;
    gap: 7px;
    font-size: 9.5px;
    line-height: 1.4;
  }
  .alert-banner .btn {
    flex: 0 0 auto;
    font-size: 9px;
    padding: 0 7px;
  }
}
</style>
