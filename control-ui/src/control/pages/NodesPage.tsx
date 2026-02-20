import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  Group,
  Modal,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import { controlApi } from '../lib/api'

function statusColor(status: string) {
  if (status === 'active') return 'green'
  if (status === 'draining') return 'yellow'
  if (status === 'decommissioned') return 'gray'
  return 'red'
}

function stepColor(name: string, status: 'running' | 'ok' | 'error') {
  const normalized = name.toLowerCase()
  if (normalized.includes('cancel')) return status === 'error' ? 'red' : 'orange'
  if (normalized.includes('cleanup') || normalized.includes('destroy')) {
    return status === 'error' ? 'red' : 'teal'
  }
  if (status === 'ok') return 'green'
  if (status === 'error') return 'red'
  return 'blue'
}

export default function NodesPage() {
  const queryClient = useQueryClient()
  const [searchParams] = useSearchParams()
  const [registerOpen, registerModal] = useDisclosure(false)
  const [provisionOpen, provisionModal] = useDisclosure(false)
  const [nodeActionReason, setNodeActionReason] = useState('Operator requested status change')

  const [formName, setFormName] = useState('')
  const [formAddress, setFormAddress] = useState('')
  const [formRegion, setFormRegion] = useState('us-west-sea')
  const [formMaxInstances, setFormMaxInstances] = useState('50')
  const [slug, setSlug] = useState('')
  const [customer, setCustomer] = useState('')
  const [provisionEnvironment, setProvisionEnvironment] = useState('prod')
  const [provisionRegion, setProvisionRegion] = useState('us-west-sea')
  const [provisionChannel, setProvisionChannel] = useState<'stable' | 'beta'>('stable')
  const [provisionProfile, setProvisionProfile] = useState('standard')
  const [apiImageOverride, setApiImageOverride] = useState('')
  const [uiImageOverride, setUiImageOverride] = useState('')
  const [approvalRef, setApprovalRef] = useState('')
  const [idempotencyKey, setIdempotencyKey] = useState('')
  const [preferredNodeId, setPreferredNodeId] = useState<string | null>(null)
  const [dryRun, setDryRun] = useState(true)
  const [liveConfirmSlug, setLiveConfirmSlug] = useState('')
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null)

  const nodesQuery = useQuery({
    queryKey: ['control', 'nodes'],
    queryFn: controlApi.getNodes,
  })

  const jobsQuery = useQuery({
    queryKey: ['control', 'provisioning-jobs'],
    queryFn: () => controlApi.getProvisioningJobs(1, 25),
    refetchInterval: 5000,
  })
  const reaperStatusQuery = useQuery({
    queryKey: ['control', 'provisioning-reaper-status'],
    queryFn: controlApi.getProvisioningReaperStatus,
    refetchInterval: 5000,
  })
  const jobStepsQuery = useQuery({
    queryKey: ['control', 'provisioning-job-steps', selectedJobId],
    queryFn: () => controlApi.getProvisioningJobSteps(selectedJobId ?? ''),
    enabled: Boolean(selectedJobId),
    refetchInterval: 3000,
  })
  const preflightQuery = useQuery({
    queryKey: ['control', 'provision-preflight', provisionRegion, preferredNodeId],
    queryFn: () =>
      controlApi.getProvisionPreflight({
        region: provisionRegion,
        preferredNodeId: preferredNodeId ?? undefined,
      }),
    enabled: provisionOpen,
    refetchInterval: 5000,
  })
  const settingsQuery = useQuery({
    queryKey: ['control', 'settings'],
    queryFn: controlApi.getSettings,
  })
  const selectedJobFromQuery = searchParams.get('job')
  const jobs = jobsQuery.data?.items ?? []

  useEffect(() => {
    if (!selectedJobFromQuery) return
    const exists = jobs.some((job) => job.id === selectedJobFromQuery)
    if (exists && selectedJobId !== selectedJobFromQuery) {
      setSelectedJobId(selectedJobFromQuery)
    }
  }, [jobs, selectedJobFromQuery, selectedJobId])

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['control', 'nodes'] }),
      queryClient.invalidateQueries({ queryKey: ['control', 'provisioning-jobs'] }),
    ])
  }

  const handleRegister = async () => {
    await controlApi.registerNode({
      name: formName,
      address: formAddress,
      region: formRegion,
      maxInstances: Math.max(1, Number(formMaxInstances) || 1),
      labels: { provider: 'manual' },
    })
    notifications.show({ title: 'Node registered', message: formName })
    setFormName('')
    setFormAddress('')
    setFormRegion('us-west-sea')
    setFormMaxInstances('50')
    registerModal.close()
    await refresh()
  }

  const handleNodeAction = async (
    nodeId: string,
    action: 'drain' | 'activate' | 'decommission'
  ) => {
    await controlApi.updateNodeState(nodeId, action, nodeActionReason)
    notifications.show({ title: 'Node updated', message: `${nodeId} -> ${action}` })
    await refresh()
  }

  const handleRetry = async (jobId: string) => {
    await controlApi.retryProvisioningJob(jobId)
    notifications.show({ title: 'Retry started', message: jobId })
    setSelectedJobId(jobId)
    await refresh()
  }

  const handleCancel = async (jobId: string) => {
    await controlApi.cancelProvisioningJob(jobId)
    notifications.show({ title: 'Cancel requested', message: jobId })
    setSelectedJobId(jobId)
    await refresh()
  }

  const handleProvision = async () => {
    if (!dryRun && liveConfirmSlug.trim() !== slug.trim()) {
      notifications.show({
        color: 'red',
        title: 'Live provisioning confirmation required',
        message: 'Type the exact slug to confirm live provisioning.',
      })
      return
    }
    const job = await controlApi.provisionInstance({
      slug,
      customer,
      environment: provisionEnvironment,
      region: provisionRegion,
      channel: provisionChannel,
      profile: provisionProfile,
      apiImageOverride: apiImageOverride.trim() || undefined,
      uiImageOverride: uiImageOverride.trim() || undefined,
      approvalRef: approvalRef.trim() || undefined,
      idempotencyKey: idempotencyKey.trim() || undefined,
      preferredNodeId: preferredNodeId ?? undefined,
      dryRun,
    })
    notifications.show({
      title: 'Provision submitted',
      message: `${job.id} (${job.status})${dryRun ? ' [dry-run]' : ' [live]'}`,
    })
    setSelectedJobId(job.id)
    provisionModal.close()
    setSlug('')
    setCustomer('')
    setProvisionEnvironment('prod')
    setProvisionChannel('stable')
    setProvisionProfile('standard')
    setApiImageOverride('')
    setUiImageOverride('')
    setApprovalRef('')
    setIdempotencyKey('')
    setPreferredNodeId(null)
    setDryRun(true)
    setLiveConfirmSlug('')
    await refresh()
  }

  if (nodesQuery.isLoading || jobsQuery.isLoading) return <LoadingState message="Loading nodes and jobs..." />
  if (nodesQuery.isError || jobsQuery.isError) return <ErrorState message="Unable to load node control data." />

  const nodes = nodesQuery.data ?? []
  const regionOptions = Array.from(
    new Set([
      'us-west-sea',
      settingsQuery.data?.region ?? '',
      ...nodes.map((node) => node.region),
      'us-east',
      'us-west',
      'eu-west',
    ])
  ).filter((item) => item.length > 0)

  return (
    <Stack gap="md">
      <PageHeader
        title="Nodes & Provisioning"
        description="Cluster node lifecycle and instance provisioning jobs."
        rightSection={
          <Group>
            <Button variant="light" onClick={provisionModal.open}>
              Provision instance
            </Button>
            <Button onClick={registerModal.open}>Register node</Button>
          </Group>
        }
      />

      <Card padding="md">
        <Group justify="space-between" mb="xs">
          <Text fw={600}>Provisioning worker</Text>
          <Badge color={reaperStatusQuery.data?.enabled ? 'green' : 'gray'}>
            {reaperStatusQuery.data?.enabled ? 'enabled' : 'disabled'}
          </Badge>
        </Group>
        {reaperStatusQuery.isLoading ? (
          <LoadingState message="Loading worker status..." />
        ) : reaperStatusQuery.isError ? (
          <ErrorState message="Unable to load provisioning worker status." />
        ) : (
          <Group gap="lg">
            <Text size="sm">
              Timeout: <Text span fw={600}>{reaperStatusQuery.data?.runningTimeoutSeconds}s</Text>
            </Text>
            <Text size="sm">
              Reaper interval: <Text span fw={600}>{reaperStatusQuery.data?.reaperIntervalSeconds}s</Text>
            </Text>
            <Text size="sm">
              Last run:{' '}
              <Text span fw={600}>
                {reaperStatusQuery.data?.lastRunAt
                  ? new Date(reaperStatusQuery.data.lastRunAt).toLocaleString()
                  : 'never'}
              </Text>
            </Text>
            <Text size="sm">
              Last reaped: <Text span fw={600}>{reaperStatusQuery.data?.lastReapedCount ?? 0}</Text>
            </Text>
            <Text size="sm">
              Total reaped: <Text span fw={600}>{reaperStatusQuery.data?.totalReapedCount ?? 0}</Text>
            </Text>
          </Group>
        )}
      </Card>

      <Card padding="md">
        <Stack gap="sm">
          <Group>
            <TextInput
              label="Action reason"
              value={nodeActionReason}
              onChange={(event) => setNodeActionReason(event.currentTarget.value)}
              style={{ minWidth: 420 }}
            />
            <Button variant="light" onClick={refresh} mt={24}>
              Refresh
            </Button>
          </Group>
          {nodes.length === 0 ? (
            <EmptyState message="No nodes registered." />
          ) : (
            <CompactTable>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Node</Table.Th>
                  <Table.Th>Address</Table.Th>
                  <Table.Th>Region</Table.Th>
                  <Table.Th>Status</Table.Th>
                  <Table.Th>Capacity</Table.Th>
                  <Table.Th>Actions</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {nodes.map((node) => (
                  <Table.Tr key={node.id}>
                    <Table.Td>
                      <Text fw={600}>{node.name}</Text>
                      <Text size="xs" c="dimmed">
                        {node.id}
                      </Text>
                    </Table.Td>
                    <Table.Td>{node.address}</Table.Td>
                    <Table.Td>{node.region}</Table.Td>
                    <Table.Td>
                      <Badge color={statusColor(node.status)}>{node.status}</Badge>
                    </Table.Td>
                    <Table.Td>
                      {node.currentInstances}/{node.maxInstances}
                      {node.latestCapacity ? (
                        <Text size="xs" c="dimmed">
                          CPU {node.latestCapacity.cpuUsedMillicores}/{node.latestCapacity.cpuAllocatableMillicores}m
                          {' · '}RAM {node.latestCapacity.memoryUsedMb}/{node.latestCapacity.memoryAllocatableMb}MB
                        </Text>
                      ) : null}
                    </Table.Td>
                    <Table.Td>
                      <Group gap={6}>
                        <Button size="xs" variant="light" onClick={() => handleNodeAction(node.id, 'activate')}>
                          Activate
                        </Button>
                        <Button size="xs" variant="light" color="yellow" onClick={() => handleNodeAction(node.id, 'drain')}>
                          Drain
                        </Button>
                        <Button
                          size="xs"
                          variant="light"
                          color="red"
                          onClick={() => handleNodeAction(node.id, 'decommission')}
                        >
                          Decommission
                        </Button>
                      </Group>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </CompactTable>
          )}
        </Stack>
      </Card>

      <Card padding="md">
        <Text fw={600} mb="sm">
          Provisioning jobs
        </Text>
        {jobs.length === 0 ? (
          <EmptyState message="No provisioning jobs yet." />
        ) : (
          <CompactTable>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Job</Table.Th>
                <Table.Th>Slug</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th>Profile</Table.Th>
                <Table.Th>Idempotency</Table.Th>
                <Table.Th>Node</Table.Th>
                <Table.Th>Instance</Table.Th>
                <Table.Th>Created</Table.Th>
                <Table.Th>Actions</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {jobs.map((job) => (
                <Table.Tr key={job.id}>
                  <Table.Td>{job.id}</Table.Td>
                  <Table.Td>{job.slug}</Table.Td>
                  <Table.Td>
                    <Badge color={job.status === 'succeeded' ? 'green' : job.status === 'failed' ? 'red' : 'blue'}>
                      {job.status}
                    </Badge>
                    {job.cancelRequested ? (
                      <Text size="xs" c="orange" mt={2}>
                        cancel requested
                      </Text>
                    ) : null}
                  </Table.Td>
                  <Table.Td>{job.profile}</Table.Td>
                  <Table.Td>
                    <Text size="xs" c="dimmed">
                      {job.idempotencyKey || '-'}
                    </Text>
                  </Table.Td>
                  <Table.Td>{job.nodeId ?? '-'}</Table.Td>
                  <Table.Td>{job.instanceId ?? '-'}</Table.Td>
                  <Table.Td>{new Date(job.createdAt).toLocaleString()}</Table.Td>
                  <Table.Td>
                    <Group gap={6}>
                      <Button size="xs" variant="light" onClick={() => setSelectedJobId(job.id)}>
                        View steps
                      </Button>
                      <Button size="xs" variant="light" disabled={job.status !== 'failed'} onClick={() => handleRetry(job.id)}>
                        Retry
                      </Button>
                      <Button
                        size="xs"
                        variant="light"
                        color="orange"
                        disabled={job.status !== 'pending' && job.status !== 'running'}
                        onClick={() => handleCancel(job.id)}
                      >
                        Cancel
                      </Button>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </CompactTable>
        )}
      </Card>

      <Card padding="md">
        <Group justify="space-between" mb="sm">
          <Text fw={600}>Provisioning job steps</Text>
          <Text size="xs" c="dimmed">
            {selectedJobId ? `job: ${selectedJobId}` : 'select a job'}
          </Text>
        </Group>
        {!selectedJobId ? (
          <EmptyState message="Select a provisioning job to view live steps." />
        ) : jobStepsQuery.isLoading ? (
          <LoadingState message="Loading step events..." />
        ) : (jobStepsQuery.data ?? []).length === 0 ? (
          <EmptyState message="No step events yet for this job." />
        ) : (
          <Stack gap="xs">
            {(jobStepsQuery.data ?? []).map((step) => (
              <Group key={step.id} justify="space-between" align="flex-start">
                <Stack gap={2}>
                  <Group gap={8}>
                    <Badge
                      size="xs"
                      color={stepColor(step.name, step.status)}
                    >
                      {step.status}
                    </Badge>
                    <Text size="sm" fw={600}>
                      {step.name}
                    </Text>
                  </Group>
                  <Text size="sm">{step.message}</Text>
                </Stack>
                <Text size="xs" c="dimmed">
                  {new Date(step.timestamp).toLocaleString()}
                </Text>
              </Group>
            ))}
          </Stack>
        )}
      </Card>

      <Modal opened={registerOpen} onClose={registerModal.close} title="Register node">
        <Stack>
          <TextInput label="Node name" value={formName} onChange={(event) => setFormName(event.currentTarget.value)} required />
          <TextInput
            label="Address"
            value={formAddress}
            onChange={(event) => setFormAddress(event.currentTarget.value)}
            placeholder="10.0.0.25"
            required
          />
          <Select
            label="Region"
            data={regionOptions}
            value={formRegion}
            onChange={(value) => setFormRegion(value ?? 'us-west-sea')}
          />
          <TextInput
            label="Max instances"
            value={formMaxInstances}
            onChange={(event) => setFormMaxInstances(event.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button variant="light" onClick={registerModal.close}>
              Cancel
            </Button>
            <Button onClick={handleRegister} disabled={!formName.trim() || !formAddress.trim()}>
              Register
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={provisionOpen} onClose={provisionModal.close} title="Provision instance">
        <Stack>
          <TextInput
            label="Customer name"
            value={customer}
            onChange={(event) => setCustomer(event.currentTarget.value)}
            required
          />
          <TextInput
            label="Slug"
            value={slug}
            onChange={(event) => setSlug(event.currentTarget.value.toLowerCase())}
            placeholder="acme"
            required
          />
          <Select
            label="Environment"
            data={[
              { value: 'prod', label: 'prod' },
              { value: 'staging', label: 'staging' },
              { value: 'dev', label: 'dev' },
            ]}
            value={provisionEnvironment}
            onChange={(value) => setProvisionEnvironment(value ?? 'prod')}
          />
          <Select
            label="Region"
            data={regionOptions}
            value={provisionRegion}
            onChange={(value) => setProvisionRegion(value ?? 'us-west-sea')}
          />
          <Select
            label="Channel"
            data={[
              { value: 'stable', label: 'stable' },
              { value: 'beta', label: 'beta' },
            ]}
            value={provisionChannel}
            onChange={(value) =>
              setProvisionChannel((value as 'stable' | 'beta' | null) ?? 'stable')
            }
          />
          <Select
            label="Provisioning profile"
            data={[
              { value: 'standard', label: 'standard - balanced default' },
              { value: 'high-memory', label: 'high-memory - larger memory limits' },
              { value: 'high-throughput', label: 'high-throughput - extra replicas' },
            ]}
            value={provisionProfile}
            onChange={(value) => setProvisionProfile(value ?? 'standard')}
          />
          <TextInput
            label="API image override (optional)"
            placeholder="ghcr.io/dannoetc/baseliner-api:tenant-v2"
            value={apiImageOverride}
            onChange={(event) => setApiImageOverride(event.currentTarget.value)}
          />
          <TextInput
            label="UI image override (optional)"
            placeholder="ghcr.io/dannoetc/baseliner-ui:tenant-v2"
            value={uiImageOverride}
            onChange={(event) => setUiImageOverride(event.currentTarget.value)}
          />
          <TextInput
            label="Idempotency key (optional)"
            placeholder="provision-tenant-0001"
            value={idempotencyKey}
            onChange={(event) => setIdempotencyKey(event.currentTarget.value)}
            description="Reuse the same key to safely replay the same request without creating duplicate jobs."
          />
          <Select
            label="Preferred node"
            data={nodes.map((node) => ({
              value: node.id,
              label: `${node.name} (${node.region})`,
            }))}
            value={preferredNodeId}
            onChange={setPreferredNodeId}
            clearable
          />
          {preflightQuery.isLoading ? (
            <Alert color="blue" variant="light">
              Checking scheduler capacity...
            </Alert>
          ) : preflightQuery.data ? (
            <Alert color={preflightQuery.data.schedulable ? 'green' : 'red'} variant="light">
              {preflightQuery.data.schedulable
                ? `Schedulable: selected node ${preflightQuery.data.selectedNodeId}`
                : 'No schedulable target for current region/preferences.'}
              {preflightQuery.data.reasons.length > 0 ? (
                <Text size="xs" mt={6}>
                  {preflightQuery.data.reasons.join(' | ')}
                </Text>
              ) : null}
            </Alert>
          ) : null}
          <Checkbox
            label="Dry run (do not create live tenant resources)"
            checked={dryRun}
            onChange={(event) => setDryRun(event.currentTarget.checked)}
          />
          {!dryRun ? (
            <Stack gap={6}>
              <Alert color="orange" variant="light">
                Live provisioning will create Kubernetes resources and DNS-targeted tenant endpoints.
              </Alert>
              <TextInput
                label={`Type slug "${slug || 'tenant-slug'}" to confirm live provisioning`}
                value={liveConfirmSlug}
                onChange={(event) => setLiveConfirmSlug(event.currentTarget.value)}
                placeholder={slug || 'tenant-slug'}
              />
              <TextInput
                label="Approval reference (required for live runs)"
                placeholder="CAB-2026-0218-01"
                value={approvalRef}
                onChange={(event) => setApprovalRef(event.currentTarget.value)}
              />
            </Stack>
          ) : null}
          <Text size="xs" c="dimmed">
            Default mode is dry-run. Switch off dry-run and confirm slug for a live create.
          </Text>
          <Group justify="flex-end">
            <Button variant="light" onClick={provisionModal.close}>
              Cancel
            </Button>
            <Button
              onClick={handleProvision}
              disabled={
                !slug.trim() ||
                !customer.trim() ||
                !preflightQuery.data?.schedulable ||
                (!dryRun &&
                  (liveConfirmSlug.trim() !== slug.trim() || approvalRef.trim().length === 0))
              }
            >
              Start
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
