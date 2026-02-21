import {
  Alert,
  Anchor,
  Badge,
  Button,
  Card,
  Checkbox,
  Divider,
  Grid,
  Group,
  Modal,
  Progress,
  ScrollArea,
  rem,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
  ThemeIcon,
  Timeline,
} from '@mantine/core'
import { useDisclosure, useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import {
  IconAlertTriangle,
  IconCheck,
  IconClock,
  IconExternalLink,
  IconPlayerPlay,
  IconLock,
  IconRefresh,
  IconServer,
  IconShieldLock,
  IconTrash,
} from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ChannelBadge, HealthBadge, SyncBadge } from '../components/Badges'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import { controlApi } from '../lib/api'

function ratioPercent(used: number, total: number) {
  if (!Number.isFinite(total) || total <= 0) return 0
  const raw = (used / total) * 100
  return Math.max(0, Math.min(100, Math.round(raw)))
}

function eventPresentation(type: 'sync' | 'freeze' | 'alert' | 'heartbeat') {
  if (type === 'alert') return { color: 'red', label: 'Alert', icon: <IconAlertTriangle size={11} /> }
  if (type === 'freeze') return { color: 'orange', label: 'Freeze', icon: <IconLock size={11} /> }
  if (type === 'sync') return { color: 'blue', label: 'Sync', icon: <IconRefresh size={11} /> }
  return { color: 'green', label: 'Heartbeat', icon: <IconPlayerPlay size={11} /> }
}

function stepPresentation(status: 'running' | 'ok' | 'error') {
  if (status === 'ok') return { color: 'green', icon: <IconCheck size={11} /> }
  if (status === 'error') return { color: 'red', icon: <IconAlertTriangle size={11} /> }
  return { color: 'blue', icon: <IconClock size={11} /> }
}

export default function InstanceDetailPage() {
  const { instanceId } = useParams()
  const navigate = useNavigate()
  const isLargeLayout = useMediaQuery('(min-width: 1200px)')
  const [syncModalOpen, syncModal] = useDisclosure(false)
  const [freezeModalOpen, freezeModal] = useDisclosure(false)
  const [moveModalOpen, moveModal] = useDisclosure(false)
  const [deleteModalOpen, deleteModal] = useDisclosure(false)
  const [metadataModalOpen, metadataModal] = useDisclosure(false)
  const [keycloakModalOpen, keycloakModal] = useDisclosure(false)
  const [syncReason, setSyncReason] = useState('')
  const [freezeReason, setFreezeReason] = useState('')
  const [moveReason, setMoveReason] = useState('Rebalance capacity')
  const [deleteReason, setDeleteReason] = useState('')
  const [metadataReason, setMetadataReason] = useState('Operator metadata update')
  const [metadataEnvironment, setMetadataEnvironment] = useState<'dev' | 'prod'>('prod')
  const [metadataLabels, setMetadataLabels] = useState('')
  const [keycloakReason, setKeycloakReason] = useState('Enable Keycloak SSO for dev instance')
  const [keycloakIssuerUrl, setKeycloakIssuerUrl] = useState('')
  const [keycloakClientId, setKeycloakClientId] = useState('control-ui')
  const [keycloakClientSecret, setKeycloakClientSecret] = useState('')
  const [keycloakScopes, setKeycloakScopes] = useState('openid profile email')
  const [keycloakForceProd, setKeycloakForceProd] = useState(false)
  const [keycloakExportAdminKey, setKeycloakExportAdminKey] = useState(false)
  const [targetNodeId, setTargetNodeId] = useState<string | null>(null)
  const paneMinHeight = isLargeLayout ? 620 : 460
  const [activePanel, setActivePanel] = useState<'overview' | 'feed' | 'provisioning' | 'metrics' | 'audit'>(
    'overview'
  )

  const query = useQuery({
    queryKey: ['control', 'instances', instanceId],
    queryFn: () => controlApi.getInstanceDetail(instanceId ?? ''),
    enabled: Boolean(instanceId),
  })
  const placementQuery = useQuery({
    queryKey: ['control', 'instances', instanceId, 'placement'],
    queryFn: () => controlApi.getInstancePlacement(instanceId ?? ''),
    enabled: Boolean(instanceId),
  })
  const nodesQuery = useQuery({
    queryKey: ['control', 'nodes'],
    queryFn: controlApi.getNodes,
  })
  const provisioningJobQuery = useQuery({
    queryKey: ['control', 'instances', instanceId, 'provisioning-job'],
    queryFn: () => controlApi.getInstanceProvisioningJob(instanceId ?? ''),
    enabled: Boolean(instanceId),
  })
  const provisioningStepsQuery = useQuery({
    queryKey: ['control', 'provisioning-job-steps', provisioningJobQuery.data?.id],
    queryFn: () => controlApi.getProvisioningJobSteps(provisioningJobQuery.data?.id ?? ''),
    enabled: Boolean(provisioningJobQuery.data?.id),
  })
  const placedNodeDetailQuery = useQuery({
    queryKey: ['control', 'instances', instanceId, 'placement-node', placementQuery.data?.nodeId],
    queryFn: () => controlApi.getNode(placementQuery.data?.nodeId ?? ''),
    enabled: Boolean(placementQuery.data?.nodeId),
  })

  if (query.isLoading) return <LoadingState message="Loading instance..." />
  if (query.isError || !query.data) return <ErrorState message="Unable to load instance." />

  const instance = query.data

  const handleSync = async () => {
    await controlApi.triggerSync(instance.id, syncReason || 'Manual sync request')
    notifications.show({ title: 'Sync triggered', message: 'Sync requested.' })
    syncModal.close()
    setSyncReason('')
  }

  const handleFreeze = async () => {
    await controlApi.setFreeze(instance.id, !instance.frozen, freezeReason || 'Freeze toggle')
    notifications.show({
      title: instance.frozen ? 'Instance unfrozen' : 'Instance frozen',
      message: instance.customer,
    })
    freezeModal.close()
    setFreezeReason('')
  }

  const handleMove = async () => {
    if (!targetNodeId) return
    await controlApi.moveInstance(instance.id, targetNodeId, moveReason || 'Operator move')
    notifications.show({ title: 'Instance moved', message: `${instance.customer} moved to ${targetNodeId}` })
    moveModal.close()
  }

  const handleDelete = async () => {
    await controlApi.deleteInstance(
      instance.id,
      deleteReason || 'Operator deprovision request',
      { keepData: false, keepDatabase: false, keepDns: false }
    )
    notifications.show({
      title: 'Instance deprovisioned',
      message: `${instance.customer} deleted.`,
    })
    deleteModal.close()
    navigate('/instances')
  }

  const handleUpdateMetadata = async () => {
    const labels = Object.fromEntries(
      metadataLabels
        .split('\n')
        .map((line) => line.trim())
        .filter((line) => line.length > 0)
        .map((line) => {
          const delimiter = line.includes('=') ? '=' : ':'
          const [rawKey, ...rawValueParts] = line.split(delimiter)
          return [rawKey.trim(), rawValueParts.join(delimiter).trim()]
        })
        .filter(([key]) => key.length > 0)
    )
    await controlApi.updateInstanceMetadata(instance.id, {
      reason: metadataReason || 'Operator metadata update',
      environment: metadataEnvironment,
      labels,
    })
    notifications.show({ title: 'Metadata updated', message: `${instance.customer} updated.` })
    metadataModal.close()
    await query.refetch()
  }

  const handleEnableKeycloak = async () => {
    const result = await controlApi.enableInstanceKeycloak(instance.id, {
      reason: keycloakReason || 'Enable Keycloak SSO',
      force: keycloakForceProd,
      issuerUrl: keycloakIssuerUrl.trim() || undefined,
      clientId: keycloakClientId.trim() || undefined,
      clientSecret: keycloakClientSecret.trim() || undefined,
      scopes: keycloakScopes.trim() || undefined,
      exportAdminKey: keycloakExportAdminKey,
    })
    notifications.show({ title: 'Keycloak wired', message: result.message })
    if (result.adminKeyExported && result.adminKey) {
      await navigator.clipboard.writeText(result.adminKey)
      notifications.show({ title: 'Admin key copied', message: 'Copied to clipboard.' })
    }
    keycloakModal.close()
    await query.refetch()
  }

  return (
    <Stack gap="md">
      <PageHeader
        title={instance.customer}
        description={`Instance ${instance.slug} • ${instance.environment} • ${instance.region}`}
        rightSection={
          <Group>
            <Button
              variant="light"
              leftSection={<IconRefresh size={16} />}
              onClick={() =>
                void Promise.all([
                  query.refetch(),
                  placementQuery.refetch(),
                  provisioningJobQuery.refetch(),
                  provisioningStepsQuery.refetch(),
                  placedNodeDetailQuery.refetch(),
                ])
              }
            >
              Refresh
            </Button>
            <Button
              component="a"
              href={instance.tenantUrl}
              target="_blank"
              leftSection={<IconExternalLink size={16} />}
              variant="light"
            >
              Open Tenant UI
            </Button>
          </Group>
        }
      />

      <SummaryChips
        items={[
          { label: 'Devices', value: instance.metrics.devices },
          { label: 'Policies', value: instance.metrics.policies },
          { label: 'Runs 24h', value: instance.metrics.runs24h },
          { label: 'Failures 24h', value: instance.metrics.failures24h },
          { label: 'Node Assigned', value: placementQuery.data?.nodeId ? 1 : 0 },
          { label: 'Frozen', value: instance.frozen ? 1 : 0 },
          { label: 'SSO Enabled', value: instance.keycloakEnabled ? 1 : 0 },
          { label: 'DB Healthy', value: instance.databaseStatus === 'healthy' ? 1 : 0 },
        ]}
      />

      <Card padding="md">
        <Grid gutter="md" align="stretch">
          <Grid.Col span={{ base: 12, lg: 7 }} style={{ display: 'flex' }}>
            <Card withBorder padding="sm" radius="md" style={{ flex: 1, minHeight: paneMinHeight }}>
              <Stack gap="sm">
                <SegmentedControl
                  size="xs"
                  value={activePanel}
                  onChange={(value) =>
                    setActivePanel(value as 'overview' | 'feed' | 'provisioning' | 'metrics' | 'audit')
                  }
                  data={[
                    { label: 'Overview', value: 'overview' },
                    { label: 'Feed', value: 'feed' },
                    { label: 'Provisioning', value: 'provisioning' },
                    { label: 'Metrics', value: 'metrics' },
                    { label: 'Audit', value: 'audit' },
                  ]}
                />

                {activePanel === 'overview' ? (
                  <>
                    <SimpleGrid cols={{ base: 1, md: 2, xl: 4 }} spacing="sm">
                      <Card padding="sm">
                        <Text size="xs" c="dimmed">Devices</Text>
                        <Text fw={700} size="lg">{instance.metrics.devices}</Text>
                      </Card>
                      <Card padding="sm">
                        <Text size="xs" c="dimmed">Policies</Text>
                        <Text fw={700} size="lg">{instance.metrics.policies}</Text>
                      </Card>
                      <Card padding="sm">
                        <Text size="xs" c="dimmed">Runs (24h)</Text>
                        <Text fw={700} size="lg">{instance.metrics.runs24h}</Text>
                      </Card>
                      <Card padding="sm">
                        <Text size="xs" c="dimmed">Failures (24h)</Text>
                        <Text fw={700} size="lg">{instance.metrics.failures24h}</Text>
                      </Card>
                    </SimpleGrid>

                    <Card padding="sm">
                      <Group justify="space-between" mb="sm">
                        <Text fw={600}>Placement & capacity</Text>
                        <Badge variant="light" color={placementQuery.data?.nodeId ? 'blue' : 'gray'}>
                          {placementQuery.data?.nodeId ? 'assigned' : 'unassigned'}
                        </Badge>
                      </Group>
                      {!placementQuery.data?.nodeId ? (
                        <EmptyState message="Instance is not currently assigned to a node." />
                      ) : placedNodeDetailQuery.isLoading ? (
                        <LoadingState message="Loading node utilization..." />
                      ) : placedNodeDetailQuery.isError || !placedNodeDetailQuery.data ? (
                        <ErrorState message="Unable to load placement node details." />
                      ) : (
                        <Stack gap="sm">
                          <Group justify="space-between" gap={6}>
                            <Group gap={6}>
                              <IconServer size={15} />
                              <Text fw={600} size="sm">{placedNodeDetailQuery.data.name}</Text>
                            </Group>
                            <Group gap={6}>
                              <Badge size="xs">{placedNodeDetailQuery.data.region}</Badge>
                              <Anchor size="xs" component={Link} to={`/nodes?node=${encodeURIComponent(placedNodeDetailQuery.data.id)}`}>
                                Node history
                              </Anchor>
                            </Group>
                          </Group>
                          {(() => {
                            const cap = placedNodeDetailQuery.data.latestCapacity ?? placedNodeDetailQuery.data.capacitySnapshots?.[0] ?? null
                            if (!cap) return <Alert color="yellow" variant="light">Node has not reported utilization snapshots yet.</Alert>
                            const cpuPct = ratioPercent(cap.cpuUsedMillicores, cap.cpuAllocatableMillicores)
                            const memoryPct = ratioPercent(cap.memoryUsedMb, cap.memoryAllocatableMb)
                            const diskPct = ratioPercent(cap.diskUsedGb, cap.diskAllocatableGb)
                            return (
                              <Stack gap={6}>
                                <Group justify="space-between" gap="xs">
                                  <Text size="xs" fw={600}>CPU</Text>
                                  <Text size="xs">{cap.cpuUsedMillicores}/{cap.cpuAllocatableMillicores}m ({cpuPct}%)</Text>
                                </Group>
                                <Progress value={cpuPct} color={cpuPct >= 90 ? 'red' : cpuPct >= 75 ? 'orange' : 'green'} />
                                <Group justify="space-between" gap="xs">
                                  <Text size="xs" fw={600}>Memory</Text>
                                  <Text size="xs">{cap.memoryUsedMb}/{cap.memoryAllocatableMb} MB ({memoryPct}%)</Text>
                                </Group>
                                <Progress value={memoryPct} color={memoryPct >= 90 ? 'red' : memoryPct >= 75 ? 'orange' : 'green'} />
                                <Group justify="space-between" gap="xs">
                                  <Text size="xs" fw={600}>Disk</Text>
                                  <Text size="xs">{cap.diskUsedGb}/{cap.diskAllocatableGb} GB ({diskPct}%)</Text>
                                </Group>
                                <Progress value={diskPct} color={diskPct >= 90 ? 'red' : diskPct >= 75 ? 'orange' : 'green'} />
                                <Text size="xs" c="dimmed">Snapshot {new Date(cap.timestamp).toLocaleString()}</Text>
                              </Stack>
                            )
                          })()}
                        </Stack>
                      )}
                    </Card>

                    <Card padding="sm">
                      <Group justify="space-between" mb="sm">
                        <Text fw={600}>Recent events</Text>
                        <Text size="xs" c="dimmed">{instance.recentEvents.length} events</Text>
                      </Group>
                      {instance.recentEvents.length === 0 ? (
                        <EmptyState message="No recent events." />
                      ) : (
                        <ScrollArea h={340}>
                          <Timeline bulletSize={20} lineWidth={2} active={-1}>
                            {instance.recentEvents.map((event) => {
                              const presentation = eventPresentation(event.type)
                              return (
                                <Timeline.Item
                                  key={event.id}
                                  bullet={<ThemeIcon radius="xl" size={20} variant="light" color={presentation.color}>{presentation.icon}</ThemeIcon>}
                                  title={
                                    <Group gap={8}>
                                      <Text fw={600}>{event.message}</Text>
                                      <Badge size="xs" variant="light" color={presentation.color}>{presentation.label}</Badge>
                                    </Group>
                                  }
                                >
                                  <Text size="xs" c="dimmed" mt={2}>{new Date(event.timestamp).toLocaleString()}</Text>
                                </Timeline.Item>
                              )
                            })}
                          </Timeline>
                        </ScrollArea>
                      )}
                    </Card>
                  </>
                ) : null}

                {activePanel === 'feed' ? (
                  <Card padding="sm">
                    <Stack gap="sm">
                      <Group justify="space-between">
                        <Text fw={600}>Feed status</Text>
                        <Button size="xs" variant="light" onClick={syncModal.open}>Sync now</Button>
                      </Group>
                      <Text size="sm">Last checked: {new Date(instance.feedStatus.lastCheckedAt).toLocaleString()}</Text>
                      <Text size="sm">Last applied revision: {instance.feedStatus.lastAppliedRevision}</Text>
                      {instance.feedStatus.lastError ? <Text size="sm" c="red">Error: {instance.feedStatus.lastError}</Text> : null}
                    </Stack>
                  </Card>
                ) : null}

                {activePanel === 'metrics' ? (
                  <Card padding="sm">
                    <Text size="sm" c="dimmed">Metrics summary (MVP-lite)</Text>
                    <Divider my="sm" />
                    <Group>
                      <Text size="sm">Runs (24h): {instance.metrics.runs24h}</Text>
                      <Text size="sm">Failures (24h): {instance.metrics.failures24h}</Text>
                    </Group>
                  </Card>
                ) : null}

                {activePanel === 'provisioning' ? (
                  <Card padding="sm">
                    <Group justify="space-between" mb="sm">
                      <Text fw={600}>Provisioning step timeline</Text>
                      {provisioningJobQuery.data ? (
                        <Anchor component={Link} to={`/nodes?job=${encodeURIComponent(provisioningJobQuery.data.id)}`}>
                          Open full history
                        </Anchor>
                      ) : null}
                    </Group>
                    {!provisioningJobQuery.data ? (
                      <EmptyState message="No provisioning job is currently linked to this instance." />
                    ) : provisioningStepsQuery.isLoading ? (
                      <LoadingState message="Loading provisioning steps..." />
                    ) : provisioningStepsQuery.isError ? (
                      <ErrorState message="Unable to load provisioning step timeline." />
                    ) : (provisioningStepsQuery.data ?? []).length === 0 ? (
                      <EmptyState message="No step events yet for this job." />
                    ) : (
                      <ScrollArea h={560}>
                        <Timeline bulletSize={20} lineWidth={2} active={-1}>
                          {(provisioningStepsQuery.data ?? []).map((step) => {
                            const presentation = stepPresentation(step.status)
                            return (
                              <Timeline.Item
                                key={step.id}
                                bullet={<ThemeIcon radius="xl" size={20} variant="light" color={presentation.color}>{presentation.icon}</ThemeIcon>}
                                title={
                                  <Group gap={8}>
                                    <Text fw={600}>{step.name}</Text>
                                    <Badge size="xs" variant="light" color={presentation.color}>{step.status}</Badge>
                                  </Group>
                                }
                              >
                                <Text size="sm">{step.message}</Text>
                                <Text size="xs" c="dimmed" mt={2}>{new Date(step.timestamp).toLocaleString()}</Text>
                              </Timeline.Item>
                            )
                          })}
                        </Timeline>
                      </ScrollArea>
                    )}
                  </Card>
                ) : null}

                {activePanel === 'audit' ? (
                  <Card padding="sm">
                    <Text size="sm" c="dimmed">Audit trail filtering will appear here.</Text>
                  </Card>
                ) : null}
              </Stack>
            </Card>
          </Grid.Col>

          <Grid.Col span={{ base: 12, lg: 5 }} style={{ display: 'flex' }}>
            <Card padding="md" withBorder radius="md" style={{ flex: 1, minHeight: paneMinHeight }}>
              <Stack gap="sm">
                <Group justify="space-between" align="flex-start">
                  <Stack gap={2}>
                    <Text fw={700}>{instance.customer}</Text>
                    <Text size="sm" c="dimmed">{instance.id}</Text>
                  </Stack>
                  <Group gap={6}>
                    <HealthBadge status={instance.health} />
                    <SyncBadge status={instance.syncStatus} />
                  </Group>
                </Group>

                <Group gap="xs">
                  <ChannelBadge channel={instance.channel} />
                  {instance.frozen ? <Badge color="gray">Frozen</Badge> : null}
                </Group>

                <SimpleGrid cols={2} spacing="sm">
                  <Card padding="sm">
                    <Text size="xs" c="dimmed">Environment</Text>
                    <Text fw={700} size="sm">{instance.environment}</Text>
                  </Card>
                  <Card padding="sm">
                    <Text size="xs" c="dimmed">Region</Text>
                    <Text fw={700} size="sm">{instance.region}</Text>
                  </Card>
                  <Card padding="sm">
                    <Text size="xs" c="dimmed">Last revision</Text>
                    <Text fw={700} size="sm">{instance.lastRevision}</Text>
                  </Card>
                  <Card padding="sm">
                    <Text size="xs" c="dimmed">Last heartbeat</Text>
                    <Text fw={700} size="sm">{new Date(instance.lastHeartbeat).toLocaleTimeString()}</Text>
                  </Card>
                  <Card padding="sm">
                    <Text size="xs" c="dimmed">Last sync</Text>
                    <Text fw={700} size="sm">{new Date(instance.feedStatus.lastCheckedAt).toLocaleTimeString()}</Text>
                  </Card>
                  <Card padding="sm">
                    <Text size="xs" c="dimmed">Placement</Text>
                    <Text fw={700} size="sm">{placementQuery.data?.nodeId ?? 'unassigned'}</Text>
                  </Card>
                </SimpleGrid>

                <Text size="xs" c="dimmed">Provisioning job:</Text>
                <Text size="sm">
                  {provisioningJobQuery.data ? (
                    <Anchor component={Link} to={`/nodes?job=${encodeURIComponent(provisioningJobQuery.data.id)}`}>
                      {provisioningJobQuery.data.id} ({provisioningJobQuery.data.status})
                    </Anchor>
                  ) : (
                    'n/a'
                  )}
                </Text>

                <Text size="xs" c="dimmed">Tags:</Text>
                <Group gap={6}>
                  {Object.keys(instance.labels ?? {}).length === 0 ? (
                    <Text size="xs" c="dimmed">none</Text>
                  ) : (
                    Object.entries(instance.labels).map(([key, value]) => (
                      <Badge key={key} size="xs" variant="light" color="gray">{key}:{value}</Badge>
                    ))
                  )}
                </Group>

                <Divider my={4} />
                <Text fw={600}>Instance actions</Text>
                <Group wrap="wrap">
                  <Button leftSection={<IconRefresh size={16} />} onClick={syncModal.open} size="xs">Trigger Sync</Button>
                  <Button leftSection={<IconLock size={16} />} variant="light" color={instance.frozen ? 'gray' : 'red'} onClick={freezeModal.open} size="xs">
                    {instance.frozen ? 'Unfreeze' : 'Freeze'}
                  </Button>
                  <Button variant="light" onClick={moveModal.open} size="xs">Move Node</Button>
                  <Button
                    variant="light"
                    size="xs"
                    leftSection={<IconShieldLock size={16} />}
                    color={instance.environment === 'dev' ? 'blue' : 'gray'}
                    onClick={() => {
                      setKeycloakForceProd(false)
                      setKeycloakExportAdminKey(false)
                      keycloakModal.open()
                    }}
                  >
                    Wire Keycloak SSO
                  </Button>
                  <Button
                    variant="light"
                    size="xs"
                    onClick={() => {
                      setMetadataEnvironment(instance.environment === 'dev' ? 'dev' : 'prod')
                      setMetadataLabels(
                        Object.entries(instance.labels ?? {})
                          .map(([key, value]) => `${key}=${value}`)
                          .join('\n')
                      )
                      metadataModal.open()
                    }}
                  >
                    Edit Metadata
                  </Button>
                  <Button leftSection={<IconTrash size={16} />} variant="light" color="red" onClick={deleteModal.open} size="xs">
                    Deprovision
                  </Button>
                </Group>
              </Stack>
            </Card>
          </Grid.Col>
        </Grid>
      </Card>

      <Modal opened={syncModalOpen} onClose={syncModal.close} title="Trigger sync">
        <Stack>
          <Text size="sm" c="dimmed">
            Trigger a feed sync for {instance.customer}.
          </Text>
          <Textarea
            label="Reason"
            placeholder="Optional reason for audit trail"
            value={syncReason}
            onChange={(event) => setSyncReason(event.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button variant="light" onClick={syncModal.close}>
              Cancel
            </Button>
            <Button onClick={handleSync}>Trigger sync</Button>
          </Group>
        </Stack>
      </Modal>

      <Modal
        opened={freezeModalOpen}
        onClose={freezeModal.close}
        title={instance.frozen ? 'Unfreeze instance' : 'Freeze instance'}
      >
        <Stack>
          <Text size="sm" c="dimmed">
            {instance.frozen
              ? 'Unfreeze to resume automatic feed sync.'
              : 'Frozen instances stop applying new feed revisions.'}
          </Text>
          <Textarea
            label="Reason"
            placeholder="Reason required"
            value={freezeReason}
            onChange={(event) => setFreezeReason(event.currentTarget.value)}
            required
          />
          <Group justify="flex-end">
            <Button variant="light" onClick={freezeModal.close}>
              Cancel
            </Button>
            <Button onClick={handleFreeze} disabled={!freezeReason.trim()}>
              {instance.frozen ? 'Unfreeze' : 'Freeze'}
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={moveModalOpen} onClose={moveModal.close} title="Move instance">
        <Stack>
          <Text size="sm" c="dimmed">
            Move {instance.customer} to another active node.
          </Text>
          <Select
            label="Target node"
            placeholder="Select node"
            data={(nodesQuery.data ?? []).map((node) => ({
              value: node.id,
              label: `${node.name} (${node.region}) ${node.currentInstances}/${node.maxInstances}`,
            }))}
            value={targetNodeId}
            onChange={setTargetNodeId}
          />
          <Textarea
            label="Reason"
            value={moveReason}
            onChange={(event) => setMoveReason(event.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button variant="light" onClick={moveModal.close}>
              Cancel
            </Button>
            <Button onClick={handleMove} disabled={!targetNodeId || !moveReason.trim()}>
              Move
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={deleteModalOpen} onClose={deleteModal.close} title="Deprovision instance">
        <Stack>
          <Text size="sm" c="dimmed">
            This will delete tenant runtime resources and remove this instance from the control
            plane.
          </Text>
          <Textarea
            label="Reason"
            placeholder="Reason required"
            value={deleteReason}
            onChange={(event) => setDeleteReason(event.currentTarget.value)}
            required
          />
          <Group justify="flex-end">
            <Button variant="light" onClick={deleteModal.close}>
              Cancel
            </Button>
            <Button color="red" onClick={handleDelete} disabled={!deleteReason.trim()}>
              Deprovision
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={metadataModalOpen} onClose={metadataModal.close} title="Edit instance metadata">
        <Stack>
          <Select
            label="Environment"
            data={[
              { value: 'prod', label: 'prod' },
              { value: 'dev', label: 'dev' },
            ]}
            value={metadataEnvironment}
            onChange={(value) => setMetadataEnvironment((value as 'dev' | 'prod' | null) ?? 'prod')}
          />
          <Textarea
            label="Tags (one per line, key=value)"
            minRows={4}
            value={metadataLabels}
            onChange={(event) => setMetadataLabels(event.currentTarget.value)}
            placeholder={'tier=gold\nowner=ops'}
          />
          <Textarea
            label="Reason"
            value={metadataReason}
            onChange={(event) => setMetadataReason(event.currentTarget.value)}
            required
          />
          <Group justify="flex-end">
            <Button variant="light" onClick={metadataModal.close}>
              Cancel
            </Button>
            <Button onClick={handleUpdateMetadata} disabled={!metadataReason.trim()}>
              Save metadata
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={keycloakModalOpen} onClose={keycloakModal.close} title="Wire Keycloak SSO">
        <Stack>
          <Text size="sm" c="dimmed">
            Configures tenant OIDC through the tenant admin API. Default policy is dev-only.
          </Text>
          <TextInput
            label="Issuer URL (optional)"
            placeholder="https://keycloak.baseliner.online/realms/baseliner-control"
            value={keycloakIssuerUrl}
            onChange={(event) => setKeycloakIssuerUrl(event.currentTarget.value)}
          />
          <TextInput
            label="Client ID"
            value={keycloakClientId}
            onChange={(event) => setKeycloakClientId(event.currentTarget.value)}
          />
          <TextInput
            label="Client secret (optional)"
            value={keycloakClientSecret}
            onChange={(event) => setKeycloakClientSecret(event.currentTarget.value)}
          />
          <TextInput
            label="Scopes"
            value={keycloakScopes}
            onChange={(event) => setKeycloakScopes(event.currentTarget.value)}
          />
          <Checkbox
            label="Allow non-dev instance (force)"
            checked={keycloakForceProd}
            onChange={(event) => setKeycloakForceProd(event.currentTarget.checked)}
            disabled={instance.environment === 'dev'}
          />
          <Checkbox
            label="Export/copy admin key if server policy permits (unsafe)"
            checked={keycloakExportAdminKey}
            onChange={(event) => setKeycloakExportAdminKey(event.currentTarget.checked)}
          />
          <Textarea
            label="Reason"
            value={keycloakReason}
            onChange={(event) => setKeycloakReason(event.currentTarget.value)}
            required
          />
          <Group justify="flex-end">
            <Button variant="light" onClick={keycloakModal.close}>
              Cancel
            </Button>
            <Button onClick={handleEnableKeycloak} disabled={!keycloakReason.trim()}>
              Enable
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
