<script setup>
import { nextTick, ref, watch } from 'vue'
import { BookOpen, CircleAlert, Cable, Hand, ShieldCheck, X } from 'lucide-vue-next'
import { useRobot } from '../stores/robot'

const { ui, state, bootstrap } = useRobot()
const dialogRef = ref(null)

watch(
  () => ui.helpOpen,
  async (open) => {
    if (open) {
      await nextTick()
      if (dialogRef.value && !dialogRef.value.open) dialogRef.value.showModal()
    } else if (dialogRef.value?.open) {
      dialogRef.value.close()
    }
  },
)

function close() {
  ui.helpOpen = false
}

function onDialogClose() {
  ui.helpOpen = false
}

function onDialogClick(event) {
  if (event.target === dialogRef.value) close()
}
</script>

<template>
  <dialog
    ref="dialogRef"
    class="help-dialog"
    aria-labelledby="help-title"
    @close="onDialogClose"
    @click="onDialogClick"
  >
    <div class="help-inner">
      <header class="dialog-head help-head">
        <div>
          <div class="dialog-kicker">
            <BookOpen :size="14" :stroke-width="1.7" />
            <span>FIELD GUIDE / 0.1</span>
          </div>
          <h2 id="help-title">操作与安全指南</h2>
        </div>
        <button class="icon-btn" type="button" aria-label="关闭" @click="close">
          <X :size="17" :stroke-width="1.7" />
        </button>
      </header>

      <div class="help-body">
        <section class="help-section">
          <div class="help-section-title">
            <Hand :size="15" :stroke-width="1.6" />
            <h3>从链路到动作</h3>
          </div>
          <ol class="help-steps">
            <li>
              <span class="step-num mono">01</span>
              <p><b>确认链路。</b>顶栏设备按钮显示端口与协议。未知协议保持“只读监听”，系统不会发送握手或运动指令。</p>
            </li>
            <li>
              <span class="step-num mono">02</span>
              <p><b>手动使能。</b>只有选择可写协议后，控制面板才会出现“使能输出”。第一次使能需要二次确认。使能前操作仅驱动孪生模型。</p>
            </li>
            <li>
              <span class="step-num mono">03</span>
              <p><b>低速确认。</b>把速度倍率降到 20% 以下，用单轴点动确认方向、零位与关节限位。不要在未确认方向时运行整段程序。</p>
            </li>
            <li>
              <span class="step-num mono">04</span>
              <p><b>示教与回放。</b>在“轨迹”或底部示教条记录当前位姿，保存程序后运行。首次回放建议手指停留在物理急停上。</p>
            </li>
            <li>
              <span class="step-num mono">05</span>
              <p><b>末端夹爪。</b>控制面板第三页签提供张开、闭合和 0–100% 开口设定。选择自定义 ASCII 时，夹爪模板为 <code>customProtocol.gripper</code>。</p>
            </li>
          </ol>
        </section>

        <section class="help-section">
          <div class="help-section-title">
            <Cable :size="15" :stroke-width="1.6" />
            <h3>硬件协议</h3>
          </div>
          <div class="help-box">
            <p>
              当前检测：<span class="mono">{{ bootstrap.ports?.[0]?.device || '无串口' }}</span> ·
              <span>{{ bootstrap.ports?.[0]?.description || '仿真模型' }}</span>
            </p>
            <p>
              默认协议是只读监听。已知固件时，可在设备链路中选择 <b>AXIS JSON Lines</b> 或<b>自定义 ASCII</b>。
              自定义模板位于 <code>data/settings.json</code> 的 <code>customProtocol</code> 字段。
            </p>
            <p>
              JSON 桥接器最小命令：<code>{"type":"move","joints":[0,0,0,0,0,0],"speed":30}</code>。
              关节单位是度，速度是百分比。系统每 90 ms 最多下发一次目标。
            </p>
          </div>
        </section>

        <section class="help-section safety-section">
          <div class="help-section-title">
            <ShieldCheck :size="15" :stroke-width="1.6" />
            <h3>安全边界</h3>
          </div>
          <p class="safety-copy">
            本应用是监督控制与可视化层，不是经过认证的安全控制器。软件限位、急停和速度限制不能替代物理急停、安全继电器、围栏或风险评估。调试真实机械臂时保持工作空间无人，并随时可切断动力。
          </p>
          <div class="safety-grid">
            <div>
              <span>当前模式</span>
              <b>{{ state.connection.open ? state.connection.port + ' / ' + state.connection.protocolLabel : '仿真' }}</b>
            </div>
            <div>
              <span>物理输出</span>
              <b :class="{ warn: !state.safety.physicalOutput }">{{ state.safety.physicalOutput ? '使能' : '关闭' }}</b>
            </div>
            <div>
              <span>软件急停</span>
              <b :class="{ danger: state.safety.estop }">{{ state.safety.estop ? '锁定' : '未触发' }}</b>
            </div>
            <div>
              <span>姿态源</span>
              <b>{{ state.safety.syncSource === 'hardware' ? '硬件回传' : '运动学模型' }}</b>
            </div>
          </div>
        </section>

        <div class="help-warning">
          <CircleAlert :size="15" :stroke-width="1.7" />
          <p>如果设备对任何查询都没有响应，不要用随机指令试探。先确认机械臂型号、固件协议与引脚定义。</p>
        </div>
      </div>

      <footer class="dialog-foot help-foot">
        <span class="mono">AXIS A6 · MOTION CONSOLE</span>
        <button class="btn primary" type="button" @click="close">关闭</button>
      </footer>
    </div>
  </dialog>
</template>

<style scoped>
.help-dialog {
  width: min(610px, calc(100vw - 28px));
  max-height: calc(100dvh - 36px);
  padding: 0;
  border: 1px solid var(--ink);
  border-radius: 6px;
  background: var(--panel);
  color: var(--ink);
  box-shadow: var(--shadow-float);
  overflow: hidden;
}

.help-dialog::backdrop {
  background: rgba(25, 28, 24, 0.48);
  backdrop-filter: blur(2px);
}

.help-dialog[open] {
  animation: dialog-in 190ms var(--ease);
}

.help-inner {
  display: flex;
  flex-direction: column;
  max-height: calc(100dvh - 36px);
}

.help-head {
  background: var(--panel-raised);
}

.dialog-kicker {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 7.5px;
  letter-spacing: 0.08em;
}

.help-head h2 {
  margin-top: 5px;
  font-size: 18px;
  line-height: 1.1;
  font-weight: 720;
}

.help-body {
  padding: 3px 18px 16px;
  overflow-y: auto;
}

.help-section {
  padding: 16px 0;
  border-bottom: 1px solid var(--line);
}

.help-section:last-of-type {
  border-bottom: 0;
}

.help-section-title {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-bottom: 10px;
  color: var(--ink);
}

.help-section-title svg {
  color: var(--orange);
}

.help-section-title h3 {
  margin: 0;
  font-size: 12px;
  font-weight: 650;
}

.help-steps {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.help-steps li {
  display: flex;
  align-items: flex-start;
  gap: 9px;
}

.step-num {
  flex: 0 0 22px;
  color: var(--orange-dark);
  font-size: 8px;
  padding-top: 2px;
}

.help-steps p {
  margin: 0;
  color: var(--muted);
  font-size: 10px;
  line-height: 1.6;
}

.help-steps b {
  color: var(--ink-soft);
  font-weight: 650;
}

.help-box {
  background: var(--paper);
  border: 1px solid var(--line);
  padding: 10px 11px;
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.help-box p {
  margin: 0;
  color: var(--muted);
  font-size: 9px;
  line-height: 1.6;
}

.help-box b {
  color: var(--ink-soft);
  font-weight: 650;
}

.help-box code {
  font-family: var(--font-mono);
  font-size: 8px;
  color: var(--ink-soft);
  background: var(--panel-raised);
  border: 1px solid var(--line);
  padding: 1px 3px;
  word-break: break-all;
}

.safety-copy {
  color: var(--muted);
  font-size: 9.5px;
  line-height: 1.65;
  margin-bottom: 10px;
}

.safety-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 1px;
  background: var(--line);
  border: 1px solid var(--line);
}

.safety-grid div {
  background: var(--panel-raised);
  padding: 8px 9px;
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
}

.safety-grid span {
  color: var(--muted);
  font-size: 8.5px;
}

.safety-grid b {
  color: var(--ink-soft);
  font-size: 9px;
  font-weight: 550;
}

.safety-grid b.warn {
  color: var(--amber);
}

.safety-grid b.danger {
  color: var(--red);
}

.help-warning {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: 14px;
  padding: 9px 10px;
  background: var(--amber-soft);
  border: 1px solid #dfcda6;
  color: var(--amber);
}

.help-warning svg {
  flex: 0 0 auto;
  margin-top: 1px;
}

.help-warning p {
  margin: 0;
  font-size: 9px;
  line-height: 1.55;
}

.help-foot {
  justify-content: space-between;
  background: var(--panel-raised);
}

.help-foot .mono {
  color: var(--muted-soft);
  font-size: 8px;
}

@keyframes dialog-in {
  from {
    opacity: 0;
    transform: translateY(8px) scale(0.99);
  }
}

@media (max-width: 560px) {
  .help-body {
    padding-left: 13px;
    padding-right: 13px;
  }
  .safety-grid {
    grid-template-columns: 1fr;
  }
}
</style>
