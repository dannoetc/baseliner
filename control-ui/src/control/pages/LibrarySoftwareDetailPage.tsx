import { Button, Card, Group, Stack, Table, Text } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { SupportTierBadge } from '../components/Badges'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import { ErrorState, LoadingState } from '../components/States'
import { controlApi } from '../lib/api'
import { useRevisionDraft } from '../lib/draft'

export default function LibrarySoftwareDetailPage() {
  const { softwareId } = useParams()
  const { addItem } = useRevisionDraft()

  const query = useQuery({
    queryKey: ['control', 'library', 'software', softwareId],
    queryFn: () => controlApi.getLibraryItemDetail('software', softwareId ?? ''),
    enabled: Boolean(softwareId),
  })

  if (query.isLoading) return <LoadingState message="Loading software details..." />
  if (query.isError || !query.data) return <ErrorState message="Unable to load software." />

  const item = query.data

  return (
    <Stack gap="md">
      <PageHeader
        title={item.name}
        description="GLOBAL software item"
        rightSection={
          <Button
            size="sm"
            onClick={() => addItem('software', { id: item.id, name: item.name, version: item.latestVersion })}
          >
            Add to revision draft
          </Button>
        }
      />

      <Card padding="md">
        <Group justify="space-between">
          <SupportTierBadge tier={item.supportTier} />
          <Text size="sm" c="dimmed">
            {item.deprecated ? 'Deprecated' : 'Active'}
          </Text>
        </Group>
      </Card>

      <Card padding="md">
        <Text fw={600} mb="sm">
          Versions
        </Text>
        <CompactTable>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Version</Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>Created</Table.Th>
              <Table.Th>SHA256</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {item.versions.map((version) => (
              <Table.Tr key={version.id}>
                <Table.Td>{version.version}</Table.Td>
                <Table.Td>{version.status}</Table.Td>
                <Table.Td>{new Date(version.createdAt).toLocaleDateString()}</Table.Td>
                <Table.Td>{version.sha256}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </CompactTable>
      </Card>
    </Stack>
  )
}
