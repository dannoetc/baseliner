import { describe, it, expect } from 'vitest'
import type { Rule, ComparisonRule, AndRule, OrRule, NotRule } from '../../lib/dynamicGroupsApi'

describe('Dynamic Groups Rule AST', () => {
    it('should create a valid comparison rule', () => {
        const rule: ComparisonRule = {
            rule: 'comparison',
            operator: 'eq',
            field: 'device.hostname',
            value: 'server-01',
        }

        expect(rule.rule).toBe('comparison')
        expect(rule.operator).toBe('eq')
        expect(rule.field).toBe('device.hostname')
        expect(rule.value).toBe('server-01')
    })

    it('should create a valid AND rule with multiple clauses', () => {
        const rule: AndRule = {
            rule: 'and',
            clauses: [
                {
                    rule: 'comparison',
                    operator: 'eq',
                    field: 'device.os',
                    value: 'windows',
                },
                {
                    rule: 'comparison',
                    operator: 'gte',
                    field: 'device.agent_version',
                    value: '1.0.0',
                },
            ],
        }

        expect(rule.rule).toBe('and')
        expect(rule.clauses).toHaveLength(2)
        expect(rule.clauses[0].rule).toBe('comparison')
    })

    it('should create a valid OR rule', () => {
        const rule: OrRule = {
            rule: 'or',
            clauses: [
                {
                    rule: 'comparison',
                    operator: 'contains',
                    field: 'device.hostname',
                    value: 'prod',
                },
                {
                    rule: 'comparison',
                    operator: 'contains',
                    field: 'device.hostname',
                    value: 'production',
                },
            ],
        }

        expect(rule.rule).toBe('or')
        expect(rule.clauses).toHaveLength(2)
    })

    it('should create a valid NOT rule', () => {
        const rule: NotRule = {
            rule: 'not',
            clause: {
                rule: 'comparison',
                operator: 'eq',
                field: 'device.os',
                value: 'linux',
            },
        }

        expect(rule.rule).toBe('not')
        expect(rule.clause.rule).toBe('comparison')
    })

    it('should support nested logical rules', () => {
        const rule: AndRule = {
            rule: 'and',
            clauses: [
                {
                    rule: 'comparison',
                    operator: 'eq',
                    field: 'device.os',
                    value: 'windows',
                },
                {
                    rule: 'or',
                    clauses: [
                        {
                            rule: 'comparison',
                            operator: 'contains',
                            field: 'device.hostname',
                            value: 'server',
                        },
                        {
                            rule: 'comparison',
                            operator: 'contains',
                            field: 'device.hostname',
                            value: 'workstation',
                        },
                    ],
                },
            ],
        }

        expect(rule.rule).toBe('and')
        expect(rule.clauses).toHaveLength(2)
        expect(rule.clauses[1].rule).toBe('or')
        expect((rule.clauses[1] as OrRule).clauses).toHaveLength(2)
    })

    it('should support exists and not_exists operators', () => {
        const existsRule: ComparisonRule = {
            rule: 'comparison',
            operator: 'exists',
            field: 'device.tags.site',
            value: null,
        }

        const notExistsRule: ComparisonRule = {
            rule: 'comparison',
            operator: 'not_exists',
            field: 'device.tags.environment',
            value: null,
        }

        expect(existsRule.operator).toBe('exists')
        expect(notExistsRule.operator).toBe('not_exists')
    })

    it('should support in operator with array value', () => {
        const rule: ComparisonRule = {
            rule: 'comparison',
            operator: 'in',
            field: 'device.os',
            value: ['windows', 'linux', 'macos'],
        }

        expect(rule.operator).toBe('in')
        expect(Array.isArray(rule.value)).toBe(true)
        expect(rule.value).toHaveLength(3)
    })

    it('should support semver operators', () => {
        const rule: ComparisonRule = {
            rule: 'comparison',
            operator: 'semver_gte',
            field: 'device.os_version',
            value: '10.0.19041',
        }

        expect(rule.operator).toBe('semver_gte')
    })

    it('should support temporal operators', () => {
        const withinRule: ComparisonRule = {
            rule: 'comparison',
            operator: 'within_last',
            field: 'device.last_seen_at',
            value: '7d',
        }

        const olderRule: ComparisonRule = {
            rule: 'comparison',
            operator: 'older_than',
            field: 'device.enrolled_at',
            value: '30d',
        }

        expect(withinRule.operator).toBe('within_last')
        expect(olderRule.operator).toBe('older_than')
    })
})
