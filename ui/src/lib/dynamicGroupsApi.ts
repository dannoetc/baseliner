import { apiFetch } from './api'

// ===========================
// Type Definitions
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
    version: number
    created_at: string
    updated_at: string
    tenant_id: string
}

export type DynamicGroupMembership = {
    id: string
    tenant_id: string
    group_id: string
    device_id: string
    matched: boolean
    matched_at?: string | null
    reason?: Record<string, any> | null
    version: number
    created_at: string
    updated_at: string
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
    memberships: DynamicGroupMembershipWithDevice[]
    total: number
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
     * List all dynamic groups
     */
    listGroups: async (params?: { limit?: number; offset?: number }): Promise<GroupsListResponse> => {
        const qs = new URLSearchParams()
        if (params?.limit !== undefined) qs.set('limit', String(params.limit))
        if (params?.offset !== undefined) qs.set('offset', String(params.offset))
        const query = qs.toString() ? `?${qs.toString()}` : ''
        return apiFetch<GroupsListResponse>(`/api/v1/groups${query}`)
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
        return apiFetch<DynamicGroupSummary>('/api/v1/groups', {
            method: 'POST',
            body: JSON.stringify(payload),
        })
    },

    /**
     * Update an existing dynamic group
     */
    updateGroup: async (groupId: string, payload: UpdateDynamicGroupRequest): Promise<DynamicGroupSummary> => {
        return apiFetch<DynamicGroupSummary>(`/api/v1/groups/${groupId}`, {
            method: 'PATCH',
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
        return apiFetch<PreviewGroupResponse>('/api/v1/groups/preview', {
            method: 'POST',
            body: JSON.stringify(payload),
        })
    },

    /**
     * Recompute membership for a dynamic group
     */
    recomputeGroup: async (groupId: string): Promise<{ recomputed: number }> => {
        return apiFetch<{ recomputed: number }>(`/api/v1/groups/${groupId}/recompute`, {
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
        return apiFetch<MembershipsListResponse>(`/api/v1/groups/${groupId}/memberships${query}`)
    },

    /**
     * Explain why a device is in a group (or why not)
     */
    explainMembership: async (groupId: string, deviceId: string): Promise<ExplainMembershipResponse> => {
        return apiFetch<ExplainMembershipResponse>(`/api/v1/groups/${groupId}/devices/${deviceId}/why`)
    },
}
