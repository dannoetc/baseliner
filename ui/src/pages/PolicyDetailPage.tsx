import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Badge,
  Box,
  Button,
  Card,
  Group,
  MultiSelect,
  Stack,
  Switch,
  Tabs,
  Text,
  TextInput,
  Textarea,
  Title
} from '@mantine/core'
import { api } from '../lib/api'

function pretty(obj: any) {
  return JSON.stringify(obj ?? {}, null, 2)
}

type WingetResource = {
  type: 'winget.package'
  resource_id: string
  package_id: string
  version?: string
}

type ScriptResource = {
  type: 'script.powershell'
  resource_id: string
  detect?: string
  remediate?: string
  detect_ref?: { id?: string; sha256?: string } | null
  remediate_ref?: { id?: string; sha256?: string } | null
}

type PolicyDocument = {
  resources?: (WingetResource | ScriptResource)[]
  [key: string]: any
}

export default function PolicyDetailPage() {
  const { policyId } = useParams()
  const nav = useNavigate()
  const isNew = policyId === 'new'

  const q = useQuery({
    queryKey: ['policy', policyId],
    enabled: !!policyId && !isNew,
    queryFn: () => api.getPolicy(policyId!)
  })

  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [schemaVersion, setSchemaVersion] = useState('1')
  const [isActive, setIsActive] = useState(true)
  const [documentValue, setDocumentValue] = useState<PolicyDocument>({ resources: [] })
  const [documentText, setDocumentText] = useState(pretty({ resources: [] }))
  const [jsonError, setJsonError] = useState<string | null>(null)
  const [status, setStatus] = useState<string>('')
  const resourceCounter = useRef(1)
  const [softwareLibrary, setSoftwareLibrary] = useState<Record<string, boolean>>({})
  const [pendingResources, setPendingResources] = useState<string[]>([])

  useEffect(() => {
    if (!q.data) return
    const doc = (q.data.document as PolicyDocument) ?? { resources: [] }
    const normalizedDoc = {
      ...doc,
      resources: Array.isArray(doc.resources) ? doc.resources : []
    }
    setName(q.data.name || '')
    setDescription(q.data.description || '')
    setSchemaVersion(q.data.schema_version || '1')
    setIsActive(!!q.data.is_active)
    setDocumentValue(normalizedDoc)
    setDocumentText(pretty(normalizedDoc))
    setJsonError(null)
    const initialLibraryState: Record<string, boolean> = {}
    normalizedDoc.resources?.forEach((r) => {
      if (r.type === 'script.powershell') {
        initialLibraryState[r.resource_id] = !!(r.detect_ref || r.remediate_ref)
      }
    })
    setSoftwareLibrary(initialLibraryState)
  }, [q.data])

  const parsedDoc = useMemo(() => {
    if (jsonError) return { ok: false as const, error: jsonError }
    return { ok: true as const, value: documentValue }
  }, [documentValue, jsonError])

  const resources = useMemo(() => documentValue.resources ?? [], [documentValue.resources])

  const syncDocument = (doc: PolicyDocument) => {
    const normalizedDoc = {
      ...doc,
      resources: Array.isArray(doc.resources) ? doc.resources : []
    }
    setDocumentValue(normalizedDoc)
    setDocumentText(pretty(normalizedDoc))
    setJsonError(null)
  }

  const handleDocumentTextChange = (value: string) => {
    setDocumentText(value)
    try {
      const parsed = JSON.parse(value || '{}') as PolicyDocument
      setDocumentValue({
        ...parsed,
        resources: Array.isArray(parsed.resources) ? parsed.resources : []
      })
      setJsonError(null)
    } catch (e: any) {
      setJsonError(e?.message || 'Invalid JSON')
    }
  }

  const addResource = (type: string) => {
    const resourceId = `${type}-${resourceCounter.current++}`
    let resource: WingetResource | ScriptResource
    if (type === 'winget.package') {
      resource = {
        type: 'winget.package',
        resource_id: resourceId,
        package_id: '',
        version: ''
      }
    } else {
      resource = {
        type: 'script.powershell',
        resource_id: resourceId,
        detect: '',
        remediate: ''
      }
    }
    const next = [...resources, resource]
    syncDocument({ ...documentValue, resources: next })
    if (resource.type === 'script.powershell') {
      setSoftwareLibrary((prev) => ({ ...prev, [resourceId]: false }))
    }
  }

  const removeResource = (resourceId: string) => {
    const confirmed = window.confirm('Remove this resource?')
    if (!confirmed) return
    const next = resources.filter((r) => r.resource_id !== resourceId)
    const { [resourceId]: _, ...rest } = softwareLibrary
    syncDocument({ ...documentValue, resources: next })
    setSoftwareLibrary(rest)
  }

  const updateResource = (
    resourceId: string,
    updates: Partial<WingetResource> | Partial<ScriptResource>
  ) => {
    const next = resources.map((r) =>
      r.resource_id === resourceId ? ({ ...r, ...(updates as any) } as WingetResource | ScriptResource) : r
    )
    syncDocument({ ...documentValue, resources: next })
  }

  const toggleSoftwareLibrary = (resource: ScriptResource, enabled: boolean) => {
    setSoftwareLibrary((prev) => ({ ...prev, [resource.resource_id]: enabled }))
    if (enabled) {
      updateResource(resource.resource_id, {
        detect: undefined,
        remediate: undefined,
        detect_ref: { id: '', sha256: '' },
        remediate_ref: { id: '', sha256: '' }
      })
    } else {
      updateResource(resource.resource_id, {
        detect_ref: undefined,
        remediate_ref: undefined,
        detect: resource.detect || '',
        remediate: resource.remediate || ''
      })
    }
  }

  const updateScriptRef = (
    resource: ScriptResource,
    field: 'detect_ref' | 'remediate_ref',
    refField: 'id' | 'sha256',
    value: string
  ) => {
    const currentRef = resource[field] || { id: '', sha256: '' }
    updateResource(resource.resource_id, {
      [field]: { ...currentRef, [refField]: value }
    } as Partial<ScriptResource>)
  }

  const m = useMutation({
    mutationFn: async () => {
      if (!name.trim()) throw new Error('name required')
      if (!parsedDoc.ok) throw new Error(`document JSON invalid: ${parsedDoc.error}`)
      return api.upsertPolicy({
        name: name.trim(),
        description: description || null,
        schema_version: schemaVersion || '1',
        is_active: isActive,
        document: parsedDoc.value
      })
    },
    onSuccess: (resp) => {
      setStatus('Saved')
      const id = resp?.policy?.id
      if (id) nav(`/policies/${id}`)
    },
    onError: (e: any) => {
      setStatus(JSON.stringify(e, null, 2))
    }
  })

  useEffect(() => {
    if (isNew) return
    if (!q.isLoading && q.isError) setStatus(JSON.stringify(q.error, null, 2))
  }, [isNew, q.error, q.isError, q.isLoading])

  if (!isNew && q.isLoading) return <Text>Loading…</Text>
  if (!isNew && q.isError) return <Text>{JSON.stringify(q.error)}</Text>

  const resourceOptions = [
    { value: 'winget.package', label: 'winget.package' },
    { value: 'script.powershell', label: 'script.powershell' }
  ]

  const summary = {
    resources: resources.length,
    mode: (documentValue as any)?.mode || 'n/a'
  }

  return (
    <Box maw={1080}>
      <Title order={2} mb="md">
        {isNew ? 'New policy' : 'Policy'}
      </Title>

      <Stack gap="sm">
        <Stack gap={4}>
          <TextInput label="Name" value={name} onChange={(e) => setName(e.currentTarget.value)} required />
          <TextInput label="Description" value={description} onChange={(e) => setDescription(e.currentTarget.value)} />
          <Group align="flex-end">
            <TextInput
              label="Schema version"
              style={{ maxWidth: 160 }}
              value={schemaVersion}
              onChange={(e) => setSchemaVersion(e.currentTarget.value)}
            />
            <Switch label="Active" checked={isActive} onChange={(e) => setIsActive(e.currentTarget.checked)} />
          </Group>
        </Stack>

        <Tabs defaultValue="builder">
          <Tabs.List>
            <Tabs.Tab value="builder">Builder</Tabs.Tab>
            <Tabs.Tab value="json">JSON</Tabs.Tab>
            <Tabs.Tab value="preview">Preview</Tabs.Tab>
          </Tabs.List>

          <Tabs.Panel value="builder" pt="md">
            <Stack gap="md">
              <MultiSelect
                data={resourceOptions}
                label="Add resources"
                placeholder="Select resource types"
                value={pendingResources}
                onChange={(values) => {
                  const newValues = values.filter((v) => !pendingResources.includes(v))
                  newValues.forEach((v) => addResource(v))
                  setPendingResources([])
                }}
                searchable
              />
              {jsonError ? (
                <Text c="red" size="sm">
                  JSON out of sync / invalid. Builder is using the last valid document.
                </Text>
              ) : null}

              <Stack gap="sm">
                {resources.length === 0 ? <Text c="dimmed">No resources added yet.</Text> : null}
                {resources.map((resource) => {
                  if (resource.type === 'winget.package') {
                    const winget = resource as WingetResource
                    return (
                      <Card key={winget.resource_id} withBorder shadow="xs">
                        <Group justify="space-between" mb="sm">
                          <div>
                            <Text fw={600}>{winget.type}</Text>
                            <Text size="sm" c="dimmed">
                              {winget.resource_id}
                            </Text>
                          </div>
                          <Button variant="subtle" color="red" onClick={() => removeResource(winget.resource_id)}>
                            Remove
                          </Button>
                        </Group>
                        <Stack gap="sm">
                          <TextInput
                            label="Package Id"
                            value={winget.package_id}
                            onChange={(e) =>
                              updateResource(winget.resource_id, { package_id: e.currentTarget.value })
                            }
                          />
                          <TextInput
                            label="Version"
                            value={winget.version || ''}
                            onChange={(e) => updateResource(winget.resource_id, { version: e.currentTarget.value })}
                          />
                        </Stack>
                      </Card>
                    )
                  }

                  const script = resource as ScriptResource
                  const isLibrary = softwareLibrary[script.resource_id] || false
                  return (
                    <Card key={script.resource_id} withBorder shadow="xs">
                      <Group justify="space-between" mb="sm">
                        <div>
                          <Text fw={600}>{script.type}</Text>
                          <Text size="sm" c="dimmed">
                            {script.resource_id}
                          </Text>
                        </div>
                        <Button variant="subtle" color="red" onClick={() => removeResource(script.resource_id)}>
                          Remove
                        </Button>
                      </Group>

                      <Stack gap="sm">
                        <Switch
                          label="Use Software Library references"
                          checked={isLibrary}
                          onChange={(e) => toggleSoftwareLibrary(script, e.currentTarget.checked)}
                        />
                        {isLibrary ? (
                          <Stack gap="sm">
                            <Text fw={500}>Detect reference</Text>
                            <Group grow>
                              <TextInput
                                label="detect_ref.id"
                                value={script.detect_ref?.id || ''}
                                onChange={(e) =>
                                  updateScriptRef(script, 'detect_ref', 'id', e.currentTarget.value)
                                }
                              />
                              <TextInput
                                label="detect_ref.sha256"
                                value={script.detect_ref?.sha256 || ''}
                                onChange={(e) =>
                                  updateScriptRef(script, 'detect_ref', 'sha256', e.currentTarget.value)
                                }
                              />
                            </Group>

                            <Text fw={500}>Remediate reference</Text>
                            <Group grow>
                              <TextInput
                                label="remediate_ref.id"
                                value={script.remediate_ref?.id || ''}
                                onChange={(e) =>
                                  updateScriptRef(script, 'remediate_ref', 'id', e.currentTarget.value)
                                }
                              />
                              <TextInput
                                label="remediate_ref.sha256"
                                value={script.remediate_ref?.sha256 || ''}
                                onChange={(e) =>
                                  updateScriptRef(script, 'remediate_ref', 'sha256', e.currentTarget.value)
                                }
                              />
                            </Group>
                          </Stack>
                        ) : (
                          <Stack gap="sm">
                            <Textarea
                              label="Detect"
                              minRows={3}
                              value={script.detect || ''}
                              onChange={(e) => updateResource(script.resource_id, { detect: e.currentTarget.value })}
                            />
                            <Textarea
                              label="Remediate"
                              minRows={3}
                              value={script.remediate || ''}
                              onChange={(e) => updateResource(script.resource_id, { remediate: e.currentTarget.value })}
                            />
                          </Stack>
                        )}
                      </Stack>
                    </Card>
                  )
                })}
              </Stack>
            </Stack>
          </Tabs.Panel>

          <Tabs.Panel value="json" pt="md">
            <Stack gap="sm">
              <Textarea
                autosize
                minRows={12}
                value={documentText}
                onChange={(e) => handleDocumentTextChange(e.currentTarget.value)}
                styles={{ input: { fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, Liberation Mono, monospace' } }}
              />
              {jsonError ? (
                <Text c="red" size="sm">
                  JSON parse error: {jsonError}
                </Text>
              ) : null}
            </Stack>
          </Tabs.Panel>

          <Tabs.Panel value="preview" pt="md">
            <Stack gap="sm">
              <Group>
                <Badge>Resources: {summary.resources}</Badge>
                <Badge>Mode: {summary.mode}</Badge>
              </Group>
              <Textarea
                readOnly
                autosize
                minRows={12}
                value={pretty(documentValue)}
                styles={{ input: { fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, Liberation Mono, monospace' } }}
              />
            </Stack>
          </Tabs.Panel>
        </Tabs>

        <Group>
          <Button disabled={m.isPending || !parsedDoc.ok} onClick={() => m.mutate()}>
            {m.isPending ? 'Saving…' : 'Save'}
          </Button>
          <Button variant="default" onClick={() => nav('/policies')}>
            Back
          </Button>
        </Group>

        {status ? (
          <Card withBorder p="sm">
            <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
              {status}
            </Text>
          </Card>
        ) : null}
      </Stack>
    </Box>
  )
}
