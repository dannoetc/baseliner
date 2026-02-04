import { afterEach, describe, expect, test, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'
import { useState } from 'react'
import LogFilters, { LogFilterValues } from '../../../components/LogFilters'

const baseValues: LogFilterValues = {
  start_ts: '',
  end_ts: '',
  levels: [],
  run_id: '',
  run_item_id: '',
  device_id: '',
  correlation_id: '',
  q: '',
  limit: 100,
  live: false
}

describe('LogFilters', () => {
  afterEach(() => cleanup())

  test('updates search value', async () => {
    const onChange = vi.fn()
    function Wrapper() {
      const [values, setValues] = useState(baseValues)
      return (
        <LogFilters
          value={values}
          onChange={(next) => {
            setValues(next)
            onChange(next)
          }}
        />
      )
    }
    render(
      <MantineProvider>
        <Wrapper />
      </MantineProvider>
    )

    const searchInput = screen.getByLabelText('Search')
    await userEvent.type(searchInput, 'error')

    expect(onChange).toHaveBeenCalled()
    const lastCall = onChange.mock.calls.at(-1)?.[0]
    expect(lastCall?.q).toBe('error')
  })
})
