import { useMemo, useState } from 'react'
import {
  Badge,
  Box,
  Button,
  Collapse,
  Group,
  Modal,
  Progress,
  Select,
  SimpleGrid,
  Stack,
  Text,
} from '@mantine/core'
import {
  IconAlertTriangle,
  IconArrowDownRight,
  IconArrowUpRight,
  IconCircleCheck,
  IconMinus,
  IconRefresh,
} from '@tabler/icons-react'
import { Link } from 'react-router-dom'
import {
  Chart as ChartJS,
  ArcElement,
  DoughnutController,
} from 'chart.js'
import { Doughnut } from 'react-chartjs-2'
import type { DashboardPulseBand, DashboardPulseResponse } from '../../lib/api'
import classes from './OperationalPulseModal.module.css'
import PulseTrendChart from './PulseTrendChart'

ChartJS.register(ArcElement, DoughnutController)

type PulseWindow = '24h' | '7d'
type HealthState = 'stable' | 'elevated' | 'critical'
type PulseTone = 'stable' | 'elevated' | 'critical'

type OperationalPulseSnapshot = {
  label: string
  value: string
  caption: string
  gauge: number
  tone: PulseTone
  trend?: number
}

type OperationalPulseDriver = {
  key: string
  label: string
  current: number
  previous: number
  delta: number
  unit: string
  route: string
}

type OperationalPulseHotspot = {
  bucket: string
  bucketLabel: string
  bucketRangeLabel: string
  runsTotal: number
  runsFailed: number
  failureRate: number
  devicesSeen: number
  score: number
  runsRoute: string
  devicesRoute: string
}

type OperationalPulseAction = {
  id: string
  title: string
  detail: string
  route: string
  cta: string
}

export type OperationalPulseViewModel = {
  healthState: HealthState
  healthLabel: string
  healthDetail: string
  healthGauge: number
  snapshot: OperationalPulseSnapshot[]
  drivers: OperationalPulseDriver[]
  hotspots: OperationalPulseHotspot[]
  actions: OperationalPulseAction[]
  generatedRelativeLabel: string
  generatedAtLabel: string
}

export type OperationalPulseModalProps = {
  opened: boolean
  pulseWindow: PulseWindow
  pulseData: DashboardPulseResponse | null
  loading?: boolean
  refreshing?: boolean
  error?: string
  onClose: () => void
  onRefresh: () => void
  onOpenTriage: () => void
  onWindowChange: (window: PulseWindow) => void
}

const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(max, value))

const toneColor = (tone: PulseTone) => {
  if (tone === 'critical') return 'red.6'
  if (tone === 'elevated') return 'orange.6'
  return 'olive.6'
}

const resolveCssColor = (name: string, fallback: string) => {
  if (typeof window === 'undefined') return fallback
  const value = getComputedStyle(document.documentElement).getPropertyValue(name)
  return value ? value.trim() : fallback
}

const formatRelativeTime = (value?: string | null) => {
  if (!value) return 'n/a'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const diffMinutes = Math.round((Date.now() - date.getTime()) / 60000)
  if (diffMinutes <= 0) return 'just now'
  if (diffMinutes < 60) return `${diffMinutes}m ago`
  const diffHours = Math.round(diffMinutes / 60)
  if (diffHours < 24) return `${diffHours}h ago`
  const diffDays = Math.round(diffHours / 24)
  return `${diffDays}d ago`
}

const formatAbsoluteTime = (value?: string | null) => {
  if (!value) return 'n/a'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: '2-digit',
    hour: 'numeric',
    minute: '2-digit',
  }).format(date)
}

const formatBucketLabel = (bucket: string, window: PulseWindow) => {
  const start = new Date(bucket)
  if (Number.isNaN(start.getTime())) {
    return { label: bucket, rangeLabel: bucket }
  }
  const stepHours = window === '24h' ? 4 : 24
  const end = new Date(start.getTime() + stepHours * 60 * 60 * 1000)
  const startLabel = new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: '2-digit',
    hour: 'numeric',
    minute: '2-digit',
  }).format(start)
  const endLabel = new Intl.DateTimeFormat(undefined, {
    hour: 'numeric',
    minute: '2-digit',
  }).format(end)
  return {
    label: startLabel,
    rangeLabel: `${startLabel} - ${endLabel}`,
  }
}

const formatNumber = (value: number) => {
  if (!Number.isFinite(value)) return '0'
  return value.toLocaleString()
}

const formatDelta = (delta: number, unit: string) => {
  const sign = delta > 0 ? '+' : ''
  return `${sign}${delta.toFixed(1)}${unit}`
}

const mapHealthLabel = (healthState: HealthState) => {
  if (healthState === 'critical') return 'Critical Risk'
  if (healthState === 'elevated') return 'Elevated Risk'
  return 'Stable Posture'
}

const mapHealthDetail = (healthState: HealthState, failRate: number, regressingBands: number) => {
  if (healthState === 'critical') {
    return `${failRate.toFixed(1)}% failure rate with ${regressingBands} regressing signals.`
  }
  if (healthState === 'elevated') {
    return `${failRate.toFixed(1)}% failure rate and early regression indicators.`
  }
  return `${failRate.toFixed(1)}% failure rate with no active regression signals.`
}

const rankBands = (bands: DashboardPulseBand[]) =>
  [...bands].sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta))

export function buildOperationalPulseViewModel(
  pulseData: DashboardPulseResponse | null,
): OperationalPulseViewModel {
  const bands = pulseData?.bands ?? []
  const points = pulseData?.points ?? []

  const totalRuns = points.reduce((sum, point) => sum + (point.runs_total || 0), 0)
  const failedRuns = points.reduce((sum, point) => sum + (point.runs_failed || 0), 0)
  const avgDevices = points.length
    ? Math.round(points.reduce((sum, point) => sum + (point.devices_seen || 0), 0) / points.length)
    : 0
  const failRate = totalRuns ? (failedRuns / totalRuns) * 100 : 0

  const regressingBands = bands.filter((band) => band.delta > 0)
  const improvingBands = bands.filter((band) => band.delta < 0)

  const healthState: HealthState =
    failRate >= 15 || regressingBands.length >= 2
      ? 'critical'
      : failRate >= 8 || regressingBands.length >= 1
        ? 'elevated'
        : 'stable'

  const healthGauge = clamp(
    Math.round(100 - failRate * 1.8 - regressingBands.length * 11 + improvingBands.length * 4),
    8,
    99,
  )

  const snapshot: OperationalPulseSnapshot[] = [
    {
      label: 'Failure rate',
      value: `${failRate.toFixed(1)}%`,
      caption: `${formatNumber(failedRuns)} failed of ${formatNumber(totalRuns)} runs`,
      gauge: clamp(Math.round(100 - failRate), 0, 100),
      tone: failRate >= 15 ? 'critical' : failRate >= 8 ? 'elevated' : 'stable',
    },
    {
      label: 'Run throughput',
      value: formatNumber(totalRuns),
      caption: `in the ${pulseData?.window ?? '24h'} window`,
      gauge: clamp(Math.round(totalRuns / 4), 0, 100),
      tone: totalRuns === 0 ? 'elevated' : 'stable',
    },
    {
      label: 'Device coverage',
      value: formatNumber(avgDevices),
      caption: 'average active devices per bucket',
      gauge: clamp(avgDevices, 0, 100),
      tone: avgDevices < 35 ? 'critical' : avgDevices < 60 ? 'elevated' : 'stable',
    },
    {
      label: 'Regressing bands',
      value: formatNumber(regressingBands.length),
      caption: `${improvingBands.length} improving`,
      gauge: clamp(100 - regressingBands.length * 25, 0, 100),
      tone: regressingBands.length >= 2 ? 'critical' : regressingBands.length === 1 ? 'elevated' : 'stable',
    },
  ]

  const drivers = rankBands(bands).map((band) => ({
    key: band.key,
    label: band.label,
    current: band.current,
    previous: band.previous,
    delta: band.delta,
    unit: band.unit,
    route: band.route,
  }))

  const timeRange = pulseData?.window === '7d' ? '7d' : '24h'

  const hotspots = points
    .map((point) => {
      const failureRateForPoint = point.runs_total
        ? (point.runs_failed / Math.max(point.runs_total, 1)) * 100
        : 0
      const bucketFmt = formatBucketLabel(point.bucket, pulseData?.window === '7d' ? '7d' : '24h')
      return {
        bucket: point.bucket,
        bucketLabel: bucketFmt.label,
        bucketRangeLabel: bucketFmt.rangeLabel,
        runsTotal: point.runs_total || 0,
        runsFailed: point.runs_failed || 0,
        failureRate: failureRateForPoint,
        devicesSeen: point.devices_seen || 0,
        score: failureRateForPoint * 2 + (point.runs_failed || 0) * 5 + (point.devices_seen || 0) * 0.3,
        runsRoute: `/logs?tab=runs&run_status=failed&run_time_range=${timeRange}`,
        devicesRoute: '/devices?quick=needs-attention',
      }
    })
    .sort((a, b) => b.score - a.score)
    .slice(0, 6)

  const actions: OperationalPulseAction[] = []
  if (healthState !== 'stable') {
    actions.push({
      id: 'triage-failures',
      title: 'Investigate failure burst',
      detail: 'Open failed run stream and isolate burst sources before drift compounds.',
      route: `/logs?tab=runs&run_status=failed&run_time_range=${timeRange}`,
      cta: 'Review failed runs',
    })
  }

  rankBands(regressingBands)
    .slice(0, 2)
    .forEach((band) => {
      actions.push({
        id: `band-${band.key}`,
        title: `Mitigate ${band.label}`,
        detail: `Trend moved ${formatDelta(band.delta, band.unit)} versus prior window.`,
        route: band.route,
        cta: 'Open diagnostics',
      })
    })

  if (actions.length === 0) {
    actions.push({
      id: 'stable-state',
      title: 'Maintain healthy baseline',
      detail: 'No immediate escalations detected. Review detailed report for preventive tuning.',
      route: '/reports',
      cta: 'Open reports',
    })
  }

  return {
    healthState,
    healthLabel: mapHealthLabel(healthState),
    healthDetail: mapHealthDetail(healthState, failRate, regressingBands.length),
    healthGauge,
    snapshot,
    drivers,
    hotspots,
    actions,
    generatedRelativeLabel: formatRelativeTime(pulseData?.generated_at),
    generatedAtLabel: formatAbsoluteTime(pulseData?.generated_at),
  }
}

export default function OperationalPulseModal({
  opened,
  pulseWindow,
  pulseData,
  loading = false,
  refreshing = false,
  error,
  onClose,
  onRefresh,
  onOpenTriage,
  onWindowChange,
}: OperationalPulseModalProps) {
  const model = useMemo(() => buildOperationalPulseViewModel(pulseData), [pulseData])
  const hasData = Boolean((pulseData?.bands?.length || 0) + (pulseData?.points?.length || 0))
  const [rawOpen, setRawOpen] = useState(false)

  const ringColor = resolveCssColor(
    model.healthState === 'critical'
      ? '--mantine-color-red-6'
      : model.healthState === 'elevated'
        ? '--mantine-color-orange-6'
        : '--mantine-color-olive-6',
    model.healthState === 'critical'
      ? '#e03131'
      : model.healthState === 'elevated'
        ? '#e8590c'
        : '#5c940d',
  )
  const ringBg = resolveCssColor('--mantine-color-gray-3', '#dee2e6')

  const ringData = {
    labels: ['health', 'remaining'],
    datasets: [{
      data: [model.healthGauge, 100 - model.healthGauge],
      backgroundColor: [ringColor, ringBg],
      borderWidth: 0,
      cutout: '72%',
    }],
  }

  const ringOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { display: false }, tooltip: { enabled: false } },
  } as const

  const heroMetric = model.snapshot[0]
  const secondaryMetrics = model.snapshot.slice(1)

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      aria-label="Operational Pulse Command Center"
      centered
      size="min(1100px, 92vw)"
      withCloseButton={false}
      padding={0}
      radius="xl"
      classNames={{
        content: classes.modalContent,
        body: classes.modalBody,
      }}
      overlayProps={{ blur: 4, backgroundOpacity: 0.5 }}
    >
      <Stack gap={0} className={classes.shell}>
        <Group justify="space-between" align="flex-start" className={classes.header} wrap="nowrap">
          <Stack gap={4}>
            <Text className={classes.eyebrow}>Operational Pulse</Text>
            <Text className={classes.title}>Command Center</Text>
            <Text size="xs" c="gray.6">
              Window: {pulseWindow} • Updated {model.generatedAtLabel} ({model.generatedRelativeLabel})
            </Text>
          </Stack>
          <Group gap="xs" wrap="wrap" justify="flex-end">
            <Badge
              className={
                model.healthState === 'critical'
                  ? classes.healthCritical
                  : model.healthState === 'elevated'
                    ? classes.healthElevated
                    : classes.healthStable
              }
            >
              {model.healthLabel}
            </Badge>
            <Select
              size="xs"
              w={110}
              value={pulseWindow}
              onChange={(value) => onWindowChange((value as PulseWindow) || '24h')}
              data={[
                { value: '24h', label: '24h' },
                { value: '7d', label: '7d' },
              ]}
            />
          </Group>
        </Group>

        <Box className={classes.body}>
          {error ? (
            <Group gap="xs" className={classes.errorBanner} wrap="nowrap">
              <IconAlertTriangle size={16} />
              <Text size="sm">{error}</Text>
            </Group>
          ) : null}

          {loading && !hasData ? (
            <Box className={classes.statePanel}>
              <Text fw={700} mb={4}>Loading pulse telemetry...</Text>
              <Text size="sm" c="gray.6">Collecting runs, trend bands, and hotspot rankings.</Text>
            </Box>
          ) : null}

          {!loading && !hasData ? (
            <Box className={classes.statePanel}>
              <Text fw={700} mb={4}>No pulse signal available</Text>
              <Text size="sm" c="gray.6">Run activity is required before posture trends can be visualized.</Text>
            </Box>
          ) : null}

          {hasData ? (
            <Stack gap="md">
              <Box className={classes.healthPanel}>
                <Group align="flex-start" gap="md" wrap="wrap">
                  <Box className={classes.pulseRing}>
                    <Doughnut data={ringData} options={ringOptions} />
                    <Text
                      fw={600}
                      ta="center"
                      fz={18}
                      c="gray.8"
                      style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center' }}
                    >
                      {model.healthGauge}%
                    </Text>
                  </Box>

                  <Stack gap="xs" style={{ flex: 1, minWidth: 0 }}>
                    <Stack gap={2}>
                      <Text size="xs" c="gray.6">{heroMetric.label}</Text>
                      <Text className={classes.heroValue} c={toneColor(heroMetric.tone)}>{heroMetric.value}</Text>
                      <Text size="xs" c="gray.6">{heroMetric.caption}</Text>
                    </Stack>
                    <SimpleGrid cols={3} spacing="xs">
                      {secondaryMetrics.map((item) => (
                        <Box key={item.label} className={classes.secondaryMetric} data-tone={item.tone}>
                          <Text size="xs" c="gray.6">{item.label}</Text>
                          <Text fw={700}>{item.value}</Text>
                          <Text size="xs" c="gray.6">{item.caption}</Text>
                        </Box>
                      ))}
                    </SimpleGrid>
                  </Stack>

                  <Stack gap="xs" style={{ minWidth: 140, maxWidth: 220 }}>
                    <Text size="xs" fw={600} c="gray.6">Actions</Text>
                    {model.actions.map((action) => (
                      <Button
                        key={action.id}
                        component={Link}
                        to={action.route}
                        variant="light"
                        size="compact-xs"
                        fullWidth
                      >
                        {action.cta}
                      </Button>
                    ))}
                  </Stack>
                </Group>
              </Box>

              <PulseTrendChart
                points={pulseData?.points ?? []}
                window={pulseData?.window ?? pulseWindow}
                label="Trend"
                height={200}
              />

              <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
                <Box className={classes.sectionCard}>
                  <Text fw={700} mb="sm">Drivers</Text>
                  <Stack gap="xs">
                    {model.drivers.length === 0 ? (
                      <Text size="sm" c="gray.6">No band-level driver data available.</Text>
                    ) : (
                      model.drivers.map((driver) => (
                        <Group key={driver.key} justify="space-between" align="center" className={classes.driverRow}>
                          <Stack gap={2}>
                            <Text fw={600}>{driver.label}</Text>
                            <Text size="xs" c="gray.6">
                              {driver.previous.toFixed(1)}
                              {driver.unit} → {driver.current.toFixed(1)}
                              {driver.unit}
                            </Text>
                          </Stack>
                          <Group gap="xs" wrap="nowrap">
                            <Badge
                              color={driver.delta > 0 ? 'red' : driver.delta < 0 ? 'olive' : 'gray'}
                              variant="light"
                              leftSection={
                                driver.delta > 0 ? (
                                  <IconArrowUpRight size={12} />
                                ) : driver.delta < 0 ? (
                                  <IconArrowDownRight size={12} />
                                ) : (
                                  <IconMinus size={12} />
                                )
                              }
                            >
                              {formatDelta(driver.delta, driver.unit)}
                            </Badge>
                            <Button component={Link} to={driver.route} size="compact-xs" variant="subtle">
                              Open
                            </Button>
                          </Group>
                        </Group>
                      ))
                    )}
                  </Stack>
                </Box>

                <Box className={classes.sectionCard}>
                  <Text fw={700} mb="sm">Hotspots</Text>
                  <Stack gap="xs">
                    {model.hotspots.length === 0 ? (
                      <Text size="sm" c="gray.6">No hotspot buckets identified yet.</Text>
                    ) : (
                      model.hotspots.map((hotspot) => (
                        <Box key={hotspot.bucket} className={classes.hotspotRow}>
                          <Group justify="space-between" wrap="nowrap">
                            <Stack gap={0}>
                              <Text fw={600}>{hotspot.bucketLabel}</Text>
                              <Text size="xs" c="gray.6">{hotspot.bucketRangeLabel}</Text>
                            </Stack>
                            <Text size="xs" c="gray.6">
                              {hotspot.runsFailed}/{hotspot.runsTotal} failed • {hotspot.devicesSeen} devices
                            </Text>
                          </Group>
                          <Progress
                            mt={8}
                            value={clamp(Math.round(hotspot.failureRate), 0, 100)}
                            color={hotspot.failureRate >= 20 ? 'red.6' : hotspot.failureRate >= 10 ? 'orange.6' : 'olive.6'}
                            size={7}
                            radius="xl"
                          />
                          <Group mt={8} gap="xs">
                            <Button component={Link} to={hotspot.runsRoute} size="compact-xs" variant="subtle">
                              Failed runs
                            </Button>
                            <Button component={Link} to={hotspot.devicesRoute} size="compact-xs" variant="subtle">
                              Needs attention devices
                            </Button>
                          </Group>
                        </Box>
                      ))
                    )}
                  </Stack>
                </Box>
              </SimpleGrid>

              <Box className={classes.rawPanel}>
                <Button
                  variant="subtle"
                  size="compact-sm"
                  className={classes.rawToggle}
                  onClick={() => setRawOpen((o) => !o)}
                >
                  {rawOpen ? 'Hide' : 'Show'} raw detail
                </Button>
                <Collapse in={rawOpen}>
                  <Box mt="xs" px="xs" pb="xs">
                    <Text size="xs" c="gray.6" mb="xs">
                      Generated: {model.generatedAtLabel} ({model.generatedRelativeLabel})
                    </Text>
                    <Text component="pre" className={classes.rawDump}>
                      {JSON.stringify(
                        {
                          window: pulseData?.window,
                          bands: pulseData?.bands || [],
                          points: pulseData?.points || [],
                        },
                        null,
                        2,
                      )}
                    </Text>
                  </Box>
                </Collapse>
              </Box>
            </Stack>
          ) : null}
        </Box>

        <Group justify="space-between" className={classes.footer} wrap="nowrap">
          <Text size="sm" c="gray.5">
            {model.generatedRelativeLabel} • {pulseWindow} window
          </Text>
          <Group gap="xs">
            <Button size="xs" variant="default" onClick={onClose}>
              Close
            </Button>
            <Button size="xs" variant="light" onClick={onRefresh} loading={refreshing} leftSection={<IconRefresh size={14} />}>
              Refresh pulse
            </Button>
            <Button size="xs" onClick={onOpenTriage} leftSection={<IconCircleCheck size={14} />}>
              Open Incident Center
            </Button>
          </Group>
        </Group>
      </Stack>
    </Modal>
  )
}
