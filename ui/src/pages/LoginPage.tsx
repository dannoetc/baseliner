import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Card, Group, List, Stack, Text, TextInput, ThemeIcon, Title } from '@mantine/core'
import { IconArrowRight, IconCircleCheck } from '@tabler/icons-react'
import { api, authDiscover } from '../lib/api'
import { clearSession, saveSession } from '../lib/auth'
import { apiBaseUrl, defaultTenantId, STORAGE_KEYS } from '../lib/config'
import { looksLikeAdminKey } from '../lib/authUtils'
import { AppLogo } from '../components/AppLogo'
import classes from './LoginPage.module.css'

export default function LoginPage() {
  const nav = useNavigate()
  const [identifier, setIdentifier] = useState<string>('')
  const [status, setStatus] = useState<string>('')
  const [busy, setBusy] = useState(false)
  const [tenantChoices, setTenantChoices] = useState<{ id: string; name?: string | null }[]>([])
  const [pendingIdentifier, setPendingIdentifier] = useState('')

  const baseUrl = useMemo(() => {
    return localStorage.getItem(STORAGE_KEYS.apiBaseUrl) || apiBaseUrl()
  }, [])
  const configuredDefaultTenantId = useMemo(() => defaultTenantId(), [])

  const joinApiUrl = (base: string, path: string) => {
    const normalizedBase = String(base || '').replace(/\/$/, '')
    let p = String(path || '')
    if (normalizedBase.endsWith('/api') && p.startsWith('/api/')) {
      p = p.slice(4)
    }
    return normalizedBase + p
  }

  const startOidcRedirect = (tenantId: string, loginHint: string, loginUrl?: string | null) => {
    const apiUrl = baseUrl.replace(/\/$/, '')
    saveSession({ apiBaseUrl: apiUrl, tenantId, authMode: 'oidc' })
    const url = new URL(joinApiUrl(apiUrl, loginUrl || '/auth/login'), window.location.origin)
    url.searchParams.set('tenant_id', tenantId)
    url.searchParams.set('login_hint', loginHint)
    url.searchParams.set('next', '/dashboard')
    window.location.assign(url.toString())
  }

  const startDefaultOidcRedirect = () => {
    const tenantId = configuredDefaultTenantId
    if (!tenantId) {
      setStatus('SSO tenant is not configured for this environment.')
      return
    }
    const apiUrl = baseUrl.replace(/\/$/, '')
    saveSession({ apiBaseUrl: apiUrl, tenantId, authMode: 'oidc' })
    const url = new URL(joinApiUrl(apiUrl, '/auth/login'), window.location.origin)
    url.searchParams.set('tenant_id', tenantId)
    url.searchParams.set('next', '/dashboard')
    window.location.assign(url.toString())
  }

  async function handleContinue() {
    const trimmed = identifier.trim()
    if (!trimmed) {
      setStatus('Enter an admin key or email.')
      return
    }
    setBusy(true)
    setStatus('')
    setTenantChoices([])
    try {
      if (looksLikeAdminKey(trimmed)) {
        const apiUrl = baseUrl.replace(/\/$/, '')
        saveSession({ apiBaseUrl: apiUrl, adminKey: trimmed, authMode: 'admin' })
        const whoami = await api.whoami()
        const adminKeyInfo = whoami?.admin_key || whoami?.admin?.admin_key
        const effectiveTenantId = whoami?.effective_tenant_id || whoami?.admin?.effective_tenant_id
        if (adminKeyInfo?.scope === 'tenant_admin' && effectiveTenantId) {
          saveSession({
            apiBaseUrl: apiUrl,
            adminKey: trimmed,
            authMode: 'admin',
            tenantId: effectiveTenantId,
          })
        }
        nav('/dashboard')
        return
      }

      const discovery = await authDiscover(trimmed, baseUrl)
      if (discovery.mode === 'oidc' && discovery.tenant?.id) {
        startOidcRedirect(discovery.tenant.id, trimmed, discovery.login_url)
        return
      }
      if (discovery.mode === 'choose_tenant' && discovery.tenants?.length) {
        setTenantChoices(discovery.tenants)
        setPendingIdentifier(trimmed)
        setStatus('Choose a tenant to continue.')
        return
      }
      setStatus(discovery.error || 'SSO is not configured for this user.')
    } catch (e: any) {
      clearSession()
      const detail = e?.detail?.message || e?.detail || e?.message || String(e)
      setStatus(`Login failed: ${detail}`)
    } finally {
      setBusy(false)
    }
  }

  async function handleTenantChoice(tenantId: string) {
    setBusy(true)
    try {
      startOidcRedirect(tenantId, pendingIdentifier)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Group justify="center" className={classes.stage}>
      <div className={classes.frame}>
        <Card withBorder className={classes.brandPanel}>
          <Stack gap="xl" h="100%" justify="space-between">
            <Stack gap="lg">
              <AppLogo markH={46} wordmarkH={28} />
              <div>
                <Text className={classes.eyebrow}>Endpoint operations</Text>
                <Title order={1} className={classes.headline}>
                  Clean control for devices, policy, and remediation.
                </Title>
                <Text className={classes.supporting} mt="md">
                  Baseliner keeps endpoint drift, run health, and operator actions in one control surface without burying the signal.
                </Text>
              </div>
            </Stack>

            <List
              spacing="sm"
              center={false}
              icon={
                <ThemeIcon color="olive" variant="light" radius="xl" size="sm">
                  <IconCircleCheck size={12} stroke={2.4} />
                </ThemeIcon>
              }
            >
              <List.Item className={classes.bulletCard}>Microsoft sign-in for normal operator access.</List.Item>
              <List.Item className={classes.bulletCard}>Break-glass admin key path stays available when identity is degraded.</List.Item>
              <List.Item className={classes.bulletCard}>Tenant-aware routing keeps operators on the right control surface.</List.Item>
            </List>
          </Stack>
        </Card>

        <Card withBorder className={classes.authCard}>
          <Stack gap="md">
            <div>
              <Text className={classes.sectionLabel}>Sign in</Text>
              <Title order={2} fz={24} c="gray.9" mt={6}>
                Access Baseliner
              </Title>
              <Text fz={13} c="dimmed" mt={6}>
                Use Microsoft for standard access, or continue with a break-glass admin key.
              </Text>
            </div>

            <Button
              color="olive"
              radius="md"
              disabled={busy}
              rightSection={<IconArrowRight size={16} stroke={2.2} />}
              onClick={startDefaultOidcRedirect}
            >
              Sign in with Microsoft
            </Button>

            <Text className={classes.sectionLabel}>Break-glass access</Text>

            <TextInput
              name="adminKey"
              label="Admin key"
              value={identifier}
              autoComplete="one-time-code"
              spellCheck={false}
              onChange={(e) => {
                setIdentifier(e.currentTarget.value)
                if (status) setStatus('')
                if (tenantChoices.length) setTenantChoices([])
              }}
              placeholder="sk_…"
            />

            <Button
              color="gray"
              variant="light"
              radius="md"
              disabled={busy || !identifier.trim()}
              onClick={handleContinue}
            >
              {busy ? 'Working…' : 'Continue with admin key'}
            </Button>

            {tenantChoices.length ? (
              <Stack gap="xs">
                <Text fz={12} c="dimmed">
                  Select the tenant for {pendingIdentifier}
                </Text>
                {tenantChoices.map((tenant) => (
                  <Button
                    key={tenant.id}
                    variant="light"
                    radius="md"
                    disabled={busy}
                    onClick={() => handleTenantChoice(tenant.id)}
                  >
                    {tenant.name || 'Unnamed tenant'}
                  </Button>
                ))}
              </Stack>
            ) : null}

            {status ? (
              <Text className={classes.statusText} c={status.startsWith('Login failed') ? 'red' : 'dimmed'}>
                {status}
              </Text>
            ) : null}
          </Stack>
        </Card>
      </div>
    </Group>
  )
}
