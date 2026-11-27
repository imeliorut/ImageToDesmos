export type Mode = 'edges' | 'centerline' | 'outline'
export type Curve = 'bezier' | 'conic'

/** Tracing settings, mirroring backend/tracing.py TraceSettings. */
export interface Settings {
  curve: Curve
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
  defaults: Record<Curve, Record<Mode, Settings>>
}

export interface TraceResult {
  expressions: string[]
  listExpressions: string[]
  segmentCount: number
  /** Pieces by type: bezier, or ellipse / parabola / hyperbola / line. */
  kinds: Record<string, number>
  width: number
  height: number
  elapsedMs: number
  settings: Settings
}
