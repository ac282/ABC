<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  samples: { type: Array, default: () => [] },
  compact: { type: Boolean, default: false },
  initial: { type: Array, default: () => [0, 1, 2] },
})

const colors = ['#191c18', '#e65420', '#3f6c58', '#8d6415', '#5c6d80', '#974b54']
const visible = ref(new Set(props.initial))
const hovered = ref(null)

const width = 760
const height = computed(() => (props.compact ? 154 : 238))
const pad = computed(() => (props.compact
  ? { left: 32, right: 32, top: 12, bottom: 17 }
  : { left: 42, right: 42, top: 16, bottom: 26 }))

const recent = computed(() => props.samples.slice(-220))
const yDomain = computed(() => {
  if (!recent.value.length) return [-180, 180]
  let min = Infinity
  let max = -Infinity
  for (const sample of recent.value) {
    for (const index of visible.value) {
      const value = Number(sample.joints?.[index])
      if (Number.isFinite(value)) {
        min = Math.min(min, value)
        max = Math.max(max, value)
      }
    }
  }
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [-180, 180]
  const padding = Math.max(12, (max - min) * 0.16)
  const lower = Math.max(-370, Math.floor((min - padding) / 10) * 10)
  const upper = Math.min(370, Math.ceil((max + padding) / 10) * 10)
  if (upper - lower < 40) {
    const center = (upper + lower) / 2
    return [center - 20, center + 20]
  }
  return [lower, upper]
})

const xRange = computed(() => {
  const first = recent.value[0]?.t || 0
  const last = recent.value[recent.value.length - 1]?.t || first + 1
  return { first, last: last > first ? last : first + 1 }
})

const chartWidth = computed(() => width - pad.value.left - pad.value.right)
const chartHeight = computed(() => height.value - pad.value.top - pad.value.bottom)

function xFor(time) {
  const ratio = (time - xRange.value.first) / (xRange.value.last - xRange.value.first)
  return pad.value.left + Math.max(0, Math.min(1, ratio)) * chartWidth.value
}

function yFor(value) {
  const [lo, hi] = yDomain.value
  const ratio = (Number(value) - lo) / (hi - lo || 1)
  return pad.value.top + (1 - Math.max(0, Math.min(1, ratio))) * chartHeight.value
}

function pathFor(index) {
  const points = []
  for (const sample of recent.value) {
    const value = Number(sample.joints?.[index])
    if (!Number.isFinite(value)) continue
    points.push(xFor(sample.t) + ',' + yFor(value))
  }
  return points.length ? 'M' + points.join(' L') : ''
}

const latest = computed(() => {
  const last = recent.value[recent.value.length - 1]
  if (!last) return [0, 0, 0, 0, 0, 0]
  return last.joints || [0, 0, 0, 0, 0, 0]
})

const yTicks = computed(() => {
  const [lo, hi] = yDomain.value
  const ticks = []
  for (let i = 0; i <= 4; i += 1) ticks.push(lo + ((hi - lo) * i) / 4)
  return ticks
})

const startLabel = computed(() => timeLabel(recent.value[0]?.t))
const endLabel = computed(() => timeLabel(recent.value[recent.value.length - 1]?.t))

function timeLabel(value) {
  if (!value) return '--:--:--'
  return new Date(value).toLocaleTimeString('zh-CN', {
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

function toggle(index) {
  const next = new Set(visible.value)
  if (next.has(index)) {
    if (next.size === 1) return
    next.delete(index)
  } else {
    next.add(index)
  }
  visible.value = next
}

function endpoint(index) {
  const last = recent.value[recent.value.length - 1]
  if (!last) return null
  const value = last.joints?.[index]
  if (!Number.isFinite(value)) return null
  return { x: xFor(last.t), y: yFor(value), value }
}
</script>

<template>
  <div class="joint-trace" :class="{ compact }">
    <div class="trace-top">
      <div class="legend" role="group" aria-label="遥测曲线显示">
        <button
          v-for="(color, index) in colors"
          :key="index"
          type="button"
          class="legend-item"
          :class="{ off: !visible.has(index), hovered: hovered === index }"
          :aria-pressed="visible.has(index)"
          @click="toggle(index)"
          @mouseenter="hovered = index"
          @mouseleave="hovered = null"
        >
          <i :style="{ background: color }"></i>
          <span>J{{ index + 1 }}</span>
          <b class="mono">{{ Number(latest[index]).toFixed(1) }}°</b>
        </button>
      </div>
      <span class="trace-window mono">{{ startLabel }} — {{ endLabel }}</span>
    </div>

    <div class="trace-canvas">
      <svg
        :viewBox="'0 0 ' + width + ' ' + height"
        preserveAspectRatio="none"
        role="img"
        aria-label="关节角度实时趋势"
      >
        <g class="grid">
          <line
            v-for="tick in yTicks"
            :key="tick"
            :x1="pad.left"
            :x2="width - pad.right"
            :y1="yFor(tick)"
            :y2="yFor(tick)"
          />
          <line :x1="pad.left" :x2="pad.left" :y1="pad.top" :y2="height - pad.bottom" class="axis" />
        </g>
        <g class="axis-labels">
          <text
            v-for="tick in yTicks"
            :key="tick"
            :x="pad.left - 7"
            :y="yFor(tick) + 3"
            text-anchor="end"
          >
            {{ Math.round(tick) }}°
          </text>
          <text :x="pad.left" :y="height - 4" text-anchor="start">{{ startLabel }}</text>
          <text :x="width - pad.right" :y="height - 4" text-anchor="end">{{ endLabel }}</text>
        </g>
        <g class="series">
          <path
            v-for="(color, index) in colors"
            v-show="visible.has(index)"
            :key="index"
            :d="pathFor(index)"
            fill="none"
            :stroke="color"
            :class="{ hovered: hovered === index }"
            vector-effect="non-scaling-stroke"
          />
        </g>
        <g v-if="!recent.length" class="empty">
          <text :x="width / 2" :y="height / 2" text-anchor="middle">等待遥测数据</text>
        </g>
        <g v-for="(color, index) in colors" :key="'end-' + index">
          <template v-if="visible.has(index) && endpoint(index)">
            <circle
              :cx="endpoint(index).x"
              :cy="endpoint(index).y"
              r="2.4"
              :fill="color"
              vector-effect="non-scaling-stroke"
            />
            <text
              v-if="!compact"
              :x="endpoint(index).x + 6"
              :y="endpoint(index).y + 3"
              :fill="color"
              class="end-label"
            >
              J{{ index + 1 }}
            </text>
          </template>
        </g>
      </svg>
    </div>
  </div>
</template>

<style scoped>
.joint-trace {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  width: 100%;
  overflow: hidden;
}

.trace-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 24px;
  margin-bottom: 1px;
}

.legend {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 20px;
  border: 1px solid transparent;
  background: transparent;
  padding: 0 4px;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 8.5px;
  line-height: 1;
  transition: border-color 140ms ease, color 140ms ease, opacity 140ms ease;
}

.legend-item:hover,
.legend-item.hovered {
  border-color: var(--line);
  color: var(--ink);
}

.legend-item.off {
  opacity: 0.35;
}

.legend-item.off b {
  color: var(--muted-soft);
}

.legend-item i {
  width: 5px;
  height: 5px;
  display: block;
  flex: 0 0 5px;
}

.legend-item span {
  font-family: var(--font-ui);
  font-size: 8.5px;
}

.legend-item b {
  font-weight: 500;
  font-size: 8.5px;
  color: var(--ink-soft);
}

.trace-window {
  color: var(--muted-soft);
  font-size: 8px;
  white-space: nowrap;
}

.trace-canvas {
  flex: 1;
  min-height: 0;
  position: relative;
  overflow: hidden;
}

.trace-canvas svg {
  display: block;
  width: 100%;
  height: 100%;
  min-height: 0;
}

.grid line {
  stroke: var(--line);
  stroke-width: 1;
  vector-effect: non-scaling-stroke;
}

.grid line.axis {
  stroke: var(--line-strong);
}

.axis-labels text {
  fill: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 8px;
}

.series path {
  stroke-width: 1.25;
  stroke-linejoin: round;
  stroke-linecap: round;
}

.series path.hovered {
  stroke-width: 2;
}

.end-label {
  font-family: var(--font-ui);
  font-size: 8px;
}

.empty text {
  fill: var(--muted-soft);
  font-family: var(--font-ui);
  font-size: 11px;
}

.compact .trace-top {
  min-height: 20px;
}

.compact .legend-item {
  height: 17px;
  padding: 0 3px;
  font-size: 8px;
}

.compact .legend-item b {
  display: none;
}

.compact .trace-window {
  font-size: 7.5px;
}

.compact .trace-canvas svg {
  min-height: 0;
}
</style>
