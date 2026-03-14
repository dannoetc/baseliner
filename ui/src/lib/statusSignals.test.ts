import { describe, expect, test } from 'vitest'
import {
  complianceSignalMeta,
  healthSignalMeta,
  lifecycleSignalMeta,
  runSignalMeta,
} from './statusSignals'

describe('statusSignals', () => {
  test('maps standard device lifecycle and health states', () => {
    expect(lifecycleSignalMeta('active')).toMatchObject({
      label: 'Active',
      tone: 'success',
      icon: 'check',
    })
    expect(healthSignalMeta({ status: 'ok' })).toMatchObject({
      label: 'Healthy',
      tone: 'success',
      icon: 'heartbeat',
    })
    expect(healthSignalMeta({ status: 'warn' })).toMatchObject({ label: 'Degraded', tone: 'warning' })
    expect(healthSignalMeta('offline')).toMatchObject({ label: 'Offline', tone: 'neutral' })
  })

  test('maps run states into operator facing signals', () => {
    expect(runSignalMeta('succeeded')).toMatchObject({
      label: 'Run passed',
      tone: 'success',
      icon: 'checklist',
    })
    expect(runSignalMeta('failed')).toMatchObject({ label: 'Run failed', tone: 'danger' })
    expect(runSignalMeta('leased')).toMatchObject({ label: 'Running', tone: 'info' })
  })

  test('derives compliance posture from lifecycle, run, and health', () => {
    expect(
      complianceSignalMeta({
        status: 'active',
        last_run: { status: 'succeeded' },
        health: { status: 'ok' },
      }),
    ).toMatchObject({ label: 'Compliant', tone: 'success' })

    expect(
      complianceSignalMeta({
        status: 'active',
        last_run: { status: 'failed' },
        health: { status: 'ok' },
      }),
    ).toMatchObject({ label: 'Failing', tone: 'danger' })
  })
})
