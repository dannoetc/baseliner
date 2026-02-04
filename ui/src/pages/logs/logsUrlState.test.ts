import { describe, expect, it } from 'vitest'
import { normalizeLogsTab } from './logsUrlState'

describe('normalizeLogsTab', () => {
  it('defaults to runs when empty', () => {
    expect(normalizeLogsTab(null)).toBe('runs')
    expect(normalizeLogsTab('')).toBe('runs')
  })

  it('maps legacy tabs to logs', () => {
    expect(normalizeLogsTab('all')).toBe('logs')
  })

  it('accepts valid tabs', () => {
    expect(normalizeLogsTab('runs')).toBe('runs')
    expect(normalizeLogsTab('logs')).toBe('logs')
    expect(normalizeLogsTab('audit')).toBe('audit')
  })

  it('falls back to runs on unknown values', () => {
    expect(normalizeLogsTab('unknown')).toBe('runs')
  })
})
