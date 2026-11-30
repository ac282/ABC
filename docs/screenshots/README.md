# Screenshot provenance

Captured 2026-11-17 from the running AXIS A6 app at `http://127.0.0.1:8765` using headless Microsoft Edge via Playwright.

| File | Viewport | State |
| --- | --- | --- |
| console.png | 1440×900 | read-only monitor, COM10, demo "拾放演示" selected |
| cartesian.png | 1440×900 | Cartesian tab, target pose synced from model |
| sequence.png | 1440×900 | sample trajectory, 6 steps, stopped |
| diagnostics.png | 1440×900 | serial monitor, joint table, ESP32 detected |
| connection.png | 1440×900 | device-link dialog |
| gripper.png | 1440×900 | dedicated end-effector/gripper tab; simulation preview |
| gripper-repl.png | 1440×900 | live REPL gripper mode with physical output enabled, claw open |
| bus-joints.png | 1440×900 | live six-channel UART2 bus joint control with 3D twin sync, physical output enabled |
| bus-joints-sync.png | 1440×900 | source capture for the synchronized twin at 1500 µs straight pose |
| camera-setup.png | 1440×900 | camera dock with USB/MJPEG source setup, no camera connected |
| data-panel.png | 1440×900 | complete real-time data dock with all six joints and fitted chart |
| console-panel.png | 1440×900 | full-height terminal dock with fixed input row visible |
| arm-beauty.png | 1440×900 | visual pass: pearl + carbon + copper, centered wrist camera, plaque and studio floor |
| mobile.png | 390×844 | mobile first viewport |
| mobile-sequence.png | 390×844 full page | mobile sequence workspace |

`gripper-repl.png` is the current documented end state after the USB REPL takeover was implemented and tested on the real controller. The command executed on-device is the firmware's bus path: `Z.parse_action('#005P1200T0800!')` (UART2) with return markers `#005P1200T0800!` and `AXIS_BUS_GRIP 1200`.

The arm mesh is a representative synthetic model. All trajectory points are synthetic demo data. `gripper-repl.png` was captured while the MicroPython REPL mode was live and physical output was enabled; the device had executed `AXIS_GRIP 1200`. The `gripper.png` capture is from an isolated simulation instance with 0 hardware writes. The console, cartesian, sequence, and diagnostics captures may show read-only or pending states depending on when they were taken; refer to the on-screen protocol badge.
