import { describe, expect, test } from 'vitest'
import {
  buildApplicationWorkflowRows,
  buildEffectivePolicyResourceLookup,
  buildPolicyResourceHref,
  buildSoftwareLibraryItemHref,
  buildSoftwareLibraryLookup,
  buildPolicyResultsEmptyState,
  buildDeviceDetailQueryStateParams,
  classifyUpdateOfferFreshness,
  commandKindLabel,
  extractCommandFailureTail,
  extractPolicyManagedWingetPackageIds,
  hasApplicationWorkflowOverflow,
  isUpdateHistoryCommand,
  limitApplicationWorkflowRows,
  mapServerFreshnessToMeta,
  parseCommandOutput,
  parseDeviceDetailQueryState,
  resolveOfferOwnershipLinks,
  resolveUpdateOfferOwnership,
  resolvePolicyResultsSource,
  summarizeCommand,
} from '../components/devices/DeviceDetailConsole.utils'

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
      tenant_id: 't1',
      device_id: 'd1',
      type: 'agent_update',
      status: 'succeeded',
      payload: { version: '0.18.3' },
      created_at: '2026-03-15T17:00:00.000Z',
    } as any

    expect(isUpdateHistoryCommand(command)).toBe(true)
    expect(commandKindLabel(command)).toBe('Agent upgrade')
    expect(summarizeCommand(command)).toBe('Upgrade agent to 0.18.3')
  })

  test('limits update history helpers to patch ops for one-off commands', () => {
    expect(
      isUpdateHistoryCommand({
        id: 'cmd-scan',
        tenant_id: 't1',
        device_id: 'd1',
        type: 'one_off',
        status: 'succeeded',
        payload: { op: 'update_scan' },
        created_at: '2026-03-15T17:00:00.000Z',
      } as any)
    ).toBe(true)

    expect(
      isUpdateHistoryCommand({
        id: 'cmd-preflight',
        tenant_id: 't1',
        device_id: 'd1',
        type: 'one_off',
        status: 'succeeded',
        payload: { op: 'preflight_summary' },
        created_at: '2026-03-15T17:00:00.000Z',
      } as any)
    ).toBe(false)
  })

  test('extracts the last failed stderr lines for quick triage', () => {
    expect(
      extractCommandFailureTail({
        id: 'cmd-failed',
        tenant_id: 't1',
        device_id: 'd1',
        type: 'agent_update',
        status: 'failed',
        payload: { version: '0.19.1' },
        created_at: '2026-04-02T12:00:00.000Z',
        output: JSON.stringify({
          stderr: 'line one\nline two\nline three\nline four',
          stdout: 'setup started',
        }),
        error: 'agent_update exit_code=1',
      } as any)
    ).toEqual(['line two', 'line three', 'line four'])
  })

  test('falls back to command.error when structured output is unavailable', () => {
    expect(
      extractCommandFailureTail({
        id: 'cmd-error',
        tenant_id: 't1',
        device_id: 'd1',
        type: 'one_off',
        status: 'failed',
        payload: { op: 'update_install' },
        created_at: '2026-04-02T12:00:00.000Z',
        output: null,
        error: 'winget failed: installer reported access denied',
      } as any)
    ).toEqual(['winget failed: installer reported access denied'])
  })
})

describe('update ownership helpers', () => {
  test('classifies offer freshness against explicit thresholds', () => {
    const now = Date.parse('2026-03-27T12:00:00.000Z')

    expect(classifyUpdateOfferFreshness('2026-03-27T04:00:00.000Z', now).label).toBe('Fresh')
    expect(classifyUpdateOfferFreshness('2026-03-26T00:00:00.000Z', now).label).toBe('Aging')
    expect(classifyUpdateOfferFreshness('2026-03-23T00:00:00.000Z', now).label).toBe('Stale')
  })

  test('ignores incomplete server freshness metadata so the UI can fall back to detected_at', () => {
    expect(
      mapServerFreshnessToMeta({
        freshness_state: 'stale',
        freshness_age_hours: null,
        detected_at: '2026-03-27T21:32:54.761020Z',
      } as any)
    ).toBeNull()
  })

  test('extracts policy-managed winget package ids from the effective policy', () => {
    expect(
      Array.from(
        extractPolicyManagedWingetPackageIds({
          resources: [
            { type: 'winget.package', package_id: 'Google.Chrome' },
            { type: 'windows.feature', feature_name: 'BitLocker' },
            { type: 'winget.package', packageId: 'Mozilla.Firefox' },
          ],
        })
      )
    ).toEqual(['google.chrome', 'mozilla.firefox'])
  })

  test('resolves policy-managed, library-managed, ad hoc, and windows update ownership states', () => {
    const lookup = buildSoftwareLibraryLookup([
      {
        id: 'item-global-firefox',
        name: 'Mozilla Firefox',
        scope: 'global',
        source_type: 'winget',
        winget_id: 'Mozilla.Firefox',
      },
      {
        id: 'item-local-chrome',
        name: 'Google Chrome',
        scope: 'local',
        source_type: 'winget',
        winget_id: 'Google.Chrome',
      },
    ])
    const managedIds = new Set(['google.chrome'])

    expect(
      resolveUpdateOfferOwnership(
        {
          id: 'offer-chrome',
          tenant_id: 'tenant-1',
          device_id: 'device-1',
          source: 'winget',
          update_key: 'Google.Chrome',
          title: 'Google Chrome',
          classification: 'software',
          kb_ids: [],
          current_version: '1.0.0',
          available_version: '1.1.0',
          reboot_required: false,
          status: 'available',
          raw: {},
          detected_at: '2026-03-27T10:00:00.000Z',
          last_seen_at: '2026-03-27T10:00:00.000Z',
        },
        managedIds,
        lookup
      ).label
    ).toBe('Managed by policy')

    expect(
      resolveUpdateOfferOwnership(
        {
          id: 'offer-firefox',
          tenant_id: 'tenant-1',
          device_id: 'device-1',
          source: 'winget',
          update_key: 'Mozilla.Firefox',
          title: 'Mozilla Firefox',
          classification: 'software',
          kb_ids: [],
          current_version: '2.0.0',
          available_version: '2.1.0',
          reboot_required: false,
          status: 'available',
          raw: {},
          detected_at: '2026-03-27T10:00:00.000Z',
          last_seen_at: '2026-03-27T10:00:00.000Z',
        },
        managedIds,
        lookup
      ).label
    ).toBe('Library managed')

    expect(
      resolveUpdateOfferOwnership(
        {
          id: 'offer-7zip',
          tenant_id: 'tenant-1',
          device_id: 'device-1',
          source: 'winget',
          update_key: '7zip.7zip',
          title: '7-Zip',
          classification: 'software',
          kb_ids: [],
          current_version: '3.0.0',
          available_version: '3.1.0',
          reboot_required: false,
          status: 'available',
          raw: {},
          detected_at: '2026-03-27T10:00:00.000Z',
          last_seen_at: '2026-03-27T10:00:00.000Z',
        },
        managedIds,
        lookup
      ).label
    ).toBe('Ad hoc')

    expect(
      resolveUpdateOfferOwnership(
        {
          id: 'offer-kb',
          tenant_id: 'tenant-1',
          device_id: 'device-1',
          source: 'windows_update',
          update_key: 'KB12345',
          title: '2026-03 Cumulative Update',
          classification: 'quality',
          kb_ids: ['KB12345'],
          current_version: null,
          available_version: null,
          reboot_required: true,
          status: 'available',
          raw: {},
          detected_at: '2026-03-27T10:00:00.000Z',
          last_seen_at: '2026-03-27T10:00:00.000Z',
        },
        managedIds,
        lookup
      ).label
    ).toBe('Windows Update')
  })

  test('preserves policy-managed ownership but shows explicit degraded states when library context is not ready', () => {
    const lookup = buildSoftwareLibraryLookup([
      {
        id: 'item-local-chrome',
        name: 'Google Chrome',
        scope: 'local',
        source_type: 'winget',
        winget_id: 'Google.Chrome',
      },
    ])
    const managedIds = new Set(['google.chrome'])

    expect(
      resolveUpdateOfferOwnership(
        {
          id: 'offer-chrome',
          tenant_id: 'tenant-1',
          device_id: 'device-1',
          source: 'winget',
          update_key: 'Google.Chrome',
          title: 'Google Chrome',
          classification: 'software',
          kb_ids: [],
          current_version: '1.0.0',
          available_version: '1.1.0',
          reboot_required: false,
          status: 'available',
          raw: {},
          detected_at: '2026-03-27T10:00:00.000Z',
          last_seen_at: '2026-03-27T10:00:00.000Z',
        },
        managedIds,
        lookup,
        'unavailable'
      ).label
    ).toBe('Managed by policy')

    expect(
      resolveUpdateOfferOwnership(
        {
          id: 'offer-firefox',
          tenant_id: 'tenant-1',
          device_id: 'device-1',
          source: 'winget',
          update_key: 'Mozilla.Firefox',
          title: 'Mozilla Firefox',
          classification: 'software',
          kb_ids: [],
          current_version: '2.0.0',
          available_version: '2.1.0',
          reboot_required: false,
          status: 'available',
          raw: {},
          detected_at: '2026-03-27T10:00:00.000Z',
          last_seen_at: '2026-03-27T10:00:00.000Z',
        },
        managedIds,
        lookup,
        'loading'
      ).label
    ).toBe('Resolving context')

    expect(
      resolveUpdateOfferOwnership(
        {
          id: 'offer-7zip',
          tenant_id: 'tenant-1',
          device_id: 'device-1',
          source: 'winget',
          update_key: '7zip.7zip',
          title: '7-Zip',
          classification: 'software',
          kb_ids: [],
          current_version: '3.0.0',
          available_version: '3.1.0',
          reboot_required: false,
          status: 'available',
          raw: {},
          detected_at: '2026-03-27T10:00:00.000Z',
          last_seen_at: '2026-03-27T10:00:00.000Z',
        },
        managedIds,
        lookup,
        'unavailable'
      ).label
    ).toBe('Context unavailable')
  })

  test('builds direct library and policy drill-through links for managed offers', () => {
    const lookup = buildSoftwareLibraryLookup([
      {
        id: 'item-local-chrome',
        name: 'Google Chrome',
        scope: 'local',
        source_type: 'winget',
        winget_id: 'Google.Chrome',
      },
    ])
    const byId = new Map([
      [
        'item-local-chrome',
        {
          id: 'item-local-chrome',
          name: 'Google Chrome',
          scope: 'local',
          source_type: 'winget',
          winget_id: 'Google.Chrome',
        },
      ],
    ])
    const policyLookup = buildEffectivePolicyResourceLookup({
      sources: [{ policy_id: 'policy-fallback', policy_name: 'Windows Baseline' }],
      compile: {
        resources: [
          {
            key: { type: 'winget.package', id: 'google.chrome' },
            source: { policy_id: 'policy-1', policy_name: 'Windows Baseline' },
            effective_resource: { resource_id: 'pkg-google-chrome' },
          },
        ],
      },
    })
    const offer = {
      id: 'offer-chrome',
      tenant_id: 'tenant-1',
      device_id: 'device-1',
      source: 'winget',
      update_key: 'Google.Chrome',
      title: 'Google Chrome',
      classification: 'software',
      kb_ids: [],
      current_version: '1.0.0',
      available_version: '1.1.0',
      reboot_required: false,
      status: 'available',
      raw: {},
      detected_at: '2026-03-27T10:00:00.000Z',
      last_seen_at: '2026-03-27T10:00:00.000Z',
      ownership_library_item_id: 'item-local-chrome',
    } as any

    expect(buildSoftwareLibraryItemHref(byId.get('item-local-chrome')!)).toBe(
      '/library?tab=software&softwareId=item-local-chrome&softwareScope=local'
    )
    expect(buildPolicyResourceHref({ policyId: 'policy-1', resourceId: 'pkg-google-chrome' })).toBe(
      '/policies/policy-1?resourceId=pkg-google-chrome'
    )
    expect(
      resolveOfferOwnershipLinks(
        offer,
        {
          state: 'managed_by_policy',
          label: 'Managed by policy',
          tone: 'olive',
          detail: 'Declared in effective policy.',
        },
        byId,
        lookup,
        policyLookup
      )
    ).toEqual({
      libraryHref: '/library?tab=software&softwareId=item-local-chrome&softwareScope=local',
      policyHref: '/policies/policy-1?resourceId=pkg-google-chrome',
    })
  })

  test('falls back to the policy page when no resource-specific drill-through exists', () => {
    expect(
      buildEffectivePolicyResourceLookup({
        sources: [{ policy_id: 'policy-fallback', policy_name: 'Audit Mode' }],
        compile: { resources: [] },
      })
    ).toEqual({
      byWingetId: new Map(),
      fallback: { policyId: 'policy-fallback', policyName: 'Audit Mode', resourceId: null },
    })
    expect(buildPolicyResourceHref({ policyId: 'policy-fallback', policyName: 'Audit Mode', resourceId: null })).toBe(
      '/policies/policy-fallback'
    )
  })

  test('builds app-centric workflow rows that join inventory, offers, ownership, and maintenance intent', () => {
    const libraryItem = {
      id: 'item-local-chrome',
      name: 'Google Chrome',
      scope: 'local',
      source_type: 'winget',
      winget_id: 'Google.Chrome',
    }
    const inventoryLookup = {
      byName: new Map([
        [
          'google chrome',
          {
            id: 'item-local-chrome',
            name: 'Google Chrome',
            winget_id: 'Google.Chrome',
            libraryHref: '/library?tab=software&softwareId=item-local-chrome&softwareScope=local',
            policyHref: '/policies/policy-1?resourceId=pkg-google-chrome',
          },
        ],
      ]),
      policyManagedWingetIds: new Set(['google.chrome']),
    }
    const offerLookup = buildSoftwareLibraryLookup([libraryItem as any])
    const policyLookup = buildEffectivePolicyResourceLookup({
      sources: [{ policy_id: 'policy-1', policy_name: 'Windows Baseline' }],
      compile: {
        resources: [
          {
            key: { type: 'winget.package', id: 'google.chrome' },
            source: { policy_id: 'policy-1', policy_name: 'Windows Baseline' },
            effective_resource: { resource_id: 'pkg-google-chrome' },
          },
        ],
      },
    })

    const rows = buildApplicationWorkflowRows({
      inventoryItems: [
        {
          name: 'Google Chrome',
          version: '134.0.6998.89',
          publisher: 'Google LLC',
          install_date: '20260301',
        },
        {
          name: '7-Zip',
          version: '24.08',
          publisher: 'Igor Pavlov',
          install_date: '20260214',
        },
      ],
      offers: [
        {
          offer: {
            id: 'offer-chrome',
            tenant_id: 'tenant-1',
            device_id: 'device-1',
            source: 'winget',
            update_key: 'Google.Chrome',
            title: 'Google Chrome',
            classification: 'software',
            kb_ids: [],
            current_version: '134.0.6998.89',
            available_version: '135.0.0',
            reboot_required: false,
            status: 'available',
            raw: {},
            detected_at: '2026-03-27T10:00:00.000Z',
            last_seen_at: '2026-03-27T10:00:00.000Z',
            ownership_library_item_id: 'item-local-chrome',
          } as any,
          freshness: {
            state: 'fresh',
            label: 'Fresh',
            tone: 'olive',
            detail: 'Detected recently.',
          },
          ownership: {
            state: 'managed_by_policy',
            label: 'Managed by policy',
            tone: 'olive',
            detail: 'Declared in effective policy.',
          },
          links: {
            libraryHref: '/library?tab=software&softwareId=item-local-chrome&softwareScope=local',
            policyHref: '/policies/policy-1?resourceId=pkg-google-chrome',
          },
        },
      ],
      inventoryLookup,
      inventoryContextState: 'ready',
      softwareLibraryLookup: offerLookup,
      policyLookup,
    })

    expect(rows).toHaveLength(2)
    expect(rows[0]).toMatchObject({
      name: 'Google Chrome',
      hasInventory: true,
      hasUpdateOffer: true,
      maintenanceLabel: 'Policy-managed',
      links: {
        libraryHref: '/library?tab=software&softwareId=item-local-chrome&softwareScope=local',
        policyHref: '/policies/policy-1?resourceId=pkg-google-chrome',
      },
    })
    expect(rows[1]).toMatchObject({
      name: '7-Zip',
      hasInventory: true,
      hasUpdateOffer: false,
      maintenanceLabel: 'Observed only',
    })
  })

  test('bounds the application workflow when no search query is active', () => {
    const rows = Array.from({ length: 15 }, (_, idx) => ({
      key: `app-${idx + 1}`,
      name: `App ${idx + 1}`,
      installedVersion: null,
      availableVersion: null,
      publisher: null,
      installDate: null,
      ownership: { state: 'ad_hoc', label: 'Ad hoc', tone: 'gray', detail: 'Raw offer.' },
      links: {},
      maintenanceLabel: 'Ad hoc',
      maintenanceDetail: 'Manual patching.',
      hasInventory: true,
      hasUpdateOffer: idx < 3,
    }))

    expect(hasApplicationWorkflowOverflow(rows as any, '')).toBe(true)
    expect(limitApplicationWorkflowRows(rows as any, '', false)).toHaveLength(12)
    expect(limitApplicationWorkflowRows(rows as any, '', true)).toHaveLength(15)
    expect(limitApplicationWorkflowRows(rows as any, 'App 1', false)).toHaveLength(15)
  })
})
