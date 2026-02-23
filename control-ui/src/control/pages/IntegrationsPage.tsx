import {
  Badge,
  Button,
  Card,
  Group,
  Modal,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconLinkPlus, IconPlugConnected, IconRefresh } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import { controlApi, type ConnectIntegrationPayload, type IntegrationConnection } from '../lib/api'

function statusColor(status: IntegrationConnection['status']) {
  if (status === 'connected') return 'green'
  if (status === 'authorization_required') return 'yellow'
  if (status === 'reauth_required') return 'orange'
  if (status === 'error') return 'red'
  return 'gray'
}

export default function IntegrationsPage() {
  const queryClient = useQueryClient()
  const [instanceId, setInstanceId] = useState<string | null>(null)
  const [provider, setProvider] = useState<string | null>('syncro')
  const [displayName, setDisplayName] = useState('')
  const [apiBaseUrl, setApiBaseUrl] = useState('')
  const [apiToken, setApiToken] = useState('')
  const [oauthTenantId, setOauthTenantId] = useState('')
  const [oauthClientId, setOauthClientId] = useState('')
  const [oauthClientSecret, setOauthClientSecret] = useState('')
  const [modalOpen, setModalOpen] = useState(false)
  const [connectTarget, setConnectTarget] = useState<IntegrationConnection | null>(null)

  const instancesQuery = useQuery({
    queryKey: ['control', 'instances', 'integration-context'],
    queryFn: () => controlApi.getInstances({ page: 1, pageSize: 250 }),
  })

  const providersQuery = useQuery({
    queryKey: ['control', 'integration-providers'],
    queryFn: controlApi.getIntegrationProviders,
  })

  const connectionsQuery = useQuery({
    queryKey: ['control', 'integration-connections', instanceId ?? '*'],
    queryFn: () => controlApi.getIntegrationConnections(instanceId ?? undefined),
  })

  const syncRunsQuery = useQuery({
    queryKey: ['control', 'integration-sync-runs', instanceId ?? '*'],
    queryFn: () => controlApi.getIntegrationSyncRuns({ instanceId: instanceId ?? undefined, limit: 25 }),
  })

  const createMutation = useMutation({
    mutationFn: controlApi.createIntegrationConnection,
    onSuccess: () => {
      notifications.show({ color: 'green', title: 'Connection created', message: 'Integration connection created.' })
      setDisplayName('')
      setApiBaseUrl('')
      setApiToken('')
      setOauthTenantId('')
      setOauthClientId('')
      setOauthClientSecret('')
      setModalOpen(false)
      void queryClient.invalidateQueries({ queryKey: ['control', 'integration-connections'] })
    },
    onError: (error: unknown) => {
      const message = error instanceof Error ? error.message : 'Unable to create connection'
      notifications.show({ color: 'red', title: 'Create failed', message })
    },
  })

  const connectMutation = useMutation({
    mutationFn: ({ connectionId, payload }: { connectionId: string; payload: ConnectIntegrationPayload }) =>
      controlApi.connectIntegrationConnection(connectionId, payload),
    onSuccess: (result) => {
      if (result.authorizationUrl) {
        window.location.href = result.authorizationUrl
        return
      }
      notifications.show({ color: 'green', title: 'Connected', message: 'Integration connected.' })
      setConnectTarget(null)
      void queryClient.invalidateQueries({ queryKey: ['control', 'integration-connections'] })
    },
    onError: (error: unknown) => {
      const message = error instanceof Error ? error.message : 'Unable to connect integration'
      notifications.show({ color: 'red', title: 'Connect failed', message })
    },
  })

  const disconnectMutation = useMutation({
    mutationFn: controlApi.disconnectIntegrationConnection,
    onSuccess: () => {
      notifications.show({ color: 'green', title: 'Disconnected', message: 'Integration disconnected.' })
      void queryClient.invalidateQueries({ queryKey: ['control', 'integration-connections'] })
    },
    onError: (error: unknown) => {
      const message = error instanceof Error ? error.message : 'Unable to disconnect integration'
      notifications.show({ color: 'red', title: 'Disconnect failed', message })
    },
  })

  const syncMutation = useMutation({
    mutationFn: ({ connectionId, syncType }: { connectionId: string; syncType: 'assets' | 'vulns' }) =>
      controlApi.triggerIntegrationSync({ connectionId, syncType, trigger: 'manual' }),
    onSuccess: () => {
      notifications.show({ color: 'green', title: 'Sync started', message: 'Integration sync executed.' })
      void queryClient.invalidateQueries({ queryKey: ['control', 'integration-connections'] })
      void queryClient.invalidateQueries({ queryKey: ['control', 'integration-sync-runs'] })
    },
    onError: (error: unknown) => {
      const message = error instanceof Error ? error.message : 'Unable to run sync'
      notifications.show({ color: 'red', title: 'Sync failed', message })
    },
  })

  const providers = providersQuery.data ?? []
  const connections = connectionsQuery.data ?? []
  const syncRuns = syncRunsQuery.data ?? []
  const instances = instancesQuery.data?.items ?? []

  const summary = useMemo(() => {
    const connected = connections.filter((item) => item.status === 'connected').length
    const degraded = connections.filter((item) => item.status === 'error' || item.status === 'reauth_required').length
    return [
      { label: 'Connections', value: connections.length },
      { label: 'Connected', value: connected },
      { label: 'Needs attention', value: degraded },
      { label: 'Sync runs (24h)', value: syncRuns.length },
    ]
  }, [connections, syncRuns])

  const selectedProvider = providers.find((item) => item.id === provider)

  if (providersQuery.isLoading || instancesQuery.isLoading || connectionsQuery.isLoading) return <LoadingState />
  if (providersQuery.isError || instancesQuery.isError || connectionsQuery.isError) {
    return <ErrorState title="Failed to load integrations" />
  }

  return (
    <Stack gap="md">
      <PageHeader
        title="Integrations"
        description="Connect Microsoft 365/Defender and Syncro per tenant instance."
        rightSection={
          <Button leftSection={<IconLinkPlus size={16} />} onClick={() => setModalOpen(true)}>
            Add connection
          </Button>
        }
      />

      <SummaryChips items={summary} />

      <Card>
        <Group justify="space-between" mb="sm">
          <Text fw={600}>Connection inventory</Text>
          <Group>
            <Select
              size="xs"
              placeholder="All instances"
              data={instances.map((item) => ({ value: item.id, label: `${item.customer} (${item.slug})` }))}
              value={instanceId}
              onChange={setInstanceId}
              clearable
            />
            <Button size="xs" variant="subtle" leftSection={<IconRefresh size={14} />} onClick={() => {
              void connectionsQuery.refetch()
              void syncRunsQuery.refetch()
            }}>
              Refresh
            </Button>
          </Group>
        </Group>

        {connections.length === 0 ? (
          <EmptyState
            title="No integrations connected"
            message="Create a connection to begin ingest and ticket workflows."
          />
        ) : (
          <CompactTable>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Provider</Table.Th>
                <Table.Th>Display name</Table.Th>
                <Table.Th>Instance</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th>Last success</Table.Th>
                <Table.Th>Actions</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {connections.map((connection) => {
                const instance = instances.find((item) => item.id === connection.instanceId)
                return (
                  <Table.Tr key={connection.id}>
                    <Table.Td>{connection.provider}</Table.Td>
                    <Table.Td>{connection.displayName}</Table.Td>
                    <Table.Td>{instance ? `${instance.customer} (${instance.slug})` : connection.instanceId}</Table.Td>
                    <Table.Td>
                      <Badge color={statusColor(connection.status)} variant="light">
                        {connection.status}
                      </Badge>
                    </Table.Td>
                    <Table.Td>{connection.lastSuccessAt ? new Date(connection.lastSuccessAt).toLocaleString() : 'Never'}</Table.Td>
                    <Table.Td>
                      <Group gap={6}>
                        <Button size="xs" variant="light" onClick={() => setConnectTarget(connection)}>
                          Connect
                        </Button>
                        <Button
                          size="xs"
                          variant="subtle"
                          leftSection={<IconPlugConnected size={14} />}
                          onClick={() =>
                            syncMutation.mutate({
                              connectionId: connection.id,
                              syncType: connection.provider === 'syncro' ? 'assets' : 'vulns',
                            })
                          }
                        >
                          Sync now
                        </Button>
                        <Button size="xs" color="red" variant="subtle" onClick={() => disconnectMutation.mutate(connection.id)}>
                          Disconnect
                        </Button>
                      </Group>
                    </Table.Td>
                  </Table.Tr>
                )
              })}
            </Table.Tbody>
          </CompactTable>
        )}
      </Card>

      <Card>
        <Text fw={600} mb="sm">
          Recent sync runs
        </Text>
        {syncRuns.length === 0 ? (
          <Text c="dimmed" size="sm">
            No sync runs yet.
          </Text>
        ) : (
          <CompactTable>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Provider</Table.Th>
                <Table.Th>Type</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th>Started</Table.Th>
                <Table.Th>Stats</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {syncRuns.map((run) => (
                <Table.Tr key={run.id}>
                  <Table.Td>{run.provider}</Table.Td>
                  <Table.Td>{run.syncType}</Table.Td>
                  <Table.Td>
                    <Badge color={run.status === 'succeeded' ? 'green' : run.status === 'failed' ? 'red' : 'blue'} variant="light">
                      {run.status}
                    </Badge>
                  </Table.Td>
                  <Table.Td>{new Date(run.startedAt).toLocaleString()}</Table.Td>
                  <Table.Td>
                    fetched {run.stats.fetched ?? 0} / upserted {run.stats.upserted ?? 0} / errors {run.stats.errors ?? 0}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </CompactTable>
        )}
      </Card>

      <Modal opened={modalOpen} onClose={() => setModalOpen(false)} title="Add integration connection" size="lg">
        <Stack>
          <Select
            label="Instance"
            data={instances.map((item) => ({ value: item.id, label: `${item.customer} (${item.slug})` }))}
            value={instanceId}
            onChange={setInstanceId}
            searchable
          />
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <Select
              label="Provider"
              data={providers.map((item) => ({ value: item.id, label: item.name }))}
              value={provider}
              onChange={setProvider}
            />
            <TextInput
              label="Display name"
              placeholder="Primary Syncro"
              value={displayName}
              onChange={(event) => setDisplayName(event.currentTarget.value)}
            />
          </SimpleGrid>
          {selectedProvider?.id === 'syncro' ? (
            <SimpleGrid cols={{ base: 1, md: 2 }}>
              <TextInput
                label="Syncro API base URL"
                placeholder="https://yoursubdomain.syncromsp.com"
                value={apiBaseUrl}
                onChange={(event) => setApiBaseUrl(event.currentTarget.value)}
              />
              <TextInput
                label="Syncro API token"
                value={apiToken}
                onChange={(event) => setApiToken(event.currentTarget.value)}
              />
            </SimpleGrid>
          ) : (
            <SimpleGrid cols={{ base: 1, md: 3 }}>
              <TextInput
                label="Tenant ID"
                value={oauthTenantId}
                onChange={(event) => setOauthTenantId(event.currentTarget.value)}
              />
              <TextInput
                label="Client ID"
                value={oauthClientId}
                onChange={(event) => setOauthClientId(event.currentTarget.value)}
              />
              <TextInput
                label="Client Secret"
                value={oauthClientSecret}
                onChange={(event) => setOauthClientSecret(event.currentTarget.value)}
              />
            </SimpleGrid>
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => {
                if (!instanceId || !provider || !displayName.trim()) {
                  notifications.show({
                    color: 'red',
                    title: 'Missing fields',
                    message: 'Instance, provider, and display name are required.',
                  })
                  return
                }
                createMutation.mutate({
                  instanceId,
                  provider: provider as 'microsoft365' | 'defender' | 'syncro',
                  displayName,
                  config:
                    provider === 'syncro'
                      ? { apiBaseUrl }
                      : { tenantId: oauthTenantId, clientId: oauthClientId },
                })
              }}
              loading={createMutation.isPending}
            >
              Create
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={Boolean(connectTarget)} onClose={() => setConnectTarget(null)} title="Connect integration" size="md">
        <Stack>
          <Text size="sm" c="dimmed">
            {connectTarget?.provider === 'syncro'
              ? 'Provide Syncro API access details to connect this integration.'
              : 'Provide Microsoft Entra app details. You will be redirected for consent.'}
          </Text>
          {connectTarget?.provider === 'syncro' ? (
            <>
              <TextInput label="Syncro API base URL" value={apiBaseUrl} onChange={(event) => setApiBaseUrl(event.currentTarget.value)} />
              <TextInput label="Syncro API token" value={apiToken} onChange={(event) => setApiToken(event.currentTarget.value)} />
            </>
          ) : (
            <>
              <TextInput label="Tenant ID" value={oauthTenantId} onChange={(event) => setOauthTenantId(event.currentTarget.value)} />
              <TextInput label="Client ID" value={oauthClientId} onChange={(event) => setOauthClientId(event.currentTarget.value)} />
              <TextInput label="Client Secret" value={oauthClientSecret} onChange={(event) => setOauthClientSecret(event.currentTarget.value)} />
            </>
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setConnectTarget(null)}>
              Cancel
            </Button>
            <Button
              onClick={() => {
                if (!connectTarget) return
                connectMutation.mutate({
                  connectionId: connectTarget.id,
                  payload:
                    connectTarget.provider === 'syncro'
                      ? { apiBaseUrl, apiToken }
                      : {
                          oauthTenantId,
                          oauthClientId,
                          oauthClientSecret,
                          oauthScopes: ['openid', 'profile', 'offline_access', 'User.Read'],
                        },
                })
              }}
              loading={connectMutation.isPending}
            >
              Connect
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
