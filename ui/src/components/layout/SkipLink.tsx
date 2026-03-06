import { Anchor } from '@mantine/core'

export default function SkipLink({ targetId }: { targetId: string }) {
  return (
    <Anchor
      href={`#${targetId}`}
      style={{
        position: 'absolute',
        left: 12,
        top: 12,
        zIndex: 1000,
        padding: '8px 12px',
        borderRadius: 10,
        background: 'var(--mantine-color-gray-0)',
        color: 'var(--mantine-color-gray-9)',
        border: '1px solid var(--mantine-color-gray-3)',
        transform: 'translateY(-200%)',
        transition: 'transform 120ms ease',
      }}
      onFocus={(event) => {
        event.currentTarget.style.transform = 'translateY(0)'
      }}
      onBlur={(event) => {
        event.currentTarget.style.transform = 'translateY(-200%)'
      }}
    >
      Skip to main content
    </Anchor>
  )
}
