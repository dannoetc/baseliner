import {
  AppShell,
  Box,
  Burger,
  Group,
  NavLink,
  Text,
  TextInput,
  UnstyledButton,
  Badge,
  Divider,
  rem
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import {
  IconActivity,
  IconDeviceDesktop,
  IconFileAnalytics,
  IconBook,
  IconLayoutDashboard,
  IconLogout,
  IconNotes,
  IconSearch,
  IconSettings
} from '@tabler/icons-react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { clearSession, loadSession } from '../lib/auth'

type ShellProps = {
  children: React.ReactNode
  title?: string
}

const NAV = [
  { label: 'Dashboard', to: '/dashboard', icon: IconLayoutDashboard },
  { label: 'Devices', to: '/devices', icon: IconDeviceDesktop },
  { label: 'Policies', to: '/policies', icon: IconNotes },
  { label: 'Software Library', to: '/software-library', icon: IconBook },
  { label: 'Runs', to: '/runs', icon: IconActivity },
  { label: 'Reports', to: '/reports', icon: IconFileAnalytics }
]

export default function Shell({ children, title }: ShellProps) {
  const [opened, { toggle }] = useDisclosure(false)
  const loc = useLocation()
  const nav = useNavigate()
  const session = loadSession()

  const apiText = session ? session.apiBaseUrl : ''
  const tenantText = session?.tenantId ? `tenant ${session.tenantId}` : ''

  return (
    <AppShell
      header={{ height: 72 }}
      navbar={{ width: 260, breakpoint: 'sm', collapsed: { mobile: !opened } }}
      padding="md"
      styles={{
        main: {
          background: '#F3F4F2'
        },
        navbar: {
          background: '#3F453B',
          borderRight: `1px solid rgba(255,255,255,0.08)`
        },
        header: {
          background: '#F3F4F2',
          borderBottom: '1px solid #E1E4DE'
        }
      }}
    >
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between">
          <Group gap="sm">
            <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" aria-label="Toggle navigation" />
            <Text fw={700} fz={18} c="#1F2937">
              {title ?? 'Baseliner'}
            </Text>
            <TextInput
              leftSection={<IconSearch style={{ width: rem(16), height: rem(16) }} />}
              placeholder="Search devices, policies…"
              w={420}
              visibleFrom="sm"
              styles={{ input: { borderRadius: 12 } }}
            />
          </Group>

          <Group gap="sm">
            {session ? (
              <Group gap={8} visibleFrom="sm">
                <Badge variant="light" color="olive">
                  {apiText}
                </Badge>
                {tenantText ? (
                  <Badge variant="light" color="gray">
                    {tenantText}
                  </Badge>
                ) : null}
              </Group>
            ) : null}
            <UnstyledButton
              onClick={() => {
                clearSession()
                nav('/login')
              }}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                padding: '8px 10px',
                borderRadius: 12,
                border: '1px solid #E1E4DE',
                background: '#FFFFFF'
              }}
            >
              <IconLogout style={{ width: 16, height: 16 }} />
              <Text fz={13}>Logout</Text>
            </UnstyledButton>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="md">
        <Box>
          <Group gap={10} mb="md">
            <Box
              style={{
                width: 28,
                height: 28,
                borderRadius: 10,
                background: 'rgba(255,255,255,0.12)'
              }}
            />
            <Text c="#F4F5F3" fw={700} fz={16} style={{ letterSpacing: 0.6 }}>
              BASELINER
            </Text>
          </Group>

          <Divider color="rgba(255,255,255,0.10)" my="sm" />

          <Box>
            {NAV.map(({ label, to, icon: Icon }) => {
              const active = loc.pathname === to || (to !== '/dashboard' && loc.pathname.startsWith(to))

              // Mantine `styles` is a plain object literal; avoid duplicating keys
              // via conditional spreads (TypeScript will complain).
              const baseRoot = {
                borderRadius: 12,
                color: '#E6E8E3',
                paddingTop: 10,
                paddingBottom: 10
              } as const

              const stateRoot = active
                ? ({ background: '#5A6454' } as const)
                : ({ background: 'transparent' } as const)

              return (
                <NavLink
                  key={to}
                  component={Link}
                  to={to}
                  label={label}
                  leftSection={<Icon style={{ width: 18, height: 18 }} />}
                  active={active}
                  variant="filled"
                  styles={{
                    root: { ...baseRoot, ...stateRoot },
                    section: { color: '#E6E8E3' },
                    label: { fontSize: 14 },
                    // keep hover subtle on the dark sidebar
                    description: { color: 'rgba(230,232,227,0.75)' }
                  }}
                />
              )
            })}
          </Box>

          <Divider color="rgba(255,255,255,0.10)" my="md" />

          <NavLink
            component={Link}
            to="/settings"
            label="Settings"
            leftSection={<IconSettings style={{ width: 18, height: 18 }} />}
            variant="filled"
            styles={{ root: { borderRadius: 12, color: '#E6E8E3', paddingTop: 10, paddingBottom: 10 }, label: { fontSize: 14 }, section: { color: '#E6E8E3' } }}
          />
        </Box>
      </AppShell.Navbar>

      <AppShell.Main>
        <Box>{children}</Box>
      </AppShell.Main>
    </AppShell>
  )
}
