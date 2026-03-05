import { describe, expect, test } from 'vitest'
import {
  buildIncidentCenterHref,
  buildIncidentCenterQueryStateParams,
  parseIncidentCenterQueryState,
} from './incidentCenterQueryState'

describe('parseIncidentCenterQueryState', () => {
  test('parses supported values', () => {
    const parsed = parseIncidentCenterQueryState(
      new URLSearchParams(
        'window=7d&status=resolved&severity=warning&search=host-a&incidentId=inc-77&tab=queue&source=dashboard',
      ),
    )

    expect(parsed).toEqual({
      window: '7d',
      status: 'resolved',
      severity: 'warning',
      search: 'host-a',
      incidentId: 'inc-77',
      tab: 'queue',
      source: 'dashboard',
    })
  })

  test('falls back to defaults for invalid enum values', () => {
    const parsed = parseIncidentCenterQueryState(
      new URLSearchParams('window=30d&status=bad&severity=high&tab=nope&incidentId='),
    )

    expect(parsed).toEqual({
      window: '24h',
      status: 'active',
      severity: 'all',
      search: '',
      incidentId: null,
      tab: 'triage',
      source: null,
    })
  })
})

describe('buildIncidentCenterQueryStateParams', () => {
  test('serializes only non-default values', () => {
    expect(buildIncidentCenterQueryStateParams({}).toString()).toBe('')

    const serialized = buildIncidentCenterQueryStateParams({
      window: '7d',
      status: 'all',
      severity: 'critical',
      search: 'hq-laptop',
      incidentId: 'inc-1',
      source: 'dashboard',
    }).toString()

    expect(serialized).toContain('window=7d')
    expect(serialized).toContain('status=all')
    expect(serialized).toContain('severity=critical')
    expect(serialized).toContain('search=hq-laptop')
    expect(serialized).toContain('incidentId=inc-1')
    expect(serialized).toContain('source=dashboard')
  })
})

describe('buildIncidentCenterHref', () => {
  test('builds base path when no params exist', () => {
    expect(buildIncidentCenterHref()).toBe('/incident-center')
  })

  test('builds query string path for deep links', () => {
    const href = buildIncidentCenterHref({
      status: 'all',
      tab: 'triage',
      incidentId: 'inc-4',
      source: 'dashboard',
    })

    expect(href).toContain('/incident-center?')
    expect(href).toContain('status=all')
    expect(href).toContain('incidentId=inc-4')
    expect(href).toContain('source=dashboard')
  })
})
