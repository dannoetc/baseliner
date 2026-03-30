import type { ReactNode } from 'react'
import { useCallback, useEffect, useMemo, useState, useRef } from 'react'
import {
  Badge,
  Box,
  Button,
  Card,
  Group,
  Select,
  SimpleGrid,
  Stack,
  Text,
  rem,
  Tooltip as MantineTooltip,
} from '@mantine/core'
import classes from './DashboardPage.module.css'
import { Line, Doughnut } from 'react-chartjs-2'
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
} from 'chart.js'
import { IconArrowUpRight, IconDeviceDesktop, IconActivity, IconShieldCheck } from '@tabler/icons-react'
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

type RunRow = {
  id: string
  deviceId?: string
  host: string
  os: string
  status: string
  time: string
  duration: string
  durationSeconds: number
}

const resolveCssColor = (name: string, fallback: string) => {
  if (typeof window === 'undefined') return fallback
  const value = getComputedStyle(document.documentElement).getPropertyValue(name)
  return value ? value.trim() : fallback
}

/**
 * Custom Arc Meter for high-signal compliance/drift visibility.
 * Uses a 240-degree arc instead of a full circle for an "instrument" feel.
 */
function ArcMeter({
  value,
  label,
  subLabel,
  color = 'olive',
}: {
  value: number
  label: string
  subLabel: string
  color?: 'olive' | 'orange' | 'red'
}) {
  const arcColor = resolveCssColor(`--mantine-color-${color}-6`, '#6c8b3d')
  const trackColor = resolveCssColor('--mantine-color-gray-2', '#e9ecef')

  const data = {
    datasets: [
      {
        data: [value, 100 - value],
        backgroundColor: [arcColor, trackColor],
        borderWidth: 0,
        circumference: 240,
        rotation: 240,
        cutout: '85%',
        borderRadius: 6,
      },
    ],
  }

  const options = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { display: false },
      tooltip: { enabled: false },
    },
  }

  return (
    <Box style={{ width: 140, height: 140, position: 'relative' }}>
      <Doughnut data={data} options={options} />
      <Stack
        gap={0}
        align="center"
        style={{
          position: 'absolute',
          inset: 0,
          paddingTop: 46,
        }}
      >
        <Text fw={800} fz={28} lh={1} c="gray.9">
          {label}
        </Text>
        <Text fz={10} fw={800} c="gray.6" tt="uppercase" style={{ letterSpacing: '1px' }}>
          {subLabel}
        </Text>
      </Stack>
    </Box>
  )
}

/**
 * Stepped Pulse Chart for the Posture Horizon background.
 * Provides a digital, high-accuracy feel for fleet activity.
 */
function SteppedPulse({
  dataPoints,
  height = 80,
}: {
  dataPoints: number[]
  height?: number
}) {
  const safePoints = dataPoints.length ? dataPoints : [0, 0, 0, 0, 0, 0, 0, 0]
  const olive6 = resolveCssColor('--mantine-color-olive-6', '#6c8b3d')
  
  const data = {
    labels: safePoints.map((_, idx) => idx),
    datasets: [
      {
        data: safePoints,
        borderColor: olive6,
        borderWidth: 1.5,
        fill: true,
        stepped: true as const,
        pointRadius: 0,
        backgroundColor: (context: any) => {
          const chart = context.chart;
          const {ctx, chartArea} = chart;
          if (!chartArea) return 'transparent';
          const gradient = ctx.createLinearGradient(0, chartArea.top, 0, chartArea.bottom);
          gradient.addColorStop(0, 'rgba(108, 139, 61, 0.12)');
          gradient.addColorStop(1, 'rgba(108, 139, 61, 0)');
          return gradient;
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
      y: { display: false, min: 0 },
    },
  }

  return (
    <Box style={{ width: '100%', height, position: 'relative' }}>
      <Line data={data} options={options} />
    </Box>
  )
}

/**
 * The Equalizer Ribbon: A high-density timeline of recent device runs.
 * Height = Duration, Color = Status.
 */
function EqualizerRibbon({ runs, onRunClick }: { runs: RunRow[]; onRunClick: (id: string) => void }) {
  const maxDuration = Math.max(...runs.map(r => r.durationSeconds), 10)
  
  return (
    <Box p="md" className={classes.glassCard} style={{ borderRadius: 12 }}>
      <Group justify="space-between" mb="xs">
        <Text fz={10} fw={800} c="gray.6" tt="uppercase" style={{ letterSpacing: '1.2px' }}>
          Activity Equalizer
        </Text>
        <Text fz={9} c="dimmed" fw={600}>
          Height: Duration • Color: Status
        </Text>
      </Group>
      <Box style={{ height: 64, display: 'flex', alignItems: 'flex-end', gap: 3 }}>
        {runs.map((run) => {
          const heightPercent = Math.max(12, (run.durationSeconds / maxDuration) * 100)
          const color = run.status === 'success' ? 'var(--mantine-color-olive-5)' : 
                       run.status === 'failed' ? 'var(--mantine-color-red-6)' : 
                       'var(--mantine-color-gray-4)'
          
          return (
            <MantineTooltip
              key={run.id}
              label={`${run.host} • ${run.status} • ${run.duration}`}
              withArrow
              position="top"
              transitionProps={{ transition: 'pop', duration: 150 }}
            >
              <Box
                onClick={() => onRunClick(run.id)}
                style={{
                  flex: 1,
                  height: `${heightPercent}%`,
                  backgroundColor: color,
                  borderRadius: '1px 1px 0 0',
                  cursor: 'pointer',
                  transition: 'height 0.3s cubic-bezier(0.4, 0, 0.2, 1), opacity 0.2s ease',
                  opacity: 0.75,
                }}
                onMouseEnter={(e) => (e.currentTarget.style.opacity = '1')}
                onMouseLeave={(e) => (e.currentTarget.style.opacity = '0.75')}
              />
            </MantineTooltip>
          )
        })}
        {runs.length === 0 && (
          <Text size="xs" c="dimmed" w="100%" ta="center" pb="sm">
            No active run telemetry
          </Text>
        )}
      </Box>
    </Box>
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
        fontSize: rem(11),
        fontWeight: 700,
        letterSpacing: rem(0.1),
      },
    },
  }

  if (severity === 'Critical') return <Badge color={semanticColors.critical.base} {...common}>Critical</Badge>
  if (severity === 'Warning') return <Badge color={semanticColors.warning.base} {...common}>Warning</Badge>
  return <Badge color={semanticColors.neutral.mutedText} {...common}>Info</Badge>
}

function PriorityScorePill({ score, compact = false }: { score: number; compact?: boolean }) {
  const color = score >= 125 ? 'red' : score >= 80 ? 'orange' : 'olive'
  return (
    <Badge
      variant="light"
      color={color}
      className={`${classes.priorityScorePill} ${compact ? classes.priorityScorePillCompact : ''}`}
    >
      Score {score}
    </Badge>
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
  if (diffMinutes < 60) return `${diffMinutes}m ago`
  const diffHours = Math.round(diffMinutes / 60)
  if (diffHours < 24) return `${diffHours}h ago`
  return `${Math.round(diffHours / 24)}d ago`
}

const formatDuration = (start?: string | null, end?: string | null) => {
  if (!start || !end) return '—'
  const startDate = new Date(start)
  const endDate = new Date(end)
  if (Number.isNaN(startDate.getTime()) || Number.isNaN(endDate.getTime())) return '—'
  const seconds = Math.max(0, Math.round((endDate.getTime() - startDate.getTime()) / 1000))
  if (seconds < 60) return `${seconds}s`
  return `${Math.floor(seconds / 60)}m ${seconds % 60}s`
}

const durationInSeconds = (start?: string | null, end?: string | null) => {
  if (!start || !end) return 0
  const startDate = new Date(start)
  const endDate = new Date(end)
  if (Number.isNaN(startDate.getTime()) || Number.isNaN(endDate.getTime())) return 0
  return Math.max(0, Math.round((endDate.getTime() - startDate.getTime()) / 1000))
}

const resolveRunStatus = (run: any) => normalizeStatus(run?.status || run?.summary?.status || 'unknown')

export default function DashboardPage() {
  const navigate = useNavigate()
  const rootRef = useRef<HTMLDivElement>(null)
  const [devices, setDevices] = useState<any[]>([])
  const [runs, setRuns] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [pulseWindow, setPulseWindow] = useState<'24h' | '7d'>('24h')
  const [triageItems, setTriageItems] = useState<IncidentCenterIncident[]>([])
  const [triageSummary, setTriageSummary] = useState<Record<string, number>>({})
  const [pulseData, setPulseData] = useState<DashboardPulseResponse | null>(null)
  const [pulseModalOpened, setPulseModalOpened] = useState(false)
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null)

  const handleMouseMove = (e: React.MouseEvent) => {
    if (!rootRef.current) return
    const rect = rootRef.current.getBoundingClientRect()
    const x = ((e.clientX - rect.left) / rect.width) * 100
    const y = ((e.clientY - rect.top) / rect.height) * 100
    rootRef.current.style.setProperty('--mouse-x', `${x}%`)
    rootRef.current.style.setProperty('--mouse-y', `${y}%`)
  }

  const loadData = useCallback(async (isBackground = false) => {
    if (isBackground) setRefreshing(true)
    else setLoading(true)

    const [devicesResult, runsResult, triageResult, pulseResult] = await Promise.allSettled([
      fetchDevicesWithFallback({ limit: DEFAULT_DEVICE_LIMIT }),
      api.listRuns({ limit: 60 }),
      api.listIncidentCenterIncidents({ window: pulseWindow, status: 'active', limit: 100 }),
      api.getDashboardPulse({ window: pulseWindow }),
    ])

    if (devicesResult.status === 'fulfilled') setDevices(devicesResult.value?.items || [])
    if (runsResult.status === 'fulfilled') setRuns(runsResult.value?.items || [])
    if (triageResult.status === 'fulfilled') {
      setTriageItems(triageResult.value?.items || [])
      setTriageSummary(triageResult.value?.summary || {})
    }
    if (pulseResult.status === 'fulfilled') setPulseData(pulseResult.value)

    setLoading(false)
    setRefreshing(false)
  }, [pulseWindow])

  useEffect(() => {
    loadData(false)
    const intervalId = window.setInterval(() => {
      if (document.visibilityState === 'visible') loadData(true)
    }, 30_000)
    return () => window.clearInterval(intervalId)
  }, [loadData])

  const deviceHealthSummary = useMemo(() => {
    const total = devices.length
    let healthy = 0
    let stale = 0
    devices.forEach((d) => {
      if (normalizeStatus(d?.health?.status) === 'ok') healthy++
      if (d?.health?.stale) stale++
    })
    return { total, healthy, stale }
  }, [devices])

  const compliancePercent = deviceHealthSummary.total ? Math.round((deviceHealthSummary.healthy / deviceHealthSummary.total) * 100) : 0
  const driftPercent = deviceHealthSummary.total ? Math.round((deviceHealthSummary.stale / deviceHealthSummary.total) * 100) : 0

  const runRows = useMemo<RunRow[]>(() => {
    return runs
      .filter((r) => String(r?.kind || '').toLowerCase() !== 'heartbeat')
      .slice(0, 48)
      .map((r) => ({
        id: r.id,
        host: r.device_hostname || r.hostname || r.id,
        os: [r.device_os, r.device_os_version].filter(Boolean).join(' ') || '—',
        status: resolveRunStatus(r) === 'successful' ? 'success' : resolveRunStatus(r),
        time: formatRelativeTime(r.started_at),
        duration: formatDuration(r.started_at, r.ended_at),
        durationSeconds: durationInSeconds(r.started_at, r.ended_at),
      }))
  }, [runs])

  const sparkMetrics = useMemo(() => {
    const days = 14
    const data = Array(days).fill(0)
    const now = new Date()
    runs.forEach(r => {
      const diff = Math.floor((now.getTime() - new Date(r.started_at).getTime()) / (1000 * 60 * 60 * 24))
      if (diff >= 0 && diff < days) data[days - 1 - diff]++
    })
    return data
  }, [runs])

  const pulseViewModel = useMemo(() => buildOperationalPulseViewModel(pulseData), [pulseData])
  const deviceNameById = useMemo(() => Object.fromEntries(devices.map(d => [d.id, d.hostname || d.id])), [devices])

  return (
    <div className={classes.dashboardRoot} ref={rootRef} onMouseMove={handleMouseMove}>
      <div className={classes.grain} />
      
      {/* POSTURE HORIZON (INTEGRATED HEADER) */}
      <Card radius="xl" className={classes.glassCard} mb="xl" p={0}>
        <Box
          style={{
            background: 'linear-gradient(180deg, rgba(255,255,255,0.08) 0%, rgba(255,255,255,0) 100%)',
            padding: '24px 32px',
            position: 'relative',
            zIndex: 2,
          }}
        >
          <Group justify="space-between" align="center" wrap="nowrap">
            <Group gap={48} wrap="nowrap">
              <ArcMeter 
                value={compliancePercent} 
                label={`${compliancePercent}%`} 
                subLabel="Compliance" 
              />
              <Box style={{ width: 1, height: 80, backgroundColor: 'rgba(0,0,0,0.08)', borderRadius: 1 }} />
              <ArcMeter 
                value={driftPercent} 
                label={String(deviceHealthSummary.stale)} 
                subLabel="Drift" 
                color="orange" 
              />
            </Group>

            <Box style={{ flex: 1, maxWidth: 520, marginInline: 40 }}>
              <Group justify="space-between" mb={6}>
                <Text fz={10} fw={800} c="gray.6" tt="uppercase" style={{ letterSpacing: '1.2px' }}>
                  Fleet Activity Wave
                </Text>
                <Badge variant="dot" color="olive" size="sm">Signal Live</Badge>
              </Group>
              <SteppedPulse dataPoints={sparkMetrics} height={84} />
            </Box>

            <Stack gap={2} align="flex-end" style={{ minWidth: 160 }}>
              <Text fz={10} fw={800} c="gray.6" tt="uppercase" style={{ letterSpacing: '1.2px' }}>
                Operational Status
              </Text>
              <Text fz={36} fw={800} lh={1} c="gray.9" style={{ letterSpacing: '-0.02em' }}>
                Stable
              </Text>
              <Text fz={12} fw={700} c="olive.7" mt={4}>
                {deviceHealthSummary.healthy} Healthy Endpoints
              </Text>
            </Stack>
          </Group>
        </Box>
      </Card>

      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="xl">
        {/* TRIAGE STREAM (LEFT) */}
        <Card bg="gray.0" radius="lg" withBorder p="lg" shadow="xs">
          <Group justify="space-between" mb="md">
            <Stack gap={2}>
              <Text fw={800} fz="lg" style={{ letterSpacing: '-0.3px' }}>Triage Stream</Text>
              <Text fz="xs" c="dimmed" fw={600}>Actionable incident queue</Text>
            </Stack>
            <Button
              component={Link}
              to={buildIncidentCenterHref({ source: 'dashboard', status: 'active', tab: 'triage' })}
              size="xs"
              variant="subtle"
              color="olive"
              rightSection={<IconArrowUpRight size={14} />}
            >
              Console
            </Button>
          </Group>

          <Stack gap="xs">
            {triageItems.length === 0 ? (
              <Box py={48} ta="center">
                <IconShieldCheck size={42} color="var(--mantine-color-gray-3)" stroke={1.5} />
                <Text size="sm" c="dimmed" mt="md" fw={600}>Fleet state is nominal.</Text>
              </Box>
            ) : (
              triageItems.slice(0, 5).map((item) => (
                <Box
                  key={item.incident_id}
                  component={Link}
                  to={buildIncidentCenterHref({ incidentId: item.incident_id, tab: 'triage' })}
                  className={classes.pulseStrip}
                  style={{ textDecoration: 'none', color: 'inherit', transition: 'transform 0.1s cubic-bezier(0.4, 0, 0.2, 1)' }}
                  onMouseEnter={(e) => (e.currentTarget.style.transform = 'translateX(4px)')}
                  onMouseLeave={(e) => (e.currentTarget.style.transform = 'translateX(0)')}
                >
                  <Group justify="space-between" wrap="nowrap" align="flex-start">
                    <Stack gap={4} style={{ minWidth: 0 }}>
                      <Group gap="xs" wrap="nowrap">
                        <SeverityBadge severity={item.severity} />
                        <Text fw={700} fz="sm" truncate>{item.title}</Text>
                      </Group>
                      <Text fz="xs" c="gray.7" truncate fw={500}>{item.detail}</Text>
                    </Stack>
                    <PriorityScorePill score={item.priority_score} compact />
                  </Group>
                </Box>
              ))
            )}
          </Stack>
        </Card>

        {/* PULSE CONSOLE (RIGHT) */}
        <Stack gap="xl">
          <Card bg="gray.0" radius="lg" withBorder p="lg" shadow="xs">
            <Group justify="space-between" mb="md">
              <Stack gap={2}>
                <Text fw={800} fz="lg" style={{ letterSpacing: '-0.3px' }}>Operational Pulse</Text>
                <Text fz="xs" c="dimmed" fw={600}>Trend hotspots & telemetry</Text>
              </Stack>
              <Select
                size="xs"
                w={90}
                variant="filled"
                value={pulseWindow}
                onChange={(v) => setPulseWindow((v as any) || '24h')}
                data={['24h', '7d']}
              />
            </Group>

            {pulseData && (
              <Stack gap="md">
                <Box className={classes.pulseBoard}>
                  <PulseTrendChart
                    points={pulseData.points}
                    window={pulseData.window}
                    height={164}
                    label="Pulse"
                  />
                  <Stack gap={6}>
                    {pulseViewModel.snapshot.slice(0, 3).map((item) => (
                      <Box key={item.label} p="xs" style={{ border: '1px solid var(--mantine-color-gray-2)', borderRadius: 10, background: 'white' }}>
                        <Text fz={9} fw={800} c="gray.5" tt="uppercase" style={{ letterSpacing: '1px' }}>{item.label}</Text>
                        <Text fw={800} fz="sm" c="gray.8">{item.value}</Text>
                      </Box>
                    ))}
                  </Stack>
                </Box>
                
                <EqualizerRibbon 
                  runs={runRows} 
                  onRunClick={(id) => setSelectedRunId(id)} 
                />
              </Stack>
            )}
          </Card>

          <Card bg="gray.0" radius="lg" withBorder p="lg" shadow="xs">
            <Group justify="space-between" mb="md">
              <Text fw={800} fz="lg" style={{ letterSpacing: '-0.3px' }}>System Assets</Text>
              <Button component={Link} to="/devices" size="xs" variant="subtle" color="olive">
                View Fleet
              </Button>
            </Group>
            
            <SimpleGrid cols={2} spacing="md">
              <Box p="md" style={{ border: '1px solid var(--mantine-color-gray-2)', borderRadius: 12, background: 'white' }}>
                <Group gap="md">
                  <IconDeviceDesktop size={22} color="var(--mantine-color-olive-6)" stroke={2} />
                  <Stack gap={0}>
                    <Text fw={800} fz="xl" lh={1.1} style={{ letterSpacing: '-0.5px' }}>{deviceHealthSummary.total}</Text>
                    <Text fz="xs" c="gray.6" fw={700} tt="uppercase" style={{ letterSpacing: '0.5px' }}>Endpoints</Text>
                  </Stack>
                </Group>
              </Box>
              <Box p="md" style={{ border: '1px solid var(--mantine-color-gray-2)', borderRadius: 12, background: 'white' }}>
                <Group gap="md">
                  <IconActivity size={22} color="var(--mantine-color-olive-6)" stroke={2} />
                  <Stack gap={0}>
                    <Text fw={800} fz="xl" lh={1.1} style={{ letterSpacing: '-0.5px' }}>{runs.length}</Text>
                    <Text fz="xs" c="gray.6" fw={700} tt="uppercase" style={{ letterSpacing: '0.5px' }}>Runs Tracked</Text>
                  </Stack>
                </Group>
              </Box>
            </SimpleGrid>
          </Card>
        </Stack>
      </SimpleGrid>

      <OperationalPulseModal
        opened={pulseModalOpened}
        onClose={() => setPulseModalOpened(false)}
        pulseWindow={pulseWindow}
        onWindowChange={setPulseWindow}
        pulseData={pulseData}
        loading={loading && !pulseData}
        refreshing={refreshing}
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
        deviceNameById={deviceNameById}
      />
    </div>
  )
}
