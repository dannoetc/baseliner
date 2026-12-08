export function relativeTimeLabel(value?: string | null): string {
  const timestamp = value ? Date.parse(value) : NaN
  if (!Number.isFinite(timestamp)) return '—'

  const seconds = Math.floor((Date.now() - timestamp) / 1000)
  if (seconds < 0) return 'just now'
  if (seconds < 60) return `${seconds}s ago`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
}
