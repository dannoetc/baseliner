import { Autocomplete, Checkbox, Group, NumberInput, Stack, Switch, Text, TextInput } from '@mantine/core'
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
  runIdOptions?: string[]
  deviceIdOptions?: string[]
  disabled?: boolean
}

const LEVELS: LogLevel[] = ['debug', 'info', 'warning', 'error']

export default function LogFilters({ value, onChange, runIdOptions = [], deviceIdOptions = [], disabled }: LogFiltersProps) {
  const update = (patch: Partial<LogFilterValues>) => onChange({ ...value, ...patch })

  return (
    <Stack gap="sm">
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
        <Autocomplete
          label="Device ID"
          value={value.device_id}
          data={deviceIdOptions}
          onChange={(val) => update({ device_id: val })}
          placeholder="device_id"
          disabled={disabled}
        />
        <TextInput
          label="Correlation ID"
          value={value.correlation_id}
          onChange={(e) => update({ correlation_id: e.currentTarget.value })}
          disabled={disabled}
        />
      </Group>

      <Group grow align="flex-end">
        <TextInput
          label="Search"
          value={value.q}
          onChange={(e) => update({ q: e.currentTarget.value })}
          placeholder="Search message/data"
          disabled={disabled}
        />
        <Stack gap={4}>
          <Text fz={12} fw={600} c="dimmed">
            Levels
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
      </Group>
    </Stack>
  )
}
