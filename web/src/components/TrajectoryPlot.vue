<script setup>
import { computed } from 'vue'
import { tipPosition } from '../lib/kinematics'

const props = defineProps({
  steps: { type: Array, default: () => [] },
  currentJoints: { type: Array, default: () => [24, -34, 68, 12, 46, 0] },
  activeIndex: { type: Number, default: -1 },
})

const width = 440
const height = 288
const pad = { left: 38, right: 22, top: 20, bottom: 34 }

const stepPoints = computed(() =>
  props.steps.map((step, index) => {
    const tip = tipPosition(step.joints)
    return { index, x: tip.x, y: tip.y, z: tip.z, name: step.name || '步骤 ' + (index + 1) }
  }),
)

const currentTip = computed(() => tipPosition(props.currentJoints))

const bounds = computed(() => {
  const points = stepPoints.value.length ? stepPoints.value : [currentTip.value]
  let minX = Infinity
  let maxX = -Infinity
  let minY = Infinity
  let maxY = -Infinity
  for (const point of points) {
    minX = Math.min(minX, point.x)
    maxX = Math.max(maxX, point.x)
    minY = Math.min(minY, point.y)
    maxY = Math.max(maxY, point.y)
  }
  const spanX = Math.max(320, maxX - minX)
  const spanY = Math.max(320, maxY - minY)
  const scale = Math.min((width - pad.left - pad.right) / (spanX * 1.25), (height - pad.top - pad.bottom) / (spanY * 1.25))
  const centerX = (minX + maxX) / 2
  const centerY = (minY + maxY) / 2
  return { minX, maxX, minY, maxY, scale, centerX, centerY }
})

function sx(x) {
  return width / 2 + (x - bounds.value.centerX) * bounds.value.scale
}

function sy(y) {
  return height / 2 + 10 - (y - bounds.value.centerY) * bounds.value.scale
}

const path = computed(() => {
  const points = stepPoints.value
  if (!points.length) return ''
  return points.map((point, index) => (index === 0 ? 'M' : 'L') + sx(point.x).toFixed(1) + ' ' + sy(point.y).toFixed(1)).join(' ')
})

const gridLines = computed(() => {
  const lines = []
  const baseY = sy(0)
  const baseX = sx(0)
  if (baseY > pad.top && baseY < height - pad.bottom) lines.push({ x1: pad.left, x2: width - pad.right, y1: baseY, y2: baseY, strong: true })
  if (baseX > pad.left && baseX < width - pad.right) lines.push({ x1: baseX, x2: baseX, y1: pad.top, y2: height - pad.bottom, strong: true })
  for (let i = 1; i <= 4; i += 1) {
    const y = pad.top + ((height - pad.top - pad.bottom) * i) / 5
    lines.push({ x1: pad.left, x2: width - pad.right, y1: y, y2: y, strong: false })
  }
  for (let i = 1; i <= 5; i += 1) {
    const x = pad.left + ((width - pad.left - pad.right) * i) / 6
    lines.push({ x1: x, x2: x, y1: pad.top, y2: height - pad.bottom, strong: false })
  }
  return lines
})

const selected = computed(() => stepPoints.value.find((point) => point.index === props.activeIndex) || null)
</script>

<template>
  <div class="trajectory-plot">
    <div class="plot-head">
      <div>
        <span class="section-label">轨迹空间投影</span>
        <span class="plot-sub">SIDE / X-Y</span>
      </div>
      <span class="plot-scale mono">AUTO · mm</span>
    </div>

    <div class="plot-canvas">
      <svg :viewBox="'0 0 ' + width + ' ' + height" preserveAspectRatio="xMidYMid meet" role="img" aria-label="轨迹空间投影图">
        <g class="plot-grid">
          <line
            v-for="(line, index) in gridLines"
            :key="index"
            :x1="line.x1"
            :x2="line.x2"
            :y1="line.y1"
            :y2="line.y2"
            :class="{ strong: line.strong }"
          />
        </g>

        <g class="plot-axis-labels">
          <text x="9" :y="height / 2 - 8" transform="rotate(-90 9, 18)">Y 高度</text>
          <text :x="width - 20" :y="height - 10" text-anchor="end">X 前向</text>
          <line :x1="pad.left" :x2="width - pad.right" :y1="height - pad.bottom + 1" :y2="height - pad.bottom + 1" />
        </g>

        <path v-if="path" :d="path" class="path-base" />
        <path v-if="path" :d="path" class="path-line" />

        <g
          v-for="point in stepPoints"
          :key="point.index"
          class="step-point"
          :class="{ active: point.index === activeIndex }"
        >
          <circle :cx="sx(point.x)" :cy="sy(point.y)" r="8.5" class="hit" />
          <circle :cx="sx(point.x)" :cy="sy(point.y)" r="3.4" class="point" />
          <text :x="sx(point.x) + 8" :y="sy(point.y) - 8">{{ String(point.index + 1).padStart(2, '0') }}</text>
        </g>

        <g class="current-point">
          <circle :cx="sx(currentTip.x)" :cy="sy(currentTip.y)" r="8" />
          <line :x1="sx(currentTip.x) - 12" :x2="sx(currentTip.x) + 12" :y1="sy(currentTip.y)" :y2="sy(currentTip.y)" />
          <line :x1="sx(currentTip.x)" :x2="sx(currentTip.x)" :y1="sy(currentTip.y) - 12" :y2="sy(currentTip.y) + 12" />
          <text :x="sx(currentTip.x) - 10" :y="sy(currentTip.y) + 16" text-anchor="end">TCP</text>
        </g>

        <g v-if="!steps.length" class="plot-empty">
          <text :x="width / 2" :y="height / 2 - 2" text-anchor="middle">尚无轨迹点位</text>
          <text :x="width / 2" :y="height / 2 + 16" text-anchor="middle" class="empty-sub">记录当前位姿以开始编程</text>
        </g>
      </svg>
    </div>

    <div class="plot-foot">
      <div class="plot-legend">
        <span><i class="legend-path"></i>运动路径</span>
        <span><i class="legend-point"></i>示教点</span>
        <span><i class="legend-tcp"></i>当前 TCP</span>
      </div>
      <div v-if="selected" class="selected-readout mono">
        {{ selected.name }} · X {{ selected.x.toFixed(0) }} / Y {{ selected.y.toFixed(0) }} / Z {{ selected.z.toFixed(0) }}
      </div>
    </div>
  </div>
</template>

<style scoped>
.trajectory-plot {
  display: flex;
  flex-direction: column;
  height: 302px;
  min-height: 302px;
  background: var(--panel-raised);
  border: 1px solid var(--line);
}

.plot-head {
  flex: 0 0 40px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 0 12px;
  border-bottom: 1px solid var(--line);
}

.plot-head > div {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.plot-head .section-label {
  color: var(--ink);
  font-size: 10px;
  letter-spacing: 0.04em;
}

.plot-sub {
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 7.5px;
  letter-spacing: 0.03em;
}

.plot-scale {
  color: var(--muted-soft);
  font-size: 7.5px;
}

.plot-canvas {
  flex: 1;
  min-height: 205px;
  background:
    linear-gradient(90deg, transparent 0 31px, var(--line) 31px 32px, transparent 32px),
    var(--panel-raised);
}

.plot-canvas svg {
  display: block;
  width: 100%;
  height: 100%;
}

.plot-grid line {
  stroke: #e2ded4;
  stroke-width: 1;
  vector-effect: non-scaling-stroke;
}

.plot-grid line.strong {
  stroke: #c9c4b8;
  stroke-dasharray: 3 4;
}

.plot-axis-labels text {
  fill: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 8px;
}

.plot-axis-labels line {
  stroke: var(--line-strong);
  stroke-width: 1;
  vector-effect: non-scaling-stroke;
}

.path-base {
  fill: none;
  stroke: #d7cfc3;
  stroke-width: 4.5;
  stroke-linejoin: round;
  stroke-linecap: round;
}

.path-line {
  fill: none;
  stroke: var(--orange);
  stroke-width: 1.4;
  stroke-linejoin: round;
  stroke-linecap: round;
  stroke-dasharray: 4 3;
}

.step-point {
  cursor: default;
}

.step-point .hit {
  fill: transparent;
}

.step-point .point {
  fill: var(--panel-raised);
  stroke: var(--ink);
  stroke-width: 1.3;
}

.step-point text {
  fill: var(--muted);
  font-family: var(--font-mono);
  font-size: 7.5px;
}

.step-point.active .point {
  fill: var(--orange);
  stroke: var(--orange);
}

.step-point.active text {
  fill: var(--orange-dark);
  font-weight: 600;
}

.current-point circle {
  fill: none;
  stroke: var(--green);
  stroke-width: 1;
  stroke-dasharray: 2 2;
}

.current-point line {
  stroke: var(--green);
  stroke-width: 1;
}

.current-point text {
  fill: var(--green);
  font-family: var(--font-mono);
  font-size: 7.5px;
}

.plot-empty text {
  fill: var(--muted);
  font-family: var(--font-ui);
  font-size: 11px;
}

.plot-empty text.empty-sub {
  fill: var(--muted-soft);
  font-size: 9px;
}

.plot-foot {
  flex: 0 0 auto;
  min-height: 31px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 9px;
  border-top: 1px solid var(--line);
  padding: 4px 11px;
}

.plot-legend {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--muted);
  font-size: 8px;
}

.plot-legend span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.plot-legend i {
  display: inline-block;
  width: 12px;
  height: 6px;
}

.legend-path {
  border-top: 1.5px dashed var(--orange);
  width: 12px;
}

.legend-point {
  border-radius: 50%;
  width: 5px !important;
  height: 5px !important;
  border: 1px solid var(--ink);
  background: var(--panel-raised);
}

.legend-tcp {
  border-radius: 50%;
  width: 5px !important;
  height: 5px !important;
  border: 1px dashed var(--green);
}

.selected-readout {
  color: var(--muted);
  font-size: 7.5px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
</style>
