import { MantineProvider } from '@mantine/core'
import { MemoryRouter } from 'react-router-dom'
import AllLogsTab from './AllLogsTab'
import type { LogEvent } from '../../api/logs'

const sampleLogs: LogEvent[] = [
  {
    id: 'log-001',
    run_id: 'run-001',
    run_item_id: 'item-01',
    ts: new Date().toISOString(),
    level: 'info',
    message: 'Policy applied successfully to device alpha.',
    data: { policy: 'Baseline', duration_ms: 1200 },
    device_id: 'device-alpha',
    correlation_id: 'corr-001'
  },
  {
    id: 'log-002',
    run_id: 'run-002',
    run_item_id: null,
    ts: new Date(Date.now() - 1000 * 60).toISOString(),
    level: 'warning',
    message: 'Script output contained warnings about missing registry keys.',
    data: { warnings: 3 },
    device_id: 'device-beta',
    correlation_id: 'corr-002'
  }
]

export function AllLogsTabStory() {
  return (
    <MantineProvider>
      <MemoryRouter>
        <AllLogsTab initialItems={sampleLogs} disableFetch />
      </MemoryRouter>
    </MantineProvider>
  )
}
