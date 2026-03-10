import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
    Table,
    Loader,
    Alert,
    ActionIcon,
    Group,
    Tooltip,
    Text,
    Badge,
    Button,
    Modal,
    Stack,
} from '@mantine/core'
import { IconAlertCircle, IconEdit, IconRefresh, IconTrash, IconEye } from '@tabler/icons-react'
import { notifications } from '@mantine/notifications'
import { dynamicGroupsApi, type DynamicGroupSummary } from '../../lib/dynamicGroupsApi'
import DynamicGroupEditor from './DynamicGroupEditor'
import DynamicGroupMembershipTable from './DynamicGroupMembershipTable'
import * as adminApi from '../../lib/adminApi'
import { loadSession } from '../../lib/auth'

export type DynamicGroupListProps = {
    onGroupSelected?: (group: DynamicGroupSummary) => void
}

export default function DynamicGroupList({ onGroupSelected }: DynamicGroupListProps) {
    const qc = useQueryClient()
    const session = loadSession()
    const tenantId = session?.tenantId || null
    const [editorOpen, setEditorOpen] = useState(false)
    const [selectedGroupId, setSelectedGroupId] = useState<string | null>(null)
    const [membershipModalOpen, setMembershipModalOpen] = useState(false)
    const [membershipGroupId, setMembershipGroupId] = useState<string | null>(null)
    const [deleteConfirmId, setDeleteConfirmId] = useState<string | null>(null)
    const [entraMembershipModalOpen, setEntraMembershipModalOpen] = useState(false)
    const [entraMembershipGroupId, setEntraMembershipGroupId] = useState<string | null>(null)

    const groupsQuery = useQuery({
        queryKey: ['dynamic-groups'],
        queryFn: () => dynamicGroupsApi.listGroups({ limit: 100, membership_mode: 'dynamic' }),
    })
    const entraGroupsQuery = useQuery({
        queryKey: ['entra-groups', tenantId],
        enabled: !!tenantId,
        queryFn: () =>
            adminApi.listIntegrationDirectoryGroups(tenantId as string, {
                provider: 'microsoft365',
                include_inactive: true,
                limit: 100,
                offset: 0,
            }),
    })
    const entraMembershipsQuery = useQuery({
        queryKey: ['entra-group-memberships', tenantId, entraMembershipGroupId],
        enabled: !!tenantId && !!entraMembershipGroupId && entraMembershipModalOpen,
        queryFn: () =>
            adminApi.listIntegrationDirectoryGroupMemberships(tenantId as string, entraMembershipGroupId!, {
                include_unmatched: true,
                limit: 200,
                offset: 0,
            }),
    })

    const recomputeMutation = useMutation({
        mutationFn: (groupId: string) => dynamicGroupsApi.recomputeGroup(groupId),
        onSuccess: (data, groupId) => {
            notifications.show({
                title: 'Recompute complete',
                message: `Recomputed ${data.matched} memberships`,
                color: 'blue',
            })
            qc.invalidateQueries({ queryKey: ['dynamic-group-memberships', groupId] })
        },
        onError: (error: any) => {
            notifications.show({
                title: 'Recompute failed',
                message: error?.detail?.detail || error?.detail || error.message || 'Failed to recompute',
                color: 'red',
            })
        },
    })

    const deleteMutation = useMutation({
        mutationFn: (groupId: string) => dynamicGroupsApi.deleteGroup(groupId),
        onSuccess: () => {
            notifications.show({
                title: 'Group deleted',
                message: 'Group deleted successfully',
                color: 'green',
            })
            qc.invalidateQueries({ queryKey: ['dynamic-groups'] })
            setDeleteConfirmId(null)
        },
        onError: (error: any) => {
            notifications.show({
                title: 'Delete failed',
                message: error?.detail?.detail || error?.detail || error.message || 'Failed to delete group',
                color: 'red',
            })
        },
    })

    const handleEdit = (groupId: string) => {
        setSelectedGroupId(groupId)
        setEditorOpen(true)
    }

    const handleCreate = () => {
        setSelectedGroupId(null)
        setEditorOpen(true)
    }

    const handleViewMemberships = (groupId: string) => {
        setMembershipGroupId(groupId)
        setMembershipModalOpen(true)
    }

    const handleViewEntraMemberships = (groupId: string) => {
        setEntraMembershipGroupId(groupId)
        setEntraMembershipModalOpen(true)
    }

    const handleDelete = (groupId: string) => {
        setDeleteConfirmId(groupId)
    }

    const confirmDelete = () => {
        if (deleteConfirmId) {
            deleteMutation.mutate(deleteConfirmId)
        }
    }

    if (groupsQuery.isLoading) {
        return <Loader size="sm" />
    }

    if (groupsQuery.isError) {
        return (
            <Alert color="red" title="Error" icon={<IconAlertCircle size={16} />}>
                {(groupsQuery.error as any)?.detail?.detail ||
                    (groupsQuery.error as any)?.detail ||
                    (groupsQuery.error as any)?.message ||
                    'Failed to load groups'}
            </Alert>
        )
    }
    if (entraGroupsQuery.isError) {
        return (
            <Alert color="red" title="Error" icon={<IconAlertCircle size={16} />}>
                {(entraGroupsQuery.error as any)?.detail?.detail ||
                    (entraGroupsQuery.error as any)?.detail ||
                    (entraGroupsQuery.error as any)?.message ||
                    'Failed to load Entra groups'}
            </Alert>
        )
    }

    const dynamicGroups = groupsQuery.data?.groups || []
    const entraGroups = entraGroupsQuery.data?.items || []

    return (
        <>
            <Stack gap="md">
                <Group justify="space-between">
                    <Text size="sm" c="dimmed">
                        {dynamicGroups.length} dynamic group{dynamicGroups.length === 1 ? '' : 's'} •{' '}
                        {entraGroups.length} Entra group{entraGroups.length === 1 ? '' : 's'}
                    </Text>
                    <Button size="xs" onClick={handleCreate}>
                        Create Group
                    </Button>
                </Group>

                {dynamicGroups.length === 0 ? (
                    <Alert color="gray" title="No groups">
                        No dynamic groups have been created yet.
                    </Alert>
                ) : (
                    <Table highlightOnHover>
                        <Table.Thead>
                            <Table.Tr>
                                <Table.Th>Name</Table.Th>
                                <Table.Th>Description</Table.Th>
                                <Table.Th>Type</Table.Th>
                                <Table.Th>Priority</Table.Th>
                                <Table.Th>Status</Table.Th>
                                <Table.Th>Actions</Table.Th>
                            </Table.Tr>
                        </Table.Thead>
                        <Table.Tbody>
                            {dynamicGroups.map((group) => (
                                <Table.Tr key={group.id}>
                                    <Table.Td>
                                        <Text fw={500}>{group.name}</Text>
                                    </Table.Td>
                                    <Table.Td>
                                        <Text size="sm" c="dimmed" lineClamp={1}>
                                            {group.description || '-'}
                                        </Text>
                                    </Table.Td>
                                    <Table.Td>
                                        <Badge size="sm" color={group.membership_mode === 'dynamic' ? 'blue' : 'gray'}>
                                            {group.membership_mode === 'dynamic' ? 'Dynamic' : 'Static'}
                                        </Badge>
                                    </Table.Td>
                                    <Table.Td>{group.priority}</Table.Td>
                                    <Table.Td>
                                        <Badge size="sm" color={(group.is_active ?? group.active) ? 'green' : 'gray'}>
                                            {(group.is_active ?? group.active) ? 'Active' : 'Inactive'}
                                        </Badge>
                                    </Table.Td>
                                    <Table.Td>
                                        <Group gap="xs">
                                            <Tooltip label="View members">
                                                <ActionIcon
                                                    size="sm"
                                                    variant="subtle"
                                                    color="blue"
                                                    onClick={() => handleViewMemberships(group.id)}
                                                    aria-label="View group memberships"
                                                >
                                                    <IconEye size={16} />
                                                </ActionIcon>
                                            </Tooltip>
                                            <Tooltip label="Recompute membership">
                                                <ActionIcon
                                                    size="sm"
                                                    variant="subtle"
                                                    color="blue"
                                                    onClick={() => recomputeMutation.mutate(group.id)}
                                                    loading={recomputeMutation.isPending}
                                                    aria-label="Recompute group membership"
                                                >
                                                    <IconRefresh size={16} />
                                                </ActionIcon>
                                            </Tooltip>
                                            <Tooltip label="Edit">
                                                <ActionIcon
                                                    size="sm"
                                                    variant="subtle"
                                                    color="gray"
                                                    onClick={() => handleEdit(group.id)}
                                                    aria-label="Edit dynamic group"
                                                >
                                                    <IconEdit size={16} />
                                                </ActionIcon>
                                            </Tooltip>
                                            <Tooltip label="Delete">
                                                <ActionIcon
                                                    size="sm"
                                                    variant="subtle"
                                                    color="red"
                                                    onClick={() => handleDelete(group.id)}
                                                    aria-label="Delete dynamic group"
                                                >
                                                    <IconTrash size={16} />
                                                </ActionIcon>
                                            </Tooltip>
                                        </Group>
                                    </Table.Td>
                                </Table.Tr>
                            ))}
                        </Table.Tbody>
                    </Table>
                )}

                <Stack gap="xs">
                    <Text fw={600}>Entra Synced Groups</Text>
                    {entraGroupsQuery.isLoading ? (
                        <Loader size="sm" />
                    ) : entraGroups.length === 0 ? (
                        <Alert color="gray" title="No Entra groups">
                            No Microsoft Entra groups are currently synced for this tenant.
                        </Alert>
                    ) : (
                        <Table highlightOnHover>
                            <Table.Thead>
                                <Table.Tr>
                                    <Table.Th>Name</Table.Th>
                                    <Table.Th>Synced members</Table.Th>
                                    <Table.Th>Unmatched</Table.Th>
                                    <Table.Th>Assigned policies</Table.Th>
                                    <Table.Th>Last synced</Table.Th>
                                    <Table.Th>Actions</Table.Th>
                                </Table.Tr>
                            </Table.Thead>
                            <Table.Tbody>
                                {entraGroups.map((group) => (
                                    <Table.Tr key={group.group_id}>
                                        <Table.Td>
                                            <Group gap="xs">
                                                <Text fw={500}>{group.name}</Text>
                                                <Badge color="blue" variant="light">
                                                    Entra
                                                </Badge>
                                                {!group.active ? (
                                                    <Badge color="orange" variant="light">
                                                        Inactive
                                                    </Badge>
                                                ) : null}
                                            </Group>
                                        </Table.Td>
                                        <Table.Td>{group.synced_member_count}</Table.Td>
                                        <Table.Td>
                                            <Badge
                                                size="sm"
                                                color={group.unmatched_member_count > 0 ? 'yellow' : 'green'}
                                                variant="light"
                                            >
                                                {group.unmatched_member_count}
                                            </Badge>
                                        </Table.Td>
                                        <Table.Td>{group.assigned_policies}</Table.Td>
                                        <Table.Td>
                                            <Text size="xs" c="dimmed">
                                                {group.last_synced_at
                                                    ? new Date(group.last_synced_at).toLocaleString()
                                                    : 'Never'}
                                            </Text>
                                        </Table.Td>
                                        <Table.Td>
                                            <Tooltip label="View memberships">
                                                <ActionIcon
                                                    size="sm"
                                                    variant="subtle"
                                                    color="blue"
                                                    onClick={() => handleViewEntraMemberships(group.group_id)}
                                                    aria-label="View Entra memberships"
                                                >
                                                    <IconEye size={16} />
                                                </ActionIcon>
                                            </Tooltip>
                                        </Table.Td>
                                    </Table.Tr>
                                ))}
                            </Table.Tbody>
                        </Table>
                    )}
                </Stack>
            </Stack>

            <DynamicGroupEditor
                opened={editorOpen}
                onClose={() => {
                    setEditorOpen(false)
                    setSelectedGroupId(null)
                }}
                groupId={selectedGroupId}
                onSaved={(group) => {
                    onGroupSelected?.(group)
                }}
            />

            <Modal
                opened={membershipModalOpen}
                onClose={() => setMembershipModalOpen(false)}
                title="Group Members"
                size="xl"
            >
                {membershipGroupId && <DynamicGroupMembershipTable groupId={membershipGroupId} />}
            </Modal>

            <Modal
                opened={entraMembershipModalOpen}
                onClose={() => setEntraMembershipModalOpen(false)}
                title="Entra Group Memberships"
                size="xl"
            >
                {entraMembershipsQuery.isLoading ? (
                    <Loader size="sm" />
                ) : entraMembershipsQuery.isError ? (
                    <Alert color="red" title="Error" icon={<IconAlertCircle size={16} />}>
                        {(entraMembershipsQuery.error as any)?.detail?.detail ||
                            (entraMembershipsQuery.error as any)?.detail ||
                            (entraMembershipsQuery.error as any)?.message ||
                            'Failed to load memberships'}
                    </Alert>
                ) : !(entraMembershipsQuery.data?.items?.length ?? 0) ? (
                    <Alert color="gray" title="No memberships">
                        No memberships found for this Entra group.
                    </Alert>
                ) : (
                    <Table highlightOnHover>
                        <Table.Thead>
                            <Table.Tr>
                                <Table.Th>Status</Table.Th>
                                <Table.Th>Member</Table.Th>
                                <Table.Th>Mapped device</Table.Th>
                                <Table.Th>Match strategy</Table.Th>
                            </Table.Tr>
                        </Table.Thead>
                        <Table.Tbody>
                            {(entraMembershipsQuery.data?.items ?? []).map((membership, idx) => (
                                <Table.Tr key={`${membership.member_external_id || 'member'}:${idx}`}>
                                    <Table.Td>
                                        <Badge color={membership.matched ? 'green' : 'yellow'} variant="light">
                                            {membership.matched ? 'Matched' : 'Unmatched'}
                                        </Badge>
                                    </Table.Td>
                                    <Table.Td>
                                        <Stack gap={2}>
                                            <Text size="sm">{membership.member_display_name || 'Unknown member'}</Text>
                                            <Text size="xs" c="dimmed">
                                                {membership.member_external_id || 'No external ID'}
                                            </Text>
                                        </Stack>
                                    </Table.Td>
                                    <Table.Td>
                                        {membership.hostname || membership.device_key ? (
                                            <Stack gap={2}>
                                                <Text size="sm">{membership.hostname || 'Unknown host'}</Text>
                                                <Text size="xs" c="dimmed">
                                                    {membership.device_key || membership.device_id || 'No device key'}
                                                </Text>
                                            </Stack>
                                        ) : (
                                            <Text size="sm" c="dimmed">
                                                Not mapped
                                            </Text>
                                        )}
                                    </Table.Td>
                                    <Table.Td>{membership.match_strategy || 'none'}</Table.Td>
                                </Table.Tr>
                            ))}
                        </Table.Tbody>
                    </Table>
                )}
            </Modal>

            <Modal
                opened={!!deleteConfirmId}
                onClose={() => setDeleteConfirmId(null)}
                title="Confirm Delete"
                size="sm"
            >
                <Stack gap="md">
                    <Text>Are you sure you want to delete this group? This action cannot be undone.</Text>
                    <Group justify="flex-end" gap="xs">
                        <Button variant="subtle" onClick={() => setDeleteConfirmId(null)}>
                            Cancel
                        </Button>
                        <Button color="red" onClick={confirmDelete} loading={deleteMutation.isPending}>
                            Delete
                        </Button>
                    </Group>
                </Stack>
            </Modal>
        </>
    )
}
