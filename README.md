# AXIS A6 · 六轴机械臂数字孪生操控系统

基于 **Vue 3 + Vite + HTML/CSS + Three.js + Python FastAPI + pyserial** 的六轴机械臂操控台。系统把数字孪生、关节/笛卡尔控制、示教程序、安全联锁和串口诊断放在同一套状态模型里。

![操控台](docs/screenshots/arm-beauty.png)

实机关节总线控制（MicroPython REPL 直控已接管，物理输出已使能）：

![实机关节](docs/screenshots/bus-joints.png)

末端夹爪页签（UART2 总线夹爪已接管）：

![末端夹爪](docs/screenshots/gripper-repl.png)

## 当前硬件状态

本机检测到并已核对的硬件：

- 串口：`COM10`
- USB 转串口：`USB-SERIAL CH340K`（WCH，VID:PID `1A86:7522`）
- 波特率：`115200`
- 控制器：**ESP32-D0WD-V3**，运行 **MicroPython v1.24.1**
- 原固件：`main.py → factory/z_main.py`
- USB 口是 **MicroPython REPL（UART0）**，原控制协议在 **UART2（GPIO16/17）**，所以直接向 USB 发 `GRIP`/动作帧不会动
- 舵机：6 路 PWM，GPIO `32,33,25,26,27,14`，50 Hz，500–2500 µs
- 夹爪：舵机 ID **5**，`1200 µs` 全开，`1700 µs` 全闭

### 当前实机直控方式

系统使用 **MicroPython REPL · 实机总线直控**：连接时通过 USB REPL 发送 Ctrl-C，暂停 ESP32 上正在运行的原固件动作循环，然后调用固件自己的动作解析函数，走 **UART2 总线舵机**路径：

```python
import factory.z_main as Z
Z.parse_action('#000P1500T0600!')   # S1 底座
Z.parse_action('#005P1200T0800!')   # S6 夹爪张开
Z.parse_action('#005P1700T0800!')   # S6 夹爪闭合
```

设备端会回显动作帧与执行标记，例如：

```text
#000P1500T0600!
AXIS_SERVO 0 1500
#005P1700T0800!
AXIS_BUS_GRIP 1700
```

这很重要：原固件同时支持 PWM 和 UART2 总线舵机；实体机械臂的 PWM 三针口是空的，必须走 `parse_action()` 的 UART2 总线路径，单独调用 `servo_set()` 不会驱动总线舵机。

**使用步骤：**

1. 刷新浏览器（F5）。
2. 当前链路应显示 `MicroPython REPL · 实机总线直控`。
3. 点击“使能输出”（物理指令下发前必须二次确认）。
4. 打开**实机关节**页签，S1–S6 直接控制六路舵机（S1 为 PWM 底座，S2–S6 为总线 ID1–ID5；S6 夹爪），S6 也可以走**末端夹爪**页签做张开/闭合。
5. 先从中位 1500 µs 开始小幅测试，确认每个关节的方向和机械限位。

> 直控会暂停原固件的动作组、手柄和 UART2 指令循环。要恢复原固件，在设备链路中点击“恢复原固件”，或直接给机械臂重新上电。
>
> **实机复位同步**：如果给 ESP32 按复位键或断电重启，后端会识别 `main init ok` 启动日志，自动把六路置回 1500 µs，把 3D 孪生复位到 **全零的笔直中位姿态**，并在约 5 秒内自动重新接管 REPL。无需重新连接。

> 实机关节页签发送的是 **舵机脉宽**；后端按固件关系 `角度 = (脉宽 - 1500) × 0.135°` 把 S1–S5 映射到 3D 关节（S4 腕俯仰→J5，S5 腕旋转→J4），S6 映射夹爪。1500 µs 时孪生为 **全零的笔直中位姿态**，与实体复位后的直立状态对齐。这样拖动实体滑杆时孪生会同步。该同步是**指令映射**，不是编码器回读；实体被手动扳动或堵转时，孪生不会知道。

**如果控制台显示已张开/已闭合但夹爪仍不动：** 说明 ESP32 已经执行了舵机指令，问题在机械侧，请检查舵机电源（单独 5–6 V/电池）、5 号舵机线序和机械卡死。软件没有编码器回读，状态是指令推算值。

## 摄像头接入

机载摄像头从照片看是**树莓派 Zero 级别的 CSI 摄像头板**（绿色主板 + 40 pin 排针 + CSI 排线 + IR 1080P 镜头），不是直接插电脑的 USB 摄像头。当前 Windows 只枚举到笔记本内置摄像头，局域网里也没有发现它的视频服务，所以需要先给系统一个视频源。

控制台底部新增了 **摄像头** 页签：

![摄像头接入](docs/screenshots/camera-setup.png)

- **USB 摄像头**：把 UVC 摄像头插到本机，选择设备并授权即可。
- **MJPEG 网络流**：填入摄像头流地址，例如：
  - ustreamer：`http://<树莓派IP>:8080/stream`
  - mjpg-streamer：`http://<树莓派IP>:8080/?action=stream`
  - Motion：`http://<树莓派IP>:8081`
- 浏览器不能直接播放 RTSP；需要先在树莓派端转成 MJPEG/HTTP。

当前机载树莓派没有出现在可访问网络中，需要先确认它的系统、Wi-Fi/IP，或把它的网络流地址发给我。也可以把树莓派的 USB 数据口接到电脑，如果配置成 UVC 设备，面板会直接列出。

## 快速启动

**双击**项目根目录的 `启动系统.bat` 即可。

或在 Windows PowerShell 中运行：

```powershell
.\start.ps1
```

脚本会使用项目内 `.venv` 启动 FastAPI，并打开 <http://127.0.0.1:8765>。如果前端尚未构建，会先执行 Vite 构建。如果服务已经在运行，脚本只打开浏览器，不会重复占用端口。

只启动服务、不打开浏览器：

```powershell
.\start.ps1 -NoBrowser
```

开发模式（Vite 热更新 + 后端）：

```powershell
.\start.ps1 -Dev
```

访问 <http://127.0.0.1:5173>。

### 手动启动

```powershell
# 后端（生产模式同时托管 web/dist）
.\.venv\Scripts\python.exe -m uvicorn server.main:app --host 127.0.0.1 --port 8765

# 前端开发
cd web
npm install
npm run dev
```

依赖安装：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd web; npm install
```

如果 `.venv` 不存在，使用 Python 3.11+：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 换一台电脑部署

代码是通用的，硬件是这台机器的。按下面三步就能在另一台 Windows 电脑上跑起来；没有机械臂时自动进入仿真，界面和数字孪生照常可用。

**1. 取代码 + 装依赖**（需要 Python 3.11+、Node 20+、Git）

```powershell
git clone https://github.com/ac282/ABC.git
cd ABC
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd web
npm install
npm run build
cd ..
```

**2. 启动**：双击 `启动系统.bat`（或 `.start.ps1`），浏览器打开 <http://127.0.0.1:8765>。

**3. 接自己硬件时改这几处**

| 项目 | 位置 | 说明 |
|---|---|---|
| 机械臂串口 | 面板「连接」里选 COM 口 | CH340K（USB PID 7522）是机械臂；`scripts/connect_arms.py` 会按 PID 自动挑，小智语音盒子（PID 7523）会被排除 |
| 相机序列号 | 环境变量 `AXIS_CAM1_SERIAL` / `AXIS_CAM2_SERIAL` | 代码里的默认值是本机两台相机的序列号，换机器要换成自己的（设备管理器 → 端口 → 属性 → 详细信息） |
| 语音（小智） | 复制 `.xiaozhi_mcp_url.example` 为 `.xiaozhi_mcp_url`，填入自己的接入点 | 不做这一步语音桥不会启动，其余功能不受影响 |
| 抓取标定 | `data/*.json` | 夹爪点、抓取偏移是**这台机器**标出来的；换机器或换桌子后跑 `scripts\train_pick.py 6` 重新练一轮 |

开机自启（可选）：把 `scripts\autostart.ps1` 的快捷方式放进
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup`，登录后自动拉起服务、相机桥、语音桥。

> 仓库里不含 `.venv`、`web/node_modules`、`web/dist`、`logs/`、`tools/`（zadig/dfu-util 二进制）和 `.xiaozhi_mcp_url`（含 token），这些都要在目标机器上生成或自行准备。

## 功能

- **数字孪生**：Three.js 六轴层级模型、碳纤维/拉丝钛/珠光外壳、腕部相机模块、夹爪胶垫与底座铭牌、关节螺栓细节、关节标注、末端 TCP 轨迹、目标十字标记、相机视图切换。
- **运动学**：与后端一致的正运动学；阻尼最小二乘逆运动学，笛卡尔目标可达性校验。
- **手动控制**：六轴滑杆/数值输入、按步长点动、速度倍率、安全位/停放位、平滑停止。
- **实机关节**：MicroPython REPL 模式提供 S1–S6 六路舵机脉宽控制（S1 PWM 底座，S2–S6 UART2 总线 ID1–ID5），500–2500 µs、1500 中位，可单独点动、全部回中位、全部停止。
- **末端夹爪**：独立“末端夹爪”页签，支持张开、闭合和 0–100% 开口设定；通过总线直控真实 5 号夹爪舵机，孪生夹爪同步动画。
- **原固件保护**：REPL 直控可一键恢复原固件；关闭输出或重新上电即可停止接管。
- **循环抓取**：双机页顶部可开启「循环抓取」，**每 2 分钟两台机械臂各随机抓一个方块**（颜色随机，回合显示在状态栏；页面关闭即自动停止）。
- **轨迹示教**：记录当前位姿为步骤、调整速度/停留时间、启用/禁用、上移下移、运行/暂停/继续/停止、运行进度。
- **安全**：软件关节限位、速度限制、物理输出二次确认使能、急停锁定、断开/切换链路前发送停止指令（可写协议）。
- **实时数据**：底部“实时数据”页签显示 J1–J6 六轴趋势、控制环路、姿态源和 RX/TX；图表自适应 dock 高度，不再溢出裁切。
- **通信终端**：日志区自动滚动，输入行固定在 dock 底部；页面加载时的接管 toast 不再遮挡发送按钮。
- **视觉**：底部“摄像头”页签支持本机 USB/UVC 摄像头和 MJPEG 网络流，支持刷新、截图和断开；可将机载树莓派摄像头接入。
- **设备诊断**：端口扫描、只读监听、芯片/固件启动日志识别、RX/TX 字节、实时日志、串口终端。
- **离线仿真**：没有串口时全部控制仍在数字孪生上工作。
- **响应式布局**：桌面控制台、窄屏和移动端结构重排。

## 控制口径

- 关节单位：度（°）
- TCP 坐标单位：毫米（mm）
- 基坐标系：`+X` 前向，`+Y` 向上，`+Z` 右侧
- 姿态角：`Rz(rz) · Ry(ry) · Rx(rx)`，单位度
- 速度倍率：5–100%，默认 42%
- 夹爪开口：0–100%，0 为闭合，100 为张开
- 关节限位在 `server/kinematics.py` 中集中定义

## 串口协议

### AXIS JSON Lines（可写）

UTF-8、一行一条 JSON、换行结尾。运动指令节流为最多 90 ms 一条。

启用：

```json
{"v":1,"seq":1,"type":"enable","state":true}
```

运动目标：

```json
{"v":1,"seq":2,"type":"move","joints":[30,-5,60,25,70,0],"speed":42,"pose":{"x":-296.0,"y":575.6,"z":252.5,"rx":47.7,"ry":-9.8,"rz":126.4}}
```

夹爪：

```json
{"v":1,"seq":3,"type":"gripper","action":"set","value":65,"speed":42}
{"v":1,"seq":4,"type":"gripper","action":"open","value":100,"speed":42}
{"v":1,"seq":5,"type":"gripper","action":"close","value":0,"speed":42}
```

停止 / 关闭：

```json
{"v":1,"seq":6,"type":"stop","reason":"operator"}
{"v":1,"seq":7,"type":"disable","state":false}
```

可选状态回传（收到后，已使能状态下数字孪生会采用回传关节角）：

```json
{"type":"state","joints":[30.1,-4.8,60.2,25.0,69.7,0.1]}
```

### 自定义 ASCII（可写）

编辑 `data/settings.json`：

```json
{
  "customProtocol": {
    "move": "MOVJ {j1} {j2} {j3} {j4} {j5} {j6} V{speed}",
    "enable": "SERVO ON",
    "disable": "SERVO OFF",
    "stop": "STOP",
    "home": "HOME",
    "gripper": "GRIP {value}"
  }
}
```

可用占位符：`{j1}`–`{j6}`、`{x}`、`{y}`、`{z}`、`{rx}`、`{ry}`、`{rz}`、`{speed}`、`{seq}`、`{value}`（夹爪 0–100）、`{pulse}`（按 500–2500 µs 映射的脉宽）、`{action}`（open/close/set）。

夹爪模板可以根据真实控制器改写，例如总线舵机映射（以下仅为示意，需按实际舵机 ID 和行程校准）：

```json
{ "gripper": "#006P{pulse}T500!" }
```

系统只替换占位符并发送模板，不添加帧头或校验和；请按厂商协议补全。命令必须符合真实固件的帧格式（含校验和、结束符等）；模板不会自动添加厂商校验和。

### MicroPython REPL · 实机总线直控（本机当前模式）

不需要额外 USB-TTL 或改线。后端连接 `COM10` 后会通过 REPL 接管 ESP32，暂停 `factory/z_main.py` 的动作循环，并使用固件的 `parse_action()` 发六路舵机帧（底座 PWM + 五路 UART2 总线）。

- 六路通道：S1 底座（PWM 0）、S2 大臂、S3 小臂、S4 腕俯仰、S5 腕旋转、S6 夹爪；脉宽 500–2500 µs，1500 中位。
- 夹爪：`#005P1200` 张开，`#005P1700` 闭合。
- 实机关节在 UI 中直接按脉宽控制，支持全部回中位和停止全部。
- 恢复原固件请用设备链路中的“恢复原固件”，或给机械臂断电重启。

### 只读监听

- 打开串口只读取数据。
- 不自动发送任何内容。
- 当前监测到 ESP32 启动日志时，界面会在设备诊断中显示芯片和“固件已启动”。
- 自动连接会在打开串口时复位某些 ESP32 开发板（DTR 复位）。如果不希望启动即复位，可在 `data/settings.json` 设置 `device.autoConnect: false`，然后手动连接。

## 安全说明

本系统是**监督控制层**，不是经过认证的安全控制器。软件限位、速度倍率和软件急停不能替代：

- 物理急停按钮
- 安全继电器/门禁联锁
- 机械限位与围栏
- 设备风险评估和上电检查

首次接入真实机械臂时：

1. 保持物理急停可触达。
2. 确认关节方向、减速比、零位和限位。
3. 将速度降到 20% 以下，用 0.1°/1° 步长逐轴确认。
4. 在确认固件协议之前，保持“只读监听”。
5. 标定数字孪生几何尺寸使其与真实机械臂一致。

真实模型参数不是本机机械臂的实测参数。修改 `server/kinematics.py` 中的 `ArmGeometry`、`JOINT_LIMITS`、`READY_JOINTS` 以及 `web/src/three/armScene.js` 的 `G` 常量可使孪生与实机匹配。

## 目录结构

```
.
├─ server/                  FastAPI 控制服务
│  ├─ main.py               HTTP / WebSocket / 静态前端
│  ├─ robot.py              状态机、安全联锁、程序执行、串口命令
│  ├─ kinematics.py         六轴 FK / IK / 限位
│  ├─ serial_link.py        pyserial 线程封装与端口扫描
│  ├─ protocols.py          JSON Lines / 自定义 ASCII / MicroPython REPL 编码
│  └─ config.py             设置与程序持久化
├─ web/                     Vue 3 + Vite 前端
│  ├─ src/components/       操控台、轨迹、诊断、设备链路、帮助
│  ├─ src/three/armScene.js Three.js 数字孪生
│  ├─ src/stores/robot.js   WebSocket 状态与动作
│  └─ src/styles/main.css   设计令牌与全局样式
├─ data/                    settings.json / programs.json（运行时生成）
├─ artifacts/               验收截图
├─ scripts/                 运动学测试与浏览器 QA
├─ PRODUCT.md               产品上下文
├─ DESIGN.md                设计系统
├─ 启动系统.bat           一键启动（推荐）
├─ start.ps1              启动逻辑
└─ 启动系统.ps1           兼容入口
```

## API 摘要

- `GET /api/bootstrap`：初始状态、端口、协议、程序、日志
- `GET /api/state`、`WS /ws`：实时状态（20 Hz）
- `GET /api/ports`：串口列表
- `POST /api/device/connect`：`{port, baudrate, protocol}`
- `POST /api/device/disconnect`
- `POST /api/device/restore-firmware`：重启 ESP32 并恢复原固件
- `POST /api/drive/enable` / `disable`
- `POST /api/safety/estop` / `POST /api/safety/estop/reset`
- `POST /api/motion/joints`、`/jog-joint`、`/cartesian`、`/jog-cartesian`
- `POST /api/motion/preset/{home|park|ready}`、`/stop`、`/speed`
- `POST /api/gripper`：`{"action":"open|close|set", "value":0-100}`
- `GET/POST /api/programs`、`PUT/DELETE /api/programs/{id}`
- `POST /api/programs/{id}/run`、`/api/programs/pause`、`/resume`、`/stop`
- `GET /api/logs?after=<id>`、`POST /api/console`

## 测试与验收

```powershell
.\.venv\Scripts\python.exe scripts\test_kinematics.py
cd web
node scripts\qa.mjs
```

- 运动学测试覆盖从随机可达位姿出发的 FK → IK 回代。
- 浏览器 QA 使用 Playwright 驱动本机 Edge，检查主视图、急停/复位、程序运行、设备链路、1280 宽度和 390 px 移动端布局。
- 验收截图位于 `artifacts/`。

## 设计

界面视觉为“精密图纸工作台”：暖色图纸纸面、石墨色机器舱、安全橙标注、Archivo + 系统中文字体 + IBM Plex Mono 数据。详细设计见 [DESIGN.md](DESIGN.md)。产品上下文见 [PRODUCT.md](PRODUCT.md)。
