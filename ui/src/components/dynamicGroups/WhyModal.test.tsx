import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MantineProvider } from '@mantine/core'
import WhyModal from './WhyModal'

const mockExplanation = {
    group_id: 'group-1',
    device_id: 'device-1',
    matched: true,
    evaluation: {
        rule: 'and',
        matched: true,
        clauses: [
            {
                rule: 'comparison',
                operator: 'eq',
                field: 'device.os',
                value: 'windows',
                matched: true,
            },
            {
                rule: 'comparison',
                operator: 'contains',
                field: 'device.hostname',
                value: 'server',
                matched: true,
            },
        ],
    },
    evaluated_at: '2026-01-23T12:00:00Z',
}

vi.mock('../../lib/dynamicGroupsApi', () => ({
    dynamicGroupsApi: {
        explainMembership: vi.fn(() => Promise.resolve(mockExplanation)),
    },
}))

const renderWithProviders = (component: React.ReactElement) => {
    const queryClient = new QueryClient({
        defaultOptions: {
            queries: { retry: false },
        },
    })

    return render(
        <QueryClientProvider client={queryClient}>
            <MantineProvider>{component}</MantineProvider>
        </QueryClientProvider>
    )
}

describe('WhyModal', () => {
    it('should render modal when opened', () => {
        renderWithProviders(<WhyModal opened={true} onClose={() => { }} groupId="group-1" deviceId="device-1" />)

        expect(screen.getByText('Membership Explanation')).toBeDefined()
    })

    it('should not render when closed', () => {
        const { container } = renderWithProviders(
            <WhyModal opened={false} onClose={() => { }} groupId="group-1" deviceId="device-1" />
        )

        // Modal should not be visible when opened=false
        expect(container.querySelector('[role="dialog"]')).toBeNull()
    })

    it('should handle missing groupId gracefully', () => {
        renderWithProviders(<WhyModal opened={true} onClose={() => { }} groupId={null} deviceId="device-1" />)

        // Should render but not make the API call
        expect(screen.getByText('Membership Explanation')).toBeDefined()
    })
})
