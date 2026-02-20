import type { ElementType } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { AppShell, Box, Group, Stack, Text, Tooltip, UnstyledButton, rem } from '@mantine/core'
import {
  IconActivity,
  IconBook2,
  IconBroadcast,
  IconDatabase,
  IconLayoutDashboard,
  IconNetwork,
  IconServer,
  IconSettings,
  IconUsers,
} from '@tabler/icons-react'
import ControlHeader from '../components/ControlHeader'

type NavItem = { label: string; icon: ElementType; to: string }

const navItems: NavItem[] = [
  { label: 'Dashboard', icon: IconLayoutDashboard, to: '/dashboard' },
  { label: 'Instances', icon: IconServer, to: '/instances' },
  { label: 'Databases', icon: IconDatabase, to: '/database' },
  { label: 'Nodes', icon: IconNetwork, to: '/nodes' },
  { label: 'Global Library', icon: IconBook2, to: '/library?tab=software' },
  { label: 'Feed Publisher', icon: IconBroadcast, to: '/feed' },
  { label: 'Audit & Activity', icon: IconActivity, to: '/audit' },
  { label: 'Users & Access', icon: IconUsers, to: '/users' },
  { label: 'Settings', icon: IconSettings, to: '/settings' },
]

function IconNavEntry({ item, active }: { item: NavItem; active: boolean }) {
  const Icon = item.icon
  return (
    <Tooltip label={item.label} position="right" withArrow>
      <UnstyledButton
        component={NavLink}
        to={item.to}
        aria-label={item.label}
        style={{
          width: rem(40),
          height: rem(40),
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          borderRadius: rem(10),
          background: active ? 'rgba(255,255,255,0.16)' : 'transparent',
          border: active ? '1px solid rgba(255,255,255,0.18)' : '1px solid transparent',
        }}
      >
        <Icon size={18} stroke={2} color={active ? 'white' : 'rgba(255,255,255,0.72)'} />
      </UnstyledButton>
    </Tooltip>
  )
}

export default function ControlShell() {
  const location = useLocation()

  return (
    <AppShell
      padding="md"
      header={{ height: 64 }}
      navbar={{ width: 68, breakpoint: 'sm' }}
      styles={{
        main: { background: 'var(--mantine-color-gray-0)' },
        navbar: {
          background:
            'linear-gradient(180deg, rgba(62,68,64,0.98) 0%, rgba(86,92,88,0.98) 58%, rgba(74,80,76,0.98) 100%)',
          color: 'white',
        },
      }}
    >
      <AppShell.Header px="md">
        <Group h="100%" align="center">
          <ControlHeader />
        </Group>
      </AppShell.Header>
      <AppShell.Navbar py="md">
        <Stack align="center" gap={12}>
          {navItems.map((item) => (
            <IconNavEntry
              key={item.to}
              item={item}
              active={location.pathname.startsWith(item.to.split('?')[0])}
            />
          ))}
        </Stack>
        <Box mt="auto" px="sm" pt="md">
          <Text size="xs" c="rgba(255,255,255,0.6)" ta="center">
            Control
          </Text>
        </Box>
      </AppShell.Navbar>
      <AppShell.Main>
        <Box mx="auto" maw={1200}>
          <Outlet />
        </Box>
      </AppShell.Main>
    </AppShell>
  )
}
