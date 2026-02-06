import { AppLogo } from '../../components/AppLogo'
import { Button, Card, CopyButton, Group, Stack, Text, TextInput } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import PageHeader from '../components/PageHeader'
import { ErrorState, LoadingState } from '../components/States'
import { controlApi } from '../lib/api'

export default function SettingsPage() {
  const query = useQuery({
    queryKey: ['control', 'settings'],
    queryFn: controlApi.getSettings,
  })

  if (query.isLoading) return <LoadingState message="Loading settings..." />
  if (query.isError || !query.data) return <ErrorState message="Unable to load settings." />

  const settings = query.data

  return (
    <Stack gap="md">
      <PageHeader title="Settings" description="Control plane configuration overview." />

      <Card padding="md">
        <Text fw={600} mb="sm">
          Branding
        </Text>
        <Group>
          <AppLogo />
          <Stack gap={0}>
            <Text fw={600}>{settings.appName}</Text>
            <Text size="sm" c="dimmed">
              Control plane UI preview
            </Text>
          </Stack>
        </Group>
      </Card>

      <Card padding="md">
        <Text fw={600} mb="sm">
          Feed public key
        </Text>
        <Group align="flex-end">
          <TextInput value={settings.feedPublicKey} readOnly label="Ed25519 public key" style={{ flex: 1 }} />
          <CopyButton value={settings.feedPublicKey}>
            {({ copied, copy }) => (
              <Button onClick={copy} variant={copied ? 'filled' : 'light'}>
                {copied ? 'Copied' : 'Copy'}
              </Button>
            )}
          </CopyButton>
        </Group>
      </Card>

      <Card padding="md">
        <Text fw={600} mb="sm">
          Environment info
        </Text>
        <Stack gap="xs">
          <Text size="sm">Environment: {settings.environment}</Text>
          <Text size="sm">Region: {settings.region}</Text>
          <Text size="sm">Control plane version: {settings.controlPlaneVersion}</Text>
        </Stack>
      </Card>
    </Stack>
  )
}
