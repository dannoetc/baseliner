import { afterEach, describe, expect, test, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MantineProvider } from '@mantine/core'
import SoftwareLibraryPicker from './SoftwareLibraryPicker'

const mocks = vi.hoisted(() => ({
  listGlobalSoftwareLibrary: vi.fn(),
  listTenantSoftwareLibrary: vi.fn(),
  getSoftwareLibraryItem: vi.fn(),
  listScriptLibraryItems: vi.fn(),
  getScriptLibraryItem: vi.fn(),
}))

vi.mock('../../lib/api', () => ({
  api: {
    listGlobalSoftwareLibrary: mocks.listGlobalSoftwareLibrary,
    listTenantSoftwareLibrary: mocks.listTenantSoftwareLibrary,
    getSoftwareLibraryItem: mocks.getSoftwareLibraryItem,
    listScriptLibraryItems: mocks.listScriptLibraryItems,
    getScriptLibraryItem: mocks.getScriptLibraryItem,
  },
}))

vi.mock('../../lib/auth', () => ({
  loadSession: () => ({ apiBaseUrl: 'http://example.com', adminKey: 'key', tenantId: 'tenant-1' }),
}))

function renderPicker(overrides: Partial<React.ComponentProps<typeof SoftwareLibraryPicker>> = {}) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })

  const onAddSoftware = vi.fn()
  const onAddSoftwareBatch = vi.fn()
  const onAddScript = vi.fn()

  render(
    <QueryClientProvider client={client}>
      <MantineProvider>
        <SoftwareLibraryPicker
          opened
          onClose={() => {}}
          onAddSoftware={onAddSoftware}
          onAddSoftwareBatch={onAddSoftwareBatch}
          onAddScript={onAddScript}
          {...overrides}
        />
      </MantineProvider>
    </QueryClientProvider>,
  )

  return { onAddSoftware, onAddSoftwareBatch, onAddScript }
}

afterEach(() => {
  cleanup()
  mocks.listGlobalSoftwareLibrary.mockReset()
  mocks.listTenantSoftwareLibrary.mockReset()
  mocks.getSoftwareLibraryItem.mockReset()
  mocks.listScriptLibraryItems.mockReset()
  mocks.getScriptLibraryItem.mockReset()
})

const baseItem = {
  id: 'item-1',
  scope: 'tenant',
  tenant_id: 'tenant-1',
  name: 'App One',
  publisher: null,
  category: null,
  source_type: 'powershell',
  winget_id: null,
  winget_source: null,
  winget_version: null,
  install_timeout_seconds: null,
  last_validated_at: null,
  last_validation_error: null,
  active: true,
  created_at: '2024-01-01',
  updated_at: '2024-01-02',
}

const baseScript = {
  id: 'script-1',
  name: 'Script One',
  scope: 'tenant',
  support_tier: 'local',
  language: 'powershell',
  sha256: 'abc123',
  active: true,
  updated_at: '2024-01-02',
}

describe('SoftwareLibraryPicker', () => {
  test('updates compact summary badges as items are staged', async () => {
    mocks.listTenantSoftwareLibrary.mockResolvedValue({ items: [baseItem] })
    mocks.listGlobalSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.listScriptLibraryItems.mockResolvedValue({ items: [] })

    renderPicker()

    await userEvent.click(screen.getByRole('tab', { name: /software/i }))
    await screen.findByText('App One')
    expect(screen.getByText('Software 0')).toBeInTheDocument()

    await userEvent.click(screen.getByLabelText('Select App One'))

    await waitFor(() => {
      expect(screen.getByText('Software 1')).toBeInTheDocument()
    })
  })

  test('stages multiple software items and adds selected in batch', async () => {
    mocks.listTenantSoftwareLibrary.mockResolvedValue({ items: [baseItem, { ...baseItem, id: 'item-2', name: 'App Two' }] })
    mocks.listGlobalSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.listScriptLibraryItems.mockResolvedValue({ items: [] })

    const { onAddSoftwareBatch } = renderPicker()

    await userEvent.click(screen.getByRole('tab', { name: /software/i }))
    await screen.findByText('App One')

    const one = screen.getByLabelText('Select App One')
    const two = screen.getByLabelText('Select App Two')
    await userEvent.click(one)
    await userEvent.click(two)

    const add = screen.getByRole('button', { name: /Add Selected \(2\)/i })
    await userEvent.click(add)

    await waitFor(() => {
      expect(onAddSoftwareBatch).toHaveBeenCalledWith([
        { id: 'item-1', ensure: 'present' },
        { id: 'item-2', ensure: 'present' },
      ])
    })
  })

  test('supports per-item software ensure mode in staged payload', async () => {
    mocks.listTenantSoftwareLibrary.mockResolvedValue({ items: [baseItem] })
    mocks.listGlobalSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.listScriptLibraryItems.mockResolvedValue({ items: [] })

    const { onAddSoftwareBatch } = renderPicker()

    await userEvent.click(screen.getByRole('tab', { name: /software/i }))
    await screen.findByText('App One')

    await userEvent.click(screen.getByLabelText('Select App One'))
    await userEvent.click(screen.getByRole('radio', { name: /Remove/i }))
    await userEvent.click(screen.getByRole('button', { name: /Add Selected \(1\)/i }))

    await waitFor(() => {
      expect(onAddSoftwareBatch).toHaveBeenCalledWith([{ id: 'item-1', ensure: 'absent' }])
    })
  })

  test('stages scripts with per-card apply mode and commits selected', async () => {
    mocks.listTenantSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.listGlobalSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.listScriptLibraryItems.mockResolvedValue({ items: [baseScript] })

    const { onAddScript } = renderPicker()

    await userEvent.click(screen.getByRole('tab', { name: /scripts/i }))
    await screen.findByText('Script One')

    await userEvent.click(screen.getByLabelText('Select Script One'))
    await userEvent.click(screen.getByRole('radio', { name: /Detect/i }))
    await userEvent.click(screen.getByRole('button', { name: /Add Selected \(1\)/i }))

    await waitFor(() => {
      expect(onAddScript).toHaveBeenCalledTimes(1)
      expect(onAddScript.mock.calls[0][0]).toMatchObject({
        applyMode: 'attach_detect',
        scriptItem: expect.objectContaining({ id: 'script-1', name: 'Script One' }),
      })
    })
  })
})
