import { useMemo, useState } from 'react'
import { Accordion, Autocomplete, Button, Checkbox, Group, NumberInput, Select, Stack, Switch, Text, TextInput } from '@mantine/core'
import type { LogLevel } from '../api/logs'

export type LogFilterValues = {
  start_ts: string
  end_ts: string
  levels: LogLevel[]
  run_id: string
  run_item_id: string
  device_id: string
  correlation_id: string
  q: string
  limit: number
  live: boolean
}

export type LogFiltersProps = {
  value: LogFilterValues
  onChange: (next: LogFilterValues) => void
  activePreset?: string
  presetOptions?: string[]
  onApplyPreset?: (preset: string) => void
  onSavePreset?: (name: string) => void
  runIdOptions?: string[]
  deviceIdOptions?: string[]
  disabled?: boolean
}

const LEVELS: LogLevel[] = ['debug', 'info', 'warning', 'error']
const RANGE_PRESETS = [
  { value: 'custom', label: 'Custom range' },
  { value: '15m', label: 'Last 15 minutes' },
  { value: '1h', label: 'Last hour' },
  { value: '24h', label: 'Last 24 hours' },
  { value: '7d', label: 'Last 7 days' },
]

function toDatetimeLocal(value: Date) {
  const tzOffsetMs = value.getTimezoneOffset() * 60_000
  return new Date(value.getTime() - tzOffsetMs).toISOString().slice(0, 16)
}

function inferRangePreset(startTs: string, endTs: string) {
  if (!startTs || !endTs) return 'custom'
  const start = new Date(startTs).getTime()
  const end = new Date(endTs).getTime()
  if (!Number.isFinite(start) || !Number.isFinite(end)) return 'custom'
  const windowMs = end - start
  const now = Date.now()
  const nearNow = Math.abs(now - end) < 2 * 60_000
  if (!nearNow) return 'custom'
  if (Math.abs(windowMs - 15 * 60_000) < 2 * 60_000) return '15m'
  if (Math.abs(windowMs - 60 * 60_000) < 2 * 60_000) return '1h'
  if (Math.abs(windowMs - 24 * 60 * 60_000) < 2 * 60_000) return '24h'
  if (Math.abs(windowMs - 7 * 24 * 60 * 60_000) < 2 * 60_000) return '7d'
  return 'custom'
}

export default function LogFilters({
  value,
  onChange,
  activePreset,
  presetOptions = [],
  onApplyPreset,
  onSavePreset,
  runIdOptions = [],
  deviceIdOptions = [],
  disabled,
}: LogFiltersProps) {
  const update = (patch: Partial<LogFilterValues>) => onChange({ ...value, ...patch })
  const [newPresetName, setNewPresetName] = useState('')

  const rangePreset = useMemo(() => inferRangePreset(value.start_ts, value.end_ts), [value.start_ts, value.end_ts])

  const handleRangePresetChange = (next: string | null) => {
    if (!next || next === 'custom') return
    const now = new Date()
    const start = new Date(now)
    if (next === '15m') start.setMinutes(now.getMinutes() - 15)
    if (next === '1h') start.setHours(now.getHours() - 1)
    if (next === '24h') start.setHours(now.getHours() - 24)
    if (next === '7d') start.setDate(now.getDate() - 7)
    update({ start_ts: toDatetimeLocal(start), end_ts: toDatetimeLocal(now) })
  }

  return (
    <Stack gap="sm">
      <Group grow align="flex-end">
        <Select
          label="Time range preset"
          data={RANGE_PRESETS}
          value={rangePreset}
          onChange={handleRangePresetChange}
          disabled={disabled}
        />
        <TextInput
          label="Search"
          value={value.q}
          onChange={(e) => update({ q: e.currentTarget.value })}
          placeholder="Search message/data"
          disabled={disabled}
        />
        <Autocomplete
          label="Device"
          value={value.device_id}
          data={deviceIdOptions}
          onChange={(val) => update({ device_id: val })}
          placeholder="device_id"
          disabled={disabled}
        />
      </Group>

      <Group grow align="flex-end">
        <Stack gap={4}>
          <Text fz={12} fw={600} c="dimmed">
            Level / status
          </Text>
          <Checkbox.Group
            value={value.levels}
            onChange={(levels) => update({ levels: levels as LogLevel[] })}
            disabled={disabled}
          >
            <Group gap="xs">
              {LEVELS.map((lvl) => (
                <Checkbox key={lvl} value={lvl} label={lvl} />
              ))}
            </Group>
          </Checkbox.Group>
        </Stack>
        <Select
          label="Saved preset"
          data={presetOptions.map((preset) => ({ value: preset, label: preset }))}
          value={activePreset ?? null}
          onChange={(preset) => preset && onApplyPreset?.(preset)}
          placeholder="Choose a preset"
          clearable
          disabled={disabled || !presetOptions.length}
        />
        <TextInput
          label="Save current as"
          value={newPresetName}
          onChange={(e) => setNewPresetName(e.currentTarget.value)}
          placeholder="Preset name"
          disabled={disabled}
        />
        <Button
          variant="light"
          onClick={() => {
            const trimmed = newPresetName.trim()
            if (!trimmed) return
            onSavePreset?.(trimmed)
            setNewPresetName('')
          }}
          disabled={disabled || !newPresetName.trim()}
        >
          Save preset
        </Button>
      </Group>

      <Group grow align="flex-end">
        <TextInput
          label="Start time"
          type="datetime-local"
          value={value.start_ts}
          onChange={(e) => update({ start_ts: e.currentTarget.value })}
          disabled={disabled}
        />
        <TextInput
          label="End time"
          type="datetime-local"
          value={value.end_ts}
          onChange={(e) => update({ end_ts: e.currentTarget.value })}
          disabled={disabled}
        />
        <NumberInput
          label="Limit"
          value={value.limit}
          min={1}
          max={500}
          clampBehavior="strict"
          onChange={(v) => update({ limit: Number(v) || 100 })}
          disabled={disabled}
        />
        <Switch
          label="Live tail"
          checked={value.live}
          onChange={(e) => update({ live: e.currentTarget.checked })}
          disabled={disabled}
        />
      </Group>

      <Accordion variant="contained">
        <Accordion.Item value="advanced">
          <Accordion.Control>Advanced filters</Accordion.Control>
          <Accordion.Panel>
            <Stack gap="sm">
              <Group grow>
                <Autocomplete
                  label="Run ID"
                  value={value.run_id}
                  data={runIdOptions}
                  onChange={(val) => update({ run_id: val })}
                  placeholder="run_id"
                  disabled={disabled}
                />
                <Autocomplete
                  label="Run Item ID"
                  value={value.run_item_id}
                  data={[]}
                  onChange={(val) => update({ run_item_id: val })}
                  placeholder="run_item_id"
                  disabled={disabled}
                />
                <TextInput
                  label="Correlation ID"
                  value={value.correlation_id}
                  onChange={(e) => update({ correlation_id: e.currentTarget.value })}
                  disabled={disabled}
                />
              </Group>
            </Stack>
          </Accordion.Panel>
        </Accordion.Item>
      </Accordion>
    </Stack>
  )
}
