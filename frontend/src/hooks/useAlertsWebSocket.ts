import { useEffect, useRef } from 'react'

import { useAlertStore } from '../store/alertStore'
import { useAuthStore } from '../store/authStore'
import type { LiveAlertPayload } from '../types/api'

function buildAlertsWsUrl(token: string): string {
  const configured = import.meta.env.VITE_WS_URL as string | undefined
  if (configured) {
    return `${configured.replace(/\/$/, '')}/ws/alerts?token=${encodeURIComponent(token)}`
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${window.location.host}/ws/alerts?token=${encodeURIComponent(token)}`
}

export function useAlertsWebSocket(): void {
  const accessToken = useAuthStore((s) => s.accessToken)
  const setWsStatus = useAlertStore((s) => s.setWsStatus)
  const pushAlert = useAlertStore((s) => s.pushAlert)

  const reconnectDelayRef = useRef(1000)
  const timerRef = useRef<number | null>(null)

  useEffect(() => {
    if (!accessToken) {
      setWsStatus('disconnected')
      return
    }

    let unmounted = false
    let socket: WebSocket | null = null

    const clearTimer = () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current)
        timerRef.current = null
      }
    }

    const connect = (isRetry = false) => {
      if (unmounted) return
      setWsStatus(isRetry ? 'reconnecting' : 'connecting')

      socket = new WebSocket(buildAlertsWsUrl(accessToken))

      socket.onopen = () => {
        if (unmounted) return
        reconnectDelayRef.current = 1000
        setWsStatus('connected')
      }

      socket.onmessage = (event) => {
        if (unmounted) return
        try {
          const data = JSON.parse(String(event.data)) as LiveAlertPayload
          if (data.type === 'intrusion.alert' && data.event) {
            pushAlert(data.event)
          }
        } catch {
          // Ignore malformed payloads
        }
      }

      socket.onerror = () => {
        // Let onclose handle reconnection
      }

      socket.onclose = () => {
        if (unmounted) return
        setWsStatus('reconnecting')
        const delay = reconnectDelayRef.current
        reconnectDelayRef.current = Math.min(delay * 2, 15000)
        clearTimer()
        timerRef.current = window.setTimeout(() => connect(true), delay)
      }
    }

    connect(false)

    return () => {
      unmounted = true
      clearTimer()
      if (socket) {
        socket.onclose = null
        socket.close()
      }
      setWsStatus('disconnected')
    }
  }, [accessToken, pushAlert, setWsStatus])
}
