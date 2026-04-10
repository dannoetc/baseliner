import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Badge,
  Button,
  Card,
  Divider,
  Group,
  Loader,
  Modal,
  ScrollArea,
  SimpleGrid,
  Spoiler,
  Stack,
  Switch,
  Tabs,
  Text,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'

import {
  getDeviceCommand,
  listDeviceCommandEvents,
  type DeviceCommandEventRecord,
} from '../../lib/adminApi'
import {
  buildCommandPhaseSteps,
  commandPhaseLabel,
  currentPhaseSummary,
  normalizeCommandPhase,
} from '../../lib/commandProgress'
import classes from './CommandExecutionModal.module.css'
import modalClasses from '../../styles/modalChrome.module.css'

type Props = {
  opened: boolean
  onClose: () => void
  tenantId: string | null
  commandId: string | null
  deviceLabel?: string | null
  sourceLabel?: string | null
  actionLoading?: string | null
  onRetry: (commandId: string) => Promise<void>
  onCancel: (commandId: string) => Promise<void>
}

type ParsedCommandOutput = {
  exit_code?: number | string
  stdout?: string
  stdout_tail?: string
  stdout_truncated?: boolean
  stderr?: string
  stderr_tail?: string
  stderr_truncated?: boolean
  engine?: string
  download_url?: string
  sha256?: string
  cached_path?: string
  install_args?: unknown
  update_transcript_path?: string
  installer_transcript_path?: string
  [key: string]: unknown
}

type AgentUpdateEvidence = {
  cachedPath: string | null
  downloadUrl: string | null
  sha256: string | null
  installArgs: string[]
  transcriptPath: string | null
  installerTranscriptPath: string | null
  failureTail: string[]
  stdoutTail: string[]
  readableStderr: string
  outputLikelyTruncated: boolean
}

const ACTIVE_STATUSES = new Set(['pending', 'leased', 'running', 'in_progress'])
const TERMINAL_STATUSES = new Set(['succeeded', 'failed', 'canceled', 'expired'])
const ANSI_RE = /\u001b\[[0-9;]*[A-Za-z]/g
const SPINNER_LINE_RE = /^\s*[-\\|/]\s*$/
const PROGRESS_HINT_RE = /MB\s*\/\s*MB|KB\s*\/\s*MB|KB\s*\/\s*KB/i
const BLOCK_CHARS_RE = /[█▓▒░]+/
const GARBLED_BLOCK_RE = /(?:Γû[êÆ]){3,}/i

function statusColor(status?: string | null) {
  const s = String(status ?? '').toLowerCase()
  if (['succeeded', 'success', 'ok'].includes(s)) return 'olive'
  if (['pending', 'leased', 'running', 'in_progress', 'executing'].includes(s)) return 'blue'
  if (['failed', 'error', 'expired', 'canceled', 'stalled'].includes(s)) return 'red'
  if (['warning'].includes(s)) return 'orange'
  return 'gray'
}

function phaseColor(phase?: string | null) {
  const s = String(phase ?? '').toLowerCase()
  if (s === 'watchdog') return 'red'
  if (s === 'transport' || s === 'upload' || s === 'complete') return 'cyan'
  if (s === 'lease') return 'blue'
  if (s === 'enqueue') return 'gray'
  return 'olive'
}

function levelToneClass(level?: string | null): string {
  const s = String(level ?? '').toLowerCase()
  if (['error', 'failed', 'fatal'].includes(s)) return classes.timelineRowError
  if (['warn', 'warning'].includes(s)) return classes.timelineRowWarn
  if (['info', 'debug'].includes(s)) return classes.timelineRowInfo
  return classes.timelineRowNeutral
}

function statusLabel(status?: string | null) {
  return String(status ?? 'unknown').replace(/_/g, ' ').toUpperCase()
}

function formatLocal(value?: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString()
}

function formatRelative(value?: string | null): string {
  if (!value) return '—'
  const ts = new Date(value).getTime()
  if (Number.isNaN(ts)) return '—'
  const deltaSec = Math.max(0, Math.round((Date.now() - ts) / 1000))
  if (deltaSec < 60) return `${deltaSec}s ago`
  const mins = Math.floor(deltaSec / 60)
  if (mins < 60) return `${mins}m ago`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours}h ago`
  return `${Math.floor(hours / 24)}d ago`
}

function durationLabel(start?: string | null, end?: string | null): string {
  if (!start) return '—'
  const startTs = new Date(start).getTime()
  const endTs = end ? new Date(end).getTime() : Date.now()
  if (Number.isNaN(startTs) || Number.isNaN(endTs) || endTs < startTs) return '—'
  const seconds = Math.round((endTs - startTs) / 1000)
  return `${seconds}s`
}

function leaseLabel(leaseExpiresAt?: string | null): string {
  if (!leaseExpiresAt) return 'No lease expiry'
  const leaseTs = new Date(leaseExpiresAt).getTime()
  if (Number.isNaN(leaseTs)) return 'Lease expiry unknown'
  const seconds = Math.round((leaseTs - Date.now()) / 1000)
  if (seconds >= 0) return `${seconds}s remaining`
  return `expired ${Math.abs(seconds)}s ago`
}

function isActiveStatus(status?: string | null): boolean {
  return ACTIVE_STATUSES.has(String(status ?? '').toLowerCase())
}

function isTerminalStatus(status?: string | null): boolean {
  return TERMINAL_STATUSES.has(String(status ?? '').toLowerCase())
}

function parseCommandOutput(raw?: string | null): ParsedCommandOutput | null {
  const trimmed = String(raw ?? '').trim()
  if (!trimmed) return null
  try {
    const parsed = JSON.parse(trimmed)
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      return parsed as ParsedCommandOutput
    }
  } catch {
    return null
  }
  return null
}

function decodeCliXmlEscapes(value: string): string {
  return value
    .replace(/_x([0-9A-Fa-f]{4})_/g, (_, hex: string) => {
      const code = Number.parseInt(hex, 16)
      return Number.isNaN(code) ? '' : String.fromCharCode(code)
    })
    .replace(ANSI_RE, '')
}

function stripWingetProgressNoise(text?: string | null): string {
  const raw = String(text ?? '')
  if (!raw) return ''

  const lines = raw.replace(ANSI_RE, '').split(/\r?\n/g)
  const cleaned: string[] = []
  for (const entry of lines) {
    const line = entry.replace(/\s+$/g, '')
    if (!line) {
      cleaned.push('')
      continue
    }
    if (SPINNER_LINE_RE.test(line)) continue
    if (PROGRESS_HINT_RE.test(line) && (BLOCK_CHARS_RE.test(line) || GARBLED_BLOCK_RE.test(line))) {
      continue
    }
    if ((BLOCK_CHARS_RE.test(line) || GARBLED_BLOCK_RE.test(line)) && line.length > 40) {
      continue
    }
    cleaned.push(line)
  }

  const collapsed: string[] = []
  for (const line of cleaned) {
    if (line === '' && collapsed.at(-1) === '') continue
    collapsed.push(line)
  }
  return collapsed.join('\n').trim()
}

function extractReadableLog(text?: string | null): string {
  const raw = String(text ?? '')
  if (!raw) return ''
  if (!raw.includes('#< CLIXML')) {
    return stripWingetProgressNoise(raw)
  }

  const xmlBody = raw.replace(/^#<\s*CLIXML\s*/m, '')
  try {
    const parser = new DOMParser()
    const doc = parser.parseFromString(xmlBody, 'application/xml')
    const messageNodes = Array.from(doc.getElementsByTagName('S'))
      .map((node) => decodeCliXmlEscapes(node.textContent ?? '').trim())
      .filter(Boolean)
    if (messageNodes.length > 0) {
      return stripWingetProgressNoise(messageNodes.join('\n'))
    }
  } catch {
    // Fall back to raw text below.
  }
  return stripWingetProgressNoise(decodeCliXmlEscapes(raw))
}

function summarizeLogTail(text: string, maxLines: number = 8): string[] {
  const lines = extractReadableLog(text)
    .split(/\r?\n/g)
    .map((line) => line.replace(/\s+/g, ' ').trim())
    .filter(Boolean)

  if (!lines.length) return []
  const deduped: string[] = []
  for (const line of lines) {
    if (deduped[deduped.length - 1] !== line) {
      deduped.push(line)
    }
  }
  return deduped.slice(-Math.max(1, maxLines))
}

function coerceStringList(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value.map((entry) => String(entry)).filter(Boolean)
}

function buildAgentUpdateEvidence(
  command: NonNullable<ReturnType<typeof parseCommandOutput>> | null,
  rawOutput: string | null | undefined,
): AgentUpdateEvidence | null {
  if (!command) return null
  const readableStderr = extractReadableLog(command.stderr)
  const readableStdout = extractReadableLog(command.stdout)
  const transcriptPath =
    (typeof command.update_transcript_path === 'string' && command.update_transcript_path) ||
    summarizeLogTail(readableStderr, 20).find((line) => line.includes('Update transcript:'))?.split('Update transcript:').at(1)?.trim() ||
    null
  const installerTranscriptPath =
    (typeof command.installer_transcript_path === 'string' && command.installer_transcript_path) ||
    summarizeLogTail(readableStderr, 20).find((line) => line.includes('Installer transcript:'))?.split('Installer transcript:').at(1)?.trim() ||
    null
  const failureSource =
    (typeof command.stderr_tail === 'string' && command.stderr_tail) ||
    readableStderr ||
    (typeof command.stderr === 'string' ? command.stderr : '')
  const stdoutSource =
    (typeof command.stdout_tail === 'string' && command.stdout_tail) ||
    readableStdout ||
    (typeof command.stdout === 'string' ? command.stdout : '')

  return {
    cachedPath: typeof command.cached_path === 'string' ? command.cached_path : null,
    downloadUrl: typeof command.download_url === 'string' ? command.download_url : null,
    sha256: typeof command.sha256 === 'string' ? command.sha256 : null,
    installArgs: coerceStringList(command.install_args),
    transcriptPath,
    installerTranscriptPath,
    failureTail: summarizeLogTail(failureSource, 8),
    stdoutTail: summarizeLogTail(stdoutSource, 5),
    readableStderr,
    outputLikelyTruncated:
      Boolean(command.stderr_truncated) ||
      Boolean(command.stdout_truncated) ||
      String(rawOutput ?? '').length >= 64 * 1024,
  }
}

export default function CommandExecutionModal({
  opened,
  onClose,
  tenantId,
  commandId,
  deviceLabel,
  sourceLabel,
  actionLoading,
  onRetry,
  onCancel,
}: Props) {
  const [events, setEvents] = useState<DeviceCommandEventRecord[]>([])
  const [afterSequence, setAfterSequence] = useState<number | undefined>(undefined)
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null)
  const [autoFollow, setAutoFollow] = useState(true)
  const [newEventsWhilePaused, setNewEventsWhilePaused] = useState(0)
  const viewportRef = useRef<HTMLDivElement>(null)

  const commandQuery = useQuery({
    queryKey: ['deviceCommandDetail', tenantId, commandId],
    enabled: opened && !!tenantId && !!commandId,
    queryFn: () => getDeviceCommand(tenantId!, commandId!),
    refetchInterval: (query) => {
      const status = String(query.state.data?.status ?? '').toLowerCase()
      return isActiveStatus(status) ? 2000 : false
    },
  })

  const eventsQuery = useQuery({
    queryKey: ['deviceCommandEvents', tenantId, commandId, afterSequence ?? -1],
    enabled: opened && !!tenantId && !!commandId,
    queryFn: () =>
      listDeviceCommandEvents(tenantId!, commandId!, {
        limit: afterSequence === undefined ? 500 : 200,
        ...(afterSequence === undefined ? {} : { after_sequence: afterSequence }),
      }),
    refetchInterval: () => {
      const status = String(commandQuery.data?.status ?? '').toLowerCase()
      return isActiveStatus(status) ? 2000 : false
    },
  })

  const command = commandQuery.data ?? null
  const commandIsActive = isActiveStatus(command?.status)
  const commandIsTerminal = isTerminalStatus(command?.status)
  const phaseSteps = useMemo(() => buildCommandPhaseSteps(command, events), [command, events])
  const currentPhase = useMemo(() => currentPhaseSummary(command, events), [command, events])
  const recentEvents = useMemo(() => [...events].slice(-8), [events])

  const parsedOutput = useMemo(() => {
    return parseCommandOutput(command?.output)
  }, [command?.output])

  const agentUpdateEvidence = useMemo(() => {
    if (command?.type !== 'agent_update' || !parsedOutput) return null
    return buildAgentUpdateEvidence(parsedOutput, command.output)
  }, [command?.output, command?.type, parsedOutput])

  const selectedEvent = useMemo(
    () => events.find((event) => event.id === selectedEventId) ?? events.at(-1) ?? null,
    [events, selectedEventId],
  )

  const scrollToLatest = useCallback(() => {
    const viewport = viewportRef.current
    if (!viewport) return
    viewport.scrollTop = viewport.scrollHeight
    setNewEventsWhilePaused(0)
  }, [])

  useEffect(() => {
    if (!opened || !commandId) return
    setEvents([])
    setAfterSequence(undefined)
    setSelectedEventId(null)
    setAutoFollow(true)
    setNewEventsWhilePaused(0)
  }, [opened, commandId])

  useEffect(() => {
    const incoming = [...(eventsQuery.data?.items ?? [])].sort((a, b) => a.sequence - b.sequence)
    if (!incoming.length && afterSequence !== undefined) return

    if (afterSequence === undefined) {
      setEvents(incoming)
      setAfterSequence(incoming.at(-1)?.sequence)
      setSelectedEventId((prev) => {
        if (prev && incoming.some((event) => event.id === prev)) return prev
        return incoming.at(-1)?.id ?? null
      })
      if (autoFollow && incoming.length > 0) {
        requestAnimationFrame(scrollToLatest)
      }
      return
    }

    if (!incoming.length) return
    setEvents((prev) => {
      const bySequence = new Map(prev.map((event) => [event.sequence, event]))
      for (const event of incoming) bySequence.set(event.sequence, event)
      return [...bySequence.values()].sort((a, b) => a.sequence - b.sequence)
    })
    setAfterSequence((prev) => {
      const last = incoming.at(-1)?.sequence
      if (last === undefined) return prev
      if (prev === undefined) return last
      return Math.max(prev, last)
    })
    setSelectedEventId((prev) => prev ?? incoming.at(-1)?.id ?? null)
    if (autoFollow) {
      requestAnimationFrame(scrollToLatest)
    } else {
      setNewEventsWhilePaused((prev) => prev + incoming.length)
    }
  }, [afterSequence, autoFollow, eventsQuery.data, scrollToLatest])

  useEffect(() => {
    if (!autoFollow || events.length === 0) return
    requestAnimationFrame(scrollToLatest)
  }, [autoFollow, events.length, scrollToLatest])

  const handleCopyCommandId = async () => {
    if (!command?.id) return
    try {
      await navigator.clipboard.writeText(command.id)
      notifications.show({ message: 'Command ID copied.' })
    } catch {
      notifications.show({ message: 'Unable to copy command ID.', color: 'red' })
    }
  }

  const handleCopyEvidence = async () => {
    if (!command) return
    const packet = {
      command_id: command.id,
      type: command.type,
      status: command.status,
      progress_state: command.progress_state,
      created_at: command.created_at,
      leased_at: command.leased_at,
      lease_expires_at: command.lease_expires_at,
      completed_at: command.completed_at,
      last_progress_at: command.last_progress_at,
      last_progress_message: command.last_progress_message,
      output_exit_code: parsedOutput?.exit_code,
      output_engine: parsedOutput?.engine,
      stderr_excerpt: parsedOutput?.stderr
        ? String(parsedOutput.stderr).slice(0, 1200)
        : command.error ?? null,
      recent_events: events.slice(-12).map((event) => ({
        sequence: event.sequence,
        ts: event.created_at,
        phase: event.phase,
        level: event.level,
        message: event.message,
      })),
    }
    try {
      await navigator.clipboard.writeText(JSON.stringify(packet, null, 2))
      notifications.show({ message: 'Failure packet copied.' })
    } catch {
      notifications.show({ message: 'Unable to copy failure packet.', color: 'red' })
    }
  }

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title="Command Execution"
      size="70rem"
      centered
      padding="lg"
      classNames={{ body: modalClasses.modalBody }}
    >
      {commandQuery.isLoading ? (
        <Group justify="center" py="md">
          <Loader />
        </Group>
      ) : command ? (
        <Stack className={`${modalClasses.shell} ${classes.shell}`}>
          <div aria-live="polite" className={modalClasses.srOnly}>
            Command {statusLabel(command.status)}. {command.progress_state ? `${statusLabel(command.progress_state)}.` : ''}
            {' '}Current phase {currentPhase}.
            {' '}{command.last_progress_message || 'No progress reported yet.'}
          </div>

          <Card withBorder radius="md" className={`${modalClasses.headerCard} ${classes.headerCard}`}>
            <Group justify="space-between" align="flex-start" wrap="nowrap">
              <Stack gap={4}>
                <Text className={modalClasses.headerTitle}>{command.type}</Text>
                {sourceLabel || deviceLabel ? (
                  <Group gap={6}>
                    {sourceLabel ? (
                      <Badge variant="light" color="gray">
                        {sourceLabel}
                      </Badge>
                    ) : null}
                    {deviceLabel ? <Text className={modalClasses.headerMeta}>Device {deviceLabel}</Text> : null}
                  </Group>
                ) : null}
                <Text className={modalClasses.headerMeta}>{command.id}</Text>
                <Text className={modalClasses.headerMeta}>
                  Created {formatLocal(command.created_at)} • Duration:{' '}
                  {durationLabel(command.started_at || command.leased_at, command.finished_at || command.completed_at)}
                </Text>
                <Text className={modalClasses.headerMeta}>
                  Last progress: {command.last_progress_message || 'No progress reported yet.'}
                </Text>
              </Stack>

              <Stack align="flex-end" gap={8}>
                <Group gap={6}>
                  {commandIsActive ? <span className={modalClasses.liveChip}>Live execution</span> : null}
                  <Badge variant="light" color={statusColor(command.status)}>
                    {statusLabel(command.status)}
                  </Badge>
                  {command.progress_state ? (
                    <Badge variant="outline" color={statusColor(command.progress_state)}>
                      {statusLabel(command.progress_state)}
                    </Badge>
                  ) : null}
                  <Badge variant="outline" color={String(command.lease_expires_at ?? '').length ? 'gray' : 'blue'}>
                    {leaseLabel(command.lease_expires_at)}
                  </Badge>
                </Group>
                <Group gap={6}>
                  <Button size="xs" variant="default" onClick={() => void handleCopyCommandId()}>
                    Copy ID
                  </Button>
                  <Button size="xs" variant="default" onClick={() => void handleCopyEvidence()}>
                    Copy evidence
                  </Button>
                  {(command.status === 'failed' || command.status === 'expired') && (
                    <Button
                      size="xs"
                      variant="light"
                      onClick={() => void onRetry(command.id)}
                      loading={actionLoading === 'Retry command'}
                    >
                      Retry
                    </Button>
                  )}
                  {(command.status === 'pending' || command.status === 'leased') && (
                    <Button
                      size="xs"
                      color="red"
                      variant="light"
                      onClick={() => void onCancel(command.id)}
                      loading={actionLoading === 'Cancel command'}
                    >
                      Cancel
                    </Button>
                  )}
                </Group>
              </Stack>
            </Group>
          </Card>

          <Card withBorder radius="md" className={`${modalClasses.sectionCard} ${classes.sectionCard}`}>
            <Group justify="space-between" align="flex-start" gap="md">
              <Stack gap={4}>
                <Text className={modalClasses.sectionTitle}>Execution progress</Text>
                <Text size="sm" c="dimmed">
                  {currentPhase} • {command.last_progress_message || 'No progress reported yet.'}
                </Text>
              </Stack>
              <Group gap={6}>
                <Badge variant="light" color="gray">
                  {events.length} events
                </Badge>
                {!autoFollow && newEventsWhilePaused > 0 ? (
                  <Button size="compact-xs" variant="light" onClick={scrollToLatest}>
                    Jump to latest ({newEventsWhilePaused})
                  </Button>
                ) : null}
              </Group>
            </Group>
            <Group justify="space-between" mt={10} mb={12}>
              <Switch
                size="sm"
                label={autoFollow ? 'Auto-follow live events' : 'Paused follow'}
                checked={autoFollow}
                onChange={(event) => setAutoFollow(event.currentTarget.checked)}
              />
              <Text size="xs" c="dimmed">
                {eventsQuery.isFetching
                  ? 'Syncing…'
                  : commandIsActive
                    ? 'Polling every 2s'
                    : commandIsTerminal
                      ? 'Command complete'
                      : 'Idle'}
              </Text>
            </Group>

            <div className={classes.phaseRail} role="list" aria-label="Command progress phases">
              {phaseSteps.map((step, index) => (
                <div key={step.key} className={classes.phaseItem} data-state={step.state} role="listitem">
                  <div className={classes.phaseNode}>
                    <span className={classes.phaseNodeInner}>{index + 1}</span>
                  </div>
                  <Text className={classes.phaseLabel}>{step.label}</Text>
                  {index < phaseSteps.length - 1 ? <div className={classes.phaseConnector} aria-hidden="true" /> : null}
                </div>
              ))}
            </div>
          </Card>

          <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
            <Card withBorder radius="md" className={`${modalClasses.sectionCard} ${classes.sectionCard}`}>
              <Group justify="space-between" align="center">
                <Text className={modalClasses.sectionTitle}>Recent checkpoints</Text>
                <Badge variant="light" color="gray">
                  {recentEvents.length} shown
                </Badge>
              </Group>
              <Divider my="sm" />

              {eventsQuery.isLoading && events.length === 0 ? (
                <Group justify="center" py="lg">
                  <Loader size="sm" />
                </Group>
              ) : events.length === 0 ? (
                <Text size="sm" c="dimmed">
                  No progress checkpoints yet.
                </Text>
              ) : (
                <ScrollArea h={360} viewportRef={viewportRef} className={classes.timelineViewport}>
                  <Stack gap={8}>
                    {recentEvents.map((event) => {
                      const isSelected = selectedEvent?.id === event.id
                      const toneClass = levelToneClass(event.level)
                      return (
                        <button
                          key={event.id}
                          type="button"
                          className={`${classes.timelineRow} ${toneClass} ${isSelected ? classes.timelineRowActive : ''}`}
                          onClick={() => setSelectedEventId(event.id)}
                        >
                          <Group justify="space-between" align="flex-start" wrap="nowrap">
                            <Stack gap={2}>
                              <Text className={classes.timelineMessage}>{event.message}</Text>
                              <Text className={classes.timelineSubline}>
                                {formatLocal(event.created_at)} • {formatRelative(event.created_at)} • seq{' '}
                                {event.sequence}
                              </Text>
                            </Stack>
                            <Group gap={6}>
                              <Badge size="xs" variant="light" color={phaseColor(normalizeCommandPhase(event.phase))}>
                                {commandPhaseLabel(normalizeCommandPhase(event.phase))}
                              </Badge>
                              <Badge size="xs" variant="outline" color={statusColor(event.level)}>
                                {statusLabel(event.level)}
                              </Badge>
                            </Group>
                          </Group>
                        </button>
                      )
                    })}
                  </Stack>
                </ScrollArea>
              )}
            </Card>

            <Card withBorder radius="md" className={`${modalClasses.sectionCard} ${classes.sectionCard}`}>
              <Text className={modalClasses.sectionTitle}>Step details</Text>
              {selectedEvent ? (
                <Stack gap="sm" mt={6}>
                  <Group gap={6}>
                    <Badge variant="light" color={phaseColor(normalizeCommandPhase(selectedEvent.phase))}>
                      {commandPhaseLabel(normalizeCommandPhase(selectedEvent.phase))}
                    </Badge>
                    <Badge variant="outline" color={statusColor(selectedEvent.level)}>
                      {statusLabel(selectedEvent.level)}
                    </Badge>
                  </Group>
                  <Text className={classes.inspectorMeta}>
                    Sequence {selectedEvent.sequence} • {formatLocal(selectedEvent.created_at)} •{' '}
                    {formatRelative(selectedEvent.created_at)}
                  </Text>
                  <Text size="sm">{selectedEvent.message}</Text>
                  {selectedEvent.data && Object.keys(selectedEvent.data).length > 0 ? (
                    <Spoiler maxHeight={160} showLabel="Show event data" hideLabel="Hide event data">
                      <pre className={`${modalClasses.codeBlock} ${classes.monoBlock}`}>{JSON.stringify(selectedEvent.data, null, 2)}</pre>
                    </Spoiler>
                  ) : (
                    <Text size="sm" c="dimmed">
                      No structured event payload captured.
                    </Text>
                  )}
                </Stack>
              ) : (
                <Text mt="sm" size="sm" c="dimmed">
                  Select a checkpoint to inspect details.
                </Text>
              )}
            </Card>
          </SimpleGrid>

          <Tabs defaultValue={agentUpdateEvidence ? 'upgrade' : 'output'}>
            <Tabs.List className={modalClasses.tabsList}>
              {agentUpdateEvidence ? <Tabs.Tab value="upgrade">Upgrade run</Tabs.Tab> : null}
              <Tabs.Tab value="output">Endpoint output</Tabs.Tab>
              <Tabs.Tab value="raw">Raw payloads</Tabs.Tab>
            </Tabs.List>

            {agentUpdateEvidence ? (
              <Tabs.Panel value="upgrade" pt="md">
                <Stack gap="sm">
                  <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
                    <div className={`${modalClasses.summaryTile} ${classes.summaryGrid}`}>
                      <Text className={modalClasses.summaryLabel}>Script hash</Text>
                      <Text className={modalClasses.summaryValue}>{agentUpdateEvidence.sha256 ?? '—'}</Text>
                    </div>
                    <div className={`${modalClasses.summaryTile} ${classes.summaryGrid}`}>
                      <Text className={modalClasses.summaryLabel}>Transcript</Text>
                      <Text className={modalClasses.summaryValue}>
                        {agentUpdateEvidence.transcriptPath ?? 'Not reported'}
                      </Text>
                    </div>
                    <div className={`${modalClasses.summaryTile} ${classes.summaryGrid}`}>
                      <Text className={modalClasses.summaryLabel}>Installer mode</Text>
                      <Text className={modalClasses.summaryValue}>
                        {agentUpdateEvidence.installArgs.includes('-SkipEnroll')
                          ? 'Upgrade only'
                          : agentUpdateEvidence.installArgs.includes('-ReEnroll')
                            ? 'Re-enroll'
                            : 'Bootstrap'}
                      </Text>
                    </div>
                  </SimpleGrid>

                  {agentUpdateEvidence.outputLikelyTruncated ? (
                    <div className={classes.evidenceNotice}>
                      <Text fw={600} size="sm">
                        Stored endpoint output was truncated.
                      </Text>
                      <Text size="sm" c="dimmed">
                        This command hit the current agent output cap, so the raw payload may be missing the final lines. Use the transcript path below on the device for the full run log.
                      </Text>
                    </div>
                  ) : null}

                  <div className={classes.evidencePanel}>
                    <Text fw={600} size="sm">
                      Failure tail
                    </Text>
                    {agentUpdateEvidence.failureTail.length > 0 ? (
                      <pre className={`${modalClasses.codeBlock} ${classes.monoBlock}`}>
                        {agentUpdateEvidence.failureTail.join('\n')}
                      </pre>
                    ) : (
                      <Text size="sm" c="dimmed">
                        No structured failure tail was captured.
                      </Text>
                    )}
                  </div>

                  <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
                    <div className={classes.evidencePanel}>
                      <Text fw={600} size="sm">
                        Install arguments
                      </Text>
                      <pre className={`${modalClasses.codeBlock} ${classes.monoBlock}`}>
                        {agentUpdateEvidence.installArgs.length > 0
                          ? agentUpdateEvidence.installArgs.join(' ')
                          : '—'}
                      </pre>
                    </div>
                    <div className={classes.evidencePanel}>
                      <Text fw={600} size="sm">
                        Artifact details
                      </Text>
                      <Stack gap={4} mt={6}>
                        <Text size="sm">Download: {agentUpdateEvidence.downloadUrl ?? '—'}</Text>
                        <Text size="sm">Cached path: {agentUpdateEvidence.cachedPath ?? '—'}</Text>
                        <Text size="sm">
                          Installer transcript: {agentUpdateEvidence.installerTranscriptPath ?? 'Not reported'}
                        </Text>
                      </Stack>
                    </div>
                  </SimpleGrid>

                  <div className={classes.evidencePanel}>
                    <Text fw={600} size="sm">
                      Readable stderr
                    </Text>
                    <Spoiler maxHeight={180} showLabel="Show readable stderr" hideLabel="Hide readable stderr">
                      <pre className={`${modalClasses.codeBlock} ${classes.monoBlock}`}>
                        {agentUpdateEvidence.readableStderr || '—'}
                      </pre>
                    </Spoiler>
                  </div>
                </Stack>
              </Tabs.Panel>
            ) : null}

            <Tabs.Panel value="output" pt="md">
              <Stack gap="sm">
                <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
                  <div className={`${modalClasses.summaryTile} ${classes.summaryGrid}`}>
                    <Text className={modalClasses.summaryLabel}>Exit code</Text>
                    <Text className={modalClasses.summaryValue}>{String(parsedOutput?.exit_code ?? '—')}</Text>
                  </div>
                  <div className={`${modalClasses.summaryTile} ${classes.summaryGrid}`}>
                    <Text className={modalClasses.summaryLabel}>Engine</Text>
                    <Text className={modalClasses.summaryValue}>{String(parsedOutput?.engine ?? '—')}</Text>
                  </div>
                  <div className={`${modalClasses.summaryTile} ${classes.summaryGrid}`}>
                    <Text className={modalClasses.summaryLabel}>Progress</Text>
                    <Text className={modalClasses.summaryValue}>
                      {command.progress_state ? statusLabel(command.progress_state) : '—'}
                    </Text>
                  </div>
                </SimpleGrid>
                <Divider />
                <Text fw={600} size="sm">
                  stdout
                </Text>
                <Spoiler maxHeight={120} showLabel="Show stdout" hideLabel="Hide stdout">
                  <pre className={`${modalClasses.codeBlock} ${classes.monoBlock}`}>
                    {extractReadableLog(String(parsedOutput?.stdout ?? '—'))}
                  </pre>
                </Spoiler>

                <Text fw={600} size="sm">
                  stderr
                </Text>
                <Spoiler maxHeight={120} showLabel="Show stderr" hideLabel="Hide stderr">
                  <pre className={`${modalClasses.codeBlock} ${classes.monoBlock}`}>
                    {extractReadableLog(String(parsedOutput?.stderr ?? command.error ?? '—'))}
                  </pre>
                </Spoiler>
              </Stack>
            </Tabs.Panel>

            <Tabs.Panel value="raw" pt="md">
              <Stack gap="sm">
                <Text fw={600} size="sm">
                  Command payload
                </Text>
                <pre className={`${modalClasses.codeBlock} ${classes.monoBlock}`}>{JSON.stringify(command.payload ?? {}, null, 2)}</pre>
                <Text fw={600} size="sm">
                  Raw output
                </Text>
                <Spoiler maxHeight={160} showLabel="Show raw output" hideLabel="Hide raw output">
                  <pre className={`${modalClasses.codeBlock} ${classes.monoBlock}`}>{command.output ?? '—'}</pre>
                </Spoiler>
                <Text fw={600} size="sm">
                  Error
                </Text>
                <Spoiler maxHeight={120} showLabel="Show error" hideLabel="Hide error">
                  <pre className={`${modalClasses.codeBlock} ${classes.monoBlock}`}>{command.error ?? '—'}</pre>
                </Spoiler>
              </Stack>
            </Tabs.Panel>
          </Tabs>
        </Stack>
      ) : (
        <Text c="dimmed" size="sm">
          Command details unavailable.
        </Text>
      )}
    </Modal>
  )
}
