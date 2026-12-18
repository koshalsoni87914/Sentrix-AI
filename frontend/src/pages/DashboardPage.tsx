import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { camerasApi, eventsApi } from '../api/endpoints'
import {
  CameraStatusBadge,
  EmptyState,
  ErrorBanner,
  EventStatusBadge,
  LoadingState,
  SeverityBadge,
} from '../components/ui'
import { useAlertStore } from '../store/alertStore'
import { useAuthStore } from '../store/authStore'
import type { Camera, IntrusionEvent } from '../types/api'
import { extractErrorMessage, formatTimestamp } from '../utils/helpers'

export function DashboardPage() {
  const user = useAuthStore((s) => s.user)
  const wsStatus = useAlertStore((s) => s.wsStatus)
  const recentAlerts = useAlertStore((s) => s.recentAlerts)

  const [cameras, setCameras] = useState<Camera[]>([])
  const [events, setEvents] = useState<IntrusionEvent[]>([])
  const [todayTotal, setTodayTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadDashboard = useCallback(async () => {
    setError(null)
    try {
      const startOfDay = new Date()
      startOfDay.setHours(0, 0, 0, 0)

      const [camList, latestEvents, todayEvents] = await Promise.all([
        camerasApi.list(),
        eventsApi.list({ page: 1, page_size: 8 }),
        eventsApi.list({ start_date: startOfDay.toISOString(), page: 1, page_size: 1 }),
      ])
      setCameras(camList)
      setEvents(latestEvents.items)
      setTodayTotal(todayEvents.total)
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load dashboard data'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadDashboard()
    const timer = window.setInterval(() => {
      void loadDashboard()
    }, 10000)
    return () => window.clearInterval(timer)
  }, [loadDashboard])

  const cameraNames = useMemo(() => {
    const map = new Map<string, string>()
    for (const c of cameras) map.set(c.id, c.name)
    return map
  }, [cameras])

  // Merge live WebSocket alerts ahead of polled DB events without duplicating IDs
  const mergedAlerts = useMemo(() => {
    const seen = new Set<string>()
    const combined: Array<{
      id: string
      cameraLabel: string
      zoneLabel: string
      severity: IntrusionEvent['severity']
      status: IntrusionEvent['status']
      detected_at: string
      track_id: number
    }> = []

    for (const live of recentAlerts) {
      if (seen.has(live.id)) continue
      seen.add(live.id)
      combined.push({
        id: live.id,
        cameraLabel: live.camera_name,
        zoneLabel: live.zone_name,
        severity: live.severity,
        status: live.status,
        detected_at: live.detected_at,
        track_id: live.track_id,
      })
    }

    for (const ev of events) {
      if (seen.has(ev.id)) continue
      seen.add(ev.id)
      combined.push({
        id: ev.id,
        cameraLabel: cameraNames.get(ev.camera_id) || ev.camera_id.slice(0, 8),
        zoneLabel: ev.zone_id ? `Zone ${ev.zone_id.slice(0, 6)}` : 'Zone',
        severity: ev.severity,
        status: ev.status,
        detected_at: ev.detected_at,
        track_id: ev.track_id,
      })
    }
    return combined.slice(0, 8)
  }, [cameraNames, events, recentAlerts])

  const onlineCount = cameras.filter((c) => c.status.toLowerCase() === 'online').length
  const liveAdditions = recentAlerts.filter(
    (live) => !events.some((ev) => ev.id === live.id),
  ).length

  if (loading) {
    return <LoadingState label="Loading security dashboard..." />
  }

  return (
    <div className="space-y-6">
      {error && <ErrorBanner message={error} onRetry={() => void loadDashboard()} />}

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Cameras Online</div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-slate-100">{onlineCount}</span>
            <span className="text-xs text-slate-500">/ {cameras.length} total</span>
          </div>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Today&apos;s Alerts</div>
          <div className="mt-2 text-2xl font-bold text-rose-400">{todayTotal + liveAdditions}</div>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Real-Time Feed</div>
          <div className="mt-2 text-lg font-semibold text-cyan-300 capitalize">{wsStatus}</div>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Signed-In Role</div>
          <div className="mt-2 text-lg font-semibold text-slate-100 uppercase">{user?.role}</div>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        {/* Camera Grid */}
        <section className="xl:col-span-2 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-100">Camera Status</h2>
            {user?.role !== 'viewer' && (
              <Link to="/live" className="text-xs text-cyan-400 hover:text-cyan-300">
                Open Live View →
              </Link>
            )}
          </div>

          {cameras.length === 0 ? (
            <EmptyState
              title="No cameras configured"
              description="Admins can add RTSP or sample video sources under Cameras."
            />
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {cameras.map((cam) => (
                <div
                  key={cam.id}
                  className="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-col justify-between gap-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <h3 className="text-sm font-semibold text-slate-100 truncate">{cam.name}</h3>
                      <p className="text-xs text-slate-400 truncate">
                        {cam.location || 'Unspecified location'}
                      </p>
                    </div>
                    <CameraStatusBadge status={cam.status} />
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs text-slate-400 border-t border-slate-800/80 pt-3">
                    <div>
                      <span className="text-slate-500">FPS: </span>
                      <span className="text-slate-200">{cam.fps.toFixed(1)}</span>
                    </div>
                    <div>
                      <span className="text-slate-500">Enabled: </span>
                      <span className="text-slate-200">{cam.is_enabled ? 'Yes' : 'No'}</span>
                    </div>
                    <div className="col-span-2 truncate">
                      <span className="text-slate-500">Last frame: </span>
                      <span className="text-slate-300">
                        {formatTimestamp(cam.last_frame_at || cam.last_seen_at)}
                      </span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Latest Alerts Feed */}
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-100">Latest Alerts</h2>
            <Link to="/alerts" className="text-xs text-cyan-400 hover:text-cyan-300">
              View All →
            </Link>
          </div>

          {mergedAlerts.length === 0 ? (
            <EmptyState title="No alerts yet" description="New zone intrusions will appear here in real time." />
          ) : (
            <div className="bg-slate-900 border border-slate-800 rounded-xl divide-y divide-slate-800">
              {mergedAlerts.map((item) => (
                <div key={item.id} className="p-3.5 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-100 truncate">
                      {item.cameraLabel} • {item.zoneLabel}
                    </span>
                    <SeverityBadge severity={item.severity} />
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span>Track #{item.track_id} • {formatTimestamp(item.detected_at)}</span>
                    <EventStatusBadge status={item.status} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  )
}
