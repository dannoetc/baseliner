import { useEffect, useMemo, useState } from 'react'
import {
  Badge,
  Button,
  Card,
  Group,
  Modal,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { notifications } from '@mantine/notifications'
import { api } from '../lib/api'
import { loadSession } from '../lib/auth'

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
    const out: Array<{ device_id: string; status: string; last_evidence_at?: string | null; evidence_id?: string | null }> = []
    for (const d of rows) {
      const hit = (d.controls || []).find(
        (c) => c.framework === selectedControl.framework && c.control_id === selectedControl.control_id
      )
      if (hit) out.push({ device_id: d.device_id, status: hit.status, last_evidence_at: hit.last_evidence_at, evidence_id: hit.evidence_id })
    }
    return out
  }, [snapshotQ.data, selectedControl])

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
                <Table.Td>{e.all_devices ? 'All devices' : e.device_id || '—'}</Table.Td>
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
        size="xl"
      >
        <Group justify="space-between" mb="sm">
          <Text size="sm" c="dimmed">Devices and last evidence</Text>
          <Button size="xs" onClick={() => setExceptionOpen(true)} disabled={!selectedControl}>
            Request exception
          </Button>
        </Group>
        <Table>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Device</Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>Last evidence</Table.Th>
              <Table.Th>Evidence ID</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {controlDevices.map((row) => (
              <Table.Tr key={row.device_id}>
                <Table.Td>{row.device_id}</Table.Td>
                <Table.Td>
                  <Badge color={row.status === 'compliant' ? 'green' : row.status === 'waived' ? 'gray' : row.status === 'noncompliant' ? 'red' : 'yellow'}>
                    {row.status}
                  </Badge>
                </Table.Td>
                <Table.Td>{row.last_evidence_at ? new Date(row.last_evidence_at).toLocaleString() : '—'}</Table.Td>
                <Table.Td>{row.evidence_id || '—'}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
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
