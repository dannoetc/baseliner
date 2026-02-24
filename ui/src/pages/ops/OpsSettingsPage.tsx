import { Alert } from '@mantine/core'
import GlobalOidcPanel from '../../components/admin/GlobalOidcPanel'
import { useOpsContext } from '../../features/ops/context'

export default function OpsSettingsPage() {
  const { isSuperadmin } = useOpsContext()

  if (!isSuperadmin) {
    return <Alert color="yellow" title="Unavailable">Tenant admins cannot modify global settings.</Alert>
  }

  return <GlobalOidcPanel />
}
