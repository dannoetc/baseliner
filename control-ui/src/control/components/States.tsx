import { Button, Center, Collapse, Group, Loader, Skeleton, Stack, Text, ThemeIcon, rem } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { IconAlertCircle, IconChevronDown, IconInbox, IconRefresh } from '@tabler/icons-react'
import type { ReactNode } from 'react'

function StateLayout({ title, message, icon }: { title: string; message: string; icon?: ReactNode }) {
  return (
    <Center
      style={{
        minHeight: 220,
        border: '1px dashed rgba(81,87,81,0.24)',
        borderRadius: rem(12),
        backgroundColor: 'var(--mantine-color-gray-0)',
      }}
    >
      <Stack align="center" gap={8}>
        {icon}
        <Text fw={600} c="gray.9">
          {title}
        </Text>
        <Text size="sm" c="gray.7">
          {message}
        </Text>
      </Stack>
    </Center>
  )
}

export function LoadingState({ message = 'Loading...' }: { message?: string }) {
  return (
    <StateLayout
      title="Loading"
      message={message}
      icon={
        <ThemeIcon radius="xl" size={30} variant="light" color="olive">
          <Loader size={15} />
        </ThemeIcon>
      }
    />
  )
}

interface ErrorStateProps {
  title?: string
  message?: string
  errorCode?: string
  details?: string
  onRetry?: () => void
  retryLabel?: string
}

export function ErrorState({
  title = 'Error',
  message = 'Something went wrong.',
  errorCode,
  details,
  onRetry,
  retryLabel = 'Retry',
}: ErrorStateProps) {
  const [detailsOpened, { toggle: toggleDetails }] = useDisclosure(false)

  return (
    <Center
      style={{
        minHeight: 220,
        border: '1px solid rgba(217,77,64,0.24)',
        borderRadius: rem(12),
        padding: rem(24),
        backgroundColor: 'var(--mantine-color-gray-0)',
      }}
    >
      <Stack align="center" gap="md" style={{ maxWidth: 480 }}>
        <ThemeIcon radius="xl" size={40} variant="light" color="red">
          <IconAlertCircle size={20} />
        </ThemeIcon>
        <Stack align="center" gap={4}>
          <Text fw={600} size="lg" c="gray.9">
            {title}
          </Text>
          <Text size="sm" c="gray.8" ta="center">
            {message}
          </Text>
          {errorCode ? (
            <Text size="xs" c="gray.7" ff="mono">
              Error code: {errorCode}
            </Text>
          ) : null}
        </Stack>
        <Group gap="sm">
          {onRetry ? (
            <Button size="sm" variant="light" color="red" leftSection={<IconRefresh size={14} />} onClick={onRetry}>
              {retryLabel}
            </Button>
          ) : null}
          {details ? (
            <Button
              size="sm"
              variant="subtle"
              color="gray"
              rightSection={
                <IconChevronDown
                  size={14}
                  style={{
                    transform: detailsOpened ? 'rotate(180deg)' : 'rotate(0deg)',
                    transition: 'transform 200ms ease',
                  }}
                />
              }
              onClick={toggleDetails}
            >
              {detailsOpened ? 'Hide' : 'Show'} details
            </Button>
          ) : null}
        </Group>
        {details ? (
          <Collapse in={detailsOpened} style={{ width: '100%' }}>
            <Text
              size="xs"
              ff="mono"
              c="gray.8"
              p="sm"
              style={{
                backgroundColor: 'var(--mantine-color-gray-1)',
                border: '1px solid var(--mantine-color-gray-3)',
                borderRadius: rem(8),
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
                maxHeight: 200,
                overflowY: 'auto',
              }}
            >
              {details}
            </Text>
          </Collapse>
        ) : null}
      </Stack>
    </Center>
  )
}

interface EmptyStateProps {
  title?: string
  message: string
  icon?: ReactNode
  action?: ReactNode
  isFiltered?: boolean
}

export function EmptyState({ title, message, icon, action, isFiltered = false }: EmptyStateProps) {
  const defaultIcon = isFiltered ? <IconInbox size={20} /> : <IconInbox size={20} />

  return (
    <Center
      style={{
        minHeight: 220,
        border: '1px dashed rgba(81,87,81,0.24)',
        borderRadius: rem(12),
        backgroundColor: 'var(--mantine-color-gray-0)',
      }}
    >
      <Stack align="center" gap="md">
        <ThemeIcon radius="xl" size={40} variant="light" color="gray">
          {icon ?? defaultIcon}
        </ThemeIcon>
        <Stack align="center" gap={4}>
          {title ? (
            <Text fw={600} size="lg" c="gray.9">
              {title}
            </Text>
          ) : null}
          <Text size="sm" c="gray.7" ta="center" style={{ maxWidth: 320 }}>
            {message}
          </Text>
        </Stack>
        {action}
      </Stack>
    </Center>
  )
}

interface TableSkeletonProps {
  rows?: number
  columns?: number
}

export function TableSkeleton({ rows = 5, columns = 4 }: TableSkeletonProps) {
  return (
    <Stack gap="xs">
      {/* Header row */}
      <Group gap="md" wrap="nowrap">
        {Array.from({ length: columns }).map((_, i) => (
          <Skeleton key={`header-${i}`} height={16} width={i === 0 ? '20%' : '15%'} />
        ))}
      </Group>
      {/* Data rows */}
      {Array.from({ length: rows }).map((_, rowIdx) => (
        <Group
          key={`row-${rowIdx}`}
          gap="md"
          wrap="nowrap"
          style={{
            padding: rem(12),
            borderRadius: rem(8),
            backgroundColor: rowIdx % 2 === 0 ? 'transparent' : 'var(--mantine-color-gray-1)',
          }}
        >
          {Array.from({ length: columns }).map((_, colIdx) => (
            <Skeleton key={`cell-${rowIdx}-${colIdx}`} height={14} width={colIdx === 0 ? '20%' : '15%'} />
          ))}
        </Group>
      ))}
    </Stack>
  )
}

interface CardSkeletonProps {
  count?: number
}

export function CardSkeleton({ count = 3 }: CardSkeletonProps) {
  return (
    <Stack gap="md">
      {Array.from({ length: count }).map((_, idx) => (
        <Stack
          key={`card-${idx}`}
          gap="sm"
          p="md"
          style={{
            border: '1px solid var(--mantine-color-gray-3)',
            borderRadius: rem(8),
          }}
        >
          <Group justify="space-between">
            <Skeleton height={20} width="40%" />
            <Skeleton height={18} width={60} radius="xl" />
          </Group>
          <Skeleton height={14} width="80%" />
          <Skeleton height={14} width="60%" />
        </Stack>
      ))}
    </Stack>
  )
}
