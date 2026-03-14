export type StatusSignalTone = 'neutral' | 'success' | 'warning' | 'danger' | 'info'
export type StatusSignalKind = 'lifecycle' | 'run' | 'health' | 'compliance'
export type StatusSignalIcon =
  | 'check'
  | 'checklist'
  | 'heartbeat'
  | 'warning'
  | 'error'
  | 'clock'
  | 'offline'
  | 'unknown'

export type StatusSignalMeta = {
  kind: StatusSignalKind
  label: string
  detail: string
  tone: StatusSignalTone
  icon: StatusSignalIcon
}

export type DeviceStatusShape = {
  status?: string | null
  last_run?: { status?: string | null } | null
  health?: { status?: string | null; offline?: boolean } | string | null
}

export function statusLabel(value?: string | null): string {
  const raw = String(value ?? '').trim()
  if (!raw) return 'UNKNOWN'
  return raw.replace(/_/g, ' ').toUpperCase()
}

export function healthSignalMeta(value: any): StatusSignalMeta {
  const raw = String(value?.status ?? value ?? 'unknown').toLowerCase()
  if (raw === 'ok') {
    return {
      kind: 'health',
      label: 'Healthy',
      tone: 'success',
      icon: 'heartbeat',
      detail: 'Endpoint health checks are passing.',
    }
  }
  if (raw === 'warn') {
    return {
      kind: 'health',
      label: 'Degraded',
      tone: 'warning',
      icon: 'warning',
      detail: 'Endpoint is reporting warnings that need attention.',
    }
  }
  if (raw === 'offline') {
    return {
      kind: 'health',
      label: 'Offline',
      tone: 'neutral',
      icon: 'offline',
      detail: 'Endpoint is offline or has not checked in recently.',
    }
  }
  return {
    kind: 'health',
    label: 'Unknown',
    tone: 'neutral',
    icon: 'unknown',
    detail: 'No recent health signal has been reported.',
  }
}

export function runSignalMeta(status?: string | null): StatusSignalMeta {
  const normalized = String(status ?? '').toLowerCase()
  if (normalized === 'succeeded') {
    return {
      kind: 'run',
      label: 'Run passed',
      tone: 'success',
      icon: 'checklist',
      detail: 'Latest policy run completed successfully.',
    }
  }
  if (normalized === 'failed') {
    return {
      kind: 'run',
      label: 'Run failed',
      tone: 'danger',
      icon: 'error',
      detail: 'Latest run failed and requires investigation.',
    }
  }
  if (normalized === 'running' || normalized === 'leased') {
    return {
      kind: 'run',
      label: 'Running',
      tone: 'info',
      icon: 'clock',
      detail: 'A run or command is currently executing.',
    }
  }
  if (normalized === 'pending') {
    return {
      kind: 'run',
      label: 'Pending',
      tone: 'neutral',
      icon: 'clock',
      detail: 'A run is queued and waiting for execution.',
    }
  }
  return {
    kind: 'run',
    label: 'No run',
    tone: 'neutral',
    icon: 'unknown',
    detail: 'No recent run status is available.',
  }
}

export function lifecycleSignalMeta(status?: string | null): StatusSignalMeta {
  const normalized = String(status ?? '').toLowerCase()
  if (normalized === 'active') {
    return {
      kind: 'lifecycle',
      label: 'Active',
      tone: 'success',
      icon: 'check',
      detail: 'Endpoint is enrolled and active.',
    }
  }
  if (normalized === 'deleted') {
    return {
      kind: 'lifecycle',
      label: 'Deleted',
      tone: 'neutral',
      icon: 'offline',
      detail: 'Endpoint is soft-deleted.',
    }
  }
  return {
    kind: 'lifecycle',
    label: statusLabel(status),
    tone: 'neutral',
    icon: 'unknown',
    detail: 'Lifecycle state is not a standard active/deleted state.',
  }
}

export function complianceSignalMeta(device: DeviceStatusShape): StatusSignalMeta {
  const lifecycle = String(device.status ?? '').toLowerCase()
  const run = String(device.last_run?.status ?? '').toLowerCase()
  const health = String((device.health as any)?.status ?? device.health ?? '').toLowerCase()
  if (lifecycle === 'deleted' || health === 'offline') {
    return {
      kind: 'compliance',
      label: 'Offline',
      tone: 'neutral',
      icon: 'offline',
      detail: 'Endpoint is offline or removed from active coverage.',
    }
  }
  if (run === 'failed') {
    return {
      kind: 'compliance',
      label: 'Failing',
      tone: 'danger',
      icon: 'error',
      detail: 'Latest run failed and endpoint is outside baseline.',
    }
  }
  if (health === 'warn') {
    return {
      kind: 'compliance',
      label: 'At risk',
      tone: 'warning',
      icon: 'warning',
      detail: 'Health telemetry indicates warnings or stale conditions.',
    }
  }
  if (run === 'running' || run === 'leased' || run === 'pending') {
    return {
      kind: 'compliance',
      label: 'In progress',
      tone: 'info',
      icon: 'clock',
      detail: 'Endpoint is actively processing a queued run or command.',
    }
  }
  if (lifecycle === 'active' && run === 'succeeded' && health === 'ok') {
    return {
      kind: 'compliance',
      label: 'Compliant',
      tone: 'success',
      icon: 'check',
      detail: 'Endpoint is within the expected baseline.',
    }
  }
  return {
    kind: 'compliance',
    label: 'Unknown',
    tone: 'neutral',
    icon: 'unknown',
    detail: 'Insufficient telemetry to determine compliance posture.',
  }
}

export function signalToneColor(tone: StatusSignalTone): 'olive' | 'yellow' | 'red' | 'gray' | 'blue' {
  if (tone === 'success') return 'olive'
  if (tone === 'warning') return 'yellow'
  if (tone === 'danger') return 'red'
  if (tone === 'info') return 'blue'
  return 'gray'
}
