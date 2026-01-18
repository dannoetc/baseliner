import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Card, Divider, Group, Stack, Text, TextInput, Title } from '@mantine/core'
import { apiBaseUrl } from '../lib/config'
import { saveSession } from '../lib/auth'

export default function LoginPage() {

const joinApiUrl = (baseUrl: string, path: string) => {
  const base = String(baseUrl || '').replace(/\/$/, '')
  let p = String(path || '')
  if (base.endsWith('/api') && p.startsWith('/api/')) {
    p = p.slice(4)
  }
  return base + p
}

  const nav = useNavigate()
  const [baseUrl, setBaseUrl] = useState<string>(() => {
    return localStorage.getItem('baseliner.apiBaseUrl') || apiBaseUrl()
  })
  const [adminKey, setAdminKey] = useState<string>(() => localStorage.getItem('baseliner.adminKey') || '')
  const [tenantId, setTenantId] = useState<string>(() => localStorage.getItem('baseliner.tenantId') || '')
  const [ssoTenantId, setSsoTenantId] = useState<string>(() => localStorage.getItem('baseliner.tenantId') || '')
  const [status, setStatus] = useState<string>('')
  const [busy, setBusy] = useState(false)

  async function verify() {
    setBusy(true)
    setStatus('Checking /api/v1/admin/whoami...')
    try {
      // Call directly so we can validate before saving
      const headers = new Headers()
      headers.set('X-Admin-Key', adminKey)
      if (tenantId.trim()) headers.set('X-Tenant-ID', tenantId.trim())
      const resp = await fetch(joinApiUrl(baseUrl, '/api/v1/admin/whoami'), { headers })
      const text = await resp.text()
      if (!resp.ok) {
        throw new Error(text || `HTTP ${resp.status}`)
      }
      saveSession({ apiBaseUrl: baseUrl.replace(/\/$/, ''), adminKey, tenantId: tenantId.trim() || undefined })
      setStatus('OK')
      nav('/dashboard')
    } catch (e: any) {
      setStatus(`Login failed: ${e?.message || String(e)}`)
    } finally {
      setBusy(false)
    }
  }

  function loginWithSso() {
    const tid = ssoTenantId.trim()
    if (!tid) {
      setStatus('SSO login requires a tenant id.')
      return
    }
    const apiUrl = baseUrl.replace(/\/$/, '')
    saveSession({ apiBaseUrl: apiUrl, tenantId: tid, authMode: 'oidc' })
    const loginUrl = new URL(joinApiUrl(apiUrl, '/auth/login'))
    loginUrl.searchParams.set('tenant_id', tid)
    loginUrl.searchParams.set('next', '/dashboard')
    window.location.assign(loginUrl.toString())
  }

  return (
    <Group justify="center" style={{ minHeight: 'calc(100vh - 32px)', padding: 16, background: '#F3F4F2' }}>
      <Card withBorder radius="lg" padding="lg" style={{ width: 520, maxWidth: '100%' }}>
        <Stack gap="sm">
          <div>
            <Title order={1} fz={22} c="#1F2937" m={0}>
              Baseliner
            </Title>
            <Text fz={13} c="dimmed" mt={6}>
              Sign in with your admin key (sent as <Text component="span" fw={700}>X-Admin-Key</Text>). Use TLS.
            </Text>
          </div>

          <TextInput label="API Base URL" value={baseUrl} onChange={(e) => setBaseUrl(e.currentTarget.value)} placeholder="https://api.baselinerops.com" />

          <TextInput label="Admin Key" value={adminKey} onChange={(e) => setAdminKey(e.currentTarget.value)} placeholder="change-me-too" />

          <TextInput
            label="Tenant ID (optional)"
            value={tenantId}
            onChange={(e) => setTenantId(e.currentTarget.value)}
            placeholder="<uuid>"
            description="Only needed for superadmin keys when you want to operate on a specific tenant."
          />

          <Button color="olive" radius="md" disabled={busy || !baseUrl || !adminKey} onClick={verify}>
            {busy ? 'Checking…' : 'Login'}
          </Button>

          <Divider my="xs" label="Single sign-on" labelPosition="center" />

          <TextInput
            label="Tenant ID (SSO)"
            value={ssoTenantId}
            onChange={(e) => setSsoTenantId(e.currentTarget.value)}
            placeholder="<uuid>"
            description="Uses OIDC settings configured for the tenant."
          />

          <Button variant="light" radius="md" disabled={!baseUrl} onClick={loginWithSso}>
            Sign in with SSO
          </Button>

          {status ? (
            <Text fz={12} c={status.startsWith('Login failed') ? 'red' : 'dimmed'}>
              {status}
            </Text>
          ) : null}
        </Stack>
      </Card>
    </Group>
  )
}
