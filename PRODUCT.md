# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Vue 3 + Vite + HTML/CSS front end, Three.js digital twin, Python FastAPI + pyserial device service. The stack was named by the user; no additional deployment target was specified.

## Users

A robotics engineer or lab operator working at a Windows workstation beside a physical six-axis arm. They need to inspect the arm's state, jog it safely, teach positions, test a trajectory, and diagnose the serial link without walking between several tools.

## Product Purpose

A single operating surface for a six-axis mechanical arm: live digital twin, joint and Cartesian control, waypoint teaching and playback, safety interlocks, and hardware diagnostics. Success means the operator can understand the arm's state at a glance and make a controlled, reversible motion with confidence.

## Positioning

The digital twin and the physical link share one state model. Every command, limit, and fault is visible in the same place instead of being split between a visualization tool, a terminal, and vendor software.

## Operating Context

Desktop control-room or workshop bench, typically a 1280–1920 px display. The arm is already attached to a Windows machine. The current machine exposes one USB serial device: a CH340K adapter on COM10. Its firmware protocol is not advertised, so the system defaults to a read-only monitor and offers explicit protocol adapters rather than silently transmitting motion commands.

## Capabilities and Constraints

- Six revolute axes with software joint limits and speed limiting.
- Forward and inverse kinematics for the built-in arm model, used by the twin and Cartesian controls.
- Joint-space and Cartesian targets, relative jogging, home/park poses, and emergency stop.
- Waypoint capture, ordered program playback, pause/resume, and per-step status.
- Real serial port discovery, read-only monitoring, explicit protocol selection, a manual command console, and connection diagnostics.
- Simulation remains fully usable when no arm is connected.
- The physical firmware protocol is undecided until the arm model or a protocol is supplied. No motion command is emitted automatically.
- This is a supervisory control application, not a certified safety system. A physical emergency stop and cell risk assessment remain mandatory.

## Brand Commitments

No external brand assets or voice constraints were supplied. The working product name is **AXIS A6**. Interface language is Simplified Chinese, with English technical labels used only where operators commonly use them.

## Evidence on Hand

No customer claims, performance data, or arm-specific protocol documentation were supplied. The only hardware evidence is the live Windows device tree entry for the CH340K / COM10 and a silent read-only serial probe. The visual arm is a representative model, not a scanned replica; its dimensions are marked configurable in the code.

## Product Principles

1. State before action: the current pose, link health, and safety state are always visible.
2. Reversible by default: every motion is bounded by limits and can be stopped immediately.
3. Honest hardware: simulation, read-only monitoring, and active output are visibly distinct.
4. One source of truth: twin, controls, telemetry, and logs share the same backend state.
5. Precision over ornament: dense, legible instrumentation earns its place.

## Accessibility & Inclusion

Keyboard reachable controls with visible focus, semantic labels, non-color status cues, reduced-motion support, and WCAG AA contrast for text and critical states.
