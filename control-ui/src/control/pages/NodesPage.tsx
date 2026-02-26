import {
  Alert,
  Badge,
  Box,
  Button,
  Card,
  Checkbox,
  Divider,
  Grid,
  Group,
  Modal,
  Progress,
  ScrollArea,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
  ThemeIcon,
  Timeline,
  rem,
} from '@mantine/core'
import { useDisclosure, useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import {
  IconArrowBack,
  IconArrowForward,
  IconClock,
  IconCopy,
  IconPlayerPause,
  IconPlayerPlay,
  IconPlugConnected,
  IconRefresh,
  IconServerOff,
} from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import {
  controlApi,
  type NodeOnboardingTokenSummary,
  type NodeSummary,
  type ProvisioningJob,
} from '../lib/api'

type WorkspaceMode = 'nodes' | 'jobs'

function nodeStatusColor(status: string) {
  if (status === 'active') return 'olive'
  if (status === 'draining') return 'orange'
  if (status === 'decommissioned') return 'gray'
  return 'red'
}

function jobStatusColor(status: ProvisioningJob['status']) {
  if (status === 'succeeded') return 'olive'
  if (status === 'failed') return 'red'
  if (status === 'running') return 'olive'
  return 'blue'
}

function readinessStatusColor(status: ProvisioningJob['readinessStatus'] | ProvisioningJob['dnsStatus']) {
  if (status === 'ok') return 'olive'
  if (status === 'skipped') return 'gray'
  if (status === 'error') return 'red'
  return 'blue'
}

function stepColor(name: string, status: 'running' | 'ok' | 'error') {
  const normalized = name.toLowerCase()
  if (normalized.includes('cancel')) return status === 'error' ? 'red' : 'orange'
  if (normalized.includes('cleanup') || normalized.includes('destroy')) {
    return status === 'error' ? 'red' : 'olive'
  }
  if (status === 'ok') return 'olive'
  if (status === 'error') return 'red'
  return 'blue'
}

function nodeActionIcon(action: 'activate' | 'drain' | 'decommission') {
  if (action === 'activate') return <IconPlayerPlay size={15} />
  if (action === 'drain') return <IconPlayerPause size={15} />
  return <IconServerOff size={15} />
}

function ratioPercent(used: number, total: number) {
  if (!Number.isFinite(total) || total <= 0) return 0
  const raw = (used / total) * 100
  return Math.max(0, Math.min(100, Math.round(raw)))
}

function HealthMetric({ label, value }: { label: string; value: string | number }) {
  return (
    <Card padding="sm" style={{ background: 'var(--mantine-color-gray-1)' }}>
      <Text size="xs" tt="uppercase" fw={700} c="gray.7" style={{ letterSpacing: '0.06em' }}>
        {label}
      </Text>
      <Text fw={700} size="lg">
        {value}
      </Text>
    </Card>
  )
}

export default function NodesPage() {
  const queryClient = useQueryClient()
  const [searchParams] = useSearchParams()
  const isLargeLayout = useMediaQuery('(min-width: 1200px)')
  const [workspaceMode, setWorkspaceMode] = useState<WorkspaceMode>('nodes')

  const [registerOpen, registerModal] = useDisclosure(false)
  const [onboardingOpen, onboardingModal] = useDisclosure(false)
  const [provisionOpen, provisionModal] = useDisclosure(false)
  const [nodeActionReason, setNodeActionReason] = useState('Operator requested status change')

  const [formName, setFormName] = useState('')
  const [formAddress, setFormAddress] = useState('')
  const [formRegion, setFormRegion] = useState('us-west-sea')
  const [formMaxInstances, setFormMaxInstances] = useState('50')
  const [onboardingRegion, setOnboardingRegion] = useState('us-west-sea')
  const [onboardingMaxInstances, setOnboardingMaxInstances] = useState('50')
  const [onboardingTtlSeconds, setOnboardingTtlSeconds] = useState('900')
  const [onboardingLabels, setOnboardingLabels] = useState('provider=linode')
  const [onboardingBootstrapNodeName, setOnboardingBootstrapNodeName] = useState('')
  const [onboardingK3sUrl, setOnboardingK3sUrl] = useState('')
  const [onboardingK3sToken, setOnboardingK3sToken] = useState('')
  const [onboardingK3sNodeName, setOnboardingK3sNodeName] = useState('')
  const [onboardingResult, setOnboardingResult] = useState<{
    token: string
    expiresAt: string
    bootstrapScript: string
  } | null>(null)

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

  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null)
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

  const selectedNodeQuery = useQuery({
    queryKey: ['control', 'node', selectedNodeId],
    queryFn: () => controlApi.getNode(selectedNodeId ?? ''),
    enabled: Boolean(selectedNodeId),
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

  const onboardingTokensQuery = useQuery({
    queryKey: ['control', 'node-onboarding-tokens'],
    queryFn: controlApi.getNodeOnboardingTokens,
    refetchInterval: onboardingOpen ? 5000 : false,
  })

  const selectedJobFromQuery = searchParams.get('job')
  const selectedNodeFromQuery = searchParams.get('node')
  const nodes = nodesQuery.data ?? []
  const jobs = jobsQuery.data?.items ?? []

  useEffect(() => {
    if (!selectedNodeId && nodes.length > 0) {
      setSelectedNodeId(nodes[0].id)
    }
  }, [nodes, selectedNodeId])

  useEffect(() => {
    if (!selectedJobId && jobs.length > 0) {
      setSelectedJobId(jobs[0].id)
    }
  }, [jobs, selectedJobId])

  useEffect(() => {
    if (!selectedJobFromQuery) return
    const exists = jobs.some((job) => job.id === selectedJobFromQuery)
    if (exists) {
      setSelectedJobId(selectedJobFromQuery)
      setWorkspaceMode('jobs')
    }
  }, [jobs, selectedJobFromQuery])

  useEffect(() => {
    if (!selectedNodeFromQuery) return
    const exists = nodes.some((node) => node.id === selectedNodeFromQuery)
    if (exists) {
      setSelectedNodeId(selectedNodeFromQuery)
      setWorkspaceMode('nodes')
    }
  }, [nodes, selectedNodeFromQuery])

  const selectedNodeSummary = useMemo(
    () => nodes.find((node) => node.id === selectedNodeId) ?? null,
    [nodes, selectedNodeId]
  )
  const selectedJob = useMemo(
    () => jobs.find((job) => job.id === selectedJobId) ?? null,
    [jobs, selectedJobId]
  )

  const paneMinHeight = isLargeLayout ? 660 : 460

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

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['control', 'nodes'] }),
      queryClient.invalidateQueries({ queryKey: ['control', 'provisioning-jobs'] }),
      queryClient.invalidateQueries({ queryKey: ['control', 'provisioning-reaper-status'] }),
    ])
  }

  const selectNodeByOffset = (offset: number) => {
    if (nodes.length === 0) return
    const idx = Math.max(
      0,
      selectedNodeId ? nodes.findIndex((node) => node.id === selectedNodeId) : 0
    )
    const safeIdx = idx < 0 ? 0 : idx
    const next = Math.min(nodes.length - 1, Math.max(0, safeIdx + offset))
    setSelectedNodeId(nodes[next].id)
  }

  const selectJobByOffset = (offset: number) => {
    if (jobs.length === 0) return
    const idx = Math.max(
      0,
      selectedJobId ? jobs.findIndex((job) => job.id === selectedJobId) : 0
    )
    const safeIdx = idx < 0 ? 0 : idx
    const next = Math.min(jobs.length - 1, Math.max(0, safeIdx + offset))
    setSelectedJobId(jobs[next].id)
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

    setWorkspaceMode('jobs')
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

  const parseLabelPairs = (raw: string): Record<string, string> => {
    return raw
      .split('\n')
      .map((line) => line.trim())
      .filter((line) => line.length > 0)
      .reduce<Record<string, string>>((acc, line) => {
        const idx = line.indexOf('=')
        if (idx <= 0) return acc
        const key = line.slice(0, idx).trim()
        const value = line.slice(idx + 1).trim()
        if (!key || !value) return acc
        acc[key] = value
        return acc
      }, {})
  }

  const handleGenerateOnboardingScript = async () => {
    try {
      const result = await controlApi.createNodeOnboardingToken({
        region: onboardingRegion,
        maxInstances: Math.max(1, Number(onboardingMaxInstances) || 1),
        ttlSeconds: Math.max(60, Number(onboardingTtlSeconds) || 900),
        labels: parseLabelPairs(onboardingLabels),
        bootstrapNodeName: onboardingBootstrapNodeName.trim() || undefined,
        k3sUrl: onboardingK3sUrl.trim() || undefined,
        k3sToken: onboardingK3sToken.trim() || undefined,
        k3sNodeName: onboardingK3sNodeName.trim() || undefined,
      })
      setOnboardingResult(result)
      notifications.show({
        title: 'Onboarding token generated',
        message: `Expires ${new Date(result.expiresAt).toLocaleString()}`,
      })
      await queryClient.invalidateQueries({ queryKey: ['control', 'node-onboarding-tokens'] })
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Failed to generate onboarding token.'
      notifications.show({ color: 'red', title: 'Onboarding failed', message })
    }
  }

  const handleCopyOnboardingScript = async () => {
    if (!onboardingResult) return
    await navigator.clipboard.writeText(onboardingResult.bootstrapScript)
    notifications.show({ title: 'Copied', message: 'Bootstrap script copied to clipboard.' })
  }

  const handleRevokeOnboardingToken = async (token: NodeOnboardingTokenSummary) => {
    try {
      await controlApi.revokeNodeOnboardingToken(token.id)
      notifications.show({ title: 'Onboarding token revoked', message: token.id })
      await queryClient.invalidateQueries({ queryKey: ['control', 'node-onboarding-tokens'] })
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Unable to revoke token.'
      notifications.show({ color: 'red', title: 'Revoke failed', message })
    }
  }

  if (nodesQuery.isLoading || jobsQuery.isLoading) {
    return <LoadingState message="Loading nodes and provisioning jobs..." />
  }

  if (nodesQuery.isError || jobsQuery.isError) {
    return <ErrorState message="Unable to load node control data." />
  }

  const totalCapacity = nodes.reduce((sum, node) => sum + node.maxInstances, 0)
  const usedCapacity = nodes.reduce((sum, node) => sum + node.currentInstances, 0)

  return (
    <Stack gap="md">
      <PageHeader
        title="Nodes & Provisioning"
        description="Node lifecycle management and tenant provisioning workflow."
        rightSection={
          <Group>
            <Button variant="light" onClick={refresh} leftSection={<IconRefresh size={15} />}>
              Refresh
            </Button>
            <Button variant="light" onClick={provisionModal.open} leftSection={<IconArrowForward size={15} />}>
              Provision instance
            </Button>
            <Button variant="light" onClick={onboardingModal.open} leftSection={<IconPlugConnected size={15} />}>
              Generate onboarding script
            </Button>
            <Button onClick={registerModal.open} leftSection={<IconPlugConnected size={15} />}>
              Register node
            </Button>
          </Group>
        }
      />

      <SimpleGrid cols={{ base: 1, md: 4 }} spacing="sm">
        <HealthMetric label="Nodes" value={nodes.length} />
        <HealthMetric label="Capacity" value={`${usedCapacity}/${totalCapacity}`} />
        <HealthMetric label="Provisioning Jobs" value={jobs.length} />
        <HealthMetric
          label="Worker"
          value={reaperStatusQuery.data?.enabled ? 'Enabled' : 'Disabled'}
        />
      </SimpleGrid>

      <Card padding="md">
        <Group justify="space-between" mb="sm">
          <Stack gap={0}>
            <Text fw={600}>Provisioning worker telemetry</Text>
            <Text size="sm" c="dimmed">
              Auto-reaper and timeout controls for stuck jobs.
            </Text>
          </Stack>
          <Badge variant="light" color={reaperStatusQuery.data?.enabled ? 'olive' : 'gray'}>
            {reaperStatusQuery.data?.enabled ? 'enabled' : 'disabled'}
          </Badge>
        </Group>

        {reaperStatusQuery.isLoading ? (
          <LoadingState message="Loading worker status..." />
        ) : reaperStatusQuery.isError ? (
          <ErrorState message="Unable to load provisioning worker status." />
        ) : (
          <SimpleGrid cols={{ base: 2, md: 5 }} spacing="sm">
            <HealthMetric label="Timeout" value={`${reaperStatusQuery.data?.runningTimeoutSeconds}s`} />
            <HealthMetric
              label="Interval"
              value={`${reaperStatusQuery.data?.reaperIntervalSeconds}s`}
            />
            <HealthMetric
              label="Last run"
              value={
                reaperStatusQuery.data?.lastRunAt
                  ? new Date(reaperStatusQuery.data.lastRunAt).toLocaleTimeString()
                  : 'never'
              }
            />
            <HealthMetric label="Last reaped" value={reaperStatusQuery.data?.lastReapedCount ?? 0} />
            <HealthMetric label="Total reaped" value={reaperStatusQuery.data?.totalReapedCount ?? 0} />
          </SimpleGrid>
        )}
      </Card>

      <Card padding="md">
        <Stack gap="sm">
          <Group justify="space-between" align="flex-end" wrap="wrap">
            <SegmentedControl
              value={workspaceMode}
              onChange={(value) => setWorkspaceMode(value as WorkspaceMode)}
              data={[
                { label: 'Node inventory', value: 'nodes' },
                { label: 'Provisioning queue', value: 'jobs' },
              ]}
            />
          </Group>

          <Grid gutter="md" align="stretch">
            <Grid.Col span={{ base: 12, lg: 7 }} style={{ display: 'flex' }}>
              <Card withBorder padding="sm" radius="md" style={{ flex: 1, minHeight: paneMinHeight }}>
                <Stack gap="xs" h="100%">
                  <Text size="xs" c="dimmed">
                    Tip: use Up/Down + Enter to inspect rows.
                  </Text>
                  <Box style={{ flex: 1, minHeight: 0 }}>
                    {workspaceMode === 'nodes' ? (
                      nodes.length === 0 ? (
                        <EmptyState message="No nodes registered." />
                      ) : (
                        <ScrollArea h="100%">
                          <CompactTable>
                            <Table.Thead>
                              <Table.Tr>
                                <Table.Th>Node</Table.Th>
                                <Table.Th>Status</Table.Th>
                                <Table.Th>Region</Table.Th>
                                <Table.Th>Capacity</Table.Th>
                                <Table.Th>Last heartbeat</Table.Th>
                              </Table.Tr>
                            </Table.Thead>
                            <Table.Tbody>
                              {nodes.map((node) => {
                                const active = selectedNodeId === node.id
                                return (
                                  <Table.Tr
                                    key={node.id}
                                    onClick={() => setSelectedNodeId(node.id)}
                                    tabIndex={0}
                                    aria-selected={active}
                                    onKeyDown={(event) => {
                                      if (event.key === 'Enter' || event.key === ' ') {
                                        event.preventDefault()
                                        setSelectedNodeId(node.id)
                                      }
                                      if (event.key === 'ArrowDown') {
                                        event.preventDefault()
                                        selectNodeByOffset(1)
                                      }
                                      if (event.key === 'ArrowUp') {
                                        event.preventDefault()
                                        selectNodeByOffset(-1)
                                      }
                                    }}
                                    style={{
                                      cursor: 'pointer',
                                      background: active
                                        ? 'var(--mantine-color-olive-0)'
                                        : 'transparent',
                                    }}
                                  >
                                    <Table.Td>
                                      <Text fw={700}>{node.name}</Text>
                                      <Text size="xs" c="dimmed">
                                        {node.id}
                                      </Text>
                                    </Table.Td>
                                    <Table.Td>
                                      <Badge variant="light" color={nodeStatusColor(node.status)}>
                                        {node.status}
                                      </Badge>
                                    </Table.Td>
                                    <Table.Td>{node.region}</Table.Td>
                                    <Table.Td>
                                      <Text fw={600} size="sm">
                                        {node.currentInstances}/{node.maxInstances}
                                      </Text>
                                    </Table.Td>
                                    <Table.Td>
                                      <Text size="sm">
                                        {new Date(node.lastHeartbeat).toLocaleString()}
                                      </Text>
                                    </Table.Td>
                                  </Table.Tr>
                                )
                              })}
                            </Table.Tbody>
                          </CompactTable>
                        </ScrollArea>
                      )
                    ) : jobs.length === 0 ? (
                      <EmptyState message="No provisioning jobs yet." />
                    ) : (
                      <ScrollArea h="100%">
                        <CompactTable>
                          <Table.Thead>
                            <Table.Tr>
                              <Table.Th>Job</Table.Th>
                              <Table.Th>Status</Table.Th>
                              <Table.Th>Target</Table.Th>
                              <Table.Th>Gate</Table.Th>
                              <Table.Th>Created</Table.Th>
                              <Table.Th>Mode</Table.Th>
                            </Table.Tr>
                          </Table.Thead>
                          <Table.Tbody>
                            {jobs.map((job) => {
                              const active = selectedJobId === job.id
                              return (
                                <Table.Tr
                                  key={job.id}
                                  onClick={() => setSelectedJobId(job.id)}
                                  tabIndex={0}
                                  aria-selected={active}
                                  onKeyDown={(event) => {
                                    if (event.key === 'Enter' || event.key === ' ') {
                                      event.preventDefault()
                                      setSelectedJobId(job.id)
                                    }
                                    if (event.key === 'ArrowDown') {
                                      event.preventDefault()
                                      selectJobByOffset(1)
                                    }
                                    if (event.key === 'ArrowUp') {
                                      event.preventDefault()
                                      selectJobByOffset(-1)
                                    }
                                  }}
                                  style={{
                                    cursor: 'pointer',
                                    background: active
                                      ? 'var(--mantine-color-olive-0)'
                                      : 'transparent',
                                  }}
                                >
                                  <Table.Td>
                                    <Text fw={700}>{job.slug}</Text>
                                    <Text size="xs" c="dimmed">
                                      {job.id}
                                    </Text>
                                  </Table.Td>
                                  <Table.Td>
                                    <Badge variant="light" color={jobStatusColor(job.status)}>
                                      {job.status}
                                    </Badge>
                                    {job.cancelRequested ? (
                                      <Text size="xs" c="orange" mt={4}>
                                        cancel requested
                                      </Text>
                                    ) : null}
                                  </Table.Td>
                                  <Table.Td>
                                    <Text size="sm">{job.nodeId ?? 'scheduler'}</Text>
                                    <Text size="xs" c="dimmed">
                                      profile {job.profile}
                                    </Text>
                                  </Table.Td>
                                  <Table.Td>
                                    <Group gap={6}>
                                      <Badge size="xs" variant="light" color={readinessStatusColor(job.dnsStatus)}>
                                        DNS {job.dnsStatus ?? '-'}
                                      </Badge>
                                      <Badge
                                        size="xs"
                                        variant="light"
                                        color={readinessStatusColor(job.readinessStatus)}
                                      >
                                        Ready {job.readinessStatus ?? '-'}
                                      </Badge>
                                    </Group>
                                  </Table.Td>
                                  <Table.Td>
                                    <Text size="sm">{new Date(job.createdAt).toLocaleString()}</Text>
                                  </Table.Td>
                                  <Table.Td>
                                    <Badge variant="light" color={job.dryRun ? 'gray' : 'orange'}>
                                      {job.dryRun ? 'dry run' : 'live'}
                                    </Badge>
                                  </Table.Td>
                                </Table.Tr>
                              )
                            })}
                          </Table.Tbody>
                        </CompactTable>
                      </ScrollArea>
                    )}
                  </Box>
                </Stack>
              </Card>
            </Grid.Col>

            <Grid.Col
              span={{ base: 12, lg: 5 }}
              style={isLargeLayout ? { position: 'sticky', top: rem(84), alignSelf: 'flex-start' } : undefined}
            >
              <Card padding="md" withBorder radius="md" style={{ minHeight: paneMinHeight }}>
                {workspaceMode === 'nodes' ? (
                  !selectedNodeSummary ? (
                    <EmptyState message="Select a node to inspect details." />
                  ) : selectedNodeQuery.isLoading ? (
                    <LoadingState message="Loading node details..." />
                  ) : selectedNodeQuery.isError || !selectedNodeQuery.data ? (
                    <ErrorState message="Unable to load selected node details." />
                  ) : (
                    <Stack gap="sm">
                      <Group justify="space-between" align="flex-start">
                        <Stack gap={2}>
                          <Text fw={700}>{selectedNodeQuery.data.name}</Text>
                          <Text size="sm" c="dimmed">
                            {selectedNodeQuery.data.id}
                          </Text>
                        </Stack>
                        <Badge variant="light" color={nodeStatusColor(selectedNodeQuery.data.status)}>
                          {selectedNodeQuery.data.status}
                        </Badge>
                      </Group>

                      <SimpleGrid cols={2} spacing="sm">
                        <HealthMetric label="Address" value={selectedNodeQuery.data.address} />
                        <HealthMetric label="Region" value={selectedNodeQuery.data.region} />
                        <HealthMetric
                          label="Capacity"
                          value={`${selectedNodeQuery.data.currentInstances}/${selectedNodeQuery.data.maxInstances}`}
                        />
                        <HealthMetric
                          label="Last heartbeat"
                          value={new Date(selectedNodeQuery.data.lastHeartbeat).toLocaleTimeString()}
                        />
                      </SimpleGrid>

                      {selectedNodeQuery.data.latestCapacity || selectedNodeQuery.data.capacitySnapshots[0] ? (
                        <Card padding="sm">
                          <Text size="xs" fw={700} tt="uppercase" c="dimmed" style={{ letterSpacing: 0.45 }}>
                            Current utilization
                          </Text>
                          {(() => {
                            const latestCapacity =
                              selectedNodeQuery.data.latestCapacity || selectedNodeQuery.data.capacitySnapshots[0]
                            const cpuPct = ratioPercent(
                              latestCapacity.cpuUsedMillicores,
                              latestCapacity.cpuAllocatableMillicores
                            )
                            const memoryPct = ratioPercent(
                              latestCapacity.memoryUsedMb,
                              latestCapacity.memoryAllocatableMb
                            )
                            const diskPct = ratioPercent(
                              latestCapacity.diskUsedGb,
                              latestCapacity.diskAllocatableGb
                            )
                            return (
                              <Stack gap={8} mt={6}>
                                <Group justify="space-between" gap="xs">
                                  <Text size="sm" fw={600}>
                                    CPU
                                  </Text>
                                  <Text size="sm">
                                    {latestCapacity.cpuUsedMillicores}/{latestCapacity.cpuAllocatableMillicores}m ({cpuPct}
                                    %)
                                  </Text>
                                </Group>
                                <Progress value={cpuPct} color={cpuPct >= 90 ? 'red' : cpuPct >= 75 ? 'orange' : 'olive'} />
                                <Group justify="space-between" gap="xs">
                                  <Text size="sm" fw={600}>
                                    Memory
                                  </Text>
                                  <Text size="sm">
                                    {latestCapacity.memoryUsedMb}/{latestCapacity.memoryAllocatableMb} MB ({memoryPct}%)
                                  </Text>
                                </Group>
                                <Progress
                                  value={memoryPct}
                                  color={memoryPct >= 90 ? 'red' : memoryPct >= 75 ? 'orange' : 'olive'}
                                />
                                <Group justify="space-between" gap="xs">
                                  <Text size="sm" fw={600}>
                                    Disk
                                  </Text>
                                  <Text size="sm">
                                    {latestCapacity.diskUsedGb}/{latestCapacity.diskAllocatableGb} GB ({diskPct}%)
                                  </Text>
                                </Group>
                                <Progress value={diskPct} color={diskPct >= 90 ? 'red' : diskPct >= 75 ? 'orange' : 'olive'} />
                                <Text size="xs" c="dimmed" mt={4}>
                                  Snapshot {new Date(latestCapacity.timestamp).toLocaleString()}
                                </Text>
                              </Stack>
                            )
                          })()}
                        </Card>
                      ) : (
                        <Alert color="yellow" variant="light">
                          No capacity metrics yet. Node heartbeat is present, but utilization snapshots have not been reported.
                        </Alert>
                      )}

                      <Divider my={4} />
                      <Text fw={600}>Node actions</Text>
                      <Textarea
                        label="Action reason"
                        value={nodeActionReason}
                        onChange={(event) => setNodeActionReason(event.currentTarget.value)}
                        autosize
                        minRows={2}
                      />
                      <Group>
                        {(['activate', 'drain', 'decommission'] as const).map((action) => (
                          <Button
                            key={action}
                            size="xs"
                            variant={action === 'activate' ? 'light' : 'default'}
                            color={action === 'decommission' ? 'red' : action === 'drain' ? 'orange' : 'olive'}
                            leftSection={nodeActionIcon(action)}
                            disabled={!nodeActionReason.trim()}
                            onClick={() => handleNodeAction(selectedNodeQuery.data.id, action)}
                          >
                            {action}
                          </Button>
                        ))}
                      </Group>

                      <Divider my={4} />
                      <Text fw={600}>Capacity history</Text>
                      {selectedNodeQuery.data.capacitySnapshots.length === 0 ? (
                        <EmptyState message="No capacity snapshots yet." />
                      ) : (
                        <Timeline bulletSize={18} lineWidth={2} active={0}>
                          {selectedNodeQuery.data.capacitySnapshots.slice(0, 8).map((snapshot) => (
                            <Timeline.Item
                              key={snapshot.id}
                              bullet={
                                <ThemeIcon radius="xl" size={18} variant="light" color="olive">
                                  <IconClock size={10} />
                                </ThemeIcon>
                              }
                              title={new Date(snapshot.timestamp).toLocaleString()}
                            >
                              <Text size="xs" c="dimmed">
                                {snapshot.instanceCount} instances, CPU {snapshot.cpuUsedMillicores}/
                                {snapshot.cpuAllocatableMillicores}m, RAM {snapshot.memoryUsedMb}/
                                {snapshot.memoryAllocatableMb}MB
                              </Text>
                            </Timeline.Item>
                          ))}
                        </Timeline>
                      )}
                    </Stack>
                  )
                ) : !selectedJob ? (
                  <EmptyState message="Select a job to inspect details and step timeline." />
                ) : (
                  <Stack gap="sm" h="100%">
                    <Group justify="space-between" align="flex-start">
                      <Stack gap={2}>
                        <Text fw={700}>{selectedJob.slug}</Text>
                        <Text size="sm" c="dimmed">
                          {selectedJob.id}
                        </Text>
                      </Stack>
                      <Badge variant="light" color={jobStatusColor(selectedJob.status)}>
                        {selectedJob.status}
                      </Badge>
                    </Group>

                    <SimpleGrid cols={2} spacing="sm">
                      <HealthMetric label="Profile" value={selectedJob.profile} />
                      <HealthMetric label="Mode" value={selectedJob.dryRun ? 'Dry run' : 'Live'} />
                      <HealthMetric label="Node" value={selectedJob.nodeId ?? '-'} />
                      <HealthMetric label="Instance" value={selectedJob.instanceId ?? '-'} />
                    </SimpleGrid>
                    <SimpleGrid cols={2} spacing="sm">
                      <HealthMetric
                        label="DNS gate"
                        value={selectedJob.dnsStatus ?? 'unknown'}
                      />
                      <HealthMetric
                        label="Readiness gate"
                        value={selectedJob.readinessStatus ?? 'unknown'}
                      />
                    </SimpleGrid>
                    {selectedJob.readinessPolicy ? (
                      <Text size="xs" c="dimmed">
                        Policy: {selectedJob.readinessPolicy}
                      </Text>
                    ) : null}
                    {selectedJob.verificationSummary ? (
                      <Alert color={selectedJob.readinessStatus === 'error' ? 'red' : 'blue'} variant="light">
                        {selectedJob.verificationSummary}
                      </Alert>
                    ) : null}

                    <Group wrap="wrap">
                      <Button
                        size="xs"
                        variant="light"
                        disabled={selectedJob.status !== 'failed'}
                        leftSection={<IconArrowBack size={14} />}
                        onClick={() => handleRetry(selectedJob.id)}
                      >
                        Retry
                      </Button>
                      <Button
                        size="xs"
                        color="orange"
                        variant="light"
                        disabled={selectedJob.status !== 'pending' && selectedJob.status !== 'running'}
                        leftSection={<IconPlayerPause size={14} />}
                        onClick={() => handleCancel(selectedJob.id)}
                      >
                        Cancel
                      </Button>
                    </Group>

                    <Divider my={4} />
                    <Text fw={600}>Step timeline</Text>
                    {jobStepsQuery.isLoading ? (
                      <LoadingState message="Loading step events..." />
                    ) : jobStepsQuery.isError ? (
                      <ErrorState message="Unable to load job steps." />
                    ) : (jobStepsQuery.data ?? []).length === 0 ? (
                      <EmptyState message="No step events yet for this job." />
                    ) : (
                      <ScrollArea h={310}>
                        <Timeline bulletSize={20} lineWidth={2} active={-1}>
                          {(jobStepsQuery.data ?? []).map((step) => (
                            <Timeline.Item
                              key={step.id}
                              bullet={
                                <ThemeIcon radius="xl" size={20} variant="light" color={stepColor(step.name, step.status)}>
                                  <IconClock size={11} />
                                </ThemeIcon>
                              }
                              title={`${step.name} (${step.status})`}
                            >
                              <Text size="sm">{step.message}</Text>
                              <Text size="xs" c="dimmed" mt={2}>
                                {new Date(step.timestamp).toLocaleString()}
                              </Text>
                            </Timeline.Item>
                          ))}
                        </Timeline>
                      </ScrollArea>
                    )}
                  </Stack>
                )}
              </Card>
            </Grid.Col>
          </Grid>
        </Stack>
      </Card>

      <Modal opened={registerOpen} onClose={registerModal.close} title="Register node">
        <Stack>
          <TextInput
            label="Node name"
            value={formName}
            onChange={(event) => setFormName(event.currentTarget.value)}
            required
          />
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

      <Modal
        opened={onboardingOpen}
        onClose={onboardingModal.close}
        title="Generate node onboarding script"
        size="lg"
      >
        <Stack>
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <Select
              label="Region"
              data={regionOptions}
              value={onboardingRegion}
              onChange={(value) => setOnboardingRegion(value ?? 'us-west-sea')}
            />
            <TextInput
              label="Max instances"
              value={onboardingMaxInstances}
              onChange={(event) => setOnboardingMaxInstances(event.currentTarget.value)}
            />
            <TextInput
              label="Token TTL (seconds)"
              value={onboardingTtlSeconds}
              onChange={(event) => setOnboardingTtlSeconds(event.currentTarget.value)}
            />
            <TextInput
              label="Bootstrap node name (optional)"
              placeholder="cpk8s-node-02"
              value={onboardingBootstrapNodeName}
              onChange={(event) => setOnboardingBootstrapNodeName(event.currentTarget.value)}
            />
            <TextInput
              label="k3s URL (optional)"
              placeholder="https://control.baseliner.online:6443"
              value={onboardingK3sUrl}
              onChange={(event) => setOnboardingK3sUrl(event.currentTarget.value)}
            />
            <TextInput
              label="k3s node name override (optional)"
              placeholder="cpk8s-node-02"
              value={onboardingK3sNodeName}
              onChange={(event) => setOnboardingK3sNodeName(event.currentTarget.value)}
            />
          </SimpleGrid>

          <TextInput
            label="k3s token (optional)"
            placeholder="K10..."
            value={onboardingK3sToken}
            onChange={(event) => setOnboardingK3sToken(event.currentTarget.value)}
          />

          <Textarea
            label="Labels (key=value per line)"
            minRows={3}
            value={onboardingLabels}
            onChange={(event) => setOnboardingLabels(event.currentTarget.value)}
          />

          <Group justify="space-between">
            <Text size="xs" c="dimmed">
              Script registers node in draining mode, then you can activate it after validation.
            </Text>
            <Group>
              <Button variant="light" onClick={onboardingModal.close}>
                Close
              </Button>
              <Button onClick={handleGenerateOnboardingScript}>Generate</Button>
            </Group>
          </Group>

          {onboardingResult ? (
            <Stack gap="xs">
              <Alert color="green" variant="light">
                Token expires at {new Date(onboardingResult.expiresAt).toLocaleString()}.
              </Alert>
              <TextInput label="Token" value={onboardingResult.token} readOnly />
              <Textarea
                label="Bootstrap script"
                minRows={12}
                value={onboardingResult.bootstrapScript}
                readOnly
              />
              <Group justify="flex-end">
                <Button
                  variant="light"
                  leftSection={<IconCopy size={15} />}
                  onClick={handleCopyOnboardingScript}
                >
                  Copy script
                </Button>
              </Group>
            </Stack>
          ) : null}

          <Divider my="xs" />
          <Stack gap="xs">
            <Group justify="space-between">
              <Text fw={600} size="sm">
                Issued onboarding tokens
              </Text>
              <Button
                size="compact-xs"
                variant="subtle"
                onClick={() =>
                  queryClient.invalidateQueries({ queryKey: ['control', 'node-onboarding-tokens'] })
                }
              >
                Refresh
              </Button>
            </Group>
            {onboardingTokensQuery.isLoading ? (
              <LoadingState message="Loading onboarding tokens..." />
            ) : onboardingTokensQuery.isError ? (
              <ErrorState message="Unable to load onboarding tokens." />
            ) : (onboardingTokensQuery.data ?? []).length === 0 ? (
              <EmptyState message="No onboarding tokens issued yet." />
            ) : (
              <ScrollArea h={220}>
                <CompactTable>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>Region</Table.Th>
                      <Table.Th>Capacity</Table.Th>
                      <Table.Th>Expires</Table.Th>
                      <Table.Th />
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {(onboardingTokensQuery.data ?? []).map((token) => (
                      <Table.Tr key={token.id}>
                        <Table.Td>
                          <Badge
                            size="xs"
                            variant="light"
                            color={
                              token.status === 'active'
                                ? 'olive'
                                : token.status === 'expired'
                                  ? 'red'
                                  : token.status === 'revoked'
                                    ? 'gray'
                                    : 'blue'
                            }
                          >
                            {token.status}
                          </Badge>
                        </Table.Td>
                        <Table.Td>{token.region}</Table.Td>
                        <Table.Td>{token.maxInstances}</Table.Td>
                        <Table.Td>{new Date(token.expiresAt).toLocaleString()}</Table.Td>
                        <Table.Td>
                          <Button
                            size="compact-xs"
                            variant="light"
                            color="red"
                            disabled={token.status !== 'active'}
                            onClick={() => handleRevokeOnboardingToken(token)}
                          >
                            Revoke
                          </Button>
                        </Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </CompactTable>
              </ScrollArea>
            )}
          </Stack>
        </Stack>
      </Modal>

      <Modal opened={provisionOpen} onClose={provisionModal.close} title="Provision instance" size="lg">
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
          <SimpleGrid cols={{ base: 1, md: 2 }}>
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
          </SimpleGrid>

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
            description="Reuse the same key to replay the same request safely."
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

          <Group justify="space-between" align="center">
            <Text size="xs" c="dimmed">
              Default mode is dry-run. Disable dry-run only for approved live provisioning.
            </Text>
            <Group>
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
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
