import { useEffect, useRef, useState, type ReactNode } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'

import { useAlertsWebSocket } from '../hooks/useAlertsWebSocket'
import { useAlertStore, type WsConnectionStatus } from '../store/alertStore'
import { useAuthStore } from '../store/authStore'
import type { LiveAlertPayload, UserRole } from '../types/api'
import { SeverityBadge } from './ui'
import {
  getVoiceLanguage,
  setVoiceLanguage,
  speakOperation,
  type VoiceLanguage,
} from '../utils/voice'

interface NavItem {
  to: string
  label: string
  roles: UserRole[]
  icon: ReactNode
}

const NAV_ITEMS: NavItem[] = [
  {
    to: '/',
    label: 'Dashboard',
    roles: ['admin', 'security_operator', 'viewer'],
    icon: (
      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6" />
      </svg>
    ),
  },
  {
    to: '/live',
    label: 'Live View',
    roles: ['admin', 'security_operator'],
    icon: (
      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M15 10l4.553-2.276A1 1 0 0121 8.618v6.764a1 1 0 01-1.447.894L15 14M5 18h8a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z" />
      </svg>
    ),
  },
  {
    to: '/alerts',
    label: 'Alerts',
    roles: ['admin', 'security_operator', 'viewer'],
    icon: (
      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9" />
      </svg>
    ),
  },
  {
    to: '/logs',
    label: 'Activity Log',
    roles: ['admin', 'security_operator', 'viewer'],
    icon: (
      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
      </svg>
    ),
  },
  {
    to: '/zones',
    label: 'Zones',
    roles: ['admin'],
    icon: (
      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M4 6l8-3 8 3v6c0 5-3.5 8.5-8 9.5-4.5-1-8-4.5-8-9.5V6z" />
      </svg>
    ),
  },
  {
    to: '/cameras',
    label: 'Cameras',
    roles: ['admin'],
    icon: (
      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M3 9a2 2 0 012-2h.93a2 2 0 001.664-.89l.812-1.22A2 2 0 0110.07 4h3.86a2 2 0 011.664.89l.812 1.22A2 2 0 0018.07 7H19a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V9z" />
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M15 13a3 3 0 11-6 0 3 3 0 016 0z" />
      </svg>
    ),
  },
  {
    to: '/admin',
    label: 'Admin',
    roles: ['admin'],
    icon: (
      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
      </svg>
    ),
  },
]

const STATUS_BADGE: Record<WsConnectionStatus, { label: string; dot: string; pill: string }> = {
  connected: {
    label: 'Alerts Live',
    dot: 'bg-emerald-400',
    pill: 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30',
  },
  connecting: {
    label: 'Connecting...',
    dot: 'bg-cyan-400 animate-pulse',
    pill: 'bg-cyan-500/10 text-cyan-300 border-cyan-500/30',
  },
  reconnecting: {
    label: 'Reconnecting...',
    dot: 'bg-amber-400 animate-pulse',
    pill: 'bg-amber-500/10 text-amber-300 border-amber-500/30',
  },
  disconnected: {
    label: 'Disconnected',
    dot: 'bg-rose-400',
    pill: 'bg-rose-500/10 text-rose-300 border-rose-500/30',
  },
}

const ROLE_LABELS: Record<UserRole, string> = {
  admin: 'Admin',
  security_operator: 'Operator',
  viewer: 'Viewer',
}

export function AppLayout() {
  useAlertsWebSocket()

  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [voiceLang, setVoiceLang] = useState<VoiceLanguage>(() => getVoiceLanguage())
  const [globalToast, setGlobalToast] = useState<LiveAlertPayload['event'] | null>(null)
  const user = useAuthStore((s) => s.user)
  const logout = useAuthStore((s) => s.logout)
  const wsStatus = useAlertStore((s) => s.wsStatus)
  const recentAlerts = useAlertStore((s) => s.recentAlerts)
  const lastAlertIdRef = useRef<string | null>(recentAlerts[0]?.id ?? null)
  const navigate = useNavigate()
  const location = useLocation()

  useEffect(() => {
    const newest = recentAlerts[0]
    if (!newest || newest.id === lastAlertIdRef.current) return
    lastAlertIdRef.current = newest.id
    setGlobalToast(newest)
    speakOperation(
      {
        en: `Attention. ${newest.severity} severity intrusion detected on ${newest.camera_name}, in ${newest.zone_name}. Track number ${newest.track_id}.`,
        hi: `ध्यान दें। ${newest.camera_name} पर ${newest.zone_name} ज़ोन में घुसपैठ पकड़ी गई है। ट्रैक नंबर ${newest.track_id}।`,
      },
      'high',
    )
    const timer = window.setTimeout(() => setGlobalToast(null), 5000)
    return () => window.clearTimeout(timer)
  }, [recentAlerts])

  const handleVoiceLangChange = (next: VoiceLanguage) => {
    setVoiceLang(next)
    setVoiceLanguage(next)
    if (next === 'en') {
      speakOperation({ en: 'English voice narration is now active.', hi: '' }, 'high')
    } else if (next === 'hi') {
      speakOperation({ en: '', hi: 'अब हिन्दी वॉइस नैरेशन चालू है।' }, 'high')
    } else if (next === 'both') {
      speakOperation(
        {
          en: 'English and Hindi voice narration is now active.',
          hi: 'अब अंग्रेज़ी और हिन्दी दोनों वॉइस नैरेशन चालू हैं।',
        },
        'high',
      )
    }
  }

  const visibleNav = NAV_ITEMS.filter((item) => (user ? item.roles.includes(user.role) : false))
  const activeItem = visibleNav.find((item) => item.to === location.pathname)
  const statusMeta = STATUS_BADGE[wsStatus]

  const handleLogout = () => {
    logout()
    navigate('/login', { replace: true })
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex">
      {/* Mobile/Tablet Backdrop */}
      {sidebarOpen && (
        <button
          type="button"
          aria-label="Close navigation menu"
          onClick={() => setSidebarOpen(false)}
          className="fixed inset-0 z-30 bg-black/60 lg:hidden"
        />
      )}

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 bg-slate-900 border-r border-slate-800 flex flex-col transform transition-transform duration-200 lg:static lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="h-16 px-5 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <span className="h-8 w-8 rounded-lg bg-cyan-500/15 border border-cyan-500/40 flex items-center justify-center text-cyan-400 font-bold text-sm">
              SX
            </span>
            <div>
              <div className="text-sm font-semibold tracking-wide text-slate-100">Sentrix AI</div>
              <div className="text-[11px] text-slate-400 uppercase tracking-wider">Intruder Ops</div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setSidebarOpen(false)}
            className="lg:hidden text-slate-400 hover:text-slate-200 p-1"
            aria-label="Close sidebar"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
          {visibleNav.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              onClick={() => setSidebarOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-cyan-500/15 text-cyan-300 border border-cyan-500/30'
                    : 'text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 border border-transparent'
                }`
              }
            >
              {item.icon}
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="p-4 border-t border-slate-800 text-xs text-slate-500">
          Security Console v0.1
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 bg-slate-900/90 backdrop-blur border-b border-slate-800 px-4 sm:px-6 flex items-center justify-between gap-4 sticky top-0 z-20">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="lg:hidden p-2 rounded-lg text-slate-300 hover:bg-slate-800"
              aria-label="Open navigation menu"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 12h16M4 18h16" />
              </svg>
            </button>
            <h1 className="text-base sm:text-lg font-semibold text-slate-100 truncate">
              {activeItem?.label ?? 'Sentrix AI'}
            </h1>
          </div>

          <div className="flex items-center gap-3 sm:gap-4">
            {/* Voice Narrator Language Selector */}
            <select
              aria-label="Voice narration language"
              value={voiceLang}
              onChange={(e) => handleVoiceLangChange(e.target.value as VoiceLanguage)}
              className={`rounded-full border px-2.5 py-1 text-xs font-medium bg-slate-900 focus:outline-none ${
                voiceLang !== 'off'
                  ? 'border-cyan-500/40 text-cyan-300'
                  : 'border-slate-700 text-slate-400'
              }`}
            >
              <option value="both">Voice: EN + हिन्दी</option>
              <option value="en">Voice: English</option>
              <option value="hi">Voice: हिन्दी</option>
              <option value="off">Voice: Off</option>
            </select>

            {/* Live WS connection indicator */}
            <div
              data-testid="ws-status-indicator"
              className={`inline-flex items-center gap-2 px-2.5 py-1 rounded-full border text-xs font-medium ${statusMeta.pill}`}
            >
              <span className={`h-2 w-2 rounded-full ${statusMeta.dot}`} />
              <span className="hidden sm:inline">{statusMeta.label}</span>
            </div>

            {user && (
              <div className="flex items-center gap-2.5 pl-2 border-l border-slate-800">
                <div className="hidden md:block text-right">
                  <div className="text-xs font-medium text-slate-200 truncate max-w-[180px]">
                    {user.email}
                  </div>
                  <div className="text-[11px] text-cyan-400 uppercase tracking-wider">
                    {ROLE_LABELS[user.role]}
                  </div>
                </div>
                <span className="md:hidden text-xs px-2 py-0.5 rounded bg-slate-800 text-cyan-300 uppercase">
                  {ROLE_LABELS[user.role]}
                </span>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors"
                >
                  Logout
                </button>
              </div>
            )}
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 overflow-x-hidden">
          <Outlet />
        </main>

        {globalToast && (
          <div className="fixed bottom-4 right-4 z-50 max-w-sm bg-slate-900 border border-rose-500/50 rounded-xl p-3.5 shadow-2xl flex items-start gap-3">
            <SeverityBadge severity={globalToast.severity} />
            <div className="min-w-0 flex-1 text-xs">
              <div className="font-semibold text-slate-100 truncate">
                {globalToast.camera_name} • {globalToast.zone_name}
              </div>
              <div className="text-slate-400 mt-0.5">
                Intrusion Track #{globalToast.track_id}
              </div>
            </div>
            <button
              type="button"
              onClick={() => setGlobalToast(null)}
              className="text-xs text-slate-400 hover:text-slate-100"
            >
              ✕
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
