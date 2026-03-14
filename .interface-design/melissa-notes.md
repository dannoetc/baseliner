# Melissa UI Notes

Durable UX preference log from Melissa for Baseliner's operator interface.

How to use:
- Review this file before making operator-visible UI changes.
- Treat these notes as system-level guidance unless a newer dated entry overrides them.
- When a note turns into a repeatable design rule, mirror it in `.interface-design/system.md`.

## 2026-03-10

### Pills and Status Tokens
- Red status pills must read as red, not red-orange.
- Pills should feel soft and rounded, not squared off.
- Horizontal padding on pills should stay compact.
- Status, confidence, and outcome tokens should use one consistent pill language across pages and modals.

### Incident Center Entry Points
- Avoid stacking multiple `Open incident center` calls to action in one panel.
- Prefer one clear primary route-level CTA.
- Row-level navigation should be quieter and more specific than repeating the same label.

### Button Density
- Secondary action buttons should pick up the same compactness as pills.
- Favor tighter horizontal padding on utility buttons like `Open pulse console` and `View all`.
- Keep utility-button text vertically balanced; top and bottom inset should read evenly.

### Operational Pulse
- Avoid repeating the generic mini-metric-box pattern when a visual signal can do the job.
- Favor graph-first summaries for posture and trend data.
- Use the modal as the richer visual drilldown, not just another list of status boxes.
