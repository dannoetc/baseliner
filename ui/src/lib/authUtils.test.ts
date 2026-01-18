import { describe, expect, test } from 'vitest'
import { looksLikeAdminKey } from './authUtils'

describe('looksLikeAdminKey', () => {
  test('accepts sk_ prefixed keys', () => {
    expect(looksLikeAdminKey('sk_test_1234567890')).toBe(true)
  })

  test('rejects email identifiers', () => {
    expect(looksLikeAdminKey('user@example.com')).toBe(false)
  })

  test('accepts long opaque tokens without email characters', () => {
    expect(looksLikeAdminKey('A'.repeat(40))).toBe(true)
  })

  test('rejects short strings', () => {
    expect(looksLikeAdminKey('short-key')).toBe(false)
  })
})
