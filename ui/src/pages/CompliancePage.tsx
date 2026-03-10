import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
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
import { IconCopy, IconDownload, IconExternalLink } from '@tabler/icons-react'
import { api, fetchAllDevicesPaged } from '../lib/api'
import { getLogs } from '../api/logs'
import { loadSession } from '../lib/auth'
import { enqueueDeviceCommand } from '../lib/adminApi'
import { listAuditEvents } from '../lib/adminApi'
import classes from './CompliancePage.module.css'
import { displayResourceType } from '../lib/resourceDisplay'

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

function formatExposureDuration(seconds?: number | null) {
  if (!seconds || seconds <= 0) return '—'
  if (seconds < 60) return `${seconds}s`
  const mins = Math.floor(seconds / 60)
  const secs = seconds % 60
  if (mins < 60) return secs ? `${mins}m ${secs}s` : `${mins}m`
  const hours = Math.floor(mins / 60)
  const rem = mins % 60
  return rem ? `${hours}h ${rem}m` : `${hours}h`
}

export function buildPolicyDetailPath(policyId?: string | null, resourceId?: string | null) {
  const normalizedPolicyId = String(policyId || '').trim()
  if (!normalizedPolicyId) return '/policies?tab=baseline-packs'
  const params = new URLSearchParams()
  const normalizedResourceId = String(resourceId || '').trim()
  if (normalizedResourceId) params.set('resourceId', normalizedResourceId)
  const query = params.toString()
  return query
    ? `/policies/${encodeURIComponent(normalizedPolicyId)}?${query}`
    : `/policies/${encodeURIComponent(normalizedPolicyId)}`
}

function deviceStatusColor(value: string) {
  const v = String(value || '').toLowerCase()
  if (v === 'compliant') return 'green'
  if (v === 'waived') return 'gray'
  if (v === 'noncompliant') return 'red'
  return 'yellow'
}

function shortEvidenceId(value?: string | null) {
  const normalized = String(value || '').trim()
  if (!normalized) return '—'
  return normalized.length > 18 ? `${normalized.slice(0, 10)}…${normalized.slice(-6)}` : normalized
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
  const [resolvingEvidenceId, setResolvingEvidenceId] = useState<string | null>(null)
  const [workspaceTab, setWorkspaceTab] = useState<string>('remediations')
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

  const remediationsQ = useQuery({
    queryKey: ['compliance', 'remediations', tenantId],
    enabled: !!tenantId,
    queryFn: async () => {
      const runsResp = await api.listRuns({ limit: 40, offset: 0, status: 'succeeded', kind: 'apply' })
      const candidateRuns = (runsResp.items || [])
        .filter((run) => Number((run.summary as any)?.items_changed || 0) > 0)
        .slice(0, 10)

      const runDetails = await Promise.all(
        candidateRuns.map(async (run) => {
          try {
            const detail = await api.getRunDetail(run.id)
            const allItems = []
            let offset = 0
            while (true) {
              const page = await api.listRunItems(run.id, { limit: 200, offset })
              allItems.push(...(page.items || []))
              offset += page.items.length
              if (!page.items.length || offset >= page.total) break
            }
            return { ...detail, items: allItems }
          } catch {
            return null
          }
        })
      )

      const rows: Array<{
        runId: string
        startedAt?: string | null
        deviceId: string
        resourceType: string
        resourceId: string
        remediated: boolean
        compliantBefore?: boolean | null
        compliantAfter?: boolean | null
      }> = []

      for (const run of runDetails) {
        if (!run) continue
        for (const item of run.items || []) {
          if (!item.changed) continue
          const remediateStatus = String(item.status_remediate || '').toLowerCase()
          const remediated = remediateStatus === 'ok' || remediateStatus === 'success'
          rows.push({
            runId: run.id,
            startedAt: run.started_at,
            deviceId: run.device_id,
            resourceType: item.resource_type,
            resourceId: item.resource_id,
            remediated,
            compliantBefore: item.compliant_before ?? null,
            compliantAfter: item.compliant_after ?? null,
          })
        }
      }

      return rows.sort(
        (a, b) =>
          new Date(String(b.startedAt || 0)).getTime() - new Date(String(a.startedAt || 0)).getTime()
      )
    },
    refetchInterval: 10_000,
    staleTime: 5_000,
  })

  const exceptionsQ = useQuery({
    queryKey: ['compliance', 'exceptions', tenantId, selectedPack],
    enabled: !!tenantId && !!selectedPack,
    queryFn: () => api.listComplianceExceptions(tenantId, selectedPack, { limit: 200, offset: 0 }),
  })

  const proofWindowsQ = useQuery({
    queryKey: ['proof-of-control', tenantId, selectedPack, framework],
    enabled: !!tenantId && !!selectedPack,
    queryFn: () =>
      api.listProofExposureWindows(tenantId, {
        baseline_pack_id: selectedPack,
        framework: framework || undefined,
        limit: 120,
        offset: 0,
      }),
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
        resources: Array<{
          resource_id: string
          resource_type: string
          resource_name: string
          package_id?: string
          ensure?: string
          source?: string
        }>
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
          package_id: String(resource?.package_id || '').trim() || undefined,
          ensure: String(resource?.ensure || '').trim() || undefined,
          source: String(resource?.source || '').trim() || undefined,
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
    const statusRank = new Map([
      ['noncompliant', 0],
      ['unknown', 1],
      ['waived', 2],
      ['compliant', 3],
    ])
    return out.sort((a, b) => {
      const rankDelta =
        (statusRank.get(String(a.status || '').toLowerCase()) ?? 9) -
        (statusRank.get(String(b.status || '').toLowerCase()) ?? 9)
      if (rankDelta !== 0) return rankDelta
      return (
        new Date(String(b.last_evidence_at || 0)).getTime() -
        new Date(String(a.last_evidence_at || 0)).getTime()
      )
    })
  }, [snapshotQ.data, selectedControl])

  const selectedControlMapping = useMemo(() => {
    if (!selectedControl)
      return {
        resources: [] as Array<{
          resource_id: string
          resource_type: string
          resource_name: string
          package_id?: string
          ensure?: string
          source?: string
        }>,
      }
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
  const remediationNarrative = useMemo(() => {
    if (!selectedControl || selectedControlMapping.resources.length === 0) return []
    return selectedControlMapping.resources.map((resource) => {
      const actionBits: string[] = []
      if (resource.resource_type === 'winget.package') {
        if (resource.ensure) actionBits.push(`ensure=${resource.ensure}`)
        if (resource.package_id) actionBits.push(`package=${resource.package_id}`)
      } else if (resource.ensure) {
        actionBits.push(`ensure=${resource.ensure}`)
      }
      const action = actionBits.length ? actionBits.join(' · ') : 'policy-defined action'
      const evidence = selectedControlRow?.closure_stage === 'evidenced'
        ? 'control has recent evidence'
        : 'next apply run should emit updated evidence'
      return {
        key: `${resource.resource_type}:${resource.resource_id}`,
        label: resource.resource_name || resource.resource_id,
        action,
        evidence,
      }
    })
  }, [selectedControl, selectedControlMapping.resources, selectedControlRow?.closure_stage])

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

  const proofSummary = useMemo(() => {
    const summary = proofWindowsQ.data?.summary || {}
    const items = proofWindowsQ.data?.items || []
    return {
      open: Number(summary.open || 0),
      remediated: Number(summary.remediated || 0),
      total: items.length,
      longestExposureSeconds: items.reduce(
        (max, row) => Math.max(max, Number(row.exposure_duration_seconds || 0)),
        0
      ),
    }
  }, [proofWindowsQ.data])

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

  const proofExportM = useMutation({
    mutationFn: async () => {
      if (!tenantId || !selectedPack) throw new Error('Select a baseline pack')
      const end = new Date()
      const start = new Date()
      start.setDate(end.getDate() - 30)
      return api.createProofExport(tenantId, {
        baseline_pack_id: selectedPack,
        start_date: start.toISOString(),
        end_date: end.toISOString(),
        framework: framework || undefined,
      })
    },
    onSuccess: (exportJob) => {
      notifications.show({
        title: 'Proof export ready',
        message: 'The proof-of-control bundle was generated.',
      })
      if (exportJob.export_id) {
        window.open(api.getProofExportDownloadPath(tenantId, exportJob.export_id), '_blank', 'noopener,noreferrer')
      }
    },
    onError: (err: any) =>
      notifications.show({
        color: 'red',
        title: 'Proof export failed',
        message: err?.message || 'Unable to create proof-of-control export.',
      }),
  })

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

  const copyToken = async (value: string, successMessage: string, failureMessage: string) => {
    try {
      await navigator.clipboard.writeText(value)
      notifications.show({ message: successMessage })
    } catch {
      notifications.show({ color: 'red', message: failureMessage })
    }
  }

  return (
    <Stack gap="md">
      <Card withBorder radius="lg" padding="md">
        <Group justify="space-between" mb="sm">
          <div>
            <Title order={2} m={0} fz={18} c="gray.9">Compliance</Title>
            <Text c="dimmed" fz="sm">
              Framework-oriented control posture by baseline pack.
            </Text>
          </div>
          <Button component={Link} to="/policies?tab=baseline-packs" variant="light">
            Open baseline packs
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
          <Paper withBorder radius="md" p="sm">
            <Text size="xs" c="dimmed">Longest exposure</Text>
            <Text fw={700} size="lg">{formatExposureDuration(proofSummary.longestExposureSeconds)}</Text>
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

      <Stack gap="md">
        <Card withBorder radius="lg" padding="md">
          <Group justify="space-between" mb="xs">
            <Title order={4}>Control posture</Title>
            <Text size="sm" c="dimmed">
              Select a control to inspect linkage, device evidence, and closure.
            </Text>
          </Group>
          <ScrollArea h={620}>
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
          </ScrollArea>
        </Card>

        <Card withBorder radius="lg" padding="md">
          <Tabs value={workspaceTab} onChange={(value) => setWorkspaceTab(value || 'remediations')}>
            <Tabs.List grow>
              <Tabs.Tab value="remediations">Remediations</Tabs.Tab>
              <Tabs.Tab value="proof">Proof of Control</Tabs.Tab>
              <Tabs.Tab value="exceptions">Exceptions</Tabs.Tab>
            </Tabs.List>

            <Tabs.Panel value="remediations" pt="sm">
              <Stack gap="xs">
                <Group justify="space-between" mb={2}>
                  <Title order={5}>Recent Remediations</Title>
                  <Text size="xs" c="dimmed">Changed items from successful apply runs</Text>
                </Group>
                <ScrollArea h={560}>
                  <Table striped highlightOnHover>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>When</Table.Th>
                        <Table.Th>Device</Table.Th>
                        <Table.Th>Resource</Table.Th>
                        <Table.Th>Outcome</Table.Th>
                        <Table.Th>Compliance shift</Table.Th>
                        <Table.Th>Run</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {(remediationsQ.data || []).slice(0, 80).map((row) => (
                        <Table.Tr key={`${row.runId}:${row.resourceType}:${row.resourceId}`}>
                          <Table.Td>{row.startedAt ? new Date(row.startedAt).toLocaleString() : '—'}</Table.Td>
                          <Table.Td>{deviceNameById.get(row.deviceId) || row.deviceId}</Table.Td>
                          <Table.Td>
                            <Stack gap={0}>
                              <Text size="sm">{row.resourceType}</Text>
                              <Text size="xs" c="dimmed">{row.resourceId}</Text>
                            </Stack>
                          </Table.Td>
                          <Table.Td>
                            <Badge color={row.remediated ? 'green' : 'yellow'} variant="light">
                              {row.remediated ? 'Remediated' : 'Changed'}
                            </Badge>
                          </Table.Td>
                          <Table.Td>
                            <Text size="xs" c="dimmed">
                              {row.compliantBefore == null || row.compliantAfter == null
                                ? '—'
                                : `${row.compliantBefore ? 'compliant' : 'noncompliant'} -> ${row.compliantAfter ? 'compliant' : 'noncompliant'}`}
                            </Text>
                          </Table.Td>
                          <Table.Td>
                            <Anchor size="xs" href={`/logs?tab=runs&runId=${encodeURIComponent(row.runId)}`} target="_blank">
                              Open run
                            </Anchor>
                          </Table.Td>
                        </Table.Tr>
                      ))}
                      {(remediationsQ.data || []).length === 0 ? (
                        <Table.Tr>
                          <Table.Td colSpan={6}>
                            <Text size="sm" c="dimmed">No recent remediations detected yet.</Text>
                          </Table.Td>
                        </Table.Tr>
                      ) : null}
                    </Table.Tbody>
                  </Table>
                </ScrollArea>
              </Stack>
            </Tabs.Panel>

            <Tabs.Panel value="proof" pt="sm">
              <Stack gap="xs">
                <Group justify="space-between" mb={2}>
                  <div>
                    <Title order={5}>Exposure Windows</Title>
                    <Text size="xs" c="dimmed">
                      Immutable proof trail for control failures and closures.
                    </Text>
                  </div>
                  <Group gap="xs">
                    <Badge color="red" variant="light">
                      {proofSummary.open} open
                    </Badge>
                    <Badge color="green" variant="light">
                      {proofSummary.remediated} remediated
                    </Badge>
                    <Button
                      size="xs"
                      variant="light"
                      leftSection={<IconDownload size={14} />}
                      loading={proofExportM.isPending}
                      onClick={() => proofExportM.mutate()}
                    >
                      Export proof
                    </Button>
                  </Group>
                </Group>
                <ScrollArea h={560}>
                  <Table striped highlightOnHover>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Opened</Table.Th>
                        <Table.Th>Device</Table.Th>
                        <Table.Th>Control</Table.Th>
                        <Table.Th>Status</Table.Th>
                        <Table.Th>Exposure</Table.Th>
                        <Table.Th>Latest evidence</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {(proofWindowsQ.data?.items || []).map((row) => (
                        <Table.Tr key={row.exposure_window_id}>
                          <Table.Td>{new Date(row.first_noncompliant_at).toLocaleString()}</Table.Td>
                          <Table.Td>{row.hostname || row.device_key || row.device_id || '—'}</Table.Td>
                          <Table.Td>
                            <Stack gap={0}>
                              <Text size="sm">{row.framework} {row.control_id}</Text>
                              <Text size="xs" c="dimmed">{row.control_title || row.resource_id}</Text>
                            </Stack>
                          </Table.Td>
                          <Table.Td>
                            <Badge color={row.status === 'open' ? 'red' : 'green'} variant="light">
                              {row.status}
                            </Badge>
                          </Table.Td>
                          <Table.Td>{formatExposureDuration(row.exposure_duration_seconds)}</Table.Td>
                          <Table.Td>
                            {row.links?.proof_record ? (
                              <Anchor href={String(row.links.proof_record)} target="_blank">
                                Open proof
                              </Anchor>
                            ) : row.latest_run_id ? (
                              <Anchor href={`/logs?tab=runs&runId=${encodeURIComponent(row.latest_run_id)}`} target="_blank">
                                Open run
                              </Anchor>
                            ) : (
                              '—'
                            )}
                          </Table.Td>
                        </Table.Tr>
                      ))}
                      {(proofWindowsQ.data?.items || []).length === 0 ? (
                        <Table.Tr>
                          <Table.Td colSpan={6}>
                            <Text size="sm" c="dimmed">No proof-of-control windows recorded yet.</Text>
                          </Table.Td>
                        </Table.Tr>
                      ) : null}
                    </Table.Tbody>
                  </Table>
                </ScrollArea>
              </Stack>
            </Tabs.Panel>

            <Tabs.Panel value="exceptions" pt="sm">
              <Stack gap="xs">
                <Group justify="space-between" mb={2}>
                  <Title order={5}>Exceptions</Title>
                  <Button size="xs" variant="light" onClick={() => setExceptionOpen(true)} disabled={!selectedControl}>
                    Request exception
                  </Button>
                </Group>
                <ScrollArea h={560}>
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
                </ScrollArea>
              </Stack>
            </Tabs.Panel>
          </Tabs>
        </Card>
      </Stack>

      <Modal
        opened={!!selectedControl}
        onClose={() => setSelectedControl(null)}
        title={selectedControl ? `${selectedControl.framework} ${selectedControl.control_id} — ${selectedControl.title}` : 'Control'}
        size="min(82rem, calc(100vw - 2rem))"
        classNames={{
          content: classes.drilldownModalContent,
          header: classes.drilldownModalHeader,
          title: classes.drilldownModalTitle,
          body: classes.drilldownModalBody,
        }}
        styles={{ content: { maxWidth: '82rem', maxHeight: 'calc(100vh - 2rem)' } }}
      >
        <Stack gap="md" className={classes.drilldownShell}>
          <Paper withBorder radius="lg" p="md" className={classes.drilldownHero}>
            <Group justify="space-between" align="flex-start" wrap="wrap" gap="md">
              <Stack gap={4} className={classes.drilldownHeroCopy}>
                <Text className={classes.heroEyebrow}>Control dossier</Text>
                <Title order={3} className={classes.heroTitle}>
                  {selectedControl ? `${selectedControl.framework} ${selectedControl.control_id}` : 'Control'}
                </Title>
                <Text className={classes.heroSub}>
                  {selectedControl?.title || 'Review device evidence, policy linkage, and remediation posture.'}
                </Text>
              </Stack>
              <Group gap="xs" className={classes.drilldownActions}>
                <Button
                  size="xs"
                  variant="light"
                  component={Link}
                  to={buildPolicyDetailPath(selectedPack)}
                  rightSection={<IconExternalLink size={14} />}
                  onClick={() => setSelectedControl(null)}
                >
                  Open baseline pack
                </Button>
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
            </Group>

            <div className={classes.heroStatGrid}>
              <div className={classes.heroStatCard}>
                <Text className={classes.heroStatLabel}>Severity</Text>
                <Badge color={severityColor(selectedControlRow?.severity || 'low')} variant="light">
                  {selectedControlRow?.severity || 'unknown'}
                </Badge>
              </div>
              <div className={classes.heroStatCard}>
                <Text className={classes.heroStatLabel}>Closure stage</Text>
                <Badge color={closureColor(selectedControlRow?.closure_stage || 'detected')} variant="light">
                  {closureLabel(selectedControlRow?.closure_stage || 'detected')}
                </Badge>
              </div>
              <div className={classes.heroStatCard}>
                <Text className={classes.heroStatLabel}>Affected endpoints</Text>
                <Text className={classes.heroStatValue}>{controlDevices.length}</Text>
              </div>
              <div className={classes.heroStatCard}>
                <Text className={classes.heroStatLabel}>Mapped resources</Text>
                <Text className={classes.heroStatValue}>{selectedControlMapping.resources.length}</Text>
              </div>
            </div>
          </Paper>

          <Tabs
            defaultValue="device"
            keepMounted={false}
            classNames={{
              root: classes.drilldownTabs,
              list: classes.drilldownTabsList,
              tab: classes.drilldownTab,
              panel: classes.drilldownPanel,
            }}
          >
            <Tabs.List>
              <Tabs.Tab value="device">Device evidence</Tabs.Tab>
              <Tabs.Tab value="linkage">Policy linkage</Tabs.Tab>
            </Tabs.List>

            <Tabs.Panel value="device" pt="sm">
              <Stack gap="md">
                <Paper withBorder radius="md" p="md" className={classes.sectionCard}>
                  <Text className={classes.sectionEyebrow}>Closure ladder</Text>
                  <Group gap="xs" wrap="wrap" mt="xs">
                    {CLOSURE_STAGES.map((stage) => (
                      <Badge
                        key={stage}
                        variant={stage === (selectedControlRow?.closure_stage || 'detected') ? 'filled' : 'light'}
                        color={closureColor(stage)}
                      >
                        {closureLabel(stage)} {selectedControlRow?.closure_counts?.[stage] || 0}
                      </Badge>
                    ))}
                  </Group>
                </Paper>

                {selectedRemediationAudit ? (
                  <Paper withBorder radius="md" p="md" className={classes.sectionCard}>
                    <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
                      <Stack gap={2}>
                        <Text className={classes.sectionEyebrow}>Last remediation queued</Text>
                        <Text className={classes.sectionTitle}>
                          {new Date(selectedRemediationAudit.queuedAt).toLocaleString()}
                        </Text>
                        <Text size="sm" c="dimmed">
                          {selectedRemediationAudit.deviceIds.length} device
                          {selectedRemediationAudit.deviceIds.length === 1 ? '' : 's'} · {selectedRemediationAudit.commandType}
                        </Text>
                      </Stack>
                      <Badge color="orange" variant="light">
                        {selectedRemediationAudit.commandIds.length} commands
                      </Badge>
                    </Group>
                    <ScrollArea className={classes.auditScroll} type="scroll" mt="sm">
                      <Stack gap="xs" pr="xs">
                        {selectedRemediationAudit.commandIds.map((commandId) => (
                          <Group key={commandId} justify="space-between" wrap="nowrap" className={classes.auditRow}>
                            <Text size="xs" className={classes.auditToken}>
                              {commandId}
                            </Text>
                            <ActionIcon
                              size="sm"
                              variant="subtle"
                              onClick={() =>
                                copyToken(commandId, 'Command ID copied.', 'Failed to copy command ID.')
                              }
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

                <Paper withBorder radius="md" p="md" className={classes.sectionCard}>
                  <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm" mb="sm">
                    <Stack gap={2}>
                      <Text className={classes.sectionTitle}>Endpoint evidence</Text>
                      <Text size="sm" c="dimmed">
                        Start with noncompliant endpoints first, then inspect evidence and blockers.
                      </Text>
                    </Stack>
                    <Badge color="blue" variant="light">
                      {controlDevices.length} endpoints
                    </Badge>
                  </Group>

                  {controlDevices.length === 0 ? (
                    <Text size="sm" c="dimmed">
                      No endpoint evidence is available for this control yet.
                    </Text>
                  ) : (
                    <ScrollArea className={classes.deviceScroll} type="scroll">
                      <Stack gap="sm" pr="xs">
                        {controlDevices.map((row) => (
                          <Paper key={row.device_id} withBorder radius="md" p="md" className={classes.deviceCard}>
                            <Group justify="space-between" align="flex-start" wrap="nowrap" gap="md">
                              <Stack gap={2} className={classes.deviceIdentity}>
                                <Text fw={700} className={classes.deviceName}>
                                  {deviceNameById.get(row.device_id) || row.device_id}
                                </Text>
                                <Text size="xs" c="dimmed" className={classes.deviceId}>
                                  {row.device_id}
                                </Text>
                              </Stack>
                              <Group gap="xs" wrap="wrap" justify="flex-end">
                                <Badge color={deviceStatusColor(row.status)} variant="light">
                                  {row.status}
                                </Badge>
                                <Badge color={closureColor(row.closure_stage || 'detected')} variant="light">
                                  {closureLabel(row.closure_stage || 'detected')}
                                </Badge>
                              </Group>
                            </Group>

                            <div className={classes.deviceMetaGrid}>
                              <div className={classes.metaCell}>
                                <Text className={classes.metaLabel}>Last evidence</Text>
                                <Text className={classes.metaValue}>
                                  {row.last_evidence_at ? new Date(row.last_evidence_at).toLocaleString() : '—'}
                                </Text>
                              </div>
                              <div className={classes.metaCell}>
                                <Text className={classes.metaLabel}>Evidence record</Text>
                                {!row.evidence_id ? (
                                  <Text className={classes.metaValue}>—</Text>
                                ) : (
                                  <Group gap={6} wrap="nowrap">
                                    <Text className={classes.metaValue}>{shortEvidenceId(row.evidence_id)}</Text>
                                    <ActionIcon
                                      variant="subtle"
                                      size="sm"
                                      onClick={() =>
                                        copyToken(
                                          row.evidence_id!,
                                          'Evidence ID copied.',
                                          'Failed to copy evidence ID.',
                                        )
                                      }
                                      aria-label="Copy evidence ID"
                                    >
                                      <IconCopy size={12} />
                                    </ActionIcon>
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
                              </div>
                            </div>

                            {row.closure_blockers?.length ? (
                              <Text size="xs" className={classes.blockerText}>
                                Blocker: {row.closure_blockers.join(' · ')}
                              </Text>
                            ) : null}
                          </Paper>
                        ))}
                      </Stack>
                    </ScrollArea>
                  )}
                </Paper>
              </Stack>
            </Tabs.Panel>

            <Tabs.Panel value="linkage" pt="sm">
              <Stack gap="md">
                <Paper withBorder radius="md" p="md" className={classes.sectionCard}>
                  <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
                    <Stack gap={2}>
                      <Text className={classes.sectionEyebrow}>Baseline pack</Text>
                      <Text className={classes.sectionTitle}>{selectedPackLabel}</Text>
                      <Text size="sm" c="dimmed">
                        This control closes when mapped resources apply and a later run emits compliant evidence.
                      </Text>
                    </Stack>
                    <Button
                      size="xs"
                      variant="light"
                      component={Link}
                      to={buildPolicyDetailPath(selectedPack)}
                      rightSection={<IconExternalLink size={14} />}
                      onClick={() => setSelectedControl(null)}
                    >
                      Open baseline pack
                    </Button>
                  </Group>
                </Paper>

                <Paper withBorder radius="md" p="md" className={classes.sectionCard}>
                  <Text className={classes.sectionEyebrow}>Closure path</Text>
                  <Text className={classes.sectionTitle}>How this control remediates</Text>
                  {remediationNarrative.length === 0 ? (
                    <Text size="sm" mt="sm" c="dimmed">
                      No remediation path is defined yet because this control has no mapped policy resources.
                    </Text>
                  ) : (
                    <Stack gap="sm" mt="sm">
                      {remediationNarrative.map((item) => (
                        <Paper key={item.key} withBorder radius="md" p="sm" className={classes.narrativeCard}>
                          <Text fw={700}>{item.label}</Text>
                          <Text size="sm" c="dimmed">
                            Action: {item.action}
                          </Text>
                          <Text size="sm" c="dimmed">
                            Evidence: {item.evidence}
                          </Text>
                        </Paper>
                      ))}
                    </Stack>
                  )}
                </Paper>

                <Paper withBorder radius="md" p="md" className={classes.sectionCard}>
                  <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm" mb="sm">
                    <Stack gap={2}>
                      <Text className={classes.sectionEyebrow}>Mapped resources</Text>
                      <Text className={classes.sectionTitle}>Resources carrying this control</Text>
                    </Stack>
                    <Badge color={selectedControlMapping.resources.length ? 'green' : 'gray'} variant="light">
                      {selectedControlMapping.resources.length} mapped
                    </Badge>
                  </Group>

                  {selectedControlMapping.resources.length === 0 ? (
                    <Text size="sm" c="dimmed">
                      No resources in this baseline pack are mapped to this control.
                    </Text>
                  ) : (
                    <Stack gap="sm">
                      {selectedControlMapping.resources.map((resource) => (
                        <Paper
                          key={`${resource.resource_type}:${resource.resource_id}`}
                          withBorder
                          radius="md"
                          p="sm"
                          className={classes.resourceCard}
                        >
                          <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
                            <Stack gap={4} className={classes.resourceCopy}>
                              <Group gap="xs" wrap="wrap">
                                <Badge variant="light">{resource.resource_type}</Badge>
                                {resource.ensure ? (
                                  <Badge variant="light" color="blue">
                                    {resource.ensure}
                                  </Badge>
                                ) : null}
                                {resource.package_id ? (
                                  <Badge variant="light" color="grape">
                                    {resource.package_id}
                                  </Badge>
                                ) : null}
                              </Group>
                              <Text fw={700}>
                                {resource.resource_name || displayResourceType(resource.resource_type)}
                              </Text>
                              <Text size="sm" c="dimmed">
                                {resource.resource_id}
                              </Text>
                            </Stack>
                            <Button
                              size="xs"
                              variant="light"
                              component={Link}
                              to={buildPolicyDetailPath(selectedPack, resource.resource_id)}
                              rightSection={<IconExternalLink size={14} />}
                              onClick={() => setSelectedControl(null)}
                            >
                              Open in policy
                            </Button>
                          </Group>
                        </Paper>
                      ))}
                    </Stack>
                  )}
                </Paper>
              </Stack>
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
    </Stack>
  )
}
