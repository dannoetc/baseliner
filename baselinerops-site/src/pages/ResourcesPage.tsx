import DemoForm from '../components/DemoForm'
import { resourceCollections, resourceFaq } from '../content/siteContent'

export default function ResourcesPage() {
  return (
    <div className="page-stack">
      <section className="page-hero page-hero--resources">
        <p className="eyebrow">Resources</p>
        <h1>Implementation references, operations guidance, and demo planning in one place.</h1>
        <p>
          Use this page to accelerate rollout planning, explore technical references, and schedule a pilot design session
          focused on your highest-pressure endpoint compliance workflows.
        </p>
      </section>

      <section className="section section-surface section-surface--soft">
        <div className="section-heading">
          <p className="eyebrow">Resource Collections</p>
          <h2>Start with the documentation stream that matches your current implementation stage.</h2>
        </div>

        <div className="resource-grid resource-grid--utility">
          {resourceCollections.map((collection) => (
            <article key={collection.title} className="resource-card resource-card--plain">
              <h3>{collection.title}</h3>
              <p>{collection.copy}</p>
              <ul className="resource-links">
                {collection.links.map((link) => (
                  <li key={link.label}>
                    <a href={link.href} target="_blank" rel="noreferrer">
                      {link.label}
                    </a>
                  </li>
                ))}
              </ul>
            </article>
          ))}
        </div>
      </section>

      <section className="section section-surface">
        <div className="section-heading">
          <p className="eyebrow">FAQ</p>
          <h2>Quick answers for technical buyers and operators.</h2>
        </div>

        <div className="faq-grid">
          {resourceFaq.map((faq) => (
            <article key={faq.question} className="faq-card">
              <h3>{faq.question}</h3>
              <p>{faq.answer}</p>
            </article>
          ))}
        </div>
      </section>

      <section id="book-demo" className="section section-form" aria-label="Book a demo">
        <div className="form-intro">
          <p className="eyebrow">Book Demo</p>
          <h2>Bring your noisiest tenant and toughest escalation chain.</h2>
          <p>
            We will map a practical pilot around drift containment, assignment control, software and script governance,
            remediation automation, and evidence turnaround.
          </p>
        </div>
        <DemoForm />
      </section>
    </div>
  )
}
