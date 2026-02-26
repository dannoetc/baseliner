import { Badge, Button, Group, Menu, Text } from '@mantine/core'
import { IconChevronDown, IconLogout, IconPlus, IconUser } from '@tabler/icons-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { controlApi } from '../lib/api'

export default function ControlHeader() {
  const [actorLabel, setActorLabel] = useState('Operator')

  useEffect(() => {
    let active = true
    const loadAuth = async () => {
      try {
        const me = await controlApi.me()
        if (!active) return
        const nextLabel = me.displayName || me.actor || me.email || 'Operator'
        setActorLabel(nextLabel)
      } catch {
        if (active) setActorLabel('Operator')
      }
    }
    void loadAuth()
    return () => {
      active = false
    }
  }, [])

  const handleSignOut = async () => {
    try {
      await controlApi.logout()
    } finally {
      window.location.reload()
    }
  }

  return (
    <Group justify="space-between" align="center" wrap="nowrap" style={{ width: '100%' }}>
      <Group />

      <Group gap="xs" wrap="nowrap">
        <Button component={Link} to="/nodes" size="xs" leftSection={<IconPlus size={14} />} variant="light">
          Provision
        </Button>
        <Button component={Link} to="/feed" size="xs" leftSection={<IconPlus size={14} />} variant="default">
          Publish
        </Button>
        <Badge color="orange" variant="filled">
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
              <Text size="xs" fw={600} truncate="end" maw={180}>
                {actorLabel}
              </Text>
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
