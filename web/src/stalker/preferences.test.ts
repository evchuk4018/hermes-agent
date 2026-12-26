// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { createPulse, defaults, readPreferences, savePreferences, theme, validHex } from './preferences'

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  localStorage.clear()
})

it('persists a versioned preference and safely ignores corrupt storage', () => {
  const value = { accent: '#123ABC', haptics: true }
  expect(savePreferences(value)).toBe(true)
  expect(readPreferences()).toEqual(value)
  for (const invalid of ['{', 'null', '{"accent":"#000000","haptics":"false"}', '{"accent":"red","haptics":true}']) {
    localStorage.setItem('stalker.preferences.v1', invalid)
    expect(readPreferences()).toEqual(defaults)
  }
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw Error() })
  expect(savePreferences(value)).toBe(false)
  expect(validHex('#12345678')).toBe(false)
})

function light(color: string) {
  const [r, g, b] = (color.startsWith('#')
    ? (color.length === 4 ? color.slice(1).split('').map(c => parseInt(c + c, 16))
      : color.slice(1).match(/../g)!.map(c => parseInt(c, 16)))
    : color.match(/\d+/g)!.map(Number)).map(c => c / 255)
    .map(c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
  return r * 0.2126 + g * 0.7152 + b * 0.0722
}

it('keeps exact fills, legible foregrounds and readable hover/press colors', () => {
  const colors = [defaults.accent, '#79D9B5', '#FFFFFF', '#000000', '#FF0000', '#0000FF']
  for (let n = 0; n < 256; n++) colors.push('#' + n.toString(16).padStart(2, '0').repeat(3))
  for (const color of colors) {
    const vars = theme(color)
    expect(vars['--stalker-fill']).toBe(color)
    const ink = light(vars['--stalker-accent-contrast'])
    for (const key of ['fill', 'accent-hover', 'accent-pressed']) {
      const bg = light(vars['--stalker-' + key])
      expect((Math.max(bg, ink) + .05) / (Math.min(bg, ink) + .05)).toBeGreaterThanOrEqual(4.5)
    }
    expect((light(vars['--stalker-theme-accent']) + .05) / (light('#333') + .05)).toBeGreaterThanOrEqual(4.5)
  }
})

it('throttles vibration and stops after rejection or reduced motion', () => {
  const vibrate = vi.fn().mockReturnValueOnce(true).mockReturnValue(false)
  vi.stubGlobal('navigator', { vibrate })
  const clock = vi.spyOn(performance, 'now').mockReturnValue(0)
  const pulse = createPulse()
  pulse()
  pulse()
  expect(vibrate).toHaveBeenCalledTimes(1)
  clock.mockReturnValue(300)
  pulse()
  clock.mockReturnValue(600)
  pulse()
  vi.stubGlobal('matchMedia', () => ({ matches: true }))
  createPulse()()
  expect(vibrate).toHaveBeenCalledTimes(2)
})
