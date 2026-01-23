import { useState, useEffect, useMemo } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
    Modal,
    Stack,
    TextInput,
    Textarea,
    NumberInput,
    Switch,
    Button,
    Group,
    Text,
    Loader,
    Badge,
    Collapse,
    Table,
    Alert,
    Box,
    Divider,
} from '@mantine/core'
import { IconAlertCircle, IconCheck } from '@tabler/icons-react'
import { notifications } from '@mantine/notifications'
import RuleBuilder from './RuleBuilder'
import {
    dynamicGroupsApi,
    type Rule,
    type DynamicGroupSummary,
    type CreateDynamicGroupRequest,
    type UpdateDynamicGroupRequest,
} from '../../lib/dynamicGroupsApi'
import { api } from '../../lib/api'

export type DynamicGroupEditorProps = {
    opened: boolean
    onClose: () => void
    groupId?: string | null
    onSaved?: (group: DynamicGroupSummary) => void
}

const DEFAULT_RULE: Rule = {
    rule: 'comparison',
    operator: 'eq',
    field: 'device.hostname',
    value: '',
}

export default function DynamicGroupEditor({ opened, onClose, groupId, onSaved }: DynamicGroupEditorProps) {
    const qc = useQueryClient()
    const isEdit = !!groupId

    const [name, setName] = useState('')
    const [description, setDescription] = useState('')
    const [priority, setPriority] = useState(100)
    const [active, setActive] = useState(true)
    const [owner, setOwner] = useState('')
    const [expressionAst, setExpressionAst] = useState<Rule>(DEFAULT_RULE)
    const [previewOpen, setPreviewOpen] = useState(false)

    const groupQuery = useQuery({
        queryKey: ['dynamic-group', groupId],
        queryFn: () => dynamicGroupsApi.getGroup(groupId!),
        enabled: isEdit && !!groupId,
    })

    // Normalize any incoming rule AST to ensure it's valid for the builder
    const sanitizeRule = (input: any): Rule => {
        if (!input || typeof input !== 'object' || typeof input.rule !== 'string') {
            return DEFAULT_RULE
        }
        const rtype = input.rule as Rule['rule']
        if (rtype === 'comparison') {
            return {
                rule: 'comparison',
                operator: input.operator ?? 'eq',
                field: input.field ?? 'device.hostname',
                value: input.value ?? '',
            }
        }
        if (rtype === 'and' || rtype === 'or') {
            const rawClauses = Array.isArray(input.clauses) ? input.clauses : []
            const clauses = rawClauses.length > 0 ? rawClauses.map(sanitizeRule) : [DEFAULT_RULE]
            return { rule: rtype, clauses }
        }
        if (rtype === 'not') {
            const clause = sanitizeRule(input.clause)
            return { rule: 'not', clause }
        }
        return DEFAULT_RULE
    }

    useEffect(() => {
        if (groupQuery.data) {
            setName(groupQuery.data.name)
            setDescription(groupQuery.data.description || '')
            setPriority(groupQuery.data.priority)
            setActive(groupQuery.data.is_active ?? groupQuery.data.active ?? true)
            setOwner(groupQuery.data.owner || '')
            setExpressionAst(sanitizeRule(groupQuery.data.expression_ast))
        }
    }, [groupQuery.data])

    useEffect(() => {
        if (!opened) {
            // Reset form when modal closes
            setName('')
            setDescription('')
            setPriority(100)
            setActive(true)
            setOwner('')
            setExpressionAst(DEFAULT_RULE)
            setPreviewOpen(false)
        }
    }, [opened])

    const previewMutation = useMutation({
        mutationFn: () => dynamicGroupsApi.previewGroup({ expression_ast: expressionAst, limit: 10 }),
    })

    const handlePreview = () => {
        setPreviewOpen(true)
        previewMutation.mutate()
    }

    const deviceIds = previewMutation.data?.matched_device_ids || []
    const devicesQuery = useQuery({
        queryKey: ['devices-preview', deviceIds],
        queryFn: async () => {
            if (deviceIds.length === 0) return []
            const params = deviceIds.map((id) => `id=${id}`).join('&')
            const resp = await api.listDevices({ limit: 10 })
            const items = resp?.items || []
            return items.filter((d: any) => deviceIds.includes(d.id))
        },
        enabled: previewOpen && deviceIds.length > 0,
    })

    const saveMutation = useMutation({
        mutationFn: async () => {
            if (isEdit && groupId) {
                const payload: UpdateDynamicGroupRequest = {
                    name,
                    description: description || null,
                    expression_ast: expressionAst,
                    owner: owner || null,
                    priority,
                    active,
                }
                return dynamicGroupsApi.updateGroup(groupId, payload)
            } else {
                const payload: CreateDynamicGroupRequest = {
                    name,
                    description: description || null,
                    expression_ast: expressionAst,
                    owner: owner || null,
                    priority,
                    active,
                }
                return dynamicGroupsApi.createGroup(payload)
            }
        },
        onSuccess: (data) => {
            notifications.show({
                title: isEdit ? 'Group updated' : 'Group created',
                message: `Dynamic group "${data.name}" ${isEdit ? 'updated' : 'created'} successfully`,
                color: 'green',
                icon: <IconCheck size={16} />,
            })
            qc.invalidateQueries({ queryKey: ['dynamic-groups'] })
            if (groupId) {
                qc.invalidateQueries({ queryKey: ['dynamic-group', groupId] })
            }
            onSaved?.(data)
            onClose()
        },
        onError: (error: any) => {
            notifications.show({
                title: 'Error',
                message: error?.detail?.detail || error?.detail || error.message || 'Failed to save group',
                color: 'red',
                icon: <IconAlertCircle size={16} />,
            })
        },
    })

    const recomputeMutation = useMutation({
        mutationFn: async (gid: string) => {
            return dynamicGroupsApi.recomputeGroup(gid)
        },
        onSuccess: (data, gid) => {
            notifications.show({
                title: 'Recompute complete',
                message: `Recomputed ${data.recomputed} memberships`,
                color: 'blue',
            })
            qc.invalidateQueries({ queryKey: ['dynamic-group', gid] })
            qc.invalidateQueries({ queryKey: ['dynamic-group-memberships', gid] })
        },
        onError: (error: any) => {
            notifications.show({
                title: 'Recompute failed',
                message: error?.detail?.detail || error?.detail || error.message || 'Failed to recompute',
                color: 'red',
            })
        },
    })

    const handleSave = () => {
        saveMutation.mutate()
    }

    const handleSaveAndRecompute = async () => {
        try {
            const saved = await saveMutation.mutateAsync()
            await recomputeMutation.mutateAsync(saved.id)
        } catch (err) {
            // Errors already handled by mutation hooks
        }
    }

    const isValid = useMemo(() => {
        return name.trim().length > 0
    }, [name])

    return (
        <Modal
            opened={opened}
            onClose={onClose}
            title={isEdit ? 'Edit Dynamic Group' : 'Create Dynamic Group'}
            size="xl"
        >
            <Stack gap="md">
                <TextInput
                    label="Name"
                    placeholder="My Dynamic Group"
                    required
                    value={name}
                    onChange={(e) => setName(e.currentTarget.value)}
                    disabled={groupQuery.isLoading}
                />

                <Textarea
                    label="Description"
                    placeholder="Description of this group"
                    value={description}
                    onChange={(e) => setDescription(e.currentTarget.value)}
                    disabled={groupQuery.isLoading}
                    minRows={2}
                />

                <Group grow>
                    <NumberInput
                        label="Priority"
                        description="Higher priority groups evaluated first"
                        value={priority}
                        onChange={(val) => setPriority(typeof val === 'number' ? val : 100)}
                        disabled={groupQuery.isLoading}
                        min={0}
                        max={1000}
                    />

                    <TextInput
                        label="Owner"
                        placeholder="Optional owner identifier"
                        value={owner}
                        onChange={(e) => setOwner(e.currentTarget.value)}
                        disabled={groupQuery.isLoading}
                    />
                </Group>

                <Switch
                    label="Active"
                    description="Inactive groups won't be evaluated"
                    checked={active}
                    onChange={(e) => setActive(e.currentTarget.checked)}
                    disabled={groupQuery.isLoading}
                />

                <Divider />

                <Box>
                    <Text size="sm" fw={500} mb="xs">
                        Group Rules
                    </Text>
                    <RuleBuilder value={expressionAst} onChange={setExpressionAst} />
                </Box>

                <Group gap="xs">
                    <Button
                        variant="light"
                        onClick={handlePreview}
                        loading={previewMutation.isPending}
                        disabled={groupQuery.isLoading}
                    >
                        Preview Matches
                    </Button>
                    {previewMutation.data && (
                        <Badge color="blue" size="lg">
                            {previewMutation.data.total_matched ?? previewMutation.data.matched_device_ids.length} device
                            {(previewMutation.data.total_matched ?? previewMutation.data.matched_device_ids.length) === 1
                                ? ''
                                : 's'}{' '}
                            matched
                        </Badge>
                    )}
                </Group>

                <Collapse in={previewOpen && !!previewMutation.data}>
                    {previewMutation.data && (
                        <Box>
                            <Text size="sm" fw={500} mb="xs">
                                Sample Devices (showing up to 10)
                            </Text>
                            {devicesQuery.isLoading ? (
                                <Loader size="sm" />
                            ) : devicesQuery.data && devicesQuery.data.length > 0 ? (
                                <Table highlightOnHover>
                                    <Table.Thead>
                                        <Table.Tr>
                                            <Table.Th>Hostname</Table.Th>
                                            <Table.Th>Device Key</Table.Th>
                                            <Table.Th>OS</Table.Th>
                                        </Table.Tr>
                                    </Table.Thead>
                                    <Table.Tbody>
                                        {devicesQuery.data.map((device: any) => (
                                            <Table.Tr key={device.id}>
                                                <Table.Td>{device.hostname || '-'}</Table.Td>
                                                <Table.Td>{device.device_key || '-'}</Table.Td>
                                                <Table.Td>{device.os || '-'}</Table.Td>
                                            </Table.Tr>
                                        ))}
                                    </Table.Tbody>
                                </Table>
                            ) : (
                                <Alert color="gray" title="No devices" icon={<IconAlertCircle size={16} />}>
                                    No matching devices found
                                </Alert>
                            )}
                        </Box>
                    )}
                </Collapse>

                <Group justify="flex-end" gap="xs">
                    <Button variant="subtle" onClick={onClose} disabled={saveMutation.isPending}>
                        Cancel
                    </Button>
                    <Button onClick={handleSave} loading={saveMutation.isPending} disabled={!isValid || groupQuery.isLoading}>
                        Save
                    </Button>
                    {isEdit && (
                        <Button
                            onClick={handleSaveAndRecompute}
                            loading={saveMutation.isPending || recomputeMutation.isPending}
                            disabled={!isValid || groupQuery.isLoading}
                            color="blue"
                        >
                            Save & Recompute
                        </Button>
                    )}
                </Group>
            </Stack>
        </Modal>
    )
}
