import { IconKey } from '../content/siteContent'

export default function IconGlyph({ icon }: { icon: IconKey }) {
  if (icon === 'drift') {
    return (
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="7" />
        <path d="M12 4.8v3.2M19.2 12h-3.2M12 19.2V16M4.8 12H8" />
      </svg>
    )
  }

  if (icon === 'routing') {
    return (
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <rect x="3.2" y="4.6" width="6.6" height="4.8" rx="1.1" />
        <rect x="14.2" y="4.6" width="6.6" height="4.8" rx="1.1" />
        <rect x="8.7" y="14.6" width="6.6" height="4.8" rx="1.1" />
        <path d="M9.8 9.8 8.9 14.5M14.1 9.8l1 4.7" />
      </svg>
    )
  }

  if (icon === 'evidence') {
    return (
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <rect x="4.7" y="3.8" width="14.6" height="16.5" rx="2" />
        <path d="M8.3 8.7h7.4M8.3 12h7.4M8.3 15.3h4.6" />
        <path d="m15.4 16.1 1.4 1.4 2.5-2.5" />
      </svg>
    )
  }

  if (icon === 'fleet') {
    return (
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M4.4 7.2h15.2M4.4 12h15.2M4.4 16.8h9.2" />
        <circle cx="18" cy="16.8" r="1.8" />
      </svg>
    )
  }

  if (icon === 'policy') {
    return (
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M6 5.2h12M6 9.4h12M6 13.6h7" />
        <rect x="4.6" y="3.8" width="14.8" height="16.4" rx="2" />
      </svg>
    )
  }

  if (icon === 'automation') {
    return (
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="m8.4 7.2 2.2-2.2h5.2v5.2l-2.2 2.2M15.6 16.8l-2.2 2.2H8.2v-5.2l2.2-2.2" />
        <path d="M7 12h10" />
      </svg>
    )
  }

  if (icon === 'library') {
    return (
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M5.2 4.6h11.6v14.8H5.2z" />
        <path d="M8.4 7.4h5.2M8.4 10.3h5.2M8.4 13.2h3.4" />
        <path d="M16.8 8.2h2v9.2h-2" />
      </svg>
    )
  }

  if (icon === 'script') {
    return (
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M7.2 8.4 4.8 12l2.4 3.6M16.8 8.4l2.4 3.6-2.4 3.6" />
        <path d="M13.4 6.6 10.6 17.4" />
      </svg>
    )
  }

  if (icon === 'control') {
    return (
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="3" />
        <path d="M12 4.8v2.4M19.2 12h-2.4M12 19.2v-2.4M4.8 12h2.4" />
        <path d="M17 7l-1.7 1.7M17 17l-1.7-1.7M7 17l1.7-1.7M7 7l1.7 1.7" />
      </svg>
    )
  }

  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M4.8 7.2h14.4v9.6H4.8z" />
      <path d="M7.6 12h8.8" />
    </svg>
  )
}
