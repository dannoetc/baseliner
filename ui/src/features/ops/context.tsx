import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient, type UseQueryResult } from '@tanstack/react-query'
import { loadSession, saveSession } from '../../lib/auth'
import * as adminApi from '../../lib/adminApi'

export type OpsContextValue = {
  session: ReturnType<typeof loadSession>
  whoamiQ: UseQueryResult<adminApi.AdminWhoAmI>
  tenantsQ: UseQueryResult<adminApi.TenantSummary[]>
  isSuperadmin: boolean
  isTenantAdmin: boolean
  hasAdminAccess: boolean
  selectedTenantId: string | null
  setSelectedTenantId: (tenantId: string | null) => void
  tenantOptions: { value: string; label: string }[]
  refreshTenants: () => Promise<void>
}

const OpsContext = createContext<OpsContextValue | null>(null)

export function OpsProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient()
  const session = loadSession()

  const whoamiQ = useQuery({
    queryKey: ['ops', 'whoami'],
    queryFn: adminApi.adminWhoami,
    enabled: !!session,
    staleTime: 30_000,
  })

  const isSuperadmin =
    (whoamiQ.data?.admin_key?.scope ?? '') === 'superadmin' || !!whoamiQ.data?.oidc_admin
  const isTenantAdmin =
    (whoamiQ.data?.admin_key?.scope ?? '') === 'tenant_admin' && !whoamiQ.data?.oidc_admin
  const hasAdminAccess = isSuperadmin || isTenantAdmin

  const tenantsQ = useQuery({
    queryKey: ['ops', 'tenants'],
    queryFn: adminApi.listTenants,
    enabled: !!session && isSuperadmin,
    staleTime: 15_000,
  })

  const [selectedTenantId, setSelectedTenantId] = useState<string | null>(session?.tenantId ?? null)

  useEffect(() => {
    if (!session || !selectedTenantId || session.tenantId === selectedTenantId) return
    saveSession({ ...session, tenantId: selectedTenantId })
  }, [selectedTenantId, session])

  useEffect(() => {
    if (isSuperadmin) return
    const effectiveTenant = whoamiQ.data?.effective_tenant_id ?? whoamiQ.data?.tenant_id ?? null
    if (effectiveTenant && selectedTenantId !== effectiveTenant) setSelectedTenantId(effectiveTenant)
  }, [isSuperadmin, selectedTenantId, whoamiQ.data?.effective_tenant_id, whoamiQ.data?.tenant_id])

  useEffect(() => {
    if (selectedTenantId) return
    const first = tenantsQ.data?.[0]?.id
    if (first) setSelectedTenantId(first)
  }, [tenantsQ.data, selectedTenantId])

  const tenantOptions = useMemo(() => {
    if (isSuperadmin) {
      return (tenantsQ.data ?? []).map((t) => ({
        value: t.id,
        label: `${t.name} (${t.id.slice(0, 8)}…)`,
      }))
    }
    const tenantId = whoamiQ.data?.effective_tenant_id ?? whoamiQ.data?.tenant_id ?? ''
    if (!tenantId) return []
    return [{ value: tenantId, label: `Current tenant (${tenantId.slice(0, 8)}…)` }]
  }, [isSuperadmin, tenantsQ.data, whoamiQ.data?.effective_tenant_id, whoamiQ.data?.tenant_id])

  const refreshTenants = async () => {
    await queryClient.invalidateQueries({ queryKey: ['ops', 'tenants'] })
  }

  const value: OpsContextValue = {
    session,
    whoamiQ,
    tenantsQ,
    isSuperadmin,
    isTenantAdmin,
    hasAdminAccess,
    selectedTenantId,
    setSelectedTenantId,
    tenantOptions,
    refreshTenants,
  }

  return <OpsContext.Provider value={value}>{children}</OpsContext.Provider>
}

export function useOpsContext() {
  const ctx = useContext(OpsContext)
  if (!ctx) throw new Error('useOpsContext must be used within OpsProvider')
  return ctx
}
