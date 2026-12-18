import { create } from 'zustand'

import type { LiveAlertPayload } from '../types/api'

export type WsConnectionStatus = 'connected' | 'connecting' | 'reconnecting' | 'disconnected'

interface AlertState {
  wsStatus: WsConnectionStatus
  recentAlerts: LiveAlertPayload['event'][]
  setWsStatus: (status: WsConnectionStatus) => void
  pushAlert: (alert: LiveAlertPayload['event']) => void
  clearAlerts: () => void
}

export const useAlertStore = create<AlertState>((set) => ({
  wsStatus: 'disconnected',
  recentAlerts: [],
  setWsStatus: (wsStatus) => set({ wsStatus }),
  pushAlert: (alert) =>
    set((state) => ({
      recentAlerts: [alert, ...state.recentAlerts.filter((item) => item.id !== alert.id)].slice(
        0,
        50,
      ),
    })),
  clearAlerts: () => set({ recentAlerts: [] }),
}))
