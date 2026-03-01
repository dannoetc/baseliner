import { FormEvent, useMemo, useRef, useState } from 'react'
import brandMark from './assets/brand-mark.svg'
import wordmarkDark from './assets/wordmark-dark.svg'
import dashboardPreview from './assets/dashboard-preview.png'

type LeadFormState = 'idle' | 'submitting' | 'success' | 'error' | 'unconfigured'

type LeadFormErrors = {
  fullName?: string
  workEmail?: string
  company?: string
}

type FormValues = {
  fullName: string
  workEmail: string
  company: string
  fleetSize: string
  message: string
}

const lifecycle = [
  {
    title: 'Define Policy Intent',
    copy: 'Model endpoint posture with repeatable policy templates before any enforcement starts.',
  },
  {
    title: 'Run Audit-First',
    copy: 'Stage rollout by tenant, group, or canary wave to expose drift without introducing risk.',
  },
  {
    title: 'Automate Remediation',
    copy: 'Trigger guided, timeline-backed actions to close recurring gaps before they age out.',
  },
  {
    title: 'Close With Evidence',
    copy: 'Export operator-grade proof for every control, exception, and recovery sequence.',
  },
]

const outcomes = [
  {
    label: 'Mean Time To Closure',
    value: '-44%',
    copy: 'Faster risk closure from alert to verified baseline alignment.',
  },
  {
    label: 'Audit Evidence Readiness',
    value: '3.2x',
    copy: 'More complete evidence packs on demand for customer and framework reviews.',
  },
  {
    label: 'Rollout Confidence',
    value: '98%',
    copy: 'Policy promotion decisions backed by staged telemetry, not guesswork.',
  },
]

const productPillars = [
  {
    title: 'Control Baseline Drift Before It Spreads',
    copy: 'Baseliner keeps endpoint state, exceptions, and policy progression visible in one operational loop.',
  },
  {
    title: 'Operate Across Tenants Without Context Switching',
    copy: 'Unify rollout posture, remediation pressure, and compliance closure across your managed fleet.',
  },
  {
    title: 'Promote to Enforce Only When The Data Says Go',
    copy: 'Audit-first sequencing prevents accidental blast radius while preserving rollout velocity.',
  },
]

const navItems = [
  { label: 'Product', href: '#product' },
  { label: 'Outcomes', href: '#outcomes' },
  { label: 'Documentation', href: 'https://docs.baselinerops.com', external: true },
  { label: 'Book Demo', href: '#book-demo' },
]

const initialValues: FormValues = {
  fullName: '',
  workEmail: '',
  company: '',
  fleetSize: '1-100',
  message: '',
}

function validate(form: FormValues): LeadFormErrors {
  const errors: LeadFormErrors = {}

  if (!form.fullName.trim()) {
    errors.fullName = 'Full name is required.'
  }

  const email = form.workEmail.trim()
  const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
  if (!email) {
    errors.workEmail = 'Work email is required.'
  } else if (!emailPattern.test(email)) {
    errors.workEmail = 'Use a valid work email address.'
  }

  if (!form.company.trim()) {
    errors.company = 'Company is required.'
  }

  return errors
}

export default function App() {
  const [form, setForm] = useState<FormValues>(initialValues)
  const [errors, setErrors] = useState<LeadFormErrors>({})
  const [leadState, setLeadState] = useState<LeadFormState>('idle')
  const [submitMessage, setSubmitMessage] = useState('')
  const fullNameRef = useRef<HTMLInputElement | null>(null)
  const workEmailRef = useRef<HTMLInputElement | null>(null)
  const companyRef = useRef<HTMLInputElement | null>(null)

  const leadEndpoint = import.meta.env.VITE_LEAD_FORM_ENDPOINT

  const stateMessage = useMemo(() => {
    if (leadState === 'success') {
      return 'Thanks. A Baseliner specialist will reach out shortly.'
    }
    if (leadState === 'unconfigured') {
      return 'Lead capture endpoint is not configured. Email sales@baselinerops.com to book now.'
    }
    if (leadState === 'error') {
      return submitMessage || 'Something failed while submitting. Please try again.'
    }
    return ''
  }, [leadState, submitMessage])

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    const fieldErrors = validate(form)
    setErrors(fieldErrors)

    if (Object.keys(fieldErrors).length > 0) {
      setLeadState('error')
      setSubmitMessage('Please correct the highlighted fields and submit again.')
      if (fieldErrors.fullName) {
        fullNameRef.current?.focus()
      } else if (fieldErrors.workEmail) {
        workEmailRef.current?.focus()
      } else if (fieldErrors.company) {
        companyRef.current?.focus()
      }
      return
    }

    if (!leadEndpoint) {
      setLeadState('unconfigured')
      setSubmitMessage('')
      return
    }

    setLeadState('submitting')
    setSubmitMessage('')

    try {
      const response = await fetch(leadEndpoint, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          fullName: form.fullName.trim(),
          workEmail: form.workEmail.trim(),
          company: form.company.trim(),
          fleetSize: form.fleetSize,
          message: form.message.trim(),
          source: 'baselinerops.com',
        }),
      })

      if (!response.ok) {
        throw new Error(`Lead form failed with status ${response.status}`)
      }

      setLeadState('success')
      setErrors({})
      setForm(initialValues)
    } catch (err) {
      setLeadState('error')
      setSubmitMessage('Submission failed. You can also email sales@baselinerops.com.')
      console.error(err)
    }
  }

  const year = new Date().getFullYear()

  return (
    <>
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>

      <div className="site-shell">
        <header className="site-header">
          <a className="brand" href="#top" aria-label="Baseliner home">
            <img
              className="brand-mark"
              src={brandMark}
              alt=""
              aria-hidden="true"
              width={32}
              height={32}
              fetchPriority="high"
            />
            <img
              className="brand-wordmark"
              src={wordmarkDark}
              alt="Baseliner"
              width={174}
              height={44}
              fetchPriority="high"
            />
          </a>

          <nav aria-label="Primary">
            <ul className="nav-list">
              {navItems.map((item) => (
                <li key={item.label}>
                  <a href={item.href} target={item.external ? '_blank' : undefined} rel={item.external ? 'noreferrer' : undefined}>
                    {item.label}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        </header>

        <main id="main-content">
          <section className="hero" id="top">
            <div className="hero-main">
              <p className="eyebrow">Baselines For Teams That Run Hot</p>
              <h1>Keep Endpoint Baselines Tight and Audit-Ready.</h1>
              <p className="hero-copy">
                Baseliner gives MSP operators one continuous control loop from policy intent to remediation and evidence closure,
                without waiting for incidents to define your posture.
              </p>
              <div className="hero-actions">
                <a className="button button-primary" href="#book-demo">
                  Book a Demo
                </a>
                <a className="button button-secondary" href="https://docs.baselinerops.com" target="_blank" rel="noreferrer">
                  Documentation
                </a>
              </div>
            </div>

            <aside className="hero-rail" aria-label="Current operations signals">
              <p className="rail-title">Operations Signal</p>
              <div className="signal-row">
                <span>Policy Drift Exposure</span>
                <strong>Down 37%</strong>
              </div>
              <div className="signal-row">
                <span>Median Recovery Window</span>
                <strong>3h 12m</strong>
              </div>
              <div className="signal-row">
                <span>Evidence Completeness</span>
                <strong>99.1%</strong>
              </div>
              <p className="rail-foot">Live-ready patterns for rollout, compliance, and fleet response.</p>
            </aside>
          </section>

          <section className="confidence-strip" aria-label="Core strengths">
            <p>Audit-first rollout</p>
            <p>Automated remediation</p>
            <p>Multi-tenant operations</p>
            <p>Evidence closure exports</p>
          </section>

          <section className="dashboard-shot" aria-label="Seeded dashboard preview">
            <div className="dashboard-shot-copy">
              <p className="eyebrow">Seeded Preview</p>
              <h2>Live Dashboard Snapshot, Seeded for Demo Conversations.</h2>
              <p>
                Captured with Playwright from seeded dummy operations data so prospects see the Baseliner control
                posture at a glance.
              </p>
            </div>
            <figure>
              <img
                src={dashboardPreview}
                alt="Baseliner control dashboard preview with endpoint metrics, drift status, and action timeline."
                width={1600}
                height={980}
                loading="lazy"
              />
            </figure>
          </section>

          <section id="product" className="section section-product">
            <div className="section-heading">
              <p className="eyebrow">Why Baseliner</p>
              <h2>Designed for Operators Who Own Risk and Recovery Timelines.</h2>
            </div>

            <div className="pillar-grid">
              {productPillars.map((pillar) => (
                <article key={pillar.title} className="pillar-card">
                  <h3>{pillar.title}</h3>
                  <p>{pillar.copy}</p>
                </article>
              ))}
            </div>
          </section>

          <section className="section section-lifecycle" aria-label="Baseliner lifecycle">
            <div className="section-heading">
              <p className="eyebrow">Product Flow</p>
              <h2>From Baseline Intent to Verified Closure.</h2>
            </div>

            <ol className="lifecycle-grid">
              {lifecycle.map((step, index) => (
                <li key={step.title} className="lifecycle-step">
                  <span className="step-index">0{index + 1}</span>
                  <h3>{step.title}</h3>
                  <p>{step.copy}</p>
                </li>
              ))}
            </ol>
          </section>

          <section id="outcomes" className="section section-outcomes">
            <div className="section-heading">
              <p className="eyebrow">Measured Impact</p>
              <h2>Operational Outcomes That Matter in Renewal and Review Cycles.</h2>
            </div>

            <div className="outcome-grid">
              {outcomes.map((item) => (
                <article key={item.label} className="outcome-card">
                  <p>{item.label}</p>
                  <strong>{item.value}</strong>
                  <span>{item.copy}</span>
                </article>
              ))}
            </div>
          </section>

          <section className="docs-band" aria-label="Documentation">
            <div>
              <p className="eyebrow">Technical Docs</p>
              <h2>API, Rollout, and Operations References for Implementation Teams.</h2>
            </div>
            <a className="button button-secondary" href="https://docs.baselinerops.com" target="_blank" rel="noreferrer">
              Open Documentation
            </a>
          </section>

          <section id="book-demo" className="section section-form" aria-label="Book a demo">
            <div className="form-intro">
              <p className="eyebrow">Book Demo</p>
              <h2>Bring Your Fleet Profile. We Will Map Rollout and Closure in One Working Session.</h2>
              <p>
                Share a few details and we will tailor the walkthrough to your tenant model, risk priorities, and compliance timeline.
              </p>
            </div>

            <form className="lead-form" onSubmit={onSubmit} noValidate>
              <div className="field-grid">
                <label>
                  Full name
                  <input
                    type="text"
                    name="fullName"
                    autoComplete="name"
                    ref={fullNameRef}
                    value={form.fullName}
                    onChange={(event) => setForm((prev) => ({ ...prev, fullName: event.target.value }))}
                    aria-invalid={errors.fullName ? 'true' : 'false'}
                  />
                  {errors.fullName ? <small role="alert">{errors.fullName}</small> : null}
                </label>

                <label>
                  Work email
                  <input
                    type="email"
                    name="workEmail"
                    autoComplete="email"
                    inputMode="email"
                    spellCheck={false}
                    ref={workEmailRef}
                    value={form.workEmail}
                    onChange={(event) => setForm((prev) => ({ ...prev, workEmail: event.target.value }))}
                    aria-invalid={errors.workEmail ? 'true' : 'false'}
                  />
                  {errors.workEmail ? <small role="alert">{errors.workEmail}</small> : null}
                </label>

                <label>
                  Company
                  <input
                    type="text"
                    name="company"
                    autoComplete="organization"
                    ref={companyRef}
                    value={form.company}
                    onChange={(event) => setForm((prev) => ({ ...prev, company: event.target.value }))}
                    aria-invalid={errors.company ? 'true' : 'false'}
                  />
                  {errors.company ? <small role="alert">{errors.company}</small> : null}
                </label>

                <label>
                  Managed endpoints
                  <select
                    name="fleetSize"
                    value={form.fleetSize}
                    onChange={(event) => setForm((prev) => ({ ...prev, fleetSize: event.target.value }))}
                  >
                    <option value="1-100">1-100</option>
                    <option value="101-500">101-500</option>
                    <option value="501-2500">501-2500</option>
                    <option value="2501+">2501+</option>
                  </select>
                </label>
              </div>

              <label>
                What do you need to fix first?
                <textarea
                  name="message"
                  rows={4}
                  autoComplete="off"
                  placeholder="Drift visibility, compliance evidence, rollout confidence, remediation automation…"
                  value={form.message}
                  onChange={(event) => setForm((prev) => ({ ...prev, message: event.target.value }))}
                />
              </label>

              <div className="form-actions">
                <button className="button button-primary" type="submit" disabled={leadState === 'submitting'}>
                  {leadState === 'submitting' ? 'Submitting…' : 'Request Demo'}
                </button>
                <p>By submitting, you agree to be contacted about Baseliner services.</p>
              </div>

              <p className="form-status" role="status" aria-live="polite">
                {stateMessage}
              </p>
            </form>
          </section>
        </main>

        <footer className="site-footer">
          <div>
            <img className="brand-mark" src={brandMark} alt="" aria-hidden="true" width={32} height={32} loading="lazy" />
            <p>Operational baseline control for MSP teams.</p>
          </div>
          <div>
            <a href="https://docs.baselinerops.com" target="_blank" rel="noreferrer">
              Documentation
            </a>
            <a href="#book-demo">Book Demo</a>
          </div>
          <small>© {year} Baseliner. All rights reserved.</small>
        </footer>
      </div>
    </>
  )
}
