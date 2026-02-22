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
  getScriptLibraryItem: vi.fn()
}))

vi.mock('../../lib/api', () => ({
  api: {
    listGlobalSoftwareLibrary: mocks.listGlobalSoftwareLibrary,
    listTenantSoftwareLibrary: mocks.listTenantSoftwareLibrary,
    getSoftwareLibraryItem: mocks.getSoftwareLibraryItem,
    listScriptLibraryItems: mocks.listScriptLibraryItems,
    getScriptLibraryItem: mocks.getScriptLibraryItem
  }
}))

vi.mock('../../lib/auth', () => ({
  loadSession: () => ({ apiBaseUrl: 'http://example.com', adminKey: 'key', tenantId: 'tenant-1' })
}))

function renderPicker() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } }
  })

  return render(
    <QueryClientProvider client={client}>
      <MantineProvider>
        <SoftwareLibraryPicker
          opened
          onClose={() => {}}
          onAddSoftware={vi.fn()}
          onAddScript={vi.fn()}
        />
      </MantineProvider>
    </QueryClientProvider>
  )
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
  updated_at: '2024-01-02'
}

describe('SoftwareLibraryPicker', () => {
  test('selecting an item enables Add to policy', async () => {
    mocks.listTenantSoftwareLibrary.mockResolvedValue({ items: [baseItem] })
    mocks.listGlobalSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.getSoftwareLibraryItem.mockResolvedValue({
      item: { ...baseItem, detect_script: 'detect', ps_script: 'install', ps_uninstall_script: 'remove' }
    })
    mocks.listScriptLibraryItems.mockResolvedValue({ items: [] })

    renderPicker()

    await userEvent.click(screen.getByRole('tab', { name: /software/i }))
    await screen.findAllByText('App One')

    const addButton = await screen.findByTestId('add-to-policy')
    await waitFor(() => expect(addButton).toBeEnabled())
  })

  test('ensure=absent disables CTA when uninstall missing', async () => {
    mocks.listTenantSoftwareLibrary.mockResolvedValue({ items: [baseItem] })
    mocks.listGlobalSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.getSoftwareLibraryItem.mockResolvedValue({
      item: { ...baseItem, detect_script: 'detect', ps_script: 'install', ps_uninstall_script: '' }
    })
    mocks.listScriptLibraryItems.mockResolvedValue({ items: [] })

    renderPicker()

    await userEvent.click(screen.getByRole('tab', { name: /software/i }))
    await screen.findAllByText('App One')
    const ensureAbsent = screen.getByText(/Ensure absent/i)
    await userEvent.click(ensureAbsent)

    const addButton = await screen.findByTestId('add-to-policy')
    await waitFor(() => expect(addButton).toBeDisabled())
    await screen.findByText(/detect and uninstall scripts/i)
  })

  test('ensure=absent enables CTA when uninstall exists', async () => {
    mocks.listTenantSoftwareLibrary.mockResolvedValue({ items: [baseItem] })
    mocks.listGlobalSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.getSoftwareLibraryItem.mockResolvedValue({
      item: { ...baseItem, detect_script: 'detect', ps_script: 'install', ps_uninstall_script: 'remove' }
    })
    mocks.listScriptLibraryItems.mockResolvedValue({ items: [] })

    renderPicker()

    await userEvent.click(screen.getByRole('tab', { name: /software/i }))
    await screen.findAllByText('App One')
    const ensureAbsent = screen.getByText(/Ensure absent/i)
    await userEvent.click(ensureAbsent)

    const addButton = await screen.findByTestId('add-to-policy')
    await waitFor(() => expect(addButton).toBeEnabled())
  })

  test('ensure=absent allowed for winget items without uninstall metadata', async () => {
    const wingetItem = { ...baseItem, id: 'winget-1', source_type: 'winget', kind: 'winget.package' }
    mocks.listTenantSoftwareLibrary.mockResolvedValue({ items: [wingetItem] })
    mocks.listGlobalSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.getSoftwareLibraryItem.mockResolvedValue({
      item: { ...wingetItem, detect_script: null, ps_script: null, ps_uninstall_script: null }
    })
    mocks.listScriptLibraryItems.mockResolvedValue({ items: [] })

    renderPicker()

    await userEvent.click(screen.getByRole('tab', { name: /software/i }))
    await screen.findAllByText('winget-1')
    const ensureAbsent = screen.getByText(/Ensure absent/i)
    await userEvent.click(ensureAbsent)

    const addButton = await screen.findByTestId('add-to-policy')
    await waitFor(() => expect(addButton).toBeEnabled())
  })
})
