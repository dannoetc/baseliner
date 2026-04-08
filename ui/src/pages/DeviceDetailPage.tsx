import { useEffect } from 'react'
import { useNavigate, useParams, useLocation } from 'react-router-dom'
import { Box, Loader, Stack, Text } from '@mantine/core'

/**
 * DeviceDetailPage is now a redirection proxy to the split-view layout
 * in DevicesPage. This ensures that any direct links to /devices/:deviceId
 * land the user in the new immersive Command Center experience.
 */
export default function DeviceDetailPage() {
  const navigate = useNavigate()
  const { deviceId } = useParams()
  const location = useLocation()

  useEffect(() => {
    if (deviceId) {
      // Redirect to the split-view within the Devices list
      navigate(`/devices/${deviceId}${location.search}`, { replace: true })
    } else {
      navigate('/devices', { replace: true })
    }
  }, [deviceId, navigate, location.search])

  return (
    <Stack align="center" justify="center" style={{ minHeight: '80vh' }}>
      <Loader color="olive" size="lg" variant="dots" />
      <Text ff="monospace" fz="xs" fw={700} c="olive.5">TRANSITIONING_TO_CONSOLE...</Text>
    </Stack>
  )
}
