import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import {
  Badge,
  Button,
  Card,
  Group,
  Menu,
  Select,
  Switch,
  Table,
  Text,
  TextInput,
  Title
} from '@mantine/core'
import { api } from '../lib/api'
import QueryStateCard from '../components/states/QueryStateCard'

type SortValue = 'updated_desc' | 'updated_asc' | 'name_asc' | 'name_desc'

const getAssignmentCount = (policy: Record<string, any>) => {
  const directCount = policy.assignment_count ?? policy.assignments_count ?? policy.total_assignments
  if (typeof directCount === 'number') return directCount

  const deviceCount = policy.device_assignment_count ?? policy.assigned_device_count ?? policy.devices_assigned
  const groupCount = policy.group_assignment_count ?? policy.assigned_group_count ?? policy.groups_assigned

  const totalDevices = typeof deviceCount === 'number' ? deviceCount : 0
  const totalGroups = typeof groupCount === 'number' ? groupCount : 0

  if (totalDevices > 0 || totalGroups > 0) return totalDevices + totalGroups

  return null
}

const hasAssignmentData = (items: Record<string, any>[]) =>
  items.some((policy) => getAssignmentCount(policy) !== null)

export default function PoliciesPage() {
  const nav = useNavigate()
  const [search, setSearch] = useState('')
  const [activeOnly, setActiveOnly] = useState(false)
  const [assignedOnly, setAssignedOnly] = useState(false)
  const [sortBy, setSortBy] = useState<SortValue>('updated_desc')

  const q = useQuery({
    queryKey: ['policies'],
    queryFn: () => api.listPolicies({ limit: 200, offset: 0, include_inactive: true })
  })

  const items: Record<string, any>[] = q.data?.items || []
  const supportsAssignedFilter = hasAssignmentData(items)

  const filteredItems = useMemo(() => {
    const term = search.trim().toLowerCase()

    return [...items]
      .filter((policy) => {
        if (activeOnly && !policy.is_active) return false

        if (supportsAssignedFilter && assignedOnly) {
          const assignmentCount = getAssignmentCount(policy)
          if (!assignmentCount || assignmentCount < 1) return false
        }

        if (!term) return true

        const name = String(policy.name || '').toLowerCase()
        const id = String(policy.id || '').toLowerCase()

        return name.includes(term) || id.includes(term)
      })
      .sort((a, b) => {
        switch (sortBy) {
          case 'name_asc':
            return String(a.name || '').localeCompare(String(b.name || ''), undefined, { sensitivity: 'base' })
          case 'name_desc':
            return String(b.name || '').localeCompare(String(a.name || ''), undefined, { sensitivity: 'base' })
          case 'updated_asc':
            return (new Date(a.updated_at || 0).getTime() || 0) - (new Date(b.updated_at || 0).getTime() || 0)
          case 'updated_desc':
          default:
            return (new Date(b.updated_at || 0).getTime() || 0) - (new Date(a.updated_at || 0).getTime() || 0)
        }
      })
  }, [items, search, activeOnly, assignedOnly, sortBy, supportsAssignedFilter])

  if (q.isLoading) return <Text>Loading…</Text>
  if (q.isError) {
    return (
      <QueryStateCard
        title="Unable to load policies"
        message="We couldn't load policies right now. Retry to try again."
        onRetry={() => q.refetch()}
        technicalDetails={q.error}
      />
    )
  }

  return (
    <Card withBorder radius="lg" padding="md">
      <Group justify="space-between" mb="sm">
        <div>
          <Title order={2} m={0} fz={18} c="gray.9">
            Policies
          </Title>
          <Text fz={12} c="dimmed">
            Review active coverage, recent policy changes, and assignment health across your fleet.
          </Text>
        </div>
        <Button color="olive" onClick={() => nav('/policies/new')}>
          New policy
        </Button>
      </Group>

      <Group mb="md" align="end" wrap="wrap">
        <TextInput
          label="Search"
          placeholder="Policy name or ID"
          value={search}
          onChange={(event) => setSearch(event.currentTarget.value)}
          style={{ flex: 1, minWidth: 220 }}
        />
        <Switch
          label="Active only"
          checked={activeOnly}
          onChange={(event) => setActiveOnly(event.currentTarget.checked)}
        />
        {supportsAssignedFilter ? (
          <Switch
            label="Only assigned"
            checked={assignedOnly}
            onChange={(event) => setAssignedOnly(event.currentTarget.checked)}
          />
        ) : null}
        <Select
          label="Sort"
          value={sortBy}
          onChange={(value) => setSortBy((value as SortValue) || 'updated_desc')}
          data={[
            { value: 'updated_desc', label: 'Updated date (newest first)' },
            { value: 'updated_asc', label: 'Updated date (oldest first)' },
            { value: 'name_asc', label: 'Name (A–Z)' },
            { value: 'name_desc', label: 'Name (Z–A)' }
          ]}
          w={250}
        />
      </Group>

      <Table highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Name</Table.Th>
            <Table.Th>Active</Table.Th>
            <Table.Th>Assignments</Table.Th>
            <Table.Th>Last run</Table.Th>
            <Table.Th>Updated by</Table.Th>
            <Table.Th>Updated at</Table.Th>
            <Table.Th></Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {!filteredItems.length ? (
            <Table.Tr>
              <Table.Td colSpan={7}>
                <Text c="dimmed" ta="center">
                  No items match current filters.
                </Text>
              </Table.Td>
            </Table.Tr>
          ) : null}
          {filteredItems.map((p) => {
            const assignmentCount = getAssignmentCount(p)
            const lastRunStatus = p.last_run_status ?? p.last_status ?? p.latest_run_status ?? 'Unknown'
            const updatedBy = p.updated_by ?? p.updated_by_name ?? p.updated_by_email ?? '—'

            return (
              <Table.Tr key={p.id}>
                <Table.Td>
                  <Text component={Link} to={`/policies/${p.id}`} fw={600} c="olive" style={{ textDecoration: 'none' }}>
                    {p.name || p.id}
                  </Text>
                  <Text c="dimmed" fz={12}>
                    {p.id}
                  </Text>
                </Table.Td>
                <Table.Td>
                  <Badge variant="light" color={p.is_active ? 'green' : 'gray'}>
                    {p.is_active ? 'Active' : 'Inactive'}
                  </Badge>
                </Table.Td>
                <Table.Td>{assignmentCount ?? '—'}</Table.Td>
                <Table.Td>
                  <Badge
                    variant="light"
                    color={
                      String(lastRunStatus).toLowerCase().includes('fail')
                        ? 'red'
                        : String(lastRunStatus).toLowerCase().includes('success')
                          ? 'green'
                          : 'gray'
                    }
                  >
                    {lastRunStatus}
                  </Badge>
                </Table.Td>
                <Table.Td>{updatedBy}</Table.Td>
                <Table.Td>{p.updated_at ? new Date(p.updated_at).toLocaleString() : '—'}</Table.Td>
                <Table.Td>
                  <Menu withinPortal position="bottom-end">
                    <Menu.Target>
                      <Button variant="subtle" size="compact-sm">
                        Actions
                      </Button>
                    </Menu.Target>
                    <Menu.Dropdown>
                      <Menu.Item component={Link} to={`/policies/${p.id}`}>
                        Open
                      </Menu.Item>
                      <Menu.Item>Duplicate</Menu.Item>
                      <Menu.Item color="red">Archive</Menu.Item>
                    </Menu.Dropdown>
                  </Menu>
                </Table.Td>
              </Table.Tr>
            )
          })}
        </Table.Tbody>
      </Table>
    </Card>
  )
}
