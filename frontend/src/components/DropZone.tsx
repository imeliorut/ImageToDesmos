import { useRef, useState } from 'react'
import { ACCEPTED_TYPES, validateImage } from '../validation.ts'

interface Props {
  file: File | null
  previewUrl: string | null
  maxUploadMb: number
  onFile: (file: File | null) => void
  onError: (message: string) => void
}

export default function DropZone({ file, previewUrl, maxUploadMb, onFile, onError }: Props) {
  const input = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  const choose = (candidate: File | undefined) => {
    if (!candidate) return
    const problem = validateImage(candidate, maxUploadMb)
    if (problem) onError(problem)
    else onFile(candidate)
  }

  return (
    <div
      className={`dropzone${dragging ? ' dropzone--active' : ''}${file ? ' dropzone--filled' : ''}`}
      role="button"
      tabIndex={0}
      aria-label="Choose an image"
      onClick={() => input.current?.click()}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          input.current?.click()
        }
      }}
      onDragOver={(e) => {
        e.preventDefault()
        setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault()
        setDragging(false)
        choose(e.dataTransfer.files[0])
      }}
    >
      <input
        ref={input}
        type="file"
        accept={ACCEPTED_TYPES.join(',')}
        hidden
        onChange={(e) => {
          choose(e.target.files?.[0])
          e.target.value = ''
        }}
      />
      {file && previewUrl ? (
        <>
          <img className="dropzone__preview" src={previewUrl} alt="" />
          <div className="dropzone__meta">
            <span className="dropzone__name" title={file.name}>{file.name}</span>
            <button
              type="button"
              className="link-button"
              onClick={(e) => {
                e.stopPropagation()
                onFile(null)
              }}
            >
              Remove
            </button>
          </div>
        </>
      ) : (
        <div className="dropzone__empty">
          <strong>Drop an image here</strong>
          <span>or click to browse, or paste with Ctrl+V</span>
        </div>
      )}
    </div>
  )
}
