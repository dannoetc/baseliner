import { describe, expect, test } from 'vitest'
import {
  AGENT_UPGRADE_TABS,
  buildDevicesQueryStateParams,
  parseDevicesQueryState,
  preferredAgentReleaseId,
} from './DevicesPage'

describe('DevicesPage URL state', () => {
  test('parses recognized query params', () => {
    const params = new URLSearchParams(
      'q=edge&group=grp-1&status=deleted&activeOnly=1&sort=hostname_asc&quick=offline&offset=77&selected=device-1'
    )
    const parsed = parseDevicesQueryState(params, 50)
    expect(parsed).toEqual({
      q: 'edge',
      deviceGroupId: 'grp-1',
      statusFilter: 'deleted',
      activeOnly: true,
      sortKey: 'hostname_asc',
      quickView: 'offline',
      offset: 50,
      selectedDeviceId: 'device-1',
    })
  })

  test('falls back to defaults for invalid values', () => {
    const params = new URLSearchParams('status=oops&sort=wat&quick=nope&offset=-9')
    const parsed = parseDevicesQueryState(params, 50)
    expect(parsed.statusFilter).toBe('all')
    expect(parsed.sortKey).toBe('last_seen_desc')
    expect(parsed.quickView).toBe('all')
    expect(parsed.offset).toBe(0)
  })

  test('serializes only non-default values', () => {
    const out = buildDevicesQueryStateParams({
      q: '',
      deviceGroupId: 'all',
      statusFilter: 'all',
      activeOnly: false,
      sortKey: 'last_seen_desc',
      quickView: 'all',
      offset: 0,
      selectedDeviceId: null,
    })
    expect(out.toString()).toBe('')

    const custom = buildDevicesQueryStateParams({
      q: 'router',
      deviceGroupId: 'grp-3',
      statusFilter: 'active',
      activeOnly: true,
      sortKey: 'hostname_asc',
      quickView: 'needs-attention',
      offset: 100,
      selectedDeviceId: 'abc',
    })
    expect(custom.toString()).toContain('q=router')
    expect(custom.toString()).toContain('group=grp-3')
    expect(custom.toString()).toContain('offset=100')
  })
})

describe('agent upgrade modal structure', () => {
  test('keeps quick add release separate from the release picker flow', () => {
    expect(AGENT_UPGRADE_TABS).toEqual([
      { value: 'existing', label: 'Use existing release' },
      { value: 'quick-release', label: 'Quick add release' },
    ])
  })

  test('prefers the active release when opening the upgrade modal', () => {
    expect(
      preferredAgentReleaseId(
        [
          { id: 'release-183', active: false },
          { id: 'release-191', active: true },
        ],
        null,
      ),
    ).toBe('release-191')
  })

  test('switches from an inactive selection to the active release', () => {
    expect(
      preferredAgentReleaseId(
        [
          { id: 'release-183', active: false },
          { id: 'release-191', active: true },
        ],
        'release-183',
      ),
    ).toBe('release-191')
  })
})
