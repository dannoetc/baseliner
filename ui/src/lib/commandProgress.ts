import type { DeviceCommandEventRecord, DeviceCommandRecord } from './adminApi'

export type CommandPhaseKey =
  | 'queued'
  | 'lease'
  | 'prepare'
  | 'execute'
  | 'collect'
  | 'complete'

export type CommandPhaseState = 'complete' | 'active' | 'upcoming' | 'failed'

export type CommandPhaseStep = {
  key: CommandPhaseKey
  label: string
  state: CommandPhaseState
}

const TERMINAL_STATUSES = new Set(['succeeded', 'failed', 'canceled', 'expired'])
const ACTIVE_STATUSES = new Set(['pending', 'leased', 'running', 'in_progress'])

const PHASE_LABELS: Record<CommandPhaseKey, string> = {
  queued: 'Queued',
  lease: 'Claimed',
  prepare: 'Prepare',
  execute: 'Execute',
  collect: 'Collect',
  complete: 'Complete',
}

const PHASE_RANK: Record<CommandPhaseKey, number> = {
  queued: 0,
  lease: 1,
  prepare: 2,
  execute: 3,
  collect: 4,
  complete: 5,
}

export function normalizeCommandPhase(rawPhase?: string | null): CommandPhaseKey {
  const phase = String(rawPhase ?? '').trim().toLowerCase()
  if (!phase || phase === 'enqueue' || phase === 'queued') return 'queued'
  if (phase === 'lease') return 'lease'
  if (phase === 'prepare') return 'prepare'
  if (phase === 'execute') return 'execute'
  if (phase === 'collect' || phase === 'scan' || phase === 'report') return 'collect'
  if (phase === 'upload' || phase === 'transport' || phase === 'watchdog' || phase === 'complete') {
    return 'complete'
  }
  return 'execute'
}

export function commandPhaseLabel(phase: CommandPhaseKey): string {
  return PHASE_LABELS[phase]
}

export function commandPhaseSteps(command: DeviceCommandRecord | null): CommandPhaseKey[] {
  if (!command) return ['queued', 'lease', 'prepare', 'execute', 'collect', 'complete']
  const op = String(command.payload?.op ?? '').trim().toLowerCase()
  if (command.type === 'trigger_run' || command.type === 'force_full_sweep') {
    return ['queued', 'lease', 'execute', 'complete']
  }
  if (command.type === 'one_off' && (op === 'collect_diagnostics' || op === 'preflight_summary')) {
    return ['queued', 'lease', 'prepare', 'collect', 'complete']
  }
  return ['queued', 'lease', 'prepare', 'execute', 'collect', 'complete']
}

function currentCommandPhase(
  command: DeviceCommandRecord | null,
  events: DeviceCommandEventRecord[],
): CommandPhaseKey {
  if (!command) return 'queued'
  const status = String(command.status ?? '').toLowerCase()
  const latestEvent = events.at(-1)
  if (status === 'failed' && latestEvent) return normalizeCommandPhase(latestEvent.phase)
  if (TERMINAL_STATUSES.has(status)) return 'complete'
  if (latestEvent) return normalizeCommandPhase(latestEvent.phase)
  if (status === 'pending') return 'queued'
  if (ACTIVE_STATUSES.has(status)) return 'lease'
  return 'queued'
}

export function buildCommandPhaseSteps(
  command: DeviceCommandRecord | null,
  events: DeviceCommandEventRecord[],
): CommandPhaseStep[] {
  const steps = commandPhaseSteps(command)
  const current = currentCommandPhase(command, events)
  const currentRank = PHASE_RANK[current]
  const failed = String(command?.status ?? '').toLowerCase() === 'failed'

  return steps.map((step) => {
    const rank = PHASE_RANK[step]
    if (failed && step === current) {
      return { key: step, label: commandPhaseLabel(step), state: 'failed' }
    }
    if (rank < currentRank) {
      return { key: step, label: commandPhaseLabel(step), state: 'complete' }
    }
    if (rank === currentRank) {
      return {
        key: step,
        label: commandPhaseLabel(step),
        state: TERMINAL_STATUSES.has(String(command?.status ?? '').toLowerCase())
          ? 'complete'
          : 'active',
      }
    }
    return { key: step, label: commandPhaseLabel(step), state: 'upcoming' }
  })
}

export function currentPhaseSummary(
  command: DeviceCommandRecord | null,
  events: DeviceCommandEventRecord[],
): string {
  const phase = currentCommandPhase(command, events)
  return commandPhaseLabel(phase)
}
