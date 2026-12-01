const configuredBase = import.meta.env.VITE_API_BASE_URL

export const apiBaseUrl =
  typeof configuredBase === 'string' && configuredBase.length > 0
    ? configuredBase.replace(/\/$/, '')
    : 'http://127.0.0.1:8000'

export type HealthResponse = {
  status: string
}

function isHealthResponse(value: unknown): value is HealthResponse {
  if (typeof value !== 'object' || value === null || !('status' in value)) {
    return false
  }
  return typeof value.status === 'string'
}

export async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch(`${apiBaseUrl}/health`)
  if (!response.ok) {
    throw new Error(`Health check failed with status ${response.status}`)
  }
  const body: unknown = await response.json()
  if (!isHealthResponse(body)) {
    throw new Error('Health check returned an unexpected payload')
  }
  return body
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const isFormData = typeof FormData !== 'undefined' && init?.body instanceof FormData
  const response = await fetch(`${apiBaseUrl}${path}`, {
    ...init,
    headers: {
      Accept: 'application/json',
      ...(init?.body === undefined || isFormData ? {} : { 'Content-Type': 'application/json' }),
      ...init?.headers,
    },
  })
  if (response.status === 204) {
    return undefined as T
  }
  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const error =
      typeof body === 'object' && body !== null && 'error' in body
        ? body.error
        : undefined
    const record = typeof error === 'object' && error !== null ? error : {}
    const code = 'code' in record && typeof record.code === 'string' ? record.code : 'HTTP_ERROR'
    const message =
      'message' in record && typeof record.message === 'string' ? record.message : 'Request failed'
    throw new ApiError(response.status, code, message)
  }
  return body as T
}
