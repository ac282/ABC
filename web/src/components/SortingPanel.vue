<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { AlertTriangle, Pause, Play, RotateCcw, ScanLine } from 'lucide-vue-next'

const status = ref(null)
const auto = ref(null)
const autoColor = ref('auto')
const autoBusy = ref(false)
const free = ref(null)
const freeBusy = ref(false)
const showTeach = ref(false)
const error = ref('')
const busy = ref('')
let timer = null

const analysis = computed(() => status.value?.last?.analysis || null)
const stateLabel = computed(() => {
  const map = {
    idle: '待机',
    running: '分拣中',
    paused: '已暂停',
    done: '本轮完成',
    error: '异常',
  }
  return map[status.value?.state] || status.value?.state || '未连接'
})
const orientationLabel = computed(() => {
  const map = { front: '正面', back: '反面', misaligned: '摆放不正', unknown: '未知' }
  return map[analysis.value?.orientation] || '--'
})
const destinationLabel = computed(() => {
  const map = { ganzhou: '赣州', nanchang: '南昌', shenzhen: '深圳', unknown: '未知' }
  return map[analysis.value?.destination] || '--'
})
const autoStateLabel = computed(() => {
  const map = { idle: '待机', running: '自动抓取中', done: '完成', error: '异常' }
  return map[auto.value?.state] || auto.value?.state || '待机'
})

const canStart = computed(
  () =>
    ['idle', 'done', 'error'].includes(status.value?.state) &&
    Boolean(status.value?.hardware) &&
    !(status.value?.missingPoses?.length),
)
const canPause = computed(() => status.value?.state === 'running')
const canResume = computed(() => status.value?.state === 'paused')

async function request(path, method = 'GET') {
  const response = await fetch(path, { method })
  if (!response.ok) throw new Error('HTTP ' + response.status)
  return await response.json()
}

async function load() {
  try {
    status.value = await request('/api/sorting/status')
    auto.value = await request('/api/auto/status')
    free.value = await request('/api/free/status')
    error.value = ''
  } catch (err) {
    error.value = '分拣服务不可用：' + (err?.message || err)
  }
}

async function startAuto() {
  autoBusy.value = true
  try {
    auto.value = await fetch('/api/auto/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ color: autoColor.value }),
    }).then((response) => response.json())
    error.value = ''
  } catch (err) {
    error.value = '自动抓取启动失败：' + (err?.message || err)
  } finally {
    autoBusy.value = false
  }
}

async function markPosition() {
  autoBusy.value = true
  try {
    auto.value = await fetch('/api/auto/mark', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ color: autoColor.value }),
    }).then((response) => response.json())
    error.value = ''
  } catch (err) {
    error.value = '标记位置失败：' + (err?.message || err)
  } finally {
    autoBusy.value = false
  }
}

async function grabMarked() {
  autoBusy.value = true
  try {
    const response = await fetch('/api/auto/mark-pick', { method: 'POST' })
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}))
      throw new Error(detail.detail || 'HTTP ' + response.status)
    }
    auto.value = await response.json()
    error.value = ''
  } catch (err) {
    error.value = '抓取标记位失败：' + (err?.message || err)
  } finally {
    autoBusy.value = false
  }
}

async function calibrateAuto() {
  autoBusy.value = true
  try {
    const response = await fetch('/api/auto/calibrate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ color: autoColor.value }),
    })
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}))
      throw new Error(detail.detail || 'HTTP ' + response.status)
    }
    auto.value = await response.json()
    error.value = ''
  } catch (err) {
    error.value = '夹爪点校准失败：' + (err?.message || err)
  } finally {
    autoBusy.value = false
  }
}

async function toggleFree() {
  freeBusy.value = true
  try {
    const path = free.value?.state === 'running' ? '/api/free/stop' : '/api/free/start'
    free.value = await request(path, 'POST')
    error.value = ''
  } catch (err) {
    error.value = '自由关节操作失败：' + (err?.message || err)
  } finally {
    freeBusy.value = false
  }
}

async function stopAuto() {
  autoBusy.value = true
  try {
    auto.value = await request('/api/auto/stop', 'POST')
  } catch (err) {
    error.value = '自动停止失败：' + (err?.message || err)
  } finally {
    autoBusy.value = false
  }
}

async function act(name, path) {
  busy.value = name
  try {
    status.value = await request(path, 'POST')
    error.value = ''
  } catch (err) {
    error.value = name + '失败：' + (err?.message || err)
  } finally {
    busy.value = ''
  }
}

onMounted(() => {
  load()
  timer = window.setInterval(load, 1200)
})
onBeforeUnmount(() => {
  if (timer) window.clearInterval(timer)
})
</script>

<template>
  <section class="sorting-panel" aria-label="慧眼分拣控制">
    <header class="sorting-head">
      <div>
        <span class="micro">NO-TEACH VISION PICK / SINGLE ARM</span>
        <strong>自动找色抓取</strong>
      </div>
      <div class="sorting-head-right">
        <span class="sorting-state" :class="auto?.state">{{ autoStateLabel }}</span>
        <button class="teach-toggle" type="button" @click="showTeach = !showTeach">
          {{ showTeach ? '收起示教' : '示教模式' }}
        </button>
      </div>
    </header>

    <div v-show="showTeach" class="sorting-stats">
      <div><b>{{ status?.stats?.total ?? 0 }}</b><span>总数</span></div>
      <div><b>{{ status?.stats?.front ?? 0 }}</b><span>正面</span></div>
      <div><b>{{ status?.stats?.back ?? 0 }}</b><span>反面</span></div>
      <div><b>{{ status?.stats?.flipped ?? 0 }}</b><span>翻面</span></div>
      <div><b>{{ status?.stats?.success ?? 0 }}</b><span>成功</span></div>
    </div>

    <div v-show="showTeach" class="sorting-result">
      <div class="sorting-line">
        <span>识别</span>
        <strong>{{ orientationLabel }}</strong>
        <span class="mono">ratio {{ analysis?.labelRatio ?? '--' }}</span>
      </div>
      <div class="sorting-line">
        <span>格口</span>
        <strong>{{ destinationLabel }}</strong>
        <span class="mono">{{ analysis?.bars ?? 0 }} bars</span>
      </div>
      <p>{{ status?.message || '等待开始' }}</p>
    </div>

    <div v-show="showTeach" v-if="status?.missingPoses?.length" class="sorting-warning">
      <AlertTriangle :size="11" />
      <span>缺少姿态：{{ status.missingPoses.join('、') }}</span>
    </div>
    <div v-if="error" class="sorting-warning">
      <AlertTriangle :size="11" />
      <span>{{ error }}</span>
    </div>

    <div v-show="showTeach" class="sorting-actions">
      <button type="button" :disabled="!canStart || busy" @click="act('开始', '/api/sorting/start')">
        <Play :size="11" />开始
      </button>
      <button type="button" :disabled="!canPause || busy" @click="act('暂停', '/api/sorting/pause')">
        <Pause :size="11" />暂停
      </button>
      <button type="button" :disabled="!canResume || busy" @click="act('继续', '/api/sorting/resume')">
        <Play :size="11" />继续
      </button>
      <button type="button" :disabled="busy" @click="act('识别', '/api/sorting/analyze')">
        <ScanLine :size="11" />识别一次
      </button>
      <button type="button" :disabled="busy" @click="act('复位', '/api/sorting/reset')">
        <RotateCcw :size="11" />复位
      </button>
    </div>
    <div class="auto-block">
      <div class="auto-head">
        <span>自动找色抓取</span>
        <span class="mono">{{ auto?.state || 'idle' }}</span>
      </div>
      <div class="auto-colors">
        <button
          v-for="item in [['auto','自动'],['red','红'],['green','绿'],['blue','蓝'],['yellow','黄']]"
          :key="item[0]"
          type="button"
          :class="['auto-color', item[0], { active: autoColor === item[0] }]"
          @click="autoColor = item[0]"
        >
          {{ item[1] }}
        </button>
        <button class="auto-run" type="button" :disabled="autoBusy || auto?.state === 'running'" @click="startAuto">
          自动夹取
        </button>
        <button type="button" :disabled="autoBusy || auto?.state !== 'running'" @click="stopAuto">停</button>
      </div>
      <div class="auto-colors" style="margin-top: 6px">
        <button type="button" :disabled="autoBusy" @click="markPosition">标记位置</button>
        <button type="button" :disabled="autoBusy" @click="grabMarked">抓取标记位</button>
        <button type="button" class="stop-all" @click="stopAuto">停止</button>
      </div>
      <p class="auto-msg">{{ auto?.message || '会先搜索画面，再对准、靠近、夹起，最后回起始位置放下' }}</p>
      <p class="auto-msg mono">夹爪点：{{ auto?.target?.[0] ?? '--' }}, {{ auto?.target?.[1] ?? '--' }}</p>
      <p class="auto-msg mono">识别：{{ auto?.last?.found ? '有目标' : '无目标' }} · 面积 {{ auto?.last?.area ?? 0 }} · 中心 {{ auto?.last?.center?.[0] ?? '--' }}, {{ auto?.last?.center?.[1] ?? '--' }}</p>
    </div>

    <footer class="sorting-foot">
      <span>{{ status?.singleArm ? '单臂模式' : '多臂模式' }}</span>
      <span class="mono">{{ status?.elapsed ?? 0 }}s</span>
    </footer>
  </section>
</template>

<style scoped>
.sorting-panel {
  position: absolute;
  right: 14px;
  bottom: 14px;
  z-index: 8;
  width: 306px;
  padding: 10px;
  border: 1px solid rgba(210, 205, 190, 0.2);
  border-radius: 8px;
  background: rgba(20, 22, 18, 0.9);
  box-shadow: 0 12px 30px rgba(0, 0, 0, 0.35);
  backdrop-filter: blur(12px);
  color: #e8e4d8;
}
.sorting-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; }
.sorting-head .micro { display: block; color: #8e9282; font-family: var(--font-mono, monospace); font-size: 7px; letter-spacing: .08em; }
.sorting-head strong { display: block; margin-top: 3px; font-size: 13px; font-weight: 650; letter-spacing: .04em; }
.sorting-head-right { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; }
.teach-toggle { padding: 2px 5px; border: 1px solid rgba(210,205,190,.18); border-radius: 3px; background: transparent; color: #8e9282; font-size: 7px; cursor: pointer; }
.teach-toggle:hover { color: #d8d5c9; border-color: #6a6f5f; }
.sorting-state { padding: 3px 7px; border: 1px solid #4a4e43; border-radius: 99px; color: #c8cbbd; font-family: var(--font-mono, monospace); font-size: 8px; }
.sorting-state.running { border-color: #4ca3ff; color: #83c4ff; }
.sorting-state.done { border-color: #4fd18b; color: #7be3aa; }
.sorting-state.error { border-color: #d35b48; color: #ff9a88; }
.sorting-state.paused { border-color: #d2a14e; color: #f1c776; }
.sorting-stats { display: grid; grid-template-columns: repeat(5, 1fr); gap: 3px; margin-top: 9px; }
.sorting-stats div { padding: 5px 2px; border: 1px solid rgba(210, 205, 190, .1); border-radius: 4px; text-align: center; }
.sorting-stats b { display: block; color: #f1eee5; font-family: var(--font-mono, monospace); font-size: 15px; font-weight: 600; line-height: 1.1; }
.sorting-stats span { color: #8e9282; font-size: 8px; }
.sorting-result { margin-top: 8px; padding: 7px 8px; border-left: 2px solid #4ca3ff; background: rgba(76, 163, 255, .06); }
.sorting-line { display: flex; align-items: center; gap: 7px; font-size: 9px; }
.sorting-line + .sorting-line { margin-top: 3px; }
.sorting-line span:first-child { width: 32px; color: #8e9282; }
.sorting-line strong { color: #f1eee5; font-size: 10px; }
.sorting-line .mono { margin-left: auto; color: #9da38f; font-family: var(--font-mono, monospace); font-size: 8px; }
.sorting-result p { margin: 6px 0 0; color: #b8b9ab; font-size: 9px; line-height: 1.45; }
.sorting-warning { display: flex; align-items: flex-start; gap: 5px; margin-top: 7px; color: #e8b46b; font-size: 8.5px; line-height: 1.4; }
.sorting-actions { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 9px; }
.sorting-actions button { display: inline-flex; align-items: center; gap: 4px; padding: 5px 7px; border: 1px solid #4c5044; border-radius: 4px; background: #262922; color: #dedacd; font-size: 9px; cursor: pointer; }
.sorting-actions button:hover:not(:disabled) { border-color: #7e8571; background: #30342b; }
.sorting-actions button:disabled { opacity: .34; cursor: not-allowed; }
.auto-block { margin-top: 9px; padding-top: 8px; border-top: 1px solid rgba(210, 205, 190, .14); }
.auto-head { display: flex; justify-content: space-between; color: #c9cbbc; font-size: 9px; }
.auto-head .mono { color: #777b6d; font-family: var(--font-mono, monospace); font-size: 8px; }
.auto-colors { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 6px; }
.auto-colors button { padding: 4px 7px; border: 1px solid #4c5044; border-radius: 4px; background: #262922; color: #dedacd; font-size: 9px; cursor: pointer; }
.auto-colors button.active { border-color: #4ca3ff; color: #83c4ff; }
.auto-colors button.auto-color.red.active { border-color: #d35b48; color: #ff9a88; }
.auto-colors button.auto-color.green.active { border-color: #4fd18b; color: #7be3aa; }
.auto-colors button.auto-color.blue.active { border-color: #4ca3ff; color: #83c4ff; }
.auto-colors button.auto-color.yellow.active { border-color: #d2a14e; color: #f1c776; }
.auto-colors button.auto-run { margin-left: auto; border-color: #4c8f68; color: #8fe0b3; }
.auto-colors button.stop-all { border-color: #d35b48; color: #ff9a88; font-weight: 700; }
.auto-colors button:disabled { opacity: .34; cursor: not-allowed; }
.auto-msg { margin: 6px 0 0; color: #9da38f; font-size: 8.5px; line-height: 1.4; }
.free-row { display: flex; align-items: center; gap: 6px; margin-top: 7px; }
.free-row button { padding: 4px 7px; border: 1px solid #4c5044; border-radius: 4px; background: #262922; color: #dedacd; font-size: 9px; cursor: pointer; }
.free-row button:hover:not(:disabled) { border-color: #7e8571; background: #30342b; }
.free-row button:disabled { opacity: .4; }
.free-row span { color: #777b6d; font-size: 8px; }
.sorting-foot { display: flex; justify-content: space-between; margin-top: 7px; color: #777b6d; font-size: 8px; }
@media (max-width: 900px) { .sorting-panel { width: 260px; } }
</style>
