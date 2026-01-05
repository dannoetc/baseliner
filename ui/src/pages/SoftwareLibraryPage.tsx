import { useEffect, useMemo, useState } from 'react'
import { useDebouncedValue } from '@mantine/hooks'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ActionIcon,
  Badge,
  Box,
  Button,
  Divider,
  Grid,
  Group,
  Loader,
  Modal,
  Paper,
  ScrollArea,
  SegmentedControl,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  Title,
  Tooltip
} from '@mantine/core'
import { IconAlertTriangle, IconInfoCircle, IconSearch, IconTrash } from '@tabler/icons-react'
import { api, SoftwareLibraryItemDetail, SoftwareLibraryListItem } from '../lib/api'
import { loadSession } from '../lib/auth'
import { SoftwareLibraryEditorModal } from '../components/softwareLibrary/SoftwareLibraryEditorModal'

type Scope = 'tenant' | 'global'

function formatDate(value?: string | null) {
  if (!value) return '—'
  try {
    return new Date(value).toLocaleString()
  } catch {
    return value
  }
}

export default function SoftwareLibraryPage() {
  const session = loadSession()
  const queryClient = useQueryClient()
  const hasTenant = !!session?.tenantId

  const [scope, setScope] = useState<Scope>(hasTenant ? 'tenant' : 'global')
  const [search, setSearch] = useState('')
  const [debouncedSearch] = useDebouncedValue(search, 250)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [editorOpen, setEditorOpen] = useState(false)
  const [editorItem, setEditorItem] = useState<SoftwareLibraryItemDetail | undefined>(undefined)
  const [deleteOpen, setDeleteOpen] = useState(false)

  const listQuery = useQuery({
    queryKey: ['software-library-admin', 'list', scope, session?.tenantId, debouncedSearch],
    queryFn: async () => {
      const params = { q: debouncedSearch, limit: 50, offset: 0 }
      if (scope === 'tenant') {
        if (!session?.tenantId) throw new Error('Tenant ID required')
        return api.listAdminTenantSoftwareLibrary(session.tenantId, params)
      }
      return api.listAdminGlobalSoftwareLibrary(params)
    },
    enabled: scope === 'global' || !!session?.tenantId
  })

  const items = listQuery.data?.items || []

  useEffect(() => {
    if (items.length === 0) {
      setSelectedId(null)
      return
    }
    if (selectedId && items.find((i) => i.id === selectedId)) return
    setSelectedId(items[0]?.id || null)
  }, [items, selectedId])

  useEffect(() => {
    setSelectedId(null)
  }, [scope])

  const detailQuery = useQuery({
    queryKey: ['software-library-admin', 'detail', scope, selectedId, session?.tenantId],
    enabled: !!selectedId,
    queryFn: () => {
      if (!selectedId) throw new Error('No selection')
      if (scope === 'tenant') {
        if (!session?.tenantId) throw new Error('Tenant ID required')
        return api.getAdminTenantSoftwareLibraryItem(session.tenantId, selectedId)
      }
      return api.getAdminGlobalSoftwareLibraryItem(selectedId)
    }
  })

  const selectedItem = detailQuery.data?.item

  const deleteMutation = useMutation({
    mutationFn: async () => {
      if (!selectedId) throw new Error('No selection')
      if (scope === 'tenant') {
        if (!session?.tenantId) throw new Error('Tenant ID required')
        return api.deleteAdminTenantSoftwareLibraryItem(session.tenantId, selectedId)
      }
      return api.deleteAdminGlobalSoftwareLibraryItem(selectedId)
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['software-library-admin', 'list'] }),
        queryClient.invalidateQueries({ queryKey: ['software-library-admin', 'detail'] })
      ])
      setDeleteOpen(false)
      setSelectedId(null)
    }
  })

  const scopeOptions = useMemo(() => {
    const opts = [{ label: 'Global', value: 'global' as Scope }]
    if (hasTenant) {
      opts.unshift({ label: 'Tenant', value: 'tenant' as Scope })
    }
    return opts
  }, [hasTenant])

  const handleSelect = (id: string) => setSelectedId(id)

  const handleCreate = () => {
    setEditorItem(undefined)
    setEditorOpen(true)
  }

  const handleEdit = () => {
    if (selectedItem) {
      setEditorItem(selectedItem)
      setEditorOpen(true)
    }
  }

  const renderStatusBadge = (item: SoftwareLibraryListItem) => (
    <Badge color={item.active ? 'green' : 'gray'} variant="light">
      {item.active ? 'Active' : 'Inactive'}
    </Badge>
  )

  const renderSourceBadge = (item: SoftwareLibraryListItem) => {
    const label =
      item.source_type === 'powershell'
        ? 'PowerShell'
        : item.source_type
          ? item.source_type
          : item.kind || 'Unknown'
    const color = item.source_type === 'winget' ? 'blue' : 'indigo'
    return (
      <Badge variant="light" color={color} tt="capitalize">
        {label}
      </Badge>
    )
  }

  return (
    <Box>
      <Group justify="space-between" mb="md">
        <div>
          <Title order={2} m={0}>
            Software Library
          </Title>
          <Text c="dimmed" size="sm">
            Manage reusable install/ensure items across tenants.
          </Text>
        </div>
        <Button color="olive" onClick={handleCreate}>
          New item
        </Button>
      </Group>

      <Grid gutter="md">
        <Grid.Col span={{ base: 12, md: 5, lg: 4 }}>
          <Paper withBorder p="md" radius="lg">
            <Stack gap="sm">
              <Group justify="space-between" align="flex-end">
                <Stack gap={4} style={{ flex: 1 }}>
                  <Text size="sm" fw={600}>
                    Library items
                  </Text>
                  <TextInput
                    placeholder="Search by name or ID"
                    leftSection={<IconSearch size={16} stroke={1.5} />}
                    value={search}
                    onChange={(e) => setSearch(e.currentTarget.value)}
                  />
                </Stack>
                <SegmentedControl
                  data={scopeOptions}
                  value={scope}
                  onChange={(value) => setScope(value as Scope)}
                />
              </Group>

              {listQuery.isLoading ? (
                <Group>
                  <Loader size="sm" />
                  <Text>Loading items…</Text>
                </Group>
              ) : listQuery.isError ? (
                <Text c="red" size="sm">
                  {(listQuery.error as any)?.detail || String(listQuery.error)}
                </Text>
              ) : items.length === 0 ? (
                <Text c="dimmed">No items found.</Text>
              ) : (
                <ScrollArea h={480} type="hover">
                  <Table highlightOnHover verticalSpacing="xs" striped>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Name</Table.Th>
                        <Table.Th>Source</Table.Th>
                        <Table.Th>Status</Table.Th>
                        <Table.Th>Last validated</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {items.map((item) => {
                        const isSelected = selectedId === item.id
                        return (
                          <Table.Tr
                            key={item.id}
                            style={{ cursor: 'pointer' }}
                            bg={isSelected ? 'var(--mantine-color-gray-0)' : undefined}
                            onClick={() => handleSelect(item.id)}
                          >
                            <Table.Td>
                              <Stack gap={2}>
                                <Text fw={600}>{item.name}</Text>
                                <Text size="xs" c="dimmed">
                                  {item.id}
                                </Text>
                              </Stack>
                            </Table.Td>
                            <Table.Td>{renderSourceBadge(item)}</Table.Td>
                            <Table.Td>{renderStatusBadge(item)}</Table.Td>
                            <Table.Td>
                              <Stack gap={4}>
                                <Text size="sm">{formatDate(item.last_validated_at)}</Text>
                                {item.last_validation_error && (
                                  <Tooltip label={item.last_validation_error} maw={280}>
                                    <Badge color="red" leftSection={<IconAlertTriangle size={14} />}>
                                      Validation error
                                    </Badge>
                                  </Tooltip>
                                )}
                              </Stack>
                            </Table.Td>
                          </Table.Tr>
                        )
                      })}
                    </Table.Tbody>
                  </Table>
                </ScrollArea>
              )}
            </Stack>
          </Paper>
        </Grid.Col>

        <Grid.Col span={{ base: 12, md: 7, lg: 8 }}>
          <Paper withBorder p="lg" radius="lg">
            {detailQuery.isLoading ? (
              <Group>
                <Loader size="sm" />
                <Text>Loading details…</Text>
              </Group>
            ) : !selectedItem ? (
              <Text c="dimmed">Select an item to view details.</Text>
            ) : (
              <Stack gap="md">
                <Group justify="space-between" align="flex-start">
                  <Stack gap={4}>
                    <Group gap="xs" wrap="wrap">
                      <Title order={3} m={0}>
                        {selectedItem.name}
                      </Title>
                      <Badge variant="light" color={scope === 'tenant' ? 'cyan' : 'violet'}>
                        {scope === 'tenant' ? 'Tenant' : 'Global'}
                      </Badge>
                      {renderSourceBadge(selectedItem)}
                      {renderStatusBadge(selectedItem)}
                    </Group>
                    <Text size="sm" c="dimmed">
                      ID: {selectedItem.id}
                    </Text>
                  </Stack>
                  <Group gap="xs">
                    <Button variant="light" onClick={handleEdit}>
                      Edit item
                    </Button>
                    <ActionIcon variant="subtle" color="red" onClick={() => setDeleteOpen(true)}>
                      <IconTrash size={18} />
                    </ActionIcon>
                  </Group>
                </Group>

                <Stack gap={4}>
                  <Text size="sm">
                    Updated: <Text span c="dimmed">{formatDate(selectedItem.updated_at)}</Text>
                  </Text>
                  <Text size="sm">
                    Created: <Text span c="dimmed">{formatDate(selectedItem.created_at)}</Text>
                  </Text>
                  {selectedItem.created_by_actor_type && (
                    <Text size="sm" c="dimmed">
                      Created by: {selectedItem.created_by_actor_type}{' '}
                      {selectedItem.created_by_actor_id ? `(${selectedItem.created_by_actor_id})` : ''}
                    </Text>
                  )}
                </Stack>

                <Tabs defaultValue="overview">
                  <Tabs.List>
                    <Tabs.Tab value="overview">Overview</Tabs.Tab>
                    <Tabs.Tab value="scripts">Scripts / Preview</Tabs.Tab>
                    <Tabs.Tab value="history">History</Tabs.Tab>
                  </Tabs.List>

                  <Tabs.Panel value="overview" pt="md">
                    <Stack gap="sm">
                      <Text>{selectedItem.description || 'No description provided.'}</Text>
                      {selectedItem.last_validation_error && (
                        <Group gap={6}>
                          <IconAlertTriangle size={18} color="var(--mantine-color-red-6)" />
                          <Text size="sm" c="red">
                            Last validation error: {selectedItem.last_validation_error}
                          </Text>
                        </Group>
                      )}
                    </Stack>
                  </Tabs.Panel>

                  <Tabs.Panel value="scripts" pt="md">
                    {selectedItem.source_type === 'powershell' ? (
                      <Stack gap="sm">
                        <Paper withBorder p="sm" radius="md">
                          <Text fw={600} mb={6}>
                            Detect script
                          </Text>
                          <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>
                            {selectedItem.detect_script || '—'}
                          </pre>
                        </Paper>
                        <Paper withBorder p="sm" radius="md">
                          <Text fw={600} mb={6}>
                            Install script
                          </Text>
                          <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>
                            {selectedItem.ps_script || '—'}
                          </pre>
                        </Paper>
                        <Paper withBorder p="sm" radius="md">
                          <Group justify="space-between" mb={6}>
                            <Text fw={600}>Uninstall script</Text>
                            <Tooltip label="Required for ensure=absent policies">
                              <IconInfoCircle size={16} />
                            </Tooltip>
                          </Group>
                          <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>
                            {selectedItem.ps_uninstall_script || '—'}
                          </pre>
                        </Paper>
                      </Stack>
                    ) : (
                      <Stack gap="sm">
                        <Paper withBorder p="sm" radius="md">
                          <Stack gap={4}>
                            <Text fw={600}>Winget package</Text>
                            <Text size="sm">ID: {selectedItem.winget_id || '—'}</Text>
                            <Text size="sm">Source: {selectedItem.winget_source || 'winget'}</Text>
                            <Text size="sm">Version: {selectedItem.winget_version || 'latest'}</Text>
                          </Stack>
                        </Paper>
                      </Stack>
                    )}
                  </Tabs.Panel>

                  <Tabs.Panel value="history" pt="md">
                    <Group gap={6}>
                      <IconInfoCircle size={16} />
                      <Text c="dimmed" size="sm">
                        History coming soon.
                      </Text>
                    </Group>
                  </Tabs.Panel>
                </Tabs>
              </Stack>
            )}
          </Paper>
        </Grid.Col>
      </Grid>

      <SoftwareLibraryEditorModal
        opened={editorOpen}
        onClose={() => setEditorOpen(false)}
        scope={scope}
        initialItem={editorItem}
        onCompleted={(item) => setSelectedId(item.id)}
      />

      <Modal opened={deleteOpen} onClose={() => setDeleteOpen(false)} title="Delete item" centered>
        <Stack gap="sm">
          <Text>Are you sure you want to delete this software library item?</Text>
          <Text size="sm" c="dimmed">
            This action cannot be undone.
          </Text>
          <Divider />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDeleteOpen(false)}>
              Cancel
            </Button>
            <Button
              color="red"
              loading={deleteMutation.isPending}
              onClick={() => deleteMutation.mutate()}
            >
              Delete
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Box>
  )
}
