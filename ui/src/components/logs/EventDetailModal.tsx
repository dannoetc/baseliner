import type { ReactNode } from 'react'
import { Button, Card, Group, Modal, ScrollArea, Stack, Text } from '@mantine/core'
import classes from './EventDetailModal.module.css'
import modalClasses from '../../styles/modalChrome.module.css'

type Props = {
  opened: boolean
  onClose: () => void
  title: string
  headline: string
  meta: string
  payload: unknown
  payloadLabel?: string
  headerRight?: ReactNode
  onCopyJson?: () => void
  copyLabel?: string
}

function prettyJson(value: unknown) {
  try {
    return JSON.stringify(value ?? {}, null, 2)
  } catch {
    return String(value)
  }
}

export default function EventDetailModal({
  opened,
  onClose,
  title,
  headline,
  meta,
  payload,
  payloadLabel = 'Structured payload',
  headerRight,
  onCopyJson,
  copyLabel = 'Copy JSON',
}: Props) {
  const payloadText = prettyJson(payload)
  const hasPayload = payloadText !== '{}'

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={title}
      size="lg"
      padding="lg"
      centered
      classNames={{ body: modalClasses.modalBody }}
    >
      <Stack className={`${modalClasses.shell} ${classes.shell}`}>
        <Card withBorder radius="md" className={`${modalClasses.headerCard} ${classes.headerCard}`}>
          <Group justify="space-between" align="flex-start" wrap="nowrap">
            <Stack gap={4}>
              <Text className={classes.headline}>{headline}</Text>
              <Text className={modalClasses.headerMeta}>{meta}</Text>
            </Stack>
            {headerRight}
          </Group>
        </Card>

        <Card withBorder radius="md" className={`${modalClasses.sectionCard} ${classes.sectionCard}`}>
          <Group justify="space-between" mb="xs">
            <Text className={modalClasses.sectionTitle}>{payloadLabel}</Text>
            {onCopyJson ? (
              <Button size="compact-xs" variant="light" onClick={onCopyJson}>
                {copyLabel}
              </Button>
            ) : null}
          </Group>

          {hasPayload ? (
            <ScrollArea h={320} className={`${modalClasses.codeViewport} ${classes.payloadViewport}`}>
              <pre className={`${modalClasses.codeBlock} ${classes.codeBlock}`}>{payloadText}</pre>
            </ScrollArea>
          ) : (
            <Text className={classes.empty}>No structured payload was recorded for this event.</Text>
          )}
        </Card>
      </Stack>
    </Modal>
  )
}
