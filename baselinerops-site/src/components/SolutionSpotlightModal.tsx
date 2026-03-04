import { useEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import IconGlyph from './IconGlyph'
import type { SolutionSpotlight } from '../content/siteContent'

type SolutionSpotlightModalProps = {
  item: SolutionSpotlight | null
  isOpen: boolean
  onClose: () => void
}

const FOCUSABLE = [
  'a[href]',
  'button:not([disabled])',
  'textarea:not([disabled])',
  'input:not([disabled])',
  'select:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(',')

export default function SolutionSpotlightModal({ item, isOpen, onClose }: SolutionSpotlightModalProps) {
  const dialogRef = useRef<HTMLDivElement>(null)
  const closeButtonRef = useRef<HTMLButtonElement>(null)
  const previousFocusRef = useRef<HTMLElement | null>(null)

  useEffect(() => {
    if (!isOpen || !item) {
      return
    }

    previousFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    const onKeyDown = (event: KeyboardEvent) => {
      if (!dialogRef.current) {
        return
      }

      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
        return
      }

      if (event.key !== 'Tab') {
        return
      }

      const elements = Array.from(dialogRef.current.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
        (element) => !element.hasAttribute('disabled') && element.tabIndex !== -1,
      )

      if (elements.length === 0) {
        event.preventDefault()
        return
      }

      const first = elements[0]
      const last = elements[elements.length - 1]
      const active = document.activeElement

      if (event.shiftKey && active === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && active === last) {
        event.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', onKeyDown)
    requestAnimationFrame(() => closeButtonRef.current?.focus())

    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = previousOverflow
      previousFocusRef.current?.focus()
    }
  }, [isOpen, item, onClose])

  if (!isOpen || !item) {
    return null
  }

  const steps = (item.stepRail.length > 0 ? item.stepRail : item.enablement).slice(0, 3)
  const capabilities = item.capabilities.slice(0, 6)

  return (
    <div className="spotlight-modal-overlay" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div
        id={`solution-spotlight-${item.id}`}
        className="spotlight-modal"
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={`spotlight-title-${item.id}`}
        aria-describedby={`spotlight-description-${item.id}`}
      >
        <header className="spotlight-modal-header">
          <div className="spotlight-modal-title-wrap">
            <div className="value-icon icon-badge icon-badge--light" aria-hidden="true">
              <IconGlyph icon={item.icon} />
            </div>
            <div>
              <p className="spotlight-kicker">Solution Spotlight</p>
              <h2 id={`spotlight-title-${item.id}`}>{item.title}</h2>
            </div>
          </div>
          <button ref={closeButtonRef} type="button" className="spotlight-modal-close" onClick={onClose}>
            Close
          </button>
        </header>

        <p id={`spotlight-description-${item.id}`} className="spotlight-modal-tagline">
          {item.tagline}
        </p>

        <div className="spotlight-modal-context">
          <article className="spotlight-modal-panel">
            <p className="solution-label">Best For</p>
            <p>{item.whoItsFor}</p>
          </article>
          <article className="spotlight-modal-panel">
            <p className="solution-label">Pain Snapshot</p>
            <p>{item.pain}</p>
          </article>
        </div>

        <section className="spotlight-modal-steps" aria-label="Guided solution flow">
          <p className="solution-label">How Baseliner Closes It</p>
          <p className="spotlight-modal-approach">{item.approach}</p>

          <ol className="spotlight-step-rail">
            {steps.map((step, index) => (
              <li key={step} className="spotlight-step-node">
                <span className="spotlight-step-index">0{index + 1}</span>
                <p>{step}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="spotlight-modal-delta" aria-label="Before and after comparison">
          <article className="spotlight-delta-block">
            <p className="solution-label">{item.beforeLabel}</p>
            <p>{item.beforeState}</p>
          </article>
          <span className="spotlight-delta-arrow" aria-hidden="true">
            →
          </span>
          <article className="spotlight-delta-block spotlight-delta-block--after">
            <p className="solution-label">{item.afterLabel}</p>
            <p>{item.afterState}</p>
          </article>
        </section>

        <section className="spotlight-modal-capabilities" aria-label="Capabilities used">
          <p className="solution-label">Capabilities Used</p>
          <div className="spotlight-capability-grid">
            {capabilities.map((capability) => (
              <p key={capability}>{capability}</p>
            ))}
          </div>
        </section>

        <footer className="spotlight-modal-actions">
          <Link className="button button-primary" to="/resources#book-demo" onClick={onClose}>
            Book Demo
          </Link>
          <Link className="button button-secondary" to="/platform" onClick={onClose}>
            Explore Platform
          </Link>
        </footer>
      </div>
    </div>
  )
}
