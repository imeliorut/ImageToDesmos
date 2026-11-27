import type { AppConfig, Settings, TraceResult } from './types.ts'

async function readJson<T>(response: Response): Promise<T> {
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(body?.error ?? `Request failed (${response.status})`)
  }
  return body as T
}

export async function fetchConfig(): Promise<AppConfig> {
  return readJson<AppConfig>(await fetch('/api/config'))
}

export async function traceImage(file: File, settings: Settings, signal?: AbortSignal): Promise<TraceResult> {
  const form = new FormData()
  form.append('file', file)
  form.append('settings', JSON.stringify(settings))
  return readJson<TraceResult>(await fetch('/api/trace', { method: 'POST', body: form, signal }))
}
