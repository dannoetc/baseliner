import { Box, Text, useMantineColorScheme } from '@mantine/core'
import {
  BarController,
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  type ChartData,
  type ChartOptions,
  Filler,
  LineController,
  LineElement,
  LinearScale,
  PointElement,
  Tooltip,
} from 'chart.js'
import { useMemo } from 'react'
import { Chart as ChartComponent } from 'react-chartjs-2'
import type { DashboardPulsePoint, DashboardWindow } from '../../lib/api'
import classes from './OperationalPulseModal.module.css'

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
)

type PulseTrendChartProps = {
  points: DashboardPulsePoint[]
  window: DashboardWindow
  height?: number
  label?: string
}

const formatBucketLabel = (bucket: string, window: DashboardWindow) => {
  const date = new Date(bucket)
  if (!Number.isNaN(date.getTime())) {
    return new Intl.DateTimeFormat(undefined, {
      month: window === '7d' ? 'short' : undefined,
      day: window === '7d' ? '2-digit' : undefined,
      hour: window === '24h' ? 'numeric' : undefined,
    }).format(date)
  }
  return bucket
}

export default function PulseTrendChart({
  points,
  window,
  height = 220,
  label = 'Trend',
}: PulseTrendChartProps) {
  const hasData = points.some((point) => point.runs_total > 0 || point.runs_failed > 0 || point.devices_seen > 0)
  const { colorScheme } = useMantineColorScheme()
  const dark = colorScheme === 'dark'

  const topHeight = Math.round(height * 0.55)
  const bottomHeight = height - topHeight

  const { failData, failOptions, barData, barOptions } = useMemo(() => {
    const labels = points.map((point) => formatBucketLabel(point.bucket, window))
    const throughput = points.map((point) => point.runs_total || 0)
    const failureRate = points.map((point) =>
      point.runs_total ? Number(((point.runs_failed / point.runs_total) * 100).toFixed(1)) : 0,
    )
    const failMax = Math.max(...failureRate, 1)
    const dynamicMax = Math.ceil(failMax * 1.3)

    const failLineColor = dark ? 'rgba(248, 113, 113, 0.92)' : 'rgba(209, 49, 36, 0.92)'
    const failFillColor = dark ? 'rgba(248, 113, 113, 0.18)' : 'rgba(209, 49, 36, 0.14)'
    const failPointColor = dark ? 'rgba(15, 28, 33, 0.96)' : '#ffffff'
    const barBgColor = dark ? 'rgba(20, 184, 166, 0.28)' : 'rgba(116, 129, 92, 0.22)'
    const barBorderColor = dark ? 'rgba(20, 184, 166, 0.52)' : 'rgba(116, 129, 92, 0.48)'
    const tickColor = dark ? 'rgba(226, 242, 247, 0.64)' : 'rgba(81, 87, 81, 0.72)'
    const gridColor = dark ? 'rgba(148, 163, 184, 0.12)' : 'rgba(81, 87, 81, 0.08)'
    const tooltipBg = dark ? 'rgba(8, 31, 41, 0.94)' : 'rgba(20, 24, 22, 0.92)'

    const fD: ChartData<'line', number[], string> = {
      labels,
      datasets: [
        {
          label: 'Failure rate',
          data: failureRate,
          borderColor: failLineColor,
          backgroundColor: failFillColor,
          fill: true,
          tension: 0.36,
          borderWidth: 2,
          pointRadius: 3,
          pointHoverRadius: 4,
          pointBackgroundColor: failPointColor,
          pointBorderColor: failLineColor,
          pointBorderWidth: 2,
        },
      ],
    }

    const fO: ChartOptions<'line'> = {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: tooltipBg,
          titleFont: { weight: 700 },
          bodyFont: { weight: 600 },
          padding: 10,
          callbacks: {
            label(context) {
              return ` Failure rate: ${context.parsed.y}%`
            },
          },
        },
      },
      scales: {
        x: { display: false },
        y: {
          position: 'left',
          beginAtZero: true,
          suggestedMax: dynamicMax,
          grid: { color: gridColor },
          ticks: {
            color: tickColor,
            callback(value) {
              return `${value}%`
            },
            font: { size: 10, weight: 600 },
          },
        },
      },
    }

    const bD: ChartData<'bar', number[], string> = {
      labels,
      datasets: [
        {
          label: 'Runs',
          data: throughput,
          backgroundColor: barBgColor,
          borderColor: barBorderColor,
          borderWidth: 1,
          borderRadius: 6,
          borderSkipped: false,
        },
      ],
    }

    const bO: ChartOptions<'bar'> = {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: tooltipBg,
          titleFont: { weight: 700 },
          bodyFont: { weight: 600 },
          padding: 10,
          callbacks: {
            label(context) {
              return ` Runs: ${context.parsed.y}`
            },
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: {
            color: tickColor,
            maxRotation: 0,
            autoSkipPadding: 18,
            font: { size: 11, weight: 600 },
          },
        },
        y: {
          position: 'left',
          beginAtZero: true,
          grid: { color: gridColor },
          ticks: {
            color: tickColor,
            precision: 0,
            font: { size: 10 },
          },
        },
      },
    }

    return { failData: fD, failOptions: fO, barData: bD, barOptions: bO }
  }, [points, window, dark])

  return (
    <Box className={classes.trendWrapper}>
      <Text size="xs" fw={600} c="gray.7" mb={4}>{label}</Text>
      {hasData ? (
        <>
          <Box mb={4}>
            <Text size="xs" c="gray.5" fw={600} mb={2}>Failure rate</Text>
            <Box style={{ height: topHeight }}>
              <ChartComponent type="line" data={failData} options={failOptions} />
            </Box>
          </Box>
          <Box>
            <Text size="xs" c="gray.5" fw={600} mb={2}>Run throughput</Text>
            <Box style={{ height: bottomHeight }}>
              <ChartComponent type="bar" data={barData} options={barOptions} />
            </Box>
          </Box>
        </>
      ) : (
        <Box className={classes.trendEmpty} style={{ height }}>
          <Text size="sm" c="gray.6">
            No pulse points available yet.
          </Text>
        </Box>
      )}
    </Box>
  )
}
