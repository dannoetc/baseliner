import { useMemo } from 'react'
import { Select } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { api, ScriptLibraryListItem } from '../../lib/api'
import { usePinnedIds } from '../../lib/pins'
import { isCuratedScope, scopeUiLabel } from '../../lib/libraryScope'

type Props = {
  label: string
  value: string | null
  onChange: (value: string | null) => void
  placeholder?: string
  description?: string
  allowClear?: boolean
  onlyActive?: boolean
  language?: string
  scope?: 'local' | 'tenant' | 'global' | 'all'
}

export default function ScriptLibrarySelect({
  label,
  value,
  onChange,
  placeholder = 'Select a script…',
  description,
  allowClear = true,
  onlyActive = true,
  language,
  scope = 'all'
}: Props) {
  const { pinnedSet } = usePinnedIds('baseliner.pins.scriptLibrary')

  const listQuery = useQuery({
    queryKey: ['scriptLibrary', 'list'],
    queryFn: () => api.listScriptLibraryItems({ limit: 500, include_inactive: true })
  })

  const items = (listQuery.data?.items ?? []) as ScriptLibraryListItem[]

  const options = useMemo(() => {
    const normalizedScope = scope === 'tenant' ? 'local' : scope
    let filtered = items
    if (onlyActive) filtered = filtered.filter((it: ScriptLibraryListItem) => it.active)
    if (language) filtered = filtered.filter((it: ScriptLibraryListItem) => it.language === language)
    if (normalizedScope !== 'all') filtered = filtered.filter((it: ScriptLibraryListItem) => it.scope === normalizedScope)

    const sorted = [...filtered].sort((a: ScriptLibraryListItem, b: ScriptLibraryListItem) => {
      const ap = pinnedSet.has(a.id) ? 0 : 1
      const bp = pinnedSet.has(b.id) ? 0 : 1
      if (ap !== bp) return ap - bp
      return a.name.localeCompare(b.name)
    })

    return sorted.map((it) => ({
      value: it.id,
      label: `${it.name} · ${scopeUiLabel(it.scope)}${isCuratedScope(it.scope, it.support_tier) ? ' · Curated' : ''}`
    }))
  }, [items, pinnedSet, onlyActive, language, scope])

  return (
    <Select
      label={label}
      description={description}
      data={options}
      value={value}
      onChange={onChange}
      searchable
      clearable={allowClear}
      placeholder={placeholder}
      nothingFoundMessage={listQuery.isLoading ? 'Loading…' : 'No scripts found'}
    />
  )
}
