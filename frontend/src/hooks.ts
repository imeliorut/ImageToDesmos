import { useEffect, useState } from 'react'

const DESMOS_VERSION = 'v1.11'
let desmosPromise: Promise<void> | null = null

/** Load the Desmos calculator script once; resolves when `window.Desmos` is ready. */
function loadDesmos(apiKey: string): Promise<void> {
  if (window.Desmos) return Promise.resolve()
  desmosPromise ??= new Promise<void>((resolve, reject) => {
    const script = document.createElement('script')
    script.src = `https://www.desmos.com/api/${DESMOS_VERSION}/calculator.js?apiKey=${encodeURIComponent(apiKey)}`
    script.async = true
    script.onload = () => resolve()
    script.onerror = () => {
      desmosPromise = null
      script.remove()
      reject(new Error('Could not load the Desmos calculator'))
    }
    document.head.appendChild(script)
  })
  return desmosPromise
}

export function useDesmos(apiKey: string | undefined): { ready: boolean; error: string | null } {
  const [state, setState] = useState({ ready: !!window.Desmos, error: null as string | null })
  useEffect(() => {
    if (!apiKey) return
    let cancelled = false
    loadDesmos(apiKey).then(
      () => !cancelled && setState({ ready: true, error: null }),
      (e: Error) => !cancelled && setState({ ready: false, error: e.message }),
    )
    return () => {
      cancelled = true
    }
  }, [apiKey])
  return state
}

export function useDebounced<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), delayMs)
    return () => clearTimeout(id)
  }, [value, delayMs])
  return debounced
}
