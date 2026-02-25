import { useEffect, useState } from 'react'
import { Button, Group, Modal, Select, Stack, Switch, Text, TextInput } from '@mantine/core'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api, ScriptScope, ScriptLanguage } from '../../lib/api'
import CodeEditor from '../CodeEditor'
import { scopeUiDescription } from '../../lib/libraryScope'

type Props = {
  opened: boolean
  onClose: () => void
  initialScope?: ScriptScope
  onSaved?: () => void
}

const LANGUAGE_OPTIONS: { value: ScriptLanguage; label: string }[] = [{ value: 'powershell', label: 'PowerShell' }]

const SCOPE_OPTIONS: { value: ScriptScope; label: string }[] = [
  { value: 'local', label: 'Tenant' },
  { value: 'global', label: 'Shared' },
]

export default function ScriptLibraryEditorModal({
  opened,
  onClose,
  initialScope = 'local',
  onSaved,
}: Props) {
  const qc = useQueryClient()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [language, setLanguage] = useState<ScriptLanguage>('powershell')
  const [scope, setScope] = useState<ScriptScope>(initialScope)
  const [active, setActive] = useState(true)
  const [body, setBody] = useState('')
  const [message, setMessage] = useState('Initial version')

  useEffect(() => {
    if (!opened) return
    setScope(initialScope)
    setName('')
    setDescription('')
    setLanguage('powershell')
    setActive(true)
    setBody('')
    setMessage('Initial version')
  }, [opened, initialScope])

  const saveMutation = useMutation({
    mutationFn: async () =>
      api.createScriptLibraryItem({
        name: name.trim(),
        description: description.trim() || undefined,
        language,
        scope,
        body,
        active,
        message,
      }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['scriptLibrary'] })
      onSaved?.()
      onClose()
    },
  })

  return (
    <Modal opened={opened} onClose={onClose} title="New script" size="xl" centered>
      <Stack gap="md">
        <TextInput label="Name" value={name} onChange={(e) => setName(e.currentTarget.value)} required />
        <TextInput label="Description" value={description} onChange={(e) => setDescription(e.currentTarget.value)} />
        <Group grow align="flex-end">
          <Select
            label="Language"
            data={LANGUAGE_OPTIONS}
            value={language}
            onChange={(v) => setLanguage((v as ScriptLanguage) || 'powershell')}
            allowDeselect={false}
          />
          <Select
            label="Visibility"
            data={SCOPE_OPTIONS}
            value={scope}
            onChange={(v) => setScope((v as ScriptScope) || 'local')}
            allowDeselect={false}
            description={scopeUiDescription(scope)}
          />
        </Group>
        <TextInput label="Version message" value={message} onChange={(e) => setMessage(e.currentTarget.value)} />
        <Stack gap={6}>
          <Text size="sm" fw={500}>Body</Text>
          <CodeEditor
            value={body}
            onChange={setBody}
            minHeight={320}
            ariaLabel="Script body"
            language="powershell"
            showFullscreenToggle
            fullscreenTitle={`Script body${name.trim() ? `: ${name.trim()}` : ''}`}
          />
        </Stack>
        <Switch label="Active" checked={active} onChange={(e) => setActive(e.currentTarget.checked)} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button onClick={() => saveMutation.mutate()} loading={saveMutation.isPending} disabled={!name.trim() || !body.trim()}>
            Create
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
