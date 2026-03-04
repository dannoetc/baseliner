import IconGlyph from './IconGlyph'
import type { SolutionSpotlight } from '../content/siteContent'

type SolutionSpotlightDeckProps = {
  items: SolutionSpotlight[]
  onOpen: (id: string) => void
}

export default function SolutionSpotlightDeck({ items, onOpen }: SolutionSpotlightDeckProps) {
  return (
    <div className="spotlight-deck" role="list" aria-label="Baseliner solution spotlights">
      {items.map((item, index) => (
        <article
          key={item.id}
          id={item.id}
          className={`spotlight-card spotlight-card--${(index % 4) + 1}`}
          role="listitem"
        >
          <button
            type="button"
            className="spotlight-card-button"
            onClick={() => onOpen(item.id)}
            aria-haspopup="dialog"
            aria-controls={`solution-spotlight-${item.id}`}
          >
            <div className="value-icon icon-badge icon-badge--light spotlight-card-icon" aria-hidden="true">
              <IconGlyph icon={item.icon} />
            </div>
            <p className="spotlight-kicker">Solution Spotlight</p>
            <h3>{item.title}</h3>
            <p>{item.tagline}</p>
            <span className="spotlight-card-link">Open scenario</span>
          </button>
        </article>
      ))}
    </div>
  )
}
