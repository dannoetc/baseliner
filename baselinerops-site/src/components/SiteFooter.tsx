import { Link } from 'react-router-dom'
import brandMark from '../assets/Favicon.svg'
import wordmarkDark from '../assets/Wordmark logo.svg'

export default function SiteFooter() {
  const year = new Date().getFullYear()

  return (
    <footer className="site-footer">
      <div className="footer-main">
        <div className="footer-brand">
          <div className="footer-lockup">
            <img className="brand-mark" src={brandMark} alt="" aria-hidden="true" width={34} height={34} loading="lazy" />
            <img className="footer-wordmark" src={wordmarkDark} alt="Baseliner" width={160} height={22} loading="lazy" />
          </div>
          <p>Compliance remediation control for MSP teams running multi-tenant endpoint operations.</p>
        </div>

        <nav className="footer-nav" aria-label="Footer">
          <Link to="/solutions">Solutions</Link>
          <Link to="/platform">Platform</Link>
          <Link to="/integrations">Integrations</Link>
          <Link to="/resources">Resources</Link>
          <a href="https://docs.baselinerops.com" target="_blank" rel="noreferrer">
            Docs
          </a>
        </nav>
      </div>

      <div className="footer-meta">
        <small>© {year} Baseliner. All rights reserved.</small>
        <a href="#top">Back to top</a>
      </div>
    </footer>
  )
}
