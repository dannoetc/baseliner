import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  Box,
  Button,
  Group,
  NumberInput,
  Select,
  SegmentedControl,
  Stack,
  Switch,
  Tabs,
  Table,
  Text,
  TextInput,
  Textarea,
  Title,
  ActionIcon,
  Badge,
  Loader,
  Paper,
  Code,
  SimpleGrid,
  Tooltip,
  Modal,
  Accordion,
  Collapse,
} from '@mantine/core'
import { IconChevronDown, IconChevronUp, IconCopy } from '@tabler/icons-react'
import {
  api,
  ScriptLibraryListItem,
  SoftwareLibraryListItem,
  PolicyOperationsResourceSummary,
  PolicyOperationsRuleSummary,
  RemediationActionSpec,
  RemediationPlaybookRunOut,
} from '../lib/api'
import { usePinnedIds } from '../lib/pins'
import { loadSession } from '../lib/auth'
import SoftwareLibraryPicker from '../components/softwareLibrary/SoftwareLibraryPicker'
import DynamicGroupsPanel from '../components/dynamicGroups/DynamicGroupsPanel'
import { displayResourceType } from '../lib/resourceDisplay'
import CodeEditor from '../components/CodeEditor/CodeEditor'
import RemediationActionBuilderModal from '../components/remediation/RemediationActionBuilderModal'

function pretty(obj: any) {
  return JSON.stringify(obj ?? {}, null, 2)
}

function parseJsonErrorDetails(errorMessage: string | null): { line?: number; column?: number } {
  if (!errorMessage) return {}
  const match = /position\s+(\d+)/i.exec(errorMessage)
  if (!match) return {}
  const pos = Number(match[1])
  if (Number.isNaN(pos) || pos < 0) return {}
  return { line: undefined, column: pos + 1 }
}

function lineColumnFromPosition(source: string, position: number): { line?: number; column?: number } {
  if (!source || Number.isNaN(position) || position < 0) return {}
  let line = 1
  let col = 1
  const end = Math.min(position, source.length)
  for (let i = 0; i < end; i++) {
    const ch = source[i]
    if (ch === '\n') {
      line += 1
      col = 1
    } else {
      col += 1
    }
  }
  return { line, column: col }
}

function shortId(value?: string | null): string {
  if (!value) return ''
  return value.length > 10 ? `${value.slice(0, 10)}…` : value
}

export function resolveSelectedResourceId(
  resourceIds: string[],
  currentSelectedResourceId: string | null,
  requestedResourceId: string | null,
  queryChanged = true,
): string | null {
  if (resourceIds.length === 0) return null
  if (
    requestedResourceId &&
    resourceIds.includes(requestedResourceId) &&
    (queryChanged || !currentSelectedResourceId || !resourceIds.includes(currentSelectedResourceId))
  ) {
    return requestedResourceId
  }
  if (currentSelectedResourceId && resourceIds.includes(currentSelectedResourceId)) {
    return currentSelectedResourceId
  }
  return resourceIds[0] || null
}

function formatOpsDuration(startedAt?: string | null, endedAt?: string | null): string {
  if (!startedAt) return '—'
  const start = new Date(startedAt).getTime()
  const end = endedAt ? new Date(endedAt).getTime() : Date.now()
  const seconds = Math.max(0, Math.round((end - start) / 1000))
  return `${seconds}s`
}

function deriveCommandState(
  run: RemediationPlaybookRunOut
): { label: string; color: string; detail: string } {
  const steps = [...(run.steps || [])].sort((a, b) => b.step_ordinal - a.step_ordinal)
  const commandStep = steps.find((step) => !!step.command_id)
  if (!commandStep) return { label: 'None', color: 'gray', detail: 'No command step' }

  const resultStatus =
    (typeof commandStep.result_json?.command_status === 'string' &&
      commandStep.result_json?.command_status) ||
    (typeof commandStep.error_json?.command_status === 'string' &&
      commandStep.error_json?.command_status) ||
    null
  const normalized = String(
    resultStatus || (commandStep.status === 'running' ? 'leased' : commandStep.status)
  ).toLowerCase()
  if (normalized === 'succeeded') {
    return { label: 'Completed', color: 'green', detail: commandStep.step_type }
  }
  if (normalized === 'failed' || normalized === 'expired' || normalized === 'canceled') {
    return { label: 'Failed', color: 'red', detail: commandStep.step_type }
  }
  if (normalized === 'leased') {
    return { label: 'Executing', color: 'blue', detail: commandStep.step_type }
  }
  if (normalized === 'pending') {
    return { label: 'Queued', color: 'yellow', detail: commandStep.step_type }
  }
  return { label: shortId(normalized) || 'Unknown', color: 'gray', detail: commandStep.step_type }
}

function defaultOpsActions(
  rule: PolicyOperationsRuleSummary | null | undefined
): RemediationActionSpec[] {
  if (Array.isArray(rule?.actions) && rule.actions.length > 0) {
    return rule.actions
  }
  if (rule?.fix_script_id) {
    return [
      {
        action_type: 'script',
        title: 'Script remediation',
        enabled: true,
        script_id: rule.fix_script_id,
        params: rule.fix_params_json || {},
      },
    ]
  }
  return []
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


type PolicyTarget = {
  id: string
  target_type: 'device' | 'group' | 'tag' | string
  target_value: string
  created_at?: string
  updated_at?: string
}

type DeviceSummary = {
  id: string
  hostname?: string | null
  device_key?: string | null
  tags?: Record<string, any> | null
}

type DeviceGroupSummary = {
  group_id: string
  name: string
  description?: string | null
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

type LegacyRegistryDwordResource = {
  type: 'registry.dword'
  resource_id: string
  path: string
  name: string
  value: number
  ensure?: 'present' | 'absent'
}

type WindowsRegistryValueResource = {
  type: 'windows.registry.value'
  resource_id: string
  hive: string
  key_path: string
  value_name: string
  value_type?: 'String' | 'ExpandString' | 'MultiString' | 'Binary' | 'DWord' | 'QWord'
  data?: string | number | string[]
  ensure?: 'present' | 'absent'
}

type WindowsRegistryKeyResource = {
  type: 'windows.registry.key'
  resource_id: string
  hive: string
  key_path: string
  ensure?: 'present' | 'absent'
}

type WindowsFirewallProfileResource = {
  type: 'windows.firewall.profile'
  resource_id: string
  profile: 'domain' | 'private' | 'public' | 'any'
  enabled?: boolean
  ensure?: 'present' | 'absent'
}

type WindowsFirewallRuleResource = {
  type: 'windows.firewall.rule'
  resource_id: string
  rule_name: string
  direction?: 'inbound' | 'outbound'
  action?: 'allow' | 'block'
  protocol?: 'tcp' | 'udp' | 'any'
  local_port?: string
  profile?: 'domain' | 'private' | 'public' | 'any'
  enabled?: boolean
  ensure?: 'present' | 'absent'
}

type WindowsServiceResource = {
  type: 'windows.service'
  resource_id: string
  service_name: string
  startup_type?: 'auto' | 'manual' | 'disabled'
  state?: 'running' | 'stopped'
  ensure?: 'present' | 'absent'
}

type WindowsDefenderPreferenceResource = {
  type: 'windows.defender.preference'
  resource_id: string
  setting_name: string
  value: string | number | boolean
  ensure?: 'present' | 'absent'
}

type WindowsFeatureResource = {
  type: 'windows.feature'
  resource_id: string
  feature_name: string
  ensure?: 'present' | 'absent'
}

type WindowsBitLockerVolumeResource = {
  type: 'windows.bitlocker.volume'
  resource_id: string
  mount_point: string
  protection_status?: 'on' | 'off'
  min_encryption_percentage?: number
  ensure?: 'present' | 'absent'
}

type WindowsAuditPolicyResource = {
  type: 'windows.audit_policy'
  resource_id: string
  subcategory: string
  setting: 'success' | 'failure' | 'success_and_failure' | 'no_auditing'
  ensure?: 'present' | 'absent'
}

type WindowsLocalUserResource = {
  type: 'windows.local_user'
  resource_id: string
  username: string
  groups?: string[]
  ensure?: 'present' | 'absent'
}

type WindowsLocalGroupResource = {
  type: 'windows.local_group'
  resource_id: string
  group_name: string
  description?: string
  ensure?: 'present' | 'absent'
}

type WindowsLocalGroupMemberResource = {
  type: 'windows.local_group_member'
  resource_id: string
  group_name: string
  member_name: string
  ensure?: 'present' | 'absent'
}

type WindowsUserRightsAssignmentResource = {
  type: 'windows.user_rights_assignment'
  resource_id: string
  right_name: string
  principals: string[]
  ensure?: 'present' | 'absent'
}

type SoftwareLibraryResource = {
  type: 'software.library_item'
  resource_id?: string
  id: string
  ensure?: 'present' | 'absent'
  version?: string
}

type AgentSettingsResource = {
  type: 'baseliner.agent.settings'
  resource_id: string
  settings: {
    poll_interval_seconds?: number
    heartbeat_interval_seconds?: number
    command_poll_interval_seconds?: number
    command_burst_repoll_limit?: number
    command_burst_repoll_delay_seconds?: number
    drift_sweep_interval_seconds?: number
    jitter_seconds?: number
    allow_run_library_script_commands?: boolean
    queue_warn_depth?: number
    queue_warn_oldest_seconds?: number
  }
}

type PolicyDocument = {
  resources?: (
    | WingetResource
    | ScriptResource
    | LegacyRegistryDwordResource
    | WindowsRegistryValueResource
    | WindowsRegistryKeyResource
    | WindowsFirewallProfileResource
    | WindowsFirewallRuleResource
    | WindowsServiceResource
    | WindowsDefenderPreferenceResource
    | WindowsFeatureResource
    | WindowsBitLockerVolumeResource
    | WindowsAuditPolicyResource
    | WindowsLocalUserResource
    | WindowsLocalGroupResource
    | WindowsLocalGroupMemberResource
    | WindowsUserRightsAssignmentResource
    | SoftwareLibraryResource
    | AgentSettingsResource
  )[]
  [key: string]: any
}

type PolicyResource =
  | WingetResource
  | ScriptResource
  | LegacyRegistryDwordResource
  | WindowsRegistryValueResource
  | WindowsRegistryKeyResource
  | WindowsFirewallProfileResource
  | WindowsFirewallRuleResource
  | WindowsServiceResource
  | WindowsDefenderPreferenceResource
  | WindowsFeatureResource
  | WindowsBitLockerVolumeResource
  | WindowsAuditPolicyResource
  | WindowsLocalUserResource
  | WindowsLocalGroupResource
  | WindowsLocalGroupMemberResource
  | WindowsUserRightsAssignmentResource
  | SoftwareLibraryResource
  | AgentSettingsResource

type LibraryItem = SoftwareLibraryListItem & { source?: 'tenant' | 'global' }
type ScriptApplyMode =
  | 'create'
  | 'attach_detect'
  | 'attach_remediate'
  | 'attach_pre_install'
  | 'attach_post_install'

type PolicyTargetsResult = {
  targets: PolicyTarget[]
  unavailableReason?: string
}

const dedupeTargets = (targets: PolicyTarget[]): PolicyTarget[] => {
  const seen = new Set<string>()
  return targets.filter((target) => {
    const id = String(target.id || '').trim()
    const key = id ? `id:${id}` : `kv:${target.target_type}:${target.target_value}`
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
}

const normalizeToken = (value: string): string => String(value || '').trim().toLowerCase()

const extractParentheticalToken = (value: string): string | null => {
  const m = /\(([^)]+)\)\s*$/.exec(String(value || ''))
  if (!m) return null
  const token = normalizeToken(m[1] || '')
  return token || null
}

const targetTokens = (target: PolicyTarget): string[] => {
  const out = new Set<string>()
  const idToken = normalizeToken(String(target.id || ''))
  const valueToken = normalizeToken(String(target.target_value || ''))
  const tailToken = extractParentheticalToken(String(target.target_value || ''))
  if (idToken) out.add(idToken)
  if (valueToken) out.add(valueToken)
  if (tailToken) out.add(tailToken)
  return Array.from(out)
}

export default function PolicyDetailPage() {
  const { policyId } = useParams()
  const nav = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const qc = useQueryClient()
  const isNew = policyId === 'new'
  const session = loadSession()

  const q = useQuery({
    queryKey: ['policy', policyId],
    enabled: !!policyId && !isNew,
    queryFn: () => api.getPolicy(policyId!),
    retry: false,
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

  const policyOperationsQuery = useQuery({
    queryKey: ['policy-operations', policyId],
    enabled: !!policyId && !isNew && !!q.data,
    queryFn: () => api.getPolicyOperations(policyId!),
    retry: false,
  })


  const apiAny = api as any

  const statusTimeoutRef = useRef<number | null>(null)

  const setStatusMessage = (message: string) => {
    setStatus(message)
    if (statusTimeoutRef.current) {
      window.clearTimeout(statusTimeoutRef.current)
    }
    statusTimeoutRef.current = window.setTimeout(() => {
      setStatus('')
    }, 4000)
  }

  useEffect(() => {
    return () => {
      if (statusTimeoutRef.current) {
        window.clearTimeout(statusTimeoutRef.current)
      }
    }
  }, [])

  const derivePolicyTargets = async (id: string): Promise<PolicyTargetsResult> => {
    const hasGroupTargets =
      !!session?.tenantId &&
      typeof apiAny.listDeviceGroups === 'function' &&
      typeof apiAny.listDeviceGroupAssignments === 'function'

    const canListGroupMemberships =
      !!session?.tenantId &&
      typeof apiAny.listDeviceGroupMemberships === 'function'

    const canListDeviceAssignments =
      typeof apiAny.listDevices === 'function' &&
      typeof apiAny.listDeviceAssignments === 'function'

    if (!hasGroupTargets && !canListDeviceAssignments) {
      return { targets: [], unavailableReason: 'Targets unavailable (no assignment endpoints)' }
    }

    const targets: PolicyTarget[] = []
    const errors: string[] = []

    if (hasGroupTargets) {
      try {
        const groupsResp = await apiAny.listDeviceGroups(session?.tenantId, { limit: 200, offset: 0 })
        const rawGroups = (groupsResp?.device_groups ?? groupsResp?.groups ?? groupsResp?.items ?? []) as any[]
        const groups: DeviceGroupSummary[] = rawGroups
          .map((group) => ({
            group_id: group.group_id || group.id,
            name: group.name,
            description: group.description
          }))
          .filter((group) => !!group.group_id)
        const groupAssignments = await Promise.all(
          groups.map((group) => apiAny.listDeviceGroupAssignments(session?.tenantId, group.group_id))
        )
        const groupMembersByGroupId = new Map<string, Set<string>>()

        if (canListGroupMemberships) {
          await Promise.all(
            groups.map(async (group) => {
              try {
                const memberships = await apiAny.listDeviceGroupMemberships(session?.tenantId, group.group_id)
                const rows = (Array.isArray(memberships) ? memberships : memberships?.items ?? memberships?.memberships ?? []) as any[]
                const ids = new Set(
                  rows
                    .map((item) => String(item?.device_key || item?.device_id || '').trim())
                    .filter(Boolean)
                )
                groupMembersByGroupId.set(group.group_id, ids)
              } catch {
                groupMembersByGroupId.set(group.group_id, new Set<string>())
              }
            })
          )
        }

        groupAssignments.forEach((resp, index) => {
          const group = groups[index]
          const assignments = Array.isArray(resp) ? resp : resp?.assignments ?? resp?.items ?? []
          assignments
            .filter((assignment: any) => assignment?.policy_id === id)
            .forEach(() => {
              targets.push({
                id: group.group_id,
                target_type: 'group',
                target_value: group?.name ? `${group.name} (${group.group_id})` : group.group_id
              })

              const memberIds = groupMembersByGroupId.get(group.group_id)
              if (memberIds && memberIds.size > 0) {
                for (const memberId of memberIds) {
                  targets.push({
                    id: `derived:${group.group_id}:${memberId}`,
                    target_type: 'group_device',
                    target_value: memberId,
                  })
                }
              }
            })
        })
      } catch (err) {
        errors.push('group assignments')
      }
    }

    if (canListDeviceAssignments) {
      try {
        const devicesResp = await apiAny.listDevices({ limit: 200, offset: 0, include_health: false })
        const devices = (devicesResp?.items ?? devicesResp?.devices ?? devicesResp ?? []) as DeviceSummary[]

        const assignmentResponses = await Promise.all(
          devices.map(async (device) => {
            try {
              const response = await apiAny.listDeviceAssignments(device.id)
              return { device, response }
            } catch {
              return { device, response: null }
            }
          })
        )

        assignmentResponses.forEach(({ device, response }) => {
          if (!response) return
          const assignments = Array.isArray(response)
            ? response
            : response?.assignments ?? response?.items ?? []
          const hasPolicy = assignments.some((assignment: any) => {
            const policyId = String(assignment?.policy_id || assignment?.policyId || '').trim()
            return policyId === id
          })
          if (!hasPolicy) return
          const targetValue = String(device.device_key || device.hostname || device.id || '').trim()
          if (!targetValue) return
          const targetId = String(device.id || targetValue).trim()
          targets.push({
            id: targetId,
            target_type: 'device',
            target_value: targetValue,
          })
        })
      } catch {
        errors.push('device assignments')
      }
    }

    if (targets.length === 0 && errors.length > 0) {
      return { targets: [], unavailableReason: 'Targets unavailable (assignment endpoints failed)' }
    }

    return { targets }
  }

  const policyTargetsQuery = useQuery({
    queryKey: ['policy-targets', policyId],
    enabled: !!policyId && !isNew,
    queryFn: async (): Promise<PolicyTargetsResult> => {
      if (!policyId) {
        return { targets: [] }
      }
      if (typeof apiAny.listPolicyTargets === 'function') {
        const res = await apiAny.listPolicyTargets(policyId)
        return { targets: (res?.items ?? res?.targets ?? res ?? []) as PolicyTarget[] }
      }
      return derivePolicyTargets(policyId)
    }
  })

  const deviceGroupsQuery = useQuery({
    queryKey: ['device-groups', session?.tenantId],
    enabled: !!session?.tenantId && typeof apiAny.listDeviceGroups === 'function',
    queryFn: async () => {
      const res = await apiAny.listDeviceGroups(session?.tenantId, { limit: 200, offset: 0 })
      const groups = (res?.device_groups ?? res?.items ?? res?.groups ?? []) as any[]
      return groups
        .map((group) => ({
          group_id: group.group_id || group.id,
          name: group.name,
          description: group.description
        }))
        .filter((group) => !!group.group_id)
    }
  })

  const devicesQuery = useQuery<DeviceSummary[]>({
    queryKey: ['devices', 'targets', session?.tenantId],
    enabled: !!session?.tenantId && typeof apiAny.listDevices === 'function',
    queryFn: async () => {
      const res = await apiAny.listDevices({ limit: 200, offset: 0, include_health: false })
      return (res?.items ?? res?.devices ?? res ?? []) as DeviceSummary[]
    }
  })

  const [newTargetType, setNewTargetType] = useState<'device' | 'group' | 'tag'>('device')
  const [newTargetValue, setNewTargetValue] = useState<string>('')
  const [bulkText, setBulkText] = useState<string>('')
  const [targetsFilter, setTargetsFilter] = useState<string>('')

  const bulkTargetsParsed = useMemo(() => {
    const out: { target_type: 'device' | 'group' | 'tag'; target_value: string }[] = []
    const seen = new Set<string>()
    const lines = bulkText
      .split(/\r?\n/g)
      .map((l) => l.trim())
      .filter((l) => !!l)

    for (const line of lines) {
      let target_type: 'device' | 'group' | 'tag' = 'tag'
      let target_value = line

      const m = /^([a-zA-Z_\-]+)\s*:\s*(.+)$/.exec(line)
      if (m) {
        const prefix = m[1].toLowerCase()
        const rest = (m[2] || '').trim()
        if (prefix === 'device' || prefix === 'device_id' || prefix === 'dev') target_type = 'device'
        else if (prefix === 'group' || prefix === 'group_id') target_type = 'group'
        else if (prefix === 'tag') target_type = 'tag'
        target_value = rest
      }

      if (!target_value) continue
      const key = `${target_type}:${target_value}`
      if (seen.has(key)) continue
      seen.add(key)
      out.push({ target_type, target_value })
    }

    return out
  }, [bulkText])

  const dedupedTargets = useMemo(
    () => dedupeTargets((policyTargetsQuery.data?.targets || []) as PolicyTarget[]),
    [policyTargetsQuery.data]
  )

  const groupCoverageDeviceTokens = useMemo(() => {
    const set = new Set<string>()
    for (const target of dedupedTargets) {
      if (String(target.target_type || '').toLowerCase() !== 'group_device') continue
      for (const token of targetTokens(target)) {
        if (token) set.add(token)
      }
    }
    return set
  }, [dedupedTargets])

  const displayTargets = useMemo(() => {
    return dedupedTargets.filter((target) => String(target.target_type || '').toLowerCase() !== 'group_device')
  }, [dedupedTargets])

  const targetsUnavailable =
    policyTargetsQuery.data?.unavailableReason ||
    (policyTargetsQuery.isError ? 'Targets unavailable (failed to load targets)' : undefined)

  const dedupedDeviceTargets = useMemo(() => {
    const deviceTargets = displayTargets.filter((target) => {
      const tt = String(target.target_type || '').toLowerCase()
      return tt === 'device' || tt === 'device_id'
    })
    const explicitOnly = deviceTargets.filter((target) => {
      const tokens = targetTokens(target)
      return !tokens.some((token) => groupCoverageDeviceTokens.has(token))
    })
    return explicitOnly
  }, [displayTargets, groupCoverageDeviceTokens])

  const targetsSummary = useMemo(() => {
    const all = displayTargets
    let devices = 0
    let groups = 0
    let tags = 0
    for (const t of all) {
      const tt = String(t.target_type || '').toLowerCase()
      if (tt === 'device' || tt === 'device_id') devices += 1
      else if (tt === 'group' || tt === 'group_id') groups += 1
      else tags += 1
    }
    return {
      total: groups + tags + dedupedDeviceTargets.length,
      devices: dedupedDeviceTargets.length,
      groups,
      tags,
      directDevicesCoveredByGroups: Math.max(0, devices - dedupedDeviceTargets.length)
    }
  }, [displayTargets, dedupedDeviceTargets])

  const targetsPreview = useMemo(() => {
    const all = displayTargets
    return all.slice(0, 3).map((t) => {
      const type = String(t.target_type || '').toLowerCase()
      return {
        type,
        label: `${type || 'target'}: ${t.target_value}`
      }
    })
  }, [displayTargets])

  const filteredTargets = useMemo(() => {
    const nonDeviceTargets = displayTargets.filter((target) => {
      const tt = String(target.target_type || '').toLowerCase()
      return tt !== 'device' && tt !== 'device_id'
    })
    const all = [...nonDeviceTargets, ...dedupedDeviceTargets]
    const f = targetsFilter.trim().toLowerCase()
    if (!f) return all
    return all.filter((t) => {
      const tt = String(t.target_type || '').toLowerCase()
      const tv = String(t.target_value || '').toLowerCase()
      return tt.includes(f) || tv.includes(f)
    })
  }, [displayTargets, dedupedDeviceTargets, targetsFilter])


  const addTarget = useMutation({
    mutationFn: async () => {
      if (!policyId || isNew) throw new Error('Create the policy first')
      if (!session?.tenantId) throw new Error('Tenant required')
      if (!name?.trim()) throw new Error('Policy name required')

      // Server expects: { tenant_id, policy_name, device_key? | group_id?, priority, active, mode }
      const base: any = {
        tenant_id: session.tenantId,
        policy_name: name.trim(),
        priority: 50,
        active: true,
        mode: 'enforce',
      }

      if (newTargetType === 'device') {
        // Make sure the Select gives us the device_key as the value (see note below).
        if (!newTargetValue) throw new Error('Device required')
        base.device_key = newTargetValue
      } else if (newTargetType === 'group') {
        if (!newTargetValue) throw new Error('Group required')
        base.group_id = newTargetValue // this should be the group's UUID string
      } else {
        // Tag-based targets are not supported by this server request shape.
        throw new Error('Tag targets are not supported by the server API (use device or group)')
      }

      if (typeof apiAny.assignPolicyTarget !== 'function') {
        throw new Error('Server does not support policy targets yet')
      }

      return apiAny.assignPolicyTarget(base)
    },
    onSuccess: async () => {
      setNewTargetValue('')
      await qc.invalidateQueries({ queryKey: ['policy-targets', policyId] })
      setStatusMessage('Target added')
    },
    onError: (e: any) => {
      // optional: show the error to the user
      setStatusMessage(String(e?.message || e))
    },
  })


  const removeTarget = useMutation({
    mutationFn: async (target: PolicyTarget) => {
      if (!policyId) return
      if (typeof apiAny.deletePolicyTarget === 'function') {
        return apiAny.deletePolicyTarget(policyId, target.id)
      }

      const targetType = String(target.target_type || '').toLowerCase()
      if (
        (targetType === 'group' || targetType === 'device_group') &&
        typeof apiAny.deleteDeviceGroupAssignment === 'function'
      ) {
        if (!session?.tenantId) throw new Error('Tenant required')
        return apiAny.deleteDeviceGroupAssignment(session.tenantId, target.id, policyId)
      }
      if (
        (targetType === 'device' || targetType === 'device_id') &&
        typeof apiAny.deleteDeviceAssignment === 'function'
      ) {
        return apiAny.deleteDeviceAssignment(target.id, policyId)
      }

      throw new Error('Server does not support policy targets yet')
    },
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['policy-targets', policyId] })
      setStatusMessage('Target removed')
    },
    onError: (e: any) => {
      setStatusMessage(String(e?.message || e))
    },
  })

  const bulkAddTargets = useMutation({
    mutationFn: async () => {
      if (!policyId || isNew) throw new Error('Create the policy first')
      if (typeof apiAny.addPolicyTarget !== 'function') {
        throw new Error('Server does not support policy targets yet')
      }
      const items = bulkTargetsParsed
      if (items.length === 0) return { added: 0 }
      const failures: string[] = []
      for (const it of items) {
        try {
          await apiAny.addPolicyTarget(policyId, it)
        } catch (e: any) {
          failures.push(`${it.target_type}:${it.target_value}`)
        }
      }
      if (failures.length > 0) {
        const sample = failures.slice(0, 3).join(', ')
        throw new Error(`Failed to add ${failures.length} target(s)${sample ? `: ${sample}${failures.length > 3 ? '…' : ''}` : ''}`)
      }
      return { added: items.length }
    },
    onSuccess: async (data) => {
      setBulkText('')
      await qc.invalidateQueries({ queryKey: ['policy-targets', policyId] })
      setStatusMessage(`Added ${data?.added ?? 0} targets`)
    },
    onError: (e: any) => {
      setStatusMessage(String(e?.message || e))
    },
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
  const [libraryPickerOpen, setLibraryPickerOpen] = useState(false)
  const [selectedResourceId, setSelectedResourceId] = useState<string | null>(null)
  const [resourceFilter, setResourceFilter] = useState('')
  const [bulkModalOpen, setBulkModalOpen] = useState(false)
  const [activeTab, setActiveTab] = useState<string | null>('builder')
  const [lastSavedSnapshot, setLastSavedSnapshot] = useState<string>('')
  const [isMetaCollapsed, setIsMetaCollapsed] = useState(true)
  const [selectedOpsResourceKey, setSelectedOpsResourceKey] = useState<string | null>(null)
  const [opsRuleEnabled, setOpsRuleEnabled] = useState(true)
  const [opsActions, setOpsActions] = useState<RemediationActionSpec[]>([])
  const [opsActionsError, setOpsActionsError] = useState<string | null>(null)
  const [opsBuilderOpen, setOpsBuilderOpen] = useState(false)
  const [opsRunStatusFilter, setOpsRunStatusFilter] = useState<string>('all')
  const resourceCounter = useRef(1)

  useEffect(() => {
    if (isNew) {
      const blankDoc = { resources: [] }
      setLastSavedSnapshot(
        JSON.stringify({
          name: '',
          description: '',
          schemaVersion: '1',
          isActive: true,
          document: blankDoc,
        })
      )
      return
    }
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
    setLastSavedSnapshot(
      JSON.stringify({
        name: q.data.name || '',
        description: q.data.description || '',
        schemaVersion: q.data.schema_version || '1',
        isActive: !!q.data.is_active,
        document: normalizedDoc,
      })
    )
  }, [isNew, q.data])

  const parsedDoc = useMemo(() => {
    if (jsonError) return { ok: false as const, error: jsonError }
    return { ok: true as const, value: documentValue }
  }, [documentValue, jsonError])

  const resources = useMemo(() => documentValue.resources ?? [], [documentValue.resources])
  const requestedResourceId = (searchParams.get('resourceId') || '').trim() || null
  const lastAppliedRequestedResourceId = useRef<string | null>(requestedResourceId)

  const currentSnapshot = useMemo(
    () =>
      JSON.stringify({
        name,
        description,
        schemaVersion,
        isActive,
        document: documentValue,
      }),
    [name, description, schemaVersion, isActive, documentValue]
  )

  const hasUnsavedChanges = currentSnapshot !== lastSavedSnapshot

  useEffect(() => {
    const queryChanged = requestedResourceId !== lastAppliedRequestedResourceId.current
    lastAppliedRequestedResourceId.current = requestedResourceId
    const nextSelectedResourceId = resolveSelectedResourceId(
      resources
        .map((resource) => String(resource.resource_id || '').trim())
        .filter((resourceId): resourceId is string => Boolean(resourceId)),
      selectedResourceId,
      requestedResourceId,
      queryChanged,
    )
    if (nextSelectedResourceId !== selectedResourceId) {
      setSelectedResourceId(nextSelectedResourceId)
    }
  }, [resources, requestedResourceId, selectedResourceId])

  useEffect(() => {
    const currentQueryResourceId = (searchParams.get('resourceId') || '').trim() || null
    if (currentQueryResourceId === selectedResourceId) return
    const next = new URLSearchParams(searchParams)
    if (selectedResourceId) next.set('resourceId', selectedResourceId)
    else next.delete('resourceId')
    setSearchParams(next, { replace: true })
  }, [searchParams, selectedResourceId, setSearchParams])

  useEffect(() => {
    if (!selectedResourceId) return
    const selector = `[data-policy-resource-id="${selectedResourceId.replace(/"/g, '\\"')}"]`
    const node = document.querySelector<HTMLElement>(selector)
    if (node && typeof node.scrollIntoView === 'function') {
      node.scrollIntoView({ block: 'nearest' })
    }
  }, [selectedResourceId])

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

  const addResource = (
    resourceType:
      | 'winget.package'
      | 'script.powershell'
      | 'windows.registry.value'
      | 'windows.registry.key'
      | 'windows.feature'
      | 'windows.local_user'
      | 'windows.local_group'
      | 'windows.local_group_member'
      | 'windows.firewall.rule'
      | 'windows.firewall.profile'
      | 'windows.service'
      | 'windows.defender.preference'
      | 'windows.bitlocker.volume'
      | 'windows.audit_policy'
      | 'windows.user_rights_assignment'
      | 'baseliner.agent.settings'
  ) => {
    const resourceId = nextResourceId(resourceType)
    let resource: PolicyResource

    if (resourceType === 'winget.package') {
      resource = {
        type: 'winget.package',
        resource_id: resourceId,
        package_id: '',
        ensure: 'present',
        version: '',
        allow_upgrade: true
      }
    } else if (resourceType === 'windows.registry.value') {
      resource = {
        type: 'windows.registry.value',
        resource_id: resourceId,
        hive: 'HKLM',
        key_path: '',
        value_name: '',
        value_type: 'DWord',
        data: 0,
        ensure: 'present'
      }
    } else if (resourceType === 'windows.registry.key') {
      resource = {
        type: 'windows.registry.key',
        resource_id: resourceId,
        hive: 'HKLM',
        key_path: '',
        ensure: 'present'
      }
    } else if (resourceType === 'windows.feature') {
      resource = {
        type: 'windows.feature',
        resource_id: resourceId,
        feature_name: '',
        ensure: 'present',
      }
    } else if (resourceType === 'windows.local_user') {
      resource = {
        type: 'windows.local_user',
        resource_id: resourceId,
        username: '',
        groups: [],
        ensure: 'present',
      }
    } else if (resourceType === 'windows.local_group') {
      resource = {
        type: 'windows.local_group',
        resource_id: resourceId,
        group_name: '',
        description: '',
        ensure: 'present',
      }
    } else if (resourceType === 'windows.local_group_member') {
      resource = {
        type: 'windows.local_group_member',
        resource_id: resourceId,
        group_name: '',
        member_name: '',
        ensure: 'present',
      }
    } else if (resourceType === 'windows.firewall.rule') {
      resource = {
        type: 'windows.firewall.rule',
        resource_id: resourceId,
        rule_name: '',
        direction: 'inbound',
        action: 'allow',
        protocol: 'tcp',
        local_port: '',
        profile: 'domain',
        enabled: true,
        ensure: 'present',
      }
    } else if (resourceType === 'windows.firewall.profile') {
      resource = {
        type: 'windows.firewall.profile',
        resource_id: resourceId,
        profile: 'domain',
        enabled: true,
        ensure: 'present',
      }
    } else if (resourceType === 'windows.service') {
      resource = {
        type: 'windows.service',
        resource_id: resourceId,
        service_name: '',
        startup_type: 'auto',
        state: 'running',
        ensure: 'present',
      }
    } else if (resourceType === 'windows.defender.preference') {
      resource = {
        type: 'windows.defender.preference',
        resource_id: resourceId,
        setting_name: 'DisableRealtimeMonitoring',
        value: false,
        ensure: 'present',
      }
    } else if (resourceType === 'windows.bitlocker.volume') {
      resource = {
        type: 'windows.bitlocker.volume',
        resource_id: resourceId,
        mount_point: 'C:',
        protection_status: 'on',
        min_encryption_percentage: 95,
        ensure: 'present',
      }
    } else if (resourceType === 'windows.audit_policy') {
      resource = {
        type: 'windows.audit_policy',
        resource_id: resourceId,
        subcategory: 'Logon',
        setting: 'success_and_failure',
        ensure: 'present',
      }
    } else if (resourceType === 'windows.user_rights_assignment') {
      resource = {
        type: 'windows.user_rights_assignment',
        resource_id: resourceId,
        right_name: '',
        principals: [],
        ensure: 'present',
      }
    } else if (resourceType === 'baseliner.agent.settings') {
      resource = {
        type: 'baseliner.agent.settings',
        resource_id: resourceId,
        settings: {
          poll_interval_seconds: 900,
          heartbeat_interval_seconds: 0,
          command_poll_interval_seconds: 10,
          command_burst_repoll_limit: 2,
          command_burst_repoll_delay_seconds: 1,
          drift_sweep_interval_seconds: 86400,
          jitter_seconds: 0,
          allow_run_library_script_commands: false,
          queue_warn_depth: 100,
          queue_warn_oldest_seconds: 7200,
        },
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
    setSelectedResourceId(resource.resource_id)
  }

  const removeResource = (resourceId: string) => {
    const confirmed = window.confirm('Remove this resource?')
    if (!confirmed) return
    const index = resources.findIndex((r) => r.resource_id === resourceId)
    const next = resources.filter((r) => r.resource_id !== resourceId)
    if (resourceId === selectedResourceId) {
      const nextSelected = next[index]?.resource_id || next[index - 1]?.resource_id || null
      setSelectedResourceId(nextSelected)
    }
    syncDocument({ ...documentValue, resources: next })
  }

  const duplicateResource = (resourceId: string) => {
    const source = resources.find((resource) => resource.resource_id === resourceId)
    if (!source) return
    const duplicateId = nextResourceId(source.type || 'resource')
    const duplicated = { ...(source as any), resource_id: duplicateId }
    syncDocument({ ...documentValue, resources: [...resources, duplicated] })
    setSelectedResourceId(duplicateId)
  }

  const updateResource = (
    resourceId: string,
    updates: Partial<PolicyResource>
  ) => {
    const nextSelectedId =
      resourceId === selectedResourceId && 'resource_id' in updates && updates.resource_id
        ? String(updates.resource_id)
        : selectedResourceId
    const next = resources.map((r) =>
      r.resource_id === resourceId ? ({ ...r, ...(updates as any) } as any) : r
    )
    if (nextSelectedId && nextSelectedId !== selectedResourceId) {
      setSelectedResourceId(nextSelectedId)
    }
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
    setSelectedResourceId(resourceId)
    setLibraryPickerOpen(false)
  }

  const handleAddLibraryResourcesBatch = (payloads: Array<{ id: string; ensure: 'present' | 'absent' }>) => {
    if (!payloads.length) return
    const additions: SoftwareLibraryResource[] = payloads.map((payload) => ({
      type: 'software.library_item',
      id: payload.id,
      ensure: payload.ensure || 'present',
      resource_id: nextResourceId('swlib'),
    }))
    syncDocument({ ...documentValue, resources: [...resources, ...additions] })
    setSelectedResourceId(additions[0]?.resource_id || null)
    setLibraryPickerOpen(false)
  }

  const handleAddScriptResource = (payload: { scriptItem: ScriptLibraryListItem; applyMode: ScriptApplyMode }) => {
    const scriptRef = {
      id: payload.scriptItem.id,
      sha256: payload.scriptItem.sha256
    }

    if (payload.applyMode === 'create') {
      const resourceId = nextResourceId('script')
      const resource: ScriptResource = {
        type: 'script.powershell',
        resource_id: resourceId,
        name: payload.scriptItem.name || '',
        detect: '',
        remediate: ''
      }
      syncDocument({ ...documentValue, resources: [...resources, resource] })
      setSelectedResourceId(resourceId)
      setLibraryPickerOpen(false)
      return
    }

    if (payload.applyMode === 'attach_detect' || payload.applyMode === 'attach_remediate') {
      const field = payload.applyMode === 'attach_detect' ? 'detect_ref' : 'remediate_ref'
      const kind = payload.applyMode === 'attach_detect' ? 'detect' : 'remediate'
      const existing = selectedResource?.type === 'script.powershell' ? (selectedResource as ScriptResource) : null
      if (existing) {
        updateResource(existing.resource_id, {
          [field]: { ...scriptRef, kind },
          ...(payload.applyMode === 'attach_detect' ? { detect: undefined } : { remediate: undefined })
        } as Partial<ScriptResource>)
        setLibraryPickerOpen(false)
        return
      }

      const resourceId = nextResourceId('script')
      const resource: ScriptResource = {
        type: 'script.powershell',
        resource_id: resourceId,
        name: payload.scriptItem.name || '',
        detect: '',
        remediate: '',
        [field]: { ...scriptRef, kind }
      }
      if (payload.applyMode === 'attach_detect') resource.detect = undefined
      if (payload.applyMode === 'attach_remediate') resource.remediate = undefined
      syncDocument({ ...documentValue, resources: [...resources, resource] })
      setSelectedResourceId(resourceId)
      setLibraryPickerOpen(false)
      return
    }

    if (payload.applyMode === 'attach_pre_install' || payload.applyMode === 'attach_post_install') {
      if (selectedResource?.type !== 'winget.package') return
      const field = payload.applyMode === 'attach_pre_install' ? 'pre_install_ref' : 'post_install_ref'
      const kind = payload.applyMode === 'attach_pre_install' ? 'pre_install' : 'post_install'
      updateResource(selectedResource.resource_id, {
        [field]: { ...scriptRef, kind }
      } as Partial<WingetResource>)
      setLibraryPickerOpen(false)
    }
  }

  const moveResource = (fromIndex: number, toIndex: number) => {
    if (fromIndex === toIndex) return
    if (toIndex < 0 || toIndex >= resources.length) return
    const next = [...resources]
    const [moved] = next.splice(fromIndex, 1)
    if (!moved) return
    next.splice(toIndex, 0, moved)
    syncDocument({ ...documentValue, resources: next })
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
      setLastSavedSnapshot(currentSnapshot)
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

  // FIX: avoid hooks-after-early-return. Compute selectedResource without useMemo.
  const selectedResource =
    resources.find((resource) => resource.resource_id === selectedResourceId) || null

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
            <CodeEditor
              value={resource.detect || ''}
              onChange={(value) => updateResource(resource.resource_id, { detect: value })}
              minHeight={220}
              ariaLabel="Detect script"
              language="powershell"
              showFullscreenToggle
              fullscreenTitle={`Detect script: ${resource.name || resource.resource_id}`}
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
            <CodeEditor
              value={resource.remediate || ''}
              onChange={(value) => updateResource(resource.resource_id, { remediate: value })}
              minHeight={220}
              ariaLabel="Remediate script"
              language="powershell"
              showFullscreenToggle
              fullscreenTitle={`Remediate script: ${resource.name || resource.resource_id}`}
            />
          )}
        </Stack>
      </Stack>
    )
  }

  const renderLegacyRegistryDword = (resource: LegacyRegistryDwordResource) => (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        Legacy registry template. Prefer <Code>windows.registry.value</Code> for new policies.
      </Text>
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

  const renderWindowsRegistryValue = (resource: WindowsRegistryValueResource) => {
    const valueType = resource.value_type || 'DWord'
    const renderDataField = () => {
      if (valueType === 'DWord' || valueType === 'QWord') {
        return (
          <NumberInput
            label="Data"
            value={typeof resource.data === 'number' ? resource.data : Number(resource.data) || 0}
            onChange={(value) => updateResource(resource.resource_id, { data: Number(value) || 0 })}
          />
        )
      }
      if (valueType === 'MultiString') {
        return (
          <Textarea
            label="Data"
            description="One value per line"
            minRows={4}
            value={Array.isArray(resource.data) ? resource.data.join('\n') : ''}
            onChange={(e) =>
              updateResource(resource.resource_id, {
                data: e.currentTarget.value
                  .split(/\r?\n/g)
                  .map((value) => value.trim())
                  .filter(Boolean),
              })
            }
          />
        )
      }
      return (
        <TextInput
          label="Data"
          value={typeof resource.data === 'string' ? resource.data : ''}
          onChange={(e) => updateResource(resource.resource_id, { data: e.currentTarget.value })}
        />
      )
    }

    return (
      <Stack gap="sm">
        <Text size="sm" c="dimmed">
          Configure a specific registry value using canonical Windows registry fields.
        </Text>
        <TextInput
          label="Resource ID"
          value={resource.resource_id}
          onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
        />
        <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm">
          <Select
            label="Hive"
            data={[
              { value: 'HKLM', label: 'HKLM' },
              { value: 'HKCU', label: 'HKCU' },
              { value: 'HKCR', label: 'HKCR' },
              { value: 'HKU', label: 'HKU' },
              { value: 'HKCC', label: 'HKCC' },
            ]}
            value={resource.hive || 'HKLM'}
            onChange={(value) => updateResource(resource.resource_id, { hive: value || 'HKLM' })}
            searchable
          />
          <Select
            label="Value type"
            data={[
              { value: 'String', label: 'String' },
              { value: 'ExpandString', label: 'ExpandString' },
              { value: 'MultiString', label: 'MultiString' },
              { value: 'Binary', label: 'Binary' },
              { value: 'DWord', label: 'DWord' },
              { value: 'QWord', label: 'QWord' },
            ]}
            value={valueType}
            onChange={(value) =>
              updateResource(resource.resource_id, {
                value_type: (value as WindowsRegistryValueResource['value_type']) || 'DWord',
              })
            }
          />
        </SimpleGrid>
        <TextInput
          label="Key path"
          placeholder="SOFTWARE\\Vendor\\Product"
          value={resource.key_path || ''}
          onChange={(e) => updateResource(resource.resource_id, { key_path: e.currentTarget.value })}
        />
        <TextInput
          label="Value name"
          value={resource.value_name || ''}
          onChange={(e) => updateResource(resource.resource_id, { value_name: e.currentTarget.value })}
        />
        {renderDataField()}
        <Select
          label="Ensure"
          data={[
            { value: 'present', label: 'present' },
            { value: 'absent', label: 'absent' },
          ]}
          value={resource.ensure || 'present'}
          onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
        />
      </Stack>
    )
  }

  const renderWindowsRegistryKey = (resource: WindowsRegistryKeyResource) => (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        Ensure a registry key exists or is absent.
      </Text>
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <Select
        label="Hive"
        data={[
          { value: 'HKLM', label: 'HKLM' },
          { value: 'HKCU', label: 'HKCU' },
          { value: 'HKCR', label: 'HKCR' },
          { value: 'HKU', label: 'HKU' },
          { value: 'HKCC', label: 'HKCC' },
        ]}
        value={resource.hive || 'HKLM'}
        onChange={(value) => updateResource(resource.resource_id, { hive: value || 'HKLM' })}
        searchable
      />
      <TextInput
        label="Key path"
        placeholder="SOFTWARE\\Vendor\\Product"
        value={resource.key_path || ''}
        onChange={(e) => updateResource(resource.resource_id, { key_path: e.currentTarget.value })}
      />
      <Select
        label="Ensure"
        data={[
          { value: 'present', label: 'present' },
          { value: 'absent', label: 'absent' },
        ]}
        value={resource.ensure || 'present'}
        onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
      />
    </Stack>
  )

  const renderSoftwareLibraryItem = (resource: SoftwareLibraryResource) => {
    const targetId = resource.resource_id || resource.id
    const selectedLibraryItem = libraryById.get(resource.id)
    const libraryChoices = combinedLibrary
      .map((item) => ({
        value: item.id,
        label: `${item.name}${item.source ? ` (${item.source})` : ''}`,
      }))
      .sort((a, b) => a.label.localeCompare(b.label))

    return (
      <Stack gap="sm">
        <Select
          label="Library item"
          searchable
          placeholder="Select library item"
          data={libraryChoices}
          value={resource.id}
          onChange={(value) => {
            if (!value) return
            updateResource(targetId, { id: value })
          }}
        />
        <Group gap={6} wrap="nowrap">
          <Tooltip label={resource.id} withArrow>
            <Text
              size="xs"
              c="dimmed"
              style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace' }}
            >
              Reference ID: {shortId(resource.id)}
            </Text>
          </Tooltip>
          <Tooltip label="Copy reference ID" withArrow>
            <ActionIcon
              variant="subtle"
              size="xs"
              onClick={() => navigator.clipboard?.writeText(resource.id)}
              aria-label="Copy reference ID"
            >
              <IconCopy size={12} />
            </ActionIcon>
          </Tooltip>
        </Group>
        {selectedLibraryItem?.winget_id ? (
          <Text size="sm" c="dimmed">
            Package: {selectedLibraryItem.winget_id}
          </Text>
        ) : null}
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
        <TextInput
          label="Resource key (advanced)"
          value={resource.resource_id || ''}
          placeholder="Auto-generated if left blank"
          onChange={(e) => updateResource(targetId, { resource_id: e.currentTarget.value })}
        />
      </Stack>
    )
  }

  const renderFirewallProfile = (resource: WindowsFirewallProfileResource) => (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        Controls whether Windows Firewall is enabled for a selected network profile.
      </Text>
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <Select
        label="Profile"
        data={[
          { value: 'domain', label: 'Domain' },
          { value: 'private', label: 'Private' },
          { value: 'public', label: 'Public' },
          { value: 'any', label: 'Any' },
        ]}
        value={resource.profile || 'domain'}
        onChange={(value) =>
          updateResource(resource.resource_id, {
            profile: (value as WindowsFirewallProfileResource['profile']) || 'domain',
          })
        }
      />
      <Switch
        label="Enabled"
        checked={resource.enabled ?? true}
        onChange={(e) => updateResource(resource.resource_id, { enabled: e.currentTarget.checked })}
      />
      <Select
        label="Ensure"
        data={[{ value: 'present', label: 'present' }, { value: 'absent', label: 'absent' }]}
        value={resource.ensure || 'present'}
        onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
      />
    </Stack>
  )

  const renderWindowsFirewallRule = (resource: WindowsFirewallRuleResource) => (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        Define an explicit Windows Firewall rule by display name with optional protocol/port constraints.
      </Text>
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <TextInput
        label="Rule name"
        placeholder="e.g. Baseliner Allow 443"
        value={resource.rule_name || ''}
        onChange={(e) => updateResource(resource.resource_id, { rule_name: e.currentTarget.value })}
      />
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm">
        <Select
          label="Direction"
          data={[
            { value: 'inbound', label: 'inbound' },
            { value: 'outbound', label: 'outbound' },
          ]}
          value={resource.direction || 'inbound'}
          onChange={(value) =>
            updateResource(resource.resource_id, {
              direction: (value as WindowsFirewallRuleResource['direction']) || 'inbound',
            })
          }
        />
        <Select
          label="Action"
          data={[
            { value: 'allow', label: 'allow' },
            { value: 'block', label: 'block' },
          ]}
          value={resource.action || 'allow'}
          onChange={(value) =>
            updateResource(resource.resource_id, {
              action: (value as WindowsFirewallRuleResource['action']) || 'allow',
            })
          }
        />
      </SimpleGrid>
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm">
        <Select
          label="Protocol"
          data={[
            { value: 'tcp', label: 'tcp' },
            { value: 'udp', label: 'udp' },
            { value: 'any', label: 'any' },
          ]}
          value={resource.protocol || 'tcp'}
          onChange={(value) =>
            updateResource(resource.resource_id, {
              protocol: (value as WindowsFirewallRuleResource['protocol']) || 'tcp',
            })
          }
        />
        <TextInput
          label="Local port"
          placeholder="e.g. 443"
          value={resource.local_port || ''}
          onChange={(e) => updateResource(resource.resource_id, { local_port: e.currentTarget.value })}
        />
      </SimpleGrid>
      <Select
        label="Profile"
        data={[
          { value: 'domain', label: 'domain' },
          { value: 'private', label: 'private' },
          { value: 'public', label: 'public' },
          { value: 'any', label: 'any' },
        ]}
        value={resource.profile || 'domain'}
        onChange={(value) =>
          updateResource(resource.resource_id, {
            profile: (value as WindowsFirewallRuleResource['profile']) || 'domain',
          })
        }
      />
      <Switch
        label="Enabled"
        checked={resource.enabled ?? true}
        onChange={(e) => updateResource(resource.resource_id, { enabled: e.currentTarget.checked })}
      />
      <Select
        label="Ensure"
        data={[
          { value: 'present', label: 'present' },
          { value: 'absent', label: 'absent' },
        ]}
        value={resource.ensure || 'present'}
        onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
      />
    </Stack>
  )

  const renderWindowsService = (resource: WindowsServiceResource) => (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        Ensures a Windows service exists with the desired startup mode and runtime state.
      </Text>
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <TextInput
        label="Service name"
        placeholder="e.g. wuauserv"
        value={resource.service_name || ''}
        onChange={(e) => updateResource(resource.resource_id, { service_name: e.currentTarget.value })}
      />
      <Select
        label="Startup type"
        data={[
          { value: 'auto', label: 'auto' },
          { value: 'manual', label: 'manual' },
          { value: 'disabled', label: 'disabled' },
        ]}
        value={resource.startup_type || 'auto'}
        onChange={(value) =>
          updateResource(resource.resource_id, {
            startup_type: (value as WindowsServiceResource['startup_type']) || 'auto',
          })
        }
      />
      <Select
        label="Desired state"
        data={[
          { value: 'running', label: 'running' },
          { value: 'stopped', label: 'stopped' },
        ]}
        value={resource.state || 'running'}
        onChange={(value) =>
          updateResource(resource.resource_id, {
            state: (value as WindowsServiceResource['state']) || 'running',
          })
        }
      />
      <Select
        label="Ensure"
        data={[{ value: 'present', label: 'present' }, { value: 'absent', label: 'absent' }]}
        value={resource.ensure || 'present'}
        onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
      />
    </Stack>
  )

  const renderWindowsDefenderPreference = (resource: WindowsDefenderPreferenceResource) => (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        Enforces a specific Defender preference setting/value (for example real-time monitoring).
      </Text>
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <TextInput
        label="Setting name"
        placeholder="e.g. DisableRealtimeMonitoring"
        value={resource.setting_name || ''}
        onChange={(e) => updateResource(resource.resource_id, { setting_name: e.currentTarget.value })}
      />
      <Select
        label="Value type"
        data={[
          { value: 'boolean', label: 'Boolean' },
          { value: 'number', label: 'Number' },
          { value: 'string', label: 'String' },
        ]}
        value={typeof resource.value === 'boolean' ? 'boolean' : typeof resource.value === 'number' ? 'number' : 'string'}
        onChange={(value) => {
          if (value === 'number') {
            updateResource(resource.resource_id, { value: 0 })
            return
          }
          if (value === 'string') {
            updateResource(resource.resource_id, { value: '' })
            return
          }
          updateResource(resource.resource_id, { value: false })
        }}
      />
      {typeof resource.value === 'boolean' ? (
        <Switch
          label="Value"
          checked={resource.value}
          onChange={(e) => updateResource(resource.resource_id, { value: e.currentTarget.checked })}
        />
      ) : typeof resource.value === 'number' ? (
        <NumberInput
          label="Value"
          value={resource.value}
          onChange={(value) => updateResource(resource.resource_id, { value: Number(value) || 0 })}
        />
      ) : (
        <TextInput
          label="Value"
          value={String(resource.value ?? '')}
          onChange={(e) => updateResource(resource.resource_id, { value: e.currentTarget.value })}
        />
      )}
      <Select
        label="Ensure"
        data={[{ value: 'present', label: 'present' }, { value: 'absent', label: 'absent' }]}
        value={resource.ensure || 'present'}
        onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
      />
    </Stack>
  )

  const renderWindowsFeature = (resource: WindowsFeatureResource) => (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        Manage an optional Windows feature (present or absent).
      </Text>
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <TextInput
        label="Feature name"
        placeholder="e.g. SMB1Protocol"
        value={resource.feature_name || ''}
        onChange={(e) => updateResource(resource.resource_id, { feature_name: e.currentTarget.value })}
      />
      <Select
        label="Ensure"
        data={[
          { value: 'present', label: 'present' },
          { value: 'absent', label: 'absent' },
        ]}
        value={resource.ensure || 'present'}
        onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
      />
    </Stack>
  )

  const renderWindowsBitLockerVolume = (resource: WindowsBitLockerVolumeResource) => (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        Enforce BitLocker state and minimum encryption level for a drive volume.
      </Text>
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <TextInput
        label="Mount point"
        placeholder="e.g. C:"
        value={resource.mount_point || ''}
        onChange={(e) => updateResource(resource.resource_id, { mount_point: e.currentTarget.value })}
      />
      <Select
        label="Protection status"
        data={[
          { value: 'on', label: 'on' },
          { value: 'off', label: 'off' },
        ]}
        value={resource.protection_status || 'on'}
        onChange={(value) =>
          updateResource(resource.resource_id, {
            protection_status: (value as WindowsBitLockerVolumeResource['protection_status']) || 'on',
          })
        }
      />
      <NumberInput
        label="Minimum encryption percentage"
        min={0}
        max={100}
        value={resource.min_encryption_percentage ?? 95}
        onChange={(value) =>
          updateResource(resource.resource_id, { min_encryption_percentage: Number(value) || 0 })
        }
      />
      <Select
        label="Ensure"
        data={[
          { value: 'present', label: 'present' },
          { value: 'absent', label: 'absent' },
        ]}
        value={resource.ensure || 'present'}
        onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
      />
    </Stack>
  )

  const renderWindowsLocalUser = (resource: WindowsLocalUserResource) => (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        Ensure a local user account and optional group memberships.
      </Text>
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <TextInput
        label="Username"
        value={resource.username || ''}
        onChange={(e) => updateResource(resource.resource_id, { username: e.currentTarget.value })}
      />
      <Textarea
        label="Groups"
        description="One local group per line"
        minRows={3}
        value={(resource.groups || []).join('\n')}
        onChange={(e) =>
          updateResource(resource.resource_id, {
            groups: e.currentTarget.value
              .split(/\r?\n/g)
              .map((value) => value.trim())
              .filter(Boolean),
          })
        }
      />
      <Select
        label="Ensure"
        data={[
          { value: 'present', label: 'present' },
          { value: 'absent', label: 'absent' },
        ]}
        value={resource.ensure || 'present'}
        onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
      />
    </Stack>
  )

  const renderWindowsLocalGroup = (resource: WindowsLocalGroupResource) => (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        Ensure a local group exists with an optional description.
      </Text>
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <TextInput
        label="Group name"
        value={resource.group_name || ''}
        onChange={(e) => updateResource(resource.resource_id, { group_name: e.currentTarget.value })}
      />
      <TextInput
        label="Description"
        value={resource.description || ''}
        onChange={(e) => updateResource(resource.resource_id, { description: e.currentTarget.value })}
      />
      <Select
        label="Ensure"
        data={[
          { value: 'present', label: 'present' },
          { value: 'absent', label: 'absent' },
        ]}
        value={resource.ensure || 'present'}
        onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
      />
    </Stack>
  )

  const renderWindowsLocalGroupMember = (resource: WindowsLocalGroupMemberResource) => (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        Ensure a principal is present in or removed from a local group.
      </Text>
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <TextInput
        label="Group name"
        value={resource.group_name || ''}
        onChange={(e) => updateResource(resource.resource_id, { group_name: e.currentTarget.value })}
      />
      <TextInput
        label="Member name"
        placeholder="e.g. BUILTIN\\Users"
        value={resource.member_name || ''}
        onChange={(e) => updateResource(resource.resource_id, { member_name: e.currentTarget.value })}
      />
      <Select
        label="Ensure"
        data={[
          { value: 'present', label: 'present' },
          { value: 'absent', label: 'absent' },
        ]}
        value={resource.ensure || 'present'}
        onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
      />
    </Stack>
  )

  const renderWindowsAuditPolicy = (resource: WindowsAuditPolicyResource) => (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        Configures Windows Advanced Audit Policy for a subcategory to produce compliance evidence.
      </Text>
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <TextInput
        label="Audit subcategory"
        placeholder="e.g. Logon"
        value={resource.subcategory || ''}
        onChange={(e) => updateResource(resource.resource_id, { subcategory: e.currentTarget.value })}
      />
      <Select
        label="Audit setting"
        data={[
          { value: 'success', label: 'success' },
          { value: 'failure', label: 'failure' },
          { value: 'success_and_failure', label: 'success_and_failure' },
          { value: 'no_auditing', label: 'no_auditing' },
        ]}
        value={resource.setting || 'success_and_failure'}
        onChange={(value) =>
          updateResource(resource.resource_id, {
            setting: (value as WindowsAuditPolicyResource['setting']) || 'success_and_failure',
          })
        }
      />
      <Select
        label="Ensure"
        data={[{ value: 'present', label: 'present' }, { value: 'absent', label: 'absent' }]}
        value={resource.ensure || 'present'}
        onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
      />
    </Stack>
  )

  const renderUserRightsAssignment = (resource: WindowsUserRightsAssignmentResource) => (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        Grants or removes a Windows user right assignment for selected principals.
      </Text>
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <TextInput
        label="Right name"
        placeholder="e.g. SeDenyRemoteInteractiveLogonRight"
        value={resource.right_name || ''}
        onChange={(e) => updateResource(resource.resource_id, { right_name: e.currentTarget.value })}
      />
      <Textarea
        label="Principals"
        description="One principal per line (e.g. Guest, BUILTIN\\Users)"
        minRows={4}
        value={(resource.principals || []).join('\n')}
        onChange={(e) =>
          updateResource(resource.resource_id, {
            principals: e.currentTarget.value
              .split(/\r?\n/g)
              .map((v) => v.trim())
              .filter(Boolean),
          })
        }
      />
      <Select
        label="Ensure"
        data={[{ value: 'present', label: 'present' }, { value: 'absent', label: 'absent' }]}
        value={resource.ensure || 'present'}
        onChange={(value) => updateResource(resource.resource_id, { ensure: (value as any) || 'present' })}
      />
    </Stack>
  )

  const renderAgentSettings = (resource: AgentSettingsResource) => (
    <Stack>
      <TextInput
        label="Resource ID"
        value={resource.resource_id}
        onChange={(e) => updateResource(resource.resource_id, { resource_id: e.currentTarget.value })}
      />
      <Text size="sm" c="dimmed">
        These settings override local agent runtime defaults for devices targeted by this policy.
      </Text>
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm">
        <NumberInput
          label="Policy poll interval (seconds)"
          min={1}
          max={86400}
          value={resource.settings?.poll_interval_seconds ?? 900}
          onChange={(value) =>
            updateResource(resource.resource_id, {
              settings: {
                ...(resource.settings || {}),
                poll_interval_seconds: Number(value) || 900,
              },
            })
          }
        />
        <NumberInput
          label="Heartbeat interval (seconds)"
          min={0}
          max={86400}
          value={resource.settings?.heartbeat_interval_seconds ?? 0}
          onChange={(value) =>
            updateResource(resource.resource_id, {
              settings: {
                ...(resource.settings || {}),
                heartbeat_interval_seconds: Number(value) || 0,
              },
            })
          }
        />
        <NumberInput
          label="Command poll interval (seconds)"
          min={1}
          max={3600}
          value={resource.settings?.command_poll_interval_seconds ?? 10}
          onChange={(value) =>
            updateResource(resource.resource_id, {
              settings: {
                ...(resource.settings || {}),
                command_poll_interval_seconds: Number(value) || 10,
              },
            })
          }
        />
        <NumberInput
          label="Jitter (seconds)"
          min={0}
          max={300}
          value={resource.settings?.jitter_seconds ?? 0}
          onChange={(value) =>
            updateResource(resource.resource_id, {
              settings: {
                ...(resource.settings || {}),
                jitter_seconds: Number(value) || 0,
              },
            })
          }
        />
        <NumberInput
          label="Burst repoll limit"
          min={0}
          max={20}
          value={resource.settings?.command_burst_repoll_limit ?? 2}
          onChange={(value) =>
            updateResource(resource.resource_id, {
              settings: {
                ...(resource.settings || {}),
                command_burst_repoll_limit: Number(value) || 0,
              },
            })
          }
        />
        <NumberInput
          label="Burst repoll delay (seconds)"
          min={0}
          max={120}
          value={resource.settings?.command_burst_repoll_delay_seconds ?? 1}
          onChange={(value) =>
            updateResource(resource.resource_id, {
              settings: {
                ...(resource.settings || {}),
                command_burst_repoll_delay_seconds: Number(value) || 0,
              },
            })
          }
        />
        <NumberInput
          label="Full drift sweep interval (seconds)"
          min={300}
          max={2592000}
          value={resource.settings?.drift_sweep_interval_seconds ?? 86400}
          onChange={(value) =>
            updateResource(resource.resource_id, {
              settings: {
                ...(resource.settings || {}),
                drift_sweep_interval_seconds: Number(value) || 86400,
              },
            })
          }
        />
        <NumberInput
          label="Queue warning depth"
          min={1}
          max={50000}
          value={resource.settings?.queue_warn_depth ?? 100}
          onChange={(value) =>
            updateResource(resource.resource_id, {
              settings: {
                ...(resource.settings || {}),
                queue_warn_depth: Number(value) || 100,
              },
            })
          }
        />
        <NumberInput
          label="Queue warning oldest age (seconds)"
          min={60}
          max={604800}
          value={resource.settings?.queue_warn_oldest_seconds ?? 7200}
          onChange={(value) =>
            updateResource(resource.resource_id, {
              settings: {
                ...(resource.settings || {}),
                queue_warn_oldest_seconds: Number(value) || 7200,
              },
            })
          }
        />
      </SimpleGrid>
      <Switch
        label="Allow remote script execution commands (run_library_script)"
        checked={!!resource.settings?.allow_run_library_script_commands}
        onChange={(e) =>
          updateResource(resource.resource_id, {
            settings: {
              ...(resource.settings || {}),
              allow_run_library_script_commands: e.currentTarget.checked,
            },
          })
        }
      />
    </Stack>
  )

  const resourceSubtitle = (resource: PolicyResource) => {
    if (resource.type === 'winget.package') {
      const bits = [resource.package_id || 'Package ID not set', resource.ensure || 'present']
      if (resource.version) bits.push(`v${resource.version}`)
      return bits.join(' • ')
    }
    if (resource.type === 'registry.dword') {
      const pathLabel = [resource.path, resource.name].filter(Boolean).join('\\') || 'Registry entry'
      return [pathLabel, resource.ensure || 'present'].join(' • ')
    }
    if (resource.type === 'windows.registry.value') {
      const keyLabel = [resource.hive, resource.key_path, resource.value_name]
        .filter(Boolean)
        .join('\\') || 'Registry value'
      return [keyLabel, resource.value_type || 'DWord', resource.ensure || 'present'].join(' • ')
    }
    if (resource.type === 'windows.registry.key') {
      const keyLabel = [resource.hive, resource.key_path].filter(Boolean).join('\\') || 'Registry key'
      return [keyLabel, resource.ensure || 'present'].join(' • ')
    }
    if (resource.type === 'windows.firewall.rule') {
      return [
        resource.rule_name || 'Rule name not set',
        resource.direction || 'inbound',
        resource.action || 'allow',
        resource.ensure || 'present',
      ].join(' • ')
    }
    if (resource.type === 'windows.firewall.profile') {
      return [resource.profile || 'profile', resource.enabled ? 'enabled' : 'disabled', resource.ensure || 'present'].join(' • ')
    }
    if (resource.type === 'windows.service') {
      return [
        resource.service_name || 'Service name not set',
        resource.startup_type || 'auto',
        resource.state || 'running',
        resource.ensure || 'present',
      ].join(' • ')
    }
    if (resource.type === 'windows.feature') {
      return [resource.feature_name || 'Feature name not set', resource.ensure || 'present'].join(' • ')
    }
    if (resource.type === 'windows.bitlocker.volume') {
      return [
        resource.mount_point || 'Mount point not set',
        resource.protection_status || 'on',
        `${resource.min_encryption_percentage ?? 95}%`,
        resource.ensure || 'present',
      ].join(' • ')
    }
    if (resource.type === 'windows.defender.preference') {
      const value = typeof resource.value === 'string' ? resource.value : String(resource.value)
      return [resource.setting_name || 'Setting not set', value, resource.ensure || 'present'].join(' • ')
    }
    if (resource.type === 'windows.audit_policy') {
      return [resource.subcategory || 'Subcategory not set', resource.setting || 'setting', resource.ensure || 'present'].join(' • ')
    }
    if (resource.type === 'windows.local_user') {
      return [
        resource.username || 'Username not set',
        `${(resource.groups || []).length} groups`,
        resource.ensure || 'present',
      ].join(' • ')
    }
    if (resource.type === 'windows.local_group') {
      return [resource.group_name || 'Group name not set', resource.ensure || 'present'].join(' • ')
    }
    if (resource.type === 'windows.local_group_member') {
      return [
        resource.group_name || 'Group not set',
        resource.member_name || 'Member not set',
        resource.ensure || 'present',
      ].join(' • ')
    }
    if (resource.type === 'windows.user_rights_assignment') {
      const principalCount = (resource.principals || []).length
      return [resource.right_name || 'Right not set', `${principalCount} principal${principalCount === 1 ? '' : 's'}`, resource.ensure || 'present'].join(' • ')
    }
    if (resource.type === 'software.library_item') {
      const item = libraryById.get(resource.id)
      const bits = [item?.name || resource.id]
      if (resource.ensure) bits.push(resource.ensure)
      if (resource.version) bits.push(`v${resource.version}`)
      return bits.join(' • ')
    }
    if (resource.type === 'baseliner.agent.settings') {
      const settings = resource.settings || {}
      return [
        `poll ${settings.poll_interval_seconds ?? 900}s`,
        `cmd ${settings.command_poll_interval_seconds ?? 10}s`,
        `sweep ${settings.drift_sweep_interval_seconds ?? 86400}s`,
        settings.allow_run_library_script_commands ? 'scripts enabled' : 'scripts blocked',
      ].join(' • ')
    }
    return resource.name || resource.resource_id || 'PowerShell script'
  }

  const resourceControlCount = (resource: any): number => {
    const controls = (resource as any)?.controls
    return Array.isArray(controls) ? controls.length : 0
  }

  const renderResourceDetails = (resource: PolicyResource) => {
    if (resource.type === 'winget.package') return renderWinget(resource)
    if (resource.type === 'registry.dword') return renderLegacyRegistryDword(resource)
    if (resource.type === 'windows.registry.value') return renderWindowsRegistryValue(resource)
    if (resource.type === 'windows.registry.key') return renderWindowsRegistryKey(resource)
    if (resource.type === 'windows.firewall.rule') return renderWindowsFirewallRule(resource)
    if (resource.type === 'windows.firewall.profile') return renderFirewallProfile(resource)
    if (resource.type === 'windows.service') return renderWindowsService(resource)
    if (resource.type === 'windows.defender.preference')
      return renderWindowsDefenderPreference(resource)
    if (resource.type === 'windows.feature') return renderWindowsFeature(resource)
    if (resource.type === 'windows.bitlocker.volume') return renderWindowsBitLockerVolume(resource)
    if (resource.type === 'windows.audit_policy') return renderWindowsAuditPolicy(resource)
    if (resource.type === 'windows.local_user') return renderWindowsLocalUser(resource)
    if (resource.type === 'windows.local_group') return renderWindowsLocalGroup(resource)
    if (resource.type === 'windows.local_group_member') return renderWindowsLocalGroupMember(resource)
    if (resource.type === 'windows.user_rights_assignment')
      return renderUserRightsAssignment(resource)
    if (resource.type === 'software.library_item') return renderSoftwareLibraryItem(resource)
    if (resource.type === 'baseliner.agent.settings') return renderAgentSettings(resource)
    return renderScript(resource)
  }

  const filteredResources = (() => {
    const filterValue = resourceFilter.trim().toLowerCase()
    if (!filterValue) {
      return resources.map((resource, index) => ({ resource, index }))
    }
    return resources
      .map((resource, index) => ({ resource, index }))
      .filter(({ resource }) => {
        const type = String(resource.type || '').toLowerCase()
        const id = String(resource.resource_id || '').toLowerCase()
        const subtitle = resourceSubtitle(resource as any).toLowerCase()
        return type.includes(filterValue) || id.includes(filterValue) || subtitle.includes(filterValue)
      })
  })()

  const policyOpsResources = useMemo(
    () => policyOperationsQuery.data?.resources || [],
    [policyOperationsQuery.data]
  )

  useEffect(() => {
    if (policyOpsResources.length === 0) {
      setSelectedOpsResourceKey(null)
      return
    }
    if (!selectedOpsResourceKey || !policyOpsResources.some((r) => r.resource_key === selectedOpsResourceKey)) {
      setSelectedOpsResourceKey(policyOpsResources[0]?.resource_key || null)
    }
  }, [policyOpsResources, selectedOpsResourceKey])

  const selectedOpsResource: PolicyOperationsResourceSummary | null = useMemo(
    () => policyOpsResources.find((resource) => resource.resource_key === selectedOpsResourceKey) || null,
    [policyOpsResources, selectedOpsResourceKey]
  )

  const softwareOpsDisplayNameById = useMemo(() => {
    const map = new Map<string, string>()
    resources.forEach((resource) => {
      if ((resource as any)?.type !== 'software.library_item') return
      const softwareResource = resource as SoftwareLibraryResource
      const libraryName = libraryById.get(softwareResource.id)?.name || softwareResource.id
      if (softwareResource.id) map.set(softwareResource.id, libraryName)
      if (softwareResource.resource_id) map.set(softwareResource.resource_id, libraryName)
    })
    return map
  }, [resources, libraryById])

  const policyOpsResourceTitle = (resource: PolicyOperationsResourceSummary): string => {
    if (resource.display_name) return resource.display_name
    if (resource.resource_type === 'software.library_item') {
      const keyId = String(resource.resource_key || '').split(':')[1] || ''
      return (
        softwareOpsDisplayNameById.get(resource.resource_id) ||
        softwareOpsDisplayNameById.get(keyId) ||
        resource.resource_id
      )
    }
    return resource.resource_id
  }

  useEffect(() => {
    const rule: PolicyOperationsRuleSummary | null | undefined = selectedOpsResource?.rule
    if (!selectedOpsResource) {
      setOpsRuleEnabled(true)
      setOpsActions([])
      setOpsActionsError(null)
      return
    }
    setOpsRuleEnabled(rule?.enabled ?? true)
    setOpsActions(defaultOpsActions(rule))
    setOpsActionsError(null)
  }, [selectedOpsResource])

  const opsRunsQuery = useQuery({
    queryKey: ['policy-operations-runs', selectedOpsResource?.resource_key, opsRunStatusFilter],
    enabled: !!selectedOpsResource,
    queryFn: () =>
      api.listRemediationPlaybookRuns({
        resource_type: selectedOpsResource?.resource_type,
        resource_id: selectedOpsResource?.resource_id,
        status: opsRunStatusFilter === 'all' ? undefined : opsRunStatusFilter,
        limit: 20,
        offset: 0,
      }),
    refetchInterval: (query) => {
      const rows = (query.state.data as RemediationPlaybookRunOut[] | undefined) || []
      return rows.some((row) => ['queued', 'running'].includes(String(row.status || '').toLowerCase()))
        ? 5000
        : false
    },
  })

  const saveOpsRule = useMutation({
    mutationFn: async () => {
      if (!policyId || !selectedOpsResource) throw new Error('Select a resource first')
      const parsedActions = [...opsActions]
      setOpsActionsError(null)
      return api.upsertPolicyOperationsRule(policyId, selectedOpsResource.resource_key, {
        enabled: opsRuleEnabled,
        actions: parsedActions,
      })
    },
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['policy-operations', policyId] })
      setStatusMessage('Remediation rule updated')
    },
    onError: (error: any) => {
      setOpsActionsError(String(error?.message || error))
      setStatusMessage(String(error?.message || error))
    },
  })

  const playbookAction = useMutation({
    mutationFn: async (args: { playbookRunId: string; action: 'retry' | 'resume' | 'cancel' }) => {
      if (args.action === 'retry') {
        return api.retryRemediationPlaybookRun(args.playbookRunId)
      }
      if (args.action === 'resume') {
        return api.resumeRemediationPlaybookRun(args.playbookRunId)
      }
      return api.cancelRemediationPlaybookRun(args.playbookRunId)
    },
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['policy-operations-runs'] })
      await qc.invalidateQueries({ queryKey: ['policy-operations', policyId] })
      setStatusMessage('Remediation run action submitted')
    },
    onError: (error: any) => {
      setStatusMessage(String(error?.message || error))
    },
  })

  if (!isNew && q.isLoading) return <Text>Loading…</Text>
  if (!isNew && q.isError) return <Text>{JSON.stringify(q.error)}</Text>

  const jsonErrorDetails = (() => {
    const parsed = parseJsonErrorDetails(jsonError)
    if (parsed.line || !jsonError || parsed.column == null) return parsed
    const fromSource = lineColumnFromPosition(documentText, parsed.column - 1)
    return {
      line: fromSource.line,
      column: fromSource.column,
    }
  })()

  const formatJson = () => {
    try {
      const parsed = JSON.parse(documentText || '{}') as PolicyDocument
      const normalized = {
        ...parsed,
        resources: normalizeResources(Array.isArray(parsed.resources) ? parsed.resources : [])
      }
      setDocumentValue(normalized)
      setDocumentText(pretty(normalized))
      setJsonError(null)
    } catch (e: any) {
      setJsonError(e?.message || 'Invalid JSON')
    }
  }

  const revertToLastValid = () => {
    setDocumentText(pretty(documentValue))
    setJsonError(null)
  }

  const applyBuilderStateToJson = () => {
    setDocumentText(pretty(documentValue))
    setJsonError(null)
  }

  return (
    <Stack gap="md">
      <Paper withBorder p="lg" radius="lg">
        <Group justify="space-between" align="flex-start" wrap="wrap">
          <Stack gap={4}>
            <Title order={2} m={0} fz={18} c="gray.9">{isNew ? 'New policy' : 'Edit policy'}</Title>
            <Text size="sm" c="dimmed">
              Build resources, assign targets, and verify JSON for this baseline.
            </Text>
          </Stack>
          {!isNew ? (
            <Badge variant="light" color={isActive ? 'green' : 'gray'}>
              {isActive ? 'Active policy' : 'Inactive policy'}
            </Badge>
          ) : null}
        </Group>
      </Paper>

      <Stack gap="md" pb={90}>
        <Paper
          withBorder
          p="sm"
          radius="md"
          style={{
            position: 'sticky',
            top: 8,
            zIndex: 20,
            background: 'var(--mantine-color-body)'
          }}
        >
          <Group justify="space-between" align="center" wrap="wrap">
            <Group gap="xs" wrap="wrap">
              <Badge color={hasUnsavedChanges ? 'yellow' : 'teal'} variant="light">
                {hasUnsavedChanges ? 'Unsaved changes' : 'All changes saved'}
              </Badge>
              {status ? (
                <Text size="sm" c={status.toLowerCase().includes('error') ? 'red' : 'dimmed'}>
                  {status}
                </Text>
              ) : null}
            </Group>
            <Group>
              <Button variant="light" onClick={() => setIsMetaCollapsed((v) => !v)}>
                {isMetaCollapsed ? 'Show details' : 'Hide details'}
              </Button>
              <Button variant="default" onClick={() => nav('/policies')}>
                Back
              </Button>
              <Button disabled={m.isPending || !parsedDoc.ok || !hasUnsavedChanges} onClick={() => m.mutate()}>
                {m.isPending ? 'Saving…' : 'Save policy'}
              </Button>
            </Group>
          </Group>
        </Paper>

        <Collapse in={!isMetaCollapsed}>
          <Paper withBorder p="md" radius="md">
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
          </Paper>
        </Collapse>

        <Tabs
          value={activeTab}
          onChange={(value) => {
            if (!value) return
            if (activeTab === 'json' && value !== 'json' && jsonError) {
              const confirmed = window.confirm(
                'JSON is currently invalid. Leave JSON tab and keep using the last valid builder state?'
              )
              if (!confirmed) return
            }
            setActiveTab(value)
          }}
        >
          <Tabs.List>
            <Tabs.Tab value="builder">Builder</Tabs.Tab>
            <Tabs.Tab value="operations">Operations</Tabs.Tab>
            <Tabs.Tab value="targets">Targets</Tabs.Tab>
            <Tabs.Tab value="json">JSON</Tabs.Tab>
          </Tabs.List>

          <Tabs.Panel value="builder" pt="md">
            <Stack gap="md">
              <Paper withBorder p="md" radius="md">
                <Group justify="space-between" align="center" wrap="wrap">
                  <Stack gap={2}>
                    <Text fw={600}>Composition workspace</Text>
                    <Text size="sm" c="dimmed">
                      Build resources here, then configure each item in the details panel.
                    </Text>
                  </Stack>
                  <Group gap="xs">
                    <Button onClick={() => setLibraryPickerOpen(true)}>Add item</Button>
                  </Group>
                </Group>
              </Paper>

              {jsonError ? (
                <Text c="red" size="sm">
                  JSON out of sync / invalid. Builder is using the last valid document.
                </Text>
              ) : null}

              <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
                <Box style={{ minWidth: 0, maxHeight: '70vh', overflowY: 'auto' }}>
                  <Paper withBorder p="md" radius="md">
                    <Stack gap="sm">
                      <Group justify="space-between" align="center">
                        <Title order={4}>Composition</Title>
                        <Badge variant="light">{resources.length} item{resources.length === 1 ? '' : 's'}</Badge>
                      </Group>
                      <Text size="sm" c="dimmed">
                        {targetsSummary.total
                          ? `Targets: ${targetsSummary.devices} devices • ${targetsSummary.groups} groups • ${targetsSummary.tags} tags`
                          : 'No targets assigned yet'}
                      </Text>
                      <TextInput
                        placeholder="Filter resources…"
                        value={resourceFilter}
                        onChange={(e) => setResourceFilter(e.currentTarget.value)}
                      />
                      {resources.length === 0 ? (
                        <Stack gap="xs">
                          <Text c="dimmed">No resources added yet. Use “Add item” above to start composing this policy.</Text>
                          <Group>
                            <Button size="xs" variant="outline" onClick={() => nav('/library?tab=software')}>
                              Manage library
                            </Button>
                          </Group>
                        </Stack>
                      ) : filteredResources.length === 0 ? (
                        <Text c="dimmed">No resources match that filter.</Text>
                      ) : (
                        <Stack gap="xs">
                          {filteredResources.map(({ resource, index }) => {
                            const resourceId = resource.resource_id || ''
                            const isSelected = resource.resource_id === selectedResourceId
                            return (
                              <Paper
                                key={resource.resource_id || String(index)}
                                withBorder
                                p="sm"
                                radius="md"
                                data-policy-resource-id={resource.resource_id || undefined}
                                onClick={() => {
                                  if (!resourceId) return
                                  setSelectedResourceId(resourceId)
                                }}
                                style={{
                                  cursor: 'pointer',
                                  borderColor: isSelected ? 'var(--mantine-color-olive-5)' : undefined,
                                  background: isSelected ? 'var(--mantine-color-olive-0)' : undefined,
                                }}
                              >
                                <Group justify="space-between" align="flex-start" wrap="nowrap">
                                  <Group align="flex-start" gap="sm" wrap="nowrap">
                                    <Badge variant="light">{index + 1}</Badge>
                                    <Stack gap={2}>
                                      <Text fw={500}>{displayResourceType(resource.type)}</Text>
                                      <Text size="sm" c="dimmed">
                                        {resourceSubtitle(resource)}
                                      </Text>
                                      {resourceControlCount(resource) > 0 ? (
                                        <Badge size="xs" variant="light" color="indigo">
                                          {resourceControlCount(resource)} control
                                          {resourceControlCount(resource) === 1 ? '' : 's'}
                                        </Badge>
                                      ) : null}
                                      <Text size="xs" c="dimmed">
                                        Targets: inherits policy targets
                                      </Text>
                                    </Stack>
                                  </Group>
                                  <Group gap="xs" wrap="nowrap">
                                    <ActionIcon
                                      variant="subtle"
                                      onClick={(e) => {
                                        e.stopPropagation()
                                        moveResource(index, index - 1)
                                      }}
                                      disabled={index === 0}
                                      aria-label="Move resource up"
                                    >
                                      <IconChevronUp size={16} />
                                    </ActionIcon>
                                    <ActionIcon
                                      variant="subtle"
                                      onClick={(e) => {
                                        e.stopPropagation()
                                        moveResource(index, index + 1)
                                      }}
                                      disabled={index === resources.length - 1}
                                      aria-label="Move resource down"
                                    >
                                      <IconChevronDown size={16} />
                                    </ActionIcon>
                                    <ActionIcon
                                      variant="subtle"
                                      onClick={(e) => {
                                        e.stopPropagation()
                                        if (!resourceId) return
                                        duplicateResource(resourceId)
                                      }}
                                      aria-label="Duplicate resource"
                                    >
                                      <IconCopy size={16} />
                                    </ActionIcon>
                                    <Button
                                      variant="subtle"
                                      color="red"
                                      size="xs"
                                      onClick={(e) => {
                                        e.stopPropagation()
                                        if (!resourceId) return
                                        removeResource(resourceId)
                                      }}
                                    >
                                      Remove
                                    </Button>
                                  </Group>
                                </Group>
                              </Paper>
                            )
                          })}
                        </Stack>
                      )}
                    </Stack>
                  </Paper>
                </Box>

                <Box style={{ minWidth: 0, display: 'flex', flexDirection: 'column' }}>
                  <Paper withBorder p="md" radius="md" style={{ flex: 1 }}>
                    <Stack gap="sm">
                      <Group justify="space-between" align="center">
                        <Title order={4}>
                          {selectedResource ? displayResourceType(selectedResource.type) : 'Item details'}
                        </Title>
                        <Group gap="xs">
                          {selectedResource ? (
                            <Text size="sm" c="dimmed">
                              {selectedResource.resource_id}
                            </Text>
                          ) : null}
                          {selectedResource && resourceControlCount(selectedResource) > 0 ? (
                            <Badge size="sm" variant="light" color="indigo">
                              {resourceControlCount(selectedResource)} mapped control
                              {resourceControlCount(selectedResource) === 1 ? '' : 's'}
                            </Badge>
                          ) : null}
                        </Group>
                      </Group>
                      {selectedResource ? (
                        renderResourceDetails(selectedResource)
                      ) : (
                        <Text c="dimmed">Select a resource to edit its details.</Text>
                      )}
                    </Stack>
                  </Paper>
                </Box>
              </SimpleGrid>
            </Stack>
          </Tabs.Panel>

          <Tabs.Panel value="operations" pt="md">
            <Stack gap="md">
              <Paper withBorder p="md" radius="md">
                <Group justify="space-between" align="flex-start" wrap="wrap">
                  <Stack gap={2}>
                    <Title order={4}>Policy operations</Title>
                    <Text size="sm" c="dimmed">
                      Manage auto-remediation action graphs and inspect remediation run history for resources in this policy.
                    </Text>
                  </Stack>
                  <Group gap="xs">
                    <Badge variant="light">
                      {policyOperationsQuery.data?.heuristic_threshold_count ?? 3} failures / {policyOperationsQuery.data?.heuristic_window_hours ?? 24}h
                    </Badge>
                    {policyOperationsQuery.data?.automation_suppressed ? (
                      <Badge color="orange" variant="light">
                        Remediation suppressed
                      </Badge>
                    ) : (
                      <Badge color="olive" variant="light">
                        Automation active
                      </Badge>
                    )}
                  </Group>
                </Group>
                {policyOperationsQuery.data?.automation_suppressed ? (
                  <Text size="sm" c="yellow" mt="xs">
                    Maintenance/audit window is active.
                    {policyOperationsQuery.data?.suppression_reason
                      ? ` Reason: ${policyOperationsQuery.data.suppression_reason}`
                      : ''}
                  </Text>
                ) : null}
              </Paper>

              {policyOperationsQuery.isLoading ? (
                <Group>
                  <Loader size="sm" />
                  <Text size="sm" c="dimmed">
                    Loading policy operations…
                  </Text>
                </Group>
              ) : policyOperationsQuery.isError ? (
                <Text size="sm" c="red">
                  {String((policyOperationsQuery.error as any)?.message || policyOperationsQuery.error)}
                </Text>
              ) : (
                <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
                  <Paper withBorder p="md" radius="md">
                    <Stack gap="sm">
                      <Group justify="space-between" align="center">
                        <Text fw={600}>Policy resources</Text>
                        <Badge variant="light">{policyOpsResources.length}</Badge>
                      </Group>
                      {policyOpsResources.length === 0 ? (
                        <Text size="sm" c="dimmed">
                          No resources in this policy.
                        </Text>
                      ) : (
                        <Stack gap="xs">
                          {policyOpsResources.map((resource) => {
                            const selected = selectedOpsResourceKey === resource.resource_key
                            return (
                              <Paper
                                key={resource.resource_key}
                                withBorder
                                p="sm"
                                radius="md"
                                onClick={() => setSelectedOpsResourceKey(resource.resource_key)}
                                style={{
                                  cursor: 'pointer',
                                  borderColor: selected ? 'var(--mantine-color-olive-5)' : undefined,
                                  background: selected ? 'var(--mantine-color-olive-0)' : undefined,
                                }}
                              >
                                <Group justify="space-between" align="flex-start" wrap="nowrap">
                                  <Stack gap={2}>
                                    <Text fw={500}>{policyOpsResourceTitle(resource)}</Text>
                                    <Text size="sm" c="dimmed">
                                      {resource.resource_type}:{resource.resource_id}
                                    </Text>
                                    <Group gap={6}>
                                      <Badge size="xs" variant="light" color={resource.rule ? 'olive' : 'gray'}>
                                        {resource.rule ? 'Rule configured' : 'No rule'}
                                      </Badge>
                                      {resource.open_runs > 0 ? (
                                        <Badge size="xs" variant="light" color="orange">
                                          {resource.open_runs} active
                                        </Badge>
                                      ) : null}
                                      {resource.failed_runs_24h > 0 ? (
                                        <Badge size="xs" variant="light" color="red">
                                          {resource.failed_runs_24h} failed (24h)
                                        </Badge>
                                      ) : null}
                                    </Group>
                                  </Stack>
                                </Group>
                              </Paper>
                            )
                          })}
                        </Stack>
                      )}
                    </Stack>
                  </Paper>

                  <Paper withBorder p="md" radius="md">
                    <Stack gap="sm">
                      {selectedOpsResource ? (
                        <>
                          <Group justify="space-between" align="center">
                            <Title order={4}>Auto-remediation rule</Title>
                            <Text size="sm" c="dimmed">
                              {selectedOpsResource.resource_key}
                            </Text>
                          </Group>
                          <Switch
                            label="Rule enabled"
                            checked={opsRuleEnabled}
                            onChange={(e) => setOpsRuleEnabled(e.currentTarget.checked)}
                          />
                          <Paper withBorder p="sm" radius="md">
                            <Group justify="space-between" align="center" mb={6}>
                              <Text fw={600} size="sm">Remediation actions</Text>
                              <Badge variant="light">{opsActions.length}</Badge>
                            </Group>
                            {opsActions.length === 0 ? (
                              <Text size="sm" c="dimmed">
                                No actions configured yet.
                              </Text>
                            ) : (
                              <Group gap={6} wrap="wrap">
                                {opsActions.map((action, index) => (
                                  <Badge
                                    key={`ops-action-${index}`}
                                    variant="light"
                                    color={
                                      action.action_type === 'script'
                                        ? 'blue'
                                        : action.action_type === 'api'
                                        ? 'violet'
                                        : 'teal'
                                    }
                                  >
                                    {action.action_type}:{' '}
                                    {String(action.title || '').trim() || `action-${index + 1}`}
                                  </Badge>
                                ))}
                              </Group>
                            )}
                            <Group mt="sm">
                              <Button size="xs" variant="light" onClick={() => setOpsBuilderOpen(true)}>
                                Edit actions
                              </Button>
                            </Group>
                          </Paper>
                          {opsActionsError ? (
                            <Text size="sm" c="red">
                              {opsActionsError}
                            </Text>
                          ) : null}
                          <Group justify="flex-end">
                            <Button
                              onClick={() => saveOpsRule.mutate()}
                              loading={saveOpsRule.isPending}
                            >
                              Save rule
                            </Button>
                          </Group>
                          <Text size="xs" c="dimmed">
                            Heuristic threshold is currently fixed at{' '}
                            {policyOperationsQuery.data?.heuristic_threshold_count ?? 3} failures in{' '}
                            {policyOperationsQuery.data?.heuristic_window_hours ?? 24} hours.
                          </Text>

                          <Paper withBorder p="sm" radius="md">
                            <Group justify="space-between" align="center">
                              <Text fw={600}>Remediation runs</Text>
                              <Select
                                size="xs"
                                w={140}
                                value={opsRunStatusFilter}
                                onChange={(value) => setOpsRunStatusFilter(value || 'all')}
                                data={[
                                  { value: 'all', label: 'All' },
                                  { value: 'queued', label: 'Queued' },
                                  { value: 'running', label: 'Running' },
                                  { value: 'paused', label: 'Paused' },
                                  { value: 'failed', label: 'Failed' },
                                  { value: 'succeeded', label: 'Succeeded' },
                                  { value: 'canceled', label: 'Canceled' },
                                ]}
                              />
                            </Group>
                            {opsRunsQuery.isLoading ? (
                              <Text size="sm" c="dimmed" mt="xs">
                                Loading runs…
                              </Text>
                            ) : opsRunsQuery.isError ? (
                              <Text size="sm" c="red" mt="xs">
                                {String((opsRunsQuery.error as any)?.message || opsRunsQuery.error)}
                              </Text>
                            ) : (opsRunsQuery.data || []).length === 0 ? (
                              <Text size="sm" c="dimmed" mt="xs">
                                No runs yet for this resource.
                              </Text>
                            ) : (
                              <Table withTableBorder highlightOnHover mt="xs" verticalSpacing="sm" horizontalSpacing="sm">
                                <Table.Thead>
                                  <Table.Tr>
                                    <Table.Th>Status</Table.Th>
                                    <Table.Th>Device</Table.Th>
                                    <Table.Th>Command</Table.Th>
                                    <Table.Th>Updated</Table.Th>
                                    <Table.Th>Duration</Table.Th>
                                    <Table.Th></Table.Th>
                                  </Table.Tr>
                                </Table.Thead>
                                <Table.Tbody>
                                  {(opsRunsQuery.data || []).map((run: RemediationPlaybookRunOut) => (
                                    <Table.Tr key={run.id}>
                                      <Table.Td>
                                        <Badge
                                          size="xs"
                                          variant="light"
                                          color={
                                            run.status === 'failed'
                                              ? 'red'
                                              : run.status === 'succeeded'
                                              ? 'olive'
                                              : 'orange'
                                          }
                                        >
                                          {run.status}
                                        </Badge>
                                      </Table.Td>
                                      <Table.Td>
                                        <Text size="sm">{run.device_id.slice(0, 8)}…</Text>
                                      </Table.Td>
                                      <Table.Td>
                                        {(() => {
                                          const commandState = deriveCommandState(run)
                                          return (
                                            <Stack gap={0}>
                                              <Badge size="xs" variant="light" color={commandState.color}>
                                                {commandState.label}
                                              </Badge>
                                              <Text size="xs" c="dimmed">
                                                {commandState.detail}
                                              </Text>
                                            </Stack>
                                          )
                                        })()}
                                      </Table.Td>
                                      <Table.Td>
                                        <Text size="sm">
                                          {run.updated_at ? new Date(run.updated_at).toLocaleString() : '—'}
                                        </Text>
                                      </Table.Td>
                                      <Table.Td>
                                        <Text size="sm">{formatOpsDuration(run.started_at, run.ended_at)}</Text>
                                      </Table.Td>
                                      <Table.Td>
                                        <Group gap={4} justify="flex-end">
                                          <Button
                                            size="xs"
                                            variant="light"
                                            onClick={() =>
                                              playbookAction.mutate({ playbookRunId: run.id, action: 'retry' })
                                            }
                                            loading={playbookAction.isPending}
                                          >
                                            Retry
                                          </Button>
                                          <Button
                                            size="xs"
                                            variant="light"
                                            onClick={() =>
                                              playbookAction.mutate({ playbookRunId: run.id, action: 'resume' })
                                            }
                                            loading={playbookAction.isPending}
                                          >
                                            Resume
                                          </Button>
                                          <Button
                                            size="xs"
                                            color="red"
                                            variant="light"
                                            onClick={() =>
                                              playbookAction.mutate({ playbookRunId: run.id, action: 'cancel' })
                                            }
                                            loading={playbookAction.isPending}
                                          >
                                            Cancel
                                          </Button>
                                        </Group>
                                      </Table.Td>
                                    </Table.Tr>
                                  ))}
                                </Table.Tbody>
                              </Table>
                            )}
                          </Paper>
                        </>
                      ) : (
                        <Text size="sm" c="dimmed">
                          Select a resource to manage remediation rules and run operations.
                        </Text>
                      )}
                    </Stack>
                  </Paper>
                </SimpleGrid>
              )}
            </Stack>
          </Tabs.Panel>

          <Tabs.Panel value="targets" pt="md">
            <Stack gap="md">
              <Group justify="space-between" align="flex-end">
                <Stack gap={2}>
                  <Title order={3}>Targets</Title>
                  <Text size="sm" c="dimmed">Assign devices and groups now; use advanced dynamic groups below.</Text>
                </Stack>
              </Group>
              {status ? (
                <Text
                  size="sm"
                  c={status.toLowerCase().includes('error') ? 'red' : 'teal'}
                  style={{ whiteSpace: 'pre-wrap' }}
                >
                  {status}
                </Text>
              ) : null}

              {isNew ? (
                <Paper withBorder p="md" radius="md">
                  <Text size="sm">Create the policy first, then come back here to assign targets.</Text>
                </Paper>
              ) : (
                <>
                  <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
                    <Paper withBorder p="md" radius="md">
                      <Stack gap="sm">
                        <Group justify="space-between" align="center">
                          <Text fw={600}>Target editor</Text>
                          <Button size="xs" variant="light" onClick={() => setBulkModalOpen(true)}>
                            Bulk add
                          </Button>
                        </Group>

                        <Text size="sm" c="dimmed">
                          Add device/group targets for immediate rollout. Use bulk add for large imports.
                        </Text>

                          <Group align="flex-end" wrap="wrap">
                            <SegmentedControl
                              value={newTargetType}
                              onChange={(v) => setNewTargetType(v as any)}
                              data={[
                                { label: 'Device', value: 'device' },
                                { label: 'Group', value: 'group' },
                                { label: 'Tag', value: 'tag' }
                              ]}
                            />

                            {newTargetType === 'device' ? (
                              <Select
                                label="Device"
                                placeholder={devicesQuery.isLoading ? 'Loading…' : 'Select a device'}
                                searchable
                                clearable
                                value={newTargetValue || null}
                                onChange={(v) => setNewTargetValue(v || '')}
                                data={(devicesQuery.data || []).map((d: DeviceSummary) => ({
                                  value: d.device_key || d.id,
                                  label: d.hostname ? `${d.hostname} (${(d.device_key || d.id).slice(0, 8)}…)` : (d.device_key || d.id)
                                }))}

                              />
                            ) : newTargetType === 'group' ? (
                              <Select
                                label="Group"
                                placeholder={deviceGroupsQuery.isLoading ? 'Loading…' : 'Select a group'}
                                searchable
                                clearable
                                value={newTargetValue || null}
                                onChange={(v) => setNewTargetValue(v || '')}
                                data={(deviceGroupsQuery.data || []).map((g) => ({
                                  value: g.group_id,
                                  label: g.name
                                }))}
                              />
                            ) : (
                              <TextInput
                                label="Tag"
                                placeholder="e.g. site=denver or role=workstation"
                                value={newTargetValue}
                                onChange={(e) => setNewTargetValue(e.currentTarget.value)}
                              />
                            )}

                            <Button
                              onClick={() => addTarget.mutate()}
                              disabled={!newTargetValue || addTarget.isPending}
                            >
                              Add
                            </Button>
                          </Group>

                        {addTarget.isError ? (
                          <Text size="sm" c="red">
                            {String((addTarget.error as any)?.message || addTarget.error)}
                          </Text>
                        ) : null}
                      </Stack>
                    </Paper>

                    <Paper withBorder p="md" radius="md">
                      <Stack gap="sm">
                        <Text fw={600}>Summary</Text>

                        {targetsUnavailable ? (
                          <Tooltip label={targetsUnavailable} withArrow>
                            <Text size="sm" c="dimmed">
                              Targets unavailable
                            </Text>
                          </Tooltip>
                        ) : null}

                        <SimpleGrid cols={{ base: 2, sm: 4 }} spacing="md">
                          <Box>
                            <Text size="xs" c="dimmed">
                              Total
                            </Text>
                            <Text fw={700}>{targetsSummary.total}</Text>
                          </Box>
                          <Box>
                            <Text size="xs" c="dimmed">
                              Direct devices
                            </Text>
                            <Text fw={700}>{targetsSummary.devices}</Text>
                          </Box>
                          <Box>
                            <Text size="xs" c="dimmed">
                              Groups
                            </Text>
                            <Text fw={700}>{targetsSummary.groups}</Text>
                          </Box>
                          <Box>
                            <Text size="xs" c="dimmed">
                              Tags
                            </Text>
                            <Text fw={700}>{targetsSummary.tags}</Text>
                          </Box>
                        </SimpleGrid>


                        {targetsSummary.total === 0 ? (
                          <Text size="sm" c="yellow">
                            No targets yet — add at least one target before expecting devices to receive this policy.
                          </Text>
                        ) : null}

                        {targetsSummary.directDevicesCoveredByGroups > 0 ? (
                          <Text size="sm" c="dimmed">
                            {targetsSummary.directDevicesCoveredByGroups} individually targeted device
                            {targetsSummary.directDevicesCoveredByGroups === 1 ? '' : 's'} already covered by a targeted group are hidden.
                          </Text>
                        ) : null}
                      </Stack>
                    </Paper>
                  </SimpleGrid>

                  <Paper withBorder p="md" radius="md">
                    <Stack gap="sm">
                      <Group justify="space-between" align="center" wrap="wrap">
                        <Text fw={600}>Current targets</Text>
                        <TextInput
                          placeholder="Filter targets…"
                          value={targetsFilter}
                          onChange={(e) => setTargetsFilter(e.currentTarget.value)}
                          w={260}
                        />
                      </Group>

                      {policyTargetsQuery.isLoading ? (
                        <Group>
                          <Loader size="sm" />
                          <Text size="sm" c="dimmed">
                            Loading targets…
                          </Text>
                        </Group>
                      ) : targetsUnavailable ? (
                        <Tooltip label={targetsUnavailable} withArrow>
                          <Text size="sm" c="dimmed">
                            Targets unavailable.
                          </Text>
                        </Tooltip>
                      ) : policyTargetsQuery.isError ? (
                        <Text size="sm" c="red">
                          {String((policyTargetsQuery.error as any)?.message || policyTargetsQuery.error)}
                        </Text>
                      ) : filteredTargets.length === 0 ? (
                        <Text size="sm" c="dimmed">
                          {targetsSummary.total === 0
                            ? 'No targets yet.'
                            : 'No targets match the current filter.'}
                        </Text>
                      ) : (
                        <Table withTableBorder highlightOnHover>
                          <Table.Thead>
                            <Table.Tr>
                              <Table.Th>Type</Table.Th>
                              <Table.Th>Value</Table.Th>
                              <Table.Th w={48}></Table.Th>
                            </Table.Tr>
                          </Table.Thead>
                          <Table.Tbody>
                            {filteredTargets.map((t) => (
                              <Table.Tr key={t.id || `${t.target_type}:${t.target_value}`}>
                                <Table.Td>
                                  <Badge variant="light">{t.target_type}</Badge>
                                </Table.Td>
                                <Table.Td>
                                  <Text size="sm">{t.target_value}</Text>
                                </Table.Td>
                                <Table.Td>
                                  <ActionIcon
                                    size="sm"
                                    variant="subtle"
                                    color="red"
                                    onClick={() => removeTarget.mutate(t)}
                                    title="Remove target"
                                    aria-label="Remove target"
                                  >
                                    ×
                                  </ActionIcon>
                                </Table.Td>
                              </Table.Tr>
                            ))}
                          </Table.Tbody>
                        </Table>
                      )}
                    </Stack>
                  </Paper>

                  <DynamicGroupsPanel policyId={policyId} />
                  <Paper withBorder p="md" radius="md">
                    <Accordion>
                      <Accordion.Item value="targeting-help">
                        <Accordion.Control>How targeting works</Accordion.Control>
                        <Accordion.Panel>
                          <Text size="sm" c="dimmed">
                            A policy with no targets is effectively disabled. Device and group targets are resolved server
                            side. Tag targets are supported for lightweight filtering.
                          </Text>
                        </Accordion.Panel>
                      </Accordion.Item>
                    </Accordion>
                  </Paper>
                </>
              )}
            </Stack>
          </Tabs.Panel>

          <Tabs.Panel value="json" pt="md">
            <Stack gap="sm">
              <Group justify="space-between" align="center" wrap="wrap">
                <Group gap="xs">
                  <Button size="xs" variant="light" onClick={formatJson}>
                    Format JSON
                  </Button>
                  <Button size="xs" variant="outline" onClick={revertToLastValid}>
                    Revert to last valid
                  </Button>
                  <Button size="xs" variant="default" onClick={applyBuilderStateToJson}>
                    Apply builder state
                  </Button>
                </Group>
                <Badge color={jsonError ? 'yellow' : 'teal'} variant="light">
                  {jsonError ? 'JSON invalid: builder uses last valid state' : 'JSON and builder in sync'}
                </Badge>
              </Group>
              <Textarea
                autosize
                minRows={14}
                value={documentText}
                onChange={(e) => handleDocumentTextChange(e.currentTarget.value)}
                styles={{ input: { fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, Liberation Mono, monospace' } }}
              />
              {jsonError ? (
                <Text c="red" size="sm">
                  JSON parse error: {jsonError}
                  {jsonErrorDetails.line && jsonErrorDetails.column
                    ? ` (line ${jsonErrorDetails.line}, column ${jsonErrorDetails.column})`
                    : ''}
                </Text>
              ) : null}
            </Stack>
          </Tabs.Panel>
        </Tabs>

        <Modal
          opened={bulkModalOpen}
          onClose={() => setBulkModalOpen(false)}
          title="Bulk add targets"
          centered
          size="lg"
        >
          <Stack gap="xs">
            <Text size="sm" c="dimmed">
              Paste one target per line. Prefixes are optional.
            </Text>
            <Code block>
              device:&lt;device_id&gt;
              {'\n'}group:&lt;group_id&gt;
              {'\n'}tag:site=denver
            </Code>
            <Textarea
              minRows={8}
              placeholder="device:...\n\ngroup:...\n\ntag:..."
              value={bulkText}
              onChange={(e) => setBulkText(e.currentTarget.value)}
            />
            <Group justify="flex-end">
              <Button variant="light" onClick={() => setBulkText('')} disabled={!bulkText || bulkAddTargets.isPending}>
                Clear
              </Button>
              <Button
                onClick={() => {
                  bulkAddTargets.mutate()
                  setBulkModalOpen(false)
                }}
                disabled={!bulkText || bulkAddTargets.isPending}
              >
                Add {bulkTargetsParsed.length || ''} targets
              </Button>
            </Group>
            {bulkAddTargets.isError ? (
              <Text size="sm" c="red">
                {String((bulkAddTargets.error as any)?.message || bulkAddTargets.error)}
              </Text>
            ) : null}
          </Stack>
        </Modal>

        <RemediationActionBuilderModal
          opened={opsBuilderOpen}
          title={`Remediation Builder${selectedOpsResource ? ` • ${selectedOpsResource.resource_key}` : ''}`}
          description="Define a reusable action sequence for this policy resource."
          initialActions={opsActions}
          scriptOptions={scriptOptions}
          onClose={() => setOpsBuilderOpen(false)}
          onSave={async (actions) => {
            setOpsActions(actions)
            setOpsActionsError(null)
            setOpsBuilderOpen(false)
          }}
        />

      </Stack>
      <SoftwareLibraryPicker
        opened={libraryPickerOpen}
        onClose={() => setLibraryPickerOpen(false)}
        onAddTemplate={addResource}
        onAddSoftware={handleAddLibraryResource}
        onAddSoftwareBatch={handleAddLibraryResourcesBatch}
        onAddScript={handleAddScriptResource}
        selectedResource={
          selectedResource && (selectedResource.resource_id || selectedResourceId)
            ? {
                type: selectedResource.type,
                resource_id: selectedResource.resource_id || selectedResourceId!,
                display_name:
                  (selectedResource as any).name ||
                  (selectedResource as any).package_id ||
                  (selectedResource as any).service_name ||
                  (selectedResource as any).id ||
                  (selectedResource.resource_id || selectedResourceId!),
              }
            : null
        }
      />
    </Stack>
  )
}
