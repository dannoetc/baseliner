import { Card, Tabs, Title } from '@mantine/core'
import { useLocation, useNavigate } from 'react-router-dom'
import ScriptLibraryPage from './ScriptLibraryPage'
import SoftwareLibraryPage from './SoftwareLibraryPage'
import workspace from '../styles/workspaceChrome.module.css'

type LibraryTab = 'software' | 'scripts'

function getTab(search: string): LibraryTab {
  const params = new URLSearchParams(search)
  const tab = params.get('tab')
  return tab === 'scripts' ? 'scripts' : 'software'
}

export default function LibraryCenterPage() {
  const location = useLocation()
  const navigate = useNavigate()
  const tab = getTab(location.search)

  const handleTabChange = (value: string | null) => {
    if (!value || (value !== 'software' && value !== 'scripts')) return
    const params = new URLSearchParams(location.search)
    params.set('tab', value)
    navigate({ pathname: location.pathname, search: params.toString() }, { replace: true })
  }

  return (
    <Tabs value={tab} onChange={handleTabChange} keepMounted={false}>
      <Card className={workspace.heroCard} padding="lg">
        <Title order={1} className={workspace.pageTitle} mb="sm">Library</Title>
        <Tabs.List>
          <Tabs.Tab value="software">Software</Tabs.Tab>
          <Tabs.Tab value="scripts">Scripts</Tabs.Tab>
        </Tabs.List>
      </Card>

      <Tabs.Panel value="software" pt="md">
        <SoftwareLibraryPage />
      </Tabs.Panel>
      <Tabs.Panel value="scripts" pt="md">
        <ScriptLibraryPage />
      </Tabs.Panel>
    </Tabs>
  )
}
