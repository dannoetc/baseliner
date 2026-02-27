import { notifications } from '@mantine/notifications'

export type HealthStatus = 'healthy' | 'degraded' | 'offline'
export type SyncStatus = 'synced' | 'pending' | 'failed' | 'frozen'
export type FeedChannel = 'stable' | 'beta'
export type SupportTier = 'supported' | 'community' | 'local'
export type SoftwareValidationStatus = 'pending' | 'in_testing' | 'validated' | 'rejected' | 'revoked'
export type SoftwareValidationSignalLevel = 'info' | 'warn' | 'fail'
export type ControlEnvironment = 'dev' | 'prod'

export type DashboardMetrics = {
  totalInstances: number
  healthyInstances: number
  offlineInstances: number
  outOfDateFeed: number
  syncFailures24h: number
}

export type DatabaseOverview = {
  totalDatabases: number
  healthyDatabases: number
  degradedDatabases: number
  offlineDatabases: number
  unknownDatabases: number
  totalSizeBytes: number
  checkedAt: string
}

export type InstanceDatabaseStats = {
  instanceId: string
  slug: string
  databaseName: string
  databaseUser: string
  databaseHost: string
  databasePort?: number | null
  status: 'healthy' | 'degraded' | 'offline' | 'unknown'
  lastCheckedAt?: string | null
  lastError?: string | null
  sizeBytes?: number | null
  numBackends?: number | null
  xactCommit?: number | null
  xactRollback?: number | null
  blksRead?: number | null
  blksHit?: number | null
  deadlocks?: number | null
  statsReset?: string | null
  cacheHitRatio?: number | null
}

export type AlertItem = {
  id: string
  severity: 'info' | 'warning' | 'critical'
  message: string
  instanceId?: string
}

export type ActivityItem = {
  id: string
  type: 'feed_publish' | 'instance_sync' | 'environment_sync' | 'instance_freeze' | 'instance_unfreeze'
  message: string
  timestamp: string
  instanceId?: string
  revision?: string
  channel?: FeedChannel
}

export type InstanceSummary = {
  id: string
  slug: string
  customer: string
  environment: string
  region: string
  health: HealthStatus
  lastHeartbeat: string
  channel: FeedChannel
  lastRevision: string
  syncStatus: SyncStatus
  frozen: boolean
  tenantUrl: string
  labels: Record<string, string>
  lastSyncAt?: string | null
  keycloakEnabled?: boolean
  databaseStatus?: 'healthy' | 'degraded' | 'offline' | 'unknown'
}

export type InstanceEvent = {
  id: string
  message: string
  timestamp: string
  type: 'sync' | 'freeze' | 'alert' | 'heartbeat'
}

export type InstanceDetail = InstanceSummary & {
  metrics: {
    devices: number
    policies: number
    runs24h: number
    failures24h: number
  }
  recentEvents: InstanceEvent[]
  feedStatus: {
    lastCheckedAt: string
    lastAppliedRevision: string
    lastError?: string | null
  }
}

export type LibraryVersion = {
  id: string
  version: string
  createdAt: string
  status: 'published' | 'draft' | 'deprecated'
  sha256: string
  notes?: string | null
  content?: string | null
  language?: string | null
  sourceType?: string | null
  wingetId?: string | null
  wingetSource?: string | null
  wingetVersion?: string | null
  preInstallScriptId?: string | null
  postInstallScriptId?: string | null
  uninstallScriptId?: string | null
  detectScript?: string | null
  installScript?: string | null
  uninstallScript?: string | null
  installTimeoutSeconds?: number | null
  allowUpgrade?: boolean | null
  definitionJson?: Record<string, unknown> | null
  validationStatus?: SoftwareValidationStatus | null
  validationProfile?: string | null
  validatedAt?: string | null
  validatedBy?: string | null
  validationSummary?: string | null
}

export type LibraryItem = {
  id: string
  name: string
  type: 'software' | 'script'
  supportTier: SupportTier
  deprecated: boolean
  latestVersion: string
  versions: LibraryVersion[]
  description?: string | null
  tags: string[]
  latestStatus?: 'published' | 'draft' | 'deprecated' | null
  latestSha256?: string | null
}

export type CreateLibraryItemPayload = {
  name: string
  supportTier: SupportTier
  description?: string
  deprecated?: boolean
  tags?: string[]
  version: string
  status: 'published' | 'draft' | 'deprecated'
  sha256?: string
  notes?: string
  content?: string
  language?: string
  sourceType?: string
  wingetId?: string
  wingetSource?: string
  wingetVersion?: string
  preInstallScriptId?: string
  postInstallScriptId?: string
  uninstallScriptId?: string
  detectScript?: string
  installScript?: string
  uninstallScript?: string
  installTimeoutSeconds?: number
  allowUpgrade?: boolean
  definitionJson?: Record<string, unknown>
}

export type UpdateLibraryItemPayload = {
  name?: string
  supportTier?: SupportTier
  description?: string
  deprecated?: boolean
  tags?: string[]
}

export type CreateLibraryVersionPayload = {
  version: string
  status: 'published' | 'draft' | 'deprecated'
  sha256?: string
  notes?: string
  content?: string
  language?: string
  sourceType?: string
  wingetId?: string
  wingetSource?: string
  wingetVersion?: string
  preInstallScriptId?: string
  postInstallScriptId?: string
  uninstallScriptId?: string
  detectScript?: string
  installScript?: string
  uninstallScript?: string
  installTimeoutSeconds?: number
  allowUpgrade?: boolean
  definitionJson?: Record<string, unknown>
}

export type LibraryImpactRevision = {
  revision: string
  channel: FeedChannel
  status: 'draft' | 'published'
  publishedAt: string
}

export type LibraryImpactSummary = {
  itemId: string
  itemType: 'software' | 'script'
  referenceCount: number
  revisions: LibraryImpactRevision[]
}

export type SoftwareValidationEvidence = {
  id: string
  signalKey: string
  signalValue: Record<string, unknown> | string | number | boolean | null
  signalLevel: SoftwareValidationSignalLevel
  source: 'manual' | 'agent' | 'ci'
  collectedAt: string
}

export type SoftwareValidationHistory = {
  id: string
  fromStatus?: SoftwareValidationStatus | null
  toStatus: SoftwareValidationStatus
  reason?: string | null
  actor: string
  correlationId?: string | null
  createdAt: string
}

export type SoftwareValidationRecord = {
  id: string
  itemId: string
  version: string
  versionId: string
  status: SoftwareValidationStatus
  validationProfile?: string | null
  decisionSummary?: string | null
  decidedBy?: string | null
  decidedAt?: string | null
  createdAt: string
  updatedAt: string
  failureSummary?: string | null
  latestFailSignal?: Record<string, unknown> | null
  evidence: SoftwareValidationEvidence[]
  history: SoftwareValidationHistory[]
}

export type SoftwareValidationQueueItem = {
  itemId: string
  itemName: string
  version: string
  versionId: string
  sourceType?: string | null
  supportTier: SupportTier
  status: SoftwareValidationStatus
  latestEvidenceAt?: string | null
  decidedAt?: string | null
  decidedBy?: string | null
  summary?: string | null
  failureSummary?: string | null
  failSignalCount?: number
}

export type ScriptValidationResult = {
  warnings: string[]
  errors: string[]
  sha256: string
}

export type FeedRevision = {
  revision: string
  channel: FeedChannel
  publishedAt: string
  notes: string
  scriptsCount: number
  softwareCount: number
  status: 'draft' | 'published'
}

export type FeedRevisionDetail = FeedRevision & {
  signature: string
  scripts: LibraryItem[]
  software: LibraryItem[]
  downloadUrl?: string
}

export type PublishGuardrailIssue = {
  itemType: 'software' | 'script'
  itemId: string
  name: string
  severity: 'warning' | 'error'
  reason: string
}

export type PublishRevisionPreflight = {
  revision: string
  channel: FeedChannel
  blocked: boolean
  issues: PublishGuardrailIssue[]
  blockedUnvalidatedCount?: number
}

export type FeedRevisionVerifyResult = {
  revision: string
  channel: FeedChannel
  verified: boolean
  latestRevision?: string | null
  latestPublishedAt?: string | null
  sha256?: string | null
  reason?: string | null
}

export type FeedReleaseStage = {
  key: 'preflight' | 'publish' | 'pointer_verify' | 'rollout'
  label: string
  status: 'pending' | 'running' | 'passed' | 'warning' | 'failed'
  message?: string | null
}

export type FeedReleaseRolloutSummary = {
  environment: ControlEnvironment
  total: number
  onRevision: number
  outOfDate: number
  failed: number
  pending: number
  frozen: number
  sampledAt: string
  failureBuckets: Array<{ reason: string; count: number }>
}

export type FeedReleaseStatus = {
  revision: string
  channel: FeedChannel
  status: 'not_released' | 'failed' | 'released'
  message?: string | null
  stages: FeedReleaseStage[]
  verify: FeedRevisionVerifyResult
  rollout: FeedReleaseRolloutSummary
}

export type AuditEntry = {
  id: string
  actor: string
  action: string
  instanceId?: string
  instanceName?: string
  timestamp: string
  metadata?: Record<string, string>
}

export type UserAccount = {
  id: string
  name: string
  email: string
  role: 'Superadmin' | 'Operator' | 'Viewer'
  lastActive: string
  authProvider?: string | null
  orgId?: string | null
  orgType?: string | null
}

export type SettingsInfo = {
  appName: string
  feedPublicKey: string
  environment: string
  region: string
  controlPlaneVersion: string
  oidcEnabled?: boolean | null
  oidcIssuer?: string | null
  oidcClientId?: string | null
}

export type InstanceComplianceScorecard = {
  baseline_pack_id: string
  generated_at: string
  controls_total: number
  controls_compliant: number
  controls_noncompliant: number
  controls_unknown: number
  controls_waived: number
  control_pass_rate: number
  devices_total: number
  devices_compliant: number
  devices_at_risk: number
  devices_unknown: number
}

export type InstanceComplianceTrendPoint = {
  date: string
  devices_compliant: number
  devices_noncompliant: number
  devices_unknown: number
  control_pass_rate: number
}

export type InstanceComplianceDeviceTrend = {
  baseline_pack_id: string
  generated_at: string
  window_days: number
  points: InstanceComplianceTrendPoint[]
}

export type InstanceComplianceWaiverAging = {
  baseline_pack_id: string
  generated_at: string
  active_total: number
  expiring_7d: number
  expiring_30d: number
  expired_open: number
  buckets: { bucket: string; count: number }[]
  controls: {
    framework: string
    control_id: string
    active: number
    expiring_7d: number
    expiring_30d: number
    expired_open: number
  }[]
}

export type InstanceComplianceExport = {
  export_id: string
  status: string
  download_url: string
}

export type InstanceComplianceExportListItem = {
  export_id: string
  baseline_pack_id: string
  status: string
  include_exceptions: boolean
  requested_by: string
  created_at: string
  completed_at?: string | null
  download_url: string
}

export type InstanceComplianceExportListResponse = {
  items: InstanceComplianceExportListItem[]
  total: number
  limit: number
  offset: number
}

export type InstanceBaselinePack = {
  id: string
  name: string
  schema_version?: string
}

export type RolloutImages = {
  apiImage: string
  uiImage: string
}

export type RolloutConfig = {
  stable: RolloutImages
  beta: RolloutImages
  updatedAt: string
}

export type NodeStatus = 'active' | 'draining' | 'offline' | 'decommissioned'

export type NodeCapacitySnapshot = {
  id: string
  nodeId: string
  timestamp: string
  cpuAllocatableMillicores: number
  cpuUsedMillicores: number
  memoryAllocatableMb: number
  memoryUsedMb: number
  diskAllocatableGb: number
  diskUsedGb: number
  instanceCount: number
}

export type NodeSummary = {
  id: string
  name: string
  address: string
  region: string
  status: NodeStatus
  maxInstances: number
  currentInstances: number
  lastHeartbeat: string
  latestCapacity?: NodeCapacitySnapshot | null
}

export type NodeDetail = NodeSummary & {
  labels: Record<string, string>
  capacitySnapshots: NodeCapacitySnapshot[]
}

export type CreateNodeOnboardingTokenPayload = {
  region: string
  maxInstances: number
  labels?: Record<string, string>
  ttlSeconds?: number
  bootstrapNodeName?: string
  k3sUrl?: string
  k3sToken?: string
  k3sNodeName?: string
}

export type NodeOnboardingTokenResponse = {
  token: string
  expiresAt: string
  bootstrapScript: string
}

export type NodeOnboardingTokenSummary = {
  id: string
  createdAt: string
  expiresAt: string
  usedAt?: string | null
  status: 'active' | 'used' | 'expired' | 'revoked'
  region: string
  maxInstances: number
  labels: Record<string, string>
}

export type InstancePlacement = {
  instanceId: string
  nodeId: string
  assignedAt: string
  status: 'assigned' | 'moving'
}

export type ProvisioningJob = {
  id: string
  slug: string
  profile: string
  status: 'pending' | 'running' | 'failed' | 'succeeded'
  createdAt: string
  startedAt?: string | null
  finishedAt?: string | null
  nodeId?: string | null
  instanceId?: string | null
  tenantUrl?: string | null
  dryRun: boolean
  idempotencyKey?: string | null
  cancelRequested?: boolean
  logs: string[]
  error?: string | null
  dnsStatus?: 'ok' | 'error' | 'skipped' | null
  readinessStatus?: 'ok' | 'error' | 'skipped' | null
  readinessPolicy?: string | null
  verificationSummary?: string | null
}

export type ProvisioningJobStep = {
  id: string
  jobId: string
  ordinal: number
  name: string
  status: 'running' | 'ok' | 'error'
  message: string
  timestamp: string
}

export type ProvisioningReaperStatus = {
  enabled: boolean
  runningTimeoutSeconds: number
  reaperIntervalSeconds: number
  lastRunAt?: string | null
  lastReapedCount: number
  totalReapedCount: number
}

export type ProvisionPreflightNode = {
  id: string
  name: string
  region: string
  status: NodeStatus
  currentInstances: number
  maxInstances: number
  schedulable: boolean
  reason?: string | null
}

export type ProvisionPreflightResult = {
  region: string
  preferredNodeId?: string | null
  selectedNodeId?: string | null
  schedulable: boolean
  reasons: string[]
  nodes: ProvisionPreflightNode[]
}

export type EnvironmentSyncResult = {
  environment: ControlEnvironment
  targeted: number
  updated: number
  skippedFrozen: number
  skippedExcluded: number
  failed?: number
  deduplicated?: boolean
  updatedInstanceIds: string[]
  targetedInstanceIds?: string[]
  skippedFrozenInstanceIds?: string[]
  skippedExcludedInstanceIds?: string[]
  failedInstanceIds?: string[]
  failureReasons?: Record<string, string>
}

export type EnableInstanceKeycloakPayload = {
  reason: string
  force?: boolean
  issuerUrl?: string
  clientId?: string
  clientSecret?: string
  scopes?: string
  emailClaim?: string
  nameClaim?: string
  groupsClaim?: string
  allowedDomains?: string[]
  requiredGroups?: string[]
  roleMappings?: Record<string, string>
  exportAdminKey?: boolean
}

export type EnableInstanceKeycloakResult = {
  instanceId: string
  slug: string
  environment: string
  tenantApiUrl: string
  tenantId: string
  oidcEnabled: boolean
  adminKeyExported: boolean
  adminKey?: string | null
  message: string
}

export type ControlAuthMe = {
  authenticated: boolean
  expiresAt?: string | null
  actor?: string | null
  displayName?: string | null
  email?: string | null
  role?: string | null
  orgId?: string | null
  orgType?: string | null
}

export type SupportGrantStatus = 'pending' | 'approved' | 'revoked'

export type SupportGrant = {
  id: string
  customerOrgId: string
  instanceId: string
  status: SupportGrantStatus
  requestedBy: string
  approvedBy?: string | null
  capabilities: string[]
  reason?: string | null
  ticketRef?: string | null
  startsAt: string
  expiresAt: string
  createdAt: string
  updatedAt: string
}

export type IntegrationProvider = {
  id: 'microsoft365' | 'defender' | 'syncro'
  name: string
  category: 'identity' | 'vulnerability' | 'psa' | 'rmm'
  supportsOauth: boolean
  capabilities: string[]
  description?: string | null
}

export type IntegrationConnectionStatus =
  | 'disconnected'
  | 'connected'
  | 'error'
  | 'reauth_required'
  | 'authorization_required'

export type IntegrationConnection = {
  id: string
  instanceId: string
  provider: IntegrationProvider['id']
  displayName: string
  status: IntegrationConnectionStatus
  createdAt: string
  updatedAt: string
  lastSuccessAt?: string | null
  lastError?: string | null
  config: Record<string, unknown>
  capabilities: string[]
}

export type ConnectIntegrationPayload = {
  oauthTenantId?: string
  oauthClientId?: string
  oauthClientSecret?: string
  oauthScopes?: string[]
  apiBaseUrl?: string
  apiToken?: string
}

export type ConnectIntegrationResult = {
  connection: IntegrationConnection
  status: IntegrationConnectionStatus
  authorizationUrl?: string | null
  message?: string | null
}

export type IntegrationConnectionHealth = {
  connectionId: string
  status: IntegrationConnectionStatus
  lastSuccessAt?: string | null
  lastError?: string | null
  requiresReauth: boolean
}

export type IntegrationSyncRun = {
  id: string
  instanceId: string
  connectionId: string
  provider: IntegrationProvider['id']
  syncType: 'assets' | 'vulns' | 'tickets'
  trigger: 'manual' | 'scheduled' | 'webhook'
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'partial'
  startedAt: string
  finishedAt?: string | null
  stats: Record<string, number>
  errorSummary?: string | null
}

const CONTROL_API_BASE_URL =
  import.meta.env.VITE_CONTROL_API_BASE_URL?.toString().replace(/\/$/, '') ?? ''
const CONTROL_API_ENABLED = import.meta.env.VITE_CONTROL_API_ENABLED === 'true'
const API_TOKEN_FEATURE = import.meta.env.VITE_CONTROL_API_TOKENS === 'true'
const CONTROL_API_KEY = import.meta.env.VITE_CONTROL_API_KEY?.toString().trim() ?? ''

function normalizeEnvironment(value: string): ControlEnvironment {
  const normalized = value.trim().toLowerCase()
  if (normalized === 'prod' || normalized === 'production' || normalized === 'live') return 'prod'
  if (normalized === 'dev' || normalized === 'development' || normalized === 'staging' || normalized === 'stage')
    return 'dev'
  return 'prod'
}

function normalizeSyncStatus(value: string): SyncStatus {
  const normalized = value.trim().toLowerCase()
  if (normalized === 'succeeded' || normalized === 'success' || normalized === 'ok') return 'synced'
  if (normalized === 'running' || normalized === 'queued') return 'pending'
  if (normalized === 'error') return 'failed'
  if (normalized === 'synced' || normalized === 'pending' || normalized === 'failed' || normalized === 'frozen') {
    return normalized
  }
  return 'pending'
}

function normalizeInstance<T extends InstanceSummary>(instance: T): T {
  return {
    ...instance,
    environment: normalizeEnvironment(instance.environment),
    syncStatus: normalizeSyncStatus(instance.syncStatus),
  } as T
}

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

function parseApiErrorMessage(raw: string): string {
  const trimmed = raw.trim()
  if (!trimmed) return ''
  try {
    const parsed = JSON.parse(trimmed) as { detail?: unknown; message?: unknown; error?: unknown }
    if (typeof parsed.detail === 'string' && parsed.detail.trim()) return parsed.detail
    if (typeof parsed.message === 'string' && parsed.message.trim()) return parsed.message
    if (typeof parsed.error === 'string' && parsed.error.trim()) return parsed.error
  } catch {
    // Use raw text fallback.
  }
  return trimmed
}

async function requestJson<T>(path: string, options?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (CONTROL_API_KEY.length > 0) {
    headers['X-Control-Admin-Key'] = CONTROL_API_KEY
  }
  const response = await fetch(`${CONTROL_API_BASE_URL}${path}`, {
    credentials: 'include',
    headers,
    ...options,
  })
  if (!response.ok) {
    const message = parseApiErrorMessage(await response.text())
    throw new ApiError(response.status, message || `Request failed (${response.status})`)
  }
  return (await response.json()) as T
}

function notifyError(error: unknown, fallback: string) {
  const message = error instanceof Error ? error.message : fallback
  notifications.show({ color: 'red', title: 'Request failed', message })
}

function paginate<T>(items: T[], page: number, pageSize: number) {
  const total = items.length
  const start = (page - 1) * pageSize
  return {
    total,
    items: items.slice(start, start + pageSize),
  }
}

const mockLibraryVersions: LibraryVersion[] = [
  {
    id: 'ver-1',
    version: '1.2.0',
    createdAt: '2025-01-12T14:02:00Z',
    status: 'published',
    sha256: 'f19f...92c1',
  },
  {
    id: 'ver-2',
    version: '1.1.3',
    createdAt: '2024-12-20T10:12:00Z',
    status: 'published',
    sha256: 'a72c...1b2e',
  },
]

const mockLibraryItems: LibraryItem[] = [
  {
    id: 'soft-1',
    name: 'Baseliner Agent',
    type: 'software',
    supportTier: 'supported',
    deprecated: false,
    latestVersion: '1.2.0',
    description: 'Core Baseliner endpoint agent package.',
    tags: ['agent', 'baseline'],
    latestStatus: 'published',
    latestSha256: 'f19f...92c1',
    versions: mockLibraryVersions,
  },
  {
    id: 'soft-2',
    name: 'Endpoint Sensor',
    type: 'software',
    supportTier: 'community',
    deprecated: false,
    latestVersion: '2.8.1',
    description: 'Community-maintained endpoint telemetry sensor.',
    tags: ['sensor', 'community'],
    latestStatus: 'published',
    latestSha256: 'f19f...92c1',
    versions: mockLibraryVersions,
  },
  {
    id: 'script-1',
    name: 'Disk Health Snapshot',
    type: 'script',
    supportTier: 'supported',
    deprecated: false,
    latestVersion: '3.4.0',
    description: 'Collects disk health and storage pressure diagnostics.',
    tags: ['storage', 'ops'],
    latestStatus: 'published',
    latestSha256: 'f19f...92c1',
    versions: mockLibraryVersions,
  },
  {
    id: 'script-2',
    name: 'Policy Baseline Audit',
    type: 'script',
    supportTier: 'local',
    deprecated: true,
    latestVersion: '2.0.0',
    description: 'Legacy baseline audit script retained for compatibility.',
    tags: ['legacy', 'audit'],
    latestStatus: 'deprecated',
    latestSha256: 'f19f...92c1',
    versions: mockLibraryVersions,
  },
]

const mockSoftwareValidations = new Map<string, SoftwareValidationRecord>()

function ensureMockSoftwareValidation(item: LibraryItem, version: LibraryVersion): SoftwareValidationRecord {
  const key = `${item.id}:${version.version}`
  const existing = mockSoftwareValidations.get(key)
  if (existing) return existing
  const now = new Date().toISOString()
  const created: SoftwareValidationRecord = {
    id: `sv-${Math.random().toString(16).slice(2, 10)}`,
    itemId: item.id,
    version: version.version,
    versionId: key,
    status: (version.validationStatus ?? 'pending') as SoftwareValidationStatus,
    validationProfile: version.validationProfile ?? null,
    decisionSummary: version.validationSummary ?? null,
    decidedBy: version.validatedBy ?? null,
    decidedAt: version.validatedAt ?? null,
    createdAt: now,
    updatedAt: now,
    failureSummary: null,
    latestFailSignal: null,
    evidence: [],
    history: [],
  }
  mockSoftwareValidations.set(key, created)
  return created
}

for (const item of mockLibraryItems.filter((entry) => entry.type === 'software')) {
  for (const version of item.versions) {
    ensureMockSoftwareValidation(item, version)
  }
}

const mockInstances: InstanceSummary[] = [
  {
    id: 'inst-001',
    slug: 'northwind',
    customer: 'Northwind Traders',
    environment: 'prod',
    region: 'us-east',
    health: 'healthy',
    lastHeartbeat: '2025-02-08T15:04:00Z',
    channel: 'stable',
    lastRevision: 'rev-2025-02-08-01',
    syncStatus: 'synced',
    frozen: false,
    tenantUrl: 'https://northwind.baseliner.online',
    labels: {},
  },
  {
    id: 'inst-002',
    slug: 'fabrikam',
    customer: 'Fabrikam',
    environment: 'prod',
    region: 'eu-west',
    health: 'degraded',
    lastHeartbeat: '2025-02-08T14:15:00Z',
    channel: 'stable',
    lastRevision: 'rev-2025-02-06-03',
    syncStatus: 'pending',
    frozen: false,
    tenantUrl: 'https://fabrikam.baseliner.online',
    labels: {},
  },
  {
    id: 'inst-003',
    slug: 'contoso',
    customer: 'Contoso',
    environment: 'dev',
    region: 'us-west',
    health: 'offline',
    lastHeartbeat: '2025-02-07T03:41:00Z',
    channel: 'beta',
    lastRevision: 'rev-2025-02-04-02',
    syncStatus: 'failed',
    frozen: true,
    tenantUrl: 'https://contoso.baseliner.online',
    labels: {},
  },
]

const mockRevisions: FeedRevision[] = [
  {
    revision: 'rev-2025-02-08-01',
    channel: 'stable',
    publishedAt: '2025-02-08T12:00:00Z',
    notes: 'Security updates + script fixes',
    scriptsCount: 8,
    softwareCount: 12,
    status: 'published',
  },
  {
    revision: 'rev-2025-02-06-03',
    channel: 'stable',
    publishedAt: '2025-02-06T09:40:00Z',
    notes: 'New software bundle',
    scriptsCount: 6,
    softwareCount: 9,
    status: 'published',
  },
  {
    revision: 'rev-2025-02-04-02',
    channel: 'beta',
    publishedAt: '2025-02-04T17:25:00Z',
    notes: 'Beta channel refresh',
    scriptsCount: 10,
    softwareCount: 15,
    status: 'published',
  },
]

const mockAudit: AuditEntry[] = [
  {
    id: 'audit-001',
    actor: 'ops@baseliner.online',
    action: 'instance.sync',
    instanceId: 'inst-001',
    instanceName: 'Northwind Traders',
    timestamp: '2025-02-08T15:05:00Z',
    metadata: { channel: 'stable', revision: 'rev-2025-02-08-01' },
  },
  {
    id: 'audit-002',
    actor: 'publisher@baseliner.online',
    action: 'feed.publish',
    timestamp: '2025-02-08T12:00:00Z',
    metadata: { channel: 'stable', revision: 'rev-2025-02-08-01' },
  },
  {
    id: 'audit-003',
    actor: 'ops@baseliner.online',
    action: 'instance.freeze',
    instanceId: 'inst-003',
    instanceName: 'Contoso',
    timestamp: '2025-02-07T03:42:00Z',
    metadata: { reason: 'Maintenance window' },
  },
]

const mockUsers: UserAccount[] = [
  {
    id: 'oidc-001',
    name: 'OIDC Operator',
    email: 'operator@local',
    role: 'Operator',
    lastActive: new Date().toISOString(),
    authProvider: 'oidc',
    orgId: 'org-provider',
    orgType: 'provider',
  },
]

const mockSettings: SettingsInfo = {
  appName: 'Baseliner Control Plane',
  feedPublicKey: 'ED25519:7hNQ...mR6W',
  environment: 'production',
  region: 'us-east-1',
  controlPlaneVersion: 'v1.0.0',
  oidcEnabled: true,
  oidcIssuer: 'https://keycloak.baseliner.online/realms/baseliner-control',
  oidcClientId: 'control-ui',
}

const mockRolloutConfig: RolloutConfig = {
  stable: { apiImage: 'baseliner-api:local', uiImage: 'baseliner-ui:tenant-v1' },
  beta: { apiImage: 'baseliner-api:local', uiImage: 'baseliner-ui:tenant-v1' },
  updatedAt: new Date().toISOString(),
}

const mockDatabaseOverview: DatabaseOverview = {
  totalDatabases: 3,
  healthyDatabases: 2,
  degradedDatabases: 1,
  offlineDatabases: 0,
  unknownDatabases: 0,
  totalSizeBytes: 3_200_000_000,
  checkedAt: new Date().toISOString(),
}

const mockDatabaseInstances: InstanceDatabaseStats[] = [
  {
    instanceId: 'inst-001',
    slug: 'northwind',
    databaseName: 'baseliner_northwind',
    databaseUser: 'baseliner',
    databaseHost: 'postgres.db.svc.cluster.local',
    databasePort: 5432,
    status: 'healthy',
    lastCheckedAt: new Date().toISOString(),
    lastError: null,
    sizeBytes: 980_000_000,
    numBackends: 4,
    cacheHitRatio: 0.97,
  },
  {
    instanceId: 'inst-002',
    slug: 'fabrikam',
    databaseName: 'baseliner_fabrikam',
    databaseUser: 'baseliner',
    databaseHost: 'postgres.db.svc.cluster.local',
    databasePort: 5432,
    status: 'degraded',
    lastCheckedAt: new Date().toISOString(),
    lastError: 'high rollback rate',
    sizeBytes: 1_450_000_000,
    numBackends: 8,
    cacheHitRatio: 0.89,
  },
]

const mockNodes: NodeSummary[] = [
  {
    id: 'node-001',
    name: 'bootstrap-node',
    address: '127.0.0.1',
    region: 'us-east',
    status: 'active',
    maxInstances: 50,
    currentInstances: 3,
    lastHeartbeat: '2026-02-17T20:00:00Z',
  },
]

const mockPlacements: Record<string, InstancePlacement> = {
  'inst-001': { instanceId: 'inst-001', nodeId: 'node-001', assignedAt: '2026-02-17T20:00:00Z', status: 'assigned' },
  'inst-002': { instanceId: 'inst-002', nodeId: 'node-001', assignedAt: '2026-02-17T20:00:00Z', status: 'assigned' },
  'inst-003': { instanceId: 'inst-003', nodeId: 'node-001', assignedAt: '2026-02-17T20:00:00Z', status: 'assigned' },
}

const mockProvisioningJobs: ProvisioningJob[] = []
const mockProvisioningJobSteps: Record<string, ProvisioningJobStep[]> = {}
const mockSupportGrants: SupportGrant[] = []
const mockIntegrationProviders: IntegrationProvider[] = [
  {
    id: 'microsoft365',
    name: 'Microsoft 365',
    category: 'identity',
    supportsOauth: true,
    capabilities: ['sso', 'defender_vulnerabilities'],
    description: 'Microsoft identity and security telemetry integration.',
  },
  {
    id: 'defender',
    name: 'Microsoft Defender',
    category: 'vulnerability',
    supportsOauth: true,
    capabilities: ['vulnerability_ingestion'],
    description: 'Defender vulnerability finding ingestion.',
  },
  {
    id: 'syncro',
    name: 'Syncro',
    category: 'psa',
    supportsOauth: false,
    capabilities: ['psa_ticketing', 'rmm_assets'],
    description: 'Syncro PSA and RMM integration.',
  },
]
const mockIntegrationConnections: IntegrationConnection[] = []
const mockIntegrationSyncRuns: IntegrationSyncRun[] = []
let mockProvisioningReaperStatus: ProvisioningReaperStatus = {
  enabled: true,
  runningTimeoutSeconds: 1800,
  reaperIntervalSeconds: 10,
  lastRunAt: new Date().toISOString(),
  lastReapedCount: 0,
  totalReapedCount: 0,
}

export const controlApi = {
  isEnabled: CONTROL_API_ENABLED,
  apiTokensEnabled: API_TOKEN_FEATURE,

  loginUrl(nextPath = '/dashboard'): string {
    if (!CONTROL_API_ENABLED) {
      return nextPath
    }
    const params = new URLSearchParams({ next: nextPath })
    return `${CONTROL_API_BASE_URL}/auth/login?${params.toString()}`
  },

  async logout(): Promise<{ authenticated: boolean }> {
    if (!CONTROL_API_ENABLED) {
      return { authenticated: false }
    }
    return requestJson('/auth/logout', { method: 'POST' })
  },

  async me(): Promise<ControlAuthMe> {
    if (!CONTROL_API_ENABLED) {
      return {
        authenticated: true,
        expiresAt: null,
        actor: 'operator@local',
        displayName: 'Operator',
        email: 'operator@local',
        role: 'provider_superadmin',
        orgId: 'org-provider',
        orgType: 'provider',
      }
    }
    return requestJson('/auth/me')
  },

  async getDashboardMetrics(): Promise<DashboardMetrics> {
    if (!CONTROL_API_ENABLED) {
      return {
        totalInstances: mockInstances.length,
        healthyInstances: mockInstances.filter((i) => i.health === 'healthy').length,
        offlineInstances: mockInstances.filter((i) => i.health === 'offline').length,
        outOfDateFeed: 1,
        syncFailures24h: mockInstances.filter((i) => i.syncStatus === 'failed').length,
      }
    }
    return requestJson('/dashboard/metrics')
  },

  async getDashboardDatabase(refresh = true): Promise<DatabaseOverview> {
    if (!CONTROL_API_ENABLED) {
      return mockDatabaseOverview
    }
    return requestJson(`/dashboard/database?refresh=${refresh ? 'true' : 'false'}`)
  },

  async getDatabaseInstances(refresh = true): Promise<InstanceDatabaseStats[]> {
    if (!CONTROL_API_ENABLED) {
      return mockDatabaseInstances
    }
    return requestJson(`/database/instances?refresh=${refresh ? 'true' : 'false'}`)
  },

  async getDashboardAlerts(): Promise<AlertItem[]> {
    if (!CONTROL_API_ENABLED) {
      return [
        {
          id: 'alert-001',
          severity: 'critical',
          message: 'Contoso instance offline for 12h',
          instanceId: 'inst-003',
        },
        {
          id: 'alert-002',
          severity: 'warning',
          message: 'Fabrikam feed sync pending (last 6h)',
          instanceId: 'inst-002',
        },
      ]
    }
    return requestJson('/dashboard/alerts')
  },

  async getDashboardActivity(): Promise<ActivityItem[]> {
    if (!CONTROL_API_ENABLED) {
      return [
        {
          id: 'activity-001',
          type: 'feed_publish',
          message: 'Published stable revision rev-2025-02-08-01',
          timestamp: '2025-02-08T12:00:00Z',
          channel: 'stable',
          revision: 'rev-2025-02-08-01',
        },
        {
          id: 'activity-002',
          type: 'instance_sync',
          message: 'Northwind Traders synced to rev-2025-02-08-01',
          timestamp: '2025-02-08T15:05:00Z',
          instanceId: 'inst-001',
        },
        {
          id: 'activity-003',
          type: 'instance_freeze',
          message: 'Contoso instance frozen by operator',
          timestamp: '2025-02-07T03:42:00Z',
          instanceId: 'inst-003',
        },
      ]
    }
    return requestJson('/dashboard/activity')
  },

  async getInstances(filters?: {
    search?: string
    health?: HealthStatus
    syncStatus?: SyncStatus
    channel?: FeedChannel
    region?: string
    page?: number
    pageSize?: number
  }): Promise<{ items: InstanceSummary[]; total: number }> {
    if (!CONTROL_API_ENABLED) {
      let items = [...mockInstances]
      if (filters?.search) {
        const q = filters.search.toLowerCase()
        items = items.filter(
          (i) =>
            i.customer.toLowerCase().includes(q) ||
            i.slug.toLowerCase().includes(q) ||
            i.id.toLowerCase().includes(q) ||
            i.region.toLowerCase().includes(q)
        )
      }
      if (filters?.health) items = items.filter((i) => i.health === filters.health)
      if (filters?.syncStatus) items = items.filter((i) => normalizeSyncStatus(i.syncStatus) === filters.syncStatus)
      if (filters?.channel) items = items.filter((i) => i.channel === filters.channel)
      if (filters?.region) items = items.filter((i) => i.region === filters.region)
      const page = filters?.page ?? 1
      const pageSize = filters?.pageSize ?? 10
      return paginate(items.map(normalizeInstance), page, pageSize)
    }

    const params = new URLSearchParams()
    if (filters?.search) params.set('search', filters.search)
    if (filters?.health) params.set('health', filters.health)
    if (filters?.syncStatus) params.set('syncStatus', filters.syncStatus)
    if (filters?.channel) params.set('channel', filters.channel)
    if (filters?.region) params.set('region', filters.region)
    if (filters?.page) params.set('page', filters.page.toString())
    if (filters?.pageSize) params.set('pageSize', filters.pageSize.toString())
    const response = await requestJson<{ items: InstanceSummary[]; total: number }>(`/instances?${params.toString()}`)
    return {
      total: response.total,
      items: response.items.map(normalizeInstance),
    }
  },

  async getInstanceDetail(instanceId: string): Promise<InstanceDetail> {
    if (!CONTROL_API_ENABLED) {
      const base = mockInstances.find((i) => i.id === instanceId) ?? mockInstances[0]
      return {
        ...normalizeInstance(base),
        metrics: { devices: 1240, policies: 38, runs24h: 512, failures24h: 9 },
        recentEvents: [
          {
            id: 'evt-1',
            message: 'Feed sync applied',
            timestamp: '2025-02-08T15:05:00Z',
            type: 'sync',
          },
          {
            id: 'evt-2',
            message: 'Heartbeat received',
            timestamp: '2025-02-08T14:55:00Z',
            type: 'heartbeat',
          },
        ],
        feedStatus: {
          lastCheckedAt: '2025-02-08T15:05:00Z',
          lastAppliedRevision: base.lastRevision,
          lastError: base.syncStatus === 'failed' ? 'Signature verification failed' : null,
        },
      }
    }
    const detail = await requestJson<InstanceDetail>(`/instances/${instanceId}`)
    return normalizeInstance(detail)
  },

  async getInstancePlacement(instanceId: string): Promise<InstancePlacement | null> {
    if (!CONTROL_API_ENABLED) return mockPlacements[instanceId] ?? null
    try {
      return await requestJson(`/instances/${instanceId}/placement`)
    } catch {
      return null
    }
  },

  async getInstanceProvisioningJob(instanceId: string): Promise<ProvisioningJob | null> {
    if (!CONTROL_API_ENABLED) {
      return mockProvisioningJobs.find((item) => item.instanceId === instanceId) ?? null
    }
    try {
      return await requestJson(`/instances/${instanceId}/provisioning-job`)
    } catch {
      return null
    }
  },

  async moveInstance(instanceId: string, targetNodeId: string, reason: string): Promise<InstancePlacement> {
    if (!CONTROL_API_ENABLED) {
      const placement = {
        instanceId,
        nodeId: targetNodeId,
        assignedAt: new Date().toISOString(),
        status: 'assigned' as const,
      }
      mockPlacements[instanceId] = placement
      return placement
    }
    return requestJson(`/instances/${instanceId}/move`, {
      method: 'POST',
      body: JSON.stringify({ targetNodeId, reason }),
    })
  },

  async triggerSync(instanceId: string, reason: string, force?: boolean): Promise<void> {
    if (!CONTROL_API_ENABLED) return
    try {
      await requestJson(`/instances/${instanceId}/sync`, {
        method: 'POST',
        body: JSON.stringify({ reason, force: force ?? true }),
      })
    } catch (error) {
      notifyError(error, 'Unable to trigger sync')
      throw error
    }
  },

  async triggerEnvironmentSync(payload: {
    environment: ControlEnvironment
    reason: string
    force?: boolean
    includeFrozen?: boolean
    includeInstanceIds?: string[]
    excludeInstanceIds?: string[]
  }): Promise<EnvironmentSyncResult> {
    if (!CONTROL_API_ENABLED) {
      const include = new Set((payload.includeInstanceIds ?? []).filter(Boolean))
      const exclude = new Set((payload.excludeInstanceIds ?? []).filter(Boolean))
      const targeted = mockInstances.filter(
        (item) =>
          normalizeEnvironment(item.environment) === payload.environment &&
          (include.size === 0 || include.has(item.id))
      )
      const survivors = targeted.filter((item) => !exclude.has(item.id))
      const updated = survivors.filter((item) => !item.frozen || payload.includeFrozen)
      return {
        environment: payload.environment,
        targeted: targeted.length,
        updated: updated.length,
        skippedFrozen: survivors.length - updated.length,
        skippedExcluded: targeted.length - survivors.length,
        failed: 0,
        deduplicated: false,
        updatedInstanceIds: updated.map((item) => item.id),
        targetedInstanceIds: targeted.map((item) => item.id),
        skippedFrozenInstanceIds: survivors
          .filter((item) => item.frozen && !payload.includeFrozen)
          .map((item) => item.id),
        skippedExcludedInstanceIds: targeted.filter((item) => exclude.has(item.id)).map((item) => item.id),
        failedInstanceIds: [],
        failureReasons: {},
      }
    }
    try {
      return await requestJson('/instances/sync', {
        method: 'POST',
        body: JSON.stringify({
          environment: payload.environment,
          reason: payload.reason,
          force: Boolean(payload.force),
          includeFrozen: Boolean(payload.includeFrozen),
          includeInstanceIds: payload.includeInstanceIds ?? [],
          excludeInstanceIds: payload.excludeInstanceIds ?? [],
        }),
      })
    } catch (error) {
      notifyError(error, 'Unable to trigger environment update')
      throw error
    }
  },

  async setFreeze(instanceId: string, frozen: boolean, reason: string): Promise<void> {
    if (!CONTROL_API_ENABLED) return
    try {
      await requestJson(`/instances/${instanceId}/freeze`, {
        method: 'POST',
        body: JSON.stringify({ frozen, reason }),
      })
    } catch (error) {
      notifyError(error, 'Unable to update freeze state')
      throw error
    }
  },

  async updateInstanceMetadata(
    instanceId: string,
    payload: {
      reason: string
      environment?: ControlEnvironment
      labels?: Record<string, string>
    }
  ): Promise<InstanceDetail> {
    if (!CONTROL_API_ENABLED) {
      const current = mockInstances.find((item) => item.id === instanceId) ?? mockInstances[0]
      if (payload.environment) current.environment = payload.environment
      if (payload.labels) current.labels = payload.labels
      return {
        ...current,
        metrics: { devices: 0, policies: 0, runs24h: 0, failures24h: 0 },
        recentEvents: [],
        feedStatus: {
          lastCheckedAt: new Date().toISOString(),
          lastAppliedRevision: current.lastRevision,
          lastError: null,
        },
      }
    }
    return requestJson(`/instances/${instanceId}/metadata`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
  },

  async getInstanceComplianceScorecard(
    instanceId: string,
    params: {
      baselinePackId: string
      framework?: string
      severity?: string
      includeExceptions?: boolean
    }
  ): Promise<InstanceComplianceScorecard> {
    const qs = new URLSearchParams()
    qs.set('baselinePackId', params.baselinePackId)
    if (params.framework) qs.set('framework', params.framework)
    if (params.severity) qs.set('severity', params.severity)
    qs.set('includeExceptions', String(params.includeExceptions ?? true))
    return requestJson(`/instances/${instanceId}/reports/compliance/scorecard?${qs.toString()}`)
  },

  async getInstanceComplianceBaselinePacks(instanceId: string): Promise<InstanceBaselinePack[]> {
    const payload = await requestJson<{ items?: InstanceBaselinePack[] }>(
      `/instances/${instanceId}/reports/compliance/baseline-packs`
    )
    return payload.items ?? []
  },

  async getInstanceComplianceDeviceTrend(
    instanceId: string,
    params: {
      baselinePackId: string
      windowDays?: number
      framework?: string
      severity?: string
      includeExceptions?: boolean
    }
  ): Promise<InstanceComplianceDeviceTrend> {
    const qs = new URLSearchParams()
    qs.set('baselinePackId', params.baselinePackId)
    qs.set('windowDays', String(params.windowDays ?? 30))
    if (params.framework) qs.set('framework', params.framework)
    if (params.severity) qs.set('severity', params.severity)
    qs.set('includeExceptions', String(params.includeExceptions ?? true))
    return requestJson(
      `/instances/${instanceId}/reports/compliance/device-posture-trend?${qs.toString()}`
    )
  },

  async getInstanceComplianceWaiverAging(
    instanceId: string,
    baselinePackId: string
  ): Promise<InstanceComplianceWaiverAging> {
    const qs = new URLSearchParams({ baselinePackId })
    return requestJson(`/instances/${instanceId}/reports/compliance/waiver-aging?${qs.toString()}`)
  },

  async createInstanceComplianceExport(
    instanceId: string,
    payload: {
      baselinePackId: string
      windowDays?: number
      framework?: string
      severity?: string
      includeExceptions?: boolean
    }
  ): Promise<InstanceComplianceExport> {
    return requestJson(`/instances/${instanceId}/reports/compliance/exports`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async listInstanceComplianceExports(
    instanceId: string,
    params: { baselinePackId?: string; limit?: number; offset?: number } = {}
  ): Promise<InstanceComplianceExportListResponse> {
    const qs = new URLSearchParams()
    if (params.baselinePackId) qs.set('baselinePackId', params.baselinePackId)
    if (typeof params.limit === 'number') qs.set('limit', String(params.limit))
    if (typeof params.offset === 'number') qs.set('offset', String(params.offset))
    return requestJson(`/instances/${instanceId}/reports/compliance/exports?${qs.toString()}`)
  },

  async downloadInstanceComplianceExport(instanceId: string, exportId: string): Promise<Blob> {
    const response = await fetch(
      `${CONTROL_API_BASE_URL}/instances/${instanceId}/reports/compliance/exports/${exportId}/download`,
      {
        credentials: 'include',
      }
    )
    if (!response.ok) {
      const text = await response.text().catch(() => '')
      throw new ApiError(response.status, text || `HTTP ${response.status}`)
    }
    return response.blob()
  },

  async listSupportGrants(params: {
    instanceId?: string
    status?: SupportGrantStatus
  } = {}): Promise<SupportGrant[]> {
    if (!CONTROL_API_ENABLED) {
      return mockSupportGrants.filter((item) => {
        if (params.instanceId && item.instanceId !== params.instanceId) return false
        if (params.status && item.status !== params.status) return false
        return true
      })
    }
    const qs = new URLSearchParams()
    if (params.instanceId) qs.set('instanceId', params.instanceId)
    if (params.status) qs.set('status', params.status)
    return requestJson(`/support-grants${qs.size ? `?${qs.toString()}` : ''}`)
  },

  async createSupportGrant(payload: {
    instanceId: string
    capabilities: string[]
    startsAt: string
    expiresAt: string
    reason?: string
    ticketRef?: string
  }): Promise<SupportGrant> {
    if (!CONTROL_API_ENABLED) {
      const now = new Date().toISOString()
      const grant: SupportGrant = {
        id: `gr-${Math.random().toString(36).slice(2, 10)}`,
        customerOrgId: 'org-customer-local',
        instanceId: payload.instanceId,
        status: 'pending',
        requestedBy: 'operator@local',
        approvedBy: null,
        capabilities: payload.capabilities,
        reason: payload.reason ?? null,
        ticketRef: payload.ticketRef ?? null,
        startsAt: payload.startsAt,
        expiresAt: payload.expiresAt,
        createdAt: now,
        updatedAt: now,
      }
      mockSupportGrants.unshift(grant)
      return grant
    }
    return requestJson('/support-grants', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async approveSupportGrant(grantId: string, reason?: string): Promise<SupportGrant> {
    if (!CONTROL_API_ENABLED) {
      const target = mockSupportGrants.find((item) => item.id === grantId)
      if (!target) throw new ApiError(404, 'support grant not found')
      target.status = 'approved'
      target.approvedBy = 'operator@local'
      target.updatedAt = new Date().toISOString()
      if (reason) target.reason = reason
      return target
    }
    return requestJson(`/support-grants/${grantId}/approve`, {
      method: 'POST',
      body: JSON.stringify({ reason: reason ?? undefined }),
    })
  },

  async revokeSupportGrant(grantId: string, reason?: string): Promise<SupportGrant> {
    if (!CONTROL_API_ENABLED) {
      const target = mockSupportGrants.find((item) => item.id === grantId)
      if (!target) throw new ApiError(404, 'support grant not found')
      target.status = 'revoked'
      target.approvedBy = 'operator@local'
      target.updatedAt = new Date().toISOString()
      if (reason) target.reason = reason
      return target
    }
    return requestJson(`/support-grants/${grantId}/revoke`, {
      method: 'POST',
      body: JSON.stringify({ reason: reason ?? undefined }),
    })
  },

  async getIntegrationProviders(): Promise<IntegrationProvider[]> {
    if (!CONTROL_API_ENABLED) return mockIntegrationProviders
    return requestJson('/integrations/providers')
  },

  async getIntegrationConnections(instanceId?: string): Promise<IntegrationConnection[]> {
    if (!CONTROL_API_ENABLED) {
      if (!instanceId) return mockIntegrationConnections
      return mockIntegrationConnections.filter((item) => item.instanceId === instanceId)
    }
    const qs = new URLSearchParams()
    if (instanceId) qs.set('instanceId', instanceId)
    return requestJson(`/integrations/connections${qs.size ? `?${qs.toString()}` : ''}`)
  },

  async createIntegrationConnection(payload: {
    instanceId: string
    provider: IntegrationProvider['id']
    displayName: string
    config?: Record<string, unknown>
  }): Promise<IntegrationConnection> {
    if (!CONTROL_API_ENABLED) {
      const row: IntegrationConnection = {
        id: `conn-${Math.random().toString(16).slice(2, 10)}`,
        instanceId: payload.instanceId,
        provider: payload.provider,
        displayName: payload.displayName,
        status: 'disconnected',
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
        lastSuccessAt: null,
        lastError: null,
        config: payload.config ?? {},
        capabilities: mockIntegrationProviders.find((item) => item.id === payload.provider)?.capabilities ?? [],
      }
      mockIntegrationConnections.unshift(row)
      return row
    }
    return requestJson('/integrations/connections', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async connectIntegrationConnection(
    connectionId: string,
    payload: ConnectIntegrationPayload
  ): Promise<ConnectIntegrationResult> {
    if (!CONTROL_API_ENABLED) {
      const target = mockIntegrationConnections.find((item) => item.id === connectionId)
      if (!target) throw new ApiError(404, 'connection not found')
      const requiresOauth = target.provider === 'microsoft365' || target.provider === 'defender'
      target.status = requiresOauth ? 'authorization_required' : 'connected'
      target.updatedAt = new Date().toISOString()
      const result: ConnectIntegrationResult = {
        connection: target,
        status: target.status,
        authorizationUrl: requiresOauth ? 'https://login.microsoftonline.com' : null,
        message: requiresOauth ? 'authorization required' : 'connected',
      }
      return result
    }
    return requestJson(`/integrations/connections/${connectionId}/connect`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async disconnectIntegrationConnection(connectionId: string): Promise<IntegrationConnection> {
    if (!CONTROL_API_ENABLED) {
      const target = mockIntegrationConnections.find((item) => item.id === connectionId)
      if (!target) throw new ApiError(404, 'connection not found')
      target.status = 'disconnected'
      target.updatedAt = new Date().toISOString()
      return target
    }
    return requestJson(`/integrations/connections/${connectionId}/disconnect`, { method: 'POST' })
  },

  async getIntegrationConnectionHealth(connectionId: string): Promise<IntegrationConnectionHealth> {
    if (!CONTROL_API_ENABLED) {
      const target = mockIntegrationConnections.find((item) => item.id === connectionId)
      if (!target) throw new ApiError(404, 'connection not found')
      return {
        connectionId,
        status: target.status,
        lastSuccessAt: target.lastSuccessAt,
        lastError: target.lastError,
        requiresReauth: target.status === 'reauth_required',
      }
    }
    return requestJson(`/integrations/connections/${connectionId}/health`)
  },

  async triggerIntegrationSync(payload: {
    connectionId: string
    syncType: 'assets' | 'vulns' | 'tickets'
    trigger?: 'manual' | 'scheduled' | 'webhook'
  }): Promise<IntegrationSyncRun> {
    if (!CONTROL_API_ENABLED) {
      const target = mockIntegrationConnections.find((item) => item.id === payload.connectionId)
      if (!target) throw new ApiError(404, 'connection not found')
      const run: IntegrationSyncRun = {
        id: `sync-${Math.random().toString(16).slice(2, 10)}`,
        instanceId: target.instanceId,
        connectionId: target.id,
        provider: target.provider,
        syncType: payload.syncType,
        trigger: payload.trigger ?? 'manual',
        status: 'succeeded',
        startedAt: new Date().toISOString(),
        finishedAt: new Date().toISOString(),
        stats: { fetched: 1, upserted: 1, skipped: 0, errors: 0 },
      }
      target.lastSuccessAt = run.finishedAt
      target.status = 'connected'
      mockIntegrationSyncRuns.unshift(run)
      return run
    }
    return requestJson(`/integrations/connections/${payload.connectionId}/sync`, {
      method: 'POST',
      body: JSON.stringify({ syncType: payload.syncType, trigger: payload.trigger ?? 'manual' }),
    })
  },

  async getIntegrationSyncRuns(params: {
    instanceId?: string
    connectionId?: string
    limit?: number
  } = {}): Promise<IntegrationSyncRun[]> {
    if (!CONTROL_API_ENABLED) {
      return mockIntegrationSyncRuns.filter((item) => {
        if (params.instanceId && item.instanceId !== params.instanceId) return false
        if (params.connectionId && item.connectionId !== params.connectionId) return false
        return true
      })
    }
    const qs = new URLSearchParams()
    if (params.instanceId) qs.set('instanceId', params.instanceId)
    if (params.connectionId) qs.set('connectionId', params.connectionId)
    if (typeof params.limit === 'number') qs.set('limit', String(params.limit))
    return requestJson(`/integrations/sync-runs${qs.size ? `?${qs.toString()}` : ''}`)
  },

  async createSyncroTicket(payload: {
    instanceId: string
    title: string
    description: string
    severity?: 'low' | 'medium' | 'high' | 'critical'
    findingId?: string
    deviceName?: string
  }): Promise<{ provider: string; ticketId: string; ticketUrl?: string; status: string }> {
    if (!CONTROL_API_ENABLED) {
      return {
        provider: 'syncro',
        ticketId: `SYNC-${Math.random().toString(16).slice(2, 8).toUpperCase()}`,
        ticketUrl: '',
        status: 'created',
      }
    }
    return requestJson('/integrations/syncro/tickets', {
      method: 'POST',
      body: JSON.stringify({
        instanceId: payload.instanceId,
        title: payload.title,
        description: payload.description,
        severity: payload.severity ?? 'medium',
        findingId: payload.findingId,
        deviceName: payload.deviceName,
      }),
    })
  },

  async enableInstanceKeycloak(
    instanceId: string,
    payload: EnableInstanceKeycloakPayload
  ): Promise<EnableInstanceKeycloakResult> {
    return requestJson(`/instances/${instanceId}/keycloak/enable`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async deleteInstance(
    instanceId: string,
    reason: string,
    options?: {
      keepData?: boolean
      keepDatabase?: boolean
      keepDns?: boolean
    }
  ): Promise<void> {
    if (!CONTROL_API_ENABLED) {
      const idx = mockInstances.findIndex((item) => item.id === instanceId)
      if (idx >= 0) mockInstances.splice(idx, 1)
      delete mockPlacements[instanceId]
      return
    }
    try {
      await requestJson(`/instances/${instanceId}`, {
        method: 'DELETE',
        body: JSON.stringify({
          reason,
          keepData: Boolean(options?.keepData),
          keepDatabase: Boolean(options?.keepDatabase),
          keepDns: Boolean(options?.keepDns),
        }),
      })
    } catch (error) {
      notifyError(error, 'Unable to deprovision instance')
      throw error
    }
  },

  async getLibraryItems(type: 'software' | 'script'): Promise<LibraryItem[]> {
    if (!CONTROL_API_ENABLED) {
      return mockLibraryItems.filter((item) => item.type === type)
    }
    return requestJson(`/library/${type}`)
  },

  async getLibraryItemDetail(type: 'software' | 'script', itemId: string): Promise<LibraryItem> {
    if (!CONTROL_API_ENABLED) {
      return mockLibraryItems.find((item) => item.id === itemId) ?? mockLibraryItems[0]
    }
    return requestJson(`/library/${type}/${itemId}`)
  },

  async getLibraryImpact(
    type: 'software' | 'script',
    itemId: string
  ): Promise<LibraryImpactSummary> {
    if (!CONTROL_API_ENABLED) {
      return { itemId, itemType: type, referenceCount: 0, revisions: [] }
    }
    return requestJson(`/library/${type}/${itemId}/impact`)
  },

  async getSoftwareValidationQueue(filters?: {
    status?: SoftwareValidationStatus
    search?: string
  }): Promise<SoftwareValidationQueueItem[]> {
    if (!CONTROL_API_ENABLED) {
      const items: SoftwareValidationQueueItem[] = []
      for (const item of mockLibraryItems.filter((entry) => entry.type === 'software')) {
        for (const version of item.versions) {
          const record = ensureMockSoftwareValidation(item, version)
          items.push({
            itemId: item.id,
            itemName: item.name,
            version: version.version,
            versionId: record.versionId,
            sourceType: version.sourceType ?? 'winget',
            supportTier: item.supportTier,
            status: record.status,
            latestEvidenceAt: record.evidence[0]?.collectedAt ?? null,
            decidedAt: record.decidedAt ?? null,
            decidedBy: record.decidedBy ?? null,
            summary: record.decisionSummary ?? null,
            failureSummary: record.failureSummary ?? null,
            failSignalCount: record.evidence.filter((entry) => entry.signalLevel === 'fail').length,
          })
        }
      }
      return items.filter((entry) => {
        if (filters?.status && entry.status !== filters.status) return false
        if (filters?.search) {
          const q = filters.search.toLowerCase()
          return (
            entry.itemName.toLowerCase().includes(q) ||
            entry.itemId.toLowerCase().includes(q) ||
            entry.version.toLowerCase().includes(q)
          )
        }
        return true
      })
    }
    const params = new URLSearchParams()
    if (filters?.status) params.set('status', filters.status)
    if (filters?.search) params.set('search', filters.search)
    const suffix = params.toString()
    return requestJson(`/library/software/validation/queue${suffix ? `?${suffix}` : ''}`)
  },

  async getSoftwareValidation(itemId: string, version: string): Promise<SoftwareValidationRecord> {
    if (!CONTROL_API_ENABLED) {
      const item = mockLibraryItems.find((entry) => entry.id === itemId && entry.type === 'software')
      if (!item) throw new Error('Item not found')
      const versionRow = item.versions.find((entry) => entry.version === version)
      if (!versionRow) throw new Error('Version not found')
      return ensureMockSoftwareValidation(item, versionRow)
    }
    return requestJson(`/library/software/${itemId}/versions/${encodeURIComponent(version)}/validation`)
  },

  async updateSoftwareValidation(
    itemId: string,
    version: string,
    payload: {
      status: SoftwareValidationStatus
      validationProfile?: string
      decisionSummary?: string
      reason?: string
      correlationId?: string
    }
  ): Promise<SoftwareValidationRecord> {
    if (!CONTROL_API_ENABLED) {
      const item = mockLibraryItems.find((entry) => entry.id === itemId && entry.type === 'software')
      if (!item) throw new Error('Item not found')
      const versionRow = item.versions.find((entry) => entry.version === version)
      if (!versionRow) throw new Error('Version not found')
      const record = ensureMockSoftwareValidation(item, versionRow)
      const now = new Date().toISOString()
      record.history.unshift({
        id: `svh-${Math.random().toString(16).slice(2, 10)}`,
        fromStatus: record.status,
        toStatus: payload.status,
        reason: payload.reason ?? null,
        actor: 'operator@local',
        correlationId: payload.correlationId ?? null,
        createdAt: now,
      })
      record.status = payload.status
      record.validationProfile = payload.validationProfile ?? record.validationProfile
      record.decisionSummary = payload.decisionSummary ?? record.decisionSummary
      record.decidedBy = 'operator@local'
      record.decidedAt = now
      record.updatedAt = now
      versionRow.validationStatus = payload.status
      versionRow.validationProfile = record.validationProfile
      versionRow.validationSummary = record.decisionSummary
      versionRow.validatedAt = record.decidedAt
      versionRow.validatedBy = record.decidedBy
      return record
    }
    return requestJson(`/library/software/${itemId}/versions/${encodeURIComponent(version)}/validation`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    })
  },

  async addSoftwareValidationEvidence(
    itemId: string,
    version: string,
    payload: {
      signalKey: string
      signalValue?: Record<string, unknown> | string | number | boolean | null
      signalLevel?: SoftwareValidationSignalLevel
      source?: 'manual' | 'agent' | 'ci'
      collectedAt?: string
    }
  ): Promise<SoftwareValidationRecord> {
    if (!CONTROL_API_ENABLED) {
      const item = mockLibraryItems.find((entry) => entry.id === itemId && entry.type === 'software')
      if (!item) throw new Error('Item not found')
      const versionRow = item.versions.find((entry) => entry.version === version)
      if (!versionRow) throw new Error('Version not found')
      const record = ensureMockSoftwareValidation(item, versionRow)
      const now = payload.collectedAt ?? new Date().toISOString()
      record.evidence.unshift({
        id: `sve-${Math.random().toString(16).slice(2, 10)}`,
        signalKey: payload.signalKey,
        signalValue: payload.signalValue ?? null,
        signalLevel: payload.signalLevel ?? 'info',
        source: payload.source ?? 'manual',
        collectedAt: now,
      })
      const latestFail = record.evidence.find((entry) => entry.signalLevel === 'fail') ?? null
      record.latestFailSignal = latestFail ? { ...latestFail } : null
      record.failureSummary = latestFail
        ? typeof latestFail.signalValue === 'string'
          ? latestFail.signalValue
          : `${latestFail.signalKey} failed`
        : null
      record.updatedAt = now
      return record
    }
    return requestJson(
      `/library/software/${itemId}/versions/${encodeURIComponent(version)}/validation/evidence`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    )
  },

  async validateScript(content: string): Promise<ScriptValidationResult> {
    if (!CONTROL_API_ENABLED) {
      const warnings: string[] = []
      const errors: string[] = []
      const lower = content.toLowerCase()
      if (lower.includes('invoke-expression')) warnings.push('Contains risky pattern: invoke-expression')
      if (lower.includes('rm -rf /')) errors.push('Contains blocked pattern: rm -rf /')
      return {
        warnings,
        errors,
        sha256: `mock-${Math.random().toString(16).slice(2, 18)}`,
      }
    }
    return requestJson('/library/script/validate', {
      method: 'POST',
      body: JSON.stringify({ content }),
    })
  },

  async createLibraryItem(
    type: 'software' | 'script',
    payload: CreateLibraryItemPayload
  ): Promise<LibraryItem> {
    if (!CONTROL_API_ENABLED) {
      const item: LibraryItem = {
        id: `${type}-${Math.random().toString(16).slice(2, 10)}`,
        name: payload.name,
        type,
        supportTier: payload.supportTier,
        deprecated: Boolean(payload.deprecated),
        latestVersion: payload.version,
        description: payload.description ?? null,
        tags: payload.tags ?? [],
        latestStatus: payload.status,
        latestSha256: payload.sha256 ?? null,
        versions: [
          {
            id: `${type}:${payload.version}`,
            version: payload.version,
            createdAt: new Date().toISOString(),
            status: payload.status,
            sha256: payload.sha256 ?? `mock-${Math.random().toString(16).slice(2, 14)}`,
            notes: payload.notes ?? null,
            content: payload.content ?? null,
            language: payload.language ?? (type === 'script' ? 'powershell' : 'generic'),
            sourceType: payload.sourceType ?? null,
            wingetId: payload.wingetId ?? null,
            definitionJson: payload.definitionJson ?? null,
            validationStatus: type === 'software' ? 'pending' : null,
          },
        ],
      }
      mockLibraryItems.unshift(item)
      if (type === 'software') {
        ensureMockSoftwareValidation(item, item.versions[0])
      }
      return item
    }
    return requestJson(`/library/${type}`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async updateLibraryItem(
    type: 'software' | 'script',
    itemId: string,
    payload: UpdateLibraryItemPayload
  ): Promise<LibraryItem> {
    if (!CONTROL_API_ENABLED) {
      const idx = mockLibraryItems.findIndex((item) => item.id === itemId && item.type === type)
      if (idx < 0) throw new Error('Item not found')
      const current = mockLibraryItems[idx]
      mockLibraryItems[idx] = {
        ...current,
        ...payload,
        tags: payload.tags ?? current.tags,
      }
      return mockLibraryItems[idx]
    }
    return requestJson(`/library/${type}/${itemId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
  },

  async createLibraryVersion(
    type: 'software' | 'script',
    itemId: string,
    payload: CreateLibraryVersionPayload
  ): Promise<LibraryItem> {
    if (!CONTROL_API_ENABLED) {
      const idx = mockLibraryItems.findIndex((item) => item.id === itemId && item.type === type)
      if (idx < 0) throw new Error('Item not found')
      const version: LibraryVersion = {
        id: `${itemId}:${payload.version}`,
        version: payload.version,
        createdAt: new Date().toISOString(),
        status: payload.status,
        sha256: payload.sha256 ?? `mock-${Math.random().toString(16).slice(2, 14)}`,
        notes: payload.notes ?? null,
        content: payload.content ?? null,
        language: payload.language ?? (type === 'script' ? 'powershell' : 'generic'),
        sourceType: payload.sourceType ?? null,
        wingetId: payload.wingetId ?? null,
        definitionJson: payload.definitionJson ?? null,
        validationStatus: type === 'software' ? 'pending' : null,
      }
      const current = mockLibraryItems[idx]
      mockLibraryItems[idx] = {
        ...current,
        latestVersion: payload.version,
        latestStatus: payload.status,
        latestSha256: version.sha256,
        versions: [...current.versions, version],
      }
      if (type === 'software') {
        ensureMockSoftwareValidation(mockLibraryItems[idx], version)
      }
      return mockLibraryItems[idx]
    }
    return requestJson(`/library/${type}/${itemId}/versions`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async setLibraryLatest(
    type: 'software' | 'script',
    itemId: string,
    version: string
  ): Promise<LibraryItem> {
    if (!CONTROL_API_ENABLED) {
      const idx = mockLibraryItems.findIndex((item) => item.id === itemId && item.type === type)
      if (idx < 0) throw new Error('Item not found')
      const match = mockLibraryItems[idx].versions.find((entry) => entry.version === version)
      if (!match) throw new Error('Version not found')
      mockLibraryItems[idx] = {
        ...mockLibraryItems[idx],
        latestVersion: version,
        latestStatus: match.status,
        latestSha256: match.sha256,
      }
      return mockLibraryItems[idx]
    }
    return requestJson(`/library/${type}/${itemId}/set-latest`, {
      method: 'POST',
      body: JSON.stringify({ version }),
    })
  },

  async deleteLibraryItem(type: 'software' | 'script', itemId: string): Promise<void> {
    if (!CONTROL_API_ENABLED) {
      const idx = mockLibraryItems.findIndex((item) => item.id === itemId && item.type === type)
      if (idx >= 0) mockLibraryItems.splice(idx, 1)
      return
    }
    await requestJson(`/library/${type}/${itemId}`, {
      method: 'DELETE',
    })
  },

  async getNodes(): Promise<NodeSummary[]> {
    if (!CONTROL_API_ENABLED) return mockNodes
    return requestJson('/nodes')
  },

  async getNode(nodeId: string): Promise<NodeDetail> {
    if (!CONTROL_API_ENABLED) {
      const node = mockNodes.find((item) => item.id === nodeId) ?? mockNodes[0]
      return { ...node, labels: { provider: 'local', role: 'bootstrap' }, capacitySnapshots: [] }
    }
    return requestJson(`/nodes/${nodeId}`)
  },

  async registerNode(payload: {
    name: string
    address: string
    region: string
    maxInstances: number
    labels?: Record<string, string>
  }): Promise<NodeDetail> {
    if (!CONTROL_API_ENABLED) {
      const node: NodeDetail = {
        id: `node-${Math.random().toString(16).slice(2, 10)}`,
        name: payload.name,
        address: payload.address,
        region: payload.region,
        status: 'active',
        maxInstances: payload.maxInstances,
        currentInstances: 0,
        lastHeartbeat: new Date().toISOString(),
        latestCapacity: null,
        labels: payload.labels ?? {},
        capacitySnapshots: [],
      }
      mockNodes.unshift(node)
      return node
    }
    return requestJson('/nodes/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async createNodeOnboardingToken(
    payload: CreateNodeOnboardingTokenPayload
  ): Promise<NodeOnboardingTokenResponse> {
    if (!CONTROL_API_ENABLED) {
      return {
        token: `onboard-${Math.random().toString(16).slice(2, 14)}`,
        expiresAt: new Date(Date.now() + (payload.ttlSeconds ?? 900) * 1000).toISOString(),
        bootstrapScript: `#!/usr/bin/env bash\n# mock onboarding script\n# region=${payload.region}\n# maxInstances=${payload.maxInstances}\n`,
      }
    }
    return requestJson('/nodes/onboarding/tokens', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async getNodeOnboardingTokens(): Promise<NodeOnboardingTokenSummary[]> {
    if (!CONTROL_API_ENABLED) return []
    return requestJson('/nodes/onboarding/tokens')
  },

  async revokeNodeOnboardingToken(tokenId: string): Promise<NodeOnboardingTokenSummary> {
    if (!CONTROL_API_ENABLED) {
      return {
        id: tokenId,
        createdAt: new Date().toISOString(),
        expiresAt: new Date().toISOString(),
        usedAt: new Date().toISOString(),
        status: 'revoked',
        region: 'us-west-sea',
        maxInstances: 50,
        labels: {},
      }
    }
    return requestJson(`/nodes/onboarding/tokens/${tokenId}/revoke`, {
      method: 'POST',
    })
  },

  async updateNodeState(
    nodeId: string,
    action: 'drain' | 'activate' | 'decommission',
    reason: string
  ): Promise<void> {
    if (!CONTROL_API_ENABLED) return
    await requestJson(`/nodes/${nodeId}/${action}`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    })
  },

  async getRevisions(channel?: FeedChannel): Promise<FeedRevision[]> {
    if (!CONTROL_API_ENABLED) {
      return channel ? mockRevisions.filter((rev) => rev.channel === channel) : mockRevisions
    }
    const params = channel ? `?channel=${channel}` : ''
    return requestJson(`/feed/revisions${params}`)
  },

  async getRevisionDetail(channel: FeedChannel, revision: string): Promise<FeedRevisionDetail> {
    if (!CONTROL_API_ENABLED) {
      const revisionData =
        mockRevisions.find((rev) => rev.revision === revision) ?? mockRevisions[0]
      return {
        ...revisionData,
        signature: 'ed25519:89ab...12ff',
        scripts: mockLibraryItems.filter((item) => item.type === 'script'),
        software: mockLibraryItems.filter((item) => item.type === 'software'),
        downloadUrl: '#',
      }
    }
    return requestJson(`/feed/revisions/${channel}/${revision}`)
  },

  async getRevisionPublishPreflight(revision: string): Promise<PublishRevisionPreflight> {
    if (!CONTROL_API_ENABLED) {
      return { revision, channel: 'stable', blocked: false, issues: [] }
    }
    return requestJson(`/feed/revisions/${revision}/preflight`)
  },

  async createRevision(payload: {
    channel: FeedChannel
    notes: string
    scripts: Array<{ id: string; version: string }>
    software: Array<{ id: string; version: string }>
  }): Promise<{ revision: string }> {
    if (!CONTROL_API_ENABLED) {
      return { revision: 'draft-2025-02-08-01' }
    }
    return requestJson(`/feed/revisions`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async publishRevision(
    revision: string,
    payload?: { force?: boolean; reason?: string }
  ): Promise<PublishRevisionPreflight> {
    if (!CONTROL_API_ENABLED) {
      return { revision, channel: 'stable', blocked: false, issues: [] }
    }
    return requestJson(`/feed/revisions/${revision}/publish`, {
      method: 'POST',
      body: JSON.stringify({
        force: Boolean(payload?.force),
        reason: payload?.reason,
      }),
    })
  },

  async verifyRevision(revision: string): Promise<FeedRevisionVerifyResult> {
    if (!CONTROL_API_ENABLED) {
      return {
        revision,
        channel: 'stable',
        verified: true,
        latestRevision: revision,
        latestPublishedAt: new Date().toISOString(),
      }
    }
    return requestJson(`/feed/revisions/${revision}/verify`)
  },

  async getFeedReleaseStatus(
    revision: string,
    payload?: { environment?: ControlEnvironment; includeFrozen?: boolean }
  ): Promise<FeedReleaseStatus> {
    if (!CONTROL_API_ENABLED) {
      return {
        revision,
        channel: 'stable',
        status: 'released',
        message: 'Mock release status',
        stages: [
          { key: 'preflight', label: 'Preflight', status: 'passed' },
          { key: 'publish', label: 'Publish', status: 'passed' },
          { key: 'pointer_verify', label: 'Pointer Verify', status: 'passed' },
          { key: 'rollout', label: 'Rollout Snapshot', status: 'warning' },
        ],
        verify: {
          revision,
          channel: 'stable',
          verified: true,
          latestRevision: revision,
          latestPublishedAt: new Date().toISOString(),
        },
        rollout: {
          environment: payload?.environment ?? 'prod',
          total: 10,
          onRevision: 8,
          outOfDate: 2,
          failed: 1,
          pending: 1,
          frozen: 0,
          sampledAt: new Date().toISOString(),
          failureBuckets: [{ reason: 'feed sync failed', count: 1 }],
        },
      }
    }
    const params = new URLSearchParams()
    params.set('environment', payload?.environment ?? 'prod')
    params.set('includeFrozen', String(Boolean(payload?.includeFrozen)))
    return requestJson(`/feed/releases/${revision}/status?${params.toString()}`)
  },

  async releaseRevision(
    revision: string,
    payload?: {
      force?: boolean
      reason?: string
      environment?: ControlEnvironment
      includeFrozen?: boolean
    }
  ): Promise<FeedReleaseStatus> {
    if (!CONTROL_API_ENABLED) {
      return this.getFeedReleaseStatus(revision, payload)
    }
    return requestJson(`/feed/revisions/${revision}/release`, {
      method: 'POST',
      body: JSON.stringify({
        force: Boolean(payload?.force),
        reason: payload?.reason,
        environment: payload?.environment ?? 'prod',
        includeFrozen: Boolean(payload?.includeFrozen),
      }),
    })
  },

  async getAuditEntries(filters?: {
    search?: string
    action?: string
    instance?: string
    page?: number
    pageSize?: number
  }): Promise<{ items: AuditEntry[]; total: number }> {
    if (!CONTROL_API_ENABLED) {
      let items = [...mockAudit]
      if (filters?.search) {
        const q = filters.search.toLowerCase()
        items = items.filter(
          (entry) =>
            entry.actor.toLowerCase().includes(q) ||
            entry.action.toLowerCase().includes(q) ||
            entry.instanceName?.toLowerCase().includes(q)
        )
      }
      if (filters?.action) items = items.filter((entry) => entry.action === filters.action)
      if (filters?.instance) items = items.filter((entry) => entry.instanceId === filters.instance)
      const page = filters?.page ?? 1
      const pageSize = filters?.pageSize ?? 10
      return paginate(items, page, pageSize)
    }
    const params = new URLSearchParams()
    if (filters?.search) params.set('search', filters.search)
    if (filters?.action) params.set('action', filters.action)
    if (filters?.instance) params.set('instance', filters.instance)
    if (filters?.page) params.set('page', filters.page.toString())
    if (filters?.pageSize) params.set('pageSize', filters.pageSize.toString())
    return requestJson(`/audit?${params.toString()}`)
  },

  async provisionInstance(payload: {
    slug: string
    customer: string
    environment: string
    region: string
    channel?: FeedChannel
    profile?: string
    apiImageOverride?: string
    uiImageOverride?: string
    approvalRef?: string
    idempotencyKey?: string
    preferredNodeId?: string
    dryRun?: boolean
  }): Promise<ProvisioningJob> {
    if (!CONTROL_API_ENABLED) {
      const instanceId = `inst-${Math.random().toString(16).slice(2, 10)}`
      const job: ProvisioningJob = {
        id: `job-${Math.random().toString(16).slice(2, 10)}`,
        slug: payload.slug,
        profile: payload.profile ?? 'standard',
        // mock path: keep requested deployment knobs in returned job logs
        status: 'succeeded',
        createdAt: new Date().toISOString(),
        startedAt: new Date().toISOString(),
        finishedAt: new Date().toISOString(),
        nodeId: payload.preferredNodeId ?? mockNodes[0]?.id ?? 'node-001',
        instanceId,
        tenantUrl: `https://${payload.slug}.baseliner.online`,
        dryRun: Boolean(payload.dryRun),
        idempotencyKey: payload.idempotencyKey?.trim() || null,
        cancelRequested: false,
        logs: ['mock provisioning complete'],
        dnsStatus: payload.dryRun ? 'skipped' : 'ok',
        readinessStatus: payload.dryRun ? 'skipped' : 'ok',
        readinessPolicy: 'prod_strict',
        verificationSummary: payload.dryRun
          ? 'dry-run skips readiness verification'
          : 'readiness checks satisfied for provisioning completion',
      }
      mockProvisioningJobs.unshift(job)
      mockProvisioningJobSteps[job.id] = [
        {
          id: `step-${Math.random().toString(16).slice(2, 10)}`,
          jobId: job.id,
          ordinal: 1,
          name: 'schedule',
          status: 'ok',
          message: `selected node ${job.nodeId}`,
          timestamp: new Date().toISOString(),
        },
        {
          id: `step-${Math.random().toString(16).slice(2, 10)}`,
          jobId: job.id,
          ordinal: 2,
          name: 'dry_run',
          status: 'ok',
          message: 'simulated provisioning dry-run',
          timestamp: new Date().toISOString(),
        },
      ]
      mockPlacements[instanceId] = {
        instanceId,
        nodeId: job.nodeId ?? 'node-001',
        assignedAt: new Date().toISOString(),
        status: 'assigned',
      }
      return job
    }
    return requestJson('/instances/provision', {
      method: 'POST',
      body: JSON.stringify({
        ...payload,
        channel: payload.channel ?? 'stable',
        profile: payload.profile ?? 'standard',
        apiImageOverride: payload.apiImageOverride?.trim() || undefined,
        uiImageOverride: payload.uiImageOverride?.trim() || undefined,
        approvalRef: payload.approvalRef?.trim() || undefined,
        idempotencyKey: payload.idempotencyKey?.trim() || undefined,
        dryRun: payload.dryRun ?? false,
      }),
    })
  },

  async getProvisionPreflight(payload: {
    region: string
    preferredNodeId?: string
  }): Promise<ProvisionPreflightResult> {
    if (!CONTROL_API_ENABLED) {
      const nodes = mockNodes.map((node) => {
        const schedulable = node.status === 'active' && node.currentInstances < node.maxInstances
        return {
          id: node.id,
          name: node.name,
          region: node.region,
          status: node.status,
          currentInstances: node.currentInstances,
          maxInstances: node.maxInstances,
          schedulable,
          reason: schedulable ? null : 'node unavailable or at capacity',
        }
      })
      const selected = nodes.find(
        (node) =>
          node.schedulable &&
          node.region === payload.region &&
          (!payload.preferredNodeId || node.id === payload.preferredNodeId)
      )
      return {
        region: payload.region,
        preferredNodeId: payload.preferredNodeId ?? null,
        selectedNodeId: selected?.id ?? null,
        schedulable: Boolean(selected),
        reasons: selected ? [] : ['no schedulable nodes matched the selected region/preferences'],
        nodes,
      }
    }
    return requestJson('/instances/preflight', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async getProvisioningJobs(page = 1, pageSize = 20): Promise<{ items: ProvisioningJob[]; total: number }> {
    if (!CONTROL_API_ENABLED) return paginate(mockProvisioningJobs, page, pageSize)
    return requestJson(`/provisioning/jobs?page=${page}&pageSize=${pageSize}`)
  },

  async getProvisioningJob(jobId: string): Promise<ProvisioningJob> {
    if (!CONTROL_API_ENABLED) return mockProvisioningJobs.find((item) => item.id === jobId) ?? mockProvisioningJobs[0]
    return requestJson(`/provisioning/jobs/${jobId}`)
  },

  async getProvisioningJobSteps(jobId: string): Promise<ProvisioningJobStep[]> {
    if (!CONTROL_API_ENABLED) return mockProvisioningJobSteps[jobId] ?? []
    return requestJson(`/provisioning/jobs/${jobId}/steps`)
  },

  async retryProvisioningJob(jobId: string): Promise<ProvisioningJob> {
    if (!CONTROL_API_ENABLED) {
      return mockProvisioningJobs.find((item) => item.id === jobId) ?? mockProvisioningJobs[0]
    }
    return requestJson(`/provisioning/jobs/${jobId}/retry`, { method: 'POST' })
  },

  async cancelProvisioningJob(jobId: string): Promise<ProvisioningJob> {
    if (!CONTROL_API_ENABLED) {
      const current = mockProvisioningJobs.find((item) => item.id === jobId)
      if (!current) throw new Error('Provisioning job not found')
      current.status = 'failed'
      current.cancelRequested = true
      current.error = 'canceled by operator'
      return current
    }
    return requestJson(`/provisioning/jobs/${jobId}/cancel`, { method: 'POST' })
  },

  async getProvisioningReaperStatus(): Promise<ProvisioningReaperStatus> {
    if (!CONTROL_API_ENABLED) return mockProvisioningReaperStatus
    const status = await requestJson<ProvisioningReaperStatus>('/provisioning/reaper')
    mockProvisioningReaperStatus = status
    return status
  },

  async getUsers(): Promise<UserAccount[]> {
    if (!CONTROL_API_ENABLED) return mockUsers
    return requestJson('/users')
  },

  async inviteUser(payload: { name: string; email: string; role: UserAccount['role'] }) {
    if (!CONTROL_API_ENABLED) return
    await requestJson('/users/invite', { method: 'POST', body: JSON.stringify(payload) })
  },

  async updateUserRole(userId: string, role: UserAccount['role']) {
    if (!CONTROL_API_ENABLED) return
    await requestJson(`/users/${userId}/role`, { method: 'POST', body: JSON.stringify({ role }) })
  },

  async getSettings(): Promise<SettingsInfo> {
    if (!CONTROL_API_ENABLED) return mockSettings
    return requestJson('/settings')
  },

  async getRolloutConfig(): Promise<RolloutConfig> {
    if (!CONTROL_API_ENABLED) return mockRolloutConfig
    return requestJson('/settings/rollout')
  },

  async updateRolloutConfig(payload: RolloutConfig): Promise<RolloutConfig> {
    if (!CONTROL_API_ENABLED) {
      mockRolloutConfig.stable = payload.stable
      mockRolloutConfig.beta = payload.beta
      mockRolloutConfig.updatedAt = new Date().toISOString()
      return mockRolloutConfig
    }
    return requestJson('/settings/rollout', {
      method: 'PUT',
      body: JSON.stringify({ stable: payload.stable, beta: payload.beta }),
    })
  },

  async getApiTokens(): Promise<null | Array<{ id: string; label: string; createdAt: string }>> {
    if (!CONTROL_API_ENABLED || !API_TOKEN_FEATURE) return null
    return requestJson('/settings/api-tokens')
  },
}
