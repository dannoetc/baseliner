import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Badge,
  Button,
  Card,
  Divider,
  Group,
  Modal,
  NumberInput,
  Select,
  Stack,
  Switch,
  Table,
  Text,
  TextInput,
  Textarea,
  Title,
} from '@mantine/core'
import { api, apiFetch } from '../lib/api'
import { loadSession, saveSession, type Session } from '../lib/auth'

type TenantSummary = { id: string; name: string; created_at: string; is_active: boolean }
type TenantsListResponse = { items: TenantSummary[] }
type CreateTenantResponse = { tenant: TenantSummary }
type UpdateTenantResponse = { tenant: TenantSummary }

type DeviceGroupOut = {
  id: string
  tenant_id: string
  name: string
  description?: string | null
  created_at: string
  updated_at: string
}
type DeviceGroupListResponse = { items: DeviceGroupOut[] }

type DeviceSummary = {
  id: string
  device_key?: string | null
  hostname?: string | null
}

type DeviceGroupMembership = {
  device_id: string
  group_id: string
  created_at: string
}

type EnrollTokenSummary = {
  id: string
  tenant_id: string
  created_at: string
  expires_at?: string | null
  used_at?: string | null
  revoked_at?: string | null
  note?: string | null
  status: string
  kind?: string
  max_uses?: number | null
  uses_count?: number | null
  allowed_prefix?: string | null
  allowed_tags?: string[] | null
  device_group_id?: string | null
}
type EnrollTokensListResponse = { items: EnrollTokenSummary[]; total: number; limit: number; offset: number }
type CreateEnrollTokenResponse = {
  token_id: string
  token: string
  tenant_id: string
  created_at: string
  expires_at?: string | null
  kind?: string
  max_uses?: number | null
  uses_count?: number | null
  allowed_prefix?: string | null
  allowed_tags?: string[] | null
  device_group_id?: string | null
  bulk_secret?: string | null
  bulk_token_instructions?: string | null
}
type RotateEnrollTokenSecretResponse = {
  token_id: string
  rotated_at: string
  bulk_secret: string
  bulk_token_instructions: string
}

function fmt(raw?: string | null): string {
  if (!raw) return ''
  const d = new Date(raw)
  return Number.isNaN(d.getTime()) ? raw : d.toLocaleString()
}
function errText(e: unknown): string {
  if (e instanceof Error) return e.message
  try {
    return JSON.stringify(e)
  } catch {
    return String(e)
  }
}

export default function AdminDashboardPage() {
  const qc = useQueryClient()
  const session = loadSession()

  const whoamiQuery = useQuery({
    queryKey: ['whoami'],
    queryFn: () => api.whoami(),
    staleTime: 5_000,
  })

  const adminScope = (whoamiQuery.data as any)?.admin_key?.scope as string | undefined
  const effectiveTenantId = (whoamiQuery.data as any)?.tenant_id as string | undefined

  // -------------------------
  // Tenant context (header)
  // -------------------------
  const [tenantDraft, setTenantDraft] = useState<string>(() => session?.tenantId || '')

  const applyTenantCtx = () => {
    const cur = loadSession()
    if (!cur) return
    const next: Session = { ...cur, tenantId: tenantDraft.trim() || undefined }
    saveSession(next)
    qc.invalidateQueries()
    void whoamiQuery.refetch()
  }

  // -------------------------
  // Tenants (superadmin-only)
  // -------------------------
  const tenantsQuery = useQuery({
    queryKey: ['adminTenants'],
    enabled: adminScope === 'superadmin',
    queryFn: () => apiFetch<TenantsListResponse>('/api/v1/admin/tenants'),
  })

  const tenantOptions = useMemo(() => {
    const items = tenantsQuery.data?.items ?? []
    return items.map((t) => ({ value: t.id, label: `${t.name} (${t.id.slice(0, 8)}…)` }))
  }, [tenantsQuery.data])

  const [newTenantName, setNewTenantName] = useState('')
  const [newTenantActive, setNewTenantActive] = useState(true)

  const createTenant = useMutation({
    mutationFn: async () => {
      const name = newTenantName.trim()
      if (!name) throw new Error('Tenant name required')
      return apiFetch<CreateTenantResponse>('/api/v1/admin/tenants', {
        method: 'POST',
        body: JSON.stringify({ name, is_active: newTenantActive }),
      })
    },
    onSuccess: () => {
      setNewTenantName('')
      setNewTenantActive(true)
      qc.invalidateQueries({ queryKey: ['adminTenants'] })
    },
  })

  const [editTenantOpen, setEditTenantOpen] = useState(false)
  const [editTenantId, setEditTenantId] = useState<string | null>(null)
  const [editTenantName, setEditTenantName] = useState('')
  const [editTenantActive, setEditTenantActive] = useState(true)

  const openEditTenant = (t: TenantSummary) => {
    setEditTenantId(t.id)
    setEditTenantName(t.name)
    setEditTenantActive(!!t.is_active)
    setEditTenantOpen(true)
  }

  const updateTenant = useMutation({
    mutationFn: async () => {
      if (!editTenantId) throw new Error('Missing tenant id')
      const name = editTenantName.trim()
      if (!name) throw new Error('Tenant name required')
      return apiFetch<UpdateTenantResponse>(`/api/v1/admin/tenants/${editTenantId}`, {
        method: 'PATCH',
        body: JSON.stringify({ name, is_active: editTenantActive }),
      })
    },
    onSuccess: () => {
      setEditTenantOpen(false)
      qc.invalidateQueries({ queryKey: ['adminTenants'] })
    },
  })

  // -------------------------
  // Device groups (tenant-scoped)
  // -------------------------
  const groupsQuery = useQuery({
    queryKey: ['deviceGroups', effectiveTenantId],
    enabled: !!effectiveTenantId,
    queryFn: () =>
      apiFetch<DeviceGroupListResponse>(`/api/v1/tenants/${effectiveTenantId}/device-groups`),
  })

  const devicesQuery = useQuery({
    queryKey: ['adminDevices', effectiveTenantId],
    enabled: !!effectiveTenantId,
    queryFn: async () => {
      const resp = await api.listDevices({ limit: 200, offset: 0 })
      return (resp?.items ?? resp?.devices ?? resp ?? []) as DeviceSummary[]
    },
  })

  const [newGroupName, setNewGroupName] = useState('')
  const [newGroupDesc, setNewGroupDesc] = useState('')

  const createGroup = useMutation({
    mutationFn: async () => {
      if (!effectiveTenantId) throw new Error('Set X-Tenant-ID first')
      const name = newGroupName.trim()
      if (!name) throw new Error('Group name required')
      return apiFetch<DeviceGroupOut>(`/api/v1/tenants/${effectiveTenantId}/device-groups`, {
        method: 'POST',
        body: JSON.stringify({ name, description: newGroupDesc.trim() || null, active: true }),
      })
    },
    onSuccess: () => {
      setNewGroupName('')
      setNewGroupDesc('')
      qc.invalidateQueries({ queryKey: ['deviceGroups', effectiveTenantId] })
    },
  })

  const [editGroupOpen, setEditGroupOpen] = useState(false)
  const [editGroupId, setEditGroupId] = useState<string | null>(null)
  const [editGroupName, setEditGroupName] = useState('')
  const [editGroupDesc, setEditGroupDesc] = useState('')

  const openEditGroup = (g: DeviceGroupOut) => {
    setEditGroupId(g.id)
    setEditGroupName(g.name)
    setEditGroupDesc(g.description || '')
    setEditGroupOpen(true)
  }

  const updateGroup = useMutation({
    mutationFn: async () => {
      if (!effectiveTenantId) throw new Error('Set X-Tenant-ID first')
      if (!editGroupId) throw new Error('Missing group id')
      const name = editGroupName.trim()
      if (!name) throw new Error('Group name required')
      return apiFetch<DeviceGroupOut>(
        `/api/v1/tenants/${effectiveTenantId}/device-groups/${editGroupId}`,
        {
          method: 'PATCH',
          body: JSON.stringify({ name, description: editGroupDesc.trim() || null }),
        }
      )
    },
    onSuccess: () => {
      setEditGroupOpen(false)
      qc.invalidateQueries({ queryKey: ['deviceGroups', effectiveTenantId] })
    },
  })

  const deleteGroup = useMutation({
    mutationFn: async (groupId: string) => {
      if (!effectiveTenantId) throw new Error('Set X-Tenant-ID first')
      return apiFetch(`/api/v1/tenants/${effectiveTenantId}/device-groups/${groupId}`, {
        method: 'DELETE',
      })
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['deviceGroups', effectiveTenantId] })
    },
  })

  const groupOptions = useMemo(() => {
    const items = groupsQuery.data?.items ?? []
    return items.map((g) => ({ value: g.id, label: g.name }))
  }, [groupsQuery.data])

  const groupNameById = useMemo(() => {
    const items = groupsQuery.data?.items ?? []
    return new Map(items.map((g) => [g.id, g.name]))
  }, [groupsQuery.data])

  const deviceOptions = useMemo(() => {
    const items = devicesQuery.data ?? []
    return items.map((d) => ({
      value: d.id,
      label: d.hostname ? `${d.hostname} (${d.device_key || d.id.slice(0, 8)}…)` : d.device_key || d.id,
    }))
  }, [devicesQuery.data])

  const [membershipGroupId, setMembershipGroupId] = useState<string | null>(null)
  const [membershipDeviceId, setMembershipDeviceId] = useState<string | null>(null)

  const membershipsQuery = useQuery({
    queryKey: ['deviceGroupMemberships', effectiveTenantId, membershipGroupId],
    enabled: !!effectiveTenantId && !!membershipGroupId,
    queryFn: () =>
      apiFetch<DeviceGroupMembership[]>(
        `/api/v1/tenants/${effectiveTenantId}/device-groups/${membershipGroupId}/memberships`
      ),
  })

  const addMembership = useMutation({
    mutationFn: async () => {
      if (!effectiveTenantId) throw new Error('Set X-Tenant-ID first')
      if (!membershipGroupId) throw new Error('Select a device group')
      if (!membershipDeviceId) throw new Error('Select a device')
      return apiFetch<DeviceGroupMembership[]>(
        `/api/v1/tenants/${effectiveTenantId}/device-groups/${membershipGroupId}/memberships`,
        { method: 'POST', body: JSON.stringify({ device_ids: [membershipDeviceId] }) }
      )
    },
    onSuccess: () => {
      setMembershipDeviceId(null)
      qc.invalidateQueries({ queryKey: ['deviceGroupMemberships', effectiveTenantId, membershipGroupId] })
    },
  })

  const removeMembership = useMutation({
    mutationFn: async (deviceId: string) => {
      if (!effectiveTenantId) throw new Error('Set X-Tenant-ID first')
      if (!membershipGroupId) throw new Error('Select a device group')
      return apiFetch(
        `/api/v1/tenants/${effectiveTenantId}/device-groups/${membershipGroupId}/memberships/${deviceId}`,
        { method: 'DELETE' }
      )
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['deviceGroupMemberships', effectiveTenantId, membershipGroupId] })
    },
  })

  // -------------------------
  // Enrollment tokens (tenant-scoped)
  // -------------------------
  const [tokenStatus, setTokenStatus] = useState<string>('active')

  const tokensQuery = useQuery({
    queryKey: ['enrollTokens', effectiveTenantId, tokenStatus],
    enabled: !!effectiveTenantId,
    queryFn: () => {
      const params = new URLSearchParams()
      params.set('limit', '50')
      params.set('offset', '0')
      params.set('status', tokenStatus)
      return apiFetch<EnrollTokensListResponse>(`/api/v1/admin/enroll-tokens?${params.toString()}`)
    },
  })

  const [tokenTtlSeconds, setTokenTtlSeconds] = useState<string | number>(86400)
  const [tokenKind, setTokenKind] = useState<'single' | 'bulk'>('single')
  const [tokenMaxUses, setTokenMaxUses] = useState<string | number>(3)
  const [tokenAllowedPrefix, setTokenAllowedPrefix] = useState('')
  const [tokenAllowedTags, setTokenAllowedTags] = useState('')
  const [tokenDeviceGroupId, setTokenDeviceGroupId] = useState<string | null>(null)
  const [tokenNote, setTokenNote] = useState('')
  const [lastToken, setLastToken] = useState<CreateEnrollTokenResponse | null>(null)
  const [rotatedToken, setRotatedToken] = useState<RotateEnrollTokenSecretResponse | null>(null)

  const [installerModalOpen, setInstallerModalOpen] = useState(false)
  const [installerTtlSeconds, setInstallerTtlSeconds] = useState<string | number>(3600)
  const [installerDeviceKey, setInstallerDeviceKey] = useState('')
  const [installerTags, setInstallerTags] = useState('')

  const createToken = useMutation({
    mutationFn: async () => {
      if (!effectiveTenantId) throw new Error('Set X-Tenant-ID first')
      const payload: {
        ttl_seconds?: number
        note?: string
        kind?: string
        max_uses?: number
        allowed_prefix?: string
        allowed_tags?: string[]
        device_group_id?: string
      } = {}
      if (typeof tokenTtlSeconds === 'number' && tokenTtlSeconds > 0) payload.ttl_seconds = tokenTtlSeconds
      if (tokenKind === 'bulk') payload.kind = tokenKind
      if (tokenKind === 'bulk' && typeof tokenMaxUses === 'number' && tokenMaxUses > 0)
        payload.max_uses = tokenMaxUses
      if (tokenAllowedPrefix.trim()) payload.allowed_prefix = tokenAllowedPrefix.trim()
      if (tokenAllowedTags.trim()) {
        payload.allowed_tags = tokenAllowedTags
          .split(',')
          .map((t) => t.trim())
          .filter((t) => t)
      }
      if (tokenDeviceGroupId) payload.device_group_id = tokenDeviceGroupId
      if (tokenNote.trim()) payload.note = tokenNote.trim()
      return apiFetch<CreateEnrollTokenResponse>('/api/v1/admin/enroll-tokens', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
    },
    onSuccess: (resp) => {
      setLastToken(resp)
      setRotatedToken(null)
      setTokenNote('')
      qc.invalidateQueries({ queryKey: ['enrollTokens', effectiveTenantId] })
    },
  })

  const rotateTokenSecret = useMutation({
    mutationFn: async (tokenId: string) => {
      return apiFetch<RotateEnrollTokenSecretResponse>(
        `/api/v1/admin/enroll-tokens/${tokenId}/rotate-secret`,
        {
          method: 'POST',
        }
      )
    },
    onSuccess: (resp) => {
      setRotatedToken(resp)
      qc.invalidateQueries({ queryKey: ['enrollTokens', effectiveTenantId] })
    },
  })

  const generateInstaller = useMutation({
    mutationFn: async () => {
      if (!effectiveTenantId) throw new Error('Set X-Tenant-ID first')
      const payload: any = {}
      if (typeof installerTtlSeconds === 'number' && installerTtlSeconds > 0)
        payload.ttl_seconds = installerTtlSeconds
      if (installerDeviceKey.trim()) payload.device_key = installerDeviceKey.trim()
      const tags = installerTags
        .split(',')
        .map((t) => t.trim())
        .filter((t) => t)
      if (tags.length) payload.tags = tags

      return api.generateAgentInstaller(effectiveTenantId, payload)
    },
    onSuccess: (blob) => {
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `baseliner-installer-${effectiveTenantId}.zip`
      link.click()
      URL.revokeObjectURL(url)
      setInstallerModalOpen(false)
    },
  })

  const [revokeOpen, setRevokeOpen] = useState(false)
  const [revokeId, setRevokeId] = useState<string | null>(null)
  const [revokeReason, setRevokeReason] = useState('')

  const openRevoke = (id: string) => {
    setRevokeId(id)
    setRevokeReason('')
    setRevokeOpen(true)
  }

  const revokeToken = useMutation({
    mutationFn: async () => {
      if (!revokeId) throw new Error('Missing token id')
      const payload: { reason?: string } = {}
      if (revokeReason.trim()) payload.reason = revokeReason.trim()
      return apiFetch(`/api/v1/admin/enroll-tokens/${revokeId}/revoke`, {
        method: 'POST',
        body: JSON.stringify(payload),
      })
    },
    onSuccess: () => {
      setRevokeOpen(false)
      qc.invalidateQueries({ queryKey: ['enrollTokens', effectiveTenantId] })
    },
  })

  return (
    <Stack gap="md">
      <Card withBorder radius="lg" padding="md">
        <Group justify="space-between" mb="xs">
          <div>
            <Title order={2} m={0} fz={18} c="#1F2937">
              Admin Dashboard
            </Title>
            <Text fz={12} c="dimmed">
              Skeleton UI for quick tenant / device-group / enrollment-token manipulation. Not linked in navbar (visit{' '}
              <Text component="span" fw={700}>
                /admin-dashboard
              </Text>
              ).
            </Text>
          </div>
          <Button variant="light" color="olive" onClick={() => qc.invalidateQueries()}>
            Refresh
          </Button>
        </Group>

        <Divider my="sm" />

        {whoamiQuery.isError ? <Text c="red">whoami error: {errText(whoamiQuery.error)}</Text> : null}
        {whoamiQuery.data ? (
          <Group gap="sm" wrap="wrap">
            <Badge variant="light" color="gray">
              Scope: {adminScope || 'unknown'}
            </Badge>
            <Badge variant="light" color="olive">
              Effective tenant: {effectiveTenantId || '(none)'}
            </Badge>
            <Badge variant="light" color="gray">
              Admin key tenant: {(whoamiQuery.data as any)?.admin_key?.tenant_id || '(unknown)'}
            </Badge>
          </Group>
        ) : null}

        <Stack gap="xs" mt="sm">
          <Text fz={12} c="dimmed">
            Many admin endpoints are tenant-scoped via <Text component="span" fw={700}>X-Tenant-ID</Text>. Set it here to operate on
            the right tenant.
          </Text>

          <Group align="end">
            <TextInput
              label="X-Tenant-ID"
              value={tenantDraft}
              onChange={(e) => setTenantDraft(e.currentTarget.value)}
              placeholder="<uuid> or blank"
              style={{ flex: 1 }}
            />
            <Button color="olive" onClick={applyTenantCtx}>
              Apply
            </Button>
          </Group>

          {adminScope === 'superadmin' ? (
            <Select
              label="Quick pick tenant"
              placeholder={tenantsQuery.isLoading ? 'Loading…' : 'Select a tenant'}
              data={tenantOptions}
              value={tenantDraft || null}
              searchable
              clearable
              onChange={(value) => setTenantDraft(value || '')}
              disabled={tenantsQuery.isLoading || tenantsQuery.isError}
              description={tenantsQuery.isError ? `Failed to list tenants: ${errText(tenantsQuery.error)}` : undefined}
            />
          ) : null}
        </Stack>
      </Card>

      <Card withBorder radius="lg" padding="md">
        <Group justify="space-between" mb="xs">
          <Title order={3} m={0} fz={16} c="#1F2937">
            Tenants
          </Title>
          <Badge variant="light" color={adminScope === 'superadmin' ? 'green' : 'gray'}>
            {adminScope === 'superadmin' ? 'superadmin' : 'read-only'}
          </Badge>
        </Group>

        {adminScope !== 'superadmin' ? (
          <Text fz={12} c="dimmed">
            Tenant lifecycle endpoints are superadmin-only.
          </Text>
        ) : (
          <Stack gap="sm">
            <Group align="end">
              <TextInput
                label="New tenant name"
                value={newTenantName}
                onChange={(e) => setNewTenantName(e.currentTarget.value)}
                placeholder="Acme Corp"
                style={{ flex: 1 }}
              />
              <Switch label="Active" checked={newTenantActive} onChange={(e) => setNewTenantActive(e.currentTarget.checked)} />
              <Button color="olive" loading={createTenant.isPending} onClick={() => createTenant.mutate()}>
                Create
              </Button>
            </Group>
            {createTenant.isError ? <Text c="red">Create error: {errText(createTenant.error)}</Text> : null}

            {tenantsQuery.isLoading ? <Text>Loading tenants…</Text> : null}
            {tenantsQuery.isError ? <Text c="red">Tenants error: {errText(tenantsQuery.error)}</Text> : null}

            {tenantsQuery.data ? (
              <Table highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Name</Table.Th>
                    <Table.Th>ID</Table.Th>
                    <Table.Th>Active</Table.Th>
                    <Table.Th />
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {tenantsQuery.data.items.map((t) => (
                    <Table.Tr key={t.id}>
                      <Table.Td>{t.name}</Table.Td>
                      <Table.Td>
                        <Text fz={12} c="dimmed">
                          {t.id}
                        </Text>
                      </Table.Td>
                      <Table.Td>
                        <Badge variant="light" color={t.is_active ? 'green' : 'gray'}>
                          {t.is_active ? 'Active' : 'Inactive'}
                        </Badge>
                      </Table.Td>
                      <Table.Td>
                        <Group justify="flex-end" gap="xs" wrap="nowrap">
                          <Button variant="light" size="xs" onClick={() => setTenantDraft(t.id)}>
                            Use
                          </Button>
                          <Button variant="light" size="xs" onClick={() => openEditTenant(t)}>
                            Edit
                          </Button>
                        </Group>
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            ) : null}
          </Stack>
        )}
      </Card>

      <Card withBorder radius="lg" padding="md">
        <Group justify="space-between" mb="xs">
          <Title order={3} m={0} fz={16} c="#1F2937">
            Device Groups
          </Title>
          <Badge variant="light" color="gray">
            tenant-scoped
          </Badge>
        </Group>

        <Text fz={12} c="dimmed" mb="sm">
          Operates on effective tenant: <Text component="span" fw={700}>{effectiveTenantId || 'none'}</Text>
        </Text>

        {!effectiveTenantId ? (
          <Text fz={12} c="dimmed">
            Set X-Tenant-ID first.
          </Text>
        ) : (
          <Stack gap="sm">
            <Group align="end">
              <TextInput
                label="New group name"
                value={newGroupName}
                onChange={(e) => setNewGroupName(e.currentTarget.value)}
                placeholder="QA Devices"
                style={{ flex: 1 }}
              />
              <TextInput
                label="Description (optional)"
                value={newGroupDesc}
                onChange={(e) => setNewGroupDesc(e.currentTarget.value)}
                placeholder="Used for …"
                style={{ flex: 2 }}
              />
              <Button color="olive" loading={createGroup.isPending} onClick={() => createGroup.mutate()}>
                Create
              </Button>
            </Group>

            {createGroup.isError ? <Text c="red">Create error: {errText(createGroup.error)}</Text> : null}
            {groupsQuery.isLoading ? <Text>Loading groups…</Text> : null}
            {groupsQuery.isError ? <Text c="red">Groups error: {errText(groupsQuery.error)}</Text> : null}

            {groupsQuery.data ? (
              <Table highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Name</Table.Th>
                    <Table.Th>Description</Table.Th>
                    <Table.Th>Updated</Table.Th>
                    <Table.Th />
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {groupsQuery.data.items.map((g) => (
                    <Table.Tr key={g.id}>
                      <Table.Td>{g.name}</Table.Td>
                      <Table.Td>
                        <Text fz={12} c="dimmed" lineClamp={2}>
                          {g.description || ''}
                        </Text>
                      </Table.Td>
                      <Table.Td>
                        <Text fz={12} c="dimmed">
                          {fmt(g.updated_at)}
                        </Text>
                      </Table.Td>
                      <Table.Td>
                        <Group justify="flex-end" gap="xs" wrap="nowrap">
                          <Button variant="light" size="xs" onClick={() => openEditGroup(g)}>
                            Edit
                          </Button>
                          <Button
                            variant="light"
                            size="xs"
                            color="red"
                            loading={deleteGroup.isPending}
                            onClick={() => deleteGroup.mutate(g.id)}
                          >
                            Delete
                          </Button>
                        </Group>
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            ) : null}

            <Divider />

            <Stack gap="xs">
              <Text fw={600} fz={13}>
                Group memberships
              </Text>
              <Group align="end" wrap="wrap">
                <Select
                  label="Device group"
                  placeholder="Select group"
                  data={groupOptions}
                  value={membershipGroupId}
                  onChange={setMembershipGroupId}
                  searchable
                  clearable
                  style={{ minWidth: 240, flex: 1 }}
                />
                <Select
                  label="Device"
                  placeholder={devicesQuery.isLoading ? 'Loading devices…' : 'Select device'}
                  data={deviceOptions}
                  value={membershipDeviceId}
                  onChange={setMembershipDeviceId}
                  searchable
                  clearable
                  style={{ minWidth: 320, flex: 2 }}
                />
                <Button
                  color="olive"
                  loading={addMembership.isPending}
                  onClick={() => addMembership.mutate()}
                  disabled={!membershipGroupId || !membershipDeviceId}
                >
                  Add to group
                </Button>
              </Group>

              {addMembership.isError ? <Text c="red">Add error: {errText(addMembership.error)}</Text> : null}
              {membershipsQuery.isError ? (
                <Text c="red">Memberships error: {errText(membershipsQuery.error)}</Text>
              ) : null}

              {membershipsQuery.isLoading ? <Text>Loading memberships…</Text> : null}

              {membershipsQuery.data ? (
                membershipsQuery.data.length ? (
                  <Table highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Device</Table.Th>
                        <Table.Th>Added</Table.Th>
                        <Table.Th />
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {membershipsQuery.data.map((m) => {
                        const device = (devicesQuery.data || []).find((d) => d.id === m.device_id)
                        const deviceLabel = device?.hostname
                          ? `${device.hostname} (${device.device_key || device.id.slice(0, 8)}…)`
                          : device?.device_key || m.device_id
                        return (
                          <Table.Tr key={`${m.group_id}-${m.device_id}`}>
                            <Table.Td>{deviceLabel}</Table.Td>
                            <Table.Td>
                              <Text fz={12} c="dimmed">
                                {fmt(m.created_at)}
                              </Text>
                            </Table.Td>
                            <Table.Td>
                              <Group justify="flex-end" gap="xs" wrap="nowrap">
                                <Button
                                  variant="light"
                                  size="xs"
                                  color="red"
                                  loading={removeMembership.isPending}
                                  onClick={() => removeMembership.mutate(m.device_id)}
                                >
                                  Remove
                                </Button>
                              </Group>
                            </Table.Td>
                          </Table.Tr>
                        )
                      })}
                    </Table.Tbody>
                  </Table>
                ) : (
                  <Text fz={12} c="dimmed">
                    No memberships yet.
                  </Text>
                )
              ) : null}
            </Stack>
          </Stack>
        )}
      </Card>

      <Card withBorder radius="lg" padding="md">
        <Group justify="space-between" mb="xs">
          <Title order={3} m={0} fz={16} c="#1F2937">
            Enrollment Tokens
          </Title>
          <Group gap="xs">
            <Button
              variant="light"
              size="xs"
              disabled={!effectiveTenantId}
              onClick={() => setInstallerModalOpen(true)}
            >
              Generate installer
            </Button>
            <Badge variant="light" color="gray">
              tenant-scoped
            </Badge>
          </Group>
        </Group>

        <Text fz={12} c="dimmed" mb="sm">
          Create an enrollment token for effective tenant:{' '}
          <Text component="span" fw={700}>
            {effectiveTenantId || 'none'}
          </Text>
        </Text>

        {!effectiveTenantId ? (
          <Text fz={12} c="dimmed">
            Set X-Tenant-ID first.
          </Text>
        ) : (
          <Stack gap="sm">
            <Group align="end">
              <NumberInput
                label="TTL seconds"
                value={tokenTtlSeconds}
                onChange={setTokenTtlSeconds}
                min={60}
                step={60}
                clampBehavior="strict"
                style={{ width: 180 }}
              />
              <Select
                label="Token kind"
                value={tokenKind}
                onChange={(value) => setTokenKind((value as 'single' | 'bulk') || 'single')}
                data={[
                  { value: 'single', label: 'Single-use' },
                  { value: 'bulk', label: 'Bulk' },
                ]}
                style={{ width: 160 }}
              />
              {tokenKind === 'bulk' ? (
                <NumberInput
                  label="Max uses"
                  value={tokenMaxUses}
                  onChange={setTokenMaxUses}
                  min={1}
                  step={1}
                  clampBehavior="strict"
                  style={{ width: 140 }}
                />
              ) : null}
              <TextInput
                label="Note (optional)"
                value={tokenNote}
                onChange={(e) => setTokenNote(e.currentTarget.value)}
                placeholder="dev token"
                style={{ flex: 1 }}
              />
              <Button color="olive" loading={createToken.isPending} onClick={() => createToken.mutate()}>
                Create token
              </Button>
            </Group>

            {tokenKind === 'bulk' ? (
              <Group align="end">
                <TextInput
                  label="Allowed prefix"
                  value={tokenAllowedPrefix}
                  onChange={(e) => setTokenAllowedPrefix(e.currentTarget.value)}
                  placeholder="DEVICE-"
                  style={{ flex: 1 }}
                />
                <TextInput
                  label="Allowed tags (comma-separated)"
                  value={tokenAllowedTags}
                  onChange={(e) => setTokenAllowedTags(e.currentTarget.value)}
                  placeholder="env:prod,region:us"
                  style={{ flex: 1 }}
                />
                <Select
                  label="Device group"
                  value={tokenDeviceGroupId}
                  data={groupOptions}
                  searchable
                  clearable
                  onChange={setTokenDeviceGroupId}
                  style={{ flex: 1 }}
                />
              </Group>
            ) : null}

            {createToken.isError ? <Text c="red">Create error: {errText(createToken.error)}</Text> : null}

            {lastToken ? (
              <Card withBorder radius="md" padding="sm">
                <Text fw={700} fz={13}>
                  Last created token
                </Text>
                <Text fz={12} c="dimmed">
                  Token ID: {lastToken.token_id} • Expires: {fmt(lastToken.expires_at)}
                </Text>
                <Text fz={12} mt={6} style={{ wordBreak: 'break-all' }}>
                  {lastToken.token}
                </Text>
                {lastToken.bulk_secret ? (
                  <>
                    <Text fz={12} fw={600} mt="sm">
                      Bulk secret (shown once)
                    </Text>
                    <Text fz={12} style={{ wordBreak: 'break-all' }}>
                      {lastToken.bulk_secret}
                    </Text>
                    <Text fz={12} c="dimmed">
                      {lastToken.bulk_token_instructions ||
                        'Derived enroll token format: <token_id>.<HMAC_SHA256(bulk_secret, device_key)>'}
                    </Text>
                  </>
                ) : null}
              </Card>
            ) : null}

            {rotatedToken ? (
              <Card withBorder radius="md" padding="sm">
                <Text fw={700} fz={13}>
                  Rotated bulk secret
                </Text>
                <Text fz={12} c="dimmed">
                  Token ID: {rotatedToken.token_id}
                </Text>
                {rotatedToken.bulk_secret ? (
                  <>
                    <Text fz={12} mt={6} style={{ wordBreak: 'break-all' }}>
                      {rotatedToken.bulk_secret}
                    </Text>
                    <Text fz={12} c="dimmed">
                      {rotatedToken.bulk_token_instructions ||
                        'Derived enroll token format: <token_id>.<HMAC_SHA256(bulk_secret, device_key)>'}
                    </Text>
                  </>
                ) : null}
              </Card>
            ) : null}

            <Group justify="space-between" align="end">
              <Select
                label="Status"
                data={[
                  { value: 'active', label: 'Active' },
                  { value: 'used', label: 'Used' },
                  { value: 'revoked', label: 'Revoked' },
                  { value: 'expired', label: 'Expired' },
                  { value: 'all', label: 'All' },
                ]}
                value={tokenStatus}
                onChange={(v) => setTokenStatus(v || 'active')}
                style={{ width: 220 }}
              />
              <Button variant="light" onClick={() => tokensQuery.refetch()}>
                Refresh list
              </Button>
            </Group>

            {tokensQuery.isLoading ? <Text>Loading tokens…</Text> : null}
            {tokensQuery.isError ? <Text c="red">Tokens error: {errText(tokensQuery.error)}</Text> : null}

            {tokensQuery.data ? (
              <Table highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Status</Table.Th>
                    <Table.Th>Kind</Table.Th>
                    <Table.Th>Created</Table.Th>
                    <Table.Th>Expires</Table.Th>
                    <Table.Th>Constraints</Table.Th>
                    <Table.Th>Note</Table.Th>
                    <Table.Th />
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {tokensQuery.data.items.map((t) => {
                    const groupLabel = t.device_group_id
                      ? groupNameById.get(t.device_group_id) || `${t.device_group_id.slice(0, 8)}…`
                      : null
                    return (
                      <Table.Tr key={t.id}>
                        <Table.Td>
                          <Badge
                            variant="light"
                            color={
                              t.status === 'active'
                                ? 'green'
                                : t.status === 'used'
                                  ? 'blue'
                                  : t.status === 'revoked'
                                    ? 'red'
                                    : 'gray'
                            }
                          >
                            {t.status}
                          </Badge>
                        </Table.Td>
                        <Table.Td>
                          <Text fz={12} c="dimmed">
                            {t.kind || 'single'}
                            {t.kind === 'bulk' && typeof t.uses_count === 'number' && typeof t.max_uses === 'number'
                              ? ` (${t.uses_count}/${t.max_uses})`
                              : ''}
                          </Text>
                        </Table.Td>
                        <Table.Td>
                          <Text fz={12} c="dimmed">
                            {fmt(t.created_at)}
                          </Text>
                        </Table.Td>
                        <Table.Td>
                          <Text fz={12} c="dimmed">
                            {fmt(t.expires_at)}
                          </Text>
                        </Table.Td>
                        <Table.Td>
                          <Stack gap={2}>
                            {t.allowed_prefix ? (
                              <Text fz={12} c="dimmed">
                                Prefix: {t.allowed_prefix}
                              </Text>
                            ) : null}
                            {t.allowed_tags?.length ? (
                              <Text fz={12} c="dimmed">
                                Tags: {t.allowed_tags.join(', ')}
                              </Text>
                            ) : null}
                            {groupLabel ? (
                              <Text fz={12} c="dimmed">
                                Group: {groupLabel}
                              </Text>
                            ) : null}
                            {!t.allowed_prefix && !t.allowed_tags?.length && !groupLabel ? (
                              <Text fz={12} c="dimmed">
                                —
                              </Text>
                            ) : null}
                          </Stack>
                        </Table.Td>
                        <Table.Td>
                          <Text fz={12} c="dimmed" lineClamp={2}>
                            {t.note || ''}
                          </Text>
                        </Table.Td>
                        <Table.Td>
                          <Group justify="flex-end" gap="xs" wrap="nowrap">
                            {t.status === 'active' ? (
                              <Button variant="light" size="xs" color="red" onClick={() => openRevoke(t.id)}>
                                Revoke
                              </Button>
                            ) : (
                              <Text fz={12} c="dimmed">
                                —
                              </Text>
                            )}
                            {t.kind === 'bulk' ? (
                              <Button
                                variant="light"
                                size="xs"
                                color="blue"
                                loading={rotateTokenSecret.isPending}
                                onClick={() => rotateTokenSecret.mutate(t.id)}
                              >
                                Rotate secret
                              </Button>
                            ) : null}
                          </Group>
                        </Table.Td>
                      </Table.Tr>
                    )
                  })}
                </Table.Tbody>
              </Table>
            ) : null}
          </Stack>
        )}
      </Card>

      <Modal opened={editTenantOpen} onClose={() => setEditTenantOpen(false)} title="Edit tenant" centered>
        <Stack gap="sm">
          <TextInput label="Name" value={editTenantName} onChange={(e) => setEditTenantName(e.currentTarget.value)} />
          <Switch label="Active" checked={editTenantActive} onChange={(e) => setEditTenantActive(e.currentTarget.checked)} />
          {updateTenant.isError ? <Text c="red">{errText(updateTenant.error)}</Text> : null}
          <Group justify="flex-end">
            <Button variant="light" onClick={() => setEditTenantOpen(false)}>
              Cancel
            </Button>
            <Button color="olive" loading={updateTenant.isPending} onClick={() => updateTenant.mutate()}>
              Save
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={editGroupOpen} onClose={() => setEditGroupOpen(false)} title="Edit device group" centered>
        <Stack gap="sm">
          <TextInput label="Name" value={editGroupName} onChange={(e) => setEditGroupName(e.currentTarget.value)} />
          <Textarea
            label="Description"
            value={editGroupDesc}
            onChange={(e) => setEditGroupDesc(e.currentTarget.value)}
            autosize
            minRows={3}
          />
          {updateGroup.isError ? <Text c="red">{errText(updateGroup.error)}</Text> : null}
          <Group justify="flex-end">
            <Button variant="light" onClick={() => setEditGroupOpen(false)}>
              Cancel
            </Button>
            <Button color="olive" loading={updateGroup.isPending} onClick={() => updateGroup.mutate()}>
              Save
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal
        opened={installerModalOpen}
        onClose={() => setInstallerModalOpen(false)}
        title="Generate installer"
        centered
      >
        <Stack gap="sm">
          <NumberInput
            label="Enroll token TTL (seconds)"
            value={installerTtlSeconds}
            onChange={setInstallerTtlSeconds}
            min={60}
            step={60}
            clampBehavior="strict"
          />
          <TextInput
            label="Default device key (optional)"
            placeholder="COMPUTERNAME will be used if blank"
            value={installerDeviceKey}
            onChange={(e) => setInstallerDeviceKey(e.currentTarget.value)}
          />
          <TextInput
            label="Tags (comma-separated)"
            placeholder="env=dev,site=denver"
            value={installerTags}
            onChange={(e) => setInstallerTags(e.currentTarget.value)}
          />
          {generateInstaller.isError ? <Text c="red">{errText(generateInstaller.error)}</Text> : null}
          <Group justify="flex-end">
            <Button variant="light" onClick={() => setInstallerModalOpen(false)}>
              Cancel
            </Button>
            <Button
              color="olive"
              loading={generateInstaller.isPending}
              onClick={() => generateInstaller.mutate()}
              disabled={!effectiveTenantId}
            >
              Download bundle
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={revokeOpen} onClose={() => setRevokeOpen(false)} title="Revoke enroll token" centered>
        <Stack gap="sm">
          <Text fz={12} c="dimmed">
            Token: {revokeId || ''}
          </Text>
          <Textarea
            label="Reason (optional)"
            value={revokeReason}
            onChange={(e) => setRevokeReason(e.currentTarget.value)}
            autosize
            minRows={3}
            placeholder="e.g. created by mistake"
          />
          {revokeToken.isError ? <Text c="red">{errText(revokeToken.error)}</Text> : null}
          <Group justify="flex-end">
            <Button variant="light" onClick={() => setRevokeOpen(false)}>
              Cancel
            </Button>
            <Button color="red" loading={revokeToken.isPending} onClick={() => revokeToken.mutate()}>
              Revoke
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
