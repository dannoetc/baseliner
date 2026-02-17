import { useEffect, useState } from "react";
import { Alert, Button, Code, Group, Loader, NumberInput, Paper, Stack, Switch, Text, TextInput, Title } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { loadSession } from "../../lib/auth";
import * as adminApi from "../../lib/adminApi";

/**
 * README: Edits global OIDC settings and validates discovery connectivity.
 * Dependencies: admin session for redirect URL hints and admin global OIDC API endpoints.
 */
export default function GlobalOidcPanel() {
  const queryClient = useQueryClient();
  const session = loadSession();

  const settingsQ = useQuery({
    queryKey: ["admin", "globalOidc"],
    queryFn: adminApi.getGlobalOidcSettings,
    staleTime: 10_000,
    retry: false,
  });

  const [enabled, setEnabled] = useState(false);
  const [requiredForAdmin, setRequiredForAdmin] = useState(false);
  const [allowAdminKeysWithOidc, setAllowAdminKeysWithOidc] = useState(false);
  const [allowOidcAdminKeyFallback, setAllowOidcAdminKeyFallback] = useState(false);
  const [issuer, setIssuer] = useState("");
  const [audience, setAudience] = useState("");
  const [jwksUrl, setJwksUrl] = useState("");
  const [discoveryUrl, setDiscoveryUrl] = useState("");
  const [jwksCacheSeconds, setJwksCacheSeconds] = useState<number | "">(3600);
  const [clockSkewSeconds, setClockSkewSeconds] = useState<number | "">(60);
  const [superadminGroups, setSuperadminGroups] = useState("");
  const [superadminClaim, setSuperadminClaim] = useState("");
  const [testResult, setTestResult] = useState<adminApi.OidcDiscoveryResponse | null>(null);
  const [testError, setTestError] = useState<string | null>(null);

  useEffect(() => {
    if (!settingsQ.data) return;
    const s = settingsQ.data;
    setEnabled(!!s.enabled);
    setRequiredForAdmin(!!s.required_for_admin);
    setAllowAdminKeysWithOidc(!!s.allow_admin_keys_with_oidc);
    setAllowOidcAdminKeyFallback(!!s.allow_oidc_admin_key_fallback);
    setIssuer(s.issuer ?? "");
    setAudience(s.audience ?? "");
    setJwksUrl(s.jwks_url ?? "");
    setDiscoveryUrl(s.discovery_url ?? "");
    setJwksCacheSeconds(s.jwks_cache_seconds ?? "");
    setClockSkewSeconds(s.clock_skew_seconds ?? "");
    setSuperadminGroups(s.superadmin_groups ?? "");
    setSuperadminClaim(s.superadmin_claim ?? "");
  }, [settingsQ.data]);

  const saveM = useMutation({
    mutationFn: () =>
      adminApi.upsertGlobalOidcSettings({
        enabled,
        required_for_admin: requiredForAdmin,
        allow_admin_keys_with_oidc: allowAdminKeysWithOidc,
        allow_oidc_admin_key_fallback: allowOidcAdminKeyFallback,
        issuer: issuer.trim() || null,
        audience: audience.trim() || null,
        jwks_url: jwksUrl.trim() || null,
        discovery_url: discoveryUrl.trim() || null,
        jwks_cache_seconds: jwksCacheSeconds === "" ? null : Number(jwksCacheSeconds),
        clock_skew_seconds: clockSkewSeconds === "" ? null : Number(clockSkewSeconds),
        superadmin_groups: superadminGroups.trim() || null,
        superadmin_claim: superadminClaim.trim() || null,
      }),
    onSuccess: async () => {
      setTestError(null);
      setTestResult(null);
      await queryClient.invalidateQueries({ queryKey: ["admin", "globalOidc"] });
    },
  });

  const testM = useMutation({
    mutationFn: () => adminApi.testGlobalOidcSettings({ issuer: issuer.trim() || null }),
    onSuccess: (res) => {
      setTestResult(res);
      setTestError(null);
    },
    onError: (err) => {
      setTestError(adminApi.formatAdminError(err));
      setTestResult(null);
    },
  });

  if (settingsQ.isLoading) {
    return (
      <Group>
        <Loader size="sm" />
        <Text>Loading global OIDC settings…</Text>
      </Group>
    );
  }

  if (settingsQ.isError) {
    return (
      <Alert title="Failed to load global OIDC settings" color="red">
        {adminApi.formatAdminError(settingsQ.error)}
      </Alert>
    );
  }

  const redirectBase = (session?.apiBaseUrl || window.location.origin).replace(/\/$/, "");
  const redirectUri = `${redirectBase}/auth/callback`;
  const localhostRedirectUri = "http://localhost:8000/auth/callback";

  return (
    <Stack gap="md">
      <Paper p="md" withBorder>
        <Stack gap="sm">
          <Group grow>
            <Switch
              label="Enable OIDC"
              checked={enabled}
              onChange={(e) => setEnabled(e.currentTarget.checked)}
            />
            <Switch
              label="Require OIDC for admin UI"
              checked={requiredForAdmin}
              onChange={(e) => setRequiredForAdmin(e.currentTarget.checked)}
            />
          </Group>
          <Group grow>
            <Switch
              label="Allow admin keys with OIDC"
              checked={allowAdminKeysWithOidc}
              onChange={(e) => setAllowAdminKeysWithOidc(e.currentTarget.checked)}
            />
            <Switch
              label="Fallback to admin key when OIDC missing"
              checked={allowOidcAdminKeyFallback}
              onChange={(e) => setAllowOidcAdminKeyFallback(e.currentTarget.checked)}
            />
          </Group>

          <Group grow>
            <TextInput
              label="Issuer"
              placeholder="https://keycloak.example.com/realms/baseliner"
              value={issuer}
              onChange={(e) => setIssuer(e.currentTarget.value)}
            />
            <TextInput
              label="Audience"
              placeholder="baseliner"
              value={audience}
              onChange={(e) => setAudience(e.currentTarget.value)}
            />
          </Group>

          <Group grow>
            <TextInput
              label="JWKS URL"
              placeholder="https://issuer/.well-known/jwks.json"
              value={jwksUrl}
              onChange={(e) => setJwksUrl(e.currentTarget.value)}
            />
            <TextInput
              label="Discovery URL"
              placeholder="https://issuer/.well-known/openid-configuration"
              value={discoveryUrl}
              onChange={(e) => setDiscoveryUrl(e.currentTarget.value)}
            />
          </Group>

          <Group grow>
            <NumberInput
              label="JWKS cache seconds"
              min={0}
              value={jwksCacheSeconds}
              onChange={(value) =>
                setJwksCacheSeconds(value === "" ? "" : Number(value))
              }
            />
            <NumberInput
              label="Clock skew seconds"
              min={0}
              value={clockSkewSeconds}
              onChange={(value) =>
                setClockSkewSeconds(value === "" ? "" : Number(value))
              }
            />
          </Group>

          <Group grow>
            <TextInput
              label="Superadmin groups (comma-separated)"
              placeholder="baseliner-admins, system-admins"
              value={superadminGroups}
              onChange={(e) => setSuperadminGroups(e.currentTarget.value)}
            />
            <TextInput
              label="Superadmin claim (optional)"
              placeholder="realm_access.roles"
              value={superadminClaim}
              onChange={(e) => setSuperadminClaim(e.currentTarget.value)}
              description="Supports dot notation for nested claims"
            />
          </Group>
        </Stack>
      </Paper>

      <Paper p="md" withBorder>
        <Stack gap="sm">
          <Title order={5}>Redirect URIs</Title>
          <Text size="sm" c="dimmed">
            Configure these redirect URIs in your identity provider.
          </Text>
          <Code block>{redirectUri}</Code>
          <Code block>{localhostRedirectUri}</Code>
        </Stack>
      </Paper>

      <Group justify="space-between">
        <Button onClick={() => saveM.mutate()} disabled={saveM.isPending}>
          {saveM.isPending ? "Saving…" : "Save settings"}
        </Button>
        <Button variant="light" onClick={() => testM.mutate()} disabled={testM.isPending}>
          {testM.isPending ? "Testing…" : "Test connection"}
        </Button>
      </Group>

      {saveM.isError && (
        <Alert title="Save failed" color="red">
          {adminApi.formatAdminError(saveM.error)}
        </Alert>
      )}

      {testError && (
        <Alert title="OIDC discovery failed" color="red">
          {testError}
        </Alert>
      )}

      {testResult && (
        <Alert title="OIDC discovery success" color="green">
          <Code block>{JSON.stringify(testResult, null, 2)}</Code>
        </Alert>
      )}
    </Stack>
  );
}

