export function looksLikeAdminKey(value: string): boolean {
  const trimmed = value.trim()
  if (!trimmed) return false
  if (trimmed.startsWith('sk_')) return true
  if (trimmed.includes('@')) return false
  return /^[A-Za-z0-9_-]{32,}$/.test(trimmed)
}
