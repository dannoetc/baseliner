import { Button, Group, Modal, Paper, Stack, Text } from '@mantine/core'
import { showNotification } from '@mantine/notifications'

type Props = {
  opened: boolean
  onClose: () => void
  title: string
  body: string | null
}

export default function PreviewModal({ opened, onClose, title, body }: Props) {
  const handleCopy = async () => {
    if (!body) {
      showNotification({ title: 'Nothing to copy', message: 'No preview content available.', color: 'yellow' })
      return
    }
    if (!navigator?.clipboard?.writeText) {
      showNotification({ title: 'Clipboard unavailable', message: 'Copy is not supported in this browser.', color: 'red' })
      return
    }
    try {
      await navigator.clipboard.writeText(body)
      showNotification({ title: 'Copied', message: 'Copied to clipboard.', color: 'green' })
    } catch {
      showNotification({ title: 'Copy failed', message: 'Unable to copy to clipboard.', color: 'red' })
    }
  }

  return (
    <Modal opened={opened} onClose={onClose} title={title} size="lg" padding="lg" centered>
      <Stack gap="sm">
        <Paper withBorder p="sm" style={{ maxHeight: '70vh', overflow: 'auto' }}>
          <Text
            component="pre"
            style={{
              margin: 0,
              whiteSpace: 'pre-wrap',
              fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
            }}
          >
            {body || 'Preview unavailable'}
          </Text>
        </Paper>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Close
          </Button>
          <Button onClick={handleCopy} disabled={!body}>
            Copy
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
