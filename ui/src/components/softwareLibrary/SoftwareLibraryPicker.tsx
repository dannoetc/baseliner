import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Badge,
  Box,
  Button,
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
import { useDebouncedValue } from '@mantine/hooks'
import { api, SoftwareLibraryItemDetail, SoftwareLibraryListItem } from '../../lib/api'
import { loadSession } from '../../lib/auth'

type LibraryListItem = SoftwareLibraryListItem & { source: 'tenant' | 'global' }

type Props = {
  opened: boolean
  onClose: () => void
  onAdd: (resource: { id: string; ensure: 'present' | 'absent' }) => void
}

function shortSha(val?: string | null): string {
  if (!val) return ''
  return val.length > 12 ? `${val.slice(0, 12)}…` : val
}

function displayKind(item: LibraryListItem): string {
  if (item.kind) return item.kind
  if (item.source_type === 'powershell') return 'script.powershell'
  if (item.source_type === 'winget') return 'winget.package'
  return item.source_type || '—'
}

function displaySha(item: LibraryListItem, detail?: SoftwareLibraryItemDetail): string {
  const sha =
    detail?.sha256_install ||
    detail?.sha256_detect ||
    detail?.sha256_uninstall ||
    item.sha256_install ||
    item.sha256_detect ||
    item.sha256_uninstall
  if (sha) return shortSha(sha)
  const fallback = (item.id || '').slice(0, 8)
  return fallback ? `${fallback}…` : '—'
}

function ListPane({
  items,
  isLoading,
  isError,
  error,
  selectedId,
  onSelect,
  search,
  onSearchChange
}: {
  items: LibraryListItem[]
  isLoading: boolean
  isError: boolean
  error: unknown
  selectedId: string | null
  onSelect: (id: string) => void
  search: string
  onSearchChange: (value: string) => void
}) {
  return (
    <Stack gap="sm" flex={1}>
      <Group>
        <TextInput
          placeholder="Search library (name, id, kind)"
          value={search}
          onChange={(e) => onSearchChange(e.currentTarget.value)}
          style={{ flex: 1 }}
        />
        <Tooltip label="Filters coming soon" withArrow>
          <Button variant="default" disabled>
            Filters
          </Button>
        </Tooltip>
      </Group>

      <Paper withBorder radius="md" p="xs" style={{ minHeight: 380 }}>
        {isLoading ? (
          <Group>
            <Loader size="sm" />
            <Text>Loading library…</Text>
          </Group>
        ) : isError ? (
          <Text c="red">Error loading library: {String(error)}</Text>
        ) : items.length === 0 ? (
          <Text c="dimmed">No items found.</Text>
        ) : (
          <ScrollArea h={360}>
            <Table highlightOnHover withTableBorder withColumnBorders stickyHeader>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Name</Table.Th>
                  <Table.Th>Kind</Table.Th>
                  <Table.Th>SHA256</Table.Th>
                  <Table.Th>Source</Table.Th>
                  <Table.Th>Version</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {items.map((item) => (
                  <Table.Tr
                    key={item.id}
                    onClick={() => onSelect(item.id)}
                    style={{ cursor: 'pointer', background: selectedId === item.id ? '#F4F6F1' : undefined }}
                  >
                    <Table.Td>
                      <Stack gap={2}>
                        <Text fw={600}>{item.name}</Text>
                        <Text size="xs" c="dimmed">
                          {item.id}
                        </Text>
                      </Stack>
                    </Table.Td>
                    <Table.Td>{displayKind(item)}</Table.Td>
                    <Table.Td>{displaySha(item)}</Table.Td>
                    <Table.Td>
                      <Badge color={item.source === 'tenant' ? 'blue' : 'gray'}>{item.source}</Badge>
                    </Table.Td>
                    <Table.Td>{item.winget_version || '—'}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </ScrollArea>
        )}
      </Paper>
    </Stack>
  )
}

function DetailPane({
  item,
  detail,
  isLoading,
  isError,
  ensure,
  isPowershell,
  missingDetect,
  missingUninstall,
  ensureAbsentAllowed,
  onEnsureChange,
  onAdd,
  status
}: {
  item: LibraryListItem | null
  detail: SoftwareLibraryItemDetail | undefined
  isLoading: boolean
  isError: boolean
  ensure: 'present' | 'absent'
  isPowershell: boolean
  missingDetect: boolean
  missingUninstall: boolean
  ensureAbsentAllowed: boolean
  onEnsureChange: (value: 'present' | 'absent') => void
  onAdd: () => void
  status: { message: string; disabled: boolean }
}) {
  if (!item) {
    return (
      <Paper withBorder radius="md" p="lg" style={{ minHeight: 420 }}>
        <Text c="dimmed">Select an item to view details.</Text>
      </Paper>
    )
  }

  const titleSha = displaySha(item, detail)

  return (
    <Stack gap="sm" flex={1} style={{ minWidth: 360 }}>
      <Paper withBorder radius="md" p="md" style={{ minHeight: 420, position: 'relative' }}>
        <Stack gap="xs">
          <Group justify="space-between" align="flex-start">
            <Stack gap={4}>
              <Group gap="xs">
                <Title order={4}>{item.name}</Title>
                <Badge variant="light">{item.source_type}</Badge>
                <Badge color={item.source === 'tenant' ? 'blue' : 'gray'}>{item.source}</Badge>
              </Group>
              <Text size="sm" c="dimmed">
                SHA: {titleSha}
              </Text>
            </Stack>
            <SegmentedControl
              data={[
                { label: 'Ensure present', value: 'present' },
                { label: 'Ensure absent', value: 'absent' }
              ]}
              size="xs"
              value={ensure}
              onChange={(val) => onEnsureChange(val as 'present' | 'absent')}
            />
          </Group>
          {ensure === 'absent' && isPowershell && (missingDetect || missingUninstall) ? (
            <Text size="sm" c="red">
              ensure=absent requires detect and uninstall scripts
            </Text>
          ) : null}

          <Tabs defaultValue="versions">
            <Tabs.List>
              <Tabs.Tab value="versions">Versions</Tabs.Tab>
              <Tabs.Tab value="preview">Preview</Tabs.Tab>
              <Tabs.Tab value="history">History</Tabs.Tab>
            </Tabs.List>

            <Tabs.Panel value="versions" pt="sm">
              {isLoading ? (
                <Group>
                  <Loader size="sm" />
                  <Text>Loading versions…</Text>
                </Group>
              ) : isError ? (
                <Text c="red">Failed to load detail.</Text>
              ) : detail ? (
                <Stack gap="xs">
                  <Group gap="xs">
                    <Text fw={600}>Current</Text>
                    <Badge variant="light">{detail.winget_version || 'n/a'}</Badge>
                  </Group>
                  <Text size="sm" c="dimmed">
                    Updated at: {detail.updated_at || 'unknown'}
                  </Text>
                  {detail.created_by_actor_type ? (
                    <Text size="sm" c="dimmed">
                      Author: {detail.created_by_actor_type} {detail.created_by_actor_id || ''}
                    </Text>
                  ) : null}
                </Stack>
              ) : (
                <Text c="dimmed">No detail available.</Text>
              )}
            </Tabs.Panel>

            <Tabs.Panel value="preview" pt="sm">
              {isLoading ? (
                <Group>
                  <Loader size="sm" />
                  <Text>Loading preview…</Text>
                </Group>
              ) : detail ? (
                <Stack gap="sm">
                  <Text fw={600} size="sm">
                    Detect
                  </Text>
                  <Paper withBorder p="sm">
                    <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{detail.detect_script || 'Preview unavailable'}</pre>
                  </Paper>
                  <Text fw={600} size="sm">
                    Install / Remediate
                  </Text>
                  <Paper withBorder p="sm">
                    <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{detail.ps_script || 'Preview unavailable'}</pre>
                  </Paper>
                  <Text fw={600} size="sm">
                    Uninstall
                  </Text>
                  <Paper withBorder p="sm">
                    <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>
                      {detail.ps_uninstall_script || 'Preview unavailable'}
                    </pre>
                  </Paper>
                </Stack>
              ) : (
                <Text c="dimmed">Preview unavailable</Text>
              )}
            </Tabs.Panel>

            <Tabs.Panel value="history" pt="sm">
              <Text c="dimmed">No history yet.</Text>
            </Tabs.Panel>
          </Tabs>
        </Stack>

        <Group
          justify="space-between"
          align="center"
          p="md"
          style={{
            position: 'sticky',
            bottom: 0,
            left: 0,
            right: 0,
            background: 'white',
            borderTop: '1px solid #E1E4DE',
            marginTop: 12
          }}
        >
          <Text size="sm" c={status.disabled ? 'red' : 'dimmed'}>
            Status: {status.message}
          </Text>
          <Button onClick={onAdd} disabled={status.disabled || !ensureAbsentAllowed} data-testid="add-to-policy">
            Add to policy →
          </Button>
        </Group>
      </Paper>
    </Stack>
  )
}

export default function SoftwareLibraryPicker({ opened, onClose, onAdd }: Props) {
  const [search, setSearch] = useState('')
  const [debouncedSearch] = useDebouncedValue(search, 250)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [ensure, setEnsure] = useState<'present' | 'absent'>('present')

  const {
    data: listData,
    isLoading: listLoading,
    isError: listIsError,
    error: listError
  } = useQuery({
    queryKey: ['software-library-picker', debouncedSearch],
    queryFn: async () => {
      const session = loadSession()
      const queries: Promise<{ items: SoftwareLibraryListItem[] }>[] = [
        api.listGlobalSoftwareLibrary({ q: debouncedSearch, limit: 50, offset: 0 })
      ]
      if (session?.tenantId) {
        queries.unshift(api.listTenantSoftwareLibrary({ q: debouncedSearch, limit: 50, offset: 0 }))
      }
      const [tenantResp, globalResp] = session?.tenantId ? await Promise.all(queries) : [null, await queries[0]]

      const tenantItems =
        tenantResp?.items.map((item) => ({ ...item, source: 'tenant' as const })) ?? ([] as LibraryListItem[])
      const globalItems =
        globalResp?.items.map((item) => ({ ...item, source: 'global' as const })) ?? ([] as LibraryListItem[])
      return [...tenantItems, ...globalItems]
    },
    staleTime: 30_000
  })

  const items = useMemo(() => listData || [], [listData])

  useEffect(() => {
    if (!items.length) {
      setSelectedId(null)
      return
    }
    if (selectedId && items.some((item) => item.id === selectedId)) {
      return
    }
    setSelectedId(items[0]?.id ?? null)
  }, [items, selectedId])

  const selectedItem = useMemo(() => items.find((i) => i.id === selectedId) || null, [items, selectedId])

  const {
    data: detailResp,
    isLoading: detailLoading,
    isError: detailError
  } = useQuery({
    queryKey: ['software-library-picker-detail', selectedItem?.id, selectedItem?.source],
    queryFn: () => api.getSoftwareLibraryItem(selectedItem!.id, selectedItem?.source),
    enabled: !!selectedItem
  })

  useEffect(() => {
    setEnsure('present')
  }, [selectedId])

  const detail = detailResp?.item

  const isPowershell = (detail?.source_type || selectedItem?.source_type) === 'powershell'
  const missingDetect = isPowershell && ensure === 'absent' && !detail?.detect_script?.trim()
  const missingUninstall = isPowershell && ensure === 'absent' && !detail?.ps_uninstall_script?.trim()
  const awaitingDetailForAbsent = ensure === 'absent' && !detail && !selectedItem?.source_type

  const ensureAbsentAllowed =
    ensure !== 'absent' ||
    (!isPowershell && !awaitingDetailForAbsent) ||
    (!!detail && !missingDetect && !missingUninstall)

  const status = useMemo(() => {
    if (!selectedItem) return { message: 'select an item', disabled: true }
    if (detailError) return { message: 'error loading detail', disabled: true }
    if (detailLoading && isPowershell) return { message: 'loading detail…', disabled: true }
    if (awaitingDetailForAbsent) return { message: 'loading detail…', disabled: true }
    if (ensure === 'absent' && isPowershell) {
      if (!detail) return { message: 'loading detail…', disabled: true }
      if (missingDetect || missingUninstall) {
        return { message: 'missing detect/uninstall scripts', disabled: true }
      }
    }
    return { message: 'ready', disabled: false }
  }, [
    selectedItem,
    detailError,
    detailLoading,
    isPowershell,
    ensure,
    missingDetect,
    missingUninstall,
    awaitingDetailForAbsent
  ])

  const handleAdd = () => {
    if (!selectedItem) return
    onAdd({ id: selectedItem.id, ensure })
  }

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title="Software & Script Library"
      size="80%"
      padding="lg"
    >
      <Group align="flex-start" gap="lg">
        <ListPane
          items={items}
          isLoading={listLoading}
          isError={listIsError}
          error={listError}
          selectedId={selectedId}
          onSelect={(id) => setSelectedId(id)}
          search={search}
          onSearchChange={setSearch}
        />
        <DetailPane
          item={selectedItem}
          detail={detail}
          isLoading={detailLoading}
          isError={detailError}
          ensure={ensure}
          isPowershell={isPowershell}
          missingDetect={missingDetect}
          missingUninstall={missingUninstall}
          ensureAbsentAllowed={ensureAbsentAllowed}
          onEnsureChange={(val) => setEnsure(val)}
          onAdd={handleAdd}
          status={{ message: status.message, disabled: status.disabled || !ensureAbsentAllowed || !selectedItem }}
        />
      </Group>
    </Modal>
  )
}
