# Agent 0.19.2 Version Cut

- Date: `2026-04-02`
- Status: `source_version_pushed_build_pending`
- Scope: `agent source version bump for next executable build`

## Purpose

- Publish the next agent source version after the upgrade-evidence and updater-contract fixes landed on `main`.
- Give the executable build a clean version target distinct from the currently published `0.19.1` payload.

## Changes

- Updated `agent/src/baseliner_agent/__init__.py` to `0.19.2`
- Updated `agent/src/baseliner_agent/state.py` default `agent_version` to `0.19.2`

## Current State

- Source version is cut and pushed on `main`.
- Windows executables have not been rebuilt or published yet.
- Feed registration for `0.19.2` should wait for the fresh payload from the new build.

## Next Step

- Build the `0.19.2` agent executables, stage the payload, then publish the release feed and tenant catalog entry.
