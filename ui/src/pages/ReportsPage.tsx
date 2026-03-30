import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Badge,
  Button,
  Card,
  Divider,
  Group,
  Loader,
  Paper,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import {
  IconAlertTriangle,
  IconChartBar,
  IconCircleDashedCheck,
  IconDeviceDesktop,
  IconExternalLink,
  IconFileExport,
  IconHistory,
  IconServerBolt,
} from '@tabler/icons-react'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  api,
  type ComplianceReportExportListItem,
  type EndpointIssueItem,
  type OpsDriftHotspotReportItem,
  type OpsEndpointInstabilityReportItem,
  type OpsSoftwareFailureReportItem,
  type ReportPreset,
  type ReportsDashboardSummaryResponse,
} from '../lib/api'
import { loadSession } from '../lib/auth'
import classes from './ReportsPage.module.css'

type WindowDays = '7' | '30'
type ReportSlug =
  | 'ops-health'
  | 'software-failures'
  | 'drift-hotspots'
  | 'endpoint-instability'
  | 'inventory-coverage'
  | 'compliance-posture'
  | 'exports'

type ActionItem = {
  id: string
  label: string
  description: string
  to?: string
  href?: string
}

const REPORT_CHOICES: Array<{ slug: ReportSlug; label: string; icon: React.ComponentType<{ size?: number }> }> = [
  { slug: 'ops-health', label: 'Ops Health', icon: IconChartBar },
  { slug: 'software-failures', label: 'Software Failures', icon: IconServerBolt },
  { slug: 'drift-hotspots', label: 'Drift Hotspots', icon: IconAlertTriangle },
  { slug: 'endpoint-instability', label: 'Endpoint Instability', icon: IconDeviceDesktop },
  { slug: 'inventory-coverage', label: 'Inventory & Coverage', icon: IconCircleDashedCheck },
  { slug: 'compliance-posture', label: 'Compliance Posture', icon: IconHistory },
  { slug: 'exports', label: 'Exports', icon: IconFileExport },
]

function pct(value: number) {
  return `${Number.isFinite(value) ? value.toFixed(1) : '0.0'}%`
}

function bucketColor(label: string) {
  const normalized = (label || '').toLowerCase()
  if (normalized.includes('expired')) return 'red'
  if (normalized.includes('7d')) return 'orange'
  if (normalized.includes('30d')) return 'yellow'
  return 'olive'
}

function formatDateTime(value?: string | null) {
  if (!value) return '—'
  const dt = new Date(value)
  if (Number.isNaN(dt.getTime())) return value
  return dt.toLocaleString()
}

function formatBytes(value?: number | null) {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / (1024 * 1024)).toFixed(1)} MB`
}

function asRecord(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {}
  return value as Record<string, unknown>
}

function readString(record: Record<string, unknown>, key: string): string {
  const raw = record[key]
  return typeof raw === 'string' ? raw : ''
}

function readNumber(record: Record<string, unknown>, key: string): number | null {
  const raw = record[key]
  if (typeof raw === 'number' && Number.isFinite(raw)) return raw
  if (typeof raw === 'string' && raw.trim()) {
    const parsed = Number(raw)
    if (Number.isFinite(parsed)) return parsed
  }
  return null
}

function includesSearch(searchNeedle: string, ...values: Array<string | number | null | undefined>) {
  if (!searchNeedle) return true
  return values.some((value) => String(value ?? '').toLowerCase().includes(searchNeedle))
}

function summarizeFilters(filters: Record<string, unknown> | undefined) {
  if (!filters) return '—'
  const fragments: string[] = []
  const reportSlug = readString(filters, 'report_slug')
  const framework = readString(filters, 'framework')
  const severity = readString(filters, 'severity')
  const windowDays = readNumber(filters, 'window_days')
  if (reportSlug) fragments.push(reportSlug)
  if (framework) fragments.push(framework)
  if (severity) fragments.push(severity)
  if (windowDays) fragments.push(`${windowDays}d`)
  return fragments.length ? fragments.join(' • ') : 'Custom filters'
}

export default function ReportsPage() {
  const qc = useQueryClient()
  const session = loadSession()
  const tenantId = session?.tenantId || ''

  const [activeReport, setActiveReport] = useState<ReportSlug>('ops-health')
  const [baselinePackId, setBaselinePackId] = useState<string>('')
  const [framework, setFramework] = useState<string | null>(null)
  const [severity, setSeverity] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [windowDays, setWindowDays] = useState<WindowDays>('30')

  const [selectedSoftwareKey, setSelectedSoftwareKey] = useState('')
  const [selectedDriftKey, setSelectedDriftKey] = useState('')
  const [selectedEndpointId, setSelectedEndpointId] = useState('')
  const [selectedIssueDeviceId, setSelectedIssueDeviceId] = useState('')
  const [selectedExportId, setSelectedExportId] = useState('')

  const [selectedPresetId, setSelectedPresetId] = useState<string | null>(null)
  const [presetName, setPresetName] = useState('')
  const [presetIsDefault, setPresetIsDefault] = useState(false)

  const policiesQ = useQuery({
    queryKey: ['reports', 'policies'],
    enabled: !!tenantId,
    queryFn: () => api.listPolicies({ include_inactive: false, baseline_pack_only: true, limit: 500 }),
  })

  const baselineOptions = useMemo(
    () =>
      ((policiesQ.data?.items || []) as Array<Record<string, unknown>>).map((p) => ({
        value: String(p.id || ''),
        label: `${String(p.name || p.id || 'Baseline')} (${String(p.schema_version || '1.0')})`,
      })),
    [policiesQ.data]
  )

  const selectedBaseline = baselinePackId

  const summaryQ = useQuery({
    queryKey: ['reports', 'summary', tenantId, windowDays, selectedBaseline, framework, severity],
    enabled: !!tenantId,
    queryFn: () =>
      api.getReportsDashboardSummary(tenantId, {
        baseline_pack_id: selectedBaseline || undefined,
        window_days: Number(windowDays),
        framework: framework || undefined,
        severity: severity || undefined,
        include_exceptions: true,
      }),
  })

  const exportsQ = useQuery({
    queryKey: ['reports', 'exports', tenantId, selectedBaseline],
    enabled: !!tenantId,
    queryFn: () =>
      api.listComplianceReportExports(tenantId, {
        baseline_pack_id: selectedBaseline || undefined,
        limit: 50,
        offset: 0,
      }),
  })

  const presetsQ = useQuery({
    queryKey: ['reports', 'presets', tenantId],
    enabled: !!tenantId,
    queryFn: () => api.listReportPresets(tenantId),
  })

  const softwareFailuresListQ = useQuery({
    queryKey: ['reports', 'ops', 'software-failures', tenantId, windowDays],
    enabled: !!tenantId && activeReport === 'software-failures',
    queryFn: () =>
      api.getOpsSoftwareFailuresReport(tenantId, {
        window_days: Number(windowDays),
        limit: 100,
        offset: 0,
      }),
  })

  const driftHotspotsListQ = useQuery({
    queryKey: ['reports', 'ops', 'drift-hotspots', tenantId, windowDays],
    enabled: !!tenantId && activeReport === 'drift-hotspots',
    queryFn: () =>
      api.getOpsDriftHotspotsReport(tenantId, {
        window_days: Number(windowDays),
        limit: 100,
        offset: 0,
      }),
  })

  const endpointInstabilityListQ = useQuery({
    queryKey: ['reports', 'ops', 'endpoint-instability', tenantId, windowDays],
    enabled: !!tenantId && activeReport === 'endpoint-instability',
    queryFn: () =>
      api.getOpsEndpointInstabilityReport(tenantId, {
        window_days: Number(windowDays),
        limit: 100,
        offset: 0,
      }),
  })

  const endpointsWithIssuesListQ = useQuery({
    queryKey: ['reports', 'inventory', 'endpoints-with-issues', tenantId, windowDays],
    enabled: !!tenantId && activeReport === 'inventory-coverage',
    queryFn: () =>
      api.getEndpointsWithIssuesReport(tenantId, {
        window_days: Number(windowDays),
        limit: 100,
        offset: 0,
      }),
  })

  const reportsSummary = summaryQ.data as ReportsDashboardSummaryResponse | undefined
  const softwareFailuresSource =
    activeReport === 'software-failures' ? softwareFailuresListQ.data : reportsSummary?.software_failures
  const driftHotspotsSource =
    activeReport === 'drift-hotspots' ? driftHotspotsListQ.data : reportsSummary?.drift_hotspots
  const endpointInstabilitySource =
    activeReport === 'endpoint-instability' ? endpointInstabilityListQ.data : reportsSummary?.endpoint_instability
  const endpointsWithIssuesSource =
    activeReport === 'inventory-coverage' ? endpointsWithIssuesListQ.data : reportsSummary?.endpoints_with_issues
  const softwareFailures = (softwareFailuresSource?.items || []) as OpsSoftwareFailureReportItem[]
  const driftHotspots = (driftHotspotsSource?.items || []) as OpsDriftHotspotReportItem[]
  const endpointInstability = (endpointInstabilitySource?.items || []) as OpsEndpointInstabilityReportItem[]
  const endpointsWithIssues = (endpointsWithIssuesSource?.items || []) as EndpointIssueItem[]
  const exports = (exportsQ.data?.items || []) as ComplianceReportExportListItem[]
  const inventoryCoverage = reportsSummary?.inventory_coverage
  const scorecard = reportsSummary?.scorecard
  const trend = reportsSummary?.device_posture_trend
  const waiver = reportsSummary?.waiver_aging
  const searchNeedle = search.trim().toLowerCase()

  const softwareFailuresFiltered = useMemo(
    () =>
      softwareFailures.filter((row) =>
        includesSearch(searchNeedle, row.resource_type, row.resource_id, row.failure_events, row.affected_devices)
      ),
    [softwareFailures, searchNeedle]
  )

  const driftHotspotsFiltered = useMemo(
    () =>
      driftHotspots.filter((row) =>
        includesSearch(searchNeedle, row.resource_type, row.resource_id, row.drift_events, row.affected_devices)
      ),
    [driftHotspots, searchNeedle]
  )

  const endpointInstabilityFiltered = useMemo(
    () =>
      endpointInstability.filter((row) =>
        includesSearch(
          searchNeedle,
          row.device_id,
          row.hostname,
          row.instability_score,
          row.failed_runs,
          row.remediation_failures
        )
      ),
    [endpointInstability, searchNeedle]
  )

  const endpointsWithIssuesFiltered = useMemo(
    () =>
      endpointsWithIssues.filter((row) =>
        includesSearch(
          searchNeedle,
          row.device_id,
          row.hostname,
          row.issue_score,
          row.failed_runs,
          row.drift_events
        )
      ),
    [endpointsWithIssues, searchNeedle]
  )

  const exportsFiltered = useMemo(
    () =>
      exports.filter((row) =>
        includesSearch(
          searchNeedle,
          row.export_id,
          row.status,
          summarizeFilters(asRecord(row.filters_json))
        )
      ),
    [exports, searchNeedle]
  )

  useEffect(() => {
    if (!softwareFailuresFiltered.length) {
      setSelectedSoftwareKey('')
      return
    }
    if (!softwareFailuresFiltered.some((row) => `${row.resource_type}:${row.resource_id}` === selectedSoftwareKey)) {
      setSelectedSoftwareKey(
        `${softwareFailuresFiltered[0].resource_type}:${softwareFailuresFiltered[0].resource_id}`
      )
    }
  }, [softwareFailuresFiltered, selectedSoftwareKey])

  useEffect(() => {
    if (!driftHotspotsFiltered.length) {
      setSelectedDriftKey('')
      return
    }
    if (!driftHotspotsFiltered.some((row) => `${row.resource_type}:${row.resource_id}` === selectedDriftKey)) {
      setSelectedDriftKey(`${driftHotspotsFiltered[0].resource_type}:${driftHotspotsFiltered[0].resource_id}`)
    }
  }, [driftHotspotsFiltered, selectedDriftKey])

  useEffect(() => {
    if (!endpointInstabilityFiltered.length) {
      setSelectedEndpointId('')
      return
    }
    if (!endpointInstabilityFiltered.some((row) => row.device_id === selectedEndpointId)) {
      setSelectedEndpointId(endpointInstabilityFiltered[0].device_id)
    }
  }, [endpointInstabilityFiltered, selectedEndpointId])

  useEffect(() => {
    if (!endpointsWithIssuesFiltered.length) {
      setSelectedIssueDeviceId('')
      return
    }
    if (!endpointsWithIssuesFiltered.some((row) => row.device_id === selectedIssueDeviceId)) {
      setSelectedIssueDeviceId(endpointsWithIssuesFiltered[0].device_id)
    }
  }, [endpointsWithIssuesFiltered, selectedIssueDeviceId])

  useEffect(() => {
    if (!exportsFiltered.length) {
      setSelectedExportId('')
      return
    }
    if (!exportsFiltered.some((row) => row.export_id === selectedExportId)) {
      setSelectedExportId(exportsFiltered[0].export_id)
    }
  }, [exportsFiltered, selectedExportId])

  const selectedSoftware = useMemo(
    () =>
      softwareFailuresFiltered.find((row) => `${row.resource_type}:${row.resource_id}` === selectedSoftwareKey) ||
      null,
    [softwareFailuresFiltered, selectedSoftwareKey]
  )
  const selectedDrift = useMemo(
    () => driftHotspotsFiltered.find((row) => `${row.resource_type}:${row.resource_id}` === selectedDriftKey) || null,
    [driftHotspotsFiltered, selectedDriftKey]
  )
  const selectedEndpoint = useMemo(
    () => endpointInstabilityFiltered.find((row) => row.device_id === selectedEndpointId) || null,
    [endpointInstabilityFiltered, selectedEndpointId]
  )
  const selectedIssue = useMemo(
    () => endpointsWithIssuesFiltered.find((row) => row.device_id === selectedIssueDeviceId) || null,
    [endpointsWithIssuesFiltered, selectedIssueDeviceId]
  )
  const selectedExport = useMemo(
    () => exportsFiltered.find((row) => row.export_id === selectedExportId) || null,
    [exportsFiltered, selectedExportId]
  )

  const softwareDetailsQ = useQuery({
    queryKey: [
      'reports',
      'ops',
      'software-failure-details',
      tenantId,
      windowDays,
      selectedSoftware?.resource_type,
      selectedSoftware?.resource_id,
    ],
    enabled: !!tenantId && !!selectedSoftware,
    queryFn: () =>
      api.getOpsSoftwareFailureDetailsReport(tenantId, {
        resource_type: selectedSoftware!.resource_type,
        resource_id: selectedSoftware!.resource_id,
        window_days: Number(windowDays),
        limit: 100,
        offset: 0,
      }),
  })

  const driftTrendQ = useQuery({
    queryKey: [
      'reports',
      'ops',
      'drift-trend',
      tenantId,
      windowDays,
      selectedDrift?.resource_type,
      selectedDrift?.resource_id,
    ],
    enabled: !!tenantId && !!selectedDrift,
    queryFn: () =>
      api.getOpsDriftHotspotTrendReport(tenantId, {
        resource_type: selectedDrift!.resource_type,
        resource_id: selectedDrift!.resource_id,
        window_days: Number(windowDays),
      }),
  })

  const endpointTimelineQ = useQuery({
    queryKey: ['reports', 'ops', 'endpoint-timeline', tenantId, windowDays, selectedEndpoint?.device_id],
    enabled: !!tenantId && !!selectedEndpoint,
    queryFn: () =>
      api.getOpsEndpointInstabilityTimelineReport(tenantId, {
        device_id: selectedEndpoint!.device_id,
        window_days: Number(windowDays),
        bucket: 'day',
      }),
  })

  const presetOptions = useMemo(
    () =>
      (presetsQ.data?.items || []).map((row) => ({
        value: row.preset_id,
        label: row.is_default ? `${row.name} (default)` : row.name,
      })),
    [presetsQ.data]
  )

  const selectedPreset = useMemo(
    () => (presetsQ.data?.items || []).find((row) => row.preset_id === selectedPresetId) || null,
    [presetsQ.data, selectedPresetId]
  )

  const applyFiltersFromPreset = useCallback((preset: ReportPreset) => {
    const filters = asRecord(preset.filters_json)
    const slug = readString(filters, 'report_slug') as ReportSlug
    if (REPORT_CHOICES.some((choice) => choice.slug === slug)) {
      setActiveReport(slug)
    }
    const nextWindow = readNumber(filters, 'window_days')
    if (nextWindow === 7 || nextWindow === 30) {
      setWindowDays(String(nextWindow) as WindowDays)
    }
    const nextBaseline = readString(filters, 'baseline_pack_id')
    setBaselinePackId(nextBaseline || '')
    const nextFramework = readString(filters, 'framework')
    setFramework(nextFramework || null)
    const nextSeverity = readString(filters, 'severity')
    setSeverity(nextSeverity || null)
    const nextSearch = readString(filters, 'search')
    setSearch(nextSearch)
    setPresetName(preset.name)
    setPresetIsDefault(!!preset.is_default)
  }, [])

  useEffect(() => {
    if (!selectedPreset) return
    applyFiltersFromPreset(selectedPreset)
  }, [selectedPreset, applyFiltersFromPreset])

  const currentFilterSnapshot = useMemo(
    () => ({
      report_slug: activeReport,
      window_days: Number(windowDays),
      baseline_pack_id: selectedBaseline || undefined,
      framework: framework || undefined,
      severity: severity || undefined,
      search: search || undefined,
      include_exceptions: true,
    }),
    [activeReport, windowDays, selectedBaseline, framework, severity, search]
  )

  const exportM = useMutation({
    mutationFn: async () =>
      api.createComplianceReportExport(tenantId, {
        baseline_pack_id: selectedBaseline,
        window_days: Number(windowDays),
        report_slug: activeReport,
        framework: framework || undefined,
        severity: severity || undefined,
        include_exceptions: true,
        filters_json: currentFilterSnapshot,
      }),
    onSuccess: async (result) => {
      await qc.invalidateQueries({ queryKey: ['reports', 'exports', tenantId] })
      notifications.show({
        title: 'Export ready',
        message: `Export ${result.export_id} is available for download.`,
      })
    },
    onError: (err: any) =>
      notifications.show({
        color: 'red',
        title: 'Export failed',
        message: err?.message || 'Failed to build report export.',
      }),
  })

  const createPresetM = useMutation({
    mutationFn: async () =>
      api.createReportPreset(tenantId, {
        name: presetName.trim(),
        report_slug: activeReport,
        filters_json: currentFilterSnapshot,
        is_default: presetIsDefault,
      }),
    onSuccess: async (result) => {
      setSelectedPresetId(result.preset_id)
      await qc.invalidateQueries({ queryKey: ['reports', 'presets', tenantId] })
      notifications.show({ title: 'Preset saved', message: `${result.name} is now available.` })
    },
    onError: (err: any) =>
      notifications.show({ color: 'red', title: 'Save failed', message: err?.message || 'Unable to save preset.' }),
  })

  const updatePresetM = useMutation({
    mutationFn: async () => {
      if (!selectedPresetId) throw new Error('Select a preset first.')
      return api.updateReportPreset(tenantId, selectedPresetId, {
        name: presetName.trim() || undefined,
        report_slug: activeReport,
        filters_json: currentFilterSnapshot,
        is_default: presetIsDefault,
      })
    },
    onSuccess: async (result) => {
      await qc.invalidateQueries({ queryKey: ['reports', 'presets', tenantId] })
      notifications.show({ title: 'Preset updated', message: `${result.name} updated.` })
    },
    onError: (err: any) =>
      notifications.show({ color: 'red', title: 'Update failed', message: err?.message || 'Unable to update preset.' }),
  })

  const deletePresetM = useMutation({
    mutationFn: async () => {
      if (!selectedPresetId) throw new Error('Select a preset first.')
      return api.deleteReportPreset(tenantId, selectedPresetId)
    },
    onSuccess: async () => {
      setSelectedPresetId(null)
      setPresetName('')
      setPresetIsDefault(false)
      await qc.invalidateQueries({ queryKey: ['reports', 'presets', tenantId] })
      notifications.show({ title: 'Preset deleted', message: 'Preset removed.' })
    },
    onError: (err: any) =>
      notifications.show({ color: 'red', title: 'Delete failed', message: err?.message || 'Unable to delete preset.' }),
  })

  const navCounts: Record<ReportSlug, number> = {
    'ops-health':
      (reportsSummary?.software_failures.total || 0) +
      (reportsSummary?.drift_hotspots.total || 0) +
      (reportsSummary?.endpoint_instability.total || 0),
    'software-failures': reportsSummary?.software_failures.total || 0,
    'drift-hotspots': reportsSummary?.drift_hotspots.total || 0,
    'endpoint-instability': reportsSummary?.endpoint_instability.total || 0,
    'inventory-coverage': reportsSummary?.endpoints_with_issues.total || 0,
    'compliance-posture': scorecard?.controls_noncompliant || 0,
    exports: exportsQ.data?.total || 0,
  }

  const actionItems = useMemo<ActionItem[]>(() => {
    const items: ActionItem[] = [
      {
        id: 'open-incident-center',
        label: 'Open Incident Center',
        description: 'Pivot into incident triage with current context.',
        to: '/incident-center',
      },
      {
        id: 'open-failed-runs',
        label: 'Open Failed Runs',
        description: 'Review recent failed or partial runs.',
        to: '/logs?tab=runs&run_status=failed&run_time_range=24h',
      },
    ]

    if (selectedEndpoint) {
      items.unshift({
        id: 'endpoint-device',
        label: 'Open Endpoint Device',
        description: selectedEndpoint.hostname || selectedEndpoint.device_id,
        to: `/devices/${selectedEndpoint.device_id}`,
      })
    } else if (selectedIssue) {
      items.unshift({
        id: 'issue-device',
        label: 'Open Frequent-Issue Device',
        description: selectedIssue.hostname || selectedIssue.device_id,
        to: `/devices/${selectedIssue.device_id}`,
      })
    }

    if (selectedExport && selectedExport.status === 'completed') {
      items.unshift({
        id: 'download-export',
        label: 'Download Selected Export',
        description: summarizeFilters(asRecord(selectedExport.filters_json)),
        href: api.getComplianceReportExportDownloadPath(tenantId, selectedExport.export_id),
      })
    }

    return items
  }, [selectedEndpoint, selectedIssue, selectedExport, tenantId])

  const reportLoading =
    summaryQ.isLoading ||
    softwareFailuresListQ.isLoading ||
    driftHotspotsListQ.isLoading ||
    endpointInstabilityListQ.isLoading ||
    endpointsWithIssuesListQ.isLoading

  const renderOpsHealth = () => (
    <Stack gap="md">
      <div className={classes.metricGrid}>
        <Paper className={classes.metricTile}>
          <Text size="xs" c="dimmed">Software failures</Text>
          <div className={classes.metricValue}>{reportsSummary?.software_failures.total || 0}</div>
        </Paper>
        <Paper className={classes.metricTile}>
          <Text size="xs" c="dimmed">Drift hotspots</Text>
          <div className={classes.metricValue}>{reportsSummary?.drift_hotspots.total || 0}</div>
        </Paper>
        <Paper className={classes.metricTile}>
          <Text size="xs" c="dimmed">Unstable endpoints</Text>
          <div className={classes.metricValue}>{reportsSummary?.endpoint_instability.total || 0}</div>
        </Paper>
        <Paper className={classes.metricTile}>
          <Text size="xs" c="dimmed">Stale devices</Text>
          <div className={classes.metricValue}>{inventoryCoverage?.stale_devices || 0}</div>
        </Paper>
      </div>

      <Card withBorder radius="lg" className={classes.panelCard}>
        <div className={classes.panelHeader}>
          <Group justify="space-between">
            <Text fw={700}>Top endpoints with repeated issues</Text>
            <Badge variant="light">{reportsSummary?.endpoints_with_issues.total || 0}</Badge>
          </Group>
        </div>
        <div className={classes.panelBody}>
          <Table withTableBorder highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Endpoint</Table.Th>
                <Table.Th>Issue score</Table.Th>
                <Table.Th>Failed runs</Table.Th>
                <Table.Th>Drift</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {endpointsWithIssuesFiltered.slice(0, 10).map((row) => (
                <Table.Tr
                  key={row.device_id}
                  className={`${classes.selectableRow} ${selectedIssueDeviceId === row.device_id ? classes.selectableRowActive : ''}`}
                  onClick={() => {
                    setSelectedIssueDeviceId(row.device_id)
                    setActiveReport('inventory-coverage')
                  }}
                >
                  <Table.Td>{row.hostname || row.device_id}</Table.Td>
                  <Table.Td>{row.issue_score}</Table.Td>
                  <Table.Td>{row.failed_runs}</Table.Td>
                  <Table.Td>{row.drift_events}</Table.Td>
                </Table.Tr>
              ))}
              {endpointsWithIssuesFiltered.length === 0 ? (
                <Table.Tr>
                  <Table.Td colSpan={4}>
                    <Text size="sm" c="dimmed">No endpoint issues found in this window.</Text>
                  </Table.Td>
                </Table.Tr>
              ) : null}
            </Table.Tbody>
          </Table>
        </div>
      </Card>
    </Stack>
  )

  const renderSoftwareFailures = () => (
    <Stack gap="md">
      <Card withBorder radius="lg" className={classes.panelCard}>
        <div className={classes.panelHeader}>
          <Group justify="space-between">
            <Text fw={700}>Software failure hotspots</Text>
            <Badge color="red" variant="light">{reportsSummary?.software_failures.total || 0}</Badge>
          </Group>
        </div>
        <div className={classes.panelBody}>
          <ScrollArea h={320}>
            <Table withTableBorder highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Resource</Table.Th>
                  <Table.Th>Failures</Table.Th>
                  <Table.Th>Devices</Table.Th>
                  <Table.Th>Last seen</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {softwareFailuresFiltered.map((row) => {
                  const rowKey = `${row.resource_type}:${row.resource_id}`
                  return (
                    <Table.Tr
                      key={rowKey}
                      className={`${classes.selectableRow} ${selectedSoftwareKey === rowKey ? classes.selectableRowActive : ''}`}
                      onClick={() => setSelectedSoftwareKey(rowKey)}
                    >
                      <Table.Td>{row.resource_id}</Table.Td>
                      <Table.Td>{row.failure_events}</Table.Td>
                      <Table.Td>{row.affected_devices}</Table.Td>
                      <Table.Td>{formatDateTime(row.last_seen_at)}</Table.Td>
                    </Table.Tr>
                  )
                })}
                {softwareFailuresFiltered.length === 0 ? (
                  <Table.Tr>
                    <Table.Td colSpan={4}>
                      <Text size="sm" c="dimmed">No software failure hotspots in this window.</Text>
                    </Table.Td>
                  </Table.Tr>
                ) : null}
              </Table.Tbody>
            </Table>
          </ScrollArea>
        </div>
      </Card>

      <div className={classes.detailsGrid}>
        <Card withBorder radius="lg" className={classes.detailsCard}>
          <Text fw={700} mb="xs">Top failure signatures</Text>
          {softwareDetailsQ.isLoading ? (
            <Group justify="center" py="md"><Loader size="sm" /></Group>
          ) : (
            <Stack gap="xs">
              {(softwareDetailsQ.data?.top_errors || []).map((row) => (
                <Group key={row.error_signature} justify="space-between">
                  <Text size="sm" lineClamp={2}>{row.error_signature}</Text>
                  <Badge variant="light" color="orange">{row.count}</Badge>
                </Group>
              ))}
              {(softwareDetailsQ.data?.top_errors || []).length === 0 ? (
                <Text size="sm" c="dimmed">No failure signatures available.</Text>
              ) : null}
            </Stack>
          )}
        </Card>

        <Card withBorder radius="lg" className={classes.detailsCard}>
          <Text fw={700} mb="xs">Recent failed attempts</Text>
          <ScrollArea h={220}>
            <Stack gap="xs">
              {(softwareDetailsQ.data?.items || []).map((row) => (
                <Card key={`${row.run_id}-${row.device_id}`} withBorder radius="md" p="xs">
                  <Group justify="space-between" align="flex-start">
                    <Stack gap={2}>
                      <Text size="sm" fw={600}>{row.hostname || row.device_id}</Text>
                      <Text size="xs" c="dimmed">{row.failed_step} step • {formatDateTime(row.started_at)}</Text>
                    </Stack>
                    <Button
                      size="compact-xs"
                      variant="subtle"
                      component={Link}
                      to={`/logs?tab=runs&runId=${encodeURIComponent(row.run_id)}`}
                      rightSection={<IconExternalLink size={12} />}
                    >
                      Run
                    </Button>
                  </Group>
                </Card>
              ))}
              {(softwareDetailsQ.data?.items || []).length === 0 ? (
                <Text size="sm" c="dimmed">No failed attempts to show.</Text>
              ) : null}
            </Stack>
          </ScrollArea>
        </Card>
      </div>
    </Stack>
  )

  const renderDriftHotspots = () => {
    const trendPoints = driftTrendQ.data?.points || []
    const maxValue = Math.max(...trendPoints.map((point) => point.drift_events), 1)

    return (
      <Stack gap="md">
        <Card withBorder radius="lg" className={classes.panelCard}>
          <div className={classes.panelHeader}>
            <Group justify="space-between">
              <Text fw={700}>Drift hotspot board</Text>
              <Badge color="orange" variant="light">{reportsSummary?.drift_hotspots.total || 0}</Badge>
            </Group>
          </div>
          <div className={classes.panelBody}>
            <ScrollArea h={320}>
              <Table withTableBorder highlightOnHover>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Resource</Table.Th>
                    <Table.Th>Events</Table.Th>
                    <Table.Th>Devices</Table.Th>
                    <Table.Th>Last seen</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {driftHotspotsFiltered.map((row) => {
                    const rowKey = `${row.resource_type}:${row.resource_id}`
                    return (
                      <Table.Tr
                        key={rowKey}
                        className={`${classes.selectableRow} ${selectedDriftKey === rowKey ? classes.selectableRowActive : ''}`}
                        onClick={() => setSelectedDriftKey(rowKey)}
                      >
                        <Table.Td>{row.resource_id}</Table.Td>
                        <Table.Td>{row.drift_events}</Table.Td>
                        <Table.Td>{row.affected_devices}</Table.Td>
                        <Table.Td>{formatDateTime(row.last_seen_at)}</Table.Td>
                      </Table.Tr>
                    )
                  })}
                  {driftHotspotsFiltered.length === 0 ? (
                    <Table.Tr>
                      <Table.Td colSpan={4}>
                        <Text size="sm" c="dimmed">No drift hotspots in this window.</Text>
                      </Table.Td>
                    </Table.Tr>
                  ) : null}
                </Table.Tbody>
              </Table>
            </ScrollArea>
          </div>
        </Card>

        <Card withBorder radius="lg" className={classes.panelCard}>
          <Text fw={700} mb="xs">Drift trend for selected hotspot</Text>
          {driftTrendQ.isLoading ? (
            <Group justify="center" py="md"><Loader size="sm" /></Group>
          ) : (
            <div className={classes.miniTrend}>
              {trendPoints.slice(-14).map((point) => {
                const widthRatio = point.drift_events > 0 ? point.drift_events / maxValue : 0.02
                return (
                  <div key={point.date} className={classes.miniTrendRow}>
                    <Text size="xs" c="dimmed">{point.date}</Text>
                    <div className={classes.miniTrack}>
                      <div className={classes.miniFill} style={{ transform: `scaleX(${widthRatio})` }} />
                    </div>
                    <Text size="xs" ta="right">{point.drift_events}</Text>
                  </div>
                )
              })}
              {trendPoints.length === 0 ? (
                <Text size="sm" c="dimmed">No trend data for this hotspot.</Text>
              ) : null}
            </div>
          )}
        </Card>
      </Stack>
    )
  }

  const renderEndpointInstability = () => (
    <Stack gap="md">
      <Card withBorder radius="lg" className={classes.panelCard}>
        <div className={classes.panelHeader}>
          <Group justify="space-between">
            <Text fw={700}>Endpoint instability rankings</Text>
            <Badge color="orange" variant="light">{reportsSummary?.endpoint_instability.total || 0}</Badge>
          </Group>
        </div>
        <div className={classes.panelBody}>
          <ScrollArea h={320}>
            <Table withTableBorder highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Endpoint</Table.Th>
                  <Table.Th>Score</Table.Th>
                  <Table.Th>Failed runs</Table.Th>
                  <Table.Th>Remediation fails</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {endpointInstabilityFiltered.map((row) => (
                  <Table.Tr
                    key={row.device_id}
                    className={`${classes.selectableRow} ${selectedEndpointId === row.device_id ? classes.selectableRowActive : ''}`}
                    onClick={() => setSelectedEndpointId(row.device_id)}
                  >
                    <Table.Td>{row.hostname || row.device_id}</Table.Td>
                    <Table.Td>{row.instability_score}</Table.Td>
                    <Table.Td>{row.failed_runs}</Table.Td>
                    <Table.Td>{row.remediation_failures}</Table.Td>
                  </Table.Tr>
                ))}
                {endpointInstabilityFiltered.length === 0 ? (
                  <Table.Tr>
                    <Table.Td colSpan={4}>
                      <Text size="sm" c="dimmed">No unstable endpoints in this window.</Text>
                    </Table.Td>
                  </Table.Tr>
                ) : null}
              </Table.Tbody>
            </Table>
          </ScrollArea>
        </div>
      </Card>

      <Card withBorder radius="lg" className={classes.panelCard}>
        <Text fw={700} mb="xs">Selected endpoint timeline</Text>
        {endpointTimelineQ.isLoading ? (
          <Group justify="center" py="md"><Loader size="sm" /></Group>
        ) : (
          <Table withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Period</Table.Th>
                <Table.Th>Score</Table.Th>
                <Table.Th>Failed runs</Table.Th>
                <Table.Th>Drift</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {(endpointTimelineQ.data?.points || []).slice(-14).map((point) => (
                <Table.Tr key={point.period_start}>
                  <Table.Td>{point.period_start}</Table.Td>
                  <Table.Td>{point.instability_score}</Table.Td>
                  <Table.Td>{point.failed_runs}</Table.Td>
                  <Table.Td>{point.drift_events}</Table.Td>
                </Table.Tr>
              ))}
              {(endpointTimelineQ.data?.points || []).length === 0 ? (
                <Table.Tr>
                  <Table.Td colSpan={4}>
                    <Text size="sm" c="dimmed">No timeline data available.</Text>
                  </Table.Td>
                </Table.Tr>
              ) : null}
            </Table.Tbody>
          </Table>
        )}
      </Card>
    </Stack>
  )

  const renderInventoryCoverage = () => (
    <Stack gap="md">
      <div className={classes.metricGrid}>
        <Paper className={classes.metricTile}>
          <Text size="xs" c="dimmed">Managed devices</Text>
          <div className={classes.metricValue}>{inventoryCoverage?.managed_devices || 0}</div>
        </Paper>
        <Paper className={classes.metricTile}>
          <Text size="xs" c="dimmed">Stale devices</Text>
          <div className={classes.metricValue}>{inventoryCoverage?.stale_devices || 0}</div>
        </Paper>
        <Paper className={classes.metricTile}>
          <Text size="xs" c="dimmed">External assets</Text>
          <div className={classes.metricValue}>{inventoryCoverage?.external_device_assets || 0}</div>
        </Paper>
        <Paper className={classes.metricTile}>
          <Text size="xs" c="dimmed">Unmanaged estimate</Text>
          <div className={classes.metricValue}>{inventoryCoverage?.unmanaged_estimate || 0}</div>
        </Paper>
      </div>

      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
        <Card withBorder radius="lg" className={classes.panelCard}>
          <Text fw={700} mb="xs">OS distribution</Text>
          <Stack gap="xs">
            {(inventoryCoverage?.by_os || []).map((row) => (
              <Group key={row.key} justify="space-between">
                <Text size="sm">{row.key}</Text>
                <Badge variant="light">{row.count}</Badge>
              </Group>
            ))}
            {(inventoryCoverage?.by_os || []).length === 0 ? (
              <Text size="sm" c="dimmed">No OS distribution data.</Text>
            ) : null}
          </Stack>
        </Card>
        <Card withBorder radius="lg" className={classes.panelCard}>
          <Text fw={700} mb="xs">Agent version distribution</Text>
          <Stack gap="xs">
            {(inventoryCoverage?.by_agent_version || []).map((row) => (
              <Group key={row.key} justify="space-between">
                <Text size="sm">{row.key}</Text>
                <Badge variant="light">{row.count}</Badge>
              </Group>
            ))}
            {(inventoryCoverage?.by_agent_version || []).length === 0 ? (
              <Text size="sm" c="dimmed">No agent distribution data.</Text>
            ) : null}
          </Stack>
        </Card>
      </SimpleGrid>

      <Card withBorder radius="lg" className={classes.panelCard}>
        <div className={classes.panelHeader}>
          <Group justify="space-between">
            <Text fw={700}>Endpoints with frequent issues</Text>
            <Badge variant="light">{reportsSummary?.endpoints_with_issues.total || 0}</Badge>
          </Group>
        </div>
        <div className={classes.panelBody}>
          <Table withTableBorder highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Endpoint</Table.Th>
                <Table.Th>Issue score</Table.Th>
                <Table.Th>Failed runs</Table.Th>
                <Table.Th>Drift events</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {endpointsWithIssuesFiltered.slice(0, 20).map((row) => (
                <Table.Tr
                  key={row.device_id}
                  className={`${classes.selectableRow} ${selectedIssueDeviceId === row.device_id ? classes.selectableRowActive : ''}`}
                  onClick={() => setSelectedIssueDeviceId(row.device_id)}
                >
                  <Table.Td>{row.hostname || row.device_id}</Table.Td>
                  <Table.Td>{row.issue_score}</Table.Td>
                  <Table.Td>{row.failed_runs}</Table.Td>
                  <Table.Td>{row.drift_events}</Table.Td>
                </Table.Tr>
              ))}
              {endpointsWithIssuesFiltered.length === 0 ? (
                <Table.Tr>
                  <Table.Td colSpan={4}>
                    <Text size="sm" c="dimmed">No frequent-issue endpoints in this window.</Text>
                  </Table.Td>
                </Table.Tr>
              ) : null}
            </Table.Tbody>
          </Table>
        </div>
      </Card>
    </Stack>
  )

  const complianceLoading = summaryQ.isLoading

  const renderCompliancePosture = () => (
    <Stack gap="md">
      {!selectedBaseline ? (
        <Card withBorder radius="lg" className={classes.panelCard}>
          <Stack gap="xs">
            <Text fw={700}>Select a baseline pack to view compliance posture</Text>
            <Text size="sm" c="dimmed">
              Ops and inventory reports work without a baseline pack. Choose a pack only when you want compliance scorecards, posture trends, or waiver aging.
            </Text>
          </Stack>
        </Card>
      ) : complianceLoading ? (
        <Group justify="center" py="md"><Loader size="sm" /></Group>
      ) : (
        <>
          <div className={classes.metricGrid}>
            <Paper className={classes.metricTile}>
              <Text size="xs" c="dimmed">Control pass rate</Text>
              <div className={classes.metricValue}>{pct(scorecard?.control_pass_rate || 0)}</div>
            </Paper>
            <Paper className={classes.metricTile}>
              <Text size="xs" c="dimmed">Controls at risk</Text>
              <div className={classes.metricValue}>{scorecard?.controls_noncompliant || 0}</div>
            </Paper>
            <Paper className={classes.metricTile}>
              <Text size="xs" c="dimmed">Devices at risk</Text>
              <div className={classes.metricValue}>{scorecard?.devices_at_risk || 0}</div>
            </Paper>
            <Paper className={classes.metricTile}>
              <Text size="xs" c="dimmed">Active waivers</Text>
              <div className={classes.metricValue}>{waiver?.active_total || 0}</div>
            </Paper>
          </div>

          <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
            <Card withBorder radius="lg" className={classes.panelCard}>
              <Text fw={700} mb="xs">Device posture trend</Text>
              <ScrollArea h={280}>
                <Table withTableBorder>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Date</Table.Th>
                      <Table.Th>Compliant</Table.Th>
                      <Table.Th>At risk</Table.Th>
                      <Table.Th>Pass rate</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {(trend?.points || []).map((row) => (
                      <Table.Tr key={row.date}>
                        <Table.Td>{row.date}</Table.Td>
                        <Table.Td>{row.devices_compliant}</Table.Td>
                        <Table.Td>{row.devices_noncompliant}</Table.Td>
                        <Table.Td>{pct(row.control_pass_rate)}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            </Card>

            <Card withBorder radius="lg" className={classes.panelCard}>
              <Text fw={700} mb="xs">Waiver aging</Text>
              <Group mb="sm">
                {(waiver?.buckets || []).map((bucket) => (
                  <Badge key={bucket.bucket} color={bucketColor(bucket.bucket)} variant="light">
                    {bucket.bucket.replace('_', ' ')}: {bucket.count}
                  </Badge>
                ))}
              </Group>
              <ScrollArea h={240}>
                <Table withTableBorder>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Control</Table.Th>
                      <Table.Th>Active</Table.Th>
                      <Table.Th>Exp 7d</Table.Th>
                      <Table.Th>Expired</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {(waiver?.controls || []).map((row) => (
                      <Table.Tr key={`${row.framework}:${row.control_id}`}>
                        <Table.Td>{row.framework} / {row.control_id}</Table.Td>
                        <Table.Td>{row.active}</Table.Td>
                        <Table.Td>{row.expiring_7d}</Table.Td>
                        <Table.Td>{row.expired_open}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            </Card>
          </SimpleGrid>
        </>
      )}
    </Stack>
  )

  const renderExports = () => (
    <Stack gap="md">
      {!selectedBaseline ? (
        <Card withBorder radius="lg" className={classes.panelCard}>
          <Stack gap="xs">
            <Text fw={700}>Select a baseline pack to create compliance exports</Text>
            <Text size="sm" c="dimmed">
              You can still review existing exports across all baseline packs. Pick a pack when you want to generate a new compliance export.
            </Text>
          </Stack>
        </Card>
      ) : null}
      <Card withBorder radius="lg" className={classes.panelCard}>
        <Group justify="space-between" align="center">
          <Stack gap={2}>
            <Text fw={700}>Compliance export artifacts</Text>
            <Text size="sm" c="dimmed">
              Exports are stored in object storage and served through short-lived signed URLs.
            </Text>
          </Stack>
          <Button
            color="olive"
            loading={exportM.isPending}
            onClick={() => exportM.mutate()}
            disabled={!selectedBaseline}
          >
            Create export
          </Button>
        </Group>
      </Card>

      <Card withBorder radius="lg" className={classes.panelCard}>
        <ScrollArea h={360}>
          <Table withTableBorder highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Export ID</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th>Created</Table.Th>
                <Table.Th>Size</Table.Th>
                <Table.Th>Filters</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {exportsFiltered.map((item) => (
                <Table.Tr
                  key={item.export_id}
                  className={`${classes.selectableRow} ${selectedExportId === item.export_id ? classes.selectableRowActive : ''}`}
                  onClick={() => setSelectedExportId(item.export_id)}
                >
                  <Table.Td>{item.export_id}</Table.Td>
                  <Table.Td>
                    <Badge
                      color={
                        item.status === 'completed'
                          ? 'olive'
                          : item.status === 'failed'
                            ? 'red'
                            : item.status === 'running'
                              ? 'orange'
                              : 'gray'
                      }
                      variant="light"
                    >
                      {item.status}
                    </Badge>
                  </Table.Td>
                  <Table.Td>{formatDateTime(item.created_at)}</Table.Td>
                  <Table.Td>{formatBytes(item.file_size_bytes)}</Table.Td>
                  <Table.Td>
                    <Text className={classes.filterText}>{summarizeFilters(asRecord(item.filters_json))}</Text>
                  </Table.Td>
                  <Table.Td>
                    {item.status === 'completed' ? (
                      <Button
                        size="xs"
                        variant="light"
                        component="a"
                        href={api.getComplianceReportExportDownloadPath(tenantId, item.export_id)}
                      >
                        Download
                      </Button>
                    ) : (
                      <Text size="xs" c="dimmed">Waiting</Text>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
              {exportsFiltered.length === 0 ? (
                <Table.Tr>
                  <Table.Td colSpan={6}>
                    <Text size="sm" c="dimmed">No exports generated yet.</Text>
                  </Table.Td>
                </Table.Tr>
              ) : null}
            </Table.Tbody>
          </Table>
        </ScrollArea>
      </Card>
    </Stack>
  )

  const renderCanvas = () => {
    if (reportLoading && activeReport !== 'compliance-posture' && activeReport !== 'exports') {
      return (
        <Group justify="center" py="xl">
          <Loader />
        </Group>
      )
    }
    switch (activeReport) {
      case 'software-failures':
        return renderSoftwareFailures()
      case 'drift-hotspots':
        return renderDriftHotspots()
      case 'endpoint-instability':
        return renderEndpointInstability()
      case 'inventory-coverage':
        return renderInventoryCoverage()
      case 'compliance-posture':
        return renderCompliancePosture()
      case 'exports':
        return renderExports()
      case 'ops-health':
      default:
        return renderOpsHealth()
    }
  }

  return (
    <Stack gap="md" className={classes.pageWrap}>
      <Card withBorder radius="lg" className={classes.heroCard}>
        <Group justify="space-between" align="center" wrap="wrap">
          <Stack gap={2}>
            <Title order={2} m={0} fz={18}>Reports</Title>
            <Text size="sm" c="dimmed">
              Operational intelligence, compliance posture, and secure export delivery from a unified workspace.
            </Text>
          </Stack>
          <Select
            label="Window"
            data={[
              { value: '7', label: 'Last 7 days' },
              { value: '30', label: 'Last 30 days' },
            ]}
            value={windowDays}
            onChange={(value) => setWindowDays((value as WindowDays) || '30')}
            w={180}
          />
        </Group>

        <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="sm" className={classes.filterGrid}>
          <Select
            label="Baseline pack"
            data={baselineOptions}
            value={selectedBaseline}
            onChange={(value) => setBaselinePackId(value || '')}
            searchable
            clearable
            placeholder="Optional for ops and inventory reports"
          />
          <Select
            label="Framework"
            clearable
            value={framework}
            onChange={setFramework}
            data={[
              { value: 'CIS-Controls-v8', label: 'CIS Controls v8' },
              { value: 'NIST-800-53', label: 'NIST 800-53' },
              { value: 'SOC2-TSC', label: 'SOC 2 TSC' },
              { value: 'PCI-DSS-4.0', label: 'PCI-DSS 4.0' },
            ]}
          />
          <Select
            label="Severity"
            clearable
            value={severity}
            onChange={setSeverity}
            data={[
              { value: 'critical', label: 'Critical' },
              { value: 'high', label: 'High' },
              { value: 'medium', label: 'Medium' },
              { value: 'low', label: 'Low' },
            ]}
          />
          <TextInput
            label="Search"
            value={search}
            onChange={(event) => setSearch(event.currentTarget.value)}
            placeholder="Resource, endpoint, control"
          />
        </SimpleGrid>

        <div className={classes.presetCard}>
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 5 }} spacing="sm">
            <Select
              label="Saved preset"
              placeholder="Select preset"
              data={presetOptions}
              value={selectedPresetId}
              onChange={(value) => setSelectedPresetId(value || null)}
              clearable
            />
            <TextInput
              label="Preset name"
              value={presetName}
              onChange={(event) => setPresetName(event.currentTarget.value)}
              placeholder="New preset name"
            />
            <Switch
              label="Default"
              checked={presetIsDefault}
              onChange={(event) => setPresetIsDefault(event.currentTarget.checked)}
              mt={28}
            />
            <Button
              mt={24}
              onClick={() => createPresetM.mutate()}
              disabled={!presetName.trim()}
              loading={createPresetM.isPending}
            >
              Save preset
            </Button>
            <Group mt={24} gap="xs" wrap="nowrap">
              <Button
                variant="light"
                onClick={() => updatePresetM.mutate()}
                disabled={!selectedPresetId}
                loading={updatePresetM.isPending}
              >
                Update
              </Button>
              <Button
                color="red"
                variant="light"
                onClick={() => deletePresetM.mutate()}
                disabled={!selectedPresetId}
                loading={deletePresetM.isPending}
              >
                Delete
              </Button>
            </Group>
          </SimpleGrid>
        </div>
      </Card>

      <div className={classes.deckGrid}>
        <Card withBorder radius="lg" className={classes.navCard}>
          <Text fw={700} mb="xs">Report Navigator</Text>
          <div className={classes.navStack}>
            {REPORT_CHOICES.map((entry) => {
              const isActive = activeReport === entry.slug
              const count = navCounts[entry.slug]
              return (
                <button
                  key={entry.slug}
                  type="button"
                  className={`${classes.navButton} ${isActive ? classes.navButtonActive : ''}`}
                  onClick={() => setActiveReport(entry.slug)}
                >
                  <div className={classes.navLabel}>
                    <Group gap={8}>
                      <entry.icon size={14} />
                      <Text size="sm" fw={600}>{entry.label}</Text>
                    </Group>
                    <Badge size="xs" variant="light">{count}</Badge>
                  </div>
                </button>
              )
            })}
          </div>
        </Card>

        <Card withBorder radius="lg" className={classes.canvasCard}>
          {renderCanvas()}
        </Card>

        <Card withBorder radius="lg" className={classes.railCard}>
          <Group justify="space-between" mb="xs">
            <Text fw={700}>Action Rail</Text>
            <Badge variant="light" color="olive">{actionItems.length}</Badge>
          </Group>

          {selectedExport ? (
            <div className={classes.actionCard}>
              <div className={classes.actionHeader}>
                <Text fw={600} size="sm">Selected export</Text>
                <Badge variant="light">{selectedExport.status}</Badge>
              </div>
              <Text size="xs" c="dimmed">{summarizeFilters(asRecord(selectedExport.filters_json))}</Text>
              <Text size="xs" c="dimmed">Created {formatDateTime(selectedExport.created_at)}</Text>
            </div>
          ) : null}

          <Divider my="sm" />

          <div className={classes.actionButtonGroup}>
            {actionItems.map((action) => {
              if (action.to) {
                return (
                  <Button
                    key={action.id}
                    component={Link}
                    to={action.to}
                    variant="light"
                    justify="space-between"
                    rightSection={<IconExternalLink size={12} />}
                  >
                    {action.label}
                  </Button>
                )
              }
              if (action.href) {
                return (
                  <Button
                    key={action.id}
                    component="a"
                    href={action.href}
                    variant="light"
                    justify="space-between"
                    rightSection={<IconExternalLink size={12} />}
                  >
                    {action.label}
                  </Button>
                )
              }
              return null
            })}
          </div>

          <Divider my="sm" />

          <Stack gap={4}>
            <Text size="xs" c="dimmed">Report context</Text>
            <Group gap={6} wrap="wrap">
              <Badge variant="light" color="gray">{activeReport}</Badge>
              <Badge variant="light" color="gray">{windowDays}d</Badge>
              {framework ? <Badge variant="light" color="gray">{framework}</Badge> : null}
              {severity ? <Badge variant="light" color="gray">{severity}</Badge> : null}
            </Group>
          </Stack>
        </Card>
      </div>
    </Stack>
  )
}
