export type LogsTabValue = 'runs' | 'logs' | 'audit'

const VALID_TABS: LogsTabValue[] = ['runs', 'logs', 'audit']
const LEGACY_TAB_MAP: Record<string, LogsTabValue> = {
  all: 'logs',
}

export function normalizeLogsTab(value: string | null): LogsTabValue {
  if (!value) return 'runs'
  const normalized = LEGACY_TAB_MAP[value] ?? value
  if (VALID_TABS.includes(normalized as LogsTabValue)) {
    return normalized as LogsTabValue
  }
  return 'runs'
}
