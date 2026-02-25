import { useEffect, useMemo, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Button, Group, Modal, SegmentedControl, Stack, Switch, Text, TextInput, Textarea } from '@mantine/core'
import { api, SoftwareLibraryItemDetail, SoftwareLibraryScope } from '../../lib/api'
import CodeEditor from '../CodeEditor'
import ScriptLibrarySelect from '../scriptLibrary/ScriptLibrarySelect'
import { scopeUiDescription, scopeUiLabel } from '../../lib/libraryScope'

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
  pre_install_script_id: string
  post_install_script_id: string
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
  pre_install_script_id: '',
  post_install_script_id: '',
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
      const detail = await api.getSoftwareLibraryItem({
        id: initialItem.id,
        scope,
        tenantId: tenantId ?? undefined
      })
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
        pre_install_script_id: item.pre_install_script_id || '',
        post_install_script_id: item.post_install_script_id || '',
        install_timeout_seconds: item.install_timeout_seconds ?? null
      })
    })()
  }, [opened, initialItem, scope, tenantId])

  const isEdit = !!form.id

  const nameMissing = !form.name.trim()
  const detectMissing = form.source_type === 'powershell' && !form.detect_script.trim()
  const installMissing = form.source_type === 'powershell' && !form.ps_script.trim()
  const wingetIdMissing = form.source_type === 'winget' && !form.winget_id.trim()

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
      const payload: Record<string, any> = {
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
        payload.pre_install_script_id = form.pre_install_script_id.trim() || null
        payload.post_install_script_id = form.post_install_script_id.trim() || null
      }

      if (isEdit) {
        return api.updateSoftwareLibraryItem({
          id: form.id!,
          scope,
          tenantId: tenantId ?? undefined,
          body: payload
        })
      }
      return api.createSoftwareLibraryItem({ scope, tenantId: tenantId ?? undefined, body: payload })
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
    <Modal
      opened={opened}
      onClose={handleClose}
      title={title}
      size="lg"
      padding="lg"
      centered
      styles={{ body: { overflow: 'visible' } }}
    >
      <Stack gap="sm">
        <Text size="xs" c="dimmed">
          Visibility: <b>{scopeUiLabel(scope)}</b>. {scopeUiDescription(scope)}
        </Text>
        <TextInput
          label="Name"
          value={form.name}
          onChange={(e) => setForm((s) => ({ ...s, name: e.currentTarget.value }))}
          required
        />
        {nameMissing ? (
          <Text size="xs" c="red">
            Name is required.
          </Text>
        ) : null}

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
            <Text size="sm" fw={500}>
              Detect script
            </Text>
            <CodeEditor
              value={form.detect_script}
              onChange={(value) => setForm((s) => ({ ...s, detect_script: value }))}
              minHeight={160}
              placeholder="Detect script"
              ariaLabel="Detect script"
              language="powershell"
              showFullscreenToggle
              fullscreenTitle="Detect script"
            />
            {detectMissing ? (
              <Text size="xs" c="red">
                Detect script is required.
              </Text>
            ) : null}
            <Text size="sm" fw={500}>
              Install script
            </Text>
            <CodeEditor
              value={form.ps_script}
              onChange={(value) => setForm((s) => ({ ...s, ps_script: value }))}
              minHeight={240}
              placeholder="Install script"
              ariaLabel="Install script"
              language="powershell"
              showFullscreenToggle
              fullscreenTitle="Install script"
            />
            {installMissing ? (
              <Text size="xs" c="red">
                Install script is required.
              </Text>
            ) : null}
            <Text size="sm" fw={500}>
              Uninstall script (optional)
            </Text>
            <CodeEditor
              value={form.ps_uninstall_script}
              onChange={(value) => setForm((s) => ({ ...s, ps_uninstall_script: value }))}
              minHeight={240}
              placeholder="Uninstall script (optional)"
              ariaLabel="Uninstall script"
              language="powershell"
              showFullscreenToggle
              fullscreenTitle="Uninstall script"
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
            {wingetIdMissing ? (
              <Text size="xs" c="red">
                WinGet ID is required.
              </Text>
            ) : null}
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

            <Group grow>
              <ScriptLibrarySelect
                label="Pre-install script (optional)"
                value={form.pre_install_script_id || null}
                onChange={(v) => setForm((s) => ({ ...s, pre_install_script_id: v || '' }))}
                description="Optional script from Script Library, run before install/upgrade."
              />
              <ScriptLibrarySelect
                label="Post-install script (optional)"
                value={form.post_install_script_id || null}
                onChange={(v) => setForm((s) => ({ ...s, post_install_script_id: v || '' }))}
                description="Optional script from Script Library, run after install/upgrade."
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
