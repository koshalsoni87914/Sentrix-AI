import { useCallback, useEffect, useRef, useState } from 'react'

import { camerasApi, eventsApi } from '../api/endpoints'
import { LiveCameraStream } from '../components/LiveCameraStream'
import {
  EmptyState,
  ErrorBanner,
  EventStatusBadge,
  LoadingState,
  SeverityBadge,
} from '../components/ui'
import { useAlertStore } from '../store/alertStore'
import type { Camera, LiveAlertPayload } from '../types/api'
import { extractErrorMessage, formatTimestamp, playAlertTone } from '../utils/helpers'
import { speakOperation } from '../utils/voice'

export function LiveViewPage() {
  const recentAlerts = useAlertStore((s) => s.recentAlerts)

  const [cameras, setCameras] = useState<Camera[]>([])
  const [focusedCameraId, setFocusedCameraId] = useState<string | null>(null)
  const [soundEnabled, setSoundEnabled] = useState(true)
  const [toastAlert, setToastAlert] = useState<LiveAlertPayload['event'] | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [ackingId, setAckingId] = useState<string | null>(null)

  const lastSeenAlertIdRef = useRef<string | null>(recentAlerts[0]?.id ?? null)

  const loadCameras = useCallback(async () => {
    setError(null)
    try {
      const list = await camerasApi.list()
      setCameras(list)
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load cameras'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadCameras()
    const interval = window.setInterval(() => {
      void loadCameras()
    }, 5000)
    return () => window.clearInterval(interval)
  }, [loadCameras])

  // Toast + audio chime on newly arriving WebSocket alerts
  useEffect(() => {
    const newest = recentAlerts[0]
    if (!newest || newest.id === lastSeenAlertIdRef.current) return
    lastSeenAlertIdRef.current = newest.id
    setToastAlert(newest)
    if (soundEnabled) {
      playAlertTone()
    }
    const timeout = window.setTimeout(() => setToastAlert(null), 6000)
    return () => window.clearTimeout(timeout)
  }, [recentAlerts, soundEnabled])

  const handleQuickAck = async (eventId: string) => {
    setAckingId(eventId)
    try {
      await eventsApi.update(eventId, { status: 'acknowledged' })
      speakOperation({
        en: 'Live alert acknowledged.',
        hi: 'लाइव अलर्ट एकनॉलेज कर दिया गया है।',
      })
      useAlertStore.setState((state) => ({
        recentAlerts: state.recentAlerts.map((a) =>
          a.id === eventId ? { ...a, status: 'acknowledged' } : a,
        ),
      }))
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to acknowledge alert'))
    } finally {
      setAckingId(null)
    }
  }

  const displayedCameras = focusedCameraId
    ? cameras.filter((c) => c.id === focusedCameraId)
    : cameras

  if (loading) {
    return <LoadingState label="Loading live camera streams..." />
  }

  return (
    <div className="space-y-4">
      {error && <ErrorBanner message={error} onRetry={() => void loadCameras()} />}

      {/* Visual Alert Toast */}
      {toastAlert && (
        <div className="rounded-xl bg-rose-950/90 border border-rose-500/50 px-4 py-3 flex items-center justify-between gap-3 shadow-lg">
          <div className="flex items-center gap-3 min-w-0">
            <SeverityBadge severity={toastAlert.severity} />
            <div className="text-xs sm:text-sm text-rose-100 truncate">
              Intrusion detected on <strong>{toastAlert.camera_name}</strong> ({toastAlert.zone_name}) • Track #{toastAlert.track_id}
            </div>
          </div>
          <button
            type="button"
            onClick={() => setToastAlert(null)}
            className="text-xs text-rose-300 hover:text-white"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setFocusedCameraId(null)}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium border ${
              !focusedCameraId
                ? 'bg-cyan-600 text-white border-cyan-500'
                : 'bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800'
            }`}
          >
            Multi-Camera Grid ({cameras.length})
          </button>
          {focusedCameraId && (
            <span className="text-xs text-cyan-300">Single Camera Focus</span>
          )}
        </div>

        <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
          <input
            type="checkbox"
            checked={soundEnabled}
            onChange={(e) => setSoundEnabled(e.target.checked)}
            className="rounded border-slate-700 bg-slate-900 text-cyan-500"
          />
          Alert sound
        </label>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-4 gap-6">
        {/* Video Grid */}
        <div className="xl:col-span-3">
          {displayedCameras.length === 0 ? (
            <EmptyState
              title="No cameras available"
              description="Add and enable a camera to view annotated WebSocket feeds."
            />
          ) : (
            <div
              className={`grid gap-4 ${
                focusedCameraId
                  ? 'grid-cols-1'
                  : 'grid-cols-1 md:grid-cols-2'
              }`}
            >
              {displayedCameras.map((cam) => (
                <LiveCameraStream
                  key={cam.id}
                  camera={cam}
                  isFocused={focusedCameraId === cam.id}
                  onSelect={() =>
                    setFocusedCameraId((prev) => (prev === cam.id ? null : cam.id))
                  }
                />
              ))}
            </div>
          )}
        </div>

        {/* Live Alert Side Panel */}
        <aside className="bg-slate-900 border border-slate-800 rounded-xl flex flex-col max-h-[680px]">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-100">Live Alert Feed</h2>
            <span className="text-xs text-slate-400">{recentAlerts.length}</span>
          </div>
          <div className="flex-1 overflow-y-auto divide-y divide-slate-800">
            {recentAlerts.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">
                Listening for intrusion events on /ws/alerts...
              </div>
            ) : (
              recentAlerts.map((alert) => (
                <div key={alert.id} className="p-3.5 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-100 truncate">
                      {alert.camera_name}
                    </span>
                    <SeverityBadge severity={alert.severity} />
                  </div>
                  <div className="text-xs text-slate-300">
                    {alert.zone_name} • Track #{alert.track_id} ({Math.round(alert.confidence * 100)}%)
                  </div>
                  <div className="text-[11px] text-slate-500">{formatTimestamp(alert.detected_at)}</div>
                  <div className="flex items-center justify-between pt-1">
                    <EventStatusBadge status={alert.status} />
                    {alert.status === 'new' && (
                      <button
                        type="button"
                        disabled={ackingId === alert.id}
                        onClick={() => void handleQuickAck(alert.id)}
                        className="px-2 py-1 rounded text-[11px] font-medium bg-cyan-600/20 hover:bg-cyan-600/30 text-cyan-300 border border-cyan-500/30"
                      >
                        {ackingId === alert.id ? '...' : 'Acknowledge'}
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </aside>
      </div>
    </div>
  )
}
