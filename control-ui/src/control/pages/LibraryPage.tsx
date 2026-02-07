import {
  Anchor,
  Card,
  Group,
  SegmentedControl,
  Stack,
  Switch,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { SupportTierBadge } from '../components/Badges'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import { controlApi } from '../lib/api'

export default function LibraryPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const tab = (searchParams.get('tab') as 'software' | 'scripts') ?? 'software'
  const [search, setSearch] = useState('')
  const [supportTier, setSupportTier] = useState('')
  const [showDeprecated, setShowDeprecated] = useState(false)

  const query = useQuery({
    queryKey: ['control', 'library', tab],
    queryFn: () => controlApi.getLibraryItems(tab === 'software' ? 'software' : 'script'),
  })

  const filtered = useMemo(() => {
    if (!query.data) return []
    return query.data.filter((item) => {
      if (search && !item.name.toLowerCase().includes(search.toLowerCase())) return false
      if (supportTier && item.supportTier !== supportTier) return false
      if (!showDeprecated && item.deprecated) return false
      return true
    })
  }, [query.data, search, supportTier, showDeprecated])

  return (
    <Stack gap="md">
      <PageHeader
        title="Global library"
        description="Read-only GLOBAL software and scripts shared across instances."
      />

      <Card padding="md">
        <Group justify="space-between" align="flex-end">
          <SegmentedControl
            size="xs"
            value={tab}
            onChange={(value) => setSearchParams({ tab: value })}
            data={[
              { label: 'Software', value: 'software' },
              { label: 'Scripts', value: 'scripts' },
            ]}
          />
          <Group align="flex-end">
            <TextInput
              label="Search"
              placeholder="Search library"
              value={search}
              onChange={(event) => setSearch(event.currentTarget.value)}
            />
            <TextInput
              label="Support tier"
              placeholder="supported/community/local"
              value={supportTier}
              onChange={(event) => setSupportTier(event.currentTarget.value)}
            />
            <Switch
              label="Include deprecated"
              checked={showDeprecated}
              onChange={(event) => setShowDeprecated(event.currentTarget.checked)}
            />
          </Group>
        </Group>
      </Card>

      {query.isLoading && <LoadingState message="Loading library..." />}
      {query.isError && <ErrorState message="Unable to load library." />}
      {query.isSuccess && (
        <Card padding="md">
          {filtered.length === 0 ? (
            <EmptyState message="No library items matched your filters." />
          ) : (
            <CompactTable>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Name</Table.Th>
                  <Table.Th>Support tier</Table.Th>
                  <Table.Th>Latest version</Table.Th>
                  <Table.Th>Status</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {filtered.map((item) => (
                  <Table.Tr key={item.id}>
                    <Table.Td>
                      <Anchor
                        component={Link}
                        to={tab === 'software' ? `/library/software/${item.id}` : `/library/scripts/${item.id}`}
                      >
                        {item.name}
                      </Anchor>
                    </Table.Td>
                    <Table.Td>
                      <SupportTierBadge tier={item.supportTier} />
                    </Table.Td>
                    <Table.Td>
                      <Text size="sm">{item.latestVersion}</Text>
                    </Table.Td>
                    <Table.Td>
                      <Text size="sm">{item.deprecated ? 'Deprecated' : 'Active'}</Text>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </CompactTable>
          )}
        </Card>
      )}
    </Stack>
  )
}
