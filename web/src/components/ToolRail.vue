<script setup>
import { Activity, Cable, CircleHelp, PanelsTopLeft, SlidersHorizontal, Spline } from 'lucide-vue-next'
import { useRobot } from '../stores/robot'

const { ui, state } = useRobot()

const modes = [
  { id: 'manual', label: '操控', icon: SlidersHorizontal, title: '手动操控台' },
  { id: 'dual', label: '双机', icon: PanelsTopLeft, title: '双机操控台（两台机械臂同屏）' },
  { id: 'sequence', label: '轨迹', icon: Spline, title: '轨迹程序' },
  { id: 'diagnostics', label: '诊断', icon: Activity, title: '系统诊断' },
]
</script>

<template>
  <nav class="tool-rail" aria-label="主导航">
    <div class="rail-group">
      <button
        v-for="mode in modes"
        :key="mode.id"
        class="rail-btn"
        :class="{ active: ui.mode === mode.id }"
        type="button"
        :title="mode.title"
        :aria-current="ui.mode === mode.id ? 'page' : undefined"
        @click="ui.mode = mode.id"
      >
        <component :is="mode.icon" :size="18" :stroke-width="1.65" />
        <span>{{ mode.label }}</span>
      </button>
    </div>

    <div class="rail-spacer"></div>
    <span class="rail-version">{{ state.safety.estop ? 'E-STOP' : 'SYS.06' }}</span>
    <div class="rail-rule"></div>

    <div class="rail-group bottom">
      <button
        class="rail-btn"
        type="button"
        title="设备链路"
        @click="ui.connectionOpen = true"
      >
        <Cable :size="17" :stroke-width="1.65" />
        <span>链路</span>
      </button>
      <button
        class="rail-btn"
        type="button"
        title="操作帮助"
        @click="ui.helpOpen = true"
      >
        <CircleHelp :size="17" :stroke-width="1.65" />
        <span>帮助</span>
      </button>
    </div>
  </nav>
</template>
