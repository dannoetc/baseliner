import { expect, test } from '@playwright/test'

type ApiPayload = Record<string, unknown> | unknown[]

const nodes = [
  {
    id: 'node-001',
    name: 'bootstrap-node',
    address: '10.0.0.10',
    region: 'us-west-sea',
    status: 'active',
    maxInstances: 30,
    currentInstances: 11,
    lastHeartbeat: '2026-02-20T00:00:00Z',
    latestCapacity: {
      id: 'cap-001',
      nodeId: 'node-001',
      timestamp: '2026-02-20T00:00:00Z',
      cpuAllocatableMillicores: 8000,
      cpuUsedMillicores: 3200,
      memoryAllocatableMb: 32768,
      memoryUsedMb: 19456,
      diskAllocatableGb: 400,
      diskUsedGb: 212,
      instanceCount: 11,
    },
  },
  {
    id: 'node-002',
    name: 'burst-node',
    address: '10.0.0.11',
    region: 'us-west-sea',
    status: 'draining',
    maxInstances: 20,
    currentInstances: 8,
    lastHeartbeat: '2026-02-20T00:00:00Z',
    latestCapacity: {
      id: 'cap-002',
      nodeId: 'node-002',
      timestamp: '2026-02-20T00:00:00Z',
      cpuAllocatableMillicores: 6000,
      cpuUsedMillicores: 3100,
      memoryAllocatableMb: 24576,
      memoryUsedMb: 12000,
      diskAllocatableGb: 300,
      diskUsedGb: 145,
      instanceCount: 8,
    },
  },
]

const nodeDetail = {
  ...nodes[0],
  labels: { provider: 'linode', zone: 'sea-a' },
  capacitySnapshots: [
    {
      id: 'cap-001',
      nodeId: 'node-001',
      timestamp: '2026-02-20T00:00:00Z',
      cpuAllocatableMillicores: 8000,
      cpuUsedMillicores: 3200,
      memoryAllocatableMb: 32768,
      memoryUsedMb: 19456,
      diskAllocatableGb: 400,
      diskUsedGb: 212,
      instanceCount: 11,
    },
  ],
}

const jobs = {
  items: [
    {
      id: 'job-001',
      slug: 'acme',
      profile: 'standard',
      status: 'running',
      createdAt: '2026-02-20T00:00:00Z',
      nodeId: 'node-001',
      instanceId: null,
      tenantUrl: null,
      dryRun: true,
      idempotencyKey: 'idem-001',
      cancelRequested: false,
      logs: [],
      error: null,
    },
    {
      id: 'job-002',
      slug: 'beta-inc',
      profile: 'high-throughput',
      status: 'failed',
      createdAt: '2026-02-19T21:00:00Z',
      nodeId: 'node-002',
      instanceId: null,
      tenantUrl: null,
      dryRun: false,
      idempotencyKey: 'idem-002',
      cancelRequested: false,
      logs: [],
      error: 'dns timeout',
    },
  ],
  total: 2,
}

const stepsByJob: Record<string, ApiPayload> = {
  'job-001': [
    {
      id: 'step-1',
      jobId: 'job-001',
      ordinal: 1,
      name: 'schedule_target',
      status: 'ok',
      message: 'selected node-001',
      timestamp: '2026-02-20T00:00:01Z',
    },
  ],
  'job-002': [
    {
      id: 'step-2',
      jobId: 'job-002',
      ordinal: 1,
      name: 'dns_upsert',
      status: 'error',
      message: 'cloudflare timeout',
      timestamp: '2026-02-20T00:01:02Z',
    },
  ],
}

async function mockApi(page: Parameters<typeof test>[0]['page']) {
  await page.route('**/*', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname

    if (path.endsWith('/auth/me')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ authenticated: true }) })
      return
    }

    if (path.endsWith('/auth/login')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ authenticated: true }) })
      return
    }

    if (path.endsWith('/auth/logout')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ authenticated: false }) })
      return
    }

    if (!path.includes('/api/')) {
      await route.continue()
      return
    }

    const cleanedPath = path.replace('/api', '')

    const respond = async (payload: ApiPayload) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(payload),
      })
    }

    if (cleanedPath === '/dashboard/metrics') {
      await respond({
        totalInstances: 2,
        healthyInstances: 1,
        offlineInstances: 1,
        outOfDateFeed: 1,
        syncFailures24h: 1,
      })
      return
    }

    if (cleanedPath === '/dashboard/alerts') {
      await respond([{ id: 'a1', severity: 'warning', message: 'node pressure', instanceId: 'inst-1' }])
      return
    }

    if (cleanedPath === '/dashboard/activity') {
      await respond([
        {
          id: 'act-1',
          type: 'instance_sync',
          message: 'sync completed',
          timestamp: '2026-02-20T00:00:00Z',
        },
      ])
      return
    }

    if (cleanedPath === '/dashboard/database') {
      await respond({
        totalDatabases: 2,
        healthyDatabases: 2,
        degradedDatabases: 0,
        offlineDatabases: 0,
        unknownDatabases: 0,
        totalSizeBytes: 1000,
        checkedAt: '2026-02-20T00:00:00Z',
      })
      return
    }

    if (cleanedPath === '/database/instances') {
      await respond([])
      return
    }

    if (cleanedPath === '/instances') {
      await respond({
        items: [
          {
            id: 'inst-1',
            slug: 'acme',
            customer: 'Acme',
            environment: 'prod',
            region: 'us-west-sea',
            health: 'healthy',
            lastHeartbeat: '2026-02-20T00:00:00Z',
            channel: 'stable',
            lastRevision: 'rev-1',
            syncStatus: 'synced',
            frozen: false,
            tenantUrl: 'https://acme.baseliner.online',
          },
        ],
        total: 1,
      })
      return
    }

    if (cleanedPath === '/feed/revisions') {
      await respond([
        {
          revision: 'rev-1',
          channel: 'stable',
          publishedAt: '2026-02-20T00:00:00Z',
          notes: 'stable',
          scriptsCount: 1,
          softwareCount: 1,
          status: 'published',
        },
      ])
      return
    }

    if (cleanedPath === '/nodes') {
      await respond(nodes)
      return
    }

    if (cleanedPath === '/nodes/node-001') {
      await respond(nodeDetail)
      return
    }

    if (cleanedPath === '/nodes/node-002') {
      await respond({ ...nodeDetail, ...nodes[1], id: 'node-002', name: 'burst-node' })
      return
    }

    if (cleanedPath === '/provisioning/jobs') {
      await respond(jobs)
      return
    }

    if (cleanedPath === '/provisioning/reaper/status') {
      await respond({
        enabled: true,
        runningTimeoutSeconds: 1800,
        reaperIntervalSeconds: 5,
        lastRunAt: '2026-02-20T00:00:00Z',
        lastReapedCount: 1,
        totalReapedCount: 4,
      })
      return
    }

    if (cleanedPath === '/settings') {
      await respond({
        appName: 'Baseliner Control Plane',
        feedPublicKey: 'pk',
        environment: 'production',
        region: 'us-west-sea',
        controlPlaneVersion: '1.0.0',
      })
      return
    }

    if (cleanedPath === '/instances/preflight') {
      await respond({
        schedulable: true,
        selectedNodeId: 'node-001',
        reasons: [],
        candidates: [],
      })
      return
    }

    if (cleanedPath === '/provisioning/jobs/job-001/steps') {
      await respond(stepsByJob['job-001'])
      return
    }

    if (cleanedPath === '/provisioning/jobs/job-002/steps') {
      await respond(stepsByJob['job-002'])
      return
    }

    if (
      route.request().method() !== 'GET' &&
      (cleanedPath.startsWith('/nodes/') ||
        cleanedPath.startsWith('/provisioning-jobs/') ||
        cleanedPath === '/provision')
    ) {
      await respond({ ok: true })
      return
    }

    await respond({})
  })
}

test('prompts for sign-in when the session API rejects the browser', async ({ page }) => {
  await page.route('**/api/auth/me', async (route) => {
    expect(route.request().headers()['x-control-admin-key']).toBeUndefined()
    await route.fulfill({ status: 401, json: { detail: 'unauthorized' } })
  })

  await page.goto('/dashboard')
  await expect(page.getByRole('button', { name: 'Sign in with Keycloak' })).toBeVisible()
  await expect(page.getByText('Operations overview')).toHaveCount(0)
})

test('renders redesigned shell and node/job detail pane interactions', async ({ page }) => {
  await mockApi(page)

  await page.goto('/dashboard')
  await expect(page.getByText('Operations overview')).toBeVisible()

  await page.getByRole('link', { name: 'Nodes' }).click()
  await expect(page.getByText('Nodes & Provisioning')).toBeVisible()

  await expect(page.getByText('bootstrap-node').first()).toBeVisible()
  await expect(page.getByText('Node actions')).toBeVisible()

  await page.getByText('Provisioning queue').click()
  await expect(page.getByText('Step timeline')).toBeVisible()
  await expect(page.getByText('No provisioning jobs yet.')).toBeVisible()
})
