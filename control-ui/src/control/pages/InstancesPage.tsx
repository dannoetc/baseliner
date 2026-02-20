import {
  Anchor,
  Button,
  Card,
  Checkbox,
  Group,
  Menu,
  Modal,
  Pagination,
  SegmentedControl,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
  Textarea,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import {
  IconDotsVertical,
  IconExternalLink,
  IconListDetails,
  IconLock,
  IconLockOpen,
  IconRefresh,
  IconTrash,
} from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ChannelBadge, HealthBadge, SyncBadge } from '../components/Badges'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import { controlApi, type InstanceSummary } from '../lib/api'

type FreezeModalState = {
  instance?: InstanceSummary
  frozen: boolean
}

type QuickFilter = 'all' | 'offline' | 'failed' | 'frozen'

export default function InstancesPage() {
  const navigate = useNavigate()
  const [search, setSearch] = useState('')
  const [health, setHealth] = useState<InstanceSummary['health'] | null>(null)
  const [syncStatus, setSyncStatus] = useState<InstanceSummary['syncStatus'] | null>(null)
  const [channel, setChannel] = useState<InstanceSummary['channel'] | null>(null)
  const [region, setRegion] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const [quickFilter, setQuickFilter] = useState<QuickFilter>('all')
  const pageSize = 10

  const [freezeModalState, setFreezeModalState] = useState<FreezeModalState | null>(null)
  const [freezeReason, setFreezeReason] = useState('')
  const [syncModalOpen, syncModal] = useDisclosure(false)
  const [syncReason, setSyncReason] = useState('')
  const [syncTarget, setSyncTarget] = useState<InstanceSummary | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<InstanceSummary | null>(null)
  const [deleteReason, setDeleteReason] = useState('')
  const [deleteKeepData, setDeleteKeepData] = useState(false)
  const [deleteKeepDatabase, setDeleteKeepDatabase] = useState(false)
  const [deleteKeepDns, setDeleteKeepDns] = useState(false)

  const query = useQuery({
    queryKey: ['control', 'instances', search, health, syncStatus, channel, region, page, quickFilter],
    queryFn: () =>
      controlApi.getInstances({
        search,
        health: health ?? undefined,
        syncStatus: syncStatus ?? undefined,
        channel: channel ?? undefined,
        region: region || undefined,
        page,
        pageSize,
      }),
  })

  const regions = useMemo(() => ['us-east', 'us-west', 'eu-west'], [])

  const filteredItems = useMemo(() => {
    if (!query.data) return []
    switch (quickFilter) {
      case 'offline':
        return query.data.items.filter((instance) => instance.health === 'offline')
      case 'failed':
        return query.data.items.filter((instance) => instance.syncStatus === 'failed')
      case 'frozen':
        return query.data.items.filter((instance) => instance.frozen)
      default:
        return query.data.items
    }
  }, [query.data, quickFilter])

  const handleSync = async () => {
    if (!syncTarget) return
    await controlApi.triggerSync(syncTarget.id, syncReason || 'Manual sync request')
    notifications.show({
      title: 'Sync triggered',
      message: `Sync requested for ${syncTarget.customer}.`,
    })
    syncModal.close()
    setSyncReason('')
  }

  const handleFreeze = async () => {
    if (!freezeModalState?.instance) return
    await controlApi.setFreeze(
      freezeModalState.instance.id,
      freezeModalState.frozen,
      freezeReason || 'Manual freeze toggle'
    )
    notifications.show({
      title: freezeModalState.frozen ? 'Instance frozen' : 'Instance unfrozen',
      message: `${freezeModalState.instance.customer} updated.`,
    })
    setFreezeReason('')
    setFreezeModalState(null)
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    await controlApi.deleteInstance(deleteTarget.id, deleteReason || 'Operator deprovision request', {
      keepData: deleteKeepData,
      keepDatabase: deleteKeepDatabase,
      keepDns: deleteKeepDns,
    })
    notifications.show({
      title: 'Instance deprovisioned',
      message: `${deleteTarget.customer} deleted.`,
    })
    setDeleteTarget(null)
    setDeleteReason('')
    setDeleteKeepData(false)
    setDeleteKeepDatabase(false)
    setDeleteKeepDns(false)
    await query.refetch()
  }

  const handleOpenProvisioningJob = async (instance: InstanceSummary) => {
    const job = await controlApi.getInstanceProvisioningJob(instance.id)
    if (!job) {
      notifications.show({
        color: 'yellow',
        title: 'No provisioning job',
        message: `${instance.customer} has no tracked provisioning job.`,
      })
      return
    }
    navigate(`/nodes?job=${encodeURIComponent(job.id)}`)
  }

  return (
    <Stack gap="md">
      <PageHeader title="Instances" description="Fleet inventory and tenant actions." />

      <Card padding="md">
        <Stack gap="sm">
          <Group align="flex-end">
            <TextInput
              label="Search"
              placeholder="Customer, slug, or instance ID"
              value={search}
              onChange={(event) => setSearch(event.currentTarget.value)}
            />
            <Select
              label="Health"
              data={['healthy', 'degraded', 'offline']}
              value={health}
            onChange={(value) => setHealth(value as InstanceSummary['health'] | null)}
              clearable
            />
            <Select
              label="Sync status"
              data={['synced', 'pending', 'failed', 'frozen']}
              value={syncStatus}
            onChange={(value) => setSyncStatus(value as InstanceSummary['syncStatus'] | null)}
              clearable
            />
            <Select
              label="Channel"
              data={['stable', 'beta']}
              value={channel}
            onChange={(value) => setChannel(value as InstanceSummary['channel'] | null)}
              clearable
            />
            <Select
              label="Region"
              data={regions}
              value={region}
              onChange={setRegion}
              clearable
            />
            <Button
              variant="light"
              onClick={() => {
                setSearch('')
                setHealth(null)
                setSyncStatus(null)
                setChannel(null)
                setRegion(null)
                setPage(1)
                setQuickFilter('all')
              }}
            >
              Reset
            </Button>
          </Group>
          <SegmentedControl
            size="xs"
            value={quickFilter}
            onChange={(value) => setQuickFilter(value as QuickFilter)}
            data={[
              { label: 'All', value: 'all' },
              { label: 'Offline', value: 'offline' },
              { label: 'Sync Failed', value: 'failed' },
              { label: 'Frozen', value: 'frozen' },
            ]}
          />
        </Stack>
      </Card>

      {query.isLoading && <LoadingState message="Loading instances..." />}
      {query.isError && <ErrorState message="Unable to load instances." />}
      {query.isSuccess && (
        <Card padding="md">
          {filteredItems.length === 0 ? (
            <EmptyState message="No instances matched your filters." />
          ) : (
            <CompactTable>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Customer</Table.Th>
                  <Table.Th>Env / Region</Table.Th>
                  <Table.Th>Health</Table.Th>
                  <Table.Th>Last heartbeat</Table.Th>
                  <Table.Th>Channel</Table.Th>
                  <Table.Th>Last revision</Table.Th>
                  <Table.Th>Sync status</Table.Th>
                  <Table.Th>Actions</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {filteredItems.map((instance) => (
                  <Table.Tr key={instance.id}>
                    <Table.Td>
                      <Anchor component={Link} to={`/instances/${instance.id}`}>
                        {instance.customer}
                      </Anchor>
                      <Text size="xs" c="dimmed">
                        {instance.slug}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <Text size="sm">
                        {instance.environment} • {instance.region}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <HealthBadge status={instance.health} />
                    </Table.Td>
                    <Table.Td>
                      <Text size="sm">{new Date(instance.lastHeartbeat).toLocaleString()}</Text>
                    </Table.Td>
                    <Table.Td>
                      <ChannelBadge channel={instance.channel} />
                    </Table.Td>
                    <Table.Td>
                      <Text size="sm">{instance.lastRevision}</Text>
                    </Table.Td>
                    <Table.Td>
                      <SyncBadge status={instance.syncStatus} />
                    </Table.Td>
                    <Table.Td>
                      <Menu position="bottom-end" withArrow>
                        <Menu.Target>
                          <Button variant="subtle" size="xs">
                            <IconDotsVertical size={16} />
                          </Button>
                        </Menu.Target>
                        <Menu.Dropdown>
                          <Menu.Item
                            leftSection={<IconExternalLink size={16} />}
                            component="a"
                            href={instance.tenantUrl}
                            target="_blank"
                          >
                            Open tenant UI
                          </Menu.Item>
                          <Menu.Item
                            leftSection={<IconRefresh size={16} />}
                            onClick={() => {
                              setSyncTarget(instance)
                              syncModal.open()
                            }}
                          >
                            Trigger sync
                          </Menu.Item>
                          <Menu.Item
                            leftSection={<IconListDetails size={16} />}
                            onClick={() => void handleOpenProvisioningJob(instance)}
                          >
                            View provisioning job
                          </Menu.Item>
                          <Menu.Item
                            leftSection={
                              instance.frozen ? <IconLockOpen size={16} /> : <IconLock size={16} />
                            }
                            onClick={() =>
                              setFreezeModalState({ instance, frozen: !instance.frozen })
                            }
                          >
                            {instance.frozen ? 'Unfreeze' : 'Freeze'}
                          </Menu.Item>
                          <Menu.Divider />
                          <Menu.Item
                            color="red"
                            leftSection={<IconTrash size={16} />}
                            onClick={() => {
                              setDeleteTarget(instance)
                              setDeleteKeepData(false)
                              setDeleteKeepDatabase(false)
                              setDeleteKeepDns(false)
                            }}
                          >
                            Deprovision
                          </Menu.Item>
                        </Menu.Dropdown>
                      </Menu>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </CompactTable>
          )}
          <Group justify="space-between" mt="md">
            <Text size="sm" c="dimmed">
              {query.data.total} instances
            </Text>
            <Pagination
              total={Math.max(1, Math.ceil(query.data.total / pageSize))}
              value={page}
              onChange={setPage}
            />
          </Group>
        </Card>
      )}

      <Modal opened={syncModalOpen} onClose={syncModal.close} title="Trigger sync">
        <Stack>
          <Text size="sm" c="dimmed">
            Trigger a feed sync for {syncTarget?.customer}.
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
        opened={Boolean(freezeModalState)}
        onClose={() => setFreezeModalState(null)}
        title={freezeModalState?.frozen ? 'Freeze instance' : 'Unfreeze instance'}
      >
        <Stack>
          <Text size="sm" c="dimmed">
            {freezeModalState?.frozen
              ? 'Frozen instances stop applying new feed revisions.'
              : 'Unfreeze to resume automatic feed sync.'}
          </Text>
          <Textarea
            label="Reason"
            placeholder="Reason required"
            value={freezeReason}
            onChange={(event) => setFreezeReason(event.currentTarget.value)}
            required
          />
          <Group justify="flex-end">
            <Button variant="light" onClick={() => setFreezeModalState(null)}>
              Cancel
            </Button>
            <Button onClick={handleFreeze} disabled={!freezeReason.trim()}>
              {freezeModalState?.frozen ? 'Freeze' : 'Unfreeze'}
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal
        opened={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        title="Deprovision instance"
      >
        <Stack>
          <Text size="sm" c="dimmed">
            This removes the tenant deployment and control-plane record for{' '}
            <Text span fw={600}>
              {deleteTarget?.customer}
            </Text>
            .
          </Text>
          <Checkbox
            label="Keep tenant data volume/resources when possible (keepData)"
            checked={deleteKeepData}
            onChange={(event) => setDeleteKeepData(event.currentTarget.checked)}
          />
          <Checkbox
            label="Keep tenant database and role (keepDatabase)"
            checked={deleteKeepDatabase}
            onChange={(event) => setDeleteKeepDatabase(event.currentTarget.checked)}
          />
          <Checkbox
            label="Keep DNS record(s) (keepDns)"
            checked={deleteKeepDns}
            onChange={(event) => setDeleteKeepDns(event.currentTarget.checked)}
          />
          <Text size="xs" c="dimmed">
            Default deprovision removes deployment, database, and DNS metadata tracked by the control
            plane. Enable keep options only for emergency/manual cleanup workflows.
          </Text>
          <Textarea
            label="Reason"
            placeholder="Reason required"
            value={deleteReason}
            onChange={(event) => setDeleteReason(event.currentTarget.value)}
            required
          />
          <Group justify="flex-end">
            <Button variant="light" onClick={() => setDeleteTarget(null)}>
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
