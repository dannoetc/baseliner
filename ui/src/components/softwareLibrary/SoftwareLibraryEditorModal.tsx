import { useEffect, useMemo, useState } from 'react'
import {
  Badge,
  Button,
  Group,
  Modal,
  NumberInput,
  Select,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput
} from '@mantine/core'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api, SoftwareLibraryItemDetail, UpsertSoftwareLibraryItemRequest } from '../../lib/api'
import { loadSession } from '../../lib/auth'

type SoftwareLibraryEditorModalProps = {
  scope: 'tenant' | 'global'
  opened: boolean
  onClose: () => void
  initialItem?: SoftwareLibraryItemDetail
  onCompleted?: (item: SoftwareLibraryItemDetail) => void
}

type FormState = {
  name: string
  description: string
  source_type: 'powershell' | 'winget'
  detect_script: string
  ps_script: string
  ps_uninstall_script: string
  winget_id: string
  winget_source: string
  winget_version: string
  install_timeout_seconds: number | undefined
  active: boolean
}

const defaultState: FormState = {
  name: '',
  description: '',
  source_type: 'powershell',
  detect_script: '',
  ps_script: '',
  ps_uninstall_script: '',
  winget_id: '',
  winget_source: 'winget',
  winget_version: '',
  install_timeout_seconds: undefined,
  active: true
}

export function SoftwareLibraryEditorModal({
  scope,
  opened,
  onClose,
  initialItem,
  onCompleted
}: SoftwareLibraryEditorModalProps) {
  const session = loadSession()
  const queryClient = useQueryClient()
  const [state, setState] = useState<FormState>(defaultState)

  useEffect(() => {
    if (opened) {
      if (initialItem) {
        setState({
          name: initialItem.name || '',
          description: initialItem.description || '',
          source_type: (initialItem.source_type as FormState['source_type']) || 'powershell',
          detect_script: initialItem.detect_script || '',
          ps_script: initialItem.ps_script || '',
          ps_uninstall_script: initialItem.ps_uninstall_script || '',
          winget_id: initialItem.winget_id || '',
          winget_source: initialItem.winget_source || 'winget',
          winget_version: initialItem.winget_version || '',
          install_timeout_seconds: initialItem.install_timeout_seconds || undefined,
          active: initialItem.active ?? true
        })
      } else {
        setState((prev) => ({
          ...defaultState,
          winget_source: prev.winget_source || 'winget'
        }))
      }
    }
  }, [opened, initialItem])

  const isPowershell = state.source_type === 'powershell'

  const normalizedPayload = useMemo<UpsertSoftwareLibraryItemRequest>(() => {
    const toNull = (v: string) => (v?.trim() ? v : null)
    return {
      name: state.name.trim(),
      description: toNull(state.description),
      source_type: state.source_type,
      detect_script: toNull(state.detect_script),
      ps_script: toNull(state.ps_script),
      ps_uninstall_script: toNull(state.ps_uninstall_script),
      winget_id: toNull(state.winget_id),
      winget_source: toNull(state.winget_source) || 'winget',
      winget_version: toNull(state.winget_version),
      install_timeout_seconds: state.install_timeout_seconds ?? null,
      active: state.active
    }
  }, [state])

  const isValid = useMemo(() => {
    if (!normalizedPayload.name) return false
    if (isPowershell) {
      return Boolean(normalizedPayload.detect_script) && Boolean(normalizedPayload.ps_script)
    }
    return Boolean(normalizedPayload.winget_id)
  }, [normalizedPayload, isPowershell])

  const mutation = useMutation({
    mutationFn: async () => {
      if (!session) throw new Error('Not logged in')
      const tenantId = session.tenantId
      if (initialItem) {
        if (scope === 'tenant' && tenantId) {
          const resp = await api.updateAdminTenantSoftwareLibraryItem(
            tenantId,
            initialItem.id,
            normalizedPayload
          )
          return resp.item
        }
        const resp = await api.updateAdminGlobalSoftwareLibraryItem(initialItem.id, normalizedPayload)
        return resp.item
      }
      if (scope === 'tenant' && tenantId) {
        const resp = await api.createAdminTenantSoftwareLibraryItem(tenantId, normalizedPayload)
        return resp.item
      }
      const resp = await api.createAdminGlobalSoftwareLibraryItem(normalizedPayload)
      return resp.item
    },
    onSuccess: async (item) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['software-library-admin', 'list'] }),
        queryClient.invalidateQueries({ queryKey: ['software-library-admin', 'detail'] })
      ])
      onCompleted?.(item)
      onClose()
    }
  })

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={
        <Group gap="xs">
          <Text fw={600}>{initialItem ? 'Edit item' : 'New item'}</Text>
          <Badge variant="light" color={scope === 'tenant' ? 'cyan' : 'violet'}>
            {scope === 'tenant' ? 'Tenant' : 'Global'}
          </Badge>
        </Group>
      }
      size="lg"
      centered
    >
      <Stack gap="md">
        <TextInput
          label="Name"
          placeholder="Display name"
          required
          value={state.name}
          onChange={(e) => setState((prev) => ({ ...prev, name: e.currentTarget.value }))}
        />
        <Textarea
          label="Description"
          minRows={2}
          value={state.description}
          onChange={(e) => setState((prev) => ({ ...prev, description: e.currentTarget.value }))}
        />
        <Group justify="space-between" align="flex-end">
          <Select
            label="Source type"
            data={[
              { label: 'PowerShell', value: 'powershell' },
              { label: 'Winget', value: 'winget' }
            ]}
            value={state.source_type}
            onChange={(value) =>
              setState((prev) => ({
                ...prev,
                source_type: (value as FormState['source_type']) || 'powershell'
              }))
            }
            maw={240}
            required
          />
          <Switch
            label="Active"
            checked={state.active}
            onChange={(e) => setState((prev) => ({ ...prev, active: e.currentTarget.checked }))}
          />
        </Group>

        {isPowershell ? (
          <Stack gap="sm">
            <Textarea
              label="Detect script"
              placeholder="Required to detect presence"
              minRows={4}
              required
              value={state.detect_script}
              onChange={(e) => setState((prev) => ({ ...prev, detect_script: e.currentTarget.value }))}
            />
            <Textarea
              label="Install script"
              placeholder="PowerShell to install or remediate"
              minRows={4}
              required
              value={state.ps_script}
              onChange={(e) => setState((prev) => ({ ...prev, ps_script: e.currentTarget.value }))}
            />
            <Textarea
              label="Uninstall script"
              description="Required for ensure=absent policies."
              placeholder="PowerShell to uninstall (optional)"
              minRows={3}
              value={state.ps_uninstall_script}
              onChange={(e) =>
                setState((prev) => ({ ...prev, ps_uninstall_script: e.currentTarget.value }))
              }
            />
            <NumberInput
              label="Install timeout (seconds)"
              placeholder="e.g. 1800"
              value={state.install_timeout_seconds}
              onChange={(val) => {
                const numericVal = typeof val === 'number' ? val : Number(val)
                setState((prev) => ({
                  ...prev,
                  install_timeout_seconds: Number.isFinite(numericVal) ? numericVal : undefined
                }))
              }}
            />
          </Stack>
        ) : (
          <Stack gap="sm">
            <TextInput
              label="Winget ID"
              placeholder="e.g. Microsoft.Edge"
              required
              value={state.winget_id}
              onChange={(e) => setState((prev) => ({ ...prev, winget_id: e.currentTarget.value }))}
            />
            <TextInput
              label="Winget source"
              placeholder="winget"
              value={state.winget_source}
              onChange={(e) => setState((prev) => ({ ...prev, winget_source: e.currentTarget.value }))}
            />
            <TextInput
              label="Winget version"
              placeholder="Optional pinned version"
              value={state.winget_version}
              onChange={(e) => setState((prev) => ({ ...prev, winget_version: e.currentTarget.value }))}
            />
          </Stack>
        )}

        <Group justify="flex-end" mt="sm">
          <Button variant="default" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button onClick={() => mutation.mutate()} loading={mutation.isPending} disabled={!isValid}>
            {initialItem ? 'Save changes' : 'Create item'}
          </Button>
        </Group>
        {!isPowershell && (
          <Text size="xs" c="dimmed">
            Winget items do not require uninstall scripts. To support ensure=absent policies, use a
            PowerShell source with an uninstall script.
          </Text>
        )}
      </Stack>
    </Modal>
  )
}
