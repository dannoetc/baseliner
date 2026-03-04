# Script Library Operations

Script Library supports deterministic remediation and operator-approved automation.

## Workflow

1. Author or clone script draft.
2. Publish immutable version with traceable revision.
3. Bind script to policy/playbook actions.
4. Revert latest pointer if regression appears.

## Operating guidance

- Keep scripts minimal and idempotent where possible.
- Require approval gates for high-impact actions.

![Library scripts](../assets/screenshots/workflow-library-scripts.png)
