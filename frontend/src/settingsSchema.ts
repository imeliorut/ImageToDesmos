import type { Curve, Mode, Settings } from './types.ts'

export const CURVES: { id: Curve; label: string; description: string }[] = [
  {
    id: 'bezier',
    label: 'Bezier curves',
    description: 'Cubic Bezier curves as parametric equations. The most accurate option, with the fewest pieces.',
  },
  {
    id: 'conic',
    label: 'Conic sections',
    description:
      'Only ellipse, parabola and hyperbola arcs (plus straight lines), each written as an implicit equation Ax² + Bxy + Cy² + Dx + Ey + F = 0 with a restriction.',
  },
]

export const MODES: { id: Mode; label: string; description: string }[] = [
  {
    id: 'edges',
    label: 'Edges',
    description: 'Traces the edges between light and dark areas. Best for photos.',
  },
  {
    id: 'centerline',
    label: 'Centerline',
    description: 'Follows the middle of each dark stroke. Best for drawings, sketches and handwriting.',
  },
  {
    id: 'outline',
    label: 'Outline',
    description: 'Outlines filled dark shapes. Best for logos, silhouettes and text.',
  },
]

type NumericKey = {
  [K in keyof Settings]: Settings[K] extends number ? K : never
}[keyof Settings]

export interface SliderSpec {
  key: NumericKey
  label: string
  hint: string
  min: number
  max: number
  step: number
  unit?: string
  modes: Mode[]
  /** Curve types this slider applies to (all when omitted). */
  curves?: Curve[]
  advanced?: boolean
}

const ALL: Mode[] = ['edges', 'centerline', 'outline']
const STROKES: Mode[] = ['edges', 'centerline']

export const SLIDERS: SliderSpec[] = [
  {
    key: 'max_size',
    label: 'Resolution',
    hint: 'The image is scaled down to this size first. Higher keeps more detail but makes more curves.',
    min: 200, max: 2000, step: 50, unit: 'px', modes: ALL,
  },
  {
    key: 'blur',
    label: 'Blur',
    hint: 'Smooths out noise and texture (grass, hair, paper grain) before tracing.',
    min: 0, max: 5, step: 0.1, modes: ALL,
  },
  {
    key: 'edge_high',
    label: 'Edge strength',
    hint: 'How strong a contrast must be to start an edge. Lower finds more edges.',
    min: 10, max: 500, step: 5, modes: ['edges'],
  },
  {
    key: 'edge_low',
    label: 'Edge continuation',
    hint: 'How weak an edge can get while still continuing an existing one. Lower makes longer, more connected lines.',
    min: 0, max: 500, step: 5, modes: ['edges'],
  },
  {
    key: 'min_length',
    label: 'Ignore small details',
    hint: 'Drops curves (or pieces) smaller than this. Raise it to remove speckle noise.',
    min: 0, max: 100, step: 1, unit: 'px', modes: ALL,
  },
  {
    key: 'tolerance',
    label: 'Curve tolerance',
    hint: 'How far a curve may stray from the traced pixels. Higher means fewer, smoother curves.',
    min: 0.2, max: 5, step: 0.1, unit: 'px', modes: STROKES, advanced: true,
  },
  {
    key: 'tolerance',
    label: 'Curve tolerance',
    hint: 'How far a conic arc may stray from the traced outline. Higher means fewer arcs.',
    min: 0.2, max: 5, step: 0.1, unit: 'px', modes: ['outline'], curves: ['conic'], advanced: true,
  },
  {
    key: 'tolerance',
    label: 'Curve tolerance',
    hint: 'How aggressively potrace merges curves together. Higher means fewer curves.',
    min: 0, max: 2, step: 0.05, modes: ['outline'], curves: ['bezier'], advanced: true,
  },
  {
    key: 'smoothing',
    label: 'Line smoothing',
    hint: 'Irons out pixel staircase wobble before fitting curves.',
    min: 0, max: 3, step: 0.1, unit: 'px', modes: STROKES, advanced: true,
  },
  {
    key: 'corner_angle',
    label: 'Corner angle',
    hint: 'Turns sharper than this are kept as sharp corners; gentler turns become smooth curves.',
    min: 10, max: 180, step: 5, unit: '°', modes: STROKES, advanced: true,
  },
  {
    key: 'alphamax',
    label: 'Corner roundness',
    hint: '0 makes every turn a sharp corner; higher values round more of them off.',
    min: 0, max: 1.34, step: 0.01, modes: ['outline'], advanced: true,
  },
]

/** Modes where the image is split into ink / background by a brightness threshold. */
export const THRESHOLD_MODES: Mode[] = ['centerline', 'outline']
