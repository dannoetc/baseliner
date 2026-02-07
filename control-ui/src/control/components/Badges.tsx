import { Badge } from '@mantine/core'
import type { FeedChannel, HealthStatus, SupportTier, SyncStatus } from '../lib/api'

export function HealthBadge({ status }: { status: HealthStatus }) {
  const color = status === 'healthy' ? 'green' : status === 'degraded' ? 'orange' : 'red'
  return (
    <Badge color={color} variant="light">
      {status}
    </Badge>
  )
}

export function SyncBadge({ status }: { status: SyncStatus }) {
  const color = status === 'synced' ? 'green' : status === 'pending' ? 'orange' : 'red'
  const label =
    status === 'synced' ? 'OK' : status === 'failed' ? 'Failed' : status === 'frozen' ? 'Frozen' : 'Pending'
  return (
    <Badge color={status === 'frozen' ? 'gray' : color} variant="light">
      {label}
    </Badge>
  )
}

export function ChannelBadge({ channel }: { channel: FeedChannel }) {
  return (
    <Badge color={channel === 'stable' ? 'blue' : 'violet'} variant="light">
      {channel}
    </Badge>
  )
}

export function SupportTierBadge({ tier }: { tier: SupportTier }) {
  const color = tier === 'supported' ? 'green' : tier === 'community' ? 'orange' : 'gray'
  return (
    <Badge color={color} variant="light">
      {tier}
    </Badge>
  )
}
