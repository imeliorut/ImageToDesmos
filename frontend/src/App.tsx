import { useCallback, useEffect, useState } from 'react'
import { fetchConfig, traceImage } from './api.ts'
import DesmosGraph from './components/DesmosGraph.tsx'
import DropZone from './components/DropZone.tsx'
import SettingsPanel from './components/SettingsPanel.tsx'
import { useDebounced, useDesmos } from './hooks.ts'
import { CURVES, MODES } from './settingsSchema.ts'
import type { AppConfig, Curve, Mode, Settings, TraceResult } from './types.ts'
import { validateImage } from './validation.ts'

type CopyFormat = 'lists' | 'expressions'

interface Upload {
  file: File
  url: string
}

/** The outcome of the most recent finished request, tagged with what it was for. */
interface Outcome {
  upload: Upload
  settings: Settings
  error?: string
}

export default function App() {
  const [config, setConfig] = useState<AppConfig | null>(null)
  const [configError, setConfigError] = useState<string | null>(null)
  const desmos = useDesmos(config?.desmosApiKey)

  const [upload, setUpload] = useState<Upload | null>(null)
  const [curve, setCurve] = useState<Curve>('bezier')
  const [mode, setMode] = useState<Mode>('edges')
  // Each curve type + mode remembers its own tweaks, so switching back and forth is lossless.
  const [allSettings, setAllSettings] = useState<AppConfig['defaults'] | null>(null)
  const settings = allSettings?.[curve][mode] ?? null
  const debouncedSettings = useDebounced(settings, 350)

  const [result, setResult] = useState<TraceResult | null>(null)
  const [outcome, setOutcome] = useState<Outcome | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [showImage, setShowImage] = useState(false)
  const [copyFormat, setCopyFormat] = useState<CopyFormat>('lists')
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    fetchConfig().then(
      (c) => {
        setConfig(c)
        setAllSettings(structuredClone(c.defaults))
      },
      (e: Error) => setConfigError(e.message),
    )
  }, [])

  // Re-trace whenever the image or (debounced) settings change.
  useEffect(() => {
    if (!upload || !debouncedSettings) return
    const controller = new AbortController()
    traceImage(upload.file, debouncedSettings, controller.signal).then(
      (r) => {
        setResult(r)
        setOutcome({ upload, settings: debouncedSettings })
      },
      (e: Error) => {
        if (e.name !== 'AbortError') setOutcome({ upload, settings: debouncedSettings, error: e.message })
      },
    )
    return () => controller.abort()
  }, [upload, debouncedSettings])

  const busy = !!upload && (outcome?.upload !== upload || outcome.settings !== settings)
  const traceError = !busy ? outcome?.error : undefined
  const error = notice ?? traceError

  const chooseFile = useCallback(
    (file: File | null) => {
      if (upload) URL.revokeObjectURL(upload.url)
      setUpload(file && { file, url: URL.createObjectURL(file) })
      setNotice(null)
      if (!file) setResult(null)
    },
    [upload],
  )

  // Paste an image from the clipboard anywhere on the page.
  useEffect(() => {
    if (!config) return
    const onPaste = (e: ClipboardEvent) => {
      const pasted = Array.from(e.clipboardData?.files ?? []).find((f) => f.type.startsWith('image/'))
      if (!pasted) return
      const problem = validateImage(pasted, config.maxUploadMb)
      if (problem) setNotice(problem)
      else chooseFile(pasted)
    }
    window.addEventListener('paste', onPaste)
    return () => window.removeEventListener('paste', onPaste)
  }, [config, chooseFile])

  const setModeSettings = (next: Settings) =>
    setAllSettings((all) => all && { ...all, [curve]: { ...all[curve], [mode]: next } })

  const updateSettings = (patch: Partial<Settings>) => {
    setNotice(null)
    if (settings) setModeSettings({ ...settings, ...patch })
  }

  const resetSettings = () => config && setModeSettings(structuredClone(config.defaults[curve][mode]))

  const copyEquations = async (): Promise<boolean> => {
    if (!result) return false
    const lines = copyFormat === 'lists' ? result.listExpressions : result.expressions
    try {
      await navigator.clipboard.writeText(lines.join('\n'))
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
      return true
    } catch {
      setNotice('Could not access the clipboard.')
      return false
    }
  }

  // Websites can't type into desmos.com, so the closest thing to "open with these
  // equations" is to copy them and open Desmos, ready for Ctrl+V. The copy has to
  // finish first: browsers refuse clipboard writes once the new tab takes focus.
  // The click's user activation lasts a few seconds, long enough for window.open.
  const copyAndOpenDesmos = async () => {
    if (await copyEquations()) window.open('https://www.desmos.com/calculator', '_blank', 'noopener')
  }

  if (configError) {
    return <div className="fullscreen-message">Could not reach the server: {configError}</div>
  }

  const modeInfo = MODES.find((m) => m.id === mode)!
  const curveInfo = CURVES.find((c) => c.id === curve)!
  const breakdown =
    result && result.settings.curve === 'conic'
      ? ` (${Object.entries(result.kinds)
          .sort((a, b) => b[1] - a[1])
          .map(([kind, n]) => `${n} ${kind}${n === 1 ? '' : 's'}`)
          .join(', ')})`
      : ''

  return (
    <div className="app">
      <aside className="sidebar">
        <header className="brand">
          <h1>Image to Desmos</h1>
          <p>Turn any image into Bezier curves for the Desmos graphing calculator.</p>
        </header>

        <DropZone
          file={upload?.file ?? null}
          previewUrl={upload?.url ?? null}
          maxUploadMb={config?.maxUploadMb ?? 16}
          onFile={chooseFile}
          onError={setNotice}
        />

        <section className="panel">
          <h2>Draw with</h2>
          <div className="segmented segmented--2" role="radiogroup" aria-label="Curve type">
            {CURVES.map((c) => (
              <button
                key={c.id}
                type="button"
                role="radio"
                aria-checked={curve === c.id}
                className={curve === c.id ? 'active' : ''}
                onClick={() => setCurve(c.id)}
              >
                {c.label}
              </button>
            ))}
          </div>
          <p className="field__hint">{curveInfo.description}</p>
        </section>

        <section className="panel">
          <h2>Trace</h2>
          <div className="segmented" role="radiogroup" aria-label="Tracing mode">
            {MODES.map((m) => (
              <button
                key={m.id}
                type="button"
                role="radio"
                aria-checked={mode === m.id}
                className={mode === m.id ? 'active' : ''}
                onClick={() => setMode(m.id)}
              >
                {m.label}
              </button>
            ))}
          </div>
          <p className="field__hint">{modeInfo.description}</p>
        </section>

        {settings && <SettingsPanel settings={settings} onChange={updateSettings} onReset={resetSettings} />}
      </aside>

      <main className="workspace">
        <div className="toolbar">
          <div className="status" aria-live="polite">
            {error ? (
              <span className="status__error">{error}</span>
            ) : busy ? (
              <span className="status__busy">Tracing…</span>
            ) : result ? (
              <span>
                <strong>{result.segmentCount.toLocaleString()}</strong>{' '}
                {result.settings.curve === 'conic' ? 'pieces' : 'curves'}
                {breakdown} · {result.width}×{result.height}px · {result.elapsedMs} ms
              </span>
            ) : (
              <span className="status__muted">Upload an image to get started</span>
            )}
          </div>
          <label className="checkbox">
            <input
              type="checkbox"
              checked={showImage}
              disabled={!result}
              onChange={(e) => setShowImage(e.target.checked)}
            />
            Show original
          </label>
          <select
            value={copyFormat}
            onChange={(e) => setCopyFormat(e.target.value as CopyFormat)}
            aria-label="Copy format"
          >
            <option value="lists">Compact (list form)</option>
            <option value="expressions">One expression per curve</option>
          </select>
          <button type="button" className="primary" disabled={!result} onClick={copyEquations}>
            {copied ? 'Copied!' : 'Copy equations'}
          </button>
          <button
            type="button"
            className="button"
            disabled={!result}
            onClick={copyAndOpenDesmos}
            title="Copies the equations and opens desmos.com. Press Ctrl+V there to paste them."
          >
            Copy &amp; open Desmos ↗
          </button>
        </div>

        {desmos.ready ? (
          <DesmosGraph result={result} imageUrl={upload?.url ?? null} showImage={showImage} />
        ) : (
          <div className="graph graph--placeholder">{desmos.error ?? 'Loading calculator…'}</div>
        )}
      </main>
    </div>
  )
}
