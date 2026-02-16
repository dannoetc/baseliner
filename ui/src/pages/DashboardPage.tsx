import type { ReactNode } from 'react'
import { useEffect, useMemo, useState } from 'react'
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
import {
  api,
  DEFAULT_DEVICE_LIMIT,
  fetchDevicesWithFallback,
  type ApiError,
} from '../lib/api'
import { semanticColors } from '../theme'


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

type AttentionRow = {
  pill: number
  device: string
  reason: string
  severity: Severity
  lastSeen: string
}

type RunRow = {
  id: string
  host: string
  os: string
  status: string
  time: string
  duration: string
}



const resolveCssColor = (name: string, fallback: string) => {
  if (typeof window === 'undefined') return fallback
  const value = getComputedStyle(document.documentElement).getPropertyValue(name)
  return value ? value.trim() : fallback
}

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
        borderColor: variant === 'failures'
          ? resolveCssColor('--mantine-color-red-7', '#c92a2a')
          : resolveCssColor('--mantine-color-olive-6', '#6c8b3d'),
        backgroundColor: (ctx: any) => {
          const { ctx: canvas, chartArea } = ctx.chart
          if (!chartArea) return resolveCssColor('--mantine-color-olive-2', '#d7e7bd')
          const gradient = canvas.createLinearGradient(0, chartArea.top, 0, chartArea.bottom)
          gradient.addColorStop(
            0,
            variant === 'failures'
              ? resolveCssColor('--mantine-color-red-2', '#ffc9c9')
              : resolveCssColor('--mantine-color-olive-2', '#d7e7bd'),
          )
          gradient.addColorStop(1, 'transparent')
          return gradient
        },
      },
    ],
  }

  const options = {
    responsive: true,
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
        width: '100%',
        minWidth: 132,
        maxWidth: 176,
        minHeight: 70,
        height: 'clamp(70px, 9vw, 84px)',
        borderRadius: 10,
        overflow: 'hidden',
        border: '1px solid var(--mantine-color-gray-4)',
        background: 'linear-gradient(180deg, var(--mantine-color-gray-0), var(--mantine-color-gray-2))',
        position: 'relative',
      }}
    >
      <Line data={data} options={options} />

      <Box
        style={{
          position: 'absolute',
          left: 12,
          right: 12,
          top: 38,
          height: 2,
          borderRadius: 2,
          background: 'var(--mantine-color-olive-2)',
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
            background: 'var(--mantine-color-red-1)',
            border: '1px solid var(--mantine-color-red-3)',
            display: 'grid',
            placeItems: 'center',
          }}
          aria-label="Failures indicator"
        >
          <IconAlertTriangle size={16} color="var(--mantine-color-red-7)" />
        </Box>
      )}
    </Box>
  )
}

function MiniRing({
  labelValue = '91%',
  variant = 'compliance',
  maxSize = 104,
}: {
  labelValue?: string
  variant?: 'compliance' | 'drift'
  maxSize?: number
}) {
  const values =
    variant === 'compliance'
      ? [91, 9]
      : [78, 13, 9]



  const colors =
    variant === 'compliance'
      ? [resolveCssColor('--mantine-color-olive-6', 'var(--mantine-color-olive-6)'), resolveCssColor('--mantine-color-gray-3', 'var(--mantine-color-gray-3)')]
      : [resolveCssColor('--mantine-color-olive-6', 'var(--mantine-color-olive-6)'), resolveCssColor('--mantine-color-gray-3', 'var(--mantine-color-gray-3)'), resolveCssColor('--mantine-color-red-7', 'var(--mantine-color-red-7)')]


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

  const options = { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { enabled: false } } }

  return (
    <Box
      style={{
        width: '100%',
        maxWidth: maxSize,
        aspectRatio: '1 / 1',
        minWidth: 82,
        minHeight: 82,
        position: 'relative',
      }}
    >
      <Doughnut data={data} options={options} />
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
        minHeight: 132,
        background: isDevices
          ? 'linear-gradient(135deg, var(--mantine-color-olive-0) 0%, var(--mantine-color-gray-1) 55%, var(--mantine-color-olive-1) 100%)'
          : 'var(--mantine-color-gray-0)',
        borderColor: isDevices ? 'var(--mantine-color-olive-3)' : 'var(--mantine-color-gray-4)',
      }}
    >
      <Group justify="space-between" align="stretch" wrap="nowrap" gap="sm">
        <Stack gap="xs" style={{ minWidth: 0, flex: 1 }}>
          <Group gap="xs" align="baseline" wrap="wrap">
            <Text fw={800} lh={1} style={{ fontSize: 'clamp(1.75rem, 2.6vw, 2rem)' }}>
              {value}
            </Text>
            <Text c="gray.8" fw={600} style={{ fontSize: 'clamp(1rem, 1.4vw, 1.125rem)', overflowWrap: 'anywhere' }}>
              {title}
            </Text>
          </Group>

          {subtitle && (
            <Group gap={6} wrap="wrap" align="center">
              {subtitleAccent}
              <Text fz={14} c="gray.7" style={{ overflowWrap: 'anywhere' }}>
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

        <Box style={{ width: 'clamp(86px, 38%, 176px)', minWidth: 86, alignSelf: 'stretch', display: 'flex', justifyContent: 'flex-end', alignItems: 'center' }}>{right}</Box>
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
      <Badge color={semanticColors.critical.base} {...common}>
        Critical
      </Badge>
    )
  }
  if (severity === 'Warning') {
    return (
      <Badge color={semanticColors.warning.base} {...common}>
        Warning
      </Badge>
    )
  }
  return (
    <Badge color={semanticColors.neutral.mutedText} {...common}>
      Info
    </Badge>
  )
}

function DevicePill({ n }: { n: number }) {
  const bg =
    n === 1 ? semanticColors.critical.base : n === 2 ? semanticColors.warning.base : 'var(--mantine-color-gray-7)'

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

function OverviewChart({
  bars,
  line,
  labels,
  hasData,
}: {
  bars: number[]
  line: number[]
  labels: string[]
  hasData: boolean
}) {
  if (!hasData) {
    return (
      <Box
        style={{
          position: 'relative',
          height: 148,
          borderRadius: 10,
          border: '1px solid var(--mantine-color-gray-4)',
          background: 'linear-gradient(180deg, var(--mantine-color-gray-0), var(--mantine-color-gray-1))',
          padding: 12,
          display: 'grid',
          placeItems: 'center',
        }}
      >
        <Text size="sm" c="gray.6">
          No run data yet
        </Text>
      </Box>
    )
  }

  const max = Math.max(...bars, ...line) + 5
  const highlightIdx = [line.length - 1]

  const data = {
    labels,
    datasets: [
      {
        type: 'bar' as const,
        data: bars,
        borderRadius: 4,
        backgroundColor: (ctx: any) => {
          const { ctx: canvas, chartArea } = ctx.chart
          if (!chartArea) return resolveCssColor('--mantine-color-olive-6', '#6c8b3d')
          const gradient = canvas.createLinearGradient(0, chartArea.top, 0, chartArea.bottom)
          const isDark = ctx.dataIndex % 2 === 0
          if (isDark) {
            gradient.addColorStop(0, resolveCssColor('--mantine-color-olive-2', '#d7e7bd'))
            gradient.addColorStop(1, resolveCssColor('--mantine-color-olive-6', '#6c8b3d'))
          } else {
            gradient.addColorStop(0, resolveCssColor('--mantine-color-olive-3', '#c2d99f'))
            gradient.addColorStop(1, resolveCssColor('--mantine-color-olive-5', '#7d9954'))
          }
          return gradient
        },
        borderSkipped: false,
      },
      {
        type: 'line' as const,
        data: line,
        borderColor: 'var(--mantine-color-red-7)',
        borderWidth: 1.15,
        fill: false,
        tension: 0.36,
        pointRadius: (ctx: any) => (highlightIdx.includes(ctx.dataIndex) || ctx.dataIndex === line.length - 1 ? 3.2 : 0),
        pointBackgroundColor: 'var(--mantine-color-red-7)',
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
          backgroundColor: 'var(--mantine-color-olive-0)',
          border: '1px solid var(--mantine-color-olive-2)',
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

const normalizeStatus = (value?: string | null) => (value || '').toLowerCase()

const formatRelativeTime = (value?: string | null) => {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const diffMs = Date.now() - date.getTime()
  const diffMinutes = Math.round(diffMs / 60000)
  if (diffMinutes < 1) return 'just now'
  if (diffMinutes < 60) return `${diffMinutes} min${diffMinutes === 1 ? '' : 's'} ago`
  const diffHours = Math.round(diffMinutes / 60)
  if (diffHours < 24) return `${diffHours} hour${diffHours === 1 ? '' : 's'} ago`
  const diffDays = Math.round(diffHours / 24)
  return `${diffDays} day${diffDays === 1 ? '' : 's'} ago`
}

const formatDuration = (start?: string | null, end?: string | null) => {
  if (!start || !end) return '—'
  const startDate = new Date(start)
  const endDate = new Date(end)
  if (Number.isNaN(startDate.getTime()) || Number.isNaN(endDate.getTime())) return '—'
  const seconds = Math.max(0, Math.round((endDate.getTime() - startDate.getTime()) / 1000))
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  const remainder = seconds % 60
  return `${minutes}m ${remainder}s`
}

const resolveRunStatus = (run: any) => {
  const status = normalizeStatus(run?.status || run?.summary?.status)
  if (status) return status
  return 'unknown'
}

const isRunFailure = (run: any) => {
  const status = resolveRunStatus(run)
  return ['failed', 'error', 'unhealthy', 'critical'].includes(status)
}

export default function DashboardPage() {
  const [devices, setDevices] = useState<any[]>([])
  const [runs, setRuns] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [deviceLoadError, setDeviceLoadError] = useState('')

  useEffect(() => {
    let active = true

    const loadData = async () => {
      setLoading(true)
      setDeviceLoadError('')
      const [devicesResult, runsResult] = await Promise.allSettled([
        fetchDevicesWithFallback({ limit: DEFAULT_DEVICE_LIMIT }),
        api.listRuns({ limit: 30 }),
      ])

      if (!active) return

      if (devicesResult.status === 'fulfilled') {
        setDevices(devicesResult.value?.items || [])
      } else {
        const err = devicesResult.reason as ApiError
        console.error('Failed to load devices', err, err?.detail)
        setDeviceLoadError('Unable to load devices. Please try again.')
        setDevices([])
      }

      if (runsResult.status === 'fulfilled') {
        setRuns(runsResult.value?.items || [])
      } else {
        console.error('Failed to load runs', runsResult.reason)
        setRuns([])
      }

      setLoading(false)
    }

    loadData()

    return () => {
      active = false
    }
  }, [])

  const deviceHealthSummary = useMemo(() => {
    const total = devices.length
    let online = 0
    let stale = 0
    let unhealthy = 0
    let healthy = 0

    devices.forEach((device) => {
      const status = normalizeStatus(device?.health?.status)
      if (status === 'ok') {
        online += 1
        healthy += 1
      }
      if (device?.health?.stale) stale += 1
      if (device?.health && status && status !== 'ok') unhealthy += 1
    })

    return { total, online, stale, unhealthy, healthy }
  }, [devices])

  const hasHealthData = useMemo(
    () => devices.some((device) => device?.health),
    [devices]
  )
  const deviceNameById = useMemo(() => {
    const map = new Map<string, string>()
    devices.forEach((device) => {
      if (device?.id) {
        map.set(device.id, device.hostname || device.device_key || device.id)
      }
    })
    return map
  }, [devices])

  const attentionRows = useMemo<AttentionRow[]>(() => {
    if (!hasHealthData) return []
    const rows: AttentionRow[] = []
    devices.forEach((device: any) => {
      const status = normalizeStatus(device?.health?.status)
      const isStale = Boolean(device?.health?.stale)
      const isOk = status === 'ok'
      const needsAttention = !isOk || isStale
      if (!needsAttention) return

      let severity: Severity = 'Info'
      if (['critical', 'unhealthy', 'error', 'failed'].includes(status)) severity = 'Critical'
      else if (['warning'].includes(status) || isStale) severity = 'Warning'

      rows.push({
        pill: severity === 'Critical' ? 1 : severity === 'Warning' ? 2 : 3,
        device: device.hostname || device.device_key || device.id,
        reason: device?.health?.reason || device?.health?.message || device?.status || 'Needs attention',
        severity,
        lastSeen: formatRelativeTime(device?.last_seen_at),
      })
    })

    return rows.slice(0, 6)
  }, [devices, hasHealthData])

  const runRows = useMemo<RunRow[]>(() => {
    const filteredRuns = runs.filter((run: any) => {
      const kind = String(run?.kind || run?.summary?.kind || '').toLowerCase()
      return kind !== 'heartbeat'
    })
    const sorted = [...filteredRuns].sort((a, b) => {
      const aTime = new Date(a?.started_at || 0).getTime()
      const bTime = new Date(b?.started_at || 0).getTime()
      return bTime - aTime
    })

    return sorted.slice(0, 4).map((run: any) => {
      const status = resolveRunStatus(run)
      const normalizedStatus = status === 'successful' ? 'success' : status
      return {
        id: run.id,
        host:
          run.device_hostname ||
          run.hostname ||
          (run.device_id ? deviceNameById.get(run.device_id) : '') ||
          run.device_id ||
          run.id,
        os: [run.device_os, run.device_os_version].filter(Boolean).join(' ') || '—',
        status: normalizedStatus,
        time: formatRelativeTime(run.started_at),
        duration: formatDuration(run.started_at, run.ended_at),
      }
    })
  }, [runs, deviceNameById])

  const overviewData = useMemo(() => {
    const days = Array.from({ length: 14 }, (_, idx) => {
      const date = new Date()
      date.setDate(date.getDate() - (13 - idx))
      const key = date.toISOString().slice(0, 10)
      return { key, label: date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) }
    })

    const byDay = new Map<string, { total: number; failed: number }>()
    days.forEach((day) => byDay.set(day.key, { total: 0, failed: 0 }))

    runs.forEach((run: any) => {
      const startedAt = run?.started_at
      if (!startedAt) return
      const date = new Date(startedAt)
      if (Number.isNaN(date.getTime())) return
      const key = date.toISOString().slice(0, 10)
      const entry = byDay.get(key)
      if (!entry) return
      entry.total += 1
      if (isRunFailure(run)) entry.failed += 1
    })

    const bars = days.map((day) => byDay.get(day.key)?.total || 0)
    const line = days.map((day) => byDay.get(day.key)?.failed || 0)
    const hasData = bars.some((v) => v > 0) || line.some((v) => v > 0)

    return {
      bars,
      line,
      labels: days.map((day) => day.label),
      hasData,
    }
  }, [runs])

  const mostRecentRun = useMemo(() => {
    const sorted = [...runs].sort((a, b) => {
      const aTime = new Date(a?.started_at || 0).getTime()
      const bTime = new Date(b?.started_at || 0).getTime()
      return bTime - aTime
    })
    return sorted[0]
  }, [runs])

  const complianceValue = hasHealthData && deviceHealthSummary.total
    ? `${Math.round((deviceHealthSummary.healthy / deviceHealthSummary.total) * 100)}%`
    : '—'

  const failuresValue = runs.filter((run) => isRunFailure(run)).length

  const driftValue = deviceHealthSummary.stale

  return (
    <Stack gap="lg">
      <SimpleGrid cols={{ base: 1, sm: 2, md: 4 }} spacing={{ base: 'md', sm: 'lg' }} verticalSpacing={{ base: 'md', sm: 'lg' }} styles={{ root: { alignItems: 'stretch' } }}>
        <KpiCard
          tone="devices"
          title="Devices"
          value={loading ? '—' : String(deviceHealthSummary.total)}
          subtitle={
            loading
              ? 'Loading device health...'
              : hasHealthData
                ? `${deviceHealthSummary.online} online, ${deviceHealthSummary.stale} stale`
                : 'Health data unavailable'
          }
          right={<SparkArea />}
        />

        <KpiCard
          title="Compliance"
          value={complianceValue}
          subtitle={
            hasHealthData && deviceHealthSummary.total
              ? `${deviceHealthSummary.healthy} healthy devices`
              : 'No health data available'
          }
          subtitleAccent={<Text fw={700} c="olive.6" fz={14}>+</Text>}
          right={<MiniRing labelValue={complianceValue} variant="compliance" />}
        />

        <KpiCard
          title="Failures"
          value={String(failuresValue)}
          subtitle={runs.length ? `${runs.length} runs tracked` : 'No runs yet'}
          subtitleAccent={<Text fw={700} c="orange.5" fz={14}>+</Text>}
          right={<SparkArea variant="failures" />}
        />

        <KpiCard
          title="Drift"
          value={String(driftValue)}
          subtitle={
            hasHealthData
              ? deviceHealthSummary.stale
                ? `${deviceHealthSummary.stale} stale devices`
                : 'No drift reported'
              : 'No health data available'
          }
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
                      {attentionRows.length === 0 ? (
                        <Table.Tr>
                          <Table.Td colSpan={4}>
                            <Text size="sm" c="dimmed">
                              {loading
                                ? 'Loading devices...'
                                : deviceLoadError
                                  ? deviceLoadError
                                  : hasHealthData
                                    ? 'No devices need attention.'
                                    : 'Device health details unavailable — showing general device list.'}
                            </Text>
                          </Table.Td>
                        </Table.Tr>
                      ) : (
                        attentionRows.map((row, idx) => (
                          <Table.Tr key={`${row.device}-${idx}`}>
                            <Table.Td>
                              <Group gap={10}>
                                <DevicePill n={row.pill} />
                                <Text fw={600}>{row.device}</Text>
                              </Group>
                            </Table.Td>
                            <Table.Td c="gray.8">{row.reason}</Table.Td>
                            <Table.Td><SeverityBadge severity={row.severity} /></Table.Td>
                            <Table.Td c="gray.7">{row.lastSeen}</Table.Td>
                          </Table.Tr>
                        ))
                      )}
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
                <Box style={{ width: 10, height: 10, borderRadius: 999, background: 'var(--mantine-color-olive-6)' }} />
                <Text size="sm" c="gray.8">Scans completed</Text>
              </Group>
              <Group gap={8}>
                <Box style={{ width: 10, height: 10, borderRadius: 999, background: 'var(--mantine-color-red-7)' }} />
                <Text size="sm" c="gray.8">Failed</Text>
              </Group>
            </Group>

            <OverviewChart
              bars={overviewData.bars}
              line={overviewData.line}
              labels={overviewData.labels}
              hasData={overviewData.hasData}
            />

            <Group justify="space-between" mt="sm">
              <Text size="sm" c="gray.7">Last Run: <Text span c="gray.9" fw={600}>{formatRelativeTime(mostRecentRun?.started_at)}</Text></Text>
              <Text size="sm" c="gray.7">Online: <Text span c="gray.9" fw={600}>{deviceHealthSummary.online}</Text></Text>
              <Text size="sm" c="gray.7">Stale: <Text span c="gray.9" fw={600}>{deviceHealthSummary.stale}</Text></Text>
              <Text size="sm" c="gray.7">Unhealthy: <Text span c="gray.9" fw={600}>{deviceHealthSummary.unhealthy}</Text></Text>
            </Group>
          </Card>

          <Card bg="gray.0" radius="md" shadow="sm" withBorder>
            <Group justify="space-between" mb="sm" wrap="nowrap">
              <Text fw={700} size="lg">Recent Runs</Text>
              <ViewAllButton to="/logs?tab=runs">View all ›</ViewAllButton>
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
                {runRows.length === 0 ? (
                  <Table.Tr>
                    <Table.Td colSpan={5}>
                      <Text size="sm" c="dimmed">
                        {loading ? 'Loading runs...' : 'No recent runs yet.'}
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                ) : (
                  runRows.map((run) => (
                    <Table.Tr key={run.id}>
                      <Table.Td fw={600}>{run.host}</Table.Td>
                      <Table.Td c="gray.8">{run.os}</Table.Td>
                      <Table.Td>
                        <Badge
                          radius="sm"
                          variant="filled"
                          styles={{
                            root: { height: rem(22), paddingInline: rem(10) },
                            label: { fontSize: rem(12), fontWeight: 700, letterSpacing: rem(0.2) },
                          }}
                          color={
                            run.status === 'healthy' || run.status === 'ok' || run.status === 'success'
                              ? 'olive.6'
                              : run.status === 'stale'
                                ? 'orange.5'
                                : 'gray.7'
                          }
                        >
                          {run.status}
                        </Badge>
                      </Table.Td>
                      <Table.Td c="gray.8">{run.time}</Table.Td>
                      <Table.Td c="gray.8">{run.duration}</Table.Td>
                    </Table.Tr>
                  ))
                )}
              </Table.Tbody>
            </Table>
          </Card>
        </Stack>
      </SimpleGrid>
    </Stack>
  )
}
