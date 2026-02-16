import { useMemo, useState } from 'react'
import {
  ActionIcon,
  Badge,
  Group,
  Menu,
  Modal,
  ScrollArea,
  Table,
  Text,
  Tooltip,
  Code,
  Stack
} from '@mantine/core'
import { IconArrowsMaximize, IconCopy, IconDotsVertical, IconExternalLink, IconFilter } from '@tabler/icons-react'
import type { LogEvent } from '../api/logs'

const LEVEL_COLORS: Record<string, string> = {
  debug: 'gray',
  info: 'blue',
  warning: 'yellow',
  error: 'red'
}

function truncateMessage(message: string, maxLen = 150) {
  if (message.length <= maxLen) return message
  return `${message.slice(0, maxLen)}…`
}

function prettyJson(data: unknown) {
  try {
    return JSON.stringify(data, null, 2)
  } catch {
    return String(data)
  }
}

export type LogTableProps = {
  items: LogEvent[]
  onViewRun?: (runId: string) => void
  buildLogLink?: (event: LogEvent) => string
  deviceNameById?: Record<string, string>
  onPinFilter?: (field: string, value: string) => void
}

function pickStringValue(data: Record<string, unknown>, keys: string[]) {
  for (const key of keys) {
    const value = data[key]
    if (typeof value === 'string' && value.trim()) return value
  }
  return null
}

function summarizeData(log: LogEvent) {
  const data = log.data ?? {}
  const policyName = pickStringValue(data, ['policy_name', 'policyName'])
  const scriptId = pickStringValue(data, ['script_id', 'scriptId'])
  const result = pickStringValue(data, ['result', 'status', 'outcome'])
  const errorCode = pickStringValue(data, ['error_code', 'errorCode', 'code'])
  const actorIntent = pickStringValue(data, ['actor_intent', 'actorIntent', 'intent'])

  const summaryItems = [
    policyName ? `Policy: ${policyName}` : null,
    scriptId ? `Script: ${scriptId}` : null,
    result ? `Result: ${result}` : null,
    errorCode ? `Error: ${errorCode}` : null,
    actorIntent ? `Intent: ${actorIntent}` : null
  ].filter(Boolean)

  return {
    summary: summaryItems.length ? summaryItems.join(' • ') : 'No summarized fields',
    policyName,
    scriptId,
    result,
    errorCode,
    actorIntent
  }
}

export default function LogTable({ items, onViewRun, buildLogLink: _buildLogLink, deviceNameById, onPinFilter }: LogTableProps) {
  const [expanded, setExpanded] = useState<LogEvent | null>(null)

  const sorted = useMemo(() => {
    return [...items].sort((a, b) => (a.ts < b.ts ? 1 : a.ts > b.ts ? -1 : 0))
  }, [items])

  const handleCopy = async (event: LogEvent) => {
    const eventId = event.id
    try {
      await navigator.clipboard.writeText(eventId)
    } catch {
      // no-op if clipboard unavailable
    }
  }

  const handleOpenRelated = (log: LogEvent) => {
    if (log.run_id) {
      onViewRun?.(log.run_id)
      return
    }
    if (log.device_id) {
      window.open(`/devices/${log.device_id}`, '_blank', 'noopener,noreferrer')
      return
    }
    const policyId = pickStringValue(log.data ?? {}, ['policy_id', 'policyId'])
    if (policyId) {
      window.open(`/policies/${policyId}`, '_blank', 'noopener,noreferrer')
    }
  }

  return (
    <>
      <Table highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Timestamp</Table.Th>
            <Table.Th>Level</Table.Th>
            <Table.Th>Message</Table.Th>
            <Table.Th>Run ID</Table.Th>
            <Table.Th>Run Item ID</Table.Th>
            <Table.Th>Device</Table.Th>
            <Table.Th>Summary</Table.Th>
            <Table.Th>Actions</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {sorted.map((log) => {
            const summary = summarizeData(log)
            const hasOpenTarget = Boolean(log.run_id || log.device_id || pickStringValue(log.data ?? {}, ['policy_id', 'policyId']))
            return (
              <Table.Tr key={log.id} tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && setExpanded(log)}>
              <Table.Td>
                <Text fz={12}>{new Date(log.ts).toLocaleString()}</Text>
              </Table.Td>
              <Table.Td>
                <Badge variant="light" color={LEVEL_COLORS[log.level] ?? 'gray'}>
                  {log.level}
                </Badge>
              </Table.Td>
              <Table.Td>
                <Text fz={13} lineClamp={2} style={{ maxWidth: 320 }}>
                  {truncateMessage(log.message)}
                </Text>
              </Table.Td>
              <Table.Td>
                <Text fz={12}>{log.run_id}</Text>
              </Table.Td>
              <Table.Td>
                <Text fz={12}>{log.run_item_id ?? '—'}</Text>
              </Table.Td>
              <Table.Td>
                <Text fz={12}>
                  {log.device_id ? deviceNameById?.[log.device_id] ?? log.device_id : '—'}
                </Text>
              </Table.Td>
              <Table.Td>
                <Text fz={12} lineClamp={2} style={{ maxWidth: 200 }}>
                  {summary.summary}
                </Text>
              </Table.Td>
              <Table.Td>
                <Group gap="xs" wrap="nowrap">
                  <Tooltip label="Expand" withArrow>
                    <ActionIcon variant="light" aria-label="Expand log" onClick={() => setExpanded(log)}>
                      <IconArrowsMaximize size={16} />
                    </ActionIcon>
                  </Tooltip>
                  <Tooltip label="Open related" withArrow>
                    <ActionIcon
                      variant="light"
                      aria-label="Open related"
                      disabled={!hasOpenTarget}
                      onClick={() => handleOpenRelated(log)}
                    >
                      <IconExternalLink size={16} />
                    </ActionIcon>
                  </Tooltip>
                  <Tooltip label="Copy event ID" withArrow>
                    <ActionIcon variant="light" aria-label="Copy event ID" onClick={() => handleCopy(log)}>
                      <IconCopy size={16} />
                    </ActionIcon>
                  </Tooltip>
                  <Menu withinPortal position="bottom-end">
                    <Menu.Target>
                      <ActionIcon variant="light" aria-label="Quick actions">
                        <IconDotsVertical size={16} />
                      </ActionIcon>
                    </Menu.Target>
                    <Menu.Dropdown>
                      <Menu.Item leftSection={<IconFilter size={14} />} onClick={() => onPinFilter?.('event_id', log.id)}>
                        Pin by event ID
                      </Menu.Item>
                      {typeof log.run_id === 'string' && log.run_id ? (
                        <Menu.Item leftSection={<IconFilter size={14} />} onClick={() => onPinFilter?.('run_id', log.run_id)}>
                          Pin by run ID
                        </Menu.Item>
                      ) : null}
                      {typeof log.device_id === 'string' && log.device_id ? (
                        <Menu.Item leftSection={<IconFilter size={14} />} onClick={() => onPinFilter?.('device_id', log.device_id as string)}>
                          Pin by device ID
                        </Menu.Item>
                      ) : null}
                      {summary.policyName ? (
                        <Menu.Item leftSection={<IconFilter size={14} />} onClick={() => onPinFilter?.('policy_name', summary.policyName as string)}>
                          Pin by policy
                        </Menu.Item>
                      ) : null}
                    </Menu.Dropdown>
                  </Menu>
                </Group>
              </Table.Td>
              </Table.Tr>
            )
          })}
        </Table.Tbody>
      </Table>

      <Modal opened={!!expanded} onClose={() => setExpanded(null)} title="Log Event" size="lg">
        {expanded && (
          <Stack gap="xs">
            <Text fw={600}>{expanded.message}</Text>
            <Text fz={12} c="dimmed">
              {expanded.level.toUpperCase()} • {new Date(expanded.ts).toLocaleString()} • {expanded.id}
            </Text>
            <ScrollArea h={320} type="scroll">
              <Code block>{prettyJson(expanded.data)}</Code>
            </ScrollArea>
          </Stack>
        )}
      </Modal>
    </>
  )
}
