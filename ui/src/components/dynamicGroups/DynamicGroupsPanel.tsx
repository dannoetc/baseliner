import { useState } from 'react'
import { Paper, Title, Tabs, Stack } from '@mantine/core'
import DynamicGroupList from './DynamicGroupList'

export type DynamicGroupsPanelProps = {
    policyId?: string | null
}

export default function DynamicGroupsPanel({ policyId }: DynamicGroupsPanelProps) {
    const [activeTab, setActiveTab] = useState<string | null>('groups')

    return (
        <Paper p="md" withBorder>
            <Stack gap="md">
                <Title order={4}>Dynamic Groups</Title>

                <Tabs value={activeTab} onChange={setActiveTab}>
                    <Tabs.List>
                        <Tabs.Tab value="groups">Manage Groups</Tabs.Tab>
                    </Tabs.List>

                    <Tabs.Panel value="groups" pt="md">
                        <DynamicGroupList />
                    </Tabs.Panel>
                </Tabs>
            </Stack>
        </Paper>
    )
}
