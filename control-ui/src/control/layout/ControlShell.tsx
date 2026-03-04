import type { ElementType } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import {
  ActionIcon,
  AppShell,
  Box,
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
  IconMenu2,
  IconNetwork,
  IconPlugConnected,
  IconReportAnalytics,
  IconServer,
  IconSettings,
  IconUsers,
} from '@tabler/icons-react'
import { AppLogo } from '../../components/AppLogo'
import ControlHeader from '../components/ControlHeader'
import { prefetchControlRoute } from '../routes/lazyPages'

type NavItem = { label: string; icon: ElementType; to: string }

const NAV_W = 252
const NAV_W_COMPACT = 76
const NAV_W_MOBILE = 232
const CONTROL_UI_VERSION = __CONTROL_UI_VERSION__

const navItems: NavItem[] = [
  { label: 'Dashboard', icon: IconLayoutDashboard, to: '/dashboard' },
  { label: 'Instances', icon: IconServer, to: '/instances' },
  { label: 'Databases', icon: IconDatabase, to: '/database' },
  { label: 'Nodes', icon: IconNetwork, to: '/nodes' },
  { label: 'Reports', icon: IconReportAnalytics, to: '/reports' },
  { label: 'Integrations', icon: IconPlugConnected, to: '/integrations' },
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
  index,
  onNavigate,
  onIntent,
}: {
  item: NavItem
  active: boolean
  compact: boolean
  index: number
  onNavigate?: () => void
  onIntent?: () => void
}) {
  const Icon = item.icon
  const iconSize = compact ? 24 : 18
  const iconStroke = compact ? 2.5 : 2.2

  const button = (
    <UnstyledButton
      component={NavLink}
      to={item.to}
      onClick={onNavigate}
      onMouseEnter={onIntent}
      onFocus={onIntent}
      aria-label={item.label}
      aria-current={active ? 'page' : undefined}
      style={{
        width: '100%',
        display: 'block',
        overflow: 'hidden',
        padding: compact ? rem(12) : `${rem(11)} ${rem(12)}`,
        borderRadius: rem(10),
        textDecoration: 'none',
        background: active ? 'rgba(255,255,255,0.10)' : 'rgba(255,255,255,0.02)',
        color: active ? 'var(--mantine-color-gray-0)' : 'rgba(255,255,255,0.80)',
        border: `1px solid ${active ? 'rgba(255,255,255,0.14)' : 'rgba(255,255,255,0.06)'}`,
        boxShadow: active ? 'inset 2px 0 0 rgba(166,181,122,0.95)' : 'none',
        transition:
          'background-color var(--bl-motion-fast), border-color var(--bl-motion-fast), color var(--bl-motion-fast)',
        animation: 'bl-nav-entry-in 320ms var(--bl-ease-standard) both',
        animationDelay: `${80 + index * 16}ms`,
      }}
    >
      <Group
        gap={compact ? 0 : 10}
        wrap="nowrap"
        justify={compact ? 'center' : 'flex-start'}
        style={{ width: '100%', minWidth: 0 }}
      >
        <Icon
          size={iconSize}
          stroke={iconStroke}
          color={active ? 'rgba(255,255,255,0.90)' : 'rgba(255,255,255,0.80)'}
        />
        {!compact ? (
          <Text
            c={active ? 'gray.0' : 'rgba(255,255,255,0.78)'}
            fw={active ? 600 : 500}
            style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}
          >
            {item.label}
          </Text>
        ) : null}
      </Group>
    </UnstyledButton>
  )

  return compact ? (
    <Tooltip label={item.label} position="right" withArrow>
      {button}
    </Tooltip>
  ) : (
    button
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
      header={{ height: 64 }}
      navbar={{ width: navWidth, breakpoint: 'md', collapsed: { mobile: !mobileOpened } }}
      styles={{
        header: {
          background: 'var(--mantine-color-gray-0)',
          borderBottom: 'none',
          boxShadow: 'inset 0 -1px 0 rgba(0,0,0,0.04), inset 0 1px 0 rgba(255,255,255,0.50)',
        },
        navbar: {
          background:
            'linear-gradient(180deg, rgba(62,68,64,0.98) 0%, rgba(86,92,88,0.98) 58%, rgba(74,80,76,0.98) 100%)',
          color: 'rgba(255,255,255,0.92)',
          borderRight: '1px solid rgba(255,255,255,0.06)',
        },
        main: {
          background: 'transparent',
        },
      }}
    >
      <AppShell.Header>
        <Box
          style={{
            height: 64,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            paddingLeft: rem(8),
            paddingRight: rem(14),
            background: 'var(--mantine-color-gray-0)',
            boxShadow: 'inset 0 -1px 0 rgba(0,0,0,0.04), inset 0 1px 0 rgba(255,255,255,0.50)',
          }}
        >
          <Group gap={8} wrap="nowrap" align="center">
            <ActionIcon
              variant="subtle"
              size="md"
              onClick={() => {
                if (isMobile) toggleMobile()
                else setNavCompact((v) => !v)
              }}
              aria-label="Toggle navigation"
            >
              <IconMenu2 size={20} stroke={2.3} />
            </ActionIcon>

            <UnstyledButton component={Link} to="/dashboard" style={{ display: 'flex' }}>
              <AppLogo collapsed={navCompact && !isMobile} markH={34} wordmarkH={22} />
            </UnstyledButton>
            {!navCompact || isMobile ? (
              <Text c="dimmed" size="xs" fw={500} style={{ letterSpacing: '0.01em' }}>
                {`Control Plane v${CONTROL_UI_VERSION}`}
              </Text>
            ) : null}
          </Group>
          <Box style={{ flex: 1, minWidth: 0 }}>
            <ControlHeader />
          </Box>
        </Box>
      </AppShell.Header>

      <AppShell.Navbar p="md">
        <Stack h="100%" gap="sm">
          <ScrollArea type="never" offsetScrollbars>
            <Stack gap={6}>
              {navItems.map((item, index) => (
                <NavEntry
                  key={item.to}
                  item={item}
                  active={location.pathname.startsWith(item.to.split('?')[0])}
                  compact={navCompact && !isMobile}
                  index={index}
                  onIntent={() => prefetchControlRoute(item.to)}
                  onNavigate={() => {
                    if (isMobile) closeMobile()
                  }}
                />
              ))}
            </Stack>
          </ScrollArea>
        </Stack>
      </AppShell.Navbar>

      <AppShell.Main>
        <Box
          mx="auto"
          maw={1560}
          px={{ base: 'xs', sm: 'sm', md: 'md' }}
          pt="md"
          pb="lg"
          className="bl-page-stage"
        >
          <Outlet />
        </Box>
      </AppShell.Main>
    </AppShell>
  )
}
