# Script Validation Catalog (Phase 1)

This document defines the initial curated script set for Baseliner operations.

Canonical source:

- `tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml`

## Scope

- Total scripts: `30`
- Categories: `compliance`, `onboarding`, `deployment`, `fixes`, `utilities`, `evidence`
- Runtime: PowerShell 5.1 / PowerShell 7 compatible contract wrapper

## Category intent

- `compliance`: baseline posture checks and enforcement helpers
- `onboarding`: endpoint readiness and inventory checks during MSP onboarding
- `deployment`: deployment prerequisite checks and package tooling readiness
- `fixes`: common remediation helpers for installer/platform drift
- `utilities`: operational diagnostics and quality-of-life endpoint utilities
- `evidence`: auditable evidence collection scripts for compliance closure

## Script list

### Compliance (`BLR-CMP-*`)

1. `BLR-CMP-001` Defender Baseline Check/Enforce
2. `BLR-CMP-002` Local Admin Group Drift Audit
3. `BLR-CMP-003` BitLocker Posture Audit
4. `BLR-CMP-004` Firewall Profile Baseline
5. `BLR-CMP-005` Password Policy Snapshot

### Onboarding (`BLR-ONB-*`)

1. `BLR-ONB-001` Endpoint Onboarding Preflight
2. `BLR-ONB-002` Network and DNS Readiness
3. `BLR-ONB-003` Security Tool Footprint Inventory
4. `BLR-ONB-004` Remote Access Footprint Audit
5. `BLR-ONB-005` Windows Update Servicing Readiness

### Deployment (`BLR-APP-*`)

1. `BLR-APP-001` Winget Health and Source Repair
2. `BLR-APP-002` VC Runtime Baseline Ensure
3. `BLR-APP-003` .NET Runtime Baseline Ensure
4. `BLR-APP-004` Browser Baseline Ensure
5. `BLR-APP-005` Legacy App Conflict Cleanup

### Fixes (`BLR-FIX-*`)

1. `BLR-FIX-001` MSI Installer Recovery
2. `BLR-FIX-002` Winget Cache Metadata Reset
3. `BLR-FIX-003` WMI Health Check and Repair
4. `BLR-FIX-004` App Installer Re-Register
5. `BLR-FIX-005` Network Stack Recovery

### Utilities (`BLR-UTL-*`)

1. `BLR-UTL-001` Baseliner Support Bundle Collector
2. `BLR-UTL-002` Safe Temp Cache Cleanup
3. `BLR-UTL-003` Time Drift Check and Resync
4. `BLR-UTL-004` Critical Service Startup Baseline
5. `BLR-UTL-005` Scheduled Task Drift Report

### Evidence (`BLR-EVD-*`)

1. `BLR-EVD-001` Installed Software Delta Report
2. `BLR-EVD-002` Local Account Privilege Audit
3. `BLR-EVD-003` Security Event Digest
4. `BLR-EVD-004` Certificate Expiry Audit
5. `BLR-EVD-005` TLS Protocol Hardening Audit

## Validation workflow (local)

1. Lint catalog and scripts.
2. Run contract validation for targeted scripts or full category slices.
3. Review run artifacts and ledger entries.
4. Mark scripts as validated in ledger with notes.
5. Publish selected validated scripts to script library API.

## Notes

- Catalog entries include `riskLevel`, `supportTier`, and `defaultMode` for safer rollout decisions.
- High-risk scripts remain opt-in and should be validated in isolated test cohorts before production assignment.
- Generated script scaffolds are intentionally contract-first; script logic can be refined per item while preserving output contract.
