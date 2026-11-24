<script setup>
import { computed, ref, watch } from 'vue'
import {
  ArrowDownToLine,
  Cable,
  ChevronRight,
  ChevronsLeftRight,
  ChevronsRightLeft,
  Grip,
  Minus,
  Move3d,
  Plus,
  Power,
  PowerOff,
  Rotate3d,
  ShieldAlert,
  SlidersHorizontal,
  Square,
} from 'lucide-vue-next'
import { useRobot } from '../stores/robot'

const store = useRobot()
const { state, actions, busy, canCommand, hardwareMode, ui } = store

const activeTab = computed({
  get: () => ui.activeTab,
  set: (value) => {
    ui.activeTab = value
    if (value === 'cartesian') syncCartesian()
    if (value === 'gripper') syncGripper()
  },
})

const localTargets = ref([...state.targets])
const busPulses = ref([...(state.busServos?.pulses || [1500, 1500, 1500, 1500, 1500, 1500])])
const busDragging = ref(false)
const cartForm = ref({ ...state.targetPose })
const cartDirty = ref(false)
const speedLocal = ref(state.speed)
const gripperLocal = ref(Number(state.gripper?.target ?? state.gripper?.position ?? 68))
const gripperEditing = ref(false)
const enableConfirm = ref(false)
const resetConfirm = ref(false)
let editTimer = null
let lastEditAt = 0
let sendPending = false
let enableTimer = null
let resetTimer = null
let lastDeviceResetAt = ''

const programLocked = computed(() => ['running', 'paused'].includes(state.program?.status))
const controlsDisabled = computed(() => !canCommand.value || programLocked.value)
const hardwareNotEnabled = computed(() => hardwareMode.value && !state.safety.driveEnabled)
const replMode = computed(() => state.connection.protocol === 'micropython' && hardwareMode.value)
const axisDisabled = computed(() => controlsDisabled.value || replMode.value)
const busLabels = ['底座', '大臂', '小臂', '腕俯仰', '腕旋转', '夹爪']
const busHints = ['BASE', 'SHOULDER', 'ELBOW', 'WRIST PITCH', 'WRIST ROLL', 'GRIPPER']
const busDirections = [
  { low: '底座 −', high: '底座 +' },
  { low: '大臂 −', high: '大臂 +' },
  { low: '小臂 −', high: '小臂 +' },
  { low: '腕俯仰 −', high: '腕俯仰 +' },
  { low: '腕旋转 −', high: '腕旋转 +' },
  { low: '张开', high: '闭合' },
]
const busDisabled = computed(
  () =>
    !state.busServos?.available ||
    !state.safety.driveEnabled ||
    state.safety.estop ||
    programLocked.value ||
    Boolean(busy.servo || busy.stopServos),
)
const linkNote = computed(() => {
  if (state.safety.estop) return '急停锁定，所有运动指令已被阻止'
  if (replMode.value) {
    return state.safety.driveEnabled
      ? 'REPL 总线直控已使能 · 原固件循环暂停 · S1–S6 实体舵机'
      : 'REPL 已接管 · 使能后 S1–S6 实体舵机可操作，原固件循环保持暂停'
  }
  if (hardwareNotEnabled.value) return '物理输出关闭。使能前，运动指令不会下发'
  if (state.connection.mode === 'monitor' && state.device?.busTrafficSeen) {
    return '只读 · 设备端正在主动输出总线舵机帧'
  }
  if (state.connection.mode === 'monitor') return '只读链路。所有动作仅驱动数字孪生'
  if (state.connection.mode === 'gateway') return '网关链路'
  if (!state.connection.open) return '仿真链路。不会向任何串口发送数据'
  return '物理输出已使能，注意现场安全'
})
const driveLabel = computed(() => {
  if (state.safety.estop) return '急停'
  if (replMode.value) return state.safety.driveEnabled ? 'REPL 直控' : 'REPL 接管'
  if (hardwareMode.value) return state.safety.driveEnabled ? '物理使能' : '输出待命'
  if (state.connection.mode === 'monitor') return '只读孪生'
  return '仿真驱动'
})
const driveTone = computed(() => {
  if (state.safety.estop) return 'danger'
  if (hardwareMode.value && state.safety.driveEnabled) return 'live'
  if (hardwareMode.value) return 'warn'
  if (state.connection.mode === 'monitor') return 'warn'
  return 'sim'
})
const speedPreset = computed(() => (state.speed <= 25 ? '精细' : state.speed <= 60 ? '标准' : '快速'))

function syncCartesian() {
  cartForm.value = { ...state.targetPose }
  cartDirty.value = false
}

function syncGripper() {
  gripperLocal.value = Number(state.gripper?.target ?? state.gripper?.position ?? 68)
  gripperEditing.value = false
}

function syncBusPulses() {
  busPulses.value = [...(state.busServos?.pulses || [1500, 1500, 1500, 1500, 1500, 1500])]
  busDragging.value = false
}

function onBusInput(index, event) {
  busDragging.value = true
  busPulses.value[index] = Number(event.target.value)
}

function commitBus(index) {
  busDragging.value = false
  if (busDisabled.value) return
  const pulse = Math.max(500, Math.min(2500, Math.round(Number(busPulses.value[index]) || 1500)))
  busPulses.value[index] = pulse
  actions.setServo(index + 1, pulse, 800)
}

function nudgeBus(index, delta) {
  if (busDisabled.value) return
  const pulse = Math.max(500, Math.min(2500, Math.round(Number(busPulses.value[index]) || 1500) + delta))
  busPulses.value[index] = pulse
  actions.setServo(index + 1, pulse, 800)
}

async function centerBus() {
  if (busDisabled.value) return
  for (let index = 0; index < 6; index += 1) {
    busPulses.value[index] = 1500
    await actions.setServo(index + 1, 1500, 800)
  }
}

const gripperStateLabel = computed(() => {
  if (state.gripper?.state === 'moving') return '动作中'
  if (state.gripper?.position >= 98) return '已张开'
  if (state.gripper?.position <= 2) return '已闭合'
  return '保持'
})

const gripperBusy = computed(() => controlsDisabled.value || Boolean(busy.gripper))
const gripperJawHalf = computed(() => 14 + (Math.max(0, Math.min(100, Number(gripperLocal.value) || 0)) / 100) * 32)
const gripperPercent = computed(() => Math.max(0, Math.min(100, Number(gripperLocal.value) || 0)))

function openGripper() {
  if (gripperBusy.value) return
  gripperLocal.value = 100
  gripperEditing.value = false
  actions.setGripper('open')
}

function closeGripper() {
  if (gripperBusy.value) return
  gripperLocal.value = 0
  gripperEditing.value = false
  actions.setGripper('close')
}

function onGripperInput(event) {
  gripperLocal.value = Number(event.target.value)
  gripperEditing.value = true
}

function commitGripper() {
  if (gripperBusy.value) return
  gripperEditing.value = false
  actions.setGripper('set', Number(gripperLocal.value))
}

watch(
  () => [...state.targets],
  (targets) => {
    if (Date.now() - lastEditAt > 260 && activeTab.value === 'joints') {
      localTargets.value = [...targets]
    }
  },
)

watch(
  () => ({ ...state.targetPose }),
  (pose) => {
    if (!cartDirty.value) cartForm.value = { ...pose }
  },
)

watch(
  () => state.speed,
  (speed) => {
    speedLocal.value = speed
  },
)

watch(
  () => state.gripper?.target,
  (target) => {
    if (!gripperEditing.value && Number.isFinite(Number(target))) gripperLocal.value = Number(target)
  },
)

watch(
  () => state.device?.lastResetAt,
  (value) => {
    if (!value) return
    if (!lastDeviceResetAt) {
      lastDeviceResetAt = value
      return
    }
    if (lastDeviceResetAt === value) return
    lastDeviceResetAt = value
    store.showToast('检测到实机复位 · 六路归中，数字孪生已同步复位', 'warning')
  },
  { immediate: true },
)

watch(
  () => state.connection.protocol,
  (protocol) => {
    if (protocol === 'micropython' && state.connection.mode === 'hardware') {
      ui.activeTab = 'busservo'
      syncBusPulses()
    } else if (ui.activeTab === 'busservo') {
      ui.activeTab = 'joints'
    }
  },
  { immediate: true },
)

watch(
  () => state.busServos?.pulses?.join(','),
  () => {
    if (!busDragging.value) syncBusPulses()
  },
)

watch(activeTab, (tab) => {
  if (tab === 'busservo') syncBusPulses()
})

function noteJointEdit() {
  lastEditAt = Date.now()
  window.clearTimeout(editTimer)
}

function scheduleJointSend() {
  if (sendPending) return
  sendPending = true
  editTimer = window.setTimeout(async () => {
    sendPending = false
    if (axisDisabled.value) return
    const payload = localTargets.value.map((value) => Number(Number(value).toFixed(2)))
    const result = await actions.moveJoints(payload)
    if (!result) {
      localTargets.value = [...state.targets]
    }
  }, 95)
}

function onSlider(index, event) {
  const value = Number(event.target.value)
  localTargets.value[index] = value
  noteJointEdit()
  scheduleJointSend()
}

function onJointInput(index, event) {
  let value = Number(event.target.value)
  if (!Number.isFinite(value)) return
  const limits = state.limits.joints[index]
  value = Math.min(limits[1], Math.max(limits[0], value))
  localTargets.value[index] = value
  noteJointEdit()
}

function commitJoint(index) {
  if (axisDisabled.value) return
  noteJointEdit()
  lastEditAt = 0
  actions.moveJoints(
    localTargets.value.map((value) => Number(Number(value).toFixed(2))),
  )
}

function nudgeJoint(index, direction) {
  if (axisDisabled.value) return
  const step = Number(ui.jogStep) * direction
  actions.jogJoint(index + 1, step)
}

function setSpeed(value) {
  speedLocal.value = Number(value)
}

function commitSpeed() {
  if (Number(speedLocal.value) !== Number(state.speed)) actions.setSpeed(Number(speedLocal.value))
}

function chooseMode(tab) {
  activeTab.value = tab
}

function requestEnable() {
  if (state.safety.driveEnabled) {
    actions.disableDrive()
    return
  }
  if (!enableConfirm.value) {
    enableConfirm.value = true
    window.clearTimeout(enableTimer)
    enableTimer = window.setTimeout(() => (enableConfirm.value = false), 4500)
    return
  }
  enableConfirm.value = false
  window.clearTimeout(enableTimer)
  actions.enableDrive()
}

function requestReset() {
  if (!resetConfirm.value) {
    resetConfirm.value = true
    window.clearTimeout(resetTimer)
    resetTimer = window.setTimeout(() => (resetConfirm.value = false), 5000)
    return
  }
  resetConfirm.value = false
  window.clearTimeout(resetTimer)
  actions.resetEstop()
}

function jogCartesian(axis, direction) {
  if (axisDisabled.value) return
  const step = axis.startsWith('r') ? Number(ui.jogStep) : Number(ui.jogStep)
  actions.jogCartesian(axis, step * direction)
}

function submitCartesian() {
  if (axisDisabled.value) return
  const payload = {
    x: Number(cartForm.value.x),
    y: Number(cartForm.value.y),
    z: Number(cartForm.value.z),
    rx: Number(cartForm.value.rx),
    ry: Number(cartForm.value.ry),
    rz: Number(cartForm.value.rz),
    speed: Number(speedLocal.value),
  }
  actions.moveCartesian(payload)
  cartDirty.value = false
}

function onCartInput(key, event) {
  cartForm.value[key] = Number(event.target.value)
  cartDirty.value = true
}

function useCurrentPose() {
  cartForm.value = { ...state.targetPose }
  cartDirty.value = false
}

function goPreset(name) {
  if (axisDisabled.value) return
  actions.preset(name)
}
</script>

<template>
  <aside class="control-panel" aria-label="手动控制面板">
    <div class="control-head">
      <div>
        <h2>手动控制</h2>
        <span class="control-sub">DIRECT CONTROL / JOG</span>
      </div>
      <button class="icon-btn" type="button" aria-label="设备链路设置" title="设备链路设置" @click="ui.connectionOpen = true">
        <Cable :size="16" :stroke-width="1.7" />
      </button>
    </div>

    <div class="drive-strip" :class="driveTone">
      <div class="drive-meta">
        <span class="drive-dot"></span>
        <div>
          <strong>{{ driveLabel }}</strong>
          <span>{{ linkNote }}</span>
        </div>
      </div>
      <button
        v-if="hardwareMode && !state.safety.estop"
        class="btn sm"
        :class="enableConfirm ? 'danger' : state.safety.driveEnabled ? 'ghost' : 'primary'"
        type="button"
        :disabled="!!busy.drive"
        @click="requestEnable"
      >
        <component :is="state.safety.driveEnabled ? PowerOff : Power" :size="13" />
        {{
          state.safety.driveEnabled
            ? '关闭输出'
            : enableConfirm
              ? '确认使能'
              : '使能输出'
        }}
      </button>
      <button
        v-else-if="!state.safety.estop"
        class="btn sm ghost"
        type="button"
        @click="ui.connectionOpen = true"
      >
        链路设置
      </button>
    </div>

    <div v-if="state.safety.estop" class="estop-lock">
      <div class="estop-lock-head">
        <ShieldAlert :size="16" :stroke-width="1.8" />
        <strong>急停已锁定</strong>
      </div>
      <p>请先解除现场危险，再复位软件急停。复位后物理输出仍保持关闭。</p>
      <button
        class="btn sm"
        :class="resetConfirm ? 'danger' : 'primary-soft'"
        type="button"
        :disabled="!!busy.estopReset"
        @click="requestReset"
      >
        {{ resetConfirm ? '再次点击确认复位' : '复位急停' }}
      </button>
    </div>

    <div class="control-tabs" role="tablist" aria-label="控制空间">
      <button
        v-if="!replMode"
        type="button"
        role="tab"
        :aria-selected="activeTab === 'joints'"
        :class="{ active: activeTab === 'joints' }"
        @click="chooseMode('joints')"
      >
        <SlidersHorizontal :size="14" :stroke-width="1.7" />
        关节空间
      </button>
      <button
        v-if="!replMode"
        type="button"
        role="tab"
        :aria-selected="activeTab === 'cartesian'"
        :class="{ active: activeTab === 'cartesian' }"
        @click="chooseMode('cartesian')"
      >
        <Move3d :size="14" :stroke-width="1.7" />
        笛卡尔
      </button>
      <button
        v-if="replMode"
        type="button"
        role="tab"
        :aria-selected="activeTab === 'busservo'"
        :class="{ active: activeTab === 'busservo' }"
        @click="chooseMode('busservo')"
      >
        <Cable :size="14" :stroke-width="1.7" />
        实机关节
      </button>
      <button
        type="button"
        role="tab"
        :aria-selected="activeTab === 'gripper'"
        :class="{ active: activeTab === 'gripper' }"
        @click="chooseMode('gripper')"
      >
        <Grip :size="14" :stroke-width="1.7" />
        末端夹爪
      </button>
    </div>

    <div v-if="programLocked" class="program-lock-note">
      <span class="status-dot monitor"></span>
      程序{{ state.program?.status === 'paused' ? '已暂停' : '运行中' }}，手动控制已暂时锁定。
    </div>

    <div v-if="activeTab === 'joints'" class="joints-panel" role="tabpanel">
      <div v-if="replMode" class="repl-axis-note">
        REPL 夹爪直控中。轴向运动尚未映射，关节控制已锁定。
      </div>
      <div class="joints-head">
        <span>关节轴 / JOINT</span>
        <span class="mono">目标值</span>
      </div>

      <div
        v-for="(label, index) in state.limits.jointLabels"
        :key="index"
        class="joint-row"
        :class="{ selected: ui.selectedJoint === index }"
        @click="ui.selectedJoint = index"
      >
        <div class="joint-key">
          <span class="joint-code mono">J{{ index + 1 }}</span>
          <span class="joint-name">{{ label }}</span>
          <span class="joint-actual mono">当前 {{ state.joints[index].toFixed(1) }}°</span>
        </div>

        <div class="joint-adjust">
          <div class="joint-slider-line">
            <input
              class="joint-slider"
              type="range"
              :min="state.limits.joints[index][0]"
              :max="state.limits.joints[index][1]"
              step="0.1"
              :value="localTargets[index]"
              :disabled="axisDisabled"
              :aria-label="'J' + (index + 1) + ' 目标角度'"
              @input="onSlider(index, $event)"
              @change="commitJoint(index)"
            />
            <div class="joint-value-group">
              <button
                class="step-btn"
                type="button"
                title="减小"
                :disabled="axisDisabled"
                @click.stop="nudgeJoint(index, -1)"
              >
                <Minus :size="12" :stroke-width="2" />
              </button>
              <label class="joint-value">
                <input
                  type="number"
                  :min="state.limits.joints[index][0]"
                  :max="state.limits.joints[index][1]"
                  step="0.1"
                  :value="Number(localTargets[index]).toFixed(1)"
                  :disabled="axisDisabled"
                  :aria-label="'J' + (index + 1) + ' 目标角度数值'"
                  @input="onJointInput(index, $event)"
                  @change="commitJoint(index)"
                  @keydown.enter="$event.target.blur()"
                />
                <span>°</span>
              </label>
              <button
                class="step-btn"
                type="button"
                title="增大"
                :disabled="axisDisabled"
                @click.stop="nudgeJoint(index, 1)"
              >
                <Plus :size="12" :stroke-width="2" />
              </button>
            </div>
          </div>
        </div>
      </div>

      <div class="jog-meta">
        <div class="jog-step">
          <span class="micro">JOG STEP</span>
          <div class="segmented tiny">
            <button
              v-for="step in [0.1, 1, 5]"
              :key="step"
              type="button"
              :class="{ active: Number(ui.jogStep) === step }"
              @click="ui.jogStep = step"
            >
              {{ step }}°
            </button>
          </div>
        </div>
        <div class="limits-note">
          <ShieldAlert :size="13" :stroke-width="1.6" />
          软件限位开启
        </div>
      </div>
    </div>

    <div v-else-if="activeTab === 'cartesian'" class="cartesian-panel" role="tabpanel">
      <div v-if="replMode" class="repl-axis-note">
        REPL 夹爪直控中。轴向运动尚未映射，坐标控制已锁定。
      </div>
      <div class="subhead-row">
        <span>目标位姿 / TCP</span>
        <button class="text-link" type="button" @click="useCurrentPose">
          读取当前
          <ChevronRight :size="12" :stroke-width="1.8" />
        </button>
      </div>

      <div class="cart-grid">
        <label v-for="axis in ['x', 'y', 'z']" :key="axis" class="cart-field">
          <span class="axis-label" :class="'axis-' + axis">{{ axis.toUpperCase() }}</span>
          <input
            type="number"
            class="field"
            step="0.1"
            :value="Number(cartForm[axis]).toFixed(1)"
            :disabled="axisDisabled"
            @input="onCartInput(axis, $event)"
          />
          <em>mm</em>
        </label>
        <label v-for="axis in ['rx', 'ry', 'rz']" :key="axis" class="cart-field">
          <span class="axis-label">{{ axis.toUpperCase() }}</span>
          <input
            type="number"
            class="field"
            step="0.1"
            :value="Number(cartForm[axis]).toFixed(1)"
            :disabled="axisDisabled"
            @input="onCartInput(axis, $event)"
          />
          <em>°</em>
        </label>
      </div>

      <div class="cart-jog-head">
        <span class="micro">CARTESIAN JOG</span>
        <div class="segmented tiny">
          <button
            v-for="step in [0.5, 1, 5]"
            :key="step"
            type="button"
            :class="{ active: Number(ui.jogStep) === step }"
            @click="ui.jogStep = step"
          >
            {{ step }}
          </button>
        </div>
      </div>

      <div class="cart-jog-grid">
        <div v-for="axis in ['x', 'y', 'z', 'rx', 'ry', 'rz']" :key="axis" class="cart-jog">
          <span class="cart-jog-label mono">{{ axis.toUpperCase() }}</span>
          <button type="button" :disabled="axisDisabled" @click="jogCartesian(axis, -1)">
            <Minus :size="11" :stroke-width="2" />
          </button>
          <button type="button" :disabled="axisDisabled" @click="jogCartesian(axis, 1)">
            <Plus :size="11" :stroke-width="2" />
          </button>
        </div>
      </div>

      <button
        class="btn primary cart-submit"
        type="button"
        :disabled="axisDisabled || !!busy.motion"
        @click="submitCartesian"
      >
        <Move3d :size="14" :stroke-width="1.8" />
        逆解并运动到目标
      </button>
      <p class="helper cart-helper">
        目标由六轴逆运动学求解。不可达、超限位或奇异姿态将在发送前被拒绝。
      </p>
    </div>

    <div v-else-if="activeTab === 'busservo'" class="bus-panel" role="tabpanel">
      <div class="bus-banner">
        <Cable :size="14" :stroke-width="1.7" />
        <div>
          <strong>实体总线舵机 · UART2</strong>
          <p>直接下发 500–2500 µs 脉宽；1500 µs 为中位。左箭头 = 脉宽变小，右箭头 = 脉宽变大；S1 底座，S2–S5 大臂/小臂/腕俯仰/腕旋转，S6 夹爪。</p>
        </div>
      </div>

      <div class="bus-head">
        <span>BUS SERVO / S1–S6</span>
        <span class="mono">小 ← 脉宽 → 大</span>
      </div>

      <div v-for="(label, index) in busLabels" :key="label" class="bus-row">
        <div class="bus-key">
          <span class="bus-code mono">S{{ index + 1 }}</span>
          <span class="bus-name">{{ label }}</span>
          <span class="bus-hint">{{ busHints[index] }}</span>
          <span class="bus-now mono">{{ state.busServos?.pulses?.[index] ?? 1500 }} µs</span>
        </div>
        <div class="bus-direction" aria-hidden="true">
          <span class="dir-low"><span class="dir-arrow">←</span> {{ busDirections[index].low }}</span>
          <span class="dir-high">{{ busDirections[index].high }} <span class="dir-arrow">→</span></span>
        </div>
        <div class="joint-slider-line bus-slider-line">
          <input
            class="joint-slider bus-slider"
            type="range"
            min="500"
            max="2500"
            step="5"
            :value="busPulses[index]"
            :disabled="busDisabled"
            :title="'左侧脉宽小（' + busDirections[index].low + '），右侧脉宽大（' + busDirections[index].high + '）'"
            :aria-label="'S' + (index + 1) + ' 总线脉宽：左侧小（' + busDirections[index].low + '），右侧大（' + busDirections[index].high + '）'"
            @input="onBusInput(index, $event)"
            @change="commitBus(index)"
          />
          <div class="joint-value-group">
            <button class="step-btn" type="button" title="减小 10 µs" :disabled="busDisabled" @click="nudgeBus(index, -10)">
              <Minus :size="12" :stroke-width="2" />
            </button>
            <label class="joint-value bus-value">
              <input
                type="number"
                min="500"
                max="2500"
                step="5"
                :value="busPulses[index]"
                :disabled="busDisabled"
                :aria-label="'S' + (index + 1) + ' 脉宽数值'"
                @input="onBusInput(index, $event)"
                @change="commitBus(index)"
                @keydown.enter="$event.target.blur()"
              />
              <span>µs</span>
            </label>
            <button class="step-btn" type="button" title="增大 10 µs" :disabled="busDisabled" @click="nudgeBus(index, 10)">
              <Plus :size="12" :stroke-width="2" />
            </button>
          </div>
        </div>
      </div>

      <div class="bus-actions">
        <button class="btn sm" type="button" :disabled="busDisabled" @click="centerBus">
          <ArrowDownToLine :size="12" :stroke-width="1.7" />
          全部回中位
        </button>
        <button class="btn sm" type="button" :disabled="!state.busServos?.available || !!busy.stopServos || state.safety.estop" @click="actions.stopServos">
          <Square :size="11" :stroke-width="1.8" />
          停止全部
        </button>
      </div>

      <p v-if="state.safety.estop" class="bus-note danger-note">急停锁定，总线指令已阻止。</p>
      <p v-else-if="hardwareNotEnabled" class="bus-note warn-note">
        物理输出未使能。先在上方点击“使能输出”，S1–S6 才会下发到实体舵机。
      </p>
      <p v-else class="bus-note live-note">
        已使能。拖动滑杆后松手即发送；每次动作约 800 ms。3D 孪生按脉宽映射同步；没有编码器回读，孪生跟随的是指令值。请从 1500 中位开始小幅测试。
      </p>
    </div>

    <div v-else class="gripper-panel" role="tabpanel">
      <div class="gripper-head">
        <div>
          <span class="micro">END EFFECTOR / TOOL</span>
          <strong>平行夹爪</strong>
        </div>
        <span class="gripper-state" :class="state.gripper?.state">
          <i></i>{{ gripperStateLabel }}
        </span>
      </div>

      <div class="gripper-visual">
        <svg viewBox="0 0 320 178" role="img" :aria-label="'夹爪开口度 ' + gripperPercent.toFixed(0) + '%'">
          <g class="gauge-grid">
            <line v-for="n in 9" :key="n" :x1="36 + n * 27.5" :x2="36 + n * 27.5" y1="16" y2="164" />
            <line x1="32" x2="288" y1="164" y2="164" />
          </g>
          <g class="gauge-ticks">
            <line v-for="(tick, i) in [0, 25, 50, 75, 100]" :key="tick" :x1="44 + i * 56" :x2="44 + i * 56" y1="164" y2="171" />
            <text v-for="(tick, i) in [0, 25, 50, 75, 100]" :key="'t' + tick" :x="44 + i * 56" y="177" text-anchor="middle">{{ tick }}</text>
          </g>
          <g class="gripper-hardware">
            <rect x="140" y="16" width="40" height="17" rx="3" class="steel" />
            <rect x="149" y="32" width="22" height="70" rx="5" class="graphite" />
            <rect x="111" y="96" width="98" height="19" rx="3" class="steel" />
            <rect x="99" y="113" width="122" height="9" rx="2" class="graphite" />
            <circle cx="126" cy="105" r="2" class="bolt" />
            <circle cx="194" cy="105" r="2" class="bolt" />
          </g>
          <g class="jaw-pair">
            <rect :x="160 - gripperJawHalf - 13" y="122" width="13" height="43" rx="2" class="jaw" />
            <rect :x="160 + gripperJawHalf" y="122" width="13" height="43" rx="2" class="jaw" />
            <rect :x="160 - gripperJawHalf - 13" y="160" width="13" height="3" class="jaw-accent" />
            <rect :x="160 + gripperJawHalf" y="160" width="13" height="3" class="jaw-accent" />
          </g>
          <g class="opening-dimension">
            <line :x1="160 - gripperJawHalf" :x2="160 + gripperJawHalf" y1="134" y2="134" />
            <line :x1="160 - gripperJawHalf" :x2="160 - gripperJawHalf" y1="129" y2="139" />
            <line :x1="160 + gripperJawHalf" :x2="160 + gripperJawHalf" y1="129" y2="139" />
          </g>
          <text x="160" y="90" text-anchor="middle" class="visual-percent">{{ gripperPercent.toFixed(0) }}%</text>
        </svg>
      </div>

      <div class="gripper-numbers">
        <div>
          <span>当前开口</span>
          <b class="mono">{{ Number(state.gripper?.position ?? 0).toFixed(0) }}<small>%</small></b>
        </div>
        <div>
          <span>目标开口</span>
          <b class="mono">{{ gripperPercent.toFixed(0) }}<small>%</small></b>
        </div>
        <div>
          <span>指令通道</span>
          <b>{{ state.connection.mode === 'hardware' && state.safety.driveEnabled ? 'PHYSICAL' : state.connection.mode === 'hardware' ? 'LOCKED' : 'TWIN' }}</b>
        </div>
      </div>

      <div class="gripper-actions">
        <button class="btn gripper-btn" type="button" :disabled="gripperBusy" @click="openGripper">
          <ChevronsLeftRight :size="16" :stroke-width="1.8" />
          张开
        </button>
        <button class="btn gripper-btn" type="button" :disabled="gripperBusy" @click="closeGripper">
          <ChevronsRightLeft :size="16" :stroke-width="1.8" />
          闭合
        </button>
      </div>

      <div class="gripper-slider-head">
        <span class="micro">APERTURE / 0–100%</span>
        <span class="mono">{{ gripperPercent.toFixed(0) }}%</span>
      </div>
      <input
        class="gripper-range"
        type="range"
        min="0"
        max="100"
        step="1"
        :value="gripperLocal"
        :disabled="gripperBusy"
        aria-label="夹爪目标开口度"
        @input="onGripperInput"
        @change="commitGripper"
      />
      <div class="gripper-scale">
        <span>闭合 0</span><span>50</span><span>100 张开</span>
      </div>

      <p v-if="state.safety.estop" class="gripper-note danger-note">急停锁定中，夹爪动作已阻止。</p>
      <p v-else-if="hardwareNotEnabled" class="gripper-note warn-note">
        物理输出未使能。先在上方开启输出，夹爪指令才会下发；当前操作只作用于孪生。
      </p>
      <p v-else-if="state.connection.mode === 'monitor'" class="gripper-note warn-note">
        只读链路。夹爪动作仅驱动数字孪生，不会写入串口。
      </p>
      <p v-else-if="replMode && state.safety.driveEnabled" class="gripper-note live-note">
        REPL 实机总线已使能。S1 为 PWM 底座，S2–S6 为总线 ID1–ID5（S6 夹爪）；原固件动作循环保持暂停。重新给机械臂上电可恢复原固件。
      </p>
      <p v-else-if="state.connection.mode === 'hardware' && state.safety.driveEnabled" class="gripper-note live-note">
        物理输出已使能。请确认夹持行程和工件，再执行张开/闭合。
      </p>
      <p v-else class="gripper-note">仿真链路。夹爪动作仅驱动孪生模型。</p>

      <div class="gripper-protocol">
        <span class="micro">COMMAND MAP</span>
        <span v-if="state.connection.protocol === 'json'">JSON · {"type":"gripper","value":{value}}</span>
        <span v-else-if="state.connection.protocol === 'custom'">CUSTOM · settings.customProtocol.gripper</span>
        <span v-else-if="state.connection.protocol === 'micropython'">REPL · parse_action('#005P1200/1700T0800!')</span>
        <span v-else>TWIN ONLY · 无物理指令</span>
      </div>
    </div>

    <div class="speed-block">
      <div class="speed-head">
        <span class="micro">SPEED OVERRIDE</span>
        <span class="speed-value mono">{{ Number(speedLocal).toFixed(0) }}<small>%</small></span>
      </div>
      <div class="speed-slider-row">
        <input
          type="range"
          min="5"
          max="100"
          step="1"
          :value="speedLocal"
          aria-label="速度倍率"
          @input="setSpeed($event.target.value)"
          @change="commitSpeed"
        />
        <span class="speed-kind">{{ speedPreset }}</span>
      </div>
    </div>

    <div class="quick-actions">
      <button class="btn sm" type="button" :disabled="axisDisabled" @click="goPreset('home')">
        <ArrowDownToLine :size="13" :stroke-width="1.7" />
        安全位
      </button>
      <button class="btn sm" type="button" :disabled="axisDisabled" @click="goPreset('park')">
        <Rotate3d :size="13" :stroke-width="1.7" />
        停放位
      </button>
      <button
        class="btn sm"
        type="button"
        :disabled="!state.ready || !!busy.stop"
        @click="actions.stopMotion"
      >
        <Square :size="12" :stroke-width="1.8" />
        平滑停止
      </button>
    </div>

    <div class="status-summary">
      <div class="status-line">
        <span>软件限位</span>
        <b class="ok">六轴 · 已启用</b>
      </div>
      <div class="status-line">
        <span>位姿回传</span>
        <b :class="{ ok: state.safety.syncSource === 'hardware' }">
          {{ state.safety.syncSource === 'hardware' ? '硬件回传 · ' + (state.safety.feedbackAge ?? 0) + 's' : '未接收 · 模型估算' }}
        </b>
      </div>
      <div class="status-line">
        <span>设备识别</span>
        <b>{{ state.device?.chip ? state.device.chip + ' · ' + (state.device.firmwareReady ? 'READY' : 'BOOT') : state.connection.open ? '未识别固件' : '仿真模型' }}</b>
      </div>
    </div>

    <p class="panel-hint">
      首次接入真实机械臂时，将速度降至 20% 以下，用最小步长逐轴确认方向与限位。
    </p>

    <div class="control-foot">
      <span class="foot-status" :class="driveTone"><i></i>{{ state.connection.open ? '串口在线' : '仿真会话' }}</span>
      <span class="foot-version mono">AXIS / {{ state.safety.estop ? 'E-STOP' : 'NOMINAL' }}</span>
    </div>
  </aside>
</template>

<style scoped>
.control-panel {
  height: 100%;
  min-height: 0;
  overflow: auto;
  border-left: 1px solid var(--line-strong);
  background: var(--panel);
  display: flex;
  flex-direction: column;
}

.control-head {
  min-height: 53px;
  flex: 0 0 53px;
  padding: 0 15px 0 17px;
  border-bottom: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  background: var(--panel-raised);
}

.control-head h2 {
  font-size: 14px;
  font-weight: 720;
  line-height: 1.1;
}

.control-sub {
  display: block;
  margin-top: 4px;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 8px;
  letter-spacing: 0.08em;
}

.drive-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 9px;
  min-height: 55px;
  padding: 9px 13px 9px 17px;
  border-bottom: 1px solid var(--line);
  background: var(--paper);
}

.drive-strip.live {
  background: #eaf0e9;
}

.drive-strip.warn {
  background: var(--amber-soft);
}

.drive-strip.danger {
  background: var(--red-soft);
}

.drive-strip.sim {
  background: var(--paper-deep);
}

.drive-meta {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  min-width: 0;
  flex: 1 1 auto;
  overflow: hidden;
}

.drive-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--muted-soft);
  margin-top: 4px;
  flex: 0 0 7px;
}

.drive-strip.live .drive-dot {
  background: var(--green);
}

.drive-strip.warn .drive-dot {
  background: var(--amber);
}

.drive-strip.danger .drive-dot {
  background: var(--red);
}

.drive-meta div {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.drive-meta strong {
  font-size: 11px;
  line-height: 1.2;
  font-weight: 700;
}

.drive-meta span:not(.drive-dot) {
  color: var(--muted);
  font-size: 9.8px;
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.drive-strip > .btn {
  flex: 0 0 auto;
  white-space: nowrap;
}

.estop-lock {
  margin: 11px 13px 0;
  padding: 10px 11px;
  background: var(--red-soft);
  border: 1px solid #e4b4ac;
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.estop-lock-head {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--red);
  font-size: 11px;
}

.estop-lock p {
  color: #7a413a;
  font-size: 9.5px;
  line-height: 1.5;
}

.estop-lock .btn {
  align-self: flex-start;
  margin-top: 1px;
}

.control-tabs {
  display: flex;
  gap: 0;
  border-bottom: 1px solid var(--line);
  margin: 0 13px;
  background: transparent;
}

.control-tabs button {
  flex: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 41px;
  border: 0;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: var(--muted);
  font-size: 11px;
  font-weight: 600;
  margin-bottom: -1px;
  transition: color 150ms var(--ease), border-color 150ms var(--ease);
}

.control-tabs button:hover {
  color: var(--ink);
}

.control-tabs button.active {
  color: var(--ink);
  border-bottom-color: var(--orange);
}

.program-lock-note {
  display: flex;
  align-items: center;
  gap: 7px;
  margin: 9px 13px 0;
  padding: 7px 9px;
  background: var(--amber-soft);
  color: var(--amber);
  font-size: 9.5px;
  line-height: 1.4;
}

.joints-panel {
  padding: 10px 13px 0;
}

.bus-panel {
  padding: 10px 13px 0;
}

.bus-banner {
  display: flex;
  gap: 7px;
  margin-bottom: 8px;
  padding: 8px;
  border: 1px solid #ddcda8;
  background: var(--amber-soft);
  color: var(--amber);
}

.bus-banner svg {
  flex: 0 0 auto;
  margin-top: 1px;
}

.bus-banner strong {
  display: block;
  font-size: 9.5px;
  line-height: 1.35;
}

.bus-banner p {
  margin: 3px 0 0;
  color: var(--ink-soft);
  font-size: 8.5px;
  line-height: 1.5;
}

.bus-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 2px 0 5px;
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 8px;
  letter-spacing: 0.04em;
}

.bus-row {
  padding: 7px 0 6px;
  border-bottom: 1px solid var(--line);
}

.bus-key {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  white-space: nowrap;
}

.bus-code {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 24px;
  height: 18px;
  background: #2b2f26;
  color: #efe9dc;
  font-size: 8.5px;
  font-weight: 700;
}

.bus-name {
  color: var(--ink-soft);
  font-size: 10px;
  font-weight: 600;
}

.bus-hint {
  overflow: hidden;
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 7px;
  letter-spacing: 0.03em;
  text-overflow: ellipsis;
}

.bus-now {
  margin-left: auto;
  color: var(--muted);
  font-size: 8px;
}

.bus-direction {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 3px;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 8.5px;
  font-weight: 600;
  letter-spacing: 0.02em;
  line-height: 1.35;
}
.bus-direction > span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.bus-direction .dir-high { color: var(--ink-soft); text-align: right; }
.dir-arrow { color: var(--orange); font-size: 10px; font-weight: 700; }

.bus-slider-line {
  margin-top: 5px;
}

.bus-value {
  width: 58px;
}

.bus-value input {
  font-size: 9px;
}

.bus-actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
  margin-top: 9px;
}

.bus-note {
  margin: 8px 0 0;
  padding: 7px 8px;
  border: 1px solid var(--line);
  background: var(--paper);
  color: var(--muted);
  font-size: 8.5px;
  line-height: 1.5;
}

.bus-note.warn-note {
  border-color: #ddcda8;
  background: var(--amber-soft);
  color: var(--amber);
}

.bus-note.live-note {
  border-color: #bfcfc4;
  background: var(--green-soft);
  color: var(--green);
}

.bus-note.danger-note {
  border-color: #dfc2bb;
  background: var(--red-soft);
  color: var(--red);
}

.repl-axis-note {
  margin: 0 0 8px;
  padding: 7px 8px;
  border: 1px solid #ddcda8;
  background: var(--amber-soft);
  color: var(--amber);
  font-size: 9px;
  line-height: 1.5;
}

.joints-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 24px;
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 8px;
  letter-spacing: 0.05em;
}

.joint-row {
  padding: 7px 7px 7px 8px;
  border-top: 1px solid var(--line);
  transition: background 140ms var(--ease);
  cursor: default;
}

.joint-row:nth-child(2) {
  border-top: 1px solid var(--line-strong);
}

.joint-row:hover {
  background: rgba(255, 255, 255, 0.52);
}

.joint-row.selected {
  background: var(--white);
  outline: 1px solid var(--line);
  outline-offset: -1px;
}

.joint-key {
  display: flex;
  align-items: baseline;
  gap: 7px;
  min-width: 0;
}

.joint-code {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 23px;
  height: 16px;
  background: var(--ink);
  color: var(--panel-raised);
  font-size: 8px;
  line-height: 1;
  font-weight: 500;
}

.joint-row.selected .joint-code {
  background: var(--orange-strong);
  color: #fff;
}

.joint-name {
  color: var(--ink-soft);
  font-size: 10.5px;
  font-weight: 600;
  white-space: nowrap;
}

.joint-actual {
  margin-left: auto;
  color: var(--muted-soft);
  font-size: 8.5px;
  font-weight: 400;
  white-space: nowrap;
}

.joint-adjust {
  margin-top: 5px;
}

.joint-slider-line {
  display: flex;
  align-items: center;
  gap: 8px;
}

input[type='range'] {
  appearance: none;
  height: 18px;
  background: transparent;
  cursor: ew-resize;
  margin: 0;
}

.joint-slider {
  flex: 1;
  min-width: 0;
}

input[type='range']::-webkit-slider-runnable-track {
  height: 2px;
  background: var(--line-strong);
}

input[type='range']::-moz-range-track {
  height: 2px;
  background: var(--line-strong);
}

input[type='range']::-webkit-slider-thumb {
  appearance: none;
  width: 11px;
  height: 11px;
  margin-top: -4.5px;
  border-radius: 1px;
  background: var(--panel-raised);
  border: 1px solid var(--ink);
  box-shadow: 0 1px 1px rgba(25, 28, 24, 0.18);
}

input[type='range']::-moz-range-thumb {
  width: 11px;
  height: 11px;
  border-radius: 1px;
  background: var(--panel-raised);
  border: 1px solid var(--ink);
}

.joint-row.selected input[type='range']::-webkit-slider-thumb {
  background: var(--orange);
  border-color: var(--orange);
}

.joint-row.selected input[type='range']::-moz-range-thumb {
  background: var(--orange);
  border-color: var(--orange);
}

input[type='range']:disabled {
  opacity: 0.42;
  cursor: not-allowed;
}

.joint-value-group {
  display: flex;
  align-items: center;
  gap: 2px;
  flex: 0 0 auto;
}

.step-btn {
  width: 20px;
  height: 24px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--line);
  background: var(--panel-raised);
  color: var(--muted);
  padding: 0;
}

.step-btn:hover:not(:disabled) {
  background: var(--paper-deep);
  color: var(--ink);
  border-color: var(--line-strong);
}

.step-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.joint-value {
  width: 55px;
  height: 24px;
  border: 1px solid var(--line-strong);
  background: var(--white);
  display: flex;
  align-items: center;
  padding: 0 4px 0 5px;
}

.joint-value:focus-within {
  border-color: var(--ink);
}

.joint-value input {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: 0;
  background: transparent;
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: 10px;
  text-align: right;
  padding: 0;
  font-variant-numeric: tabular-nums;
  -moz-appearance: textfield;
}

.joint-value input::-webkit-outer-spin-button,
.joint-value input::-webkit-inner-spin-button {
  appearance: none;
  margin: 0;
}

.joint-value span {
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 8px;
  margin-left: 2px;
}

.jog-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 0 3px;
  border-top: 1px solid var(--line);
}

.gripper-panel {
  padding: 12px 13px 0;
}

.gripper-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.gripper-head .micro {
  color: var(--muted-soft);
  font-size: 8px;
}

.gripper-head strong {
  display: block;
  margin-top: 3px;
  font-size: 13px;
  font-weight: 700;
}

.gripper-state {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 22px;
  border: 1px solid var(--line);
  background: var(--paper);
  padding: 0 7px;
  color: var(--muted);
  font-size: 9px;
  white-space: nowrap;
}

.gripper-state i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--muted-soft);
}

.gripper-state.open,
.gripper-state.closed {
  color: var(--green);
  border-color: #bfcfc4;
  background: var(--green-soft);
}

.gripper-state.open i,
.gripper-state.closed i {
  background: var(--green);
}

.gripper-state.moving {
  color: var(--amber);
  border-color: #ddcda8;
  background: var(--amber-soft);
}

.gripper-state.moving i {
  background: var(--amber);
  animation: gripper-pulse 700ms ease-in-out infinite alternate;
}

.gripper-visual {
  margin-top: 9px;
  border: 1px solid #3b3f36;
  background: var(--stage);
  min-height: 156px;
  display: flex;
  align-items: stretch;
  overflow: hidden;
}

.gripper-visual svg {
  display: block;
  width: 100%;
  height: auto;
  min-height: 156px;
}

.gauge-grid line {
  stroke: #30342c;
  stroke-width: 1;
}

.gauge-ticks line {
  stroke: #6d7264;
  stroke-width: 1;
}

.gauge-ticks text {
  fill: #8d9284;
  font-family: var(--font-mono);
  font-size: 7.5px;
}

.gripper-hardware .steel {
  fill: #8b8f82;
  stroke: #a5a899;
  stroke-width: 0.8;
}

.gripper-hardware .graphite {
  fill: #252921;
  stroke: #54594c;
  stroke-width: 0.8;
}

.gripper-hardware .bolt {
  fill: #c1bbae;
}

.jaw-pair .jaw {
  fill: #d5cfc1;
  stroke: #a5a193;
  stroke-width: 0.7;
}

.jaw-pair .jaw-accent {
  fill: var(--orange);
}

.opening-dimension line {
  stroke: #d0c8b8;
  stroke-width: 1;
  marker-start: none;
  marker-end: none;
}

.visual-percent {
  fill: #e5ded0;
  font-family: var(--font-mono);
  font-size: 15px;
  font-weight: 500;
}

.gripper-numbers {
  display: grid;
  grid-template-columns: 1fr 1fr 1.25fr;
  gap: 1px;
  background: var(--line);
  border: 1px solid var(--line);
  border-top: 0;
}

.gripper-numbers > div {
  background: var(--panel-raised);
  padding: 7px 8px 6px;
  min-width: 0;
}

.gripper-numbers span {
  display: block;
  color: var(--muted);
  font-size: 8px;
}

.gripper-numbers b {
  display: block;
  margin-top: 2px;
  color: var(--ink);
  font-size: 13px;
  line-height: 1.1;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.gripper-numbers b small {
  color: var(--muted);
  font-size: 8px;
  margin-left: 1px;
}

.gripper-numbers > div:last-child b {
  font-family: var(--font-mono);
  font-size: 8px;
  color: var(--muted);
  letter-spacing: 0.02em;
}

.gripper-actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
  margin-top: 10px;
}

.gripper-btn {
  height: 39px;
  font-size: 10.5px;
  gap: 7px;
}

.gripper-btn:hover:not(:disabled) {
  border-color: var(--orange);
  color: var(--orange-dark);
}

.gripper-slider-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--line);
}

.gripper-slider-head .micro {
  color: var(--muted);
  font-size: 8px;
}

.gripper-slider-head .mono {
  color: var(--ink-soft);
  font-size: 10px;
}

.gripper-range {
  width: 100%;
  margin-top: 5px;
}

.gripper-scale {
  display: flex;
  justify-content: space-between;
  color: var(--muted-soft);
  font-size: 8px;
  margin-top: 1px;
}

.gripper-note {
  margin-top: 9px;
  padding: 8px 9px;
  border: 1px solid var(--line);
  background: var(--paper);
  color: var(--muted);
  font-size: 8.8px;
  line-height: 1.5;
}

.gripper-note.warn-note {
  border-color: #ddcda8;
  background: var(--amber-soft);
  color: var(--amber);
}

.gripper-note.live-note {
  border-color: #bfcfc4;
  background: var(--green-soft);
  color: var(--green);
}

.gripper-note.danger-note {
  border-color: #e4b4ac;
  background: var(--red-soft);
  color: var(--red);
}

.gripper-protocol {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-top: 8px;
  padding: 6px 0;
  border-top: 1px solid var(--line);
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 7.5px;
  word-break: break-all;
}

.gripper-protocol .micro {
  color: var(--muted);
  white-space: nowrap;
  font-family: var(--font-ui);
}

@keyframes gripper-pulse {
  from { opacity: 0.45; }
  to { opacity: 1; }
}

.jog-step {
  display: flex;
  align-items: center;
  gap: 8px;
}

.jog-step .micro {
  color: var(--muted-soft);
  font-size: 8px;
}

.segmented.tiny {
  padding: 2px;
  border-radius: 3px;
}

.segmented.tiny button {
  height: 21px;
  padding: 0 7px;
  font-family: var(--font-mono);
  font-size: 9px;
  font-weight: 500;
}

.limits-note {
  display: flex;
  align-items: center;
  gap: 5px;
  color: var(--green);
  font-size: 9px;
}

.cartesian-panel {
  padding: 12px 13px 0;
}

.subhead-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 8px;
  letter-spacing: 0.04em;
  margin-bottom: 8px;
}

.text-link {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  border: 0;
  background: transparent;
  color: var(--orange-dark);
  font-family: var(--font-ui);
  font-size: 9.5px;
  font-weight: 600;
  padding: 2px 0;
}

.text-link:hover {
  color: var(--orange-dark);
  text-decoration: underline;
  text-underline-offset: 2px;
}

.cart-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 7px;
}

.cart-field {
  position: relative;
  display: grid;
  grid-template-columns: 21px minmax(0, 1fr);
  grid-template-rows: 1fr;
  align-items: center;
  height: 35px;
  border: 1px solid var(--line-strong);
  background: var(--white);
  padding: 0 18px 0 6px;
}

.cart-field:focus-within {
  border-color: var(--ink);
}

.cart-field .axis-label {
  font-family: var(--font-mono);
  font-size: 8.5px;
  color: var(--muted);
}

.cart-field .axis-label.axis-x {
  color: var(--orange-dark);
}

.cart-field input {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: 0;
  background: transparent;
  padding: 0;
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--ink);
  text-align: right;
  font-variant-numeric: tabular-nums;
  -moz-appearance: textfield;
}

.cart-field input::-webkit-outer-spin-button,
.cart-field input::-webkit-inner-spin-button {
  appearance: none;
  margin: 0;
}

.cart-field em {
  position: absolute;
  right: 5px;
  top: 50%;
  transform: translateY(-50%);
  color: var(--muted-soft);
  font-style: normal;
  font-family: var(--font-mono);
  font-size: 7px;
  pointer-events: none;
}

.cart-jog-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: 13px 0 7px;
}

.cart-jog-head .micro {
  color: var(--muted-soft);
  font-size: 8px;
}

.cart-jog-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 5px;
}

.cart-jog {
  height: 31px;
  border: 1px solid var(--line);
  background: var(--panel-raised);
  display: flex;
  align-items: stretch;
}

.cart-jog-label {
  flex: 1;
  display: flex;
  align-items: center;
  padding-left: 6px;
  color: var(--muted);
  font-size: 8.5px;
  border-right: 1px solid var(--line);
}

.cart-jog button {
  width: 25px;
  border: 0;
  background: transparent;
  color: var(--muted);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
}

.cart-jog button + button {
  border-left: 1px solid var(--line);
}

.cart-jog button:hover:not(:disabled) {
  background: var(--paper-deep);
  color: var(--ink);
}

.cart-jog button:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.cart-submit {
  width: 100%;
  margin-top: 12px;
}

.cart-helper {
  margin-top: 7px;
  font-size: 9.5px;
}

.speed-block {
  margin: 13px 13px 0;
  padding: 10px 0 11px;
  border-top: 1px solid var(--line-strong);
}

.speed-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.speed-head .micro {
  color: var(--muted);
  font-size: 8px;
}

.speed-value {
  color: var(--ink);
  font-size: 15px;
  line-height: 1;
  font-weight: 500;
}

.speed-value small {
  color: var(--muted);
  font-size: 9px;
  margin-left: 2px;
}

.speed-slider-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 5px;
}

.speed-slider-row input[type='range'] {
  flex: 1;
}

.speed-kind {
  color: var(--muted);
  font-size: 9px;
  white-space: nowrap;
}

.quick-actions {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 5px;
  margin: 0 13px 10px;
}

.quick-actions .btn {
  padding: 0 6px;
  gap: 5px;
  font-size: 9.5px;
}

.status-summary {
  margin: 0 13px 10px;
  padding: 9px 0 7px;
  border-top: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.status-line {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 9px;
  color: var(--muted);
  font-size: 9px;
}

.status-line b {
  color: var(--ink-soft);
  font-size: 9px;
  font-weight: 500;
  text-align: right;
}

.status-line b.ok {
  color: var(--green);
}

.panel-hint {
  margin: 0 13px 10px;
  padding: 8px 9px;
  background: var(--paper);
  border: 1px solid var(--line);
  color: var(--muted);
  font-size: 9px;
  line-height: 1.55;
}

.control-foot {
  margin-top: auto;
  border-top: 1px solid var(--line);
  padding: 9px 13px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: var(--muted);
  font-size: 8.5px;
}

.foot-status {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.foot-status i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--muted-soft);
}

.foot-status.live i {
  background: var(--green);
}

.foot-status.warn i {
  background: var(--amber);
}

.foot-status.danger i {
  background: var(--red);
}

.foot-version {
  font-size: 8px;
  letter-spacing: 0.03em;
  color: var(--muted-soft);
}

@media (max-width: 1180px) {
  .control-panel {
    font-size: 12px;
  }
  .joint-name {
    font-size: 9.5px;
  }
  .control-head {
    padding-left: 13px;
  }
  .drive-strip,
  .joints-panel,
  .cartesian-panel {
    padding-left: 11px;
    padding-right: 11px;
  }
  .control-tabs {
    margin-left: 10px;
    margin-right: 10px;
  }
  .speed-block {
    margin-left: 11px;
    margin-right: 11px;
  }
  .quick-actions {
    margin-left: 11px;
    margin-right: 11px;
  }
}

@media (max-width: 900px) {
  .control-panel {
    border-left: 0;
    border-top: 1px solid var(--line-strong);
    height: auto;
    overflow: visible;
  }
  .joint-actual {
    display: none;
  }
  .joints-panel {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    column-gap: 12px;
  }
  .joints-head,
  .jog-meta {
    grid-column: 1 / -1;
  }
  .joint-row:nth-child(2) {
    border-top: 1px solid var(--line);
  }
  .speed-block {
    margin-top: 6px;
  }
}

@media (max-width: 640px) {
  .joints-panel {
    grid-template-columns: 1fr;
  }
  .drive-strip {
    align-items: flex-start;
  }
  .drive-strip .btn {
    flex: 0 0 auto;
  }
  .cart-grid {
    gap: 5px;
  }
  .control-tabs button {
    font-size: 9.5px;
    gap: 3px;
    padding: 0 2px;
  }
  .control-tabs button svg {
    width: 12px;
    height: 12px;
  }
  .gripper-panel {
    padding-left: 11px;
    padding-right: 11px;
  }
  .gripper-visual {
    min-height: 142px;
  }
  .gripper-visual svg {
    min-height: 142px;
  }
  .gripper-numbers > div {
    padding-left: 6px;
    padding-right: 6px;
  }
}
</style>
