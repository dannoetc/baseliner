import { Alert, Badge, Box, Card, Grid, Group, Paper, Stack, Text, ThemeIcon, UnstyledButton } from '@mantine/core'
import { IconAdjustmentsHorizontal, IconArrowRight, IconBuilding, IconCircuitChangeover, IconDatabaseCog, IconKey, IconLink, IconListSearch, IconShieldLock, IconTool, IconWaveSquare } from '@tabler/icons-react'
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
  const { session, whoamiQ, hasAdminAccess, isSuperadmin, selectedTenantId, tenantOptions } =
    useOpsContext()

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
  const selectedTenantLabel =
    tenantOptions.find((option) => option.value === selectedTenantId)?.label || 'Tenant context required'

  return (
    <Stack gap="md">
      <OpsHeader />
      <Grid gutter="lg" align="start">
        <Grid.Col span={{ base: 12, xl: 3 }}>
          <Paper
            withBorder
            p="lg"
            style={{
              position: 'sticky',
              top: 72,
              borderColor: 'rgba(81, 87, 81, 0.12)',
              background:
                'linear-gradient(180deg, rgba(250,250,248,0.98) 0%, rgba(244,245,240,0.98) 100%)',
              boxShadow: '0 14px 30px rgba(53, 58, 54, 0.06)',
            }}
          >
            <Stack gap="md">
              <Stack gap={6}>
                <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.12em' }}>
                  Ops map
                </Text>
                <Text fw={700} size="lg">
                  Control plane sections
                </Text>
                <Text size="sm" c="dimmed">
                  Use Operations for live intervention and Workflows for rules that persist.
                </Text>
              </Stack>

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
                        padding: '0.9rem 1rem',
                        borderRadius: '1rem',
                        textDecoration: 'none',
                        border: active
                          ? '1px solid rgba(116, 129, 92, 0.34)'
                          : '1px solid rgba(81, 87, 81, 0.08)',
                        background: active
                          ? 'linear-gradient(135deg, rgba(116, 129, 92, 0.16), rgba(255,255,255,0.94))'
                          : 'rgba(255,255,255,0.72)',
                        boxShadow: active ? '0 10px 24px rgba(53, 58, 54, 0.08)' : 'none',
                      }}
                    >
                      <Group justify="space-between" align="center" wrap="nowrap">
                        <Group gap="sm" wrap="nowrap">
                          <ThemeIcon
                            radius="xl"
                            size={38}
                            variant={active ? 'filled' : 'light'}
                            color={active ? 'olive' : 'gray'}
                          >
                            <item.icon size={18} stroke={2.1} />
                          </ThemeIcon>
                          <Stack gap={0}>
                            <Text fw={700} c="gray.9">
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
                        <IconArrowRight size={16} color={active ? 'var(--mantine-color-olive-7)' : 'var(--mantine-color-gray-5)'} />
                      </Group>
                    </UnstyledButton>
                  )
                })}
              </Stack>

              <Card
                withBorder
                padding="md"
                style={{
                  borderColor: 'rgba(81, 87, 81, 0.08)',
                  background: 'rgba(255,255,255,0.82)',
                }}
              >
                <Stack gap="xs">
                  <Group justify="space-between" align="center">
                    <Text size="xs" tt="uppercase" fw={800} c="dimmed" style={{ letterSpacing: '0.12em' }}>
                      Context
                    </Text>
                    <Badge color={isSuperadmin ? 'olive' : 'gray'} variant="light">
                      {isSuperadmin ? 'superadmin' : 'tenant admin'}
                    </Badge>
                  </Group>
                  <Text fw={700}>{selectedTenantLabel}</Text>
                  <Text size="sm" c="dimmed">
                    Shell navigation gets you into Ops. This rail keeps the Ops subsections stable once you are here.
                  </Text>
                  <Group gap="xs">
                    <ThemeIcon radius="xl" size={30} variant="light" color="olive">
                      <IconCircuitChangeover size={16} stroke={2.1} />
                    </ThemeIcon>
                    <Text size="sm" c="dimmed">
                      Overview is cross-cutting. Operations is now separate from workflow configuration.
                    </Text>
                  </Group>
                </Stack>
              </Card>
            </Stack>
          </Paper>
        </Grid.Col>
        <Grid.Col span={{ base: 12, xl: 9 }}>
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
