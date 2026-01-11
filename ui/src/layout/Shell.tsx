import { AppLogo } from '../components/AppLogo'
import type { CSSProperties, ElementType } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import {
  ActionIcon,
  AppShell,
  Avatar,
  Box,
  Divider,
  Group,
  Menu,
  Stack,
  Text,
  TextInput,
  UnstyledButton,
  rem,
  Tooltip,
} from '@mantine/core'
import { useDisclosure, useMediaQuery, useLocalStorage } from '@mantine/hooks'
import {
  IconBell,
  IconChevronDown,
  IconDeviceDesktop,
  IconFileText,
  IconHelpCircle,
  IconLibrary,
  IconLayoutDashboard,
  IconMenu2,
  IconPlayerPlay,
  IconReportAnalytics,
  IconSearch,
  IconSettings,
} from '@tabler/icons-react'

const HEADER_H = 64

const NAV_BASE =
  'linear-gradient(180deg, rgba(62,68,64,0.98) 0%, rgba(86,92,88,0.98) 58%, rgba(74,80,76,0.98) 100%)'
const NAV_ARCH =
  'radial-gradient(120% 78% at 78% 40%, rgba(255,255,255,0.09) 0%, rgba(255,255,255,0.04) 38%, rgba(255,255,255,0.00) 62%)'
const NAV_TOP_SHADE =
  'linear-gradient(180deg, rgba(0,0,0,0.18) 0%, rgba(0,0,0,0.08) 22%, rgba(0,0,0,0.00) 70%)'
const NAV_LIFT =
  'linear-gradient(180deg, rgba(255,255,255,0.02) 0%, rgba(255,255,255,0.02) 60%, rgba(255,255,255,0.01) 100%)'

const NAV_GRAIN = `url("${new URL('../assets/nav-grain.svg', import.meta.url).toString()}")`
const NAV_CRINKLE = `url("${new URL('../assets/nav-crinkle.svg', import.meta.url).toString()}")`

function makeNavBackground(offsetY: number): CSSProperties {
  const pos = `0px ${offsetY}px`
  const posAll = `${pos}, ${pos}, ${pos}, ${pos}, ${pos}, ${pos}`

  const sizeAll = [
    '220px 220px',
    '360px 360px',
    `260px calc(100vh + ${HEADER_H}px)`,
    `260px calc(100vh + ${HEADER_H}px)`,
    `260px calc(100vh + ${HEADER_H}px)`,
    `260px calc(100vh + ${HEADER_H}px)`,
  ].join(', ')

  return {
    backgroundImage: `${NAV_GRAIN}, ${NAV_CRINKLE}, ${NAV_ARCH}, ${NAV_TOP_SHADE}, ${NAV_LIFT}, ${NAV_BASE}`,
    backgroundBlendMode: 'multiply, multiply, normal, normal, normal, normal',
    backgroundRepeat: 'repeat, repeat, no-repeat, no-repeat, no-repeat, no-repeat',
    backgroundSize: sizeAll,
    backgroundPosition: posAll,
  }
}

type NavItem = { label: string; icon: ElementType; to: string }

const navItems: NavItem[] = [
  { label: 'Dashboard', icon: IconLayoutDashboard, to: '/dashboard' },
  { label: 'Devices', icon: IconDeviceDesktop, to: '/devices' },
  { label: 'Policies', icon: IconFileText, to: '/policies' },
  { label: 'Runs', icon: IconPlayerPlay, to: '/runs' },
  { label: 'Reports', icon: IconReportAnalytics, to: '/reports' },
  { label: 'Software Library', icon: IconLibrary, to: '/software-library' },
  { label: 'Script Library', icon: IconFileText, to: '/script-library' },
  { label: 'Settings', icon: IconSettings, to: '/settings' },
]

function NavEntry({ item, active, compact, onNavigate }: { item: NavItem; active: boolean; compact: boolean; onNavigate?: () => void }) {
  const Icon = item.icon

  const button = (
    <UnstyledButton
      component={NavLink}
      to={item.to}
      onClick={onNavigate}
      aria-label={item.label}
      style={{
        width: '100%',
        display: 'block',
        overflow: 'hidden',
        padding: compact ? rem(10) : `${rem(10)} ${rem(12)}`,
        borderRadius: rem(10),
        textDecoration: 'none',
        background: active ? 'rgba(255,255,255,0.10)' : 'transparent',
        border: active ? '1px solid rgba(255,255,255,0.14)' : '1px solid transparent',
      }}
    >
      <Group gap={compact ? 0 : 10} wrap="nowrap" justify={compact ? 'center' : 'flex-start'} style={{ width: '100%', minWidth: 0 }}>
        <Icon size={18} stroke={2.2} color={active ? 'rgba(255,255,255,0.90)' : 'rgba(255,255,255,0.80)'} />
        {!compact && (
          <Text c={active ? 'gray.0' : 'rgba(255,255,255,0.78)'} fw={active ? 600 : 500} style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
            {item.label}
          </Text>
        )}
      </Group>
    </UnstyledButton>
  )
  return compact ? (
    <Tooltip label={item.label} withArrow position="right">
      {button}
    </Tooltip>
  ) : (
    button
  )
}

export default function Shell() {
  const isMobile = useMediaQuery('(max-width: 768px)')
  const location = useLocation()

  const navBg = makeNavBackground(-HEADER_H)
  const headerBg = makeNavBackground(0)
  const NAV_W = 260;
  const NAV_W_COMPACT = 76;
  const NAV_W_MOBILE = 220;

  const [mobileOpened, { toggle: toggleMobile, close: closeMobile }] = useDisclosure(false);
  const [navCompact, setNavCompact] = useLocalStorage({
    key: 'baseliner.navCompact',
    defaultValue: false,
  });

  const toggleNavCompact = () => setNavCompact((v) => !v);

  const navWidth = navCompact ? NAV_W_COMPACT : NAV_W;
  const navbarWidth = isMobile ? NAV_W_MOBILE : navWidth;

  return (
    <AppShell
      navbar={{ width: navbarWidth, breakpoint: 'sm', collapsed: { mobile: !mobileOpened } }}
      header={{ height: isMobile ? 112 : HEADER_H }}
      padding="md"
      styles={{
        header: { background: 'transparent', borderBottom: 'none' },
        navbar: { ...navBg, borderRight: '1px solid rgba(255,255,255,0.06)', overflow: 'hidden', boxShadow: isMobile ? '10px 0 24px rgba(0,0,0,0.18)' : undefined },
        main: { background: 'var(--mantine-color-gray-2)', backgroundImage: 'none', },
      }}
    >
      <AppShell.Navbar p={0}>
        <Stack gap="md" style={{ height: '100%' }}>
          <Stack gap={6} px={navCompact ? 'xs' : 'md'} pt="md">
            <Box
              style={{
                display: 'flex',
                justifyContent: navCompact ? 'center' : 'flex-start',
                padding: navCompact ? rem(6) : rem(8),
                borderRadius: rem(12),
              }}
            >
              <AppLogo collapsed={navCompact} />
            </Box>

            <Divider color="rgba(255,255,255,0.10)" />

            {navItems.map((item) => {
              const active = location.pathname.startsWith(item.to)
              return (
                <NavEntry
                  key={item.label}
                  item={item}
                  active={active}
                  compact={navCompact}
                  onNavigate={() => { if (isMobile) closeMobile() }}
                />
              )
            })}
          </Stack>

          <Box px="md" pb="md" style={{ marginTop: 'auto' }}>
            <Divider my="md" color="rgba(255,255,255,0.10)" style={{ borderTopStyle: 'solid' }} />

            <UnstyledButton
              style={{
                width: '100%',
                padding: `${rem(10)} ${rem(12)}`,
                borderRadius: rem(10),
                background: 'rgba(255,255,255,0.10)',
              }}
            >
              <Group justify="space-between" wrap="nowrap">
                <Group gap={10} wrap="nowrap" style={{ minWidth: 0 }}>
                  <Box
                    style={{
                      width: 18,
                      height: 18,
                      borderRadius: 999,
                      background: 'var(--mantine-color-olive-6)',
                      flex: '0 0 auto',
                    }}
                  />
                  {!navCompact && (
                    <Text c="gray.0" fw={600} style={{ whitespace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      Acme Corp
                    </Text>
                  )}
                </Group>

                {!navCompact && (
                  <IconChevronDown size={16} stroke={2.2} color="rgba(255,255,255,0.78)" />
                )}
              </Group>
            </UnstyledButton>
          </Box>
        </Stack>
      </AppShell.Navbar>

      <AppShell.Header>
        <Group h="100%" wrap="nowrap" gap={0} align="stretch">
          <Box
            w={isMobile ? NAV_W_MOBILE : navWidth}
            px={navCompact || isMobile ? 'xs' : 'md'}
            style={{
              ...headerBg,
              display: 'flex',
              alignItems: 'center',
              borderRight: '1px solid rgba(255,255,255,0.06)',
              boxShadow: 'inset 0 -1px 0 rgba(255,255,255,0.06)',
            }}
          >
            <Group gap="sm" wrap="nowrap" style={{ width: '100%' }}>
              <ActionIcon
                variant="subtle"
                onClick={() => {
                  if (isMobile) {
                    toggleMobile()
                  } else {
                    toggleNavCompact()
                  }
                }}
                aria-label="Toggle navigation"
                styles={{ root: { color: 'rgba(255,255,255,0.92)' } }}
              >
                <IconMenu2 size={18} stroke={2.3} />
              </ActionIcon>

              <AppLogo collapsed={navCompact || isMobile} />
            </Group>
          </Box>

          <Box
            style={{
              flex: 1,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'flex-end',
              paddingLeft: rem(28),
              paddingRight: rem(18),
              // Keep the header bright and readable against the dashboard background.
              background: 'rgba(255,255,255,0.92)',
              boxShadow:
                'inset 0 -1px 0 rgba(0,0,0,0.04), inset 0 1px 0 rgba(255,255,255,0.50), inset 1px 0 0 rgba(0,0,0,0.04)',
            }}
          >
            {isMobile ? (
              <Stack gap={8} style={{ width: '100%' }}>
                <Group justify="flex-end" wrap="nowrap" gap="sm">
                  <ActionIcon variant="subtle" radius="md" size="lg" color="gray" aria-label="Help">
                    <IconHelpCircle size={22} />
                  </ActionIcon>

                  <ActionIcon variant="subtle" radius="md" size="lg" color="gray" aria-label="Notifications">
                    <IconBell size={22} />
                  </ActionIcon>

                  <Menu position="bottom-end" shadow="md" width={220}>
                    <Menu.Target>
                      <UnstyledButton
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: rem(10),
                          padding: `${rem(6)} ${rem(8)}`,
                          borderRadius: rem(999),
                          background: 'rgba(255,255,255,0.72)',
                          border: '1px solid rgba(0,0,0,0.06)',
                        }}
                      >
                        <Avatar size={34} radius="xl" color="olive">
                          M
                        </Avatar>
                        <IconChevronDown size={16} />
                      </UnstyledButton>
                    </Menu.Target>
                    <Menu.Dropdown>
                      <Menu.Item>Profile</Menu.Item>
                      <Menu.Item>Settings</Menu.Item>
                      <Menu.Item color="red">Sign Out</Menu.Item>
                    </Menu.Dropdown>
                  </Menu>
                </Group>

                <TextInput
                  placeholder="Search devices, policies, reports..."
                  size="md"
                  radius="xl"
                  w="100%"
                  leftSectionPointerEvents="none"
                  leftSection={<IconSearch size={18} />}
                  styles={{
                    input: {
                      backgroundColor: 'var(--mantine-color-olive-6)',
                      border: '1px solid rgba(0,0,0,0.06)',
                      color: 'var(--mantine-color-gray-0)',
                      height: rem(40),
                      fontSize: rem(14),
                      boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.08)',
                      '&::placeholder': { color: 'rgba(255,255,255,0.62)' },
                    },
                    section: { color: 'rgba(255,255,255,0.78)' }
                  }}
                />
              </Stack>
            ) : (
              <Group gap="md" wrap="nowrap">
                <TextInput
                  placeholder="Search devices, policies, reports..."
                  radius="xl"
                  size="md"
                  w="clamp(280px, 34vw, 520px)"
                  leftSectionPointerEvents="none"
                  leftSection={<IconSearch size={18} />}
                  styles={{
                    input: {
                      backgroundColor: 'var(--mantine-color-olive-6)',
                      border: '1px solid rgba(0,0,0,0.06)',
                      color: 'var(--mantine-color-gray-0)',
                      height: rem(40),
                      boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.08)',
                      '&::placeholder': {
                        color: 'rgba(255,255,255,0.62)',
                      },
                    },
                    section: {
                      color: 'rgba(255,255,255,0.72)',
                    },
                  }}
                />

                <ActionIcon variant="subtle" radius="md" size="lg" color="gray" aria-label="Notifications">
                  <IconBell size={23} />
                </ActionIcon>
                <ActionIcon variant="subtle" radius="md" size="lg" color="gray" aria-label="Help">
                  <IconHelpCircle size={23} />
                </ActionIcon>

                <Menu position="bottom-end" shadow="md" width={220}>
                  <Menu.Target>
                    <UnstyledButton
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: rem(10),
                        padding: `${rem(8)} ${rem(10)}`,
                        borderRadius: rem(999),
                        background: 'rgba(255,255,255,0.72)',
                        border: '1px solid rgba(0,0,0,0.06)',
                      }}
                    >
                      <Avatar size={37} radius="xl" color="olive">
                        B
                      </Avatar>

                      <IconChevronDown size={16} />
                    </UnstyledButton>
                  </Menu.Target>
                  <Menu.Dropdown>
                    <Menu.Item>Profile</Menu.Item>
                    <Menu.Item>Settings</Menu.Item>
                    <Menu.Divider />
                    <Menu.Item color="red">Sign out</Menu.Item>
                  </Menu.Dropdown>
                </Menu>
              </Group>
            )}
          </Box>
        </Group>
      </AppShell.Header>

      <AppShell.Main>
        <Outlet />
      </AppShell.Main>
    </AppShell>
  )
}
