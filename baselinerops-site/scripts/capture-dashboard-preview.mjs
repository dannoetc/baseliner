import { chromium } from 'playwright'
import { fileURLToPath } from 'node:url'

const seeded = {
  tenant: 'Northline MSP - Region West',
  generatedAt: '2026-03-01T18:42:00Z',
  cards: [
    { label: 'Managed Endpoints', value: '4,182', delta: '+192 this week' },
    { label: 'Drift Events (24h)', value: '73', delta: '-19 vs yesterday' },
    { label: 'Open Exceptions', value: '14', delta: '-6 in review' },
    { label: 'Evidence Packs', value: '128', delta: '+18 ready to export' },
  ],
  rows: [
    { tenant: 'Arden Dental Group', score: '97%', drift: 3, status: 'Stable' },
    { tenant: 'Vectra Logistics', score: '91%', drift: 8, status: 'Watching' },
    { tenant: 'Kepler Advisory', score: '95%', drift: 4, status: 'Stable' },
    { tenant: 'Miller Surgical', score: '88%', drift: 11, status: 'Action Needed' },
  ],
}

const cardHtml = seeded.cards
  .map(
    (card) => `
      <article class="card">
        <p>${card.label}</p>
        <strong>${card.value}</strong>
        <span>${card.delta}</span>
      </article>
    `,
  )
  .join('')

const rowHtml = seeded.rows
  .map(
    (row) => `
      <tr>
        <td>${row.tenant}</td>
        <td>${row.score}</td>
        <td>${row.drift}</td>
        <td><span class="badge ${row.status === 'Action Needed' ? 'hot' : row.status === 'Watching' ? 'warm' : 'calm'}">${row.status}</span></td>
      </tr>
    `,
  )
  .join('')

const html = `<!doctype html>
<html>
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width,initial-scale=1" />
    <style>
      * { box-sizing: border-box; }
      body {
        margin: 0;
        font-family: "IBM Plex Sans", "Segoe UI", sans-serif;
        color: #1f2a24;
        background:
          radial-gradient(circle at 83% -8%, rgba(166, 181, 122, 0.35), transparent 38%),
          linear-gradient(140deg, #faf8f1 0%, #eff2e7 100%);
      }
      .shell {
        width: 1480px;
        height: 860px;
        margin: 22px auto;
        border: 1px solid rgba(90, 110, 100, 0.28);
        border-radius: 26px;
        overflow: hidden;
        box-shadow: 0 20px 44px rgba(41, 51, 47, 0.16);
        background: rgba(255, 255, 251, 0.95);
      }
      .top {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 18px 24px;
        border-bottom: 1px solid rgba(90, 110, 100, 0.2);
        background: rgba(247, 248, 242, 0.9);
      }
      .brand {
        display: flex;
        align-items: center;
        gap: 10px;
        font-weight: 700;
      }
      .dot {
        width: 12px;
        height: 12px;
        border-radius: 999px;
        background: #74815c;
        box-shadow: 18px 0 0 #333941, 36px 0 0 #ec6e23;
      }
      .meta {
        font-size: 12px;
        color: #5f6c65;
      }
      .content {
        padding: 20px 24px 24px;
      }
      .cards {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 14px;
      }
      .card {
        border: 1px solid rgba(90, 110, 100, 0.24);
        border-radius: 16px;
        background: rgba(250, 251, 246, 0.9);
        padding: 14px;
      }
      .card p {
        margin: 0;
        font-size: 12px;
        color: #607067;
        text-transform: uppercase;
        letter-spacing: 0.08em;
      }
      .card strong {
        display: block;
        margin-top: 8px;
        font-size: 34px;
        font-family: "Fraunces", Georgia, serif;
        color: #2b3831;
      }
      .card span {
        color: #52614d;
        font-size: 13px;
      }
      .main-grid {
        display: grid;
        grid-template-columns: 1.2fr 0.8fr;
        gap: 16px;
        margin-top: 16px;
      }
      .panel {
        border: 1px solid rgba(90, 110, 100, 0.24);
        border-radius: 16px;
        background: rgba(252, 252, 248, 0.95);
        padding: 14px;
      }
      .panel h3 {
        margin: 0 0 10px;
        font-family: "Fraunces", Georgia, serif;
        font-size: 25px;
      }
      table {
        width: 100%;
        border-collapse: collapse;
        font-size: 14px;
      }
      th, td {
        text-align: left;
        padding: 9px 8px;
        border-top: 1px solid rgba(90, 110, 100, 0.18);
      }
      th {
        font-size: 12px;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: #607067;
        border-top: 0;
      }
      .badge {
        display: inline-block;
        font-size: 12px;
        padding: 4px 8px;
        border-radius: 999px;
        border: 1px solid transparent;
      }
      .badge.calm { background: #e7ecd9; color: #495742; border-color: #ced8b9; }
      .badge.warm { background: #ffedd8; color: #8a5a21; border-color: #f4cfaa; }
      .badge.hot { background: #ffe3df; color: #983f35; border-color: #eeb9b2; }
      .timeline {
        display: grid;
        gap: 10px;
      }
      .event {
        border: 1px solid rgba(90, 110, 100, 0.2);
        border-radius: 12px;
        background: rgba(248, 250, 243, 0.95);
        padding: 10px;
      }
      .event p { margin: 0; color: #2b3831; font-size: 14px; }
      .event span { color: #607067; font-size: 12px; }
    </style>
  </head>
  <body>
    <div class="shell">
      <header class="top">
        <div class="brand">
          <div class="dot"></div>
          <div>Baseliner Control Snapshot</div>
        </div>
        <div class="meta">${seeded.tenant} • ${seeded.generatedAt}</div>
      </header>
      <section class="content">
        <div class="cards">${cardHtml}</div>
        <div class="main-grid">
          <article class="panel">
            <h3>Tenant Baseline Overview</h3>
            <table>
              <thead>
                <tr>
                  <th>Tenant</th>
                  <th>Compliance</th>
                  <th>Drift</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                ${rowHtml}
              </tbody>
            </table>
          </article>
          <article class="panel">
            <h3>Latest Actions</h3>
            <div class="timeline">
              <div class="event"><p>Audit-first policy wave promoted to enforce</p><span>11 minutes ago</span></div>
              <div class="event"><p>7 remediation playbooks auto-closed drift events</p><span>23 minutes ago</span></div>
              <div class="event"><p>Evidence export package queued for SOC review</p><span>49 minutes ago</span></div>
              <div class="event"><p>2 onboarding plans moved to staged rollout</p><span>1 hour ago</span></div>
            </div>
          </article>
        </div>
      </section>
    </div>
  </body>
</html>`

const browser = await chromium.launch({ headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 1600, height: 980 } })
  await page.setContent(html, { waitUntil: 'domcontentloaded' })
  const screenshotPath = fileURLToPath(new URL('../src/assets/dashboard-preview.png', import.meta.url))
  await page.screenshot({ path: screenshotPath, type: 'png' })
} finally {
  await browser.close()
}
