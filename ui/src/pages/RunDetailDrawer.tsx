import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
    Badge,
    Button,
    Divider,
    Drawer,
    Group,
    Loader,
    ScrollArea,
    Stack,
    Table,
    Tabs,
    Text,
    Card,
    Code,
    SimpleGrid,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { apiFetch } from '../lib/api'

type RunItemDetail = {
    id: string
    created_at: string
    status: string
    outcome?: string | null
    result?: string | null
    message?: string | null
    resource_type?: string | null
    resource_id?: string | null
    resource_name?: string | null
    duration_ms?: number | null
    changed?: boolean | null
    reboot_required?: boolean | null
}

type RunDetailResponse = {
    id: string
    status?: string | null
    kind?: string | null
    started_at?: string | null
    ended_at?: string | null
    duration_ms?: number | null
    agent_version?: string | null
    correlation_id?: string | null
    effective_policy_hash?: string | null
    summary?: any
    items?: RunItemDetail[]
    policy_snapshot?: any
    logs?: any[]
}

type Props = {
    opened: boolean
    onClose: () => void
    runId: string | null
    deviceId: string
    onRetry: () => Promise<void>
    onCancel?: () => Promise<void>
}

function asArray<T = any>(value: any, key?: string): T[] {
    if (Array.isArray(value)) return value
    if (key && value && Array.isArray(value[key])) return value[key]
    return []
}

function badgeColor(status?: string | null) {
    const s = String(status ?? '').toLowerCase()
    if (['succeeded', 'success', 'ok'].includes(s)) return 'olive'
    if (['running', 'in_progress'].includes(s)) return 'blue'
    if (['failed', 'error'].includes(s)) return 'red'
    return 'gray'
}

export default function RunDetailDrawer({ opened, onClose, runId, deviceId, onRetry, onCancel }: Props) {
    const runQuery = useQuery({
        queryKey: ['runDetail', runId],
        enabled: !!runId && opened,
        queryFn: () => apiFetch<RunDetailResponse>(`/api/v1/admin/runs/${runId}`),
    })

    // IMPORTANT: this endpoint might return either:
    //   - { items: [...] }
    //   - [...]
    // so we fetch as `any` and normalize with asArray()
    const itemQuery = useQuery({
        queryKey: ['runItems', runId],
        enabled: !!runId && opened,
        queryFn: () => apiFetch<any>(`/api/v1/admin/runs/${runId}/items`),
    })

    // Same idea: could be { logs: [...] } or [...]
    const logsQuery = useQuery({
        queryKey: ['runLogs', runId],
        enabled: !!runId && opened,
        queryFn: () => apiFetch<any>(`/api/v1/admin/runs/${runId}/logs`),
    })

    const run = runQuery.data
    const items = asArray<RunItemDetail>(itemQuery.data, 'items')
    const logs = asArray<any>(logsQuery.data, 'logs')

    const started = run?.started_at ? new Date(run.started_at).toLocaleString() : '-'
    const ended = run?.ended_at ? new Date(run.ended_at).toLocaleString() : '-'

    const durationLabel = useMemo(() => {
        const ms = run?.duration_ms ?? null
        if (!ms) return '—'
        if (ms < 1000) return `${ms} ms`
        return `${(ms / 1000).toFixed(2)} s`
    }, [run?.duration_ms])

    const loading = runQuery.isLoading || itemQuery.isLoading || logsQuery.isLoading

    return (
        <Drawer
            opened={opened}
            onClose={onClose}
            position="right"
            size="xl"
            padding="lg"
            title={
                <Group justify="space-between" w="100%">
                    <Stack gap={0}>
                        <Text fw={800}>Run Details</Text>
                        <Text fz={12} c="dimmed">
                            {runId ?? '-'}
                        </Text>
                    </Stack>

                    <Group gap="sm">
                        <Badge color={badgeColor(run?.status)} variant="filled" fz={12} px={10} py={6}>
                            {run?.status ?? 'unknown'}
                        </Badge>

                        <Button
                            variant="light"
                            onClick={async () => {
                                try {
                                    await onRetry()
                                    notifications.show({
                                        title: 'Retry queued',
                                        message: 'A new run was queued for this device.',
                                    })
                                } catch (e: any) {
                                    notifications.show({
                                        title: 'Retry failed',
                                        message: e?.detail ? JSON.stringify(e.detail) : String(e),
                                        color: 'red',
                                    })
                                }
                            }}
                        >
                            Retry (enqueue new run)
                        </Button>
                    </Group>
                </Group>
            }
        >
            {loading ? (
                <Group justify="center" py="xl">
                    <Loader />
                </Group>
            ) : runQuery.isError ? (
                <Code block>{JSON.stringify(runQuery.error, null, 2)}</Code>
            ) : (
                <Stack gap="lg">
                    {/* Top summary cards */}
                    <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="lg">
                        <Card withBorder radius="md" bg="gray.0">
                            <Stack gap={6}>
                                <Text fw={800}>Overview</Text>
                                <Divider />
                                <Text fz={13}>
                                    <b>Kind:</b> {run?.kind ?? '—'}
                                </Text>
                                <Text fz={13}>
                                    <b>Agent version:</b> {run?.agent_version ?? '—'}
                                </Text>
                                <Text fz={13}>
                                    <b>Duration:</b> {durationLabel}
                                </Text>
                                <Text fz={13}>
                                    <b>Started:</b> {started}
                                </Text>
                                <Text fz={13}>
                                    <b>Ended:</b> {ended}
                                </Text>
                                <Text fz={13}>
                                    <b>Device:</b> {deviceId}
                                </Text>
                            </Stack>
                        </Card>

                        <Card withBorder radius="md" bg="gray.0">
                            <Stack gap={6}>
                                <Text fw={800}>Policy / Correlation</Text>
                                <Divider />
                                <Text fz={13}>
                                    <b>Correlation ID:</b> {run?.correlation_id ?? '—'}
                                </Text>
                                <Text fz={13}>
                                    <b>Effective policy hash:</b> {run?.effective_policy_hash ?? '—'}
                                </Text>
                                <Text fz={13} c="dimmed">
                                    (Names aren’t always present on runs — the hash is the reliable identifier.)
                                </Text>
                            </Stack>
                        </Card>
                    </SimpleGrid>

                    {/* Action row */}
                    <Group justify="space-between" align="center">
                        <Text fw={800}>Actions</Text>
                        <Group gap="sm">
                            <Button
                                radius="md"
                                variant="default"
                                disabled={!onCancel}
                                onClick={async () => {
                                    if (!onCancel) return
                                    try {
                                        await onCancel()
                                        notifications.show({
                                            title: 'Cancel requested',
                                            message: 'Cancel was sent for this run (if supported).',
                                        })
                                    } catch (e: any) {
                                        notifications.show({
                                            title: 'Cancel failed',
                                            message: e?.detail ? JSON.stringify(e.detail) : String(e),
                                            color: 'red',
                                        })
                                    }
                                }}
                            >
                                Cancel
                            </Button>
                        </Group>
                    </Group>

                    <Divider />

                    {/* Tabs */}
                    <Tabs defaultValue="items">
                        <Tabs.List>
                            <Tabs.Tab value="items">Items</Tabs.Tab>
                            <Tabs.Tab value="logs">Logs</Tabs.Tab>
                            <Tabs.Tab value="raw">Raw</Tabs.Tab>
                        </Tabs.List>

                        <Tabs.Panel value="items" pt="md">
                            <Card withBorder radius="md" bg="gray.0">
                                <Group justify="space-between" mb="sm">
                                    <Text fw={800}>Run items</Text>
                                    <Text c="dimmed" fz={12}>
                                        {items.length} items
                                    </Text>
                                </Group>

                                {items.length === 0 ? (
                                    <Text c="dimmed" fz={13}>
                                        No run items recorded for this run.
                                    </Text>
                                ) : (
                                    <ScrollArea h={340}>
                                        <Table verticalSpacing="sm" highlightOnHover>
                                            <Table.Thead>
                                                <Table.Tr>
                                                    <Table.Th>Resource</Table.Th>
                                                    <Table.Th>Status</Table.Th>
                                                    <Table.Th>Changed</Table.Th>
                                                    <Table.Th>Reboot</Table.Th>
                                                    <Table.Th>Duration</Table.Th>
                                                </Table.Tr>
                                            </Table.Thead>
                                            <Table.Tbody>
                                                {items.map((it) => (
                                                    <Table.Tr key={it.id}>
                                                        <Table.Td>
                                                            <Stack gap={0}>
                                                                <Text fw={700} fz={13}>
                                                                    {it.resource_name ?? it.resource_id ?? '—'}
                                                                </Text>
                                                                <Text c="dimmed" fz={12}>
                                                                    {it.resource_type ?? '—'}
                                                                </Text>
                                                            </Stack>
                                                        </Table.Td>

                                                        <Table.Td>
                                                            <Badge variant="light" color={badgeColor(it.status)}>
                                                                {it.status}
                                                            </Badge>
                                                        </Table.Td>

                                                        <Table.Td>{it.changed ? 'Yes' : 'No'}</Table.Td>
                                                        <Table.Td>{it.reboot_required ? 'Yes' : 'No'}</Table.Td>
                                                        <Table.Td>{it.duration_ms ? `${it.duration_ms} ms` : '—'}</Table.Td>
                                                    </Table.Tr>
                                                ))}
                                            </Table.Tbody>
                                        </Table>
                                    </ScrollArea>
                                )}
                            </Card>
                        </Tabs.Panel>

                        <Tabs.Panel value="logs" pt="md">
                            <Card withBorder radius="md" bg="gray.0">
                                {logs.length === 0 ? (
                                    <Text c="dimmed" fz={13}>
                                        No logs available.
                                    </Text>
                                ) : (
                                    <ScrollArea h={420}>
                                        <Code block>{JSON.stringify(logs, null, 2)}</Code>
                                    </ScrollArea>
                                )}
                            </Card>
                        </Tabs.Panel>

                        <Tabs.Panel value="raw" pt="md">
                            <Card withBorder radius="md" bg="gray.0">
                                <Text fw={800} mb="sm">
                                    Raw run JSON
                                </Text>
                                <ScrollArea h={520}>
                                    <Code block>{JSON.stringify(run, null, 2)}</Code>
                                </ScrollArea>
                            </Card>
                        </Tabs.Panel>
                    </Tabs>
                </Stack>
            )}
        </Drawer>
    )
}
