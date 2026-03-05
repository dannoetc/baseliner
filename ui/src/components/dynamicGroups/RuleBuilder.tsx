import { useState, useCallback, useEffect } from 'react'
import {
    Box,
    Button,
    Group,
    Select,
    Stack,
    TextInput,
    NumberInput,
    ActionIcon,
    Paper,
    Text,
    Badge,
} from '@mantine/core'
import { IconPlus, IconTrash } from '@tabler/icons-react'
import type { Rule, RuleOperator, ComparisonRule, AndRule, OrRule, NotRule } from '../../lib/dynamicGroupsApi'

export type RuleBuilderProps = {
    value: Rule
    onChange: (rule: Rule) => void
    depth?: number
}

const FIELD_OPTIONS = [
    { value: 'device.hostname', label: 'Hostname' },
    { value: 'device.device_key', label: 'Device Key' },
    { value: 'device.os', label: 'OS Name' },
    { value: 'device.os_version', label: 'OS Version' },
    { value: 'device.arch', label: 'Architecture' },
    { value: 'device.agent_version', label: 'Agent Version' },
    { value: 'device.last_seen_at', label: 'Last Seen' },
    { value: 'device.enrolled_at', label: 'Enrolled At' },
    { value: 'device.tags', label: 'Tags (JSON)' },
    { value: 'custom', label: 'Custom Attribute…' },
]

const OPERATOR_OPTIONS: { value: RuleOperator; label: string; group: string }[] = [
    { value: 'eq', label: 'equals', group: 'Comparison' },
    { value: 'ne', label: 'not equals', group: 'Comparison' },
    { value: 'lt', label: '<', group: 'Comparison' },
    { value: 'gt', label: '>', group: 'Comparison' },
    { value: 'lte', label: '<=', group: 'Comparison' },
    { value: 'gte', label: '>=', group: 'Comparison' },
    { value: 'contains', label: 'contains', group: 'String' },
    { value: 'not_contains', label: 'not contains', group: 'String' },
    { value: 'in', label: 'in list', group: 'List' },
    { value: 'not_in', label: 'not in list', group: 'List' },
    { value: 'exists', label: 'exists', group: 'Existence' },
    { value: 'not_exists', label: 'not exists', group: 'Existence' },
    { value: 'regex', label: 'matches regex', group: 'String' },
    { value: 'semver_eq', label: 'semver ==', group: 'Semver' },
    { value: 'semver_gt', label: 'semver >', group: 'Semver' },
    { value: 'semver_gte', label: 'semver >=', group: 'Semver' },
    { value: 'semver_lt', label: 'semver <', group: 'Semver' },
    { value: 'semver_lte', label: 'semver <=', group: 'Semver' },
    { value: 'within_last', label: 'within last (duration)', group: 'Temporal' },
    { value: 'older_than', label: 'older than (duration)', group: 'Temporal' },
]

const LOGICAL_RULE_TYPES = [
    { value: 'and', label: 'AND' },
    { value: 'or', label: 'OR' },
    { value: 'not', label: 'NOT' },
]

function RuleBuilder({ value, onChange, depth = 0 }: RuleBuilderProps) {
    // Defensive guard: ensure we always operate on a valid rule
    const defaultRule: ComparisonRule = {
        rule: 'comparison',
        operator: 'eq',
        field: 'device.hostname',
        value: '',
    }
    const current: Rule = (value ?? defaultRule) as Rule
    const isLogical = current.rule === 'and' || current.rule === 'or' || current.rule === 'not'
    const isComparison = current.rule === 'comparison'
    const comparisonField = isComparison ? (current as ComparisonRule).field : defaultRule.field

    const [fieldValue, setFieldValue] = useState(
        FIELD_OPTIONS.find((o) => o.value === comparisonField) ? comparisonField : 'custom'
    )
    const [customField, setCustomField] = useState(
        FIELD_OPTIONS.find((o) => o.value === comparisonField) ? '' : comparisonField
    )

    useEffect(() => {
        if (!isComparison) return
        const isKnown = FIELD_OPTIONS.some((o) => o.value === comparisonField)
        setFieldValue(isKnown ? comparisonField : 'custom')
        setCustomField(isKnown ? '' : comparisonField)
    }, [comparisonField, isComparison])

    const handleChangeRuleType = useCallback(
        (ruleType: string | null) => {
            if (!ruleType) return

            if (ruleType === 'and' || ruleType === 'or') {
                onChange({
                    rule: ruleType,
                    clauses: [
                        {
                            rule: 'comparison',
                            operator: 'eq',
                            field: 'device.hostname',
                            value: '',
                        },
                    ],
                } as AndRule | OrRule)
            } else if (ruleType === 'not') {
                onChange({
                    rule: 'not',
                    clause: {
                        rule: 'comparison',
                        operator: 'eq',
                        field: 'device.hostname',
                        value: '',
                    },
                } as NotRule)
            } else if (ruleType === 'comparison') {
                onChange({
                    rule: 'comparison',
                    operator: 'eq',
                    field: 'device.hostname',
                    value: '',
                } as ComparisonRule)
            }
        },
        [onChange]
    )

    const handleComparisonChange = useCallback(
        (updates: Partial<ComparisonRule>) => {
            if (!isComparison) return
            onChange({ ...(current as ComparisonRule), ...updates })
        },
        [current, onChange, isComparison]
    )

    const handleAddClause = useCallback(() => {
        if (current.rule === 'and' || current.rule === 'or') {
            const newClause: ComparisonRule = {
                rule: 'comparison',
                operator: 'eq',
                field: 'device.hostname',
                value: '',
            }
            const logical = current as AndRule | OrRule
            onChange({
                ...logical,
                clauses: [...logical.clauses, newClause],
            })
        }
    }, [current, onChange])

    const handleRemoveClause = useCallback(
        (index: number) => {
            if (current.rule === 'and' || current.rule === 'or') {
                const logical = current as AndRule | OrRule
                const newClauses = logical.clauses.filter((_, i) => i !== index)
                if (newClauses.length === 0) {
                    // Convert to a simple comparison if no clauses left
                    onChange({
                        rule: 'comparison',
                        operator: 'eq',
                        field: 'device.hostname',
                        value: '',
                    } as ComparisonRule)
                } else {
                    onChange({
                        ...logical,
                        clauses: newClauses,
                    })
                }
            }
        },
        [current, onChange]
    )

    const handleUpdateClause = useCallback(
        (index: number, clause: Rule) => {
            if (current.rule === 'and' || current.rule === 'or') {
                const logical = current as AndRule | OrRule
                const newClauses = [...logical.clauses]
                newClauses[index] = clause
                onChange({
                    ...logical,
                    clauses: newClauses,
                })
            }
        },
        [current, onChange]
    )

    const handleUpdateNotClause = useCallback(
        (clause: Rule) => {
            if (current.rule === 'not') {
                const logical = current as NotRule
                onChange({
                    ...logical,
                    clause,
                })
            }
        },
        [current, onChange]
    )

    const bgColor = depth % 2 === 0 ? 'gray.0' : 'gray.1'
    const indent = depth * 16

    if (isComparison) {
        const comp = current as ComparisonRule

        const handleFieldChange = (newField: string | null) => {
            if (!newField) return
            setFieldValue(newField)
            if (newField === 'custom') {
                setCustomField(comp.field)
            } else {
                handleComparisonChange({ field: newField })
            }
        }

        const handleCustomFieldChange = (newCustomField: string) => {
            setCustomField(newCustomField)
            handleComparisonChange({ field: newCustomField })
        }

        const needsNoValue = comp.operator === 'exists' || comp.operator === 'not_exists'
        const needsListValue = comp.operator === 'in' || comp.operator === 'not_in'
        const needsNumberValue = comp.operator === 'lt' || comp.operator === 'gt' || comp.operator === 'lte' || comp.operator === 'gte'

        return (
            <Paper p="sm" bg={bgColor} style={{ marginLeft: indent }}>
                <Stack gap="xs">
                    <Group gap="xs" wrap="nowrap">
                        <Badge size="sm" color="blue">
                            IF
                        </Badge>
                        <Select
                            size="xs"
                            placeholder="Field"
                            data={FIELD_OPTIONS}
                            value={fieldValue}
                            onChange={handleFieldChange}
                            style={{ flex: 1, minWidth: 120 }}
                        />
                        <Select
                            size="xs"
                            placeholder="Operator"
                            data={OPERATOR_OPTIONS.map((o) => ({ value: o.value, label: o.label }))}
                            value={comp.operator}
                            onChange={(val) => handleComparisonChange({ operator: val as RuleOperator })}
                            style={{ flex: 1, minWidth: 120 }}
                        />
                        {!needsNoValue &&
                            (needsNumberValue ? (
                                <NumberInput
                                    size="xs"
                                    placeholder="Value"
                                    value={typeof comp.value === 'number' ? comp.value : 0}
                                    onChange={(val) => handleComparisonChange({ value: val })}
                                    style={{ flex: 1, minWidth: 80 }}
                                />
                            ) : (
                                <TextInput
                                    size="xs"
                                    placeholder={needsListValue ? 'Comma-separated values' : 'Value'}
                                    value={
                                        needsListValue && Array.isArray(comp.value)
                                            ? comp.value.join(',')
                                            : typeof comp.value === 'string'
                                                ? comp.value
                                                : ''
                                    }
                                    onChange={(e) => {
                                        const val = e.currentTarget.value
                                        handleComparisonChange({
                                            value: needsListValue ? val.split(',').map((v) => v.trim()) : val,
                                        })
                                    }}
                                    style={{ flex: 1, minWidth: 120 }}
                                />
                            ))}
                        <Select
                            size="xs"
                            placeholder="Change to..."
                            data={LOGICAL_RULE_TYPES}
                            value={null}
                            onChange={handleChangeRuleType}
                            style={{ minWidth: 100 }}
                        />
                    </Group>
                    {fieldValue === 'custom' && (
                        <TextInput
                            size="xs"
                            label="Custom field path"
                            placeholder="e.g., device_attributes.custom_key"
                            value={customField}
                            onChange={(e) => handleCustomFieldChange(e.currentTarget.value)}
                        />
                    )}
                </Stack>
            </Paper>
        )
    }

    if (current.rule === 'and' || current.rule === 'or') {
        const logical = current as AndRule | OrRule
        const clauses = Array.isArray(logical.clauses) ? logical.clauses : []
        return (
            <Paper p="sm" bg={bgColor} style={{ marginLeft: indent }}>
                <Stack gap="xs">
                    <Group gap="xs" justify="space-between">
                        <Group gap="xs">
                            <Badge size="sm" color={current.rule === 'and' ? 'green' : 'orange'}>
                                {current.rule.toUpperCase()}
                            </Badge>
                            <Text size="xs" c="dimmed">
                                All conditions must {current.rule === 'and' ? 'match' : 'match (any)'}
                            </Text>
                        </Group>
                        <Group gap="xs">
                            <Button size="xs" variant="light" leftSection={<IconPlus size={14} />} onClick={handleAddClause}>
                                Add condition
                            </Button>
                            <Select
                                size="xs"
                                placeholder="Change to..."
                                data={LOGICAL_RULE_TYPES.filter((t) => t.value !== current.rule)}
                                value={null}
                                onChange={handleChangeRuleType}
                                style={{ minWidth: 100 }}
                            />
                        </Group>
                    </Group>
                    <Stack gap="xs">
                        {clauses.map((clause, index) => (
                            <Box key={index} style={{ position: 'relative' }}>
                                <Group gap="xs" align="flex-start" wrap="nowrap">
                                    <Box style={{ flex: 1 }}>
                                        <RuleBuilder value={clause} onChange={(c) => handleUpdateClause(index, c)} depth={depth + 1} />
                                    </Box>
                                    <ActionIcon
                                        size="sm"
                                        color="red"
                                        variant="subtle"
                                        onClick={() => handleRemoveClause(index)}
                                        style={{ marginTop: 4 }}
                                        aria-label="Remove condition"
                                    >
                                        <IconTrash size={16} />
                                    </ActionIcon>
                                </Group>
                            </Box>
                        ))}
                    </Stack>
                </Stack>
            </Paper>
        )
    }

    if (current.rule === 'not') {
        const notRule = current as NotRule
        return (
            <Paper p="sm" bg={bgColor} style={{ marginLeft: indent }}>
                <Stack gap="xs">
                    <Group gap="xs" justify="space-between">
                        <Badge size="sm" color="red">
                            NOT
                        </Badge>
                        <Select
                            size="xs"
                            placeholder="Change to..."
                            data={LOGICAL_RULE_TYPES.filter((t) => t.value !== 'not')}
                            value={null}
                            onChange={handleChangeRuleType}
                            style={{ minWidth: 100 }}
                        />
                    </Group>
                    <RuleBuilder value={notRule.clause} onChange={handleUpdateNotClause} depth={depth + 1} />
                </Stack>
            </Paper>
        )
    }

    return (
        <Paper p="sm" bg={bgColor} style={{ marginLeft: indent }}>
            <Text size="sm" c="dimmed">
                Unknown rule type
            </Text>
        </Paper>
    )
}

export default RuleBuilder
