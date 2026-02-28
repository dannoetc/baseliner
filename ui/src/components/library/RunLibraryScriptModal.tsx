import { useMemo, useState } from 'react'
import {
    ActionIcon,
    Badge,
    Box,
    Button,
    Card,
    Divider,
    Grid,
    Group,
    Modal,
    Select,
    Stack,
    Text,
    TextInput,
    ThemeIcon,
} from '@mantine/core'
import { IconBraces, IconListCheck, IconPlus, IconTrash } from '@tabler/icons-react'
import ScriptLibrarySelect from '../scriptLibrary/ScriptLibrarySelect'

type Props = {
    opened: boolean
    onClose: () => void
    onSubmit: (scriptId: string, params: Record<string, any>) => Promise<void>
    title?: string
    confirmLabel?: string
    deviceCount?: number
}

type ParamValueType = 'string' | 'number' | 'boolean' | 'json'
type ParamDraft = {
    id: string
    key: string
    valueType: ParamValueType
    value: string
}
type ParamRowError = {
    key?: string
    value?: string
}

const makeId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`

const PARAM_TYPE_OPTIONS = [
    { value: 'string', label: 'Text' },
    { value: 'number', label: 'Number' },
    { value: 'boolean', label: 'Boolean' },
    { value: 'json', label: 'JSON value' },
] satisfies Array<{ value: ParamValueType; label: string }>

const BOOLEAN_OPTIONS = [
    { value: 'true', label: 'True' },
    { value: 'false', label: 'False' },
]

const createEmptyParam = (): ParamDraft => ({
    id: makeId(),
    key: '',
    valueType: 'string',
    value: '',
})

export default function RunLibraryScriptModal({
    opened,
    onClose,
    onSubmit,
    title = 'Run Library Script',
    confirmLabel = 'Run',
    deviceCount,
}: Props) {
    const [scriptId, setScriptId] = useState<string | null>(null)
    const [params, setParams] = useState<ParamDraft[]>([createEmptyParam()])
    const [error, setError] = useState<string | null>(null)
    const [rowErrors, setRowErrors] = useState<Record<string, ParamRowError>>({})
    const [isSubmitting, setIsSubmitting] = useState(false)

    const configuredCount = useMemo(
        () => params.filter((row) => row.key.trim().length > 0).length,
        [params]
    )

    const resetForm = () => {
        setScriptId(null)
        setParams([createEmptyParam()])
        setError(null)
        setRowErrors({})
    }

    const updateRow = (id: string, patch: Partial<ParamDraft>) => {
        setParams((current) => current.map((row) => (row.id === id ? { ...row, ...patch } : row)))
        setRowErrors((current) => {
            if (!current[id]) return current
            return { ...current, [id]: {} }
        })
        setError(null)
    }

    const addRow = () => {
        setParams((current) => [...current, createEmptyParam()])
    }

    const removeRow = (id: string) => {
        setParams((current) => {
            const next = current.filter((row) => row.id !== id)
            return next.length ? next : [createEmptyParam()]
        })
        setRowErrors((current) => {
            const { [id]: _removed, ...rest } = current
            return rest
        })
        setError(null)
    }

    const buildParams = () => {
        const nextErrors: Record<string, ParamRowError> = {}
        const built: Record<string, any> = {}
        const seenKeys = new Set<string>()

        for (const row of params) {
            const key = row.key.trim()
            const hasValue = row.value.trim().length > 0
            if (!key && !hasValue) continue
            if (!key) {
                nextErrors[row.id] = { key: 'Parameter name is required.' }
                continue
            }
            if (seenKeys.has(key)) {
                nextErrors[row.id] = { key: 'Duplicate parameter name.' }
                continue
            }
            seenKeys.add(key)

            if (row.valueType === 'string') {
                built[key] = row.value
                continue
            }

            if (row.valueType === 'boolean') {
                built[key] = row.value.trim() === 'true'
                continue
            }

            if (row.valueType === 'number') {
                const parsed = Number(row.value)
                if (!Number.isFinite(parsed)) {
                    nextErrors[row.id] = { value: 'Enter a valid number.' }
                    continue
                }
                built[key] = parsed
                continue
            }

            try {
                built[key] = JSON.parse(row.value || 'null')
            } catch {
                nextErrors[row.id] = { value: 'Enter valid JSON for this value.' }
            }
        }

        return { built, nextErrors }
    }

    const handleSubmit = async () => {
        if (!scriptId) {
            setError('Please select a script.')
            return
        }

        const { built, nextErrors } = buildParams()
        if (Object.keys(nextErrors).length > 0) {
            setRowErrors(nextErrors)
            setError('Fix the highlighted parameters before running the script.')
            return
        }
        setRowErrors({})
        setError(null)

        setIsSubmitting(true)
        try {
            await onSubmit(scriptId, built)
            onClose()
            resetForm()
        } catch (err: any) {
            setError(err?.message || String(err))
        } finally {
            setIsSubmitting(false)
        }
    }

    const handleClose = () => {
        if (!isSubmitting) {
            onClose()
            resetForm()
        }
    }

    return (
        <Modal opened={opened} onClose={handleClose} title={title} centered size="xl">
            <Stack gap="md">
                <Grid gutter="md">
                    <Grid.Col span={{ base: 12, md: 8 }}>
                        <Stack gap="md">
                            <Card withBorder radius="md" p="md">
                                <Stack gap="sm">
                                    <Group justify="space-between" align="center">
                                        <Group gap={8}>
                                            <ThemeIcon variant="light" color="olive" size="sm">
                                                <IconListCheck size={14} />
                                            </ThemeIcon>
                                            <Text fw={600} size="sm">
                                                Script selection
                                            </Text>
                                        </Group>
                                        <Badge size="sm" variant="light" color={scriptId ? 'teal' : 'gray'}>
                                            {scriptId ? 'Selected' : 'Required'}
                                        </Badge>
                                    </Group>
                                    <ScriptLibrarySelect
                                        label="Script"
                                        value={scriptId}
                                        onChange={setScriptId}
                                        placeholder="Select a script to run"
                                        language="powershell"
                                        onlyActive={true}
                                    />
                                </Stack>
                            </Card>

                            <Card withBorder radius="md" p="md">
                                <Stack gap="sm">
                                    <Group justify="space-between" align="center">
                                        <Group gap={8}>
                                            <ThemeIcon variant="light" color="blue" size="sm">
                                                <IconBraces size={14} />
                                            </ThemeIcon>
                                            <Text fw={600} size="sm">
                                                Parameters
                                            </Text>
                                        </Group>
                                        <Button
                                            variant="subtle"
                                            size="compact-sm"
                                            leftSection={<IconPlus size={14} />}
                                            onClick={addRow}
                                        >
                                            Add parameter
                                        </Button>
                                    </Group>
                                    <Text size="xs" c="dimmed">
                                        Build typed key/value parameters. Empty rows are ignored.
                                    </Text>

                                    <Stack gap="xs">
                                        {params.map((row) => {
                                            const rowError = rowErrors[row.id]
                                            const isBoolean = row.valueType === 'boolean'
                                            return (
                                                <Card key={row.id} withBorder radius="sm" p="sm">
                                                    <Grid gutter="xs" align="end">
                                                        <Grid.Col span={{ base: 12, sm: 4 }}>
                                                            <TextInput
                                                                label="Name"
                                                                placeholder="param_name"
                                                                value={row.key}
                                                                onChange={(event) =>
                                                                    updateRow(row.id, { key: event.currentTarget.value })
                                                                }
                                                                error={rowError?.key}
                                                            />
                                                        </Grid.Col>
                                                        <Grid.Col span={{ base: 12, sm: 3 }}>
                                                            <Select
                                                                label="Type"
                                                                data={PARAM_TYPE_OPTIONS}
                                                                value={row.valueType}
                                                                onChange={(value) =>
                                                                    updateRow(row.id, {
                                                                        valueType: (value as ParamValueType) || 'string',
                                                                        value:
                                                                            value === 'boolean'
                                                                                ? 'false'
                                                                                : value === 'number'
                                                                                    ? '0'
                                                                                    : value === 'json'
                                                                                        ? '{}'
                                                                                        : '',
                                                                    })
                                                                }
                                                                allowDeselect={false}
                                                            />
                                                        </Grid.Col>
                                                        <Grid.Col span={{ base: 12, sm: 4 }}>
                                                            {isBoolean ? (
                                                                <Select
                                                                    label="Value"
                                                                    data={BOOLEAN_OPTIONS}
                                                                    value={row.value.trim() === 'true' ? 'true' : 'false'}
                                                                    onChange={(value) =>
                                                                        updateRow(row.id, {
                                                                            value: value === 'true' ? 'true' : 'false',
                                                                        })
                                                                    }
                                                                    allowDeselect={false}
                                                                    error={rowError?.value}
                                                                />
                                                            ) : (
                                                                <TextInput
                                                                    label="Value"
                                                                    placeholder={
                                                                        row.valueType === 'json'
                                                                            ? '{"key":"value"}'
                                                                            : row.valueType === 'number'
                                                                                ? '0'
                                                                                : 'value'
                                                                    }
                                                                    value={row.value}
                                                                    onChange={(event) =>
                                                                        updateRow(row.id, {
                                                                            value: event.currentTarget.value,
                                                                        })
                                                                    }
                                                                    error={rowError?.value}
                                                                />
                                                            )}
                                                        </Grid.Col>
                                                        <Grid.Col span={{ base: 12, sm: 1 }}>
                                                            <ActionIcon
                                                                variant="subtle"
                                                                color="red"
                                                                mt={{ base: 0, sm: 22 }}
                                                                onClick={() => removeRow(row.id)}
                                                                aria-label="Remove parameter"
                                                            >
                                                                <IconTrash size={16} />
                                                            </ActionIcon>
                                                        </Grid.Col>
                                                    </Grid>
                                                </Card>
                                            )
                                        })}
                                    </Stack>
                                </Stack>
                            </Card>
                        </Stack>
                    </Grid.Col>
                    <Grid.Col span={{ base: 12, md: 4 }}>
                        <Card withBorder radius="md" p="md" h="100%">
                            <Stack gap="sm">
                                <Text fw={600} size="sm">
                                    Execution preview
                                </Text>
                                {deviceCount !== undefined && deviceCount > 0 ? (
                                    <Badge color="olive" variant="light" size="lg" radius="sm">
                                        {deviceCount} device{deviceCount > 1 ? 's' : ''}
                                    </Badge>
                                ) : (
                                    <Badge color="gray" variant="light" size="lg" radius="sm">
                                        Device target resolved at runtime
                                    </Badge>
                                )}
                                <Divider />
                                <Group gap="xs">
                                    <Badge variant="light" color="blue">
                                        {configuredCount} parameter{configuredCount === 1 ? '' : 's'}
                                    </Badge>
                                    <Badge variant="light" color={scriptId ? 'teal' : 'gray'}>
                                        {scriptId ? 'Script ready' : 'Script missing'}
                                    </Badge>
                                </Group>
                                <Box>
                                    <Text size="xs" c="dimmed">
                                        Submitting will queue a `run_library_script` command with the selected script and
                                        parameter map.
                                    </Text>
                                </Box>
                            </Stack>
                        </Card>
                    </Grid.Col>
                </Grid>

                {error ? (
                    <Text size="sm" c="red">
                        {error}
                    </Text>
                ) : null}

                <Group justify="flex-end">
                    <Button variant="default" onClick={handleClose} disabled={isSubmitting}>
                        Cancel
                    </Button>
                    <Button color="olive" onClick={handleSubmit} loading={isSubmitting}>
                        {confirmLabel}
                    </Button>
                </Group>
            </Stack>
        </Modal>
    )
}
