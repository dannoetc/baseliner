import { useEffect, useMemo, useState } from 'react'
import {
  Button,
  Group,
  Modal,
  Select,
  Stack,
  Switch,
  Text,
  TextInput
} from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ScriptLibraryItemDetail, ScriptScope, ScriptLanguage } from '../../lib/api'
import CodeEditor from '../CodeEditor'

type Props = {
  opened: boolean
  onClose: () => void
  itemId?: string | null
  initialScope?: ScriptScope
  onSaved?: () => void
}

const LANGUAGE_OPTIONS: { value: ScriptLanguage; label: string }[] = [
  { value: 'powershell', label: 'PowerShell' }
]

const SCOPE_OPTIONS: { value: ScriptScope; label: string }[] = [
  { value: 'tenant', label: 'Tenant' },
  { value: 'global', label: 'Global' }
]

export default function ScriptLibraryEditorModal({
  opened,
  onClose,
  itemId,
  initialScope = 'tenant',
  onSaved,
}: Props) {
  const qc = useQueryClient()
  const isEditing = Boolean(itemId)

  const detailQuery = useQuery({
    queryKey: ['scriptLibrary', 'detail', itemId],
    queryFn: () => api.getScriptLibraryItem(itemId!),
    enabled: opened && Boolean(itemId)
  })

  const initial = useMemo<Partial<ScriptLibraryItemDetail>>(() => {
    return detailQuery.data?.item ?? { scope: initialScope, language: 'powershell', active: true }
  }, [detailQuery.data, initialScope])

  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [language, setLanguage] = useState<ScriptLanguage>('powershell')
  const [scope, setScope] = useState<ScriptScope>('tenant')
  const [active, setActive] = useState(true)
  const [body, setBody] = useState('')

  useEffect(() => {
    if (!opened) return
    setName(initial.name ?? '')
    setDescription(initial.description ?? '')
    setLanguage((initial.language ?? 'powershell') as ScriptLanguage)
    setScope((initial.scope ?? initialScope) as ScriptScope)
    setActive(Boolean(initial.active ?? true))
    setBody(initial.body ?? '')
  }, [opened, initial, initialScope])

  const saveMutation = useMutation({
    mutationFn: async () => {
      const payload = {
        name: name.trim(),
        description: description.trim() || undefined,
        language,
        scope,
        body,
        active
      }

      if (isEditing) {
        return api.updateScriptLibraryItem(itemId!, payload)
      }
      return api.createScriptLibraryItem(payload)
    },
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['scriptLibrary'] })
      onSaved?.()
      onClose()
    }
  })

  const title = isEditing ? 'Edit script' : 'New script'
  const scopeDisabled = isEditing && (detailQuery.data?.item?.scope ?? 'tenant') === 'global'

  return (
    <Modal opened={opened} onClose={onClose} title={title} size="lg" centered>
      <Stack gap="md">
        <TextInput
          label="Name"
          value={name}
          onChange={(e) => setName(e.currentTarget.value)}
          required
          placeholder="e.g., Prepare install prerequisites"
        />

        <TextInput
          label="Description"
          value={description}
          onChange={(e) => setDescription(e.currentTarget.value)}
          placeholder="Optional"
        />

        <Group grow align="flex-end">
          <Select
            label="Language"
            data={LANGUAGE_OPTIONS}
            value={language}
            onChange={(v) => setLanguage((v as ScriptLanguage) || 'powershell')}
            allowDeselect={false}
          />

          <Select
            label="Scope"
            data={SCOPE_OPTIONS}
            value={scope}
            onChange={(v) => setScope((v as ScriptScope) || 'tenant')}
            allowDeselect={false}
            disabled={scopeDisabled}
          />
        </Group>

        {scopeDisabled ? (
          <Text size="sm" c="dimmed">
            Global scripts are read-only unless created as tenant scripts.
          </Text>
        ) : null}

        <Stack gap={6}>
          <Text size="sm" fw={500}>
            Body
          </Text>
          <CodeEditor
            value={body}
            onChange={setBody}
            minHeight={280}
            placeholder="# PowerShell script"
            ariaLabel="Script body"
            language="powershell"
          />
        </Stack>

        <Switch label="Active" checked={active} onChange={(e) => setActive(e.currentTarget.checked)} />

        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button
            onClick={() => saveMutation.mutate()}
            loading={saveMutation.isPending}
            disabled={!name.trim() || !body.trim()}
          >
            Save
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
