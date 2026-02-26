import { Alert, Box, Button, Card, Group, ScrollArea, Stack, Text } from '@mantine/core'
import { IconAdjustmentsHorizontal, IconBuilding, IconChecklist, IconDatabaseCog, IconKey, IconLink, IconListSearch, IconShieldLock, IconTools } from '@tabler/icons-react'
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
  { to: '/ops/integrations', label: 'Integrations', icon: IconLink },
  { to: '/ops/access', label: 'Access', icon: IconKey },
  { to: '/ops/onboarding', label: 'Onboarding', icon: IconChecklist },
  { to: '/ops/enrollment', label: 'Enrollment', icon: IconShieldLock },
  { to: '/ops/audit', label: 'Audit', icon: IconListSearch },
  { to: '/ops/maintenance', label: 'Maintenance', icon: IconTools },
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
      <Card
        withBorder
        p="xs"
        style={{
          position: 'sticky',
          top: 72,
          zIndex: 20,
        }}
      >
        <ScrollArea type="never" offsetScrollbars={false}>
          <Group gap="xs" wrap="nowrap">
            {visibleItems.map((item) => {
              const active = location.pathname === item.to
              return (
                <Button
                  key={item.to}
                  component={RouterNavLink}
                  to={item.to}
                  variant={active ? 'filled' : 'light'}
                  color={active ? 'olive' : 'gray'}
                  leftSection={<item.icon size={16} stroke={2.1} />}
                  size="md"
                  styles={{
                    root: {
                      flexShrink: 0,
                      fontWeight: active ? 700 : 600,
                      borderColor: active ? undefined : 'var(--mantine-color-gray-3)',
                    },
                  }}
                >
                  {item.label}
                </Button>
              )
            })}
          </Group>
        </ScrollArea>
      </Card>
      <Outlet />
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
