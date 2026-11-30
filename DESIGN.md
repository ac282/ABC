# Design System

## Direction

**Precision Drawing Bench.** The interface borrows the logic of an engineering drawing pinned above a machine bed: warm drafting-paper chrome, graphite work area, hairline measurement rules, and safety-orange annotations. It is not a neon sci-fi HUD and not a generic dark dashboard. The physical arm is the only hero. Everything around it behaves like a calibrated instrument.

The visual mode is **Operate**: familiarity, scanability, and safe target sizes outrank expression. Distinction comes from proportion, typography, measurement detail, and a single orange commitment.

## Composition

A fixed top identity and connection band, a narrow vertical tool rail, a large live machine bay, and a 360 px control inspector. A lower operations dock holds teach points and the terminal. Panels meet on a visible 1 px rule like machined seams; there is no floating-card stack. The machine bay is the only dark field, making the twin read immediately.

At 1280 px the inspector narrows; below 1080 px it becomes a bottom sheet and the rail becomes a horizontal tool strip. The stage never drops below 320 px tall.

## Colour

- `--paper: #ECEAE3` warm drafting ground
- `--panel: #F6F4EE` raised instrument surface
- `--ink: #191C18` graphite text and stage field
- `--muted: #6E7168` secondary labels
- `--line: #CCC8BD` hairlines
- `--orange: #E65420` safety accent, primary action, live annotations
- `--green: #3E6B57` connected / ready
- `--red: #B42318` emergency and alarm
- Stage field: `#1C1F1B`, stage grid `#30342E`
- Arm material: warm ivory `#DED9CD`, graphite joints, orange wrist datum.

No gradients as decoration, no glass, no colored glows except a 1 px live rule. Orange is restricted to primary action, live state, and measurement annotations.

## Type

- Latin and numerals: **Archivo** (self-hosted variable, 400/500/600, tabular numerals where data is compared).
- Chinese: Microsoft YaHei UI / PingFang SC / Noto Sans SC fallback, tuned at 400/500/600.
- Machine data and serial monospace: **IBM Plex Mono** for actual measurements, coordinates, and terminal output only.

Scale: 11/12/13/14/16/20/28 px. Headings 16–20 px, the brand 20 px. No display-scale typography inside the tool. Uppercase English labels at 10–11 px with 0.08em tracking used sparingly for axis IDs and units.

## Components

- Buttons: 34–40 px tall, 4 px radius, 1 px border, clear pressed state. Primary solid orange with near-white text; secondary paper; ghost without border.
- Inputs: 34 px, inset panel surface, 1 px line, mono numerals, right-aligned units.
- Sliders: 2 px rail, square 12 px thumb, orange only when active; joint rows include a mono readout.
- Tabs: underlined rule, not pills, except the header's workspace switch.
- Status: small square lamp plus text; never color alone.
- Panels: 8 px radius only for the machine bay; instrument panels are square.
- Icons: Lucide, 16–18 px, 1.5 px stroke.
- Focus: 2 px orange ring, 2 px offset, always visible on keyboard focus.

## Motion

150–220 ms for controls; 300 ms for drawers. The twin tracks telemetry continuously with a critically damped response; it never lags enough to become a different machine. One authored moment: the initial scene assembly resolves from a faint blueprint grid when the stage first mounts. Reduced motion disables the assembly and all nonessential transitions.

## Data Presentation

Coordinates in millimetres, three decimals. Joint angles in degrees, one decimal. Speeds in mm/s or deg/s, clearly labelled. Use axis-coloured brackets only for X/Y/Z annotations and orange for the active joint. Tables use hairline rules and tabular numerals. Empty states explain the next action instead of saying "no data".

## Content Voice

Terse, technical, active Chinese. Buttons name the action ("使能伺服", "记录点位", "发送指令"). Faults state what happened and the recovery. No anthropomorphic assistant copy.

## Accessibility

AA contrast for all text, visible focus, 40 px minimum touch targets in the compact layout, keyboard shortcuts shown in a help sheet, status labels alongside lamps, and no motion that cannot be disabled.
