import { useMemo } from "react";
import {
  Badge,
  Box,
  Card,
  Divider,
  Group,
  RingProgress,
  SimpleGrid,
  Stack,
  Text,
  Title,
  rem,
} from "@mantine/core";
import {
  IconAlertTriangle,
  IconArrowDownRight,
  IconArrowUpRight,
  IconCheck,
  IconCloudOff,
  IconDeviceDesktop,
  IconShieldCheck,
  IconTool,
} from "@tabler/icons-react";

function SparkArea({ points }: { points: number[] }) {
  const width = 200;
  const height = 52;
  const pad = 6;

  const max = Math.max(...points);
  const min = Math.min(...points);
  const range = Math.max(1, max - min);

  const d = points
    .map((v, i) => {
      const x = pad + (i / (points.length - 1)) * (width - pad * 2);
      const y = pad + ((max - v) / range) * (height - pad * 2);
      return `${i === 0 ? "M" : "L"} ${x.toFixed(2)} ${y.toFixed(2)}`;
    })
    .join(" ");

  const area = `${d} L ${width - pad} ${height - pad} L ${pad} ${height - pad} Z`;

  return (
    <Box
      component="svg"
      viewBox={`0 0 ${width} ${height}`}
      style={{ width: "100%", height: rem(52) }}
    >
      <path d={area} fill="rgba(169, 189, 117, 0.18)" />
      <path d={d} fill="none" stroke="rgba(223, 57, 57, 0.80)" strokeWidth="1" />
      {points.map((v, i) => {
        const x = pad + (i / (points.length - 1)) * (width - pad * 2);
        const y = pad + ((max - v) / range) * (height - pad * 2);
        return (
          <circle
            key={i}
            cx={x}
            cy={y}
            r={3.2}
            fill="rgba(223, 57, 57, 0.95)"
            stroke="white"
            strokeWidth={1.4}
          />
        );
      })}
    </Box>
  );
}

function BarRow({ label, value, max }: { label: string; value: number; max: number }) {
  const pct = Math.max(0, Math.min(1, value / Math.max(1, max)));
  return (
    <Group gap="sm" wrap="nowrap" align="center">
      <Text size="xs" c="dimmed" style={{ width: rem(72) }}>
        {label}
      </Text>
      <Box
        style={{
          flex: 1,
          height: rem(10),
          borderRadius: rem(999),
          overflow: "hidden",
          background: "rgba(255,255,255,0.07)",
          border: "1px solid rgba(255,255,255,0.10)",
        }}
      >
        <Box
          style={{
            width: `${Math.round(pct * 100)}%`,
            height: "100%",
            background:
              label === "Failed"
                ? "linear-gradient(90deg, rgba(223,57,57,0.85), rgba(223,57,57,0.55))"
                : "linear-gradient(90deg, rgba(90,102,58,0.95), rgba(120,135,74,0.60))",
          }}
        />
      </Box>
      <Text size="xs" fw={700} style={{ width: rem(32), textAlign: "right" }}>
        {value}
      </Text>
    </Group>
  );
}

function KpiCard(props: {
  title: string;
  value: string;
  sub: string;
  icon: React.ReactNode;
  tone?: "olive" | "red" | "neutral";
}) {
  const { title, value, sub, icon, tone = "neutral" } = props;
  const accent =
    tone === "olive"
      ? "linear-gradient(135deg, rgba(88,98,54,0.65), rgba(41,49,29,0.25))"
      : tone === "red"
        ? "linear-gradient(135deg, rgba(223,57,57,0.35), rgba(0,0,0,0.08))"
        : "linear-gradient(135deg, rgba(255,255,255,0.06), rgba(255,255,255,0.02))";

  const border =
    tone === "olive"
      ? "1px solid rgba(169, 189, 117, 0.24)"
      : tone === "red"
        ? "1px solid rgba(223,57,57,0.28)"
        : "1px solid rgba(255,255,255,0.10)";

  return (
    <Card
      radius="xl"
      p="lg"
      style={{
        background: accent,
        border,
        boxShadow: "0 18px 42px rgba(0,0,0,0.35)",
      }}
    >
      <Group justify="space-between" align="flex-start">
        <Box>
          <Text size="xs" c="dimmed" fw={700} style={{ letterSpacing: "0.04em" }}>
            {title}
          </Text>
          <Group gap="sm" align="baseline" mt={6}>
            <Text size="xl" fw={900}>
              {value}
            </Text>
            <Text size="sm" c="dimmed" fw={600}>
              {sub}
            </Text>
          </Group>
        </Box>
        <Box
          style={{
            width: rem(42),
            height: rem(42),
            borderRadius: rem(14),
            display: "grid",
            placeItems: "center",
            background: "rgba(0,0,0,0.22)",
            border: "1px solid rgba(255,255,255,0.12)",
          }}
        >
          {icon}
        </Box>
      </Group>
    </Card>
  );
}

export default function DashboardPage() {
  const spark = useMemo(() => [21, 18, 23, 26, 19, 29, 24, 27, 31, 28, 26, 30], []);

  const maxBar = 44;

  return (
    <Stack gap="lg">
      <Group justify="space-between" align="flex-end" wrap="nowrap">
        <Box>
          <Title order={2} c="white" fw={900}>
            Overview
          </Title>
          <Text c="dimmed" size="sm">
            Quick posture summary and recent run health
          </Text>
        </Box>
        <Badge
          radius="xl"
          variant="light"
          color="gray"
          style={{
            background: "rgba(255,255,255,0.06)",
            border: "1px solid rgba(255,255,255,0.10)",
          }}
        >
          Last run: 6 min ago
        </Badge>
      </Group>

      <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="lg">
        <KpiCard
          title="Devices"
          value="30"
          sub="online"
          icon={<IconDeviceDesktop size={22} stroke={1.8} />}
          tone="olive"
        />
        <KpiCard
          title="Stale"
          value="21"
          sub="not checked in"
          icon={<IconCloudOff size={22} stroke={1.8} />}
          tone="neutral"
        />
        <KpiCard
          title="Compliant"
          value="118"
          sub="items ok"
          icon={<IconShieldCheck size={22} stroke={1.8} />}
          tone="olive"
        />
        <KpiCard
          title="Failures"
          value="7"
          sub="need attention"
          icon={<IconAlertTriangle size={22} stroke={1.8} />}
          tone="red"
        />
      </SimpleGrid>

      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="lg">
        <Card
          radius="xl"
          p="lg"
          style={{
            background: "rgba(255,255,255,0.04)",
            border: "1px solid rgba(255,255,255,0.10)",
            boxShadow: "0 18px 42px rgba(0,0,0,0.35)",
          }}
        >
          <Group justify="space-between" align="center" mb="sm">
            <Group gap="sm">
              <Box
                style={{
                  width: rem(38),
                  height: rem(38),
                  borderRadius: rem(14),
                  display: "grid",
                  placeItems: "center",
                  background: "rgba(0,0,0,0.22)",
                  border: "1px solid rgba(255,255,255,0.12)",
                }}
              >
                <IconTool size={18} stroke={1.8} />
              </Box>
              <Box>
                <Text fw={800} c="white">
                  Run health
                </Text>
                <Text size="xs" c="dimmed">
                  Failures over the last 12 runs
                </Text>
              </Box>
            </Group>
            <Group gap="xs">
              <Badge color="red" radius="xl" variant="light">
                +4%
              </Badge>
              <IconArrowUpRight size={18} color="rgba(223,57,57,0.95)" />
            </Group>
          </Group>

          <SparkArea points={spark} />

          <Divider my="md" color="rgba(255,255,255,0.08)" />

          <Stack gap="xs">
            <BarRow label="Ok" value={37} max={maxBar} />
            <BarRow label="Failed" value={7} max={maxBar} />
            <BarRow label="Changed" value={12} max={maxBar} />
          </Stack>
        </Card>

        <Card
          radius="xl"
          p="lg"
          style={{
            background: "linear-gradient(135deg, rgba(88,98,54,0.28), rgba(255,255,255,0.03))",
            border: "1px solid rgba(169, 189, 117, 0.20)",
            boxShadow: "0 18px 42px rgba(0,0,0,0.35)",
          }}
        >
          <Group justify="space-between" align="center" mb="sm">
            <Group gap="sm">
              <Box
                style={{
                  width: rem(38),
                  height: rem(38),
                  borderRadius: rem(14),
                  display: "grid",
                  placeItems: "center",
                  background: "rgba(0,0,0,0.22)",
                  border: "1px solid rgba(255,255,255,0.12)",
                }}
              >
                <IconCheck size={18} stroke={1.8} />
              </Box>
              <Box>
                <Text fw={800} c="white">
                  Compliance
                </Text>
                <Text size="xs" c="dimmed">
                  Current overall compliance
                </Text>
              </Box>
            </Group>
            <Group gap="xs">
              <Badge color="green" radius="xl" variant="light">
                -2%
              </Badge>
              <IconArrowDownRight size={18} color="rgba(169,189,117,0.95)" />
            </Group>
          </Group>

          <Group align="center" justify="space-between" mt="md">
            <Box style={{ width: rem(120) }}>
              <RingProgress
                sections={[{ value: 84, color: "rgba(169,189,117,0.95)" }]}
                thickness={12}
                roundCaps
                label={
                  <Text c="white" fw={900} ta="center">
                    84%
                  </Text>
                }
              />
            </Box>

            <Stack gap={6} style={{ flex: 1 }}>
              <Group justify="space-between">
                <Text size="sm" c="dimmed" fw={600}>
                  Passing
                </Text>
                <Text size="sm" fw={800} c="white">
                  118
                </Text>
              </Group>
              <Group justify="space-between">
                <Text size="sm" c="dimmed" fw={600}>
                  Failing
                </Text>
                <Text size="sm" fw={800} c="white">
                  22
                </Text>
              </Group>
              <Group justify="space-between">
                <Text size="sm" c="dimmed" fw={600}>
                  Pending
                </Text>
                <Text size="sm" fw={800} c="white">
                  9
                </Text>
              </Group>
            </Stack>
          </Group>

          <Divider my="md" color="rgba(255,255,255,0.08)" />

          <Text size="sm" c="dimmed">
            Compliance is trending upward. Review the <Text span c="white" fw={700}>Failures</Text>{" "}
            card to prioritize remediation.
          </Text>
        </Card>
      </SimpleGrid>
    </Stack>
  );
}
