const RESOURCE_TYPE_LABELS: Record<string, string> = {
  'winget.package': 'WinGet Package',
  'script.powershell': 'PowerShell Script',
  'registry.dword': 'Registry DWORD',
  'windows.registry.value': 'Windows Registry Value',
  'windows.registry.key': 'Windows Registry Key',
  'windows.service': 'Windows Service',
  'windows.feature': 'Windows Feature',
  'windows.local_user': 'Windows Local User',
  'windows.local_group': 'Windows Local Group',
  'windows.local_group_member': 'Windows Local Group Member',
  'windows.firewall.rule': 'Windows Firewall Rule',
  'windows.firewall.profile': 'Windows Firewall Profile',
  'windows.defender.preference': 'Windows Defender Preference',
  'windows.bitlocker.volume': 'Windows BitLocker Volume',
  'windows.audit_policy': 'Windows Audit Policy',
  'windows.user_rights_assignment': 'Windows User Rights Assignment',
  'software.library_item': 'Software Library Item'
}

const titleCase = (value: string) => {
  if (!value) return value
  return value
    .split(/\s+/g)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')
}

export const displayResourceType = (type?: string | null): string => {
  const key = (type || '').trim()
  if (!key) return 'Resource'
  if (RESOURCE_TYPE_LABELS[key]) return RESOURCE_TYPE_LABELS[key]

  const spaced = key
    .replace(/[_\-]+/g, ' ')
    .replace(/\./g, ' ')
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .replace(/\s+/g, ' ')
    .trim()

  if (!spaced) return key
  return titleCase(spaced)
}

export const resourceTypeOptions = () =>
  [
    { value: 'winget.package', label: displayResourceType('winget.package') },
    { value: 'script.powershell', label: displayResourceType('script.powershell') },
    { value: 'registry.dword', label: displayResourceType('registry.dword') },
    { value: 'windows.registry.value', label: displayResourceType('windows.registry.value') },
    { value: 'windows.registry.key', label: displayResourceType('windows.registry.key') },
    { value: 'windows.service', label: displayResourceType('windows.service') },
    { value: 'windows.feature', label: displayResourceType('windows.feature') },
    { value: 'windows.local_user', label: displayResourceType('windows.local_user') },
    { value: 'windows.local_group', label: displayResourceType('windows.local_group') },
    {
      value: 'windows.local_group_member',
      label: displayResourceType('windows.local_group_member'),
    },
    { value: 'windows.firewall.rule', label: displayResourceType('windows.firewall.rule') },
    { value: 'windows.firewall.profile', label: displayResourceType('windows.firewall.profile') },
    {
      value: 'windows.defender.preference',
      label: displayResourceType('windows.defender.preference'),
    },
    { value: 'windows.bitlocker.volume', label: displayResourceType('windows.bitlocker.volume') },
    { value: 'windows.audit_policy', label: displayResourceType('windows.audit_policy') },
    {
      value: 'windows.user_rights_assignment',
      label: displayResourceType('windows.user_rights_assignment'),
    },
    { value: 'software.library_item', label: displayResourceType('software.library_item') },
  ] as { value: string; label: string }[]
