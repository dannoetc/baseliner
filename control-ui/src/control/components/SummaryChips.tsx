import { Card, SimpleGrid, Stack, Text } from '@mantine/core'

type SummaryChipsProps = {
  items: Array<{ label: string; value: number }>
}

export default function SummaryChips({ items }: SummaryChipsProps) {
  return (
    <SimpleGrid cols={{ base: 2, md: 3, xl: 6 }} spacing="sm">
      {items.map((item) => (
        <Card key={item.label} padding="sm" style={{ borderColor: 'var(--mantine-color-gray-4)' }}>
          <Stack gap={4}>
            <Text size="xs" tt="uppercase" fw={700} c="gray.7" style={{ letterSpacing: '0.06em' }}>
              {item.label}
            </Text>
            <Text fw={700} size="xl" c="gray.9" style={{ lineHeight: 1.05 }}>
              {item.value}
            </Text>
          </Stack>
        </Card>
      ))}
    </SimpleGrid>
  )
}
