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
  Text,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import PageHeader from '../components/PageHeader'
import { ErrorState, LoadingState } from '../components/States'
import { controlApi } from '../lib/api'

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

  if (instancesQ.isLoading) return <LoadingState message="Loading instances..." />
  if (instancesQ.isError || !instancesQ.data) return <ErrorState message="Unable to load instances for reporting." />

  const instanceOptions = instancesQ.data.items.map((item) => ({
    value: item.id,
    label: `${item.customer} (${item.slug})`,
  }))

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

      {!selectedBaseline ? (
        <Paper withBorder radius="md" p="md">
          <Text size="sm" c="dimmed">Select an instance with an active baseline pack to load reporting data.</Text>
        </Paper>
      ) : (
        <>
          {(scoreQ.isLoading || trendQ.isLoading || waiverQ.isLoading) ? (
            <Group justify="center" py="md"><Loader /></Group>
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
