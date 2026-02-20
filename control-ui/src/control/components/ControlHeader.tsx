import { Badge, Button, Group, Menu, Stack, Text } from '@mantine/core'
import { IconChevronDown, IconLogout, IconPlus, IconUser } from '@tabler/icons-react'
import { Link } from 'react-router-dom'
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
          <Text fw={700} size="sm">
            Baseliner Control Plane
          </Text>
          <Text size="xs" c="dimmed">
            Tenant orchestration and cluster operations
          </Text>
        </Stack>
      </Group>

      <Group gap="xs" wrap="nowrap">
        <Button component={Link} to="/nodes" size="xs" leftSection={<IconPlus size={14} />} variant="light">
          Provision
        </Button>
        <Button component={Link} to="/feed" size="xs" leftSection={<IconPlus size={14} />} variant="default">
          Publish
        </Button>
        <Badge color="orange" variant="light">
          Production
        </Badge>
        <Menu width={180} shadow="md" position="bottom-end">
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
            <Menu.Item leftSection={<IconLogout size={14} />} onClick={() => void handleSignOut()}>
              Sign out
            </Menu.Item>
          </Menu.Dropdown>
        </Menu>
      </Group>
    </Group>
  )
}
