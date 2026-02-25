import { useState } from 'react'
import {
    Accordion,
    Badge,
    Box,
    Button,
    Card,
    Group,
    Stack,
    Table,
    Text,
    TextInput,
    rem,
} from '@mantine/core'
import { IconClipboard } from '@tabler/icons-react'
import { notifications } from '@mantine/notifications'

type PreflightData = {
    collected_at?: string
    diagnostics?: Record<string, any>
    winget?: {
        available?: boolean
        needs_bootstrap?: boolean
        actionable_message?: string | null
        resolution?: Record<string, any>
    }
    installed_software?: {
        method?: string
        total_found?: number
        returned?: number
        truncated?: boolean
        items?: Array<{
            name?: string
            version?: string
            publisher?: string
            install_date?: string
            uninstall_string?: string
        }>
        error?: string
    }
    network?: {
        total_adapters?: number
        filtered_inactive_count?: number
        adapters?: Array<{
            name?: string
            status?: string
            mac_address?: string
            link_speed?: string
            interface_description?: string
        }>
        ip_addresses?: Array<{
            interface_alias?: string
            address_family?: string
            ip_address?: string
            prefix_length?: number
        }>
        dns_servers?: Array<{
            interface_alias?: string
            address_family?: string
            server_addresses?: string[]
        }>
        raw_ipconfig?: string
        errors?: string[]
    }
}

type Props = {
    data: PreflightData
    rawJson: string
}

export default function PreflightReportViewer({ data, rawJson }: Props) {
    const [softwareSearch, setSoftwareSearch] = useState('')
    const [showInactiveAdapters, setShowInactiveAdapters] = useState(false)

    const pillStyles = {
        root: {
            paddingTop: rem(6),
            paddingBottom: rem(6),
            paddingLeft: rem(10),
            paddingRight: rem(10),
            borderRadius: rem(10),
        },
        label: { lineHeight: 1 },
    } as const

    const copyToClipboard = (text: string, label: string) => {
        navigator.clipboard.writeText(text).then(() => {
            notifications.show({ message: `${label} copied to clipboard`, color: 'olive' })
        })
    }

    // Handle case where data might be nested under a "data" key or have been wrapped
    const normalizedData: PreflightData = (data as any)?.data ?? data ?? {}

    // Debug log
    console.debug('PreflightReportViewer data:', { raw: data, normalized: normalizedData })

    const winget = normalizedData.winget || {}
    const software = normalizedData.installed_software || {}
    const network = normalizedData.network || {}
    const activeAdapters = (network.adapters || []).filter((adapter) => String(adapter.status || '').toLowerCase() === 'up')
    const displayedAdapters = showInactiveAdapters ? (network.adapters || []) : activeAdapters

    const filteredSoftware = (software.items || []).filter((item) => {
        if (!softwareSearch.trim()) return true
        const search = softwareSearch.toLowerCase()
        return (
            (item.name || '').toLowerCase().includes(search) ||
            (item.publisher || '').toLowerCase().includes(search) ||
            (item.version || '').toLowerCase().includes(search)
        )
    })

    return (
        <Stack gap="md">
            {/* Metadata */}
            {normalizedData.collected_at && (
                <Text fz={12} c="dimmed">
                    Collected: {new Date(normalizedData.collected_at).toLocaleString()}
                </Text>
            )}

            {/* Quick Summary */}
            <Group gap="md" wrap="wrap">
                {software.total_found !== undefined && (
                    <Box>
                        <Text fz={11} c="dimmed" tt="uppercase">Software Found</Text>
                        <Text fw={700} fz={16}>{software.total_found}</Text>
                    </Box>
                )}
                {network.adapters && (
                    <Box>
                        <Text fz={11} c="dimmed" tt="uppercase">Network Adapters</Text>
                        <Text fw={700} fz={16}>{activeAdapters.length}</Text>
                    </Box>
                )}
                {winget.available !== undefined && (
                    <Box>
                        <Text fz={11} c="dimmed" tt="uppercase">Winget</Text>
                        <Text fw={700} fz={16}>{winget.available ? '✓ Available' : '✗ Unavailable'}</Text>
                    </Box>
                )}
            </Group>

            <Accordion variant="separated" radius="md">
                {/* Winget Section */}
                <Accordion.Item value="winget">
                    <Accordion.Control>
                        <Group gap="sm">
                            <Text fw={600}>Winget Status</Text>
                            {winget.available !== undefined && (
                                <Badge
                                    styles={pillStyles}
                                    color={winget.available ? 'olive' : 'red'}
                                    variant="filled"
                                    size="sm"
                                >
                                    {winget.available ? 'Available' : 'Unavailable'}
                                </Badge>
                            )}
                            {winget.needs_bootstrap !== undefined && winget.needs_bootstrap && (
                                <Badge styles={pillStyles} color="yellow" variant="filled" size="sm">
                                    Needs Bootstrap
                                </Badge>
                            )}
                        </Group>
                    </Accordion.Control>
                    <Accordion.Panel>
                        <Stack gap="sm">
                            {winget.actionable_message && (
                                <Card withBorder padding="sm" radius="sm" bg="yellow.0">
                                    <Text fz={13}>{winget.actionable_message}</Text>
                                </Card>
                            )}
                            {Object.keys(winget).length === 0 ? (
                                <>
                                    <Text c="dimmed" fz={13}>
                                        No winget data available
                                    </Text>
                                    <Button
                                        size="xs"
                                        variant="light"
                                        leftSection={<IconClipboard size={14} />}
                                        onClick={() => copyToClipboard(JSON.stringify(winget, null, 2), 'Winget data')}
                                    >
                                        View Full Report JSON
                                    </Button>
                                </>
                            ) : (
                                <Group gap="xs">
                                    <Button
                                        size="xs"
                                        variant="light"
                                        leftSection={<IconClipboard size={14} />}
                                        onClick={() => copyToClipboard(JSON.stringify(winget, null, 2), 'Winget data')}
                                    >
                                        Copy JSON
                                    </Button>
                                </Group>
                            )}
                        </Stack>
                    </Accordion.Panel>
                </Accordion.Item>

                {/* Installed Software Section */}
                <Accordion.Item value="software">
                    <Accordion.Control>
                        <Group gap="sm">
                            <Text fw={600}>Installed Software</Text>
                            {software.total_found !== undefined && (
                                <Badge styles={pillStyles} variant="light">
                                    {software.total_found} found
                                </Badge>
                            )}
                            {software.truncated && (
                                <Badge styles={pillStyles} color="yellow" variant="filled" size="sm">
                                    Truncated
                                </Badge>
                            )}
                        </Group>
                    </Accordion.Control>
                    <Accordion.Panel>
                        <Stack gap="sm">
                            {software.error && (
                                <Card withBorder padding="sm" radius="sm" bg="red.0">
                                    <Text fz={13} c="red">
                                        Error: {software.error}
                                    </Text>
                                </Card>
                            )}

                            {software.total_found !== undefined && (
                                <Text fz={12} c="dimmed">
                                    Total: {software.total_found} | Returned: {software.returned || 0} | Method:{' '}
                                    {software.method || 'unknown'}
                                </Text>
                            )}

                            {software.items && software.items.length > 0 && (
                                <>
                                    <TextInput
                                        placeholder="Search by name, publisher, or version..."
                                        value={softwareSearch}
                                        onChange={(e) => setSoftwareSearch(e.currentTarget.value)}
                                        size="xs"
                                    />
                                    <Box style={{ maxHeight: 400, overflow: 'auto' }}>
                                        <Table striped highlightOnHover>
                                            <Table.Thead>
                                                <Table.Tr>
                                                    <Table.Th>Name</Table.Th>
                                                    <Table.Th>Version</Table.Th>
                                                    <Table.Th>Publisher</Table.Th>
                                                    <Table.Th>Install Date</Table.Th>
                                                </Table.Tr>
                                            </Table.Thead>
                                            <Table.Tbody>
                                                {filteredSoftware.map((item, idx) => (
                                                    <Table.Tr key={idx}>
                                                        <Table.Td>
                                                            <Text fz={12}>{item.name || '—'}</Text>
                                                        </Table.Td>
                                                        <Table.Td>
                                                            <Text fz={12}>{item.version || '—'}</Text>
                                                        </Table.Td>
                                                        <Table.Td>
                                                            <Text fz={12}>{item.publisher || '—'}</Text>
                                                        </Table.Td>
                                                        <Table.Td>
                                                            <Text fz={12}>{item.install_date || '—'}</Text>
                                                        </Table.Td>
                                                    </Table.Tr>
                                                ))}
                                            </Table.Tbody>
                                        </Table>
                                    </Box>
                                    {filteredSoftware.length !== software.items.length && (
                                        <Text fz={11} c="dimmed">
                                            Showing {filteredSoftware.length} of {software.items.length} items
                                        </Text>
                                    )}
                                </>
                            )}
                            {(!software.items || software.items.length === 0) && Object.keys(software).length === 0 && (
                                <Text c="dimmed" fz={13}>
                                    No software data available
                                </Text>
                            )}
                        </Stack>
                    </Accordion.Panel>
                </Accordion.Item>

                {/* Network Section */}
                <Accordion.Item value="network">
                    <Accordion.Control>
                        <Group gap="sm">
                            <Text fw={600}>Network Configuration</Text>
                            {network.adapters && (
                                <Badge styles={pillStyles} variant="light">
                                    {activeAdapters.length} active adapter{activeAdapters.length !== 1 ? 's' : ''}
                                </Badge>
                            )}
                        </Group>
                    </Accordion.Control>
                    <Accordion.Panel>
                        <Stack gap="sm">
                            {network.errors && network.errors.length > 0 && (
                                <Card withBorder padding="sm" radius="sm" bg="yellow.0">
                                    <Text fz={12} fw={600} mb="xs">
                                        Errors:
                                    </Text>
                                    {network.errors.map((err, idx) => (
                                        <Text key={idx} fz={11} c="dimmed">
                                            • {err}
                                        </Text>
                                    ))}
                                </Card>
                            )}

                            {(network.total_adapters !== undefined || network.filtered_inactive_count !== undefined) && (
                                <Group gap="xs">
                                    {network.total_adapters !== undefined && (
                                        <Text fz={12} c="dimmed">Total adapters seen: {network.total_adapters}</Text>
                                    )}
                                    {network.filtered_inactive_count !== undefined && network.filtered_inactive_count > 0 && (
                                        <Text fz={12} c="dimmed">Hidden inactive: {network.filtered_inactive_count}</Text>
                                    )}
                                    <Button
                                        size="xs"
                                        variant="subtle"
                                        onClick={() => setShowInactiveAdapters((v) => !v)}
                                    >
                                        {showInactiveAdapters ? 'Hide inactive' : 'Show inactive'}
                                    </Button>
                                </Group>
                            )}

                            {network.adapters && network.adapters.length > 0 && (
                                <Box>
                                    <Text fw={600} fz={13} mb="xs">
                                        Network Adapters {showInactiveAdapters ? '(all)' : '(active)'}
                                    </Text>
                                    <Table striped highlightOnHover>
                                        <Table.Thead>
                                            <Table.Tr>
                                                <Table.Th>Name</Table.Th>
                                                <Table.Th>Status</Table.Th>
                                                <Table.Th>MAC Address</Table.Th>
                                                <Table.Th>Link Speed</Table.Th>
                                            </Table.Tr>
                                        </Table.Thead>
                                        <Table.Tbody>
                                            {displayedAdapters.map((adapter, idx) => (
                                                <Table.Tr key={idx}>
                                                    <Table.Td>
                                                        <Text fz={12}>{adapter.name || '—'}</Text>
                                                    </Table.Td>
                                                    <Table.Td>
                                                        <Badge
                                                            size="sm"
                                                            color={adapter.status === 'Up' ? 'olive' : 'gray'}
                                                            variant="light"
                                                        >
                                                            {adapter.status || '—'}
                                                        </Badge>
                                                    </Table.Td>
                                                    <Table.Td>
                                                        <Text fz={11} ff="monospace">
                                                            {adapter.mac_address || '—'}
                                                        </Text>
                                                    </Table.Td>
                                                    <Table.Td>
                                                        <Text fz={12}>{adapter.link_speed || '—'}</Text>
                                                    </Table.Td>
                                                </Table.Tr>
                                            ))}
                                        </Table.Tbody>
                                    </Table>
                                </Box>
                            )}

                            {network.ip_addresses && network.ip_addresses.length > 0 && (
                                <Box>
                                    <Text fw={600} fz={13} mb="xs">
                                        IP Addresses
                                    </Text>
                                    <Table striped highlightOnHover>
                                        <Table.Thead>
                                            <Table.Tr>
                                                <Table.Th>Interface</Table.Th>
                                                <Table.Th>Family</Table.Th>
                                                <Table.Th>IP Address</Table.Th>
                                                <Table.Th>Prefix</Table.Th>
                                            </Table.Tr>
                                        </Table.Thead>
                                        <Table.Tbody>
                                            {network.ip_addresses.map((ip, idx) => (
                                                <Table.Tr key={idx}>
                                                    <Table.Td>
                                                        <Text fz={12}>{ip.interface_alias || '—'}</Text>
                                                    </Table.Td>
                                                    <Table.Td>
                                                        <Badge size="sm" variant="light">
                                                            {ip.address_family || '—'}
                                                        </Badge>
                                                    </Table.Td>
                                                    <Table.Td>
                                                        <Text fz={11} ff="monospace">
                                                            {ip.ip_address || '—'}
                                                        </Text>
                                                    </Table.Td>
                                                    <Table.Td>
                                                        <Text fz={12}>{ip.prefix_length !== undefined ? `/${ip.prefix_length}` : '—'}</Text>
                                                    </Table.Td>
                                                </Table.Tr>
                                            ))}
                                        </Table.Tbody>
                                    </Table>
                                </Box>
                            )}

                            {network.dns_servers && network.dns_servers.length > 0 && (
                                <Box>
                                    <Text fw={600} fz={13} mb="xs">
                                        DNS Servers
                                    </Text>
                                    <Table striped highlightOnHover>
                                        <Table.Thead>
                                            <Table.Tr>
                                                <Table.Th>Interface</Table.Th>
                                                <Table.Th>Family</Table.Th>
                                                <Table.Th>Servers</Table.Th>
                                            </Table.Tr>
                                        </Table.Thead>
                                        <Table.Tbody>
                                            {network.dns_servers.map((dns, idx) => (
                                                <Table.Tr key={idx}>
                                                    <Table.Td>
                                                        <Text fz={12}>{dns.interface_alias || '—'}</Text>
                                                    </Table.Td>
                                                    <Table.Td>
                                                        <Badge size="sm" variant="light">
                                                            {dns.address_family || '—'}
                                                        </Badge>
                                                    </Table.Td>
                                                    <Table.Td>
                                                        <Text fz={11} ff="monospace">
                                                            {dns.server_addresses?.join(', ') || '—'}
                                                        </Text>
                                                    </Table.Td>
                                                </Table.Tr>
                                            ))}
                                        </Table.Tbody>
                                    </Table>
                                </Box>
                            )}

                            {network.raw_ipconfig && (
                                <Box>
                                    <Text fw={600} fz={13} mb="xs">
                                        Raw ipconfig (fallback)
                                    </Text>
                                    <Card withBorder padding="sm" radius="sm" bg="gray.0">
                                        <pre style={{ whiteSpace: 'pre-wrap', margin: 0, fontSize: 11 }}>
                                            {network.raw_ipconfig}
                                        </pre>
                                    </Card>
                                </Box>
                            )}

                            {(!network.adapters || network.adapters.length === 0) && (!network.ip_addresses || network.ip_addresses.length === 0) && (!network.dns_servers || network.dns_servers.length === 0) && !network.raw_ipconfig && Object.keys(network).length === 0 && (
                                <Text c="dimmed" fz={13}>
                                    No network data available
                                </Text>
                            )}
                        </Stack>
                    </Accordion.Panel>
                </Accordion.Item>

                {/* Diagnostics Section */}
                {normalizedData.diagnostics && (
                    <Accordion.Item value="diagnostics">
                        <Accordion.Control>
                            <Text fw={600}>Agent Diagnostics</Text>
                        </Accordion.Control>
                        <Accordion.Panel>
                            <Card withBorder padding="sm" radius="sm" bg="gray.0">
                                <pre style={{ whiteSpace: 'pre-wrap', margin: 0, fontSize: 11 }}>
                                    {JSON.stringify(normalizedData.diagnostics, null, 2)}
                                </pre>
                            </Card>
                        </Accordion.Panel>
                    </Accordion.Item>
                )}
            </Accordion>

            {/* Raw JSON */}
            <Group gap="xs">
                <Button
                    size="xs"
                    variant="light"
                    leftSection={<IconClipboard size={14} />}
                    onClick={() => copyToClipboard(rawJson, 'Full report')}
                >
                    Copy Full JSON
                </Button>
            </Group>
        </Stack>
    )
}
