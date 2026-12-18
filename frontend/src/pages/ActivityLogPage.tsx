import { useCallback, useEffect, useState } from 'react'

import { logsApi } from '../api/endpoints'
import { EmptyState, ErrorBanner, LoadingState } from '../components/ui'
import type { ActivityLog } from '../types/api'
import { downloadBlob, extractErrorMessage, formatTimestamp } from '../utils/helpers'
import { speakOperation } from '../utils/voice'

export function ActivityLogPage() {
  const [logs, setLogs] = useState<ActivityLog[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const pageSize = 25

  const [typeFilter, setTypeFilter] = useState('')
  const [search, setSearch] = useState('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadLogs = useCallback(async () => {
    setError(null)
    setLoading(true)
    try {
      const res = await logsApi.list({
        type: typeFilter.trim() || undefined,
        search: search.trim() || undefined,
        start_date: startDate ? new Date(startDate).toISOString() : undefined,
        end_date: endDate ? new Date(endDate).toISOString() : undefined,
        page,
        page_size: pageSize,
      })
      setLogs(res.items)
      setTotal(res.total)
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load activity logs'))
    } finally {
      setLoading(false)
    }
  }, [endDate, page, search, startDate, typeFilter])

  useEffect(() => {
    void loadLogs()
  }, [loadLogs])

  const handleExportCsv = async () => {
    setError(null)
    try {
      const allMatching = await logsApi.list({
        type: typeFilter.trim() || undefined,
        search: search.trim() || undefined,
        start_date: startDate ? new Date(startDate).toISOString() : undefined,
        end_date: endDate ? new Date(endDate).toISOString() : undefined,
        page: 1,
        page_size: 100,
      })
      const escapeCell = (val: string) => `"${val.replace(/"/g, '""')}"`
      const lines = [
        'id,created_at,type,actor_id,message,metadata',
        ...allMatching.items.map((row) =>
          [
            row.id,
            row.created_at,
            row.type,
            row.actor_id || '',
            row.message,
            row.metadata ? JSON.stringify(row.metadata) : '',
          ]
            .map((v) => escapeCell(String(v)))
            .join(','),
        ),
      ]
      downloadBlob(new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' }), 'activity_logs.csv')
      speakOperation({
        en: 'Activity audit logs have been exported to CSV.',
        hi: 'एक्टिविटी ऑडिट लॉग की सीएसवी रिपोर्ट एक्सपोर्ट हो गई है।',
      })
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to export activity logs'))
    }
  }

  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  return (
    <div className="space-y-4">
      {error && <ErrorBanner message={error} onRetry={() => void loadLogs()} />}

      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <input
          type="text"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value)
            setPage(1)
          }}
          placeholder="Search message..."
          className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-slate-100"
        />

        <input
          type="text"
          value={typeFilter}
          onChange={(e) => {
            setTypeFilter(e.target.value)
            setPage(1)
          }}
          placeholder="Type (e.g. intrusion.detected)"
          className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-slate-100"
        />

        <input
          type="datetime-local"
          value={startDate}
          onChange={(e) => {
            setStartDate(e.target.value)
            setPage(1)
          }}
          aria-label="Start date"
          className="rounded-lg bg-slate-950 border border-slate-700 px-2.5 py-2 text-xs text-slate-100"
        />

        <input
          type="datetime-local"
          value={endDate}
          onChange={(e) => {
            setEndDate(e.target.value)
            setPage(1)
          }}
          aria-label="End date"
          className="rounded-lg bg-slate-950 border border-slate-700 px-2.5 py-2 text-xs text-slate-100"
        />

        <button
          type="button"
          onClick={() => void handleExportCsv()}
          className="px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-200 border border-slate-700"
        >
          Export CSV
        </button>
      </div>

      {loading ? (
        <LoadingState label="Loading activity logs..." />
      ) : logs.length === 0 ? (
        <EmptyState title="No activity logs found" description="Try clearing date or search filters." />
      ) : (
        <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/70 text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="px-4 py-3 font-medium">Timestamp</th>
                  <th className="px-4 py-3 font-medium">Type</th>
                  <th className="px-4 py-3 font-medium">Message</th>
                  <th className="px-4 py-3 font-medium">Metadata</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {logs.map((log) => (
                  <tr key={log.id} className="hover:bg-slate-800/40">
                    <td className="px-4 py-3 text-slate-400 whitespace-nowrap">
                      {formatTimestamp(log.created_at)}
                    </td>
                    <td className="px-4 py-3">
                      <span className="px-2 py-0.5 rounded bg-slate-800 text-cyan-300 border border-slate-700 font-mono text-[11px]">
                        {log.type}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-slate-200">{log.message}</td>
                    <td className="px-4 py-3 text-slate-400 font-mono text-[11px] max-w-xs truncate">
                      {log.metadata ? JSON.stringify(log.metadata) : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="px-4 py-3 border-t border-slate-800 flex items-center justify-between text-xs text-slate-400">
            <span>
              Total: {total} • Page {page} of {totalPages}
            </span>
            <div className="space-x-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
                className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-slate-200"
              >
                Prev
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-slate-200"
              >
                Next
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
