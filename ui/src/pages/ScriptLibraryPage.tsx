import { useEffect, useMemo, useState } from 'react'
import {
  Anchor,
  ActionIcon,
  Badge,
  Button,
  Card,
  Checkbox,
  Group,
  Loader,
  Modal,
  ScrollArea,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Tooltip,
} from '@mantine/core'
import { useDisclosure, useDebouncedValue } from '@mantine/hooks'
import {
  IconArrowBackUp,
  IconCopy,
  IconGitBranch,
  IconPencil,
  IconPlus,
  IconSearch,
  IconStack2,
  IconUpload,
} from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { showNotification } from '@mantine/notifications'
import { Link, useSearchParams } from 'react-router-dom'
import {
  api,
  ScriptLibraryItemDetail,
  ScriptLibraryListItem,
  ScriptLibraryVersionSummary,
  ScriptScope,
} from '../lib/api'
import { usePinnedIds } from '../lib/pins'
import CodeEditor from '../components/CodeEditor'
import ScriptLibraryEditorModal from '../components/scriptLibrary/ScriptLibraryEditorModal'
import { LibraryDetailHeader, LibraryHeader } from '../components/library'
import QueryStateCard from '../components/states/QueryStateCard'
import { isCuratedScope, scopeUiLabel } from '../lib/libraryScope'

type ScopeFilter = 'local' | 'global' | 'all'

function formatError(err: unknown): string {
  if (!err) return 'Unknown error'
  if (typeof err === 'string') return err
  if (err instanceof Error) return err.message
  const anyErr = err as any
  return anyErr?.detail?.detail || anyErr?.detail || anyErr?.message || 'Unknown error'
}

function copyText(label: string, value?: string | null) {
  if (!value || !navigator?.clipboard?.writeText) return
  navigator.clipboard
    .writeText(value)
    .then(() => showNotification({ title: 'Copied', message: `${label} copied`, color: 'green' }))
    .catch(() => showNotification({ title: 'Copy failed', message: 'Clipboard write failed', color: 'red' }))
}

function scopeBadge(scope: ScriptScope) {
  return <Badge color={scope === 'global' ? 'violet' : 'blue'}>{scopeUiLabel(scope)}</Badge>
}

export default function ScriptLibraryPage() {
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const scopeParam = (params.get('scriptsScope') as ScopeFilter | null) ?? 'local'
  const scopeFilter: ScopeFilter = ['local', 'global', 'all'].includes(scopeParam) ? scopeParam : 'local'

  const [search, setSearch] = useState('')
  const [debouncedSearch] = useDebouncedValue(search, 250)
  const [forkedOnly, setForkedOnly] = useState(false)
  const [upstreamOnly, setUpstreamOnly] = useState(false)
  const [showDeprecated, setShowDeprecated] = useState(false)

  const [selectedId, setSelectedId] = useState<string | null>(params.get('scriptId'))
  const [cloneOpened, cloneHandlers] = useDisclosure(false)
  const [versionsOpened, versionsHandlers] = useDisclosure(false)
  const [draftOpened, draftHandlers] = useDisclosure(false)
  const [createOpened, createHandlers] = useDisclosure(false)

  const [cloneName, setCloneName] = useState('')
  const [cloneNotes, setCloneNotes] = useState('')

  const [draftVersion, setDraftVersion] = useState<ScriptLibraryVersionSummary | null>(null)
  const [draftBody, setDraftBody] = useState('')
  const [draftMessage, setDraftMessage] = useState('')

  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null)

  const { pinnedSet, togglePinned } = usePinnedIds('baseliner.pins.scriptLibrary')

  const listQuery = useQuery({
    queryKey: ['scriptLibrary', 'list', scopeFilter, debouncedSearch],
    queryFn: () =>
      api.listScriptLibraryItems({
        limit: 200,
        scope: scopeFilter,
        search: debouncedSearch || undefined,
        include_inactive: true,
      }),
  })

  const items = (listQuery.data?.items ?? []) as ScriptLibraryListItem[]

  const filtered = useMemo(() => {
    let out = items
    if (!showDeprecated) out = out.filter((it) => !it.deprecated)
    if (forkedOnly) out = out.filter((it) => it.scope === 'local' && !!it.origin_item_id)
    if (upstreamOnly) out = out.filter((it) => it.scope === 'local' && !!it.upstream_has_updates)
    return [...out].sort((a, b) => {
      const ap = pinnedSet.has(a.id) ? 0 : 1
      const bp = pinnedSet.has(b.id) ? 0 : 1
      if (ap !== bp) return ap - bp
      return a.name.localeCompare(b.name)
    })
  }, [items, showDeprecated, forkedOnly, upstreamOnly, pinnedSet])

  useEffect(() => {
    if (selectedId && !filtered.some((it) => it.id === selectedId) && filtered[0]) setSelectedId(filtered[0].id)
    if (!selectedId && filtered[0]) setSelectedId(filtered[0].id)
  }, [filtered, selectedId])

  useEffect(() => {
    const next = new URLSearchParams(params)
    if (selectedId) next.set('scriptId', selectedId)
    else next.delete('scriptId')
    setParams(next, { replace: true })
  }, [selectedId])

  const detailQuery = useQuery({
    queryKey: ['scriptLibrary', 'detail', selectedId],
    queryFn: () => api.getScriptLibraryItem(selectedId!),
    enabled: !!selectedId,
  })

  const selectedItem = detailQuery.data?.item as ScriptLibraryItemDetail | undefined

  const versionsQuery = useQuery({
    queryKey: ['scriptLibrary', 'versions', selectedId],
    queryFn: () => api.listScriptLibraryVersions(selectedId!),
    enabled: !!selectedId,
  })

  const versions = versionsQuery.data?.items ?? []
  const draftCandidate = versions.find((v) => v.status === 'draft')

  const versionDetailQuery = useQuery({
    queryKey: ['scriptLibrary', 'version-detail', selectedVersionId],
    queryFn: () => api.getScriptLibraryVersion(selectedVersionId!),
    enabled: !!selectedVersionId,
  })

  const whereUsedQuery = useQuery({
    queryKey: ['scriptLibrary', 'where-used', selectedId],
    queryFn: () => api.whereUsedScriptLibraryItem(selectedId!),
    enabled: !!selectedId,
  })

  const cloneMutation = useMutation({
    mutationFn: async () => {
      if (!selectedItem) return null
      return api.cloneGlobalScriptLibraryItem(selectedItem.id, { new_name: cloneName || undefined, notes: cloneNotes || undefined })
    },
    onSuccess: async (resp) => {
      if (!resp) return
      await qc.invalidateQueries({ queryKey: ['scriptLibrary'] })
      setSelectedId(resp.item.id)
      cloneHandlers.close()
      setParams((prev) => {
        const next = new URLSearchParams(prev)
        next.set('scriptsScope', 'local')
        return next
      }, { replace: true })
    },
  })

  const startDraftMutation = useMutation({
    mutationFn: async () => {
      if (!selectedItem) throw new Error('No selected script')
      if (draftCandidate) return api.getScriptLibraryVersion(draftCandidate.id)
      return api.createScriptLibraryVersion(selectedItem.id, {
        content: selectedItem.body,
        message: 'Draft edit',
      })
    },
    onSuccess: (resp) => {
      setDraftVersion(resp.version)
      setDraftBody(resp.version.content)
      setDraftMessage(resp.version.message ?? '')
      draftHandlers.open()
      void qc.invalidateQueries({ queryKey: ['scriptLibrary', 'versions', selectedId] })
    },
  })

  const saveDraftMutation = useMutation({
    mutationFn: async () => {
      if (!selectedItem) throw new Error('No selected script')
      return api.createScriptLibraryVersion(selectedItem.id, { content: draftBody, message: draftMessage || undefined })
    },
    onSuccess: (resp) => {
      setDraftVersion(resp.version)
      showNotification({ title: 'Draft saved', message: 'Draft revision created', color: 'green' })
      void qc.invalidateQueries({ queryKey: ['scriptLibrary', 'versions', selectedId] })
    },
  })

  const publishMutation = useMutation({
    mutationFn: async () => {
      if (!draftVersion) throw new Error('No draft')
      return api.publishScriptLibraryVersion(draftVersion.id)
    },
    onSuccess: async () => {
      showNotification({ title: 'Published', message: 'Draft is now published and immutable', color: 'green' })
      draftHandlers.close()
      await qc.invalidateQueries({ queryKey: ['scriptLibrary'] })
    },
  })

  const rebaseMutation = useMutation({
    mutationFn: async () => {
      if (!selectedItem) throw new Error('No selected script')
      return api.rebaseScriptLibraryItem(selectedItem.id)
    },
    onSuccess: (resp) => {
      setDraftVersion(resp.version)
      setDraftBody(resp.version.content)
      setDraftMessage(resp.version.message ?? 'Rebased from upstream')
      draftHandlers.open()
      void qc.invalidateQueries({ queryKey: ['scriptLibrary', 'versions', selectedId] })
    },
  })

  const setLatestMutation = useMutation({
    mutationFn: async (versionId: string) => {
      if (!selectedItem) throw new Error('No selected script')
      return api.setScriptLibraryLatestVersion(selectedItem.id, versionId)
    },
    onSuccess: async () => {
      showNotification({ title: 'Rollback complete', message: 'Latest published version updated', color: 'green' })
      await qc.invalidateQueries({ queryKey: ['scriptLibrary'] })
      await qc.invalidateQueries({ queryKey: ['scriptLibrary', 'versions', selectedId] })
    },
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
          <ActionIcon
            variant="subtle"
            onClick={(e) => {
              e.stopPropagation()
              togglePinned(it.id)
            }}
            aria-label={isPinned ? 'Unpin script' : 'Pin script'}
          >
            {isPinned ? '★' : '☆'}
          </ActionIcon>
        </Table.Td>
        <Table.Td>
          <Text fw={600}>{it.name}</Text>
          <Group gap={6} mt={4}>
            {scopeBadge(it.scope)}
            {isCuratedScope(it.scope, it.support_tier) ? <Badge color="teal">Curated</Badge> : null}
            {it.deprecated ? <Badge color="red">Deprecated</Badge> : null}
            {!it.deprecated ? <Badge variant="light">{it.upstream_has_updates ? 'Updates available' : 'Up-to-date'}</Badge> : null}
          </Group>
        </Table.Td>
        <Table.Td w={140}><Badge variant="outline">{it.language}</Badge></Table.Td>
      </Table.Tr>
    )
  })


  if (listQuery.isError) {
    return (
      <QueryStateCard
        title="Unable to load scripts"
        message="We couldn't load scripts right now. Retry to try again."
        onRetry={() => listQuery.refetch()}
        technicalDetails={listQuery.error}
      />
    )
  }

  return (
    <Stack gap="md">
      <LibraryHeader
        title="Script Library"
        subtitle="Shared templates are read-only and may be Baseliner curated. Clone to tenant for customization, then publish immutable versions."
        actions={<Button leftSection={<IconPlus size={16} />} onClick={createHandlers.open}>New tenant script</Button>}
      />

      <Group>
        <SegmentedControl
          value={scopeFilter}
          onChange={(v) => {
            const next = new URLSearchParams(params)
            next.set('scriptsScope', v)
            setParams(next, { replace: true })
          }}
          data={[{ label: 'Tenant', value: 'local' }, { label: 'Shared', value: 'global' }, { label: 'All', value: 'all' }]}
        />
        <TextInput leftSection={<IconSearch size={16} />} placeholder="Search by name / tags / id" value={search} onChange={(e) => setSearch(e.currentTarget.value)} style={{ flex: 1 }} />
      </Group>
      <Group>
        <Checkbox label="Forked from shared" checked={forkedOnly} onChange={(e) => setForkedOnly(e.currentTarget.checked)} />
        <Checkbox label="Upstream updates available" checked={upstreamOnly} onChange={(e) => setUpstreamOnly(e.currentTarget.checked)} />
        <Checkbox label="Show deprecated" checked={showDeprecated} onChange={(e) => setShowDeprecated(e.currentTarget.checked)} />
      </Group>

      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
        <Card withBorder radius="md">
          <ScrollArea h={580}>
            <Table>
              <Table.Thead><Table.Tr><Table.Th></Table.Th><Table.Th>Name</Table.Th><Table.Th>Language</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>
                {listQuery.isLoading ? <Table.Tr><Table.Td colSpan={3}><Loader size="sm" /></Table.Td></Table.Tr> : rows.length ? rows : <Table.Tr><Table.Td colSpan={3}><Text c="dimmed" ta="center">No items match current filters.</Text></Table.Td></Table.Tr>}
              </Table.Tbody>
            </Table>
          </ScrollArea>
        </Card>

        <Card withBorder radius="md">
          {selectedItem ? (
            <Stack gap="sm">
              <LibraryDetailHeader
                title={selectedItem.name}
                subtitle={selectedItem.description ?? undefined}
                actions={
                  <Group gap={6}>
                    {selectedItem.scope === 'global' ? (
                      <Button leftSection={<IconGitBranch size={16} />} onClick={() => { setCloneName(`${selectedItem.name} (Tenant)`); cloneHandlers.open() }}>Clone to Tenant</Button>
                    ) : (
                      <>
                        <Tooltip label="Edit draft">
                          <ActionIcon onClick={() => startDraftMutation.mutate()} aria-label="Edit script draft">
                            <IconPencil size={16} />
                          </ActionIcon>
                        </Tooltip>
                        <Tooltip label="Versions">
                          <ActionIcon onClick={versionsHandlers.open} aria-label="Open script versions">
                            <IconStack2 size={16} />
                          </ActionIcon>
                        </Tooltip>
                        {selectedItem.upstream_has_updates ? (
                          <Tooltip label="Rebase from upstream">
                            <ActionIcon color="orange" onClick={() => rebaseMutation.mutate()} aria-label="Rebase script from upstream">
                              <IconArrowBackUp size={16} />
                            </ActionIcon>
                          </Tooltip>
                        ) : null}
                      </>
                    )}
                  </Group>
                }
              />

              <Group>
                <Badge color={selectedItem.deprecated ? 'red' : 'green'}>{selectedItem.deprecated ? 'Deprecated' : 'Active'}</Badge>
                {scopeBadge(selectedItem.scope)}
                {isCuratedScope(selectedItem.scope, selectedItem.support_tier) ? <Badge color="teal">Curated</Badge> : null}
                {selectedItem.upstream_has_updates ? <Badge color="orange">Updates available</Badge> : <Badge color="green">Up-to-date</Badge>}
              </Group>

              <Group gap="xs" c="dimmed">
                <Text size="xs">ID: {selectedItem.id}</Text>
                <ActionIcon variant="subtle" onClick={() => copyText('Script ID', selectedItem.id)} aria-label="Copy script ID">
                  <IconCopy size={14} />
                </ActionIcon>
                <Text size="xs">SHA: {selectedItem.sha256}</Text>
                <ActionIcon variant="subtle" onClick={() => copyText('SHA256', selectedItem.sha256)} aria-label="Copy script SHA256">
                  <IconCopy size={14} />
                </ActionIcon>
              </Group>

              <Stack gap={2}>
                <Text size="xs" fw={600} c="dimmed">Details</Text>
                <Text size="sm">Support tier: {selectedItem.support_tier}</Text>
                <Text size="sm">Language: {selectedItem.language || '—'}</Text>
                {selectedItem.origin_item_id ? (
                  <Text size="sm" c="dimmed">Forked from {selectedItem.origin_item_id} @ {selectedItem.origin_version_id ?? 'unknown'}</Text>
                ) : null}
              </Stack>

              <Text size="sm" fw={600}>Where used</Text>
              {whereUsedQuery.isLoading ? <Loader size="sm" /> : (
                (whereUsedQuery.data?.items ?? []).length ? (
                  <Table striped withTableBorder withColumnBorders>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Policy</Table.Th>
                        <Table.Th>Reference</Table.Th>
                        <Table.Th>Version</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {(whereUsedQuery.data?.items ?? []).map((ref, idx) => (
                        <Table.Tr key={`${ref.policy_id || 'policy'}-${ref.reference_type}-${idx}`}>
                          <Table.Td>
                            {ref.policy_id ? (
                              <Anchor size="sm" component={Link} to={`/policies/${ref.policy_id}`}>
                                {ref.policy_name}
                              </Anchor>
                            ) : (
                              <Text size="sm">{ref.policy_name}</Text>
                            )}
                          </Table.Td>
                          <Table.Td><Text size="sm">{ref.reference_type}</Text></Table.Td>
                          <Table.Td><Text size="sm">{ref.referenced_version_id || 'Latest'}</Text></Table.Td>
                        </Table.Tr>
                      ))}
                    </Table.Tbody>
                  </Table>
                ) : <Text size="sm" c="dimmed">No policies reference this script.</Text>
              )}

              <Text size="sm" fw={600}>Latest published content</Text>
              <CodeEditor value={selectedItem.body ?? ''} onChange={() => {}} readOnly minHeight={260} ariaLabel="Script body" language="powershell" />
            </Stack>
          ) : (
            <Text c="dimmed">Select a script to view details.</Text>
          )}
        </Card>
      </SimpleGrid>

      <ScriptLibraryEditorModal opened={createOpened} onClose={createHandlers.close} initialScope="local" onSaved={async () => { await qc.invalidateQueries({ queryKey: ['scriptLibrary'] }) }} />

      <Modal opened={cloneOpened} onClose={cloneHandlers.close} title="Clone Shared Script" centered>
        <Stack>
          <TextInput label="New tenant name" value={cloneName} onChange={(e) => setCloneName(e.currentTarget.value)} />
          <TextInput label="Notes" value={cloneNotes} onChange={(e) => setCloneNotes(e.currentTarget.value)} />
          <Group justify="flex-end">
            <Button variant="default" onClick={cloneHandlers.close}>Cancel</Button>
            <Button onClick={() => cloneMutation.mutate()} loading={cloneMutation.isPending}>Clone</Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={draftOpened} onClose={draftHandlers.close} title="Draft Editor" size="xl">
        <Stack>
          <Badge color="yellow">Draft: publishing creates immutable evidence version</Badge>
          <TextInput label="Draft message" value={draftMessage} onChange={(e) => setDraftMessage(e.currentTarget.value)} />
          <CodeEditor
            value={draftBody}
            onChange={setDraftBody}
            minHeight={320}
            ariaLabel="Draft body"
            language="powershell"
            showFullscreenToggle
            fullscreenTitle={`Draft editor${selectedItem?.name ? `: ${selectedItem.name}` : ''}`}
            onSaveShortcut={() => {
              if (!saveDraftMutation.isPending) saveDraftMutation.mutate()
            }}
          />
          {draftVersion ? <Text size="sm">Draft id: {draftVersion.id} · SHA: {draftVersion.content_sha256}</Text> : null}
          <Group justify="space-between">
            <Button variant="default" onClick={draftHandlers.close}>Close</Button>
            <Group>
              <Button variant="default" onClick={() => saveDraftMutation.mutate()} loading={saveDraftMutation.isPending}>Save draft revision</Button>
              <Button leftSection={<IconUpload size={16} />} onClick={() => publishMutation.mutate()} loading={publishMutation.isPending}>Publish</Button>
            </Group>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={versionsOpened} onClose={versionsHandlers.close} title="Script Versions" size="xl">
        <Stack>
          {versionsQuery.isLoading ? <Loader size="sm" /> : (
            <Table>
              <Table.Thead><Table.Tr><Table.Th>ID</Table.Th><Table.Th>Status</Table.Th><Table.Th>SHA</Table.Th><Table.Th>Actions</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>
                {versions.map((v) => (
                  <Table.Tr key={v.id}>
                    <Table.Td>{v.id}</Table.Td>
                    <Table.Td><Badge>{v.status}</Badge></Table.Td>
                    <Table.Td>{v.content_sha256}</Table.Td>
                    <Table.Td>
                      <Group gap={4}>
                        <Button size="xs" variant="subtle" onClick={() => setSelectedVersionId(v.id)}>View</Button>
                        <Button size="xs" variant="subtle" onClick={() => copyText('Version id', v.id)}>Copy id</Button>
                        <Button size="xs" variant="subtle" onClick={() => copyText('Version sha', v.content_sha256)}>Copy sha</Button>
                        {v.status === 'published' ? <Button size="xs" onClick={() => setLatestMutation.mutate(v.id)}>Set latest</Button> : null}
                      </Group>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          )}

          {versionDetailQuery.data?.version ? (
            <Stack>
              <Text size="sm" c="dimmed">Viewing version {versionDetailQuery.data.version.id}</Text>
              <CodeEditor value={versionDetailQuery.data.version.content} onChange={() => {}} readOnly minHeight={220} ariaLabel="Version content" language="powershell" />
            </Stack>
          ) : null}
        </Stack>
      </Modal>
    </Stack>
  )
}
