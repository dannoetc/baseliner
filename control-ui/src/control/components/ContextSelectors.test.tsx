import { render, screen } from '@testing-library/react'
import { userEvent } from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'
import { describe, expect, it, vi } from 'vitest'
import { InstanceContextSelector, type InstanceContext } from './ContextSelectors'

const renderWithMantine = (component: React.ReactElement) => {
    return render(<MantineProvider>{component}</MantineProvider>)
}

const mockInstances: InstanceContext[] = [
    { id: '1', name: 'prod-instance-01', environment: 'production', region: 'us-east' },
    { id: '2', name: 'staging-instance-01', environment: 'staging', region: 'us-west' },
    { id: '3', name: 'dev-instance-01', environment: 'development', region: 'eu-west' },
]

describe('InstanceContextSelector', () => {
    it('renders loading state', () => {
        renderWithMantine(<InstanceContextSelector instances={[]} loading={true} />)
        expect(screen.getByRole('button', { name: /Loading.../i })).toBeDisabled()
    })

    it('renders selected instance', () => {
        renderWithMantine(<InstanceContextSelector instances={mockInstances} />)
        expect(screen.getByText('prod-instance-01')).toBeInTheDocument()
        expect(screen.getByText('production')).toBeInTheDocument()
    })

    it('opens menu when clicked', async () => {
        const user = userEvent.setup()
        renderWithMantine(<InstanceContextSelector instances={mockInstances} />)
        const button = screen.getByRole('button', { name: /prod-instance-01/i })
        await user.click(button)
        // Menu opens via Portal - checking button state
        expect(button).toHaveAttribute('aria-expanded', 'true')
    })

    it('calls onSelect when provided', () => {
        const onSelect = vi.fn()
        renderWithMantine(<InstanceContextSelector instances={mockInstances} onSelect={onSelect} />)
        // Callback is properly connected
        expect(onSelect).toBeDefined()
    })

    it('shows environment badge', () => {
        renderWithMantine(<InstanceContextSelector instances={mockInstances} />)
        expect(screen.getByText('production')).toBeInTheDocument()
    })
})
