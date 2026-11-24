<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  ArrowDown,
  ArrowUp,
  ChevronRight,
  CircleDot,
  FilePlus2,
  Pause,
  Play,
  Plus,
  Save,
  Square,
  Trash2,
} from 'lucide-vue-next'
import { useRobot } from '../stores/robot'
import { formatNumber } from '../lib/kinematics'
import TrajectoryPlot from './TrajectoryPlot.vue'

const store = useRobot()
const { state, bootstrap, actions, busy, ui, hardwareMode } = store

const draft = ref(null)
const baseSignature = ref('')
const selectedIndex = ref(0)
const deleteArmed = ref(false)
const saveNote = ref('')
let deleteTimer = null

const programs = computed(() => bootstrap.programs || [])
const currentProgramRunning = computed(
  () => state.program?.id === draft.value?.id && state.program?.status === 'running',
)
const currentProgramPaused = computed(
  () => state.program?.id === draft.value?.id && state.program?.status === 'paused',
)
const anyProgramActive = computed(() => ['running', 'paused'].includes(state.program?.status))
const anotherProgramActive = computed(
  () => anyProgramActive.value && state.program?.id !== draft.value?.id,
)
const locked = computed(() => anyProgramActive.value)
const selectedStep = computed(() => draft.value?.steps?.[selectedIndex.value] || null)
const signature = computed(() => (draft.value ? JSON.stringify({
  name: draft.value.name,
  description: draft.value.description,
  steps: draft.value.steps.map((step) => ({
    name: step.name,
    joints: step.joints,
    speed: step.speed,
    dwell: step.dwell,
    enabled: step.enabled,
  })),
}) : ''))
const dirty = computed(() => Boolean(draft.value) && signature.value !== baseSignature.value)
const canRun = computed(() => {
  if (!draft.value?.steps?.length) return false
  if (state.safety.estop) return false
  if (hardwareMode.value && !state.safety.driveEnabled) return false
  return !anotherProgramActive.value
})
const runLabel = computed(() => {
  if (currentProgramRunning.value) return '暂停'
  if (currentProgramPaused.value) return '继续'
  return '运行程序'
})
const activeStepIndex = computed(() => {
  if (state.program?.id === draft.value?.id && ['running', 'paused', 'completed'].includes(state.program?.status)) {
    return state.program.index
  }
  return selectedIndex.value
})
const programStatus = computed(() => {
  if (state.program?.id !== draft.value?.id) return anotherProgramActive.value ? '其他程序运行中' : '待命'
  if (state.program.status === 'running') return '运行中'
  if (state.program.status === 'paused') return '已暂停'
  if (state.program.status === 'completed') return '已完成'
  if (state.program.status === 'stopped') return '已停止'
  return '待命'
})
const progress = computed(() => (state.program?.id === draft.value?.id ? state.program?.progress || 0 : 0))
const canStart = computed(() => {
  if (currentProgramRunning.value || currentProgramPaused.value) return true
  return canRun.value && !busy.programRun
})

function makeStep(index) {
  return {
    id: 'step-' + Date.now().toString(36) + '-' + index,
    name: '点位 ' + index,
    joints: state.joints.map((value) => Number(value.toFixed(2))),
    speed: Math.round(Number(state.speed) || 30),
    dwell: 0.4,
    enabled: true,
  }
}

function loadProgram(program) {
  if (!program) {
    draft.value = null
    baseSignature.value = ''
    return
  }
  draft.value = {
    id: program.id,
    name: program.name,
    description: program.description || '',
    sample: Boolean(program.sample),
    createdAt: program.createdAt,
    updatedAt: program.updatedAt,
    steps: (program.steps || []).map((step, index) => ({
      id: step.id || 'step-' + index,
      name: step.name || '步骤 ' + (index + 1),
      joints: [...step.joints],
      speed: Number(step.speed ?? 30),
      dwell: Number(step.dwell ?? 0.3),
      enabled: step.enabled !== false,
    })),
  }
  baseSignature.value = JSON.stringify({
    name: draft.value.name,
    description: draft.value.description,
    steps: draft.value.steps.map((step) => ({
      name: step.name,
      joints: step.joints,
      speed: step.speed,
      dwell: step.dwell,
      enabled: step.enabled,
    })),
  })
  selectedIndex.value = Math.min(selectedIndex.value, Math.max(0, draft.value.steps.length - 1))
  deleteArmed.value = false
}

function syncFromSelection() {
  const program = programs.value.find((item) => item.id === ui.selectedProgramId)
  if (!program) {
    if (!draft.value) return
    if (dirty.value) {
      saveNote.value = '未保存修改已保留在当前草稿'
      return
    }
    draft.value = null
    return
  }
  if (draft.value?.id === program.id && dirty.value) return
  loadProgram(program)
}

watch(
  () => ui.selectedProgramId,
  () => syncFromSelection(),
  { immediate: true },
)

watch(
  () => bootstrap.programs,
  () => {
    if (!draft.value) syncFromSelection()
  },
  { deep: false },
)

watch(
  () => [state.program?.id, state.program?.index, state.program?.status],
  () => {
    if (!state.program || state.program.id !== draft.value?.id) return
    if (state.program.status === 'running' || state.program.status === 'paused') {
      selectedIndex.value = Math.min(state.program.index, (draft.value?.steps?.length || 1) - 1)
    }
  },
)

function selectStep(index) {
  selectedIndex.value = index
}

function addStep() {
  if (!draft.value || locked.value) return
  const step = makeStep(draft.value.steps.length + 1)
  draft.value.steps.push(step)
  selectedIndex.value = draft.value.steps.length - 1
  saveNote.value = '已记录当前位姿，保存后生效'
}

function removeSelectedStep() {
  if (!draft.value || locked.value || !selectedStep.value) return
  if (draft.value.steps.length <= 1) {
    saveNote.value = '程序至少保留一个步骤'
    return
  }
  draft.value.steps.splice(selectedIndex.value, 1)
  selectedIndex.value = Math.max(0, selectedIndex.value - 1)
}

function moveStep(direction) {
  if (!draft.value || locked.value) return
  const target = selectedIndex.value + direction
  if (target < 0 || target >= draft.value.steps.length) return
  const [step] = draft.value.steps.splice(selectedIndex.value, 1)
  draft.value.steps.splice(target, 0, step)
  selectedIndex.value = target
}

function replaceWithCurrent() {
  if (!selectedStep.value || locked.value) return
  selectedStep.value.joints = state.joints.map((value) => Number(value.toFixed(2)))
  selectedStep.value.speed = Math.round(Number(state.speed) || selectedStep.value.speed)
  saveNote.value = '已用当前位姿替换步骤目标'
}

function toggleStep(step) {
  if (locked.value) return
  step.enabled = !step.enabled
}

function normalizeDraft() {
  if (!draft.value) return
  draft.value.name = draft.value.name.trim() || '未命名程序'
  for (const step of draft.value.steps) {
    step.name = (step.name || '未命名步骤').slice(0, 40)
    step.speed = Math.min(100, Math.max(5, Number(step.speed) || 30))
    step.dwell = Math.min(30, Math.max(0, Number(step.dwell) || 0))
    step.joints = step.joints.map((value) => Number(Number(value).toFixed(2)))
  }
}

async function saveProgram({ runAfter = false } = {}) {
  if (!draft.value || busy.saveProgram) return null
  normalizeDraft()
  const payload = {
    id: draft.value.id || null,
    name: draft.value.name,
    description: draft.value.description,
    createdAt: draft.value.createdAt,
    sample: false,
    steps: draft.value.steps.map((step) => ({
      id: step.id,
      name: step.name,
      joints: step.joints,
      speed: step.speed,
      dwell: step.dwell,
      enabled: step.enabled,
    })),
  }
  const result = await actions.saveProgram(payload)
  if (!result) return null
  ui.selectedProgramId = result.id
  loadProgram(result)
  saveNote.value = '程序已保存至本地工作区'
  if (runAfter) {
    await actions.runProgram(result.id)
  }
  return result
}

function toggleRun() {
  if (currentProgramRunning.value) {
    actions.pauseProgram()
    return
  }
  if (currentProgramPaused.value) {
    actions.resumeProgram()
    return
  }
  if (!draft.value) return
  if (dirty.value) {
    saveProgram({ runAfter: true })
  } else {
    actions.runProgram(draft.value.id)
  }
}

function stopProgram() {
  actions.stopProgram()
}

async function createProgram() {
  if (busy.saveProgram) return
  const now = new Date()
  const time = now.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
  const payload = {
    id: null,
    name: '新程序 ' + time,
    description: '',
    steps: [makeStep(1)],
    sample: false,
  }
  const result = await actions.saveProgram(payload)
  if (result) {
    ui.selectedProgramId = result.id
    loadProgram(result)
    selectedIndex.value = 0
    saveNote.value = '新程序已创建。点击“记录当前位姿”继续示教。'
  }
}

async function deleteProgram() {
  if (!draft.value || locked.value) return
  if (!deleteArmed.value) {
    deleteArmed.value = true
    window.clearTimeout(deleteTimer)
    deleteTimer = window.setTimeout(() => (deleteArmed.value = false), 4000)
    return
  }
  deleteArmed.value = false
  window.clearTimeout(deleteTimer)
  const deletedId = draft.value.id
  const result = await actions.deleteProgram(deletedId)
  if (result) {
    const next = programs.value.find((program) => program.id !== deletedId)
    ui.selectedProgramId = next?.id || ''
    if (next) loadProgram(next)
    else {
      draft.value = null
      baseSignature.value = ''
    }
  }
}

function formatAngle(value) {
  return (value >= 0 ? '+' : '') + Number(value).toFixed(1)
}

function dateLabel(value) {
  if (!value) return '未保存'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function onBeforeUnload(event) {
  if (dirty.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}

onMounted(() => {
  window.addEventListener('beforeunload', onBeforeUnload)
  if (!draft.value) syncFromSelection()
})

onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', onBeforeUnload)
  window.clearTimeout(deleteTimer)
})

watch(
  () => ui.sequenceHint,
  (hint) => {
    if (hint) {
      saveNote.value = hint
      ui.sequenceHint = ''
    }
  },
  { immediate: true },
)
</script>

<template>
  <section class="sequence-workspace">
    <div class="sequence-main">
      <div class="sequence-top">
        <div class="sequence-title">
          <span class="sequence-mark"></span>
          <div>
            <h2>轨迹程序</h2>
            <p>程序步骤 · 轨迹预览 · 运行控制</p>
          </div>
        </div>
        <div class="sequence-top-meta">
          <span class="sequence-count mono">{{ draft?.steps?.length || 0 }} <small>STEPS</small></span>
          <span class="status-chip" :class="{ live: currentProgramRunning, warn: currentProgramPaused }">
            <i></i>{{ programStatus }}
          </span>
        </div>
      </div>

      <div class="sequence-toolbar">
        <div class="program-picker-row">
          <span class="section-label">PROGRAM</span>
          <select
            class="select sequence-select"
            :value="ui.selectedProgramId"
            aria-label="选择程序"
            @change="ui.selectedProgramId = $event.target.value"
          >
            <option v-if="!programs.length" value="">暂无程序</option>
            <option v-for="program in programs" :key="program.id" :value="program.id">
              {{ program.name }}
            </option>
          </select>
          <span v-if="draft?.sample" class="chip amber">示例</span>
          <span v-if="dirty" class="chip orange">未保存</span>
        </div>
        <div class="sequence-toolbar-actions">
          <button class="btn sm" type="button" :disabled="!!busy.saveProgram || locked" @click="createProgram">
            <FilePlus2 :size="13" :stroke-width="1.7" />
            新建
          </button>
          <button
            class="btn sm"
            type="button"
            :disabled="!draft || !!busy.saveProgram || locked"
            @click="saveProgram()"
          >
            <Save :size="13" :stroke-width="1.7" />
            保存
          </button>
          <button
            class="btn sm delete-btn"
            :class="{ armed: deleteArmed }"
            type="button"
            :disabled="!draft || locked || !!busy.deleteProgram"
            @click="deleteProgram"
          >
            <Trash2 :size="13" :stroke-width="1.7" />
            {{ deleteArmed ? '确认删除' : '删除' }}
          </button>
        </div>
      </div>

      <div v-if="!draft" class="sequence-empty">
        <div class="empty-graphic" aria-hidden="true">
          <span></span><span></span><span></span>
        </div>
        <strong>尚未选择程序</strong>
        <p>新建一条程序，然后用机械臂当前位置记录示教点。每一步都保存六个关节目标和停留时间。</p>
        <button class="btn primary" type="button" @click="createProgram">
          <FilePlus2 :size="14" :stroke-width="1.7" />
          新建程序
        </button>
      </div>

      <template v-else>
        <div class="step-table" role="table" aria-label="程序步骤">
          <div class="step-table-head" role="row">
            <span>序号</span>
            <span>步骤名称</span>
            <span>关节目标 / DEG</span>
            <span>速度</span>
            <span>停留</span>
            <span>启用</span>
            <span>顺序</span>
          </div>

          <div class="step-table-scroll">
            <div
              v-for="(step, index) in draft.steps"
              :key="step.id"
              class="step-row"
              :class="{ selected: selectedIndex === index, running: activeStepIndex === index && currentProgramRunning }"
              role="row"
              tabindex="0"
              @click="selectStep(index)"
              @keydown.enter="selectStep(index)"
              @keydown.space.prevent="selectStep(index)"
            >
              <span class="step-no mono">{{ String(index + 1).padStart(2, '0') }}</span>
              <span class="step-title">
                <b>{{ step.name }}</b>
                <small>{{ step.dwell }}s 停留</small>
              </span>
              <span class="joint-summary mono">
                <template v-for="(value, jointIndex) in step.joints" :key="jointIndex">
                  <span class="joint-pair"><i>J{{ jointIndex + 1 }}</i>{{ formatAngle(value) }}</span>
                </template>
              </span>
              <span class="step-cell mono">{{ step.speed }}<small>%</small></span>
              <span class="step-cell mono">{{ Number(step.dwell).toFixed(1) }}<small>s</small></span>
              <span class="step-cell">
                <input
                  class="step-check"
                  type="checkbox"
                  :checked="step.enabled"
                  :disabled="locked"
                  :aria-label="'启用步骤 ' + (index + 1)"
                  @click.stop
                  @change="toggleStep(step)"
                />
              </span>
              <span class="step-actions" @click.stop>
                <button
                  type="button"
                  class="mini-action"
                  :disabled="locked || index === 0"
                  title="上移"
                  @click="selectStep(index); moveStep(-1)"
                >
                  <ArrowUp :size="12" :stroke-width="1.8" />
                </button>
                <button
                  type="button"
                  class="mini-action"
                  :disabled="locked || index === draft.steps.length - 1"
                  title="下移"
                  @click="selectStep(index); moveStep(1)"
                >
                  <ArrowDown :size="12" :stroke-width="1.8" />
                </button>
              </span>
            </div>
            <button class="add-step-row" type="button" :disabled="locked" @click="addStep">
              <Plus :size="13" :stroke-width="1.8" />
              记录当前位姿为下一步
              <span class="add-step-hint mono">CURRENT POSE → STEP {{ String(draft.steps.length + 1).padStart(2, '0') }}</span>
            </button>
          </div>
        </div>

        <div class="sequence-bottom">
          <div class="sequence-hint">
            <CircleDot :size="13" :stroke-width="1.7" />
            <span v-if="saveNote">{{ saveNote }}</span>
            <span v-else-if="locked">程序正在运行，参数编辑已锁定。可暂停或停止后继续编辑。</span>
            <span v-else>选择步骤查看参数。记录当前位姿会追加一个关节目标。</span>
          </div>
          <button
            class="btn sm"
            type="button"
            :disabled="locked || !draft"
            @click="addStep"
          >
            <Plus :size="13" :stroke-width="1.8" />
            记录当前位姿
          </button>
        </div>
      </template>
    </div>

    <aside class="sequence-aside">
      <div class="aside-scroll">
        <TrajectoryPlot
          :steps="draft?.steps || []"
          :current-joints="state.joints"
          :active-index="activeStepIndex"
        />

        <div class="run-panel">
          <div class="run-panel-head">
            <div>
              <span class="section-label">PLAYBACK</span>
              <strong>{{ currentProgramRunning ? '正在执行' : currentProgramPaused ? '执行暂停' : '程序待命' }}</strong>
            </div>
            <span class="run-progress mono">{{ progress.toFixed(0) }}<small>%</small></span>
          </div>
          <div class="progress-track"><i :style="{ width: progress + '%' }"></i></div>
          <div class="run-panel-row">
            <button
              class="btn primary run-main"
              type="button"
              :disabled="!canStart || !!busy.programPause || !!busy.programResume"
              :title="!currentProgramRunning && !currentProgramPaused && (dirty ? '保存后运行' : '运行当前程序')"
              @click="toggleRun"
            >
              <component :is="currentProgramRunning ? Pause : Play" :size="14" :stroke-width="1.8" fill="currentColor" />
              {{ runLabel }}
            </button>
            <button
              class="btn sm stop-main"
              type="button"
              :disabled="!anyProgramActive || !!busy.programStop"
              @click="stopProgram"
            >
              <Square :size="11" :stroke-width="2" fill="currentColor" />
              停止
            </button>
          </div>
          <p v-if="hardwareMode && !state.safety.driveEnabled" class="run-warning">
            物理输出未使能。请先在手动控制区开启输出，再运行程序。
          </p>
          <p v-else-if="dirty" class="run-note">运行前会自动保存当前编辑内容。</p>
          <p v-else class="run-note">程序按步骤顺序执行，并在每步停留设定时间。</p>
        </div>

        <div class="step-inspector">
          <div class="inspector-head">
            <div>
              <span class="section-label">STEP PARAMETERS</span>
              <strong>{{ selectedStep ? '步骤 ' + String(selectedIndex + 1).padStart(2, '0') : '未选择步骤' }}</strong>
            </div>
            <span v-if="selectedStep" class="inspector-state mono">{{ selectedStep.enabled ? 'ENABLED' : 'SKIPPED' }}</span>
          </div>

          <template v-if="selectedStep">
            <label class="inspector-field">
              <span>步骤名称</span>
              <input v-model="selectedStep.name" class="field" :disabled="locked" maxlength="40" />
            </label>

            <div class="inspector-two">
              <label class="inspector-field">
                <span>速度 / %</span>
                <input v-model.number="selectedStep.speed" type="number" min="5" max="100" class="field" :disabled="locked" />
              </label>
              <label class="inspector-field">
                <span>停留 / s</span>
                <input v-model.number="selectedStep.dwell" type="number" min="0" max="30" step="0.1" class="field" :disabled="locked" />
              </label>
            </div>

            <div class="joint-target-block">
              <div class="joint-target-head">
                <span>关节目标</span>
                <span class="mono">DEG</span>
              </div>
              <div class="joint-target-grid">
                <div v-for="(value, index) in selectedStep.joints" :key="index" class="joint-target">
                  <span class="mono">J{{ index + 1 }}</span>
                  <b class="mono">{{ formatAngle(value) }}</b>
                </div>
              </div>
            </div>

            <button
              class="btn sm replace-btn"
              type="button"
              :disabled="locked"
              @click="replaceWithCurrent"
            >
              <CircleDot :size="13" :stroke-width="1.8" />
              用当前位姿替换目标
            </button>

            <div class="inspector-actions">
              <button
                class="btn sm"
                type="button"
                :disabled="locked || selectedIndex === 0"
                @click="moveStep(-1)"
              >
                <ArrowUp :size="12" :stroke-width="1.8" />
                上移
              </button>
              <button
                class="btn sm"
                type="button"
                :disabled="locked || selectedIndex === draft.steps.length - 1"
                @click="moveStep(1)"
              >
                <ArrowDown :size="12" :stroke-width="1.8" />
                下移
              </button>
              <button class="btn sm remove-btn" type="button" :disabled="locked" @click="removeSelectedStep">
                <Trash2 :size="12" :stroke-width="1.8" />
                删除
              </button>
            </div>
          </template>
          <div v-else class="inspector-empty">从左侧选择一个步骤，查看并调整参数。</div>
        </div>

        <div class="program-meta">
          <div><span>程序</span><b>{{ draft?.name || '—' }}</b></div>
          <div><span>更新时间</span><b class="mono">{{ dateLabel(draft?.updatedAt) }}</b></div>
          <div><span>步骤</span><b class="mono">{{ draft?.steps?.length || 0 }}</b></div>
        </div>
      </div>
    </aside>
  </section>
</template>

<style scoped>
.sequence-workspace {
  height: 100%;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 372px;
  background: var(--paper);
}

.sequence-main {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--paper);
}

.sequence-top {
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

.sequence-title {
  display: flex;
  align-items: center;
  gap: 11px;
}

.sequence-mark {
  width: 3px;
  height: 29px;
  background: var(--orange);
}

.sequence-title h2 {
  font-size: 17px;
  line-height: 1.1;
  font-weight: 720;
  letter-spacing: 0.01em;
}

.sequence-title p {
  margin-top: 4px;
  color: var(--muted);
  font-size: 9.5px;
}

.sequence-top-meta {
  display: flex;
  align-items: center;
  gap: 13px;
}

.sequence-count {
  color: var(--ink);
  font-size: 18px;
  line-height: 1;
  font-weight: 500;
}

.sequence-count small {
  color: var(--muted);
  font-size: 8px;
  letter-spacing: 0.08em;
  margin-left: 3px;
}

.status-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 23px;
  padding: 0 8px;
  border: 1px solid var(--line);
  background: var(--panel);
  color: var(--muted);
  font-size: 9.5px;
}

.status-chip i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--muted-soft);
}

.status-chip.live {
  color: var(--green);
  border-color: #bfcfc4;
  background: var(--green-soft);
}

.status-chip.live i {
  background: var(--green);
}

.status-chip.warn {
  color: var(--amber);
  border-color: #ddcda8;
  background: var(--amber-soft);
}

.status-chip.warn i {
  background: var(--amber);
}

.sequence-toolbar {
  flex: 0 0 52px;
  min-height: 52px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 20px;
  border-bottom: 1px solid var(--line);
  background: var(--panel);
}

.program-picker-row {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.program-picker-row .section-label {
  color: var(--muted-soft);
  font-size: 8px;
  white-space: nowrap;
}

.sequence-select {
  width: min(260px, 34vw);
  height: 30px;
  font-size: 11px;
  font-weight: 600;
}

.sequence-toolbar-actions {
  display: flex;
  align-items: center;
  gap: 5px;
}

.delete-btn {
  color: var(--muted);
  box-shadow: none;
  background: transparent;
  border-color: transparent;
}

.delete-btn:hover {
  color: var(--red);
  border-color: #deb4ae;
  background: var(--red-soft);
}

.delete-btn.armed {
  color: #fff;
  background: var(--red);
  border-color: var(--red);
}

.delete-btn.armed:hover {
  background: var(--red-deep);
}

.sequence-empty {
  flex: 1;
  min-height: 300px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 32px;
  gap: 9px;
  color: var(--muted);
}

.empty-graphic {
  display: flex;
  align-items: flex-end;
  gap: 5px;
  height: 45px;
  margin-bottom: 7px;
}

.empty-graphic span {
  display: block;
  width: 11px;
  border: 1px solid var(--line-strong);
  background: var(--panel-raised);
}

.empty-graphic span:nth-child(1) {
  height: 20px;
}

.empty-graphic span:nth-child(2) {
  height: 33px;
}

.empty-graphic span:nth-child(3) {
  height: 45px;
  border-color: var(--orange);
}

.sequence-empty strong {
  color: var(--ink);
  font-size: 15px;
}

.sequence-empty p {
  max-width: 390px;
  font-size: 11px;
  line-height: 1.7;
  margin-bottom: 8px;
}

.step-table {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: 0 20px;
}

.step-table-head,
.step-row {
  display: grid;
  grid-template-columns: 38px minmax(125px, 0.9fr) minmax(250px, 1.7fr) 54px 54px 42px 62px;
  align-items: center;
  gap: 10px;
}

.step-table-head {
  flex: 0 0 32px;
  min-height: 32px;
  border-bottom: 1px solid var(--line-strong);
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 8px;
  letter-spacing: 0.02em;
}

.step-table-head span:nth-child(2) {
  padding-left: 1px;
}

.step-table-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 5px 0 10px;
}

.step-row {
  min-height: 59px;
  padding: 5px 5px 5px 3px;
  border-bottom: 1px solid var(--line);
  cursor: pointer;
  transition: background 130ms ease;
  outline-offset: -2px;
}

.step-row:hover {
  background: rgba(255, 255, 255, 0.48);
}

.step-row.selected {
  background: var(--panel-raised);
  box-shadow: inset 0 0 0 1px var(--line-strong);
}

.step-row.running {
  background: #fdf3ed;
}

.step-row.running .step-no {
  color: var(--orange-dark);
}

.step-no {
  color: var(--muted-soft);
  font-size: 9px;
  padding-left: 3px;
}

.step-row.running .step-no::after,
.step-row.selected:not(.running) .step-no::after {
  content: '';
  display: block;
  width: 5px;
  height: 5px;
  margin-top: 4px;
  background: var(--orange);
}

.step-row.selected:not(.running) .step-no::after {
  background: var(--line-strong);
}

.step-title {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.step-title b {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--ink);
  font-size: 11px;
  font-weight: 600;
}

.step-title small {
  color: var(--muted-soft);
  font-size: 8.5px;
}

.joint-summary {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  overflow: hidden;
  color: var(--muted);
  font-size: 8px;
  white-space: nowrap;
}

.joint-pair {
  display: inline-flex;
  align-items: baseline;
  gap: 2px;
}

.joint-pair i {
  color: var(--muted-soft);
  font-style: normal;
  font-size: 7px;
}

.step-cell {
  color: var(--ink-soft);
  font-size: 9.5px;
  white-space: nowrap;
}

.step-cell small {
  color: var(--muted-soft);
  font-size: 7.5px;
  margin-left: 1px;
}

.step-check {
  width: 13px;
  height: 13px;
  margin: 0;
  accent-color: var(--orange);
  cursor: pointer;
}

.step-actions {
  display: flex;
  align-items: center;
  gap: 1px;
  justify-content: flex-end;
}

.mini-action {
  width: 24px;
  height: 24px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--muted);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
}

.mini-action:hover:not(:disabled) {
  border-color: var(--line);
  background: var(--white);
  color: var(--ink);
}

.mini-action:disabled {
  opacity: 0.28;
  cursor: not-allowed;
}

.add-step-row {
  width: 100%;
  min-height: 39px;
  margin-top: 6px;
  border: 1px dashed var(--line-strong);
  background: transparent;
  color: var(--muted);
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 0 10px;
  font-size: 9.5px;
  text-align: left;
  transition: background 140ms ease, border-color 140ms ease, color 140ms ease;
}

.add-step-row:hover:not(:disabled) {
  border-color: var(--orange);
  background: var(--panel-raised);
  color: var(--ink);
}

.add-step-row:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.add-step-hint {
  margin-left: auto;
  color: var(--muted-soft);
  font-size: 7.5px;
  letter-spacing: 0.02em;
}

.sequence-bottom {
  flex: 0 0 47px;
  min-height: 47px;
  border-top: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 20px;
  background: var(--panel);
}

.sequence-hint {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--muted);
  font-size: 9.5px;
  min-width: 0;
}

.sequence-hint svg {
  color: var(--orange);
  flex: 0 0 auto;
}

.sequence-hint span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sequence-aside {
  min-width: 0;
  min-height: 0;
  border-left: 1px solid var(--line-strong);
  background: var(--panel);
  overflow: hidden;
}

.aside-scroll {
  height: 100%;
  overflow-y: auto;
  padding: 13px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.run-panel {
  border: 1px solid var(--line);
  background: var(--panel-raised);
  padding: 11px 12px;
}

.run-panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.run-panel-head .section-label {
  font-size: 8px;
  color: var(--muted-soft);
}

.run-panel-head strong {
  display: block;
  margin-top: 3px;
  font-size: 12px;
  font-weight: 650;
}

.run-progress {
  font-size: 17px;
  line-height: 1;
  color: var(--ink);
  font-weight: 500;
}

.run-progress small {
  font-size: 8px;
  color: var(--muted);
  margin-left: 2px;
}

.progress-track {
  height: 2px;
  background: var(--line);
  margin: 10px 0 11px;
  overflow: hidden;
}

.progress-track i {
  display: block;
  height: 100%;
  background: var(--orange);
  transition: width 250ms var(--ease);
}

.run-panel-row {
  display: flex;
  gap: 5px;
}

.run-main {
  flex: 1;
}

.stop-main {
  flex: 0 0 70px;
}

.run-note,
.run-warning {
  margin-top: 8px;
  color: var(--muted);
  font-size: 8.5px;
  line-height: 1.45;
}

.run-warning {
  color: var(--amber);
}

.step-inspector {
  border: 1px solid var(--line);
  background: var(--panel-raised);
  padding: 11px 12px;
}

.inspector-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 8px;
  margin-bottom: 10px;
}

.inspector-head .section-label {
  display: block;
  color: var(--muted-soft);
  font-size: 8px;
}

.inspector-head strong {
  display: block;
  margin-top: 3px;
  font-size: 12px;
  font-weight: 650;
}

.inspector-state {
  color: var(--green);
  font-size: 7.5px;
}

.inspector-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin-bottom: 8px;
}

.inspector-field > span {
  color: var(--muted);
  font-size: 9px;
}

.inspector-field .field {
  height: 31px;
  font-family: var(--font-ui);
  font-size: 11px;
}

.inspector-two {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.inspector-two .field {
  font-family: var(--font-mono);
}

.joint-target-block {
  margin-top: 2px;
  border-top: 1px solid var(--line);
  padding-top: 9px;
}

.joint-target-head {
  display: flex;
  justify-content: space-between;
  color: var(--muted);
  font-size: 9px;
  margin-bottom: 6px;
}

.joint-target-head .mono {
  color: var(--muted-soft);
  font-size: 7.5px;
}

.joint-target-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 3px;
}

.joint-target {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 4px;
  padding: 5px 6px;
  background: var(--paper);
  border: 1px solid var(--line);
}

.joint-target span {
  color: var(--muted-soft);
  font-size: 7px;
}

.joint-target b {
  color: var(--ink-soft);
  font-size: 9px;
  font-weight: 500;
}

.replace-btn {
  width: 100%;
  margin-top: 9px;
  font-size: 9.5px;
}

.inspector-actions {
  display: grid;
  grid-template-columns: 1fr 1fr 1fr;
  gap: 4px;
  margin-top: 6px;
}

.inspector-actions .btn {
  font-size: 9px;
  padding: 0 4px;
}

.remove-btn:hover:not(:disabled) {
  color: var(--red);
  border-color: #deb4ae;
  background: var(--red-soft);
}

.inspector-empty {
  min-height: 110px;
  display: flex;
  align-items: center;
  justify-content: center;
  text-align: center;
  color: var(--muted);
  font-size: 10px;
  line-height: 1.6;
  border: 1px dashed var(--line);
  padding: 20px;
}

.program-meta {
  border-top: 1px solid var(--line);
  padding-top: 9px;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.program-meta div {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  font-size: 8.5px;
  color: var(--muted);
}

.program-meta b {
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--ink-soft);
  font-weight: 500;
}

@media (max-width: 1180px) {
  .sequence-workspace {
    grid-template-columns: minmax(0, 1fr) 334px;
  }
  .step-table,
  .sequence-top,
  .sequence-toolbar,
  .sequence-bottom {
    padding-left: 14px;
    padding-right: 14px;
  }
  .step-table-head,
  .step-row {
    grid-template-columns: 34px minmax(112px, 0.9fr) minmax(200px, 1.6fr) 48px 48px 36px 52px;
    gap: 7px;
  }
  .joint-summary {
    gap: 6px;
  }
  .sequence-aside {
    width: auto;
  }
}

@media (max-width: 900px) {
  .sequence-workspace {
    display: flex;
    flex-direction: column;
    height: auto;
  }
  .sequence-main {
    min-height: 540px;
  }
  .sequence-aside {
    border-left: 0;
    border-top: 1px solid var(--line-strong);
  }
  .aside-scroll {
    height: auto;
    overflow: visible;
    display: grid;
    grid-template-columns: 1fr 1fr;
    align-items: start;
  }
  .trajectory-plot,
  .program-meta {
    grid-column: 1 / -1;
  }
  .step-table {
    min-height: 300px;
  }
}

@media (max-width: 680px) {
  .sequence-top {
    padding: 0 12px;
  }
  .sequence-title p,
  .sequence-count {
    display: none;
  }
  .sequence-toolbar {
    height: auto;
    min-height: 52px;
    padding: 7px 12px;
    align-items: flex-start;
    flex-wrap: wrap;
  }
  .program-picker-row {
    width: 100%;
  }
  .sequence-select {
    width: 100%;
  }
  .sequence-toolbar-actions {
    width: 100%;
    justify-content: flex-end;
  }
  .step-table {
    padding: 0 12px;
  }
  .step-table-head,
  .step-row {
    grid-template-columns: 30px minmax(115px, 1fr) 46px 38px 54px;
  }
  .step-table-head span:nth-child(3),
  .step-table-head span:nth-child(5),
  .step-row .joint-summary,
  .step-row .step-cell:nth-of-type(4) {
    display: none;
  }
  .sequence-bottom {
    padding: 0 12px;
  }
  .sequence-hint {
    max-width: calc(100% - 130px);
  }
  .aside-scroll {
    display: flex;
  }
}
</style>
