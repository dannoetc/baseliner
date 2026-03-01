import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import {
  Badge,
  Button,
  Checkbox,
  Group,
  Modal,
  Paper,
  ScrollArea,
  Select,
  Skeleton,
  Stack,
  Switch,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { api } from '../lib/api'
import QueryStateCard from '../components/states/QueryStateCard'
import {
  PolicyActionStrip,
  PolicyPanel,
} from '../components/policyCenter/PolicyVisualPrimitives'
import classes from '../styles/policyCenterVisuals.module.css'

type SortValue = 'updated_desc' | 'updated_asc' | 'name_asc' | 'name_desc'

export default function PoliciesPage() {
  const nav = useNavigate()
  const qc = useQueryClient()
  const [search, setSearch] = useState('')
  const [activeOnly, setActiveOnly] = useState(false)
  const [sortBy, setSortBy] = useState<SortValue>('updated_desc')
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [deleteConfirmOpen, setDeleteConfirmOpen] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  const [createName, setCreateName] = useState('')
  const [createRevision, setCreateRevision] = useState<string | null>(null)

  const q = useQuery({
    queryKey: ['policies'],
    queryFn: () => api.listPolicies({ limit: 200, offset: 0, include_inactive: true }),
  })

  const items: Record<string, any>[] = q.data?.items || []
  const revisionOptions = useMemo(() => {
    const values = new Set<string>()
    values.add('1.0')
    for (const item of items) {
      const raw = String(item?.schema_version || '').trim()
      if (raw) values.add(raw)
    }
    return Array.from(values)
      .sort((a, b) => b.localeCompare(a, undefined, { numeric: true, sensitivity: 'base' }))
      .map((value) => ({ value, label: value }))
  }, [items])
  const singleRevision = revisionOptions.length === 1
  const effectiveCreateRevision = createRevision || revisionOptions[0]?.value || '1.0'

  useEffect(() => {
    if (!createOpen) return
    if (!createRevision) setCreateRevision(revisionOptions[0]?.value || '1.0')
  }, [createOpen, createRevision, revisionOptions])

  const createPolicy = useMutation({
    mutationFn: async () => {
      const name = createName.trim()
      if (!name) throw new Error('Policy name is required')
      return api.upsertPolicy({
        name,
        description: null,
        schema_version: effectiveCreateRevision,
        is_active: true,
        document: { resources: [] },
      })
    },
    onSuccess: async (result) => {
      const createdId = String(result?.policy_id || result?.policy?.id || '').trim()
      await qc.invalidateQueries({ queryKey: ['policies'] })
      notifications.show({
        title: 'Policy created',
        message: 'Opening policy editor…',
        color: 'olive',
      })
      setCreateOpen(false)
      setCreateName('')
      setCreateRevision(null)
      if (createdId) {
        nav(`/policies/${createdId}`)
      }
    },
    onError: (err: any) => {
      notifications.show({
        title: 'Create failed',
        message: String(err?.detail || err?.message || err),
        color: 'red',
      })
    },
  })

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

  useEffect(() => {
    const visibleIds = new Set(filteredItems.map((policy) => String(policy.id)))
    setSelectedIds((prev) => prev.filter((id) => visibleIds.has(id)))
  }, [filteredItems])

  const selectedInViewCount = filteredItems.reduce(
    (count, item) => count + (selectedIds.includes(String(item.id)) ? 1 : 0),
    0,
  )
  const allVisibleSelected = filteredItems.length > 0 && selectedInViewCount === filteredItems.length
  const someVisibleSelected = selectedInViewCount > 0 && !allVisibleSelected

  const toggleSelectAllVisible = (checked: boolean) => {
    if (!checked) {
      const visibleIds = new Set(filteredItems.map((item) => String(item.id)))
      setSelectedIds((prev) => prev.filter((id) => !visibleIds.has(id)))
      return
    }
    const merged = new Set(selectedIds)
    for (const item of filteredItems) merged.add(String(item.id))
    setSelectedIds(Array.from(merged))
  }

  const togglePolicySelection = (policyId: string, checked: boolean) => {
    setSelectedIds((prev) => {
      if (checked) return prev.includes(policyId) ? prev : [...prev, policyId]
      return prev.filter((id) => id !== policyId)
    })
  }

  const runBulkAction = async (action: 'activate' | 'deactivate' | 'delete') => {
    if (!selectedIds.length) return
    try {
      const result = await api.bulkPolicyAction({ action, policy_ids: selectedIds })
      setSelectedIds([])
      await qc.invalidateQueries({ queryKey: ['policies'] })
      notifications.show({
        title: 'Policies updated',
        message:
          action === 'delete'
            ? `Deleted ${result.deleted} policy${result.deleted === 1 ? '' : 'ies'}.`
            : `Updated ${result.updated} policy state${result.updated === 1 ? '' : 's'}.`,
        color: 'olive',
      })
      if (result.not_found_ids.length) {
        notifications.show({
          title: 'Some items were not found',
          message: `${result.not_found_ids.length} selected policy IDs were already missing.`,
          color: 'yellow',
        })
      }
    } catch (err: any) {
      notifications.show({
        title: 'Bulk action failed',
        message: String(err?.detail || err?.message || err),
        color: 'red',
      })
    }
  }

  if (q.isLoading) {
    return (
      <PolicyPanel
        title={<Title order={2} m={0} fz={18} c="gray.9">Policies</Title>}
        subtitle="Compose and manage operational policies. Baseline packs are listed in the Baseline Packs tab."
        actions={<Skeleton h={34} w={110} radius="md" />}
      >
        <Stack gap="md">
          <Skeleton h={74} radius="md" />
          <Skeleton h={390} radius="md" />
        </Stack>
      </PolicyPanel>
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
    <>
      <Modal
        opened={deleteConfirmOpen}
        onClose={() => setDeleteConfirmOpen(false)}
        title="Delete selected policies"
        centered
        className={classes.confirmModal}
      >
        <Text size="sm" mb="md">
          This will permanently delete {selectedIds.length} selected {selectedIds.length === 1 ? 'policy' : 'policies'}.
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={() => setDeleteConfirmOpen(false)}>
            Cancel
          </Button>
          <Button
            color="red"
            onClick={async () => {
              setDeleteConfirmOpen(false)
              await runBulkAction('delete')
            }}
          >
            Delete policies
          </Button>
        </Group>
      </Modal>
      <Modal
        opened={createOpen}
        onClose={() => {
          if (createPolicy.isPending) return
          setCreateOpen(false)
        }}
        title="Create policy"
        centered
      >
        <Stack gap="sm">
          <TextInput
            label="Name"
            placeholder="e.g. Endpoint Baseline - Workstations"
            value={createName}
            onChange={(event) => setCreateName(event.currentTarget.value)}
            required
          />
          {!singleRevision ? (
            <Select
              label="Revision"
              data={revisionOptions}
              value={effectiveCreateRevision}
              onChange={(value) => setCreateRevision(value)}
              allowDeselect={false}
            />
          ) : null}
          <Group justify="flex-end">
            <Button
              variant="default"
              onClick={() => setCreateOpen(false)}
              disabled={createPolicy.isPending}
            >
              Cancel
            </Button>
            <Button
              onClick={() => createPolicy.mutate()}
              loading={createPolicy.isPending}
              disabled={!createName.trim()}
            >
              Save
            </Button>
          </Group>
        </Stack>
      </Modal>

      <PolicyPanel>
        <Stack gap="sm">
          <Paper withBorder radius="md" p={0} className={classes.tableShell}>
            <div className={classes.tableToolbar}>
              <Group justify="space-between" align="flex-start" wrap="wrap">
                <Stack gap={2}>
                  <Title order={2} m={0} fz={18} c="gray.9">Policies</Title>
                  <Text size="sm" c="dimmed">
                    Compose and manage operational policies. Baseline packs are listed in the Baseline Packs tab.
                  </Text>
                </Stack>
                <Button color="olive" onClick={() => setCreateOpen(true)}>
                  New policy
                </Button>
              </Group>

              <Group align="end" wrap="wrap">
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
                    { value: 'name_desc', label: 'Name (Z–A)' },
                  ]}
                  w={250}
                />
              </Group>
              {selectedIds.length ? (
                <PolicyActionStrip
                  label={`${selectedIds.length} selected`}
                  actions={
                    <>
                      <Button size="xs" variant="light" onClick={() => runBulkAction('activate')}>
                        Activate
                      </Button>
                      <Button size="xs" variant="light" color="gray" onClick={() => runBulkAction('deactivate')}>
                        Deactivate
                      </Button>
                      <Button size="xs" color="red" variant="light" onClick={() => setDeleteConfirmOpen(true)}>
                        Delete
                      </Button>
                      <Button size="xs" variant="subtle" color="gray" onClick={() => setSelectedIds([])}>
                        Clear
                      </Button>
                    </>
                  }
                />
              ) : null}
            </div>
            <ScrollArea h={480}>
              <Table withTableBorder stickyHeader stickyHeaderOffset={0} highlightOnHover verticalSpacing="sm" horizontalSpacing="sm">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th w={42}>
                      <Checkbox
                        checked={allVisibleSelected}
                        indeterminate={someVisibleSelected}
                        onChange={(event) => toggleSelectAllVisible(event.currentTarget.checked)}
                        aria-label="Select all visible policies"
                      />
                    </Table.Th>
                    <Table.Th>Name</Table.Th>
                    <Table.Th>Status</Table.Th>
                    <Table.Th>Schema</Table.Th>
                    <Table.Th>Updated at</Table.Th>
                    <Table.Th />
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {!filteredItems.length ? (
                    <Table.Tr>
                      <Table.Td colSpan={6}>
                        <Text c="dimmed" ta="center">
                          {items.some((policy) => policy.is_baseline_pack)
                            ? 'No standard policies match current filters. Baseline packs are available in the Baseline Packs tab.'
                            : 'No policies match current filters.'}
                        </Text>
                      </Table.Td>
                    </Table.Tr>
                  ) : null}
                  {filteredItems.map((p) => {
                    const selected = selectedIds.includes(String(p.id))
                    return (
                      <Table.Tr key={p.id} className={selected ? classes.rowSelected : undefined}>
                        <Table.Td>
                          <Checkbox
                            checked={selected}
                            onChange={(event) => togglePolicySelection(String(p.id), event.currentTarget.checked)}
                            aria-label={`Select ${p.name || p.id}`}
                          />
                        </Table.Td>
                        <Table.Td>
                          <Text component={Link} to={`/policies/${p.id}`} fw={700} className={classes.policyLink}>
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
                    )
                  })}
                </Table.Tbody>
              </Table>
            </ScrollArea>
          </Paper>
        </Stack>
      </PolicyPanel>
    </>
  )
}
