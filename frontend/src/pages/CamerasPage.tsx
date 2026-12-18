import { useCallback, useEffect, useState, type FormEvent } from 'react'

import { camerasApi } from '../api/endpoints'
import {
  CameraStatusBadge,
  EmptyState,
  ErrorBanner,
  LoadingState,
} from '../components/ui'
import type { Camera, CameraConnectionTestResponse } from '../types/api'
import { extractErrorMessage, formatTimestamp } from '../utils/helpers'
import { speakOperation } from '../utils/voice'

export function CamerasPage() {
  const [cameras, setCameras] = useState<Camera[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [testResults, setTestResults] = useState<Record<string, CameraConnectionTestResponse>>({})
  const [testingId, setTestingId] = useState<string | null>(null)

  const [editingId, setEditingId] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [rtspUrl, setRtspUrl] = useState('')
  const [location, setLocation] = useState('')
  const [inferenceFps, setInferenceFps] = useState(5)
  const [confidenceThreshold, setConfidenceThreshold] = useState(0.5)
  const [isEnabled, setIsEnabled] = useState(true)
  const [saving, setSaving] = useState(false)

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
  }, [loadCameras])

  const resetForm = () => {
    setEditingId(null)
    setName('')
    setRtspUrl('')
    setLocation('')
    setInferenceFps(5)
    setConfidenceThreshold(0.5)
    setIsEnabled(true)
  }

  const startEdit = (cam: Camera) => {
    setEditingId(cam.id)
    setName(cam.name)
    setRtspUrl(cam.rtsp_url)
    setLocation(cam.location || '')
    setInferenceFps(cam.inference_fps)
    setConfidenceThreshold(cam.confidence_threshold)
    setIsEnabled(cam.is_enabled)
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    setSaving(true)
    try {
      if (editingId) {
        await camerasApi.update(editingId, {
          name: name.trim(),
          rtsp_url: rtspUrl.trim(),
          location: location.trim() || null,
          inference_fps: inferenceFps,
          confidence_threshold: confidenceThreshold,
          is_enabled: isEnabled,
        })
      } else {
        await camerasApi.create({
          name: name.trim(),
          rtsp_url: rtspUrl.trim(),
          location: location.trim() || null,
          inference_fps: inferenceFps,
          confidence_threshold: confidenceThreshold,
          is_enabled: isEnabled,
        })
        speakOperation({
          en: `Camera ${name.trim()} has been added and live monitoring has started.`,
          hi: `कैमरा ${name.trim()} जोड़ दिया गया है और लाइव मॉनिटरिंग शुरू हो गई है।`,
        })
      }
      resetForm()
      await loadCameras()
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to save camera'))
    } finally {
      setSaving(false)
    }
  }

  const handleTestConnection = async (camId: string) => {
    setTestingId(camId)
    setError(null)
    try {
      const res = await camerasApi.testConnection(camId)
      setTestResults((prev) => ({ ...prev, [camId]: res }))
      speakOperation(
        res.success
          ? {
              en: `Camera connection succeeded at ${res.width} by ${res.height} resolution.`,
              hi: `कैमरे का कनेक्शन सफल रहा, और वीडियो रेज़ोल्यूशन ${res.width} बाय ${res.height} है।`,
            }
          : {
              en: 'Camera connection test failed. Please check the stream link.',
              hi: 'कैमरे का कनेक्शन टेस्ट असफल रहा। कृपया स्ट्रीम लिंक जांचें।',
            },
      )
      await loadCameras()
    } catch (err) {
      setError(extractErrorMessage(err, 'Connection test failed'))
    } finally {
      setTestingId(null)
    }
  }

  const handleToggleEnabled = async (cam: Camera) => {
    setError(null)
    try {
      await camerasApi.update(cam.id, { is_enabled: !cam.is_enabled })
      await loadCameras()
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to update camera'))
    }
  }

  const handleDelete = async (camId: string) => {
    setError(null)
    try {
      await camerasApi.remove(camId)
      if (editingId === camId) resetForm()
      await loadCameras()
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to delete camera'))
    }
  }

  if (loading) return <LoadingState label="Loading cameras..." />

  return (
    <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
      <div className="xl:col-span-2 space-y-4">
        {error && <ErrorBanner message={error} onRetry={() => void loadCameras()} />}

        {cameras.length === 0 ? (
          <EmptyState
            title="No cameras added yet"
            description="Use the form to add an RTSP stream or local video file."
          />
        ) : (
          <div className="space-y-3">
            {cameras.map((cam) => {
              const test = testResults[cam.id]
              return (
                <div
                  key={cam.id}
                  className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <h3 className="text-sm font-semibold text-slate-100">{cam.name}</h3>
                        <CameraStatusBadge status={cam.status} />
                        {!cam.is_enabled && (
                          <span className="px-2 py-0.5 rounded text-[11px] bg-slate-800 text-slate-400">
                            Disabled
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-slate-400 mt-0.5">
                        {cam.location || 'No location'} • {cam.rtsp_url}
                      </p>
                      <p className="text-[11px] text-slate-500 mt-1">
                        Target {cam.inference_fps} FPS • Conf ≥ {cam.confidence_threshold} • Last seen:{' '}
                        {formatTimestamp(cam.last_seen_at)}
                      </p>
                    </div>

                    <div className="flex flex-wrap gap-2 text-xs">
                      <button
                        type="button"
                        disabled={testingId === cam.id}
                        onClick={() => void handleTestConnection(cam.id)}
                        className="px-2.5 py-1.5 rounded-lg bg-cyan-600/20 hover:bg-cyan-600/30 text-cyan-300 border border-cyan-500/30"
                      >
                        {testingId === cam.id ? 'Testing...' : 'Test Connection'}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleToggleEnabled(cam)}
                        className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
                      >
                        {cam.is_enabled ? 'Disable' : 'Enable'}
                      </button>
                      <button
                        type="button"
                        onClick={() => startEdit(cam)}
                        className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDelete(cam.id)}
                        className="px-2.5 py-1.5 rounded-lg bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 border border-rose-500/30"
                      >
                        Delete
                      </button>
                    </div>
                  </div>

                  {test && (
                    <div
                      className={`text-xs rounded-lg px-3 py-2 border ${
                        test.success
                          ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                          : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
                      }`}
                    >
                      {test.detail}
                      {test.success && test.width && test.height
                        ? ` (${test.width}×${test.height})`
                        : ''}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* Add / Edit Form */}
      <form
        onSubmit={handleSubmit}
        className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4 h-fit"
      >
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-100">
            {editingId ? 'Edit Camera' : 'Add Camera'}
          </h2>
          {editingId && (
            <button
              type="button"
              onClick={resetForm}
              className="text-xs text-slate-400 hover:text-slate-200"
            >
              Cancel
            </button>
          )}
        </div>

        <div className="space-y-1">
          <label className="text-xs text-slate-400">Name</label>
          <input
            type="text"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Main Entrance"
            className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
          />
        </div>

        <div className="space-y-1">
          <label className="text-xs text-slate-400">RTSP URL or Video Path</label>
          <input
            type="text"
            required
            value={rtspUrl}
            onChange={(e) => setRtspUrl(e.target.value)}
            placeholder="rtsp://user:pass@192.168.1.10/stream1"
            className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
          />
        </div>

        <div className="space-y-1">
          <label className="text-xs text-slate-400">Location</label>
          <input
            type="text"
            value={location}
            onChange={(e) => setLocation(e.target.value)}
            placeholder="Building A - Lobby"
            className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
          />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1">
            <label className="text-xs text-slate-400">Inference FPS</label>
            <input
              type="number"
              min={1}
              max={60}
              value={inferenceFps}
              onChange={(e) => setInferenceFps(Number(e.target.value))}
              className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs text-slate-400">Confidence</label>
            <input
              type="number"
              step={0.05}
              min={0.05}
              max={1}
              value={confidenceThreshold}
              onChange={(e) => setConfidenceThreshold(Number(e.target.value))}
              className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            />
          </div>
        </div>

        <label className="inline-flex items-center gap-2 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={isEnabled}
            onChange={(e) => setIsEnabled(e.target.checked)}
            className="rounded border-slate-700 bg-slate-950"
          />
          Enable stream worker immediately
        </label>

        <button
          type="submit"
          disabled={saving}
          className="w-full rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 px-4 py-2 text-sm font-medium text-white"
        >
          {saving ? 'Saving...' : editingId ? 'Update Camera' : 'Create Camera'}
        </button>
      </form>
    </div>
  )
}
