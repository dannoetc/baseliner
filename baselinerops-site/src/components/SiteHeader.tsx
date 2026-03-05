import { Link, NavLink } from 'react-router-dom'
import brandMark from '../assets/Favicon.svg'
import wordmarkDark from '../assets/Wordmark logo.svg'

const navItems = [
  { label: 'Home', to: '/' },
  { label: 'Solutions', to: '/solutions' },
  { label: 'Platform', to: '/platform' },
  { label: 'Integrations', to: '/integrations' },
  { label: 'Resources', to: '/resources' },
]

export default function SiteHeader() {
  return (
    <header className="site-header" id="top">
      <Link className="brand" to="/" aria-label="Baseliner home">
        <img className="brand-mark" src={brandMark} alt="" aria-hidden="true" width={34} height={34} fetchPriority="high" />
        <img className="brand-wordmark" src={wordmarkDark} alt="Baseliner" width={160} height={22} fetchPriority="high" />
      </Link>

      <nav aria-label="Primary">
        <ul className="nav-list">
          {navItems.map((item) => (
            <li key={item.label}>
              <NavLink to={item.to} end={item.to === '/'}>
                {item.label}
              </NavLink>
            </li>
          ))}
          <li>
            <a href="https://docs.baselinerops.com" target="_blank" rel="noreferrer">
              Documentation
            </a>
          </li>
        </ul>
      </nav>

      <Link className="header-cta" to="/resources#book-demo">
        Book Demo
      </Link>
    </header>
  )
}
