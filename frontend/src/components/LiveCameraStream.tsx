import { useEffect, useRef, useState } from 'react'

import { useAuthStore } from '../store/authStore'
import type { Camera } from '../types/api'
import { CameraStatusBadge } from './ui'

function buildCameraWsUrl(cameraId: string, token: string): string {
  const configured = import.meta.env.VITE_WS_URL as string | undefined
  if (configured) {
    return `${configured.replace(/\/$/, '')}/ws/camera/${cameraId}?token=${encodeURIComponent(token)}`
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${window.location.host}/ws/camera/${cameraId}?token=${encodeURIComponent(token)}`
}

interface LiveCameraStreamProps {
  camera: Camera
  onSelect?: () => void
  isFocused?: boolean
}

export function LiveCameraStream({ camera, onSelect, isFocused = false }: LiveCameraStreamProps) {
  const accessToken = useAuthStore((s) => s.accessToken)
  const [frameUrl, setFrameUrl] = useState<string | null>(null)
  const [streamState, setStreamState] = useState<'connecting' | 'streaming' | 'reconnecting'>('connecting')
  const prevUrlRef = useRef<string | null>(null)

  useEffect(() => {
    if (!accessToken || !camera.is_enabled) {
      return
    }

    let unmounted = false
    let socket: WebSocket | null = null
    let timer: number | null = null
    let delay = 1000

    const connect = (isRetry = false) => {
      if (unmounted) return
      setStreamState(isRetry ? 'reconnecting' : 'connecting')
      socket = new WebSocket(buildCameraWsUrl(camera.id, accessToken))
      socket.binaryType = 'blob'

      socket.onopen = () => {
        if (unmounted) return
        delay = 1000
      }

      socket.onmessage = (event) => {
        if (unmounted || !(event.data instanceof Blob)) return
        const nextUrl = URL.createObjectURL(event.data)
        if (prevUrlRef.current) {
          URL.revokeObjectURL(prevUrlRef.current)
        }
        prevUrlRef.current = nextUrl
        setFrameUrl(nextUrl)
        setStreamState('streaming')
      }

      socket.onclose = () => {
        if (unmounted) return
        setStreamState('reconnecting')
        timer = window.setTimeout(() => {
          delay = Math.min(delay * 2, 10000)
          connect(true)
        }, delay)
      }
    }

    connect(false)

    return () => {
      unmounted = true
      if (timer !== null) window.clearTimeout(timer)
      if (socket) {
        socket.onclose = null
        socket.close()
      }
      if (prevUrlRef.current) {
        URL.revokeObjectURL(prevUrlRef.current)
        prevUrlRef.current = null
      }
    }
  }, [accessToken, camera.id, camera.is_enabled])

  return (
    <div
      className={`rounded-xl bg-slate-900 border overflow-hidden flex flex-col ${
        isFocused ? 'border-cyan-500/60' : 'border-slate-800'
      }`}
    >
      <div className="px-4 py-2.5 border-b border-slate-800 flex items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="text-sm font-medium text-slate-100 truncate">{camera.name}</div>
          <div className="text-[11px] text-slate-400 truncate">
            {camera.location || 'No location'} • {camera.fps.toFixed(1)} FPS
          </div>
        </div>
        <div className="flex items-center gap-2">
          <CameraStatusBadge status={camera.status} />
          {onSelect && (
            <button
              type="button"
              onClick={onSelect}
              className="px-2 py-1 rounded text-[11px] font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
            >
              {isFocused ? 'Grid' : 'Focus'}
            </button>
          )}
        </div>
      </div>

      <div className="relative aspect-video bg-slate-950 flex items-center justify-center">
        {!camera.is_enabled ? (
          <div className="text-xs text-slate-500">Camera disabled</div>
        ) : frameUrl ? (
          <img
            src={frameUrl}
            alt={`Live feed from ${camera.name}`}
            className="w-full h-full object-contain"
          />
        ) : (
          <div className="text-xs text-slate-400 flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-cyan-400 animate-pulse" />
            {streamState === 'reconnecting' ? 'Reconnecting stream...' : 'Waiting for frames...'}
          </div>
        )}
      </div>
    </div>
  )
}
