import { Link } from 'react-router-dom'
import IconGlyph from '../components/IconGlyph'
import { homeValuePillars, outcomeCards, problemSelectorCards, proofRail, workflowSteps } from '../content/siteContent'

export default function HomePage() {
  const [featuredProblem, ...remainingProblems] = problemSelectorCards

  return (
    <div className="page-stack">
      <section className="hero" aria-label="Hero">
        <div className="hero-main">
          <p className="eyebrow">Endpoint Compliance Operations For MSP Teams</p>
          <h1>Turn endpoint compliance drift into a controlled, repeatable workflow.</h1>
          <p className="hero-copy">
            Baseliner gives operators one execution loop for signal detection, ownership routing, staged remediation,
            and audit-ready evidence closure while staying aligned with your existing Microsoft endpoint stack.
          </p>

          <div className="hero-actions">
            <Link className="button button-primary" to="/resources#book-demo">
              Book a Demo
            </Link>
            <a className="button button-secondary" href="https://docs.baselinerops.com" target="_blank" rel="noreferrer">
              Explore Documentation
            </a>
          </div>
        </div>

        <aside className="hero-stage" aria-label="Operational pulse preview">
          <div className="hero-stage-grid" aria-hidden="true">
            <article className="stage-panel panel-primary">
              <p>Operational Pulse</p>
              <strong>97.6%</strong>
              <span>Policy alignment this week</span>
            </article>
            <article className="stage-panel panel-float panel-float-a">
              <p>Open Drift Clusters</p>
              <strong>14</strong>
              <span>Automatically routed by owner</span>
            </article>
            <article className="stage-panel panel-float panel-float-b">
              <p>Evidence Package SLA</p>
              <strong>18m</strong>
              <span>From verified closure to export</span>
            </article>
          </div>
        </aside>
      </section>

      <section className="problem-selector section-rhythm section-rhythm--accent" aria-label="Top MSP compliance problems">
        <div className="section-heading section-heading-center">
          <p className="eyebrow">Why Baseliner</p>
          <h2>The missing operating layer between endpoint tooling and audit-ready outcomes.</h2>
          <p className="section-intro">
            Most endpoint tools still leave operators stitching together status updates from scattered dashboards, with
            patch and compliance work handled in separate tracks. Baseliner unifies baseline state, deployment execution,
            and evidence-grade reporting in one stronger control loop.
          </p>
        </div>

        <div className="why-signal-frame" aria-label="Signal and remediation differentiators">
          <article>
            <p className="solution-label">Signal Fusion</p>
            <p>Correlate posture and risk signals across Intune, Defender, and OpenVAS, with Nodeware staged next.</p>
          </article>
          <article>
            <p className="solution-label">Single Operator Loop</p>
            <p>Detect, assign, remediate, verify, and export proof from one workflow instead of disconnected tools.</p>
          </article>
          <article>
            <p className="solution-label">Patch + Compliance Together</p>
            <p>Treat software currency and compliance state as one operational surface, not separate cleanup projects.</p>
          </article>
        </div>

        <div className="value-grid">
          {homeValuePillars.map((card) => (
            <article key={card.title} className="value-card">
              <div className="value-icon icon-badge icon-badge--light" aria-hidden="true">
                <IconGlyph icon={card.icon} />
              </div>
              <h3>{card.title}</h3>
              <p>{card.copy}</p>
            </article>
          ))}
        </div>
      </section>

      <section id="product" className="section section-surface section-surface--contrast">
        <div className="problem-layout">
          <div className="section-heading">
            <p className="eyebrow">Problem Map</p>
            <h2>Start with the bottleneck that hurts your team most.</h2>
            <p className="transition-line">
              Move from signal noise to a deterministic closure loop by choosing the highest-pressure pain point first.
            </p>
          </div>
          {featuredProblem ? (
            <article key={featuredProblem.title} className="problem-card problem-card-featured">
              <div className="value-icon icon-badge icon-badge--light" aria-hidden="true">
                <IconGlyph icon={featuredProblem.icon} />
              </div>
              <h3>{featuredProblem.title}</h3>
              <p>{featuredProblem.copy}</p>
              <Link to={featuredProblem.href}>See solution details</Link>
            </article>
          ) : null}
        </div>

        <div className="problem-grid problem-grid--stacked">
          {remainingProblems.map((card) => (
            <article key={card.title} className="problem-card">
              <div className="value-icon icon-badge icon-badge--light" aria-hidden="true">
                <IconGlyph icon={card.icon} />
              </div>
              <h3>{card.title}</h3>
              <p>{card.copy}</p>
              <Link to={card.href}>See solution details</Link>
            </article>
          ))}
        </div>
      </section>

      <section className="section section-workflow" aria-label="Operational workflow">
        <div className="section-heading section-heading-center">
          <p className="eyebrow">Operator Workflow</p>
          <h2>From first signal to stakeholder-ready proof in one controlled motion.</h2>
        </div>

        <ol className="workflow-track">
          {workflowSteps.map((step, index) => (
            <li key={step} className="workflow-step">
              <span className="workflow-index">0{index + 1}</span>
              <h3>{step}</h3>
            </li>
          ))}
        </ol>
      </section>

      <section id="outcomes" className="section section-outcomes section-rhythm section-rhythm--dark">
        <div className="section-heading section-heading-center">
          <p className="eyebrow">Operational Outcomes</p>
          <h2>Give leadership hard numbers, not status theater.</h2>
        </div>

        <div className="outcome-grid">
          {outcomeCards.map((item) => (
            <article key={item.label} className="outcome-card">
              <strong>{item.value}</strong>
              <p>{item.label}</p>
              <small>{item.qualifier}</small>
              <span>{item.copy}</span>
            </article>
          ))}
        </div>

        <div className="proof-rail" role="list" aria-label="Proof signals">
          {proofRail.map((item) => (
            <article key={item.title} role="listitem">
              <h3>{item.title}</h3>
              <p>{item.copy}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="docs-band docs-band--lifted" aria-label="Documentation">
        <div>
          <p className="eyebrow">Implementation Playbook</p>
          <h2>Launch Baseliner beside your current stack with repeatable rollout patterns and audit-ready closure.</h2>
        </div>
        <div className="docs-band-actions">
          <a className="button button-secondary" href="https://docs.baselinerops.com" target="_blank" rel="noreferrer">
            Open Documentation
          </a>
          <Link className="button button-primary" to="/resources#book-demo">
            Plan a Pilot
          </Link>
        </div>
      </section>
    </div>
  )
}
