import { Card, SimpleGrid, Stack, Text } from '@mantine/core'

type SummaryChipsProps = {
  items: Array<{ label: string; value: number }>
}

export default function SummaryChips({ items }: SummaryChipsProps) {
  return (
    <SimpleGrid cols={{ base: 2, md: 3, xl: 6 }} spacing="sm">
      {items.map((item) => (
        <Card key={item.label} padding="sm">
          <Stack gap={2}>
            <Text size="xs" tt="uppercase" fw={700} c="dimmed" style={{ letterSpacing: 0.4 }}>
              {item.label}
            </Text>
            <Text fw={700} size="lg">
              {item.value}
            </Text>
          </Stack>
        </Card>
      ))}
    </SimpleGrid>
  )
}
