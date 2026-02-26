import { useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  Alert,
  Badge,
  Button,
  Card,
  Group,
  Paper,
  Select,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { api } from '../lib/api'
import { loadSession } from '../lib/auth'
import PoliciesPage from './PoliciesPage'
import OpsOnboardingPage from './ops/OpsOnboardingPage'
import { OpsProvider } from '../features/ops/context'
import {
  formatAdminError,
  listPolicyAssignmentsSummary,
  type PolicyAssignmentsSummaryResponse,
} from '../lib/adminApi'

type CenterTab = 'policies' | 'baseline-packs' | 'onboarding' | 'assignments'

function getActiveTab(raw: string | null): CenterTab {
  if (raw === 'baseline-packs' || raw === 'onboarding' || raw === 'assignments') return raw
  return 'policies'
}

function BaselinePacksPanel() {
  const session = loadSession()
  const tenantId = session?.tenantId || ''
  const nav = useNavigate()
  const [exportMonth, setExportMonth] = useState(() => new Date().toISOString().slice(0, 7))
  const q = useQuery({
    queryKey: ['policy-center', 'baseline-packs'],
    queryFn: () => api.listPolicies({ include_inactive: false, baseline_pack_only: true, limit: 500 }),
  })
  const snapshotM = useMutation({
    mutationFn: async (baselinePackId: string) => {
      if (!tenantId) throw new Error('Tenant context is required')
      return api.createComplianceSnapshotJob(tenantId, {
        baseline_pack_id: baselinePackId,
        level: 'both',
        include_exceptions: true,
      })
    },
    onSuccess: (result) =>
      notifications.show({
        title: 'Snapshot queued',
        message: `Job ${result.job_id} was queued.`,
      }),
    onError: (err) =>
      notifications.show({
        color: 'red',
        title: 'Snapshot failed',
        message: formatAdminError(err),
      }),
  })
  const exportM = useMutation({
    mutationFn: async (baselinePackId: string) => {
      if (!tenantId) throw new Error('Tenant context is required')
      return api.createComplianceMonthlyExportJob(tenantId, {
        baseline_pack_id: baselinePackId,
        month: `${exportMonth}-01T00:00:00Z`,
        include_exceptions: true,
      })
    },
    onSuccess: (result) =>
      notifications.show({
        title: 'Export queued',
        message: `Job ${result.job_id} was queued.`,
      }),
    onError: (err) =>
      notifications.show({
        color: 'red',
        title: 'Export failed',
        message: formatAdminError(err),
      }),
  })

  const items: any[] = q.data?.items || []

  if (!tenantId) {
    return (
      <Alert color="yellow" title="Tenant context required">
        Select a tenant from the tenant switcher before managing baseline packs.
      </Alert>
    )
  }

  return (
    <Stack gap="md">
      <Paper withBorder p="md" radius="md">
        <Group justify="space-between" align="flex-end" wrap="wrap">
          <Stack gap={2}>
            <Title order={4}>Baseline packs</Title>
            <Text size="sm" c="dimmed">
              Curated policy packs mapped to framework controls and evidence workflows.
            </Text>
          </Stack>
          <TextInput
            label="Export month"
            type="month"
            value={exportMonth}
            onChange={(event) => setExportMonth(event.currentTarget.value)}
            w={220}
          />
        </Group>
      </Paper>

      {q.isLoading ? <Text c="dimmed">Loading baseline packs…</Text> : null}
      {q.isError ? (
        <Alert color="red" title="Failed to load baseline packs">
          {formatAdminError(q.error)}
        </Alert>
      ) : null}

      {!q.isLoading && !q.isError && items.length === 0 ? (
        <Alert color="blue" title="No baseline packs found">
          Create or update a policy with control mappings to seed your first baseline pack.
        </Alert>
      ) : null}

      {items.length > 0 ? (
        <Table withTableBorder striped highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Pack</Table.Th>
              <Table.Th>Frameworks</Table.Th>
              <Table.Th>Coverage</Table.Th>
              <Table.Th>Validation</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {items.map((item) => {
              const coverage = item.baseline_pack_coverage || {}
              const warnings: string[] = item.baseline_pack_validation || []
              return (
                <Table.Tr key={item.id}>
                  <Table.Td>
                    <Text fw={600}>{item.name || item.id}</Text>
                    <Text size="xs" c="dimmed">
                      {item.id}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <Group gap={6}>
                      {(item.baseline_frameworks || []).length ? (
                        (item.baseline_frameworks || []).map((framework: string) => (
                          <Badge key={framework} variant="light">
                            {framework}
                          </Badge>
                        ))
                      ) : (
                        <Text size="sm" c="dimmed">
                          none
                        </Text>
                      )}
                    </Group>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm">
                      {coverage.mapped_resources ?? 0}/{coverage.total_resources ?? 0} mapped
                    </Text>
                    <Text size="xs" c={Number(coverage.unmapped_resources || 0) > 0 ? 'red' : 'dimmed'}>
                      {coverage.unmapped_resources ?? 0} unmapped
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    {warnings.length ? (
                      <Stack gap={2}>
                        {warnings.slice(0, 2).map((warning) => (
                          <Text key={warning} size="xs" c="orange">
                            {warning}
                          </Text>
                        ))}
                      </Stack>
                    ) : (
                      <Badge color="green" variant="light">
                        Ready
                      </Badge>
                    )}
                  </Table.Td>
                  <Table.Td>
                    <Group justify="flex-end" gap="xs">
                      <Button size="xs" variant="light" onClick={() => nav(`/policies/${item.id}`)}>
                        Open policy
                      </Button>
                      <Button size="xs" variant="light" component={Link} to="/compliance">
                        Posture
                      </Button>
                      <Button
                        size="xs"
                        variant="light"
                        loading={snapshotM.isPending}
                        onClick={() => snapshotM.mutate(item.id)}
                      >
                        Snapshot
                      </Button>
                      <Button
                        size="xs"
                        loading={exportM.isPending}
                        onClick={() => exportM.mutate(item.id)}
                      >
                        Export
                      </Button>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              )
            })}
          </Table.Tbody>
        </Table>
      ) : null}
    </Stack>
  )
}

function AssignmentsPanel() {
  const session = loadSession()
  const tenantId = session?.tenantId || ''
  const nav = useNavigate()
  const [qText, setQText] = useState('')
  const [policyId, setPolicyId] = useState<string | null>(null)
  const [targetType, setTargetType] = useState<'all' | 'device' | 'group'>('all')
  const [includeInactive, setIncludeInactive] = useState<'active' | 'all'>('active')
  const [offset, setOffset] = useState(0)
  const limit = 50

  const policiesQ = useQuery({
    queryKey: ['policy-center', 'assignments', 'policy-options'],
    queryFn: () => api.listPolicies({ include_inactive: true, limit: 500 }),
  })

  const summaryQ = useQuery<PolicyAssignmentsSummaryResponse>({
    queryKey: ['policy-center', 'assignments', tenantId, qText, policyId, targetType, includeInactive, offset],
    enabled: !!tenantId,
    queryFn: () =>
      listPolicyAssignmentsSummary(tenantId, {
        limit,
        offset,
        q: qText || undefined,
        policy_id: policyId || undefined,
        target_type: targetType,
        include_inactive: includeInactive === 'all',
      }),
  })

  const policyOptions = useMemo(
    () =>
      ((policiesQ.data?.items || []) as any[]).map((item) => ({
        value: String(item.id),
        label: item.name ? `${item.name} (${item.id.slice(0, 8)}…)` : String(item.id),
      })),
    [policiesQ.data]
  )

  if (!tenantId) {
    return (
      <Alert color="yellow" title="Tenant context required">
        Select a tenant from the tenant switcher before viewing policy assignments.
      </Alert>
    )
  }

  return (
    <Stack gap="md">
      <Group grow align="end">
        <TextInput
          label="Search"
          placeholder="Policy, device, group, or target key"
          value={qText}
          onChange={(event) => {
            setQText(event.currentTarget.value)
            setOffset(0)
          }}
        />
        <Select
          label="Policy"
          clearable
          searchable
          data={policyOptions}
          value={policyId}
          onChange={(value) => {
            setPolicyId(value)
            setOffset(0)
          }}
        />
        <Select
          label="Target"
          data={[
            { value: 'all', label: 'All targets' },
            { value: 'device', label: 'Device assignments' },
            { value: 'group', label: 'Group assignments' },
          ]}
          value={targetType}
          onChange={(value) => {
            setTargetType((value as 'all' | 'device' | 'group') || 'all')
            setOffset(0)
          }}
        />
        <Select
          label="Status"
          data={[
            { value: 'active', label: 'Active only' },
            { value: 'all', label: 'Active + inactive' },
          ]}
          value={includeInactive}
          onChange={(value) => {
            setIncludeInactive((value as 'active' | 'all') || 'active')
            setOffset(0)
          }}
        />
      </Group>

      {summaryQ.isLoading ? <Text c="dimmed">Loading assignments…</Text> : null}
      {summaryQ.isError ? (
        <Alert color="red" title="Failed to load assignments">
          {formatAdminError(summaryQ.error)}
        </Alert>
      ) : null}

      {!summaryQ.isLoading && !summaryQ.isError ? (
        <Group grow>
          <Paper withBorder radius="md" p="sm">
            <Text size="xs" c="dimmed">
              Total assignments
            </Text>
            <Text fw={700} size="lg">
              {summaryQ.data?.total_assignments ?? 0}
            </Text>
          </Paper>
          <Paper withBorder radius="md" p="sm">
            <Text size="xs" c="dimmed">
              Device assignments
            </Text>
            <Text fw={700} size="lg">
              {summaryQ.data?.device_assignments ?? 0}
            </Text>
          </Paper>
          <Paper withBorder radius="md" p="sm">
            <Text size="xs" c="dimmed">
              Group assignments
            </Text>
            <Text fw={700} size="lg">
              {summaryQ.data?.group_assignments ?? 0}
            </Text>
          </Paper>
          <Paper withBorder radius="md" p="sm">
            <Text size="xs" c="dimmed">
              Baseline pack assignments
            </Text>
            <Text fw={700} size="lg">
              {summaryQ.data?.baseline_pack_assignments ?? 0}
            </Text>
          </Paper>
        </Group>
      ) : null}

      <Table withTableBorder striped highlightOnHover>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Policy</Table.Th>
            <Table.Th>Target</Table.Th>
            <Table.Th>Mode / Priority</Table.Th>
            <Table.Th>Status</Table.Th>
            <Table.Th>Matched onboarding plans</Table.Th>
            <Table.Th>Updated</Table.Th>
            <Table.Th />
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {(summaryQ.data?.items || []).map((row) => (
            <Table.Tr key={row.assignment_id}>
              <Table.Td>
                <Text fw={600}>{row.policy_name}</Text>
                <Text size="xs" c="dimmed">
                  {row.policy_id}
                </Text>
                {row.policy_is_baseline_pack ? (
                  <Badge size="xs" variant="light" color="indigo" mt={4}>
                    Baseline pack
                  </Badge>
                ) : null}
              </Table.Td>
              <Table.Td>
                <Badge size="xs" variant="light">
                  {row.target_type}
                </Badge>
                <Text size="sm" mt={4}>
                  {row.target_name || row.target_id}
                </Text>
                <Text size="xs" c="dimmed">
                  {row.target_id}
                </Text>
              </Table.Td>
              <Table.Td>
                <Text size="sm">{row.mode}</Text>
                <Text size="xs" c="dimmed">
                  priority {row.priority}
                </Text>
              </Table.Td>
              <Table.Td>
                <Badge color={row.active ? 'green' : 'gray'} variant="light">
                  {row.active ? 'Active' : 'Inactive'}
                </Badge>
              </Table.Td>
              <Table.Td>
                {row.matched_onboarding_plans.length ? (
                  <Stack gap={4}>
                    {row.matched_onboarding_plans.map((plan) => (
                      <Badge key={plan.id} size="xs" variant="light" color="olive">
                        {plan.name}
                      </Badge>
                    ))}
                  </Stack>
                ) : (
                  <Text size="xs" c="dimmed">
                    —
                  </Text>
                )}
              </Table.Td>
              <Table.Td>{new Date(row.updated_at).toLocaleString()}</Table.Td>
              <Table.Td>
                <Button size="xs" variant="light" onClick={() => nav(`/policies/${row.policy_id}`)}>
                  Open
                </Button>
              </Table.Td>
            </Table.Tr>
          ))}
          {(summaryQ.data?.items || []).length === 0 ? (
            <Table.Tr>
              <Table.Td colSpan={7}>
                <Text c="dimmed" ta="center">
                  No assignments match current filters.
                </Text>
              </Table.Td>
            </Table.Tr>
          ) : null}
        </Table.Tbody>
      </Table>

      <Group justify="space-between">
        <Text size="sm" c="dimmed">
          Showing {summaryQ.data?.items.length || 0} of {summaryQ.data?.total || 0}
        </Text>
        <Group gap="xs">
          <Button
            variant="default"
            size="xs"
            disabled={offset === 0}
            onClick={() => setOffset((current) => Math.max(0, current - limit))}
          >
            Prev
          </Button>
          <Button
            variant="default"
            size="xs"
            disabled={(summaryQ.data?.items.length || 0) < limit}
            onClick={() => setOffset((current) => current + limit)}
          >
            Next
          </Button>
        </Group>
      </Group>
    </Stack>
  )
}

export default function PolicyCenterPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const activeTab = getActiveTab(searchParams.get('tab'))

  const setTab = (tab: CenterTab) => {
    const nextParams = new URLSearchParams(searchParams)
    nextParams.set('tab', tab)
    setSearchParams(nextParams, { replace: true })
  }

  return (
    <Stack gap="md">
      <Card withBorder radius="lg" padding="md">
        <Group justify="space-between" align="flex-start">
          <Stack gap={2}>
            <Title order={2}>Policies</Title>
            <Text c="dimmed" size="sm">
              Policy Center for policy authoring, baseline packs, onboarding plans, and assignment visibility.
            </Text>
          </Stack>
          <Badge variant="light" color="olive">
            Policy Center
          </Badge>
        </Group>
      </Card>

      <Tabs value={activeTab} onChange={(value) => setTab(getActiveTab(value))}>
        <Tabs.List>
          <Tabs.Tab value="policies">Policies</Tabs.Tab>
          <Tabs.Tab value="baseline-packs">Baseline Packs</Tabs.Tab>
          <Tabs.Tab value="onboarding">Onboarding Plans</Tabs.Tab>
          <Tabs.Tab value="assignments">Assignments</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="policies" pt="md">
          <PoliciesPage />
        </Tabs.Panel>
        <Tabs.Panel value="baseline-packs" pt="md">
          <BaselinePacksPanel />
        </Tabs.Panel>
        <Tabs.Panel value="onboarding" pt="md">
          <OpsProvider>
            <OpsOnboardingPage />
          </OpsProvider>
        </Tabs.Panel>
        <Tabs.Panel value="assignments" pt="md">
          <AssignmentsPanel />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  )
}
