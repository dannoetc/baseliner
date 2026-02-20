import { Badge, Button, Card, Group, SimpleGrid, Stack, Table, Text } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { ChannelBadge, SupportTierBadge } from '../components/Badges'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { ErrorState, LoadingState } from '../components/States'
import { controlApi, type FeedChannel } from '../lib/api'

export default function FeedRevisionDetailPage() {
  const { channel, revision } = useParams()

  const query = useQuery({
    queryKey: ['control', 'feed', 'revision', channel, revision],
    queryFn: () => controlApi.getRevisionDetail(channel as FeedChannel, revision ?? ''),
    enabled: Boolean(channel && revision),
  })

  if (query.isLoading) return <LoadingState message="Loading revision..." />
  if (query.isError || !query.data) return <ErrorState message="Unable to load revision." />

  const detail = query.data

  return (
    <Stack gap="md">
      <PageHeader
        title={`Revision ${detail.revision}`}
        description={detail.notes}
        rightSection={
          <Group>
            <Button variant="light" onClick={() => void query.refetch()}>
              Refresh
            </Button>
            {detail.downloadUrl ? (
              <Button component="a" href={detail.downloadUrl} variant="light">
                Download bundle
              </Button>
            ) : null}
          </Group>
        }
      />

      <SummaryChips
        items={[
          { label: 'Software Items', value: detail.software.length },
          { label: 'Script Items', value: detail.scripts.length },
          { label: 'Draft State', value: detail.status === 'draft' ? 1 : 0 },
          { label: 'Published State', value: detail.status === 'published' ? 1 : 0 },
          { label: 'Stable Channel', value: detail.channel === 'stable' ? 1 : 0 },
          { label: 'Beta Channel', value: detail.channel === 'beta' ? 1 : 0 },
        ]}
      />

      <Card padding="md">
        <Group justify="space-between">
          <Group gap="xs">
            <ChannelBadge channel={detail.channel} />
            <Badge variant="light" color={detail.status === 'published' ? 'green' : 'orange'}>
              {detail.status}
            </Badge>
            <Text size="sm">Published: {new Date(detail.publishedAt).toLocaleString()}</Text>
          </Group>
          <Text size="xs" c="dimmed">
            Signature: {detail.signature}
          </Text>
        </Group>
      </Card>

      <SimpleGrid cols={{ base: 1, xl: 2 }} spacing="md">
        <Card padding="md">
          <Text fw={600} mb="sm">
            Included software
          </Text>
          <CompactTable>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Latest version</Table.Th>
                <Table.Th>Support tier</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {detail.software.map((item) => (
                <Table.Tr key={item.id}>
                  <Table.Td>{item.name}</Table.Td>
                  <Table.Td>{item.latestVersion}</Table.Td>
                  <Table.Td>
                    <SupportTierBadge tier={item.supportTier} />
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </CompactTable>
        </Card>

        <Card padding="md">
          <Text fw={600} mb="sm">
            Included scripts
          </Text>
          <CompactTable>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Latest version</Table.Th>
                <Table.Th>Support tier</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {detail.scripts.map((item) => (
                <Table.Tr key={item.id}>
                  <Table.Td>{item.name}</Table.Td>
                  <Table.Td>{item.latestVersion}</Table.Td>
                  <Table.Td>
                    <SupportTierBadge tier={item.supportTier} />
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </CompactTable>
        </Card>
      </SimpleGrid>
    </Stack>
  )
}
