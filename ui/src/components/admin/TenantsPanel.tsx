import { useState } from "react";
import { Alert, Button, Code, Group, Paper, Stack, Switch, Table, Text, TextInput, Title } from "@mantine/core";
import { useMutation } from "@tanstack/react-query";
import * as adminApi from "../../lib/adminApi";
import ConfirmDangerModal from "./ConfirmDangerModal";
import { formatDateTime } from "./utils";

/**
 * README: Manages tenant creation and tenant activation/context selection list.
 * Dependencies: tenant summaries plus parent refresh callback for tenant query invalidation.
 */
export default function TenantsPanel({
  tenants,
  onManage,
  onSelect,
  onTenantsChanged,
}: {
  tenants: adminApi.TenantSummary[];
  onManage: (tenantId: string) => void;
  onSelect: (tenantId: string) => void;
  onTenantsChanged: () => Promise<unknown> | unknown;
}) {
  const [newTenantName, setNewTenantName] = useState("");

  const createTenantM = useMutation({
    mutationFn: () => adminApi.createTenant(newTenantName.trim()),
    onSuccess: async () => {
      setNewTenantName("");
      await onTenantsChanged();
    },
  });

  return (
    <Stack gap="md">
      <Paper p="md" withBorder>
        <Group justify="space-between" align="flex-end" wrap="wrap">
          <TextInput
            label="Create tenant"
            placeholder="Acme Corp"
            value={newTenantName}
            onChange={(e) => setNewTenantName(e.currentTarget.value)}
            w={420}
          />
          <Button onClick={() => createTenantM.mutate()} disabled={!newTenantName.trim() || createTenantM.isPending}>
            {createTenantM.isPending ? "Creating…" : "Create"}
          </Button>
        </Group>

        {createTenantM.isError && (
          <Alert mt="sm" title="Create tenant failed" color="red">
            {adminApi.formatAdminError(createTenantM.error)}
          </Alert>
        )}
      </Paper>

      <Paper p="md" withBorder>
        <Group justify="space-between" mb="sm">
          <Title order={4}>Tenants</Title>
          <Text c="dimmed">{tenants.length} total</Text>
        </Group>

        <Table.ScrollContainer minWidth={580} type="native">
          <Table striped highlightOnHover withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>ID</Table.Th>
                <Table.Th>Created</Table.Th>
                <Table.Th>Active</Table.Th>
                <Table.Th></Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {tenants.map((t) => (
                <TenantRow key={t.id} tenant={t} onManage={onManage} onSelect={onSelect} onTenantsChanged={onTenantsChanged} />
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Paper>
    </Stack>
  );
}

function TenantRow({
  tenant,
  onManage,
  onSelect,
  onTenantsChanged,
}: {
  tenant: adminApi.TenantSummary;
  onManage: (tenantId: string) => void;
  onSelect: (tenantId: string) => void;
  onTenantsChanged: () => Promise<unknown> | unknown;
}) {
  const [pendingActive, setPendingActive] = useState<boolean | null>(null);
  const toggleActiveM = useMutation({
    mutationFn: (isActive: boolean) => adminApi.updateTenant(tenant.id, { is_active: isActive }),
    onSuccess: async () => {
      await onTenantsChanged();
    },
  });

  return (
    <>
      <Table.Tr>
        <Table.Td>
          <Text fw={600}>{tenant.name}</Text>
        </Table.Td>
        <Table.Td>
          <Code>{tenant.id}</Code>
        </Table.Td>
        <Table.Td>
          <Text>{formatDateTime(tenant.created_at)}</Text>
        </Table.Td>
        <Table.Td>
          <Switch checked={tenant.is_active} onChange={(e) => setPendingActive(e.currentTarget.checked)} disabled={toggleActiveM.isPending} />
        </Table.Td>
        <Table.Td>
          <Group justify="flex-end">
            <Button size="xs" variant="light" onClick={() => onSelect(tenant.id)}>
              Use context
            </Button>
            <Button size="xs" onClick={() => onManage(tenant.id)}>
              Manage
            </Button>
          </Group>
        </Table.Td>
      </Table.Tr>
      <ConfirmDangerModal
        opened={pendingActive !== null}
        onClose={() => setPendingActive(null)}
        onConfirm={() => {
          if (pendingActive === null) return;
          toggleActiveM.mutate(pendingActive);
          setPendingActive(null);
        }}
        title="Update tenant status"
        description="This action activates or deactivates the tenant. Type the tenant id to confirm."
        confirmValue={tenant.id}
        confirmLabel="Type tenant id"
        confirmButtonLabel="Confirm status change"
        loading={toggleActiveM.isPending}
      />
    </>
  );
}
