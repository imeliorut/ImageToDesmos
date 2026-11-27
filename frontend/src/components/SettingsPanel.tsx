import { useId, useState } from 'react'
import { SLIDERS, THRESHOLD_MODES, type SliderSpec } from '../settingsSchema.ts'
import type { Settings } from '../types.ts'

interface Props {
  settings: Settings
  onChange: (patch: Partial<Settings>) => void
  onReset: () => void
}

function Slider({ spec, value, onChange }: { spec: SliderSpec; value: number; onChange: (v: number) => void }) {
  const id = useId()
  const decimals = spec.step < 0.1 ? 2 : spec.step < 1 ? 1 : 0
  return (
    <div className="field">
      <div className="field__row">
        <label htmlFor={id}>{spec.label}</label>
        <output htmlFor={id}>
          {value.toFixed(decimals)}
          {spec.unit}
        </output>
      </div>
      <input
        id={id}
        type="range"
        min={spec.min}
        max={spec.max}
        step={spec.step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
      />
      <p className="field__hint">{spec.hint}</p>
    </div>
  )
}

function ThresholdField({ settings, onChange }: Omit<Props, 'onReset'>) {
  const id = useId()
  const auto = settings.threshold < 0
  return (
    <div className="field">
      <div className="field__row">
        <label htmlFor={id}>Ink threshold</label>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={auto}
            onChange={(e) => onChange({ threshold: e.target.checked ? -1 : 128 })}
          />
          Auto
        </label>
      </div>
      <input
        id={id}
        type="range"
        min={0}
        max={255}
        step={1}
        value={auto ? 128 : settings.threshold}
        disabled={auto}
        onChange={(e) => onChange({ threshold: Number(e.target.value) })}
      />
      <p className="field__hint">
        Pixels darker than this count as ink. Auto picks a value from the image's brightness histogram (Otsu's method).
      </p>
      <label className="checkbox">
        <input type="checkbox" checked={settings.invert} onChange={(e) => onChange({ invert: e.target.checked })} />
        Light ink on a dark background
      </label>
    </div>
  )
}

export default function SettingsPanel({ settings, onChange, onReset }: Props) {
  const [showAdvanced, setShowAdvanced] = useState(false)
  const visible = SLIDERS.filter(
    (s) => s.modes.includes(settings.mode) && (!s.curves || s.curves.includes(settings.curve)),
  )
  const render = (spec: SliderSpec) => (
    <Slider key={spec.key} spec={spec} value={settings[spec.key]} onChange={(v) => onChange({ [spec.key]: v })} />
  )

  return (
    <section className="panel">
      <div className="panel__header">
        <h2>Settings</h2>
        <button type="button" className="link-button" onClick={onReset}>
          Reset
        </button>
      </div>
      {THRESHOLD_MODES.includes(settings.mode) && <ThresholdField settings={settings} onChange={onChange} />}
      {visible.filter((s) => !s.advanced).map(render)}
      <button
        type="button"
        className="disclosure"
        aria-expanded={showAdvanced}
        onClick={() => setShowAdvanced((v) => !v)}
      >
        {showAdvanced ? '▾' : '▸'} Advanced
      </button>
      {showAdvanced && visible.filter((s) => s.advanced).map(render)}
    </section>
  )
}
