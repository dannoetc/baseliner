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

export default function ReportsPage() {
  const qc = useQueryClient()
  const session = loadSession()
  const tenantId = session?.tenantId || ''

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
        limit: 10,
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
      notifications.show({ title: 'Report export ready', message: `Export ${result.export_id} created.` })
      const blob = await api.downloadComplianceReportExport(tenantId, result.export_id)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `compliance-report-${result.export_id}.zip`
      a.click()
      URL.revokeObjectURL(url)
    },
    onError: (err: any) =>
      notifications.show({ color: 'red', title: 'Export failed', message: err?.message || 'Failed to export report bundle.' }),
  })

  const loading = policiesQ.isLoading || scorecardQ.isLoading || trendQ.isLoading || waiverQ.isLoading

  return (
    <Stack gap="md">
      <Card withBorder radius="lg" padding="md">
        <Group justify="space-between" align="end">
          <div>
            <Text size="xs" c="dimmed" fw={600} tt="uppercase">Reports</Text>
            <Title order={2} fz={22}>Compliance Reporting</Title>
            <Text size="sm" c="dimmed">Scorecards, trend analysis, waiver aging, and export artifacts.</Text>
          </div>
          <Group>
            <Button
              color="olive"
              variant="filled"
              loading={exportM.isPending}
              onClick={() => exportM.mutate()}
              disabled={!selectedBaseline}
            >
              Export ZIP (CSV + JSON)
            </Button>
          </Group>
        </Group>
      </Card>

      <Card withBorder radius="lg" padding="md">
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 5 }} spacing="sm">
          <Select
            label="Baseline pack"
            data={baselineOptions}
            value={selectedBaseline}
            onChange={(v) => setBaselinePackId(v || '')}
            searchable
            placeholder="Select baseline pack"
          />
          <Select
            label="Window"
            data={[
              { value: '7', label: 'Last 7 days' },
              { value: '30', label: 'Last 30 days' },
            ]}
            value={windowDays}
            onChange={(v) => setWindowDays((v as '7' | '30') || '30')}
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
          <Paper withBorder radius="md" p="sm" mt={24}>
            <Text size="xs" c="dimmed">Generated</Text>
            <Text fw={700}>
              {scorecardQ.data?.generated_at ? new Date(scorecardQ.data.generated_at).toLocaleString() : '—'}
            </Text>
          </Paper>
        </SimpleGrid>
      </Card>

      {loading ? (
        <Group justify="center" py="lg">
          <Loader />
        </Group>
      ) : (
        <>
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="sm">
            <Paper withBorder radius="md" p="sm">
              <Text size="xs" c="dimmed">Control pass rate</Text>
              <Text fw={800} fz={28}>{pct(scorecardQ.data?.control_pass_rate || 0)}</Text>
            </Paper>
            <Paper withBorder radius="md" p="sm">
              <Text size="xs" c="dimmed">Controls at risk</Text>
              <Text fw={800} fz={28}>{scorecardQ.data?.controls_noncompliant || 0}</Text>
            </Paper>
            <Paper withBorder radius="md" p="sm">
              <Text size="xs" c="dimmed">Devices at risk</Text>
              <Text fw={800} fz={28}>{scorecardQ.data?.devices_at_risk || 0}</Text>
            </Paper>
            <Paper withBorder radius="md" p="sm">
              <Text size="xs" c="dimmed">Active waivers</Text>
              <Text fw={800} fz={28}>{waiverQ.data?.active_total || 0}</Text>
            </Paper>
          </SimpleGrid>

          <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
            <Card withBorder radius="lg" padding="md">
              <Group justify="space-between" mb="xs">
                <Text fw={700}>Device posture trend</Text>
                <Badge color="blue" variant="light">{windowDays}d</Badge>
              </Group>
              <ScrollArea h={280}>
                <Table striped highlightOnHover>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Date</Table.Th>
                      <Table.Th>Compliant</Table.Th>
                      <Table.Th>At risk</Table.Th>
                      <Table.Th>Unknown</Table.Th>
                      <Table.Th>Control pass %</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {(trendQ.data?.points || []).map((point) => (
                      <Table.Tr key={point.date}>
                        <Table.Td>{point.date}</Table.Td>
                        <Table.Td>{point.devices_compliant}</Table.Td>
                        <Table.Td>{point.devices_noncompliant}</Table.Td>
                        <Table.Td>{point.devices_unknown}</Table.Td>
                        <Table.Td>{pct(point.control_pass_rate)}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            </Card>

            <Card withBorder radius="lg" padding="md">
              <Group justify="space-between" mb="xs">
                <Text fw={700}>Waiver aging</Text>
                <Text size="xs" c="dimmed">Approved exceptions only</Text>
              </Group>
              <Group mb="sm" gap="xs" wrap="wrap">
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
                      <Table.Th>7d</Table.Th>
                      <Table.Th>30d</Table.Th>
                      <Table.Th>Expired</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {(waiverQ.data?.controls || []).map((row) => (
                      <Table.Tr key={`${row.framework}:${row.control_id}`}>
                        <Table.Td>{row.framework} {row.control_id}</Table.Td>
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

          <Card withBorder radius="lg" padding="md">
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
                        <Badge variant="light" color={item.status === 'completed' ? 'green' : item.status === 'failed' ? 'red' : 'blue'}>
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
                            const blob = await api.downloadComplianceReportExport(tenantId, item.export_id)
                            const url = URL.createObjectURL(blob)
                            const a = document.createElement('a')
                            a.href = url
                            a.download = `compliance-report-${item.export_id}.zip`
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
    </Stack>
  )
}
