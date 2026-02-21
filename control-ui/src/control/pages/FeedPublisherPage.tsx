import {
  Alert,
  Button,
  Card,
  Checkbox,
  Divider,
  Group,
  List,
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
import { useEffect, useState } from 'react'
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
  const [overrideBlockedPublish, setOverrideBlockedPublish] = useState(false)
  const [overrideReason, setOverrideReason] = useState('')
  const { draft, reset } = useRevisionDraft()
  const preflightQuery = useQuery({
    queryKey: ['control', 'feed', 'publish-preflight', publishTarget],
    queryFn: () => controlApi.getRevisionPublishPreflight(publishTarget ?? ''),
    enabled: Boolean(publishOpen && publishTarget),
  })

  useEffect(() => {
    if (!publishOpen) {
      setOverrideBlockedPublish(false)
      setOverrideReason('')
    }
  }, [publishOpen])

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
    const blocked = Boolean(preflightQuery.data?.blocked)
    if (blocked && !overrideBlockedPublish) {
      notifications.show({
        color: 'red',
        title: 'Publish blocked',
        message: 'This revision has blocked items. Enable override to continue.',
      })
      return
    }
    if (blocked && overrideBlockedPublish && !overrideReason.trim()) {
      notifications.show({
        color: 'red',
        title: 'Override reason required',
        message: 'Enter a reason before forcing publish.',
      })
      return
    }
    await controlApi.publishRevision(publishTarget, {
      force: blocked && overrideBlockedPublish,
      reason: blocked && overrideBlockedPublish ? overrideReason.trim() : undefined,
    })
    notifications.show({ title: 'Revision published', message: publishTarget })
    publishModal.close()
    await revisionsQuery.refetch()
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
          {preflightQuery.isLoading ? (
            <Text size="sm" c="dimmed">
              Running preflight checks...
            </Text>
          ) : preflightQuery.isError ? (
            <Alert color="red" variant="light">
              Unable to run preflight checks. Retry before publishing.
            </Alert>
          ) : preflightQuery.data?.blocked ? (
            <>
              <Alert color="orange" variant="light">
                Publish is blocked by guardrails. Override is required.
              </Alert>
              <List size="sm" spacing={4}>
                {preflightQuery.data.issues.map((issue) => (
                  <List.Item key={`${issue.itemType}:${issue.itemId}:${issue.reason}`}>
                    {issue.itemType} {issue.name}: {issue.reason}
                  </List.Item>
                ))}
              </List>
              <Checkbox
                label="Force publish this revision"
                checked={overrideBlockedPublish}
                onChange={(event) => setOverrideBlockedPublish(event.currentTarget.checked)}
              />
              <Textarea
                label="Override reason"
                value={overrideReason}
                onChange={(event) => setOverrideReason(event.currentTarget.value)}
                disabled={!overrideBlockedPublish}
              />
            </>
          ) : preflightQuery.data && preflightQuery.data.issues.length > 0 ? (
            <Alert color="yellow" variant="light">
              {preflightQuery.data.issues.length} warning(s) detected. Publish can proceed.
            </Alert>
          ) : (
            <Alert color="green" variant="light">
              Guardrails passed.
            </Alert>
          )}
          <Group justify="flex-end">
            <Button variant="light" onClick={publishModal.close}>
              Cancel
            </Button>
            <Button
              onClick={handlePublish}
              disabled={
                preflightQuery.isLoading ||
                (Boolean(preflightQuery.data?.blocked) &&
                  (!overrideBlockedPublish || !overrideReason.trim()))
              }
            >
              Publish
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
