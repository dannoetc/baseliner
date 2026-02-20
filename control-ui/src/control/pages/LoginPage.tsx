import { Button, Card, PasswordInput, Stack, Text, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useState } from 'react'
import { ApiError, controlApi } from '../lib/api'

type LoginPageProps = {
  onAuthenticated: () => void
}

export default function LoginPage({ onAuthenticated }: LoginPageProps) {
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async () => {
    if (!password.trim()) return
    setLoading(true)
    try {
      await controlApi.login(password.trim())
      onAuthenticated()
    } catch (error) {
      const message =
        error instanceof ApiError && error.status === 401
          ? 'Invalid credentials.'
          : error instanceof Error
            ? error.message
            : 'Login failed.'
      notifications.show({ color: 'red', title: 'Login failed', message })
    } finally {
      setLoading(false)
    }
  }

  return (
    <Stack align="center" justify="center" style={{ minHeight: '100vh' }}>
      <Card withBorder shadow="sm" padding="lg" w={420}>
        <Stack gap="md">
          <div>
            <Title order={3}>Control Plane Sign In</Title>
            <Text size="sm" c="dimmed">
              Authenticate to access operations.
            </Text>
          </div>
          <PasswordInput
            label="Password"
            value={password}
            onChange={(event) => setPassword(event.currentTarget.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                void handleSubmit()
              }
            }}
          />
          <Button onClick={() => void handleSubmit()} loading={loading} disabled={!password.trim()}>
            Sign in
          </Button>
        </Stack>
      </Card>
    </Stack>
  )
}
