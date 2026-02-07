import { useLocalStorage } from '@mantine/hooks'

export type RevisionDraftItem = {
  id: string
  name: string
  version: string
}

export type RevisionDraft = {
  channel: 'stable' | 'beta'
  notes: string
  scripts: RevisionDraftItem[]
  software: RevisionDraftItem[]
}

const DEFAULT_DRAFT: RevisionDraft = {
  channel: 'stable',
  notes: '',
  scripts: [],
  software: [],
}

export function useRevisionDraft() {
  const [draft, setDraft] = useLocalStorage<RevisionDraft>({
    key: 'control-revision-draft',
    defaultValue: DEFAULT_DRAFT,
  })

  const updateDraft = (update: Partial<RevisionDraft>) => {
    setDraft({ ...draft, ...update })
  }

  const addItem = (type: 'scripts' | 'software', item: RevisionDraftItem) => {
    const existing = draft[type].find((entry) => entry.id === item.id)
    if (existing) {
      updateDraft({
        [type]: draft[type].map((entry) => (entry.id === item.id ? item : entry)),
      })
      return
    }
    updateDraft({ [type]: [...draft[type], item] })
  }

  const removeItem = (type: 'scripts' | 'software', itemId: string) => {
    updateDraft({ [type]: draft[type].filter((entry) => entry.id !== itemId) })
  }

  const reset = () => setDraft(DEFAULT_DRAFT)

  return { draft, updateDraft, addItem, removeItem, reset }
}
