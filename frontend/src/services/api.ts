/** Typed client for the Quorvia backend. Keep payload checks at this boundary. */

export type Environment = 'development' | 'test' | 'production'

export interface HealthResponse {
  status: 'ok'
  service: string
  version: string
  environment: Environment
}

function resolveApiBaseUrl(): string {
  const configured: unknown = import.meta.env.VITE_API_BASE_URL
  if (typeof configured === 'string' && configured.trim().length > 0) {
    return configured.trim().replace(/\/+$/, '')
  }
  return '/api'
}

const API_BASE_URL = resolveApiBaseUrl()
const ENVIRONMENTS: readonly string[] = ['development', 'test', 'production']

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isHealthResponse(value: unknown): value is HealthResponse {
  if (!isRecord(value)) {
    return false
  }

  return (
    value.status === 'ok' &&
    typeof value.service === 'string' &&
    typeof value.version === 'string' &&
    typeof value.environment === 'string' &&
    ENVIRONMENTS.includes(value.environment)
  )
}

export async function fetchHealth(signal: AbortSignal): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE_URL}/v1/health`, {
    method: 'GET',
    headers: { Accept: 'application/json' },
    credentials: 'omit',
    cache: 'no-store',
    signal,
  })

  if (!response.ok) {
    throw new Error(`Health check failed with HTTP ${response.status}`)
  }

  const payload: unknown = await response.json()
  if (!isHealthResponse(payload)) {
    throw new Error('Health check returned an unexpected payload')
  }

  return payload
}
