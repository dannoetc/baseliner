import type { ElementType, ReactNode } from 'react';
import {
  ActionIcon,
  AppShell,
  Avatar,
  Badge,
  Box,
  Button,
  Card,
  Divider,
  Group,
  Menu,
  RingProgress,
  ScrollArea,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  UnstyledButton,
  rem,
  SimpleGrid,
} from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import {
  IconBell,
  IconChevronDown,
  IconDeviceDesktop,
  IconFileText,
  IconHelpCircle,
  IconLayoutDashboard,
  IconMenu2,
  IconPlayerPlay,
  IconReportAnalytics,
  IconSearch,
  IconSettings,
  IconAlertTriangle,
} from '@tabler/icons-react';

import { Link } from 'react-router-dom';

type Severity = 'Critical' | 'Warning' | 'Info';

type NavItem = { label: string; icon: ElementType };

const navItems: NavItem[] = [
  { label: 'Devices', icon: IconDeviceDesktop },
  { label: 'Policies', icon: IconFileText },
  { label: 'Runs', icon: IconPlayerPlay },
  { label: 'Reports', icon: IconReportAnalytics },
  { label: 'Settings', icon: IconSettings },
];

const HEADER_H = 64;

// ✅ Why your current sidebar looks “shiny / spotlighted”:
// - the base is too dark, so grain can’t read
// - the highlight is too strong/diagonal, so it reads metallic
// ✅ This stack matches the reference:
// - midtone base (closer to paper)
// - big soft arched highlight (radial), LOW intensity
// - crinkle + grain are alpha-only textures blended with MULTIPLY (matte)

// Base (midtone, less diagonal)
const NAV_BASE =
  'linear-gradient(180deg, rgba(62,68,64,0.98) 0%, rgba(86,92,88,0.98) 58%, rgba(74,80,76,0.98) 100%)';

// Soft “arch” highlight that starts around the right of the nav items area and fades before the tenant switcher
const NAV_ARCH =
  'radial-gradient(120% 78% at 78% 40%, rgba(255,255,255,0.09) 0%, rgba(255,255,255,0.04) 38%, rgba(255,255,255,0.00) 62%)';

// Slight top darkening like the reference (very subtle)
const NAV_TOP_SHADE =
  'linear-gradient(180deg, rgba(0,0,0,0.18) 0%, rgba(0,0,0,0.08) 22%, rgba(0,0,0,0.00) 70%)';

// Tiny “matte lift” so textures show without looking glossy
const NAV_LIFT =
  'linear-gradient(180deg, rgba(255,255,255,0.02) 0%, rgba(255,255,255,0.02) 60%, rgba(255,255,255,0.01) 100%)';

// ✅ External SVGs (easy to tune without URL-encoding hell)
const NAV_GRAIN = `url("${new URL('../assets/nav-grain.svg', import.meta.url).toString()}")`;
const NAV_CRINKLE = `url("${new URL('../assets/nav-crinkle.svg', import.meta.url).toString()}")`;

// Make the background CONTINUOUS through header-left strip + navbar by shifting navbar up by header height.
function makeNavBackground(offsetY: number): React.CSSProperties {
  const pos = `0px ${offsetY}px`;
  const posAll = `${pos}, ${pos}, ${pos}, ${pos}, ${pos}, ${pos}`;

  const sizeAll = [
    '220px 220px', // grain repeats
    '360px 360px', // crinkle repeats
    `260px calc(100vh + ${HEADER_H}px)`, // arch: one continuous field
    `260px calc(100vh + ${HEADER_H}px)`, // top shade
    `260px calc(100vh + ${HEADER_H}px)`, // matte lift
    `260px calc(100vh + ${HEADER_H}px)`, // base
  ].join(', ');

  return {
    backgroundImage: `${NAV_GRAIN}, ${NAV_CRINKLE}, ${NAV_ARCH}, ${NAV_TOP_SHADE}, ${NAV_LIFT}, ${NAV_BASE}`,
    backgroundBlendMode: 'multiply, multiply, normal, normal, normal, normal', // matte (no shine)
    backgroundRepeat: 'repeat, repeat, no-repeat, no-repeat, no-repeat, no-repeat',
    backgroundSize: sizeAll,
    backgroundPosition: posAll,
  };
}

function SparkArea({ variant = 'default' }: { variant?: 'default' | 'failures' }) {
  return (
    <Box
      style={{
        width: 176,
        height: 70,
        borderRadius: 10,
        overflow: 'hidden',
        border: '1px solid var(--mantine-color-gray-4)',
        background:
          'linear-gradient(180deg, var(--mantine-color-gray-0), var(--mantine-color-gray-2))',
        position: 'relative',
      }}
    >
      <Box
        style={{
          position: 'absolute',
          inset: 0,
          background:
            'radial-gradient(130px 70px at 70% 70%, rgba(116, 129, 92, 0.35), transparent 70%)',
        }}
      />
      <Box
        style={{
          position: 'absolute',
          left: 12,
          right: 12,
          top: 38,
          height: 2,
          borderRadius: 2,
          background: 'rgba(116, 129, 92, 0.55)',
        }}
      />

      {variant === 'failures' && (
        <Box
          style={{
            position: 'absolute',
            right: 10,
            top: 10,
            width: 28,
            height: 28,
            borderRadius: 999,
            background: 'rgba(180, 87, 83, 0.16)',
            border: '1px solid rgba(180, 87, 83, 0.25)',
            display: 'grid',
            placeItems: 'center',
          }}
          aria-label="Failures indicator"
        >
          <IconAlertTriangle size={16} color="rgba(180, 87, 83, 0.95)" />
        </Box>
      )}
    </Box>
  );
}

function MiniRing({
  labelValue = '91%',
  variant = 'compliance',
}: {
  labelValue?: string;
  variant?: 'compliance' | 'drift';
}) {
  const sections =
    variant === 'compliance'
      ? [
          { value: 91, color: 'olive.6' },
          { value: 9, color: 'gray.3' },
        ]
      : [
          { value: 78, color: 'olive.6' },
          { value: 13, color: 'gray.3' },
          { value: 9, color: 'red.7' },
        ];

  return (
    <RingProgress
      size={104}
      thickness={12}
      sections={sections}
      rootColor="gray.3"
      label={
        <Text fw={800} ta="center" fz={18} c="gray.9">
          {labelValue}
        </Text>
      }
    />
  );
}

function KpiCard({
  title,
  value,
  subtitle,
  right,
  subtitleAccent,
  tone = 'default',
}: {
  title: string;
  value: string;
  subtitle?: string;
  right: ReactNode;
  subtitleAccent?: ReactNode;
  tone?: 'default' | 'devices';
}) {
  const isDevices = tone === 'devices';

  return (
    <Card
      radius="md"
      shadow="sm"
      withBorder
      style={{
        height: 132,
        background: isDevices
          ? 'linear-gradient(135deg, rgba(116,129,92,0.14) 0%, rgba(53,58,54,0.10) 55%, rgba(116,129,92,0.10) 100%)'
          : 'var(--mantine-color-gray-0)',
        borderColor: isDevices ? 'rgba(116,129,92,0.32)' : 'var(--mantine-color-gray-4)',
      }}
    >
      <Group justify="space-between" align="flex-start" wrap="nowrap" gap="md">
        <Stack gap={8} style={{ minWidth: 175, height: '100%' }}>
          <Group gap={10} align="baseline" wrap="nowrap">
            <Text fw={800} fz={32} lh={1}>
              {value}
            </Text>
            <Text fz={18} c="gray.9" fw={500}>
              {title}
            </Text>
          </Group>

          {subtitle && (
            <Group gap={6}>
              {subtitleAccent}
              <Text fz={14} c="gray.7">
                {subtitle}
              </Text>
            </Group>
          )}

          <Button
            variant="subtle"
            color="olive"
            size="xs"
            radius="md"
            px={0}
            style={{ marginTop: 'auto', alignSelf: 'flex-start' }}
          >
            View all
          </Button>
        </Stack>

        <Box>{right}</Box>
      </Group>
    </Card>
  );
}

function SeverityBadge({ severity }: { severity: Severity }) {
  const common = {
    variant: 'filled' as const,
    radius: 'sm' as const,
    styles: {
      label: {
        fontSize: rem(11),
        fontWeight: 700,
        letterSpacing: rem(0.2),
      },
    },
  };

  if (severity === 'Critical') {
    return (
      <Badge color="red.7" {...common}>
        Critical
      </Badge>
    );
  }
  if (severity === 'Warning') {
    return (
      <Badge color="orange.5" {...common}>
        Warning
      </Badge>
    );
  }
  return (
    <Badge color="gray.7" {...common}>
      Info
    </Badge>
  );
}

function DevicePill({ n }: { n: number }) {
  const bg =
    n === 1 ? 'red.7' : n === 2 ? 'orange.5' : 'var(--mantine-color-gray-7)';

  return (
    <Box
      style={{
        width: 18,
        height: 18,
        borderRadius: 5,
        background: bg,
        display: 'grid',
        placeItems: 'center',
        color: 'white',
        fontSize: 12,
        fontWeight: 800,
      }}
    >
      {n}
    </Box>
  );
}

function MockOverviewChart() {
  const bars = [6, 4, 3, 7, 14, 12, 16, 13, 18, 22, 17, 14, 9, 7];
  const line = [2, 2, 3, 4, 7, 6, 8, 9, 11, 10, 12, 14, 16, 18];

  const max = Math.max(...bars, ...line);

  const xPad = 4;
  const xSpan = 100 - xPad * 2;

  const points = line.map((v, i) => {
    const x = xPad + (i / (line.length - 1)) * xSpan;
    const y = 92 - (v / max) * 78;
    return { x, y };
  });

  const highlightIdx = [6, 9, 12];

  return (
    <Box
      style={{
        position: 'relative',
        height: 148,
        borderRadius: 10,
        border: '1px solid var(--mantine-color-gray-4)',
        background:
          'linear-gradient(180deg, var(--mantine-color-gray-0), var(--mantine-color-gray-1))',
        padding: 12,
        overflow: 'hidden',
      }}
    >
      <Box style={{ position: 'absolute', inset: 12 }}>
        <Box
          style={{
            height: '100%',
            display: 'flex',
            alignItems: 'flex-end',
            gap: 6,
          }}
        >
          {bars.map((v, i) => {
            const dark =
              'linear-gradient(180deg, rgba(116, 129, 92, 0.28), rgba(116, 129, 92, 0.78))';
            const muted =
              'linear-gradient(180deg, rgba(140, 145, 119, 0.24), rgba(140, 145, 119, 0.70))';

            return (
              <Box
                key={i}
                style={{
                  flex: 1,
                  minWidth: 10,
                  height: `${(v / max) * 100}%`,
                  borderRadius: 4,
                  background: i % 2 === 0 ? dark : muted,
                }}
              />
            );
          })}
        </Box>

        <svg
          width="100%"
          height="100%"
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          style={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}
        >
          <polyline
            fill="none"
            stroke="rgba(180, 87, 83, 0.92)"
            strokeWidth="1.15"
            points={points.map((p) => `${p.x},${p.y}`).join(' ')}
          />

          {highlightIdx.map((idx) => (
            <circle
              key={idx}
              cx={points[idx].x}
              cy={points[idx].y}
              r="2.2"
              fill="rgba(180, 87, 83, 0.95)"
              stroke="white"
              strokeWidth="1.2"
            />
          ))}

          <circle
            cx={points[points.length - 1].x}
            cy={points[points.length - 1].y}
            r="2.7"
            fill="rgba(180, 87, 83, 0.95)"
            stroke="white"
            strokeWidth="1.2"
          />
        </svg>
      </Box>
    </Box>
  );
}

function ViewAllButton({ 
  to,
  children,
}: {
  to: string;
  children: React.ReactNode;
}) {
  return (
    <Button
     component={Link}
     to={to}
     radius="md" 
     size="xs"
     styles={{
      root: {
        height: rem(28),
        paddingInline:rem(12),
        backgroundColor: 'rgba(116,129,92,0.10)',
        border: '1px solid rgba(116,129,92,0.16)',
      },
      label: {
        color: 'var(--mantine-color-gray-9)',
        fontWeight: 600,
      },
    }}
  >
      {children}
    </Button>
  );
}

export default function DashboardPage() {
  const [opened, { toggle }] = useDisclosure(false);

  const headerBg = makeNavBackground(0);
  const navBg = makeNavBackground(-HEADER_H); // <- prevents the “restart”/repeat you saw

  return (
    <AppShell
      navbar={{ width: 260, breakpoint: 'sm', collapsed: { mobile: !opened } }}
      header={{ height: HEADER_H }}
      padding="md"
      styles={{
        header: {
          background: 'transparent',
          borderBottom: 'none',
        },
        navbar: {
          ...navBg,
          borderRight: '1px solid rgba(255,255,255,0.06)',
        },
        main: {
          background: 'var(--mantine-color-gray-2)',
        },
      }}
    >
      {/* SIDEBAR */}
      <AppShell.Navbar p={0}>
        <Stack gap="md" style={{ height: '100%' }}>
          <Stack gap={6} px="md" pt="md">
            <UnstyledButton
              style={{
                padding: `${rem(10)} ${rem(12)}`,
                borderRadius: rem(10),
                background: 'rgba(255,255,255,0.08)',
              }}
            >
              <Group gap={10}>
                <IconLayoutDashboard size={18} color="rgba(255,255,255,0.90)" stroke={2.2} />
                <Text c="gray.0" fw={600}>
                  Dashboard
                </Text>
              </Group>
            </UnstyledButton>

            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <UnstyledButton
                  key={item.label}
                  style={{
                    padding: `${rem(10)} ${rem(12)}`,
                    borderRadius: rem(10),
                  }}
                >
                  <Group gap={10}>
                    <Icon size={18} stroke={2.2} color="rgba(255,255,255,0.80)" />
                    <Text c="rgba(255,255,255,0.78)" fw={500}>
                      {item.label}
                    </Text>
                  </Group>
                </UnstyledButton>
              );
            })}
          </Stack>

          <Box px="md" pb="md" style={{ marginTop: 'auto' }}>
            <Divider my="md" color="rgba(255,255,255,0.10)" style={{ borderTopStyle: 'solid' }} />

            <UnstyledButton
              style={{
                width: '100%',
                padding: `${rem(10)} ${rem(12)}`,
                borderRadius: rem(10),
                background: 'rgba(255,255,255,0.10)',
              }}
            >
              <Group justify="space-between">
                <Group gap={10}>
                  <Box
                    style={{
                      width: 18,
                      height: 18,
                      borderRadius: 999,
                      background: 'var(--mantine-color-olive-6)',
                    }}
                  />
                  <Text c="gray.0" fw={600}>
                    Acme Corp
                  </Text>
                </Group>
                <IconChevronDown size={16} stroke={2.2} color="rgba(255,255,255,0.78)" />
              </Group>
            </UnstyledButton>
          </Box>
        </Stack>
      </AppShell.Navbar>

      {/* TOP BAR */}
      <AppShell.Header>
        <Group h="100%" wrap="nowrap" gap={0} align="stretch">
          {/* Left header strip (same background as navbar, but *beginning* of the field) */}
          <Box
            w={260}
            px="md"
            style={{
              ...headerBg,
              display: 'flex',
              alignItems: 'center',
              borderRight: '1px solid rgba(255,255,255,0.06)',
              // softer than a hard border line
              boxShadow: 'inset 0 -1px 0 rgba(255,255,255,0.06)',
            }}
          >
            <Group gap="sm" wrap="nowrap" style={{ width: '100%' }}>
              <ActionIcon
                variant="subtle"
                onClick={toggle}
                aria-label="Toggle navigation"
                styles={{
                  root: { color: 'rgba(255,255,255,0.92)' },
                }}
              >
                <IconMenu2 size={18} stroke={2.3} />
              </ActionIcon>

              <Group gap={10} wrap="nowrap">
                <Box
                  style={{
                    width: 28,
                    height: 18,
                    borderRadius: 6,
                    background: 'var(--mantine-color-olive-6)',
                  }}
                />
                <Text c="gray.0" fw={700} style={{ letterSpacing: 0.5 }}>
                  BASELINER
                </Text>
              </Group>
            </Group>
          </Box>

          {/* Right header content */}
          <Box
            style={{
              flex: 1,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'flex-end',
              paddingLeft: rem(28),
              paddingRight: rem(32),
              background: 'var(--mantine-color-gray-0)',
              borderBottom: '1px solid var(--mantine-color-gray-4)',
            }}
          >
            <Group gap={14} wrap="nowrap" justify="flex-end" style={{ width: '100%' }}>
              <TextInput
                placeholder="Search devices, policies, etc."
                leftSection={<IconSearch size={18} stroke={2.2} />}
                radius="md"
                styles={{
                  input: { background: 'var(--mantine-color-gray-0)' },
                }}
                style={{ width: 'clamp(300px, 38vw, 520px)' }}
              />

              <Box style={{ position: 'relative' }}>
                <ActionIcon variant="subtle" color="gray" aria-label="Notifications">
                  <IconBell size={22} stroke={2.3} />
                </ActionIcon>

                {/* badge stays smaller + offset */}
                <Box
                  style={{
                    position: 'absolute',
                    top: 3,
                    right: 3,
                    width: 14,
                    height: 14,
                    borderRadius: 999,
                    background: 'var(--mantine-color-gray-9)',
                    color: 'white',
                    fontSize: 10,
                    fontWeight: 800,
                    display: 'grid',
                    placeItems: 'center',
                  }}
                >
                  2
                </Box>
              </Box>

              <ActionIcon variant="subtle" color="gray" aria-label="Help">
                <IconHelpCircle size={22} stroke={2.3} />
              </ActionIcon>

              <Menu width={200} position="bottom-end">
                <Menu.Target>
                  <UnstyledButton
                    style={{
                      padding: `${rem(6)} ${rem(8)}`,
                      borderRadius: rem(999),
                    }}
                  >
                    <Group gap={8} wrap="nowrap">
                      <Avatar size={32} radius="xl">
                        DN
                      </Avatar>
                      <IconChevronDown size={20} stroke={2.3} />
                    </Group>
                  </UnstyledButton>
                </Menu.Target>
                <Menu.Dropdown>
                  <Menu.Item>Profile</Menu.Item>
                  <Menu.Item>Settings</Menu.Item>
                  <Menu.Divider />
                  <Menu.Item color="red">Sign out</Menu.Item>
                </Menu.Dropdown>
              </Menu>
            </Group>
          </Box>
        </Group>
      </AppShell.Header>

      {/* MAIN */}
      <AppShell.Main>
        <Stack gap="lg">
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="lg" verticalSpacing="lg">
            <KpiCard tone="devices" title="Devices" value="384" subtitle="30 online, 21 stale" right={<SparkArea />} />

            <KpiCard
              title="Compliance"
              value="91%"
              subtitle="+ 2% last 24h"
              subtitleAccent={<Text fw={700} c="olive.6" fz={14}>+</Text>}
              right={<MiniRing labelValue="91%" variant="compliance" />}
            />

            <KpiCard
              title="Failures"
              value="4"
              subtitle="+ 1 vs previous"
              subtitleAccent={<Text fw={700} c="orange.5" fz={14}>+</Text>}
              right={<SparkArea variant="failures" />}
            />

            <KpiCard
              title="Drift"
              value="9"
              subtitle="+ 3 vs previous"
              subtitleAccent={<Text fw={700} c="orange.5" fz={14}>+</Text>}
              right={<MiniRing labelValue="91%" variant="drift" />}
            />
          </SimpleGrid>

          <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="lg">
            <Card bg="gray.0" radius="md" shadow="sm" withBorder style={{ flex: 1 }}>
              <Group justify="space-between" mb="sm" wrap="nowrap">
                <Text fw={700} size="lg">Needs Attention</Text>
                <ViewAllButton to="/devices">View all ›</ViewAllButton>
              </Group>

              <Tabs defaultValue="all" variant="pills" color="olive">
                <Tabs.List>
                  <Tabs.Tab value="all">All</Tabs.Tab>
                  <Tabs.Tab value="critical">Critical</Tabs.Tab>
                  <Tabs.Tab value="warning">Warning</Tabs.Tab>
                  <Tabs.Tab value="info">Info</Tabs.Tab>
                </Tabs.List>

                <Tabs.Panel value="all" pt="sm">
                  <ScrollArea h={260} type="auto">
                    <Table verticalSpacing="sm">
                      <Table.Thead>
                        <Table.Tr>
                          <Table.Th>Device</Table.Th>
                          <Table.Th>Reason</Table.Th>
                          <Table.Th>Severity</Table.Th>
                          <Table.Th>Last Seen</Table.Th>
                        </Table.Tr>
                      </Table.Thead>
                      <Table.Tbody>
                        {[
                          { pill: 1, device: 'beta-laptop', reason: 'Policy Audit Failed', sev: 'Critical', seen: '4 hours ago' },
                          { pill: 2, device: 'delta-db', reason: 'May require system', sev: 'Warning', seen: '39 mins ago' },
                          { pill: 1, device: 'gamma-web', reason: 'Policy Mismatch Detected', sev: 'Critical', seen: '2 hours ago' },
                          { pill: 2, device: 'epsilon-api', reason: 'May require system', sev: 'Warning', seen: '42 mins ago' },
                          { pill: 1, device: 'beta-laptop', reason: 'Service check failed', sev: 'Critical', seen: '1 day ago' },
                          { pill: 1, device: 'delta-db', reason: 'Policy Audit Failed', sev: 'Critical', seen: '1 day ago' },
                        ].map((row, idx) => (
                          <Table.Tr key={idx}>
                            <Table.Td>
                              <Group gap={10}>
                                <DevicePill n={row.pill} />
                                <Text fw={600}>{row.device}</Text>
                              </Group>
                            </Table.Td>
                            <Table.Td c="gray.8">{row.reason}</Table.Td>
                            <Table.Td><SeverityBadge severity={row.sev as Severity} /></Table.Td>
                            <Table.Td c="gray.7">{row.seen}</Table.Td>
                          </Table.Tr>
                        ))}
                      </Table.Tbody>
                    </Table>
                  </ScrollArea>
                </Tabs.Panel>
              </Tabs>
            </Card>

            <Stack style={{ flex: 1 }} gap="lg">
              <Card bg="gray.0" radius="md" shadow="sm" withBorder>
                <Group justify="space-between" mb="sm" wrap="nowrap">
                  <Text fw={700} size="lg">Organization Overview</Text>
                  <ViewAllButton to="/reports">View all ›</ViewAllButton>
                </Group>

                <Group gap="lg" mb="sm">
                  <Group gap={8}>
                    <Box style={{ width: 10, height: 10, borderRadius: 999, background: 'rgba(116, 129, 92, 0.75)' }} />
                    <Text size="sm" c="gray.8">Scans completed</Text>
                  </Group>
                  <Group gap={8}>
                    <Box style={{ width: 10, height: 10, borderRadius: 999, background: 'rgba(180, 87, 83, 0.85)' }} />
                    <Text size="sm" c="gray.8">Failed</Text>
                  </Group>
                </Group>

                <MockOverviewChart />

                <Group justify="space-between" mt="sm">
                  <Text size="sm" c="gray.7">Last Run: <Text span c="gray.9" fw={600}>2 mins ago</Text></Text>
                  <Text size="sm" c="gray.7">Online: <Text span c="gray.9" fw={600}>30</Text></Text>
                  <Text size="sm" c="gray.7">Stale: <Text span c="gray.9" fw={600}>21</Text></Text>
                  <Text size="sm" c="gray.7">Unhealthy: <Text span c="gray.9" fw={600}>5</Text></Text>
                </Group>
              </Card>

              <Card bg="gray.0" radius="md" shadow="sm" withBorder>
                <Group justify="space-between" mb="sm" wrap="nowrap">
                  <Text fw={700} size="lg">Recent Runs</Text>
                  <ViewAllButton to="/runs">View all ›</ViewAllButton>
                </Group>

                <Table verticalSpacing="sm">
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Hostname</Table.Th>
                      <Table.Th>OS</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>Time</Table.Th>
                      <Table.Th>Duration</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {[
                      { host: 'alpha-server', os: 'Linux', status: 'Healthy', time: '26s', dur: '26s' },
                      { host: 'beta-laptop', os: 'Windows', status: 'Stale', time: '1m 11s', dur: '1m 11s' },
                      { host: 'gamma-web', os: 'Windows', status: 'Unknown', time: '35s', dur: '40s' },
                      { host: 'gamma-web', os: 'Windows', status: 'Unknown', time: '59s', dur: '59s' },
                    ].map((r, idx) => (
                      <Table.Tr key={idx}>
                        <Table.Td fw={600}>{r.host}</Table.Td>
                        <Table.Td c="gray.8">{r.os}</Table.Td>
                        <Table.Td>
                          <Badge
                            radius="sm"
                            variant="filled"
                            styles={{
                              label: { fontSize: rem(11), fontWeight: 700, letterSpacing: rem(0.2) },
                            }}
                            color={
                              r.status === 'Healthy'
                                ? 'olive.6'
                                : r.status === 'Stale'
                                  ? 'orange.5'
                                  : 'gray.7'
                            }
                          >
                            {r.status}
                          </Badge>
                        </Table.Td>
                        <Table.Td c="gray.8">{r.time}</Table.Td>
                        <Table.Td c="gray.8">{r.dur}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Card>
            </Stack>
          </SimpleGrid>
        </Stack>
      </AppShell.Main>
    </AppShell>
  );
}
