import {
  Badge,
  Box,
  Button,
  Card,
  Checkbox,
  Group,
  Menu,
  Modal,
  NumberInput,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  rem,
} from '@mantine/core'
import { IconChevronDown, IconPlus, IconSearch } from '@tabler/icons-react'
import { useDebouncedValue } from '@mantine/hooks'
import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../lib/api'
import * as adminApi from '../lib/adminApi'
import { loadSession } from '../lib/auth'
import { Link } from 'react-router-dom'
import { notifications } from '@mantine/notifications'
import RunLibraryScriptModal from '../components/library/RunLibraryScriptModal'
export default function DevicesPage() {
  const [q, setQ] = useState('')
  const [debouncedQ] = useDebouncedValue(q, 300)
  const [offset, setOffset] = useState(0)
  const limit = 50
  const [deviceGroupId, setDeviceGroupId] = useState<string>('all')
  const [statusFilter, setStatusFilter] = useState<string>('all')
  const [sortKey, setSortKey] = useState<string>('last_seen_desc')
  const [assignPolicyOpen, setAssignPolicyOpen] = useState(false)
  const [moveGroupOpen, setMoveGroupOpen] = useState(false)
  const [addDeviceOpen, setAddDeviceOpen] = useState(false)
  const [runScriptOpen, setRunScriptOpen] = useState(false)
  const [policyId, setPolicyId] = useState<string | null>(null)
  const [targetGroupId, setTargetGroupId] = useState<string | null>(null)
  const [bundleTokenKind, setBundleTokenKind] = useState<'single' | 'bulk'>('single')
  const [bundleMaxUses, setBundleMaxUses] = useState<number | ''>('')
  const [bundleDeviceKey, setBundleDeviceKey] = useState('')
  const [tokenKind, setTokenKind] = useState<'single' | 'bulk'>('single')
  const [tokenMaxUses, setTokenMaxUses] = useState<number | ''>('')
  const [tokenNote, setTokenNote] = useState('')
  const [tokenGroupId, setTokenGroupId] = useState<string | null>(null)
  const [createdToken, setCreatedToken] = useState<adminApi.CreateEnrollTokenResponse | null>(
    null
  )
  const qc = useQueryClient()

  // Holds the Ids of checked rows
  const [selectedIds, setSelectedIds] = useState<string[]>([])

  const thCenter: React.CSSProperties = { textAlign: 'center' }
  const tdCenter: React.CSSProperties = { textAlign: 'center', verticalAlign: 'middle' }

  const devicesQuery = useQuery({
    queryKey: [
      'devices',
      {
        limit,
        offset,
        include_health: true,
        q: debouncedQ,
        device_group_id: deviceGroupId,
        status: statusFilter,
        sort: sortKey,
      },
    ],
    queryFn: () =>
      api.listDevices({
        limit,
        offset,
        include_health: true,
        q: debouncedQ,
        device_group_id: deviceGroupId === 'all' ? undefined : deviceGroupId,
        status: statusFilter === 'all' ? undefined : statusFilter,
        sort: sortKey,
      }),
    staleTime: 1000 * 60 * 5, // 5 minutes
    refetchOnWindowFocus: false,
  })

  const items = (devicesQuery.data?.items ?? []) as any[]
  const total = typeof devicesQuery.data?.total === 'number' ? devicesQuery.data.total : items.length
  const tenantId = loadSession()?.tenantId ?? ''

  const deviceGroupsQuery = useQuery({
    queryKey: ['device-groups', tenantId],
    queryFn: () => api.listDeviceGroups(tenantId, { limit: 200, offset: 0 }),
    enabled: !!tenantId,
  })

  const policiesQuery = useQuery({
    queryKey: ['policies', tenantId],
    queryFn: () => api.listPolicies({ limit: 200, offset: 0, include_inactive: true }),
    enabled: !!tenantId,
  })

  useEffect(() => {
    setOffset(0)
  }, [q, deviceGroupId, statusFilter, sortKey])

  useEffect(() => {
    const visibleIds = new Set(items.map((item) => item.id))
    setSelectedIds((prev) => prev.filter((id) => visibleIds.has(id)))
  }, [items])

  useEffect(() => {
    if (!addDeviceOpen) {
      setCreatedToken(null)
    }
  }, [addDeviceOpen])

  if (devicesQuery.isLoading) {
    return <Text>Loading devices...</Text>
  }

  if (devicesQuery.isError) {
    return <Text c="red">Failed to load devices</Text>
  }

  const healthLabel = (h: any) => {
    if (!h) return 'Unknown'
    if (typeof h === 'string') return h
    if (typeof h === 'object') return String(h.status ?? 'Unknown')
    return 'unknown'
  }

  const selectedInViewCount = items.reduce(
    (acc, it) => acc + (selectedIds.includes(it.id) ? 1 : 0),
    0
  )

  const allVisibleSelected = items.length > 0 && selectedInViewCount === items.length
  const someVisibleSelected = selectedInViewCount > 0 && !allVisibleSelected
  // supports either { items: [...] } or { device_groups: [...] }
  const deviceGroups =
    (deviceGroupsQuery.data as any)?.items ??
    (deviceGroupsQuery.data as any)?.device_groups ??
    []
  const deviceGroupOptions = [
    { value: 'all', label: 'All groups' },
    ...deviceGroups.map((group: any) => ({
      value: String(group.id),
      label: String(group.name ?? group.id),
    })),
  ]
  const policyOptions = ((policiesQuery.data as any)?.items ?? []).map((policy: any) => ({
    value: String(policy.id),
    label: String(policy.name ?? policy.id),
  }))

  const healthStatus = (h: any) => {
    const raw = healthLabel(h).toLowerCase()
    if (raw === 'ok') return { label: 'Ok', color: 'olive' }
    if (raw === 'warn') return { label: 'Warn', color: 'yellow' }
    if (raw === 'offline') return { label: 'Offline', color: 'gray' }
    return { label: 'Unknown', color: 'gray' }
  }

  const runBulkAction = async (action: () => Promise<any>, successMessage: string) => {
    try {
      await action()
      setSelectedIds([])
      await qc.invalidateQueries({ queryKey: ['devices'] })
      notifications.show({ title: 'Success', message: successMessage })
    } catch (err: any) {
      notifications.show({
        title: 'Action failed',
        message: String(err?.detail || err?.message || err),
        color: 'red',
      })
    }
  }

  const handleAssignPolicy = async () => {
    if (!policyId) {
      notifications.show({ title: 'Policy required', message: 'Select a policy first.' })
      return
    }
    await runBulkAction(
      () =>
        Promise.all(
          selectedIds.map((id) =>
            api.assignPolicyTarget({
              target_kind: 'device',
              target_id: id,
              policy_id: policyId,
              priority: 50,
              mode: 'enforce',
              active: true,
            })
          )
        ),
      'Policy assigned to selected devices.'
    )
    setAssignPolicyOpen(false)
  }

  const handleMoveGroup = async () => {
    if (!tenantId || !targetGroupId) {
      notifications.show({ title: 'Group required', message: 'Select a device group first.' })
      return
    }
    await runBulkAction(
      () => api.addDeviceGroupMembers(tenantId, targetGroupId, { device_ids: selectedIds }),
      'Devices moved to group.'
    )
    setMoveGroupOpen(false)
  }

  const handleDownloadBundle = async () => {
    if (!tenantId) {
      notifications.show({ title: 'Tenant required', message: 'Select a tenant first.' })
      return
    }
    if (bundleTokenKind === 'bulk') {
      if (!bundleDeviceKey.trim()) {
        notifications.show({
          title: 'Device key required',
          message: 'Bulk bundles require a device key.',
        })
        return
      }
      if (!bundleMaxUses || Number(bundleMaxUses) < 1) {
        notifications.show({
          title: 'Max uses required',
          message: 'Bulk bundles require a max uses value.',
        })
        return
      }
    }
    try {
      const blob = await api.generateAgentInstaller(tenantId, {
        enroll_token_kind: bundleTokenKind,
        max_uses: bundleTokenKind === 'bulk' ? Number(bundleMaxUses) : undefined,
        device_key: bundleDeviceKey.trim() || undefined,
      })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = 'baseliner-agent.zip'
      link.click()
      URL.revokeObjectURL(url)
      notifications.show({ title: 'Bundle ready', message: 'Installer bundle downloaded.' })
    } catch (err: any) {
      notifications.show({
        title: 'Bundle failed',
        message: String(err?.detail || err?.message || err),
        color: 'red',
      })
    }
  }

  const handleCreateEnrollToken = async () => {
    if (!tenantId) {
      notifications.show({ title: 'Tenant required', message: 'Select a tenant first.' })
      return
    }
    if (tokenKind === 'bulk' && (!tokenMaxUses || Number(tokenMaxUses) < 1)) {
      notifications.show({
        title: 'Max uses required',
        message: 'Bulk tokens require a max uses value.',
      })
      return
    }
    try {
      const resp = await adminApi.createEnrollToken(tenantId, {
        kind: tokenKind,
        max_uses: tokenKind === 'bulk' ? Number(tokenMaxUses) : undefined,
        note: tokenNote.trim() || undefined,
        device_group_id: tokenGroupId ?? undefined,
      })
      setCreatedToken(resp)
      notifications.show({ title: 'Enroll token created', message: 'Token generated.' })
    } catch (err: any) {
      notifications.show({
        title: 'Token failed',
        message: String(err?.detail || err?.message || err),
        color: 'red',
      })
    }
  }

  const handleRunScript = async (scriptId: string, params: Record<string, any>) => {
    if (!tenantId) {
      notifications.show({ title: 'Tenant required', message: 'Select a tenant first.' })
      return
    }
    await runBulkAction(
      () => adminApi.enqueueRunLibraryScript(tenantId, selectedIds, scriptId, params),
      `Script queued for ${selectedIds.length} device(s).`
    )
    setRunScriptOpen(false)
  }

  return (
    <Stack gap="lg">
      <Modal opened={assignPolicyOpen} onClose={() => setAssignPolicyOpen(false)} title="Assign policy" centered>
        <Stack>
          <Select
            placeholder="Select policy"
            data={policyOptions}
            value={policyId}
            onChange={setPolicyId}
            searchable
            nothingFoundMessage="No policies found"
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setAssignPolicyOpen(false)}>
              Cancel
            </Button>
            <Button onClick={handleAssignPolicy} disabled={!policyId}>
              Assign
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={moveGroupOpen} onClose={() => setMoveGroupOpen(false)} title="Move to group" centered>
        <Stack>
          <Select
            placeholder="Select group"
            data={deviceGroupOptions.filter((opt) => opt.value !== 'all')}
            value={targetGroupId}
            onChange={setTargetGroupId}
            searchable
            nothingFoundMessage="No groups found"
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setMoveGroupOpen(false)}>
              Cancel
            </Button>
            <Button onClick={handleMoveGroup} disabled={!targetGroupId}>
              Move
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={addDeviceOpen} onClose={() => setAddDeviceOpen(false)} title="Add device" size="lg" centered>
        <Stack>
          <Card withBorder radius="md">
            <Stack>
              <Text fw={600}>Generate installer bundle</Text>
              <Select
                label="Enroll token type"
                data={[
                  { value: 'single', label: 'Single use' },
                  { value: 'bulk', label: 'Bulk (multi-use)' },
                ]}
                value={bundleTokenKind}
                onChange={(value) => setBundleTokenKind((value as 'single' | 'bulk') ?? 'single')}
              />
              <TextInput
                label="Device key"
                placeholder="Optional for single tokens"
                value={bundleDeviceKey}
                onChange={(e) => setBundleDeviceKey(e.currentTarget.value)}
              />
              {bundleTokenKind === 'bulk' ? (
                <NumberInput
                  label="Max uses"
                  min={1}
                  value={bundleMaxUses}
                  onChange={(value) =>
                    setBundleMaxUses(typeof value === 'number' ? value : '')
                  }
                />
              ) : null}
              <Group justify="flex-end">
                <Button onClick={handleDownloadBundle}>Download bundle</Button>
              </Group>
            </Stack>
          </Card>

          <Card withBorder radius="md">
            <Stack>
              <Text fw={600}>Create enrollment token</Text>
              <Select
                label="Token type"
                data={[
                  { value: 'single', label: 'Single use' },
                  { value: 'bulk', label: 'Bulk (multi-use)' },
                ]}
                value={tokenKind}
                onChange={(value) => setTokenKind((value as 'single' | 'bulk') ?? 'single')}
              />
              {tokenKind === 'bulk' ? (
                <NumberInput
                  label="Max uses"
                  min={1}
                  value={tokenMaxUses}
                  onChange={(value) =>
                    setTokenMaxUses(typeof value === 'number' ? value : '')
                  }
                />
              ) : null}
              <Select
                label="Device group (optional)"
                data={deviceGroupOptions.filter((opt) => opt.value !== 'all')}
                value={tokenGroupId}
                onChange={setTokenGroupId}
                clearable
              />
              <TextInput
                label="Note (optional)"
                value={tokenNote}
                onChange={(e) => setTokenNote(e.currentTarget.value)}
              />
              <Group justify="flex-end">
                <Button onClick={handleCreateEnrollToken}>Create token</Button>
              </Group>
              {createdToken ? (
                <Card withBorder radius="md" bg="gray.0">
                  <Stack gap="xs">
                    <Text fw={600}>New token (show once)</Text>
                    <Text size="sm">Token: {createdToken.token}</Text>
                    {createdToken.kind === 'bulk' && createdToken.token_id ? (
                      <Text size="sm">Bulk token ID: {createdToken.token_id}</Text>
                    ) : null}
                    {createdToken.bulk_secret ? (
                      <Text size="sm">Bulk secret: {createdToken.bulk_secret}</Text>
                    ) : null}
                    {createdToken.bulk_token_instructions ? (
                      <Text size="sm">{createdToken.bulk_token_instructions}</Text>
                    ) : null}
                  </Stack>
                </Card>
              ) : null}
            </Stack>
          </Card>
        </Stack>
      </Modal>

      <RunLibraryScriptModal
        opened={runScriptOpen}
        onClose={() => setRunScriptOpen(false)}
        onSubmit={handleRunScript}
        deviceCount={selectedIds.length}
      />

      {/* (A) PAGE HEADER */}
      <Group justify="space-between" align="flex-end" wrap="nowrap">
        <Box>
          <Text fw={800} fz={28} lh={1.1}>
            Devices
          </Text>
          <Text c="gray.7" fz={14} mt={4}>
            View and manage enrolled endpoints
          </Text>
        </Box>

        {/* OPENS ENROLL MODAL/PAGE & BULK ACTIONS */}
        <Group gap="sm">
          <Menu shadow="md" width={220} position="bottom-end">
            <Menu.Target>
              <Button
                variant="default"
                radius="md"
                rightSection={<IconChevronDown size={16} />}
                disabled={selectedIds.length === 0}
              >
                Actions
              </Button>
            </Menu.Target>

            <Menu.Dropdown>
              <Menu.Item
                onClick={() => {
                  setAssignPolicyOpen(true)
                }}
              >
                Assign policy
              </Menu.Item>

              <Menu.Item onClick={() => setMoveGroupOpen(true)} disabled={!tenantId || deviceGroups.length === 0}>
                Move to group
              </Menu.Item>

              <Menu.Item onClick={() => setRunScriptOpen(true)}>
                Run library script
              </Menu.Item>

              <Menu.Item
                onClick={() =>
                  runBulkAction(
                    () => Promise.all(selectedIds.map((id) => api.revokeDeviceToken(id))),
                    'Tokens revoked for selected devices.'
                  )
                }
              >
                Revoke token
              </Menu.Item>

              <Menu.Divider />

              <Menu.Item
                color="red"
                onClick={() => {
                  if (!window.confirm(`Delete ${selectedIds.length} device(s)?`)) return
                  runBulkAction(
                    () => Promise.all(selectedIds.map((id) => api.deleteDevice(id))),
                    'Selected devices deleted.'
                  )
                }}
              >
                Delete devices
              </Menu.Item>
            </Menu.Dropdown>
          </Menu>

          <Button leftSection={<IconPlus size={16} />} radius="md" color="olive" onClick={() => setAddDeviceOpen(true)}>
            Add device
          </Button>
        </Group>
      </Group>

      {/* (B) CONTROLS ROW */}
      <Card withBorder radius="md" shadow="sm" bg="gray.0">
        <SimpleGrid cols={{ base: 1, sm: 2, md: 4 }} spacing="md" verticalSpacing="md">
          <TextInput
            value={q}
            onChange={(e) => setQ(e.currentTarget.value)}
            placeholder="Search by hostname, IP address, or serial number..."
            leftSection={<IconSearch size={16} />}
            radius="md"
          />

          <Select
            placeholder="Device group"
            radius="md"
            data={deviceGroupOptions}
            value={deviceGroupId}
            onChange={(value) => setDeviceGroupId(value ?? 'all')}
            clearable={false}
          />

          <Select
            placeholder="Status"
            radius="md"
            data={[
              { value: 'all', label: 'All' },
              { value: 'active', label: 'Active' },
              { value: 'deleted', label: 'Deleted' },
            ]}
            value={statusFilter}
            onChange={(value) => setStatusFilter(value ?? 'all')}
            clearable={false}
          />

          <Select
            placeholder="Sort"
            radius="md"
            data={[
              { value: 'last_seen_desc', label: 'Last seen (Newest)' },
              { value: 'last_seen_asc', label: 'Last seen (Oldest)' },
              { value: 'hostname_asc', label: 'Hostname (A-Z)' },
            ]}
            value={sortKey}
            onChange={(value) => setSortKey(value ?? 'last_seen_desc')}
          />
        </SimpleGrid>
      </Card>

      {/* (C) DEVICES TABLE */}
      <Card withBorder radius="md" shadow="sm" bg="gray.0">
        <Table verticalSpacing="md" highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th style={{ width: 44 }}>
                <Checkbox aria-label="Select all devices"
                  checked={allVisibleSelected}
                  indeterminate={someVisibleSelected}
                  onChange={(e) => {
                    if (e.currentTarget.checked) {
                      setSelectedIds(items.map((d) => d.id))
                    } else {
                      setSelectedIds([])
                    }
                  }}
                />
              </Table.Th>

              <Table.Th>Devices</Table.Th>
              <Table.Th style={thCenter}>Status</Table.Th>
              <Table.Th style={thCenter}>Last Seen</Table.Th>
              <Table.Th style={thCenter}>Last Run</Table.Th>
              <Table.Th style={thCenter}>Health</Table.Th>
            </Table.Tr>
          </Table.Thead>

          <Table.Tbody>
            {items.map((d) => {
              const checked = selectedIds.includes(d.id)

              const groupNames = Array.isArray(d.device_group_names)
                ? d.device_group_names
                : d.device_group_name
                  ? [d.device_group_name]
                  : []
              const groupText = groupNames.length > 0 ? groupNames.filter(Boolean).join(', ') : '-'

              const thCenter: React.CSSProperties = { textAlign: 'center' }
              const tdCenter: React.CSSProperties = { textAlign: 'center', verticalAlign: 'middle' }

              const pillStyles = {
                root: {
                  paddingTop: rem(6),
                  paddingBottom: rem(6),
                  paddingLeft: rem(10),
                  paddingRight: rem(10),
                  borderRadius: rem(10),
                  display: 'inline-flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                },
                label: { lineHeight: 1 },
              } as const

              return (
                <Table.Tr key={d.id}>
                  <Table.Td>
                    <Checkbox
                      aria-label={`Select device ${d.hostname}`}
                      checked={checked}
                      onChange={(e) => {
                        const on = e.currentTarget.checked
                        setSelectedIds((prev) =>
                          on ? [...prev, d.id] : prev.filter((id) => id !== d.id)
                        )
                      }}
                    />
                  </Table.Td>

                  <Table.Td>
                    <Text
                      component={Link}
                      to={`/devices/${d.id}`}
                      fw={700}
                      style={{ textDecoration: 'none', color: 'inherit' }}
                    >
                      {d.hostname}
                    </Text>
                    <Text c="gray.6" fz={12}>
                      device_key: {d.device_key}
                    </Text>

                    <Text c="gray.8" fz={12}>
                      device_group: {groupText}
                    </Text>
                  </Table.Td>

                  <Table.Td>
                    <Badge styles={pillStyles} color={d.status === 'active' ? 'olive' : 'gray'} variant="filled">
                      {d.status ?? 'Unknown'}
                    </Badge>
                  </Table.Td>

                  <Table.Td style={tdCenter}>
                    <Text c="gray.7" fz={13}>
                      {d.last_seen_at ? new Date(d.last_seen_at).toLocaleString() : '-'}
                    </Text>
                  </Table.Td>

                  <Table.Td style={tdCenter}>
                    {d.last_run?.status ? (
                      <Badge
                        styles={pillStyles}
                        color={d.last_run.status === 'succeeded' ? 'olive' : 'red'}
                        variant="filled"
                      >
                        {d.last_run.status}
                      </Badge>
                    ) : (
                      <Text c="gray.6" fz={13}>-</Text>
                    )}
                  </Table.Td>

                  <Table.Td style={tdCenter}>
                    <Badge styles={pillStyles} color={healthStatus(d.health).color} variant="filled">
                      {healthStatus(d.health).label}
                    </Badge>
                  </Table.Td>
                </Table.Tr>
              )
            })}
          </Table.Tbody>
        </Table>
      </Card>

      {/* (D) Footer / PAGINATION STUB */}
      <Group justify="space-between">
        <Text c="gray.7" fz={13}>
          Showing {items.length ? offset + 1 : 0}-{offset + items.length} of {total}
        </Text>
        <Group gap="xs">
          <Button
            variant="default"
            size="xs"
            onClick={() => setOffset(Math.max(0, offset - limit))}
            disabled={offset === 0}>
            Prev
          </Button>

          <Button variant="default"
            size="xs"
            onClick={() => setOffset(offset + limit)}
            disabled={items.length < limit}
          >
            Next
          </Button>
        </Group>
      </Group>
    </Stack>
  )
}
