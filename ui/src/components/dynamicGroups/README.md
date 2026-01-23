# Dynamic Device Groups UI

This directory contains the UI components for managing Dynamic Device Groups within the Baseliner platform.

## Overview

Dynamic Groups allow administrators to define device groups using flexible rule-based expressions that automatically evaluate and update membership based on device attributes.

## Components

### Core Components

- **DynamicGroupsPanel** - Main panel integrated into PolicyDetail page's Targets tab
- **DynamicGroupList** - Table view of all dynamic groups with CRUD operations
- **DynamicGroupEditor** - Modal for creating/editing dynamic groups with rule builder
- **RuleBuilder** - Interactive rule builder that generates AST expressions
- **DynamicGroupMembershipTable** - Shows devices that match a group
- **WhyModal** - Explains why a device matches or doesn't match a group

### API Integration

The `dynamicGroupsApi.ts` module provides typed wrappers for all backend endpoints:

- `listGroups()` - Get all dynamic groups
- `getGroup(id)` - Get a specific group
- `createGroup(payload)` - Create a new group
- `updateGroup(id, payload)` - Update an existing group
- `deleteGroup(id)` - Delete a group
- `previewGroup(expression)` - Preview which devices would match
- `recomputeGroup(id)` - Manually recompute membership
- `listMemberships(groupId)` - Get member devices
- `explainMembership(groupId, deviceId)` - Get explanation for why a device is/isn't a member

## Rule Builder

The Rule Builder supports creating complex expressions using:

### Logical Operators
- **AND** - All conditions must match
- **OR** - Any condition must match
- **NOT** - Negate the condition

### Comparison Operators
- `eq`, `ne` - Equality/inequality
- `lt`, `gt`, `lte`, `gte` - Numeric comparisons
- `contains`, `not_contains` - String matching
- `in`, `not_in` - List membership
- `exists`, `not_exists` - Field existence
- `regex` - Regular expression matching

### Specialized Operators
- `semver_*` - Semantic version comparisons
- `within_last`, `older_than` - Temporal comparisons

### Supported Fields

Pre-configured fields:
- `device.hostname`
- `device.device_key`
- `device.os`
- `device.os_version`
- `device.arch`
- `device.agent_version`
- `device.last_seen_at`
- `device.enrolled_at`
- `device.tags`

Custom attributes via `device_attributes.<key>` path.

## Usage

### Integration in PolicyDetail

The DynamicGroupsPanel is integrated into the PolicyDetail page under the "Targets" tab:

```tsx
import DynamicGroupsPanel from '../components/dynamicGroups/DynamicGroupsPanel'

// In PolicyDetail component
<Tabs.Panel value="targets" pt="md">
  {/* existing targets UI */}
  <DynamicGroupsPanel policyId={policyId} />
</Tabs.Panel>
```

### Creating a Dynamic Group

1. Navigate to a policy's Targets tab
2. Scroll to the Dynamic Groups section
3. Click "Create Dynamic Group"
4. Build your rule expression using the visual builder
5. Preview matches to verify
6. Save (optionally Save & Recompute)

### Workflow

1. **Create** - Define group name, description, and rule expression
2. **Preview** - See which devices currently match (up to 10 sample devices shown)
3. **Save** - Persist the group configuration
4. **Recompute** - Manually trigger membership evaluation
5. **View Members** - See all devices in the group
6. **Explain** - Understand why specific devices match or don't match

## Rule AST Format

Rules are represented as JSON AST (Abstract Syntax Tree):

```typescript
// Simple comparison
{
  "rule": "comparison",
  "operator": "eq",
  "field": "device.os",
  "value": "windows"
}

// AND rule
{
  "rule": "and",
  "clauses": [
    {
      "rule": "comparison",
      "operator": "eq",
      "field": "device.os",
      "value": "windows"
    },
    {
      "rule": "comparison",
      "operator": "semver_gte",
      "field": "device.os_version",
      "value": "10.0.19041"
    }
  ]
}

// NOT rule
{
  "rule": "not",
  "clause": {
    "rule": "comparison",
    "operator": "contains",
    "field": "device.hostname",
    "value": "test"
  }
}
```

## Testing

Unit tests are provided for:
- Rule AST structure validation (`RuleBuilder.test.ts`)
- Component rendering (`WhyModal.test.tsx`)

Run tests:
```bash
npm test
```

## Future Enhancements

Potential improvements:
- Bulk operations (multi-select devices/groups)
- Group templates/presets
- Advanced field autocomplete with schema discovery
- Rule validation before save
- Membership change history/audit log
- Scheduled recompute
- Policy attachment directly from group editor

## Backend Compatibility

This UI expects the following backend endpoints (all under `/api/v1/groups`):
- `GET /` - List groups
- `POST /` - Create group
- `GET /{id}` - Get group
- `PATCH /{id}` - Update group  
- `DELETE /{id}` - Delete group
- `POST /preview` - Preview matches
- `POST /{id}/recompute` - Recompute membership
- `GET /{id}/memberships` - List memberships
- `GET /{id}/devices/{device_id}/why` - Explain membership

All endpoints require admin authentication via `X-Admin-Key` or OIDC session.
