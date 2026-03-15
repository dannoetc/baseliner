import { describe, expect, test } from 'vitest'
import {
  buildPolicyResultsEmptyState,
  buildDeviceDetailQueryStateParams,
  commandKindLabel,
  isUpdateHistoryCommand,
  parseCommandOutput,
  parseDeviceDetailQueryState,
  resolvePolicyResultsSource,
  summarizeCommand,
} from './DeviceDetailPage'

describe('parseCommandOutput', () => {
  test('returns empty values for null/undefined/empty string', () => {
    expect(parseCommandOutput(null)).toEqual({ parsed: null, rawJson: '' })
    expect(parseCommandOutput(undefined)).toEqual({ parsed: null, rawJson: '' })
    expect(parseCommandOutput('   ')).toEqual({ parsed: null, rawJson: '' })
  })

  test('parses a normal JSON string', () => {
    const input = '{"diagnostics": {"agent_version": "0.2.4"}}'
    const result = parseCommandOutput(input)
    expect(result.parsed).toEqual({ diagnostics: { agent_version: '0.2.4' } })
    expect(result.rawJson).toBe(input)
  })

  test('parses a double-encoded JSON string', () => {
    const inner = '{"network": {"adapters": []}}'
    const input = JSON.stringify(inner)
    const result = parseCommandOutput(input)
    expect(result.parsed).toEqual({ network: { adapters: [] } })
    expect(result.rawJson).toBe(inner)
  })

  test('passes through object outputs', () => {
    const obj = { installed_software: { total_found: 5 } }
    const result = parseCommandOutput(obj)
    expect(result.parsed).toEqual(obj)
    expect(result.rawJson).toBe(JSON.stringify(obj))
  })

  test('returns raw string when not JSON', () => {
    const input = 'not json'
    const result = parseCommandOutput(input)
    expect(result.parsed).toBeNull()
    expect(result.rawJson).toBe(input)
  })
})

describe('DeviceDetailPage URL state', () => {
  test('parses supported tab/filter/selection values', () => {
    const parsed = parseDeviceDetailQueryState(
      new URLSearchParams('tab=updates&historyFilter=commands&runId=run-1&commandId=cmd-9')
    )
    expect(parsed).toEqual({
      tab: 'updates',
      historyFilter: 'commands',
      runId: 'run-1',
      commandId: 'cmd-9',
    })
  })

  test('falls back to safe defaults', () => {
    const parsed = parseDeviceDetailQueryState(
      new URLSearchParams('tab=unknown&historyFilter=other&runId=&commandId=')
    )
    expect(parsed).toEqual({
      tab: 'overview',
      historyFilter: 'all',
      runId: null,
      commandId: null,
    })
  })

  test('serializes only non-default detail state', () => {
    expect(
      buildDeviceDetailQueryStateParams({
        tab: 'overview',
        historyFilter: 'all',
        runId: null,
        commandId: null,
      }).toString()
    ).toBe('')

    const serialized = buildDeviceDetailQueryStateParams({
      tab: 'updates',
      historyFilter: 'runs',
      runId: 'run-2',
      commandId: null,
    }).toString()
    expect(serialized).toContain('tab=updates')
    expect(serialized).toContain('historyFilter=runs')
    expect(serialized).toContain('runId=run-2')
  })
})

describe('buildPolicyResultsEmptyState', () => {
  test('describes missing per-policy evidence when a run exists', () => {
    expect(
      buildPolicyResultsEmptyState({
        lastRunStatus: 'failed',
        effectivePolicyName: 'Windows Baseline',
        hasAssignments: true,
      })
    ).toEqual({
      title: 'No per-policy results were reported by the latest run.',
      detail:
        'Effective policy: Windows Baseline. Latest run is run failed. Run a manual sweep if itemized policy evidence is expected.',
    })
  })

  test('falls back to assignment-aware guidance when no run exists', () => {
    expect(
      buildPolicyResultsEmptyState({
        effectivePolicyName: 'Windows Baseline',
        hasAssignments: true,
      })
    ).toEqual({
      title: 'No per-policy results have been reported for this device yet.',
      detail:
        'Effective policy: Windows Baseline. Wait for the next device run or trigger a manual sweep to populate policy evidence.',
    })
  })
})

describe('resolvePolicyResultsSource', () => {
  test('prefers the latest itemized policy run over a newer heartbeat run', () => {
    expect(
      resolvePolicyResultsSource({
        last_run: { status: 'succeeded' },
        last_run_items: [],
        last_policy_run: { status: 'failed' },
        last_policy_run_items: [{ policy_name: 'Windows Baseline', status: 'failed' }],
      })
    ).toEqual({
      runStatus: 'failed',
      items: [{ policy_name: 'Windows Baseline', status: 'failed' }],
    })
  })

  test('falls back to the latest run when no dedicated policy run is available', () => {
    expect(
      resolvePolicyResultsSource({
        last_run: { status: 'succeeded' },
        last_run_items: [{ policy_name: 'Windows Baseline', status: 'ok' }],
      })
    ).toEqual({
      runStatus: 'succeeded',
      items: [{ policy_name: 'Windows Baseline', status: 'ok' }],
    })
  })
})

describe('device update command helpers', () => {
  test('treats agent upgrades as update history commands', () => {
    const command = {
      id: 'cmd-agent',
      type: 'agent_update',
      status: 'succeeded',
      payload: { version: '0.18.3' },
      created_at: '2026-03-15T17:00:00.000Z',
    }

    expect(isUpdateHistoryCommand(command)).toBe(true)
    expect(commandKindLabel(command)).toBe('Agent upgrade')
    expect(summarizeCommand(command)).toBe('Upgrade agent to 0.18.3')
  })

  test('limits update history helpers to patch ops for one-off commands', () => {
    expect(
      isUpdateHistoryCommand({
        id: 'cmd-scan',
        type: 'one_off',
        status: 'succeeded',
        payload: { op: 'update_scan' },
        created_at: '2026-03-15T17:00:00.000Z',
      })
    ).toBe(true)

    expect(
      isUpdateHistoryCommand({
        id: 'cmd-preflight',
        type: 'one_off',
        status: 'succeeded',
        payload: { op: 'preflight_summary' },
        created_at: '2026-03-15T17:00:00.000Z',
      })
    ).toBe(false)
  })
})
