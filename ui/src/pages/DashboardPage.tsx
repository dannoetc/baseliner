import type { ReactNode } from 'react'
import { useCallback, useEffect, useMemo, useState, useRef } from 'react'
import {
  Badge,
  Box,
  Button,
  Card,
  Group,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  rem,
} from '@mantine/core'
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
import { Link, useNavigate } from 'react-router-dom'
import {
  api,
  DEFAULT_DEVICE_LIMIT,
  type DashboardPulseResponse,
  type IncidentCenterIncident,
  fetchDevicesWithFallback,
  type ApiError,
} from '../lib/api'
import { semanticColors } from '../theme'
import RunDetailModal from './logs/RunDetailModal'
import { buildIncidentCenterHref } from './incidentCenterQueryState'
import OperationalPulseModal, {
  buildOperationalPulseViewModel,
} from '../components/dashboard/OperationalPulseModal'
import PulseTrendChart from '../components/dashboard/PulseTrendChart'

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
  deviceId: string
  device: string
  reason: string
  severity: Severity
  lastSeen: string
}

type RunRow = {
  id: string
  deviceId?: string
  host: string
  os: string
  status: string
  time: string
  duration: string
}

type ActionQueueItem = {
  id: string
  title: string
  detail: string
  severity: Severity
  priorityScore: number
  primaryTo: string
  secondaryTo: string
  runId?: string
}

function severityColor(severity: string) {
  if (severity === 'Critical') return 'red'
  if (severity === 'Warning') return 'yellow'
  return 'blue'
}

const resolveCssColor = (name: string, fallback: string) => {
  if (typeof window === 'undefined') return fallback
  const value = getComputedStyle(document.documentElement).getPropertyValue(name)
  return value ? value.trim() : fallback
}

function SparkArea({
  variant = 'default',
  dataPoints,
}: {
  variant?: SparkVariant
  dataPoints: number[]
}) {
  const safePoints = dataPoints.length ? dataPoints : [0, 0, 0, 0, 0, 0, 0, 0]
  const max = Math.max(...safePoints, 1) + 2

  const data = {
    labels: safePoints.map((_, idx) => idx + 1),
    datasets: [
      {
        data: safePoints,
        fill: true,
        tension: 0.42,
        borderWidth: 1.2,
        pointRadius: 0,
        borderColor:
          variant === 'failures'
            ? resolveCssColor('--mantine-color-red-7', '#c92a2a')
            : resolveCssColor('--mantine-color-olive-6', '#6c8b3d'),
        backgroundColor:
          variant === 'failures'
            ? 'rgba(238, 136, 128, 0.35)'
            : 'rgba(212, 216, 183, 0.45)',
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
        background: 'var(--mantine-color-gray-0)',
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
  labelValue,
  values,
  maxSize = 104,
}: {
  labelValue: string
  values: number[]
  maxSize?: number
}) {
  const ringValues = values.length ? values : [0, 100]
  const colors =
    ringValues.length <= 2
      ? [
          resolveCssColor('--mantine-color-olive-6', 'var(--mantine-color-olive-6)'),
          resolveCssColor('--mantine-color-gray-3', 'var(--mantine-color-gray-3)'),
        ]
      : [
          resolveCssColor('--mantine-color-olive-6', 'var(--mantine-color-olive-6)'),
          resolveCssColor('--mantine-color-orange-4', 'var(--mantine-color-orange-4)'),
          resolveCssColor('--mantine-color-gray-3', 'var(--mantine-color-gray-3)'),
        ]

  const data = {
    labels: ringValues.map((_, idx) => `segment-${idx}`),
    datasets: [
      {
        data: ringValues,
        backgroundColor: colors,
        borderWidth: 0,
        cutout: '72%',
      },
    ],
  }

  const options = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { display: false }, tooltip: { enabled: false } },
  }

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
      <Text
        fw={600}
        ta="center"
        fz={18}
        c="gray.8"
        style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center' }}
      >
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
  actionTo,
  className,
}: {
  title: string
  value: string
  subtitle?: string
  right: ReactNode
  subtitleAccent?: ReactNode
  tone?: 'default' | 'devices'
  actionTo: string
  className?: string
}) {
  return (
    <Card
      radius="lg"
      className={`${classes.glassCard} ${className || ''}`}
      style={{
        minHeight: 132,
        padding: 'var(--mantine-spacing-lg)',
      }}
    >
      <div className={classes.grain} />
      <Group justify="space-between" align="center" wrap="nowrap" gap="md" style={{ height: '100%', position: 'relative', zIndex: 20 }}>
        <Stack gap="xs" style={{ minWidth: 0, flex: 1 }}>
          <Group gap="xs" align="baseline" wrap="wrap">
            <Text fw={800} lh={1} style={{ fontSize: 'clamp(2rem, 3.5vw, 2.5rem)' }}>
              {value}
            </Text>
            <Text
              c="gray.9"
              fw={700}
              style={{ fontSize: 'clamp(1.125rem, 1.8vw, 1.25rem)', overflowWrap: 'anywhere' }}
            >
              {title}
            </Text>
          </Group>

          {subtitle && (
            <Group gap={6} wrap="wrap" align="center">
              {subtitleAccent}
              <Text fz={14} c="gray.8" style={{ overflowWrap: 'anywhere' }}>
                {subtitle}
              </Text>
            </Group>
          )}

          <Button
            component={Link}
            to={actionTo}
            variant="subtle"
            size="xs"
            color="olive"
            px={0}
            style={{ marginTop: 'auto', alignSelf: 'flex-start' }}
          >
            Review detail ›
          </Button>
        </Stack>

        <Box
          style={{
            width: 'clamp(86px, 38%, 176px)',
            minWidth: 86,
            alignSelf: 'stretch',
            display: 'flex',
            justifyContent: 'flex-end',
            alignItems: 'center',
          }}
        >
          {right}
        </Box>
      </Group>
    </Card>
  )
}

function SeverityBadge({ severity }: { severity: Severity }) {
  const common = {
    variant: 'light' as const,
    radius: 'xl' as const,
    size: 'md' as const,
    styles: {
      root: {
        minHeight: rem(20),
        paddingInline: rem(8),
        borderRadius: rem(999),
      },
      label: {
        fontSize: rem(11.5),
        fontWeight: 700,
        letterSpacing: rem(0.1),
      },
    },
  }

  if (severity === 'Critical') {
    return <Badge color={semanticColors.critical.base} {...common}>Critical</Badge>
  }
  if (severity === 'Warning') {
    return <Badge color={semanticColors.warning.base} {...common}>Warning</Badge>
  }
  return <Badge color={semanticColors.neutral.mutedText} {...common}>Info</Badge>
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

const scoreTone = (score: number): 'red' | 'orange' | 'olive' => {
  if (score >= 125) return 'red'
  if (score >= 80) return 'orange'
  return 'olive'
}

function PriorityScorePill({ score, compact = false }: { score: number; compact?: boolean }) {
  return (
    <Badge
      variant="light"
      color={scoreTone(score)}
      className={`${classes.priorityScorePill} ${compact ? classes.priorityScorePillCompact : ''}`}
    >
      Score {score}
    </Badge>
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
          background: 'var(--mantine-color-gray-0)',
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
        backgroundColor: resolveCssColor('--mantine-color-olive-5', '#8C9177'),
        borderSkipped: false,
      },
      {
        type: 'line' as const,
        data: line,
        borderColor: 'var(--mantine-color-red-7)',
        borderWidth: 1.15,
        fill: false,
        tension: 0.36,
        pointRadius: (ctx: any) =>
          highlightIdx.includes(ctx.dataIndex) || ctx.dataIndex === line.length - 1 ? 3.2 : 0,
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
        background: 'var(--mantine-color-gray-0)',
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
          height: rem(24),
          paddingInline: rem(10),
          minWidth: 0,
          backgroundColor: 'var(--mantine-color-olive-0)',
          border: '1px solid var(--mantine-color-olive-2)',
        },
        label: {
          color: 'var(--mantine-color-gray-9)',
          fontWeight: 600,
          lineHeight: 1,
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

const minutesSince = (value?: string | null) => {
  if (!value) return null
  const time = new Date(value).getTime()
  if (Number.isNaN(time)) return null
  return Math.max(0, Math.round((Date.now() - time) / 60000))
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

const severityWeight = (severity: Severity) => {
  if (severity === 'Critical') return 3
  if (severity === 'Warning') return 2
  return 1
}

const statusBadgeColor = (status: string) => {
  if (['healthy', 'ok', 'success', 'succeeded'].includes(status)) return 'olive.6'
  if (['warning', 'stale', 'partial'].includes(status)) return 'orange.5'
  if (['failed', 'error', 'critical'].includes(status)) return 'red.6'
  return 'gray.7'
}

const statusFilterFromWorkflowStatus = (status: string) => {
  const normalized = String(status || '').trim().toLowerCase()
  if (normalized === 'snoozed' || normalized === 'silenced') return 'silenced' as const
  if (normalized === 'acknowledged') return 'acknowledged' as const
  if (normalized === 'resolved') return 'resolved' as const
  if (normalized === 'open') return 'open' as const
  return 'all' as const
}

const severityFilterFromIncidentSeverity = (severity: string) => {
  const normalized = String(severity || '').trim().toLowerCase()
  if (normalized === 'critical') return 'critical' as const
  if (normalized === 'warning') return 'warning' as const
  if (normalized === 'info') return 'info' as const
  return 'all' as const
}

const ACTION_QUEUE_WEIGHTS = {
  deviceSeverity: 40,
  runSeverity: 45,
  staleHourStep: 1,
  staleScoreCap: 20,
  repeatDeviceFailMultiplier: 6,
  repeatRunFailMultiplier: 8,
  runRecencyBase: 30,
  runRecencyStepMinutes: 20,
}

export default function DashboardPage() {
  const navigate = useNavigate()
  const rootRef = useRef<HTMLDivElement>(null)
  const [devices, setDevices] = useState<any[]>([])

  const handleMouseMove = (e: React.MouseEvent) => {
    if (!rootRef.current) return
    const rect = rootRef.current.getBoundingClientRect()
    const x = ((e.clientX - rect.left) / rect.width) * 100
    const y = ((e.clientY - rect.top) / rect.height) * 100
    rootRef.current.style.setProperty('--mouse-x', `${x}%`)
    rootRef.current.style.setProperty('--mouse-y', `${y}%`)
  }
  const [runs, setRuns] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [deviceLoadError, setDeviceLoadError] = useState('')
  const [runLoadError, setRunLoadError] = useState('')
  const [triageLoadError, setTriageLoadError] = useState('')
  const [pulseLoadError, setPulseLoadError] = useState('')
  const [pulseWindow, setPulseWindow] = useState<'24h' | '7d'>('24h')
  const [triageItems, setTriageItems] = useState<IncidentCenterIncident[]>([])
  const [triageSummary, setTriageSummary] = useState<Record<string, number>>({})
  const [pulseData, setPulseData] = useState<DashboardPulseResponse | null>(null)
  const [pulseModalOpened, setPulseModalOpened] = useState(false)
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null)

  const loadData = useCallback(async (isBackground = false) => {
    if (isBackground) {
      setRefreshing(true)
    } else {
      setLoading(true)
    }

    setDeviceLoadError('')
    setRunLoadError('')
    setTriageLoadError('')
    setPulseLoadError('')

    const [devicesResult, runsResult, triageResult, pulseResult] = await Promise.allSettled([
      fetchDevicesWithFallback({ limit: DEFAULT_DEVICE_LIMIT }),
      api.listRuns({ limit: 50 }),
      api.listIncidentCenterIncidents({ window: pulseWindow, status: 'active', limit: 100 }),
      api.getDashboardPulse({ window: pulseWindow }),
    ])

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
      setRunLoadError('Unable to load runs. Please try again.')
      setRuns([])
    }

    if (triageResult.status === 'fulfilled') {
      setTriageItems(triageResult.value?.items || [])
      setTriageSummary(triageResult.value?.summary || {})
    } else {
      console.error('Failed to load dashboard incident triage', triageResult.reason)
      setTriageLoadError('Unable to load triage items.')
      setTriageItems([])
      setTriageSummary({})
    }

    if (pulseResult.status === 'fulfilled') {
      setPulseData(pulseResult.value)
      setPulseLoadError('')
    } else {
      console.error('Failed to load dashboard pulse', pulseResult.reason)
      setPulseData(null)
      setPulseLoadError('Unable to load pulse telemetry.')
    }

    setLoading(false)
    setRefreshing(false)
  }, [pulseWindow])

  useEffect(() => {
    let active = true

    const initialLoad = async () => {
      await loadData(false)
      if (!active) return
    }

    initialLoad()

    const intervalId = window.setInterval(() => {
      if (document.visibilityState !== 'visible') return
      loadData(true)
    }, 30_000)

    return () => {
      active = false
      window.clearInterval(intervalId)
    }
  }, [loadData])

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

  const hasHealthData = useMemo(() => devices.some((device) => device?.health), [devices])

  const deviceNameById = useMemo(() => {
    const map = new Map<string, string>()
    devices.forEach((device) => {
      if (device?.id) {
        map.set(device.id, device.hostname || device.device_key || device.id)
      }
    })
    return map
  }, [devices])

  const deviceNameByIdObject = useMemo(() => Object.fromEntries(deviceNameById.entries()), [deviceNameById])

  const attentionRowsAll = useMemo<AttentionRow[]>(() => {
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
        deviceId: device.id,
        device: device.hostname || device.device_key || device.id,
        reason: device?.health?.reason || device?.health?.message || device?.status || 'Needs attention',
        severity,
        lastSeen: formatRelativeTime(device?.last_seen_at),
      })
    })

    return rows.sort((a, b) => severityWeight(b.severity) - severityWeight(a.severity))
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
        deviceId: run.device_id,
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

  const last8DayKeys = useMemo(() => {
    return Array.from({ length: 8 }, (_, idx) => {
      const date = new Date()
      date.setDate(date.getDate() - (7 - idx))
      return date.toISOString().slice(0, 10)
    })
  }, [])

  const sparkMetrics = useMemo(() => {
    const counts = new Map<string, { total: number; failed: number }>()
    last8DayKeys.forEach((key) => counts.set(key, { total: 0, failed: 0 }))

    runs.forEach((run) => {
      const startedAt = run?.started_at
      if (!startedAt) return
      const key = new Date(startedAt).toISOString().slice(0, 10)
      const entry = counts.get(key)
      if (!entry) return
      entry.total += 1
      if (isRunFailure(run)) entry.failed += 1
    })

    return {
      total: last8DayKeys.map((key) => counts.get(key)?.total || 0),
      failed: last8DayKeys.map((key) => counts.get(key)?.failed || 0),
    }
  }, [last8DayKeys, runs])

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

  const compliancePercent =
    hasHealthData && deviceHealthSummary.total
      ? Math.round((deviceHealthSummary.healthy / deviceHealthSummary.total) * 100)
      : null

  const driftPercent =
    hasHealthData && deviceHealthSummary.total
      ? Math.round((deviceHealthSummary.stale / deviceHealthSummary.total) * 100)
      : null

  const complianceValue = compliancePercent === null ? '—' : `${compliancePercent}%`
  const failuresValue = runs.filter((run) => isRunFailure(run)).length
  const driftValue = deviceHealthSummary.stale

  const actionQueue = useMemo<ActionQueueItem[]>(() => {
    const failureCountByDevice = new Map<string, number>()
    const now = Date.now()
    const oneDayMs = 24 * 60 * 60 * 1000

    runs.forEach((run) => {
      if (!isRunFailure(run)) return
      const deviceId = String(run?.device_id || '')
      if (!deviceId) return
      const startedAt = run?.started_at ? new Date(run.started_at).getTime() : NaN
      if (Number.isNaN(startedAt) || now - startedAt > oneDayMs) return
      failureCountByDevice.set(deviceId, (failureCountByDevice.get(deviceId) || 0) + 1)
    })

    const lastSeenByDevice = new Map<string, string | null>()
    devices.forEach((device) => {
      const id = String(device?.id || '')
      if (!id) return
      lastSeenByDevice.set(id, device?.last_seen_at || null)
    })

    const items: ActionQueueItem[] = []

    attentionRowsAll.slice(0, 4).forEach((row) => {
      const staleMinutes = minutesSince(lastSeenByDevice.get(row.deviceId))
      const staleScore =
        staleMinutes === null
          ? 0
          : Math.min(
              ACTION_QUEUE_WEIGHTS.staleScoreCap,
              Math.floor(staleMinutes / 60) * ACTION_QUEUE_WEIGHTS.staleHourStep,
            )
      const repeatedFailures = failureCountByDevice.get(row.deviceId) || 0
      const repeatFailureScore =
        repeatedFailures > 1 ? repeatedFailures * ACTION_QUEUE_WEIGHTS.repeatDeviceFailMultiplier : 0
      const priorityScore =
        severityWeight(row.severity) * ACTION_QUEUE_WEIGHTS.deviceSeverity + staleScore + repeatFailureScore

      items.push({
        id: `device-${row.deviceId}`,
        title: row.device,
        detail:
          repeatedFailures > 1
            ? `${row.reason} • ${repeatedFailures} failed runs in 24h`
            : row.reason,
        severity: row.severity,
        priorityScore,
        primaryTo: `/devices/${row.deviceId}`,
        secondaryTo: `/logs?tab=runs&run_device_id=${encodeURIComponent(row.deviceId)}&run_time_range=24h`,
      })
    })

    runs
      .filter((run) => isRunFailure(run))
      .slice(0, 3)
      .forEach((run) => {
        const deviceId = String(run?.device_id || '')
        const host = deviceId ? deviceNameById.get(deviceId) || deviceId : run.id
        const startedMinutesAgo = minutesSince(run?.started_at) || 60
        const recencyScore = Math.max(
          0,
          ACTION_QUEUE_WEIGHTS.runRecencyBase -
            Math.floor(startedMinutesAgo / ACTION_QUEUE_WEIGHTS.runRecencyStepMinutes),
        )
        const repeatedFailures = deviceId ? failureCountByDevice.get(deviceId) || 0 : 0
        const repeatFailureScore =
          repeatedFailures > 1 ? repeatedFailures * ACTION_QUEUE_WEIGHTS.repeatRunFailMultiplier : 0
        const priorityScore =
          severityWeight('Critical') * ACTION_QUEUE_WEIGHTS.runSeverity + recencyScore + repeatFailureScore
        items.push({
          id: `run-${run.id}`,
          title: `Failed run on ${host}`,
          detail:
            repeatedFailures > 1
              ? `Status: ${resolveRunStatus(run)} • ${formatRelativeTime(run?.started_at)} • ${repeatedFailures} fails in 24h`
              : `Status: ${resolveRunStatus(run)} • ${formatRelativeTime(run?.started_at)}`,
          severity: 'Critical',
          priorityScore,
          primaryTo: `/logs?tab=runs&runId=${encodeURIComponent(run.id)}`,
          secondaryTo: deviceId
            ? `/devices/${encodeURIComponent(deviceId)}`
            : '/logs?tab=runs&run_status=failed&run_time_range=24h',
          runId: run.id,
        })
      })

    return items
      .sort((a, b) => b.priorityScore - a.priorityScore)
      .slice(0, 6)
  }, [attentionRowsAll, deviceNameById, devices, runs])

  const pulseViewModel = useMemo(() => buildOperationalPulseViewModel(pulseData), [pulseData])

  return (
    <div className={classes.dashboardRoot} ref={rootRef} onMouseMove={handleMouseMove}>
      <div className={classes.bentoGrid}>
        <KpiCard
          className={classes.span2x2}
          title="Compliance"
          value={complianceValue}
          subtitle={
            hasHealthData && deviceHealthSummary.total
              ? `${deviceHealthSummary.healthy} healthy devices`
              : 'No health data available'
          }
          subtitleAccent={<Text fw={700} c="olive.6" fz={14}>+</Text>}
          actionTo="/compliance"
          right={<MiniRing labelValue={complianceValue} values={[compliancePercent || 0, 100 - (compliancePercent || 0)]} maxSize={160} />}
        />

        <KpiCard
          className={classes.span2x1}
          title="Failures"
          value={String(failuresValue)}
          subtitle={runs.length ? `${runs.length} runs tracked` : 'No runs yet'}
          subtitleAccent={<Text fw={700} c="orange.5" fz={14}>+</Text>}
          actionTo="/logs?tab=runs&run_status=failed&run_time_range=24h"
          right={<SparkArea variant="failures" dataPoints={sparkMetrics.failed} />}
        />

        <KpiCard
          className={classes.span1x1}
          tone="devices"
          title="Devices"
          value={loading ? '—' : String(deviceHealthSummary.total)}
          subtitle={
            loading
              ? 'Loading...'
              : hasHealthData
                ? `${deviceHealthSummary.online} online`
                : 'Offline'
          }
          actionTo="/devices"
          right={<SparkArea dataPoints={sparkMetrics.total} />}
        />

        <KpiCard
          className={classes.span1x1}
          title="Drift"
          value={String(driftValue)}
          subtitle={
            hasHealthData
              ? deviceHealthSummary.stale
                ? `${deviceHealthSummary.stale} stale`
                : 'No drift'
              : 'No data'
          }
          subtitleAccent={<Text fw={700} c="orange.5" fz={14}>+</Text>}
          actionTo="/devices?quick=needs-attention"
          right={<MiniRing labelValue={driftPercent === null ? '—' : `${driftPercent}%`} values={[driftPercent || 0, 100 - (driftPercent || 0)]} maxSize={82} />}
        />
      </div>

      <SimpleGrid
        cols={{ base: 1, lg: 2 }}
        spacing={{ base: 'lg', lg: 'xl' }}
        verticalSpacing="lg"
        styles={{ root: { alignItems: 'flex-start' } }}
      >
        <Card bg="gray.0" radius="md" shadow="sm" withBorder>
          <Group justify="space-between" mb="sm" wrap="nowrap">
            <Text className={classes.needsAttentionTitle}>Triage Cockpit</Text>
            <Group gap="xs">
              <Badge color="red">{triageSummary.critical || 0} critical</Badge>
              <Button
                component={Link}
                to={buildIncidentCenterHref({
                  source: 'dashboard',
                  window: pulseWindow,
                  status: 'active',
                  tab: 'triage',
                })}
                size="xs"
                className={classes.dashboardActionButton}
                styles={{
                  root: { paddingInline: rem(10), height: rem(24) },
                  label: { lineHeight: 1 },
                }}
              >
                Open incident center
              </Button>
            </Group>
          </Group>
          <Text size="sm" c="gray.7" mb="xs">
            Live incident snapshot from Incident Center. Use the command deck for workflow actions.
          </Text>
          <Stack gap="xs">
            {triageLoadError ? <Text size="sm" c="red.6">{triageLoadError}</Text> : null}
            {triageItems.length === 0 ? (
              <Text size="sm" c="dimmed">No active incidents in the selected window.</Text>
            ) : (
              triageItems.slice(0, 3).map((item) => (
                <Card key={item.incident_id} withBorder radius="md" p="sm">
                  <Stack gap={6}>
                    <Group justify="space-between" align="flex-start" wrap="nowrap">
                      <Group gap="xs" align="flex-start" wrap="nowrap" style={{ minWidth: 0 }}>
                        <SeverityBadge severity={item.severity} />
                        <Button
                          component={Link}
                          to={buildIncidentCenterHref({
                            source: 'dashboard',
                            window: pulseWindow,
                            status: statusFilterFromWorkflowStatus(item.workflow.status),
                            severity: severityFilterFromIncidentSeverity(item.severity),
                            incidentId: item.incident_id,
                            tab: 'triage',
                          })}
                          variant="subtle"
                          size="compact-xs"
                          px={0}
                          styles={{
                            root: { height: 'auto' },
                            label: {
                              fontWeight: 700,
                              whiteSpace: 'normal',
                              textAlign: 'left',
                              overflowWrap: 'anywhere',
                            },
                          }}
                        >
                          {item.title}
                        </Button>
                      </Group>
                      <PriorityScorePill score={item.priority_score} />
                    </Group>
                    <Text size="sm" c="gray.7">{item.detail}</Text>
                    <Group justify="space-between" align="center" wrap="nowrap">
                      <Text size="xs" c="gray.6">
                        Status: {item.workflow.status}
                        {item.workflow.assignee ? ` • ${item.workflow.assignee}` : ''}
                      </Text>
                      <Button
                        component={Link}
                        to={buildIncidentCenterHref({
                          source: 'dashboard',
                          window: pulseWindow,
                          status: statusFilterFromWorkflowStatus(item.workflow.status),
                          severity: severityFilterFromIncidentSeverity(item.severity),
                          incidentId: item.incident_id,
                          tab: 'triage',
                        })}
                        size="compact-xs"
                        color="olive"
                        variant="subtle"
                        className={classes.triageSecondaryAction}
                      >
                        Review
                      </Button>
                    </Group>
                  </Stack>
                </Card>
              ))
            )}
          </Stack>
        </Card>

        <Stack style={{ flex: 1 }} gap="lg">
          <Card bg="gray.0" radius="md" shadow="sm" withBorder>
            <Group justify="space-between" mb="sm" wrap="nowrap">
              <Text fw={700} size="lg">Operational Pulse</Text>
              <Group gap="xs">
                <ViewAllButton to="/reports">View all ›</ViewAllButton>
                <Button
                  size="xs"
                  onClick={() => setPulseModalOpened(true)}
                  className={classes.dashboardActionButton}
                  styles={{
                    root: { paddingInline: rem(10), height: rem(24) },
                    label: { lineHeight: 1 },
                  }}
                >
                  Open pulse console
                </Button>
              </Group>
            </Group>

            <Group justify="space-between" mb="sm">
              <Text size="sm" c="gray.7">
                Summary signal only. Use the pulse console for drilldown, hotspots, and action guidance.
              </Text>
              <Select
                size="xs"
                w={120}
                value={pulseWindow}
                onChange={(value) => setPulseWindow((value as '24h' | '7d') || '24h')}
                data={[
                  { value: '24h', label: '24h' },
                  { value: '7d', label: '7d' },
                ]}
              />
            </Group>

            {pulseLoadError ? <Text size="sm" c="red.6" mb="xs">{pulseLoadError}</Text> : null}

            {pulseData ? (
              <Stack gap="xs">
                <Group justify="space-between" align="center" className={classes.pulseStrip}>
                  <Group gap="md" align="flex-start" wrap="nowrap" className={classes.pulseHeaderBand}>
                    <MiniRing
                      labelValue={`${pulseViewModel.healthGauge}%`}
                      values={[pulseViewModel.healthGauge, 100 - pulseViewModel.healthGauge]}
                      maxSize={118}
                    />
                    <Stack gap={4} style={{ minWidth: 0 }}>
                      <Text size="xs" c="gray.6">Overall posture</Text>
                      <Group gap="xs" wrap="wrap">
                        <Text fw={800} size="xl">{pulseViewModel.healthLabel}</Text>
                        <Badge
                          color={
                            pulseViewModel.healthState === 'critical'
                              ? 'red'
                              : pulseViewModel.healthState === 'elevated'
                                ? 'orange'
                                : 'olive'
                          }
                        >
                          {pulseViewModel.healthGauge}% confidence
                        </Badge>
                      </Group>
                      <Text size="sm" c="gray.7">{pulseViewModel.healthDetail}</Text>
                    </Stack>
                  </Group>
                </Group>

                <Box className={classes.pulseBoard}>
                  <PulseTrendChart
                    points={pulseData.points}
                    window={pulseData.window}
                    height={210}
                    label="Pulse pattern"
                  />
                  <Stack gap={0} className={classes.pulseMetricRail}>
                    {pulseViewModel.snapshot.map((item) => (
                      <Group key={item.label} justify="space-between" align="flex-start" className={classes.pulseMetricRow}>
                        <Stack gap={2} style={{ minWidth: 0 }}>
                          <Text size="xs" className={classes.pulseMetricLabel}>{item.label}</Text>
                          <Text size="xs" c="gray.6" style={{ overflowWrap: 'anywhere' }}>
                            {item.caption}
                          </Text>
                        </Stack>
                        <Badge
                          color={
                            item.tone === 'critical'
                              ? 'red'
                              : item.tone === 'elevated'
                                ? 'orange'
                                : 'olive'
                          }
                          className={classes.pulseMetricValue}
                        >
                          {item.value}
                        </Badge>
                      </Group>
                    ))}
                    {pulseViewModel.drivers.slice(0, 2).map((driver) => (
                      <Group key={driver.key} justify="space-between" align="center" className={classes.pulseDriverRow}>
                        <Text size="sm" fw={600}>{driver.label}</Text>
                        <Badge color={driver.delta > 0 ? 'red' : driver.delta < 0 ? 'olive' : 'gray'}>
                          {driver.delta > 0 ? '+' : ''}
                          {driver.delta.toFixed(1)}
                          {driver.unit}
                        </Badge>
                      </Group>
                    ))}
                  </Stack>
                </Box>
                {pulseData.response_items?.length ? (
                  <Stack gap="xs">
                    <Group justify="space-between" align="center">
                      <Text fw={700} size="sm">Shared response queue</Text>
                      <ViewAllButton to="/incident-center">View all ›</ViewAllButton>
                    </Group>
                    {pulseData.response_items.slice(0, 4).map((item) => (
                      <Box
                        key={item.response_id}
                        component={Link}
                        to={item.route}
                        style={{
                          padding: rem(10),
                          borderRadius: rem(10),
                          border: '1px solid var(--mantine-color-gray-4)',
                          textDecoration: 'none',
                          color: 'inherit',
                          background: 'var(--mantine-color-gray-0)',
                        }}
                      >
                        <Group justify="space-between" align="flex-start" wrap="nowrap">
                          <Stack gap={2} style={{ minWidth: 0 }}>
                            <Group gap={6} wrap="wrap">
                              <Badge color={severityColor(item.severity)} variant="light">
                                {item.severity}
                              </Badge>
                              <Badge variant="light" color="gray">
                                {item.status.replace(/_/g, ' ')}
                              </Badge>
                            </Group>
                            <Text fw={700} size="sm">{item.title}</Text>
                            <Text size="xs" c="gray.6">
                              {item.assignee ? `Owner ${item.assignee} • ` : ''}
                              {item.hostname || item.device_id || 'Unmapped asset'}
                            </Text>
                          </Stack>
                          <Text size="xs" c="gray.6">
                            {item.updated_at ? new Date(item.updated_at).toLocaleString() : ''}
                          </Text>
                        </Group>
                      </Box>
                    ))}
                  </Stack>
                ) : null}
              </Stack>
            ) : (
              <Text size="sm" c="dimmed">Pulse data unavailable.</Text>
            )}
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
                  <Table.Th />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {runRows.length === 0 ? (
                  <Table.Tr>
                    <Table.Td colSpan={6}>
                      <Text size="sm" c="dimmed">
                        {loading ? 'Loading runs...' : runLoadError || 'No recent runs yet.'}
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                ) : (
                  runRows.map((run) => (
                    <Table.Tr key={run.id}>
                      <Table.Td>
                        <Button component={Link} to={`/logs?tab=runs&runId=${encodeURIComponent(run.id)}`} variant="subtle" px={0} fw={600}>
                          {run.host}
                        </Button>
                      </Table.Td>
                      <Table.Td c="gray.8">{run.os}</Table.Td>
                      <Table.Td>
                        <Badge
                          styles={{
                            root: { minHeight: rem(20), paddingInline: rem(8), borderRadius: rem(999) },
                            label: { fontSize: rem(11.5), fontWeight: 700, letterSpacing: rem(0.1) },
                          }}
                          color={statusBadgeColor(run.status)}
                        >
                          {run.status}
                        </Badge>
                      </Table.Td>
                      <Table.Td c="gray.8">{run.time}</Table.Td>
                      <Table.Td c="gray.8">{run.duration}</Table.Td>
                      <Table.Td>
                        <Button size="compact-xs" variant="light" onClick={() => setSelectedRunId(run.id)}>
                          Quick view
                        </Button>
                      </Table.Td>
                    </Table.Tr>
                  ))
                )}
              </Table.Tbody>
            </Table>
          </Card>
        </Stack>
      </SimpleGrid>

      <OperationalPulseModal
        opened={pulseModalOpened}
        onClose={() => setPulseModalOpened(false)}
        pulseWindow={pulseWindow}
        onWindowChange={(window) => setPulseWindow(window)}
        pulseData={pulseData}
        loading={loading && !pulseData}
        refreshing={refreshing}
        error={pulseLoadError}
        onRefresh={() => loadData(false)}
        onOpenTriage={() => {
          setPulseModalOpened(false)
          navigate(
            buildIncidentCenterHref({
              source: 'dashboard-pulse',
              window: pulseWindow,
              status: 'active',
              tab: 'triage',
            }),
          )
        }}
      />

      <RunDetailModal
        runId={selectedRunId}
        opened={!!selectedRunId}
        onClose={() => setSelectedRunId(null)}
        deviceNameById={deviceNameByIdObject}
      />
    </div>
  )
}
