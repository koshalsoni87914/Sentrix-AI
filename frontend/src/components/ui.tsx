import type { EventStatus, Severity } from '../types/api'

const SEVERITY_CLASSES: Record<Severity, string> = {
  low: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  medium: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  high: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
}

const EVENT_STATUS_CLASSES: Record<EventStatus, string> = {
  new: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  acknowledged: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  resolved: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  false_positive: 'bg-slate-700/60 text-slate-300 border-slate-600',
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-semibold uppercase tracking-wide border ${SEVERITY_CLASSES[severity]}`}
    >
      {severity}
    </span>
  )
}

export function EventStatusBadge({ status }: { status: EventStatus }) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium uppercase tracking-wide border ${EVENT_STATUS_CLASSES[status]}`}
    >
      {status.replace('_', ' ')}
    </span>
  )
}

export function CameraStatusBadge({ status }: { status: string }) {
  const isOnline = status.toLowerCase() === 'online'
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium border ${
        isOnline
          ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
          : 'bg-slate-800 text-slate-400 border-slate-700'
      }`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${isOnline ? 'bg-emerald-400' : 'bg-slate-500'}`} />
      {isOnline ? 'Online' : 'Offline'}
    </span>
  )
}

export function LoadingState({ label = 'Loading...' }: { label?: string }) {
  return (
    <div className="flex items-center justify-center py-12 text-sm text-slate-400 gap-3">
      <span className="h-4 w-4 rounded-full border-2 border-cyan-400 border-t-transparent animate-spin" />
      <span>{label}</span>
    </div>
  )
}

export function ErrorBanner({
  message,
  onRetry,
}: {
  message: string
  onRetry?: () => void
}) {
  return (
    <div className="rounded-lg bg-rose-500/10 border border-rose-500/30 px-4 py-3 text-sm text-rose-300 flex items-center justify-between gap-3">
      <span>{message}</span>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="px-2.5 py-1 rounded bg-rose-500/20 hover:bg-rose-500/30 text-xs font-medium text-rose-100"
        >
          Retry
        </button>
      )}
    </div>
  )
}

export function EmptyState({
  title,
  description,
}: {
  title: string
  description?: string
}) {
  return (
    <div className="rounded-xl border border-dashed border-slate-800 bg-slate-900/40 py-10 px-6 text-center">
      <p className="text-sm font-medium text-slate-300">{title}</p>
      {description && <p className="text-xs text-slate-500 mt-1">{description}</p>}
    </div>
  )
}
