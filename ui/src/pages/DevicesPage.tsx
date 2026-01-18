import { Badge, Box, Button, Card, Checkbox, Group, Menu, SimpleGrid, Stack, Table, Text, TextInput, rem, Select } from '@mantine/core'
import { IconChevronDown, IconPlus, IconSearch } from '@tabler/icons-react'
import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'
import { Link } from 'react-router-dom'
export default function DevicesPage() {
  const [q, setQ] = useState('')
  const [offset, setOffset] = useState(0)
  const limit = 50

  // Holds the Ids of checked rows
  const [selectedIds, setSelectedIds] = useState<string[]>([])

  const devicesQuery = useQuery({
    queryKey: ['devices', { limit, offset, include_health: true, include_groups: true }],
    queryFn: () => api.listDevices({ limit, offset, include_health: true, include_groups: true }),
  })

  const items = (devicesQuery.data?.items ?? []) as any[]
  const total = (devicesQuery.data?.total ?? items.length) as number
  console.log('first device', items[0])

  // UI-only search until server supports q=
  const filteredItems = useMemo(() => {
    const needle = q.trim().toLowerCase()
    if (!needle) return items
    return items.filter((d) => {
      const host = String(d.hostname ?? '').toLowerCase()
      const key = String(d.device_key ?? '').toLowerCase()
      return host.includes(needle) || key.includes(needle)
    })
  }, [items, q])

  if (devicesQuery.isLoading) {
    return <Text>Loading devices...</Text>
  }

  if (devicesQuery.isError) {
    return <Text c="red">Failed to load devices</Text>
  }

  const healthLabel = (h: any) => {
    if (!h) return 'Unknown'
    if (typeof h === 'string') return h
    if (typeof h === 'object') return String(h.status ?? 'Unknown')
    return 'unknown'
  }

  const selectedInViewCount = filteredItems.reduce(
    (acc, it) => acc + (selectedIds.includes(it.id) ? 1 : 0),
    0
  )

  const allVisibleSelected = filteredItems.length > 0 && selectedInViewCount === filteredItems.length
  const someVisibleSelected = selectedInViewCount > 0 && !allVisibleSelected

  return (
    <Stack gap="lg">
      {/* (A) PAGE HEADER */}
      <Group justify="space-between" align="flex-end" wrap="nowrap">
        <Box>
          <Text fw={800} fz={28} lh={1.1}>
            Devices
          </Text>
          <Text c="gray.7" fz={14} mt={4}>
            View and manage enrolled endpoints
          </Text>
        </Box>

        {/* OPENS ENROLL MODAL/PAGE & BULK ACTIONS */}
        <Group gap="sm">
          <Menu shadow="md" width={220} position="bottom-end">
            <Menu.Target>
              <Button
                variant="default"
                radius="md"
                rightSection={<IconChevronDown size={16} />}
                disabled={selectedIds.length === 0}
              >
                Actions
              </Button>
            </Menu.Target>

            <Menu.Dropdown>
              <Menu.Item disabled>Assign policy</Menu.Item>
              <Menu.Item disabled>Move to group</Menu.Item>
              <Menu.Item disabled>Revoke token</Menu.Item>
              <Menu.Divider />
              <Menu.Item disabled color="red">Delete devices</Menu.Item>
            </Menu.Dropdown>
          </Menu>

          <Button leftSection={<IconPlus size={16} />} radius="md" color="olive">
            Add device
          </Button>
        </Group>
      </Group>

      {/* (B) CONTROLS ROW */}
      <Card withBorder radius="md" shadow="sm" bg="gray.0">
        <SimpleGrid cols={{ base: 1, sm: 2, md: 4 }} spacing="md" verticalSpacing="md">
          <TextInput
            value={q}
            onChange={(e) => setQ(e.currentTarget.value)}
            placeholder="Search by hostname, IP address, or serial number..."
            leftSection={<IconSearch size={16} />}
            radius="md"
          />

          <Select placeholder="Device group" radius="md" data={['All groups', 'Workstations', 'Finance', 'Engineering']} defaultValue="All groups" clearable={false} />

          <Select placeholder="Status" radius="md" data={['active', 'deleted']} clearable />

          <Select
            placeholder="Sort"
            radius="md"
            data={['Last seen (newest)', 'Last seen (Oldest)', 'Hostname (A-Z)']}
            defaultValue="Last seen (newest)"
          />
        </SimpleGrid>
      </Card>

      {/* (C) DEVICES TABLE */}
      <Card withBorder radius="md" shadow="sm" bg="gray.0">
        <Table verticalSpacing="md" highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th style={{ width: 44 }}>
                <Checkbox aria-label="Select all devices"
                  checked={allVisibleSelected}
                  indeterminate={someVisibleSelected}
                  onChange={(e) => {
                    if (e.currentTarget.checked) {
                      setSelectedIds(filteredItems.map((d) => d.id))
                    } else {
                      setSelectedIds([])
                    }
                  }}
                />
              </Table.Th>

              <Table.Th>Devices</Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>Last Seen</Table.Th>
              <Table.Th>Last Run</Table.Th>
              <Table.Th>Health</Table.Th>
            </Table.Tr>
          </Table.Thead>

          <Table.Tbody>
            {filteredItems.map((d) => {
              const checked = selectedIds.includes(d.id)

              const groupText = Array.isArray(d.device_groupds) && d.device_groups.length > 0
                ? d.device_groups.map((g: any) => g?.name).filter(Boolean).join(', ')
                : '-'

              return (
                <Table.Tr key={d.id}>
                  <Table.Td>
                    <Checkbox
                      aria-label={`Select device ${d.hostname}`}
                      checked={checked}
                      onChange={(e) => {
                        const on = e.currentTarget.checked
                        setSelectedIds((prev) =>
                          on ? [...prev, d.id] : prev.filter((id) => id !== d.id)
                        )
                      }}
                    />
                  </Table.Td>

                  <Table.Td>
                    <Text
                      component={Link}
                      to={`/devices/${d.id}`}
                      fw={700}
                      style={{ textDecoration: 'none', color: 'inherit' }}
                    >
                      {d.hostname}
                    </Text>
                    <Text c="gray.6" fz={12}>
                      device_key: {d.device_key}
                    </Text>

                    <Text c="gray.8" fz={12}>
                      device_group: {groupText}
                    </Text>
                  </Table.Td>

                  <Table.Td>
                    <Badge color={d.status === 'active' ? 'olive' : 'gray'} variant="filled">
                      {d.status ?? 'Unknown'}
                    </Badge>
                  </Table.Td>

                  <Table.Td c="gray.7">
                    {d.last_seen_at ? new Date(d.last_seen_at).toLocaleString() : '-'}
                  </Table.Td>

                  <Table.Td>
                    {d.last_run?.status ? (
                      <Badge color={d.last_run.status === 'succeeded' ? 'olive' : 'red'} variant="filled">
                        {d.last_run.status}
                      </Badge>
                    ) : (
                      <Text c="gray.6" fz={13}>-</Text>
                    )}
                  </Table.Td>

                  <Table.Td>
                    <Badge color={healthLabel(d.health) ? 'olive' : 'gray'} variant="filled">
                      {healthLabel(d.health)}
                    </Badge>
                  </Table.Td>
                </Table.Tr>
              )
            })}
          </Table.Tbody>
        </Table>
      </Card>

      {/* (D) Footer / PAGINATION STUB */}
      <Group justify="space-between">
        <Text c="gray.7" fz={13}>
          Showing 1-100 of 384
        </Text>
        <Group gap="xs">
          <Button
            variant="default"
            size="xs"
            onClick={() => setOffset(Math.max(0, offset - limit))}
            disabled={offset === 0}>
            Prev
          </Button>

          <Button variant="default"
            size="xs"
            onClick={() => setOffset(offset + limit)}
            disabled={offset + limit >= total}
          >
            Next
          </Button>
        </Group>
      </Group>
    </Stack>
  )
}