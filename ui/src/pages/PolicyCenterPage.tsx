import { useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  Alert,
  Badge,
  Button,
  Card,
  Collapse,
  Group,
  ScrollArea,
  Select,
  SimpleGrid,
  Skeleton,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  ThemeIcon,
  Title,
} from '@mantine/core'
import {
  IconChecklist,
  IconLayersLinked,
  IconRocket,
  IconShieldCheck,
} from '@tabler/icons-react'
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
import {
  PolicyMetricTile,
  PolicyPanel,
} from '../components/policyCenter/PolicyVisualPrimitives'
import classes from '../styles/policyCenterVisuals.module.css'
import workspace from '../styles/workspaceChrome.module.css'

type CenterTab = 'policies' | 'baseline-packs' | 'onboarding' | 'assignments'

function getActiveTab(raw: string | null): CenterTab {
  if (raw === 'baseline-packs' || raw === 'onboarding' || raw === 'assignments') return raw
  return 'policies'
}

function WorkstreamHeader() {
  const [guideOpen, setGuideOpen] = useState(false)
  const steps = [
    {
      label: 'Step 1',
      title: 'Compose policies',
      description: 'Define resources and targets in the builder.',
      icon: IconChecklist,
    },
    {
      label: 'Step 2',
      title: 'Validate baseline packs',
      description: 'Track framework mapping and export readiness.',
      icon: IconLayersLinked,
    },
    {
      label: 'Step 3',
      title: 'Stage onboarding plans',
      description: 'Roll out safely with canary and audit-first flows.',
      icon: IconRocket,
    },
    {
      label: 'Step 4',
      title: 'Verify assignment coverage',
      description: 'Confirm each target has the expected policy posture.',
      icon: IconShieldCheck,
    },
  ]

  return (
    <PolicyPanel
      className={`${classes.heroPanel} ${workspace.heroCard}`}
      title={<Title order={1} className={workspace.pageTitle}>Policies</Title>}
      actions={
        <Button variant="subtle" size="xs" aria-expanded={guideOpen} aria-controls="policy-workflow-guide" onClick={() => setGuideOpen(open => !open)}>
          {guideOpen ? 'Hide workflow guide' : 'Show workflow guide'}
        </Button>
      }
    >
      <Collapse in={guideOpen} id="policy-workflow-guide">
      <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} className={classes.stepGrid}>
        {steps.map((step) => (
          <div key={step.label} className={classes.stepCard}>
            <Stack gap={6} className={classes.stepBody}>
              <Group gap={8} align="center">
                <ThemeIcon size="sm" radius="xl" variant="light" color="olive">
                  <step.icon size={14} />
                </ThemeIcon>
                <Text className={classes.eyebrow}>{step.label}</Text>
              </Group>
              <Text fw={700} size="sm">{step.title}</Text>
              <Text size="xs" c="dimmed">{step.description}</Text>
            </Stack>
          </div>
        ))}
      </SimpleGrid>
      </Collapse>
    </PolicyPanel>
  )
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

  const items = (q.data?.items ?? []) as Array<Record<string, any>>

  const summary = useMemo(() => {
    let mappedResources = 0
    let totalResources = 0
    let packsWithWarnings = 0
    const frameworks = new Set<string>()
    for (const item of items) {
      const coverage = (item.baseline_pack_coverage ?? {}) as Record<string, number>
      const warnings = (item.baseline_pack_validation ?? []) as string[]
      mappedResources += Number(coverage.mapped_resources || 0)
      totalResources += Number(coverage.total_resources || 0)
      if (warnings.length) packsWithWarnings += 1
      for (const fw of (item.baseline_frameworks ?? []) as string[]) frameworks.add(fw)
    }
    return {
      packs: items.length,
      mappedResources,
      unmappedResources: Math.max(totalResources - mappedResources, 0),
      packsWithWarnings,
      frameworks: frameworks.size,
    }
  }, [items])

  if (!tenantId) {
    return (
      <Alert color="yellow" title="Tenant context required">
        Select a tenant from the tenant switcher before managing baseline packs.
      </Alert>
    )
  }

  return (
    <PolicyPanel
      title={<Title order={4}>Baseline packs</Title>}
      subtitle="Curated policy packs mapped to framework controls and evidence workflows."
    >
      <Stack gap="sm">
        {q.isError ? (
          <Alert color="red" title="Failed to load baseline packs">
            {formatAdminError(q.error)}
          </Alert>
        ) : null}

        {q.isLoading ? (
          <Card withBorder radius="md" p={0} className={classes.tableShell}>
            <div className={classes.tableToolbar}>
              <Skeleton h={28} w={220} />
              <SimpleGrid cols={{ base: 2, md: 5 }}>
                {Array.from({ length: 5 }).map((_, i) => (
                  <Skeleton key={i} h={64} radius="md" />
                ))}
              </SimpleGrid>
            </div>
            <Skeleton h={320} />
          </Card>
        ) : (
          <Card withBorder radius="md" p={0} className={classes.tableShell}>
            <div className={classes.tableToolbar}>
              <Group justify="space-between" align="flex-end" wrap="wrap">
                <Stack gap={2}>
                  <Text fw={700}>Pack readiness console</Text>
                  <Text size="sm" c="dimmed">Track mapped coverage, validation noise, and evidence-export readiness.</Text>
                </Stack>
                <TextInput
                  label="Export month"
                  type="month"
                  value={exportMonth}
                  onChange={(event) => setExportMonth(event.currentTarget.value)}
                  w={220}
                />
              </Group>
              <SimpleGrid cols={{ base: 2, md: 5 }}>
                <PolicyMetricTile label="Packs" value={summary.packs} />
                <PolicyMetricTile label="Frameworks" value={summary.frameworks} />
                <PolicyMetricTile label="Mapped resources" value={summary.mappedResources} tone="success" />
                <PolicyMetricTile
                  label="Unmapped resources"
                  value={summary.unmappedResources}
                  tone={summary.unmappedResources > 0 ? 'warning' : 'default'}
                />
                <PolicyMetricTile
                  label="Packs with warnings"
                  value={summary.packsWithWarnings}
                  tone={summary.packsWithWarnings > 0 ? 'warning' : 'default'}
                />
              </SimpleGrid>
            </div>

            {items.length === 0 ? (
              <Stack gap={4} py="xl" px="md" align="center">
                <Text fw={600}>No baseline packs found</Text>
                <Text size="sm" c="dimmed">
                  Create or update a policy with control mappings to seed your first baseline pack.
                </Text>
              </Stack>
            ) : (
              <ScrollArea h={440}>
                <Table withTableBorder highlightOnHover stickyHeader stickyHeaderOffset={0}>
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
                      const coverage = (item.baseline_pack_coverage ?? {}) as Record<string, number>
                      const warnings = (item.baseline_pack_validation ?? []) as string[]
                      return (
                        <Table.Tr key={item.id}>
                          <Table.Td>
                            <Text fw={600}>{item.name || item.id}</Text>
                          </Table.Td>
                          <Table.Td>
                            <Group gap={6}>
                              {(item.baseline_frameworks || []).length ? (
                                (item.baseline_frameworks || []).map((framework: string) => (
                                  <Badge key={framework} variant="light">{framework}</Badge>
                                ))
                              ) : (
                                <Text size="sm" c="dimmed">none</Text>
                              )}
                            </Group>
                          </Table.Td>
                          <Table.Td>
                            <Text size="sm">{coverage.mapped_resources ?? 0}/{coverage.total_resources ?? 0} mapped</Text>
                            <Text size="xs" c={Number(coverage.unmapped_resources || 0) > 0 ? 'red' : 'dimmed'}>
                              {coverage.unmapped_resources ?? 0} unmapped
                            </Text>
                          </Table.Td>
                          <Table.Td>
                            {warnings.length ? (
                              <Stack gap={2}>
                                {warnings.slice(0, 2).map((warning) => (
                                  <Text key={warning} size="xs" c="orange">{warning}</Text>
                                ))}
                              </Stack>
                            ) : (
                              <Badge color="olive" variant="light">Ready</Badge>
                            )}
                          </Table.Td>
                          <Table.Td>
                            <Group justify="flex-end" gap="xs" wrap="nowrap">
                              <Button size="xs" variant="light" onClick={() => nav(`/policies/${item.id}`)}>
                                Open
                              </Button>
                              <Button size="xs" variant="light" component={Link} to="/compliance">
                                Posture
                              </Button>
                              <Button size="xs" variant="default" loading={snapshotM.isPending} onClick={() => snapshotM.mutate(item.id)}>
                                Snapshot
                              </Button>
                              <Button size="xs" loading={exportM.isPending} onClick={() => exportM.mutate(item.id)}>
                                Export
                              </Button>
                            </Group>
                          </Table.Td>
                        </Table.Tr>
                      )
                    })}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            )}
          </Card>
        )}
      </Stack>
    </PolicyPanel>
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
    [policiesQ.data],
  )

  if (!tenantId) {
    return (
      <Alert color="yellow" title="Tenant context required">
        Select a tenant from the tenant switcher before viewing policy assignments.
      </Alert>
    )
  }

  const rows = summaryQ.data?.items || []

  return (
    <PolicyPanel
      title={<Title order={4}>Assignments</Title>}
      subtitle="Policy to target linkage with onboarding-plan matches."
    >
      <Stack gap="sm">

        {summaryQ.isError ? (
          <Alert color="red" title="Failed to load assignments">
            {formatAdminError(summaryQ.error)}
          </Alert>
        ) : null}

        <Card withBorder radius="md" p={0} className={classes.tableShell}>
          <div className={classes.tableToolbar}>
            <SimpleGrid cols={{ base: 1, md: 4 }}>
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
            </SimpleGrid>

            {!summaryQ.isLoading && !summaryQ.isError ? (
              <SimpleGrid cols={{ base: 2, md: 4 }}>
                <PolicyMetricTile label="Total assignments" value={summaryQ.data?.total_assignments ?? 0} />
                <PolicyMetricTile label="Device assignments" value={summaryQ.data?.device_assignments ?? 0} />
                <PolicyMetricTile label="Group assignments" value={summaryQ.data?.group_assignments ?? 0} />
                <PolicyMetricTile label="Baseline-pack assignments" value={summaryQ.data?.baseline_pack_assignments ?? 0} />
              </SimpleGrid>
            ) : null}
          </div>

          {summaryQ.isLoading ? (
            <Skeleton h={360} />
          ) : (
            <ScrollArea h={440}>
              <Table withTableBorder highlightOnHover stickyHeader stickyHeaderOffset={0}>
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
                  {rows.map((row) => (
                    <Table.Tr key={row.assignment_id}>
                      <Table.Td>
                        <Text fw={600}>{row.policy_name}</Text>
                        {row.policy_is_baseline_pack ? (
                          <Badge size="xs" variant="light" color="indigo" mt={4}>Baseline pack</Badge>
                        ) : null}
                      </Table.Td>
                      <Table.Td>
                        <Badge size="xs" variant="light">{row.target_type}</Badge>
                        <Text size="sm" mt={4}>{row.target_name || row.target_id}</Text>
                      </Table.Td>
                      <Table.Td>
                        <Text size="sm">{row.mode}</Text>
                        <Text size="xs" c="dimmed">priority {row.priority}</Text>
                      </Table.Td>
                      <Table.Td>
                        <Badge color={row.active ? 'olive' : 'gray'} variant="light" style={{ whiteSpace: 'nowrap' }}>
                          {row.active ? 'Active' : 'Inactive'}
                        </Badge>
                      </Table.Td>
                      <Table.Td>
                        {row.matched_onboarding_plans.length ? (
                          <Stack gap={4}>
                            {row.matched_onboarding_plans.map((plan) => (
                              <Badge key={plan.id} size="xs" variant="light" color="olive">{plan.name}</Badge>
                            ))}
                          </Stack>
                        ) : (
                          <Text size="xs" c="dimmed">—</Text>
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
                  {rows.length === 0 ? (
                    <Table.Tr>
                      <Table.Td colSpan={7}>
                        <Stack gap={4} py="md" align="center">
                          <Text fw={600}>No assignments match current filters</Text>
                          <Text c="dimmed" size="sm">Adjust filters or create assignments from Policy Details.</Text>
                        </Stack>
                      </Table.Td>
                    </Table.Tr>
                  ) : null}
                </Table.Tbody>
              </Table>
            </ScrollArea>
          )}

          <div className={classes.tableFooter}>
            <Text size="sm" c="dimmed">
              Showing {rows.length} of {summaryQ.data?.total || 0}
            </Text>
            <Group gap="xs">
              <Button
                variant="default"
                size="xs"
                disabled={offset === 0 || summaryQ.isLoading}
                onClick={() => setOffset((current) => Math.max(0, current - limit))}
              >
                Prev
              </Button>
              <Button
                variant="default"
                size="xs"
                disabled={summaryQ.isLoading || rows.length < limit}
                onClick={() => setOffset((current) => current + limit)}
              >
                Next
              </Button>
            </Group>
          </div>
        </Card>
      </Stack>
    </PolicyPanel>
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
      <WorkstreamHeader />

      <Tabs
        value={activeTab}
        onChange={(value) => setTab(getActiveTab(value))}
      >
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
          <PolicyPanel>
            <OpsProvider>
              <OpsOnboardingPage />
            </OpsProvider>
          </PolicyPanel>
        </Tabs.Panel>
        <Tabs.Panel value="assignments" pt="md">
          <AssignmentsPanel />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  )
}
