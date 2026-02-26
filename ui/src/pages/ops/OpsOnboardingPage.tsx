import { useMemo, useState } from 'react'
import {
  Alert,
  Badge,
  Button,
  Card,
  Group,
  MultiSelect,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Textarea,
  Title,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOpsContext } from '../../features/ops/context'
import * as adminApi from '../../lib/adminApi'

function shortId(value: string): string {
  if (!value) return ''
  if (value.length <= 14) return value
  return `${value.slice(0, 8)}…${value.slice(-4)}`
}

export default function OpsOnboardingPage() {
  const queryClient = useQueryClient()
  const { selectedTenantId } = useOpsContext()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [mode, setMode] = useState<'audit' | 'enforce'>('audit')
  const [rolloutStrategy, setRolloutStrategy] = useState<'canary' | 'staged' | 'immediate'>('canary')
  const [policyIds, setPolicyIds] = useState<string[]>([])
  const [targetGroupIds, setTargetGroupIds] = useState<string[]>([])
  const [canaryGroupIds, setCanaryGroupIds] = useState<string[]>([])

  const plansQ = useQuery({
    queryKey: ['ops', 'onboarding', 'plans', selectedTenantId],
    queryFn: () => adminApi.listOnboardingPlans(selectedTenantId!, { limit: 200, offset: 0 }),
    enabled: Boolean(selectedTenantId),
    staleTime: 10_000,
  })
  const policiesQ = useQuery({
    queryKey: ['ops', 'onboarding', 'policies', selectedTenantId],
    queryFn: () => adminApi.listPolicies({ limit: 500, include_inactive: false }),
    enabled: Boolean(selectedTenantId),
    staleTime: 30_000,
  })
  const groupsQ = useQuery({
    queryKey: ['ops', 'onboarding', 'groups', selectedTenantId],
    queryFn: () => adminApi.listDeviceGroups(selectedTenantId!),
    enabled: Boolean(selectedTenantId),
    staleTime: 30_000,
  })

  const policyOptions = useMemo(
    () =>
      (policiesQ.data?.items ?? []).map((item) => ({
        value: item.id,
        label: item.name ? `${item.name} (${shortId(item.id)})` : shortId(item.id),
      })),
    [policiesQ.data?.items]
  )
  const groupOptions = useMemo(
    () =>
      (groupsQ.data ?? []).map((item) => ({
        value: item.id,
        label: `${item.name} (${item.membership_mode})`,
      })),
    [groupsQ.data]
  )

  const createMutation = useMutation({
    mutationFn: async () => {
      if (!selectedTenantId) throw new Error('Tenant context required')
      if (!name.trim()) throw new Error('Plan name is required')
      return adminApi.createOnboardingPlan(selectedTenantId, {
        name: name.trim(),
        description: description.trim() || null,
        mode,
        rollout_strategy: rolloutStrategy,
        policy_ids: policyIds,
        target_group_ids: targetGroupIds,
        canary_group_ids: canaryGroupIds,
      })
    },
    onSuccess: async () => {
      setName('')
      setDescription('')
      setMode('audit')
      setRolloutStrategy('canary')
      setPolicyIds([])
      setTargetGroupIds([])
      setCanaryGroupIds([])
      await queryClient.invalidateQueries({ queryKey: ['ops', 'onboarding', 'plans', selectedTenantId] })
      notifications.show({ title: 'Onboarding plan created', message: 'Plan saved and ready for rollout.' })
    },
    onError: (error) => {
      notifications.show({
        color: 'red',
        title: 'Failed to create onboarding plan',
        message: adminApi.formatAdminError(error),
      })
    },
  })

  const applyMutation = useMutation({
    mutationFn: async (planId: string) => {
      if (!selectedTenantId) throw new Error('Tenant context required')
      return adminApi.applyOnboardingPlanAssignments(selectedTenantId, planId, {})
    },
    onSuccess: async (result) => {
      await queryClient.invalidateQueries({ queryKey: ['ops', 'onboarding', 'plans', selectedTenantId] })
      notifications.show({
        title: 'Assignments applied',
        message: `Assigned ${result.assigned}, updated ${result.updated}, skipped ${result.skipped_existing}.`,
      })
    },
    onError: (error) => {
      notifications.show({
        color: 'red',
        title: 'Failed to apply onboarding plan',
        message: adminApi.formatAdminError(error),
      })
    },
  })

  const togglePauseMutation = useMutation({
    mutationFn: async (payload: { planId: string; paused: boolean }) => {
      if (!selectedTenantId) throw new Error('Tenant context required')
      return adminApi.updateOnboardingPlan(selectedTenantId, payload.planId, { paused: payload.paused })
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['ops', 'onboarding', 'plans', selectedTenantId] })
      notifications.show({ title: 'Plan updated', message: 'Pause state saved.' })
    },
    onError: (error) => {
      notifications.show({
        color: 'red',
        title: 'Failed to update plan',
        message: adminApi.formatAdminError(error),
      })
    },
  })

  if (!selectedTenantId) {
    return <Alert color="yellow" title="Tenant context required">Select a tenant context to manage onboarding plans.</Alert>
  }

  return (
    <Stack gap="md">
      <SimpleGrid cols={{ base: 1, lg: 12 }} spacing="md">
        <Stack gap="md" style={{ gridColumn: 'span 8' }}>
          <Card withBorder>
            <Stack gap={4}>
              <Text fw={700}>Customer lifecycle workflow</Text>
              <Text size="sm" c="dimmed">
                Access instance → configure integrations → onboard devices → apply onboarding plans →
                verify compliance and remediation.
              </Text>
            </Stack>
          </Card>

          <Card withBorder>
            <Group justify="space-between" mb="xs">
              <Title order={4}>Create onboarding plan</Title>
              <Badge variant="light" color="olive">Audit-first recommended</Badge>
            </Group>
            <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm">
              <TextInput
                label="Plan name"
                placeholder="New endpoint onboarding baseline"
                value={name}
                onChange={(event) => setName(event.currentTarget.value)}
              />
              <Select
                label="Execution mode"
                data={[
                  { value: 'audit', label: 'Audit' },
                  { value: 'enforce', label: 'Enforce' },
                ]}
                value={mode}
                onChange={(value) => setMode((value as 'audit' | 'enforce') ?? 'audit')}
              />
            </SimpleGrid>
            <Textarea
              mt="sm"
              label="Description"
              minRows={2}
              placeholder="What this onboarding plan configures and why."
              value={description}
              onChange={(event) => setDescription(event.currentTarget.value)}
            />
            <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm" mt="sm">
              <Select
                label="Rollout strategy"
                data={[
                  { value: 'canary', label: 'Canary' },
                  { value: 'staged', label: 'Staged' },
                  { value: 'immediate', label: 'Immediate' },
                ]}
                value={rolloutStrategy}
                onChange={(value) =>
                  setRolloutStrategy((value as 'canary' | 'staged' | 'immediate') ?? 'canary')
                }
              />
              <MultiSelect
                label="Policies"
                placeholder="Select policies"
                searchable
                data={policyOptions}
                value={policyIds}
                onChange={setPolicyIds}
              />
            </SimpleGrid>
            <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm" mt="sm">
              <MultiSelect
                label="Target groups"
                placeholder="Select target groups"
                searchable
                data={groupOptions}
                value={targetGroupIds}
                onChange={setTargetGroupIds}
              />
              <MultiSelect
                label="Canary groups (optional)"
                placeholder="Select canary groups"
                searchable
                data={groupOptions}
                value={canaryGroupIds}
                onChange={setCanaryGroupIds}
              />
            </SimpleGrid>
            <Group justify="flex-end" mt="md">
              <Button
                color="olive"
                onClick={() => createMutation.mutate()}
                loading={createMutation.isPending}
              >
                Create onboarding plan
              </Button>
            </Group>
          </Card>
        </Stack>

        <Stack gap="md" style={{ gridColumn: 'span 4' }}>
          <Card withBorder>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>Readiness</Text>
            <Stack gap={6} mt="xs">
              <Group justify="space-between">
                <Text size="sm">Policies available</Text>
                <Badge variant="light" color={(policyOptions.length || 0) > 0 ? 'green' : 'yellow'}>
                  {policyOptions.length}
                </Badge>
              </Group>
              <Group justify="space-between">
                <Text size="sm">Groups available</Text>
                <Badge variant="light" color={(groupOptions.length || 0) > 0 ? 'green' : 'yellow'}>
                  {groupOptions.length}
                </Badge>
              </Group>
              <Group justify="space-between">
                <Text size="sm">Plans configured</Text>
                <Badge variant="light" color="blue">{plansQ.data?.total ?? 0}</Badge>
              </Group>
            </Stack>
          </Card>

          <Card withBorder>
            <Text size="xs" c="dimmed" tt="uppercase" fw={700}>Lifecycle stages</Text>
            <Stack gap={4} mt="xs">
              <Text size="sm">1. Integrations and tenant access</Text>
              <Text size="sm">2. Device enrollment and inventory</Text>
              <Text size="sm">3. Policy and task-template composition</Text>
              <Text size="sm">4. Onboarding plan assignment + canary rollout</Text>
              <Text size="sm">5. Compliance closure with remediation evidence</Text>
            </Stack>
          </Card>
        </Stack>
      </SimpleGrid>

      <Card withBorder>
        <Group justify="space-between" mb="xs">
          <Title order={4}>Onboarding plans</Title>
          <Button
            variant="light"
            onClick={() => plansQ.refetch()}
            loading={plansQ.isFetching}
          >
            Refresh
          </Button>
        </Group>
        {plansQ.isError ? (
          <Alert color="red" title="Failed to load plans">
            {adminApi.formatAdminError(plansQ.error)}
          </Alert>
        ) : null}
        <Table striped highlightOnHover withTableBorder>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Name</Table.Th>
              <Table.Th>Mode</Table.Th>
              <Table.Th>Policies</Table.Th>
              <Table.Th>Targets</Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>Updated</Table.Th>
              <Table.Th>Actions</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {(plansQ.data?.items ?? []).map((plan) => (
              <Table.Tr key={plan.id}>
                <Table.Td>
                  <Text fw={600}>{plan.name}</Text>
                  <Text size="xs" c="dimmed">{plan.description || shortId(plan.id)}</Text>
                </Table.Td>
                <Table.Td><Badge variant="light">{plan.mode}</Badge></Table.Td>
                <Table.Td>{plan.policy_ids.length}</Table.Td>
                <Table.Td>{plan.target_group_ids.length}</Table.Td>
                <Table.Td>
                  <Badge variant="light" color={plan.paused ? 'yellow' : 'green'}>
                    {plan.paused ? 'Paused' : 'Active'}
                  </Badge>
                </Table.Td>
                <Table.Td>{new Date(plan.updated_at).toLocaleString()}</Table.Td>
                <Table.Td>
                  <Group gap="xs">
                    <Button
                      size="xs"
                      variant="light"
                      color="olive"
                      onClick={() => applyMutation.mutate(plan.id)}
                      disabled={plan.paused}
                      loading={applyMutation.isPending}
                    >
                      Apply
                    </Button>
                    <Button
                      size="xs"
                      variant="subtle"
                      onClick={() =>
                        togglePauseMutation.mutate({ planId: plan.id, paused: !plan.paused })
                      }
                      loading={togglePauseMutation.isPending}
                    >
                      {plan.paused ? 'Resume' : 'Pause'}
                    </Button>
                  </Group>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Card>
    </Stack>
  )
}
