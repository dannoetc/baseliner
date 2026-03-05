import { useEffect, useMemo, useState } from 'react'
import {
  ActionIcon,
  Badge,
  Button,
  Card,
  Divider,
  Group,
  Modal,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { IconArrowDown, IconArrowUp, IconPlus, IconTrash } from '@tabler/icons-react'
import { type RemediationActionSpec } from '../../lib/api'

type ActionDraft = {
  id: string
  action_type: 'script' | 'api' | 'command'
  title: string
  enabled: boolean
  timeout_seconds: string
  script_id: string
  params: KeyValue[]
  api_action: string
  api_params: KeyValue[]
  command_type: string
  command_payload: KeyValue[]
}

type KeyValue = {
  id: string
  key: string
  value: string
}

type Option = {
  value: string
  label: string
}

type Props = {
  opened: boolean
  title: string
  description?: string
  initialActions?: RemediationActionSpec[]
  scriptOptions?: Option[]
  agentReleaseOptions?: Array<{
    id: string
    version: string
    channel: string
    installer_kind: string
    artifact_storage_key: string
    sha256: string
  }>
  saving?: boolean
  onClose: () => void
  onSave: (actions: RemediationActionSpec[]) => void | Promise<void>
}

const API_ACTION_OPTIONS: Option[] = [
  { value: 'device.tag_upsert', label: 'device.tag_upsert' },
  { value: 'device.request_run', label: 'device.request_run' },
  { value: 'incident.annotate', label: 'incident.annotate' },
]

const COMMAND_TYPE_OPTIONS: Option[] = [
  { value: 'one_off', label: 'one_off' },
  { value: 'trigger_run', label: 'trigger_run' },
  { value: 'run_library_script', label: 'run_library_script' },
  { value: 'agent_update', label: 'agent_update' },
]

function uid(prefix: string): string {
  return `${prefix}-${Math.random().toString(36).slice(2, 10)}`
}

function parseValue(value: string): unknown {
  const trimmed = value.trim()
  if (!trimmed) return ''
  if (trimmed === 'true') return true
  if (trimmed === 'false') return false
  if (trimmed === 'null') return null
  if (/^-?\d+(\.\d+)?$/.test(trimmed)) return Number(trimmed)
  if (
    (trimmed.startsWith('{') && trimmed.endsWith('}')) ||
    (trimmed.startsWith('[') && trimmed.endsWith(']'))
  ) {
    try {
      return JSON.parse(trimmed)
    } catch {
      return value
    }
  }
  return value
}

function objectToEntries(value?: Record<string, unknown> | null): KeyValue[] {
  const obj = value && typeof value === 'object' ? value : {}
  const items = Object.entries(obj as Record<string, unknown>).map(([key, raw]) => ({
    id: uid('kv'),
    key,
    value:
      typeof raw === 'string'
        ? raw
        : raw == null
        ? 'null'
        : typeof raw === 'object'
        ? JSON.stringify(raw)
        : String(raw),
  }))
  return items.length ? items : [{ id: uid('kv'), key: '', value: '' }]
}

function entriesToObject(entries: KeyValue[]): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const row of entries) {
    const key = row.key.trim()
    if (!key) continue
    out[key] = parseValue(row.value)
  }
  return out
}

function draftToSpec(draft: ActionDraft): RemediationActionSpec {
  const base: RemediationActionSpec = {
    action_type: draft.action_type,
    title: draft.title.trim() || undefined,
    enabled: draft.enabled,
  }

  const timeoutText = draft.timeout_seconds.trim()
  if (timeoutText) {
    const parsed = Number(timeoutText)
    if (!Number.isNaN(parsed) && parsed > 0) {
      base.timeout_seconds = Math.round(parsed)
    }
  }

  if (draft.action_type === 'script') {
    base.script_id = draft.script_id.trim() || undefined
    base.params = entriesToObject(draft.params)
    return base
  }
  if (draft.action_type === 'api') {
    base.api_action = draft.api_action.trim() || undefined
    base.api_params = entriesToObject(draft.api_params)
    return base
  }

  base.command_type = draft.command_type.trim() || 'one_off'
  base.command_payload = entriesToObject(draft.command_payload)
  return base
}

function specToDraft(spec: RemediationActionSpec, index: number): ActionDraft {
  return {
    id: uid('action'),
    action_type: spec.action_type,
    title: String(spec.title || ''),
    enabled: spec.enabled ?? true,
    timeout_seconds:
      spec.timeout_seconds == null || Number.isNaN(Number(spec.timeout_seconds))
        ? ''
        : String(spec.timeout_seconds),
    script_id: String(spec.script_id || ''),
    params: objectToEntries(spec.params || {}),
    api_action: String(spec.api_action || ''),
    api_params: objectToEntries(spec.api_params || {}),
    command_type: String(spec.command_type || 'one_off'),
    command_payload: objectToEntries(spec.command_payload || {}),
  }
}

function emptyDraft(actionType: ActionDraft['action_type']): ActionDraft {
  const base: ActionDraft = {
    id: uid('action'),
    action_type: actionType,
    title: '',
    enabled: true,
    timeout_seconds: '',
    script_id: '',
    params: [{ id: uid('kv'), key: '', value: '' }],
    api_action: 'device.tag_upsert',
    api_params: [{ id: uid('kv'), key: 'tags', value: '{"ops.remediation":"pending"}' }],
    command_type: 'one_off',
    command_payload: [{ id: uid('kv'), key: 'op', value: 'preflight_summary' }],
  }
  if (actionType === 'script') {
    base.title = 'Script remediation'
    return base
  }
  if (actionType === 'api') {
    base.title = 'API remediation action'
    return base
  }
  base.title = 'Command remediation action'
  return base
}

function actionChipColor(type: ActionDraft['action_type']): string {
  if (type === 'script') return 'blue'
  if (type === 'api') return 'violet'
  return 'teal'
}

function actionLabel(draft: ActionDraft, index: number): string {
  const title = draft.title.trim()
  if (title) return title
  if (draft.action_type === 'script') return `Script action ${index + 1}`
  if (draft.action_type === 'api') return `API action ${index + 1}`
  return `Command action ${index + 1}`
}

function KeyValueEditor({
  label,
  rows,
  onChange,
}: {
  label: string
  rows: KeyValue[]
  onChange: (next: KeyValue[]) => void
}) {
  return (
    <Stack gap={6}>
      <Group justify="space-between" align="center">
        <Text size="sm" fw={600}>
          {label}
        </Text>
        <Button
          size="compact-xs"
          variant="light"
          leftSection={<IconPlus size={12} />}
          onClick={() => onChange([...rows, { id: uid('kv'), key: '', value: '' }])}
        >
          Add row
        </Button>
      </Group>
      <Stack gap={6}>
        {rows.map((row) => (
          <Group key={row.id} align="flex-end" wrap="nowrap">
            <TextInput
              label="Key"
              placeholder="key"
              value={row.key}
              onChange={(event) =>
                onChange(
                  rows.map((item) =>
                    item.id === row.id ? { ...item, key: event.currentTarget.value } : item
                  )
                )
              }
              style={{ flex: 1 }}
            />
            <TextInput
              label="Value"
              placeholder="value"
              value={row.value}
              onChange={(event) =>
                onChange(
                  rows.map((item) =>
                    item.id === row.id ? { ...item, value: event.currentTarget.value } : item
                  )
                )
              }
              style={{ flex: 1 }}
            />
            <ActionIcon
              color="red"
              variant="subtle"
              onClick={() => onChange(rows.filter((item) => item.id !== row.id))}
              title="Remove row"
              aria-label="Remove payload row"
            >
              <IconTrash size={14} />
            </ActionIcon>
          </Group>
        ))}
      </Stack>
    </Stack>
  )
}

export default function RemediationActionBuilderModal({
  opened,
  title,
  description,
  initialActions = [],
  scriptOptions = [],
  agentReleaseOptions = [],
  saving = false,
  onClose,
  onSave,
}: Props) {
  const [actions, setActions] = useState<ActionDraft[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [error, setError] = useState<string>('')

  useEffect(() => {
    if (!opened) return
    const seeded = (initialActions || []).length
      ? (initialActions || []).map((action, index) => specToDraft(action, index))
      : [emptyDraft('command')]
    setActions(seeded)
    setSelectedId(seeded[0]?.id || null)
    setError('')
  }, [opened, initialActions])

  const selectedAction = useMemo(
    () => actions.find((item) => item.id === selectedId) || actions[0] || null,
    [actions, selectedId]
  )

  const updateCommandPayloadValue = (key: string, value: string) => {
    if (!selectedAction || selectedAction.action_type !== 'command') return
    const rows = selectedAction.command_payload || []
    const existing = rows.find((row) => row.key.trim() === key)
    if (existing) {
      updateSelected({
        command_payload: rows.map((row) =>
          row.id === existing.id ? { ...row, value } : row
        ),
      })
      return
    }
    updateSelected({
      command_payload: [...rows, { id: uid('kv'), key, value }],
    })
  }

  const updateSelected = (patch: Partial<ActionDraft>) => {
    if (!selectedAction) return
    setActions((current) =>
      current.map((item) => (item.id === selectedAction.id ? { ...item, ...patch } : item))
    )
  }

  const moveAction = (id: string, direction: -1 | 1) => {
    setActions((current) => {
      const index = current.findIndex((item) => item.id === id)
      if (index < 0) return current
      const nextIndex = index + direction
      if (nextIndex < 0 || nextIndex >= current.length) return current
      const next = [...current]
      const [item] = next.splice(index, 1)
      next.splice(nextIndex, 0, item)
      return next
    })
  }

  const removeAction = (id: string) => {
    setActions((current) => {
      const next = current.filter((item) => item.id !== id)
      if (!next.length) {
        const fallback = emptyDraft('command')
        setSelectedId(fallback.id)
        return [fallback]
      }
      if (selectedId === id) {
        setSelectedId(next[0]?.id || null)
      }
      return next
    })
  }

  const addAction = (type: ActionDraft['action_type']) => {
    const next = emptyDraft(type)
    setActions((current) => [...current, next])
    setSelectedId(next.id)
  }

  const submit = async () => {
    if (!actions.length) {
      setError('At least one remediation action is required.')
      return
    }
    const specs = actions.map((item) => draftToSpec(item))
    const invalidScript = specs.find(
      (item) => item.action_type === 'script' && !String(item.script_id || '').trim()
    )
    if (invalidScript) {
      setError('Every script action must reference a script.')
      return
    }
    const invalidApi = specs.find(
      (item) => item.action_type === 'api' && !String(item.api_action || '').trim()
    )
    if (invalidApi) {
      setError('Every API action must include an api_action.')
      return
    }
    setError('')
    await onSave(specs)
  }

  return (
    <Modal opened={opened} onClose={onClose} title={title} size="88rem" centered>
      <Stack gap="md">
        {description ? (
          <Text size="sm" c="dimmed">
            {description}
          </Text>
        ) : null}
        {error ? (
          <Paper withBorder p="sm" radius="md" style={{ borderColor: 'var(--mantine-color-red-4)' }}>
            <Text size="sm" c="red.7">
              {error}
            </Text>
          </Paper>
        ) : null}

        <SimpleGrid cols={{ base: 1, lg: 3 }} spacing="md">
          <Card withBorder radius="md" style={{ minHeight: 460 }}>
            <Stack gap="sm">
              <Group justify="space-between" align="center">
                <Title order={5}>Action Sequence</Title>
                <Badge variant="light">{actions.length}</Badge>
              </Group>
              <Group gap={6} wrap="wrap">
                <Button size="compact-xs" variant="light" onClick={() => addAction('script')}>
                  + Script
                </Button>
                <Button size="compact-xs" variant="light" onClick={() => addAction('api')}>
                  + API
                </Button>
                <Button size="compact-xs" variant="light" onClick={() => addAction('command')}>
                  + Command
                </Button>
              </Group>
              <Divider />
              <Stack gap="xs">
                {actions.map((action, index) => {
                  const selected = selectedAction?.id === action.id
                  return (
                    <Paper
                      key={action.id}
                      withBorder
                      p="xs"
                      radius="md"
                      onClick={() => setSelectedId(action.id)}
                      style={{
                        cursor: 'pointer',
                        borderColor: selected ? 'var(--mantine-color-olive-5)' : undefined,
                        background: selected ? 'var(--mantine-color-olive-0)' : undefined,
                      }}
                    >
                      <Group justify="space-between" align="flex-start" wrap="nowrap">
                        <Stack gap={2} style={{ minWidth: 0 }}>
                          <Group gap={6}>
                            <Badge size="xs" variant="light" color={actionChipColor(action.action_type)}>
                              {action.action_type}
                            </Badge>
                            {action.enabled ? (
                              <Badge size="xs" variant="light" color="green">
                                enabled
                              </Badge>
                            ) : (
                              <Badge size="xs" variant="light" color="gray">
                                disabled
                              </Badge>
                            )}
                          </Group>
                          <Text fw={600} size="sm">
                            {actionLabel(action, index)}
                          </Text>
                        </Stack>
                        <Group gap={4} wrap="nowrap">
                          <ActionIcon
                            size="sm"
                            variant="subtle"
                            onClick={(event) => {
                              event.stopPropagation()
                              moveAction(action.id, -1)
                            }}
                            aria-label="Move action up"
                          >
                            <IconArrowUp size={14} />
                          </ActionIcon>
                          <ActionIcon
                            size="sm"
                            variant="subtle"
                            onClick={(event) => {
                              event.stopPropagation()
                              moveAction(action.id, 1)
                            }}
                            aria-label="Move action down"
                          >
                            <IconArrowDown size={14} />
                          </ActionIcon>
                          <ActionIcon
                            size="sm"
                            color="red"
                            variant="subtle"
                            onClick={(event) => {
                              event.stopPropagation()
                              removeAction(action.id)
                            }}
                            aria-label="Remove action"
                          >
                            <IconTrash size={14} />
                          </ActionIcon>
                        </Group>
                      </Group>
                    </Paper>
                  )
                })}
              </Stack>
            </Stack>
          </Card>

          <Card withBorder radius="md" style={{ minHeight: 460, gridColumn: 'span 2' }}>
            {selectedAction ? (
              <Stack gap="sm">
                <Group justify="space-between" align="center">
                  <Title order={5}>Action Editor</Title>
                  <Badge variant="light" color={actionChipColor(selectedAction.action_type)}>
                    {selectedAction.action_type}
                  </Badge>
                </Group>
                <Group grow>
                  <TextInput
                    label="Title"
                    placeholder="Action title"
                    value={selectedAction.title}
                    onChange={(event) => updateSelected({ title: event.currentTarget.value })}
                  />
                  <TextInput
                    label="Timeout (seconds)"
                    placeholder="optional"
                    value={selectedAction.timeout_seconds}
                    onChange={(event) => updateSelected({ timeout_seconds: event.currentTarget.value })}
                  />
                </Group>
                <Group grow>
                  <Select
                    label="Action type"
                    data={[
                      { value: 'script', label: 'script' },
                      { value: 'api', label: 'api' },
                      { value: 'command', label: 'command' },
                    ]}
                    value={selectedAction.action_type}
                    onChange={(value) => {
                      const next = (value as ActionDraft['action_type']) || selectedAction.action_type
                      updateSelected({ action_type: next })
                    }}
                  />
                  <Switch
                    label="Enabled"
                    checked={selectedAction.enabled}
                    onChange={(event) => updateSelected({ enabled: event.currentTarget.checked })}
                    mt={28}
                  />
                </Group>

                {selectedAction.action_type === 'script' ? (
                  <>
                    <Select
                      label="Script"
                      placeholder={scriptOptions.length ? 'Select script' : 'No scripts available'}
                      data={scriptOptions}
                      searchable
                      clearable
                      value={selectedAction.script_id || null}
                      onChange={(value) => updateSelected({ script_id: value || '' })}
                    />
                    <KeyValueEditor
                      label="Parameters"
                      rows={selectedAction.params}
                      onChange={(rows) => updateSelected({ params: rows })}
                    />
                  </>
                ) : null}

                {selectedAction.action_type === 'api' ? (
                  <>
                    <Select
                      label="API action"
                      data={API_ACTION_OPTIONS}
                      value={selectedAction.api_action || null}
                      onChange={(value) => updateSelected({ api_action: value || '' })}
                      searchable
                    />
                    <KeyValueEditor
                      label="API params"
                      rows={selectedAction.api_params}
                      onChange={(rows) => updateSelected({ api_params: rows })}
                    />
                  </>
                ) : null}

                {selectedAction.action_type === 'command' ? (
                  <>
                    <Select
                      label="Command type"
                      data={COMMAND_TYPE_OPTIONS}
                      value={selectedAction.command_type || 'one_off'}
                      onChange={(value) => updateSelected({ command_type: value || 'one_off' })}
                    />
                    {(selectedAction.command_type || 'one_off') === 'agent_update' ? (
                      <Stack gap="xs">
                        <Text size="sm" fw={600}>Agent update payload</Text>
                        <Text size="xs" c="dimmed">
                          Choose a release to auto-fill version, download URL, and SHA256.
                        </Text>
                        <Select
                          label="Release"
                          placeholder={
                            agentReleaseOptions.length
                              ? 'Select release'
                              : 'No releases available'
                          }
                          data={agentReleaseOptions.map((release) => ({
                            value: release.id,
                            label: `${release.version} • ${release.channel} • ${release.installer_kind}`,
                          }))}
                          onChange={(value) => {
                            const release = agentReleaseOptions.find((row) => row.id === value)
                            if (!release) return
                            updateCommandPayloadValue('version', release.version)
                            updateCommandPayloadValue('download_url', release.artifact_storage_key)
                            updateCommandPayloadValue('sha256', release.sha256)
                            updateCommandPayloadValue('installer_kind', release.installer_kind)
                            updateCommandPayloadValue('install_args', '[]')
                            updateCommandPayloadValue('timeout_seconds', '900')
                          }}
                          searchable
                        />
                      </Stack>
                    ) : null}
                    <KeyValueEditor
                      label="Command payload"
                      rows={selectedAction.command_payload}
                      onChange={(rows) => updateSelected({ command_payload: rows })}
                    />
                  </>
                ) : null}
              </Stack>
            ) : (
              <Text size="sm" c="dimmed">
                Select an action to edit.
              </Text>
            )}
          </Card>
        </SimpleGrid>

        <Group justify="space-between">
          <Text size="xs" c="dimmed">
            Action order is execution order.
          </Text>
          <Group>
            <Button variant="default" onClick={onClose} disabled={saving}>
              Cancel
            </Button>
            <Button onClick={submit} loading={saving}>
              Save actions
            </Button>
          </Group>
        </Group>
      </Stack>
    </Modal>
  )
}
