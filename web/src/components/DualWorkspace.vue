<script setup>
import { ref } from 'vue'

const loading = ref(true)
// Cache-busting version: bump it whenever dual.html changes so browsers cannot
// keep showing an old copy (that is why a new button "was not there").
const iframeSrc = '/dual.html?v=16'
</script>

<template>
  <section class="dual-workspace">
    <header class="dual-bar">
      <strong>双机操控台</strong>
      <span class="hint">左：1 号臂 COM16 · 相机 8101　／　右：2 号臂 COM15 · 相机 8102</span>
      <span v-if="loading" class="hint">载入中…</span>
    </header>
    <iframe
      class="dual-frame"
      :src="iframeSrc"
      title="AXIS 双机操控台"
      @load="loading = false"
    ></iframe>
  </section>
</template>

<style scoped>
.dual-workspace {
  display: flex;
  flex-direction: column;
  min-height: 0;
  height: 100%;
  width: 100%;
}
.dual-bar {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 8px 16px;
  border-bottom: 1px solid var(--line, #1e2630);
  font-size: 12px;
}
.dual-bar strong {
  font-size: 13px;
  letter-spacing: 0.4px;
}
.hint {
  color: var(--dim, #7d8b99);
}
.dual-frame {
  flex: 1;
  width: 100%;
  min-height: 0;
  border: 0;
  background: #0b0d10;
}
</style>
