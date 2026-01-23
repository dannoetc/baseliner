import { useQuery } from '@tanstack/react-query'
import { Modal, Stack, Text, Loader, Alert, Code, Box, Badge } from '@mantine/core'
import { IconAlertCircle } from '@tabler/icons-react'
import { dynamicGroupsApi } from '../../lib/dynamicGroupsApi'

export type WhyModalProps = {
    opened: boolean
    onClose: () => void
    groupId: string | null
    deviceId: string | null
}

function renderEvaluation(evaluation: any, depth = 0): React.ReactElement {
    if (!evaluation || typeof evaluation !== 'object') {
        return (
            <Text size="sm" c="dimmed" style={{ marginLeft: depth * 16 }}>
                {String(evaluation)}
            </Text>
        )
    }

    const { rule, matched, operator, field, value, clauses, clause } = evaluation

    if (rule === 'and' || rule === 'or') {
        return (
            <Box key={depth} style={{ marginLeft: depth * 16 }}>
                <Badge size="sm" color={matched ? 'green' : 'red'} mb="xs">
                    {rule.toUpperCase()} {matched ? '✓' : '✗'}
                </Badge>
                <Stack gap="xs">
                    {Array.isArray(clauses) &&
                        clauses.map((c: any, i: number) => <div key={i}>{renderEvaluation(c, depth + 1)}</div>)}
                </Stack>
            </Box>
        )
    }

    if (rule === 'not') {
        return (
            <Box key={depth} style={{ marginLeft: depth * 16 }}>
                <Badge size="sm" color={matched ? 'green' : 'red'} mb="xs">
                    NOT {matched ? '✓' : '✗'}
                </Badge>
                {clause && <div>{renderEvaluation(clause, depth + 1)}</div>}
            </Box>
        )
    }

    if (rule === 'comparison') {
        return (
            <Box key={depth} style={{ marginLeft: depth * 16 }}>
                <Text size="sm">
                    <Badge size="xs" color={matched ? 'green' : 'red'} mr="xs">
                        {matched ? '✓' : '✗'}
                    </Badge>
                    <Code>{field}</Code> <strong>{operator}</strong> <Code>{JSON.stringify(value)}</Code>
                </Text>
            </Box>
        )
    }

    return (
        <Box key={depth} style={{ marginLeft: depth * 16 }}>
            <Text size="sm" c="dimmed">
                Unknown rule: {rule}
            </Text>
            <Code block>{JSON.stringify(evaluation, null, 2)}</Code>
        </Box>
    )
}

export default function WhyModal({ opened, onClose, groupId, deviceId }: WhyModalProps) {
    const explainQuery = useQuery({
        queryKey: ['dynamic-group-explain', groupId, deviceId],
        queryFn: () => {
            if (!groupId || !deviceId) throw new Error('Missing group or device ID')
            return dynamicGroupsApi.explainMembership(groupId, deviceId)
        },
        enabled: opened && !!groupId && !!deviceId,
    })

    return (
        <Modal opened={opened} onClose={onClose} title="Membership Explanation" size="lg">
            <Stack gap="md">
                {explainQuery.isLoading && <Loader size="sm" />}

                {explainQuery.isError && (
                    <Alert color="red" title="Error" icon={<IconAlertCircle size={16} />}>
                        {(explainQuery.error as any)?.detail?.detail ||
                            (explainQuery.error as any)?.detail ||
                            (explainQuery.error as any)?.message ||
                            'Failed to explain membership'}
                    </Alert>
                )}

                {explainQuery.data && (
                    <>
                        <Box>
                            <Text size="sm" c="dimmed" mb="xs">
                                Overall Result
                            </Text>
                            <Badge size="lg" color={explainQuery.data.matched ? 'green' : 'red'}>
                                {explainQuery.data.matched ? 'MATCHED' : 'NOT MATCHED'}
                            </Badge>
                        </Box>

                        {explainQuery.data.evaluated_at && (
                            <Text size="xs" c="dimmed">
                                Evaluated at: {new Date(explainQuery.data.evaluated_at).toLocaleString()}
                            </Text>
                        )}

                        <Box>
                            <Text size="sm" fw={500} mb="xs">
                                Rule Evaluation
                            </Text>
                            {renderEvaluation(explainQuery.data.evaluation)}
                        </Box>
                    </>
                )}
            </Stack>
        </Modal>
    )
}
