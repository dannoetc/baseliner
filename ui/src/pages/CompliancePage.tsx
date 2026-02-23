import { useEffect, useMemo, useState } from 'react'
import {
  ActionIcon,
  Anchor,
  Badge,
  Button,
  Card,
  Divider,
  Group,
  Paper,
  Modal,
  ScrollArea,
  Select,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { notifications } from '@mantine/notifications'
import { IconCopy, IconExternalLink } from '@tabler/icons-react'
import { api, fetchAllDevicesPaged } from '../lib/api'
import { getLogs } from '../api/logs'
import { loadSession } from '../lib/auth'
import { enqueueDeviceCommand } from '../lib/adminApi'
import { listAuditEvents } from '../lib/adminApi'

function pct(n: number, d: number) {
  if (!d) return '0%'
  return `${Math.round((n / d) * 100)}%`
}

function severityColor(value: string) {
  const v = String(value || '').toLowerCase()
  if (v === 'critical') return 'red'
  if (v === 'high') return 'orange'
  if (v === 'medium') return 'yellow'
  return 'blue'
}

const CLOSURE_STAGES = ['detected', 'policy_mapped', 'targeted', 'enforced', 'validated', 'evidenced'] as const

function closureLabel(value: string) {
  return String(value || '')
    .split('_')
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')
}

function closureColor(value: string) {
  const v = String(value || '').toLowerCase()
  if (v === 'evidenced') return 'green'
  if (v === 'validated') return 'teal'
  if (v === 'enforced') return 'blue'
  if (v === 'targeted') return 'yellow'
  if (v === 'policy_mapped') return 'grape'
  return 'gray'
}

export default function CompliancePage() {
  const session = loadSession()
  const tenantId = session?.tenantId || ''
  const qc = useQueryClient()
  const [baselinePackId, setBaselinePackId] = useState<string>('')
  const [framework, setFramework] = useState<string | null>(null)
  const [severity, setSeverity] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [selectedControl, setSelectedControl] = useState<{ framework: string; control_id: string; title: string } | null>(null)
  const [exceptionOpen, setExceptionOpen] = useState(false)
  const [scopeDeviceId, setScopeDeviceId] = useState('')
  const [reason, setReason] = useState('')
  const [exportOpen, setExportOpen] = useState(false)
  const [exportMonth, setExportMonth] = useState(() => new Date().toISOString().slice(0, 7))
  const [exportJobId, setExportJobId] = useState<string | null>(null)
  const [exportComplianceJobId, setExportComplianceJobId] = useState<string | null>(null)
  const [lastSnapshotJobId, setLastSnapshotJobId] = useState<string | null>(null)
  const [resolvingEvidenceId, setResolvingEvidenceId] = useState<string | null>(null)
  const [remediationAuditByControl, setRemediationAuditByControl] = useState<
    Record<
      string,
      { queuedAt: string; deviceIds: string[]; commandIds: string[]; commandType: string }
    >
  >({})

  const policiesQ = useQuery({
    queryKey: ['policies', 'compliance'],
    queryFn: () =>
      api.listPolicies({ include_inactive: false, baseline_pack_only: true, limit: 500 }),
    enabled: !!tenantId,
  })

  const policyOptions = useMemo(
    () =>
      ((policiesQ.data?.items ?? []) as any[]).map((p) => ({
        value: String(p.id),
        label: `${p.name} (${p.schema_version || '1.0'})`,
      })),
    [policiesQ.data]
  )

  const selectedPack = baselinePackId || policyOptions[0]?.value || ''
  const selectedPackLabel = useMemo(
    () => policyOptions.find((x) => x.value === selectedPack)?.label || selectedPack || '—',
    [policyOptions, selectedPack]
  )

  const baselinePolicyQ = useQuery({
    queryKey: ['policy', 'compliance', selectedPack],
    enabled: !!tenantId && !!selectedPack,
    queryFn: () => api.getPolicy(selectedPack),
  })

  const snapshotQ = useQuery({
    queryKey: ['compliance', 'snapshot', tenantId, selectedPack, framework, severity],
    enabled: !!tenantId && !!selectedPack,
    queryFn: () =>
      api.getComplianceSnapshot(tenantId, selectedPack, {
        level: 'both',
        include_exceptions: true,
        framework: framework || undefined,
        severity: severity || undefined,
        per_page: 200,
      }),
  })

  const jobsQ = useQuery({
    queryKey: ['compliance', 'jobs', tenantId],
    enabled: !!tenantId,
    queryFn: () => api.listComplianceJobs(tenantId, { limit: 20, offset: 0 }),
    refetchInterval: 5000,
  })

  const exceptionsQ = useQuery({
    queryKey: ['compliance', 'exceptions', tenantId, selectedPack],
    enabled: !!tenantId && !!selectedPack,
    queryFn: () => api.listComplianceExceptions(tenantId, selectedPack, { limit: 200, offset: 0 }),
  })

  const exportJobQ = useQuery({
    queryKey: ['compliance', 'job', tenantId, exportComplianceJobId],
    enabled: !!tenantId && !!exportComplianceJobId,
    refetchInterval: (q) =>
      q.state.data?.status === 'completed' || q.state.data?.status === 'failed' ? false : 2000,
    queryFn: () => api.getComplianceJob(tenantId, exportComplianceJobId!),
  })

  const snapshotJobQ = useQuery({
    queryKey: ['compliance', 'job', tenantId, lastSnapshotJobId],
    enabled: !!tenantId && !!lastSnapshotJobId,
    refetchInterval: (q) =>
      q.state.data?.status === 'completed' || q.state.data?.status === 'failed' ? false : 1500,
    queryFn: () => api.getComplianceJob(tenantId, lastSnapshotJobId!),
  })

  const devicesQ = useQuery({
    queryKey: ['devices', 'name-map', tenantId],
    enabled: !!tenantId,
    staleTime: 60_000,
    queryFn: async () => fetchAllDevicesPaged(2000),
  })

  const deviceNameById = useMemo(() => {
    const map = new Map<string, string>()
    const devices = (devicesQ.data || []) as any[]
    for (const device of devices) {
      const id = String(device?.id || '').trim()
      if (!id) continue
      const label =
        String(device?.hostname || '').trim() ||
        String(device?.device_key || '').trim() ||
        String(device?.name || '').trim() ||
        id
      map.set(id, label)
    }
    return map
  }, [devicesQ.data])

  const controlMappingByKey = useMemo(() => {
    const out = new Map<
      string,
      {
        resources: Array<{ resource_id: string; resource_type: string; resource_name: string }>
      }
    >()
    const baselinePolicy = (baselinePolicyQ.data as any) || {}
    const documentValue = baselinePolicy.document || baselinePolicy?.policy?.document || {}
    const resources = Array.isArray(documentValue?.resources) ? documentValue.resources : []
    for (const resource of resources as any[]) {
      const controls = Array.isArray(resource?.controls) ? resource.controls : []
      for (const c of controls) {
        const frameworkValue = String(c?.framework || '').trim()
        const controlIdValue = String(c?.control_id || '').trim()
        if (!frameworkValue || !controlIdValue) continue
        const key = `${frameworkValue}::${controlIdValue}`
        const entry = out.get(key) || { resources: [] }
        entry.resources.push({
          resource_id: String(resource?.resource_id || resource?.id || 'resource').trim(),
          resource_type: String(resource?.type || 'resource').trim(),
          resource_name: String(resource?.name || '').trim(),
        })
        out.set(key, entry)
      }
    }
    return out
  }, [baselinePolicyQ.data])

  const filteredControls = useMemo(() => {
    const rows = snapshotQ.data?.control_summary ?? []
    const q = search.trim().toLowerCase()
    if (!q) return rows
    return rows.filter((r) =>
      [r.framework, r.control_id, r.title].some((v) => String(v || '').toLowerCase().includes(q))
    )
  }, [snapshotQ.data, search])

  const controlDevices = useMemo(() => {
    if (!selectedControl) return []
    const rows = snapshotQ.data?.device_summary ?? []
    const out: Array<{
      device_id: string
      status: string
      last_evidence_at?: string | null
      evidence_id?: string | null
      closure_stage?: string | null
      closure_blockers?: string[]
    }> = []
    for (const d of rows) {
      const hit = (d.controls || []).find(
        (c) => c.framework === selectedControl.framework && c.control_id === selectedControl.control_id
      )
      if (hit) {
        out.push({
          device_id: d.device_id,
          status: hit.status,
          last_evidence_at: hit.last_evidence_at,
          evidence_id: hit.evidence_id,
          closure_stage: hit.closure_stage || null,
          closure_blockers: Array.isArray(hit.closure_blockers) ? hit.closure_blockers : [],
        })
      }
    }
    return out
  }, [snapshotQ.data, selectedControl])

  const selectedControlMapping = useMemo(() => {
    if (!selectedControl) return { resources: [] as Array<{ resource_id: string; resource_type: string; resource_name: string }> }
    return (
      controlMappingByKey.get(`${selectedControl.framework}::${selectedControl.control_id}`) || {
        resources: [],
      }
    )
  }, [controlMappingByKey, selectedControl])

  const selectedControlRow = useMemo(() => {
    if (!selectedControl) return null
    return (snapshotQ.data?.control_summary || []).find(
      (row) =>
        row.framework === selectedControl.framework && row.control_id === selectedControl.control_id
    ) || null
  }, [snapshotQ.data?.control_summary, selectedControl])
  const selectedControlKey = selectedControl
    ? `${selectedControl.framework}::${selectedControl.control_id}`
    : null

  const remediationAuditQ = useQuery({
    queryKey: ['compliance', 'remediation-audit', tenantId, selectedControlKey],
    enabled: !!tenantId && !!selectedControlKey,
    queryFn: async () => {
      const cursorSeen = new Set<string>()
      let cursor: string | null = null
      let rounds = 0
      const out: Array<{
        id: string
        createdAt: string
        deviceId?: string
        commandId?: string
        source?: string
        controlFramework?: string
        controlId?: string
        commandType?: string
      }> = []
      while (rounds < 5) {
        const resp = await listAuditEvents(tenantId, {
          action: 'device_command.created',
          limit: 200,
          cursor,
        })
        const items = resp.items || []
        for (const event of items as any[]) {
          const context = (event.context || {}) as Record<string, any>
          out.push({
            id: String(event.id),
            createdAt: String(event.created_at || ''),
            deviceId: typeof context.device_id === 'string' ? context.device_id : undefined,
            commandId:
              typeof context.target_id === 'string'
                ? context.target_id
                : typeof event.subject === 'string'
                  ? event.subject
                  : undefined,
            source: typeof context.source === 'string' ? context.source : undefined,
            controlFramework:
              typeof context.control_framework === 'string' ? context.control_framework : undefined,
            controlId: typeof context.control_id === 'string' ? context.control_id : undefined,
            commandType: typeof context.type === 'string' ? context.type : undefined,
          })
        }
        if (!resp.next_cursor) break
        if (cursorSeen.has(resp.next_cursor)) break
        cursorSeen.add(resp.next_cursor)
        cursor = resp.next_cursor
        rounds += 1
      }
      return out
    },
    staleTime: 20_000,
  })

  const selectedRemediationAudit = useMemo(() => {
    if (!selectedControlKey) return undefined
    const [frameworkValue, controlIdValue] = selectedControlKey.split('::')
    const persisted = (remediationAuditQ.data || [])
      .filter((row) => {
      if ((row.source || '').toLowerCase() !== 'compliance_closure') return false
      if ((row.commandType || '').toLowerCase() !== 'trigger_run') return false
      return (
        String(row.controlFramework || '').toLowerCase() === frameworkValue.toLowerCase() &&
        String(row.controlId || '').toLowerCase() === controlIdValue.toLowerCase()
      )
      })
      .sort((a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime())
    const latestPersisted = persisted.length
      ? {
          queuedAt: persisted[0].createdAt,
          deviceIds: Array.from(
            new Set(persisted.map((x) => x.deviceId).filter((x): x is string => Boolean(x)))
          ),
          commandIds: Array.from(
            new Set(persisted.map((x) => x.commandId).filter((x): x is string => Boolean(x)))
          ),
          commandType: 'trigger_run',
        }
      : undefined

    const optimistic = remediationAuditByControl[selectedControlKey]
    if (!optimistic) return latestPersisted
    if (!latestPersisted) return optimistic
    return new Date(optimistic.queuedAt).getTime() >= new Date(latestPersisted.queuedAt).getTime()
      ? optimistic
      : latestPersisted
  }, [selectedControlKey, remediationAuditByControl, remediationAuditQ.data])

  const nonCompliantDeviceIds = useMemo(
    () =>
      controlDevices
        .filter((row) => String(row.status || '').toLowerCase() === 'noncompliant')
        .map((row) => row.device_id),
    [controlDevices]
  )

  const closureSummary = useMemo(() => {
    const rows = snapshotQ.data?.control_summary || []
    const total = rows.length
    const evidenced = rows.filter((r) => String(r.closure_stage || '') === 'evidenced').length
    const open = rows.filter((r) => String(r.closure_stage || '') !== 'evidenced').length
    const atRisk = rows.filter((r) => Number(r.noncompliant || 0) > 0).length
    return { total, evidenced, open, atRisk }
  }, [snapshotQ.data?.control_summary])

  const createExceptionM = useMutation({
    mutationFn: async () => {
      if (!selectedControl) throw new Error('Select a control')
      return api.createComplianceException(tenantId, selectedPack, {
        framework: selectedControl.framework,
        control_id: selectedControl.control_id,
        all_devices: !scopeDeviceId.trim(),
        device_id: scopeDeviceId.trim() || null,
        reason: reason.trim(),
        waiver_type: 'temporary',
      })
    },
    onSuccess: () => {
      notifications.show({ title: 'Exception created', message: 'Exception request was submitted.' })
      setExceptionOpen(false)
      setScopeDeviceId('')
      setReason('')
      qc.invalidateQueries({ queryKey: ['compliance', 'exceptions'] })
    },
    onError: (err: any) => notifications.show({ color: 'red', message: err?.detail?.message || err?.message || 'Failed to create exception' }),
  })

  const remediationM = useMutation({
    mutationFn: async () => {
      if (!tenantId) throw new Error('Missing tenant ID')
      if (!nonCompliantDeviceIds.length) throw new Error('No noncompliant devices for this control')
      const records: Array<{ id: string; device_id: string }> = []
      for (const deviceId of nonCompliantDeviceIds) {
        const rec = await enqueueDeviceCommand(tenantId, deviceId, {
          type: 'trigger_run',
          payload: {
            source: 'compliance_closure',
            control: selectedControl
              ? {
                  framework: selectedControl.framework,
                  control_id: selectedControl.control_id,
                }
              : undefined,
          },
        })
        records.push({ id: String(rec.id), device_id: String(rec.device_id) })
      }
      return records
    },
    onSuccess: (records) => {
      const key = selectedControl
        ? `${selectedControl.framework}::${selectedControl.control_id}`
        : null
      if (key) {
        setRemediationAuditByControl((prev) => ({
          ...prev,
          [key]: {
            queuedAt: new Date().toISOString(),
            deviceIds: records.map((r) => r.device_id),
            commandIds: records.map((r) => r.id),
            commandType: 'trigger_run',
          },
        }))
      }
      notifications.show({
        title: 'Remediation queued',
        message: `Queued trigger_run for ${records.length} device${records.length === 1 ? '' : 's'}.`,
      })
      qc.invalidateQueries({ queryKey: ['compliance', 'remediation-audit'] })
    },
    onError: (err: any) => {
      notifications.show({
        color: 'red',
        title: 'Remediation failed',
        message: err?.message || 'Unable to queue remediation runs.',
      })
    },
  })

  const approveM = useMutation({
    mutationFn: (exceptionId: string) => api.approveComplianceException(tenantId, selectedPack, exceptionId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['compliance', 'exceptions'] })
      qc.invalidateQueries({ queryKey: ['compliance', 'snapshot'] })
    },
  })

  const revokeM = useMutation({
    mutationFn: (exceptionId: string) => api.revokeComplianceException(tenantId, selectedPack, exceptionId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['compliance', 'exceptions'] })
      qc.invalidateQueries({ queryKey: ['compliance', 'snapshot'] })
    },
  })

  const createExportM = useMutation({
    mutationFn: () =>
      api.createComplianceMonthlyExportJob(tenantId, {
        baseline_pack_id: selectedPack,
        month: `${exportMonth}-01T00:00:00Z`,
        include_exceptions: true,
      }),
    onSuccess: (data) => {
      setExportComplianceJobId(data.job_id)
      qc.invalidateQueries({ queryKey: ['compliance', 'jobs'] })
      notifications.show({
        title: 'Export queued',
        message: 'Monthly export job queued. Download will be available after completion.',
      })
    },
  })

  const createSnapshotJobM = useMutation({
    mutationFn: () =>
      api.createComplianceSnapshotJob(tenantId, {
        baseline_pack_id: selectedPack,
        framework: framework || undefined,
        severity: severity || undefined,
        include_exceptions: true,
        level: 'both',
        per_page: 200,
      }),
    onSuccess: (data) => {
      setLastSnapshotJobId(data.job_id)
      qc.invalidateQueries({ queryKey: ['compliance', 'jobs'] })
      qc.invalidateQueries({ queryKey: ['compliance', 'snapshot'] })
      notifications.show({
        title: 'Snapshot queued',
        message: 'Compliance snapshot job queued.',
      })
    },
    onError: (err: any) =>
      notifications.show({
        color: 'red',
        message: err?.detail?.message || err?.message || 'Failed to run snapshot job',
      }),
  })

  const retryJobM = useMutation({
    mutationFn: (jobId: string) => api.retryComplianceJob(tenantId, jobId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['compliance', 'jobs'] })
      qc.invalidateQueries({ queryKey: ['compliance', 'snapshot'] })
    },
  })

  const downloadExport = async () => {
    if (!exportJobId) return
    const blob = await api.downloadComplianceExport(exportJobId)
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `monthly-audit-pack-${exportJobId}.zip`
    link.click()
    URL.revokeObjectURL(url)
  }

  const openEvidenceRun = async (evidenceId: string) => {
    const normalized = String(evidenceId || '').trim()
    if (!normalized) return
    setResolvingEvidenceId(normalized)
    try {
      const logs = await getLogs({ run_item_id: normalized, limit: 1 })
      const runId = logs.items?.[0]?.run_id
      if (!runId) {
        notifications.show({
          color: 'yellow',
          title: 'Run not found',
          message: 'No run log entry was found for this evidence item yet.',
        })
        return
      }
      window.open(`/logs?tab=runs&runId=${encodeURIComponent(runId)}`, '_blank', 'noopener,noreferrer')
    } catch (err: any) {
      notifications.show({
        color: 'red',
        title: 'Evidence lookup failed',
        message: err?.message || 'Could not resolve evidence to a run.',
      })
    } finally {
      setResolvingEvidenceId(null)
    }
  }

  const copyCommandId = async (commandId: string) => {
    try {
      await navigator.clipboard.writeText(commandId)
      notifications.show({ message: 'Command ID copied.' })
    } catch {
      notifications.show({ color: 'red', message: 'Failed to copy command ID.' })
    }
  }

  useEffect(() => {
    if (snapshotJobQ.data?.status !== 'completed') return
    const maybeSnapshot = snapshotJobQ.data.result_payload?.snapshot
    if (!maybeSnapshot) return
    qc.setQueryData(
      ['compliance', 'snapshot', tenantId, selectedPack, framework, severity],
      maybeSnapshot
    )
  }, [
    framework,
    qc,
    selectedPack,
    snapshotJobQ.data?.result_payload,
    snapshotJobQ.data?.status,
    tenantId,
    severity,
  ])

  useEffect(() => {
    if (exportJobQ.data?.status !== 'completed') return
    const exportId = exportJobQ.data.result_payload?.export_id
    if (!exportId) return
    setExportJobId(String(exportId))
  }, [exportJobQ.data?.result_payload, exportJobQ.data?.status])

  return (
    <Stack gap="md">
      <Card withBorder radius="lg" padding="md">
        <Group justify="space-between" mb="sm">
          <div>
            <Title order={2}>Compliance</Title>
            <Text c="dimmed" fz="sm">
              Framework-oriented control posture by baseline pack.
            </Text>
          </div>
          <Button onClick={() => setExportOpen(true)} disabled={!selectedPack}>
            Export Monthly Audit Pack
          </Button>
        </Group>

        <Group justify="space-between" mb="sm">
          <Text size="sm" c="dimmed">
            Latest snapshot job: {lastSnapshotJobId || jobsQ.data?.items?.find((j) => j.job_type === 'snapshot')?.job_id || 'none'}
          </Text>
          <Button
            variant="light"
            onClick={() => createSnapshotJobM.mutate()}
            disabled={!selectedPack || createSnapshotJobM.isPending}
          >
            Refresh Snapshot
          </Button>
        </Group>

        <Group grow mb="sm">
          <Paper withBorder radius="md" p="sm">
            <Text size="xs" c="dimmed">Open gaps</Text>
            <Text fw={700} size="lg">{closureSummary.open}</Text>
          </Paper>
          <Paper withBorder radius="md" p="sm">
            <Text size="xs" c="dimmed">Evidenced controls</Text>
            <Text fw={700} size="lg">{closureSummary.evidenced}/{closureSummary.total}</Text>
          </Paper>
          <Paper withBorder radius="md" p="sm">
            <Text size="xs" c="dimmed">Controls at risk</Text>
            <Text fw={700} size="lg">{closureSummary.atRisk}</Text>
          </Paper>
        </Group>

        <Group grow>
          <Select
            label="Baseline pack"
            data={policyOptions}
            value={selectedPack || null}
            onChange={(v) => setBaselinePackId(v || '')}
            searchable
          />
          <TextInput label="Search controls" placeholder="Framework, ID, title" value={search} onChange={(e) => setSearch(e.currentTarget.value)} />
          <Select label="Framework" data={Array.from(new Set((snapshotQ.data?.control_summary || []).map((x) => x.framework))).map((v) => ({ value: v, label: v }))} clearable value={framework} onChange={setFramework} />
          <Select
            label="Severity"
            data={['critical', 'high', 'medium', 'low'].map((v) => ({ value: v, label: v }))}
            clearable
            value={severity}
            onChange={setSeverity}
          />
        </Group>
      </Card>

      <Card withBorder radius="lg" padding="md">
        <Table striped highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Framework</Table.Th>
              <Table.Th>Control</Table.Th>
              <Table.Th>Title</Table.Th>
              <Table.Th>Severity</Table.Th>
              <Table.Th>Last evidence</Table.Th>
              <Table.Th>Devices</Table.Th>
              <Table.Th>% compliant</Table.Th>
              <Table.Th>Closure</Table.Th>
              <Table.Th>Policy mapping</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {filteredControls.map((row) => (
              <Table.Tr key={`${row.framework}:${row.control_id}`}>
                <Table.Td>{row.framework}</Table.Td>
                <Table.Td>{row.control_id}</Table.Td>
                <Table.Td>{row.title}</Table.Td>
                <Table.Td>
                  <Badge color={severityColor(row.severity)}>{row.severity}</Badge>
                </Table.Td>
                <Table.Td>{row.last_evidence_at ? new Date(row.last_evidence_at).toLocaleString() : '—'}</Table.Td>
                <Table.Td>
                  <Group gap={6}>
                    <Text size="sm" c="green">{row.compliant}</Text>
                    <Text size="sm" c="red">{row.noncompliant}</Text>
                    <Text size="sm" c="dimmed">{row.unknown}</Text>
                    {row.exceptions > 0 ? <Badge color="gray">Waived {row.exceptions}</Badge> : null}
                  </Group>
                </Table.Td>
                <Table.Td>{pct(row.compliant, row.total_devices)}</Table.Td>
                <Table.Td>
                  <Badge color={closureColor(row.closure_stage || 'detected')}>
                    {closureLabel(row.closure_stage || 'detected')}
                  </Badge>
                </Table.Td>
                <Table.Td>
                  <Badge color={controlMappingByKey.get(`${row.framework}::${row.control_id}`)?.resources.length ? 'green' : 'gray'}>
                    {controlMappingByKey.get(`${row.framework}::${row.control_id}`)?.resources.length || 0} resources
                  </Badge>
                </Table.Td>
                <Table.Td>
                  <Button
                    size="xs"
                    variant="light"
                    onClick={() => setSelectedControl({ framework: row.framework, control_id: row.control_id, title: row.title })}
                  >
                    Drilldown
                  </Button>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Card>

      <Card withBorder radius="lg" padding="md">
        <Group justify="space-between" mb="xs">
          <Title order={4}>Compliance Jobs</Title>
        </Group>
        <Table>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Job</Table.Th>
              <Table.Th>Type</Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>Started</Table.Th>
              <Table.Th>Completed</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {(jobsQ.data?.items || []).map((job) => (
              <Table.Tr key={job.job_id}>
                <Table.Td>{job.job_id}</Table.Td>
                <Table.Td>{job.job_type}</Table.Td>
                <Table.Td>
                  <Badge color={job.status === 'completed' ? 'green' : job.status === 'failed' ? 'red' : 'yellow'}>
                    {job.status}
                  </Badge>
                </Table.Td>
                <Table.Td>{job.started_at ? new Date(job.started_at).toLocaleString() : '—'}</Table.Td>
                <Table.Td>{job.completed_at ? new Date(job.completed_at).toLocaleString() : '—'}</Table.Td>
                <Table.Td>
                  {job.status === 'failed' ? (
                    <Button size="xs" variant="light" onClick={() => retryJobM.mutate(job.job_id)}>
                      Retry
                    </Button>
                  ) : null}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Card>

      <Card withBorder radius="lg" padding="md">
        <Group justify="space-between" mb="xs">
          <Title order={4}>Exceptions</Title>
        </Group>
        <Table>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Control</Table.Th>
              <Table.Th>Scope</Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>Reason</Table.Th>
              <Table.Th>Expires</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {(exceptionsQ.data?.items || []).map((e) => (
              <Table.Tr key={e.exception_id}>
                <Table.Td>{e.framework} {e.control_id}</Table.Td>
                <Table.Td>
                  {e.all_devices
                    ? 'All devices'
                    : e.device_id
                      ? `${deviceNameById.get(e.device_id) || e.device_id} (${e.device_id})`
                      : '—'}
                </Table.Td>
                <Table.Td><Badge color={e.status === 'approved' ? 'green' : e.status === 'revoked' ? 'gray' : 'yellow'}>{e.status}</Badge></Table.Td>
                <Table.Td>{e.reason}</Table.Td>
                <Table.Td>{e.expires_at ? new Date(e.expires_at).toLocaleDateString() : '—'}</Table.Td>
                <Table.Td>
                  <Group gap={6}>
                    <Button size="xs" variant="light" disabled={e.status === 'approved'} onClick={() => approveM.mutate(e.exception_id)}>Approve</Button>
                    <Button size="xs" variant="default" disabled={e.status === 'revoked'} onClick={() => revokeM.mutate(e.exception_id)}>Revoke</Button>
                  </Group>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Card>

      <Modal
        opened={!!selectedControl}
        onClose={() => setSelectedControl(null)}
        title={selectedControl ? `${selectedControl.framework} ${selectedControl.control_id} — ${selectedControl.title}` : 'Control'}
        size="86rem"
      >
        <Stack gap="md">
          <Group justify="space-between">
            <Group gap="xs">
              <Badge color={severityColor(filteredControls.find((c) => c.framework === selectedControl?.framework && c.control_id === selectedControl?.control_id)?.severity || 'low')}>
                {selectedControlRow?.severity || 'unknown'}
              </Badge>
              <Badge color="blue">{controlDevices.length} devices</Badge>
              <Badge color={closureColor(selectedControlRow?.closure_stage || 'detected')}>
                {closureLabel(selectedControlRow?.closure_stage || 'detected')}
              </Badge>
              <Badge color={selectedControlMapping.resources.length ? 'green' : 'gray'}>
                {selectedControlMapping.resources.length} mapped resources
              </Badge>
            </Group>
            <Button size="xs" onClick={() => setExceptionOpen(true)} disabled={!selectedControl}>
              Request exception
            </Button>
            <Button
              size="xs"
              variant="light"
              color="orange"
              disabled={!nonCompliantDeviceIds.length || remediationM.isPending}
              loading={remediationM.isPending}
              onClick={() => remediationM.mutate()}
            >
              Queue remediation ({nonCompliantDeviceIds.length})
            </Button>
          </Group>

          <Tabs defaultValue="device" keepMounted={false}>
            <Tabs.List>
              <Tabs.Tab value="device">Device status/evidence</Tabs.Tab>
              <Tabs.Tab value="linkage">Policy linkage</Tabs.Tab>
            </Tabs.List>

            <Tabs.Panel value="device" pt="sm">
              <Paper withBorder radius="md" p="sm" style={{ minWidth: 0 }}>
              <Text size="sm" fw={600} mb={8}>Device status and evidence</Text>
              {selectedRemediationAudit ? (
                <Paper withBorder radius="sm" p="xs" mb="xs">
                  <Group justify="space-between" align="flex-start">
                    <div>
                      <Text size="xs" c="dimmed">Last remediation queued</Text>
                      <Text size="sm" fw={600}>
                        {new Date(selectedRemediationAudit.queuedAt).toLocaleString()}
                      </Text>
                      <Text size="xs" c="dimmed">
                        {selectedRemediationAudit.deviceIds.length} device
                        {selectedRemediationAudit.deviceIds.length === 1 ? '' : 's'} · {selectedRemediationAudit.commandType}
                      </Text>
                    </div>
                    <Badge color="orange" variant="light">
                      {selectedRemediationAudit.commandIds.length} commands
                    </Badge>
                  </Group>
                  <ScrollArea h={76} mt={6}>
                    <Stack gap={4}>
                      {selectedRemediationAudit.commandIds.map((commandId) => (
                        <Group key={commandId} gap={6} wrap="nowrap">
                          <Text size="xs" style={{ wordBreak: 'break-all' }}>{commandId}</Text>
                          <ActionIcon
                            size="xs"
                            variant="subtle"
                            onClick={() => copyCommandId(commandId)}
                            aria-label="Copy command ID"
                          >
                            <IconCopy size={12} />
                          </ActionIcon>
                        </Group>
                      ))}
                    </Stack>
                  </ScrollArea>
                </Paper>
              ) : null}
              <Group gap={6} mb="xs" wrap="wrap">
                {CLOSURE_STAGES.map((stage) => (
                  <Badge key={stage} variant={stage === (selectedControlRow?.closure_stage || 'detected') ? 'filled' : 'light'} color={closureColor(stage)}>
                    {closureLabel(stage)} {selectedControlRow?.closure_counts?.[stage] || 0}
                  </Badge>
                ))}
              </Group>
              <ScrollArea h={360}>
                <Table striped highlightOnHover>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th w="26%">Device</Table.Th>
                      <Table.Th w="14%">Status</Table.Th>
                      <Table.Th w="16%">Closure</Table.Th>
                      <Table.Th w="22%">Last evidence</Table.Th>
                      <Table.Th w="22%">Evidence</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {controlDevices.map((row) => (
                      <Table.Tr key={row.device_id}>
                        <Table.Td style={{ maxWidth: 320 }}>
                          <Stack gap={0}>
                            <Text size="sm" fw={600} truncate="end">
                              {deviceNameById.get(row.device_id) || row.device_id}
                            </Text>
                            <Text size="xs" c="dimmed">{row.device_id}</Text>
                          </Stack>
                        </Table.Td>
                        <Table.Td style={{ whiteSpace: 'nowrap' }}>
                          <Badge color={row.status === 'compliant' ? 'green' : row.status === 'waived' ? 'gray' : row.status === 'noncompliant' ? 'red' : 'yellow'}>
                            {row.status}
                          </Badge>
                        </Table.Td>
                        <Table.Td>
                          <Stack gap={2}>
                            <Badge color={closureColor(row.closure_stage || 'detected')} variant="light">
                              {closureLabel(row.closure_stage || 'detected')}
                            </Badge>
                            {row.closure_blockers?.[0] ? (
                              <Text size="xs" c="dimmed">{row.closure_blockers[0]}</Text>
                            ) : null}
                          </Stack>
                        </Table.Td>
                        <Table.Td style={{ whiteSpace: 'nowrap' }}>{row.last_evidence_at ? new Date(row.last_evidence_at).toLocaleString() : '—'}</Table.Td>
                        <Table.Td style={{ wordBreak: 'break-all' }}>
                          {!row.evidence_id ? (
                            '—'
                          ) : (
                            <Group gap={6} align="flex-start">
                              <Text size="xs" style={{ wordBreak: 'break-all' }}>
                                {row.evidence_id}
                              </Text>
                              <ActionIcon
                                variant="subtle"
                                size="sm"
                                onClick={() => openEvidenceRun(row.evidence_id!)}
                                loading={resolvingEvidenceId === row.evidence_id}
                                aria-label="Open evidence run"
                              >
                                <IconExternalLink size={14} />
                              </ActionIcon>
                            </Group>
                          )}
                        </Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            </Paper>
            </Tabs.Panel>

            <Tabs.Panel value="linkage" pt="sm">
              <Paper withBorder radius="md" p="sm" style={{ minWidth: 320 }}>
              <Text size="sm" fw={600}>Policy linkage</Text>
              <Text size="xs" c="dimmed" mt={4}>
                Baseline pack
              </Text>
              <Text size="sm" fw={500}>{selectedPackLabel}</Text>
              <Divider my="sm" />
              <Text size="xs" c="dimmed">Mapped resources carrying this control</Text>
              {selectedControlMapping.resources.length === 0 ? (
                <Text size="sm" mt={6} c="dimmed">No resources in this baseline pack are mapped to this control.</Text>
              ) : (
                <Stack gap={6} mt={6}>
                  {selectedControlMapping.resources.map((resource) => (
                    <Paper key={`${resource.resource_type}:${resource.resource_id}`} withBorder radius="sm" p="xs">
                      <Text size="xs" tt="uppercase" c="dimmed">{resource.resource_type}</Text>
                      <Text size="sm" fw={600}>{resource.resource_name || resource.resource_id}</Text>
                      <Text size="xs" c="dimmed">{resource.resource_id}</Text>
                    </Paper>
                  ))}
                </Stack>
              )}
              <Divider my="sm" />
              <Anchor size="sm" href={`/policies/${selectedPack}`}>
                Open baseline pack policy
              </Anchor>
            </Paper>
            </Tabs.Panel>
          </Tabs>
        </Stack>
      </Modal>

      <Modal opened={exceptionOpen} onClose={() => setExceptionOpen(false)} title="Request exception" centered>
        <Stack>
          <TextInput
            label="Device scope (optional)"
            placeholder="Leave empty for all devices"
            value={scopeDeviceId}
            onChange={(e) => setScopeDeviceId(e.currentTarget.value)}
          />
          <TextInput label="Reason" value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setExceptionOpen(false)}>Cancel</Button>
            <Button onClick={() => createExceptionM.mutate()} disabled={!reason.trim()}>Submit</Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={exportOpen} onClose={() => setExportOpen(false)} title="Monthly Audit Pack" centered>
        <Stack>
          <TextInput
            label="Month (YYYY-MM)"
            value={exportMonth}
            onChange={(e) => setExportMonth(e.currentTarget.value)}
          />
          <Group justify="space-between">
            <Text size="sm">Status: {exportJobQ.data?.status || 'idle'}</Text>
            {exportJobQ.data?.status === 'completed' ? (
              <Button onClick={downloadExport}>Download</Button>
            ) : (
              <Button onClick={() => createExportM.mutate()} disabled={createExportM.isPending}>
                Create Export
              </Button>
            )}
          </Group>
          {exportJobQ.data?.error ? <Text c="red">{exportJobQ.data.error}</Text> : null}
        </Stack>
      </Modal>
    </Stack>
  )
}
