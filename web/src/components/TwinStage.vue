<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Camera, Crosshair, Grid3X3, LocateFixed, Route } from 'lucide-vue-next'
import { ArmScene } from '../three/armScene'
import { useRobot } from '../stores/robot'

const store = useRobot()
const { state, linkTone, syncLabel } = store

const shell = ref(null)
const canvas = ref(null)
const markers = ref([])
const showGrid = ref(true)
const showTrail = ref(true)
const showMarkers = ref(true)
const activeView = ref('iso')
const sceneReady = ref(false)
const sceneError = ref('')
let scene = null

const views = [
  { id: 'iso', label: '等轴', title: '等轴测视图' },
  { id: 'front', label: '正视', title: '前视图' },
  { id: 'side', label: '侧视', title: '侧视图' },
  { id: 'top', label: '俯视', title: '俯视图' },
]

const stageState = computed(() => {
  if (state.safety.estop) return { text: '急停锁定', tone: 'danger' }
  if (state.connection.mode === 'hardware') {
    return state.safety.physicalOutput
      ? { text: '硬件输出', tone: 'live' }
      : { text: '输出待命', tone: 'warn' }
  }
  if (state.connection.mode === 'monitor') return { text: '只读监听', tone: 'warn' }
  return { text: '仿真运行', tone: 'sim' }
})

const linkHint = computed(() => {
  if (state.safety.estop) return '急停锁定 · 运动目标已冻结'
  if (state.connection.mode === 'hardware' && state.safety.physicalOutput) {
    return '物理输出已使能 · 保持现场安全距离'
  }
  if (state.connection.mode === 'hardware') return '物理输出关闭 · 动作不会下发至机械臂'
  if (state.connection.mode === 'monitor') return '只读链路 · 动作仅驱动数字孪生'
  return '无硬件链路 · 使用运动学模型仿真'
})

const targetDelta = computed(() => {
  const pose = state.pose
  const target = state.targetPose
  if (!pose || !target) return 0
  return Math.sqrt(
    Math.pow((pose.x || 0) - (target.x || 0), 2) +
      Math.pow((pose.y || 0) - (target.y || 0), 2) +
      Math.pow((pose.z || 0) - (target.z || 0), 2),
  )
})

const markerLabels = computed(() =>
  markers.value
    .filter((marker) => ['J1', 'J2', 'J3', 'J6'].includes(marker.id) && marker.visible)
    .map((marker) => ({
      ...marker,
      label: marker.id,
      detail: marker.id === 'TCP' ? '工具中心' : state.limits.jointLabels[Number(marker.id.slice(1)) - 1],
    })),
)

function setView(id) {
  activeView.value = id
  scene?.setView(id)
}

function toggleGrid() {
  showGrid.value = !showGrid.value
  scene?.setGridVisible(showGrid.value)
}

function toggleTrail() {
  showTrail.value = !showTrail.value
  scene?.setTrailVisible(showTrail.value)
}

onMounted(() => {
  if (!canvas.value) return
  try {
    scene = new ArmScene(canvas.value, {
      onMarkers: (next) => {
        markers.value = next
      },
      onReady: () => {
        sceneReady.value = true
      },
    })
    scene.snapTo(state.joints)
    scene.updateJoints(state.joints, state.targets, Number(state.busServos?.lastTimeMs || 800))
    scene.updateGripper(
      Number(state.gripper?.position ?? 68),
      Number(state.gripper?.target ?? 68),
      Number(state.busServos?.lastTimeMs || 800),
    )
    scene.setGridVisible(showGrid.value)
    scene.setTrailVisible(showTrail.value)
  } catch (error) {
    sceneError.value = error?.message || 'WebGL 渲染器初始化失败'
    console.error(error)
  }
})

watch(
  () => [...state.joints],
  (joints) => {
    scene?.updateJoints(joints, state.targets, Number(state.busServos?.lastTimeMs || 800))
  },
)

watch(
  () => [...state.targets],
  (targets) => {
    scene?.updateJoints(state.joints, targets, Number(state.busServos?.lastTimeMs || 800))
  },
)

watch(
  () => [state.gripper?.position, state.gripper?.target],
  ([position, target]) => {
    scene?.updateGripper(
      Number(position ?? 0),
      Number(target ?? 0),
      Number(state.busServos?.lastTimeMs || 800),
    )
  },
)

onBeforeUnmount(() => {
  scene?.dispose()
  scene = null
})
</script>

<template>
  <section class="twin-stage" aria-label="六轴机械臂数字孪生视图">
    <div class="stage-toolbar">
      <div class="stage-ident">
        <span class="live-rule" aria-hidden="true"></span>
        <h2>数字孪生</h2>
        <span class="stage-serial mono">A6-02</span>
        <span class="stage-state" :class="stageState.tone">
          <i></i>
          {{ stageState.text }}
        </span>
      </div>

      <div class="stage-toolbar-actions">
        <div class="view-switch" role="group" aria-label="相机视图">
          <button
            v-for="view in views"
            :key="view.id"
            type="button"
            :class="{ active: activeView === view.id }"
            :title="view.title"
            @click="setView(view.id)"
          >
            {{ view.label }}
          </button>
        </div>
        <span class="toolbar-rule"></span>
        <button
          class="stage-icon-btn"
          type="button"
          :class="{ active: showGrid }"
          :aria-pressed="showGrid"
          aria-label="显示网格"
          title="显示网格"
          @click="toggleGrid"
        >
          <Grid3X3 :size="15" :stroke-width="1.6" />
        </button>
        <button
          class="stage-icon-btn"
          type="button"
          :class="{ active: showTrail }"
          :aria-pressed="showTrail"
          aria-label="显示末端轨迹"
          title="显示末端轨迹"
          @click="toggleTrail"
        >
          <Route :size="15" :stroke-width="1.6" />
        </button>
        <button
          class="stage-icon-btn"
          type="button"
          :class="{ active: showMarkers }"
          :aria-pressed="showMarkers"
          aria-label="显示关节标记"
          title="显示关节标记"
          @click="showMarkers = !showMarkers"
        >
          <Crosshair :size="15" :stroke-width="1.6" />
        </button>
        <button class="stage-icon-btn" type="button" aria-label="复位视图" title="复位视图" @click="setView('iso')">
          <LocateFixed :size="15" :stroke-width="1.6" />
        </button>
      </div>
    </div>

    <div ref="shell" class="stage-canvas-shell">
      <canvas ref="canvas" class="stage-canvas" aria-label="机械臂三维实时姿态"></canvas>

      <div v-if="!sceneReady && !sceneError" class="stage-initializing">
        <span class="init-line"></span>
        <span class="micro">INITIALIZING TWIN</span>
      </div>

      <div v-if="sceneError" class="stage-fallback">
        <Camera :size="22" :stroke-width="1.3" />
        <strong>三维视图不可用</strong>
        <p>{{ sceneError }}。请启用浏览器硬件加速后重新加载。</p>
      </div>

      <div class="stage-corners" aria-hidden="true">
        <i class="corner tl"></i><i class="corner tr"></i><i class="corner bl"></i><i class="corner br"></i>
      </div>

      <div class="stage-sync-readout">
        <div class="sync-item">
          <span>姿态源</span>
          <b :class="{ hardware: state.safety.syncSource === 'hardware' }">{{ syncLabel }}</b>
        </div>
        <div class="sync-divider"></div>
        <div class="sync-item">
          <span>物理输出</span>
          <b :class="{ live: state.safety.physicalOutput }">
            {{ state.safety.physicalOutput ? '已使能' : state.connection.open ? '关闭' : '仿真' }}
          </b>
        </div>
        <div class="sync-divider"></div>
        <div class="sync-item">
          <span>环路</span>
          <b class="mono">{{ state.loopHz.toFixed(1) }}<small>Hz</small></b>
        </div>
      </div>

      <div class="stage-link-hint" :class="stageState.tone">
        <span class="hint-dot"></span>
        {{ linkHint }}
      </div>

      <div
        v-for="marker in markerLabels"
        v-show="showMarkers && marker.visible"
        :key="marker.id"
        class="joint-marker"
        :class="{ tcp: marker.id === 'TCP' }"
        :style="{ left: marker.x + 'px', top: marker.y + 'px' }"
        :title="marker.detail"
      >
        <i></i>
        <span class="marker-code mono">{{ marker.label }}</span>
        <span class="marker-detail">{{ marker.detail }}</span>
      </div>

      <div class="stage-pose">
        <div class="pose-head">
          <span class="micro">TCP · BASE FRAME</span>
          <span class="delta" :class="{ moving: targetDelta > 1 }">
            Δ {{ targetDelta.toFixed(1) }} mm
          </span>
        </div>
        <div class="pose-axes">
          <div class="pose-axis">
            <span class="axis-letter">X</span>
            <strong class="mono">{{ state.pose.x.toFixed(1) }}</strong>
            <span class="axis-unit">mm</span>
          </div>
          <div class="pose-axis">
            <span class="axis-letter">Y</span>
            <strong class="mono">{{ state.pose.y.toFixed(1) }}</strong>
            <span class="axis-unit">mm</span>
          </div>
          <div class="pose-axis">
            <span class="axis-letter">Z</span>
            <strong class="mono">{{ state.pose.z.toFixed(1) }}</strong>
            <span class="axis-unit">mm</span>
          </div>
        </div>
        <div class="pose-angles mono">
          <span><i>RX</i>{{ state.pose.rx.toFixed(1) }}°</span>
          <span><i>RY</i>{{ state.pose.ry.toFixed(1) }}°</span>
          <span><i>RZ</i>{{ state.pose.rz.toFixed(1) }}°</span>
        </div>
      </div>

      <div class="stage-axis-block">
        <svg viewBox="0 0 74 74" class="axis-gizmo" aria-hidden="true">
          <circle cx="37" cy="37" r="27" fill="none" stroke="#3b3f36" stroke-width="1" />
          <line x1="37" y1="37" x2="37" y2="9" stroke="#efeadd" stroke-width="1.25" />
          <line x1="37" y1="37" x2="62" y2="51" stroke="#e65420" stroke-width="1.25" />
          <line x1="37" y1="37" x2="12" y2="51" stroke="#7b8073" stroke-width="1.25" />
          <circle cx="37" cy="37" r="2.5" fill="#efeadd" />
          <text x="39" y="15" fill="#efeadd" font-size="9" font-family="IBM Plex Mono, monospace">Y</text>
          <text x="60" y="60" fill="#e65420" font-size="9" font-family="IBM Plex Mono, monospace">X</text>
          <text x="5" y="60" fill="#7b8073" font-size="9" font-family="IBM Plex Mono, monospace">Z</text>
        </svg>
        <div class="speed-readout">
          <span class="micro">SPD</span>
          <b class="mono">{{ state.speed.toFixed(0) }}<small>%</small></b>
        </div>
        <div class="grip-readout">
          <span class="micro">GRIP</span>
          <b class="mono">{{ Number(state.gripper?.position ?? 0).toFixed(0) }}<small>%</small></b>
        </div>
      </div>

      <div class="stage-ruler" aria-hidden="true">
        <span v-for="n in 12" :key="n" :class="{ major: n % 3 === 0 }"></span>
      </div>
    </div>
  </section>
</template>

<style scoped>
.twin-stage {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--stage);
  color: var(--stage-text);
  overflow: hidden;
  position: relative;
}

.stage-toolbar {
  flex: 0 0 45px;
  min-height: 45px;
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 0 14px 0 16px;
  border-bottom: 1px solid #34372f;
  background: #191c18;
  position: relative;
  z-index: 3;
}

.stage-ident {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.live-rule {
  width: 3px;
  height: 16px;
  background: var(--orange);
  display: inline-block;
}

.stage-ident h2 {
  font-family: var(--font-ui);
  font-size: 13px;
  line-height: 1;
  font-weight: 650;
  letter-spacing: 0.04em;
  white-space: nowrap;
}

.stage-serial {
  font-size: 9.5px;
  color: var(--stage-muted);
  letter-spacing: 0.06em;
  margin-left: 2px;
  padding-left: 9px;
  border-left: 1px solid #3d4138;
}

.stage-state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 20px;
  border: 1px solid #41453b;
  padding: 0 7px;
  color: var(--stage-muted);
  font-size: 9.5px;
  font-weight: 550;
  white-space: nowrap;
}

.stage-state i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--stage-muted);
}

.stage-state.live {
  color: #b7d2bf;
  border-color: #3f5847;
}

.stage-state.live i {
  background: #7eb08d;
}

.stage-state.warn {
  color: #dfc28d;
  border-color: #51472f;
}

.stage-state.warn i {
  background: #cfa458;
}

.stage-state.danger {
  color: #f3aaa2;
  border-color: #653631;
}

.stage-state.danger i {
  background: #ed7668;
}

.stage-state.sim {
  color: #b8b9ad;
}

.stage-toolbar-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-left: auto;
}

.view-switch {
  display: inline-flex;
  align-items: center;
  border: 1px solid #3b3f36;
  background: #20231e;
  height: 27px;
  padding: 2px;
  gap: 1px;
}

.view-switch button {
  border: 0;
  background: transparent;
  color: #a7aa9d;
  height: 21px;
  padding: 0 8px;
  font-size: 10px;
  line-height: 1;
  transition: background 140ms ease, color 140ms ease;
}

.view-switch button:hover {
  color: var(--stage-text);
}

.view-switch button.active {
  background: #3a3e35;
  color: #f0eadc;
}

.stage-icon-btn {
  width: 27px;
  height: 27px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid transparent;
  background: transparent;
  color: #85897c;
  transition: background 140ms ease, color 140ms ease, border-color 140ms ease;
}

.stage-icon-btn:hover {
  color: var(--stage-text);
  background: #292d26;
}

.stage-icon-btn.active {
  border-color: #484c41;
  color: #ddd6c7;
  background: #252820;
}

.toolbar-rule {
  width: 1px;
  height: 19px;
  background: #3a3e35;
  margin: 0 3px;
}

.stage-canvas-shell {
  flex: 1;
  min-height: 0;
  position: relative;
  overflow: hidden;
  background: var(--stage);
}

.stage-canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  display: block;
  cursor: grab;
}

.stage-canvas:active {
  cursor: grabbing;
}

.stage-initializing {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 11px;
  color: #7d8175;
  background: var(--stage);
  z-index: 2;
}

.init-line {
  width: 110px;
  height: 1px;
  background: #3a3e34;
  position: relative;
  overflow: hidden;
}

.init-line::after {
  content: '';
  position: absolute;
  inset: 0;
  width: 30%;
  background: var(--orange);
  animation: init-scan 1.1s ease-in-out infinite;
}

.stage-fallback {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 30px;
  background: var(--stage);
  color: var(--stage-muted);
  z-index: 2;
  text-align: center;
  font-size: 11px;
}

.stage-fallback strong {
  color: var(--stage-text);
  font-size: 13px;
}

.stage-fallback p {
  max-width: 320px;
  line-height: 1.6;
}

.stage-corners .corner {
  position: absolute;
  width: 13px;
  height: 13px;
  border-color: #585c4f;
  border-style: solid;
  pointer-events: none;
  opacity: 0.65;
}

.corner.tl {
  left: 12px;
  top: 12px;
  border-width: 1px 0 0 1px;
}

.corner.tr {
  right: 12px;
  top: 12px;
  border-width: 1px 1px 0 0;
}

.corner.bl {
  left: 12px;
  bottom: 12px;
  border-width: 0 0 1px 1px;
}

.corner.br {
  right: 12px;
  bottom: 12px;
  border-width: 0 1px 1px 0;
}

.stage-sync-readout {
  position: absolute;
  top: 16px;
  right: 17px;
  display: flex;
  align-items: stretch;
  gap: 10px;
  padding: 7px 9px;
  background: rgba(24, 27, 23, 0.88);
  border: 1px solid #393d34;
  color: #979b8d;
  pointer-events: none;
}

.sync-item {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 57px;
}

.sync-item span {
  font-size: 9px;
  letter-spacing: 0.04em;
  color: #a8ab9e;
}

.sync-item b {
  font-size: 10.5px;
  font-weight: 500;
  color: #d9d3c5;
  white-space: nowrap;
}

.sync-item b.live {
  color: #9bc2a8;
}

.sync-item b.hardware {
  color: #9bc2a8;
}

.sync-item b small {
  color: #9da194;
  font-size: 8.5px;
  margin-left: 2px;
}

.sync-divider {
  width: 1px;
  background: #393d34;
}

.stage-link-hint {
  position: absolute;
  top: 18px;
  left: 18px;
  display: flex;
  align-items: center;
  gap: 7px;
  max-width: calc(100% - 290px);
  color: #a6aa9c;
  font-size: 10px;
  line-height: 1.45;
  padding: 3px 0;
  text-shadow: 0 1px 8px rgba(20, 22, 19, 0.9);
  pointer-events: none;
}

.hint-dot {
  width: 5px;
  height: 5px;
  background: #777b6f;
  border-radius: 50%;
  flex: 0 0 5px;
}

.stage-link-hint.live .hint-dot {
  background: #82b592;
}

.stage-link-hint.warn .hint-dot {
  background: #d3a859;
}

.stage-link-hint.danger .hint-dot {
  background: #e9796c;
}

.joint-marker {
  position: absolute;
  display: flex;
  align-items: center;
  gap: 5px;
  transform: translate(-5px, -50%);
  pointer-events: none;
  z-index: 2;
  opacity: 0.9;
}

.joint-marker i {
  width: 5px;
  height: 5px;
  border: 1px solid #d7d0c1;
  background: #2a2d26;
  display: block;
  flex: 0 0 5px;
}

.joint-marker .marker-code {
  color: #c5c0b3;
  font-size: 9px;
  letter-spacing: 0.04em;
  line-height: 1;
  text-shadow: 0 1px 5px rgba(12, 14, 11, 0.95);
}

.joint-marker .marker-detail {
  display: none;
  color: #b1b4a5;
  font-size: 8.5px;
  white-space: nowrap;
  background: #1b1e1a;
  padding: 2px 4px;
  border: 1px solid #3b3e36;
}

.joint-marker:hover .marker-detail {
  display: inline-block;
}

.joint-marker.tcp {
  transform: translate(-50%, -50%);
  gap: 6px;
}

.joint-marker.tcp i {
  width: 7px;
  height: 7px;
  flex-basis: 7px;
  border-color: var(--orange);
  background: var(--orange);
}

.joint-marker.tcp .marker-code {
  color: var(--orange);
  font-size: 9px;
}

.stage-pose {
  position: absolute;
  left: 16px;
  bottom: 16px;
  width: 278px;
  padding: 10px 11px 9px;
  background: rgba(24, 27, 23, 0.9);
  border: 1px solid #3b3f36;
  color: #aaa99d;
  box-shadow: 0 8px 24px rgba(10, 12, 10, 0.2);
}

.pose-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 7px;
  border-bottom: 1px solid #34382f;
}

.pose-head .micro {
  color: #9da194;
  font-size: 9px;
  letter-spacing: 0.1em;
}

.delta {
  color: #a1a598;
  font-family: var(--font-mono);
  font-size: 9px;
}

.delta.moving {
  color: #d8a465;
}

.pose-axes {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  padding-top: 7px;
}

.pose-axis {
  display: flex;
  align-items: baseline;
  gap: 5px;
  min-width: 0;
}

.axis-letter {
  font-family: var(--font-mono);
  font-size: 9.5px;
  color: #a6aa9b;
}

.pose-axis:nth-child(1) .axis-letter {
  color: #e3845d;
}

.pose-axis strong {
  color: #f1ebdf;
  font-size: 13px;
  font-weight: 500;
  letter-spacing: -0.02em;
  white-space: nowrap;
}

.axis-unit {
  color: #969a8c;
  font-size: 8.5px;
  margin-left: -2px;
}

.pose-angles {
  display: flex;
  align-items: center;
  gap: 11px;
  margin-top: 7px;
  color: #a3a698;
  font-size: 9px;
  letter-spacing: 0.01em;
}

.pose-angles span {
  display: flex;
  align-items: baseline;
  gap: 3px;
}

.pose-angles i {
  color: #8b8f82;
  font-style: normal;
  font-size: 8px;
}

.stage-axis-block {
  position: absolute;
  right: 16px;
  bottom: 16px;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 5px;
}

.axis-gizmo {
  width: 66px;
  height: 66px;
  display: block;
  opacity: 0.9;
}

.speed-readout,
.grip-readout {
  display: flex;
  align-items: baseline;
  gap: 5px;
  color: #7f8377;
  border-top: 1px solid #34382f;
  padding-top: 5px;
  min-width: 60px;
  justify-content: flex-end;
}

.grip-readout {
  color: #a3a698;
  border-top: 0;
  padding-top: 1px;
}

.speed-readout .micro,
.grip-readout .micro {
  font-size: 8.5px;
  color: #a3a698;
}

.speed-readout b,
.grip-readout b {
  color: #d7d0c2;
  font-size: 12px;
  font-weight: 500;
}

.speed-readout b small,
.grip-readout b small {
  color: #929688;
  font-size: 8.5px;
  margin-left: 1px;
}

.stage-ruler {
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
  padding: 4px 0 4px 7px;
  opacity: 0.52;
  pointer-events: none;
}

.stage-ruler span {
  width: 5px;
  height: 1px;
  background: #6b7063;
  display: block;
}

.stage-ruler span.major {
  width: 10px;
  background: #a6a696;
}

@keyframes init-scan {
  0% {
    transform: translateX(-110%);
  }
  100% {
    transform: translateX(360%);
  }
}

@media (max-width: 1180px) {
  .stage-link-hint {
    max-width: calc(100% - 240px);
    font-size: 9px;
  }

  .stage-pose {
    width: 248px;
  }

  .pose-axis strong {
    font-size: 11px;
  }
}

@media (max-width: 900px) {
  .twin-stage {
    min-height: 390px;
  }
  .stage-sync-readout {
    top: 13px;
    right: 13px;
  }
  .stage-link-hint {
    top: 13px;
    left: 14px;
    max-width: calc(100% - 225px);
  }
  .stage-pose {
    left: 14px;
    bottom: 14px;
    width: 250px;
  }
  .stage-axis-block {
    right: 14px;
    bottom: 14px;
  }
}

@media (max-width: 640px) {
  .stage-toolbar {
    padding: 0 10px;
    gap: 8px;
  }
  .stage-serial,
  .stage-state,
  .view-switch,
  .toolbar-rule {
    display: none;
  }
  .stage-toolbar-actions {
    gap: 2px;
  }
  .stage-link-hint {
    display: none;
  }
  .stage-sync-readout {
    display: none;
  }
  .joint-marker .marker-code {
    font-size: 8px;
  }
  .stage-pose {
    top: 14px;
    bottom: auto;
    left: 14px;
    width: 214px;
    padding: 9px;
  }
  .pose-axis strong {
    font-size: 12px;
  }
  .stage-axis-block {
    display: none;
  }
}
</style>
