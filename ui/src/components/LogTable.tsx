import { useMemo, useState } from 'react'
import {
  ActionIcon,
  Badge,
  Group,
  Modal,
  ScrollArea,
  Table,
  Text,
  Tooltip,
  Code,
  Stack
} from '@mantine/core'
import { IconArrowsMaximize, IconCopy, IconExternalLink } from '@tabler/icons-react'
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
}

export default function LogTable({ items, onViewRun, buildLogLink, deviceNameById }: LogTableProps) {
  const [expanded, setExpanded] = useState<LogEvent | null>(null)

  const sorted = useMemo(() => {
    return [...items].sort((a, b) => (a.ts < b.ts ? 1 : a.ts > b.ts ? -1 : 0))
  }, [items])

  const handleCopy = async (event: LogEvent) => {
    const link = buildLogLink?.(event) ?? window.location.href
    try {
      await navigator.clipboard.writeText(link)
    } catch {
      // no-op if clipboard unavailable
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
            <Table.Th>Data</Table.Th>
            <Table.Th>Actions</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {sorted.map((log) => (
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
                  {prettyJson(log.data)}
                </Text>
              </Table.Td>
              <Table.Td>
                <Group gap="xs" wrap="nowrap">
                  <Tooltip label="Expand" withArrow>
                    <ActionIcon variant="light" aria-label="Expand log" onClick={() => setExpanded(log)}>
                      <IconArrowsMaximize size={16} />
                    </ActionIcon>
                  </Tooltip>
                  <Tooltip label="View run" withArrow>
                    <ActionIcon
                      variant="light"
                      aria-label="View run"
                      disabled={!log.run_id}
                      onClick={() => log.run_id && onViewRun?.(log.run_id)}
                    >
                      <IconExternalLink size={16} />
                    </ActionIcon>
                  </Tooltip>
                  <Tooltip label="Copy link" withArrow>
                    <ActionIcon variant="light" aria-label="Copy link" onClick={() => handleCopy(log)}>
                      <IconCopy size={16} />
                    </ActionIcon>
                  </Tooltip>
                </Group>
              </Table.Td>
            </Table.Tr>
          ))}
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
