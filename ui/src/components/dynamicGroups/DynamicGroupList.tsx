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

export type DynamicGroupListProps = {
    onGroupSelected?: (group: DynamicGroupSummary) => void
}

export default function DynamicGroupList({ onGroupSelected }: DynamicGroupListProps) {
    const qc = useQueryClient()
    const [editorOpen, setEditorOpen] = useState(false)
    const [selectedGroupId, setSelectedGroupId] = useState<string | null>(null)
    const [membershipModalOpen, setMembershipModalOpen] = useState(false)
    const [membershipGroupId, setMembershipGroupId] = useState<string | null>(null)
    const [deleteConfirmId, setDeleteConfirmId] = useState<string | null>(null)

    const groupsQuery = useQuery({
        queryKey: ['dynamic-groups'],
        queryFn: () => dynamicGroupsApi.listGroups({ limit: 100, membership_mode: 'dynamic' }),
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

    const groups = groupsQuery.data?.groups || []

    return (
        <>
            <Stack gap="md">
                <Group justify="space-between">
                    <Text size="sm" c="dimmed">
                        {groups.length} group{groups.length === 1 ? '' : 's'}
                    </Text>
                    <Button size="xs" onClick={handleCreate}>
                        Create Group
                    </Button>
                </Group>

                {groups.length === 0 ? (
                    <Alert color="gray" title="No groups">
                        No groups have been created yet.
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
                            {groups.map((group) => (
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
                                                >
                                                    <IconRefresh size={16} />
                                                </ActionIcon>
                                            </Tooltip>
                                            <Tooltip label="Edit">
                                                <ActionIcon size="sm" variant="subtle" color="gray" onClick={() => handleEdit(group.id)}>
                                                    <IconEdit size={16} />
                                                </ActionIcon>
                                            </Tooltip>
                                            <Tooltip label="Delete">
                                                <ActionIcon size="sm" variant="subtle" color="red" onClick={() => handleDelete(group.id)}>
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
