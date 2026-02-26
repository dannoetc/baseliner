import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import {
  Badge,
  Button,
  Card,
  Group,
  ScrollArea,
  Select,
  Skeleton,
  Switch,
  Table,
  Text,
  TextInput,
  Title
} from '@mantine/core'
import { api } from '../lib/api'
import QueryStateCard from '../components/states/QueryStateCard'

type SortValue = 'updated_desc' | 'updated_asc' | 'name_asc' | 'name_desc'

export default function PoliciesPage() {
  const nav = useNavigate()
  const [search, setSearch] = useState('')
  const [activeOnly, setActiveOnly] = useState(false)
  const [sortBy, setSortBy] = useState<SortValue>('updated_desc')

  const q = useQuery({
    queryKey: ['policies'],
    queryFn: () => api.listPolicies({ limit: 200, offset: 0, include_inactive: true })
  })

  const items: Record<string, any>[] = q.data?.items || []

  const filteredItems = useMemo(() => {
    const term = search.trim().toLowerCase()

    return [...items]
      .filter((policy) => {
        if (policy.is_baseline_pack) return false
        if (activeOnly && !policy.is_active) return false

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
  }, [items, search, activeOnly, sortBy])

  if (q.isLoading) {
    return (
      <Card withBorder radius="lg" padding="md">
        <Group justify="space-between" mb="sm">
          <Title order={2} m={0} fz={18} c="gray.9">
            Policies
          </Title>
          <Skeleton h={34} w={110} radius="md" />
        </Group>
        <Skeleton h={70} mb="md" />
        <Skeleton h={380} />
      </Card>
    )
  }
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
            Compose and manage operational policies. Baseline packs are listed in the Baseline Packs tab.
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

      <Card withBorder radius="md" p={0}>
        <ScrollArea h={480}>
          <Table withTableBorder stickyHeader stickyHeaderOffset={0} highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th>Schema</Table.Th>
                <Table.Th>Updated at</Table.Th>
                <Table.Th></Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {!filteredItems.length ? (
                <Table.Tr>
                  <Table.Td colSpan={5}>
                    <Text c="dimmed" ta="center">
                      {items.some((policy) => policy.is_baseline_pack)
                        ? 'No standard policies match current filters. Baseline packs are available in the Baseline Packs tab.'
                        : 'No policies match current filters.'}
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ) : null}
              {filteredItems.map((p) => (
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
                    <Badge variant="light" color={p.is_active ? 'olive' : 'gray'}>
                      {p.is_active ? 'Active' : 'Inactive'}
                    </Badge>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm">{p.schema_version || '1.0'}</Text>
                  </Table.Td>
                  <Table.Td>{p.updated_at ? new Date(p.updated_at).toLocaleString() : '—'}</Table.Td>
                  <Table.Td>
                    <Button variant="light" size="xs" onClick={() => nav(`/policies/${p.id}`)}>
                      Open
                    </Button>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </ScrollArea>
      </Card>
    </Card>
  )
}
