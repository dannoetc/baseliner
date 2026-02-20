import { render, screen } from '@testing-library/react'
import { userEvent } from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'
import { describe, expect, it, vi } from 'vitest'
import { SlidePanel } from './SlidePanel'

const renderWithMantine = (component: React.ReactElement) => {
    return render(<MantineProvider>{component}</MantineProvider>)
}

describe('SlidePanel', () => {
    it('does not render when closed', () => {
        renderWithMantine(
            <SlidePanel opened={false} onClose={() => { }} title="Test Panel">
                <div>Content</div>
            </SlidePanel>
        )
        expect(screen.queryByText('Test Panel')).not.toBeInTheDocument()
        expect(screen.queryByText('Content')).not.toBeInTheDocument()
    })

    it('renders when opened', () => {
        renderWithMantine(
            <SlidePanel opened={true} onClose={() => { }} title="Test Panel">
                <div>Panel content</div>
            </SlidePanel>
        )
        expect(screen.getByText('Test Panel')).toBeInTheDocument()
        expect(screen.getByText('Panel content')).toBeInTheDocument()
    })

    it('renders description when provided', () => {
        renderWithMantine(
            <SlidePanel opened={true} onClose={() => { }} title="Test Panel" description="This is a description.">
                <div>Content</div>
            </SlidePanel>
        )
        expect(screen.getByText('This is a description.')).toBeInTheDocument()
    })

    it('renders footer when provided', () => {
        renderWithMantine(
            <SlidePanel opened={true} onClose={() => { }} title="Test Panel" footer={<button>Save</button>}>
                <div>Content</div>
            </SlidePanel>
        )
        expect(screen.getByRole('button', { name: /Save/i })).toBeInTheDocument()
    })

    it('calls onClose when close button clicked', async () => {
        const user = userEvent.setup()
        const onClose = vi.fn()
        renderWithMantine(
            <SlidePanel opened={true} onClose={onClose} title="Test Panel">
                <div>Content</div>
            </SlidePanel>
        )
        const closeButton = screen.getByRole('button', { name: /Close panel/i })
        await user.click(closeButton)
        expect(onClose).toHaveBeenCalledTimes(1)
    })

    it('calls onClose when Escape key pressed', async () => {
        const user = userEvent.setup()
        const onClose = vi.fn()
        renderWithMantine(
            <SlidePanel opened={true} onClose={onClose} title="Test Panel">
                <div>Content</div>
            </SlidePanel>
        )
        await user.keyboard('{Escape}')
        expect(onClose).toHaveBeenCalledTimes(1)
    })
})
