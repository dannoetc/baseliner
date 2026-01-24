import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Table, Loader, Alert, Group, Pagination, ActionIcon, Tooltip, Text, Badge } from '@mantine/core'
import { IconAlertCircle, IconHelp } from '@tabler/icons-react'
import { dynamicGroupsApi } from '../../lib/dynamicGroupsApi'
import WhyModal from './WhyModal'

export type DynamicGroupMembershipTableProps = {
    groupId: string
    limit?: number
}

export default function DynamicGroupMembershipTable({ groupId, limit = 20 }: DynamicGroupMembershipTableProps) {
    const [page, setPage] = useState(1)
    const [whyModalOpen, setWhyModalOpen] = useState(false)
    const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(null)

    const offset = (page - 1) * limit

    const membershipsQuery = useQuery({
        queryKey: ['dynamic-group-memberships', groupId, limit, offset],
        queryFn: () => dynamicGroupsApi.listMemberships(groupId, { limit, offset }),
        enabled: !!groupId,
    })

    const handleWhy = (deviceId: string) => {
        setSelectedDeviceId(deviceId)
        setWhyModalOpen(true)
    }

    if (membershipsQuery.isLoading) {
        return <Loader size="sm" />
    }

    if (membershipsQuery.isError) {
        return (
            <Alert color="red" title="Error" icon={<IconAlertCircle size={16} />}>
                {(membershipsQuery.error as any)?.detail?.detail ||
                    (membershipsQuery.error as any)?.detail ||
                    (membershipsQuery.error as any)?.message ||
                    'Failed to load memberships'}
            </Alert>
        )
    }

    const data = membershipsQuery.data
    if (!data || !data.memberships || data.memberships.length === 0) {
        return (
            <Alert color="gray" title="No memberships">
                No devices are currently members of this group.
            </Alert>
        )
    }

    const totalPages = data.total ? Math.ceil(data.total / limit) : (data.memberships.length >= limit ? page + 1 : page)

    return (
        <>
            <Table highlightOnHover>
                <Table.Thead>
                    <Table.Tr>
                        <Table.Th>Hostname</Table.Th>
                        <Table.Th>Device Key</Table.Th>
                        <Table.Th>OS</Table.Th>
                        <Table.Th>Status</Table.Th>
                        <Table.Th>Matched At</Table.Th>
                        <Table.Th>Actions</Table.Th>
                    </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                    {data.memberships.map((membership) => (
                        <Table.Tr key={membership.id || membership.device_id}>
                            <Table.Td>{membership.device?.hostname || membership.device_id || '-'}</Table.Td>
                            <Table.Td>
                                <Text size="xs" c="dimmed">
                                    {membership.device?.device_key || '-'}
                                </Text>
                            </Table.Td>
                            <Table.Td>
                                {membership.device?.os ? (
                                    <>
                                        {membership.device.os} {membership.device.os_version || ''}
                                    </>
                                ) : (
                                    '-'
                                )}
                            </Table.Td>
                            <Table.Td>
                                <Badge size="sm" color={membership.matched ? 'green' : 'gray'}>
                                    {membership.matched ? 'Matched' : 'Not Matched'}
                                </Badge>
                            </Table.Td>
                            <Table.Td>
                                <Text size="xs" c="dimmed">
                                    {membership.matched_at ? new Date(membership.matched_at).toLocaleString() : '-'}
                                </Text>
                            </Table.Td>
                            <Table.Td>
                                <Tooltip label="Why is this device in/out of the group?">
                                    <ActionIcon
                                        size="sm"
                                        variant="subtle"
                                        color="blue"
                                        onClick={() => handleWhy(membership.device_id)}
                                    >
                                        <IconHelp size={16} />
                                    </ActionIcon>
                                </Tooltip>
                            </Table.Td>
                        </Table.Tr>
                    ))}
                </Table.Tbody>
            </Table>

            {totalPages > 1 && (
                <Group justify="center" mt="md">
                    <Pagination value={page} onChange={setPage} total={totalPages} />
                </Group>
            )}

            <WhyModal
                opened={whyModalOpen}
                onClose={() => setWhyModalOpen(false)}
                groupId={groupId}
                deviceId={selectedDeviceId}
            />
        </>
    )
}
