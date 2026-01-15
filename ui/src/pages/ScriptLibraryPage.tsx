import { useMemo, useState } from 'react'
import {
  ActionIcon,
  Badge,
  Button,
  Card,
  Group,
  ScrollArea,
  SegmentedControl,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
  Tooltip,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { IconPencil, IconPlus, IconSearch, IconStar, IconStarFilled, IconTrash } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ScriptLibraryItemDetail, ScriptLibraryListItem } from '../lib/api'
import { usePinnedIds } from '../lib/pins'
import CodeEditor from '../components/CodeEditor'
import ScriptLibraryEditorModal from '../components/scriptLibrary/ScriptLibraryEditorModal'

function scopeLabel(scope: string) {
  if (scope === 'global') return 'Global'
  return 'Tenant'
}

export default function ScriptLibraryPage() {
  const qc = useQueryClient()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [createOpened, createHandlers] = useDisclosure(false)
  const [editOpened, editHandlers] = useDisclosure(false)

  const [scopeFilter, setScopeFilter] = useState<'all' | 'tenant' | 'global'>('all')
  const [search, setSearch] = useState('')

  const { pinned, pinnedSet, togglePinned } = usePinnedIds('baseliner.pins.scriptLibrary')

  const listQuery = useQuery({
    queryKey: ['scriptLibrary', 'list'],
    queryFn: () => api.listScriptLibraryItems({ limit: 200, include_inactive: true })
  })

  const items = (listQuery.data?.items ?? []) as ScriptLibraryListItem[]

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    let out = items
    if (scopeFilter !== 'all') out = out.filter((it) => it.scope === scopeFilter)
    if (q) {
      out = out.filter((it) => {
        const hay = `${it.name} ${it.description ?? ''} ${it.language}`.toLowerCase()
        return hay.includes(q)
      })
    }
    return [...out].sort((a, b) => {
      const ap = pinnedSet.has(a.id) ? 0 : 1
      const bp = pinnedSet.has(b.id) ? 0 : 1
      if (ap !== bp) return ap - bp
      return a.name.localeCompare(b.name)
    })
  }, [items, search, scopeFilter, pinned])

  const detailQuery = useQuery({
    queryKey: ['scriptLibrary', 'detail', selectedId],
    queryFn: () => api.getScriptLibraryItem(selectedId!),
    enabled: !!selectedId
  })

  const selectedItem = detailQuery.data?.item as ScriptLibraryItemDetail | undefined

  const deleteMutation = useMutation({
    mutationFn: async (id: string) => {
      await api.deleteScriptLibraryItem(id)
    },
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['scriptLibrary', 'list'] })
      if (selectedId) setSelectedId(null)
    }
  })

  const rows = filtered.map((it) => {
    const isPinned = pinnedSet.has(it.id)
    return (
      <Table.Tr
        key={it.id}
        onClick={() => setSelectedId(it.id)}
        style={{ cursor: 'pointer', background: selectedId === it.id ? 'var(--mantine-color-gray-1)' : undefined }}
      >
        <Table.Td w={42}>
          <Tooltip label={isPinned ? 'Unpin' : 'Pin'}>
            <ActionIcon
              variant="subtle"
              onClick={(e) => {
                e.preventDefault()
                e.stopPropagation()
                togglePinned(it.id)
              }}
            >
              {isPinned ? <IconStarFilled size={16} /> : <IconStar size={16} />}
            </ActionIcon>
          </Tooltip>
        </Table.Td>
        <Table.Td>
          <Text fw={600}>{it.name}</Text>
          {it.description ? (
            <Text size="sm" c="dimmed" lineClamp={1}>
              {it.description}
            </Text>
          ) : null}
        </Table.Td>
        <Table.Td w={120}>
          <Badge variant="light">{it.language}</Badge>
        </Table.Td>
        <Table.Td w={100}>
          <Badge variant="light">{scopeLabel(it.scope)}</Badge>
        </Table.Td>
        <Table.Td w={90}>
          <Badge color={it.active ? 'green' : 'gray'} variant="light">
            {it.active ? 'Active' : 'Inactive'}
          </Badge>
        </Table.Td>
      </Table.Tr>
    )
  })

  return (
    <Stack gap="md">
      <Group justify="space-between">
        <div>
          <Title order={2}>Script Library</Title>
          <Text c="dimmed" size="sm">
            Reusable scripts for policies and software installs.
          </Text>
        </div>

        <Button
          leftSection={<IconPlus size={16} />}
          onClick={() => {
            setEditingId(null)
            createHandlers.open()
          }}
        >
          New script
        </Button>
      </Group>

      <Group align="flex-start" wrap="nowrap">
        <Card withBorder radius="md" style={{ flex: 1, minWidth: 520 }}>
          <Group justify="space-between" mb="sm" align="flex-end">
            <TextInput
              leftSection={<IconSearch size={16} />}
              placeholder="Search scripts…"
              value={search}
              onChange={(e) => setSearch(e.currentTarget.value)}
              style={{ flex: 1 }}
            />
            <SegmentedControl
              value={scopeFilter}
              onChange={(v) => setScopeFilter(v as any)}
              data={[
                { label: 'All', value: 'all' },
                { label: 'Tenant', value: 'tenant' },
                { label: 'Global', value: 'global' }
              ]}
            />
          </Group>

          <ScrollArea h={520}>
            <Table highlightOnHover striped>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th w={42}></Table.Th>
                  <Table.Th>Name</Table.Th>
                  <Table.Th w={120}>Language</Table.Th>
                  <Table.Th w={100}>Scope</Table.Th>
                  <Table.Th w={90}>Status</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {rows.length ? (
                  rows
                ) : (
                  <Table.Tr>
                    <Table.Td colSpan={5}>
                      <Text c="dimmed" ta="center" py="md">
                        {listQuery.isLoading ? 'Loading…' : 'No scripts found'}
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                )}
              </Table.Tbody>
            </Table>
          </ScrollArea>
        </Card>

        <Card withBorder radius="md" style={{ width: 520 }}>
          {selectedItem ? (
            <Stack gap="sm">
              <Group justify="space-between" align="flex-start">
                <div>
                  <Text fw={700} size="lg">
                    {selectedItem.name}
                  </Text>
                  {selectedItem.description ? (
                    <Text size="sm" c="dimmed">
                      {selectedItem.description}
                    </Text>
                  ) : null}
                </div>

                <Group gap={6}>
                  <ActionIcon
                    variant="subtle"
                    onClick={() => {
                      setEditingId(selectedItem.id)
                      editHandlers.open()
                    }}
                  >
                    <IconPencil size={16} />
                  </ActionIcon>
                  <ActionIcon
                    variant="subtle"
                    color="red"
                    onClick={() => {
                      if (!confirm('Delete this script? This cannot be undone.')) return
                      deleteMutation.mutate(selectedItem.id)
                    }}
                  >
                    <IconTrash size={16} />
                  </ActionIcon>
                </Group>
              </Group>

              <Group>
                <Badge variant="light">{selectedItem.language}</Badge>
                <Badge variant="light">{scopeLabel(selectedItem.scope)}</Badge>
                <Badge color={selectedItem.active ? 'green' : 'gray'} variant="light">
                  {selectedItem.active ? 'Active' : 'Inactive'}
                </Badge>
              </Group>

              <div>
                <Text size="sm" fw={600} mb={6}>
                  Body
                </Text>
                <CodeEditor
                  value={selectedItem.body ?? ''}
                  onChange={() => {}}
                  readOnly
                  minHeight={320}
                  ariaLabel="Script body"
                  language="powershell"
                />
              </div>
            </Stack>
          ) : (
            <Text c="dimmed">Select a script to view details.</Text>
          )}
        </Card>
      </Group>

      <ScriptLibraryEditorModal
        opened={createOpened}
        onClose={createHandlers.close}
        onSaved={() => {
          createHandlers.close()
        }}
      />

      <ScriptLibraryEditorModal
        opened={editOpened}
        onClose={editHandlers.close}
        itemId={editingId ?? undefined}
        onSaved={() => {
          editHandlers.close()
        }}
      />
    </Stack>
  )
}
