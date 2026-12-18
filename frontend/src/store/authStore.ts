import { create } from 'zustand'

import { authApi } from '../api/endpoints'
import type { User } from '../types/api'

const ACCESS_TOKEN_KEY = 'sentrix_access_token'
const REFRESH_TOKEN_KEY = 'sentrix_refresh_token'

interface AuthState {
  accessToken: string | null
  refreshToken: string | null
  user: User | null
  isInitialized: boolean
  isLoading: boolean
  setTokens: (accessToken: string, refreshToken: string) => void
  setUser: (user: User | null) => void
  clearAuth: () => void
  hydrate: () => Promise<void>
  login: (email: string, password: string) => Promise<void>
  logout: () => void
}

function loadStoredToken(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function persistTokens(accessToken: string | null, refreshToken: string | null): void {
  try {
    if (accessToken) {
      localStorage.setItem(ACCESS_TOKEN_KEY, accessToken)
    } else {
      localStorage.removeItem(ACCESS_TOKEN_KEY)
    }
    if (refreshToken) {
      localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken)
    } else {
      localStorage.removeItem(REFRESH_TOKEN_KEY)
    }
  } catch {
    // Ignore storage errors in restricted contexts
  }
}

export const useAuthStore = create<AuthState>((set, get) => ({
  accessToken: loadStoredToken(ACCESS_TOKEN_KEY),
  refreshToken: loadStoredToken(REFRESH_TOKEN_KEY),
  user: null,
  isInitialized: false,
  isLoading: false,

  setTokens: (accessToken, refreshToken) => {
    persistTokens(accessToken, refreshToken)
    set({ accessToken, refreshToken })
  },

  setUser: (user) => set({ user }),

  clearAuth: () => {
    persistTokens(null, null)
    set({ accessToken: null, refreshToken: null, user: null, isInitialized: true })
  },

  hydrate: async () => {
    const { accessToken, refreshToken } = get()
    if (!accessToken && !refreshToken) {
      set({ isInitialized: true, user: null })
      return
    }
    set({ isLoading: true })
    try {
      const user = await authApi.me()
      set({ user, isInitialized: true, isLoading: false })
    } catch {
      persistTokens(null, null)
      set({ accessToken: null, refreshToken: null, user: null, isInitialized: true, isLoading: false })
    }
  },

  login: async (email, password) => {
    set({ isLoading: true })
    try {
      const tokens = await authApi.login({ email, password })
      persistTokens(tokens.access_token, tokens.refresh_token)
      set({ accessToken: tokens.access_token, refreshToken: tokens.refresh_token })
      const user = await authApi.me()
      set({ user, isInitialized: true, isLoading: false })
    } catch (error) {
      set({ isLoading: false })
      throw error
    }
  },

  logout: () => {
    get().clearAuth()
  },
}))
