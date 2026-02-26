import { Group, Stack, Text, Title } from '@mantine/core'
import type { ReactNode } from 'react'

type PageHeaderProps = {
  title: string
  description?: string
  rightSection?: ReactNode
}

export default function PageHeader({ title, description, rightSection }: PageHeaderProps) {
  return (
    <Group justify="space-between" align="flex-end" wrap="wrap" gap="sm" mb={2}>
      <Stack gap={4} style={{ minWidth: 0 }}>
        <Text size="xs" fw={700} tt="uppercase" c="gray.7" style={{ letterSpacing: '0.07em' }}>
          Control Plane
        </Text>
        <Title order={2} size="h2" c="gray.9" style={{ lineHeight: 1.1 }}>
          {title}
        </Title>
        {description ? (
          <Text size="sm" c="gray.7">
            {description}
          </Text>
        ) : null}
      </Stack>
      {rightSection}
    </Group>
  )
}
