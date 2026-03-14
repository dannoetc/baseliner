import { Badge, Card, Group, Stack, Text, Title } from '@mantine/core'
import { loadSession } from '../lib/auth'

export default function SettingsPage() {
  const s = loadSession()

  return (
    <Card withBorder radius="lg" padding="md">
      <Group justify="space-between" mb="sm">
        <Title order={2} m={0} fz={18} c="gray.9">
          Settings
        </Title>
      </Group>

      <Stack gap={8}>
        <Text fz={13} c="gray.7">
          Connection details for this session. User management, integrations, and notification settings will appear here as features
          roll out.
        </Text>

        {s ? (
          <Group gap="sm">
            <Badge variant="light" color="olive">
              API: {s.apiBaseUrl}
            </Badge>
            {s.tenantId ? (
              <Badge variant="light" color="gray">
                Tenant: {s.tenantId}
              </Badge>
            ) : null}
          </Group>
        ) : null}
      </Stack>
    </Card>
  )
}
