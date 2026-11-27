export type Mode = 'edges' | 'centerline' | 'outline'

/** Tracing settings, mirroring backend/tracing.py TraceSettings. */
export interface Settings {
  mode: Mode
  max_size: number
  blur: number
  edge_low: number
  edge_high: number
  threshold: number
  invert: boolean
  min_length: number
  tolerance: number
  smoothing: number
  corner_angle: number
  alphamax: number
}

export interface AppConfig {
  desmosApiKey: string
  maxUploadMb: number
  defaults: Record<Mode, Settings>
}

export interface TraceResult {
  expressions: string[]
  listExpressions: string[]
  segmentCount: number
  width: number
  height: number
  elapsedMs: number
  settings: Settings
}
