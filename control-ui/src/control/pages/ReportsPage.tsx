import { useMemo, useState } from 'react'
import {
  Alert,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Modal,
  MultiSelect,
  Paper,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import PageHeader from '../components/PageHeader'
import { ErrorState, LoadingState } from '../components/States'
import { ApiError, controlApi } from '../lib/api'

function pct(value: number) {
  return `${Number.isFinite(value) ? value.toFixed(1) : '0.0'}%`
}

function bucketColor(value: string) {
  const n = String(value || '').toLowerCase()
  if (n.includes('expired')) return 'red'
  if (n.includes('7d')) return 'orange'
  if (n.includes('30d')) return 'yellow'
  return 'green'
}

export default function ReportsPage() {
  const qc = useQueryClient()
  const [instanceId, setInstanceId] = useState<string>('')
  const [baselinePackId, setBaselinePackId] = useState<string>('')
  const [framework, setFramework] = useState<string | null>(null)
  const [severity, setSeverity] = useState<string | null>(null)
  const [windowDays, setWindowDays] = useState<'7' | '30'>('30')
  const [grantModalOpen, setGrantModalOpen] = useState(false)
  const [grantCapabilities, setGrantCapabilities] = useState<string[]>(['view_reporting'])
  const [grantStartsAt, setGrantStartsAt] = useState<string>(() => {
    const dt = new Date()
    dt.setMinutes(0, 0, 0)
    return dt.toISOString().slice(0, 16)
  })
  const [grantExpiresAt, setGrantExpiresAt] = useState<string>(() => {
    const dt = new Date()
    dt.setHours(dt.getHours() + 4)
    dt.setMinutes(0, 0, 0)
    return dt.toISOString().slice(0, 16)
  })
  const [grantTicketRef, setGrantTicketRef] = useState('')
  const [grantReason, setGrantReason] = useState('')

  const instancesQ = useQuery({
    queryKey: ['control', 'reports', 'instances'],
    queryFn: () => controlApi.getInstances({ page: 1, pageSize: 200 }),
  })

  const selectedInstance = instanceId || instancesQ.data?.items?.[0]?.id || ''

  const packsQ = useQuery({
    queryKey: ['control', 'reports', 'baseline-packs', selectedInstance],
    enabled: !!selectedInstance,
    queryFn: () => controlApi.getInstanceComplianceBaselinePacks(selectedInstance),
  })

  const baselineOptions = useMemo(
    () =>
      (packsQ.data || []).map((pack) => ({
        value: pack.id,
        label: `${pack.name} (${pack.schema_version || '1.0'})`,
      })),
    [packsQ.data]
  )

  const selectedBaseline = baselinePackId || baselineOptions[0]?.value || ''

  const scoreQ = useQuery({
    queryKey: ['control', 'reports', 'scorecard', selectedInstance, baselinePackId, framework, severity],
    enabled: !!selectedInstance && !!selectedBaseline,
    queryFn: () =>
      controlApi.getInstanceComplianceScorecard(selectedInstance, {
        baselinePackId: selectedBaseline,
        framework: framework || undefined,
        severity: severity || undefined,
        includeExceptions: true,
      }),
  })

  const trendQ = useQuery({
    queryKey: ['control', 'reports', 'trend', selectedInstance, baselinePackId, framework, severity, windowDays],
    enabled: !!selectedInstance && !!selectedBaseline,
    queryFn: () =>
      controlApi.getInstanceComplianceDeviceTrend(selectedInstance, {
        baselinePackId: selectedBaseline,
        framework: framework || undefined,
        severity: severity || undefined,
        includeExceptions: true,
        windowDays: Number(windowDays),
      }),
  })

  const waiverQ = useQuery({
    queryKey: ['control', 'reports', 'waiver', selectedInstance, baselinePackId],
    enabled: !!selectedInstance && !!selectedBaseline,
    queryFn: () => controlApi.getInstanceComplianceWaiverAging(selectedInstance, selectedBaseline),
  })

  const exportsQ = useQuery({
    queryKey: ['control', 'reports', 'exports', selectedInstance, selectedBaseline],
    enabled: !!selectedInstance,
    queryFn: () =>
      controlApi.listInstanceComplianceExports(selectedInstance, {
        baselinePackId: selectedBaseline || undefined,
        limit: 10,
        offset: 0,
      }),
  })
  const meQ = useQuery({
    queryKey: ['control', 'auth', 'me', 'reports'],
    queryFn: controlApi.me,
  })
  const grantsQ = useQuery({
    queryKey: ['control', 'reports', 'support-grants', selectedInstance],
    enabled: !!selectedInstance,
    queryFn: () => controlApi.listSupportGrants({ instanceId: selectedInstance }),
  })

  const exportM = useMutation({
    mutationFn: async () =>
      controlApi.createInstanceComplianceExport(selectedInstance, {
        baselinePackId: selectedBaseline,
        framework: framework || undefined,
        severity: severity || undefined,
        includeExceptions: true,
        windowDays: Number(windowDays),
      }),
    onSuccess: async (result) => {
      await qc.invalidateQueries({ queryKey: ['control', 'reports', 'exports'] })
      const blob = await controlApi.downloadInstanceComplianceExport(selectedInstance, result.export_id)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `instance-compliance-report-${result.export_id}.zip`
      a.click()
      URL.revokeObjectURL(url)
      notifications.show({ message: `Report ${result.export_id} downloaded.` })
    },
    onError: (err: any) => {
      notifications.show({ color: 'red', message: err?.message || 'Failed to export instance report.' })
    },
  })
  const createGrantM = useMutation({
    mutationFn: async () =>
      controlApi.createSupportGrant({
        instanceId: selectedInstance,
        capabilities: grantCapabilities,
        startsAt: new Date(grantStartsAt).toISOString(),
        expiresAt: new Date(grantExpiresAt).toISOString(),
        reason: grantReason || undefined,
        ticketRef: grantTicketRef || undefined,
      }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['control', 'reports', 'support-grants', selectedInstance] })
      notifications.show({ color: 'green', message: 'Support grant request submitted.' })
      setGrantModalOpen(false)
      setGrantReason('')
      setGrantTicketRef('')
    },
    onError: (err: any) => {
      notifications.show({ color: 'red', message: err?.message || 'Failed to request support grant.' })
    },
  })
  const approveGrantM = useMutation({
    mutationFn: (grantId: string) => controlApi.approveSupportGrant(grantId),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['control', 'reports', 'support-grants', selectedInstance] })
      await qc.invalidateQueries({ queryKey: ['control', 'reports', 'scorecard'] })
      await qc.invalidateQueries({ queryKey: ['control', 'reports', 'trend'] })
      await qc.invalidateQueries({ queryKey: ['control', 'reports', 'waiver'] })
      notifications.show({ color: 'green', message: 'Support grant approved.' })
    },
    onError: (err: any) => {
      notifications.show({ color: 'red', message: err?.message || 'Unable to approve support grant.' })
    },
  })
  const revokeGrantM = useMutation({
    mutationFn: (grantId: string) => controlApi.revokeSupportGrant(grantId),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['control', 'reports', 'support-grants', selectedInstance] })
      notifications.show({ color: 'green', message: 'Support grant revoked.' })
    },
    onError: (err: any) => {
      notifications.show({ color: 'red', message: err?.message || 'Unable to revoke support grant.' })
    },
  })

  if (instancesQ.isLoading) return <LoadingState message="Loading instances..." />
  if (instancesQ.isError || !instancesQ.data) return <ErrorState message="Unable to load instances for reporting." />

  const instanceOptions = instancesQ.data.items.map((item) => ({
    value: item.id,
    label: `${item.customer} (${item.slug})`,
  }))
  const reportError =
    (scoreQ.error instanceof ApiError && scoreQ.error.status === 403 && scoreQ.error) ||
    (trendQ.error instanceof ApiError && trendQ.error.status === 403 && trendQ.error) ||
    (waiverQ.error instanceof ApiError && waiverQ.error.status === 403 && waiverQ.error) ||
    null
  const activeGrant = (grantsQ.data || []).find((item) => item.status === 'approved')
  const pendingGrants = (grantsQ.data || []).filter((item) => item.status === 'pending')
  const isCustomerOperator = meQ.data?.orgType === 'customer'
  const canRequestGrant = meQ.data?.orgType === 'provider' || meQ.data?.orgType === 'partner'

  return (
    <Stack gap="md">
      <PageHeader
        title="Reports"
        description="Per-instance compliance scorecards, trend lines, waiver aging, and export bundles."
        rightSection={
          <Group>
            <Button
              size="xs"
              color="olive"
              loading={exportM.isPending}
              disabled={!selectedInstance || !selectedBaseline}
              onClick={() => exportM.mutate()}
            >
              Export ZIP
            </Button>
          </Group>
        }
      />
      <Modal
        opened={grantModalOpen}
        onClose={() => setGrantModalOpen(false)}
        title="Request support grant"
        centered
      >
        <Stack gap="sm">
          <MultiSelect
            label="Capabilities"
            data={[
              { value: 'view_reporting', label: 'Reporting read access' },
              { value: 'view_instance', label: 'Instance metadata read access' },
              { value: 'view_database', label: 'Database telemetry read access' },
            ]}
            value={grantCapabilities}
            onChange={setGrantCapabilities}
            searchable
          />
          <TextInput
            label="Starts at"
            type="datetime-local"
            value={grantStartsAt}
            onChange={(event) => setGrantStartsAt(event.currentTarget.value)}
          />
          <TextInput
            label="Expires at"
            type="datetime-local"
            value={grantExpiresAt}
            onChange={(event) => setGrantExpiresAt(event.currentTarget.value)}
          />
          <TextInput
            label="Ticket reference"
            placeholder="INC-12345"
            value={grantTicketRef}
            onChange={(event) => setGrantTicketRef(event.currentTarget.value)}
          />
          <TextInput
            label="Reason"
            placeholder="Investigate compliance drift anomaly"
            value={grantReason}
            onChange={(event) => setGrantReason(event.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button variant="light" onClick={() => setGrantModalOpen(false)}>
              Cancel
            </Button>
            <Button
              color="olive"
              loading={createGrantM.isPending}
              disabled={!selectedInstance || grantCapabilities.length === 0 || !grantStartsAt || !grantExpiresAt}
              onClick={() => createGrantM.mutate()}
            >
              Request grant
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Card padding="md">
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 5 }} spacing="sm">
          <Select
            label="Instance"
            value={selectedInstance}
            onChange={(value) => setInstanceId(value || '')}
            data={instanceOptions}
            searchable
          />
          <Select
            label="Baseline pack ID"
            value={selectedBaseline}
            onChange={(value) => setBaselinePackId(value || '')}
            data={baselineOptions}
            searchable
            placeholder={packsQ.isLoading ? 'Loading baseline packs...' : 'Select baseline pack'}
          />
          <Select
            label="Window"
            value={windowDays}
            onChange={(value) => setWindowDays((value as '7' | '30') || '30')}
            data={[
              { value: '7', label: 'Last 7 days' },
              { value: '30', label: 'Last 30 days' },
            ]}
          />
          <Select
            label="Framework"
            clearable
            value={framework}
            onChange={setFramework}
            data={[
              { value: 'CIS-Controls-v8', label: 'CIS Controls v8' },
              { value: 'NIST-800-53', label: 'NIST 800-53' },
              { value: 'SOC2-TSC', label: 'SOC 2 TSC' },
            ]}
          />
          <Select
            label="Severity"
            clearable
            value={severity}
            onChange={setSeverity}
            data={[
              { value: 'critical', label: 'Critical' },
              { value: 'high', label: 'High' },
              { value: 'medium', label: 'Medium' },
              { value: 'low', label: 'Low' },
            ]}
          />
        </SimpleGrid>
      </Card>
      {reportError ? (
        <Alert color="orange" variant="light" title="Reporting access is blocked">
          <Stack gap={8}>
            <Text size="sm">
              {reportError.message || 'This production instance requires a customer-approved support grant.'}
            </Text>
            <Group gap="xs">
              {canRequestGrant ? (
                <Button size="xs" color="olive" onClick={() => setGrantModalOpen(true)}>
                  Request support grant
                </Button>
              ) : null}
              <Button size="xs" variant="light" onClick={() => void grantsQ.refetch()}>
                Refresh grants
              </Button>
            </Group>
          </Stack>
        </Alert>
      ) : null}
      <Card padding="md">
        <Group justify="space-between" mb="xs">
          <Text fw={700}>Support grant ledger</Text>
          <Group gap="xs">
            {canRequestGrant ? (
              <Button size="xs" color="olive" variant="light" onClick={() => setGrantModalOpen(true)}>
                Request grant
              </Button>
            ) : null}
            <Button size="xs" variant="light" onClick={() => void grantsQ.refetch()}>
              Refresh
            </Button>
          </Group>
        </Group>
        {activeGrant ? (
          <Text size="sm" c="dimmed" mb="sm">
            Active grant `{activeGrant.id}` expires {new Date(activeGrant.expiresAt).toLocaleString()}.
          </Text>
        ) : (
          <Text size="sm" c="dimmed" mb="sm">
            No active support grant for this instance.
          </Text>
        )}
        <ScrollArea h={180}>
          <Table striped highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Status</Table.Th>
                <Table.Th>Requested by</Table.Th>
                <Table.Th>Window</Table.Th>
                <Table.Th>Capabilities</Table.Th>
                <Table.Th>Action</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {(grantsQ.data || []).map((grant) => (
                <Table.Tr key={grant.id}>
                  <Table.Td>
                    <Badge
                      variant="light"
                      color={
                        grant.status === 'approved'
                          ? 'green'
                          : grant.status === 'pending'
                            ? 'orange'
                            : 'gray'
                      }
                    >
                      {grant.status}
                    </Badge>
                  </Table.Td>
                  <Table.Td>{grant.requestedBy}</Table.Td>
                  <Table.Td>
                    <Text size="xs">
                      {new Date(grant.startsAt).toLocaleString()} - {new Date(grant.expiresAt).toLocaleString()}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <Text size="xs">{grant.capabilities.join(', ') || '-'}</Text>
                  </Table.Td>
                  <Table.Td>
                    <Group gap={6}>
                      {isCustomerOperator && grant.status === 'pending' ? (
                        <Button
                          size="xs"
                          color="green"
                          variant="light"
                          loading={approveGrantM.isPending}
                          onClick={() => approveGrantM.mutate(grant.id)}
                        >
                          Approve
                        </Button>
                      ) : null}
                      {isCustomerOperator &&
                      (grant.status === 'approved' || grant.status === 'pending') ? (
                        <Button
                          size="xs"
                          color="red"
                          variant="light"
                          loading={revokeGrantM.isPending}
                          onClick={() => revokeGrantM.mutate(grant.id)}
                        >
                          Revoke
                        </Button>
                      ) : null}
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
              {(grantsQ.data || []).length === 0 ? (
                <Table.Tr>
                  <Table.Td colSpan={5}>
                    <Text size="sm" c="dimmed">
                      No support grants yet for this instance.
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ) : null}
            </Table.Tbody>
          </Table>
        </ScrollArea>
        {pendingGrants.length > 0 ? (
          <Text size="xs" c="dimmed" mt="xs">
            {pendingGrants.length} pending request(s) awaiting customer approval.
          </Text>
        ) : null}
      </Card>

      {!selectedBaseline ? (
        <Paper withBorder radius="md" p="md">
          <Text size="sm" c="dimmed">Select an instance with an active baseline pack to load reporting data.</Text>
        </Paper>
      ) : (
        <>
          {(scoreQ.isLoading || trendQ.isLoading || waiverQ.isLoading) ? (
            <Group justify="center" py="md"><Loader /></Group>
          ) : reportError ? (
            <Paper withBorder radius="md" p="md">
              <Text size="sm" c="dimmed">
                Reporting remains blocked until a customer approves a support grant for this instance.
              </Text>
            </Paper>
          ) : scoreQ.isError || trendQ.isError || waiverQ.isError ? (
            <ErrorState message="Unable to load instance reporting data." />
          ) : (
            <>
              <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="sm">
                <Paper withBorder radius="md" p="sm">
                  <Text size="xs" c="dimmed">Control pass rate</Text>
                  <Text fw={800} fz={26}>{pct(scoreQ.data?.control_pass_rate || 0)}</Text>
                </Paper>
                <Paper withBorder radius="md" p="sm">
                  <Text size="xs" c="dimmed">Controls at risk</Text>
                  <Text fw={800} fz={26}>{scoreQ.data?.controls_noncompliant || 0}</Text>
                </Paper>
                <Paper withBorder radius="md" p="sm">
                  <Text size="xs" c="dimmed">Devices at risk</Text>
                  <Text fw={800} fz={26}>{scoreQ.data?.devices_at_risk || 0}</Text>
                </Paper>
                <Paper withBorder radius="md" p="sm">
                  <Text size="xs" c="dimmed">Active waivers</Text>
                  <Text fw={800} fz={26}>{waiverQ.data?.active_total || 0}</Text>
                </Paper>
              </SimpleGrid>

              <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
                <Card padding="md">
                  <Group justify="space-between" mb="xs">
                    <Text fw={700}>Device posture trend</Text>
                    <Badge variant="light" color="blue">{windowDays}d</Badge>
                  </Group>
                  <ScrollArea h={260}>
                    <Table striped highlightOnHover>
                      <Table.Thead>
                        <Table.Tr>
                          <Table.Th>Date</Table.Th>
                          <Table.Th>Compliant</Table.Th>
                          <Table.Th>At risk</Table.Th>
                          <Table.Th>Unknown</Table.Th>
                          <Table.Th>Pass %</Table.Th>
                        </Table.Tr>
                      </Table.Thead>
                      <Table.Tbody>
                        {(trendQ.data?.points || []).map((row) => (
                          <Table.Tr key={row.date}>
                            <Table.Td>{row.date}</Table.Td>
                            <Table.Td>{row.devices_compliant}</Table.Td>
                            <Table.Td>{row.devices_noncompliant}</Table.Td>
                            <Table.Td>{row.devices_unknown}</Table.Td>
                            <Table.Td>{pct(row.control_pass_rate)}</Table.Td>
                          </Table.Tr>
                        ))}
                      </Table.Tbody>
                    </Table>
                  </ScrollArea>
                </Card>

                <Card padding="md">
                  <Group justify="space-between" mb="xs">
                    <Text fw={700}>Waiver aging</Text>
                    <Text size="xs" c="dimmed">Approved exceptions only</Text>
                  </Group>
                  <Group gap="xs" mb="sm">
                    {(waiverQ.data?.buckets || []).map((bucket) => (
                      <Badge key={bucket.bucket} color={bucketColor(bucket.bucket)} variant="light">
                        {bucket.bucket.replace('_', ' ')}: {bucket.count}
                      </Badge>
                    ))}
                  </Group>
                  <ScrollArea h={220}>
                    <Table striped highlightOnHover>
                      <Table.Thead>
                        <Table.Tr>
                          <Table.Th>Control</Table.Th>
                          <Table.Th>Active</Table.Th>
                          <Table.Th>7d</Table.Th>
                          <Table.Th>30d</Table.Th>
                          <Table.Th>Expired</Table.Th>
                        </Table.Tr>
                      </Table.Thead>
                      <Table.Tbody>
                        {(waiverQ.data?.controls || []).map((control) => (
                          <Table.Tr key={`${control.framework}:${control.control_id}`}>
                            <Table.Td>{control.framework} {control.control_id}</Table.Td>
                            <Table.Td>{control.active}</Table.Td>
                            <Table.Td>{control.expiring_7d}</Table.Td>
                            <Table.Td>{control.expiring_30d}</Table.Td>
                            <Table.Td>{control.expired_open}</Table.Td>
                          </Table.Tr>
                        ))}
                      </Table.Tbody>
                    </Table>
                  </ScrollArea>
                </Card>
              </SimpleGrid>

              <Card padding="md">
                <Group justify="space-between" mb="xs">
                  <Text fw={700}>Recent exports</Text>
                  <Text size="xs" c="dimmed">
                    {exportsQ.data?.total || 0} total
                  </Text>
                </Group>
                <ScrollArea h={220}>
                  <Table striped highlightOnHover>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Created</Table.Th>
                        <Table.Th>Status</Table.Th>
                        <Table.Th>Requested by</Table.Th>
                        <Table.Th>Action</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {(exportsQ.data?.items || []).map((item) => (
                        <Table.Tr key={item.export_id}>
                          <Table.Td>{new Date(item.created_at).toLocaleString()}</Table.Td>
                          <Table.Td>
                            <Badge
                              variant="light"
                              color={
                                item.status === 'completed'
                                  ? 'green'
                                  : item.status === 'failed'
                                    ? 'red'
                                    : 'blue'
                              }
                            >
                              {item.status}
                            </Badge>
                          </Table.Td>
                          <Table.Td>{item.requested_by}</Table.Td>
                          <Table.Td>
                            <Button
                              size="xs"
                              variant="light"
                              color="olive"
                              disabled={item.status !== 'completed'}
                              onClick={async () => {
                                const blob = await controlApi.downloadInstanceComplianceExport(
                                  selectedInstance,
                                  item.export_id
                                )
                                const url = URL.createObjectURL(blob)
                                const a = document.createElement('a')
                                a.href = url
                                a.download = `instance-compliance-report-${item.export_id}.zip`
                                a.click()
                                URL.revokeObjectURL(url)
                              }}
                            >
                              Download
                            </Button>
                          </Table.Td>
                        </Table.Tr>
                      ))}
                    </Table.Tbody>
                  </Table>
                </ScrollArea>
              </Card>
            </>
          )}
        </>
      )}
    </Stack>
  )
}
