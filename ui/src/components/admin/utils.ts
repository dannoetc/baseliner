/**
 * README: Shared admin dashboard utility helpers.
 * Dependencies: Pure functions only; no React state, network, or query dependencies.
 */
export function splitCsv(input: string): string[] {
  return input
    .split(",")
    .map((v) => v.trim())
    .filter(Boolean);
}

export function formatDateTime(value?: string | null): string {
  if (!value) return "unknown";
  return new Date(value).toLocaleString();
}
