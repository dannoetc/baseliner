import { Badge, Box, Card, Group, SimpleGrid, Table, Text, Anchor, Stack, Divider } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { api } from '../lib/api'

function chipColor(sev: string) {
  const s = sev.toLowerCase()
  if (s === 'critical') return 'red'
  if (s === 'warning') return 'yellow'
  if (s === 'info') return 'blue'
  return 'gray'
}

function MetricTile({ title, value, sub, to }: { title: string; value: string; sub?: string; to: string }) {
  const nav = useNavigate()
  return (
    <Card
      withBorder
      radius="lg"
      padding="md"
      style={{ cursor: 'pointer', transition: 'transform 120ms ease, box-shadow 120ms ease' }}
      onClick={() => nav(to)}
      onMouseEnter={(e) => {
        ;(e.currentTarget as HTMLElement).style.transform = 'translateY(-1px)'
      }}
      onMouseLeave={(e) => {
        ;(e.currentTarget as HTMLElement).style.transform = 'translateY(0px)'
      }}
    >
      <Stack gap={6}>
        <Text fz={13} c="dimmed" fw={600} style={{ letterSpacing: 0.2 }}>
          {title}
        </Text>
        <Text fz={32} fw={700} c="#1F2937" style={{ lineHeight: 1.1 }}>
          {value}
        </Text>
        {sub ? (
          <Text fz={12} c="dimmed">
            {sub}
          </Text>
        ) : null}
        <Anchor
          component="button"
          onClick={(e) => {
            e.stopPropagation()
            nav(to)
          }}
          style={{ alignSelf: 'flex-start', fontSize: 12, fontWeight: 600 }}
          c="olive"
        >
          View all
        </Anchor>
      </Stack>
    </Card>
  )
}

function OrgOverviewChart() {
  // Minimal inline SVG so we don't pull charting deps yet.
  return (
    <Box>
      <Box
        style={{
          height: 180,
          borderRadius: 14,
          background: '#FFFFFF',
          border: '1px solid #E1E4DE',
          overflow: 'hidden'
        }}
      >
        <svg viewBox="0 0 600 200" width="100%" height="100%" preserveAspectRatio="none">
          <rect x="0" y="0" width="600" height="200" fill="#ffffff" />
          {/* grid */}
          {Array.from({ length: 5 }).map((_, i) => (
            <line key={i} x1="0" x2="600" y1={40 + i * 30} y2={40 + i * 30} stroke="#EEF0EB" strokeWidth="1" />
          ))}
          {/* bars */}
          {[32, 46, 60, 48, 70, 66, 78, 72, 84, 90].map((h, i) => (
            <rect
              key={i}
              x={40 + i * 52}
              y={170 - h}
              width="28"
              height={h}
              rx="6"
              fill="#E7EDDC"
              stroke="#D6DEB9"
            />
          ))}
          {/* line */}
          <path
            d="M54 125 L106 112 L158 96 L210 104 L262 86 L314 92 L366 78 L418 82 L470 70 L522 64"
            fill="none"
            stroke="#6A7B39"
            strokeWidth="3"
            strokeLinecap="round"
          />
          {[54, 106, 158, 210, 262, 314, 366, 418, 470, 522].map((x, i) => {
            const y = [125, 112, 96, 104, 86, 92, 78, 82, 70, 64][i]
            return <circle key={i} cx={x} cy={y} r="4" fill="#6A7B39" />
          })}
        </svg>
      </Box>

      <Group gap="sm" mt="sm">
        <Group gap={6}>
          <Box style={{ width: 10, height: 10, borderRadius: 999, background: '#6A7B39' }} />
          <Text fz={12} c="dimmed">
            Failed
          </Text>
        </Group>
        <Group gap={6}>
          <Box style={{ width: 10, height: 10, borderRadius: 999, background: '#D6DEB9' }} />
          <Text fz={12} c="dimmed">
            Scans completed
          </Text>
        </Group>
      </Group>
    </Box>
  )
}

export default function DashboardPage() {
  const nav = useNavigate()

  const devicesQ = useQuery({
    queryKey: ['devices', 'dashboard'],
    queryFn: () => api.listDevices({ limit: 250, offset: 0, include_health: true })
  })

  const devices: any[] = (devicesQ.data?.items || []) as any[]
  const total = devices.length
  const unhealthy = devices.filter((d) => (d.health?.status || '').toLowerCase() === 'unhealthy').length
  const stale = devices.filter((d) => (d.status || '').toLowerCase() === 'stale').length

  // Placeholder compliance/drift until we have endpoints.
  const compliancePct = total ? Math.max(0, Math.min(100, 100 - Math.round((unhealthy / total) * 100))) : 0
  const drift = Math.round((stale / Math.max(1, total)) * 12)
  const failures = Math.min(12, unhealthy)

  const needsAttention = devices
    .map((d) => {
      const sev = (d.health?.status || '').toLowerCase() === 'unhealthy' ? 'Critical' : (d.status || '').toLowerCase() === 'stale' ? 'Warning' : 'Info'
      return {
        id: d.id,
        device: d.hostname || d.device_key || d.id,
        reason: (d.health?.status || '').toLowerCase() === 'unhealthy' ? 'Failed last baseline run' : (d.status || '').toLowerCase() === 'stale' ? 'No heartbeat detected' : 'Check-in pending',
        severity: sev,
        lastSeen: d.last_seen_at ? new Date(d.last_seen_at).toLocaleString() : ''
      }
    })
    .sort((a, b) => {
      const rank = (s: string) => (s === 'Critical' ? 0 : s === 'Warning' ? 1 : 2)
      return rank(a.severity) - rank(b.severity)
    })
    .slice(0, 6)

  const recentRuns = [
    { host: 'DESKTOP-FTVVO4A', os: 'Windows', status: 'Healthy', time: '2 min ago', duration: '14s' },
    { host: 'srv-linux-01', os: 'Linux', status: 'Healthy', time: '18 min ago', duration: '11s' },
    { host: 'macbook-air', os: 'macOS', status: 'Stale', time: '3h ago', duration: '—' },
    { host: 'dev-win-02', os: 'Windows', status: 'Unknown', time: '1d ago', duration: '—' }
  ]

  return (
    <Stack gap="md">
      <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="md">
        <MetricTile title="Devices" value={String(total)} sub={`${Math.max(0, total - stale)} online • ${stale} stale`} to="/devices" />
        <MetricTile title="Compliance" value={`${compliancePct}%`} sub="Across enrolled devices" to="/reports" />
        <MetricTile title="Failures" value={String(failures)} sub="Last 24 hours" to="/runs" />
        <MetricTile title="Drift" value={String(drift)} sub="Requires review" to="/reports" />
      </SimpleGrid>

      <Group align="flex-start" gap="md" wrap="nowrap">
        <Card withBorder radius="lg" padding="md" style={{ flex: 1 }}>
          <Group justify="space-between" mb="xs">
            <Text fw={700} fz={16} c="#1F2937">
              Needs Attention
            </Text>
            <Anchor component="button" c="olive" fz={12} fw={600} onClick={() => nav('/devices')}>
              View all
            </Anchor>
          </Group>

          <Divider my="sm" color="#EEF0EB" />

          <Table striped highlightOnHover withTableBorder={false} withColumnBorders={false} verticalSpacing="sm" horizontalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Device</Table.Th>
                <Table.Th>Reason</Table.Th>
                <Table.Th>Severity</Table.Th>
                <Table.Th>Last seen</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {needsAttention.map((r) => (
                <Table.Tr key={r.id} style={{ cursor: 'pointer' }} onClick={() => nav(`/devices/${r.id}`)}>
                  <Table.Td>
                    <Text fw={600} fz={13} c="#1F2937">
                      {r.device}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <Text fz={13} c="dimmed">
                      {r.reason}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <Badge variant="light" color={chipColor(r.severity)}>
                      {r.severity}
                    </Badge>
                  </Table.Td>
                  <Table.Td>
                    <Text fz={13} c="dimmed">
                      {r.lastSeen}
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>

          {devicesQ.isLoading ? (
            <Text fz={12} c="dimmed" mt="sm">
              Loading devices…
            </Text>
          ) : devicesQ.isError ? (
            <Text fz={12} c="red" mt="sm">
              Unable to load devices for dashboard.
            </Text>
          ) : null}
        </Card>

        <Box style={{ width: 520, maxWidth: '40%' }}>
          <Card withBorder radius="lg" padding="md" mb="md">
            <Group justify="space-between" mb="xs">
              <Text fw={700} fz={16} c="#1F2937">
                Organization Overview
              </Text>
              <Anchor component="button" c="olive" fz={12} fw={600} onClick={() => nav('/reports')}>
                View all
              </Anchor>
            </Group>
            <OrgOverviewChart />
          </Card>

          <Card withBorder radius="lg" padding="md">
            <Group justify="space-between" mb="xs">
              <Text fw={700} fz={16} c="#1F2937">
                Recent Runs
              </Text>
              <Anchor component="button" c="olive" fz={12} fw={600} onClick={() => nav('/runs')}>
                View all
              </Anchor>
            </Group>
            <Divider my="sm" color="#EEF0EB" />
            <Table verticalSpacing="sm" horizontalSpacing="sm" withTableBorder={false}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Host</Table.Th>
                  <Table.Th>OS</Table.Th>
                  <Table.Th>Status</Table.Th>
                  <Table.Th>Time</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {recentRuns.map((r) => (
                  <Table.Tr key={r.host} style={{ cursor: 'pointer' }} onClick={() => nav('/runs')}>
                    <Table.Td>
                      <Text fw={600} fz={13} c="#1F2937">
                        {r.host}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <Text fz={13} c="dimmed">
                        {r.os}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <Badge variant="light" color={r.status === 'Healthy' ? 'green' : r.status === 'Stale' ? 'yellow' : 'gray'}>
                        {r.status}
                      </Badge>
                    </Table.Td>
                    <Table.Td>
                      <Text fz={13} c="dimmed">
                        {r.time}
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Card>
        </Box>
      </Group>
    </Stack>
  )
}
