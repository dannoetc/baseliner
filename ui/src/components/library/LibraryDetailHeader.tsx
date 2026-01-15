import React from 'react'
import { Group, Title, Text } from '@mantine/core'

export default function LibraryDetailHeader({
  title,
  subtitle,
  actions
}: {
  title: string
  subtitle?: string
  actions?: React.ReactNode
}) {
  return (
    <Group justify="space-between" align="flex-start">
      <div>
        <Title order={4}>{title}</Title>
        {subtitle ? (
          <Text size="sm" c="dimmed" mt={6}>
            {subtitle}
          </Text>
        ) : null}
      </div>
      {actions ? <div>{actions}</div> : null}
    </Group>
  )
}
