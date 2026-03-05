# Software Library Operations

Software Library is the release control layer for package-level remediation and baseline enforcement.

## Workflow

1. Validate package definition and source.
2. Publish immutable version.
3. Roll into policy resources and staged assignments.
4. Pin or roll back version based on run outcomes.

## Operating guidance

- Prefer version pinning for sensitive rollouts.
- Clone shared/global resources before tenant-specific customization.

![Library software](../assets/screenshots/workflow-library-software.png)
