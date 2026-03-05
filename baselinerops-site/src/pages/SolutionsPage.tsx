import { Link } from 'react-router-dom'
import { useMemo, useState } from 'react'
import IconGlyph from '../components/IconGlyph'
import SolutionSpotlightDeck from '../components/SolutionSpotlightDeck'
import SolutionSpotlightModal from '../components/SolutionSpotlightModal'
import { solutionSpotlights, solutionsDifferentiators, solutionsProofPoints } from '../content/siteContent'

export default function SolutionsPage() {
  const [activeSpotlightId, setActiveSpotlightId] = useState<string | null>(null)

  const activeSpotlight = useMemo(
    () => solutionSpotlights.find((item) => item.id === activeSpotlightId) ?? null,
    [activeSpotlightId],
  )

  return (
    <div className="page-stack">
      <section className="page-hero page-hero--solutions solutions-hero">
        <p className="eyebrow">Solutions</p>
        <h1>The control plane for endpoint compliance teams that need closure, not just status.</h1>
        <p>
          Baseliner unifies multi-source signals, rollout decisions, remediation execution, and evidence delivery into
          one operating motion so your team can move from alert to verified closure without context thrash.
        </p>

        <div className="solutions-hero-points" role="list" aria-label="Core Baseliner differentiators">
          <p role="listitem">Fuse Intune, Defender, OpenVAS, and more into one prioritized operating queue.</p>
          <p role="listitem">Coordinate policy, assignment, patching, and remediation from one operator workflow.</p>
          <p role="listitem">Generate customer-ready and audit-ready evidence directly from run telemetry.</p>
        </div>
      </section>

      <section className="section section-surface section-surface--contrast solutions-differentiators">
        <div className="section-heading">
          <p className="eyebrow">Why Baseliner</p>
          <h2>Most stacks stop at status updates. Baseliner drives endpoint closure end-to-end.</h2>
        </div>

        <div className="solutions-differentiator-grid">
          {solutionsDifferentiators.map((item) => (
            <article key={item.title} className="solutions-differentiator-card">
              <div className="value-icon icon-badge icon-badge--light" aria-hidden="true">
                <IconGlyph icon={item.icon} />
              </div>
              <h3>{item.title}</h3>
              <p>{item.copy}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="section section-surface section-surface--soft solutions-spotlights">
        <div className="section-heading">
          <p className="eyebrow">Solution Spotlights</p>
          <h2>Choose your pressure point and see exactly how Baseliner resolves it.</h2>
          <p className="section-intro">
            Open any spotlight to see the failure mode, the control-loop change, and the capabilities that turn it into
            a repeatable operating pattern.
          </p>
        </div>
        <SolutionSpotlightDeck items={solutionSpotlights} onOpen={setActiveSpotlightId} />
      </section>

      <section className="section section-workflow solutions-proof">
        <div className="section-heading section-heading-center">
          <p className="eyebrow">What You Gain</p>
          <h2>Clearer ownership, safer promotions, and evidence that is ready when leadership asks.</h2>
        </div>
        <div className="solutions-proof-grid">
          {solutionsProofPoints.map((point) => (
            <article key={point.title} className="solutions-proof-card">
              <div className="value-icon icon-badge icon-badge--dark" aria-hidden="true">
                <IconGlyph icon={point.icon} />
              </div>
              <h3>{point.title}</h3>
              <p>{point.copy}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="docs-band">
        <div>
          <p className="eyebrow">Next Step</p>
          <h2>Bring one noisy tenant. We will map it to a production-ready Baseliner control loop.</h2>
        </div>
        <div className="docs-band-actions">
          <Link className="button button-primary" to="/resources#book-demo">
            Book Demo
          </Link>
          <Link className="button button-secondary" to="/platform">
            View Platform Capabilities
          </Link>
        </div>
      </section>

      <SolutionSpotlightModal
        item={activeSpotlight}
        isOpen={activeSpotlight !== null}
        onClose={() => setActiveSpotlightId(null)}
      />
    </div>
  )
}
