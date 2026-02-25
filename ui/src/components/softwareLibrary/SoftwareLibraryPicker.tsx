import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ActionIcon,
  Badge,
  Box,
  Button,
  Group,
  Loader,
  Modal,
  Paper,
  Radio,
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
import { showNotification } from '@mantine/notifications'
import { IconArrowsMaximize, IconCopy } from '@tabler/icons-react'
import {
  api,
  ScriptLibraryItemDetail,
  ScriptLibraryListItem,
  SoftwareLibraryItemDetail,
  SoftwareLibraryListItem
} from '../../lib/api'
import { loadSession } from '../../lib/auth'
import { isCuratedScope, scopeUiLabel } from '../../lib/libraryScope'
import { displayResourceType } from '../../lib/resourceDisplay'
import PreviewModal from './PreviewModal'

type LibraryListItem = SoftwareLibraryListItem & { source: 'tenant' | 'global' }

type ScriptApplyMode =
  | 'create'
  | 'attach_detect'
  | 'attach_remediate'
  | 'attach_pre_install'
  | 'attach_post_install'

type Props = {
  opened: boolean
  onClose: () => void
  onAddSoftware: (resource: { id: string; ensure: 'present' | 'absent' }) => void
  onAddSoftwareBatch?: (resources: Array<{ id: string; ensure: 'present' | 'absent' }>) => void
  onAddScript: (payload: { scriptItem: ScriptLibraryListItem; applyMode: ScriptApplyMode }) => void
  onAddTemplate?: (
    resourceType:
      | 'winget.package'
      | 'script.powershell'
      | 'registry.dword'
      | 'windows.firewall.profile'
      | 'windows.user_rights_assignment'
  ) => void
  selectedResource?: { type: string; resource_id: string; display_name?: string } | null
}

function shortSha(val?: string | null): string {
  if (!val) return ''
  return val.length > 12 ? `${val.slice(0, 12)}…` : val
}

function displayKind(item: LibraryListItem): string {
  if (item.kind) return displayResourceType(item.kind)
  if (item.source_type === 'powershell') return displayResourceType('script.powershell')
  if (item.source_type === 'winget') return displayResourceType('winget.package')
  return displayResourceType(item.source_type || 'resource')
}

function sourceLabel(source: LibraryListItem['source']): string {
  return source === 'global' ? 'Shared' : 'Tenant'
}

function displaySha(item: LibraryListItem, detail?: SoftwareLibraryItemDetail): string {
  const sha = getPreferredSha(item, detail)
  if (sha) return shortSha(sha)
  const fallback = (item.id || '').slice(0, 8)
  return fallback ? `${fallback}…` : '—'
}

function getPreferredSha(item: LibraryListItem, detail?: SoftwareLibraryItemDetail): string {
  return (
    detail?.sha256_install ||
    detail?.sha256_detect ||
    detail?.sha256_uninstall ||
    item.sha256_install ||
    item.sha256_detect ||
    item.sha256_uninstall ||
    ''
  )
}

function useCopyFeedback(timeoutMs = 1500) {
  const [copyState, setCopyState] = useState<{ key: string; status: 'copied' | 'error' } | null>(null)

  const handleCopy = async (key: string, value?: string | null) => {
    if (!value) return
    if (!navigator?.clipboard?.writeText) {
      setCopyState({ key, status: 'error' })
      showNotification({ title: 'Clipboard unavailable', message: 'Copy is not supported in this browser.', color: 'red' })
      setTimeout(() => setCopyState((prev) => (prev?.key === key ? null : prev)), timeoutMs)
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
    setTimeout(() => setCopyState((prev) => (prev?.key === key ? null : prev)), timeoutMs)
  }

  const labelFor = (key: string) => {
    if (copyState?.key !== key) return 'Copy'
    return copyState.status === 'copied' ? 'Copied' : 'Clipboard unavailable'
  }

  return { handleCopy, labelFor }
}

function PreviewBlock({
  label,
  value,
  placeholder = 'Preview unavailable'
}: {
  label: string
  value?: string | null
  placeholder?: string
}) {
  const [modalOpen, setModalOpen] = useState(false)
  const { handleCopy, labelFor } = useCopyFeedback()
  const content = value?.trim() ? value : placeholder
  const copyValue = value || ''

  return (
    <Stack gap={6}>
      <Group justify="space-between" align="center">
        <Text fw={600} size="sm">
          {label}
        </Text>
        <Group gap="xs">
          <Tooltip label={labelFor(`${label}-copy`)} withArrow>
            <ActionIcon
              variant="subtle"
              size="sm"
              onClick={() => handleCopy(`${label}-copy`, copyValue)}
              aria-label={`Copy ${label}`}
            >
              <IconCopy size={14} />
            </ActionIcon>
          </Tooltip>
          <Tooltip label="Expand" withArrow>
            <ActionIcon
              variant="subtle"
              size="sm"
              onClick={() => setModalOpen(true)}
              aria-label={`Expand ${label}`}
            >
              <IconArrowsMaximize size={14} />
            </ActionIcon>
          </Tooltip>
        </Group>
      </Group>
      <Paper withBorder p="sm" style={{ maxHeight: 200, overflow: 'auto' }}>
        <Text
          component="pre"
          style={{
            margin: 0,
            whiteSpace: 'pre-wrap',
            fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
          }}
        >
          {content}
        </Text>
      </Paper>
      <PreviewModal opened={modalOpen} onClose={() => setModalOpen(false)} title={label} body={value ?? null} />
    </Stack>
  )
}

function SoftwareListPane({
  items,
  isLoading,
  isError,
  error,
  selectedId,
  onSelect,
  search,
  onSearchChange,
  canPrev,
  canNext,
  onPrev,
  onNext
}: {
  items: LibraryListItem[]
  isLoading: boolean
  isError: boolean
  error: unknown
  selectedId: string | null
  onSelect: (id: string) => void
  search: string
  onSearchChange: (value: string) => void
  canPrev: boolean
  canNext: boolean
  onPrev: () => void
  onNext: () => void
}) {
  const { handleCopy, labelFor } = useCopyFeedback()

  return (
    <Stack gap="sm" style={{ flex: '0 0 36%', minWidth: 320 }}>
      <Group>
        <TextInput
          placeholder="Search library (name, id, kind)"
          value={search}
          onChange={(e) => onSearchChange(e.currentTarget.value)}
          style={{ flex: 1 }}
        />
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
          <Stack gap="xs">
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
                  {items.map((item) => {
                    const fullSha = getPreferredSha(item)
                    return (
                      <Table.Tr
                        key={item.id}
                        onClick={() => onSelect(item.id)}
                        onKeyDown={(event) => {
                          if (event.key === 'Enter') {
                            event.preventDefault()
                            onSelect(item.id)
                          }
                        }}
                        tabIndex={0}
                        aria-label={`Select ${item.name}`}
                        style={{ cursor: 'pointer', background: selectedId === item.id ? 'var(--mantine-color-olive-0)' : undefined }}
                      >
                        <Table.Td>
                          <Stack gap={2}>
                            <Text fw={600}>{item.name}</Text>
                            <Group gap={4} wrap="nowrap">
                              <Text size="xs" c="dimmed">
                                {item.id}
                              </Text>
                              <Tooltip label={labelFor(`${item.id}-id`)} withArrow>
                                <ActionIcon
                                  variant="subtle"
                                  size="xs"
                                  onClick={(event) => {
                                    event.stopPropagation()
                                    handleCopy(`${item.id}-id`, item.id)
                                  }}
                                  aria-label="Copy ID"
                                >
                                  <IconCopy size={12} />
                                </ActionIcon>
                              </Tooltip>
                            </Group>
                          </Stack>
                        </Table.Td>
                        <Table.Td>{displayKind(item)}</Table.Td>
                        <Table.Td>
                          <Group gap={4} wrap="nowrap">
                            <Text size="sm">{displaySha(item)}</Text>
                            <Tooltip label={labelFor(`${item.id}-sha`)} withArrow>
                              <ActionIcon
                                variant="subtle"
                                size="xs"
                                onClick={(event) => {
                                  event.stopPropagation()
                                  handleCopy(`${item.id}-sha`, fullSha)
                                }}
                                aria-label="Copy SHA"
                              >
                                <IconCopy size={12} />
                              </ActionIcon>
                            </Tooltip>
                          </Group>
                        </Table.Td>
                        <Table.Td>
                          <Group gap={4}>
                            <Badge color={item.source === 'tenant' ? 'blue' : 'violet'}>{sourceLabel(item.source)}</Badge>
                            {isCuratedScope(item.source === 'global' ? 'global' : 'local', item.support_tier) ? <Badge color="teal">Curated</Badge> : null}
                          </Group>
                        </Table.Td>
                        <Table.Td>{item.winget_version || '—'}</Table.Td>
                      </Table.Tr>
                    )
                  })}
                </Table.Tbody>
              </Table>
            </ScrollArea>
            <Group justify="space-between">
              <Button variant="default" onClick={onPrev} disabled={!canPrev}>
                Prev
              </Button>
              <Button variant="default" onClick={onNext} disabled={!canNext}>
                Next
              </Button>
            </Group>
          </Stack>
        )}
      </Paper>
    </Stack>
  )
}

function ScriptListPane({
  items,
  isLoading,
  isError,
  error,
  selectedId,
  onSelect,
  search,
  onSearchChange,
  canPrev,
  canNext,
  onPrev,
  onNext
}: {
  items: ScriptLibraryListItem[]
  isLoading: boolean
  isError: boolean
  error: unknown
  selectedId: string | null
  onSelect: (id: string) => void
  search: string
  onSearchChange: (value: string) => void
  canPrev: boolean
  canNext: boolean
  onPrev: () => void
  onNext: () => void
}) {
  const { handleCopy, labelFor } = useCopyFeedback()

  return (
    <Stack gap="sm" style={{ flex: '0 0 36%', minWidth: 320 }}>
      <Group>
        <TextInput
          placeholder="Search scripts (name, id, language)"
          value={search}
          onChange={(e) => onSearchChange(e.currentTarget.value)}
          style={{ flex: 1 }}
        />
      </Group>

      <Paper withBorder radius="md" p="xs" style={{ minHeight: 380 }}>
        {isLoading ? (
          <Group>
            <Loader size="sm" />
            <Text>Loading scripts…</Text>
          </Group>
        ) : isError ? (
          <Text c="red">Error loading scripts: {String(error)}</Text>
        ) : items.length === 0 ? (
          <Text c="dimmed">No scripts found.</Text>
        ) : (
          <Stack gap="xs">
            <ScrollArea h={360}>
              <Table highlightOnHover withTableBorder withColumnBorders stickyHeader>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Name</Table.Th>
                    <Table.Th>Language</Table.Th>
                    <Table.Th>SHA256</Table.Th>
                    <Table.Th>Scope</Table.Th>
                    <Table.Th>Updated</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {items.map((item) => (
                    <Table.Tr
                      key={item.id}
                      onClick={() => onSelect(item.id)}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter') {
                          event.preventDefault()
                          onSelect(item.id)
                        }
                      }}
                      tabIndex={0}
                      aria-label={`Select ${item.name}`}
                      style={{ cursor: 'pointer', background: selectedId === item.id ? 'var(--mantine-color-olive-0)' : undefined }}
                    >
                      <Table.Td>
                        <Stack gap={2}>
                          <Text fw={600}>{item.name}</Text>
                          <Group gap={4} wrap="nowrap">
                            <Text size="xs" c="dimmed">
                              {item.id}
                            </Text>
                            <Tooltip label={labelFor(`${item.id}-id`)} withArrow>
                              <ActionIcon
                                variant="subtle"
                                size="xs"
                                onClick={(event) => {
                                  event.stopPropagation()
                                  handleCopy(`${item.id}-id`, item.id)
                                }}
                                aria-label="Copy ID"
                              >
                                <IconCopy size={12} />
                              </ActionIcon>
                            </Tooltip>
                          </Group>
                        </Stack>
                      </Table.Td>
                      <Table.Td>{displayResourceType(`script.${item.language || 'script'}`)}</Table.Td>
                      <Table.Td>
                        <Group gap={4} wrap="nowrap">
                          <Text size="sm">{shortSha(item.sha256)}</Text>
                          <Tooltip label={labelFor(`${item.id}-sha`)} withArrow>
                            <ActionIcon
                              variant="subtle"
                              size="xs"
                              onClick={(event) => {
                                event.stopPropagation()
                                handleCopy(`${item.id}-sha`, item.sha256)
                              }}
                              aria-label="Copy SHA"
                            >
                              <IconCopy size={12} />
                            </ActionIcon>
                          </Tooltip>
                        </Group>
                      </Table.Td>
                      <Table.Td>
                        <Group gap={4}>
                          <Badge color={item.scope === 'global' ? 'violet' : 'blue'}>{scopeUiLabel(item.scope)}</Badge>
                          {isCuratedScope(item.scope, item.support_tier) ? <Badge color="teal">Curated</Badge> : null}
                        </Group>
                      </Table.Td>
                      <Table.Td>{item.updated_at?.slice(0, 10) || '—'}</Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </ScrollArea>
            <Group justify="space-between">
              <Button variant="default" onClick={onPrev} disabled={!canPrev}>
                Prev
              </Button>
              <Button variant="default" onClick={onNext} disabled={!canNext}>
                Next
              </Button>
            </Group>
          </Stack>
        )}
      </Paper>
    </Stack>
  )
}

function SoftwareDetailPane({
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
      <Stack gap="sm" style={{ flex: '1 1 64%', minWidth: 420, overflow: 'auto' }}>
        <Paper withBorder radius="md" p="lg" style={{ minHeight: 420 }}>
          <Text c="dimmed">Select an item to view details.</Text>
        </Paper>
      </Stack>
    )
  }

  const titleSha = displaySha(item, detail)
  const kindLabel = displayKind(item)
  const fullSha = getPreferredSha(item, detail)
  const { handleCopy, labelFor } = useCopyFeedback()

  return (
    <Stack gap="sm" style={{ flex: '1 1 64%', minWidth: 420, overflow: 'auto' }}>
      <Paper withBorder radius="md" p="md" style={{ minHeight: 420, position: 'relative' }}>
        <Stack gap="xs">
          <Group justify="space-between" align="flex-start">
            <Stack gap={4}>
              <Group gap="xs">
                <Title order={4}>{item.name}</Title>
                <Badge variant="light">{kindLabel}</Badge>
                <Badge color={item.source === 'tenant' ? 'blue' : 'violet'}>{sourceLabel(item.source)}</Badge>
                {isCuratedScope(item.source === 'global' ? 'global' : 'local', item.support_tier) ? <Badge color="teal">Curated</Badge> : null}
              </Group>
              <Stack gap={2}>
                <Group gap={6}>
                  <Text size="sm" c="dimmed">
                    ID: {item.id}
                  </Text>
                  <Tooltip label={labelFor(`${item.id}-detail-id`)} withArrow>
                    <ActionIcon
                      variant="subtle"
                      size="sm"
                      onClick={() => handleCopy(`${item.id}-detail-id`, item.id)}
                      aria-label="Copy ID"
                    >
                      <IconCopy size={14} />
                    </ActionIcon>
                  </Tooltip>
                </Group>
                <Group gap={6}>
                  <Text size="sm" c="dimmed">
                    SHA: {titleSha}
                  </Text>
                  <Tooltip label={labelFor(`${item.id}-detail-sha`)} withArrow>
                    <ActionIcon
                      variant="subtle"
                      size="sm"
                      onClick={() => handleCopy(`${item.id}-detail-sha`, fullSha)}
                      aria-label="Copy SHA"
                    >
                      <IconCopy size={14} />
                    </ActionIcon>
                  </Tooltip>
                </Group>
              </Stack>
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
                  <PreviewBlock label="Detect" value={detail.detect_script} />
                  <PreviewBlock label="Install / Remediate" value={detail.ps_script} />
                  <PreviewBlock label="Uninstall" value={detail.ps_uninstall_script} />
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
            background: 'var(--mantine-color-white)',
            borderTop: '1px solid var(--mantine-color-gray-4)',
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

function ScriptDetailMeta({ item }: { item: ScriptLibraryListItem }) {
  const { handleCopy, labelFor } = useCopyFeedback()
  return (
    <Stack gap={2}>
      <Group gap={6}>
        <Text size="sm" c="dimmed">
          ID: {item.id}
        </Text>
        <Tooltip label={labelFor(`${item.id}-script-id`)} withArrow>
          <ActionIcon
            variant="subtle"
            size="sm"
            onClick={() => handleCopy(`${item.id}-script-id`, item.id)}
            aria-label="Copy ID"
          >
            <IconCopy size={14} />
          </ActionIcon>
        </Tooltip>
      </Group>
      <Group gap={6}>
        <Text size="sm" c="dimmed">
          SHA: {shortSha(item.sha256)}
        </Text>
        <Tooltip label={labelFor(`${item.id}-script-sha`)} withArrow>
          <ActionIcon
            variant="subtle"
            size="sm"
            onClick={() => handleCopy(`${item.id}-script-sha`, item.sha256)}
            aria-label="Copy SHA"
          >
            <IconCopy size={14} />
          </ActionIcon>
        </Tooltip>
      </Group>
    </Stack>
  )
}

function ScriptDetailPane({
  item,
  detail,
  isLoading,
  isError,
  onAdd
}: {
  item: ScriptLibraryListItem | null
  detail: ScriptLibraryItemDetail | undefined
  isLoading: boolean
  isError: boolean
  onAdd: () => void
}) {
  if (!item) {
    return (
      <Stack gap="sm" style={{ flex: '1 1 64%', minWidth: 420, overflow: 'auto' }}>
        <Paper withBorder radius="md" p="lg" style={{ minHeight: 420 }}>
          <Text c="dimmed">Select a script to view details.</Text>
        </Paper>
      </Stack>
    )
  }

  return (
    <Stack gap="sm" style={{ flex: '1 1 64%', minWidth: 420, overflow: 'auto' }}>
      <Paper withBorder radius="md" p="md" style={{ minHeight: 420, position: 'relative' }}>
        <Stack gap="xs">
          <Group justify="space-between" align="flex-start">
            <Stack gap={4}>
              <Group gap="xs">
                <Title order={4}>{item.name}</Title>
                <Badge variant="light">{displayResourceType(`script.${item.language || 'script'}`)}</Badge>
                <Badge color={item.scope === 'global' ? 'violet' : 'blue'}>{scopeUiLabel(item.scope)}</Badge>
                {isCuratedScope(item.scope, item.support_tier) ? <Badge color="teal">Curated</Badge> : null}
              </Group>
              <ScriptDetailMeta item={item} />
            </Stack>
          </Group>

          {isLoading ? (
            <Group>
              <Loader size="sm" />
              <Text>Loading script…</Text>
            </Group>
          ) : isError ? (
            <Text c="red">Failed to load script.</Text>
          ) : detail ? (
            <Stack gap="sm">
              {detail.description ? (
                <Text size="sm" c="dimmed">
                  {detail.description}
                </Text>
              ) : null}
              <PreviewBlock label="Body" value={detail.body} />
            </Stack>
          ) : (
            <Text c="dimmed">Preview unavailable</Text>
          )}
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
            background: 'var(--mantine-color-white)',
            borderTop: '1px solid var(--mantine-color-gray-4)',
            marginTop: 12
          }}
        >
          <Text size="sm" c="dimmed">
            Status: ready
          </Text>
          <Button onClick={onAdd} data-testid="add-script-to-policy">
            Add script →
          </Button>
        </Group>
      </Paper>
    </Stack>
  )
}

export default function SoftwareLibraryPicker({
  opened,
  onClose,
  onAddSoftware,
  onAddScript,
  onAddTemplate,
  selectedResource
}: Props) {
  const [activeTab, setActiveTab] = useState<'create' | 'software' | 'scripts'>('create')
  const [softwareSearch, setSoftwareSearch] = useState('')
  const [scriptSearch, setScriptSearch] = useState('')
  const [debouncedSoftwareSearch] = useDebouncedValue(softwareSearch, 350)
  const [debouncedScriptSearch] = useDebouncedValue(scriptSearch, 350)
  const [softwareLimit] = useState(50)
  const [softwareOffset, setSoftwareOffset] = useState(0)
  const [scriptLimit] = useState(50)
  const [scriptOffset, setScriptOffset] = useState(0)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [selectedScriptId, setSelectedScriptId] = useState<string | null>(null)
  const [ensure, setEnsure] = useState<'present' | 'absent'>('present')
  const [applyModalOpen, setApplyModalOpen] = useState(false)
  const [applyMode, setApplyMode] = useState<ScriptApplyMode>('create')

  const {
    data: listData,
    isLoading: listLoading,
    isError: listIsError,
    error: listError
  } = useQuery({
    queryKey: ['software-library-picker', debouncedSoftwareSearch, softwareLimit, softwareOffset],
    queryFn: async () => {
      const session = loadSession()
      const queries: Promise<{ items: SoftwareLibraryListItem[] }>[] = [
        api.listGlobalSoftwareLibrary({ q: debouncedSoftwareSearch, limit: softwareLimit, offset: softwareOffset })
      ]
      if (session?.tenantId) {
        queries.unshift(
          api.listTenantSoftwareLibrary({ q: debouncedSoftwareSearch, limit: softwareLimit, offset: softwareOffset })
        )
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

  const {
    data: scriptListData,
    isLoading: scriptLoading,
    isError: scriptIsError,
    error: scriptError
  } = useQuery({
    queryKey: ['script-library-picker', debouncedScriptSearch, scriptLimit, scriptOffset],
    queryFn: async () => {
      const resp = await api.listScriptLibraryItems({
        q: debouncedScriptSearch,
        limit: scriptLimit,
        offset: scriptOffset,
        include_inactive: true
      })
      const items = resp?.items || []
      return items.filter((item: ScriptLibraryListItem) => (item.language || '').toLowerCase() === 'powershell')
    },
    staleTime: 30_000
  })

  const items = useMemo(() => listData || [], [listData])
  const scriptItems = useMemo(() => scriptListData || [], [scriptListData])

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

  useEffect(() => {
    if (!scriptItems.length) {
      setSelectedScriptId(null)
      return
    }
    if (selectedScriptId && scriptItems.some((item) => item.id === selectedScriptId)) {
      return
    }
    setSelectedScriptId(scriptItems[0]?.id ?? null)
  }, [scriptItems, selectedScriptId])

  const selectedItem = useMemo(() => items.find((i) => i.id === selectedId) || null, [items, selectedId])
  const selectedScript = useMemo(
    () => scriptItems.find((i) => i.id === selectedScriptId) || null,
    [scriptItems, selectedScriptId]
  )

  const {
    data: detailResp,
    isLoading: detailLoading,
    isError: detailError
  } = useQuery({
    queryKey: ['software-library-picker-detail', selectedItem?.id, selectedItem?.source],
    queryFn: () => api.getSoftwareLibraryItem(selectedItem!.id, selectedItem?.source),
    enabled: !!selectedItem
  })

  const {
    data: scriptDetailResp,
    isLoading: scriptDetailLoading,
    isError: scriptDetailError
  } = useQuery({
    queryKey: ['script-library-picker-detail', selectedScript?.id],
    queryFn: () => api.getScriptLibraryItem(selectedScript!.id),
    enabled: !!selectedScript
  })

  useEffect(() => {
    setEnsure('present')
  }, [selectedId])

  useEffect(() => {
    if (!opened) {
      setApplyModalOpen(false)
    }
  }, [opened])

  const detail = detailResp?.item
  const scriptDetail = scriptDetailResp?.item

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

  const handleAddSoftware = () => {
    if (!selectedItem) return
    onAddSoftware({ id: selectedItem.id, ensure })
  }

  const handleAddScript = () => {
    if (!selectedScript) return
    setApplyMode('create')
    setApplyModalOpen(true)
  }

  const confirmApplyMode = () => {
    if (!selectedScript) return
    onAddScript({ scriptItem: selectedScript, applyMode })
    setApplyModalOpen(false)
    onClose()
  }

  const canAttachToWinget = selectedResource?.type === 'winget.package'
  const canAttachToScript = selectedResource?.type === 'script.powershell'

  const applyDescriptions = {
    create: 'Adds a new PowerShell script resource with this name prefilled.',
    attach_detect: canAttachToScript
      ? `Attach as Detect ref to the selected script (${selectedResource?.resource_id}).`
      : 'Attach as Detect ref. Creates a new script resource if none is selected.',
    attach_remediate: canAttachToScript
      ? `Attach as Remediate ref to the selected script (${selectedResource?.resource_id}).`
      : 'Attach as Remediate ref. Creates a new script resource if none is selected.',
    attach_pre_install: canAttachToWinget
      ? `Attach as Pre-install hook on the selected package (${selectedResource?.resource_id}).`
      : 'Select a WinGet Package resource to enable this option.',
    attach_post_install: canAttachToWinget
      ? `Attach as Post-install hook on the selected package (${selectedResource?.resource_id}).`
      : 'Select a WinGet Package resource to enable this option.'
  }

  return (
    <>
      <Modal opened={opened} onClose={onClose} title="Add item to policy" size="xl" padding="lg">
        <Stack gap="md">
          <Tabs
            value={activeTab}
            onChange={(value) => {
              setActiveTab(value as 'create' | 'software' | 'scripts')
              setSoftwareOffset(0)
              setScriptOffset(0)
            }}
          >
            <Tabs.List>
              <Tabs.Tab value="create">Create new</Tabs.Tab>
              <Tabs.Tab value="software">Software</Tabs.Tab>
              <Tabs.Tab value="scripts">Scripts</Tabs.Tab>
            </Tabs.List>

            <Tabs.Panel value="create" pt="md">
              <Stack gap="md">
                <Text size="sm" c="dimmed">
                  Start quickly with a template, then finish configuration in the details panel.
                </Text>
                <Text size="sm" fw={600}>
                  Core templates
                </Text>
                <Group grow align="stretch">
                  <Paper withBorder radius="md" p="md">
                    <Stack gap="xs">
                      <Badge variant="light">WinGet package</Badge>
                      <Text size="sm" c="dimmed">
                        Add a package install/removal resource.
                      </Text>
                      <Button
                        onClick={() => {
                          onAddTemplate?.('winget.package')
                          onClose()
                        }}
                        disabled={!onAddTemplate}
                      >
                        Add WinGet package
                      </Button>
                    </Stack>
                  </Paper>
                  <Paper withBorder radius="md" p="md">
                    <Stack gap="xs">
                      <Badge variant="light">PowerShell script</Badge>
                      <Text size="sm" c="dimmed">
                        Add a script resource with detect/remediate fields.
                      </Text>
                      <Button
                        onClick={() => {
                          onAddTemplate?.('script.powershell')
                          onClose()
                        }}
                        disabled={!onAddTemplate}
                      >
                        Add script
                      </Button>
                    </Stack>
                  </Paper>
                  <Paper withBorder radius="md" p="md">
                    <Stack gap="xs">
                      <Badge variant="light">Registry DWORD</Badge>
                      <Text size="sm" c="dimmed">
                        Add a registry value enforcement resource.
                      </Text>
                      <Button
                        onClick={() => {
                          onAddTemplate?.('registry.dword')
                          onClose()
                        }}
                        disabled={!onAddTemplate}
                      >
                        Add registry item
                      </Button>
                    </Stack>
                  </Paper>
                </Group>
                <Text size="sm" fw={600}>
                  Windows compliance templates
                </Text>
                <Group grow align="stretch">
                  <Paper withBorder radius="md" p="md">
                    <Stack gap="xs">
                      <Badge variant="light">Firewall profile</Badge>
                      <Text size="sm" c="dimmed">
                        Enforce domain/private/public firewall profile enabled state.
                      </Text>
                      <Button
                        onClick={() => {
                          onAddTemplate?.('windows.firewall.profile')
                          onClose()
                        }}
                        disabled={!onAddTemplate}
                      >
                        Add firewall profile
                      </Button>
                    </Stack>
                  </Paper>
                  <Paper withBorder radius="md" p="md">
                    <Stack gap="xs">
                      <Badge variant="light">User rights assignment</Badge>
                      <Text size="sm" c="dimmed">
                        Manage privilege rights (e.g., deny RDP/local logon rights).
                      </Text>
                      <Button
                        onClick={() => {
                          onAddTemplate?.('windows.user_rights_assignment')
                          onClose()
                        }}
                        disabled={!onAddTemplate}
                      >
                        Add user rights assignment
                      </Button>
                    </Stack>
                  </Paper>
                </Group>
              </Stack>
            </Tabs.Panel>

            <Tabs.Panel value="software" pt="md">
              <Group align="stretch" gap="lg" wrap="nowrap">
                <SoftwareListPane
                  items={items}
                  isLoading={listLoading}
                  isError={listIsError}
                  error={listError}
                  selectedId={selectedId}
                  onSelect={(id) => setSelectedId(id)}
                  search={softwareSearch}
                  onSearchChange={(value) => {
                    setSoftwareSearch(value)
                    setSoftwareOffset(0)
                  }}
                  canPrev={softwareOffset > 0}
                  canNext={items.length >= softwareLimit}
                  onPrev={() => setSoftwareOffset((value) => Math.max(0, value - softwareLimit))}
                  onNext={() => setSoftwareOffset((value) => value + softwareLimit)}
                />
                <SoftwareDetailPane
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
                  onAdd={handleAddSoftware}
                  status={{ message: status.message, disabled: status.disabled || !ensureAbsentAllowed || !selectedItem }}
                />
              </Group>
            </Tabs.Panel>

            <Tabs.Panel value="scripts" pt="md">
              <Group align="stretch" gap="lg" wrap="nowrap">
                <ScriptListPane
                  items={scriptItems}
                  isLoading={scriptLoading}
                  isError={scriptIsError}
                  error={scriptError}
                  selectedId={selectedScriptId}
                  onSelect={(id) => setSelectedScriptId(id)}
                  search={scriptSearch}
                  onSearchChange={(value) => {
                    setScriptSearch(value)
                    setScriptOffset(0)
                  }}
                  canPrev={scriptOffset > 0}
                  canNext={scriptItems.length >= scriptLimit}
                  onPrev={() => setScriptOffset((value) => Math.max(0, value - scriptLimit))}
                  onNext={() => setScriptOffset((value) => value + scriptLimit)}
                />
                <ScriptDetailPane
                  item={selectedScript}
                  detail={scriptDetail}
                  isLoading={scriptDetailLoading}
                  isError={scriptDetailError}
                  onAdd={handleAddScript}
                />
              </Group>
            </Tabs.Panel>
          </Tabs>
        </Stack>
      </Modal>

      <Modal
        opened={applyModalOpen}
        onClose={() => setApplyModalOpen(false)}
        title="Apply script to policy"
        size="lg"
        padding="lg"
        centered
      >
        <Stack gap="sm">
          <Text size="sm" c="dimmed">
            Choose how to apply <b>{selectedScript?.name || 'this script'}</b>.
          </Text>
          <Radio.Group value={applyMode} onChange={(value) => setApplyMode(value as ScriptApplyMode)}>
            <Stack gap="sm">
              <Box>
                <Radio value="create" label="Create new PowerShell script resource" />
                <Text size="xs" c="dimmed" ml={28}>
                  {applyDescriptions.create}
                </Text>
              </Box>
              <Box>
                <Radio value="attach_detect" label="Attach as Detect ref" />
                <Text size="xs" c="dimmed" ml={28}>
                  {applyDescriptions.attach_detect}
                </Text>
              </Box>
              <Box>
                <Radio value="attach_remediate" label="Attach as Remediate ref" />
                <Text size="xs" c="dimmed" ml={28}>
                  {applyDescriptions.attach_remediate}
                </Text>
              </Box>
              <Box>
                <Radio value="attach_pre_install" label="Attach as Pre-install hook" disabled={!canAttachToWinget} />
                <Text size="xs" c={canAttachToWinget ? 'dimmed' : 'red'} ml={28}>
                  {applyDescriptions.attach_pre_install}
                </Text>
              </Box>
              <Box>
                <Radio value="attach_post_install" label="Attach as Post-install hook" disabled={!canAttachToWinget} />
                <Text size="xs" c={canAttachToWinget ? 'dimmed' : 'red'} ml={28}>
                  {applyDescriptions.attach_post_install}
                </Text>
              </Box>
            </Stack>
          </Radio.Group>
          <Group justify="flex-end" mt="sm">
            <Button variant="default" onClick={() => setApplyModalOpen(false)}>
              Cancel
            </Button>
            <Button onClick={confirmApplyMode} disabled={!selectedScript}>
              Apply
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  )
}
