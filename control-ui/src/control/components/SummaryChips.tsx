import { Badge, Group } from '@mantine/core'

type SummaryChipsProps = {
  items: Array<{ label: string; value: number }>
}

export default function SummaryChips({ items }: SummaryChipsProps) {
  return (
    <Group gap={8}>
      {items.map((item) => (
        <Badge key={item.label} variant="light" color="gray">
          {item.label}: {item.value}
        </Badge>
      ))}
    </Group>
  )
}
