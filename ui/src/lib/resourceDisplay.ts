const RESOURCE_TYPE_LABELS: Record<string, string> = {
  'winget.package': 'WinGet Package',
  'script.powershell': 'PowerShell Script',
  'registry.dword': 'Registry DWORD',
  'windows.firewall.profile': 'Windows Firewall Profile',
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
    { value: 'windows.firewall.profile', label: displayResourceType('windows.firewall.profile') },
    {
      value: 'windows.user_rights_assignment',
      label: displayResourceType('windows.user_rights_assignment'),
    }
  ] as { value: string; label: string }[]
