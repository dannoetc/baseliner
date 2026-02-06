import {
  Button,
  Card,
  Group,
  Modal,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import CompactTable from '../components/CompactTable'
import PageHeader from '../components/PageHeader'
import { EmptyState, ErrorState, LoadingState } from '../components/States'
import { controlApi } from '../lib/api'

export default function UsersPage() {
  const [inviteOpen, inviteModal] = useDisclosure(false)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<'Superadmin' | 'Operator' | 'Viewer'>('Viewer')

  const usersQuery = useQuery({
    queryKey: ['control', 'users'],
    queryFn: controlApi.getUsers,
  })

  const handleInvite = async () => {
    await controlApi.inviteUser({ name, email, role })
    notifications.show({ title: 'Invite sent', message: email })
    inviteModal.close()
    setName('')
    setEmail('')
    setRole('Viewer')
  }

  return (
    <Stack gap="md">
      <PageHeader
        title="Users & access"
        description="Manage operator access to the control plane."
        rightSection={
          <Button size="sm" onClick={inviteModal.open}>
            Invite user
          </Button>
        }
      />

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
                  <Table.Th>Last active</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {usersQuery.data.map((user) => (
                  <Table.Tr key={user.id}>
                    <Table.Td>{user.name}</Table.Td>
                    <Table.Td>{user.email}</Table.Td>
                    <Table.Td>{user.role}</Table.Td>
                    <Table.Td>{new Date(user.lastActive).toLocaleString()}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </CompactTable>
          )}
        </Card>
      )}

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
    </Stack>
  )
}
