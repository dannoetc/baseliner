import { useMemo } from 'react'
import { useLocalStorage } from '@mantine/hooks'

/**
 * Lightweight "pin" mechanism.
 *
 * We keep pins client-side (localStorage) so the UX works even before we add
 * a server-side favorites model.
 */
export function usePinnedIds(storageKey: string) {
  const [pinned, setPinned] = useLocalStorage<string[]>({
    key: storageKey,
    defaultValue: []
  })

  const pinnedSet = useMemo(() => new Set(pinned), [pinned])

  const isPinned = (id: string) => pinned.includes(id)

  const togglePinned = (id: string) => {
    setPinned((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id)
      return [...prev, id]
    })
  }

  return { pinned, pinnedSet, isPinned, togglePinned }
}