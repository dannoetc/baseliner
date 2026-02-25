export type LibraryScopeValue = "global" | "local" | "tenant" | "all" | string | null | undefined;

export function normalizeLibraryScope(scope: LibraryScopeValue): "global" | "local" | "all" {
  if (scope === "global") return "global";
  if (scope === "all") return "all";
  return "local";
}

export function scopeUiLabel(scope: LibraryScopeValue): string {
  return normalizeLibraryScope(scope) === "global" ? "Shared" : "Tenant";
}

export function scopeUiDescription(scope: LibraryScopeValue): string {
  return normalizeLibraryScope(scope) === "global"
    ? "Shared across tenants in this instance."
    : "Visible only to the current tenant.";
}

export function isCuratedScope(scope: LibraryScopeValue, supportTier?: string | null): boolean {
  return normalizeLibraryScope(scope) === "global" && (supportTier || "").toLowerCase() === "supported";
}
