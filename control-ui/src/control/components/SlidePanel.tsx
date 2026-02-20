import { ActionIcon, Box, Group, ScrollArea, Stack, Text, Title, rem } from '@mantine/core'
import { useClickOutside, useFocusTrap } from '@mantine/hooks'
import { IconX } from '@tabler/icons-react'
import type { ReactNode } from 'react'
import { useEffect } from 'react'

export interface SlidePanelProps {
    opened: boolean
    onClose: () => void
    title: string
    description?: string
    children: ReactNode
    footer?: ReactNode
    size?: 'sm' | 'md' | 'lg' | 'full'
}

const SIZE_MAP = {
    sm: 380,
    md: 480,
    lg: 640,
    full: '100vw',
} as const

export function SlidePanel({ opened, onClose, title, description, children, footer, size = 'md' }: SlidePanelProps) {
    const focusTrapRef = useFocusTrap(opened)
    const clickOutsideRef = useClickOutside(onClose)

    // Lock body scroll when panel is open
    useEffect(() => {
        if (opened) {
            const originalOverflow = document.body.style.overflow
            document.body.style.overflow = 'hidden'
            return () => {
                document.body.style.overflow = originalOverflow
            }
        }
    }, [opened])

    // Handle escape key
    useEffect(() => {
        if (!opened) return
        const handleEscape = (e: KeyboardEvent) => {
            if (e.key === 'Escape') {
                onClose()
            }
        }
        document.addEventListener('keydown', handleEscape)
        return () => document.removeEventListener('keydown', handleEscape)
    }, [opened, onClose])

    if (!opened) return null

    const panelWidth = typeof SIZE_MAP[size] === 'number' ? rem(SIZE_MAP[size]) : SIZE_MAP[size]

    // Combined ref callback for both focus trap and click outside
    const refCallback = (node: HTMLElement | null) => {
        focusTrapRef(node)
        clickOutsideRef.current = node
    }

    return (
        <>
            {/* Backdrop */}
            <Box
                style={{
                    position: 'fixed',
                    inset: 0,
                    backgroundColor: 'rgba(0,0,0,0.4)',
                    zIndex: 200,
                    animation: 'fadeIn 200ms ease-out',
                }}
            />

            {/* Panel */}
            <Box
                ref={refCallback}
                style={{
                    position: 'fixed',
                    top: 0,
                    right: 0,
                    bottom: 0,
                    width: panelWidth,
                    maxWidth: '100vw',
                    backgroundColor: 'var(--mantine-color-dark-7)',
                    borderLeft: '1px solid rgba(255,255,255,0.16)',
                    display: 'flex',
                    flexDirection: 'column',
                    zIndex: 201,
                    animation: 'slideInRight 250ms cubic-bezier(0.16, 1, 0.3, 1)',
                }}
            >
                {/* Header */}
                <Group
                    justify="space-between"
                    align="flex-start"
                    p="lg"
                    style={{
                        borderBottom: '1px solid rgba(255,255,255,0.12)',
                        flexShrink: 0,
                    }}
                >
                    <Stack gap={4} style={{ flex: 1 }}>
                        <Title order={3} size="h4">
                            {title}
                        </Title>
                        {description ? (
                            <Text size="sm" c="dimmed">
                                {description}
                            </Text>
                        ) : null}
                    </Stack>
                    <ActionIcon
                        onClick={onClose}
                        variant="subtle"
                        color="gray"
                        size="sm"
                        aria-label="Close panel"
                        style={{ flexShrink: 0 }}
                    >
                        <IconX size={16} />
                    </ActionIcon>
                </Group>

                {/* Content */}
                <ScrollArea style={{ flex: 1 }} p="lg">
                    {children}
                </ScrollArea>

                {/* Footer */}
                {footer ? (
                    <Box
                        p="lg"
                        style={{
                            borderTop: '1px solid rgba(255,255,255,0.12)',
                            flexShrink: 0,
                        }}
                    >
                        {footer}
                    </Box>
                ) : null}
            </Box>

            <style>
                {`
          @keyframes fadeIn {
            from { opacity: 0; }
            to { opacity: 1; }
          }
          @keyframes slideInRight {
            from {
              transform: translateX(100%);
            }
            to {
              transform: translateX(0);
            }
          }
        `}
            </style>
        </>
    )
}
