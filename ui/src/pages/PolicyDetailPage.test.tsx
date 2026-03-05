import { afterEach, describe, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MantineProvider } from '@mantine/core'
import PolicyDetailPage from './PolicyDetailPage'

const mocks = vi.hoisted(() => ({
  listGlobalSoftwareLibrary: vi.fn(),
  listTenantSoftwareLibrary: vi.fn(),
  getSoftwareLibraryItem: vi.fn(),
  listScriptLibraryItems: vi.fn(),
  getScriptLibraryItem: vi.fn()
}))

vi.mock('../lib/api', () => ({
  api: {
    listPolicies: vi.fn(),
    getPolicy: vi.fn(),
    upsertPolicy: vi.fn(),
    listGlobalSoftwareLibrary: mocks.listGlobalSoftwareLibrary,
    listTenantSoftwareLibrary: mocks.listTenantSoftwareLibrary,
    getSoftwareLibraryItem: mocks.getSoftwareLibraryItem,
    listScriptLibraryItems: mocks.listScriptLibraryItems,
    getScriptLibraryItem: mocks.getScriptLibraryItem
  }
}))

vi.mock('../lib/auth', () => ({
  loadSession: () => ({ apiBaseUrl: 'http://example.com', adminKey: 'key', tenantId: 'tenant-1' })
}))

afterEach(() => {
  cleanup()
  mocks.listGlobalSoftwareLibrary.mockReset()
  mocks.listTenantSoftwareLibrary.mockReset()
  mocks.getSoftwareLibraryItem.mockReset()
  mocks.listScriptLibraryItems.mockReset()
  mocks.getScriptLibraryItem.mockReset()
})

const libraryItem = {
  id: 'item-123',
  scope: 'tenant',
  tenant_id: 'tenant-1',
  name: 'Example App',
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

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MantineProvider>
        <MemoryRouter initialEntries={['/policies/new']}>
          <Routes>
            <Route path="/policies/:policyId" element={<PolicyDetailPage />} />
          </Routes>
        </MemoryRouter>
      </MantineProvider>
    </QueryClientProvider>
  )
}

describe('PolicyDetailPage library integration', () => {
  test('Add to policy inserts a software.library_item resource', async () => {
    mocks.listTenantSoftwareLibrary.mockResolvedValue({ items: [libraryItem] })
    mocks.listGlobalSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.getSoftwareLibraryItem.mockResolvedValue({
      item: { ...libraryItem, detect_script: 'detect', ps_script: 'install', ps_uninstall_script: 'remove' }
    })
    mocks.listScriptLibraryItems.mockResolvedValue({ items: [] })

    renderPage()

    const openButton = (await screen.findAllByRole('button', { name: /add item/i }))[0]
    await userEvent.click(openButton)

    await screen.findByText('Add item to policy')
    await userEvent.click(screen.getByRole('tab', { name: /software/i }))
    await screen.findAllByText('Example App')
    const checkbox = await screen.findByRole('checkbox', { name: 'Select Example App' })
    await userEvent.click(checkbox)
    await waitFor(() => expect(checkbox).toBeChecked())

    const addButton = await screen.findByRole('button', { name: /Add Selected \(1\)/i })
    await waitFor(() => expect(addButton).toBeEnabled())
    await userEvent.click(addButton)

    await waitFor(() => expect(screen.queryByText('Add item to policy')).not.toBeInTheDocument())

    await userEvent.click(screen.getByRole('tab', { name: 'JSON' }))
    const jsonPanel = screen.getByRole('tabpanel', { name: 'JSON' })
    const textarea = within(jsonPanel)
      .getAllByRole('textbox')
      .find((el) => el.tagName.toLowerCase() === 'textarea') as HTMLTextAreaElement

    await waitFor(() => {
      expect(textarea?.value).toContain('"type": "software.library_item"')
      expect(textarea?.value).toContain('"ensure": "present"')
      expect(textarea?.value).toContain(libraryItem.id)
    })
  })

  test('Add item modal can add baseliner.agent.settings resource', async () => {
    mocks.listTenantSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.listGlobalSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.listScriptLibraryItems.mockResolvedValue({ items: [] })

    renderPage()

    const openButton = (await screen.findAllByRole('button', { name: /add item/i }))[0]
    await userEvent.click(openButton)

    await screen.findByText('Add item to policy')
    await userEvent.click(screen.getByRole('button', { name: /add agent settings/i }))

    await waitFor(() => expect(screen.queryByText('Add item to policy')).not.toBeInTheDocument())

    await userEvent.click(screen.getByRole('tab', { name: 'JSON' }))
    const jsonPanel = screen.getByRole('tabpanel', { name: 'JSON' })
    const textarea = within(jsonPanel)
      .getAllByRole('textbox')
      .find((el) => el.tagName.toLowerCase() === 'textarea') as HTMLTextAreaElement

    await waitFor(() => {
      expect(textarea?.value).toContain('"type": "baseliner.agent.settings"')
      expect(textarea?.value).toContain('"allow_run_library_script_commands": false')
      expect(textarea?.value).toContain('"command_poll_interval_seconds": 10')
    })
  })

  test('JSON tab shows recovery actions for invalid JSON', async () => {
    mocks.listTenantSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.listGlobalSoftwareLibrary.mockResolvedValue({ items: [] })
    mocks.listScriptLibraryItems.mockResolvedValue({ items: [] })

    renderPage()

    await userEvent.click(screen.getByRole('tab', { name: 'JSON' }))
    const jsonPanel = screen.getByRole('tabpanel', { name: 'JSON' })
    const textarea = within(jsonPanel)
      .getAllByRole('textbox')
      .find((el) => el.tagName.toLowerCase() === 'textarea') as HTMLTextAreaElement

    fireEvent.change(textarea, { target: { value: '{"resources": [' } })

    await waitFor(() => {
      expect(screen.getByText(/JSON parse error/i)).toBeInTheDocument()
      expect(screen.getByRole('button', { name: /format json/i })).toBeInTheDocument()
      expect(screen.getByRole('button', { name: /revert to last valid/i })).toBeInTheDocument()
      expect(screen.getByRole('button', { name: /apply builder state/i })).toBeInTheDocument()
    })
  })
})
