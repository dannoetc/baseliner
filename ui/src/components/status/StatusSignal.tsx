import { Group, Stack, Text, ThemeIcon, Tooltip } from '@mantine/core'
import {
  IconAlertTriangle,
  IconCircleCheck,
  IconChecklist,
  IconClock,
  IconDeviceDesktop,
  IconHelpCircle,
  IconHeartbeat,
  IconX,
} from '@tabler/icons-react'
import classes from './StatusSignal.module.css'
import type { StatusSignalMeta } from '../../lib/statusSignals'
import { signalToneColor } from '../../lib/statusSignals'

type Props = {
  meta: StatusSignalMeta
  mode?: 'icon' | 'compact' | 'inline'
  withTooltip?: boolean
}

function iconFor(meta: StatusSignalMeta) {
  if (meta.icon === 'check') return <IconCircleCheck size={12} stroke={2.4} />
  if (meta.icon === 'checklist') return <IconChecklist size={12} stroke={2.2} />
  if (meta.icon === 'heartbeat') return <IconHeartbeat size={12} stroke={2.2} />
  if (meta.icon === 'warning') return <IconAlertTriangle size={12} stroke={2.2} />
  if (meta.icon === 'error') return <IconX size={12} stroke={2.6} />
  if (meta.icon === 'clock') return <IconClock size={12} stroke={2.2} />
  if (meta.icon === 'offline') return <IconDeviceDesktop size={12} stroke={2.2} />
  return <IconHelpCircle size={12} stroke={2.2} />
}

export function StatusCount({
  count,
  tone,
  label,
}: {
  count: number
  tone: StatusSignalMeta['tone']
  label: string
}) {
  return (
    <Group gap={6} wrap="nowrap">
      <span
        className={classes.countDot}
        style={{ background: `var(--mantine-color-${signalToneColor(tone)}-5)` }}
        aria-hidden="true"
      />
      <Text className={classes.countText}>
        {count} {label}
      </Text>
    </Group>
  )
}

export default function StatusSignal({
  meta,
  mode = 'inline',
  withTooltip = mode === 'icon',
}: Props) {
  const content =
    mode === 'icon' ? (
      <ThemeIcon size="sm" radius="xl" variant="light" color={signalToneColor(meta.tone)} className={classes.iconOnly}>
        {iconFor(meta)}
      </ThemeIcon>
    ) : mode === 'compact' ? (
      <Group gap={6} wrap="nowrap" className={classes.compact}>
        <ThemeIcon size="sm" radius="xl" variant="light" color={signalToneColor(meta.tone)}>
          {iconFor(meta)}
        </ThemeIcon>
        <Text className={classes.label}>{meta.label}</Text>
      </Group>
    ) : (
      <Group gap={8} wrap="nowrap" align="flex-start" className={classes.inline}>
        <ThemeIcon size="sm" radius="xl" variant="light" color={signalToneColor(meta.tone)}>
          {iconFor(meta)}
        </ThemeIcon>
        <Stack gap={2} className={classes.root}>
          <Text className={classes.label}>{meta.label}</Text>
          {meta.detail ? <Text className={classes.detail}>{meta.detail}</Text> : null}
        </Stack>
      </Group>
    )

  if (!withTooltip) return content

  return (
    <Tooltip label={`${meta.label}. ${meta.detail}`.trim()} withArrow>
      <span>{content}</span>
    </Tooltip>
  )
}
