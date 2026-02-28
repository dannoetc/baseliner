import React from 'react'
import { Group, Title, Text } from '@mantine/core'

export default function LibraryHeader({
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
        <Title order={2} m={0} fz={18} c="gray.9">{title}</Title>
        {subtitle ? (
          <Text c="dimmed" size="sm" mt={4}>
            {subtitle}
          </Text>
        ) : null}
      </div>
      {actions ? <div>{actions}</div> : null}
    </Group>
  )
}
