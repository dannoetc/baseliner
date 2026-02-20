import {
  Button,
  Card,
  Divider,
  Group,
  Modal,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Textarea,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useDisclosure } from '@mantine/hooks'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ChannelBadge } from '../components/Badges'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import { controlApi } from '../lib/api'
import { useRevisionDraft } from '../lib/draft'

export default function FeedPublisherPage() {
  const revisionsQuery = useQuery({
    queryKey: ['control', 'feed', 'revisions'],
    queryFn: () => controlApi.getRevisions(),
  })
  const [channel, setChannel] = useState<'stable' | 'beta'>('stable')
  const [notes, setNotes] = useState('')
  const [publishTarget, setPublishTarget] = useState<string | null>(null)
  const [publishOpen, publishModal] = useDisclosure(false)
  const { draft, reset } = useRevisionDraft()

  if (revisionsQuery.isLoading) return <LoadingState message="Loading feed revisions..." />
  if (revisionsQuery.isError || !revisionsQuery.data)
    return <ErrorState message="Unable to load revisions." />

  const handleCreateDraft = async () => {
    const response = await controlApi.createRevision({
      channel,
      notes,
      scripts: draft.scripts.map((item) => ({ id: item.id, version: item.version })),
      software: draft.software.map((item) => ({ id: item.id, version: item.version })),
    })
    notifications.show({
      title: 'Draft saved',
      message: `Created revision ${response.revision}.`,
    })
    reset()
    setNotes('')
  }

  const handlePublish = async () => {
    if (!publishTarget) return
    await controlApi.publishRevision(publishTarget)
    notifications.show({ title: 'Revision published', message: publishTarget })
    publishModal.close()
  }

  return (
    <Stack gap="md">
      <PageHeader
        title="Feed publisher"
        description="Draft and publish global feed revisions."
        rightSection={
          <Button variant="light" onClick={() => void revisionsQuery.refetch()}>
            Refresh
          </Button>
        }
      />

      <SummaryChips
        items={[
          { label: 'Revisions', value: revisionsQuery.data.length },
          {
            label: 'Stable',
            value: revisionsQuery.data.filter((item) => item.channel === 'stable').length,
          },
          {
            label: 'Beta',
            value: revisionsQuery.data.filter((item) => item.channel === 'beta').length,
          },
          {
            label: 'Draft',
            value: revisionsQuery.data.filter((item) => item.status === 'draft').length,
          },
          { label: 'Draft Software', value: draft.software.length },
          { label: 'Draft Scripts', value: draft.scripts.length },
        ]}
      />

      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
        <Card padding="md">
          <Text fw={600} mb="sm">
            Revision drafts
          </Text>
          <Stack gap="sm">
            <Select
              label="Channel"
              data={['stable', 'beta']}
              value={channel}
              onChange={(value) => setChannel(value as 'stable' | 'beta')}
            />
            <Textarea
              label="Notes"
              placeholder="Release notes"
              value={notes}
              onChange={(event) => setNotes(event.currentTarget.value)}
            />
            <Divider />
            <Group justify="space-between">
              <Text size="sm">Software selected: {draft.software.length}</Text>
              <Text size="sm">Scripts selected: {draft.scripts.length}</Text>
            </Group>
            <Group justify="flex-end">
              <Button variant="light" onClick={reset}>
                Clear
              </Button>
              <Button onClick={handleCreateDraft}>Save draft</Button>
            </Group>
          </Stack>
        </Card>

        <Card padding="md">
          <Text fw={600} mb="sm">
            Published revisions
          </Text>
          {revisionsQuery.data.length === 0 ? (
            <EmptyState message="No revisions available." />
          ) : (
            <CompactTable>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Revision</Table.Th>
                  <Table.Th>Channel</Table.Th>
                  <Table.Th>Published</Table.Th>
                  <Table.Th>Actions</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {revisionsQuery.data.map((revision) => (
                  <Table.Tr key={revision.revision}>
                    <Table.Td>
                      <Text component={Link} to={`/feed/revisions/${revision.channel}/${revision.revision}`}>
                        {revision.revision}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <ChannelBadge channel={revision.channel} />
                    </Table.Td>
                    <Table.Td>
                      <Text size="sm">{new Date(revision.publishedAt).toLocaleDateString()}</Text>
                    </Table.Td>
                    <Table.Td>
                      <Button
                        size="xs"
                        variant="light"
                        onClick={() => {
                          setPublishTarget(revision.revision)
                          publishModal.open()
                        }}
                      >
                        Publish
                      </Button>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </CompactTable>
          )}
        </Card>
      </SimpleGrid>

      <Modal opened={publishOpen} onClose={publishModal.close} title="Publish revision">
        <Stack>
          <Text size="sm" c="dimmed">
            Publish revision {publishTarget}? This will make the bundle available to all tenants.
          </Text>
          <Group justify="flex-end">
            <Button variant="light" onClick={publishModal.close}>
              Cancel
            </Button>
            <Button onClick={handlePublish}>Publish</Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
