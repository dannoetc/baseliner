import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  Grid,
  Group,
  Modal,
  ScrollArea,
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
import { IconPlus, IconTrash } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { SupportTierBadge } from '../components/Badges'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import {
  controlApi,
  type LibraryItem,
  type ScriptValidationResult,
  type SupportTier,
} from '../lib/api'
import { useRevisionDraft } from '../lib/draft'

type LibraryTab = 'software' | 'scripts'

function normalizeTab(raw: string | null): LibraryTab {
  return raw === 'scripts' ? 'scripts' : 'software'
}

export default function LibraryPage() {
  const queryClient = useQueryClient()
  const { addItem } = useRevisionDraft()
  const [searchParams, setSearchParams] = useSearchParams()
  const tab = normalizeTab(searchParams.get('tab'))
  const itemType = tab === 'software' ? 'software' : 'script'

  const [search, setSearch] = useState('')
  const [showDeprecated, setShowDeprecated] = useState(true)
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null)

  const [createOpen, createModal] = useDisclosure(false)
  const [versionOpen, versionModal] = useDisclosure(false)
  const [deleteOpen, deleteModal] = useDisclosure(false)

  const [formName, setFormName] = useState('')
  const [formSupportTier, setFormSupportTier] = useState<SupportTier>('supported')
  const [formDescription, setFormDescription] = useState('')
  const [formTags, setFormTags] = useState('')
  const [formDeprecated, setFormDeprecated] = useState(false)

  const [createName, setCreateName] = useState('')
  const [createSupportTier, setCreateSupportTier] = useState<SupportTier>('supported')
  const [createDescription, setCreateDescription] = useState('')
  const [createTags, setCreateTags] = useState('')
  const [createVersion, setCreateVersion] = useState('1.0.0')
  const [createStatus, setCreateStatus] = useState<'published' | 'draft' | 'deprecated'>('draft')
  const [createNotes, setCreateNotes] = useState('')
  const [createContent, setCreateContent] = useState('')

  const [versionValue, setVersionValue] = useState('')
  const [versionStatus, setVersionStatus] = useState<'published' | 'draft' | 'deprecated'>('draft')
  const [versionNotes, setVersionNotes] = useState('')
  const [versionContent, setVersionContent] = useState('')
  const [setLatestValue, setSetLatestValue] = useState('')
  const [deleteImpactAck, setDeleteImpactAck] = useState(false)
  const [createScriptValidation, setCreateScriptValidation] = useState<ScriptValidationResult | null>(
    null
  )
  const [versionScriptValidation, setVersionScriptValidation] = useState<ScriptValidationResult | null>(
    null
  )

  const listQuery = useQuery({
    queryKey: ['control', 'library', itemType],
    queryFn: () => controlApi.getLibraryItems(itemType),
  })

  const items = listQuery.data ?? []
  const filteredItems = useMemo(() => {
    return items
      .filter((item) => item.type === itemType)
      .filter((item) => (showDeprecated ? true : !item.deprecated))
      .filter((item) => {
        if (!search.trim()) return true
        const q = search.trim().toLowerCase()
        return (
          item.name.toLowerCase().includes(q) ||
          item.id.toLowerCase().includes(q) ||
          item.tags.some((tag) => tag.toLowerCase().includes(q))
        )
      })
  }, [items, itemType, showDeprecated, search])

  useEffect(() => {
    if (!filteredItems.length) {
      setSelectedItemId(null)
      return
    }
    if (!selectedItemId || !filteredItems.some((item) => item.id === selectedItemId)) {
      setSelectedItemId(filteredItems[0].id)
    }
  }, [filteredItems, selectedItemId])

  const selectedItem: LibraryItem | null = useMemo(
    () => filteredItems.find((item) => item.id === selectedItemId) ?? null,
    [filteredItems, selectedItemId]
  )

  const impactQuery = useQuery({
    queryKey: ['control', 'library', 'impact', itemType, selectedItem?.id],
    queryFn: () => controlApi.getLibraryImpact(itemType, selectedItem?.id ?? ''),
    enabled: Boolean(selectedItem?.id),
  })

  useEffect(() => {
    if (!selectedItem) return
    setFormName(selectedItem.name)
    setFormSupportTier(selectedItem.supportTier)
    setFormDescription(selectedItem.description ?? '')
    setFormTags(selectedItem.tags.join(', '))
    setFormDeprecated(selectedItem.deprecated)
    setSetLatestValue(selectedItem.latestVersion)
    setDeleteImpactAck(false)
  }, [selectedItem?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const parsedFormTags = useMemo(
    () =>
      formTags
        .split(',')
        .map((entry) => entry.trim())
        .filter(Boolean),
    [formTags]
  )

  const parsedCreateTags = useMemo(
    () =>
      createTags
        .split(',')
        .map((entry) => entry.trim())
        .filter(Boolean),
    [createTags]
  )

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ['control', 'library', itemType] })
    if (selectedItem?.id) {
      await queryClient.invalidateQueries({
        queryKey: ['control', 'library', 'impact', itemType, selectedItem.id],
      })
    }
  }

  const handleSaveMetadata = async () => {
    if (!selectedItem) return
    try {
      await controlApi.updateLibraryItem(itemType, selectedItem.id, {
        name: formName.trim(),
        supportTier: formSupportTier,
        description: formDescription.trim() || undefined,
        deprecated: formDeprecated,
        tags: parsedFormTags,
      })
      notifications.show({ title: 'Library item saved', message: selectedItem.id })
      await refresh()
    } catch (error) {
      notifications.show({
        color: 'red',
        title: 'Save failed',
        message: error instanceof Error ? error.message : 'Unable to save metadata.',
      })
    }
  }

  const handleCreateItem = async () => {
    try {
      if (itemType === 'script') {
        const validation = await controlApi.validateScript(createContent)
        setCreateScriptValidation(validation)
        if (validation.errors.length > 0) {
          notifications.show({
            color: 'red',
            title: 'Script validation failed',
            message: validation.errors.join(' '),
          })
          return
        }
      }
      const created = await controlApi.createLibraryItem(itemType, {
        name: createName.trim(),
        supportTier: createSupportTier,
        description: createDescription.trim() || undefined,
        tags: parsedCreateTags,
        version: createVersion.trim(),
        status: createStatus,
        notes: createNotes.trim() || undefined,
        content: itemType === 'script' ? createContent : undefined,
        language: itemType === 'script' ? 'powershell' : 'generic',
      })
      setSelectedItemId(created.id)
      createModal.close()
      setCreateName('')
      setCreateDescription('')
      setCreateTags('')
      setCreateVersion('1.0.0')
      setCreateStatus('draft')
      setCreateNotes('')
      setCreateContent('')
      setCreateScriptValidation(null)
      notifications.show({ title: 'Library item created', message: created.id })
      await refresh()
    } catch (error) {
      notifications.show({
        color: 'red',
        title: 'Create failed',
        message: error instanceof Error ? error.message : 'Unable to create item.',
      })
    }
  }

  const handleCreateVersion = async () => {
    if (!selectedItem) return
    try {
      if (itemType === 'script') {
        const validation = await controlApi.validateScript(versionContent)
        setVersionScriptValidation(validation)
        if (validation.errors.length > 0) {
          notifications.show({
            color: 'red',
            title: 'Script validation failed',
            message: validation.errors.join(' '),
          })
          return
        }
      }
      await controlApi.createLibraryVersion(itemType, selectedItem.id, {
        version: versionValue.trim(),
        status: versionStatus,
        notes: versionNotes.trim() || undefined,
        content: itemType === 'script' ? versionContent : undefined,
        language: itemType === 'script' ? 'powershell' : 'generic',
      })
      versionModal.close()
      setVersionValue('')
      setVersionStatus('draft')
      setVersionNotes('')
      setVersionContent('')
      setVersionScriptValidation(null)
      notifications.show({ title: 'Version created', message: `${selectedItem.id}@${versionValue}` })
      await refresh()
    } catch (error) {
      notifications.show({
        color: 'red',
        title: 'Version create failed',
        message: error instanceof Error ? error.message : 'Unable to create version.',
      })
    }
  }

  const handleSetLatest = async () => {
    if (!selectedItem || !setLatestValue.trim()) return
    try {
      await controlApi.setLibraryLatest(itemType, selectedItem.id, setLatestValue.trim())
      notifications.show({ title: 'Latest version updated', message: `${selectedItem.id} -> ${setLatestValue}` })
      await refresh()
    } catch (error) {
      notifications.show({
        color: 'red',
        title: 'Set latest failed',
        message: error instanceof Error ? error.message : 'Unable to set latest.',
      })
    }
  }

  const handleDelete = async () => {
    if (!selectedItem) return
    if ((impactQuery.data?.referenceCount ?? 0) > 0 && !deleteImpactAck) {
      notifications.show({
        color: 'red',
        title: 'Delete blocked',
        message: 'This item is still referenced by feed revisions. Confirm override first.',
      })
      return
    }
    try {
      await controlApi.deleteLibraryItem(itemType, selectedItem.id)
      deleteModal.close()
      notifications.show({ title: 'Library item deleted', message: selectedItem.id })
      await refresh()
    } catch (error) {
      notifications.show({
        color: 'red',
        title: 'Delete failed',
        message: error instanceof Error ? error.message : 'Unable to delete item.',
      })
    }
  }

  if (listQuery.isLoading) return <LoadingState message="Loading global library..." />
  if (listQuery.isError) return <ErrorState message="Unable to load global library." />

  return (
    <Stack gap="md">
      <PageHeader
        title="Global library"
        description="Manage global software and scripts used by feed revisions."
        rightSection={
          <Group>
            <Button variant="light" onClick={() => void refresh()}>
              Refresh
            </Button>
            <Button leftSection={<IconPlus size={15} />} onClick={createModal.open}>
              New {itemType}
            </Button>
          </Group>
        }
      />

      <SummaryChips
        items={[
          { label: 'Total', value: filteredItems.length },
          { label: 'Active', value: filteredItems.filter((item) => !item.deprecated).length },
          { label: 'Deprecated', value: filteredItems.filter((item) => item.deprecated).length },
          { label: 'Draft latest', value: filteredItems.filter((item) => item.latestStatus === 'draft').length },
          {
            label: 'Published latest',
            value: filteredItems.filter((item) => item.latestStatus === 'published').length,
          },
          { label: 'Scripts', value: items.filter((item) => item.type === 'script').length },
        ]}
      />

      <Card padding="md">
        <Group justify="space-between" wrap="wrap">
          <SegmentedControl
            value={tab}
            onChange={(value) => setSearchParams({ tab: value })}
            data={[
              { value: 'software', label: 'Software' },
              { value: 'scripts', label: 'Scripts' },
            ]}
          />
          <Group>
            <TextInput
              placeholder="Search name/id/tag"
              value={search}
              onChange={(event) => setSearch(event.currentTarget.value)}
            />
            <Checkbox
              label="Show deprecated"
              checked={showDeprecated}
              onChange={(event) => setShowDeprecated(event.currentTarget.checked)}
            />
          </Group>
        </Group>
      </Card>

      <Grid gutter="md">
        <Grid.Col span={{ base: 12, lg: 6 }}>
          <Card withBorder padding="sm" style={{ minHeight: 680 }}>
            {filteredItems.length === 0 ? (
              <EmptyState message="No library items matched your filters." />
            ) : (
              <ScrollArea h={650}>
                <CompactTable>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Name</Table.Th>
                      <Table.Th>Tier</Table.Th>
                      <Table.Th>Latest</Table.Th>
                      <Table.Th>Status</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {filteredItems.map((item) => (
                      <Table.Tr
                        key={item.id}
                        onClick={() => setSelectedItemId(item.id)}
                        style={{
                          cursor: 'pointer',
                          background:
                            selectedItemId === item.id ? 'var(--mantine-color-olive-0)' : undefined,
                        }}
                      >
                        <Table.Td>
                          <Text fw={700}>{item.name}</Text>
                          <Text size="xs" c="dimmed">
                            {item.id}
                          </Text>
                        </Table.Td>
                        <Table.Td>
                          <SupportTierBadge tier={item.supportTier} />
                        </Table.Td>
                        <Table.Td>{item.latestVersion}</Table.Td>
                        <Table.Td>
                          <Group gap={6}>
                            <Badge size="xs">{item.latestStatus ?? 'unknown'}</Badge>
                            {item.deprecated ? <Badge size="xs" color="red">deprecated</Badge> : null}
                          </Group>
                        </Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </CompactTable>
              </ScrollArea>
            )}
          </Card>
        </Grid.Col>

        <Grid.Col span={{ base: 12, lg: 6 }}>
          <Card withBorder padding="md" style={{ minHeight: 680 }}>
            {!selectedItem ? (
              <EmptyState message="Select an item to manage metadata, versions, and draft inclusion." />
            ) : (
              <Stack gap="sm">
                <Group justify="space-between">
                  <Text fw={700}>{selectedItem.name}</Text>
                  <Group>
                    <Button
                      size="xs"
                      variant="light"
                      onClick={() =>
                        addItem(tab === 'software' ? 'software' : 'scripts', {
                          id: selectedItem.id,
                          name: selectedItem.name,
                          version: selectedItem.latestVersion,
                        })
                      }
                    >
                      Add to revision draft
                    </Button>
                    <Button size="xs" variant="light" onClick={versionModal.open}>
                      New version
                    </Button>
                    <Button
                      size="xs"
                      color="red"
                      variant="light"
                      leftSection={<IconTrash size={14} />}
                      onClick={deleteModal.open}
                    >
                      Delete
                    </Button>
                  </Group>
                </Group>

                {impactQuery.isLoading ? (
                  <Text size="sm" c="dimmed">
                    Checking revision impact...
                  </Text>
                ) : impactQuery.isError ? (
                  <Alert color="red" variant="light">
                    Unable to load revision impact.
                  </Alert>
                ) : (
                  <Alert color={impactQuery.data && impactQuery.data.referenceCount > 0 ? 'orange' : 'green'} variant="light">
                    Referenced by {impactQuery.data?.referenceCount ?? 0} feed revision
                    {(impactQuery.data?.referenceCount ?? 0) === 1 ? '' : 's'}.
                  </Alert>
                )}

                {(impactQuery.data?.revisions ?? []).length > 0 ? (
                  <ScrollArea h={110}>
                    <CompactTable>
                      <Table.Thead>
                        <Table.Tr>
                          <Table.Th>Revision</Table.Th>
                          <Table.Th>Channel</Table.Th>
                          <Table.Th>Status</Table.Th>
                        </Table.Tr>
                      </Table.Thead>
                      <Table.Tbody>
                        {(impactQuery.data?.revisions ?? []).map((entry) => (
                          <Table.Tr key={`${entry.channel}:${entry.revision}`}>
                            <Table.Td>{entry.revision}</Table.Td>
                            <Table.Td>{entry.channel}</Table.Td>
                            <Table.Td>{entry.status}</Table.Td>
                          </Table.Tr>
                        ))}
                      </Table.Tbody>
                    </CompactTable>
                  </ScrollArea>
                ) : null}

                <TextInput label="Name" value={formName} onChange={(event) => setFormName(event.currentTarget.value)} />
                <Select
                  label="Support tier"
                  data={['supported', 'community', 'local']}
                  value={formSupportTier}
                  onChange={(value) => setFormSupportTier((value as SupportTier | null) ?? 'supported')}
                />
                <Textarea
                  label="Description"
                  minRows={2}
                  value={formDescription}
                  onChange={(event) => setFormDescription(event.currentTarget.value)}
                />
                <TextInput
                  label="Tags (comma-separated)"
                  value={formTags}
                  onChange={(event) => setFormTags(event.currentTarget.value)}
                />
                <Checkbox
                  label="Deprecated"
                  checked={formDeprecated}
                  onChange={(event) => setFormDeprecated(event.currentTarget.checked)}
                />
                <Group justify="flex-end">
                  <Button size="xs" onClick={handleSaveMetadata}>
                    Save metadata
                  </Button>
                </Group>

                <Group align="flex-end">
                  <Select
                    label="Set latest to version"
                    value={setLatestValue}
                    data={selectedItem.versions.map((entry) => entry.version)}
                    onChange={(value) => setSetLatestValue(value ?? selectedItem.latestVersion)}
                    style={{ flex: 1 }}
                  />
                  <Button size="xs" variant="light" onClick={handleSetLatest}>
                    Set latest
                  </Button>
                </Group>

                <Text fw={600} mt="sm">
                  Versions
                </Text>
                <ScrollArea h={260}>
                  <CompactTable>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Version</Table.Th>
                        <Table.Th>Status</Table.Th>
                        <Table.Th>Created</Table.Th>
                        <Table.Th>SHA</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {selectedItem.versions.map((entry) => (
                        <Table.Tr key={entry.id}>
                          <Table.Td>{entry.version}</Table.Td>
                          <Table.Td>{entry.status}</Table.Td>
                          <Table.Td>{new Date(entry.createdAt).toLocaleString()}</Table.Td>
                          <Table.Td>
                            <Text size="xs" c="dimmed">
                              {entry.sha256}
                            </Text>
                          </Table.Td>
                        </Table.Tr>
                      ))}
                    </Table.Tbody>
                  </CompactTable>
                </ScrollArea>
              </Stack>
            )}
          </Card>
        </Grid.Col>
      </Grid>

      <Modal opened={createOpen} onClose={createModal.close} title={`Create ${itemType}`} size="lg">
        <Stack>
          <TextInput label="Name" value={createName} onChange={(event) => setCreateName(event.currentTarget.value)} />
          <Select
            label="Support tier"
            data={['supported', 'community', 'local']}
            value={createSupportTier}
            onChange={(value) => setCreateSupportTier((value as SupportTier | null) ?? 'supported')}
          />
          <TextInput
            label="Initial version"
            value={createVersion}
            onChange={(event) => setCreateVersion(event.currentTarget.value)}
          />
          <Select
            label="Initial status"
            data={['draft', 'published', 'deprecated']}
            value={createStatus}
            onChange={(value) =>
              setCreateStatus((value as 'published' | 'draft' | 'deprecated' | null) ?? 'draft')
            }
          />
          <Textarea
            label="Description"
            minRows={2}
            value={createDescription}
            onChange={(event) => setCreateDescription(event.currentTarget.value)}
          />
          <TextInput
            label="Tags (comma-separated)"
            value={createTags}
            onChange={(event) => setCreateTags(event.currentTarget.value)}
          />
          <Textarea
            label="Version notes"
            minRows={2}
            value={createNotes}
            onChange={(event) => setCreateNotes(event.currentTarget.value)}
          />
          {itemType === 'script' ? (
            <>
              <Textarea
                label="Script content"
                minRows={10}
                value={createContent}
                onChange={(event) => setCreateContent(event.currentTarget.value)}
              />
              {createScriptValidation ? (
                <Alert
                  color={createScriptValidation.errors.length > 0 ? 'red' : createScriptValidation.warnings.length > 0 ? 'orange' : 'green'}
                  variant="light"
                >
                  {createScriptValidation.errors.length > 0
                    ? createScriptValidation.errors.join(' ')
                    : createScriptValidation.warnings.length > 0
                      ? createScriptValidation.warnings.join(' ')
                      : 'Server validation passed.'}
                </Alert>
              ) : null}
            </>
          ) : null}
          <Group justify="flex-end">
            <Button variant="light" onClick={createModal.close}>
              Cancel
            </Button>
            <Button onClick={handleCreateItem} disabled={!createName.trim() || !createVersion.trim()}>
              Create
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={versionOpen} onClose={versionModal.close} title="Create version" size="lg">
        <Stack>
          <TextInput
            label="Version"
            placeholder="1.2.0"
            value={versionValue}
            onChange={(event) => setVersionValue(event.currentTarget.value)}
          />
          <Select
            label="Status"
            data={['draft', 'published', 'deprecated']}
            value={versionStatus}
            onChange={(value) =>
              setVersionStatus((value as 'published' | 'draft' | 'deprecated' | null) ?? 'draft')
            }
          />
          <Textarea
            label="Notes"
            minRows={2}
            value={versionNotes}
            onChange={(event) => setVersionNotes(event.currentTarget.value)}
          />
          {itemType === 'script' ? (
            <>
              <Textarea
                label="Script content"
                minRows={12}
                value={versionContent}
                onChange={(event) => setVersionContent(event.currentTarget.value)}
              />
              {versionScriptValidation ? (
                <Alert
                  color={versionScriptValidation.errors.length > 0 ? 'red' : versionScriptValidation.warnings.length > 0 ? 'orange' : 'green'}
                  variant="light"
                >
                  {versionScriptValidation.errors.length > 0
                    ? versionScriptValidation.errors.join(' ')
                    : versionScriptValidation.warnings.length > 0
                      ? versionScriptValidation.warnings.join(' ')
                      : 'Server validation passed.'}
                </Alert>
              ) : null}
            </>
          ) : null}
          <Group justify="flex-end">
            <Button variant="light" onClick={versionModal.close}>
              Cancel
            </Button>
            <Button onClick={handleCreateVersion} disabled={!versionValue.trim()}>
              Create version
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={deleteOpen} onClose={deleteModal.close} title="Delete library item">
        <Stack>
          <Text size="sm" c="dimmed">
            Delete <strong>{selectedItem?.name}</strong>? This removes all versions from the global library.
          </Text>
          {(impactQuery.data?.referenceCount ?? 0) > 0 ? (
            <>
              <Alert color="orange" variant="light">
                This item is referenced by {impactQuery.data?.referenceCount} feed revision(s). Deleting it may
                break existing revision history.
              </Alert>
              <Checkbox
                label="I understand and want to force delete this referenced item."
                checked={deleteImpactAck}
                onChange={(event) => setDeleteImpactAck(event.currentTarget.checked)}
              />
            </>
          ) : null}
          <Group justify="flex-end">
            <Button variant="light" onClick={deleteModal.close}>
              Cancel
            </Button>
            <Button
              color="red"
              onClick={handleDelete}
              disabled={(impactQuery.data?.referenceCount ?? 0) > 0 && !deleteImpactAck}
            >
              Delete
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
