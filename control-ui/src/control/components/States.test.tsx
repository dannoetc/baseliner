import { render, screen } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { describe, expect, it } from 'vitest'
import { ErrorState, EmptyState, LoadingState } from './States'

const renderWithMantine = (component: React.ReactElement) => {
    return render(<MantineProvider>{component}</MantineProvider>)
}

describe('States', () => {
    describe('LoadingState', () => {
        it('renders loading message', () => {
            renderWithMantine(<LoadingState message="Loading data..." />)
            expect(screen.getByText('Loading')).toBeInTheDocument()
            expect(screen.getByText('Loading data...')).toBeInTheDocument()
        })

        it('renders default message when not provided', () => {
            renderWithMantine(<LoadingState />)
            expect(screen.getByText('Loading...')).toBeInTheDocument()
        })
    })

    describe('ErrorState', () => {
        it('renders error message', () => {
            renderWithMantine(<ErrorState message="Something went wrong." />)
            expect(screen.getByText('Error')).toBeInTheDocument()
            expect(screen.getByText('Something went wrong.')).toBeInTheDocument()
        })

        it('renders custom title and error code', () => {
            renderWithMantine(<ErrorState title="Failed to load" message="Unable to connect." errorCode="CONN_REFUSED" />)
            expect(screen.getByText('Failed to load')).toBeInTheDocument()
            expect(screen.getByText(/Error code: CONN_REFUSED/)).toBeInTheDocument()
        })

        it('renders retry button when onRetry provided', () => {
            const onRetry = () => { }
            renderWithMantine(<ErrorState message="Test error" onRetry={onRetry} />)
            expect(screen.getByRole('button', { name: /Retry/i })).toBeInTheDocument()
        })

        it('renders show details button when details provided', () => {
            renderWithMantine(<ErrorState message="Test error" details="Stack trace here..." />)
            expect(screen.getByRole('button', { name: /Show details/i })).toBeInTheDocument()
        })
    })

    describe('EmptyState', () => {
        it('renders empty message', () => {
            renderWithMantine(<EmptyState message="No data found." />)
            expect(screen.getByText('No data found.')).toBeInTheDocument()
        })

        it('renders optional title', () => {
            renderWithMantine(<EmptyState title="Nothing here" message="No data found." />)
            expect(screen.getByText('Nothing here')).toBeInTheDocument()
            expect(screen.getByText('No data found.')).toBeInTheDocument()
        })

        it('renders action button when provided', () => {
            renderWithMantine(<EmptyState message="No data" action={<button>Create</button>} />)
            expect(screen.getByRole('button', { name: /Create/i })).toBeInTheDocument()
        })
    })
})
