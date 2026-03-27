import { expect, test } from '@playwright/test'

test('incident center command deck visual and queue actions', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('baseliner.apiBaseUrl', '/api')
    localStorage.setItem('baseliner.adminKey', 'test-admin-key')
    localStorage.setItem('baseliner.tenantId', 'tenant-1')
    localStorage.setItem('baseliner.authMode', 'admin')
  })

  const now = new Date('2026-02-27T20:00:00Z')
  const incidentId = '8f5b10ea-7af4-46f3-8a89-9f0dadca61ab'
  const playbookRunId = '1f67d5be-2ff5-4f2e-88d6-cd7f8efbf38f'

  const queueItems = [
    {
      item_id: '99a10522-7f5a-4f4f-a2fe-024eb349aa90',
      item_type: 'approval',
      title: 'Remediation queued: script.powershell:repair-network',
      severity: 'medium',
      status: 'pending',
      incident_id: incidentId,
      playbook_run_id: playbookRunId,
      device_id: 'dev-1',
      assignee: null,
      created_at: now.toISOString(),
      updated_at: now.toISOString(),
      reason: 'Awaiting remediation execution',
    },
    ...Array.from({ length: 7 }, (_, idx) => ({
      item_id: `needs-action-${idx + 1}`,
      item_type: 'human_action',
      title: `Remediation failed: winget.package:firefox-${idx + 1}`,
      severity: 'high',
      status: 'pending',
      incident_id: incidentId,
      playbook_run_id: null,
      remediation_run_id: `retry-${idx + 1}`,
      device_id: 'dev-1',
      assignee: null,
      created_at: now.toISOString(),
      updated_at: now.toISOString(),
      reason: 'Verify agent heartbeat and rerun.',
      target_label: 'HQ-LAPTOP-22',
      requested_by: 'ops@baseliner.local',
    })),
  ]

  await page.route('**/api/v1/admin/incident-center/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    const method = route.request().method()

    if (path.endsWith('/incidents') && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          items: [
            {
              incident_id: incidentId,
              incident_key: 'device:dev-1:triage',
              incident_type: 'device_health',
              incident_class: 'device_health',
              state: 'in_progress',
              severity: 'Critical',
              priority_score: 141,
              confidence_score: 92,
              title: 'High failure burst on HQ-LAPTOP-22',
              detail: '3 failed runs in 24h and stale telemetry over 80m.',
              entity: {
                device_id: 'dev-1',
                run_id: playbookRunId,
                hostname: 'HQ-LAPTOP-22',
              },
              evidence: {
                event_ts: now.toISOString(),
                failed_runs_24h: 3,
                stale_minutes: 86,
              },
              workflow: {
                status: 'triaging',
                assignee: 'ops@baseliner.local',
                silenced_until: null,
                note: 'Investigating repeated failures',
                last_action_by: 'ops@baseliner.local',
                last_action_at: now.toISOString(),
              },
            },
          ],
          total: 1,
          limit: 200,
          offset: 0,
          summary: {
            total: 1,
            critical: 1,
            warning: 0,
            open: 1,
            silenced: 0,
          },
        }),
      })
    }

    if (path.endsWith(`/incidents/${incidentId}`) && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          incident: {
            incident_id: incidentId,
            incident_key: 'device:dev-1:triage',
            incident_type: 'device_health',
            incident_class: 'device_health',
            state: 'in_progress',
            severity: 'Critical',
            priority_score: 141,
            confidence_score: 92,
            title: 'High failure burst on HQ-LAPTOP-22',
            detail: '3 failed runs in 24h and stale telemetry over 80m.',
            entity: {
              device_id: 'dev-1',
              run_id: playbookRunId,
              hostname: 'HQ-LAPTOP-22',
            },
            evidence: {
              event_ts: now.toISOString(),
              failed_runs_24h: 3,
              stale_minutes: 86,
            },
            workflow: {
              status: 'triaging',
              assignee: 'ops@baseliner.local',
              silenced_until: null,
              note: 'Investigating repeated failures',
              last_action_by: 'ops@baseliner.local',
              last_action_at: now.toISOString(),
            },
          },
          evidence_packs: [
            {
              source: 'incident',
              title: 'Signal Summary',
              summary: 'Failed runs and stale telemetry indicate active degradation.',
              data: {},
            },
          ],
          recommendations: [
            {
              remediation_id: 'd69b8fb4-4380-4364-b5e5-0d85dafe337f',
              resource_type: 'script.powershell',
              resource_id: 'repair-network',
              title: 'script.powershell:repair-network',
              reason: 'Routing rule matched',
              binding_source: 'binding',
              confidence: 89,
            },
          ],
          action_history: [
            {
              action_id: '84f8d12e-5b26-4a75-974d-a274f4b8f31c',
              incident_id: incidentId,
              action_type: 'assign',
              actor_id: 'ops@baseliner.local',
              actor_type: 'admin',
              reason: 'Ownership',
              note: 'Taking lead',
              payload: {},
              result: {},
              playbook_run_id: null,
              created_at: now.toISOString(),
            },
          ],
        }),
      })
    }

    if (path.endsWith(`/incidents/${incidentId}/timeline`) && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          items: [
            {
              ts: now.toISOString(),
              type: 'assign',
              actor: 'ops@baseliner.local',
              message: 'Action: assign',
              data: {},
            },
          ],
        }),
      })
    }

    if (path.endsWith('/action-queue') && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          items: queueItems,
          total: queueItems.length,
        }),
      })
    }

    if (path.includes('/action-queue/') && path.endsWith('/approve') && method === 'POST') {
      queueItems[0].status = 'approved'
      queueItems[0].updated_at = new Date(now.getTime() + 5 * 60 * 1000).toISOString()
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          item: queueItems[0],
          message: 'Queue item approved',
        }),
      })
    }

    if (path.includes('/actions') && method === 'POST') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          incident: {
            incident_id: incidentId,
            incident_key: 'device:dev-1:triage',
            incident_type: 'device_health',
            incident_class: 'device_health',
            state: 'in_progress',
            severity: 'Critical',
            priority_score: 141,
            confidence_score: 92,
            title: 'High failure burst on HQ-LAPTOP-22',
            detail: '3 failed runs in 24h and stale telemetry over 80m.',
            entity: {
              device_id: 'dev-1',
              run_id: playbookRunId,
              hostname: 'HQ-LAPTOP-22',
            },
            evidence: {
              event_ts: now.toISOString(),
              failed_runs_24h: 3,
              stale_minutes: 86,
            },
            workflow: {
              status: 'triaging',
              assignee: 'ops@baseliner.local',
              silenced_until: null,
              note: 'Investigating repeated failures',
              last_action_by: 'ops@baseliner.local',
              last_action_at: now.toISOString(),
            },
          },
          queued_playbook_run_id: null,
          message: 'Action applied',
        }),
      })
    }

    return route.fulfill({ status: 404 })
  })

  await page.route('**/api/v1/admin/remediation/catalog**', async (route) => {
    const method = route.request().method()
    if (method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          items: [
            {
              remediation_id: 'd69b8fb4-4380-4364-b5e5-0d85dafe337f',
              resource_type: 'script.powershell',
              resource_id: 'repair-network',
              title: 'script.powershell:repair-network',
              enabled: true,
              executor_type: 'device_script',
              risk_level: 'medium',
              fix_script_id: null,
              fix_params_json: {},
              created_by: 'ops@baseliner.local',
              created_at: now.toISOString(),
              updated_at: now.toISOString(),
            },
          ],
          total: 1,
        }),
      })
    }

    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        remediation_id: 'd69b8fb4-4380-4364-b5e5-0d85dafe337f',
        resource_type: 'script.powershell',
        resource_id: 'repair-network',
        title: 'script.powershell:repair-network',
        enabled: true,
        executor_type: 'device_script',
        risk_level: 'medium',
        fix_script_id: null,
        fix_params_json: {},
        created_by: 'ops@baseliner.local',
        created_at: now.toISOString(),
        updated_at: now.toISOString(),
      }),
    })
  })

  await page.route('**/api/v1/admin/remediation/execute**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        playbook_run_id: playbookRunId,
        status: 'queued',
        message: 'Remediation execution queued',
      }),
    })
  })

  await page.goto('/incident-center')
  await expect(page.getByRole('heading', { name: 'Operations Command Deck' })).toBeVisible()
  await expect(page.getByText('Showing 3 of 7')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Show 4 more' })).toBeVisible()
  await page.waitForTimeout(600)

  await page.screenshot({
    path: '../.artifacts/ui-audit/incident-center-command-deck.png',
    fullPage: true,
  })

  await page.getByRole('tab', { name: 'Queue Console' }).click()
  await expect(page.getByRole('button', { name: 'Approve' }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Approve' }).first().click()
  await page.waitForTimeout(400)

  await page.screenshot({
    path: '../.artifacts/ui-audit/incident-center-queue.png',
    fullPage: true,
  })
})
