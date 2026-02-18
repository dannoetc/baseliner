import { AppLogo } from '../../components/AppLogo'
import { Button, Card, CopyButton, Group, Stack, Text, TextInput } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import PageHeader from '../components/PageHeader'
import { ErrorState, LoadingState } from '../components/States'
import { controlApi } from '../lib/api'

export default function SettingsPage() {
  const query = useQuery({
    queryKey: ['control', 'settings'],
    queryFn: controlApi.getSettings,
  })
  const rolloutQuery = useQuery({
    queryKey: ['control', 'settings', 'rollout'],
    queryFn: controlApi.getRolloutConfig,
  })

  const [stableApiImage, setStableApiImage] = useState('')
  const [stableUiImage, setStableUiImage] = useState('')
  const [betaApiImage, setBetaApiImage] = useState('')
  const [betaUiImage, setBetaUiImage] = useState('')

  useEffect(() => {
    if (!rolloutQuery.data) return
    setStableApiImage(rolloutQuery.data.stable.apiImage)
    setStableUiImage(rolloutQuery.data.stable.uiImage)
    setBetaApiImage(rolloutQuery.data.beta.apiImage)
    setBetaUiImage(rolloutQuery.data.beta.uiImage)
  }, [rolloutQuery.data])

  if (query.isLoading) return <LoadingState message="Loading settings..." />
  if (query.isError || !query.data) return <ErrorState message="Unable to load settings." />
  if (rolloutQuery.isLoading) return <LoadingState message="Loading rollout settings..." />
  if (rolloutQuery.isError || !rolloutQuery.data)
    return <ErrorState message="Unable to load rollout settings." />

  const settings = query.data

  const handleSaveRollout = async () => {
    const result = await controlApi.updateRolloutConfig({
      stable: { apiImage: stableApiImage.trim(), uiImage: stableUiImage.trim() },
      beta: { apiImage: betaApiImage.trim(), uiImage: betaUiImage.trim() },
      updatedAt: rolloutQuery.data.updatedAt,
    })
    notifications.show({
      title: 'Rollout settings saved',
      message: `Updated at ${new Date(result.updatedAt).toLocaleString()}`,
    })
    await rolloutQuery.refetch()
  }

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

      <Card padding="md">
        <Text fw={600} mb="sm">
          Channel rollout images
        </Text>
        <Stack gap="sm">
          <Text size="sm" c="dimmed">
            Set per-channel API/UI images used when provisioning new tenant instances.
          </Text>
          <Group grow>
            <TextInput
              label="Stable API image"
              value={stableApiImage}
              onChange={(event) => setStableApiImage(event.currentTarget.value)}
              placeholder="ghcr.io/org/baseliner-api:stable"
            />
            <TextInput
              label="Stable UI image"
              value={stableUiImage}
              onChange={(event) => setStableUiImage(event.currentTarget.value)}
              placeholder="ghcr.io/org/baseliner-ui:stable"
            />
          </Group>
          <Group grow>
            <TextInput
              label="Beta API image"
              value={betaApiImage}
              onChange={(event) => setBetaApiImage(event.currentTarget.value)}
              placeholder="ghcr.io/org/baseliner-api:beta"
            />
            <TextInput
              label="Beta UI image"
              value={betaUiImage}
              onChange={(event) => setBetaUiImage(event.currentTarget.value)}
              placeholder="ghcr.io/org/baseliner-ui:beta"
            />
          </Group>
          <Group justify="space-between">
            <Text size="xs" c="dimmed">
              Last updated: {new Date(rolloutQuery.data.updatedAt).toLocaleString()}
            </Text>
            <Button onClick={handleSaveRollout}>Save rollout settings</Button>
          </Group>
        </Stack>
      </Card>
    </Stack>
  )
}
