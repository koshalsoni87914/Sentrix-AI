import { useCallback, useEffect, useRef, useState, type MouseEvent } from 'react'

import { camerasApi, zonesApi } from '../api/endpoints'
import { EmptyState, ErrorBanner, LoadingState, SeverityBadge } from '../components/ui'
import type { Camera, Severity, Zone } from '../types/api'
import { extractErrorMessage } from '../utils/helpers'
import { speakOperation } from '../utils/voice'

const SEVERITY_COLORS: Record<Severity, string> = {
  low: '#38bdf8',
  medium: '#fbbf24',
  high: '#f43f5e',
}

export function ZonesPage() {
  const [cameras, setCameras] = useState<Camera[]>([])
  const [selectedCameraId, setSelectedCameraId] = useState<string>('')
  const [zones, setZones] = useState<Zone[]>([])
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(null)

  const [snapshotUrl, setSnapshotUrl] = useState<string | null>(null)
  const [snapshotError, setSnapshotError] = useState<string | null>(null)
  const snapshotImgRef = useRef<HTMLImageElement | null>(null)
  const canvasRef = useRef<HTMLCanvasElement | null>(null)

  // Polygon points in normalized [0..1, 0..1]
  const [points, setPoints] = useState<number[][]>([])
  const [draggingIdx, setDraggingIdx] = useState<number | null>(null)
  const [name, setName] = useState('')
  const [severity, setSeverity] = useState<Severity>('high')
  const [dwellSeconds, setDwellSeconds] = useState(2)
  const [isEnabled, setIsEnabled] = useState(true)
  const [scheduleMode, setScheduleMode] = useState<'24/7' | 'window'>('24/7')
  const [scheduleStart, setScheduleStart] = useState('22:00')
  const [scheduleEnd, setScheduleEnd] = useState('06:00')

  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const loadSnapshot = useCallback(async (cameraId: string) => {
    setSnapshotError(null)
    try {
      const blob = await camerasApi.fetchSnapshotBlob(cameraId)
      const url = URL.createObjectURL(blob)
      setSnapshotUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev)
        return url
      })
    } catch (err) {
      setSnapshotUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev)
        return null
      })
      setSnapshotError(extractErrorMessage(err, 'Unable to load camera snapshot; you can still draw on the grid.'))
    }
  }, [])

  const loadZones = useCallback(async (cameraId: string) => {
    try {
      const list = await zonesApi.list(cameraId)
      setZones(list)
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load zones'))
    }
  }, [])

  useEffect(() => {
    const init = async () => {
      try {
        const camList = await camerasApi.list()
        setCameras(camList)
        if (camList.length > 0) {
          setSelectedCameraId(camList[0].id)
        }
      } catch (err) {
        setError(extractErrorMessage(err, 'Failed to load cameras'))
      } finally {
        setLoading(false)
      }
    }
    void init()
  }, [])

  useEffect(() => {
    if (!selectedCameraId) return
    setSelectedZoneId(null)
    setPoints([])
    setName('')
    void loadZones(selectedCameraId)
    void loadSnapshot(selectedCameraId)
  }, [selectedCameraId, loadSnapshot, loadZones])

  useEffect(() => {
    return () => {
      if (snapshotUrl) URL.revokeObjectURL(snapshotUrl)
    }
  }, [snapshotUrl])

  // Draw snapshot, existing zones, and active editable polygon on canvas
  const redrawCanvas = useCallback(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const w = canvas.width
    const h = canvas.height
    ctx.clearRect(0, 0, w, h)

    if (snapshotImgRef.current && snapshotImgRef.current.complete && snapshotImgRef.current.naturalWidth > 0) {
      ctx.drawImage(snapshotImgRef.current, 0, 0, w, h)
    } else {
      ctx.fillStyle = '#020617'
      ctx.fillRect(0, 0, w, h)
      ctx.strokeStyle = '#1e293b'
      ctx.lineWidth = 1
      for (let x = 0; x < w; x += 40) {
        ctx.beginPath()
        ctx.moveTo(x, 0)
        ctx.lineTo(x, h)
        ctx.stroke()
      }
      for (let y = 0; y < h; y += 40) {
        ctx.beginPath()
        ctx.moveTo(0, y)
        ctx.lineTo(w, y)
        ctx.stroke()
      }
    }

    // Existing saved zones (skip currently edited zone so we draw active points instead)
    for (const z of zones) {
      if (z.id === selectedZoneId || z.polygon.length < 3) continue
      const color = SEVERITY_COLORS[z.severity]
      ctx.save()
      ctx.beginPath()
      z.polygon.forEach(([nx, ny], idx) => {
        if (idx === 0) ctx.moveTo(nx * w, ny * h)
        else ctx.lineTo(nx * w, ny * h)
      })
      ctx.closePath()
      ctx.fillStyle = `${color}22`
      ctx.fill()
      ctx.strokeStyle = color
      ctx.lineWidth = 2
      ctx.stroke()
      ctx.fillStyle = color
      ctx.font = '12px sans-serif'
      ctx.fillText(z.name, z.polygon[0][0] * w + 4, Math.max(16, z.polygon[0][1] * h - 6))
      ctx.restore()
    }

    // Active polygon being drawn/edited
    if (points.length > 0) {
      const color = SEVERITY_COLORS[severity]
      ctx.save()
      ctx.beginPath()
      points.forEach(([nx, ny], idx) => {
        if (idx === 0) ctx.moveTo(nx * w, ny * h)
        else ctx.lineTo(nx * w, ny * h)
      })
      if (points.length >= 3) {
        ctx.closePath()
        ctx.fillStyle = `${color}33`
        ctx.fill()
      }
      ctx.strokeStyle = color
      ctx.lineWidth = 2.5
      ctx.stroke()

      points.forEach(([nx, ny], idx) => {
        ctx.beginPath()
        ctx.arc(nx * w, ny * h, 6, 0, Math.PI * 2)
        ctx.fillStyle = idx === 0 ? '#22d3ee' : '#ffffff'
        ctx.fill()
        ctx.strokeStyle = '#0f172a'
        ctx.lineWidth = 2
        ctx.stroke()
      })
      ctx.restore()
    }
  }, [points, selectedZoneId, severity, zones])

  useEffect(() => {
    redrawCanvas()
  }, [redrawCanvas, snapshotUrl])

  const getNormalizedCoords = (e: MouseEvent<HTMLCanvasElement>): [number, number] => {
    const canvas = canvasRef.current!
    const rect = canvas.getBoundingClientRect()
    const x = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width))
    const y = Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height))
    return [Number(x.toFixed(4)), Number(y.toFixed(4))]
  }

  const findNearestVertex = (nx: number, ny: number): number | null => {
    const canvas = canvasRef.current
    if (!canvas) return null
    const threshold = 12 / Math.max(canvas.width, 1)
    for (let i = 0; i < points.length; i += 1) {
      const dx = points[i][0] - nx
      const dy = points[i][1] - ny
      if (Math.hypot(dx, dy) <= threshold) return i
    }
    return null
  }

  const handleCanvasMouseDown = (e: MouseEvent<HTMLCanvasElement>) => {
    const [nx, ny] = getNormalizedCoords(e)
    const hitIdx = findNearestVertex(nx, ny)
    if (hitIdx !== null) {
      setDraggingIdx(hitIdx)
      return
    }
    setPoints((prev) => [...prev, [nx, ny]])
  }

  const handleCanvasMouseMove = (e: MouseEvent<HTMLCanvasElement>) => {
    if (draggingIdx === null) return
    const [nx, ny] = getNormalizedCoords(e)
    setPoints((prev) => prev.map((pt, idx) => (idx === draggingIdx ? [nx, ny] : pt)))
  }

  const handleCanvasMouseUp = () => {
    setDraggingIdx(null)
  }

  const selectZoneForEdit = (zone: Zone) => {
    setSelectedZoneId(zone.id)
    setName(zone.name)
    setSeverity(zone.severity)
    setDwellSeconds(zone.dwell_seconds)
    setIsEnabled(zone.is_enabled)
    setPoints(zone.polygon.map((p) => [...p]))
    if (zone.schedule?.start && zone.schedule?.end) {
      setScheduleMode('window')
      setScheduleStart(zone.schedule.start)
      setScheduleEnd(zone.schedule.end)
    } else {
      setScheduleMode('24/7')
    }
  }

  const resetForm = () => {
    setSelectedZoneId(null)
    setName('')
    setSeverity('high')
    setDwellSeconds(2)
    setIsEnabled(true)
    setScheduleMode('24/7')
    setPoints([])
  }

  const handleSave = async () => {
    if (!selectedCameraId) return
    if (!name.trim()) {
      setError('Zone name is required')
      return
    }
    if (points.length < 3) {
      setError('Click the canvas to place at least 3 polygon points')
      return
    }

    setError(null)
    setSaving(true)
    const schedule =
      scheduleMode === '24/7'
        ? { mode: '24/7' }
        : { start: scheduleStart, end: scheduleEnd }

    try {
      if (selectedZoneId) {
        await zonesApi.update(selectedZoneId, {
          name: name.trim(),
          polygon: points,
          severity,
          schedule,
          dwell_seconds: dwellSeconds,
          is_enabled: isEnabled,
        })
        speakOperation({
          en: `Restricted zone ${name.trim()} has been updated.`,
          hi: `प्रतिबंधित ज़ोन ${name.trim()} अपडेट कर दिया गया है।`,
        })
      } else {
        await zonesApi.create({
          camera_id: selectedCameraId,
          name: name.trim(),
          polygon: points,
          severity,
          schedule,
          dwell_seconds: dwellSeconds,
          is_enabled: isEnabled,
        })
        speakOperation({
          en: `Restricted zone ${name.trim()} created with ${severity} severity.`,
          hi: `नया प्रतिबंधित ज़ोन ${name.trim()} बना दिया गया है।`,
        })
      }
      resetForm()
      await loadZones(selectedCameraId)
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to save zone'))
    } finally {
      setSaving(false)
    }
  }

  const handleDeleteZone = async (zoneId: string) => {
    setError(null)
    try {
      await zonesApi.remove(zoneId)
      if (selectedZoneId === zoneId) resetForm()
      await loadZones(selectedCameraId)
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to delete zone'))
    }
  }

  if (loading) return <LoadingState label="Loading zone editor..." />
  if (cameras.length === 0) {
    return (
      <EmptyState
        title="No cameras available"
        description="Add a camera first before drawing restricted zones."
      />
    )
  }

  return (
    <div className="space-y-4">
      {error && <ErrorBanner message={error} />}

      {snapshotUrl && (
        <img
          ref={snapshotImgRef}
          src={snapshotUrl}
          alt="Snapshot buffer"
          className="hidden"
          onLoad={redrawCanvas}
        />
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <label htmlFor="zone-cam" className="text-xs font-medium text-slate-400">
            Camera:
          </label>
          <select
            id="zone-cam"
            value={selectedCameraId}
            onChange={(e) => setSelectedCameraId(e.target.value)}
            className="rounded-lg bg-slate-900 border border-slate-700 px-3 py-1.5 text-sm text-slate-100"
          >
            {cameras.map((cam) => (
              <option key={cam.id} value={cam.id}>
                {cam.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => void loadSnapshot(selectedCameraId)}
            className="px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
          >
            Refresh Snapshot
          </button>
        </div>
        <div className="text-xs text-slate-400">
          Click canvas to add points • Drag handles to adjust vertices
        </div>
      </div>

      {snapshotError && (
        <div className="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-2">
          {snapshotError}
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        {/* Canvas Editor */}
        <div className="xl:col-span-2 bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
          <canvas
            ref={canvasRef}
            width={800}
            height={450}
            onMouseDown={handleCanvasMouseDown}
            onMouseMove={handleCanvasMouseMove}
            onMouseUp={handleCanvasMouseUp}
            onMouseLeave={handleCanvasMouseUp}
            className="w-full aspect-video rounded-lg border border-slate-700 cursor-crosshair bg-slate-950"
          />
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
            <span>Vertices placed: {points.length}</span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={points.length === 0}
                onClick={() => setPoints((prev) => prev.slice(0, -1))}
                className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-slate-200"
              >
                Undo Point
              </button>
              <button
                type="button"
                onClick={resetForm}
                className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200"
              >
                Clear / New Zone
              </button>
            </div>
          </div>
        </div>

        {/* Zone Form & List */}
        <div className="space-y-4">
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
            <h2 className="text-sm font-semibold text-slate-100">
              {selectedZoneId ? 'Edit Zone' : 'New Restricted Zone'}
            </h2>

            <div className="space-y-1">
              <label className="text-xs text-slate-400">Zone Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Server Room Door"
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="text-xs text-slate-400">Severity</label>
                <select
                  value={severity}
                  onChange={(e) => setSeverity(e.target.value as Severity)}
                  className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
                >
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                </select>
              </div>
              <div className="space-y-1">
                <label className="text-xs text-slate-400">Dwell (seconds)</label>
                <input
                  type="number"
                  min={0}
                  max={3600}
                  value={dwellSeconds}
                  onChange={(e) => setDwellSeconds(Number(e.target.value))}
                  className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
                />
              </div>
            </div>

            <div className="space-y-1">
              <label className="text-xs text-slate-400">Schedule</label>
              <select
                value={scheduleMode}
                onChange={(e) => setScheduleMode(e.target.value as '24/7' | 'window')}
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
              >
                <option value="24/7">24/7 Always Active</option>
                <option value="window">Daily Time Window</option>
              </select>
            </div>

            {scheduleMode === 'window' && (
              <div className="grid grid-cols-2 gap-3">
                <input
                  type="time"
                  value={scheduleStart}
                  onChange={(e) => setScheduleStart(e.target.value)}
                  className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5 text-sm text-slate-100"
                />
                <input
                  type="time"
                  value={scheduleEnd}
                  onChange={(e) => setScheduleEnd(e.target.value)}
                  className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5 text-sm text-slate-100"
                />
              </div>
            )}

            <label className="inline-flex items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={isEnabled}
                onChange={(e) => setIsEnabled(e.target.checked)}
                className="rounded border-slate-700 bg-slate-950"
              />
              Zone enabled
            </label>

            <button
              type="button"
              disabled={saving}
              onClick={() => void handleSave()}
              className="w-full rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 px-4 py-2 text-sm font-medium text-white"
            >
              {saving ? 'Saving...' : selectedZoneId ? 'Update Zone' : 'Save Zone'}
            </button>
          </div>

          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2.5">
            <h3 className="text-sm font-semibold text-slate-100">Configured Zones ({zones.length})</h3>
            {zones.length === 0 ? (
              <p className="text-xs text-slate-500">No zones drawn for this camera yet.</p>
            ) : (
              <div className="space-y-2">
                {zones.map((z) => (
                  <div
                    key={z.id}
                    className={`rounded-lg border p-3 flex items-center justify-between gap-2 ${selectedZoneId === z.id
                        ? 'border-cyan-500/60 bg-slate-950'
                        : 'border-slate-800 bg-slate-950/60'
                      }`}
                  >
                    <button
                      type="button"
                      onClick={() => selectZoneForEdit(z)}
                      className="text-left min-w-0 flex-1"
                    >
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-medium text-slate-100 truncate">{z.name}</span>
                        <SeverityBadge severity={z.severity} />
                      </div>
                      <div className="text-[11px] text-slate-500 mt-0.5">
                        {z.polygon.length} pts • dwell {z.dwell_seconds}s • {z.is_enabled ? 'Enabled' : 'Disabled'}
                      </div>
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeleteZone(z.id)}
                      className="text-xs text-rose-400 hover:text-rose-300 px-2 py-1"
                    >
                      Delete
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
