import { useRef, useState } from 'react'

// Reusable dropzone: drag-and-drop OR click to select. Hand-rolled (no
// library). Calls onFile(file) with the chosen File. `accept` is the same
// string used by <input type=file> (e.g. ".csv" or "image/*").
export default function FileDrop({ accept, onFile, label, filename, disabled }) {
  const inputRef = useRef(null)
  const [over, setOver] = useState(false)

  const pick = (file) => { if (file && !disabled) onFile(file) }

  const onDrop = (e) => {
    e.preventDefault()
    setOver(false)
    if (disabled) return
    const file = e.dataTransfer.files?.[0]
    pick(file)
  }

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => !disabled && inputRef.current?.click()}
      onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && !disabled && inputRef.current?.click()}
      onDragOver={(e) => { e.preventDefault(); if (!disabled) setOver(true) }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
      className={[
        'flex flex-col items-center justify-center gap-1 rounded-lg border-2 border-dashed',
        'px-4 py-6 text-center cursor-pointer transition-colors',
        over ? 'border-primary bg-primary/5' : 'border-input hover:bg-muted/50',
        disabled ? 'opacity-50 cursor-not-allowed' : '',
      ].join(' ')}
    >
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        className="hidden"
        disabled={disabled}
        onChange={(e) => { pick(e.target.files?.[0]); e.target.value = '' }}
      />
      <span className="text-sm font-medium">{label}</span>
      <span className="text-xs text-muted-foreground">
        {filename ? filename : 'Drag & drop here, or click to choose a file'}
      </span>
    </div>
  )
}
