import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../lib/api'

import { Group, Stack, Tabs, Text } from '@mantine/core'

export default function DeviceDetailPage() {
  const { deviceId } = useParams()

  const q = useQuery({
    queryKey: ['deviceDebug', deviceId],
    enabled: !!deviceId,
    queryFn: () => api.deviceDebug(deviceId!)
  })

  useEffect(() => {
    if (q.data?.detail !== undefined) {
      console.debug('Device debug detail', q.data.detail)
    }
  }, [q.data?.detail])

  if (q.isLoading) return <div>Loading…</div>
  if (q.isError) return <pre>{JSON.stringify(q.error, null, 2)}</pre>

  const data = q.data
  const healthUnavailable = data?.health === null
  const title = data?.title

  return (
    <Stack gap="lg">
      {/* BREADCRUMB ROW */}
      <Group justify="space-between" align="center">
        <Group gap="xs">
          <Text component={Link} to="/devices" fw={700} style={{ textDecoration: 'none' }}>
            Devices
          </Text>
          <Text c="dimmed">›</Text>
          <Text fw={800}>{title}</Text>
        </Group>

        {/* Placeholder for “…” actions later */}
        <Text c="dimmed">⋯</Text>
      </Group>

      {/* Tabs skeleton */}
      <Tabs defaultValue="overview">
        <Tabs.List>
          <Tabs.Tab value="overview">Overview</Tabs.Tab>
          <Tabs.Tab value="policies">Policies</Tabs.Tab>
          <Tabs.Tab value="tasks">Tasks</Tabs.Tab>
          <Tabs.Tab value="history">History</Tabs.Tab>
          <Tabs.Tab value="raw">Raw Data</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="overview" pt="md">
          <Text c="dimmed">Next: build the two-column layout + summary card here.</Text>
        </Tabs.Panel>

        <Tabs.Panel value="policies" pt="md">
          <Text c="dimmed">Next: show policy assignment + effective policy details here.</Text>
        </Tabs.Panel>

        <Tabs.Panel value="tasks" pt="md">
          <Text c="dimmed">Next: show queued tasks / commands here.</Text>
        </Tabs.Panel>

        <Tabs.Panel value="history" pt="md">
          <Text c="dimmed">Next: show recent runs here.</Text>
        </Tabs.Panel>

        <Tabs.Panel value="raw" pt="md">
          <Text fw={800} fz={20}>
            Device Debug (Raw)
          </Text>
          <Text c="dimmed" mb="sm">This page uses <code>GET /api/v1/admin/devices/{deviceId ?? '{id}'}/debug</code>
          </Text>

          {healthUnavailable ? (
            <div
              style={{
                border: '1px solid #F59E0B',
                backgroundColor: '#FFFBEB',
                color: '#92400E',
                padding: '12px',
                borderRadius: '8px',
                marginBottom: '16px',
              }}
            >
              <strong>Health data is not available on server.</strong> Ensure the device agent is running and has performed a heartbeat or run. On the device, run:{' '}
              <code> baseliner-agent health show --state-dir &lt;state-dir&gt;</code> and{' '}
              <code> baseliner-agent run-once --server &lt;server&gt</code>
            </div>
          ) : null}

          <h3>Summary</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.device, null, 2)}</pre>

          <h3>Assignments</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.assignments, null, 2)}</pre>

          <h3>Effective policy</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.effective_policy, null, 2)}</pre>

          <h3>Last run</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.last_run, null, 2)}</pre>
          <h3> Last run items</h3>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(data.last_run_items, null, 2)}</pre>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  )
}