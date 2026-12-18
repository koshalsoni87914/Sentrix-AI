export type UserRole = 'admin' | 'security_operator' | 'viewer'

export type Severity = 'low' | 'medium' | 'high'

export type EventStatus = 'new' | 'acknowledged' | 'resolved' | 'false_positive'

export type NotificationChannel = 'telegram' | 'email'

export interface LoginRequest {
  email: string
  password: string
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
}

export interface User {
  id: string
  email: string
  role: UserRole
  is_active: boolean
  created_at: string
}

export interface UserCreate {
  email: string
  password: string
  role: UserRole
  is_active?: boolean
}

export interface UserUpdate {
  email?: string
  password?: string
  role?: UserRole
  is_active?: boolean
}

export interface Camera {
  id: string
  name: string
  rtsp_url: string
  location: string | null
  is_enabled: boolean
  status: string
  last_seen_at: string | null
  fps: number
  last_frame_at: string | null
  inference_fps: number
  confidence_threshold: number
}

export interface CameraCreate {
  name: string
  rtsp_url: string
  location?: string | null
  is_enabled?: boolean
  inference_fps?: number
  confidence_threshold?: number
}

export interface CameraUpdate {
  name?: string
  rtsp_url?: string
  location?: string | null
  is_enabled?: boolean
  status?: string
  inference_fps?: number
  confidence_threshold?: number
}

export interface CameraHealth {
  camera_id: string
  status: string
  is_enabled: boolean
  fps: number
  last_frame_at: string | null
  last_seen_at: string | null
  subscribers: number
}

export interface CameraConnectionTestResponse {
  success: boolean
  width: number | null
  height: number | null
  detail: string
}

export interface ZoneSchedule {
  start?: string
  end?: string
  days?: Array<string | number>
  mode?: string
  always?: boolean
}

export interface Zone {
  id: string
  camera_id: string
  name: string
  polygon: number[][]
  severity: Severity
  schedule: ZoneSchedule | null
  dwell_seconds: number
  is_enabled: boolean
}

export interface ZoneCreate {
  camera_id: string
  name: string
  polygon: number[][]
  severity?: Severity
  schedule?: ZoneSchedule | null
  dwell_seconds?: number
  is_enabled?: boolean
}

export interface ZoneUpdate {
  name?: string
  polygon?: number[][]
  severity?: Severity
  schedule?: ZoneSchedule | null
  dwell_seconds?: number
  is_enabled?: boolean
}

export interface IntrusionEvent {
  id: string
  camera_id: string
  zone_id: string | null
  track_id: number
  confidence: number
  severity: Severity
  status: EventStatus
  detected_at: string
  snapshot_key: string | null
  annotated_key: string | null
  acknowledged_by: string | null
  acknowledged_at: string | null
  notes: string | null
  snapshot_url?: string | null
  annotated_url?: string | null
}

export interface EventUpdate {
  status?: EventStatus
  notes?: string | null
}

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface ActivityLog {
  id: string
  actor_id: string | null
  type: string
  message: string
  metadata: Record<string, unknown> | null
  created_at: string
}

export interface NotificationSetting {
  id: string
  channel: NotificationChannel
  target: string
  is_enabled: boolean
  min_severity: Severity
}

export interface NotificationSettingInput {
  channel: NotificationChannel
  target: string
  is_enabled: boolean
  min_severity: Severity
}

export interface RetentionSettings {
  retention_days: number
}

export interface LiveAlertPayload {
  type: 'intrusion.alert'
  event: {
    id: string
    camera_id: string
    camera_name: string
    zone_id: string | null
    zone_name: string
    track_id: number
    confidence: number
    severity: Severity
    status: EventStatus
    detected_at: string
    snapshot_key: string | null
    annotated_key: string | null
    snapshot_url: string | null
  }
}
