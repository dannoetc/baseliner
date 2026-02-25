import { useMemo, useState } from 'react'
import {
  Badge,
  Box,
  Button,
  Card,
  Group,
  ScrollArea,
  SimpleGrid,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  rem,
} from '@mantine/core'
import { IconClipboard } from '@tabler/icons-react'
import { notifications } from '@mantine/notifications'

type PreflightData = {
  collected_at?: string
  diagnostics?: Record<string, unknown>
  winget?: {
    available?: boolean
    needs_bootstrap?: boolean
    actionable_message?: string | null
    resolution?: Record<string, unknown>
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

function copyToClipboard(text: string, label: string) {
  navigator.clipboard.writeText(text).then(() => {
    notifications.show({ message: `${label} copied to clipboard`, color: 'olive' })
  })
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

  const normalizedData: PreflightData = (data as { data?: PreflightData })?.data ?? data ?? {}
  const winget = normalizedData.winget || {}
  const software = normalizedData.installed_software || {}
  const network = normalizedData.network || {}

  const softwareItems = software.items || []
  const adapterRows = network.adapters || []
  const ipRows = network.ip_addresses || []
  const dnsRows = network.dns_servers || []

  const activeAdapters = useMemo(
    () => adapterRows.filter((adapter) => String(adapter.status || '').toLowerCase() === 'up'),
    [adapterRows]
  )
  const displayedAdapters = showInactiveAdapters ? adapterRows : activeAdapters

  const filteredSoftware = useMemo(() => {
    if (!softwareSearch.trim()) return softwareItems
    const search = softwareSearch.toLowerCase()
    return softwareItems.filter((item) => {
      return (
        (item.name || '').toLowerCase().includes(search) ||
        (item.publisher || '').toLowerCase().includes(search) ||
        (item.version || '').toLowerCase().includes(search)
      )
    })
  }, [softwareItems, softwareSearch])

  const primaryInterface = useMemo(() => {
    const preferredIp =
      ipRows.find((ip) => ip.address_family === 'IPv4') ||
      ipRows.find((ip) => ip.address_family === 'IPv6') ||
      ipRows[0]
    if (preferredIp?.interface_alias) return preferredIp.interface_alias
    return activeAdapters[0]?.name || null
  }, [activeAdapters, ipRows])

  const totalAdapters = network.total_adapters ?? adapterRows.length
  const hiddenInactive = network.filtered_inactive_count ?? Math.max(0, totalAdapters - activeAdapters.length)

  const summaryCards = [
    {
      label: 'Software found',
      value: String(software.total_found ?? softwareItems.length),
      hint: `Returned ${software.returned ?? softwareItems.length}`,
    },
    {
      label: 'Active adapters',
      value: String(activeAdapters.length),
      hint: `${totalAdapters} total`,
    },
    {
      label: 'Primary interface',
      value: primaryInterface ?? 'Unknown',
      hint: `${ipRows.length} IP entries`,
    },
    {
      label: 'Winget',
      value: winget.available ? 'Available' : 'Unavailable',
      hint: winget.needs_bootstrap ? 'Bootstrap required' : 'Ready',
    },
  ]

  return (
    <Stack gap="md">
      {normalizedData.collected_at && (
        <Text fz={12} c="dimmed">
          Collected: {new Date(normalizedData.collected_at).toLocaleString()}
        </Text>
      )}

      <SimpleGrid cols={{ base: 1, md: 2, xl: 4 }} spacing="sm">
        {summaryCards.map((card) => (
          <Card key={card.label} withBorder radius="md" bg="gray.0" padding="sm">
            <Text c="gray.6" fz={11} tt="uppercase">
              {card.label}
            </Text>
            <Text fw={800} fz={16}>
              {card.value}
            </Text>
            <Text c="dimmed" fz={11}>
              {card.hint}
            </Text>
          </Card>
        ))}
      </SimpleGrid>

      <Tabs defaultValue="overview" variant="outline" radius="md">
        <Tabs.List>
          <Tabs.Tab value="overview">Overview</Tabs.Tab>
          <Tabs.Tab value="software">Software</Tabs.Tab>
          <Tabs.Tab value="network">Network</Tabs.Tab>
          {normalizedData.diagnostics ? <Tabs.Tab value="diagnostics">Diagnostics</Tabs.Tab> : null}
          <Tabs.Tab value="raw">Raw JSON</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="overview" pt="sm">
          <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
            <Card withBorder radius="md" bg="gray.0">
              <Group justify="space-between" mb="xs">
                <Text fw={700}>Software collection</Text>
                {software.truncated ? (
                  <Badge styles={pillStyles} color="yellow" variant="filled" size="sm">
                    Truncated
                  </Badge>
                ) : null}
              </Group>
              {software.error ? (
                <Text c="red" fz={13} mb="xs">
                  {software.error}
                </Text>
              ) : null}
              <Stack gap={4}>
                <Text fz={13}>
                  <b>Method:</b> {software.method || 'unknown'}
                </Text>
                <Text fz={13}>
                  <b>Total found:</b> {software.total_found ?? softwareItems.length}
                </Text>
                <Text fz={13}>
                  <b>Returned:</b> {software.returned ?? softwareItems.length}
                </Text>
              </Stack>
            </Card>

            <Card withBorder radius="md" bg="gray.0">
              <Group justify="space-between" mb="xs">
                <Text fw={700}>Winget readiness</Text>
                <Badge
                  styles={pillStyles}
                  color={winget.available ? 'olive' : 'red'}
                  variant="filled"
                  size="sm"
                >
                  {winget.available ? 'Available' : 'Unavailable'}
                </Badge>
              </Group>
              {winget.needs_bootstrap ? (
                <Badge styles={pillStyles} color="yellow" variant="filled" size="sm" mb={8}>
                  Needs bootstrap
                </Badge>
              ) : null}
              {winget.actionable_message ? (
                <Text fz={13} mb="xs">
                  {winget.actionable_message}
                </Text>
              ) : (
                <Text c="dimmed" fz={13} mb="xs">
                  No action message from agent.
                </Text>
              )}
              <Button
                size="xs"
                variant="light"
                leftSection={<IconClipboard size={14} />}
                onClick={() => copyToClipboard(JSON.stringify(winget, null, 2), 'Winget data')}
              >
                Copy winget JSON
              </Button>
            </Card>

            <Card withBorder radius="md" bg="gray.0">
              <Text fw={700} mb="xs">
                Network posture
              </Text>
              <Stack gap={4}>
                <Text fz={13}>
                  <b>Primary interface:</b> {primaryInterface ?? 'Unknown'}
                </Text>
                <Text fz={13}>
                  <b>Active adapters:</b> {activeAdapters.length} / {totalAdapters}
                </Text>
                <Text fz={13}>
                  <b>Hidden inactive:</b> {hiddenInactive}
                </Text>
                <Text fz={13}>
                  <b>IP entries:</b> {ipRows.length}
                </Text>
                <Text fz={13}>
                  <b>DNS rows:</b> {dnsRows.length}
                </Text>
              </Stack>
            </Card>

            <Card withBorder radius="md" bg="gray.0">
              <Text fw={700} mb="xs">
                Active interfaces
              </Text>
              {activeAdapters.length === 0 ? (
                <Text c="dimmed" fz={13}>
                  No active interfaces reported.
                </Text>
              ) : (
                <Stack gap={6}>
                  {activeAdapters.slice(0, 6).map((adapter, idx) => (
                    <Group key={`${adapter.name || 'adapter'}-${idx}`} justify="space-between">
                      <Text fz={13}>{adapter.name || 'Unknown adapter'}</Text>
                      <Text c="dimmed" fz={12}>
                        {adapter.link_speed || '—'}
                      </Text>
                    </Group>
                  ))}
                </Stack>
              )}
            </Card>
          </SimpleGrid>
        </Tabs.Panel>

        <Tabs.Panel value="software" pt="sm">
          <Card withBorder radius="md" bg="gray.0">
            <Group justify="space-between" mb="sm">
              <Text fw={700}>Installed software</Text>
              <Badge styles={pillStyles} variant="light">
                {filteredSoftware.length} shown
              </Badge>
            </Group>
            <TextInput
              placeholder="Search name, publisher, or version..."
              value={softwareSearch}
              onChange={(e) => setSoftwareSearch(e.currentTarget.value)}
              size="xs"
              mb="sm"
            />
            <ScrollArea h={420} type="auto">
              <Table striped highlightOnHover>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Name</Table.Th>
                    <Table.Th>Version</Table.Th>
                    <Table.Th>Publisher</Table.Th>
                    <Table.Th>Install date</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {filteredSoftware.length === 0 ? (
                    <Table.Tr>
                      <Table.Td colSpan={4}>
                        <Text c="dimmed" fz={13}>
                          No matching software entries.
                        </Text>
                      </Table.Td>
                    </Table.Tr>
                  ) : (
                    filteredSoftware.map((item, idx) => (
                      <Table.Tr key={`${item.name || 'software'}-${idx}`}>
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
                    ))
                  )}
                </Table.Tbody>
              </Table>
            </ScrollArea>
          </Card>
        </Tabs.Panel>

        <Tabs.Panel value="network" pt="sm">
          <Stack gap="md">
            <Card withBorder radius="md" bg="gray.0">
              <Group justify="space-between">
                <Group gap="xs">
                  <Text fw={700}>Adapters</Text>
                  <Badge styles={pillStyles} variant="light">
                    {displayedAdapters.length} shown
                  </Badge>
                </Group>
                <Button size="xs" variant="subtle" onClick={() => setShowInactiveAdapters((v) => !v)}>
                  {showInactiveAdapters ? 'Hide inactive adapters' : 'Show inactive adapters'}
                </Button>
              </Group>
              <ScrollArea h={260} type="auto" mt="sm">
                <Table striped highlightOnHover>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Name</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>MAC</Table.Th>
                      <Table.Th>Speed</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {displayedAdapters.length === 0 ? (
                      <Table.Tr>
                        <Table.Td colSpan={4}>
                          <Text c="dimmed" fz={13}>
                            No adapter rows available.
                          </Text>
                        </Table.Td>
                      </Table.Tr>
                    ) : (
                      displayedAdapters.map((adapter, idx) => (
                        <Table.Tr key={`${adapter.name || 'adapter'}-${idx}`}>
                          <Table.Td>
                            <Text fz={12}>{adapter.name || '—'}</Text>
                          </Table.Td>
                          <Table.Td>
                            <Badge
                              size="sm"
                              color={String(adapter.status || '').toLowerCase() === 'up' ? 'olive' : 'gray'}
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
                      ))
                    )}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            </Card>

            <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
              <Card withBorder radius="md" bg="gray.0">
                <Text fw={700} mb="xs">
                  IP addresses
                </Text>
                <ScrollArea h={220} type="auto">
                  <Table striped highlightOnHover>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Interface</Table.Th>
                        <Table.Th>Family</Table.Th>
                        <Table.Th>Address</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {ipRows.length === 0 ? (
                        <Table.Tr>
                          <Table.Td colSpan={3}>
                            <Text c="dimmed" fz={13}>
                              No IP rows available.
                            </Text>
                          </Table.Td>
                        </Table.Tr>
                      ) : (
                        ipRows.map((ip, idx) => (
                          <Table.Tr key={`${ip.ip_address || 'ip'}-${idx}`}>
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
                                {typeof ip.prefix_length === 'number' ? `/${ip.prefix_length}` : ''}
                              </Text>
                            </Table.Td>
                          </Table.Tr>
                        ))
                      )}
                    </Table.Tbody>
                  </Table>
                </ScrollArea>
              </Card>

              <Card withBorder radius="md" bg="gray.0">
                <Text fw={700} mb="xs">
                  DNS servers
                </Text>
                <ScrollArea h={220} type="auto">
                  <Table striped highlightOnHover>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Interface</Table.Th>
                        <Table.Th>Family</Table.Th>
                        <Table.Th>Servers</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {dnsRows.length === 0 ? (
                        <Table.Tr>
                          <Table.Td colSpan={3}>
                            <Text c="dimmed" fz={13}>
                              No DNS rows available.
                            </Text>
                          </Table.Td>
                        </Table.Tr>
                      ) : (
                        dnsRows.map((dns, idx) => (
                          <Table.Tr key={`${dns.interface_alias || 'dns'}-${idx}`}>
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
                        ))
                      )}
                    </Table.Tbody>
                  </Table>
                </ScrollArea>
              </Card>
            </SimpleGrid>

            {network.errors && network.errors.length > 0 ? (
              <Card withBorder radius="md" bg="yellow.0">
                <Text fw={700} mb="xs">
                  Network collection warnings
                </Text>
                <Stack gap={4}>
                  {network.errors.map((err, idx) => (
                    <Text key={`net-err-${idx}`} fz={12} c="dimmed">
                      • {err}
                    </Text>
                  ))}
                </Stack>
              </Card>
            ) : null}

            {network.raw_ipconfig ? (
              <Card withBorder radius="md" bg="gray.0">
                <Group justify="space-between" mb="xs">
                  <Text fw={700}>Raw ipconfig fallback</Text>
                  <Button
                    size="xs"
                    variant="light"
                    leftSection={<IconClipboard size={14} />}
                    onClick={() => copyToClipboard(network.raw_ipconfig || '', 'ipconfig output')}
                  >
                    Copy
                  </Button>
                </Group>
                <ScrollArea h={220} type="auto">
                  <pre style={{ whiteSpace: 'pre-wrap', margin: 0, fontSize: 11 }}>{network.raw_ipconfig}</pre>
                </ScrollArea>
              </Card>
            ) : null}
          </Stack>
        </Tabs.Panel>

        {normalizedData.diagnostics ? (
          <Tabs.Panel value="diagnostics" pt="sm">
            <Card withBorder radius="md" bg="gray.0">
              <Group justify="space-between" mb="xs">
                <Text fw={700}>Diagnostics</Text>
                <Button
                  size="xs"
                  variant="light"
                  leftSection={<IconClipboard size={14} />}
                  onClick={() =>
                    copyToClipboard(JSON.stringify(normalizedData.diagnostics, null, 2), 'Diagnostics JSON')
                  }
                >
                  Copy
                </Button>
              </Group>
              <ScrollArea h={360} type="auto">
                <pre style={{ whiteSpace: 'pre-wrap', margin: 0, fontSize: 11 }}>
                  {JSON.stringify(normalizedData.diagnostics, null, 2)}
                </pre>
              </ScrollArea>
            </Card>
          </Tabs.Panel>
        ) : null}

        <Tabs.Panel value="raw" pt="sm">
          <Card withBorder radius="md" bg="gray.0">
            <Group justify="space-between" mb="xs">
              <Text fw={700}>Full inventory payload</Text>
              <Button
                size="xs"
                variant="light"
                leftSection={<IconClipboard size={14} />}
                onClick={() => copyToClipboard(rawJson, 'Full report JSON')}
              >
                Copy
              </Button>
            </Group>
            <ScrollArea h={420} type="auto">
              <pre style={{ whiteSpace: 'pre-wrap', margin: 0, fontSize: 11 }}>{rawJson}</pre>
            </ScrollArea>
          </Card>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  )
}
