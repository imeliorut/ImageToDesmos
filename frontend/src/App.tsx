import { useCallback, useEffect, useState } from 'react'
import { fetchConfig, traceImage } from './api.ts'
import DesmosGraph from './components/DesmosGraph.tsx'
import DropZone from './components/DropZone.tsx'
import SettingsPanel from './components/SettingsPanel.tsx'
import { useDebounced, useDesmos } from './hooks.ts'
import { MODES } from './settingsSchema.ts'
import type { AppConfig, Mode, Settings, TraceResult } from './types.ts'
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
  const [mode, setMode] = useState<Mode>('edges')
  // Each mode remembers its own tweaks, so switching back and forth is lossless.
  const [settingsByMode, setSettingsByMode] = useState<Record<Mode, Settings> | null>(null)
  const settings = settingsByMode?.[mode] ?? null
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
        setSettingsByMode(structuredClone(c.defaults))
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

  const updateSettings = (patch: Partial<Settings>) => {
    setNotice(null)
    setSettingsByMode((all) => all && { ...all, [mode]: { ...all[mode], ...patch } })
  }

  const resetSettings = () =>
    setSettingsByMode((all) => all && config && { ...all, [mode]: structuredClone(config.defaults[mode]) })

  const copyEquations = async () => {
    if (!result) return
    const lines = copyFormat === 'lists' ? result.listExpressions : result.expressions
    try {
      await navigator.clipboard.writeText(lines.join('\n'))
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      setNotice('Could not access the clipboard.')
    }
  }

  if (configError) {
    return <div className="fullscreen-message">Could not reach the server: {configError}</div>
  }

  const modeInfo = MODES.find((m) => m.id === mode)!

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
          <h2>Mode</h2>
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
                <strong>{result.segmentCount.toLocaleString()}</strong> curves · {result.width}×{result.height}px ·{' '}
                {result.elapsedMs} ms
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
          <a className="button" href="https://www.desmos.com/calculator" target="_blank" rel="noreferrer">
            Open Desmos ↗
          </a>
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
