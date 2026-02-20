import type { ElementType } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import {
  ActionIcon,
  AppShell,
  Box,
  Burger,
  Group,
  ScrollArea,
  Stack,
  Text,
  Tooltip,
  UnstyledButton,
  rem,
} from '@mantine/core'
import { useDisclosure, useLocalStorage, useMediaQuery } from '@mantine/hooks'
import {
  IconActivity,
  IconBook2,
  IconBroadcast,
  IconDatabase,
  IconLayoutDashboard,
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
  IconNetwork,
  IconServer,
  IconSettings,
  IconUsers,
} from '@tabler/icons-react'
import ControlHeader from '../components/ControlHeader'

type NavItem = { label: string; icon: ElementType; to: string }

const NAV_W = 252
const NAV_W_COMPACT = 76
const NAV_W_MOBILE = 232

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

function NavEntry({
  item,
  active,
  compact,
  onNavigate,
}: {
  item: NavItem
  active: boolean
  compact: boolean
  onNavigate?: () => void
}) {
  const Icon = item.icon

  const content = (
    <UnstyledButton
      component={NavLink}
      to={item.to}
      onClick={onNavigate}
      aria-label={item.label}
      aria-current={active ? 'page' : undefined}
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: compact ? rem(0) : rem(10),
        justifyContent: compact ? 'center' : 'flex-start',
        width: '100%',
        minHeight: rem(40),
        paddingInline: rem(12),
        borderRadius: rem(10),
        background: active ? 'rgba(255,255,255,0.16)' : 'transparent',
        color: active ? 'rgba(255,255,255,0.92)' : 'rgba(255,255,255,0.72)',
        border: `1px solid ${active ? 'rgba(255,255,255,0.20)' : 'transparent'}`,
        transition: 'background 150ms ease, border-color 150ms ease',
      }}
      styles={{
        root: {
          '&:hover': {
            background: active ? 'rgba(255,255,255,0.16)' : 'rgba(255,255,255,0.08)',
          },
          '&:focus-visible': {
            outline: '2px solid rgba(140,145,119,0.60)',
            outlineOffset: '2px',
          },
        },
      }}
    >
      <Icon size={compact ? 20 : 17} stroke={2} />
      {!compact ? (
        <Text size="sm" fw={active ? 600 : 500} style={{ whiteSpace: 'nowrap' }}>
          {item.label}
        </Text>
      ) : null}
    </UnstyledButton>
  )

  return compact ? (
    <Tooltip label={item.label} position="right" withArrow>
      {content}
    </Tooltip>
  ) : (
    content
  )
}

export default function ControlShell() {
  const location = useLocation()
  const isMobile = useMediaQuery('(max-width: 992px)')

  const [mobileOpened, { toggle: toggleMobile, close: closeMobile }] = useDisclosure(false)
  const [navCompact, setNavCompact] = useLocalStorage({
    key: 'baseliner.control.navCompact',
    defaultValue: false,
  })

  const navWidth = isMobile ? NAV_W_MOBILE : navCompact ? NAV_W_COMPACT : NAV_W

  return (
    <AppShell
      padding="lg"
      header={{ height: 68 }}
      navbar={{ width: navWidth, breakpoint: 'md', collapsed: { mobile: !mobileOpened } }}
      styles={{
        header: {
          borderBottom: '1px solid rgba(255,255,255,0.20)',
          background: 'var(--mantine-color-dark-7)',
        },
        navbar: {
          background: 'var(--mantine-color-dark-7)',
          color: 'rgba(255,255,255,0.92)',
          borderRight: '1px solid rgba(255,255,255,0.16)',
        },
      }}
    >
      <AppShell.Header px="lg">
        <Group h="100%" justify="space-between" wrap="nowrap">
          <Group gap="xs" wrap="nowrap">
            <Burger
              opened={mobileOpened}
              onClick={toggleMobile}
              hiddenFrom="md"
              size="sm"
              aria-label={mobileOpened ? 'Close navigation menu' : 'Open navigation menu'}
            />
            <Tooltip
              label={navCompact ? 'Expand navigation' : 'Collapse navigation'}
              position="bottom"
              withArrow
            >
              <ActionIcon
                variant="subtle"
                color="gray"
                visibleFrom="md"
                onClick={() => setNavCompact((v) => !v)}
                aria-label={navCompact ? 'Expand navigation' : 'Collapse navigation'}
              >
                {navCompact ? (
                  <IconLayoutSidebarLeftExpand size={18} />
                ) : (
                  <IconLayoutSidebarLeftCollapse size={18} />
                )}
              </ActionIcon>
            </Tooltip>
          </Group>
          <Box style={{ flex: 1, minWidth: 0 }}>
            <ControlHeader />
          </Box>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="md">
        <Stack h="100%" gap="md">
          {!navCompact || isMobile ? (
            <Box px={6} pt={2} pb={4}>
              <Text
                size="xs"
                fw={700}
                tt="uppercase"
                c="rgba(255,255,255,0.54)"
                style={{ letterSpacing: rem(0.55) }}
              >
                Baseliner Ops
              </Text>
              <Text size="sm" fw={600} c="rgba(255,255,255,0.92)">
                Control Plane
              </Text>
            </Box>
          ) : null}

          <ScrollArea type="never" offsetScrollbars>
            <Stack gap={6}>
              {navItems.map((item) => (
                <NavEntry
                  key={item.to}
                  item={item}
                  active={location.pathname.startsWith(item.to.split('?')[0])}
                  compact={navCompact && !isMobile}
                  onNavigate={() => {
                    if (isMobile) closeMobile()
                  }}
                />
              ))}
            </Stack>
          </ScrollArea>

          {!navCompact || isMobile ? (
            <Box mt="auto" px={6}>
              <Text size="xs" c="rgba(255,255,255,0.54)">
                Fleet operations and tenant lifecycle orchestration.
              </Text>
            </Box>
          ) : null}
        </Stack>
      </AppShell.Navbar>

      <AppShell.Main>
        <Box mx="auto" maw={1440}>
          <Outlet />
        </Box>
      </AppShell.Main>
    </AppShell>
  )
}
