import { type ReactNode, type Ref, useState } from 'react'
import { Check, X } from 'lucide-react'
import { defaults, theme, validHex, type Preferences } from './preferences'
import { useStalkerKeyboardInset } from './use-keyboard-inset'
import './settings.css'

const colors = {
  Rose: defaults.accent, Peach: '#FFA784', Honey: '#EAC466',
  Mint: '#79D9B5', Sky: '#7DBAFF', Iris: '#B59BFF'
}

interface Props {
  children?: ReactNode
  dialog: Ref<HTMLDialogElement>
  value: Preferences
  onChange: (value: Preferences) => void
  saved: boolean
}

export function Settings({ dialog, value, onChange, saved, children }: Props) {
  const [hex, setHex] = useState(value.accent)
  const inset = useStalkerKeyboardInset()
  const supported = typeof navigator.vibrate === 'function'
  function select(accent: string) {
    setHex(accent)
    onChange({ ...value, accent })
  }
  return (
    <dialog ref={dialog} className="stalker-settings" aria-label="Settings"
      style={{ bottom: inset, maxHeight: `calc(100dvh - ${inset}px - 16px - env(safe-area-inset-top))` }}
      onKeyDown={e => { if (e.key === 'Escape') e.stopPropagation() }}
      onClose={() => setHex(value.accent)}
      onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close() }}>
      <section>
        <header>
          <h2>Settings</h2>
          <button aria-label="Close settings" onClick={e => e.currentTarget.closest('dialog')?.close()}><X size={19}/></button>
        </header>
        <div><strong>Accent</strong><button onClick={() => select(defaults.accent)}>Reset</button></div>
        <div role="group" aria-label="Accent colors">
          {Object.entries(colors).map(([name, color]) =>
            <button key={name} aria-label={name} aria-pressed={color === value.accent}
              style={theme(color)} onClick={() => select(color)}>
              <span>{color === value.accent && <Check size={18} strokeWidth={3}/>}</span>
            </button>
          )}
        </div>
        <form onSubmit={e => {
          e.preventDefault()
          if (validHex(hex)) select(hex.toUpperCase())
        }}>
          <label htmlFor="accent">Custom</label>
          <i aria-hidden="true" style={{ background: validHex(hex) ? hex : value.accent }}/>
          <input id="accent" value={hex} autoComplete="off" spellCheck={false}
            aria-invalid={!validHex(hex)} aria-describedby="hex-help"
            onChange={e => setHex(e.target.value)} />
          <button disabled={!validHex(hex)}>Apply</button>
        </form>
        <small id="hex-help">{!validHex(hex) && 'Use # and six hexadecimal digits.'}</small>
        <label className="stalker-haptics">Haptics
          <input type="checkbox" role="switch" checked={supported && value.haptics} disabled={!supported}
            onChange={e => onChange({ ...value, haptics: e.target.checked })} />
        </label>
        <small>{supported ? 'On send and tab change where supported. Off with reduced motion.' : 'Vibration unavailable in this browser.'}</small>
        {!saved && <small role="alert">Changes apply to this session only.</small>}
        {children}
      </section>
    </dialog>
  )
}
