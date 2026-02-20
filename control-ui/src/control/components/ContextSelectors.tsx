import { Badge, Button, Group, Menu, Stack, Text } from '@mantine/core'
import { useLocalStorage } from '@mantine/hooks'
import { IconBuilding, IconChevronDown, IconServer } from '@tabler/icons-react'

export interface InstanceContext {
    id: string
    name: string
    environment: 'production' | 'staging' | 'development'
    region?: string
}

interface InstanceContextSelectorProps {
    instances: InstanceContext[]
    loading?: boolean
    onSelect?: (instance: InstanceContext) => void
}

export function InstanceContextSelector({ instances, loading, onSelect }: InstanceContextSelectorProps) {
    const [selectedId, setSelectedId] = useLocalStorage<string | null>({
        key: 'control-ui:selected-instance',
        defaultValue: instances[0]?.id ?? null,
    })

    const selected = instances.find((i) => i.id === selectedId) ?? instances[0]

    const handleSelect = (instance: InstanceContext) => {
        setSelectedId(instance.id)
        onSelect?.(instance)
    }

    if (loading) {
        return (
            <Button size="xs" variant="default" disabled leftSection={<IconServer size={14} />}>
                Loading...
            </Button>
        )
    }

    if (!selected) {
        return null
    }

    const envColorMap = {
        production: 'orange',
        staging: 'blue',
        development: 'gray',
    } as const

    return (
        <Menu width={280} shadow="md" position="bottom-start" withinPortal>
            <Menu.Target>
                <Button
                    size="xs"
                    variant="default"
                    leftSection={<IconServer size={14} />}
                    rightSection={<IconChevronDown size={12} />}
                    styles={{
                        root: {
                            borderColor: 'var(--mantine-color-gray-4)',
                        },
                    }}
                >
                    <Group gap={6}>
                        <Text size="xs" fw={500}>
                            {selected.name}
                        </Text>
                        <Badge size="xs" color={envColorMap[selected.environment]} variant="light">
                            {selected.environment}
                        </Badge>
                    </Group>
                </Button>
            </Menu.Target>
            <Menu.Dropdown>
                <Menu.Label>Select Instance Context</Menu.Label>
                {instances.map((instance) => (
                    <Menu.Item
                        key={instance.id}
                        onClick={() => handleSelect(instance)}
                        leftSection={<IconServer size={14} />}
                        styles={{
                            item: {
                                backgroundColor: instance.id === selectedId ? 'var(--mantine-color-olive-0)' : undefined,
                            },
                        }}
                    >
                        <Stack gap={2}>
                            <Group gap={6}>
                                <Text size="xs" fw={500}>
                                    {instance.name}
                                </Text>
                                <Badge size="xs" color={envColorMap[instance.environment]} variant="dot">
                                    {instance.environment}
                                </Badge>
                            </Group>
                            {instance.region ? (
                                <Text size="xs" c="dimmed">
                                    {instance.region}
                                </Text>
                            ) : null}
                        </Stack>
                    </Menu.Item>
                ))}
            </Menu.Dropdown>
        </Menu>
    )
}

interface TenantContext {
    id: string
    name: string
    subscriptionTier?: string
}

interface TenantContextSelectorProps {
    tenants: TenantContext[]
    loading?: boolean
    onSelect?: (tenant: TenantContext) => void
}

export function TenantContextSelector({ tenants, loading, onSelect }: TenantContextSelectorProps) {
    const [selectedId, setSelectedId] = useLocalStorage<string | null>({
        key: 'control-ui:selected-tenant',
        defaultValue: tenants[0]?.id ?? null,
    })

    const selected = tenants.find((t) => t.id === selectedId) ?? tenants[0]

    const handleSelect = (tenant: TenantContext) => {
        setSelectedId(tenant.id)
        onSelect?.(tenant)
    }

    if (loading) {
        return (
            <Button size="xs" variant="default" disabled leftSection={<IconBuilding size={14} />}>
                Loading...
            </Button>
        )
    }

    if (!selected) {
        return null
    }

    return (
        <Menu width={280} shadow="md" position="bottom-start" withinPortal>
            <Menu.Target>
                <Button
                    size="xs"
                    variant="default"
                    leftSection={<IconBuilding size={14} />}
                    rightSection={<IconChevronDown size={12} />}
                    styles={{
                        root: {
                            borderColor: 'var(--mantine-color-gray-4)',
                        },
                    }}
                >
                    <Text size="xs" fw={500}>
                        {selected.name}
                    </Text>
                </Button>
            </Menu.Target>
            <Menu.Dropdown>
                <Menu.Label>Select Tenant Context</Menu.Label>
                {tenants.map((tenant) => (
                    <Menu.Item
                        key={tenant.id}
                        onClick={() => handleSelect(tenant)}
                        leftSection={<IconBuilding size={14} />}
                        styles={{
                            item: {
                                backgroundColor: tenant.id === selectedId ? 'var(--mantine-color-olive-0)' : undefined,
                            },
                        }}
                    >
                        <Stack gap={2}>
                            <Text size="xs" fw={500}>
                                {tenant.name}
                            </Text>
                            {tenant.subscriptionTier ? (
                                <Text size="xs" c="dimmed">
                                    {tenant.subscriptionTier}
                                </Text>
                            ) : null}
                        </Stack>
                    </Menu.Item>
                ))}
            </Menu.Dropdown>
        </Menu>
    )
}
