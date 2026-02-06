import { Center, Stack, Text } from '@mantine/core'
import type { ReactNode } from 'react'

function StateLayout({ title, message, icon }: { title: string; message: string; icon?: ReactNode }) {
  return (
    <Center style={{ minHeight: 200 }}>
      <Stack align="center" gap={4}>
        {icon}
        <Text fw={600}>{title}</Text>
        <Text size="sm" c="dimmed">
          {message}
        </Text>
      </Stack>
    </Center>
  )
}

export function LoadingState({ message = 'Loading…' }: { message?: string }) {
  return <StateLayout title="Loading" message={message} />
}

export function ErrorState({ message = 'Something went wrong.' }: { message?: string }) {
  return <StateLayout title="Error" message={message} />
}

export function EmptyState({ message = 'Nothing to show.' }: { message?: string }) {
  return <StateLayout title="No results" message={message} />
}
