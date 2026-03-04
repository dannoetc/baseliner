# Baseliner docs

This folder contains the living documentation for the Baseliner monorepo.

## Start here

- **Docs site** (`docs.baselinerops.com`): built from `mkdocs.yml` + `docs/`
- **End-user/operator onboarding**: `docs/user/`
- **Repository overview**: `../README.md`
- **Development setup**: `docs/development/dev-setup.md`
- **Operations / deployment**: `docs/operations/`
- **Troubleshooting**: `docs/operations/troubleshooting.md`
- **Runbook** (high-signal commands): `docs/operations/runbook.md`
- **Customer instance operations**: `docs/operations/instance-ops.md`

## Structure

- `docs/architecture/` — how Baseliner is put together (data model, policy resolution)
- `docs/development/` — local dev, testing, contributing conventions
- `docs/operations/` — deployment, control-plane operations, release/sync workflows
- `docs/product/` — customer workflow, onboarding model, terminology contracts
- `docs/user/` — end-user/operator guides (start here for practical workflows)
- `docs/policy/` — policy/task-template strategy and authoring references
- `docs/compliance/` — compliance closure and evidence model notes
- `docs/security/` — security testing framework, SOC 2 mapping, risk register
- `docs/reference/` — API, configuration, schemas
 - `docs/agent/` — Windows agent packaging + usage
 - `docs/server/` — server-specific notes (migrations, tenancy)

## Conventions

- Keep docs short and action-oriented.
- Prefer copy/pasteable commands.
- When adding a feature, update the doc most likely to help future you debug it.
