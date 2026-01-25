import { describe, expect, test } from 'vitest'
import { parseCommandOutput } from './DeviceDetailPage'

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
