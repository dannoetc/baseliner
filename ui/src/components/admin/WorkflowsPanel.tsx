import { useEffect, useMemo, useState } from 'react'
import {
  Alert,
  Badge,
  Button,
  Checkbox,
  Code,
  Divider,
  Group,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { showNotification } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as adminApi from '../../lib/adminApi'
import workspaceClasses from '../../styles/workspaceChrome.module.css'

type UpdateScopeType = 'tenant' | 'device' | 'group'
type UpdateSource = 'winget' | 'windows_update'
type UpdateClass = 'security' | 'quality'
type RebootPolicy = 'defer' | 'allow'

type WorkflowsPanelProps = {
  tenantId: string | null
}

function prettySource(source: string) {
  if (source === 'windows_update') return 'Windows Update'
  if (source === 'winget') return 'winget'
  return source
}

function prettyScope(scopeType: string, scopeId?: string | null) {
  if (!scopeId) return scopeType
  return `${scopeType}:${scopeId}`
}

export default function WorkflowsPanel({ tenantId }: WorkflowsPanelProps) {
  const queryClient = useQueryClient()
  const [approvalScopeType, setApprovalScopeType] = useState<UpdateScopeType>('tenant')
  const [approvalScopeId, setApprovalScopeId] = useState('')
  const [approvalStatus, setApprovalStatus] = useState<'approved' | 'paused'>('approved')
  const [approvalReason, setApprovalReason] = useState('')
  const [scheduleName, setScheduleName] = useState('Nightly update sweep')
  const [scheduleScopeType, setScheduleScopeType] = useState<UpdateScopeType>('tenant')
  const [scheduleScopeId, setScheduleScopeId] = useState('')
  const [scheduleActionType, setScheduleActionType] = useState<
    'trigger_run' | 'run_library_script' | 'playbook_scan' | 'update_scan' | 'update_install'
  >('update_scan')
  const [scheduleIntervalSeconds, setScheduleIntervalSeconds] = useState<number | ''>(3600)
  const [rebootPolicy, setRebootPolicy] = useState<RebootPolicy>('defer')
  const [useWinget, setUseWinget] = useState(true)
  const [useWindowsUpdate, setUseWindowsUpdate] = useState(true)
  const [useSecurity, setUseSecurity] = useState(true)
  const [useQuality, setUseQuality] = useState(true)
  const [schedules, setSchedules] = useState<adminApi.AutomationScheduleRecord[]>([])

  const summaryQ = useQuery({
    queryKey: ['admin', 'updates', 'summary', tenantId],
    queryFn: () => adminApi.getUpdatesSummary(tenantId!),
    enabled: !!tenantId,
  })
  const approvalsQ = useQuery({
    queryKey: ['admin', 'updates', 'approvals', tenantId],
    queryFn: () => adminApi.listUpdateApprovals(tenantId!),
    enabled: !!tenantId,
  })

  const refreshSchedules = async () => {
    if (!tenantId) return
    try {
      const rows = await adminApi.listAutomationSchedules(tenantId)
      setSchedules(rows)
    } catch (err) {
      showNotification({
        title: 'Unable to load automation schedules',
        message: adminApi.formatAdminError(err),
        color: 'red',
      })
    }
  }

  useEffect(() => {
    void refreshSchedules()
  }, [tenantId])

  const selectedSources = [
    ...(useWinget ? (['winget'] as const) : []),
    ...(useWindowsUpdate ? (['windows_update'] as const) : []),
  ]
  const selectedClasses = [
    ...(useSecurity ? (['security'] as const) : []),
    ...(useQuality ? (['quality'] as const) : []),
  ]
  const approvalScopeIdValue =
    approvalScopeType === 'tenant' ? null : approvalScopeId.trim() || null
  const isUpdateSchedule =
    scheduleActionType === 'update_scan' || scheduleActionType === 'update_install'
  const schedulePayloadPreview = useMemo(() => {
    if (!isUpdateSchedule) return {}
    return {
      sources: selectedSources,
      windows_classifications: selectedClasses,
      reboot_policy: rebootPolicy,
    }
  }, [isUpdateSchedule, rebootPolicy, selectedClasses, selectedSources])
  const actionDisabled = selectedSources.length === 0 || selectedClasses.length === 0

  const invalidate = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['admin', 'updates', 'summary', tenantId] }),
      queryClient.invalidateQueries({ queryKey: ['admin', 'updates', 'approvals', tenantId] }),
      queryClient.invalidateQueries({ queryKey: ['admin', 'integrations', 'insights', tenantId] }),
    ])
  }

  const approvalM = useMutation({
    mutationFn: async () => {
      if (!tenantId) throw new Error('Tenant is required')
      return adminApi.putUpdateApproval(tenantId, {
        scope_type: approvalScopeType,
        scope_id: approvalScopeIdValue,
        status: approvalStatus,
        sources: selectedSources,
        windows_classifications: selectedClasses,
        reboot_policy: rebootPolicy,
        approval_required: true,
        reason: approvalReason.trim() || null,
      })
    },
    onSuccess: async () => {
      await invalidate()
      showNotification({
        title: 'Update workflow saved',
        message: 'Scheduled update approval and defaults were updated.',
        color: 'green',
      })
    },
    onError: (err) => {
      showNotification({
        title: 'Failed to save workflow',
        message: adminApi.formatAdminError(err),
        color: 'red',
      })
    },
  })

  const createScheduleM = useMutation({
    mutationFn: async () => {
      if (!tenantId) throw new Error('Tenant is required')
      return adminApi.createAutomationSchedule(tenantId, {
        name: scheduleName.trim() || 'Automation schedule',
        action_type: scheduleActionType,
        scope_type: scheduleScopeType,
        scope_id: scheduleScopeType === 'tenant' ? null : scheduleScopeId.trim() || null,
        interval_seconds: typeof scheduleIntervalSeconds === 'number' ? scheduleIntervalSeconds : 3600,
        payload_json: isUpdateSchedule ? schedulePayloadPreview : {},
      })
    },
    onSuccess: async () => {
      showNotification({
        title: 'Schedule created',
        message: 'Automation schedule added.',
        color: 'green',
      })
      await refreshSchedules()
    },
    onError: (err) => {
      showNotification({
        title: 'Failed to create schedule',
        message: adminApi.formatAdminError(err),
        color: 'red',
      })
    },
  })

  if (!tenantId) {
    return (
      <Alert title="No tenant selected" color="yellow">
        Pick a tenant in the header.
      </Alert>
    )
  }

  return (
    <Stack gap="lg">
      <Paper p="lg" withBorder className={workspaceClasses.heroCard}>
        <Group justify="space-between" align="flex-start" wrap="wrap" gap="lg">
          <Stack gap={6} maw={640}>
            <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.14em' }}>
              Workflows
            </Text>
            <Title order={3}>Define how the fleet should behave over time.</Title>
            <Text c="dimmed">
              This surface owns recurring automation, approval defaults, scope overrides, and the
              schedule payloads that shape routine update behavior.
            </Text>
          </Stack>
          <Badge size="lg" color="gray" variant="light">
            Approved scopes: {summaryQ.data?.approved_scopes ?? 0}
          </Badge>
        </Group>

        <SimpleGrid cols={{ base: 1, sm: 2, xl: 4 }} mt="lg">
          <Paper withBorder p="sm" className={workspaceClasses.metricCard}>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
              Schedules
            </Text>
            <Text fw={800} size="xl">
              {schedules.length}
            </Text>
            <Text size="sm" c="dimmed">
              Recurring automation definitions for this tenant.
            </Text>
          </Paper>
          <Paper withBorder p="sm" className={workspaceClasses.metricCard}>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
              Approved scopes
            </Text>
            <Text fw={800} size="xl">
              {summaryQ.data?.approved_scopes ?? 0}
            </Text>
            <Text size="sm" c="dimmed">
              Scopes currently allowed to run scheduled installs.
            </Text>
          </Paper>
          <Paper withBorder p="sm" className={workspaceClasses.metricCard}>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
              Paused scopes
            </Text>
            <Text fw={800} size="xl">
              {summaryQ.data?.paused_scopes ?? 0}
            </Text>
            <Text size="sm" c="dimmed">
              Scopes deliberately held until operator approval returns.
            </Text>
          </Paper>
          <Paper withBorder p="sm" className={workspaceClasses.metricCard}>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
              Reboot-sensitive
            </Text>
            <Text fw={800} size="xl">
              {rebootPolicy === 'allow' ? 'Allow' : 'Defer'}
            </Text>
            <Text size="sm" c="dimmed">
              Current default reboot stance for update workflows.
            </Text>
          </Paper>
        </SimpleGrid>
      </Paper>

      <SimpleGrid cols={{ base: 1, xl: 2 }} spacing="lg">
        <Paper p="lg" withBorder className={workspaceClasses.panelCard}>
          <Stack gap="md">
            <div>
              <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.12em' }}>
                Update policy
              </Text>
              <Title order={4}>Tenant defaults and scoped overrides</Title>
              <Text c="dimmed" size="sm">
                These settings define the behavior for scheduled update execution. Manual actions
                live in Operations.
              </Text>
            </div>

            <Group align="flex-end" wrap="wrap">
              <Select
                label="Scope"
                data={[
                  { value: 'tenant', label: 'Tenant default' },
                  { value: 'device', label: 'Device override' },
                  { value: 'group', label: 'Group override' },
                ]}
                value={approvalScopeType}
                onChange={(value) =>
                  setApprovalScopeType((value as UpdateScopeType | null) ?? 'tenant')
                }
                w={160}
              />
              <TextInput
                label="Scope ID"
                placeholder={approvalScopeType === 'tenant' ? 'Not required' : 'UUID'}
                value={approvalScopeId}
                onChange={(event) => setApprovalScopeId(event.currentTarget.value)}
                disabled={approvalScopeType === 'tenant'}
                w={260}
              />
              <Select
                label="Status"
                data={[
                  { value: 'approved', label: 'Approved' },
                  { value: 'paused', label: 'Paused' },
                ]}
                value={approvalStatus}
                onChange={(value) =>
                  setApprovalStatus((value as 'approved' | 'paused' | null) ?? 'approved')
                }
                w={140}
              />
            </Group>

            <Group align="center" wrap="wrap">
              <Select
                label="Reboot policy"
                data={[
                  { value: 'defer', label: 'Defer reboot' },
                  { value: 'allow', label: 'Allow reboot' },
                ]}
                value={rebootPolicy}
                onChange={(value) =>
                  setRebootPolicy((value as RebootPolicy | null) ?? 'defer')
                }
                w={180}
              />
              <Checkbox
                label="winget"
                checked={useWinget}
                onChange={(event) => setUseWinget(event.currentTarget.checked)}
              />
              <Checkbox
                label="Windows Update"
                checked={useWindowsUpdate}
                onChange={(event) => setUseWindowsUpdate(event.currentTarget.checked)}
              />
              <Checkbox
                label="Security"
                checked={useSecurity}
                onChange={(event) => setUseSecurity(event.currentTarget.checked)}
              />
              <Checkbox
                label="Quality"
                checked={useQuality}
                onChange={(event) => setUseQuality(event.currentTarget.checked)}
              />
            </Group>

            <TextInput
              label="Reason"
              placeholder="Why this scope is approved or paused"
              value={approvalReason}
              onChange={(event) => setApprovalReason(event.currentTarget.value)}
            />

            {actionDisabled ? (
              <Alert color="yellow" title="Selection required">
                Choose at least one source and one Windows Update classification before saving a
                workflow policy.
              </Alert>
            ) : null}

            <Group>
              <Button onClick={() => approvalM.mutate()} loading={approvalM.isPending} disabled={actionDisabled}>
                Save policy
              </Button>
            </Group>
          </Stack>
        </Paper>

        <Paper p="lg" withBorder className={workspaceClasses.panelCard}>
          <Stack gap="md">
            <div>
              <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.12em' }}>
                Current policy state
              </Text>
              <Title order={4}>Recorded approvals</Title>
              <Text c="dimmed" size="sm">
                Review tenant defaults, paused slices, and any narrower scope overrides in one place.
              </Text>
            </div>

            <Table withTableBorder>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Scope</Table.Th>
                  <Table.Th>Status</Table.Th>
                  <Table.Th>Sources</Table.Th>
                  <Table.Th>Classes</Table.Th>
                  <Table.Th>Reboot</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {(approvalsQ.data ?? []).length === 0 ? (
                  <Table.Tr>
                    <Table.Td colSpan={5}>
                      <Text size="sm" c="dimmed">
                        No update approvals recorded yet.
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                ) : (
                  (approvalsQ.data ?? []).map((row) => (
                    <Table.Tr key={row.id}>
                      <Table.Td>{prettyScope(row.scope_type, row.scope_id)}</Table.Td>
                      <Table.Td>
                        <Badge color={row.status === 'approved' ? 'green' : 'orange'}>
                          {row.status}
                        </Badge>
                      </Table.Td>
                      <Table.Td>{row.sources.map(prettySource).join(', ')}</Table.Td>
                      <Table.Td>{row.windows_classifications.join(', ')}</Table.Td>
                      <Table.Td>{row.reboot_policy}</Table.Td>
                    </Table.Tr>
                  ))
                )}
              </Table.Tbody>
            </Table>
          </Stack>
        </Paper>
      </SimpleGrid>

      <Paper p="lg" withBorder className={workspaceClasses.panelCard}>
        <Stack gap="md">
          <div>
            <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.12em' }}>
              Schedule builder
            </Text>
            <Title order={4}>Recurring automation schedules</Title>
            <Text c="dimmed" size="sm">
              Define the cadence for runs, scans, or installs without hand-editing raw payload JSON.
            </Text>
          </div>

          <Group align="flex-end" wrap="wrap">
            <TextInput
              label="Name"
              value={scheduleName}
              onChange={(event) => setScheduleName(event.currentTarget.value)}
              w={220}
            />
            <Select
              label="Action"
              value={scheduleActionType}
              onChange={(value) =>
                setScheduleActionType(
                  (
                    value as
                      | 'trigger_run'
                      | 'run_library_script'
                      | 'playbook_scan'
                      | 'update_scan'
                      | 'update_install'
                      | null
                  ) ?? 'update_scan'
                )
              }
              data={[
                { value: 'trigger_run', label: 'Trigger run' },
                { value: 'run_library_script', label: 'Run library script' },
                { value: 'playbook_scan', label: 'Playbook scan' },
                { value: 'update_scan', label: 'Update scan' },
                { value: 'update_install', label: 'Update install' },
              ]}
              w={200}
            />
            <Select
              label="Scope"
              value={scheduleScopeType}
              onChange={(value) =>
                setScheduleScopeType((value as UpdateScopeType | null) ?? 'tenant')
              }
              data={[
                { value: 'tenant', label: 'Tenant' },
                { value: 'device', label: 'Device' },
                { value: 'group', label: 'Group' },
              ]}
              w={160}
            />
            <TextInput
              label="Scope ID"
              value={scheduleScopeId}
              onChange={(event) => setScheduleScopeId(event.currentTarget.value)}
              placeholder={scheduleScopeType === 'tenant' ? 'Not required' : 'UUID'}
              disabled={scheduleScopeType === 'tenant'}
              w={220}
            />
            <TextInput
              label="Interval (seconds)"
              value={scheduleIntervalSeconds}
              onChange={(event) => {
                const next = Number(event.currentTarget.value)
                setScheduleIntervalSeconds(Number.isFinite(next) && next > 0 ? next : '')
              }}
              placeholder="3600"
              w={170}
            />
            <Button onClick={() => createScheduleM.mutate()} loading={createScheduleM.isPending}>
              Create schedule
            </Button>
          </Group>

          {isUpdateSchedule ? (
            <>
              <Group align="center" wrap="wrap">
                <Checkbox
                  label="winget"
                  checked={useWinget}
                  onChange={(event) => setUseWinget(event.currentTarget.checked)}
                />
                <Checkbox
                  label="Windows Update"
                  checked={useWindowsUpdate}
                  onChange={(event) => setUseWindowsUpdate(event.currentTarget.checked)}
                />
                <Checkbox
                  label="Security"
                  checked={useSecurity}
                  onChange={(event) => setUseSecurity(event.currentTarget.checked)}
                />
                <Checkbox
                  label="Quality"
                  checked={useQuality}
                  onChange={(event) => setUseQuality(event.currentTarget.checked)}
                />
              </Group>
              <Alert color="blue" title="Update schedule payload">
                <Code block>{JSON.stringify(schedulePayloadPreview, null, 2)}</Code>
                {scheduleActionType === 'update_install' ? (
                  <Text size="sm" mt="xs">
                    Scheduled installs still require an approved scope at execution time.
                  </Text>
                ) : null}
              </Alert>
            </>
          ) : null}

          <Divider />

          <Table withTableBorder striped highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Action</Table.Th>
                <Table.Th>Scope</Table.Th>
                <Table.Th>Interval</Table.Th>
                <Table.Th>Enabled</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {schedules.length === 0 ? (
                <Table.Tr>
                  <Table.Td colSpan={5}>
                    <Text size="sm" c="dimmed">
                      No automation schedules configured yet.
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ) : (
                schedules.map((row) => (
                  <Table.Tr key={row.id}>
                    <Table.Td>{row.name}</Table.Td>
                    <Table.Td>{row.action_type}</Table.Td>
                    <Table.Td>{prettyScope(row.scope_type, row.scope_id)}</Table.Td>
                    <Table.Td>{row.interval_seconds}s</Table.Td>
                    <Table.Td>{row.enabled ? 'yes' : 'no'}</Table.Td>
                  </Table.Tr>
                ))
              )}
            </Table.Tbody>
          </Table>
        </Stack>
      </Paper>
    </Stack>
  )
}
