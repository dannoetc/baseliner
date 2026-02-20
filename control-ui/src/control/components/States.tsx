import { Center, Loader, Stack, Text, ThemeIcon } from '@mantine/core'
import { IconAlertCircle, IconInbox } from '@tabler/icons-react'
import type { ReactNode } from 'react'

function StateLayout({ title, message, icon }: { title: string; message: string; icon?: ReactNode }) {
  return (
    <Center style={{ minHeight: 220, border: '1px dashed rgba(120,132,147,0.35)', borderRadius: 12 }}>
      <Stack align="center" gap={8}>
        {icon}
        <Text fw={600}>{title}</Text>
        <Text size="sm" c="dimmed">
          {message}
        </Text>
      </Stack>
    </Center>
  )
}

export function LoadingState({ message = 'Loading...' }: { message?: string }) {
  return (
    <StateLayout
      title="Loading"
      message={message}
      icon={
        <ThemeIcon radius="xl" size={30} variant="light" color="olive">
          <Loader size={15} />
        </ThemeIcon>
      }
    />
  )
}

export function ErrorState({ message = 'Something went wrong.' }: { message?: string }) {
  return (
    <StateLayout
      title="Error"
      message={message}
      icon={
        <ThemeIcon radius="xl" size={30} variant="light" color="red">
          <IconAlertCircle size={16} />
        </ThemeIcon>
      }
    />
  )
}

export function EmptyState({ message = 'Nothing to show.' }: { message?: string }) {
  return (
    <StateLayout
      title="No results"
      message={message}
      icon={
        <ThemeIcon radius="xl" size={30} variant="light" color="gray">
          <IconInbox size={16} />
        </ThemeIcon>
      }
    />
  )
}
