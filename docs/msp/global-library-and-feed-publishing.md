# Global Library and Feed Publishing

Global library and feed publishing standardize software/script content across tenant fleets.

## Publishing model

1. Curate shared software/script content.
2. Publish immutable versions.
3. Sync to target tenant instances.
4. Validate adoption through reports and run outcomes.

## Governance rules

- Treat publish events as change-control actions.
- Keep rollback-ready versions for each critical package/script.
- Keep a previous known-good agent payload available at a versioned path, not only under `agent/latest`.

## Agent rollback expectation

For endpoint agent releases:

- publish and retain a versioned payload alongside `agent/latest`
- validate `Update-BaselinerAgent.ps1` before moving the latest pointer
- record the previous payload URL so rollback can be executed with an explicit `-PayloadBaseUrl` or `-ManifestUrl`
