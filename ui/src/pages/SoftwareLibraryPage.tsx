import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Anchor,
  ActionIcon,
  Badge,
  Button,
  Card,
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
import { IconArrowBackUp, IconCopy, IconGitBranch, IconPencil, IconStack2 } from '@tabler/icons-react'
import { showNotification } from '@mantine/notifications'
import { Link, useSearchParams } from 'react-router-dom'
import { api, SoftwareLibraryListItem, SoftwareLibraryVersionSummary } from '../lib/api'
import SoftwareLibraryEditorModal from '../components/softwareLibrary/SoftwareLibraryEditorModal'
import { LibraryDetailHeader, LibraryHeader } from '../components/library'
import QueryStateCard from '../components/states/QueryStateCard'
import { isCuratedScope, scopeUiLabel } from '../lib/libraryScope'

type ScopeFilter = 'local' | 'global' | 'all'

export default function SoftwareLibraryPage() {
  const queryClient = useQueryClient()
  const [params, setParams] = useSearchParams()
  const scopeParam = (params.get('softwareScope') as ScopeFilter | null) ?? 'local'
  const scope: ScopeFilter = ['local', 'global', 'all'].includes(scopeParam) ? scopeParam : 'local'
  const [search, setSearch] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(params.get('softwareId'))
  const [editorOpen, setEditorOpen] = useState(false)
  const [editorItem, setEditorItem] = useState<SoftwareLibraryListItem | null>(null)
  const [versionsOpen, setVersionsOpen] = useState(false)
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null)
  const [cloneOpen, setCloneOpen] = useState(false)
  const [cloneName, setCloneName] = useState('')

  const listQuery = useQuery({
    queryKey: ['software-library-v2', scope, search],
    queryFn: () => api.listSoftwareLibraryV2({ scope, search, limit: 200, include_inactive: true }),
  })

  const items = useMemo(() => listQuery.data?.items ?? [], [listQuery.data])

  useEffect(() => {
    if (!selectedId && items[0]) setSelectedId(items[0].id)
    if (selectedId && !items.some((it) => it.id === selectedId) && items[0]) setSelectedId(items[0].id)
  }, [items, selectedId])

  useEffect(() => {
    const requestedId = (params.get('softwareId') || '').trim() || null
    if (requestedId && requestedId !== selectedId) {
      setSelectedId(requestedId)
    }
  }, [params, selectedId])

  useEffect(() => {
    const currentScope = (params.get('softwareScope') || '').trim() || null
    const currentId = (params.get('softwareId') || '').trim() || null
    if (currentScope === scope && currentId === selectedId) return
    const next = new URLSearchParams(params)
    next.set('softwareScope', scope)
    if (selectedId) next.set('softwareId', selectedId)
    else next.delete('softwareId')
    setParams(next, { replace: true })
  }, [params, scope, selectedId, setParams])

  const selectedItem = useMemo(() => items.find((i) => i.id === selectedId) ?? null, [items, selectedId])

  const detailQuery = useQuery({
    queryKey: ['software-library-detail-v2', selectedId],
    queryFn: () => api.getSoftwareLibraryItemV2(selectedId!),
    enabled: !!selectedId,
  })

  const versionsQuery = useQuery({
    queryKey: ['software-library-versions', selectedId],
    queryFn: () => api.listSoftwareLibraryVersions(selectedId!),
    enabled: !!selectedId,
  })

  const versionDetailQuery = useQuery({
    queryKey: ['software-library-version-detail', selectedVersionId],
    queryFn: () => api.getSoftwareLibraryVersion(selectedVersionId!),
    enabled: !!selectedVersionId,
  })

  const whereUsedQuery = useQuery({
    queryKey: ['software-library-where-used', selectedId],
    queryFn: () => api.whereUsedSoftwareLibraryItem(selectedId!),
    enabled: !!selectedId,
  })

  const cloneMutation = useMutation({
    mutationFn: async () => api.cloneGlobalSoftwareLibraryItem(selectedId!, { new_name: cloneName || undefined }),
    onSuccess: async (resp) => {
      await queryClient.invalidateQueries({ queryKey: ['software-library-v2'] })
      setSelectedId(resp.item.id)
      setParams((prev) => {
        const next = new URLSearchParams(prev)
        next.set('softwareScope', 'local')
        next.set('softwareId', resp.item.id)
        return next
      }, { replace: true })
      setCloneOpen(false)
    },
  })

  const rebaseMutation = useMutation({
    mutationFn: async () => api.rebaseSoftwareLibraryItem(selectedId!),
    onSuccess: async () => {
      showNotification({ title: 'Rebased', message: 'Created draft from upstream', color: 'green' })
      await queryClient.invalidateQueries({ queryKey: ['software-library-versions', selectedId] })
      setVersionsOpen(true)
    },
  })

  const publishMutation = useMutation({
    mutationFn: async (versionId: string) => api.publishSoftwareLibraryVersion(versionId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['software-library-v2'] })
      await queryClient.invalidateQueries({ queryKey: ['software-library-detail-v2', selectedId] })
      await queryClient.invalidateQueries({ queryKey: ['software-library-versions', selectedId] })
    },
  })

  const setLatestMutation = useMutation({
    mutationFn: async (versionId: string) => api.setSoftwareLibraryLatestVersion(selectedId!, versionId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['software-library-v2'] })
      await queryClient.invalidateQueries({ queryKey: ['software-library-detail-v2', selectedId] })
    },
  })

  const rows = items.map((it) => (
    <Table.Tr key={it.id} onClick={() => setSelectedId(it.id)} style={{ cursor: 'pointer', background: selectedId === it.id ? 'var(--mantine-color-gray-1)' : undefined }}>
      <Table.Td>
        <Text fw={600}>{it.name}</Text>
        <Group gap={6} mt={4}>
          <Badge color={it.scope === 'global' ? 'violet' : 'blue'}>{scopeUiLabel(it.scope)}</Badge>
          {isCuratedScope(it.scope, it.support_tier) ? <Badge color="teal">Curated</Badge> : null}
          {it.deprecated ? <Badge color="red">Deprecated</Badge> : null}
          {!it.deprecated ? <Badge variant="light">{it.upstream_has_updates ? 'Updates available' : 'Up-to-date'}</Badge> : null}
        </Group>
      </Table.Td>
      <Table.Td>{it.source_type}</Table.Td>
      <Table.Td>{it.winget_id || '—'}</Table.Td>
    </Table.Tr>
  ))

  const versions = versionsQuery.data?.items ?? []

  return (
    <Stack gap="md">
      <LibraryHeader
        title="Software Library"
        subtitle="Shared items are read-only and may be Baseliner curated. Clone to tenant before editing, then publish immutable versions."
        actions={<Button onClick={() => { setEditorItem(null); setEditorOpen(true) }}>Add item</Button>}
      />

      <Group>
        <SegmentedControl
          value={scope}
          onChange={(v) =>
            setParams((prev) => {
              const next = new URLSearchParams(prev)
              next.set('softwareScope', v)
              return next
            }, { replace: true })
          }
          data={[{ label: 'Tenant', value: 'local' }, { label: 'Shared', value: 'global' }, { label: 'All', value: 'all' }]}
        />
        <TextInput placeholder="Search by name/id/package" value={search} onChange={(e) => setSearch(e.currentTarget.value)} style={{ flex: 1 }} />
      </Group>

      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
        <Card withBorder radius="md">
          {listQuery.isLoading ? <Loader size="sm" /> : (
            <ScrollArea h={520}>
              <Table highlightOnHover>
                <Table.Thead><Table.Tr><Table.Th>Name</Table.Th><Table.Th>Type</Table.Th><Table.Th>Package</Table.Th></Table.Tr></Table.Thead>
                <Table.Tbody>{rows.length ? rows : <Table.Tr><Table.Td colSpan={3}><Text c="dimmed" ta="center">No items match current filters.</Text></Table.Td></Table.Tr>}</Table.Tbody>
              </Table>
            </ScrollArea>
          )}
        </Card>

        <Card withBorder radius="md">
          <Stack gap="sm">
            <LibraryDetailHeader
              title={selectedItem?.name ?? 'Select an item'}
              subtitle={selectedItem?.description ?? undefined}
              actions={
                selectedItem ? (
                  <Group gap="xs">
                    {selectedItem.scope === 'global' ? (
                      <Button leftSection={<IconGitBranch size={16} />} onClick={() => { setCloneName(`${selectedItem.name} (Tenant)`); setCloneOpen(true) }}>Clone to Tenant</Button>
                    ) : (
                      <>
                        <Tooltip label="Edit draft">
                          <ActionIcon aria-label="Edit draft" onClick={() => { setEditorItem(selectedItem); setEditorOpen(true) }}>
                            <IconPencil size={16} />
                          </ActionIcon>
                        </Tooltip>
                        <Tooltip label="Versions">
                          <ActionIcon aria-label="Versions" onClick={() => setVersionsOpen(true)}>
                            <IconStack2 size={16} />
                          </ActionIcon>
                        </Tooltip>
                        {selectedItem.upstream_has_updates ? (
                          <Tooltip label="Rebase from upstream">
                            <ActionIcon aria-label="Rebase from upstream" color="orange" onClick={() => rebaseMutation.mutate()}>
                              <IconArrowBackUp size={16} />
                            </ActionIcon>
                          </Tooltip>
                        ) : null}
                      </>
                    )}
                  </Group>
                ) : null
              }
            />

            {detailQuery.isLoading ? <Loader size="sm" /> : detailQuery.data?.item ? (
              <Stack gap="xs">
                <Group gap={6}>
                  <Badge color={detailQuery.data.item.deprecated ? 'red' : 'green'}>{detailQuery.data.item.deprecated ? 'Deprecated' : 'Active'}</Badge>
                  <Badge color={detailQuery.data.item.scope === 'global' ? 'violet' : 'blue'}>{scopeUiLabel(detailQuery.data.item.scope)}</Badge>
                  {isCuratedScope(detailQuery.data.item.scope, detailQuery.data.item.support_tier) ? <Badge color="teal">Curated</Badge> : null}
                  {detailQuery.data.item.upstream_has_updates ? <Badge color="orange">Updates available</Badge> : <Badge color="green">Up-to-date</Badge>}
                </Group>

                <Group gap={4} c="dimmed" align="center">
                  <Text size="xs">ID: {detailQuery.data.item.id}</Text>
                  <Tooltip label="Copy software ID">
                    <ActionIcon aria-label="Copy software ID" variant="subtle" size="xs" onClick={() => navigator.clipboard?.writeText(detailQuery.data!.item.id)}>
                      <IconCopy size={12} />
                    </ActionIcon>
                  </Tooltip>
                  <Text size="xs">SHA: {detailQuery.data.item.definition_sha256 || detailQuery.data.item.latest_published_version?.definition_sha256 || '—'}</Text>
                  <Tooltip label="Copy definition SHA">
                    <ActionIcon
                      aria-label="Copy definition SHA"
                      variant="subtle"
                      size="xs"
                      onClick={() => navigator.clipboard?.writeText(detailQuery.data!.item.definition_sha256 || detailQuery.data!.item.latest_published_version?.definition_sha256 || '')}
                    >
                      <IconCopy size={12} />
                    </ActionIcon>
                  </Tooltip>
                </Group>

                <Stack gap={2}>
                  <Text size="xs" fw={600} c="dimmed">Details</Text>
                  <Text size="sm">Support tier: {detailQuery.data.item.support_tier || 'local'}</Text>
                  <Text size="sm">Visibility: {scopeUiLabel(detailQuery.data.item.scope)}</Text>
                  <Text size="sm">Source type: {detailQuery.data.item.source_type || '—'}</Text>
                  <Text size="sm">Winget package: {detailQuery.data.item.winget_id || '—'} · version: {detailQuery.data.item.winget_version || 'latest'}</Text>
                </Stack>

                <Text size="sm" fw={600}>Where used</Text>
                {whereUsedQuery.isLoading ? <Loader size="sm" /> : (whereUsedQuery.data?.items ?? []).length ? (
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
                ) : <Text size="sm" c="dimmed">No policy references.</Text>}
              </Stack>
            ) : <Text c="dimmed">Select an item to view details.</Text>}
          </Stack>
        </Card>
      </SimpleGrid>

      <SoftwareLibraryEditorModal
        opened={editorOpen}
        scope={(selectedItem?.scope as any) || 'local'}
        tenantId={undefined}
        initialItem={editorItem}
        onClose={() => setEditorOpen(false)}
        onSaved={async () => {
          await queryClient.invalidateQueries({ queryKey: ['software-library-v2'] })
        }}
      />

      <Modal opened={cloneOpen} onClose={() => setCloneOpen(false)} title="Clone to Tenant" centered>
        <Stack>
          <TextInput label="New tenant name" value={cloneName} onChange={(e) => setCloneName(e.currentTarget.value)} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setCloneOpen(false)}>Cancel</Button>
            <Button onClick={() => cloneMutation.mutate()} loading={cloneMutation.isPending}>Clone</Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={versionsOpen} onClose={() => setVersionsOpen(false)} title="Software versions" size="xl">
        <Stack>
          <Table>
            <Table.Thead><Table.Tr><Table.Th>ID</Table.Th><Table.Th>Status</Table.Th><Table.Th>SHA</Table.Th><Table.Th>Actions</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {versions.map((v: SoftwareLibraryVersionSummary) => (
                <Table.Tr key={v.id}>
                  <Table.Td>{v.id}</Table.Td>
                  <Table.Td><Badge>{v.status}</Badge></Table.Td>
                  <Table.Td>{v.definition_sha256}</Table.Td>
                  <Table.Td>
                    <Group gap={4}>
                      <Button size="xs" variant="subtle" onClick={() => setSelectedVersionId(v.id)}>View</Button>
                      {v.status === 'draft' ? <Button size="xs" onClick={() => publishMutation.mutate(v.id)}>Publish</Button> : null}
                      {v.status === 'published' ? <Button size="xs" variant="default" onClick={() => setLatestMutation.mutate(v.id)}>Set latest</Button> : null}
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
          {versionDetailQuery.isError ? (
            <QueryStateCard
              title="Unable to load version details"
              message="We couldn't load that version's details. Retry to try again."
              onRetry={() => versionDetailQuery.refetch()}
              technicalDetails={versionDetailQuery.error}
            />
          ) : versionDetailQuery.data?.version ? (
            <QueryStateCard
              title="Technical definition details"
              message="Expand technical details to inspect the raw version definition JSON."
              technicalDetails={versionDetailQuery.data.version.definition_json}
            />
          ) : null}
        </Stack>
      </Modal>
    </Stack>
  )
}
