import { Card, Tabs, Title } from '@mantine/core'
import { useSearchParams } from 'react-router-dom'
import AllLogsTab from './logs/AllLogsTab'
import RunReportsTab from './logs/RunReportsTab'
import AuditTab from './logs/AuditTab'
import { normalizeLogsTab } from './logs/logsUrlState'

export default function LogsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const activeTab = normalizeLogsTab(searchParams.get('tab'))

  const handleTabChange = (value: string | null) => {
    const next = new URLSearchParams(searchParams)
    if (value) {
      next.set('tab', value)
    } else {
      next.delete('tab')
    }
    setSearchParams(next)
  }

  return (
    <Card withBorder radius="lg" padding="md">
      <Title order={2} m={0} fz={18} c="#1F2937" mb="sm">
        Runs & Logs
      </Title>

      <Tabs value={activeTab} onChange={handleTabChange} keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="runs">Runs</Tabs.Tab>
          <Tabs.Tab value="logs">All Logs</Tabs.Tab>
          <Tabs.Tab value="audit">Audit Events</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="runs" pt="md">
          <RunReportsTab />
        </Tabs.Panel>
        <Tabs.Panel value="logs" pt="md">
          <AllLogsTab />
        </Tabs.Panel>
        <Tabs.Panel value="audit" pt="md">
          <AuditTab />
        </Tabs.Panel>
      </Tabs>
    </Card>
  )
}
