import { Badge, Card, Group, Stack, Text, Title } from '@mantine/core'
import { loadSession } from '../lib/auth'

export default function SettingsPage() {
  const s = loadSession()

  return (
    <Card withBorder radius="lg" padding="md">
      <Group justify="space-between" mb="sm">
        <Title order={2} m={0} fz={18} c="#1F2937">
          Settings
        </Title>
      </Group>

      <Stack gap={8}>
        <Text fz={13} c="dimmed">
          Configuration is currently stored locally in your browser (admin key + API base URL). We'll migrate this to proper auth and
          user management.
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
