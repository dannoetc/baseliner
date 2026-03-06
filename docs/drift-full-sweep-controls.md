# Drift / Full-Sweep Controls

Baseliner keeps the existing policy and framework document shapes intact while adding drift/full-sweep support as additive metadata.

- `baseliner.agent.settings` now accepts `drift_sweep_interval_seconds` so policy compilation and effective policy APIs can carry the setting before every agent build consumes it.
- Device commands now include `force_full_sweep` as a first-class command type instead of overloading generic one-off operations.
- Run list/detail APIs surface additive metadata such as `validation_mode`, `drift_suspected`, `last_full_sweep_at`, and `last_observed_state_hash` from run summaries without breaking older reports.

This split is intentional:

- Native controls: agent setting compilation and the explicit command type are operational controls the platform can enforce directly.
- Evidence-oriented metadata: run fields are rendered for operator review, audit export, and rollout safety even when older agents only emit a subset of the new keys.

The instance UI exposes the new setting and sweep action in an audit-first way so operators can test quick-vs-full validation behavior and export the resulting evidence before depending on stricter automation.
