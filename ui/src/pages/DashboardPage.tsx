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
  Loader,
} from '@mantine/core'
import classes from './DashboardPage.module.css'
import { Chart, Doughnut } from 'react-chartjs-2'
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
} from '../lib/api'
import { semanticColors } from '../theme'
import RunDetailModal from './logs/RunDetailModal'
import { buildIncidentCenterHref } from './incidentCenterQueryState'
import OperationalPulseModal, {
  buildOperationalPulseViewModel,
} from '../components/dashboard/OperationalPulseModal'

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
  deviceId: string
  host: string
  os: string
  status: string
  date: string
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
 * Custom Chart.js plugin to draw a sleek laser line (needle) across the arc.
 */
const laserNeedlePlugin = {
  id: 'laserNeedle',
  afterDatasetDraw(chart: any) {
    const { ctx, data, chartArea: { width, height } } = chart;
    if (!data.datasets || !data.datasets[0]) return;
    
    const dataset = data.datasets[0];
    const value = dataset.data[0];
    const total = dataset.data[0] + dataset.data[1];
    const angle = (value / total) * 240 + 150; 
    
    const centerX = width / 2;
    const centerY = height / 2;
    const meta = chart.getDatasetMeta(0);
    if (!meta || !meta.data || !meta.data[0]) return;
    
    const outerRadius = meta.data[0].outerRadius;
    const innerRadius = meta.data[0].innerRadius;
    
    const rad = (angle * Math.PI) / 180;
    const x1 = centerX + Math.cos(rad) * innerRadius;
    const y1 = centerY + Math.sin(rad) * innerRadius;
    const x2 = centerX + Math.cos(rad) * (outerRadius + 10);
    const y2 = centerY + Math.sin(rad) * (outerRadius + 10);

    ctx.save();
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.lineWidth = 3;
    ctx.strokeStyle = dataset.backgroundColor[0];
    ctx.shadowBlur = 10;
    ctx.shadowColor = dataset.backgroundColor[0];
    ctx.lineCap = 'butt';
    ctx.stroke();
    ctx.restore();
  }
};

/**
 * Safety-Guarded Phosphor Glow Plugin.
 */
const phosphorGlowPlugin = {
  id: 'phosphorGlow',
  beforeDatasetDraw(chart: any) {
    const { ctx } = chart;
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
  },
  afterDatasetDraw(chart: any, args: any) {
    const { ctx } = chart;
    const datasetMeta = chart.getDatasetMeta(args.index);
    if (!datasetMeta || !datasetMeta.dataset) {
      ctx.restore();
      return;
    }

    const options = datasetMeta.dataset.options;
    if (!options || !options.borderColor) {
      ctx.restore();
      return;
    }
    
    if (datasetMeta.type === 'line') {
      ctx.shadowBlur = 12;
      ctx.shadowColor = options.borderColor;
      ctx.stroke(); 
    } else if (datasetMeta.type === 'bar') {
      ctx.shadowBlur = 18;
      ctx.shadowColor = options.borderColor;
      ctx.stroke();
    }
    ctx.restore();
  }
};

/**
 * Arc Meter with Tapered Instruments and 'War-Room' Red.
 */
function ArcMeter({
  value,
  label,
  subLabel,
  color = 'olive',
  cssColorOverride,
}: {
  value: number
  label: string
  subLabel: string
  color?: 'olive' | 'orange' | 'red'
  cssColorOverride?: string
}) {
  const arcColor = cssColorOverride 
    ? resolveCssColor(cssColorOverride, '#DE843B')
    : color === 'red' 
      ? resolveCssColor('--mantine-color-red-8', '#8e2018') 
      : resolveCssColor(`--mantine-color-${color}-6`, '#6c8b3d')
  
  const trackColor = resolveCssColor('--mantine-color-gray-2', '#e9ecef')

  const data = {
    datasets: [
      {
        data: [value, 100 - value],
        backgroundColor: [arcColor, trackColor],
        borderWidth: 0,
        circumference: 240,
        rotation: 240,
        cutout: '88%',
        borderRadius: 2,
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
      <Doughnut data={data} options={options} plugins={[gaugeInstrumentsPlugin]} />
      <Stack
        gap={2}
        align="center"
        style={{
          position: 'absolute',
          inset: 0,
          paddingTop: 54,
        }}
      >
        <Text fw={900} fz={28} lh={1} c="gray.9" style={{ letterSpacing: '-0.5px', fontFamily: 'var(--mantine-font-family)' }}>
          {label}
        </Text>
        <Text fz={9} fw={800} c="gray.6" tt="uppercase" style={{ letterSpacing: '1px', fontFamily: 'var(--mantine-font-family)' }}>
          {subLabel}
        </Text>
      </Stack>
    </Box>
  )
}

/**
 * Vector Trace Analyzer: Normalized continuous signal for 7d and 24h.
 * Calibrated so signal never exceeds [ 100 ] graticule.
 */
function TelemetryTrace({ 
  points, 
  onSliceClick,
  status,
  windowMode,
  fleetCount
}: { 
  points: any[]; 
  onSliceClick: (idx: number) => void;
  status: string;
  windowMode: string;
  fleetCount: number;
}) {
  const scanBarRef = useRef<HTMLDivElement>(null)
  const hudRef = useRef<HTMLDivElement>(null)
  const hudTimeRef = useRef<HTMLDivElement>(null)
  const hudDataRef = useRef<HTMLDivElement>(null)
  const containerRef = useRef<HTMLDivElement>(null)
  
  const olive6 = resolveCssColor('--mantine-color-olive-6', '#6c8b3d')
  const red8 = resolveCssColor('--mantine-color-red-8', '#8e2018')
  
  const buckets = useMemo(() => {
    const is7d = windowMode === '7d'
    const totalPoints = is7d ? 42 : 24
    const intervalHours = is7d ? 4 : 1
    const result = []
    const now = new Date()
    now.setMinutes(0, 0, 0)

    for (let i = totalPoints - 1; i >= 0; i--) {
      const startTime = new Date(now.getTime() - (i * intervalHours) * 60 * 60 * 1000)
      const endTime = new Date(startTime.getTime() + (intervalHours * 60 * 60 * 1000))
      
      let total = 0
      let failed = 0
      points.forEach(p => {
        const pTime = new Date(p.bucket).getTime()
        if (pTime >= startTime.getTime() && pTime < endTime.getTime()) {
          total += p.runs_total
          failed += p.runs_failed
        }
      })
      
      const label = is7d 
        ? `${startTime.getMonth() + 1}/${startTime.getDate()} ${startTime.getHours()}:00`
        : startTime.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })

      result.push({ total, failed, time: label })
    }
    return result
  }, [points, windowMode])

  const maxEvents = Math.max(...buckets.map(b => b.total), 5)
  const normalize = (val: number) => (val / maxEvents) * 80

  const chartData = {
    labels: buckets.map(b => b.time),
    datasets: [
      {
        label: 'Signal',
        data: buckets.map(b => normalize(b.total - b.failed)),
        borderColor: olive6,
        backgroundColor: 'rgba(108, 139, 61, 0.05)',
        borderWidth: 2.5, 
        stepped: true as const,
        pointRadius: 0,
        fill: true,
      },
      {
        label: 'Interference',
        data: buckets.map(b => b.failed ? 90 : 0),
        backgroundColor: 'rgba(142, 32, 24, 0.4)',
        borderColor: red8,
        borderWidth: 1,
        type: 'bar' as const,
        barThickness: 8,
      }
    ],
  }

  const options = {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    layout: {
      padding: { left: 60, right: 60, top: 30, bottom: 30 }
    },
    plugins: { 
      legend: { display: false }, 
      tooltip: { enabled: false },
    },
    scales: {
      x: { display: false },
      y: { display: false, min: 0, max: 100 },
    }
  }

  const handleMouseMove = (e: React.MouseEvent) => {
    if (!containerRef.current || !scanBarRef.current || !hudRef.current) return
    const rect = containerRef.current.getBoundingClientRect()
    const x = e.clientX - rect.left
    const width = rect.width
    const chartWidth = width - 120
    const relativeX = Math.max(0, Math.min(chartWidth, x - 60))
    const idx = Math.floor((relativeX / chartWidth) * buckets.length)
    const data = buckets[Math.max(0, Math.min(buckets.length - 1, idx))]

    scanBarRef.current.style.left = `${x}px`
    scanBarRef.current.style.opacity = '1'
    hudRef.current.style.left = `${Math.min(x + 15, width - 160)}px`
    hudRef.current.style.opacity = '1'
    
    if (hudTimeRef.current) hudTimeRef.current.innerText = `TIME // ${data.time}`
    if (hudDataRef.current) hudDataRef.current.innerText = `SIG: ${data.total} | ERR: ${data.failed}`
  }

  return (
    <Box 
      className={classes.traceContainer} 
      ref={containerRef}
      onMouseMove={handleMouseMove}
      onMouseLeave={() => {
        if (scanBarRef.current) scanBarRef.current.style.opacity = '0'
        if (hudRef.current) hudRef.current.style.opacity = '0'
      }}
      onClick={(e) => {
        if (!containerRef.current) return
        const rect = containerRef.current.getBoundingClientRect()
        const x = e.clientX - rect.left - 60
        const chartWidth = rect.width - 120
        const idx = Math.floor((x / chartWidth) * buckets.length)
        onSliceClick(Math.max(0, Math.min(buckets.length - 1, idx)))
      }}
    >
      <div className={classes.traceGrid} />
      <div className={classes.scanline} />
      
      <div className={`${classes.graticule} ${classes.graticuleTL}`}>
        STATUS: {status === 'Stable' ? 'SIGNAL_LOCKED' : status.toUpperCase()}
      </div>
      <div className={`${classes.graticule} ${classes.graticuleTR}`}>
        WINDOW: {windowMode.toUpperCase()}_REALTIME
      </div>
      <div className={`${classes.graticule} ${classes.graticuleBL}`}>
        FLEET: {fleetCount}_ENDPOINT{fleetCount === 1 ? '' : 'S'}
      </div>

      <div className={classes.yScale}>
        <div className={classes.yScaleMark}>[ 100 ]</div>
        <div className={classes.yScaleMark}>[ 50 ]</div>
        <div className={classes.yScaleMark}>[ 00 ]</div>
      </div>

      <div ref={scanBarRef} className={classes.scanningBar} style={{ opacity: 0 }} />
      
      <Box ref={hudRef} className={classes.traceHud} style={{ opacity: 0 }}>
        <Stack gap={0}>
          <Text ref={hudTimeRef} className={classes.traceHudLabel} />
          <Text ref={hudDataRef} className={classes.traceHudValue} />
        </Stack>
      </Box>

      <Box style={{ height: '100%', padding: '0' }}>
        <Chart type="line" data={chartData as any} options={options as any} plugins={[phosphorGlowPlugin]} />
      </Box>
    </Box>
  )
}

/**
 * Fleet Activity Wave with 'Instrument Hover' HUD.
 */
function FleetActivityWave({ dataPoints }: { dataPoints: number[] }) {
  const containerRef = useRef<HTMLDivElement>(null)
  const scanBarRef = useRef<HTMLDivElement>(null)
  const hudRef = useRef<HTMLDivElement>(null)
  const hudDataRef = useRef<HTMLDivElement>(null)
  
  const olive6 = resolveCssColor('--mantine-color-olive-6', '#6c8b3d')
  
  const data = {
    labels: dataPoints.map((_, idx) => idx),
    datasets: [
      {
        data: dataPoints,
        borderColor: olive6,
        borderWidth: 2,
        fill: true,
        stepped: true as const,
        pointRadius: 0,
        backgroundColor: (context: any) => {
          const chart = context.chart;
          const {ctx, chartArea} = chart;
          if (!chartArea) return 'transparent';
          const gradient = ctx.createLinearGradient(0, chartArea.top, 0, chartArea.bottom);
          gradient.addColorStop(0, 'rgba(108, 139, 61, 0.15)');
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
    scales: { x: { display: false }, y: { display: false, min: 0 } },
  }

  const handleMouseMove = (e: React.MouseEvent) => {
    if (!containerRef.current || !scanBarRef.current || !hudRef.current) return
    const rect = containerRef.current.getBoundingClientRect()
    const x = e.clientX - rect.left
    const width = rect.width
    const idx = Math.floor((x / width) * dataPoints.length)
    const val = dataPoints[Math.max(0, Math.min(dataPoints.length - 1, idx))]

    scanBarRef.current.style.left = `${x}px`
    scanBarRef.current.style.opacity = '1'
    hudRef.current.style.left = `${Math.min(x + 10, width - 80)}px`
    hudRef.current.style.opacity = '1'
    if (hudDataRef.current) hudDataRef.current.innerText = `SIGNAL: ${val}`
  }

  return (
    <Box 
      className={classes.fleetWaveContainer} 
      ref={containerRef}
      onMouseMove={handleMouseMove}
      onMouseLeave={() => {
        if (scanBarRef.current) scanBarRef.current.style.opacity = '0'
        if (hudRef.current) hudRef.current.style.opacity = '0'
      }}
    >
      <div ref={scanBarRef} className={classes.scanningBar} style={{ opacity: 0, zIndex: 6 }} />
      <Box 
        ref={hudRef} 
        className={classes.traceHud} 
        style={{ opacity: 0, top: 0, padding: '2px 6px', border: '1px solid var(--mantine-color-olive-6)' }}
      >
        <Text ref={hudDataRef} className={classes.traceHudLabel} style={{ fontSize: '8px' }} />
      </Box>
      <Chart type="line" data={data as any} options={options as any} />
    </Box>
  )
}

/**
 * Equalizer Ribbon inside the Floating Command Dock.
 */
function EqualizerRibbon({ 
  runs, 
  onRunClick,
  deviceNameById 
}: { 
  runs: RunRow[]; 
  onRunClick: (id: string) => void;
  deviceNameById: Record<string, string>;
}) {
  const maxDuration = Math.max(...runs.map(r => r.durationSeconds), 10)
  
  return (
    <Box className={classes.commandDock}>
      <Group justify="space-between" mb={6} px="xs">
        <Text fz={10} fw={900} c="gray.6" tt="uppercase" style={{ letterSpacing: '1.5px', fontFamily: 'var(--mantine-font-family)' }}>
          Activity Command Dock
        </Text>
      </Group>
      <Box style={{ height: 36, display: 'flex', alignItems: 'flex-end', gap: 3 }}>
        {runs.map((run, idx) => {
          const heightPercent = Math.max(15, (run.durationSeconds / maxDuration) * 100)
          const isFailed = ['failed', 'error', 'unhealthy', 'critical'].includes(run.status.toLowerCase())
          const color = isFailed ? 'var(--mantine-color-red-8)' : 'var(--mantine-color-olive-5)'
          const recencyOpacity = Math.max(0.2, 1 - (idx / runs.length))
          
          const resolvedHost = deviceNameById[run.deviceId] || run.host
          const finalHost = (resolvedHost && !/^[0-9a-f]{8}-[0-9a-f]{4}/i.test(resolvedHost)) ? resolvedHost : '[System Run]'

          return (
            <MantineTooltip
              key={run.id}
              label={
                <Stack gap={0}>
                  <Text fw={900} fz="xs" style={{ fontFamily: 'var(--mantine-font-family)' }}>{finalHost}</Text>
                  <Text fz={10} style={{ fontFamily: 'var(--mantine-font-family)' }}>
                    {run.date} // {run.time} • {run.duration}
                  </Text>
                </Stack>
              }
              withArrow
              position="top"
              transitionProps={{ transition: 'slide-up', duration: 150 }}
            >
              <Box
                onClick={() => onRunClick(run.id)}
                style={{
                  flex: 1,
                  height: `${heightPercent}%`,
                  backgroundColor: color,
                  borderRadius: '1px 1px 0 0',
                  cursor: 'pointer',
                  transition: 'all 0.2s ease',
                  opacity: recencyOpacity,
                  boxShadow: isFailed ? '0 0 12px rgba(142, 32, 24, 0.5)' : 'none',
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.opacity = '1'
                  e.currentTarget.style.transform = 'scaleY(1.15)'
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.opacity = String(recencyOpacity)
                  e.currentTarget.style.transform = 'scaleY(1)'
                }}
              />
            </MantineTooltip>
          )
        })}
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
      root: { minHeight: rem(20), paddingInline: rem(8), borderRadius: rem(999) },
      label: { fontSize: rem(11), fontWeight: 700, letterSpacing: rem(0.1), fontFamily: 'var(--mantine-font-family)' },
    },
  }

  if (severity === 'Critical') return <Badge color="red.8" {...common}>Critical</Badge>
  if (severity === 'Warning') return <Badge color="orange.6" {...common}>Warning</Badge>
  return <Badge color="gray.6" {...common}>Info</Badge>
}

function PriorityScorePill({ score, compact = false }: { score: number; compact?: boolean }) {
  const color = score >= 125 ? 'red.8' : score >= 80 ? 'orange.6' : 'olive.6'
  return (
    <Badge
      variant="light"
      color={color}
      className={`${classes.priorityScorePill} ${compact ? classes.priorityScorePillCompact : ''}`}
      style={{ fontFamily: 'var(--mantine-font-family)' }}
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

/**
 * Unified Gauge Instruments Plugin: Draws tapered ticks and a tapered needle.
 */
const gaugeInstrumentsPlugin = {
  id: 'gaugeInstruments',
  afterDatasetDraw(chart: any) {
    const { ctx, data } = chart;
    if (!data.datasets || !data.datasets[0]) return;
    
    const meta = chart.getDatasetMeta(0);
    if (!meta || !meta.data || !meta.data[0]) return;

    const { x: centerX, y: centerY, innerRadius, outerRadius } = meta.data[0];
    
    const dataset = data.datasets[0];
    const value = dataset.data[0];
    const total = dataset.data[0] + dataset.data[1];
    const tickColor = 'rgba(0, 0, 0, 0.12)';
    const needleColor = dataset.backgroundColor[0];

    ctx.save();

    for (let i = 0; i <= 100; i += 20) {
      const angle = (i / 100) * 240 + 150;
      const rad = (angle * Math.PI) / 180;
      
      const xBase1 = centerX + Math.cos(rad - 0.02) * (innerRadius - 12);
      const yBase1 = centerY + Math.sin(rad - 0.02) * (innerRadius - 12);
      const xBase2 = centerX + Math.cos(rad + 0.02) * (innerRadius - 12);
      const yBase2 = centerY + Math.sin(rad + 0.02) * (innerRadius - 12);
      const xTip = centerX + Math.cos(rad) * (innerRadius - 3);
      const yTip = centerY + Math.sin(rad) * (innerRadius - 3);

      ctx.beginPath();
      ctx.moveTo(xBase1, yBase1);
      ctx.lineTo(xBase2, yBase2);
      ctx.lineTo(xTip, yTip);
      ctx.closePath();
      ctx.fillStyle = tickColor;
      ctx.fill();
    }

    const needleAngle = (value / total) * 240 + 150;
    const needleRad = (needleAngle * Math.PI) / 180;
    
    const xNBase1 = centerX + Math.cos(needleRad - 0.04) * (innerRadius - 15);
    const yNBase1 = centerY + Math.sin(needleRad - 0.04) * (innerRadius - 15);
    const xNBase2 = centerX + Math.cos(needleRad + 0.04) * (innerRadius - 15);
    const yNBase2 = centerY + Math.sin(needleRad + 0.04) * (innerRadius - 15);
    const xNTip = centerX + Math.cos(needleRad) * (outerRadius + 8);
    const yNTip = centerY + Math.sin(needleRad) * (outerRadius + 8);

    ctx.beginPath();
    ctx.moveTo(xNBase1, yNBase1);
    ctx.lineTo(xNBase2, yNBase2);
    ctx.lineTo(xNTip, yNTip);
    ctx.closePath();
    
    ctx.shadowBlur = 12;
    ctx.shadowColor = needleColor;
    ctx.fillStyle = needleColor;
    ctx.fill();

    ctx.restore();
  }
};

export default function DashboardPage() {
  const navigate = useNavigate()
  const rootRef = useRef<HTMLDivElement>(null)
  const [devices, setDevices] = useState<any[]>([])
  const [runs, setRuns] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [pulseWindow, setPulseWindow] = useState<'24h' | '7d'>('24h')
  const [triageItems, setTriageItems] = useState<IncidentCenterIncident[]>([])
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
      api.listRuns({ limit: 100 }),
      api.listIncidentCenterIncidents({ window: pulseWindow, status: 'active', limit: 100 }),
      api.getDashboardPulse({ window: pulseWindow }),
    ])

    if (devicesResult.status === 'fulfilled') setDevices(devicesResult.value?.items || [])
    if (runsResult.status === 'fulfilled') setRuns(runsResult.value?.items || [])
    if (triageResult.status === 'fulfilled') setTriageItems(triageResult.value?.items || [])
    if (pulseResult.status === 'fulfilled') setPulseData(pulseResult.value)

    setLoading(false)
    setRefreshing(false)
  }, [pulseWindow])

  useEffect(() => {
    loadData(false)
    const intervalId = window.setInterval(() => {
      if (document.visibilityState === 'visible') loadData(true)
    }, 20_000)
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

  const fleetStatus = useMemo(() => {
    if (deviceHealthSummary.total > 0 && deviceHealthSummary.healthy === 0) return 'Critical'
    if (triageItems.some(i => i.severity === 'Critical')) return 'Critical'
    if (driftPercent > 10) return 'Degraded'
    return 'Stable'
  }, [deviceHealthSummary, triageItems, driftPercent])

  const statusColor = fleetStatus === 'Critical' ? 'red.8' : fleetStatus === 'Degraded' ? 'orange.5' : 'olive.7'

  const driftDangerColor = useMemo(() => {
    const count = deviceHealthSummary.stale
    if (count === 0) return '--mantine-color-olive-6'
    if (count <= 3) return '--mantine-color-orange-3'
    if (count <= 10) return '--mantine-color-orange-5'
    return '--mantine-color-red-8'
  }, [deviceHealthSummary.stale])

  const runRows = useMemo<RunRow[]>(() => {
    return runs
      .filter((r) => String(r?.kind || '').toLowerCase() !== 'heartbeat')
      .slice(0, 60)
      .map((r) => ({
        id: r.id,
        deviceId: r.device_id || '',
        host: r.device_hostname || r.hostname || '',
        os: [r.device_os, r.device_os_version].filter(Boolean).join(' ') || '—',
        status: normalizeStatus(r?.status || r?.summary?.status || 'unknown'),
        date: new Date(r.started_at).toLocaleDateString([], { month: 'short', day: '2-digit' }),
        time: new Date(r.started_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false }),
        duration: formatDuration(r.started_at, r.ended_at),
        durationSeconds: durationInSeconds(r.started_at, r.ended_at),
      }))
  }, [runs])

  const sparkMetrics = useMemo(() => {
    const counts = Array(24).fill(0)
    const now = new Date()
    runs.forEach(r => {
      const diffMs = now.getTime() - new Date(r.started_at).getTime()
      const hourIdx = 23 - Math.floor(diffMs / (1000 * 60 * 60))
      if (hourIdx >= 0 && hourIdx < 24) counts[hourIdx]++
    })
    return counts
  }, [runs])

  const deviceNameById = useMemo(() => Object.fromEntries(devices.map(d => [d.id, d.hostname || d.id])), [devices])

  return (
    <div className={classes.dashboardRoot} ref={rootRef} onMouseMove={handleMouseMove}>
      <div className={classes.grain} />
      
      {/* POSTURE HORIZON (INTEGRATED HEADER) */}
      <Card radius="xl" className={`${classes.glassCard} ${classes.auraBox} ${classes.headerAura}`} mb="xl" p={0}>
        <Box style={{ padding: '24px 32px', position: 'relative', zIndex: 2 }}>
          <Group justify="space-between" align="center" wrap="nowrap" className={classes.headerGroupMobile}>
            <Group gap={48} wrap="nowrap">
              <ArcMeter 
                value={compliancePercent} 
                label={`${compliancePercent}%`} 
                subLabel="Compliance" 
              />
              <Box style={{ width: 1.5, height: 80, backgroundColor: 'rgba(0,0,0,0.08)', borderRadius: 1 }} visibleFrom="sm" />
              <ArcMeter 
                value={driftPercent} 
                label={String(deviceHealthSummary.stale)} 
                subLabel="Drift" 
                cssColorOverride={driftDangerColor}
              />
            </Group>

            <Box style={{ flex: 1, maxWidth: 520, marginInline: 40 }} className={classes.headerWaveMobile}>
              <Group justify="space-between" mb={6}>
                <Text fz={10} fw={900} c="gray.6" tt="uppercase" style={{ letterSpacing: '1.5px', fontFamily: 'var(--mantine-font-family)' }}>
                  Fleet Activity Wave
                </Text>
                <Badge 
                  variant="filled" 
                  color="olive.6" 
                  size="sm" 
                  leftSection={<div className={classes.liveDot} />}
                  styles={{ label: { color: 'white', fontWeight: 800, fontSize: rem(9) } }}
                >
                  Signal Live
                </Badge>
              </Group>
              <FleetActivityWave dataPoints={sparkMetrics} />
            </Box>

            <Stack gap={2} align="flex-end" style={{ minWidth: 180 }} className={classes.statusStackMobile}>
              <Text fz={10} fw={900} c="gray.6" tt="uppercase" style={{ letterSpacing: '1.5px', fontFamily: 'var(--mantine-font-family)' }}>
                Operational Status
              </Text>
              <Text fz={40} fw={900} lh={1} c={statusColor} style={{ letterSpacing: '-1.5px', fontFamily: 'var(--mantine-font-family)' }}>
                {fleetStatus}
              </Text>
              <Text fz={12} fw={800} c="gray.6" mt={4} style={{ fontFamily: 'var(--mantine-font-family)' }}>
                {deviceHealthSummary.healthy}{' '}
                <span className={classes.healthyText}>Healthy</span>{' '}
                Endpoint{deviceHealthSummary.healthy === 1 ? '' : 's'}
              </Text>
            </Stack>
          </Group>
        </Box>
      </Card>

      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="xl">
        {/* TRIAGE STREAM */}
        <Card 
          radius="lg" 
          p="lg" 
          className={`${classes.glassCard} ${classes.auraBox} ${triageItems.length > 0 ? classes.triageAuraActive : ''}`}
        >
          <Group justify="space-between" mb="md">
            <Stack gap={2}>
              <Text fw={900} fz="xl" style={{ letterSpacing: '-0.5px', fontFamily: 'var(--mantine-font-family)' }}>Triage Stream</Text>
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
              <Box py={60} ta="center">
                <IconShieldCheck size={48} color="var(--mantine-color-olive-2)" stroke={1.5} />
                <Text size="sm" c="dimmed" mt="md" fw={700} style={{ fontFamily: 'var(--mantine-font-family)' }}>Fleet state is nominal.</Text>
              </Box>
            ) : (
              triageItems.slice(0, 5).map((item) => (
                <Box
                  key={item.incident_id}
                  component={Link}
                  to={buildIncidentCenterHref({ incidentId: item.incident_id, tab: 'triage' })}
                  className={classes.pulseStrip}
                  style={{ textDecoration: 'none', color: 'inherit' }}
                >
                  <Group justify="space-between" wrap="nowrap" align="flex-start">
                    <Stack gap={4} style={{ minWidth: 0 }}>
                      <Group gap="xs" wrap="nowrap">
                        <SeverityBadge severity={item.severity} />
                        <Text fw={800} fz="sm" truncate style={{ fontFamily: 'var(--mantine-font-family)' }}>{item.title}</Text>
                      </Group>
                      <Text fz={11} c="gray.7" truncate fw={600} style={{ fontFamily: 'var(--mantine-font-family)' }}>{item.detail}</Text>
                    </Stack>
                    <PriorityScorePill score={item.priority_score} compact />
                  </Group>
                </Box>
              ))
            )}
          </Stack>
        </Card>

        {/* PULSE CONSOLE */}
        <Stack gap="xl">
          <Card 
            radius="lg" 
            p="lg" 
            className={`${classes.glassCard} ${classes.auraBox} ${classes.pulseAura}`}
          >
            <Group justify="space-between" mb="md">
              <Stack gap={2}>
                <Text fw={900} fz="xl" style={{ letterSpacing: '-0.5px', fontFamily: 'var(--mantine-font-family)' }}>Operational Pulse</Text>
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

            {pulseData ? (
              <TelemetryTrace 
                points={pulseData.points} 
                onSliceClick={(idx) => setPulseModalOpened(true)}
                status={fleetStatus}
                windowMode={pulseWindow}
                fleetCount={deviceHealthSummary.healthy}
              />
            ) : (
              <Group justify="center" h={200}><Loader size="sm" color="olive" /></Group>
            )}
          </Card>

          {/* SYSTEM ASSETS */}
          <Card 
            radius="lg" 
            p="lg" 
            className={`${classes.glassCard} ${classes.auraBox} ${classes.pulseAura}`}
          >
            <Group justify="space-between" mb="md">
              <Text fw={900} fz="lg" style={{ letterSpacing: '-0.5px', fontFamily: 'var(--mantine-font-family)' }}>System Assets</Text>
              <Button component={Link} to="/devices" size="xs" variant="subtle" color="olive">
                View Fleet
              </Button>
            </Group>
            
            <SimpleGrid cols={2} spacing="md">
              <Box p="md" style={{ border: '1px solid var(--mantine-color-gray-2)', borderRadius: 12, background: 'white' }}>
                <Group gap="md">
                  <IconDeviceDesktop size={24} color="var(--mantine-color-olive-6)" stroke={2.5} />
                  <Stack gap={0}>
                    <Text fw={900} fz="24" lh={1.1} style={{ letterSpacing: '-1px', fontFamily: 'var(--mantine-font-family)' }}>{deviceHealthSummary.total}</Text>
                    <Text fz={10} c="gray.6" fw={800} tt="uppercase" style={{ letterSpacing: '0.5px', fontFamily: 'var(--mantine-font-family)' }}>Endpoints</Text>
                  </Stack>
                </Group>
              </Box>
              <Box p="md" style={{ border: '1px solid var(--mantine-color-gray-2)', borderRadius: 12, background: 'white' }}>
                <Group gap="md">
                  <IconActivity size={24} color="var(--mantine-color-olive-6)" stroke={2.5} />
                  <Stack gap={0}>
                    <Text fw={900} fz="24" lh={1.1} style={{ letterSpacing: '-1px', fontFamily: 'var(--mantine-font-family)' }}>{runs.length}</Text>
                    <Text fz={10} c="gray.6" fw={800} tt="uppercase" style={{ letterSpacing: '0.5px', fontFamily: 'var(--mantine-font-family)' }}>Total Runs</Text>
                  </Stack>
                </Group>
              </Box>
            </SimpleGrid>
          </Card>
        </Stack>
      </SimpleGrid>

      {/* FLOATING COMMAND DOCK */}
      <EqualizerRibbon 
        runs={runRows} 
        onRunClick={(id) => setSelectedRunId(id)} 
        deviceNameById={deviceNameById}
      />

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
          navigate(buildIncidentCenterHref({ source: 'dashboard-pulse', window: pulseWindow, status: 'active', tab: 'triage' }))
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
