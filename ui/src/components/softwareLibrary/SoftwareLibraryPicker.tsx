import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Badge,
  Box,
  Button,
  Card,
  Checkbox,
  Collapse,
  Group,
  Loader,
  Modal,
  Paper,
  ScrollArea,
  SegmentedControl,
  Stack,
  Tabs,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import {
  IconChevronDown,
  IconChevronUp,
  IconTrash,
} from '@tabler/icons-react'
import {
  api,
  ScriptLibraryListItem,
  SoftwareLibraryListItem,
} from '../../lib/api'
import { loadSession } from '../../lib/auth'
import { isCuratedScope, scopeUiLabel } from '../../lib/libraryScope'
import { displayResourceType } from '../../lib/resourceDisplay'
import classes from './SoftwareLibraryPicker.module.css'

type LibraryListItem = SoftwareLibraryListItem & { source: 'tenant' | 'global' }

type ScriptApplyMode =
  | 'create'
  | 'attach_detect'
  | 'attach_remediate'
  | 'attach_pre_install'
  | 'attach_post_install'

type TemplateResourceType =
  | 'winget.package'
  | 'script.powershell'
  | 'windows.registry.value'
  | 'windows.registry.key'
  | 'windows.service'
  | 'windows.feature'
  | 'windows.local_user'
  | 'windows.local_group'
  | 'windows.local_group_member'
  | 'windows.firewall.rule'
  | 'windows.firewall.profile'
  | 'windows.defender.preference'
  | 'windows.bitlocker.volume'
  | 'windows.audit_policy'
  | 'windows.user_rights_assignment'
  | 'baseliner.agent.settings'

type Props = {
  opened: boolean
  onClose: () => void
  onAddSoftware: (resource: { id: string; ensure: 'present' | 'absent' }) => void
  onAddSoftwareBatch?: (resources: Array<{ id: string; ensure: 'present' | 'absent' }>) => void
  onAddScript: (payload: { scriptItem: ScriptLibraryListItem; applyMode: ScriptApplyMode }) => void
  onAddTemplate?: (resourceType: TemplateResourceType) => void
  selectedResource?: { type: string; resource_id: string; display_name?: string } | null
}

type StagedSoftware = Record<string, 'present' | 'absent'>
type StagedScripts = Record<string, ScriptApplyMode>

function displayKind(item: LibraryListItem): string {
  if (item.kind) return displayResourceType(item.kind)
  if (item.source_type === 'powershell') return displayResourceType('script.powershell')
  if (item.source_type === 'winget') return displayResourceType('winget.package')
  return displayResourceType(item.source_type || 'resource')
}

function sourceLabel(source: LibraryListItem['source']): string {
  return source === 'global' ? 'Shared' : 'Tenant'
}

function applyModeLabel(value: ScriptApplyMode): string {
  switch (value) {
    case 'attach_detect':
      return 'Detect ref'
    case 'attach_remediate':
      return 'Remediate ref'
    case 'attach_pre_install':
      return 'Pre-install hook'
    case 'attach_post_install':
      return 'Post-install hook'
    case 'create':
    default:
      return 'Create script resource'
  }
}

const join = (...parts: Array<string | undefined | false>) => parts.filter(Boolean).join(' ')

const CREATE_TEMPLATE_SECTIONS: Array<{
  title: string
  subtitle: string
  cards: Array<{
    resourceType: TemplateResourceType
    badge: string
    title: string
    description: string
    cta: string
  }>
}> = [
    {
      title: 'Core resources',
      subtitle: 'Software lifecycle and script-based remediation.',
      cards: [
        {
          resourceType: 'winget.package',
          badge: 'WinGet package',
          title: 'Package install/remove',
          description: 'Track package presence with optional version pinning and script hooks.',
          cta: 'Add package',
        },
        {
          resourceType: 'script.powershell',
          badge: 'PowerShell script',
          title: 'Detect/remediate script',
          description: 'Define custom drift checks and remediations when native resources are not enough.',
          cta: 'Add script',
        },
        {
          resourceType: 'baseliner.agent.settings',
          badge: 'Agent settings',
          title: 'Agent runtime override',
          description: 'Tune polling, queue warning, and remote script command posture per policy.',
          cta: 'Add agent settings',
        },
      ],
    },
    {
      title: 'Network and threat defense',
      subtitle: 'Windows Firewall and Defender hardening controls.',
      cards: [
        {
          resourceType: 'windows.firewall.profile',
          badge: 'Firewall profile',
          title: 'Firewall profile posture',
          description: 'Set domain/private/public profile enabled state for endpoint network defense.',
          cta: 'Add firewall profile',
        },
        {
          resourceType: 'windows.firewall.rule',
          badge: 'Firewall rule',
          title: 'Explicit rule management',
          description: 'Define named allow/block rules with direction, protocol, and local port filters.',
          cta: 'Add firewall rule',
        },
        {
          resourceType: 'windows.defender.preference',
          badge: 'Defender setting',
          title: 'Defender preference',
          description: 'Set security preferences like real-time monitoring and script scanning behavior.',
          cta: 'Add Defender preference',
        },
      ],
    },
    {
      title: 'Platform hardening',
      subtitle: 'Registry, services, optional features, and disk encryption baselines.',
      cards: [
        {
          resourceType: 'windows.registry.value',
          badge: 'Registry value',
          title: 'Registry value enforcement',
          description: 'Enforce a specific value with canonical hive, key path, type, and data fields.',
          cta: 'Add registry value',
        },
        {
          resourceType: 'windows.registry.key',
          badge: 'Registry key',
          title: 'Registry key presence',
          description: 'Ensure a registry key path is present or absent with explicit hive targeting.',
          cta: 'Add registry key',
        },
        {
          resourceType: 'windows.service',
          badge: 'Windows service',
          title: 'Service state and startup',
          description: 'Manage startup mode and running state for security-critical endpoint services.',
          cta: 'Add service',
        },
        {
          resourceType: 'windows.feature',
          badge: 'Windows feature',
          title: 'Optional feature state',
          description: 'Enable or remove features such as SMB1Protocol as part of hardening baseline.',
          cta: 'Add feature',
        },
        {
          resourceType: 'windows.bitlocker.volume',
          badge: 'BitLocker volume',
          title: 'Volume encryption posture',
          description: 'Require protection status and minimum encryption percentage on target volumes.',
          cta: 'Add BitLocker volume',
        },
      ],
    },
    {
      title: 'Identity and audit',
      subtitle: 'Local identity control, user rights, and high-signal audit policy.',
      cards: [
        {
          resourceType: 'windows.local_user',
          badge: 'Local user',
          title: 'Local account management',
          description: 'Ensure specific local accounts are present/absent with optional group associations.',
          cta: 'Add local user',
        },
        {
          resourceType: 'windows.local_group',
          badge: 'Local group',
          title: 'Local group baseline',
          description: 'Create/remove local groups and maintain their descriptive metadata.',
          cta: 'Add local group',
        },
        {
          resourceType: 'windows.local_group_member',
          badge: 'Group membership',
          title: 'Membership drift control',
          description: 'Control who can belong to high-risk local groups like Administrators.',
          cta: 'Add group member rule',
        },
        {
          resourceType: 'windows.user_rights_assignment',
          badge: 'User rights assignment',
          title: 'Privilege assignment',
          description: 'Grant or deny rights like remote interactive logon for specific principals.',
          cta: 'Add user rights rule',
        },
        {
          resourceType: 'windows.audit_policy',
          badge: 'Audit policy',
          title: 'Audit subcategory control',
          description: 'Set advanced audit subcategory collection to strengthen compliance evidence.',
          cta: 'Add audit policy',
        },
      ],
    },
  ]

export default function SoftwareLibraryPicker({
  opened,
  onClose,
  onAddSoftware,
  onAddSoftwareBatch,
  onAddScript,
  onAddTemplate,
  selectedResource,
}: Props) {
  const [activeTab, setActiveTab] = useState<'create' | 'software' | 'scripts'>('create')
  const [softwareSearch, setSoftwareSearch] = useState('')
  const [scriptSearch, setScriptSearch] = useState('')
  const [debouncedSoftwareSearch] = useDebouncedValue(softwareSearch, 350)
  const [debouncedScriptSearch] = useDebouncedValue(scriptSearch, 350)
  const [softwareOffset, setSoftwareOffset] = useState(0)
  const [scriptOffset, setScriptOffset] = useState(0)
  const [expandedSoftwareId, setExpandedSoftwareId] = useState<string | null>(null)
  const [expandedScriptId, setExpandedScriptId] = useState<string | null>(null)
  const [stagedSoftware, setStagedSoftware] = useState<StagedSoftware>({})
  const [stagedScripts, setStagedScripts] = useState<StagedScripts>({})

  const softwareLimit = 50
  const scriptLimit = 50

  const {
    data: listData,
    isLoading: listLoading,
    isError: listIsError,
    error: listError,
  } = useQuery({
    queryKey: ['software-library-picker', debouncedSoftwareSearch, softwareLimit, softwareOffset],
    queryFn: async () => {
      const session = loadSession()
      const queries: Promise<{ items: SoftwareLibraryListItem[] }>[] = [
        api.listGlobalSoftwareLibrary({ q: debouncedSoftwareSearch, limit: softwareLimit, offset: softwareOffset }),
      ]
      if (session?.tenantId) {
        queries.unshift(
          api.listTenantSoftwareLibrary({ q: debouncedSoftwareSearch, limit: softwareLimit, offset: softwareOffset }),
        )
      }

      const [tenantResp, globalResp] = session?.tenantId
        ? await Promise.all(queries)
        : [null, await queries[0]]

      const tenantItems =
        tenantResp?.items.map((item) => ({ ...item, source: 'tenant' as const })) ??
        ([] as LibraryListItem[])
      const globalItems =
        globalResp?.items.map((item) => ({ ...item, source: 'global' as const })) ??
        ([] as LibraryListItem[])
      return [...tenantItems, ...globalItems]
    },
    staleTime: 30_000,
  })

  const {
    data: scriptListData,
    isLoading: scriptLoading,
    isError: scriptIsError,
    error: scriptError,
  } = useQuery({
    queryKey: ['script-library-picker', debouncedScriptSearch, scriptLimit, scriptOffset],
    queryFn: async () => {
      const resp = await api.listScriptLibraryItems({
        q: debouncedScriptSearch,
        limit: scriptLimit,
        offset: scriptOffset,
        include_inactive: true,
      })
      const items = resp?.items || []
      return items.filter(
        (item: ScriptLibraryListItem) => (item.language || '').toLowerCase() === 'powershell',
      )
    },
    staleTime: 30_000,
  })

  const softwareItems = useMemo(() => listData || [], [listData])
  const scriptItems = useMemo(() => scriptListData || [], [scriptListData])

  const stagedSoftwareRows = useMemo(() => {
    return Object.entries(stagedSoftware)
      .map(([id, ensure]) => {
        const item = softwareItems.find((libraryItem) => libraryItem.id === id)
        return { id, ensure, item }
      })
      .sort((a, b) => String(a.item?.name || a.id).localeCompare(String(b.item?.name || b.id)))
  }, [stagedSoftware, softwareItems])

  const stagedScriptRows = useMemo(() => {
    return Object.entries(stagedScripts)
      .map(([id, applyMode]) => {
        const item = scriptItems.find((scriptItem) => scriptItem.id === id)
        return { id, applyMode, item }
      })
      .sort((a, b) => String(a.item?.name || a.id).localeCompare(String(b.item?.name || b.id)))
  }, [stagedScripts, scriptItems])

  const canAttachToWinget = selectedResource?.type === 'winget.package'
  const canAttachToScript = selectedResource?.type === 'script.powershell'

  const toggleSoftware = (id: string, checked: boolean) => {
    setStagedSoftware((prev) => {
      if (!checked) {
        const next = { ...prev }
        delete next[id]
        return next
      }
      if (prev[id]) return prev
      return { ...prev, [id]: 'present' }
    })
  }

  const setSoftwareEnsure = (id: string, ensure: 'present' | 'absent') => {
    setStagedSoftware((prev) => ({ ...prev, [id]: ensure }))
  }

  const toggleScript = (id: string, checked: boolean) => {
    setStagedScripts((prev) => {
      if (!checked) {
        const next = { ...prev }
        delete next[id]
        return next
      }
      if (prev[id]) return prev
      return { ...prev, [id]: 'create' }
    })
  }

  const setScriptApplyMode = (id: string, applyMode: ScriptApplyMode) => {
    setStagedScripts((prev) => ({ ...prev, [id]: applyMode }))
  }

  const clearCurrentTabSelections = () => {
    if (activeTab === 'software') setStagedSoftware({})
    if (activeTab === 'scripts') setStagedScripts({})
  }

  const commitStaged = () => {
    if (activeTab === 'software') {
      const payload = Object.entries(stagedSoftware).map(([id, ensure]) => ({ id, ensure }))
      if (payload.length === 0) return
      if (onAddSoftwareBatch) {
        onAddSoftwareBatch(payload)
      } else {
        payload.forEach((item) => onAddSoftware(item))
      }
      setStagedSoftware({})
      onClose()
      return
    }

    if (activeTab === 'scripts') {
      const payload = Object.entries(stagedScripts)
        .map(([id, applyMode]) => {
          const scriptItem = scriptItems.find((item) => item.id === id)
          return scriptItem ? { scriptItem, applyMode } : null
        })
        .filter((item): item is { scriptItem: ScriptLibraryListItem; applyMode: ScriptApplyMode } => item !== null)

      if (payload.length === 0) return
      payload.forEach((item) => onAddScript(item))
      setStagedScripts({})
      onClose()
    }
  }

  const addDisabled =
    (activeTab === 'software' && Object.keys(stagedSoftware).length === 0) ||
    (activeTab === 'scripts' && Object.keys(stagedScripts).length === 0)

  const softwareCount = Object.keys(stagedSoftware).length
  const scriptCount = Object.keys(stagedScripts).length

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title="Add item to policy"
      size="min(72rem, calc(100vw - 1.5rem))"
      classNames={{
        content: classes.modalContent,
        header: classes.modalHeader,
        title: classes.modalTitle,
        body: classes.modalBody,
      }}
      styles={{ content: { maxWidth: '72rem', maxHeight: 'calc(100vh - 1.5rem)' } }}
      centered
    >
      <Stack gap="md" className={classes.shell}>
        <Group justify="space-between" align="flex-start" wrap="wrap" className={classes.summaryStrip}>
          <Box className={classes.summaryCopy}>
            <Text className={classes.introTitle}>Resource library</Text>
            <Text className={classes.introSub}>
              Stage resources in batches, adjust per-item mode, then commit once.
            </Text>
          </Box>
          <Group gap="xs" className={classes.summaryBadges}>
            <Badge variant="light" color={softwareCount > 0 ? 'olive' : 'gray'}>
              Software {softwareCount}
            </Badge>
            <Badge variant="light" color={scriptCount > 0 ? 'blue' : 'gray'}>
              Scripts {scriptCount}
            </Badge>
          </Group>
        </Group>
        <Tabs
          value={activeTab}
          onChange={(value) => {
            setActiveTab(value as 'create' | 'software' | 'scripts')
            setSoftwareOffset(0)
            setScriptOffset(0)
          }}
          classNames={{ root: classes.tabsRoot, list: classes.tabsList, tab: classes.tab, panel: classes.panel }}
        >
          <Tabs.List>
            <Tabs.Tab value="create">Create new</Tabs.Tab>
            <Tabs.Tab value="software">Software</Tabs.Tab>
            <Tabs.Tab value="scripts">Scripts</Tabs.Tab>
          </Tabs.List>

          <Tabs.Panel value="create" pt="md">
            <Stack gap="md" className={classes.createPanel}>
              <Text size="sm" c="dimmed">
                Start quickly with a template, then finish configuration in the details panel.
              </Text>
              <ScrollArea className={classes.createScroller} type="scroll">
                <Stack gap="md" pr="xs">
                  {CREATE_TEMPLATE_SECTIONS.map((section) => (
                    <Stack key={section.title} gap="xs">
                      <Group justify="space-between" align="baseline" wrap="wrap">
                        <Text size="sm" fw={700}>
                          {section.title}
                        </Text>
                        <Text size="xs" c="dimmed">
                          {section.subtitle}
                        </Text>
                      </Group>
                      <div className={classes.templateGrid}>
                        {section.cards.map((card) => (
                          <Paper withBorder radius="md" p="md" className={classes.templateCard} key={card.resourceType}>
                            <Stack gap="xs">
                              <Badge variant="light">{card.badge}</Badge>
                              <Text fw={600} size="sm">
                                {card.title}
                              </Text>
                              <Text size="sm" c="dimmed">
                                {card.description}
                              </Text>
                              <Button
                                onClick={() => {
                                  onAddTemplate?.(card.resourceType)
                                  onClose()
                                }}
                                disabled={!onAddTemplate}
                              >
                                {card.cta}
                              </Button>
                            </Stack>
                          </Paper>
                        ))}
                      </div>
                    </Stack>
                  ))}
                </Stack>
              </ScrollArea>
            </Stack>
          </Tabs.Panel>

          <Tabs.Panel value="software" pt="md">
            <Group className={classes.dualPane}>
              <Stack gap="sm" className={classes.catalogColumn}>
                <Card className={classes.searchBar}>
                  <TextInput
                    placeholder="Search software library"
                    value={softwareSearch}
                    onChange={(event) => {
                      setSoftwareSearch(event.currentTarget.value)
                      setSoftwareOffset(0)
                    }}
                  />
                </Card>
                <Paper withBorder radius="md" p="sm" className={classes.catalogShell}>
                  {listLoading ? (
                    <Group>
                      <Loader size="sm" />
                      <Text size="sm">Loading software…</Text>
                    </Group>
                  ) : listIsError ? (
                    <Text c="red" size="sm">
                      Error loading software: {String(listError)}
                    </Text>
                  ) : softwareItems.length === 0 ? (
                    <Text c="dimmed" size="sm">
                      No software items found.
                    </Text>
                  ) : (
                    <ScrollArea className={classes.catalogScroller} type="scroll">
                      <Stack gap="sm" pr="xs">
                        {softwareItems.map((item) => {
                          const checked = !!stagedSoftware[item.id]
                          const expanded = expandedSoftwareId === item.id
                          return (
                            <Paper
                              key={item.id}
                              withBorder
                              radius="md"
                              p="md"
                              className={join(classes.catalogCard, checked && classes.catalogCardChecked)}
                            >
                              <Stack gap="xs">
                                <Group justify="space-between" align="flex-start" wrap="nowrap">
                                  <Group align="flex-start" wrap="nowrap" style={{ flex: 1 }}>
                                    <Checkbox
                                      checked={checked}
                                      onChange={(event) => toggleSoftware(item.id, event.currentTarget.checked)}
                                      mt={2}
                                      aria-label={`Select ${item.name}`}
                                    />
                                    <Box>
                                      <Text fw={700}>{item.name}</Text>
                                      <Text size="xs" c="dimmed">{item.id}</Text>
                                      <Group gap={6} mt={6}>
                                        <Badge color={item.source === 'tenant' ? 'blue' : 'violet'} variant="light">
                                          {sourceLabel(item.source)}
                                        </Badge>
                                        <Badge variant="light">{displayKind(item)}</Badge>
                                        {isCuratedScope(
                                          item.source === 'global' ? 'global' : 'local',
                                          item.support_tier,
                                        ) ? (
                                          <Badge color="teal" variant="light">Curated</Badge>
                                        ) : null}
                                      </Group>
                                    </Box>
                                  </Group>
                                  <Button
                                    variant="subtle"
                                    size="compact-sm"
                                    className={classes.detailsToggle}
                                    onClick={() => setExpandedSoftwareId(expanded ? null : item.id)}
                                    rightSection={expanded ? <IconChevronUp size={14} /> : <IconChevronDown size={14} />}
                                  >
                                    Details
                                  </Button>
                                </Group>

                                {checked ? (
                                  <SegmentedControl
                                    value={stagedSoftware[item.id]}
                                    onChange={(value) => setSoftwareEnsure(item.id, value as 'present' | 'absent')}
                                    className={classes.modeSwitch}
                                    data={[
                                      { label: 'Present', value: 'present' },
                                      { label: 'Remove', value: 'absent' },
                                    ]}
                                    fullWidth
                                  />
                                ) : null}

                                <Collapse in={expanded}>
                                  <Paper radius="sm" p="sm" withBorder className={classes.detailsPanel}>
                                    <Stack gap={4}>
                                      <Text size="sm" c="dimmed">
                                        Source type: {item.source_type || 'unknown'}
                                      </Text>
                                      <Text size="sm" c="dimmed">
                                        Package ID: {item.winget_id || '—'}
                                      </Text>
                                      <Text size="sm" c="dimmed">
                                        Version: {item.winget_version || '—'}
                                      </Text>
                                      <Text size="sm" c="dimmed">
                                        Updated: {item.updated_at || '—'}
                                      </Text>
                                    </Stack>
                                  </Paper>
                                </Collapse>
                              </Stack>
                            </Paper>
                          )
                        })}
                      </Stack>
                    </ScrollArea>
                  )}
                </Paper>
                <Group justify="space-between" className={classes.pagerRow}>
                  <Button
                    variant="default"
                    onClick={() => setSoftwareOffset((value) => Math.max(0, value - softwareLimit))}
                    disabled={softwareOffset <= 0}
                  >
                    Prev
                  </Button>
                  <Button
                    variant="default"
                    onClick={() => setSoftwareOffset((value) => value + softwareLimit)}
                    disabled={softwareItems.length < softwareLimit}
                  >
                    Next
                  </Button>
                </Group>
              </Stack>

              <Paper withBorder radius="md" p="md" className={classes.stagedRail}>
                <Stack gap="sm">
                  <Group justify="space-between">
                    <Title order={5}>Selected for add</Title>
                    <Badge variant="light" color="olive">{softwareCount}</Badge>
                  </Group>
                  <Text size="xs" c="dimmed">
                    Check cards on the left, adjust ensure mode, then add all at once.
                  </Text>
                  <ScrollArea className={classes.stagedScroller} type="scroll">
                    <Stack gap="xs">
                      {stagedSoftwareRows.length === 0 ? (
                        <Text size="sm" c="dimmed">No staged software.</Text>
                      ) : (
                        stagedSoftwareRows.map((row) => (
                          <Paper key={row.id} withBorder radius="sm" p="sm" className={classes.stagedRow}>
                            <Group justify="space-between" align="flex-start" wrap="nowrap">
                              <Box>
                                <Text fw={600} size="sm">{row.item?.name || row.id}</Text>
                                <Text size="xs" c="dimmed">{row.id}</Text>
                                <Badge size="xs" mt={6} variant="light" color={row.ensure === 'present' ? 'olive' : 'orange'}>
                                  {row.ensure === 'present' ? 'Ensure present' : 'Ensure absent'}
                                </Badge>
                              </Box>
                              <Button
                                variant="subtle"
                                color="red"
                                size="compact-sm"
                                onClick={() => toggleSoftware(row.id, false)}
                              >
                                <IconTrash size={14} />
                              </Button>
                            </Group>
                          </Paper>
                        ))
                      )}
                    </Stack>
                  </ScrollArea>
                  <Group justify="space-between" className={classes.actionBar}>
                    <Button variant="default" onClick={clearCurrentTabSelections} disabled={softwareCount === 0}>
                      Clear
                    </Button>
                    <Button onClick={commitStaged} disabled={addDisabled}>
                      Add Selected ({softwareCount})
                    </Button>
                  </Group>
                </Stack>
              </Paper>
            </Group>
          </Tabs.Panel>

          <Tabs.Panel value="scripts" pt="md">
            <Group className={classes.dualPane}>
              <Stack gap="sm" className={classes.catalogColumn}>
                <Card className={classes.searchBar}>
                  <TextInput
                    placeholder="Search scripts"
                    value={scriptSearch}
                    onChange={(event) => {
                      setScriptSearch(event.currentTarget.value)
                      setScriptOffset(0)
                    }}
                  />
                </Card>
                <Paper withBorder radius="md" p="sm" className={classes.catalogShell}>
                  {scriptLoading ? (
                    <Group>
                      <Loader size="sm" />
                      <Text size="sm">Loading scripts…</Text>
                    </Group>
                  ) : scriptIsError ? (
                    <Text c="red" size="sm">
                      Error loading scripts: {String(scriptError)}
                    </Text>
                  ) : scriptItems.length === 0 ? (
                    <Text c="dimmed" size="sm">
                      No scripts found.
                    </Text>
                  ) : (
                    <ScrollArea className={classes.catalogScroller} type="scroll">
                      <Stack gap="sm" pr="xs">
                        {scriptItems.map((item) => {
                          const checked = !!stagedScripts[item.id]
                          const expanded = expandedScriptId === item.id
                          return (
                            <Paper
                              key={item.id}
                              withBorder
                              radius="md"
                              p="md"
                              className={join(classes.catalogCard, checked && classes.catalogCardChecked)}
                            >
                              <Stack gap="xs">
                                <Group justify="space-between" align="flex-start" wrap="nowrap">
                                  <Group align="flex-start" wrap="nowrap" style={{ flex: 1 }}>
                                    <Checkbox
                                      checked={checked}
                                      onChange={(event) => toggleScript(item.id, event.currentTarget.checked)}
                                      mt={2}
                                      aria-label={`Select ${item.name}`}
                                    />
                                    <Box>
                                      <Text fw={700}>{item.name}</Text>
                                      <Text size="xs" c="dimmed">{item.id}</Text>
                                      <Group gap={6} mt={6}>
                                        <Badge variant="light">{displayResourceType(`script.${item.language || 'script'}`)}</Badge>
                                        <Badge color={item.scope === 'global' ? 'violet' : 'blue'} variant="light">
                                          {scopeUiLabel(item.scope)}
                                        </Badge>
                                        {isCuratedScope(item.scope, item.support_tier) ? (
                                          <Badge color="teal" variant="light">Curated</Badge>
                                        ) : null}
                                      </Group>
                                    </Box>
                                  </Group>
                                  <Button
                                    variant="subtle"
                                    size="compact-sm"
                                    className={classes.detailsToggle}
                                    onClick={() => setExpandedScriptId(expanded ? null : item.id)}
                                    rightSection={expanded ? <IconChevronUp size={14} /> : <IconChevronDown size={14} />}
                                  >
                                    Details
                                  </Button>
                                </Group>

                                {checked ? (
                                  <SegmentedControl
                                    value={stagedScripts[item.id]}
                                    onChange={(value) => setScriptApplyMode(item.id, value as ScriptApplyMode)}
                                    className={classes.modeSwitch}
                                    data={[
                                      { label: 'Create', value: 'create' },
                                      { label: 'Detect', value: 'attach_detect' },
                                      { label: 'Remediate', value: 'attach_remediate' },
                                      { label: 'Pre', value: 'attach_pre_install', disabled: !canAttachToWinget },
                                      { label: 'Post', value: 'attach_post_install', disabled: !canAttachToWinget },
                                    ]}
                                    fullWidth
                                  />
                                ) : null}

                                <Collapse in={expanded}>
                                  <Paper radius="sm" p="sm" withBorder className={classes.detailsPanel}>
                                    <Stack gap={4}>
                                      <Text size="sm" c="dimmed">
                                        Language: {item.language || 'powershell'}
                                      </Text>
                                      <Text size="sm" c="dimmed">
                                        SHA: {item.sha256 || '—'}
                                      </Text>
                                      <Text size="sm" c="dimmed">
                                        Updated: {item.updated_at || '—'}
                                      </Text>
                                      {!canAttachToWinget ? (
                                        <Text size="xs" c="dimmed">
                                          Pre/Post modes require selecting a WinGet package resource first.
                                        </Text>
                                      ) : null}
                                      {canAttachToScript ? (
                                        <Text size="xs" c="dimmed">
                                          Detect/Remediate modes target the selected script resource ({selectedResource?.resource_id}).
                                        </Text>
                                      ) : null}
                                    </Stack>
                                  </Paper>
                                </Collapse>
                              </Stack>
                            </Paper>
                          )
                        })}
                      </Stack>
                    </ScrollArea>
                  )}
                </Paper>
                <Group justify="space-between" className={classes.pagerRow}>
                  <Button
                    variant="default"
                    onClick={() => setScriptOffset((value) => Math.max(0, value - scriptLimit))}
                    disabled={scriptOffset <= 0}
                  >
                    Prev
                  </Button>
                  <Button
                    variant="default"
                    onClick={() => setScriptOffset((value) => value + scriptLimit)}
                    disabled={scriptItems.length < scriptLimit}
                  >
                    Next
                  </Button>
                </Group>
              </Stack>

              <Paper withBorder radius="md" p="md" className={classes.stagedRail}>
                <Stack gap="sm">
                  <Group justify="space-between">
                    <Title order={5}>Selected for add</Title>
                    <Badge variant="light" color="olive">{scriptCount}</Badge>
                  </Group>
                  <Text size="xs" c="dimmed">
                    Check script cards and choose apply mode per item before adding.
                  </Text>
                  <ScrollArea className={classes.stagedScroller} type="scroll">
                    <Stack gap="xs">
                      {stagedScriptRows.length === 0 ? (
                        <Text size="sm" c="dimmed">No staged scripts.</Text>
                      ) : (
                        stagedScriptRows.map((row) => (
                          <Paper key={row.id} withBorder radius="sm" p="sm" className={classes.stagedRow}>
                            <Group justify="space-between" align="flex-start" wrap="nowrap">
                              <Box>
                                <Text fw={600} size="sm">{row.item?.name || row.id}</Text>
                                <Text size="xs" c="dimmed">{row.id}</Text>
                                <Badge size="xs" mt={6} variant="light" color="blue">
                                  {applyModeLabel(row.applyMode)}
                                </Badge>
                              </Box>
                              <Button
                                variant="subtle"
                                color="red"
                                size="compact-sm"
                                onClick={() => toggleScript(row.id, false)}
                              >
                                <IconTrash size={14} />
                              </Button>
                            </Group>
                          </Paper>
                        ))
                      )}
                    </Stack>
                  </ScrollArea>
                  <Group justify="space-between" className={classes.actionBar}>
                    <Button variant="default" onClick={clearCurrentTabSelections} disabled={scriptCount === 0}>
                      Clear
                    </Button>
                    <Button onClick={commitStaged} disabled={addDisabled}>
                      Add Selected ({scriptCount})
                    </Button>
                  </Group>
                </Stack>
              </Paper>
            </Group>
          </Tabs.Panel>
        </Tabs>
      </Stack>
    </Modal>
  )
}
