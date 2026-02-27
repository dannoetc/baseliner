import { afterEach, describe, expect, test, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'
import LogTable from '../../../components/LogTable'
import type { LogEvent } from '../../../api/logs'

const sampleLog: LogEvent = {
  id: 'log-1',
  run_id: 'run-123',
  run_item_id: 'item-1',
  ts: new Date().toISOString(),
  level: 'info',
  message: 'Sample log message for testing.',
  data: { foo: 'bar' },
  device_id: 'device-1',
  correlation_id: 'corr-1'
}

describe('LogTable', () => {
  afterEach(() => cleanup())

  test('expands log and triggers view run', async () => {
    const onViewRun = vi.fn()
    render(
      <MantineProvider>
        <LogTable items={[sampleLog]} onViewRun={onViewRun} />
      </MantineProvider>
    )

    await userEvent.click(screen.getByLabelText('Expand log'))
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toBeInTheDocument()
    expect(within(dialog).getByText(sampleLog.message)).toBeInTheDocument()

    await userEvent.click(screen.getByLabelText('Open related'))
    expect(onViewRun).toHaveBeenCalledWith(sampleLog.run_id)
  })
})
