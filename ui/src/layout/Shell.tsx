import { AppLogo } from '../components/AppLogo'
import { Link } from 'react-router-dom'
import type { CSSProperties, ElementType } from 'react'
import { useEffect, useMemo, useState, useRef } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  ActionIcon,
  AppShell,
  Avatar,
  Box,
  Divider,
  Group,
  Indicator,
  Paper,
  Menu,
  ScrollArea,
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
  IconCheck,
  IconChevronDown,
  IconAlertTriangle,
  IconDeviceDesktop,
  IconFileText,
  IconHelpCircle,
  IconLibrary,
  IconLayoutDashboard,
  IconListDetails,
  IconMenu2,
  IconPlus,
  IconShieldCheck,
  IconSearch,
  IconSettings,
  IconTrash,
} from '@tabler/icons-react'
import { api, type ApiError, type TenantSummary } from '../lib/api'
import { clearSession, loadSession, saveSession } from '../lib/auth'
import {
  clearNotifications,
  listAppNotifications,
  markAllNotificationsRead,
  subscribeNotificationCenter,
  type AppNotification,
} from '../lib/notificationCenter'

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

type NavItem = { label: string; icon: ElementType; to: string; adminOnly?: boolean }
type SearchResult = {
  id: string
  label: string
  description?: string
  kind: 'device' | 'policy'
}

function includesCI(haystack: string, needle: string) {
  return haystack.toLowerCase().includes(needle.toLowerCase())
}

const navItems: NavItem[] = [
  { label: 'Dashboard', icon: IconLayoutDashboard, to: '/dashboard' },
  { label: 'Devices', icon: IconDeviceDesktop, to: '/devices' },
  { label: 'Incident Center', icon: IconAlertTriangle, to: '/incident-center' },
  { label: 'Policies', icon: IconFileText, to: '/policies' },
  { label: 'Runs & Logs', icon: IconListDetails, to: '/logs' },
  { label: 'Compliance', icon: IconShieldCheck, to: '/compliance' },
  { label: 'Library', icon: IconLibrary, to: '/library' },
  { label: 'Settings', icon: IconSettings, to: '/settings' },
]

function NavEntry({ item, active, compact, onNavigate }: { item: NavItem; active: boolean; compact: boolean; onNavigate?: () => void }) {
  const Icon = item.icon
  const iconSize = compact ? 24 : 18
  const iconStroke = compact ? 2.5 : 2.2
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
        padding: compact ? rem(12) : `${rem(10)} ${rem(12)}`,
        borderRadius: rem(10),
        textDecoration: 'none',
        background: active ? 'rgba(255,255,255,0.10)' : 'transparent',
        border: active ? '1px solid rgba(255,255,255,0.14)' : '1px solid transparent',
      }}
    >

      <Group gap={compact ? 0 : 10} wrap="nowrap" justify={compact ? 'center' : 'flex-start'} style={{ width: '100%', minWidth: 0 }}>

        <Icon
          size={iconSize}
          stroke={iconStroke}
          color={active ? 'rgba(255,255,255,0.90)' : 'rgba(255,255,255,0.80)'}
        />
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

function normalizeSearchResults(data: any): SearchResult[] {
  const results: SearchResult[] = []
  const pushDevice = (device: any) =>
    results.push({
      id: device.id,
      label: device.hostname || device.device_key || device.id,
      description: [device.os, device.os_version].filter(Boolean).join(' '),
      kind: 'device',
    })
  const pushPolicy = (policy: any) =>
    results.push({
      id: policy.id,
      label: policy.name || policy.id,
      description: policy.is_active ? 'Active policy' : 'Inactive policy',
      kind: 'policy',
    })

  if (Array.isArray(data?.items)) {
    for (const item of data.items) {
      if (item?.kind === 'device' || item?.type === 'device') {
        pushDevice(item)
      } else if (item?.kind === 'policy' || item?.type === 'policy') {
        pushPolicy(item)
      } else if (item?.device_id || item?.hostname) {
        pushDevice(item)
      } else if (item?.name) {
        pushPolicy(item)
      }
    }
  }

  if (Array.isArray(data?.devices)) data.devices.forEach(pushDevice)
  if (Array.isArray(data?.policies)) data.policies.forEach(pushPolicy)

  return results
}

const UNNAMED_TENANT = 'Unnamed tenant'

function normalizeTenantSummary(tenant: { id: string; name?: string | null }): TenantSummary {
  const name = tenant.name?.trim() || UNNAMED_TENANT
  return { id: tenant.id, name }
}

function normalizeTenants(items: Array<{ id: string; name?: string | null }>): TenantSummary[] {
  return items.map((tenant) => normalizeTenantSummary(tenant))
}

function scoreSearchResult(result: SearchResult, query: string) {
  const label = result.label.toLowerCase()
  if (label === query) return 0
  if (label.startsWith(query)) return 1
  if (label.includes(query)) return 2
  return 3
}

function notificationColor(level: AppNotification['level']): string {
  if (level === 'success') return 'green'
  if (level === 'warning') return 'yellow'
  if (level === 'error') return 'red'
  return 'blue'
}

export default function Shell() {
  const isMobile = useMediaQuery('(max-width: 768px)')
  const location = useLocation()
  const navigate = useNavigate()

  const [whoami, setWhoami] = useState<any | null>(null)
  const [tenants, setTenants] = useState<TenantSummary[]>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [searchResults, setSearchResults] = useState<SearchResult[]>([])
  const [searchLoading, setSearchLoading] = useState(false)
  const [searchError, setSearchError] = useState('')
  const [appNotifications, setAppNotifications] = useState<AppNotification[]>(() =>
    listAppNotifications()
  )
  const [creatingTenant, setCreatingTenant] = useState(false)
  const reqIdRef = useRef(0);
  const navBg = makeNavBackground(-HEADER_H)
  const NAV_W = 260;
  const NAV_W_COMPACT = 76;
  const NAV_W_MOBILE = 220;
  const session = loadSession()
  const isOidc = session?.authMode === 'oidc'

  const [mobileOpened, { toggle: toggleMobile, close: closeMobile }] = useDisclosure(false);
  const [navCompact, setNavCompact] = useLocalStorage({
    key: 'baseliner.navCompact',
    defaultValue: false,
  });

  const toggleNavCompact = () => setNavCompact((v) => !v);

  const navWidth = navCompact ? NAV_W_COMPACT : NAV_W;
  const navbarWidth = isMobile ? NAV_W_MOBILE : navWidth;

  useEffect(() => {
    let active = true

    const loadWhoami = async () => {
      try {
        const data = await api.whoami()
        if (active) setWhoami(data)
      } catch (err) {
        console.error('Failed to load whoami', err)
        if (active) setWhoami(null)
      }
    }

    const loadTenants = async () => {
      try {
        const data = await api.listTenants()
        let items: TenantSummary[] = []
        if ('items' in data || 'tenants' in data) {
          // TypeScript now knows data has items/tenants
          items = normalizeTenants(data?.items ?? data?.tenants ?? [])
        } else if ('memberships' in data && Array.isArray(data.memberships)) {
          items = normalizeTenants(
            data.memberships.map((membership: any) => ({
              id: membership.tenant_id,
              name: membership.tenant_name,
            }))
          )
        }
        if (active) setTenants(items)
      } catch (err) {
        console.error('Failed to load tenants', err)
        if (active) setTenants([])
      }
    }

    loadWhoami()
    loadTenants()

    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (isOidc || tenants.length > 0) return
    const fallbackId =
      whoami?.tenant?.id || whoami?.tenant_id || whoami?.effective_tenant_id || whoami?.admin?.effective_tenant_id
    if (!fallbackId) return
    setTenants([normalizeTenantSummary({ id: fallbackId, name: whoami?.tenant?.name })])
  }, [isOidc, tenants.length, whoami])

  const userProfile = useMemo(() => {
    const name =
      whoami?.admin?.oidc_admin?.display_name ||
      whoami?.admin?.oidc_admin?.email ||
      whoami?.user?.display_name ||
      whoami?.user?.name ||
      whoami?.user?.email ||
      whoami?.name ||
      whoami?.username ||
      whoami?.email ||
      whoami?.admin_key?.note ||
      'Admin'
    const email = whoami?.user?.email || whoami?.email || ''
    const initials = name
      .split(' ')
      .map((part: string) => part[0])
      .filter(Boolean)
      .slice(0, 2)
      .join('')
      .toUpperCase()
    return { name, email, initials: initials || 'A' }
  }, [whoami])

  const isSuperadmin = useMemo(() => {
    if (whoami?.principal_type !== 'admin') return false
    const scope = whoami?.admin?.admin_key?.scope || whoami?.admin_key?.scope
    if (scope === 'superadmin') return true
    return Boolean(whoami?.admin?.oidc_admin || whoami?.oidc_admin)
  }, [whoami])
  const hasOpsAccess = useMemo(() => {
    const scope = whoami?.admin?.admin_key?.scope || whoami?.admin_key?.scope
    const scopeVal = String(scope ?? '')
    if (scopeVal === 'tenant_admin' || scopeVal === 'superadmin') return true
    return Boolean(whoami?.admin?.oidc_admin || whoami?.oidc_admin)
  }, [whoami])
  const visibleNavItems = useMemo(
    () => navItems.filter((item) => !item.adminOnly || hasOpsAccess),
    [hasOpsAccess]
  )
  const unreadNotifications = useMemo(
    () => appNotifications.filter((item) => !item.readAt).length,
    [appNotifications]
  )

  const selectedTenantId = isOidc
    ? whoami?.user?.selected_tenant_id || whoami?.admin?.effective_tenant_id || session?.tenantId
    : whoami?.tenant?.id || whoami?.tenant_id || session?.tenantId
  const selectedTenantName = selectedTenantId
    ? whoami?.tenant?.name ||
      tenants.find((tenant) => tenant.id === selectedTenantId)?.name ||
      UNNAMED_TENANT
    : 'Select tenant'

  useEffect(() => {
    setAppNotifications(listAppNotifications())
    return subscribeNotificationCenter(() => {
      setAppNotifications(listAppNotifications())
    })
  }, [])

  useEffect(() => {
    const trimmed = searchQuery.trim()

    // If empty, close dropdown + stop loading
    if (!trimmed) {
      setSearchResults([])
      setSearchError('')
      setSearchLoading(false)
      return
    }

    const myReqId = ++reqIdRef.current
    setSearchLoading(true)
    setSearchError('')

    const timeout = window.setTimeout(async () => {
      const results: SearchResult[] = []

      try {
        const data = await api.searchAdmin(trimmed)
        results.push(...normalizeSearchResults(data))
      } catch (err) {
        const apiErr = err as ApiError

        // Fallback when search endpoint isn't implemented yet
        if (apiErr?.status === 404) {
          try {
            const [devicesResult, policiesResult] = await Promise.allSettled([
              api.listDevices({ limit: 200 }),
              api.listPolicies({ limit: 200 }),
            ])

            if (devicesResult.status === 'fulfilled') {
              const devices = devicesResult.value?.items || []
              devices
                .filter((d: any) => {
                  const host = String(d.hostname ?? '')
                  const key = String(d.device_key ?? '')
                  return includesCI(host, trimmed) || includesCI(key, trimmed)
                })
                .slice(0, 6)
                .forEach((d: any) => {
                  results.push({
                    id: d.id,
                    label: d.hostname || d.device_key || d.id,
                    description: `device_key: ${d.device_key ?? '-'}`,
                    kind: 'device',
                  })
                })
            }

            if (policiesResult.status === 'fulfilled') {
              const policies = policiesResult.value?.items || []
              policies
                .filter((p: any) => includesCI(String(p.name ?? ''), trimmed))
                .slice(0, 6)
                .forEach((p: any) => {
                  results.push({
                    id: p.id,
                    label: p.name || p.id,
                    description: p.is_active ? 'Active policy' : 'Inactive policy',
                    kind: 'policy',
                  })
                })
            }
          } catch (fallbackErr) {
            console.error('Search fallback failed', fallbackErr)
            if (reqIdRef.current === myReqId) {
              setSearchError('Search unavailable')
              setSearchLoading(false)
            }
            return
          }
        } else {
          console.error('Search failed', err)
          if (reqIdRef.current === myReqId) {
            setSearchError('Search unavailable')
            setSearchLoading(false)
          }
          return
        }
      }

      // Dedupe + rank
      const qLower = trimmed.toLowerCase()
      const unique = new Map<string, SearchResult>()

      for (const r of results) {
        if (r.label.toLowerCase().includes(qLower)) {
          unique.set(`${r.kind}-${r.id}`, r)
        }
      }

      const sorted = Array.from(unique.values()).sort((a, b) => {
        const scoreDiff = scoreSearchResult(a, qLower) - scoreSearchResult(b, qLower)
        if (scoreDiff !== 0) return scoreDiff
        return a.label.toLowerCase().localeCompare(b.label.toLowerCase())
      })

      // Only update UI if this is still the latest request
      if (reqIdRef.current === myReqId) {
        setSearchResults(sorted.slice(0, 12))
        setSearchLoading(false)
      }
    }, 300)

    return () => {
      clearTimeout(timeout)
    }
  }, [searchQuery])
  const handleTenantSelect = async (tenantId: string) => {
    const activeSession = loadSession()
    if (!activeSession) return
    if (activeSession.authMode === 'oidc') {
      try {
        await api.setAuthTenant(tenantId)
      } catch (err) {
        console.error('Failed to set tenant', err)
        return
      }
    }
    saveSession({ ...activeSession, tenantId })
    window.location.reload()
  }

  const handleCreateTenant = async () => {
    if (creatingTenant) return
    const name = window.prompt('New tenant name')
    const tenantName = String(name || '').trim()
    if (!tenantName) return

    setCreatingTenant(true)
    try {
      await api.createTenant(tenantName)
      const data = await api.listTenants()
      let items: TenantSummary[] = []
      if ('items' in data || 'tenants' in data) {
        items = normalizeTenants((data as any)?.items ?? (data as any)?.tenants ?? [])
      } else if ('memberships' in data && Array.isArray((data as any).memberships)) {
        items = normalizeTenants(
          (data as any).memberships.map((membership: any) => ({
            id: membership.tenant_id,
            name: membership.tenant_name,
          }))
        )
      }
      setTenants(items)
    } catch (err) {
      console.error('Failed to create tenant', err)
    } finally {
      setCreatingTenant(false)
    }
  }

  const handleSearchSelect = (result: SearchResult) => {
    if (result.kind === 'device') navigate(`/devices/${result.id}`)
    if (result.kind === 'policy') navigate(`/policies/${result.id}`)
    setSearchQuery('')
    setSearchResults([])
  }

  const handleSignOut = () => {
    clearSession()
    navigate('/login')
  }

  const searchDropdownVisible =
    searchQuery.trim().length > 0 && (searchLoading || searchError || searchResults.length > 0)

  const searchInput = (
    <Box style={{ position: 'relative', width: '100%' }}>
      <TextInput
        placeholder="Search devices, policies, reports..."
        radius="xl"
        size="md"
        w="100%"
        leftSectionPointerEvents="none"
        leftSection={<IconSearch size={18} />}
        value={searchQuery}
        onChange={(event) => setSearchQuery(event.currentTarget.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && searchResults[0]) {
            handleSearchSelect(searchResults[0])
          }
        }}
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
          section: { color: 'rgba(255,255,255,0.78)' },
        }}
      />
      {searchDropdownVisible && (
        <Paper
          shadow="md"
          radius="md"
          p="xs"
          style={{
            position: 'absolute',
            top: 'calc(100% + 6px)',
            left: 0,
            right: 0,
            zIndex: 10,
          }}
        >
          <Stack gap={6}>
            {searchLoading && <Text size="sm">Searching…</Text>}
            {searchError && <Text size="sm" c="red.6">{searchError}</Text>}
            {!searchLoading && !searchError && searchResults.length === 0 && (
              <Text size="sm" c="dimmed">No results</Text>
            )}
            {!searchLoading && !searchError && searchResults.map((result) => (
              <UnstyledButton
                key={`${result.kind}-${result.id}`}
                onClick={() => handleSearchSelect(result)}
                style={{ textAlign: 'left', padding: `${rem(6)} ${rem(8)}`, borderRadius: rem(8) }}
              >
                <Text fw={600} size="sm">
                  {result.label}
                </Text>
                {result.description && (
                  <Text size="xs" c="dimmed">
                    {result.description}
                  </Text>
                )}
              </UnstyledButton>
            ))}
          </Stack>
        </Paper>
      )}
    </Box>
  )

  const notificationBell = (
    <Menu position="bottom-end" shadow="md" width={340}>
      <Menu.Target>
        <Indicator
          inline
          size={16}
          offset={4}
          disabled={unreadNotifications === 0}
          label={unreadNotifications > 9 ? '9+' : unreadNotifications}
          color="red"
        >
          <ActionIcon variant="subtle" radius="md" size="lg" color="gray" aria-label="Notifications">
            <IconBell size={23} />
          </ActionIcon>
        </Indicator>
      </Menu.Target>
      <Menu.Dropdown>
        <Group justify="space-between" px="xs" pb={4}>
          <Text fw={700} size="sm">Notifications</Text>
          <Group gap={4}>
            <ActionIcon
              size="sm"
              variant="subtle"
              aria-label="Mark all read"
              onClick={() => markAllNotificationsRead()}
            >
              <IconCheck size={14} />
            </ActionIcon>
            <ActionIcon
              size="sm"
              variant="subtle"
              color="red"
              aria-label="Clear notifications"
              onClick={() => clearNotifications()}
            >
              <IconTrash size={14} />
            </ActionIcon>
          </Group>
        </Group>
        <Menu.Divider />
        <ScrollArea type="auto" h={260}>
          <Stack gap={6} p="xs">
            {appNotifications.length === 0 ? (
              <Text c="dimmed" size="sm">No notifications yet.</Text>
            ) : (
              appNotifications.slice(0, 25).map((item) => (
                <Paper
                  key={item.id}
                  withBorder
                  p="xs"
                  style={{
                    background: item.readAt ? 'var(--mantine-color-gray-0)' : 'rgba(125, 148, 95, 0.08)',
                  }}
                >
                  <Group justify="space-between" align="flex-start" wrap="nowrap">
                    <Text fw={600} size="sm">{item.title}</Text>
                    <Text size="xs" c="dimmed">{new Date(item.createdAt).toLocaleTimeString()}</Text>
                  </Group>
                  <Text size="xs" mt={2}>{item.message}</Text>
                  <Group mt={6}>
                    <Text size="xs" c={notificationColor(item.level)} fw={700} tt="uppercase">
                      {item.level}
                    </Text>
                  </Group>
                </Paper>
              ))
            )}
          </Stack>
        </ScrollArea>
      </Menu.Dropdown>
    </Menu>
  )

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
            {visibleNavItems.map((item) => {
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

            <Menu position="top" withArrow width={240}>
              <Menu.Target>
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
                        <Text c="gray.0" fw={600} style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                          {selectedTenantName}
                        </Text>
                      )}
                    </Group>

                    {!navCompact && (
                      <IconChevronDown size={16} stroke={2.2} color="rgba(255,255,255,0.78)" />
                    )}
                  </Group>
                </UnstyledButton>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label>Tenants</Menu.Label>
                {tenants.length === 0 ? (
                  <Menu.Item disabled>No tenants available</Menu.Item>
                ) : (
                  tenants.map((tenant) => (
                    <Menu.Item
                      key={tenant.id}
                      disabled={tenant.id === selectedTenantId}
                      onClick={() => handleTenantSelect(tenant.id)}
                    >
                      {tenant.name}
                    </Menu.Item>
                  ))
                )}
                {isSuperadmin && (
                  <>
                    <Menu.Divider />
                    <Menu.Item
                      leftSection={<IconPlus size={14} />}
                      disabled={creatingTenant}
                      onClick={handleCreateTenant}
                    >
                      {creatingTenant ? 'Creating…' : 'Create tenant'}
                    </Menu.Item>
                  </>
                )}
              </Menu.Dropdown>
            </Menu>
          </Box>
        </Stack>
      </AppShell.Navbar>

      <AppShell.Header>
        <Box
          style={{
            height: isMobile ? 112 : HEADER_H,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            paddingLeft: rem(8),
            paddingRight: rem(14),
            background: "var(--mantine-color-gray-0)",
            boxShadow:
              'inset 0 -1px 0 rgba(0,0,0,0.04), inset 0 1px 0 rgba(255,255,255,0.50)',
          }}
        >
          {/* Left: hamburger */}
          <Group gap={8} wrap="nowrap" align="center">
            <ActionIcon
              variant="subtle"
              size="md"
              onClick={() => {
                if (isMobile) toggleMobile()
                else toggleNavCompact()
              }}
              aria-label="Toggle navigation"
            >
              <IconMenu2 size={20} stroke={2.3} />
            </ActionIcon>

            <UnstyledButton component={Link} to="/dashboard" style={{ display: 'flex' }}>
              <AppLogo collapsed={navCompact} markH={34} wordmarkH={22} />
            </UnstyledButton>
          </Group>

          {/* Right: your existing header content */}
          {isMobile ? (
            <Stack gap={8} style={{ width: '100%' }}>
              <Group justify="flex-end" wrap="nowrap" gap="sm">
                <ActionIcon variant="subtle" radius="md" size="lg" color="gray" aria-label="Help">
                  <IconHelpCircle size={22} />
                </ActionIcon>

                {notificationBell}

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
                        {userProfile.initials}
                      </Avatar>
                      <IconChevronDown size={16} />
                    </UnstyledButton>
                  </Menu.Target>
                  <Menu.Dropdown>
                    <Menu.Item>Profile</Menu.Item>
                    <Menu.Item>Settings</Menu.Item>
                    <Menu.Item color="red" onClick={handleSignOut}>Sign Out</Menu.Item>
                  </Menu.Dropdown>
                </Menu>
              </Group>

              {searchInput}
            </Stack>
          ) : (
            <Group gap="md" wrap="nowrap">
              <Box style={{ width: 'clamp(280px, 34vw, 520px)' }}>{searchInput}</Box>

              {notificationBell}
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
                      {userProfile.initials}
                    </Avatar>

                    <IconChevronDown size={16} />
                  </UnstyledButton>
                </Menu.Target>
                <Menu.Dropdown>
                  <Menu.Item>{userProfile.name}</Menu.Item>
                  {userProfile.email && <Menu.Item>{userProfile.email}</Menu.Item>}
                  <Menu.Divider />
                  <Menu.Item color="red" onClick={handleSignOut}>Sign out</Menu.Item>
                </Menu.Dropdown>
              </Menu>
            </Group>
          )}
        </Box>
      </AppShell.Header>

      <AppShell.Main>
        <Outlet />
      </AppShell.Main>
    </AppShell>
  )
}
