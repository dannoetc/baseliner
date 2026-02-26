# Onboarding Plans

Onboarding plans coordinate rollout from enrollment to stable policy enforcement.

## Purpose

Use onboarding plans to:

- bundle selected policies for new or transitioning endpoints,
- scope rollout to target groups,
- apply canary/staged strategy,
- keep rollout in audit mode until ready for enforce mode.

## Plan shape (v1)

- `name`
- `description`
- `mode` (`audit` or `enforce`)
- `rollout_strategy` (`canary`, `staged`, `immediate`)
- `policy_ids[]`
- `target_group_ids[]`
- `canary_group_ids[]`
- `paused`

## Operator workflow

1. Select policies that define endpoint baseline intent.
2. Select target groups for assignment scope.
3. Optionally choose canary groups.
4. Keep mode in `audit` for initial rollout.
5. Apply assignments and monitor runs/compliance.
6. Promote mode to `enforce` when audit signal is healthy.

## API surface (v1)

- `GET /api/v1/admin/onboarding/plans`
- `POST /api/v1/admin/onboarding/plans`
- `PATCH /api/v1/admin/onboarding/plans/{plan_id}`
- `POST /api/v1/admin/onboarding/plans/{plan_id}/assignments`

## Notes

- Assignment application updates existing matching assignments instead of duplicating them.
- Paused plans cannot apply assignments.
