import { useEffect, useMemo, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Button, Group, Modal, SegmentedControl, Stack, Switch, Text, TextInput, Textarea } from '@mantine/core'
import { api, SoftwareLibraryItemDetail, SoftwareLibraryScope, UpsertSoftwareLibraryItemRequest } from '../../lib/api'

function formatError(err: unknown): string {
  if (!err) return 'Unknown error'
  if (typeof err === 'string') return err
  if (err instanceof Error) return err.message
  const anyErr = err as any
  if (typeof anyErr?.message === 'string') return anyErr.message
  if (typeof anyErr?.detail === 'string') return anyErr.detail
  if (anyErr?.detail && typeof anyErr.detail === 'object') {
    try {
      return JSON.stringify(anyErr.detail)
    } catch {
      /* ignore */
    }
  }
  try {
    return JSON.stringify(err)
  } catch {
    return String(err)
  }
}

type Props = {
  opened: boolean
  scope: SoftwareLibraryScope
  tenantId?: string
  initialItem: { id: string; name: string } | null
  onClose: () => void
  onSaved: () => void | Promise<void>
}

type FormState = {
  id?: string
  name: string
  description: string
  publisher: string
  category: string
  source_type: 'powershell' | 'winget'
  active: boolean
  detect_script: string
  ps_script: string
  ps_uninstall_script: string
  winget_id: string
  winget_source: string
  winget_version: string
  install_timeout_seconds: number | null
}

const emptyForm: FormState = {
  name: '',
  description: '',
  publisher: '',
  category: '',
  source_type: 'powershell',
  active: true,
  detect_script: '',
  ps_script: '',
  ps_uninstall_script: '',
  winget_id: '',
  winget_source: '',
  winget_version: '',
  install_timeout_seconds: null
}

export default function SoftwareLibraryEditorModal({ opened, scope, tenantId, initialItem, onClose, onSaved }: Props) {
  const [form, setForm] = useState<FormState>(emptyForm)

  useEffect(() => {
    if (!opened) return
    if (!initialItem) {
      setForm(emptyForm)
      return
    }
    ;(async () => {
      const detail = await api.getSoftwareLibraryItem(initialItem.id, scope)
      const item = detail.item as SoftwareLibraryItemDetail

      setForm({
        id: item.id,
        name: item.name || '',
        description: item.description || '',
        publisher: item.publisher || '',
        category: item.category || '',
        source_type: (item.source_type as any) || 'powershell',
        active: !!item.active,
        detect_script: item.detect_script || '',
        ps_script: item.ps_script || '',
        ps_uninstall_script: item.ps_uninstall_script || '',
        winget_id: item.winget_id || '',
        winget_source: item.winget_source || '',
        winget_version: item.winget_version || '',
        install_timeout_seconds: item.install_timeout_seconds ?? null
      })
    })()
  }, [opened, initialItem, scope, tenantId])

  const isEdit = !!form.id

  const isValid = useMemo(() => {
    if (!form.name.trim()) return false
    if (form.source_type === 'powershell') {
      // Option A: present requires install, absent requires uninstall; we always require detect to support ensure=absent in policies.
      if (!form.detect_script.trim()) return false
      if (!form.ps_script.trim()) return false
      return true
    }
    if (form.source_type === 'winget') {
      if (!form.winget_id.trim()) return false
      return true
    }
    return false
  }, [form])

  const mutation = useMutation({
    mutationFn: async () => {
      const payload: UpsertSoftwareLibraryItemRequest = {
        name: form.name.trim(),
        description: form.description.trim() || null,
        publisher: form.publisher.trim() || null,
        category: form.category.trim() || null,
        source_type: form.source_type,
        active: !!form.active,
        detect_script: form.detect_script.trim() || null,
        install_timeout_seconds: form.install_timeout_seconds ?? null
      }

      if (form.source_type === 'powershell') {
        payload.ps_script = form.ps_script
        payload.ps_uninstall_script = form.ps_uninstall_script || null
      } else {
        payload.winget_id = form.winget_id.trim()
        payload.winget_source = form.winget_source.trim() || null
        payload.winget_version = form.winget_version.trim() || null
      }

      if (isEdit) {
        if (scope === 'tenant') {
          if (!tenantId) throw new Error('Tenant ID required for tenant software library updates')
          return api.updateAdminTenantSoftwareLibraryItem(tenantId, form.id!, payload)
        }
        return api.updateAdminGlobalSoftwareLibraryItem(form.id!, payload)
      }
      if (scope === 'tenant') {
        if (!tenantId) throw new Error('Tenant ID required for tenant software library creation')
        return api.createAdminTenantSoftwareLibraryItem(tenantId, payload)
      }
      return api.createAdminGlobalSoftwareLibraryItem(payload)
    },
    onSuccess: async () => {
      await onSaved()
      handleClose()
    }
  })

  const handleClose = () => {
    mutation.reset()
    onClose()
  }

  const title = isEdit ? 'Edit library item' : 'Add library item'

  return (
    <Modal opened={opened} onClose={handleClose} title={title} size="lg" padding="lg" centered>
      <Stack gap="sm">
        <TextInput
          label="Name"
          value={form.name}
          onChange={(e) => setForm((s) => ({ ...s, name: e.currentTarget.value }))}
          required
        />

        <Group grow>
          <TextInput
            label="Publisher"
            value={form.publisher}
            onChange={(e) => setForm((s) => ({ ...s, publisher: e.currentTarget.value }))}
          />
          <TextInput
            label="Category"
            value={form.category}
            onChange={(e) => setForm((s) => ({ ...s, category: e.currentTarget.value }))}
          />
        </Group>

        <Textarea
          label="Description"
          minRows={2}
          value={form.description}
          onChange={(e) => setForm((s) => ({ ...s, description: e.currentTarget.value }))}
        />

        <Group justify="space-between" align="center">
          <SegmentedControl
            value={form.source_type}
            onChange={(v) => setForm((s) => ({ ...s, source_type: v as any }))}
            data={[
              { label: 'PowerShell', value: 'powershell' },
              { label: 'WinGet', value: 'winget' }
            ]}
          />
          <Switch
            label="Active"
            checked={form.active}
            onChange={(e) => setForm((s) => ({ ...s, active: e.currentTarget.checked }))}
          />
        </Group>

        {form.source_type === 'powershell' ? (
          <>
            <Textarea
              label="Detect script"
              minRows={3}
              value={form.detect_script}
              onChange={(e) => setForm((s) => ({ ...s, detect_script: e.currentTarget.value }))}
              required
            />
            <Textarea
              label="Install script"
              minRows={4}
              value={form.ps_script}
              onChange={(e) => setForm((s) => ({ ...s, ps_script: e.currentTarget.value }))}
              required
            />
            <Textarea
              label="Uninstall script (optional)"
              minRows={4}
              value={form.ps_uninstall_script}
              onChange={(e) => setForm((s) => ({ ...s, ps_uninstall_script: e.currentTarget.value }))}
            />
          </>
        ) : (
          <>
            <TextInput
              label="WinGet ID"
              value={form.winget_id}
              onChange={(e) => setForm((s) => ({ ...s, winget_id: e.currentTarget.value }))}
              required
            />
            <Group grow>
              <TextInput
                label="Source (optional)"
                value={form.winget_source}
                onChange={(e) => setForm((s) => ({ ...s, winget_source: e.currentTarget.value }))}
              />
              <TextInput
                label="Version (optional)"
                value={form.winget_version}
                onChange={(e) => setForm((s) => ({ ...s, winget_version: e.currentTarget.value }))}
              />
            </Group>
          </>
        )}

        {mutation.isError ? (
          <Text c="red" size="sm">
            {formatError(mutation.error)}
          </Text>
        ) : null}

        <Group justify="flex-end" mt="xs">
          <Button variant="default" onClick={handleClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button onClick={() => mutation.mutate()} loading={mutation.isPending} disabled={!isValid}>
            Save
          </Button>
        </Group>

        {!isValid ? (
          <Text size="xs" c="dimmed">
            Required fields: name. For PowerShell items: detect + install scripts. For WinGet items: winget id.
          </Text>
        ) : null}
      </Stack>
    </Modal>
  )
}
