import { createContext, type CSSProperties } from 'react'

const key = 'stalker.preferences.v1'
export const defaults = { accent: '#E978A9', haptics: false }
export type Preferences = typeof defaults
export const Pulse = createContext<(() => void) | undefined>(undefined)
export const validHex = (value: unknown): value is string =>
  typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value)

export function readPreferences(): Preferences {
  try {
    const saved = JSON.parse(localStorage.getItem(key) ?? 'null')
    if (validHex(saved?.accent) && typeof saved.haptics === 'boolean')
      return { accent: saved.accent.toUpperCase(), haptics: saved.haptics }
  } catch { /* unavailable storage or malformed JSON */ }
  return defaults
}

export function savePreferences(value: Preferences) {
  try {
    localStorage.setItem(key, JSON.stringify(value))
    return true
  } catch {
    return false
  }
}

export function createPulse() {
  let last = -Infinity
  let blocked = false
  return () => {
    if (blocked || typeof navigator.vibrate !== 'function' || document.hidden ||
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    const now = performance.now()
    if (now - last < 250) return
    last = now
    try {
      blocked = !navigator.vibrate(10)
    } catch {
      blocked = true
    }
  }
}

function luminance(rgb: number[]) {
  const [r, g, b] = rgb.map(channel => {
    const v = channel / 255
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

export function theme(accent: string) {
  const rgb = [1, 3, 5].map(i => parseInt(accent.slice(i, i + 2), 16))
  const light = luminance(rgb)
  const darkInk = light >= 0.179
  const mix = (target: number, amount: number) =>
    rgb.map(c => Math.round(c + (target - c) * amount))
  const color = (channels: number[]) => 'rgb(' + channels.join(', ') + ')'
  // Preserve the exact fill. Lift only foreground accents to 4.5:1 on charcoal.
  const minimum = (luminance([51, 51, 51]) + 0.05) * 4.5 - 0.05
  let ink = rgb
  for (let i = 1; luminance(ink) < minimum; i++) ink = mix(255, i / 100)
  return {
    '--stalker-fill': accent,
    '--stalker-accent-contrast': darkInk ? (light > 0.21 ? '#111' : '#000') : '#fff',
    '--stalker-theme-accent': color(ink),
    '--stalker-theme-accent-rgb': ink.join(', '),
    '--stalker-accent-hover': color(mix(darkInk ? 255 : 0, 0.12)),
    '--stalker-accent-pressed': color(mix(darkInk ? 255 : 0, 0.22)),
    '--stalker-edge': light < 0.12 ? color(ink) : 'transparent'
  } as CSSProperties & Record<string, string>
}
