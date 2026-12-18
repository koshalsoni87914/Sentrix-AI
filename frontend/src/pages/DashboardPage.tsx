import { PageStub } from '../components/PageStub'
import { useAlertStore } from '../store/alertStore'
import { useAuthStore } from '../store/authStore'

export function DashboardPage() {
  const user = useAuthStore((s) => s.user)
  const wsStatus = useAlertStore((s) => s.wsStatus)
  const recentAlerts = useAlertStore((s) => s.recentAlerts)

  return (
    <PageStub
      title="Security Dashboard"
      description="Live camera status summary, today's alert count, and recent intrusion events."
    >
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="rounded-lg bg-slate-950 border border-slate-800 p-4">
          <div className="text-xs text-slate-400">Active Operator</div>
          <div className="text-sm font-medium text-slate-100 mt-1 truncate">{user?.email}</div>
        </div>
        <div className="rounded-lg bg-slate-950 border border-slate-800 p-4">
          <div className="text-xs text-slate-400">Alert Stream</div>
          <div className="text-sm font-medium text-slate-100 mt-1 capitalize">{wsStatus}</div>
        </div>
        <div className="rounded-lg bg-slate-950 border border-slate-800 p-4">
          <div className="text-xs text-slate-400">Live Alerts Buffered</div>
          <div className="text-sm font-medium text-slate-100 mt-1">{recentAlerts.length}</div>
        </div>
      </div>
    </PageStub>
  )
}
