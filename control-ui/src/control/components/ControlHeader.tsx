import { Badge, Button, Group, Menu, Stack, Text, TextInput } from '@mantine/core'
import { IconChevronDown, IconPlus, IconSearch, IconUser } from '@tabler/icons-react'
import { AppLogo } from '../../components/AppLogo'
import { controlApi } from '../lib/api'

export default function ControlHeader() {
  const handleSignOut = async () => {
    try {
      await controlApi.logout()
    } finally {
      window.location.reload()
    }
  }

  return (
    <Group justify="space-between" align="center" wrap="nowrap" style={{ width: '100%' }}>
      <Group gap="sm" wrap="nowrap">
        <AppLogo collapsed markH={24} wordmarkH={18} />
        <Stack gap={0}>
          <Text fw={600} size="sm">
            Baseliner Control Plane
          </Text>
          <Text size="xs" c="dimmed">
            Fleet operations
          </Text>
        </Stack>
      </Group>

      <TextInput
        leftSection={<IconSearch size={16} />}
        placeholder="Search instances, customers, revisions…"
        size="sm"
        styles={{ input: { minWidth: 320 } }}
      />

      <Group gap="xs" wrap="nowrap">
        <Button size="xs" leftSection={<IconPlus size={14} />} variant="light">
          Provision Instance
        </Button>
        <Button size="xs" leftSection={<IconPlus size={14} />}>
          Publish Bundle
        </Button>
        <Badge color="red" variant="light">
          PROD
        </Badge>
        <Menu width={160} shadow="md" position="bottom-end">
          <Menu.Target>
            <Button
              variant="subtle"
              size="xs"
              leftSection={<IconUser size={14} />}
              rightSection={<IconChevronDown size={12} />}
            >
              Operator
            </Button>
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Item>Profile</Menu.Item>
            <Menu.Item onClick={() => void handleSignOut()}>Sign out</Menu.Item>
          </Menu.Dropdown>
        </Menu>
      </Group>
    </Group>
  )
}
