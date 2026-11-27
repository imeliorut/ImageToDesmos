import { useEffect, useRef } from 'react'
import type { TraceResult } from '../types.ts'

interface Props {
  result: TraceResult | null
  imageUrl: string | null
  showImage: boolean
}

const CURVE_COLOR = '#2d70b3'
const MARGIN = 0.05
/** Matches list definitions such as  a_{1}=\left[...\right]  (as opposed to drawable equations). */
const LIST_DEFINITION = /^[a-z]_\{\w+\}=\\left\[/

/** Fit the image into the graph viewport with equal x/y scale and a small margin. */
function fitBounds(calc: Desmos.Calculator, el: HTMLElement, width: number, height: number) {
  const aspect = el.clientWidth / Math.max(1, el.clientHeight)
  let w = width * (1 + 2 * MARGIN)
  let h = height * (1 + 2 * MARGIN)
  if (w / h > aspect) h = w / aspect
  else w = h * aspect
  calc.setMathBounds({
    left: width / 2 - w / 2,
    right: width / 2 + w / 2,
    bottom: height / 2 - h / 2,
    top: height / 2 + h / 2,
  })
}

export default function DesmosGraph({ result, imageUrl, showImage }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const calculator = useRef<Desmos.Calculator | null>(null)

  useEffect(() => {
    const calc = Desmos.GraphingCalculator(container.current!, {
      expressionsCollapsed: true,
      settingsMenu: false,
      zoomButtons: true,
      border: false,
    })
    calculator.current = calc
    return () => {
      calc.destroy()
      calculator.current = null
    }
  }, [])

  // Rebuild the graph's expressions. Images can only be added through setState
  // (setExpression ignores them), and the state carries the current viewport,
  // so toggling the image keeps the user's pan/zoom.
  const shownResult = useRef<TraceResult | null>(null)
  useEffect(() => {
    const calc = calculator.current
    if (!calc) return
    const list: Desmos.ExpressionState[] = []
    if (result && imageUrl && showImage) {
      list.push({
        type: 'image',
        id: 'source-image',
        image_url: imageUrl,
        width: String(result.width),
        height: String(result.height),
        center: `\\left(${result.width / 2},${result.height / 2}\\right)`,
        opacity: '0.35',
      })
    }
    result?.listExpressions.forEach((latex, i) =>
      list.push({
        type: 'expression',
        id: `e${i}`,
        latex,
        color: CURVE_COLOR,
        lineWidth: '2',
        // The list definitions are just data; keep them out of the way.
        secret: LIST_DEFINITION.test(latex),
      }),
    )
    const state = calc.getState()
    state.expressions.list = list
    calc.setState(state, { allowUndo: false })

    if (result && result !== shownResult.current) {
      fitBounds(calc, container.current!, result.width, result.height)
    }
    shownResult.current = result
  }, [result, imageUrl, showImage])

  return <div ref={container} className="graph" />
}
