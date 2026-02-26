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
import { Link, useSearchParams } from 'react-router-dom'
import { SupportTierBadge } from '../components/Badges'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import {
  controlApi,
  type LibraryItem,
  type LibraryVersion,
  type ScriptValidationResult,
  type SoftwareValidationQueueItem,
  type SoftwareValidationStatus,
  type SupportTier,
} from '../lib/api'
import { useRevisionDraft } from '../lib/draft'

type LibraryTab = 'software' | 'scripts'
type WorkspaceTab = 'catalog' | 'validation' | 'release'

function normalizeTab(raw: string | null): LibraryTab {
  return raw === 'scripts' ? 'scripts' : 'software'
}

function normalizeWorkspace(raw: string | null): WorkspaceTab {
  if (raw === 'validation') return 'validation'
  if (raw === 'release') return 'release'
  return 'catalog'
}

function validationColor(status: SoftwareValidationStatus): string {
  if (status === 'validated') return 'green'
  if (status === 'in_testing') return 'blue'
  if (status === 'pending') return 'yellow'
  if (status === 'revoked') return 'orange'
  return 'red'
}

export default function LibraryPage() {
  const queryClient = useQueryClient()
  const { addItem } = useRevisionDraft()
  const [searchParams, setSearchParams] = useSearchParams()
  const tab = normalizeTab(searchParams.get('tab'))
  const workspace = normalizeWorkspace(searchParams.get('workspace'))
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
  const [createWingetId, setCreateWingetId] = useState('')
  const [createEnsure, setCreateEnsure] = useState<'present' | 'absent'>('present')
  const [createPinnedVersion, setCreatePinnedVersion] = useState('')

  const [versionValue, setVersionValue] = useState('')
  const [versionStatus, setVersionStatus] = useState<'published' | 'draft' | 'deprecated'>('draft')
  const [versionNotes, setVersionNotes] = useState('')
  const [versionContent, setVersionContent] = useState('')
  const [versionWingetId, setVersionWingetId] = useState('')
  const [versionEnsure, setVersionEnsure] = useState<'present' | 'absent'>('present')
  const [versionPinnedVersion, setVersionPinnedVersion] = useState('')
  const [setLatestValue, setSetLatestValue] = useState('')
  const [deleteImpactAck, setDeleteImpactAck] = useState(false)
  const [createScriptValidation, setCreateScriptValidation] = useState<ScriptValidationResult | null>(null)
  const [versionScriptValidation, setVersionScriptValidation] = useState<ScriptValidationResult | null>(null)

  const [queueStatus, setQueueStatus] = useState<SoftwareValidationStatus | ''>('')
  const [queueSearch, setQueueSearch] = useState('')
  const [selectedQueueVersionId, setSelectedQueueVersionId] = useState<string | null>(null)
  const [decisionStatus, setDecisionStatus] = useState<SoftwareValidationStatus>('in_testing')
  const [decisionProfile, setDecisionProfile] = useState('winget-install-v1')
  const [decisionSummary, setDecisionSummary] = useState('')
  const [decisionReason, setDecisionReason] = useState('')
  const [evidenceKey, setEvidenceKey] = useState('winget.install_result')
  const [evidenceLevel, setEvidenceLevel] = useState<'info' | 'warn' | 'fail'>('info')
  const [evidenceSource, setEvidenceSource] = useState<'manual' | 'agent' | 'ci'>('manual')
  const [evidenceValue, setEvidenceValue] = useState('{"exit_code":0,"duration_ms":0}')

  const [releaseRevision, setReleaseRevision] = useState<string | null>(null)

  const listQuery = useQuery({
    queryKey: ['control', 'library', itemType],
    queryFn: () => controlApi.getLibraryItems(itemType),
  })

  const revisionsQuery = useQuery({
    queryKey: ['control', 'feed', 'revisions'],
    queryFn: () => controlApi.getRevisions(),
    enabled: workspace === 'release',
  })

  const preflightQuery = useQuery({
    queryKey: ['control', 'feed', 'preflight', releaseRevision],
    queryFn: () => controlApi.getRevisionPublishPreflight(releaseRevision ?? ''),
    enabled: workspace === 'release' && Boolean(releaseRevision),
  })

  const queueQuery = useQuery({
    queryKey: ['control', 'library', 'software', 'validation-queue', queueStatus, queueSearch],
    queryFn: () =>
      controlApi.getSoftwareValidationQueue({
        status: queueStatus || undefined,
        search: queueSearch || undefined,
      }),
    enabled: workspace === 'validation',
  })

  const queueItems = Array.isArray(queueQuery.data) ? queueQuery.data : []

  const selectedQueueItem: SoftwareValidationQueueItem | null = useMemo(() => {
    if (!selectedQueueVersionId) return queueItems[0] ?? null
    return queueItems.find((entry) => entry.versionId === selectedQueueVersionId) ?? queueItems[0] ?? null
  }, [queueItems, selectedQueueVersionId])

  const validationQuery = useQuery({
    queryKey: ['control', 'library', 'software', 'validation', selectedQueueItem?.itemId, selectedQueueItem?.version],
    queryFn: () => controlApi.getSoftwareValidation(selectedQueueItem?.itemId ?? '', selectedQueueItem?.version ?? ''),
    enabled: workspace === 'validation' && Boolean(selectedQueueItem),
  })

  const items = Array.isArray(listQuery.data) ? listQuery.data : []
  const releaseRevisions = Array.isArray(revisionsQuery.data) ? revisionsQuery.data : []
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

  useEffect(() => {
    if (queueItems.length === 0) {
      setSelectedQueueVersionId(null)
      return
    }
    if (!selectedQueueVersionId || !queueItems.some((entry) => entry.versionId === selectedQueueVersionId)) {
      setSelectedQueueVersionId(queueItems[0].versionId)
    }
  }, [queueItems, selectedQueueVersionId])

  useEffect(() => {
    if (!releaseRevisions.length) {
      setReleaseRevision(null)
      return
    }
    if (!releaseRevision || !releaseRevisions.some((entry) => entry.revision === releaseRevision)) {
      setReleaseRevision(releaseRevisions[0].revision)
    }
  }, [releaseRevisions, releaseRevision])

  useEffect(() => {
    if (!validationQuery.data) return
    setDecisionStatus(validationQuery.data.status)
    setDecisionProfile(validationQuery.data.validationProfile ?? 'winget-install-v1')
    setDecisionSummary(validationQuery.data.decisionSummary ?? '')
  }, [validationQuery.data?.id]) // eslint-disable-line react-hooks/exhaustive-deps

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
    const latestVersion = selectedItem.versions.find((entry) => entry.version === selectedItem.latestVersion)
    setVersionWingetId((latestVersion?.wingetId ?? '').toString())
    setVersionEnsure(
      ((latestVersion?.definitionJson as { ensure?: 'present' | 'absent' } | undefined)?.ensure ??
        'present') as 'present' | 'absent'
    )
    setVersionPinnedVersion(
      ((latestVersion?.definitionJson as { version?: string | null } | undefined)?.version ?? '').toString()
    )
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
    await queryClient.invalidateQueries({ queryKey: ['control', 'library', 'software', 'validation-queue'] })
    await queryClient.invalidateQueries({ queryKey: ['control', 'feed', 'preflight'] })
    if (selectedItem?.id) {
      await queryClient.invalidateQueries({
        queryKey: ['control', 'library', 'impact', itemType, selectedItem.id],
      })
    }
  }

  const setWorkspace = (value: WorkspaceTab) => {
    const next = new URLSearchParams(searchParams)
    next.set('workspace', value)
    next.set('tab', tab)
    setSearchParams(next)
  }

  const setLibraryTab = (value: LibraryTab) => {
    const next = new URLSearchParams(searchParams)
    next.set('tab', value)
    next.set('workspace', workspace)
    setSearchParams(next)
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
        language: itemType === 'script' ? 'powershell' : 'winget',
        sourceType: itemType === 'software' ? 'winget' : undefined,
        wingetId: itemType === 'software' ? createWingetId.trim() : undefined,
        definitionJson:
          itemType === 'software'
            ? {
                type: 'winget.package',
                package_id: createWingetId.trim(),
                ensure: createEnsure,
                version: createPinnedVersion.trim() || null,
              }
            : undefined,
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
      setCreateWingetId('')
      setCreateEnsure('present')
      setCreatePinnedVersion('')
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
        language: itemType === 'script' ? 'powershell' : 'winget',
        sourceType: itemType === 'software' ? 'winget' : undefined,
        wingetId: itemType === 'software' ? versionWingetId.trim() : undefined,
        definitionJson:
          itemType === 'software'
            ? {
                type: 'winget.package',
                package_id: versionWingetId.trim(),
                ensure: versionEnsure,
                version: versionPinnedVersion.trim() || null,
              }
            : undefined,
      })
      versionModal.close()
      setVersionValue('')
      setVersionStatus('draft')
      setVersionNotes('')
      setVersionContent('')
      setVersionWingetId('')
      setVersionEnsure('present')
      setVersionPinnedVersion('')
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

  const handleValidationDecision = async () => {
    if (!selectedQueueItem) return
    try {
      await controlApi.updateSoftwareValidation(selectedQueueItem.itemId, selectedQueueItem.version, {
        status: decisionStatus,
        validationProfile: decisionProfile.trim() || undefined,
        decisionSummary: decisionSummary.trim() || undefined,
        reason: decisionReason.trim() || undefined,
      })
      notifications.show({
        title: 'Validation updated',
        message: `${selectedQueueItem.itemName} ${selectedQueueItem.version} -> ${decisionStatus}`,
      })
      setDecisionReason('')
      await queryClient.invalidateQueries({ queryKey: ['control', 'library', 'software', 'validation'] })
      await refresh()
    } catch (error) {
      notifications.show({
        color: 'red',
        title: 'Validation update failed',
        message: error instanceof Error ? error.message : 'Unable to update validation status.',
      })
    }
  }

  const handleValidationEvidence = async () => {
    if (!selectedQueueItem) return
    try {
      let parsed: Record<string, unknown> | string = evidenceValue.trim()
      if (evidenceValue.trim().startsWith('{') || evidenceValue.trim().startsWith('[')) {
        parsed = JSON.parse(evidenceValue)
      }
      await controlApi.addSoftwareValidationEvidence(selectedQueueItem.itemId, selectedQueueItem.version, {
        signalKey: evidenceKey.trim(),
        signalValue: parsed,
        signalLevel: evidenceLevel,
        source: evidenceSource,
      })
      notifications.show({ title: 'Evidence captured', message: `${selectedQueueItem.itemName} ${selectedQueueItem.version}` })
      await queryClient.invalidateQueries({ queryKey: ['control', 'library', 'software', 'validation'] })
      await refresh()
    } catch (error) {
      notifications.show({
        color: 'red',
        title: 'Evidence capture failed',
        message: error instanceof Error ? error.message : 'Signal value must be valid JSON or plain text.',
      })
    }
  }

  if (listQuery.isLoading) return <LoadingState message="Loading global library..." />
  if (listQuery.isError) return <ErrorState message="Unable to load global library." />

  return (
    <Stack gap="md">
      <PageHeader
        title="Global library"
        description="Curate software and scripts, validate software versions, and release trusted feed content."
        rightSection={
          <Group>
            <Button variant="light" onClick={() => void refresh()}>
              Refresh
            </Button>
            {workspace === 'catalog' ? (
              <Button leftSection={<IconPlus size={15} />} onClick={createModal.open}>
                New {itemType}
              </Button>
            ) : null}
          </Group>
        }
      />

      <Card padding="md">
        <Group justify="space-between" wrap="wrap">
          <SegmentedControl
            value={workspace}
            onChange={(value) => setWorkspace(value as WorkspaceTab)}
            data={[
              { value: 'catalog', label: 'Catalog' },
              { value: 'validation', label: 'Validation queue' },
              { value: 'release', label: 'Release' },
            ]}
          />
          {workspace === 'catalog' ? (
            <SegmentedControl
              value={tab}
              onChange={(value) => setLibraryTab(value as LibraryTab)}
              data={[
                { value: 'software', label: 'Software' },
                { value: 'scripts', label: 'Scripts' },
              ]}
            />
          ) : null}
        </Group>
      </Card>

      {workspace === 'catalog' ? (
        <>
          <SummaryChips
            items={[
              { label: 'Total', value: filteredItems.length },
              { label: 'Active', value: filteredItems.filter((item) => !item.deprecated).length },
              { label: 'Deprecated', value: filteredItems.filter((item) => item.deprecated).length },
              {
                label: 'Validated latest',
                value: filteredItems.filter((item) => item.versions.some((entry) => entry.version === item.latestVersion && entry.validationStatus === 'validated')).length,
              },
              {
                label: 'Pending validation',
                value: filteredItems.filter((item) => item.versions.some((entry) => entry.version === item.latestVersion && (entry.validationStatus ?? 'pending') !== 'validated')).length,
              },
            ]}
          />

          <Card padding="md">
            <Group justify="space-between" wrap="wrap">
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
                        {filteredItems.map((item) => {
                          const latestValidation = item.versions.find((entry) => entry.version === item.latestVersion)?.validationStatus ?? 'pending'
                          return (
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
                                  {item.type === 'software' ? (
                                    <Badge size="xs" color={validationColor(latestValidation as SoftwareValidationStatus)}>
                                      {latestValidation}
                                    </Badge>
                                  ) : null}
                                  {item.deprecated ? <Badge size="xs" color="red">deprecated</Badge> : null}
                                </Group>
                              </Table.Td>
                            </Table.Tr>
                          )
                        })}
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
                    <Group justify="space-between" align="flex-start">
                      <Stack gap={2}>
                        <Text fw={700}>{selectedItem.name}</Text>
                        <Text size="xs" c="dimmed">{selectedItem.id}</Text>
                      </Stack>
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
                    <ScrollArea h={220}>
                      <CompactTable>
                        <Table.Thead>
                          <Table.Tr>
                            <Table.Th>Version</Table.Th>
                            <Table.Th>Status</Table.Th>
                            <Table.Th>Validation</Table.Th>
                            <Table.Th>SHA</Table.Th>
                          </Table.Tr>
                        </Table.Thead>
                        <Table.Tbody>
                          {selectedItem.versions.map((entry: LibraryVersion) => (
                            <Table.Tr key={entry.id}>
                              <Table.Td>{entry.version}</Table.Td>
                              <Table.Td>{entry.status}</Table.Td>
                              <Table.Td>
                                {selectedItem.type === 'software' ? (
                                  <Badge size="xs" color={validationColor((entry.validationStatus ?? 'pending') as SoftwareValidationStatus)}>
                                    {entry.validationStatus ?? 'pending'}
                                  </Badge>
                                ) : (
                                  <Text size="xs" c="dimmed">n/a</Text>
                                )}
                              </Table.Td>
                              <Table.Td>
                                <Text size="xs" c="dimmed">{entry.sha256}</Text>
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
        </>
      ) : null}

      {workspace === 'validation' ? (
        <>
          <SummaryChips
            items={[
              { label: 'Queue total', value: queueItems.length },
              { label: 'Pending', value: queueItems.filter((item) => item.status === 'pending').length },
              { label: 'In testing', value: queueItems.filter((item) => item.status === 'in_testing').length },
              { label: 'Validated', value: queueItems.filter((item) => item.status === 'validated').length },
              { label: 'Rejected', value: queueItems.filter((item) => item.status === 'rejected').length },
              { label: 'Revoked', value: queueItems.filter((item) => item.status === 'revoked').length },
            ]}
          />

          <Grid gutter="md">
            <Grid.Col span={{ base: 12, lg: 6 }}>
              <Card withBorder padding="sm" style={{ minHeight: 680 }}>
                <Group grow mb="sm">
                  <Select
                    value={queueStatus}
                    label="Status"
                    data={[
                      { value: '', label: 'All' },
                      { value: 'pending', label: 'pending' },
                      { value: 'in_testing', label: 'in_testing' },
                      { value: 'validated', label: 'validated' },
                      { value: 'rejected', label: 'rejected' },
                      { value: 'revoked', label: 'revoked' },
                    ]}
                    onChange={(value) => setQueueStatus((value as SoftwareValidationStatus | '') ?? '')}
                  />
                  <TextInput
                    label="Search"
                    placeholder="name, item id, version"
                    value={queueSearch}
                    onChange={(event) => setQueueSearch(event.currentTarget.value)}
                  />
                </Group>

                {queueQuery.isLoading ? (
                  <LoadingState message="Loading validation queue..." />
                ) : queueItems.length === 0 ? (
                  <EmptyState message="No software versions matched the queue filters." />
                ) : (
                  <ScrollArea h={590}>
                    <CompactTable>
                      <Table.Thead>
                        <Table.Tr>
                          <Table.Th>Software</Table.Th>
                          <Table.Th>Version</Table.Th>
                          <Table.Th>Status</Table.Th>
                          <Table.Th>Evidence</Table.Th>
                        </Table.Tr>
                      </Table.Thead>
                      <Table.Tbody>
                        {queueItems.map((entry) => (
                          <Table.Tr
                            key={entry.versionId}
                            onClick={() => setSelectedQueueVersionId(entry.versionId)}
                            style={{
                              cursor: 'pointer',
                              background:
                                selectedQueueVersionId === entry.versionId ? 'var(--mantine-color-olive-0)' : undefined,
                            }}
                          >
                            <Table.Td>
                              <Text fw={700}>{entry.itemName}</Text>
                              <Text size="xs" c="dimmed">{entry.itemId}</Text>
                            </Table.Td>
                            <Table.Td>{entry.version}</Table.Td>
                            <Table.Td>
                              <Badge size="xs" color={validationColor(entry.status)}>
                                {entry.status}
                              </Badge>
                            </Table.Td>
                            <Table.Td>
                              <Text size="xs" c="dimmed">{entry.latestEvidenceAt ? new Date(entry.latestEvidenceAt).toLocaleString() : 'none'}</Text>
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
                {!selectedQueueItem ? (
                  <EmptyState message="Select a software version to review validation evidence and make a decision." />
                ) : validationQuery.isLoading ? (
                  <LoadingState message="Loading validation details..." />
                ) : validationQuery.isError || !validationQuery.data ? (
                  <ErrorState message="Unable to load validation details." />
                ) : (
                  <Stack gap="sm">
                    <Group justify="space-between">
                      <Stack gap={2}>
                        <Text fw={700}>{selectedQueueItem.itemName}</Text>
                        <Text size="xs" c="dimmed">{selectedQueueItem.versionId}</Text>
                      </Stack>
                      <Badge color={validationColor(validationQuery.data.status)}>{validationQuery.data.status}</Badge>
                    </Group>

                    <Select
                      label="Decision status"
                      value={decisionStatus}
                      data={['pending', 'in_testing', 'validated', 'rejected', 'revoked']}
                      onChange={(value) =>
                        setDecisionStatus((value as SoftwareValidationStatus | null) ?? 'in_testing')
                      }
                    />
                    <TextInput
                      label="Validation profile"
                      value={decisionProfile}
                      onChange={(event) => setDecisionProfile(event.currentTarget.value)}
                    />
                    <Textarea
                      label="Decision summary"
                      minRows={2}
                      value={decisionSummary}
                      onChange={(event) => setDecisionSummary(event.currentTarget.value)}
                    />
                    <TextInput
                      label="Decision reason (audit note)"
                      value={decisionReason}
                      onChange={(event) => setDecisionReason(event.currentTarget.value)}
                    />
                    <Group justify="flex-end">
                      <Button onClick={handleValidationDecision}>Save validation decision</Button>
                    </Group>

                    <Text fw={700} mt="xs">Add evidence signal</Text>
                    <TextInput
                      label="Signal key"
                      value={evidenceKey}
                      onChange={(event) => setEvidenceKey(event.currentTarget.value)}
                    />
                    <Group grow>
                      <Select
                        label="Signal level"
                        value={evidenceLevel}
                        data={['info', 'warn', 'fail']}
                        onChange={(value) => setEvidenceLevel((value as 'info' | 'warn' | 'fail' | null) ?? 'info')}
                      />
                      <Select
                        label="Source"
                        value={evidenceSource}
                        data={['manual', 'agent', 'ci']}
                        onChange={(value) => setEvidenceSource((value as 'manual' | 'agent' | 'ci' | null) ?? 'manual')}
                      />
                    </Group>
                    <Textarea
                      label="Signal value (JSON or text)"
                      minRows={3}
                      value={evidenceValue}
                      onChange={(event) => setEvidenceValue(event.currentTarget.value)}
                    />
                    <Group justify="flex-end">
                      <Button variant="light" onClick={handleValidationEvidence}>Add evidence</Button>
                    </Group>

                    <Text fw={700} mt="sm">Evidence timeline</Text>
                    <ScrollArea h={130}>
                      <Stack gap={6}>
                        {validationQuery.data.evidence.length === 0 ? (
                          <Text size="sm" c="dimmed">No evidence signals captured yet.</Text>
                        ) : (
                          validationQuery.data.evidence.map((entry) => (
                            <Card key={entry.id} withBorder padding="xs">
                              <Group justify="space-between">
                                <Text fw={600} size="sm">{entry.signalKey}</Text>
                                <Badge size="xs" color={entry.signalLevel === 'fail' ? 'red' : entry.signalLevel === 'warn' ? 'orange' : 'gray'}>
                                  {entry.signalLevel}
                                </Badge>
                              </Group>
                              <Text size="xs" c="dimmed">{new Date(entry.collectedAt).toLocaleString()} · {entry.source}</Text>
                            </Card>
                          ))
                        )}
                      </Stack>
                    </ScrollArea>

                    <Text fw={700} mt="sm">Decision history</Text>
                    <ScrollArea h={130}>
                      <Stack gap={6}>
                        {validationQuery.data.history.length === 0 ? (
                          <Text size="sm" c="dimmed">No validation decisions recorded yet.</Text>
                        ) : (
                          validationQuery.data.history.map((entry) => (
                            <Card key={entry.id} withBorder padding="xs">
                              <Group justify="space-between">
                                <Text size="sm" fw={600}>{entry.fromStatus ?? 'none'} → {entry.toStatus}</Text>
                                <Text size="xs" c="dimmed">{new Date(entry.createdAt).toLocaleString()}</Text>
                              </Group>
                              <Text size="xs" c="dimmed">{entry.actor}</Text>
                              {entry.reason ? <Text size="xs">{entry.reason}</Text> : null}
                            </Card>
                          ))
                        )}
                      </Stack>
                    </ScrollArea>
                  </Stack>
                )}
              </Card>
            </Grid.Col>
          </Grid>
        </>
      ) : null}

      {workspace === 'release' ? (
        <>
          <SummaryChips
            items={[
              { label: 'Draft revisions', value: (revisionsQuery.data ?? []).filter((entry) => entry.status === 'draft').length },
              { label: 'Published revisions', value: (revisionsQuery.data ?? []).filter((entry) => entry.status === 'published').length },
              { label: 'Blocked issues', value: preflightQuery.data?.issues.length ?? 0 },
              { label: 'Unvalidated blockers', value: preflightQuery.data?.blockedUnvalidatedCount ?? 0 },
            ]}
          />
          <Card withBorder padding="md">
            <Group justify="space-between" align="flex-end" wrap="wrap">
              <Select
                label="Revision"
                placeholder="Select revision"
                value={releaseRevision}
                data={(revisionsQuery.data ?? []).map((entry) => ({
                  value: entry.revision,
                  label: `${entry.revision} · ${entry.channel} · ${entry.status}`,
                }))}
                onChange={(value) => setReleaseRevision(value)}
                style={{ minWidth: 340 }}
              />
              <Button component={Link} to="/feed" variant="light">
                Open Feed Publisher
              </Button>
            </Group>

            {preflightQuery.isLoading ? (
              <Text size="sm" c="dimmed" mt="md">
                Running preflight checks...
              </Text>
            ) : preflightQuery.data ? (
              <Stack mt="md" gap="sm">
                <Alert color={preflightQuery.data.blocked ? 'red' : 'green'} variant="light">
                  {preflightQuery.data.blocked
                    ? 'Release is blocked. Resolve listed issues before publishing stable.'
                    : 'Release preflight passed.'}
                </Alert>
                {preflightQuery.data.blockedUnvalidatedCount ? (
                  <Alert color="orange" variant="light">
                    {preflightQuery.data.blockedUnvalidatedCount} software version(s) are not validated.
                    Move to Validation Queue and mark them validated (or publish to beta with override in Feed Publisher).
                  </Alert>
                ) : null}
                <ScrollArea h={220}>
                  <CompactTable>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Type</Table.Th>
                        <Table.Th>Name</Table.Th>
                        <Table.Th>Severity</Table.Th>
                        <Table.Th>Reason</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {preflightQuery.data.issues.length === 0 ? (
                        <Table.Tr>
                          <Table.Td colSpan={4}>
                            <Text size="sm" c="dimmed">No guardrail issues.</Text>
                          </Table.Td>
                        </Table.Tr>
                      ) : (
                        preflightQuery.data.issues.map((issue) => (
                          <Table.Tr key={`${issue.itemType}:${issue.itemId}:${issue.reason}`}>
                            <Table.Td>{issue.itemType}</Table.Td>
                            <Table.Td>{issue.name}</Table.Td>
                            <Table.Td>
                              <Badge size="xs" color={issue.severity === 'error' ? 'red' : 'orange'}>
                                {issue.severity}
                              </Badge>
                            </Table.Td>
                            <Table.Td>{issue.reason}</Table.Td>
                          </Table.Tr>
                        ))
                      )}
                    </Table.Tbody>
                  </CompactTable>
                </ScrollArea>
              </Stack>
            ) : null}
          </Card>
        </>
      ) : null}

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
          ) : (
            <>
              <Alert color="olive" variant="light">
                Define the Winget package metadata here. This definition is what gets curated and distributed to tenant instances via the global feed.
              </Alert>
              <TextInput
                label="Winget package ID"
                placeholder="Notepad++.Notepad++"
                value={createWingetId}
                onChange={(event) => setCreateWingetId(event.currentTarget.value)}
              />
              <Group grow>
                <Select
                  label="Ensure"
                  data={['present', 'absent']}
                  value={createEnsure}
                  onChange={(value) => setCreateEnsure((value as 'present' | 'absent' | null) ?? 'present')}
                />
                <TextInput
                  label="Pinned version (optional)"
                  placeholder="8.7.1"
                  value={createPinnedVersion}
                  onChange={(event) => setCreatePinnedVersion(event.currentTarget.value)}
                />
              </Group>
            </>
          )}
          <Group justify="flex-end">
            <Button variant="light" onClick={createModal.close}>
              Cancel
            </Button>
            <Button
              onClick={handleCreateItem}
              disabled={
                !createName.trim() ||
                !createVersion.trim() ||
                (itemType === 'software' && !createWingetId.trim())
              }
            >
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
          ) : (
            <>
              <TextInput
                label="Winget package ID"
                placeholder="Notepad++.Notepad++"
                value={versionWingetId}
                onChange={(event) => setVersionWingetId(event.currentTarget.value)}
              />
              <Group grow>
                <Select
                  label="Ensure"
                  data={['present', 'absent']}
                  value={versionEnsure}
                  onChange={(value) => setVersionEnsure((value as 'present' | 'absent' | null) ?? 'present')}
                />
                <TextInput
                  label="Pinned version (optional)"
                  placeholder="8.7.1"
                  value={versionPinnedVersion}
                  onChange={(event) => setVersionPinnedVersion(event.currentTarget.value)}
                />
              </Group>
            </>
          )}
          <Group justify="flex-end">
            <Button variant="light" onClick={versionModal.close}>
              Cancel
            </Button>
            <Button
              onClick={handleCreateVersion}
              disabled={
                !versionValue.trim() ||
                (itemType === 'software' && !versionWingetId.trim())
              }
            >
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
