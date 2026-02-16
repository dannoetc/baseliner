import { useState } from 'react'
import { Button, Card, Code, Collapse, Group, Text } from '@mantine/core'

type QueryStateCardProps = {
  title: string
  message: string
  onRetry?: () => void
  retryLabel?: string
  technicalDetails?: unknown
  detailsLabel?: string
}

function formatTechnicalDetails(details: unknown) {
  if (details == null) return ''
  if (typeof details === 'string') return details
  if (details instanceof Error) return details.stack || details.message

  try {
    return JSON.stringify(details, null, 2)
  } catch {
    return String(details)
  }
}

export default function QueryStateCard({
  title,
  message,
  onRetry,
  retryLabel = 'Retry',
  technicalDetails,
  detailsLabel = 'Show technical details'
}: QueryStateCardProps) {
  const [detailsOpen, setDetailsOpen] = useState(false)
  const details = formatTechnicalDetails(technicalDetails)

  return (
    <Card withBorder radius="md" padding="md">
      <Text fw={600}>{title}</Text>
      <Text size="sm" c="dimmed" mt={4}>
        {message}
      </Text>

      <Group gap="sm" mt="md">
        {onRetry ? (
          <Button variant="light" onClick={onRetry}>
            {retryLabel}
          </Button>
        ) : null}

        {details ? (
          <Button variant="subtle" onClick={() => setDetailsOpen((open) => !open)}>
            {detailsOpen ? 'Hide technical details' : detailsLabel}
          </Button>
        ) : null}
      </Group>

      {details ? (
        <Collapse in={detailsOpen} mt="sm">
          <Code block>{details}</Code>
        </Collapse>
      ) : null}
    </Card>
  )
}
