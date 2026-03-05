import { Link } from 'react-router-dom'
import IconGlyph from '../components/IconGlyph'
import { integrationBlocks } from '../content/siteContent'

export default function IntegrationsPage() {
  return (
    <div className="page-stack">
      <section className="page-hero page-hero--integrations">
        <p className="eyebrow">Integrations</p>
        <h1>Connect Baseliner to the systems your operations team already runs.</h1>
        <p>
          Baseliner is built to coexist with Microsoft endpoint tooling and to feed downstream operations through signed
          webhooks, API-first workflows, and controlled content distribution.
        </p>
      </section>

      <section className="section section-surface section-surface--contrast">
        <div className="section-heading">
          <p className="eyebrow">Integration Surfaces</p>
          <h2>Designed for practical MSP environments, not greenfield assumptions.</h2>
        </div>

        <div className="integration-grid integration-grid--rhythm">
          {integrationBlocks.map((block) => (
            <article key={block.title} className="integration-card">
              <div className="value-icon icon-badge icon-badge--light" aria-hidden="true">
                <IconGlyph icon={block.icon} />
              </div>
              <h3>{block.title}</h3>
              <p>{block.copy}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="section section-outcomes">
        <div className="section-heading section-heading-center">
          <p className="eyebrow">Automation Events</p>
          <h2>Key workflow events are exportable, signed, and retry-aware.</h2>
        </div>

        <div className="event-pill-grid" role="list" aria-label="Webhook event examples">
          <p role="listitem">drift.detected</p>
          <p role="listitem">run.failed</p>
          <p role="listitem">run.succeeded</p>
          <p role="listitem">remediation.playbook</p>
          <p role="listitem">device.offline</p>
        </div>
      </section>

      <section className="docs-band">
        <div>
          <p className="eyebrow">Integration Planning</p>
          <h2>Bring your PSA/RMM workflow and we will map Baseliner event and evidence outputs to it.</h2>
        </div>
        <div className="docs-band-actions">
          <Link className="button button-primary" to="/resources#book-demo">
            Book Integration Review
          </Link>
          <a className="button button-secondary" href="https://docs.baselinerops.com" target="_blank" rel="noreferrer">
            Open Integration Docs
          </a>
        </div>
      </section>
    </div>
  )
}
