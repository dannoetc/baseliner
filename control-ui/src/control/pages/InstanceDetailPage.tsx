import {
  Anchor,
  Badge,
  Button,
  Card,
  Divider,
  Group,
  Modal,
  Select,
  SimpleGrid,
  Stack,
  Tabs,
  Text,
  Textarea,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconExternalLink, IconLock, IconRefresh, IconTrash } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ChannelBadge, HealthBadge, SyncBadge } from '../components/Badges'
import PageHeader from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import { controlApi } from '../lib/api'

export default function InstanceDetailPage() {
  const { instanceId } = useParams()
  const navigate = useNavigate()
  const [syncModalOpen, syncModal] = useDisclosure(false)
  const [freezeModalOpen, freezeModal] = useDisclosure(false)
  const [moveModalOpen, moveModal] = useDisclosure(false)
  const [deleteModalOpen, deleteModal] = useDisclosure(false)
  const [syncReason, setSyncReason] = useState('')
  const [freezeReason, setFreezeReason] = useState('')
  const [moveReason, setMoveReason] = useState('Rebalance capacity')
  const [deleteReason, setDeleteReason] = useState('')
  const [targetNodeId, setTargetNodeId] = useState<string | null>(null)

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

  return (
    <Stack gap="md">
      <PageHeader
        title={instance.customer}
        description={`Instance ${instance.slug} • ${instance.environment} • ${instance.region}`}
        rightSection={
          <Group>
            <Button
              component="a"
              href={instance.tenantUrl}
              target="_blank"
              leftSection={<IconExternalLink size={16} />}
              variant="light"
            >
              Open Tenant UI
            </Button>
            <Button leftSection={<IconRefresh size={16} />} onClick={syncModal.open}>
              Trigger Sync
            </Button>
            <Button
              leftSection={<IconLock size={16} />}
              variant="light"
              color={instance.frozen ? 'gray' : 'red'}
              onClick={freezeModal.open}
            >
              {instance.frozen ? 'Unfreeze' : 'Freeze'}
            </Button>
            <Button variant="light" onClick={moveModal.open}>
              Move Node
            </Button>
            <Button
              leftSection={<IconTrash size={16} />}
              variant="light"
              color="red"
              onClick={deleteModal.open}
            >
              Deprovision
            </Button>
          </Group>
        }
      />

      <Card padding="md">
        <Group justify="space-between">
          <Group gap="xs">
            <HealthBadge status={instance.health} />
            <SyncBadge status={instance.syncStatus} />
            <ChannelBadge channel={instance.channel} />
            {instance.frozen && <Badge color="gray">Frozen</Badge>}
          </Group>
          <Text size="sm" c="dimmed">
            Last heartbeat: {new Date(instance.lastHeartbeat).toLocaleString()}
          </Text>
        </Group>
        <Text size="xs" c="dimmed" mt="sm">
          Node placement: {placementQuery.data?.nodeId ?? 'unassigned'}
        </Text>
        <Text size="xs" c="dimmed">
          Provisioning job:{' '}
          {provisioningJobQuery.data ? (
            <Anchor component={Link} to={`/nodes?job=${encodeURIComponent(provisioningJobQuery.data.id)}`}>
              {provisioningJobQuery.data.id} ({provisioningJobQuery.data.status})
            </Anchor>
          ) : (
            'n/a'
          )}
        </Text>
      </Card>

      <Tabs defaultValue="overview">
        <Tabs.List>
          <Tabs.Tab value="overview">Overview</Tabs.Tab>
          <Tabs.Tab value="feed">Feed & Library</Tabs.Tab>
          <Tabs.Tab value="metrics">Metrics</Tabs.Tab>
          <Tabs.Tab value="audit">Audit</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="overview" pt="md">
          <SimpleGrid cols={{ base: 1, md: 4 }} spacing="md">
            <Card padding="md">
              <Text size="xs" c="dimmed">
                Devices
              </Text>
              <Text fw={700} size="lg">
                {instance.metrics.devices}
              </Text>
            </Card>
            <Card padding="md">
              <Text size="xs" c="dimmed">
                Policies
              </Text>
              <Text fw={700} size="lg">
                {instance.metrics.policies}
              </Text>
            </Card>
            <Card padding="md">
              <Text size="xs" c="dimmed">
                Runs (24h)
              </Text>
              <Text fw={700} size="lg">
                {instance.metrics.runs24h}
              </Text>
            </Card>
            <Card padding="md">
              <Text size="xs" c="dimmed">
                Failures (24h)
              </Text>
              <Text fw={700} size="lg">
                {instance.metrics.failures24h}
              </Text>
            </Card>
          </SimpleGrid>

          <Card padding="md" mt="md">
            <Text fw={600} mb="sm">
              Recent events
            </Text>
            {instance.recentEvents.length === 0 ? (
              <EmptyState message="No recent events." />
            ) : (
              <Stack gap="sm">
                {instance.recentEvents.map((event) => (
                  <Group key={event.id} justify="space-between">
                    <Text size="sm">{event.message}</Text>
                    <Text size="xs" c="dimmed">
                      {new Date(event.timestamp).toLocaleString()}
                    </Text>
                  </Group>
                ))}
              </Stack>
            )}
          </Card>
        </Tabs.Panel>

        <Tabs.Panel value="feed" pt="md">
          <Card padding="md">
            <Stack gap="sm">
              <Group justify="space-between">
                <Text fw={600}>Feed status</Text>
                <Button size="xs" variant="light" onClick={syncModal.open}>
                  Sync now
                </Button>
              </Group>
              <Text size="sm">Last checked: {new Date(instance.feedStatus.lastCheckedAt).toLocaleString()}</Text>
              <Text size="sm">Last applied revision: {instance.feedStatus.lastAppliedRevision}</Text>
              {instance.feedStatus.lastError && (
                <Text size="sm" c="red">
                  Error: {instance.feedStatus.lastError}
                </Text>
              )}
            </Stack>
          </Card>
        </Tabs.Panel>

        <Tabs.Panel value="metrics" pt="md">
          <Card padding="md">
            <Text size="sm" c="dimmed">
              Metrics summary (MVP-lite)
            </Text>
            <Divider my="sm" />
            <Group>
              <Text size="sm">Runs (24h): {instance.metrics.runs24h}</Text>
              <Text size="sm">Failures (24h): {instance.metrics.failures24h}</Text>
            </Group>
          </Card>
        </Tabs.Panel>

        <Tabs.Panel value="audit" pt="md">
          <Card padding="md">
            <Text size="sm" c="dimmed">
              Audit trail filtering will appear here.
            </Text>
          </Card>
        </Tabs.Panel>
      </Tabs>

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
    </Stack>
  )
}
