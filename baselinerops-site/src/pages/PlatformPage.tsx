import { Link } from 'react-router-dom'
import IconGlyph from '../components/IconGlyph'
import { platformFeatureGroups } from '../content/siteContent'

export default function PlatformPage() {
  return (
    <div className="page-stack">
      <section className="page-hero page-hero--platform">
        <p className="eyebrow">Platform</p>
        <h1>A complete operational platform for policy control, remediation, and proof.</h1>
        <p>
          Baseliner unifies endpoint policy lifecycle controls, compliance closure, automation, deep library governance,
          and control-plane fleet operations in one system.
        </p>
      </section>

      <section className="section section-surface section-surface--soft">
        <div className="section-heading">
          <p className="eyebrow">Core Capability Domains</p>
          <h2>Designed for day-two operations, not just initial rollout.</h2>
        </div>

        <div className="platform-grid platform-grid--rhythm">
          {platformFeatureGroups.map((group) => (
            <article key={group.title} className="platform-card">
              <div className="value-icon icon-badge icon-badge--light" aria-hidden="true">
                <IconGlyph icon={group.icon} />
              </div>
              <h3>{group.title}</h3>
              <p>{group.subtitle}</p>
              <ul className="feature-list">
                {group.bullets.map((bullet) => (
                  <li key={bullet}>{bullet}</li>
                ))}
              </ul>
            </article>
          ))}
        </div>
      </section>

      <section className="section section-workflow">
        <div className="section-heading section-heading-center">
          <p className="eyebrow">Architecture Summary</p>
          <h2>Desired state policies, execution telemetry, and evidence closure tied end-to-end.</h2>
        </div>
        <div className="architecture-strip" role="list" aria-label="Baseliner architecture chain">
          <p role="listitem">Policy Intent</p>
          <p role="listitem">Target Assignment</p>
          <p role="listitem">Agent Execution</p>
          <p role="listitem">Remediation Loop</p>
          <p role="listitem">Evidence Export</p>
        </div>
      </section>

      <section className="docs-band">
        <div>
          <p className="eyebrow">Technical Deep Dive</p>
          <h2>Review API contracts, rollout models, and operational docs to design your production posture.</h2>
        </div>
        <div className="docs-band-actions">
          <a className="button button-secondary" href="https://docs.baselinerops.com" target="_blank" rel="noreferrer">
            Open Technical Docs
          </a>
          <Link className="button button-primary" to="/resources#book-demo">
            Plan Deployment
          </Link>
        </div>
      </section>
    </div>
  )
}
