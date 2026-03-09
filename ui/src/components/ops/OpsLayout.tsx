import { Alert, Box, Grid, Group, Paper, Stack, Text, ThemeIcon, UnstyledButton } from '@mantine/core'
import { IconAdjustmentsHorizontal, IconBuilding, IconDatabaseCog, IconKey, IconLink, IconListSearch, IconShieldLock, IconTool, IconWaveSquare } from '@tabler/icons-react'
import { NavLink as RouterNavLink, Outlet, useLocation, Navigate } from 'react-router-dom'
import OpsHeader from './OpsHeader'
import { OpsProvider, useOpsContext } from '../../features/ops/context'

type OpsNavItem = {
  to: string
  label: string
  icon: React.ComponentType<{ size?: number; stroke?: number }>
  superadminOnly?: boolean
}

const NAV_ITEMS: OpsNavItem[] = [
  { to: '/ops', label: 'Overview', icon: IconAdjustmentsHorizontal },
  { to: '/ops/tenants', label: 'Tenants', icon: IconBuilding, superadminOnly: true },
  { to: '/ops/operations', label: 'Operations', icon: IconTool },
  { to: '/ops/workflows', label: 'Workflows', icon: IconWaveSquare },
  { to: '/ops/integrations', label: 'Integrations', icon: IconLink },
  { to: '/ops/access', label: 'Access', icon: IconKey },
  { to: '/ops/enrollment', label: 'Enrollment', icon: IconShieldLock },
  { to: '/ops/audit', label: 'Audit', icon: IconListSearch },
  { to: '/ops/settings', label: 'Global Settings', icon: IconDatabaseCog, superadminOnly: true },
]

function OpsLayoutContent() {
  const location = useLocation()
  const { session, whoamiQ, hasAdminAccess, isSuperadmin } = useOpsContext()

  if (!session) {
    return (
      <Box p="lg">
        <Alert title="Login required" color="red">Please sign in first.</Alert>
      </Box>
    )
  }

  if (whoamiQ.isLoading) {
    return (
      <Box p="lg">
        <Text c="dimmed">Loading admin session…</Text>
      </Box>
    )
  }

  if (whoamiQ.isError) {
    return (
      <Box p="lg">
        <Alert title="Failed to load /admin/whoami" color="red">
          Unable to load admin context.
        </Alert>
      </Box>
    )
  }

  if (!hasAdminAccess) {
    return (
      <Box p="lg">
        <Alert title="Admin scope required" color="red">
          Your current session does not include tenant_admin or superadmin scope.
        </Alert>
      </Box>
    )
  }

  if (location.pathname === '/ops') {
    // allow overview
  }

  if (!isSuperadmin && (location.pathname === '/ops/tenants' || location.pathname === '/ops/settings')) {
    return <Navigate to="/ops" replace />
  }

  const visibleItems = NAV_ITEMS.filter((item) => !item.superadminOnly || isSuperadmin)

  return (
    <Stack gap="md">
      <OpsHeader />
      <Grid gutter="lg" align="start">
        <Grid.Col span={{ base: 12, xl: 2 }} order={{ base: 1, xl: 1 }}>
          <Paper
            withBorder
            p="sm"
            style={{
              position: 'sticky',
              top: 72,
              maxWidth: '15rem',
              borderColor: 'rgba(81, 87, 81, 0.08)',
              background: 'rgba(248, 247, 247, 0.74)',
              boxShadow: '0 6px 16px rgba(53, 58, 54, 0.04)',
            }}
          >
            <Stack gap="xs">
              <Text size="xs" tt="uppercase" fw={700} c="dimmed" px="sm" pt="xs" style={{ letterSpacing: '0.08em' }}>
                Ops sections
              </Text>
              <Stack gap="xs">
                {visibleItems.map((item) => {
                  const active = location.pathname === item.to
                  return (
                    <UnstyledButton
                      key={item.to}
                      component={RouterNavLink}
                      to={item.to}
                      style={{
                        display: 'block',
                        width: '100%',
                        padding: '0.72rem 0.8rem',
                        borderRadius: '0.8rem',
                        textDecoration: 'none',
                        border: active
                          ? '1px solid rgba(116, 129, 92, 0.22)'
                          : '1px solid transparent',
                        background: active ? 'rgba(116, 129, 92, 0.10)' : 'transparent',
                      }}
                    >
                      <Group align="center" wrap="nowrap">
                        <Group gap="sm" wrap="nowrap">
                          <ThemeIcon
                            radius="xl"
                            size={30}
                            variant="light"
                            color={active ? 'olive' : 'gray'}
                          >
                            <item.icon size={16} stroke={2.1} />
                          </ThemeIcon>
                          <Stack gap={0}>
                            <Text fw={active ? 700 : 600} c="gray.9" size="sm">
                              {item.label}
                            </Text>
                            <Text size="xs" c="dimmed">
                              {item.to === '/ops/operations'
                                ? 'Immediate actions'
                                : item.to === '/ops/workflows'
                                  ? 'Recurring policy'
                                  : item.to === '/ops'
                                    ? 'Start here'
                                    : 'Ops surface'}
                            </Text>
                          </Stack>
                        </Group>
                      </Group>
                    </UnstyledButton>
                  )
                })}
              </Stack>
            </Stack>
          </Paper>
        </Grid.Col>
        <Grid.Col span={{ base: 12, xl: 10 }} order={{ base: 2, xl: 2 }}>
          <Outlet />
        </Grid.Col>
      </Grid>
    </Stack>
  )
}

export default function OpsLayout() {
  return (
    <OpsProvider>
      <OpsLayoutContent />
    </OpsProvider>
  )
}
