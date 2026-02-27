import {
  Alert,
  Badge,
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
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ChannelBadge } from '../components/Badges'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import { controlApi, type FeedReleaseStage, type FeedReleaseStatus } from '../lib/api'
import { useRevisionDraft } from '../lib/draft'

function stageColor(stage: FeedReleaseStage['status']): string {
  if (stage === 'passed') return 'green'
  if (stage === 'warning') return 'yellow'
  if (stage === 'failed') return 'red'
  if (stage === 'running') return 'blue'
  return 'gray'
}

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
  const [rolloutEnvironment, setRolloutEnvironment] = useState<'dev' | 'prod'>('prod')
  const [rolloutIncludeFrozen, setRolloutIncludeFrozen] = useState(false)
  const [releaseResult, setReleaseResult] = useState<FeedReleaseStatus | null>(null)
  const { draft, reset } = useRevisionDraft()

  const preflightQuery = useQuery({
    queryKey: ['control', 'feed', 'publish-preflight', publishTarget],
    queryFn: () => controlApi.getRevisionPublishPreflight(publishTarget ?? ''),
    enabled: Boolean(publishOpen && publishTarget),
  })

  const releaseStatusQuery = useQuery({
    queryKey: ['control', 'feed', 'release-status', publishTarget, rolloutEnvironment, rolloutIncludeFrozen],
    queryFn: () =>
      controlApi.getFeedReleaseStatus(publishTarget ?? '', {
        environment: rolloutEnvironment,
        includeFrozen: rolloutIncludeFrozen,
      }),
    enabled: Boolean(publishOpen && publishTarget),
    refetchInterval: publishOpen ? 5000 : false,
  })

  useEffect(() => {
    if (!publishOpen) {
      setOverrideBlockedPublish(false)
      setOverrideReason('')
      setRolloutEnvironment('prod')
      setRolloutIncludeFrozen(false)
      setReleaseResult(null)
    }
  }, [publishOpen])

  const effectiveRelease = useMemo(
    () => releaseResult ?? releaseStatusQuery.data ?? null,
    [releaseResult, releaseStatusQuery.data]
  )

  if (revisionsQuery.isLoading) return <LoadingState message="Loading feed revisions..." />
  if (revisionsQuery.isError || !revisionsQuery.data) {
    return <ErrorState message="Unable to load revisions." />
  }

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
    await revisionsQuery.refetch()
  }

  const handleRelease = async () => {
    if (!publishTarget) return
    const blocked = Boolean(preflightQuery.data?.blocked)
    if (blocked && !overrideBlockedPublish) {
      notifications.show({
        color: 'red',
        title: 'Release blocked',
        message: 'This revision has blocked guardrails. Enable override to continue.',
      })
      return
    }
    if (blocked && overrideBlockedPublish && !overrideReason.trim()) {
      notifications.show({
        color: 'red',
        title: 'Override reason required',
        message: 'Enter a reason before forcing release.',
      })
      return
    }
    const status = await controlApi.releaseRevision(publishTarget, {
      force: blocked && overrideBlockedPublish,
      reason: blocked && overrideBlockedPublish ? overrideReason.trim() : undefined,
      environment: rolloutEnvironment,
      includeFrozen: rolloutIncludeFrozen,
    })
    setReleaseResult(status)
    notifications.show({
      color: status.status === 'released' ? 'green' : status.status === 'failed' ? 'red' : 'yellow',
      title: status.status === 'released' ? 'Release complete' : 'Release requires attention',
      message: status.message ?? publishTarget,
    })
    await revisionsQuery.refetch()
    await releaseStatusQuery.refetch()
  }

  return (
    <Stack gap="md">
      <PageHeader
        title="Feed publisher"
        description="Draft, release, and verify global feed revisions with rollout visibility."
        rightSection={
          <Button variant="light" onClick={() => void revisionsQuery.refetch()}>
            Refresh
          </Button>
        }
      />

      <SummaryChips
        items={[
          { label: 'Revisions', value: revisionsQuery.data.length },
          { label: 'Stable', value: revisionsQuery.data.filter((item) => item.channel === 'stable').length },
          { label: 'Beta', value: revisionsQuery.data.filter((item) => item.channel === 'beta').length },
          { label: 'Draft', value: revisionsQuery.data.filter((item) => item.status === 'draft').length },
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
              onChange={(value) => setChannel((value as 'stable' | 'beta' | null) ?? 'stable')}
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
            Revisions
          </Text>
          {revisionsQuery.data.length === 0 ? (
            <EmptyState message="No revisions available." />
          ) : (
            <CompactTable>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Revision</Table.Th>
                  <Table.Th>Channel</Table.Th>
                  <Table.Th>Status</Table.Th>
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
                      <Badge variant="light" color={revision.status === 'published' ? 'green' : 'gray'}>
                        {revision.status}
                      </Badge>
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
                        Release pipeline
                      </Button>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </CompactTable>
          )}
        </Card>
      </SimpleGrid>

      <Modal opened={publishOpen} onClose={publishModal.close} title="Release pipeline" size="xl">
        <Stack>
          <Text size="sm" c="dimmed">
            Revision {publishTarget}. Run guardrails, publish, verify feed pointer, and inspect rollout snapshot.
          </Text>
          <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm">
            <Select
              label="Rollout environment"
              data={[
                { value: 'prod', label: 'prod' },
                { value: 'dev', label: 'dev' },
              ]}
              value={rolloutEnvironment}
              onChange={(value) => setRolloutEnvironment((value as 'dev' | 'prod' | null) ?? 'prod')}
            />
            <Checkbox
              mt={26}
              label="Include frozen instances in rollout snapshot"
              checked={rolloutIncludeFrozen}
              onChange={(event) => setRolloutIncludeFrozen(event.currentTarget.checked)}
            />
          </SimpleGrid>

          {preflightQuery.isLoading ? (
            <Text size="sm" c="dimmed">
              Running guardrails preflight...
            </Text>
          ) : preflightQuery.isError ? (
            <Alert color="red" variant="light">
              Unable to run preflight checks. Retry before releasing.
            </Alert>
          ) : preflightQuery.data?.blocked ? (
            <>
              <Alert color="orange" variant="light">
                Guardrails are blocked. Override is required to continue.
              </Alert>
              <List size="sm" spacing={4}>
                {preflightQuery.data.issues.map((issue) => (
                  <List.Item key={`${issue.itemType}:${issue.itemId}:${issue.reason}`}>
                    {issue.itemType} {issue.name}: {issue.reason}
                  </List.Item>
                ))}
              </List>
              <Checkbox
                label="Force release this revision"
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
          ) : null}

          <Divider />
          <Text fw={600}>Pipeline status</Text>
          {releaseStatusQuery.isLoading && !effectiveRelease ? (
            <Text size="sm" c="dimmed">
              Loading release status...
            </Text>
          ) : effectiveRelease ? (
            <Stack gap="sm">
              <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm">
                {effectiveRelease.stages.map((stage) => (
                  <Card key={stage.key} withBorder padding="sm">
                    <Group justify="space-between">
                      <Text fw={600}>{stage.label}</Text>
                      <Badge variant="light" color={stageColor(stage.status)}>
                        {stage.status.replace('_', ' ')}
                      </Badge>
                    </Group>
                    {stage.message ? (
                      <Text size="sm" c="dimmed" mt={4}>
                        {stage.message}
                      </Text>
                    ) : null}
                  </Card>
                ))}
              </SimpleGrid>
              <Card withBorder padding="sm">
                <Group justify="space-between">
                  <Text fw={600}>Rollout snapshot ({effectiveRelease.rollout.environment})</Text>
                  <Text size="xs" c="dimmed">
                    {new Date(effectiveRelease.rollout.sampledAt).toLocaleString()}
                  </Text>
                </Group>
                <SimpleGrid cols={{ base: 2, md: 6 }} mt={8}>
                  <Text size="sm">Total: {effectiveRelease.rollout.total}</Text>
                  <Text size="sm">On revision: {effectiveRelease.rollout.onRevision}</Text>
                  <Text size="sm">Out of date: {effectiveRelease.rollout.outOfDate}</Text>
                  <Text size="sm">Failed: {effectiveRelease.rollout.failed}</Text>
                  <Text size="sm">Pending: {effectiveRelease.rollout.pending}</Text>
                  <Text size="sm">Frozen: {effectiveRelease.rollout.frozen}</Text>
                </SimpleGrid>
                {effectiveRelease.rollout.failureBuckets.length > 0 ? (
                  <List size="sm" spacing={2} mt={8}>
                    {effectiveRelease.rollout.failureBuckets.map((bucket) => (
                      <List.Item key={`${bucket.reason}:${bucket.count}`}>
                        {bucket.reason}: {bucket.count}
                      </List.Item>
                    ))}
                  </List>
                ) : null}
                <Group justify="space-between" mt={8}>
                  <Text size="xs" c="dimmed">
                    {effectiveRelease.message}
                  </Text>
                  <Button component={Link} to="/instances?syncStatus=failed" size="xs" variant="light">
                    Open failed instances
                  </Button>
                </Group>
              </Card>
            </Stack>
          ) : (
            <Text size="sm" c="dimmed">
              Release status not available yet.
            </Text>
          )}

          <Group justify="flex-end">
            <Button variant="light" onClick={publishModal.close}>
              Close
            </Button>
            <Button
              onClick={handleRelease}
              disabled={
                preflightQuery.isLoading ||
                (Boolean(preflightQuery.data?.blocked) &&
                  (!overrideBlockedPublish || !overrideReason.trim()))
              }
            >
              Run release pipeline
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
