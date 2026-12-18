import type {
  ActivityLog,
  Camera,
  CameraConnectionTestResponse,
  CameraCreate,
  CameraHealth,
  CameraUpdate,
  EventStatus,
  EventUpdate,
  IntrusionEvent,
  LoginRequest,
  NotificationSetting,
  NotificationSettingInput,
  PaginatedResponse,
  RetentionSettings,
  Severity,
  TokenResponse,
  User,
  UserCreate,
  UserUpdate,
  Zone,
  ZoneCreate,
  ZoneUpdate,
} from '../types/api'
import { apiClient } from './client'

export const authApi = {
  async login(payload: LoginRequest): Promise<TokenResponse> {
    const { data } = await apiClient.post<TokenResponse>('/auth/login', payload)
    return data
  },
  async refresh(refreshToken: string): Promise<TokenResponse> {
    const { data } = await apiClient.post<TokenResponse>('/auth/refresh', {
      refresh_token: refreshToken,
    })
    return data
  },
  async me(): Promise<User> {
    const { data } = await apiClient.get<User>('/auth/me')
    return data
  },
}

export const camerasApi = {
  async list(): Promise<Camera[]> {
    const { data } = await apiClient.get<Camera[]>('/cameras')
    return data
  },
  async get(id: string): Promise<Camera> {
    const { data } = await apiClient.get<Camera>(`/cameras/${id}`)
    return data
  },
  async create(payload: CameraCreate): Promise<Camera> {
    const { data } = await apiClient.post<Camera>('/cameras', payload)
    return data
  },
  async update(id: string, payload: CameraUpdate): Promise<Camera> {
    const { data } = await apiClient.patch<Camera>(`/cameras/${id}`, payload)
    return data
  },
  async remove(id: string): Promise<void> {
    await apiClient.delete(`/cameras/${id}`)
  },
  async testConnection(id: string): Promise<CameraConnectionTestResponse> {
    const { data } = await apiClient.post<CameraConnectionTestResponse>(
      `/cameras/${id}/test-connection`,
    )
    return data
  },
  async health(id: string): Promise<CameraHealth> {
    const { data } = await apiClient.get<CameraHealth>(`/cameras/${id}/health`)
    return data
  },
  async fetchSnapshotBlob(id: string): Promise<Blob> {
    const { data } = await apiClient.get<Blob>(`/cameras/${id}/snapshot`, {
      responseType: 'blob',
    })
    return data
  },
}

export const zonesApi = {
  async list(cameraId?: string): Promise<Zone[]> {
    const { data } = await apiClient.get<Zone[]>('/zones', {
      params: cameraId ? { camera_id: cameraId } : undefined,
    })
    return data
  },
  async create(payload: ZoneCreate): Promise<Zone> {
    const { data } = await apiClient.post<Zone>('/zones', payload)
    return data
  },
  async update(id: string, payload: ZoneUpdate): Promise<Zone> {
    const { data } = await apiClient.patch<Zone>(`/zones/${id}`, payload)
    return data
  },
  async remove(id: string): Promise<void> {
    await apiClient.delete(`/zones/${id}`)
  },
}

export interface EventFilters {
  start_date?: string
  end_date?: string
  camera_id?: string
  zone_id?: string
  severity?: Severity
  status?: EventStatus
  page?: number
  page_size?: number
}

export const eventsApi = {
  async list(filters?: EventFilters): Promise<PaginatedResponse<IntrusionEvent>> {
    const { data } = await apiClient.get<PaginatedResponse<IntrusionEvent>>('/events', {
      params: filters,
    })
    return data
  },
  async update(id: string, payload: EventUpdate): Promise<IntrusionEvent> {
    const { data } = await apiClient.patch<IntrusionEvent>(`/events/${id}`, payload)
    return data
  },
  async exportCsv(filters?: EventFilters): Promise<Blob> {
    const { data } = await apiClient.get<Blob>('/events/export.csv', {
      params: filters,
      responseType: 'blob',
    })
    return data
  },
}

export interface LogFilters {
  type?: string
  actor_id?: string
  start_date?: string
  end_date?: string
  search?: string
  page?: number
  page_size?: number
}

export const logsApi = {
  async list(filters?: LogFilters): Promise<PaginatedResponse<ActivityLog>> {
    const { data } = await apiClient.get<PaginatedResponse<ActivityLog>>('/logs', {
      params: filters,
    })
    return data
  },
}

export const usersApi = {
  async list(): Promise<User[]> {
    const { data } = await apiClient.get<User[]>('/users')
    return data
  },
  async create(payload: UserCreate): Promise<User> {
    const { data } = await apiClient.post<User>('/users', payload)
    return data
  },
  async update(id: string, payload: UserUpdate): Promise<User> {
    const { data } = await apiClient.patch<User>(`/users/${id}`, payload)
    return data
  },
  async remove(id: string): Promise<void> {
    await apiClient.delete(`/users/${id}`)
  },
}

export const settingsApi = {
  async listNotifications(): Promise<NotificationSetting[]> {
    const { data } = await apiClient.get<NotificationSetting[]>('/settings/notifications')
    return data
  },
  async saveNotifications(settings: NotificationSettingInput[]): Promise<NotificationSetting[]> {
    const { data } = await apiClient.put<NotificationSetting[]>('/settings/notifications', {
      settings,
    })
    return data
  },
  async getRetention(): Promise<RetentionSettings> {
    const { data } = await apiClient.get<RetentionSettings>('/settings/retention')
    return data
  },
  async updateRetention(retentionDays: number): Promise<RetentionSettings> {
    const { data } = await apiClient.put<RetentionSettings>('/settings/retention', {
      retention_days: retentionDays,
    })
    return data
  },
}
