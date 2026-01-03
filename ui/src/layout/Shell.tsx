import { useMemo } from "react";
import { NavLink as RouterNavLink, Outlet, useLocation } from "react-router-dom";
import {
  ActionIcon,
  AppShell,
  Avatar,
  Box,
  Burger,
  Divider,
  Group,
  Menu,
  ScrollArea,
  Stack,
  Text,
  TextInput,
  UnstyledButton,
  rem,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import {
  IconBell,
  IconChevronDown,
  IconHelpCircle,
  IconLayoutDashboard,
  IconReportAnalytics,
  IconSettings,
  IconTool,
  IconUsers,
  IconPlayerPlay,
  IconSearch,
} from "@tabler/icons-react";

function makeNavBackground(): string {
  // Base olive + gunmetal diagonal blend (no images; safe for static builds).
  const NAV_BASE = "linear-gradient(135deg, rgba(58,66,35,1) 0%, rgba(49,56,31,1) 42%, rgba(33,39,27,1) 100%)";
  const NAV_TOP_SHADE = "linear-gradient(180deg, rgba(22,26,18,0.55) 0%, rgba(22,26,18,0) 60%)";
  const NAV_GRAIN =
    "radial-gradient(circle at 20% 10%, rgba(255,255,255,0.06) 0%, rgba(255,255,255,0) 50%), radial-gradient(circle at 80% 70%, rgba(0,0,0,0.22) 0%, rgba(0,0,0,0) 55%)";
  const NAV_CRINKLE =
    "linear-gradient(120deg, rgba(255,255,255,0.06) 0%, rgba(255,255,255,0) 18%, rgba(0,0,0,0.18) 46%, rgba(255,255,255,0.04) 70%, rgba(0,0,0,0.22) 100%)";
  return [NAV_GRAIN, NAV_CRINKLE, NAV_TOP_SHADE, NAV_BASE].join(",");
}

type NavItem = {
  label: string;
  to: string;
  icon: React.ComponentType<{ size?: number; stroke?: number }>;
};

function SideNavLink({ item, active }: { item: NavItem; active: boolean }) {
  const Icon = item.icon;
  return (
    <UnstyledButton
      component={RouterNavLink}
      to={item.to}
      style={{
        display: "block",
        borderRadius: rem(10),
        padding: `${rem(10)} ${rem(12)}`,
        textDecoration: "none",
        color: active ? "white" : "rgba(255,255,255,0.78)",
        background: active ? "rgba(255,255,255,0.10)" : "transparent",
        border: active ? "1px solid rgba(255,255,255,0.14)" : "1px solid transparent",
      }}
    >
      <Group gap="sm" wrap="nowrap">
        <Box
          style={{
            width: rem(30),
            height: rem(30),
            borderRadius: rem(10),
            display: "grid",
            placeItems: "center",
            background: active ? "rgba(255,255,255,0.12)" : "rgba(0,0,0,0.18)",
            border: "1px solid rgba(255,255,255,0.10)",
          }}
        >
          <Icon size={18} stroke={1.8} />
        </Box>
        <Text size="sm" fw={600}>
          {item.label}
        </Text>
      </Group>
    </UnstyledButton>
  );
}

export function Shell() {
  const [opened, { toggle }] = useDisclosure();
  const location = useLocation();

  const navItems: NavItem[] = useMemo(
    () => [
      { label: "Dashboard", to: "/", icon: IconLayoutDashboard },
      { label: "Devices", to: "/devices", icon: IconUsers },
      { label: "Policies", to: "/policies", icon: IconTool },
      { label: "Software Library", to: "/software-library", icon: IconPlayerPlay },
      { label: "Reports", to: "/reports", icon: IconReportAnalytics },
      { label: "Runs", to: "/runs", icon: IconPlayerPlay },
      { label: "Settings", to: "/settings", icon: IconSettings },
    ],
    []
  );

  return (
    <AppShell
      navbar={{
        width: 280,
        breakpoint: "sm",
        collapsed: { mobile: !opened },
      }}
      header={{ height: 72 }}
      padding={0}
      styles={{
        main: {
          background: "linear-gradient(180deg, rgba(13,15,13,1) 0%, rgba(10,12,10,1) 100%)",
          padding: rem(22),
        },
      }}
    >
      <AppShell.Navbar
        p={0}
        style={{
          backgroundImage: makeNavBackground(),
          color: "white",
          borderRight: "1px solid rgba(255,255,255,0.10)",
        }}
      >
        <Box p={rem(18)} pt={rem(20)}>
          <Group justify="space-between" align="center" wrap="nowrap">
            <Group gap="sm" wrap="nowrap">
              <Box
                style={{
                  width: rem(36),
                  height: rem(36),
                  borderRadius: rem(12),
                  display: "grid",
                  placeItems: "center",
                  background: "rgba(0,0,0,0.28)",
                  border: "1px solid rgba(255,255,255,0.14)",
                  boxShadow: "0 12px 24px rgba(0,0,0,0.35)",
                }}
              >
                <Text fw={900} size="sm" style={{ letterSpacing: "0.06em" }}>
                  B
                </Text>
              </Box>
              <Text fw={800} size="md" style={{ letterSpacing: "0.02em" }}>
                Baseliner
              </Text>
            </Group>

            <Burger
              opened={opened}
              onClick={toggle}
              hiddenFrom="sm"
              size="sm"
              color="rgba(255,255,255,0.85)"
            />
          </Group>
        </Box>

        <Divider color="rgba(255,255,255,0.10)" />

        <ScrollArea style={{ flex: 1 }}>
          <Stack gap={6} p={rem(14)} pt={rem(18)}>
            {navItems.map((item) => {
              const active =
                item.to === "/"
                  ? location.pathname === "/"
                  : location.pathname === item.to || location.pathname.startsWith(item.to + "/");
              return <SideNavLink key={item.to} item={item} active={active} />;
            })}
          </Stack>
        </ScrollArea>

        <Box p={rem(14)} pb={rem(18)}>
          <Menu width={260} position="top-start" shadow="md">
            <Menu.Target>
              <UnstyledButton
                style={{
                  width: "100%",
                  borderRadius: rem(12),
                  padding: rem(12),
                  background: "rgba(0,0,0,0.20)",
                  border: "1px solid rgba(255,255,255,0.14)",
                }}
              >
                <Group justify="space-between" wrap="nowrap">
                  <Group gap="sm" wrap="nowrap">
                    <Avatar radius="md" color="dark">
                      T
                    </Avatar>
                    <Box>
                      <Text size="xs" c="rgba(255,255,255,0.72)">
                        Tenant
                      </Text>
                      <Text fw={700}>Default</Text>
                    </Box>
                  </Group>
                  <IconChevronDown size={18} />
                </Group>
              </UnstyledButton>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item>Default</Menu.Item>
              <Menu.Item>Acme Corp</Menu.Item>
              <Menu.Item>Contoso</Menu.Item>
            </Menu.Dropdown>
          </Menu>
        </Box>
      </AppShell.Navbar>

      <AppShell.Header
        p={0}
        style={{
          background: "rgba(14,16,14,0.78)",
          borderBottom: "1px solid rgba(255,255,255,0.08)",
          backdropFilter: "blur(14px)",
        }}
      >
        <Group h="100%" px={rem(22)} justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" />
            <Box>
              <Text fw={800} size="lg">
                Baseliner
              </Text>
              <Text size="xs" c="dimmed">
                Device posture, policies, and software library
              </Text>
            </Box>
          </Group>

          <Group gap="sm" wrap="nowrap">
            <TextInput
              leftSection={<IconSearch size={16} />}
              placeholder="Search devices, policies…"
              radius="xl"
              w={360}
              styles={{
                input: {
                  background: "rgba(255,255,255,0.06)",
                  borderColor: "rgba(255,255,255,0.10)",
                  color: "white",
                },
              }}
            />

            <ActionIcon
              variant="subtle"
              size="lg"
              radius="xl"
              color="gray"
              style={{ background: "rgba(255,255,255,0.06)" }}
            >
              <IconBell size={22} />
            </ActionIcon>
            <ActionIcon
              variant="subtle"
              size="lg"
              radius="xl"
              color="gray"
              style={{ background: "rgba(255,255,255,0.06)" }}
            >
              <IconHelpCircle size={22} />
            </ActionIcon>

            <Menu shadow="md" width={220} position="bottom-end">
              <Menu.Target>
                <UnstyledButton
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: rem(10),
                    padding: `${rem(8)} ${rem(10)}`,
                    borderRadius: rem(999),
                    background: "rgba(255,255,255,0.06)",
                    border: "1px solid rgba(255,255,255,0.10)",
                  }}
                >
                  <Avatar size={30} radius="xl">
                    D
                  </Avatar>
                  <Box>
                    <Text size="sm" fw={700} c="white">
                      Dan
                    </Text>
                    <Text size="xs" c="dimmed">
                      Admin
                    </Text>
                  </Box>
                  <IconChevronDown size={16} />
                </UnstyledButton>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Item>Profile</Menu.Item>
                <Menu.Item>Billing</Menu.Item>
                <Menu.Divider />
                <Menu.Item color="red">Sign out</Menu.Item>
              </Menu.Dropdown>
            </Menu>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Main>
        <Outlet />
      </AppShell.Main>
    </AppShell>
  );
}
