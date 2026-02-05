import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ActionIcon,
  Badge,
  Box,
  Button,
  Card,
  Divider,
  Group,
  Loader,
  Modal,
  ScrollArea,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  Tooltip
} from '@mantine/core'
import { IconCopy } from '@tabler/icons-react'
import { useDebouncedValue } from '@mantine/hooks'
import { showNotification } from '@mantine/notifications'
import { api, SoftwareLibraryListItem, SoftwareLibraryScope } from '../lib/api'
import { loadSession } from '../lib/auth'
import SoftwareLibraryEditorModal from '../components/softwareLibrary/SoftwareLibraryEditorModal'
import PreviewModal from '../components/softwareLibrary/PreviewModal'
import { displayResourceType } from '../lib/resourceDisplay'
import { LibraryDetailHeader, LibraryHeader } from '../components/library'

function formatDate(v?: string | null) {
  if (!v) return '—'
  try {
    const d = new Date(v)
    if (Number.isNaN(d.getTime())) return v
    return d.toLocaleString()
  } catch {
    return v
  }
}

function formatError(err: unknown): string {
  if (!err) return 'Unknown error'
  if (typeof err === 'string') return err
  if (err instanceof Error) return err.message
  const anyErr = err as any
  if (typeof anyErr?.message === 'string') return anyErr.message
  if (typeof anyErr?.detail === 'string') return anyErr.detail
  if (anyErr?.detail && typeof anyErr.detail === 'object') {
    try {
      return JSON.stringify(anyErr.detail)
    } catch {
      /* ignore */
    }
  }
  try {
    return JSON.stringify(err)
  } catch {
    return String(err)
  }
}

function getPreferredSha(item?: SoftwareLibraryListItem | null) {
  return item?.sha256_install || item?.sha256_detect || item?.sha256_uninstall || item?.sha256 || ''
}

function PreviewBlock({
  label,
  value
}: {
  label: string
  value?: string | null
}) {
  const [modalOpen, setModalOpen] = useState(false)

  const handleCopy = async () => {
    if (!value) {
      showNotification({ title: 'Nothing to copy', message: 'No preview content available.', color: 'yellow' })
      return
    }
    if (!navigator?.clipboard?.writeText) {
      showNotification({ title: 'Clipboard unavailable', message: 'Copy is not supported in this browser.', color: 'red' })
      return
    }
    try {
      await navigator.clipboard.writeText(value)
      showNotification({ title: 'Copied', message: 'Copied to clipboard.', color: 'green' })
    } catch {
      showNotification({ title: 'Copy failed', message: 'Unable to copy to clipboard.', color: 'red' })
    }
  }

  return (
    <Stack gap={6}>
      <Group justify="space-between" align="center">
        <Text fw={600} size="sm">
          {label}
        </Text>
        <Group gap="xs">
          <Button size="xs" variant="subtle" onClick={handleCopy}>
            Copy
          </Button>
          <Button size="xs" variant="subtle" onClick={() => setModalOpen(true)}>
            Expand
          </Button>
        </Group>
      </Group>
      <Box
        style={{
          border: '1px solid var(--mantine-color-gray-3)',
          borderRadius: 6,
          padding: 10,
          maxHeight: 200,
          overflow: 'auto'
        }}
      >
        <Text
          component="pre"
          style={{
            margin: 0,
            whiteSpace: 'pre-wrap',
            fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
          }}
        >
          {value || 'Preview unavailable'}
        </Text>
      </Box>
      <PreviewModal opened={modalOpen} onClose={() => setModalOpen(false)} title={label} body={value ?? null} />
    </Stack>
  )
}

type TabKey = 'tenant' | 'global'

export default function SoftwareLibraryPage() {
  const queryClient = useQueryClient()
  const session = loadSession()
  const tenantId = session?.tenantId ?? null

  const [tab, setTab] = useState<TabKey>(tenantId ? 'tenant' : 'global')
  const [search, setSearch] = useState('')
  const [debouncedSearch] = useDebouncedValue(search, 350)
  const [includeInactive, setIncludeInactive] = useState(false)
  const [limit] = useState(50)
  const [offset, setOffset] = useState(0)

  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [editorOpen, setEditorOpen] = useState(false)
  const [editorItem, setEditorItem] = useState<SoftwareLibraryListItem | null>(null)

  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleteItem, setDeleteItem] = useState<SoftwareLibraryListItem | null>(null)

  const [copyState, setCopyState] = useState<{ key: string; status: 'copied' | 'error' } | null>(null)

  const scope: SoftwareLibraryScope = tab === 'tenant' ? 'tenant' : 'global'

  const listQuery = useQuery({
    queryKey: ['software-library-items', scope, tenantId, debouncedSearch, includeInactive, limit, offset],
    queryFn: () => {
      if (scope === 'tenant') {
        if (!tenantId) throw new Error('Tenant is required for tenant library')
        return api.listTenantSoftwareLibrary({
          tenantId,
          q: debouncedSearch || undefined,
          include_inactive: includeInactive ? 'true' : 'false',
          limit,
          offset
        })
      }
      return api.listGlobalSoftwareLibrary({
        q: debouncedSearch || undefined,
        include_inactive: includeInactive ? 'true' : 'false',
        limit,
        offset
      })
    },
    staleTime: 30_000
  })

  const items = useMemo(() => listQuery.data?.items ?? [], [listQuery.data])
  const selectedItem = useMemo(() => items.find((i) => i.id === selectedId) ?? null, [items, selectedId])

  const detailQuery = useQuery({
    queryKey: ['software-library-item', scope, tenantId, selectedId],
    queryFn: () => {
      if (!selectedId) throw new Error('No item selected')
      return api.getSoftwareLibraryItem({ id: selectedId, scope, tenantId: tenantId ?? undefined })
    },
    enabled: !!selectedId
  })

  const detailItem = useMemo(
    () => (detailQuery.data?.item as SoftwareLibraryListItem | undefined) || selectedItem,
    [detailQuery.data, selectedItem]
  )
  const detailSha = useMemo(() => getPreferredSha(detailItem), [detailItem])
  const detailShaLabel = detailSha ? (detailSha.length > 12 ? `${detailSha.slice(0, 12)}…` : detailSha) : '—'

  const handleCopy = async (key: string, value?: string | null) => {
    if (!value) return
    if (!navigator?.clipboard?.writeText) {
      setCopyState({ key, status: 'error' })
      showNotification({ title: 'Clipboard unavailable', message: 'Copy is not supported in this browser.', color: 'red' })
      setTimeout(() => setCopyState((prev) => (prev?.key === key ? null : prev)), 1500)
      return
    }
    try {
      await navigator.clipboard.writeText(value)
      setCopyState({ key, status: 'copied' })
      showNotification({ title: 'Copied', message: 'Copied to clipboard.', color: 'green' })
    } catch {
      setCopyState({ key, status: 'error' })
      showNotification({ title: 'Copy failed', message: 'Unable to copy to clipboard.', color: 'red' })
    }
    setTimeout(() => setCopyState((prev) => (prev?.key === key ? null : prev)), 1500)
  }

  const copyLabel = (key: string) => {
    if (copyState?.key !== key) return 'Copy'
    return copyState.status === 'copied' ? 'Copied' : 'Clipboard unavailable'
  }

  // Keep a reasonable selection as lists change.
  if (items.length > 0 && !selectedId) {
    setSelectedId(items[0]?.id ?? null)
  } else if (selectedId && items.length > 0 && !items.some((i) => i.id === selectedId)) {
    setSelectedId(items[0]?.id ?? null)
  }

  const openCreate = () => {
    setEditorItem(null)
    setEditorOpen(true)
  }

  const openEdit = () => {
    if (!selectedItem) return
    setEditorItem(selectedItem)
    setEditorOpen(true)
  }

  const requestDelete = () => {
    if (!selectedItem) return
    setDeleteItem(selectedItem)
    setDeleteOpen(true)
  }

  const deleteMutation = useMutation({
    mutationFn: async () => {
      if (!deleteItem) return
      await api.deleteSoftwareLibraryItem({ id: deleteItem.id, scope, tenantId: tenantId ?? undefined })
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['software-library-items'] })
      setDeleteOpen(false)
      setDeleteItem(null)
    }
  })

  const closeDelete = () => {
    setDeleteOpen(false)
    setDeleteItem(null)
    deleteMutation.reset()
  }

  return (
    <Stack gap="md">
      <LibraryHeader
        title="Software & Script Library"
        subtitle="Manage reusable install/ensure items. Tenant items are private to the selected tenant; global items are curated and shared."
        actions={<Button onClick={openCreate}>Add item</Button>}
      />

      <Group gap="md" align="flex-start" wrap="nowrap">
        <Card withBorder radius="md" style={{ flex: 1, minWidth: 520 }}>
          <Stack gap="sm">
            <Tabs
              value={tab}
              onChange={(v) => {
                setTab((v as TabKey) || tab)
                setOffset(0)
              }}
            >
              <Tabs.List>
                <Tabs.Tab value="tenant" disabled={!tenantId}>
                  Tenant
                </Tabs.Tab>
                <Tabs.Tab value="global">Global</Tabs.Tab>
              </Tabs.List>
            </Tabs>

            <Group gap="sm">
              <TextInput
                placeholder="Search by name, id, or source type…"
                value={search}
                onChange={(e) => {
                  setSearch(e.currentTarget.value)
                  setOffset(0)
                }}
                style={{ flex: 1 }}
              />
              <Tooltip label="Toggle to show inactive items" withArrow>
                <Button variant={includeInactive ? 'filled' : 'default'} onClick={() => setIncludeInactive((v) => !v)}>
                  {includeInactive ? 'Including inactive' : 'Active only'}
                </Button>
              </Tooltip>
            </Group>

            <Divider />

            {listQuery.isLoading ? (
              <Group>
                <Loader size="sm" />
                <Text>Loading…</Text>
              </Group>
            ) : listQuery.isError ? (
              <Text c="red">Error loading items: {formatError(listQuery.error)}</Text>
            ) : items.length === 0 ? (
              <Text c="dimmed">No library items found.</Text>
            ) : (
              <Stack gap="xs">
                <ScrollArea h={520}>
                  <Table highlightOnHover withTableBorder withColumnBorders stickyHeader>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Name</Table.Th>
                        <Table.Th>Source</Table.Th>
                        <Table.Th>Metadata</Table.Th>
                        <Table.Th>Active</Table.Th>
                        <Table.Th>Validated</Table.Th>
                        <Table.Th>Updated</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {items.map((it) => (
                      <Table.Tr
                        key={it.id}
                        onClick={() => setSelectedId(it.id)}
                        onKeyDown={(event) => {
                          if (event.key === 'Enter') {
                            event.preventDefault()
                            setSelectedId(it.id)
                          }
                        }}
                        tabIndex={0}
                        aria-label={`Select ${it.name}`}
                        style={{
                          cursor: 'pointer',
                          background: it.id === selectedId ? 'var(--mantine-color-gray-1)' : undefined
                        }}
                      >
                          <Table.Td>
                            <Stack gap={2}>
                              <Text fw={600}>{it.name}</Text>
                              <Text size="xs" c="dimmed">
                                {it.id}
                              </Text>
                            </Stack>
                          </Table.Td>
                          <Table.Td>
                            <Badge variant="light">{displayResourceType(it.source_type || 'resource')}</Badge>
                          </Table.Td>
                          <Table.Td>
                            <Group gap={4}>
                              <Badge color={it.scope === 'global' ? 'violet' : 'blue'}>{it.scope || scope}</Badge>
                              {it.publisher ? <Badge variant="outline">{it.publisher}</Badge> : null}
                              {it.category ? <Badge variant="outline">{it.category}</Badge> : null}
                            </Group>
                          </Table.Td>
                          <Table.Td>{it.active ? 'yes' : 'no'}</Table.Td>
                          <Table.Td>{formatDate(it.last_validated_at)}</Table.Td>
                          <Table.Td>{formatDate(it.updated_at)}</Table.Td>
                        </Table.Tr>
                      ))}
                    </Table.Tbody>
                  </Table>
                </ScrollArea>
                <Group justify="space-between">
                  <Button variant="default" onClick={() => setOffset((v) => Math.max(0, v - limit))} disabled={offset === 0}>
                    Prev
                  </Button>
                  <Button variant="default" onClick={() => setOffset((v) => v + limit)} disabled={items.length < limit}>
                    Next
                  </Button>
                </Group>
              </Stack>
            )}
          </Stack>
        </Card>

        <Card withBorder radius="md" style={{ width: 520, minWidth: 360 }}>
          <Stack gap="sm">
            <LibraryDetailHeader
              title={selectedItem?.name ?? 'Select an item'}
              subtitle={
                selectedItem ? selectedItem.description || `ID: ${selectedItem.id}` : undefined
              }
              actions={
                <Group gap="xs">
                  <Button variant="default" onClick={openEdit} disabled={!selectedItem}>
                    Edit
                  </Button>
                  <Button color="red" variant="light" onClick={requestDelete} disabled={!selectedItem}>
                    Delete
                  </Button>
                </Group>
              }
            />
            {selectedItem ? (
              <Stack gap={2}>
                <Group gap="xs">
                  <Text size="sm" c="dimmed">
                    ID: {selectedItem.id}
                  </Text>
                  <Tooltip label={copyLabel('detail-id')} withArrow>
                    <ActionIcon
                      variant="subtle"
                      size="sm"
                      onClick={() => handleCopy('detail-id', selectedItem.id)}
                      aria-label="Copy ID"
                    >
                      <IconCopy size={14} />
                    </ActionIcon>
                  </Tooltip>
                </Group>
                <Group gap="xs">
                  <Text size="sm" c="dimmed">
                    SHA: {detailShaLabel}
                  </Text>
                  <Tooltip label={copyLabel('detail-sha')} withArrow>
                    <ActionIcon
                      variant="subtle"
                      size="sm"
                      onClick={() => handleCopy('detail-sha', detailSha)}
                      aria-label="Copy SHA"
                    >
                      <IconCopy size={14} />
                    </ActionIcon>
                  </Tooltip>
                </Group>
              </Stack>
            ) : null}

            <Divider />

            {detailQuery.isLoading ? (
              <Group>
                <Loader size="sm" />
                <Text>Loading details…</Text>
              </Group>
            ) : detailQuery.isError ? (
              <Text c="red">Error loading item details: {formatError(detailQuery.error)}</Text>
            ) : !selectedItem ? (
              <Text c="dimmed">Select an item to view details.</Text>
            ) : (
              <Stack gap="xs">
                <Group gap="xs">
                  <Badge color={selectedItem.scope === 'global' ? 'violet' : 'blue'}>{selectedItem.scope}</Badge>
                  {selectedItem.publisher ? <Badge variant="outline">Publisher: {selectedItem.publisher}</Badge> : null}
                  {selectedItem.category ? <Badge variant="outline">Category: {selectedItem.category}</Badge> : null}
                  <Badge variant="light">{displayResourceType(selectedItem.source_type || 'resource')}</Badge>
                  <Badge color={selectedItem.active ? 'green' : 'gray'} variant="light">
                    {selectedItem.active ? 'Active' : 'Inactive'}
                  </Badge>
                </Group>

                <Divider my="sm" />

                <Box>
                  <PreviewBlock label="Detect script" value={detailQuery.data?.item.detect_script || ''} />
                </Box>
                {selectedItem.source_type === 'powershell' ? (
                  <>
                    <Box>
                      <PreviewBlock label="Install" value={detailQuery.data?.item.ps_script || ''} />
                    </Box>
                    <Box>
                      <PreviewBlock label="Uninstall" value={detailQuery.data?.item.ps_uninstall_script || ''} />
                    </Box>
                  </>
                ) : null}
              </Stack>
            )}
          </Stack>
        </Card>
      </Group>

      <SoftwareLibraryEditorModal
        opened={editorOpen}
        scope={scope}
        tenantId={tenantId ?? undefined}
        initialItem={editorItem}
        onClose={() => setEditorOpen(false)}
        onSaved={async () => {
          await queryClient.invalidateQueries({ queryKey: ['software-library-items'] })
          if (editorItem?.id) {
            await queryClient.invalidateQueries({ queryKey: ['software-library-item', scope, tenantId, editorItem.id] })
          }
        }}
      />

      <Modal opened={deleteOpen} onClose={closeDelete} title="Delete item" centered>
        <Stack gap="sm">
          <Text>
            Delete <b>{deleteItem?.name}</b>? This cannot be undone.
          </Text>

          {deleteMutation.isError ? <Text c="red">{formatError(deleteMutation.error)}</Text> : null}

          <Group justify="flex-end">
            <Button variant="default" onClick={closeDelete} disabled={deleteMutation.isPending}>
              Cancel
            </Button>
            <Button
              color="red"
              onClick={() => deleteMutation.mutate()}
              loading={deleteMutation.isPending}
              disabled={!deleteItem}
            >
              Delete
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
