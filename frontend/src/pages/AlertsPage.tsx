import { useCallback, useEffect, useMemo, useState } from 'react'

import { camerasApi, eventsApi, zonesApi } from '../api/endpoints'
import {
  EmptyState,
  ErrorBanner,
  EventStatusBadge,
  LoadingState,
  SeverityBadge,
} from '../components/ui'
import { useAuthStore } from '../store/authStore'
import type { Camera, EventStatus, IntrusionEvent, Severity, Zone } from '../types/api'
import { downloadBlob, extractErrorMessage, formatTimestamp } from '../utils/helpers'
import { speakOperation } from '../utils/voice'

export function AlertsPage() {
  const user = useAuthStore((s) => s.user)
  const canMutate = user?.role === 'admin' || user?.role === 'security_operator'

  const [events, setEvents] = useState<IntrusionEvent[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const pageSize = 15

  const [cameras, setCameras] = useState<Camera[]>([])
  const [zones, setZones] = useState<Zone[]>([])

  const [cameraId, setCameraId] = useState('')
  const [zoneId, setZoneId] = useState('')
  const [severity, setSeverity] = useState<Severity | ''>('')
  const [statusFilter, setStatusFilter] = useState<EventStatus | ''>('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')

  const [selectedEvent, setSelectedEvent] = useState<IntrusionEvent | null>(null)
  const [notesInput, setNotesInput] = useState('')
  const [updatingId, setUpdatingId] = useState<string | null>(null)
  const [exporting, setExporting] = useState(false)

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const buildFilterParams = useCallback(
    (includePaging = true) => ({
      camera_id: cameraId || undefined,
      zone_id: zoneId || undefined,
      severity: severity || undefined,
      status: statusFilter || undefined,
      start_date: startDate ? new Date(startDate).toISOString() : undefined,
      end_date: endDate ? new Date(endDate).toISOString() : undefined,
      ...(includePaging ? { page, page_size: pageSize } : {}),
    }),
    [cameraId, endDate, page, severity, startDate, statusFilter, zoneId],
  )

  const loadData = useCallback(async () => {
    setError(null)
    setLoading(true)
    try {
      const [evRes, camList, zoneList] = await Promise.all([
        eventsApi.list(buildFilterParams(true)),
        camerasApi.list(),
        zonesApi.list(),
      ])
      setEvents(evRes.items)
      setTotal(evRes.total)
      setCameras(camList)
      setZones(zoneList)
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load alerts'))
    } finally {
      setLoading(false)
    }
  }, [buildFilterParams])

  useEffect(() => {
    void loadData()
  }, [loadData])

  const cameraMap = useMemo(() => new Map(cameras.map((c) => [c.id, c.name])), [cameras])
  const zoneMap = useMemo(() => new Map(zones.map((z) => [z.id, z.name])), [zones])

  const handleStatusChange = async (
    eventId: string,
    nextStatus: EventStatus,
    notes?: string,
  ) => {
    setUpdatingId(eventId)
    setError(null)
    try {
      const updated = await eventsApi.update(eventId, {
        status: nextStatus,
        ...(notes !== undefined ? { notes } : {}),
      })
      speakOperation({
        en: `The alert has been marked as ${nextStatus.replace('_', ' ')}.`,
        hi: `अलर्ट का स्टेटस अपडेट कर दिया गया है।`,
      })
      setEvents((prev) => prev.map((ev) => (ev.id === eventId ? updated : ev)))
      if (selectedEvent?.id === eventId) {
        setSelectedEvent(updated)
      }
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to update event status'))
    } finally {
      setUpdatingId(null)
    }
  }

  const handleExportCsv = async () => {
    setExporting(true)
    setError(null)
    try {
      const blob = await eventsApi.exportCsv(buildFilterParams(false))
      downloadBlob(blob, 'sentrix_events.csv')
      speakOperation({
        en: 'Intrusion events have been exported to CSV.',
        hi: 'इंट्रूज़न इवेंट्स की सीएसवी रिपोर्ट डाउनलोड हो गई है।',
      })
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to export CSV'))
    } finally {
      setExporting(false)
    }
  }

  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  return (
    <div className="space-y-4">
      {error && <ErrorBanner message={error} onRetry={() => void loadData()} />}

      {/* Filter Bar */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
        <select
          value={cameraId}
          onChange={(e) => {
            setCameraId(e.target.value)
            setPage(1)
          }}
          className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-slate-100"
        >
          <option value="">All Cameras</option>
          {cameras.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>

        <select
          value={zoneId}
          onChange={(e) => {
            setZoneId(e.target.value)
            setPage(1)
          }}
          className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-slate-100"
        >
          <option value="">All Zones</option>
          {zones.map((z) => (
            <option key={z.id} value={z.id}>
              {z.name}
            </option>
          ))}
        </select>

        <select
          value={severity}
          onChange={(e) => {
            setSeverity(e.target.value as Severity | '')
            setPage(1)
          }}
          className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-slate-100"
        >
          <option value="">All Severities</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>

        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value as EventStatus | '')
            setPage(1)
          }}
          className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-slate-100"
        >
          <option value="">All Statuses</option>
          <option value="new">New</option>
          <option value="acknowledged">Acknowledged</option>
          <option value="resolved">Resolved</option>
          <option value="false_positive">False Positive</option>
        </select>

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

        <div className="flex gap-2">
          <input
            type="datetime-local"
            value={endDate}
            onChange={(e) => {
              setEndDate(e.target.value)
              setPage(1)
            }}
            aria-label="End date"
            className="flex-1 min-w-0 rounded-lg bg-slate-950 border border-slate-700 px-2.5 py-2 text-xs text-slate-100"
          />
          <button
            type="button"
            disabled={exporting}
            onClick={() => void handleExportCsv()}
            className="px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-200 border border-slate-700 whitespace-nowrap"
          >
            {exporting ? '...' : 'CSV'}
          </button>
        </div>
      </div>

      {/* Events Table */}
      {loading ? (
        <LoadingState label="Loading alerts..." />
      ) : events.length === 0 ? (
        <EmptyState
          title="No intrusion events match these filters"
          description="Adjust filters or wait for new detections."
        />
      ) : (
        <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/70 text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="px-4 py-3 font-medium">Detected</th>
                  <th className="px-4 py-3 font-medium">Camera / Zone</th>
                  <th className="px-4 py-3 font-medium">Severity</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="px-4 py-3 font-medium">Track / Conf</th>
                  <th className="px-4 py-3 font-medium">Snapshot</th>
                  {canMutate && <th className="px-4 py-3 font-medium text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {events.map((ev) => (
                  <tr key={ev.id} className="hover:bg-slate-800/40">
                    <td className="px-4 py-3 text-slate-300 whitespace-nowrap">
                      {formatTimestamp(ev.detected_at)}
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-100">
                        {cameraMap.get(ev.camera_id) || ev.camera_id.slice(0, 8)}
                      </div>
                      <div className="text-slate-400">
                        {ev.zone_id ? zoneMap.get(ev.zone_id) || ev.zone_id.slice(0, 8) : '—'}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <SeverityBadge severity={ev.severity} />
                    </td>
                    <td className="px-4 py-3">
                      <EventStatusBadge status={ev.status} />
                    </td>
                    <td className="px-4 py-3 text-slate-300">
                      #{ev.track_id} • {Math.round(ev.confidence * 100)}%
                    </td>
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedEvent(ev)
                          setNotesInput(ev.notes || '')
                        }}
                        className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-cyan-300 border border-slate-700"
                      >
                        Inspect
                      </button>
                    </td>
                    {canMutate && (
                      <td className="px-4 py-3 text-right space-x-1.5 whitespace-nowrap">
                        <button
                          type="button"
                          disabled={updatingId === ev.id}
                          onClick={() => void handleStatusChange(ev.id, 'acknowledged')}
                          className="px-2 py-1 rounded bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 border border-amber-500/30"
                        >
                          Ack
                        </button>
                        <button
                          type="button"
                          disabled={updatingId === ev.id}
                          onClick={() => void handleStatusChange(ev.id, 'resolved')}
                          className="px-2 py-1 rounded bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 border border-emerald-500/30"
                        >
                          Resolve
                        </button>
                        <button
                          type="button"
                          disabled={updatingId === ev.id}
                          onClick={() => void handleStatusChange(ev.id, 'false_positive')}
                          className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700"
                        >
                          False +
                        </button>
                      </td>
                    )}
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

      {/* Image Preview & Notes Modal */}
      {selectedEvent && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl max-w-2xl w-full p-5 space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <h3 className="text-base font-semibold text-slate-100">
                  {cameraMap.get(selectedEvent.camera_id) || 'Intrusion Snapshot'}
                </h3>
                <SeverityBadge severity={selectedEvent.severity} />
                <EventStatusBadge status={selectedEvent.status} />
              </div>
              <button
                type="button"
                onClick={() => setSelectedEvent(null)}
                className="text-xs text-slate-400 hover:text-slate-100 px-2 py-1"
              >
                Close
              </button>
            </div>

            {selectedEvent.annotated_url || selectedEvent.snapshot_url ? (
              <img
                src={selectedEvent.annotated_url || selectedEvent.snapshot_url || ''}
                alt="Intrusion evidence"
                className="w-full rounded-lg border border-slate-800 bg-slate-950 max-h-96 object-contain"
              />
            ) : (
              <div className="rounded-lg border border-dashed border-slate-700 bg-slate-950 py-10 text-center text-xs text-slate-500">
                Snapshot preview unavailable (key: {selectedEvent.annotated_key || selectedEvent.snapshot_key || 'none'})
              </div>
            )}

            <div className="grid grid-cols-2 gap-3 text-xs text-slate-300">
              <div>Detected: {formatTimestamp(selectedEvent.detected_at)}</div>
              <div>Track ID: #{selectedEvent.track_id} ({Math.round(selectedEvent.confidence * 100)}%)</div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">Operator Notes</label>
              <textarea
                rows={3}
                disabled={!canMutate}
                value={notesInput}
                onChange={(e) => setNotesInput(e.target.value)}
                placeholder="Add incident notes..."
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-slate-100 disabled:opacity-60"
              />
            </div>

            {canMutate && (
              <div className="flex flex-wrap justify-end gap-2">
                <button
                  type="button"
                  disabled={updatingId === selectedEvent.id}
                  onClick={() =>
                    void handleStatusChange(selectedEvent.id, 'false_positive', notesInput)
                  }
                  className="px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
                >
                  Mark False Positive
                </button>
                <button
                  type="button"
                  disabled={updatingId === selectedEvent.id}
                  onClick={() =>
                    void handleStatusChange(selectedEvent.id, 'acknowledged', notesInput)
                  }
                  className="px-3 py-1.5 rounded-lg text-xs font-medium bg-amber-600 hover:bg-amber-500 text-white"
                >
                  Acknowledge
                </button>
                <button
                  type="button"
                  disabled={updatingId === selectedEvent.id}
                  onClick={() =>
                    void handleStatusChange(selectedEvent.id, 'resolved', notesInput)
                  }
                  className="px-3 py-1.5 rounded-lg text-xs font-medium bg-emerald-600 hover:bg-emerald-500 text-white"
                >
                  Resolve
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
