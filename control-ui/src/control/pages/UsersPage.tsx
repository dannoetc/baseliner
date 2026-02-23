import {
  Alert,
  Badge,
  Button,
  Card,
  Group,
  Modal,
  MultiSelect,
  ScrollArea,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import SummaryChips from '../components/SummaryChips'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import { controlApi } from '../lib/api'

export default function UsersPage() {
  const qc = useQueryClient()
  const [inviteOpen, inviteModal] = useDisclosure(false)
  const [grantOpen, grantModal] = useDisclosure(false)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<'Superadmin' | 'Operator' | 'Viewer'>('Viewer')
  const [selectedInstanceId, setSelectedInstanceId] = useState<string>('')
  const [grantStatus, setGrantStatus] = useState<string | null>(null)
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

  const usersQuery = useQuery({
    queryKey: ['control', 'users'],
    queryFn: controlApi.getUsers,
  })
  const settingsQuery = useQuery({
    queryKey: ['control', 'settings', 'users'],
    queryFn: controlApi.getSettings,
  })
  const meQuery = useQuery({
    queryKey: ['control', 'auth', 'me', 'users'],
    queryFn: controlApi.me,
  })
  const instancesQuery = useQuery({
    queryKey: ['control', 'users', 'instances'],
    queryFn: () => controlApi.getInstances({ page: 1, pageSize: 200 }),
  })
  const grantsQuery = useQuery({
    queryKey: ['control', 'users', 'support-grants', selectedInstanceId, grantStatus],
    queryFn: () =>
      controlApi.listSupportGrants({
        instanceId: selectedInstanceId || undefined,
        status: (grantStatus as 'pending' | 'approved' | 'revoked' | null) || undefined,
      }),
  })
  const createGrant = useMutation({
    mutationFn: () =>
      controlApi.createSupportGrant({
        instanceId: selectedInstanceId,
        capabilities: grantCapabilities,
        startsAt: new Date(grantStartsAt).toISOString(),
        expiresAt: new Date(grantExpiresAt).toISOString(),
        reason: grantReason || undefined,
        ticketRef: grantTicketRef || undefined,
      }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['control', 'users', 'support-grants'] })
      notifications.show({ color: 'green', message: 'Support grant request created.' })
      grantModal.close()
      setGrantReason('')
      setGrantTicketRef('')
    },
    onError: (err: any) => {
      notifications.show({ color: 'red', message: err?.message || 'Unable to create support grant.' })
    },
  })
  const approveGrant = useMutation({
    mutationFn: (grantId: string) => controlApi.approveSupportGrant(grantId),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['control', 'users', 'support-grants'] })
      notifications.show({ color: 'green', message: 'Support grant approved.' })
    },
    onError: (err: any) => {
      notifications.show({ color: 'red', message: err?.message || 'Unable to approve support grant.' })
    },
  })
  const revokeGrant = useMutation({
    mutationFn: (grantId: string) => controlApi.revokeSupportGrant(grantId),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['control', 'users', 'support-grants'] })
      notifications.show({ color: 'green', message: 'Support grant revoked.' })
    },
    onError: (err: any) => {
      notifications.show({ color: 'red', message: err?.message || 'Unable to revoke support grant.' })
    },
  })

  const handleInvite = async () => {
    await controlApi.inviteUser({ name, email, role })
    notifications.show({ title: 'Invite sent', message: email })
    inviteModal.close()
    setName('')
    setEmail('')
    setRole('Viewer')
  }
  const isCustomer = meQuery.data?.orgType === 'customer'
  const canRequest = meQuery.data?.orgType === 'provider' || meQuery.data?.orgType === 'partner'
  const instanceLabelById = new Map(
    (instancesQuery.data?.items || []).map((item) => [item.id, `${item.customer} (${item.slug})`])
  )
  const pendingCount = (grantsQuery.data || []).filter((item) => item.status === 'pending').length
  const approvedCount = (grantsQuery.data || []).filter((item) => item.status === 'approved').length

  return (
    <Stack gap="md">
      <PageHeader
        title="Users & access"
        description="Manage operator access and customer-owned support grants."
        rightSection={
          <Group>
            <Button size="sm" variant="light" onClick={() => void usersQuery.refetch()}>
              Refresh
            </Button>
            {canRequest ? (
              <Button
                size="sm"
                color="olive"
                variant="light"
                disabled={!selectedInstanceId}
                onClick={grantModal.open}
              >
                Request support grant
              </Button>
            ) : null}
            <Button size="sm" onClick={inviteModal.open}>
              Invite user
            </Button>
          </Group>
        }
      />

      {usersQuery.data ? (
        <SummaryChips
          items={[
            { label: 'Total Users', value: usersQuery.data.length },
            {
              label: 'Superadmin',
              value: usersQuery.data.filter((user) => user.role === 'Superadmin').length,
            },
            {
              label: 'Operators',
              value: usersQuery.data.filter((user) => user.role === 'Operator').length,
            },
            {
              label: 'Viewers',
              value: usersQuery.data.filter((user) => user.role === 'Viewer').length,
            },
            {
              label: 'Active 24h',
              value: usersQuery.data.filter((user) => Date.now() - new Date(user.lastActive).getTime() <= 86_400_000).length,
            },
            {
              label: 'Invitable Slots',
              value: 100 - usersQuery.data.length,
            },
            {
              label: 'Pending Grants',
              value: pendingCount,
            },
            {
              label: 'Approved Grants',
              value: approvedCount,
            },
          ]}
        />
      ) : null}
      {settingsQuery.data ? (
        <Card padding="md">
          <Group justify="space-between">
            <Text fw={700}>OIDC configuration</Text>
            <Badge
              variant="light"
              color={settingsQuery.data.oidcEnabled ? 'green' : 'gray'}
            >
              {settingsQuery.data.oidcEnabled ? 'Enabled' : 'Disabled'}
            </Badge>
          </Group>
          <Group mt="sm" grow>
            <Text size="sm" c="dimmed">
              Issuer: {settingsQuery.data.oidcIssuer || 'not configured'}
            </Text>
            <Text size="sm" c="dimmed">
              Client: {settingsQuery.data.oidcClientId || 'not configured'}
            </Text>
          </Group>
        </Card>
      ) : null}

      {usersQuery.isLoading && <LoadingState message="Loading users..." />}
      {usersQuery.isError && <ErrorState message="Unable to load users." />}
      {usersQuery.isSuccess && (
        <Card padding="md">
          {usersQuery.data.length === 0 ? (
            <EmptyState message="No users found." />
          ) : (
            <CompactTable>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Name</Table.Th>
                  <Table.Th>Email</Table.Th>
                  <Table.Th>Role</Table.Th>
                  <Table.Th>Provider</Table.Th>
                  <Table.Th>Org</Table.Th>
                  <Table.Th>Last active</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {usersQuery.data.map((user) => (
                  <Table.Tr key={user.id}>
                    <Table.Td>{user.name}</Table.Td>
                    <Table.Td>{user.email}</Table.Td>
                    <Table.Td>
                      <Badge color={user.role === 'Superadmin' ? 'red' : user.role === 'Operator' ? 'olive' : 'gray'} variant="light">
                        {user.role}
                      </Badge>
                    </Table.Td>
                    <Table.Td>
                      <Badge variant="light" color={user.authProvider === 'oidc' ? 'blue' : 'gray'}>
                        {user.authProvider || 'local'}
                      </Badge>
                    </Table.Td>
                    <Table.Td>{user.orgType ? `${user.orgType}${user.orgId ? ` (${user.orgId})` : ''}` : '-'}</Table.Td>
                    <Table.Td>{new Date(user.lastActive).toLocaleString()}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </CompactTable>
          )}
        </Card>
      )}
      <Card padding="md">
        <Group justify="space-between" mb="xs">
          <Text fw={700}>Support grants</Text>
          <Group>
            <Select
              size="xs"
              placeholder="All instances"
              value={selectedInstanceId}
              onChange={(value) => setSelectedInstanceId(value || '')}
              data={(instancesQuery.data?.items || []).map((item) => ({
                value: item.id,
                label: `${item.customer} (${item.slug})`,
              }))}
              searchable
              clearable
              w={260}
            />
            <Select
              size="xs"
              value={grantStatus}
              onChange={setGrantStatus}
              data={[
                { value: '', label: 'All statuses' },
                { value: 'pending', label: 'Pending' },
                { value: 'approved', label: 'Approved' },
                { value: 'revoked', label: 'Revoked' },
              ]}
              w={150}
            />
            <Button size="xs" variant="light" onClick={() => void grantsQuery.refetch()}>
              Refresh
            </Button>
          </Group>
        </Group>
        {isCustomer ? (
          <Alert variant="light" color="blue" mb="sm">
            As customer operator, you are the approval boundary for provider/partner support access.
          </Alert>
        ) : null}
        {grantsQuery.isLoading ? <LoadingState message="Loading support grants..." /> : null}
        {grantsQuery.isError ? <ErrorState message="Unable to load support grants." /> : null}
        {grantsQuery.isSuccess ? (
          <ScrollArea h={260}>
            <CompactTable>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Status</Table.Th>
                  <Table.Th>Instance</Table.Th>
                  <Table.Th>Requested by</Table.Th>
                  <Table.Th>Window</Table.Th>
                  <Table.Th>Capabilities</Table.Th>
                  <Table.Th>Action</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {grantsQuery.data.length === 0 ? (
                  <Table.Tr>
                    <Table.Td colSpan={6}>
                      <Text size="sm" c="dimmed">
                        No support grants match this filter.
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                ) : (
                  grantsQuery.data.map((grant) => (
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
                      <Table.Td>{instanceLabelById.get(grant.instanceId) || grant.instanceId}</Table.Td>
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
                          {isCustomer && grant.status === 'pending' ? (
                            <Button
                              size="xs"
                              variant="light"
                              color="green"
                              loading={approveGrant.isPending}
                              onClick={() => approveGrant.mutate(grant.id)}
                            >
                              Approve
                            </Button>
                          ) : null}
                          {isCustomer &&
                          (grant.status === 'pending' || grant.status === 'approved') ? (
                            <Button
                              size="xs"
                              variant="light"
                              color="red"
                              loading={revokeGrant.isPending}
                              onClick={() => revokeGrant.mutate(grant.id)}
                            >
                              Revoke
                            </Button>
                          ) : null}
                        </Group>
                      </Table.Td>
                    </Table.Tr>
                  ))
                )}
              </Table.Tbody>
            </CompactTable>
          </ScrollArea>
        ) : null}
      </Card>

      <Modal opened={inviteOpen} onClose={inviteModal.close} title="Invite user">
        <Stack>
          <TextInput label="Name" value={name} onChange={(event) => setName(event.currentTarget.value)} />
          <TextInput label="Email" value={email} onChange={(event) => setEmail(event.currentTarget.value)} />
          <Select
            label="Role"
            data={['Superadmin', 'Operator', 'Viewer']}
            value={role}
            onChange={(value) => setRole(value as 'Superadmin' | 'Operator' | 'Viewer')}
          />
          <Group justify="flex-end">
            <Button variant="light" onClick={inviteModal.close}>
              Cancel
            </Button>
            <Button onClick={handleInvite} disabled={!name || !email}>
              Send invite
            </Button>
          </Group>
        </Stack>
      </Modal>
      <Modal opened={grantOpen} onClose={grantModal.close} title="Request support grant">
        <Stack>
          <Select
            label="Instance"
            value={selectedInstanceId}
            onChange={(value) => setSelectedInstanceId(value || '')}
            data={(instancesQuery.data?.items || []).map((item) => ({
              value: item.id,
              label: `${item.customer} (${item.slug})`,
            }))}
            searchable
          />
          <MultiSelect
            label="Capabilities"
            value={grantCapabilities}
            onChange={setGrantCapabilities}
            data={[
              { value: 'view_reporting', label: 'Reporting read access' },
              { value: 'view_instance', label: 'Instance metadata read access' },
              { value: 'view_database', label: 'Database telemetry read access' },
            ]}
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
            <Button variant="light" onClick={grantModal.close}>
              Cancel
            </Button>
            <Button
              color="olive"
              loading={createGrant.isPending}
              disabled={!selectedInstanceId || grantCapabilities.length === 0 || !grantStartsAt || !grantExpiresAt}
              onClick={() => createGrant.mutate()}
            >
              Request grant
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
