import { Box, Text } from '@mantine/core'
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
  title?: string
  caption?: string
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
  title = 'Pulse pattern',
  caption = 'Failure rate versus run throughput across the selected window.',
}: PulseTrendChartProps) {
  const hasData = points.some((point) => point.runs_total > 0 || point.runs_failed > 0 || point.devices_seen > 0)

  const chart = useMemo(() => {
    const labels = points.map((point) => formatBucketLabel(point.bucket, window))
    const throughput = points.map((point) => point.runs_total || 0)
    const failureRate = points.map((point) =>
      point.runs_total ? Number(((point.runs_failed / point.runs_total) * 100).toFixed(1)) : 0,
    )

    const data: ChartData<'bar' | 'line', number[], string> = {
      labels,
      datasets: [
        {
          type: 'bar',
          label: 'Runs',
          data: throughput,
          backgroundColor: 'rgba(116, 129, 92, 0.22)',
          borderColor: 'rgba(116, 129, 92, 0.48)',
          borderWidth: 1,
          borderRadius: 8,
          borderSkipped: false,
          yAxisID: 'yRuns',
        },
        {
          type: 'line',
          label: 'Failure rate',
          data: failureRate,
          yAxisID: 'yRate',
          borderColor: 'rgba(209, 49, 36, 0.92)',
          backgroundColor: 'rgba(209, 49, 36, 0.14)',
          fill: true,
          tension: 0.36,
          borderWidth: 2,
          pointRadius: 3,
          pointHoverRadius: 3,
          pointBackgroundColor: '#ffffff',
          pointBorderColor: 'rgba(209, 49, 36, 0.92)',
          pointBorderWidth: 2,
        },
      ],
    }

    const options: ChartOptions<'bar' | 'line'> = {
      responsive: true,
      maintainAspectRatio: false,
      interaction: {
        mode: 'index',
        intersect: false,
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: 'rgba(20, 24, 22, 0.92)',
          titleFont: { weight: 700 },
          bodyFont: { weight: 600 },
          padding: 10,
          callbacks: {
            label(context) {
              if (context.dataset.label === 'Failure rate') {
                return ` Failure rate: ${context.parsed.y}%`
              }
              return ` Runs: ${context.parsed.y}`
            },
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: {
            color: 'rgba(81, 87, 81, 0.72)',
            maxRotation: 0,
            autoSkipPadding: 18,
            font: { size: 11, weight: 600 },
          },
        },
        yRuns: {
          position: 'left',
          beginAtZero: true,
          grid: {
            color: 'rgba(81, 87, 81, 0.08)',
          },
          ticks: {
            color: 'rgba(81, 87, 81, 0.64)',
            precision: 0,
            font: { size: 10 },
          },
        },
        yRate: {
          position: 'right',
          beginAtZero: true,
          suggestedMax: 100,
          grid: {
            display: false,
          },
          ticks: {
            color: 'rgba(209, 49, 36, 0.72)',
            callback(value) {
              return `${value}%`
            },
            font: { size: 10, weight: 600 },
          },
        },
      },
    }

    return { data, options }
  }, [points, window])

  return (
    <Box
      style={{
        border: '1px solid rgba(81, 87, 81, 0.1)',
        borderRadius: 16,
        padding: '0.88rem 0.92rem 0.72rem',
        background:
          'linear-gradient(180deg, rgba(255,255,255,0.98) 0%, rgba(248,247,247,0.95) 100%)',
      }}
    >
      <Text size="sm" fw={700} c="gray.8">
        {title}
      </Text>
      <Text size="xs" c="gray.6" mb="sm">
        {caption}
      </Text>
      {hasData ? (
        <Box style={{ height }}>
          <ChartComponent type="bar" data={chart.data} options={chart.options} />
        </Box>
      ) : (
        <Box
          style={{
            height,
            display: 'grid',
            placeItems: 'center',
            borderRadius: 12,
            background: 'rgba(248, 247, 247, 0.82)',
            border: '1px dashed rgba(81, 87, 81, 0.14)',
          }}
        >
          <Text size="sm" c="gray.6">
            No pulse points available yet.
          </Text>
        </Box>
      )}
    </Box>
  )
}
