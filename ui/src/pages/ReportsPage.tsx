import { useMemo, useState } from 'react'
import {
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Paper,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Tabs,
  Text,
  Title,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../lib/api'
import { loadSession } from '../lib/auth'

function pct(value: number) {
  return `${Number.isFinite(value) ? value.toFixed(1) : '0.0'}%`
}

function bucketColor(label: string) {
  const normalized = (label || '').toLowerCase()
  if (normalized.includes('expired')) return 'red'
  if (normalized.includes('7d')) return 'orange'
  if (normalized.includes('30d')) return 'yellow'
  return 'green'
}

function formatDateTime(value?: string | null) {
  if (!value) return '—'
  return new Date(value).toLocaleString()
}

function formatBytes(value?: number | null) {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / (1024 * 1024)).toFixed(1)} MB`
}

export default function ReportsPage() {
  const qc = useQueryClient()
  const session = loadSession()
  const tenantId = session?.tenantId || ''

  const [reportTab, setReportTab] = useState<string>('operations')
  const [baselinePackId, setBaselinePackId] = useState<string>('')
  const [framework, setFramework] = useState<string | null>(null)
  const [severity, setSeverity] = useState<string | null>(null)
  const [windowDays, setWindowDays] = useState<'7' | '30'>('30')

  const policiesQ = useQuery({
    queryKey: ['reports', 'policies'],
    enabled: !!tenantId,
    queryFn: () => api.listPolicies({ include_inactive: false, baseline_pack_only: true, limit: 500 }),
  })

  const baselineOptions = useMemo(
    () =>
      ((policiesQ.data?.items || []) as any[]).map((p) => ({
        value: String(p.id),
        label: `${p.name} (${p.schema_version || '1.0'})`,
      })),
    [policiesQ.data]
  )

  const selectedBaseline = baselinePackId || baselineOptions[0]?.value || ''

  const softwareFailuresQ = useQuery({
    queryKey: ['reports', 'ops', 'software-failures', tenantId, windowDays],
    enabled: !!tenantId,
    queryFn: () =>
      api.getOpsSoftwareFailuresReport(tenantId, {
        window_days: Number(windowDays),
        limit: 50,
        offset: 0,
      }),
  })

  const driftHotspotsQ = useQuery({
    queryKey: ['reports', 'ops', 'drift-hotspots', tenantId, windowDays],
    enabled: !!tenantId,
    queryFn: () =>
      api.getOpsDriftHotspotsReport(tenantId, {
        window_days: Number(windowDays),
        limit: 50,
        offset: 0,
      }),
  })

  const endpointInstabilityQ = useQuery({
    queryKey: ['reports', 'ops', 'endpoint-instability', tenantId, windowDays],
    enabled: !!tenantId,
    queryFn: () =>
      api.getOpsEndpointInstabilityReport(tenantId, {
        window_days: Number(windowDays),
        limit: 50,
        offset: 0,
      }),
  })

  const scorecardQ = useQuery({
    queryKey: ['reports', 'scorecard', tenantId, selectedBaseline, framework, severity],
    enabled: !!tenantId && !!selectedBaseline,
    queryFn: () =>
      api.getComplianceReportScorecard(tenantId, selectedBaseline, {
        framework: framework || undefined,
        severity: severity || undefined,
        include_exceptions: true,
      }),
  })

  const trendQ = useQuery({
    queryKey: ['reports', 'trend', tenantId, selectedBaseline, framework, severity, windowDays],
    enabled: !!tenantId && !!selectedBaseline,
    queryFn: () =>
      api.getComplianceReportDevicePostureTrend(tenantId, selectedBaseline, {
        window_days: Number(windowDays),
        framework: framework || undefined,
        severity: severity || undefined,
        include_exceptions: true,
      }),
  })

  const waiverQ = useQuery({
    queryKey: ['reports', 'waiver-aging', tenantId, selectedBaseline],
    enabled: !!tenantId && !!selectedBaseline,
    queryFn: () => api.getComplianceReportWaiverAging(tenantId, selectedBaseline),
  })

  const exportsQ = useQuery({
    queryKey: ['reports', 'exports', tenantId, selectedBaseline],
    enabled: !!tenantId,
    queryFn: () =>
      api.listComplianceReportExports(tenantId, {
        baseline_pack_id: selectedBaseline || undefined,
        limit: 25,
        offset: 0,
      }),
  })

  const exportM = useMutation({
    mutationFn: async () =>
      api.createComplianceReportExport(tenantId, {
        baseline_pack_id: selectedBaseline,
        window_days: Number(windowDays),
        framework: framework || undefined,
        severity: severity || undefined,
        include_exceptions: true,
      }),
    onSuccess: async (result) => {
      await qc.invalidateQueries({ queryKey: ['reports', 'exports'] })
      notifications.show({ title: 'Report export queued', message: `Export ${result.export_id} is ready.` })
    },
    onError: (err: any) =>
      notifications.show({
        color: 'red',
        title: 'Export failed',
        message: err?.message || 'Failed to export report bundle.',
      }),
  })

  const complianceLoading = scorecardQ.isLoading || trendQ.isLoading || waiverQ.isLoading
  const opsLoading = softwareFailuresQ.isLoading || driftHotspotsQ.isLoading || endpointInstabilityQ.isLoading

  return (
    <Stack gap="md">
      <Card withBorder radius="lg" padding="md">
        <Group justify="space-between" align="end" wrap="wrap">
          <div>
            <Title order={2} m={0} fz={18} c="gray.9">
              Reports
            </Title>
            <Text size="sm" c="dimmed">
              Operational analytics and compliance exports for each tenant instance.
            </Text>
          </div>
          <Select
            label="Window"
            data={[
              { value: '7', label: 'Last 7 days' },
              { value: '30', label: 'Last 30 days' },
            ]}
            value={windowDays}
            onChange={(value) => setWindowDays((value as '7' | '30') || '30')}
            w={170}
          />
        </Group>
      </Card>

      <Tabs value={reportTab} onChange={(value) => setReportTab(value || 'operations')}>
        <Tabs.List>
          <Tabs.Tab value="operations">Operations</Tabs.Tab>
          <Tabs.Tab value="compliance">Compliance</Tabs.Tab>
          <Tabs.Tab value="exports">Exports</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="operations" pt="md">
          {opsLoading ? (
            <Group justify="center" py="lg">
              <Loader />
            </Group>
          ) : (
            <SimpleGrid cols={{ base: 1, lg: 3 }} spacing="md">
              <Card withBorder radius="lg" padding="md">
                <Group justify="space-between" mb="xs">
                  <Text fw={700}>Software installation failures</Text>
                  <Badge color="red" variant="light">
                    {softwareFailuresQ.data?.total || 0}
                  </Badge>
                </Group>
                <ScrollArea h={300}>
                  <Table striped highlightOnHover>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Resource</Table.Th>
                        <Table.Th>Failures</Table.Th>
                        <Table.Th>Devices</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {(softwareFailuresQ.data?.items || []).map((row) => (
                        <Table.Tr key={`${row.resource_type}:${row.resource_id}`}>
                          <Table.Td>{row.resource_id}</Table.Td>
                          <Table.Td>{row.failure_events}</Table.Td>
                          <Table.Td>{row.affected_devices}</Table.Td>
                        </Table.Tr>
                      ))}
                      {(softwareFailuresQ.data?.items || []).length === 0 ? (
                        <Table.Tr>
                          <Table.Td colSpan={3}>
                            <Text size="sm" c="dimmed">
                              No software failure hotspots in this window.
                            </Text>
                          </Table.Td>
                        </Table.Tr>
                      ) : null}
                    </Table.Tbody>
                  </Table>
                </ScrollArea>
              </Card>

              <Card withBorder radius="lg" padding="md">
                <Group justify="space-between" mb="xs">
                  <Text fw={700}>Drift hotspots</Text>
                  <Badge color="orange" variant="light">
                    {driftHotspotsQ.data?.total || 0}
                  </Badge>
                </Group>
                <ScrollArea h={300}>
                  <Table striped highlightOnHover>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Resource</Table.Th>
                        <Table.Th>Events</Table.Th>
                        <Table.Th>Devices</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {(driftHotspotsQ.data?.items || []).map((row) => (
                        <Table.Tr key={`${row.resource_type}:${row.resource_id}`}>
                          <Table.Td>{row.resource_id}</Table.Td>
                          <Table.Td>{row.drift_events}</Table.Td>
                          <Table.Td>{row.affected_devices}</Table.Td>
                        </Table.Tr>
                      ))}
                      {(driftHotspotsQ.data?.items || []).length === 0 ? (
                        <Table.Tr>
                          <Table.Td colSpan={3}>
                            <Text size="sm" c="dimmed">
                              No drift hotspots in this window.
                            </Text>
                          </Table.Td>
                        </Table.Tr>
                      ) : null}
                    </Table.Tbody>
                  </Table>
                </ScrollArea>
              </Card>

              <Card withBorder radius="lg" padding="md">
                <Group justify="space-between" mb="xs">
                  <Text fw={700}>Endpoint instability</Text>
                  <Badge color="violet" variant="light">
                    {endpointInstabilityQ.data?.total || 0}
                  </Badge>
                </Group>
                <ScrollArea h={300}>
                  <Table striped highlightOnHover>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Endpoint</Table.Th>
                        <Table.Th>Score</Table.Th>
                        <Table.Th>Failed runs</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {(endpointInstabilityQ.data?.items || []).map((row) => (
                        <Table.Tr key={row.device_id}>
                          <Table.Td>{row.hostname || row.device_id}</Table.Td>
                          <Table.Td>{row.instability_score}</Table.Td>
                          <Table.Td>{row.failed_runs}</Table.Td>
                        </Table.Tr>
                      ))}
                      {(endpointInstabilityQ.data?.items || []).length === 0 ? (
                        <Table.Tr>
                          <Table.Td colSpan={3}>
                            <Text size="sm" c="dimmed">
                              No unstable endpoints in this window.
                            </Text>
                          </Table.Td>
                        </Table.Tr>
                      ) : null}
                    </Table.Tbody>
                  </Table>
                </ScrollArea>
              </Card>
            </SimpleGrid>
          )}
        </Tabs.Panel>

        <Tabs.Panel value="compliance" pt="md">
          <Stack gap="md">
            <Card withBorder radius="lg" padding="md">
              <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }} spacing="sm">
                <Select
                  label="Baseline pack"
                  data={baselineOptions}
                  value={selectedBaseline}
                  onChange={(v) => setBaselinePackId(v || '')}
                  searchable
                  placeholder="Select baseline pack"
                />
                <Select
                  label="Framework"
                  placeholder="All"
                  clearable
                  value={framework}
                  onChange={setFramework}
                  data={[
                    { value: 'CIS-Controls-v8', label: 'CIS Controls v8' },
                    { value: 'NIST-800-53', label: 'NIST 800-53' },
                    { value: 'SOC2-TSC', label: 'SOC 2 TSC' },
                    { value: 'PCI-DSS-4.0', label: 'PCI-DSS 4.0' },
                  ]}
                />
                <Select
                  label="Severity"
                  placeholder="All"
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

            {complianceLoading ? (
              <Group justify="center" py="lg">
                <Loader />
              </Group>
            ) : (
              <>
                <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="sm">
                  <Paper withBorder radius="md" p="sm">
                    <Text size="xs" c="dimmed">
                      Control pass rate
                    </Text>
                    <Text fw={800} fz={28}>
                      {pct(scorecardQ.data?.control_pass_rate || 0)}
                    </Text>
                  </Paper>
                  <Paper withBorder radius="md" p="sm">
                    <Text size="xs" c="dimmed">
                      Controls at risk
                    </Text>
                    <Text fw={800} fz={28}>
                      {scorecardQ.data?.controls_noncompliant || 0}
                    </Text>
                  </Paper>
                  <Paper withBorder radius="md" p="sm">
                    <Text size="xs" c="dimmed">
                      Devices at risk
                    </Text>
                    <Text fw={800} fz={28}>
                      {scorecardQ.data?.devices_at_risk || 0}
                    </Text>
                  </Paper>
                  <Paper withBorder radius="md" p="sm">
                    <Text size="xs" c="dimmed">
                      Active waivers
                    </Text>
                    <Text fw={800} fz={28}>
                      {waiverQ.data?.active_total || 0}
                    </Text>
                  </Paper>
                </SimpleGrid>

                <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
                  <Card withBorder radius="lg" padding="md">
                    <Group justify="space-between" mb="xs">
                      <Text fw={700}>Device posture trend</Text>
                      <Badge color="blue" variant="light">
                        {windowDays}d
                      </Badge>
                    </Group>
                    <ScrollArea h={280}>
                      <Table striped highlightOnHover>
                        <Table.Thead>
                          <Table.Tr>
                            <Table.Th>Date</Table.Th>
                            <Table.Th>Compliant</Table.Th>
                            <Table.Th>At risk</Table.Th>
                            <Table.Th>Unknown</Table.Th>
                            <Table.Th>Pass rate</Table.Th>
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

                  <Card withBorder radius="lg" padding="md">
                    <Group justify="space-between" mb="xs">
                      <Text fw={700}>Waiver aging</Text>
                      <Badge color="gray" variant="light">
                        {waiverQ.data?.controls?.length || 0} controls
                      </Badge>
                    </Group>
                    <Group mb="sm">
                      {(waiverQ.data?.buckets || []).map((bucket) => (
                        <Badge key={bucket.bucket} color={bucketColor(bucket.bucket)} variant="light">
                          {bucket.bucket.replace('_', ' ')}: {bucket.count}
                        </Badge>
                      ))}
                    </Group>
                    <ScrollArea h={240}>
                      <Table striped highlightOnHover>
                        <Table.Thead>
                          <Table.Tr>
                            <Table.Th>Control</Table.Th>
                            <Table.Th>Active</Table.Th>
                            <Table.Th>Exp 7d</Table.Th>
                            <Table.Th>Exp 30d</Table.Th>
                            <Table.Th>Expired</Table.Th>
                          </Table.Tr>
                        </Table.Thead>
                        <Table.Tbody>
                          {(waiverQ.data?.controls || []).map((row) => (
                            <Table.Tr key={`${row.framework}:${row.control_id}`}>
                              <Table.Td>
                                {row.framework} / {row.control_id}
                              </Table.Td>
                              <Table.Td>{row.active}</Table.Td>
                              <Table.Td>{row.expiring_7d}</Table.Td>
                              <Table.Td>{row.expiring_30d}</Table.Td>
                              <Table.Td>{row.expired_open}</Table.Td>
                            </Table.Tr>
                          ))}
                        </Table.Tbody>
                      </Table>
                    </ScrollArea>
                  </Card>
                </SimpleGrid>
              </>
            )}
          </Stack>
        </Tabs.Panel>

        <Tabs.Panel value="exports" pt="md">
          <Stack gap="md">
            <Card withBorder radius="lg" padding="md">
              <Group justify="space-between" align="end" wrap="wrap">
                <div>
                  <Text fw={700}>Compliance export artifacts</Text>
                  <Text size="sm" c="dimmed">
                    Exports are stored in object storage and served via short-lived signed URLs.
                  </Text>
                </div>
                <Group>
                  <Button
                    color="olive"
                    loading={exportM.isPending}
                    onClick={() => exportM.mutate()}
                    disabled={!selectedBaseline}
                  >
                    Create export
                  </Button>
                </Group>
              </Group>
            </Card>

            <Card withBorder radius="lg" padding="md">
              <ScrollArea h={360}>
                <Table striped highlightOnHover>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Export ID</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>Created</Table.Th>
                      <Table.Th>Completed</Table.Th>
                      <Table.Th>Size</Table.Th>
                      <Table.Th>Expires</Table.Th>
                      <Table.Th />
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {(exportsQ.data?.items || []).map((item) => (
                      <Table.Tr key={item.export_id}>
                        <Table.Td>{item.export_id}</Table.Td>
                        <Table.Td>
                          <Badge
                            color={
                              item.status === 'completed'
                                ? 'green'
                                : item.status === 'failed'
                                  ? 'red'
                                  : item.status === 'running'
                                    ? 'blue'
                                    : 'gray'
                            }
                            variant="light"
                          >
                            {item.status}
                          </Badge>
                        </Table.Td>
                        <Table.Td>{formatDateTime(item.created_at)}</Table.Td>
                        <Table.Td>{formatDateTime(item.completed_at)}</Table.Td>
                        <Table.Td>{formatBytes(item.file_size_bytes)}</Table.Td>
                        <Table.Td>{formatDateTime(item.expires_at)}</Table.Td>
                        <Table.Td>
                          {item.status === 'completed' ? (
                            <Button
                              size="xs"
                              variant="light"
                              component="a"
                              href={api.getComplianceReportExportDownloadPath(tenantId, item.export_id)}
                            >
                              Download
                            </Button>
                          ) : (
                            <Text size="xs" c="dimmed">
                              Waiting
                            </Text>
                          )}
                        </Table.Td>
                      </Table.Tr>
                    ))}
                    {(exportsQ.data?.items || []).length === 0 ? (
                      <Table.Tr>
                        <Table.Td colSpan={7}>
                          <Text size="sm" c="dimmed">
                            No exports generated yet.
                          </Text>
                        </Table.Td>
                      </Table.Tr>
                    ) : null}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            </Card>
          </Stack>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  )
}
