import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Autocomplete, Box, Group, Loader, Stack, Table, Tabs, Text, TextInput, Title } from '@mantine/core'
import { api } from '../lib/api'
import { loadSession } from '../lib/auth'

type LibraryQuery = {
  q: string
  kind: string
}

type LibraryItem = {
  id: string
  name: string
  kind?: string
  sha256_detect?: string
  sha256_install?: string
  sha256_uninstall?: string
  updated_at?: string
}

function LibraryTable({ items }: { items: LibraryItem[] }) {
  if (items.length === 0) {
    return <Text c="dimmed">No items found.</Text>
  }

  return (
    <Table striped highlightOnHover withColumnBorders>
      <Table.Thead>
        <Table.Tr>
          <Table.Th>Name</Table.Th>
          <Table.Th>Kind</Table.Th>
          <Table.Th>SHA256 (detect/install)</Table.Th>
          <Table.Th>Updated</Table.Th>
        </Table.Tr>
      </Table.Thead>
      <Table.Tbody>
        {items.map((item) => (
          <Table.Tr key={item.id}>
            <Table.Td>{item.name}</Table.Td>
            <Table.Td>{item.kind || '—'}</Table.Td>
            <Table.Td>
              <Stack gap={4}>
                <Text size="sm" c="dimmed">
                  Detect: {item.sha256_detect || '—'}
                </Text>
                <Text size="sm" c="dimmed">
                  Install: {item.sha256_install || '—'}
                </Text>
              </Stack>
            </Table.Td>
            <Table.Td>{item.updated_at || '—'}</Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  )
}

function LibraryTab({
  label,
  enabled,
  query,
  onQueryChange,
  fetcher
}: {
  label: string
  enabled: boolean
  query: LibraryQuery
  onQueryChange: (next: LibraryQuery) => void
  fetcher: (params: Record<string, any>) => Promise<{ items: LibraryItem[] }>
}) {
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['software-library', label, query],
    queryFn: () => fetcher({ q: query.q, kind: query.kind, limit: 50, offset: 0 }),
    enabled
  })

  const options = useMemo(() => ['detect', 'install', 'uninstall', 'remediate'], [])

  return (
    <Stack>
      <Group align="flex-end">
        <TextInput
          label="Search"
          placeholder="Name or id"
          value={query.q}
          onChange={(e) => onQueryChange({ ...query, q: e.currentTarget.value })}
          maw={340}
        />
        <Autocomplete
          label="Kind"
          placeholder="Any kind"
          data={options}
          value={query.kind}
          onChange={(value) => onQueryChange({ ...query, kind: value || '' })}
          maw={220}
        />
      </Group>

      {!enabled ? (
        <Text c="dimmed">No tenant selected for this view.</Text>
      ) : isLoading ? (
        <Group>
          <Loader size="sm" />
          <Text>Loading…</Text>
        </Group>
      ) : isError ? (
        <Text c="red">{String(error)}</Text>
      ) : (
        <LibraryTable items={data?.items || []} />
      )}
    </Stack>
  )
}

export default function SoftwareLibraryPage() {
  const session = loadSession()
  const [tenantQuery, setTenantQuery] = useState<LibraryQuery>({ q: '', kind: '' })
  const [globalQuery, setGlobalQuery] = useState<LibraryQuery>({ q: '', kind: '' })

  const hasTenant = !!session?.tenantId

  return (
    <Box>
      <Title order={2} mb="md">
        Software Library
      </Title>

      <Tabs defaultValue="tenant">
        <Tabs.List>
          <Tabs.Tab value="tenant">Tenant items</Tabs.Tab>
          <Tabs.Tab value="global">Global items</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="tenant" pt="md">
          <LibraryTab
            label="tenant"
            enabled={hasTenant}
            query={tenantQuery}
            onQueryChange={setTenantQuery}
            fetcher={(params) => api.listTenantSoftwareLibrary(params)}
          />
        </Tabs.Panel>

        <Tabs.Panel value="global" pt="md">
          <LibraryTab
            label="global"
            enabled
            query={globalQuery}
            onQueryChange={setGlobalQuery}
            fetcher={(params) => api.listGlobalSoftwareLibrary(params)}
          />
        </Tabs.Panel>
      </Tabs>
    </Box>
  )
}
