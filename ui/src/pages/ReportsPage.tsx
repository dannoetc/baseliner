import { Card, Group, SimpleGrid, Text, Title } from '@mantine/core'

export default function ReportsPage() {
  return (
    <Card withBorder radius="lg" padding="md">
      <Group justify="space-between" mb="sm">
        <Title order={2} m={0} fz={18} c="#1F2937">
          Reports
        </Title>
        <Text fz={12} c="dimmed">
          Coming soon
        </Text>
      </Group>
      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }} spacing="md">
        {[
          { t: 'Compliance overview', d: 'Top policies, passing rates, and drift trends.' },
          { t: 'Baseline failures', d: 'Root cause signals and repeat offenders.' },
          { t: 'Org overview', d: 'Executive view of posture over time.' }
        ].map((c) => (
          <Card key={c.t} withBorder radius="lg" padding="md">
            <Text fw={700} c="#1F2937">
              {c.t}
            </Text>
            <Text fz={13} c="dimmed" mt={6}>
              {c.d}
            </Text>
          </Card>
        ))}
      </SimpleGrid>
    </Card>
  )
}
