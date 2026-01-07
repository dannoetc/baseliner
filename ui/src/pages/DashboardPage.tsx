import type { ReactNode } from 'react'
import { Badge, Box, Button, Card, Group, ScrollArea, SimpleGrid, Stack, Tabs, Table, Text, rem, } from '@mantine/core'
import classes from './DashboardPage.module.css'
import { Line, Doughnut, Chart as ChartComponent } from 'react-chartjs-2'
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  BarElement,
  BarController,
  PointElement,
  LineElement,
  LineController,
  Tooltip,
  Filler,
  ArcElement,
  DoughnutController,
  type ChartData,
  type ChartOptions,
} from 'chart.js'
import { IconAlertTriangle } from '@tabler/icons-react'
import { Link } from 'react-router-dom'


ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  BarController,
  PointElement,
  LineElement,
  LineController,
  Tooltip,
  Filler,
  ArcElement,
  DoughnutController,
)

type Severity = 'Critical' | 'Warning' | 'Info'
type SparkVariant = 'default' | 'failures'


function SparkArea({ variant = 'default' }: { variant?: SparkVariant }) {
  const dataPoints = variant === 'failures' ? [8, 6, 9, 12, 11, 13, 10, 12] : [6, 4, 3, 7, 14, 12, 16, 13]
  const max = Math.max(...dataPoints) + 2

  const data = {
    labels: dataPoints.map((_, idx) => idx + 1),
    datasets: [
      {
        data: dataPoints,
        fill: true,
        tension: 0.42,
        borderWidth: 1.2,
        pointRadius: 0,
        borderColor: variant === 'failures' ? 'rgba(180, 87, 83, 0.95)' : 'rgba(116, 129, 92, 0.75)',
        backgroundColor: (ctx: any) => {
          const { ctx: canvas, chartArea } = ctx.chart
          if (!chartArea) return 'rgba(116, 129, 92, 0.32)'
          const gradient = canvas.createLinearGradient(0, chartArea.top, 0, chartArea.bottom)
          gradient.addColorStop(0, variant === 'failures' ? 'rgba(180, 87, 83, 0.25)' : 'rgba(116, 129, 92, 0.35)')
          gradient.addColorStop(1, 'rgba(255,255,255,0.00)')
          return gradient
        },
      },
    ],
  }

  const options = {
    responsive: false,
    maintainAspectRatio: false,
    plugins: { legend: { display: false }, tooltip: { enabled: false } },
    scales: {
      x: { display: false },
      y: { display: false, min: 0, max },
    },
  }

  return (
    <Box
      style={{
        width: 176,
        height: 70,
        borderRadius: 10,
        overflow: 'hidden',
        border: '1px solid var(--mantine-color-gray-4)',
        background: 'linear-gradient(180deg, var(--mantine-color-gray-0), var(--mantine-color-gray-2))',
        position: 'relative',
      }}
    >
      <Line data={data} options={options} width={176} height={70} />

      <Box
        style={{
          position: 'absolute',
          left: 12,
          right: 12,
          top: 38,
          height: 2,
          borderRadius: 2,
          background: 'rgba(116, 129, 92, 0.35)',
        }}
      />

      {variant === 'failures' && (
        <Box
          style={{
            position: 'absolute',
            right: 10,
            top: 10,
            width: 28,
            height: 28,
            borderRadius: 999,
            background: 'rgba(180, 87, 83, 0.16)',
            border: '1px solid rgba(180, 87, 83, 0.25)',
            display: 'grid',
            placeItems: 'center',
          }}
          aria-label="Failures indicator"
        >
          <IconAlertTriangle size={16} color="rgba(180, 87, 83, 0.95)" />
        </Box>
      )}
    </Box>
  )
}

function MiniRing({
  labelValue = '91%',
  variant = 'compliance',
  size = 104,
}: {
  labelValue?: string
  variant?: 'compliance' | 'drift'
  size?: number
}) {
  const values =
    variant === 'compliance'
      ? [91, 9]
      : [78, 13, 9]

  const resolveVar = (name: string, fallback: string) => {
    if (typeof window === 'undefined') return fallback
    const v = getComputedStyle(document.documentElement).getPropertyValue(name)
    return v ? v.trim() : fallback
  }

  const colors =
    variant === 'compliance'
      ? [resolveVar('--mantine-color-olive-6', '#74815C'), resolveVar('--mantine-color-gray-3', '#EBE7E8')]
      : [resolveVar('--mantine-color-olive-6', '#74815C'), resolveVar('--mantine-color-gray-3', '#EBE7E8'), resolveVar('--mantine-color-red-7', '#B45753')]


  const data = {
    labels: values.map((_, idx) => `segment-${idx}`),
    datasets: [
      {
        data: values,
        backgroundColor: colors,
        borderWidth: 0,
        cutout: '72%',
      },
    ],
  }

  const options = { responsive: false, maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { enabled: false } } }

  return (
    <Box style={{ width: size, height: size, position: 'relative' }}>
      <Doughnut data={data} options={options} width={size} height={size} />
      <Text fw={600} ta="center" fz={18} c="gray.8" style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center' }}>
        {labelValue}
      </Text>
    </Box>
  )
}

function KpiCard({
  title,
  value,
  subtitle,
  right,
  subtitleAccent,
  tone = 'default',
}: {
  title: string
  value: string
  subtitle?: string
  right: ReactNode
  subtitleAccent?: ReactNode
  tone?: 'default' | 'devices'
}) {
  const isDevices = tone === 'devices'

  return (
    <Card
      radius="md"
      shadow="sm"
      withBorder
      style={{
        height: 132,
        background: isDevices
          ? 'linear-gradient(135deg, rgba(116,129,92,0.14) 0%, rgba(53,58,54,0.10) 55%, rgba(116,129,92,0.10) 100%)'
          : 'var(--mantine-color-gray-0)',
        borderColor: isDevices ? 'rgba(116,129,92,0.32)' : 'var(--mantine-color-gray-4)',
      }}
    >
      <Group justify="space-between" align="flex-start" wrap="nowrap" gap="md">
        <Stack gap={8} style={{ minWidth: 175, height: '100%' }}>
          <Group gap={10} align="baseline" wrap="nowrap">
            <Text fw={800} fz={32} lh={1}>
              {value}
            </Text>
            <Text fz={18} c="gray.8" fw={600}>
              {title}
            </Text>
          </Group>

          {subtitle && (
            <Group gap={6}>
              {subtitleAccent}
              <Text fz={14} c="gray.7">
                {subtitle}
              </Text>
            </Group>
          )}

          <Button
            variant="subtle"
            color="olive"
            size="xs"
            radius="md"
            px={0}
            style={{ marginTop: 'auto', alignSelf: 'flex-start' }}
          >
            View all
          </Button>
        </Stack>

        <Box>{right}</Box>
      </Group>
    </Card>
  )
}

function SeverityBadge({ severity }: { severity: Severity }) {
  const common = {
    variant: 'filled' as const,
    radius: 'sm' as const,
    size: 'md' as const,
    styles: {
      root: {
        height: rem(22),
        paddingInline: rem(10),
      },
      label: {
        fontSize: rem(12),
        fontWeight: 700,
        letterSpacing: rem(0.2),
      },
    },
  }

  if (severity === 'Critical') {
    return (
      <Badge color="red.7" {...common}>
        Critical
      </Badge>
    )
  }
  if (severity === 'Warning') {
    return (
      <Badge color="orange.5" {...common}>
        Warning
      </Badge>
    )
  }
  return (
    <Badge color="gray.7" {...common}>
      Info
    </Badge>
  )
}

function DevicePill({ n }: { n: number }) {
  const bg =
    n === 1 ? 'red.7' : n === 2 ? 'orange.5' : 'var(--mantine-color-gray-7)'

  return (
    <Box
      style={{
        width: 20,
        height: 20,
        borderRadius: 6,
        background: bg,
        display: 'grid',
        placeItems: 'center',
        color: 'white',
        fontSize: 13,
        fontWeight: 800,
      }}
    >
      {n}
    </Box>
  )
}

function OverviewChart() {
  const bars = [6, 4, 3, 7, 14, 12, 16, 13, 18, 22, 17, 14, 9, 7]
  const line = [2, 2, 3, 4, 7, 6, 8, 9, 11, 10, 12, 14, 16, 18]
  const max = Math.max(...bars, ...line) + 5
  const highlightIdx = [6, 9, 12]

  const data = {
    labels: bars.map((_, i) => `p-${i}`),
    datasets: [
      {
        type: 'bar' as const,
        data: bars,
        borderRadius: 4,
        backgroundColor: (ctx: any) => {
          const { ctx: canvas, chartArea } = ctx.chart
          if (!chartArea) return 'rgba(116, 129, 92, 0.78)'
          const gradient = canvas.createLinearGradient(0, chartArea.top, 0, chartArea.bottom)
          const isDark = ctx.dataIndex % 2 === 0
          if (isDark) {
            gradient.addColorStop(0, 'rgba(116, 129, 92, 0.28)')
            gradient.addColorStop(1, 'rgba(116, 129, 92, 0.78)')
          } else {
            gradient.addColorStop(0, 'rgba(140, 145, 119, 0.24)')
            gradient.addColorStop(1, 'rgba(140, 145, 119, 0.70)')
          }
          return gradient
        },
        borderSkipped: false,
      },
      {
        type: 'line' as const,
        data: line,
        borderColor: 'rgba(180, 87, 83, 0.92)',
        borderWidth: 1.15,
        fill: false,
        tension: 0.36,
        pointRadius: (ctx: any) => (highlightIdx.includes(ctx.dataIndex) || ctx.dataIndex === line.length - 1 ? 3.2 : 0),
        pointBackgroundColor: 'rgba(180, 87, 83, 0.95)',
        pointBorderColor: 'white',
        pointBorderWidth: 1.2,
      },
    ],
  } satisfies ChartData<'bar' | 'line', number[], string>

  const options: ChartOptions<'bar' | 'line'> = {
    responsive: true,
    maintainAspectRatio: false,
    scales: {
      x: { display: false, stacked: false, grid: { display: false }, ticks: { display: false } },
      y: { display: false, min: 0, max, grid: { display: false }, ticks: { display: false } },
    },
    plugins: { legend: { display: false }, tooltip: { enabled: false } },
  }

  return (
    <Box
      style={{
        position: 'relative',
        height: 148,
        borderRadius: 10,
        border: '1px solid var(--mantine-color-gray-4)',
        background: 'linear-gradient(180deg, var(--mantine-color-gray-0), var(--mantine-color-gray-1))',
        padding: 12,
        overflow: 'hidden',
      }}
    >
      <ChartComponent type="bar" data={data} options={options} />
    </Box>
  )
}

function ViewAllButton({
  to,
  children,
}: {
  to: string
  children: ReactNode
}) {
  return (
    <Button
      component={Link}
      to={to}
      radius="md"
      size="xs"
      styles={{
        root: {
          height: rem(28),
          paddingInline: rem(12),
          backgroundColor: 'rgba(116,129,92,0.10)',
          border: '1px solid rgba(116,129,92,0.16)',
        },
        label: {
          color: 'var(--mantine-color-gray-9)',
          fontWeight: 600,
        },
      }}
    >
      {children}
    </Button>
  )
}

export default function DashboardPage() {
  return (
    <Stack gap="lg">
      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing={{ base: 'lg', lg: 'xl' }} verticalSpacing="lg" styles={{ root: { alignItems: 'start' } }}>
        <KpiCard tone="devices" title="Devices" value="384" subtitle="30 online, 21 stale" right={<SparkArea />} />

        <KpiCard
          title="Compliance"
          value="91%"
          subtitle="+ 2% last 24h"
          subtitleAccent={<Text fw={700} c="olive.6" fz={14}>+</Text>}
          right={<MiniRing labelValue="91%" variant="compliance" />}
        />

        <KpiCard
          title="Failures"
          value="4"
          subtitle="+ 1 vs previous"
          subtitleAccent={<Text fw={700} c="orange.5" fz={14}>+</Text>}
          right={<SparkArea variant="failures" />}
        />

        <KpiCard
          title="Drift"
          value="9"
          subtitle="+ 3 vs previous"
          subtitleAccent={<Text fw={700} c="orange.5" fz={14}>+</Text>}
          right={<MiniRing labelValue="91%" variant="drift" />}
        />
      </SimpleGrid>

      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing={{ base: 'lg', lg: 'xl' }} verticalSpacing="lg" styles={{ root: { alignItems: 'flex-start' } }}>
        <Card bg="gray.0" radius="md" shadow="sm" withBorder>
          <Group justify="space-between" mb="sm" wrap="nowrap">
            <Text className={classes.needsAttentionTitle}>Needs Attention</Text>
            <ViewAllButton to="/devices">View all ›</ViewAllButton>
          </Group>

          <Tabs
            defaultValue="all"
            variant="pills"
            color="olive"
            styles={{
              list: { gap: rem(8) },
              tab: {
                height: rem(32),
                paddingInline: rem(14),
                fontSize: rem(13),
                fontWeight: 600,
              },
            }}
          >
            <Tabs.List>
              <Tabs.Tab value="all">All</Tabs.Tab>
              <Tabs.Tab value="critical">Critical</Tabs.Tab>
              <Tabs.Tab value="warning">Warning</Tabs.Tab>
              <Tabs.Tab value="info">Info</Tabs.Tab>
            </Tabs.List>

            <Tabs.Panel value="all" pt="sm">
              <ScrollArea h={220} type="auto" scrollbarSize={8} offsetScrollbars>
                <Box pb="xs">
                  <Table
                    verticalSpacing="md"
                    styles={{
                      th: { fontSize: rem(13), fontWeight: 700 },
                      td: { fontSize: rem(14) },
                    }}
                  >
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Device</Table.Th>
                        <Table.Th>Reason</Table.Th>
                        <Table.Th>Severity</Table.Th>
                        <Table.Th>Last Seen</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {[
                        { pill: 1, device: 'beta-laptop', reason: 'Policy Audit Failed', sev: 'Critical', seen: '4 hours ago' },
                        { pill: 2, device: 'delta-db', reason: 'May require system', sev: 'Warning', seen: '39 mins ago' },
                        { pill: 1, device: 'gamma-web', reason: 'Policy Mismatch Detected', sev: 'Critical', seen: '2 hours ago' },
                        { pill: 2, device: 'epsilon-api', reason: 'May require system', sev: 'Warning', seen: '42 mins ago' },
                        { pill: 1, device: 'beta-laptop', reason: 'Service check failed', sev: 'Critical', seen: '1 day ago' },
                        { pill: 1, device: 'delta-db', reason: 'Policy Audit Failed', sev: 'Critical', seen: '1 day ago' },
                      ].map((row, idx) => (
                        <Table.Tr key={idx}>
                          <Table.Td>
                            <Group gap={10}>
                              <DevicePill n={row.pill} />
                              <Text fw={600}>{row.device}</Text>
                            </Group>
                          </Table.Td>
                          <Table.Td c="gray.8">{row.reason}</Table.Td>
                          <Table.Td><SeverityBadge severity={row.sev as Severity} /></Table.Td>
                          <Table.Td c="gray.7">{row.seen}</Table.Td>
                        </Table.Tr>
                      ))}
                    </Table.Tbody>
                  </Table>
                </Box>
              </ScrollArea>
            </Tabs.Panel>
          </Tabs>
        </Card>

        <Stack style={{ flex: 1 }} gap="lg">
          <Card bg="gray.0" radius="md" shadow="sm" withBorder>
            <Group justify="space-between" mb="sm" wrap="nowrap">
              <Text fw={700} size="lg">Organization Overview</Text>
              <ViewAllButton to="/reports">View all ›</ViewAllButton>
            </Group>

            <Group gap="lg" mb="sm">
              <Group gap={8}>
                <Box style={{ width: 10, height: 10, borderRadius: 999, background: 'rgba(116, 129, 92, 0.75)' }} />
                <Text size="sm" c="gray.8">Scans completed</Text>
              </Group>
              <Group gap={8}>
                <Box style={{ width: 10, height: 10, borderRadius: 999, background: 'rgba(180, 87, 83, 0.85)' }} />
                <Text size="sm" c="gray.8">Failed</Text>
              </Group>
            </Group>

            <OverviewChart />

            <Group justify="space-between" mt="sm">
              <Text size="sm" c="gray.7">Last Run: <Text span c="gray.9" fw={600}>2 mins ago</Text></Text>
              <Text size="sm" c="gray.7">Online: <Text span c="gray.9" fw={600}>30</Text></Text>
              <Text size="sm" c="gray.7">Stale: <Text span c="gray.9" fw={600}>21</Text></Text>
              <Text size="sm" c="gray.7">Unhealthy: <Text span c="gray.9" fw={600}>5</Text></Text>
            </Group>
          </Card>

          <Card bg="gray.0" radius="md" shadow="sm" withBorder>
            <Group justify="space-between" mb="sm" wrap="nowrap">
              <Text fw={700} size="lg">Recent Runs</Text>
              <ViewAllButton to="/runs">View all ›</ViewAllButton>
            </Group>

            <Table
              verticalSpacing="md"
              styles={{
                th: { fontSize: rem(13), fontWeight: 700 },
                td: { fontSize: rem(14) },
              }}
            >
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Hostname</Table.Th>
                  <Table.Th>OS</Table.Th>
                  <Table.Th>Status</Table.Th>
                  <Table.Th>Time</Table.Th>
                  <Table.Th>Duration</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {[
                  { host: 'alpha-server', os: 'Linux', status: 'Healthy', time: '26s', dur: '26s' },
                  { host: 'beta-laptop', os: 'Windows', status: 'Stale', time: '1m 11s', dur: '1m 11s' },
                  { host: 'gamma-web', os: 'Windows', status: 'Unknown', time: '35s', dur: '40s' },
                  { host: 'gamma-web', os: 'Windows', status: 'Unknown', time: '59s', dur: '59s' },
                ].map((r, idx) => (
                  <Table.Tr key={idx}>
                    <Table.Td fw={600}>{r.host}</Table.Td>
                    <Table.Td c="gray.8">{r.os}</Table.Td>
                    <Table.Td>
                      <Badge
                        radius="sm"
                        variant="filled"
                        styles={{
                          root: { height: rem(22), paddingInline: rem(10) },
                          label: { fontSize: rem(12), fontWeight: 700, letterSpacing: rem(0.2) },
                        }}
                        color={
                          r.status === 'Healthy'
                            ? 'olive.6'
                            : r.status === 'Stale'
                              ? 'orange.5'
                              : 'gray.7'
                        }
                      >
                        {r.status}
                      </Badge>
                    </Table.Td>
                    <Table.Td c="gray.8">{r.time}</Table.Td>
                    <Table.Td c="gray.8">{r.dur}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Card>
        </Stack>
      </SimpleGrid>
    </Stack>
  )
}
