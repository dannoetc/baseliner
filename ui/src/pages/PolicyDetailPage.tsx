import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Accordion,
  Box,
  Button,
  Group,
  NumberInput,
  Select,
  SegmentedControl,
  Stack,
  Switch,
  Tabs,
  Text,
  TextInput,
  Textarea,
  Title,
  Modal,
  Paper,
  Table,
  ScrollArea
} from '@mantine/core'
import { api, ScriptLibraryListItem, SoftwareLibraryListItem } from '../lib/api'
import { usePinnedIds } from '../lib/pins'
import { loadSession } from '../lib/auth'
import SoftwareLibraryPicker from '../components/softwareLibrary/SoftwareLibraryPicker'

function pretty(obj: any) {
  return JSON.stringify(obj ?? {}, null, 2)
}

function normalizeResources(raw: any[]): any[] {
  const out: any[] = []
  const used = new Set<string>()

  for (let i = 0; i < (raw || []).length; i++) {
    const r = raw[i]
    if (!r || typeof r !== 'object') continue

    const baseType =
      (typeof (r as any).type === 'string' && (r as any).type.trim()) ||
      (typeof (r as any).resource_type === 'string' && (r as any).resource_type.trim()) ||
      'resource'

    let baseId =
      (typeof (r as any).resource_id === 'string' && (r as any).resource_id.trim()) ||
      `${baseType}-${i + 1}`

    // Ensure uniqueness and non-empty.
    baseId = String(baseId).trim()
    if (!baseId) baseId = `${baseType}-${i + 1}`

    let id = baseId
    let n = 1
    while (!id || used.has(id)) {
      id = `${baseId}-${n++}`
    }
    used.add(id)

    out.push({ ...(r as any), resource_id: id })
  }

  return out
}


type WingetResource = {
  type: 'winget.package'
  resource_id: string
  package_id: string
  ensure?: 'present' | 'absent'
  version?: string
  allow_upgrade?: boolean
  pre_install_ref?: ScriptRef
  post_install_ref?: ScriptRef
}

type ScriptRef = {
  id: string
  kind?: string
  sha256?: string
}

type ScriptResource = {
  type: 'script.powershell'
  resource_id: string
  name?: string
  detect?: string
  remediate?: string
  detect_ref?: ScriptRef
  remediate_ref?: ScriptRef
}

type RegistryResource = {
  type: 'registry.dword'
  resource_id: string
  path: string
  name: string
  value: number
  ensure?: 'present' | 'absent'
}

type SoftwareLibraryResource = {
  type: 'software.library_item'
  resource_id?: string
  id: string
  ensure?: 'present' | 'absent'
  version?: string
}

type PolicyDocument = {
  resources?: (WingetResource | ScriptResource | RegistryResource | SoftwareLibraryResource)[]
  [key: string]: any
}

type LibraryItem = SoftwareLibraryListItem & { source?: 'tenant' | 'global' }

export default function PolicyDetailPage() {
  const { policyId } = useParams()
  const nav = useNavigate()
  const isNew = policyId === 'new'
  const session = loadSession()

  const q = useQuery({
    queryKey: ['policy', policyId],
    enabled: !!policyId && !isNew,
    queryFn: () => api.getPolicy(policyId!)
  })

  const tenantLibrary = useQuery({
    queryKey: ['software-library', 'tenant', session?.tenantId],
    enabled: !!session?.tenantId,
    queryFn: () => api.listTenantSoftwareLibrary({ limit: 100, offset: 0 })
  })

  const globalLibrary = useQuery({
    queryKey: ['software-library', 'global'],
    queryFn: () => api.listGlobalSoftwareLibrary({ limit: 100, offset: 0 })
  })

  const scriptLibrary = useQuery({
    queryKey: ['script-library', session?.tenantId],
    enabled: !!session?.tenantId,
    queryFn: () => api.listScriptLibraryItems({ limit: 200, offset: 0, include_inactive: true })
  })

  const { pinnedSet: pinnedScripts } = usePinnedIds('baseliner.pins.scriptLibrary')

  const scriptById = useMemo(() => {
    const items = scriptLibrary.data?.items || []
    const map = new Map<string, ScriptLibraryListItem>()
    for (const it of items) map.set(it.id, it)
    return map
  }, [scriptLibrary.data])

  const scriptOptions = useMemo(() => {
    const items = (scriptLibrary.data?.items || []).filter((it: ScriptLibraryListItem) => !!it.active)
    // Only PowerShell is supported by the agent today.
    const ps = items.filter((it: ScriptLibraryListItem) => (it.language || '').toLowerCase() === 'powershell')
    const withLabel = ps.map((it: ScriptLibraryListItem) => ({
      value: it.id,
      label: `${it.name}${it.scope ? ` (${it.scope})` : ''}`
    }))
    withLabel.sort((a: { value: string; label: string }, b: { value: string; label: string }) => {
      const ap = pinnedScripts.has(a.value) ? 0 : 1
      const bp = pinnedScripts.has(b.value) ? 0 : 1
      if (ap !== bp) return ap - bp
      return a.label.localeCompare(b.label)
    })
    return withLabel
  }, [scriptLibrary.data, pinnedScripts])

  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [schemaVersion, setSchemaVersion] = useState('1')
  const [isActive, setIsActive] = useState(true)
  const [documentValue, setDocumentValue] = useState<PolicyDocument>({ resources: [] })
  const [documentText, setDocumentText] = useState(pretty({ resources: [] }))
  const [jsonError, setJsonError] = useState<string | null>(null)
  const [status, setStatus] = useState<string>('')
  const [resourceType, setResourceType] = useState<string | null>(null)
  const [libraryPickerOpen, setLibraryPickerOpen] = useState(false)
  const resourceCounter = useRef(1)

  useEffect(() => {
    if (!q.data) return
    const doc = (q.data.document as PolicyDocument) ?? { resources: [] }
    const normalizedDoc = {
      ...doc,
      resources: normalizeResources(Array.isArray(doc.resources) ? doc.resources : [])
    }
    setName(q.data.name || '')
    setDescription(q.data.description || '')
    setSchemaVersion(q.data.schema_version || '1')
    setIsActive(!!q.data.is_active)
    setDocumentValue(normalizedDoc)
    setDocumentText(pretty(normalizedDoc))
    setJsonError(null)
    resourceCounter.current = (normalizedDoc.resources?.length || 0) + 1
  }, [q.data])

  const parsedDoc = useMemo(() => {
    if (jsonError) return { ok: false as const, error: jsonError }
    return { ok: true as const, value: documentValue }
  }, [documentValue, jsonError])

  const resources = useMemo(() => documentValue.resources ?? [], [documentValue.resources])

  const combinedLibrary: LibraryItem[] = useMemo(() => {
    const tenantItems = (tenantLibrary.data?.items || []).map((item) => ({ ...item, source: 'tenant' as const }))
    const globalItems = (globalLibrary.data?.items || []).map((item) => ({ ...item, source: 'global' as const }))
    return [...tenantItems, ...globalItems]
  }, [tenantLibrary.data?.items, globalLibrary.data?.items])

  const libraryById = useMemo(() => {
    const map = new Map<string, LibraryItem>()
    combinedLibrary.forEach((item) => {
      map.set(item.id, item)
    })
    return map
  }, [combinedLibrary])

  const syncDocument = (doc: PolicyDocument) => {
    const normalizedDoc = {
      ...doc,
      resources: normalizeResources(Array.isArray(doc.resources) ? doc.resources : [])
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
        resources: normalizeResources(Array.isArray(parsed.resources) ? parsed.resources : [])
      })
      setJsonError(null)
    } catch (e: any) {
      setJsonError(e?.message || 'Invalid JSON')
    }
  }

  const nextResourceId = (base: string) => {
    const existingIds = new Set(
      (documentValue.resources || [])
        .map((r: any) => String((r as any)?.resource_id || '').trim())
        .filter(Boolean)
    )
    let resourceId = `${base}-${resourceCounter.current++}`
    while (existingIds.has(resourceId)) {
      resourceId = `${base}-${resourceCounter.current++}`
    }
    return resourceId
  }

  const addResource = () => {
    if (!resourceType) return
    const resourceId = nextResourceId(resourceType)
    let resource: WingetResource | ScriptResource | RegistryResource

    if (resourceType === 'winget.package') {
      resource = {
        type: 'winget.package',
        resource_id: resourceId,
        package_id: '',
        ensure: 'present',
        version: '',
        allow_upgrade: true
      }
    } else if (resourceType === 'registry.dword') {
      resource = {
        type: 'registry.dword',
        resource_id: resourceId,
        path: '',
        name: '',
        value: 0,
        ensure: 'present'
      }
    } else {
      resource = {
        type: 'script.powershell',
        resource_id: resourceId,
        name: '',
        detect: '',
        remediate: ''
      }
    }

    syncDocument({ ...documentValue, resources: [...resources, resource] })
  }

  const removeResource = (resourceId: string) => {
    const confirmed = window.confirm('Remove this resource?')
    if (!confirmed) return
    const next = resources.filter((r) => r.resource_id !== resourceId)
    syncDocument({ ...documentValue, resources: next })
  }

  const updateResource = (
    resourceId: string,
    updates:
      | Partial<WingetResource>
      | Partial<ScriptResource>
      | Partial<RegistryResource>
      | Partial<SoftwareLibraryResource>
  ) => {
    const next = resources.map((r) =>
      r.resource_id === resourceId ? ({ ...r, ...(updates as any) } as any) : r
    )
    syncDocument({ ...documentValue, resources: next })
  }

  const handleAddLibraryResource = (payload: { id: string; ensure: 'present' | 'absent' }) => {
    const resourceId = nextResourceId('swlib')
    const base: SoftwareLibraryResource = {
      type: 'software.library_item',
      id: payload.id,
      ensure: payload.ensure || 'present',
      resource_id: resourceId
    }
    syncDocument({ ...documentValue, resources: [...resources, base] })
    setLibraryPickerOpen(false)
  }

  const libraryOptions = (kind: string) => {
    return combinedLibrary
      .filter((item) => !kind || item.kind === kind)
      .map((item) => ({
        value: item.id,
        label: `${item.name} (${item.kind || 'unknown'})${item.source ? ` [${item.source}]` : ''}`
      }))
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

  const handleScriptRefChange = (
    resource: ScriptResource,
    field: 'detect_ref' | 'remediate_ref',
    value: string | null,
    kind: string
  ) => {
    if (!value) {
      updateResource(resource.resource_id, { [field]: undefined } as Partial<ScriptResource>)
      return
    }
    const item = libraryById.get(value)
    const shaField = kind === 'detect' ? item?.sha256_detect : item?.sha256_install || item?.sha256_uninstall
    updateResource(resource.resource_id, {
      [field]: {
        id: value,
        kind: item?.kind || kind,
        sha256: shaField
      }
    } as Partial<ScriptResource>)
  }

  const renderWinget = (resource: WingetResource) => {
    const setScriptRef = (field: 'pre_install_ref' | 'post_install_ref', value: string | null) => {
      if (!value) {
        updateResource(resource.resource_id, { [field]: undefined } as any)
        return
      }
      const item = scriptById.get(value)
      if (!item) return
      const kind = field === 'pre_install_ref' ? 'pre_install' : 'post_install'
      updateResource(resource.resource_id, {
        [field]: { id: item.id, kind, sha256: item.sha256 }
      } as any)
    }

    return (
      <Stack gap="sm">
        <TextInput
          label="Resource ID"
          value={resource.resource_id}
          onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
        />
        <TextInput
          label="Package ID"
          value={resource.package_id}
          onChange={(e) => updateResource(resource.resource_id, { package_id: e.currentTarget.value })}
        />
        <Select
          label="Ensure"
          data={[{ value: 'present', label: 'present' }, { value: 'absent', label: 'absent' }]}
          value={resource.ensure || 'present'}
          onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
        />
        <TextInput
          label="Version"
          value={resource.version || ''}
          onChange={(e) => updateResource(resource.resource_id, { version: e.currentTarget.value })}
        />
        <Switch
          label="Allow upgrade"
          checked={resource.allow_upgrade ?? false}
          onChange={(e) => updateResource(resource.resource_id, { allow_upgrade: e.currentTarget.checked })}
        />

        <Stack gap={6}>
          <Text fw={500}>Install scripts (optional)</Text>
          <Group grow>
            <Select
              label="Pre-install script"
              placeholder={scriptOptions.length ? 'Select...' : 'No scripts available'}
              data={scriptOptions}
              searchable
              clearable
              value={resource.pre_install_ref?.id || null}
              onChange={(v) => setScriptRef('pre_install_ref', v)}
            />
            <Select
              label="Post-install script"
              placeholder={scriptOptions.length ? 'Select...' : 'No scripts available'}
              data={scriptOptions}
              searchable
              clearable
              value={resource.post_install_ref?.id || null}
              onChange={(v) => setScriptRef('post_install_ref', v)}
            />
          </Group>
          <Text size="xs" c="dimmed">
            Tip: pin scripts in Script Library to keep them at the top of these lists.
          </Text>
        </Stack>
      </Stack>
    )
  }

  const renderScript = (resource: ScriptResource) => {
    const useDetectRef = !!resource.detect_ref
    const useRemediateRef = !!resource.remediate_ref

    return (
      <Stack gap="sm">
        <TextInput
          label="Resource ID"
          value={resource.resource_id}
          onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
        />
        <TextInput
          label="Name"
          value={resource.name || ''}
          onChange={(e) => updateResource(resource.resource_id, { name: e.currentTarget.value })}
        />

        <Stack gap="xs">
          <Group justify="space-between" align="center">
            <Text fw={500}>Detect</Text>
            <Switch
              label="Use Software Library ref"
              checked={useDetectRef}
              onChange={(e) =>
                e.currentTarget.checked
                  ? updateResource(resource.resource_id, {
                      detect: undefined,
                      detect_ref: { id: '', kind: 'detect', sha256: undefined }
                    })
                  : updateResource(resource.resource_id, { detect_ref: undefined, detect: resource.detect || '' })
              }
            />
          </Group>
          {useDetectRef ? (
            <Select
              label="Detect reference"
              placeholder="Select library item"
              data={libraryOptions('detect')}
              value={resource.detect_ref?.id || ''}
              onChange={(value) => handleScriptRefChange(resource, 'detect_ref', value, 'detect')}
              searchable
              clearable
            />
          ) : (
            <Textarea
              label="Detect"
              minRows={3}
              value={resource.detect || ''}
              onChange={(e) => updateResource(resource.resource_id, { detect: e.currentTarget.value })}
            />
          )}
        </Stack>

        <Stack gap="xs">
          <Group justify="space-between" align="center">
            <Text fw={500}>Remediate</Text>
            <Switch
              label="Use Software Library ref"
              checked={useRemediateRef}
              onChange={(e) =>
                e.currentTarget.checked
                  ? updateResource(resource.resource_id, {
                      remediate: undefined,
                      remediate_ref: { id: '', kind: 'remediate', sha256: undefined }
                    })
                  : updateResource(resource.resource_id, {
                      remediate_ref: undefined,
                      remediate: resource.remediate || ''
                    })
              }
            />
          </Group>
          {useRemediateRef ? (
            <Select
              label="Remediate reference"
              placeholder="Select library item"
              data={libraryOptions('remediate')}
              value={resource.remediate_ref?.id || ''}
              onChange={(value) => handleScriptRefChange(resource, 'remediate_ref', value, 'remediate')}
              searchable
              clearable
            />
          ) : (
            <Textarea
              label="Remediate"
              minRows={3}
              value={resource.remediate || ''}
              onChange={(e) => updateResource(resource.resource_id, { remediate: e.currentTarget.value })}
            />
          )}
        </Stack>
      </Stack>
    )
  }

  const renderRegistry = (resource: RegistryResource) => (
    <Stack gap="sm">
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <TextInput
        label="Path"
        value={resource.path}
        onChange={(e) => updateResource(resource.resource_id, { path: e.currentTarget.value })}
      />
      <TextInput
        label="Name"
        value={resource.name}
        onChange={(e) => updateResource(resource.resource_id, { name: e.currentTarget.value })}
      />
      <NumberInput
        label="Value"
        value={resource.value}
        onChange={(value) => updateResource(resource.resource_id, { value: Number(value) || 0 })}
      />
      <Select
        label="Ensure"
        data={[{ value: 'present', label: 'present' }, { value: 'absent', label: 'absent' }]}
        value={resource.ensure || 'present'}
        onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
      />
    </Stack>
  )

  const renderSoftwareLibraryItem = (resource: SoftwareLibraryResource) => {
    const targetId = resource.resource_id || resource.id

    return (
      <Stack gap="sm">
        <TextInput
          label="Resource ID"
          value={resource.resource_id || ''}
          placeholder="Auto-generated if left blank"
          onChange={(e) => updateResource(targetId, { resource_id: e.currentTarget.value })}
        />
        <TextInput
          label="Library item ID"
          value={resource.id}
          onChange={(e) => updateResource(targetId, { id: e.currentTarget.value })}
        />
        <SegmentedControl
          data={[
            { value: 'present', label: 'Present' },
            { value: 'absent', label: 'Absent' }
          ]}
          value={resource.ensure || 'present'}
          onChange={(value) =>
            updateResource(targetId, { ensure: (value as 'present' | 'absent') || 'present' })
          }
        />
        <TextInput
          label="Version override"
          value={resource.version || ''}
          placeholder="Optional: override version for this policy"
          onChange={(e) => updateResource(targetId, { version: e.currentTarget.value })}
        />
      </Stack>
    )
  }

// -----------------------------
// Targets (device groups / devices)
// -----------------------------
const tenantId = session?.tenantId
const targetingEnabled = !!tenantId && !isNew && !!policyId

type GroupAssignmentRow = { group: DeviceGroupListItem; assignment: GroupPolicyAssignment }

const deviceGroupsQuery = useQuery({
  queryKey: ['deviceGroups', tenantId],
  enabled: !!tenantId,
  queryFn: () => api.listDeviceGroups(tenantId!, { limit: 500, include_inactive: true }),
})

const groupAssignmentsQuery = useQuery<GroupAssignmentRow[]>({
  queryKey: ['policyGroupAssignments', tenantId, policyId, deviceGroupsQuery.data?.device_groups?.length ?? 0],
  enabled: targetingEnabled && !!deviceGroupsQuery.data?.device_groups,
  queryFn: async () => {
    const groups = deviceGroupsQuery.data?.device_groups ?? []
    const rows = await Promise.all(
      groups.map(async (g) => {
        const resp = await api.listDeviceGroupAssignments(tenantId!, g.id)
        const assignment = resp.assignments.find((a) => a.policy_id === policyId)
        return assignment ? ({ group: g, assignment } as GroupAssignmentRow) : null
      })
    )
    return rows.filter((r): r is GroupAssignmentRow => r !== null)
  },
})

const [groupModalOpen, setGroupModalOpen] = useState(false)
const [groupModalMode, setGroupModalMode] = useState<'add' | 'edit'>('add')
const [groupModalGroupId, setGroupModalGroupId] = useState<string | null>(null)
const [groupPriority, setGroupPriority] = useState<number>(100)
const [groupMode, setGroupMode] = useState<string>('enforce')
const [groupActive, setGroupActive] = useState<boolean>(true)

const openAddGroupAssignment = () => {
  setGroupModalMode('add')
  setGroupModalGroupId(null)
  setGroupPriority(100)
  setGroupMode('enforce')
  setGroupActive(true)
  setGroupModalOpen(true)
}

const openEditGroupAssignment = (row: GroupAssignmentRow) => {
  setGroupModalMode('edit')
  setGroupModalGroupId(row.group.id)
  setGroupPriority(row.assignment.priority)
  setGroupMode(row.assignment.mode)
  setGroupActive(row.assignment.active)
  setGroupModalOpen(true)
}

const upsertGroupAssignment = useMutation({
  mutationFn: async () => {
    if (!tenantId) throw new Error('Missing tenantId')
    if (!policyId) throw new Error('Missing policyId')
    const groupId = groupModalGroupId
    if (!groupId) throw new Error('Select a device group')
    return api.upsertDeviceGroupAssignment(tenantId, groupId, {
      policy_id: policyId,
      priority: groupPriority,
      mode: groupMode,
      active: groupActive,
    })
  },
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ['policyGroupAssignments'] })
    setGroupModalOpen(false)
  },
})

const deleteGroupAssignment = useMutation({
  mutationFn: async (groupId: string) => {
    if (!tenantId) throw new Error('Missing tenantId')
    if (!policyId) throw new Error('Missing policyId')
    return api.deleteDeviceGroupAssignment(tenantId, groupId, policyId)
  },
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ['policyGroupAssignments'] })
  },
})

// Devices (direct assignments / overrides)
const devicesQuery = useQuery({
  queryKey: ['devices', { limit: 200, offset: 0 }],
  enabled: !!session,
  queryFn: () => api.listDevices({ limit: 200, offset: 0, include_health: false }),
})

const devices = useMemo(() => {
  const list = (devicesQuery.data?.devices ?? []) as any[]
  return list
}, [devicesQuery.data])

const [deviceSearch, setDeviceSearch] = useState('')
const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(null)

const deviceSelectOptions = useMemo(() => {
  const q = deviceSearch.trim().toLowerCase()
  const filtered = q
    ? devices.filter((d) =>
        String(d.hostname ?? d.id ?? '')
          .toLowerCase()
          .includes(q)
      )
    : devices
  return filtered.slice(0, 200).map((d) => ({
    value: String(d.id),
    label: String(d.hostname ?? d.id),
  }))
}, [devices, deviceSearch])

const deviceAssignmentsQuery = useQuery({
  queryKey: ['deviceAssignments', selectedDeviceId],
  enabled: targetingEnabled && !!selectedDeviceId,
  queryFn: () => api.listDeviceAssignments(selectedDeviceId!),
})

const currentDevicePolicyAssignment = useMemo(() => {
  const assignments = (deviceAssignmentsQuery.data?.assignments ?? []) as DevicePolicyAssignment[]
  return assignments.find((a) => a.policy_id === policyId) ?? null
}, [deviceAssignmentsQuery.data, policyId])

const [devicePriority, setDevicePriority] = useState<number>(50)
const [deviceMode, setDeviceMode] = useState<string>('enforce')
const [deviceActive, setDeviceActive] = useState<boolean>(true)

const assignToDevice = useMutation({
  mutationFn: async () => {
    if (!policyId) throw new Error('Missing policyId')
    if (!selectedDeviceId) throw new Error('Select a device')
    const payload: PolicyAssignTargetRequest = {
      target_kind: 'device',
      target_id: selectedDeviceId,
      policy_id: policyId,
      priority: devicePriority,
      mode: deviceMode,
      active: deviceActive,
    }
    return api.assignPolicyTarget(payload)
  },
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ['deviceAssignments', selectedDeviceId] })
  },
})

const unassignFromDevice = useMutation({
  mutationFn: async () => {
    if (!policyId) throw new Error('Missing policyId')
    if (!selectedDeviceId) throw new Error('Select a device')
    return api.deleteDeviceAssignment(selectedDeviceId, policyId)
  },
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ['deviceAssignments', selectedDeviceId] })
  },
})


  return (
    <Box maw={1080}>
      <Group justify="space-between" align="center" mb="md">
        <Title order={2}>{policyName || 'New Policy'}</Title>
      </Group>

      <Tabs defaultValue="details">
        <Tabs.List>
          <Tabs.Tab value="details">Details</Tabs.Tab>
          <Tabs.Tab value="targets" leftSection={<IconTarget size={14} />}>
            Targets
          </Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="details" pt="md">
<Stack gap="md">
        <Stack gap="xs">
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

<SoftwareLibraryPicker
        opened={libraryPickerOpen}
        onClose={() => setLibraryPickerOpen(false)}
        onAdd={handleAddLibraryResource}
      />
        </Tabs.Panel>

<Tabs.Panel value="targets" pt="md">
  <Stack gap="md">
    {!targetingEnabled ? (
      <Paper withBorder p="md">
        <Text fw={600} mb="xs">
          Targets are available after the policy is saved
        </Text>
        <Text size="sm" c="dimmed">
          Save this policy first, then come back to assign it to device groups or individual devices.
        </Text>
      </Paper>
    ) : (
      <>
        <Paper withBorder p="md">
          <Group justify="space-between" align="center" mb="xs">
            <Group gap="xs">
              <IconTarget size={16} />
              <Text fw={600}>Device groups</Text>
            </Group>
            <Button
              size="xs"
              leftSection={<IconPlus size={14} />}
              onClick={openAddGroupAssignment}
              disabled={!targetingEnabled}
            >
              Assign to group
            </Button>
          </Group>

          <Text size="sm" c="dimmed" mb="sm">
            Target this policy to one or more device groups. Lower priority wins; use priority to control precedence.
          </Text>

          {groupAssignmentsQuery.isLoading ? (
            <Center py="md">
              <Loader size="sm" />
            </Center>
          ) : (groupAssignmentsQuery.data?.length ?? 0) === 0 ? (
            <Text size="sm" c="dimmed">
              No device groups are currently targeted.
            </Text>
          ) : (
            <ScrollArea>
              <Table striped highlightOnHover withTableBorder>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Group</Table.Th>
                    <Table.Th>Mode</Table.Th>
                    <Table.Th>Priority</Table.Th>
                    <Table.Th>Active</Table.Th>
                    <Table.Th style={{ width: 120 }} />
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {groupAssignmentsQuery.data?.map((row) => (
                    <Table.Tr key={row.group.id}>
                      <Table.Td>
                        <Text fw={500}>{row.group.name}</Text>
                        {row.group.description ? (
                          <Text size="xs" c="dimmed">
                            {row.group.description}
                          </Text>
                        ) : null}
                      </Table.Td>
                      <Table.Td>
                        <Badge variant="light">{row.assignment.mode}</Badge>
                      </Table.Td>
                      <Table.Td>{row.assignment.priority}</Table.Td>
                      <Table.Td>
                        <Badge color={row.assignment.active ? 'green' : 'gray'} variant="light">
                          {row.assignment.active ? 'Active' : 'Inactive'}
                        </Badge>
                      </Table.Td>
                      <Table.Td>
                        <Group gap="xs" justify="flex-end">
                          <ActionIcon
                            variant="subtle"
                            onClick={() => openEditGroupAssignment(row)}
                            aria-label="Edit assignment"
                          >
                            <IconPencil size={16} />
                          </ActionIcon>
                          <ActionIcon
                            variant="subtle"
                            color="red"
                            loading={deleteGroupAssignment.isPending}
                            onClick={() => deleteGroupAssignment.mutate(row.group.id)}
                            aria-label="Remove assignment"
                          >
                            <IconTrash size={16} />
                          </ActionIcon>
                        </Group>
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </ScrollArea>
          )}
        </Paper>

        <Paper withBorder p="md">
          <Group justify="space-between" align="center" mb="xs">
            <Group gap="xs">
              <IconTarget size={16} />
              <Text fw={600}>Devices</Text>
            </Group>
          </Group>

          <Text size="sm" c="dimmed" mb="sm">
            Assign this policy directly to a device for an explicit override. This is useful for exceptions, pilots,
            or one-off remediation.
          </Text>

          <Select
            label="Select a device"
            placeholder={devicesQuery.isLoading ? 'Loading devices…' : 'Choose a device'}
            searchable
            data={deviceSelectOptions}
            value={selectedDeviceId}
            onChange={setSelectedDeviceId}
            onSearchChange={setDeviceSearch}
            nothingFoundMessage="No matching devices"
            disabled={devicesQuery.isLoading}
          />

          <Divider my="sm" />

          {!selectedDeviceId ? (
            <Text size="sm" c="dimmed">
              Pick a device to view or manage its assignment.
            </Text>
          ) : deviceAssignmentsQuery.isLoading ? (
            <Center py="md">
              <Loader size="sm" />
            </Center>
          ) : currentDevicePolicyAssignment ? (
            <Group justify="space-between" align="center">
              <Group gap="sm">
                <Badge color={currentDevicePolicyAssignment.is_active ? 'green' : 'gray'} variant="light">
                  {currentDevicePolicyAssignment.is_active ? 'Assigned' : 'Inactive'}
                </Badge>
                <Badge variant="light">{currentDevicePolicyAssignment.mode}</Badge>
                <Text size="sm" c="dimmed">
                  Priority: {currentDevicePolicyAssignment.priority}
                </Text>
              </Group>
              <Button
                color="red"
                variant="light"
                size="xs"
                loading={unassignFromDevice.isPending}
                onClick={() => unassignFromDevice.mutate()}
              >
                Remove
              </Button>
            </Group>
          ) : (
            <Stack gap="sm">
              <Group grow>
                <NumberInput
                  label="Priority"
                  value={devicePriority}
                  onChange={(v) => setDevicePriority(typeof v === 'number' ? v : 50)}
                  min={0}
                />
                <Select
                  label="Mode"
                  value={deviceMode}
                  onChange={(v) => setDeviceMode(v || 'enforce')}
                  data={[
                    { value: 'enforce', label: 'enforce' },
                    { value: 'audit', label: 'audit' },
                  ]}
                />
              </Group>
              <Switch label="Active" checked={deviceActive} onChange={(e) => setDeviceActive(e.currentTarget.checked)} />
              <Group justify="flex-end">
                <Button
                  size="sm"
                  leftSection={<IconPlus size={14} />}
                  loading={assignToDevice.isPending}
                  onClick={() => assignToDevice.mutate()}
                >
                  Assign to device
                </Button>
              </Group>
            </Stack>
          )}
        </Paper>

        <Paper withBorder p="md">
          <Text fw={600} mb="xs">
            Target kinds (extensible)
          </Text>
          <Text size="sm" c="dimmed">
            This layout is intentionally modular: each target kind is a card. As we integrate Entra groups and PSA/RMM
            systems, additional cards will appear here without changing how policies are authored.
          </Text>
        </Paper>
      </>
    )}
  </Stack>

  <Modal
    opened={groupModalOpen}
    onClose={() => setGroupModalOpen(false)}
    title={groupModalMode === 'add' ? 'Assign policy to device group' : 'Edit device group assignment'}
  >
    <Stack>
      <Select
        label="Device group"
        placeholder={deviceGroupsQuery.isLoading ? 'Loading groups…' : 'Select a group'}
        data={(deviceGroupsQuery.data?.device_groups ?? [])
          .filter((g) => {
            const assigned = new Set((groupAssignmentsQuery.data ?? []).map((r) => r.group.id))
            return groupModalMode === 'edit' ? g.id === groupModalGroupId : !assigned.has(g.id)
          })
          .map((g) => ({ value: g.id, label: g.name }))}
        value={groupModalGroupId}
        onChange={setGroupModalGroupId}
        searchable
        disabled={deviceGroupsQuery.isLoading || groupModalMode === 'edit'}
      />

      <Group grow>
        <NumberInput
          label="Priority"
          value={groupPriority}
          onChange={(v) => setGroupPriority(typeof v === 'number' ? v : 100)}
          min={0}
        />
        <Select
          label="Mode"
          value={groupMode}
          onChange={(v) => setGroupMode(v || 'enforce')}
          data={[
            { value: 'enforce', label: 'enforce' },
            { value: 'audit', label: 'audit' },
          ]}
        />
      </Group>

      <Switch label="Active" checked={groupActive} onChange={(e) => setGroupActive(e.currentTarget.checked)} />

      {upsertGroupAssignment.error ? (
        <Text size="sm" c="red">
          {String(upsertGroupAssignment.error)}
        </Text>
      ) : null}

      <Group justify="flex-end">
        <Button variant="default" onClick={() => setGroupModalOpen(false)}>
          Cancel
        </Button>
        <Button
          leftSection={<IconPlus size={14} />}
          onClick={() => upsertGroupAssignment.mutate()}
          loading={upsertGroupAssignment.isPending}
          disabled={!groupModalGroupId}
        >
          Save
        </Button>
      </Group>
    </Stack>
  </Modal>
</Tabs.Panel>

      </Tabs>
    </Box>
  )
