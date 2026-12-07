import { Asset, DashboardSummary, DetectionEvent, DetectionRule, DetectionSummary, Sensor, SimulatorStatus, TelemetryRecord } from './types'

export const API_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'
async function request<T>(path: string, init?: RequestInit): Promise<T> { const res = await fetch(`${API_URL}${path}`, { headers: { 'Content-Type': 'application/json' }, ...init }); if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `Request failed (${res.status})`); return res.json() }
export const api = {
  summary: () => request<DashboardSummary>('/api/v1/dashboard/summary'),
  assets: () => request<Asset[]>('/api/v1/assets'),
  sensors: () => request<Sensor[]>('/api/v1/sensors'),
  latest: () => request<TelemetryRecord[]>('/api/v1/telemetry/latest?limit=160'),
  status: () => request<SimulatorStatus>('/api/v1/simulator/status'),
  history: () => request<{ items: TelemetryRecord[] }>('/api/v1/telemetry/history?page_size=100'),
  simulator: (action: 'start' | 'stop' | 'pause' | 'resume', scenario?: string) => request<SimulatorStatus>(`/api/v1/simulator/${action}`, { method: 'POST', body: scenario ? JSON.stringify({ scenario }) : undefined }),
  registerSensor: (body: { id: string; name: string; asset_id: string; measurement_types: string[] }) => request<Sensor>('/api/v1/sensors', { method: 'POST', body: JSON.stringify(body) }),
  patchSensor: (id: string, body: Partial<Sensor>) => request<Sensor>(`/api/v1/sensors/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  detectionSummary: () => request<DetectionSummary>('/api/v1/detect/summary'),
  detectionEvents: (params = '') => request<{ items: DetectionEvent[]; total: number; page: number; page_size: number }>(`/api/v1/detect/events?page_size=100${params}`),
  detectionRules: () => request<DetectionRule[]>('/api/v1/detect/rules'),
  acknowledgeDetection: (id: string) => request<DetectionEvent>(`/api/v1/detect/events/${id}/acknowledge`, { method: 'POST' }),
  evaluateDetection: () => request('/api/v1/detect/evaluate', { method: 'POST' }),
}
