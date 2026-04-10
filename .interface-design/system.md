# Baseliner Control UI Design System

Primary operator UX preference log: `.interface-design/melissa-notes.md`

## Direction and Feel: "Industrial-Chic Instrument"
- Neutral, operational, high-signal interface for control-plane workflows.
- **The Instrument Look**: UI elements should feel like physical hardware instruments (gauges, analyzers, terminal screens) rather than generic web cards.
- **Visual Tone**: Professional, engineering-led, and highly calibrated. No fluff. Use **IBM Plex Sans** for body and **IBM Plex Mono** for technical data.

## Depth & Surface Strategy
- **Glassmorphism**: Use semi-transparent dark surfaces for diagnostic tools.
  - **Color**: `rgba(15, 20, 18, 0.94)` (Desaturated Charcoal Smoke).
  - **Effect**: `backdrop-filter: blur(12px)`.
  - **Border**: `1.5px solid rgba(108, 139, 61, 0.3)`.
- **Contour Rim Highlights (L-Brackets)**:
  - Instead of standard 4-sided borders, use a pseudo-element (`::after`) to create a 2.5px highlight on the **bottom and left edges only**.
  - **Rounding**: Use `border-radius: inherit` to ensure the highlight perfectly follows the card's contour.
  - **Taper**: Apply a `linear-gradient` mask (`45deg`) so the highlight fades out at the ends, creating a soft "light-leak" effect.
- **The Grain**: A global, fixed SVG noise overlay (`opacity: 0.03`) applied to the background to add industrial texture.

## Color System (Theme.ts)
- **Primary Signals**:
  - `olive.6`: Nominal / Success / Healthy.
  - `orange.3`: Amber (Level 1 Attention).
  - `orange.5`: Warning / Degraded (Level 2 Caution).
  - `red.8`: War-Room Red (Critical / Bad Bad Bad!).
  - `neon.5`: `#CCFF00` (Signal Live Indicator).
- **Phosphor Glow**: Signal lines and needles use `shadowBlur` (12px for Green, 18px for Red) with additive blending (`globalCompositeOperation = 'lighter'`) to simulate a glowing cathode-ray tube.

## Typography Calibration
- **Data Readouts**: Use **IBM Plex Mono**. Bold weights (`700-900`) for numeric values.
- **Letter Spacing**:
  - `1.5px` for uppercase technical labels.
  - `-0.5px` to `-1.5px` for large, bold dashboard headers to increase "density."
- **Contrast**: No "dimmed" gray on white. Use `gray.8` or `dark.4` for secondary text to ensure high legibility.

## Component Patterns

### 1. Posture Horizon (Integrated Header)
- Collapsed KPI cards into a single wide instrument cluster.
- No internal borders between metrics—use vertical rules or spacing to imply separation.
- Status should be prominent (e.g., `STABLE` in 40px bold text).

### 2. Arc Meters (Gauges)
- **Geometry**: 240-degree arc (Rotation: 240, Circumference: 240).
- **Instruments**: 
  - **Needle**: Tapered triangle pointing OUT towards the arc.
  - **Ticks**: Tapered triangles pointing IN towards the center, placed every 20%.
- **Centering**: Derive center coordinates geometrically from the arc metadata to prevent visual drift.

### 3. Vector Trace Analyzer (Telemetry)
- **Grid**: 40px coordinate diagnostic grid background.
- **Trace**: Stepped phosphor-line with a 5% neon fill underneath to create a "mountain range" look.
- **Interference**: Failures represented as solid-fill red blocks sitting *behind* the signal trace.
- **HUD**: Performance-optimized DOM-based scanning bar and data readout that follows the mouse at 60fps.

### 4. Floating Command Dock
- Positioned as a centered, rounded "pill" dock at the bottom of the viewport.
- Features high-density data (like the Activity Equalizer) with human-readable tooltips (**Name • Date • Time**).
- No internal IDs or hashes allowed in hover states.

### 5. Field Operations Manual (Drawer)
- Immersive, full-dark console experience.
- Uses the same "Glassmorphism" language as the instruments.
- Features technical readouts (Calibration, Legend, Commands) in upscaled Mono fonts.

## Spacing System
- Base unit: `8px`.
- **Side Padding**: Instrument charts must maintain a **60px** horizontal buffer to prevent signal lines from overlapping etched graticule text.
- **Vertical Rhythm**: `xs` (4px), `sm` (8px), `md` (16px), `lg` (24px), `xl` (32px).
