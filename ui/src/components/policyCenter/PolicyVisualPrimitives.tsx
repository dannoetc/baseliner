import type { ReactNode } from 'react'
import { Card, Group, Paper, Stack, Text } from '@mantine/core'
import type { CardProps, PaperProps } from '@mantine/core'
import classes from '../../styles/policyCenterVisuals.module.css'

const join = (...parts: Array<string | undefined | false>) => parts.filter(Boolean).join(' ')

type PolicyCanvasProps = {
  children: ReactNode
}

export function PolicyCanvas({ children }: PolicyCanvasProps) {
  return (
    <Stack gap="md" className={classes.canvas}>
      {children}
    </Stack>
  )
}

type PolicyPanelProps = Omit<CardProps, 'title'> & {
  title?: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
}

export function PolicyPanel({
  title,
  subtitle,
  actions,
  children,
  className,
  ...cardProps
}: PolicyPanelProps) {
  return (
    <Card withBorder radius="lg" padding="md" className={join(classes.panel, className)} {...cardProps}>
      {title || subtitle || actions ? (
        <Group justify="space-between" align="flex-start" wrap="wrap" className={classes.panelHeader}>
          <Stack gap={2}>
            {title ? <Text component="div" fw={700} className={classes.panelTitle}>{title}</Text> : null}
            {subtitle ? <Text size="sm" className={classes.panelSubtitle}>{subtitle}</Text> : null}
          </Stack>
          {actions}
        </Group>
      ) : null}
      <div className={classes.panelBody}>{children}</div>
    </Card>
  )
}

type MetricTone = 'default' | 'warning' | 'critical' | 'success'

type PolicyMetricTileProps = Omit<PaperProps, 'children'> & {
  label: ReactNode
  value: ReactNode
  caption?: ReactNode
  tone?: MetricTone
}

const toneClass: Record<MetricTone, string | undefined> = {
  default: undefined,
  warning: classes.metricWarning,
  critical: classes.metricCritical,
  success: classes.metricSuccess,
}

export function PolicyMetricTile({
  label,
  value,
  caption,
  tone = 'default',
  className,
  ...paperProps
}: PolicyMetricTileProps) {
  return (
    <Paper
      withBorder
      radius="md"
      p="sm"
      className={join(classes.metricTile, toneClass[tone], className)}
      {...paperProps}
    >
      <Text size="xs" c="dimmed">{label}</Text>
      <Text fw={800} className={classes.metricValue}>{value}</Text>
      {caption ? <Text size="xs" c="dimmed">{caption}</Text> : null}
    </Paper>
  )
}

type PolicyActionStripProps = {
  label: ReactNode
  actions: ReactNode
}

export function PolicyActionStrip({ label, actions }: PolicyActionStripProps) {
  return (
    <Paper p="sm" className={classes.actionStrip}>
      <Group justify="space-between" align="center" wrap="wrap">
        <Text size="sm" fw={700}>{label}</Text>
        <Group gap="xs">{actions}</Group>
      </Group>
    </Paper>
  )
}
