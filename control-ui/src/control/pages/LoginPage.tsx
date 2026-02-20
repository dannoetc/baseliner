import { Button, Card, Stack, Text, Title } from '@mantine/core'
import { controlApi } from '../lib/api'

type LoginPageProps = {
  onAuthenticated?: () => void
}

export default function LoginPage({ onAuthenticated }: LoginPageProps) {
  void onAuthenticated

  const handleSignIn = () => {
    window.location.assign(controlApi.loginUrl('/dashboard'))
  }

  return (
    <Stack align="center" justify="center" style={{ minHeight: '100vh' }}>
      <Card withBorder shadow="sm" padding="lg" w={420}>
        <Stack gap="md">
          <div>
            <Title order={3}>Control Plane Sign In</Title>
            <Text size="sm" c="dimmed">
              Continue with Keycloak to access operations.
            </Text>
          </div>
          <Button onClick={handleSignIn}>
            Sign in with Keycloak
          </Button>
        </Stack>
      </Card>
    </Stack>
  )
}
