// Minimal typings for the parts of the Desmos API this app uses.
// https://www.desmos.com/api/v1.11/docs/index.html

declare namespace Desmos {
  interface ExpressionState {
    id?: string
    type?: 'expression' | 'image'
    latex?: string
    color?: string
    lineWidth?: number | string
    hidden?: boolean
    secret?: boolean
    image_url?: string
    width?: string
    height?: string
    center?: string
    opacity?: number | string
  }

  interface GraphState {
    expressions: { list: ExpressionState[] }
    [key: string]: unknown
  }

  interface Calculator {
    getState(): GraphState
    setState(state: GraphState, options?: { allowUndo?: boolean }): void
    setMathBounds(bounds: { left: number; right: number; bottom: number; top: number }): void
    destroy(): void
  }

  function GraphingCalculator(element: HTMLElement, options?: Record<string, unknown>): Calculator
}

interface Window {
  Desmos?: typeof Desmos
}
