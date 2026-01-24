import { apiFetch } from './api'

// ===========================
// Type Definitions
import { loadSession } from './auth'

// Helper to get tenant ID from session
function getTenantId(): string {
    const session = loadSession()
    if (!session?.tenantId) {
        throw new Error('No tenant ID in session')
    }
    return session.tenantId
}
// ===========================

export type RuleOperator =
    | 'eq'
    | 'ne'
    | 'lt'
    | 'gt'
    | 'lte'
    | 'gte'
    | 'contains'
    | 'not_contains'
    | 'in'
    | 'not_in'
    | 'exists'
    | 'not_exists'
    | 'regex'
    | 'semver_eq'
    | 'semver_gt'
    | 'semver_gte'
    | 'semver_lt'
    | 'semver_lte'
    | 'within_last'
    | 'older_than'

export type BaseRule = {
    rule: string
}

export type ComparisonRule = BaseRule & {
    rule: 'comparison'
    operator: RuleOperator
    field: string
    value: any
}

export type AndRule = BaseRule & {
    rule: 'and'
    clauses: Rule[]
}

export type OrRule = BaseRule & {
    rule: 'or'
    clauses: Rule[]
}

export type NotRule = BaseRule & {
    rule: 'not'
    clause: Rule
}

export type Rule = ComparisonRule | AndRule | OrRule | NotRule

export type DynamicGroupSummary = {
    id: string
    name: string
    description?: string | null
    expression_ast: Record<string, any>
    owner?: string | null
    priority: number
    is_active?: boolean
    active?: boolean
    membership_mode?: 'static' | 'dynamic'
    version: number
    created_at: string
    updated_at: string
    tenant_id: string
}

export type DynamicGroupMembership = {
    group_id: string
    device_id: string
    matched: boolean
    matched_at?: string | null
    reason?: Record<string, any> | null
    version: number
    id?: string  // optional for compatibility
}

export type DynamicGroupMembershipWithDevice = DynamicGroupMembership & {
    device?: {
        id: string
        hostname?: string | null
        device_key?: string | null
        os?: string | null
        os_version?: string | null
        arch?: string | null
        last_seen_at?: string | null
    }
}

export type CreateDynamicGroupRequest = {
    name: string
    description?: string | null
    expression_ast: Rule
    owner?: string | null
    priority?: number
    active?: boolean
}

export type UpdateDynamicGroupRequest = {
    name?: string | null
    description?: string | null
    expression_ast?: Rule | null
    owner?: string | null
    priority?: number | null
    active?: boolean | null
}

export type PreviewGroupRequest = {
    expression_ast: Rule
    limit?: number
}

export type PreviewGroupResponse = {
    matched_device_ids: string[]
    total_matched?: number
    sample_size?: number
}

export type MembershipsListResponse = {
    memberships: DynamicGroupMembership[]
    total?: number
    limit: number
    offset: number
}

export type ExplainMembershipResponse = {
    group_id: string
    device_id: string
    matched: boolean
    evaluation: Record<string, any>
    evaluated_at?: string
}

export type GroupsListResponse = {
    groups: DynamicGroupSummary[]
    total: number
}

// ===========================
// API Functions
// ===========================

export const dynamicGroupsApi = {
    /**
     * List all groups (both static and dynamic)
     */
    listGroups: async (params?: { limit?: number; offset?: number; membership_mode?: string }): Promise<GroupsListResponse> => {
        const tenantId = getTenantId()
        const qs = new URLSearchParams()
        // Only filter by membership_mode if explicitly provided
        if (params?.membership_mode) {
            qs.set('membership_mode', params.membership_mode)
        }
        if (params?.limit !== undefined) qs.set('limit', String(params.limit))
        if (params?.offset !== undefined) qs.set('offset', String(params.offset))
        const query = qs.toString() ? `?${qs.toString()}` : ''
        const response = await apiFetch<{ items: DynamicGroupSummary[]; total?: number }>(
            `/api/v1/admin/tenants/${tenantId}/device-groups${query}`
        )
        return {
            groups: response.items || [],
            total: response.total || response.items?.length || 0,
        }
    },

    /**
     * Get a dynamic group by ID
     */
    getGroup: async (groupId: string): Promise<DynamicGroupSummary> => {
        return apiFetch<DynamicGroupSummary>(`/api/v1/groups/${groupId}`)
    },

    /**
     * Create a new dynamic group
     */
    createGroup: async (payload: CreateDynamicGroupRequest): Promise<DynamicGroupSummary> => {
        const body = {
            name: payload.name,
            description: payload.description,
            expression_ast: payload.expression_ast,
            owner: payload.owner,
            priority: payload.priority,
            active: payload.active,
        }
        return apiFetch<DynamicGroupSummary>(`/api/v1/groups`, {
            method: 'POST',
            body: JSON.stringify(body),
        })
    },

    /**
     * Update an existing dynamic group
     */
    updateGroup: async (groupId: string, payload: UpdateDynamicGroupRequest): Promise<DynamicGroupSummary> => {
        return apiFetch<DynamicGroupSummary>(`/api/v1/groups/${groupId}`, {
            method: 'PUT',
            body: JSON.stringify(payload),
        })
    },

    /**
     * Delete a dynamic group
     */
    deleteGroup: async (groupId: string): Promise<void> => {
        return apiFetch<void>(`/api/v1/groups/${groupId}`, {
            method: 'DELETE',
        })
    },

    /**
     * Preview which devices would match the given expression
     */
    previewGroup: async (payload: PreviewGroupRequest): Promise<PreviewGroupResponse> => {
        return apiFetch<PreviewGroupResponse>(`/api/v1/groups/preview`, {
            method: 'POST',
            body: JSON.stringify(payload),
        })
    },

    /**
     * Recompute membership for a dynamic group
     */
    recomputeGroup: async (groupId: string): Promise<{ matched: number }> => {
        return apiFetch<{ matched: number }>(`/api/v1/groups/${groupId}/recompute`, {
            method: 'POST',
        })
    },

    /**
     * List memberships for a dynamic group
     */
    listMemberships: async (
        groupId: string,
        params?: { limit?: number; offset?: number }
    ): Promise<MembershipsListResponse> => {
        const qs = new URLSearchParams()
        if (params?.limit !== undefined) qs.set('limit', String(params.limit))
        if (params?.offset !== undefined) qs.set('offset', String(params.offset))
        const query = qs.toString() ? `?${qs.toString()}` : ''
        const response = await apiFetch<{ items: any[]; limit: number; offset: number }>(
            `/api/v1/groups/${groupId}/devices${query}`
        )
        return {
            memberships: response.items || [],
            total: response.items?.length || 0,
            limit: response.limit || params?.limit || 20,
            offset: response.offset || params?.offset || 0,
        }
    },

    /**
     * Explain why a device is in a group (or why not)
     */
    explainMembership: async (groupId: string, deviceId: string): Promise<ExplainMembershipResponse> => {
        const response = await apiFetch<any>(
            `/api/v1/groups/${groupId}/devices/${deviceId}/why`
        )
        return {
            group_id: response.group_id,
            device_id: response.device_id,
            matched: response.matched,
            evaluation: response.reason || {},
            evaluated_at: response.matched_at,
        }
    },
}
