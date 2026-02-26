import {
  Badge,
  Box,
  Button,
  Card,
  Checkbox,
  Divider,
  Grid,
  Group,
  Modal,
  Pagination,
  ScrollArea,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Textarea,
} from '@mantine/core'
import { useDebouncedValue, useDisclosure, useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import {
  IconArrowBack,
  IconArrowForward,
  IconExternalLink,
  IconListDetails,
  IconLock,
  IconLockOpen,
  IconRocket,
  IconRefresh,
  IconTrash,
} from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ChannelBadge, HealthBadge, SyncBadge } from '../components/Badges'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { EmptyState, ErrorState, LoadingState, TableSkeleton } from '../components/States'
import { controlApi, type InstanceSummary } from '../lib/api'

type FreezeModalState = {
  instance?: InstanceSummary
  frozen: boolean
}

type QuickFilter = 'all' | 'offline' | 'failed' | 'frozen'

export default function InstancesPage() {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const isLargeLayout = useMediaQuery('(min-width: 1200px)')

  // Read from URL or use defaults
  const [search, setSearch] = useState(searchParams.get('search') || '')
  const [health, setHealth] = useState<InstanceSummary['health'] | null>(
    (searchParams.get('health') as InstanceSummary['health']) || null
  )
  const [syncStatus, setSyncStatus] = useState<InstanceSummary['syncStatus'] | null>(
    (searchParams.get('syncStatus') as InstanceSummary['syncStatus']) || null
  )
  const [channel, setChannel] = useState<InstanceSummary['channel'] | null>(
    (searchParams.get('channel') as InstanceSummary['channel']) || null
  )
  const [region, setRegion] = useState<string | null>(searchParams.get('region') || null)
  const [page, setPage] = useState(Number(searchParams.get('page')) || 1)
  const [quickFilter, setQuickFilter] = useState<QuickFilter>(
    (searchParams.get('filter') as QuickFilter) || 'all'
  )
  const pageSize = 10

  // Debounce search to avoid excessive URL updates
  const [debouncedSearch] = useDebouncedValue(search, 300)

  // Sync state to URL
  useEffect(() => {
    const params = new URLSearchParams()
    if (debouncedSearch) params.set('search', debouncedSearch)
    if (health) params.set('health', health)
    if (syncStatus) params.set('syncStatus', syncStatus)
    if (channel) params.set('channel', channel)
    if (region) params.set('region', region)
    if (page > 1) params.set('page', String(page))
    if (quickFilter !== 'all') params.set('filter', quickFilter)

    setSearchParams(params, { replace: true })
  }, [debouncedSearch, health, syncStatus, channel, region, page, quickFilter, setSearchParams])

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
  const [envSyncOpen, envSyncModal] = useDisclosure(false)
  const [envSyncEnvironment, setEnvSyncEnvironment] = useState<'dev' | 'prod'>('prod')
  const [envSyncReason, setEnvSyncReason] = useState('Promote latest feed revision')
  const [envSyncForce, setEnvSyncForce] = useState(true)
  const [envSyncIncludeFrozen, setEnvSyncIncludeFrozen] = useState(false)
  const [selectedInstanceId, setSelectedInstanceId] = useState<string | null>(null)

  const query = useQuery({
    queryKey: ['control', 'instances', debouncedSearch, health, syncStatus, channel, region, page, quickFilter],
    queryFn: () =>
      controlApi.getInstances({
        search: debouncedSearch,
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

  useEffect(() => {
    if (filteredItems.length === 0) {
      setSelectedInstanceId(null)
      return
    }
    if (!selectedInstanceId || !filteredItems.some((instance) => instance.id === selectedInstanceId)) {
      setSelectedInstanceId(filteredItems[0].id)
    }
  }, [filteredItems, selectedInstanceId])

  const selectedInstance = useMemo(
    () => filteredItems.find((instance) => instance.id === selectedInstanceId) ?? null,
    [filteredItems, selectedInstanceId]
  )

  const selectedInstanceDetailQuery = useQuery({
    queryKey: ['control', 'instances', selectedInstanceId, 'detail-panel'],
    queryFn: () => controlApi.getInstanceDetail(selectedInstanceId ?? ''),
    enabled: Boolean(selectedInstanceId),
  })

  const paneMinHeight = isLargeLayout ? 620 : 460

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

  const handleRetagEnvironment = async (
    instance: InstanceSummary,
    environment: 'dev' | 'prod'
  ) => {
    await controlApi.updateInstanceMetadata(instance.id, {
      reason: `Set environment to ${environment}`,
      environment,
    })
    notifications.show({
      title: 'Environment updated',
      message: `${instance.customer} -> ${environment}`,
    })
    await query.refetch()
  }

  const handleEnvironmentSync = async () => {
    const result = await controlApi.triggerEnvironmentSync({
      environment: envSyncEnvironment,
      reason: envSyncReason || `Environment ${envSyncEnvironment} rollout`,
      force: envSyncForce,
      includeFrozen: envSyncIncludeFrozen,
    })
    const failureDetails = (result.failedInstanceIds ?? [])
      .map((instanceId) => {
        const reason = result.failureReasons?.[instanceId]?.trim()
        return reason ? `${instanceId}: ${reason}` : instanceId
      })
      .slice(0, 5)
    const skippedFrozenDetails = (result.skippedFrozenInstanceIds ?? []).slice(0, 5)
    const skippedExcludedDetails = (result.skippedExcludedInstanceIds ?? []).slice(0, 5)
    const summaryParts = [
      `matched=${result.targeted}`,
      `updated=${result.updated}`,
      `failed=${result.failed ?? 0}`,
      `frozen_skipped=${result.skippedFrozen}`,
      `excluded_skipped=${result.skippedExcluded}`,
    ]
    if (failureDetails.length > 0) {
      summaryParts.push(`failures=[${failureDetails.join('; ')}]`)
    }
    if (skippedFrozenDetails.length > 0) {
      summaryParts.push(`frozen_ids=[${skippedFrozenDetails.join(', ')}]`)
    }
    if (skippedExcludedDetails.length > 0) {
      summaryParts.push(`excluded_ids=[${skippedExcludedDetails.join(', ')}]`)
    }
    if (result.deduplicated) {
      summaryParts.push('duplicate idempotency key ignored')
    }
    notifications.show(
      result.targeted === 0
        ? {
          color: 'yellow',
          title: `${envSyncEnvironment.toUpperCase()} feed + image update matched no instances`,
          message: summaryParts.join(' | '),
        }
        : {
          color: (result.failed ?? 0) > 0 ? 'orange' : undefined,
          title: `${envSyncEnvironment.toUpperCase()} feed + image update queued`,
          message: summaryParts.join(' | '),
        }
    )
    envSyncModal.close()
    await query.refetch()
  }

  const selectInstanceByOffset = (offset: number) => {
    if (filteredItems.length === 0) return
    const idx = Math.max(
      0,
      selectedInstanceId
        ? filteredItems.findIndex((instance) => instance.id === selectedInstanceId)
        : 0
    )
    const safeIdx = idx < 0 ? 0 : idx
    const next = Math.min(filteredItems.length - 1, Math.max(0, safeIdx + offset))
    setSelectedInstanceId(filteredItems[next].id)
  }

  return (
    <Stack gap="md">
      <PageHeader
        title="Instances"
        description="Fleet inventory and tenant actions."
        rightSection={
          <Group>
            <Button
              variant="light"
              leftSection={<IconRefresh size={14} />}
              onClick={() => void query.refetch()}
            >
              Refresh
            </Button>
            <Button leftSection={<IconRocket size={14} />} onClick={envSyncModal.open}>
              Update environment
            </Button>
          </Group>
        }
      />

      {query.data ? (
        <SummaryChips
          items={[
            { label: 'Total', value: query.data.total },
            {
              label: 'Healthy',
              value: query.data.items.filter((item) => item.health === 'healthy').length,
            },
            {
              label: 'Offline',
              value: query.data.items.filter((item) => item.health === 'offline').length,
            },
            {
              label: 'Sync Failed',
              value: query.data.items.filter((item) => item.syncStatus === 'failed').length,
            },
            {
              label: 'Frozen',
              value: query.data.items.filter((item) => item.frozen).length,
            },
            {
              label: 'Beta Channel',
              value: query.data.items.filter((item) => item.channel === 'beta').length,
            },
          ]}
        />
      ) : null}

      <Card padding="md">
        <Stack gap="sm">
          <SimpleGrid cols={{ base: 1, md: 3, xl: 6 }} spacing="sm">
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
              mt={24}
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
          </SimpleGrid>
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

      {query.isLoading && <TableSkeleton rows={pageSize} columns={6} />}
      {query.isError && (
        <ErrorState
          title="Failed to load instances"
          message="Unable to connect to the control plane API."
          errorCode={query.error instanceof Error ? query.error.name : undefined}
          details={query.error instanceof Error ? query.error.message : undefined}
          onRetry={() => void query.refetch()}
        />
      )}
      {query.isSuccess && (
        <Card padding="md">
          {filteredItems.length === 0 ? (
            <EmptyState
              title="No instances found"
              message={
                debouncedSearch || health || syncStatus || channel || region || quickFilter !== 'all'
                  ? 'No instances matched your filters. Try clearing some filters.'
                  : 'No instances provisioned yet.'
              }
              isFiltered={Boolean(
                debouncedSearch || health || syncStatus || channel || region || quickFilter !== 'all'
              )}
            />
          ) : (
            <Grid gutter="md" align="stretch">
              <Grid.Col span={{ base: 12, lg: 7 }} style={{ display: 'flex' }}>
                <Card withBorder padding="sm" radius="md" style={{ flex: 1, minHeight: paneMinHeight }}>
                  <Stack gap="xs" h="100%">
                    <Text size="xs" c="dimmed">
                      Tip: use Up/Down + Enter to inspect rows.
                    </Text>
                    <Box style={{ flex: 1, minHeight: 0 }}>
                      <ScrollArea h="100%">
                        <CompactTable>
                          <Table.Thead>
                            <Table.Tr>
                              <Table.Th>Customer</Table.Th>
                              <Table.Th>Env / Region</Table.Th>
                              <Table.Th>Health</Table.Th>
                              <Table.Th>Channel</Table.Th>
                              <Table.Th>Sync</Table.Th>
                              <Table.Th>Last heartbeat</Table.Th>
                            </Table.Tr>
                          </Table.Thead>
                          <Table.Tbody>
                            {filteredItems.map((instance) => {
                              const active = selectedInstanceId === instance.id
                              return (
                                <Table.Tr
                                  key={instance.id}
                                  onClick={() => setSelectedInstanceId(instance.id)}
                                  tabIndex={0}
                                  aria-selected={active}
                                  onKeyDown={(event) => {
                                    if (event.key === 'Enter' || event.key === ' ') {
                                      event.preventDefault()
                                      setSelectedInstanceId(instance.id)
                                    }
                                    if (event.key === 'ArrowDown') {
                                      event.preventDefault()
                                      selectInstanceByOffset(1)
                                    }
                                    if (event.key === 'ArrowUp') {
                                      event.preventDefault()
                                      selectInstanceByOffset(-1)
                                    }
                                  }}
                                  style={{
                                    cursor: 'pointer',
                                    background: active ? 'var(--mantine-color-olive-0)' : 'transparent',
                                  }}
                                >
                                  <Table.Td>
                                    <Text fw={700}>{instance.customer}</Text>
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
                                    <ChannelBadge channel={instance.channel} />
                                  </Table.Td>
                                  <Table.Td>
                                    <SyncBadge status={instance.syncStatus} />
                                  </Table.Td>
                                  <Table.Td>
                                    <Text size="sm">
                                      {new Date(instance.lastHeartbeat).toLocaleString()}
                                    </Text>
                                  </Table.Td>
                                </Table.Tr>
                              )
                            })}
                          </Table.Tbody>
                        </CompactTable>
                      </ScrollArea>
                    </Box>
                    <Group justify="space-between" mt="xs">
                      <Text size="sm" c="dimmed">
                        {query.data.total} instances
                      </Text>
                      <Pagination
                        total={Math.max(1, Math.ceil(query.data.total / pageSize))}
                        value={page}
                        onChange={setPage}
                      />
                    </Group>
                  </Stack>
                </Card>
              </Grid.Col>

              <Grid.Col
                span={{ base: 12, lg: 5 }}
                style={isLargeLayout ? { position: 'sticky', top: 84, alignSelf: 'flex-start' } : undefined}
              >
                <Card padding="md" withBorder radius="md" style={{ minHeight: paneMinHeight }}>
                  {!selectedInstance ? (
                    <EmptyState message="Select an instance to inspect details." />
                  ) : selectedInstanceDetailQuery.isLoading ? (
                    <LoadingState message="Loading instance details..." />
                  ) : selectedInstanceDetailQuery.isError || !selectedInstanceDetailQuery.data ? (
                    <ErrorState
                      title="Failed to load details"
                      message="Unable to load selected instance details."
                      onRetry={() => void selectedInstanceDetailQuery.refetch()}
                    />
                  ) : (
                    <Stack gap="sm">
                      <Group justify="space-between" align="flex-start">
                        <Stack gap={2}>
                          <Text fw={700}>{selectedInstance.customer}</Text>
                          <Text size="sm" c="dimmed">
                            {selectedInstance.id}
                          </Text>
                        </Stack>
                        <Group gap={6}>
                          <HealthBadge status={selectedInstance.health} />
                          <SyncBadge status={selectedInstance.syncStatus} />
                        </Group>
                      </Group>

                      <SimpleGrid cols={2} spacing="sm">
                        <Card padding="sm" style={{ background: 'var(--mantine-color-gray-1)' }}>
                          <Text size="xs" c="dimmed">
                            Environment
                          </Text>
                          <Text fw={700} size="sm">
                            {selectedInstance.environment}
                          </Text>
                        </Card>
                        <Card padding="sm" style={{ background: 'var(--mantine-color-gray-1)' }}>
                          <Text size="xs" c="dimmed">
                            Region
                          </Text>
                          <Text fw={700} size="sm">
                            {selectedInstance.region}
                          </Text>
                        </Card>
                        <Card padding="sm" style={{ background: 'var(--mantine-color-gray-1)' }}>
                          <Text size="xs" c="dimmed">
                            Last revision
                          </Text>
                          <Text fw={700} size="sm">
                            {selectedInstance.lastRevision}
                          </Text>
                        </Card>
                        <Card padding="sm" style={{ background: 'var(--mantine-color-gray-1)' }}>
                          <Text size="xs" c="dimmed">
                            Last heartbeat
                          </Text>
                          <Text fw={700} size="sm">
                            {new Date(selectedInstance.lastHeartbeat).toLocaleTimeString()}
                          </Text>
                        </Card>
                        <Card padding="sm" style={{ background: 'var(--mantine-color-gray-1)' }}>
                          <Text size="xs" c="dimmed">
                            Last sync
                          </Text>
                          <Text fw={700} size="sm">
                            {selectedInstance.lastSyncAt
                              ? new Date(selectedInstance.lastSyncAt).toLocaleString()
                              : 'Unknown'}
                          </Text>
                        </Card>
                        <Card padding="sm" style={{ background: 'var(--mantine-color-gray-1)' }}>
                          <Text size="xs" c="dimmed">
                            Auth / DB
                          </Text>
                          <Group gap={6}>
                            <Badge size="xs" variant="light" color={selectedInstance.keycloakEnabled ? 'blue' : 'gray'}>
                              {selectedInstance.keycloakEnabled ? 'SSO On' : 'SSO Off'}
                            </Badge>
                            <Badge size="xs" variant="light" color={selectedInstance.databaseStatus === 'healthy' ? 'olive' : selectedInstance.databaseStatus === 'degraded' ? 'orange' : selectedInstance.databaseStatus === 'offline' ? 'red' : 'gray'}>
                              DB {selectedInstance.databaseStatus ?? 'unknown'}
                            </Badge>
                          </Group>
                        </Card>
                      </SimpleGrid>

                      <Text size="xs" c="dimmed">
                        Tags:
                      </Text>
                      <Group gap={6}>
                        {Object.keys(selectedInstance.labels ?? {}).length === 0 ? (
                          <Text size="xs" c="dimmed">
                            none
                          </Text>
                        ) : (
                          Object.entries(selectedInstance.labels).map(([key, value]) => (
                            <Badge key={key} size="xs" variant="light" color="gray">
                              {key}:{value}
                            </Badge>
                          ))
                        )}
                      </Group>

                      <Divider my={4} />
                      <Text fw={600}>Navigation</Text>
                      <Group wrap="wrap">
                        <Button
                          size="xs"
                          variant="light"
                          leftSection={<IconArrowBack size={14} />}
                          onClick={() => selectInstanceByOffset(-1)}
                        >
                          Prev
                        </Button>
                        <Button
                          size="xs"
                          variant="light"
                          leftSection={<IconArrowForward size={14} />}
                          onClick={() => selectInstanceByOffset(1)}
                        >
                          Next
                        </Button>
                        <Button
                          size="xs"
                          variant="light"
                          component={Link}
                          to={`/instances/${selectedInstance.id}`}
                        >
                          Full details
                        </Button>
                        <Button
                          size="xs"
                          variant="light"
                          component="a"
                          href={selectedInstance.tenantUrl}
                          target="_blank"
                          leftSection={<IconExternalLink size={14} />}
                        >
                          Open tenant UI
                        </Button>
                      </Group>

                      <Divider my={4} />
                      <Text fw={600}>Instance actions</Text>
                      <Group wrap="wrap">
                        <Button
                          size="xs"
                          leftSection={<IconRefresh size={14} />}
                          onClick={() => {
                            setSyncTarget(selectedInstance)
                            syncModal.open()
                          }}
                        >
                          Trigger sync
                        </Button>
                        <Button
                          size="xs"
                          color={selectedInstance.frozen ? 'gray' : 'red'}
                          variant="light"
                          leftSection={
                            selectedInstance.frozen ? <IconLockOpen size={14} /> : <IconLock size={14} />
                          }
                          onClick={() =>
                            setFreezeModalState({ instance: selectedInstance, frozen: !selectedInstance.frozen })
                          }
                        >
                          {selectedInstance.frozen ? 'Unfreeze' : 'Freeze'}
                        </Button>
                        <Button
                          size="xs"
                          variant="light"
                          onClick={() => void handleRetagEnvironment(selectedInstance, 'prod')}
                        >
                          Set prod
                        </Button>
                        <Button
                          size="xs"
                          variant="light"
                          onClick={() => void handleRetagEnvironment(selectedInstance, 'dev')}
                        >
                          Set dev
                        </Button>
                        <Button
                          size="xs"
                          variant="light"
                          leftSection={<IconListDetails size={14} />}
                          onClick={() => void handleOpenProvisioningJob(selectedInstance)}
                        >
                          Provisioning job
                        </Button>
                        <Button
                          size="xs"
                          color="red"
                          variant="light"
                          leftSection={<IconTrash size={14} />}
                          onClick={() => {
                            setDeleteTarget(selectedInstance)
                            setDeleteKeepData(false)
                            setDeleteKeepDatabase(false)
                            setDeleteKeepDns(false)
                          }}
                        >
                          Deprovision
                        </Button>
                      </Group>
                    </Stack>
                  )}
                </Card>
              </Grid.Col>
            </Grid>
          )}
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

      <Modal opened={envSyncOpen} onClose={envSyncModal.close} title="Update environment">
        <Stack>
          <Text size="sm" c="dimmed">
            Run a synchronized feed and image rollout for all matching instances in one environment.
          </Text>
          <Select
            label="Environment"
            data={[
              { value: 'dev', label: 'dev' },
              { value: 'prod', label: 'prod' },
            ]}
            value={envSyncEnvironment}
            onChange={(value) => setEnvSyncEnvironment((value as 'dev' | 'prod' | null) ?? 'prod')}
          />
          <Textarea
            label="Reason"
            placeholder="Reason required"
            minRows={2}
            value={envSyncReason}
            onChange={(event) => setEnvSyncReason(event.currentTarget.value)}
            required
          />
          <Checkbox
            label="Force feed + image rollout now"
            checked={envSyncForce}
            onChange={(event) => setEnvSyncForce(event.currentTarget.checked)}
          />
          <Checkbox
            label="Include frozen instances"
            checked={envSyncIncludeFrozen}
            onChange={(event) => setEnvSyncIncludeFrozen(event.currentTarget.checked)}
          />
          <Group justify="flex-end">
            <Button variant="light" onClick={envSyncModal.close}>
              Cancel
            </Button>
            <Button onClick={() => void handleEnvironmentSync()} disabled={!envSyncReason.trim()}>
              Start update
            </Button>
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
