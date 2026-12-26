// Web Speech is optional and still prefixed in some browsers. Never construct a
// recognizer at mount. The browser may use its own remote speech service.
interface Recognition {
  interimResults: boolean
  onstart: (() => void) | null
  onresult: ((event: { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}
type Recognizer = new () => Recognition
interface SpeechWindow extends Window {
  SpeechRecognition?: Recognizer
  webkitSpeechRecognition?: Recognizer
}

export interface SpeechState {
  phase: 'starting' | 'listening' | 'processing' | 'ready'
  text: string
}

const errors: Record<string, string> = {
  'not-allowed': 'Microphone access denied.',
  'service-not-allowed': 'Dictation blocked by the browser.',
  'audio-capture': 'Microphone unavailable.',
  'no-speech': 'No speech detected.',
  network: 'Speech service unreachable.',
  aborted: 'Dictation interrupted.'
}

let owner: (() => void) | undefined
export function interruptSpeech() { owner?.() }

interface Callbacks {
  update(state: SpeechState): void
  finish(text?: string, error?: string): void
}

export function startSpeech({ update, finish }: Callbacks) {
  interruptSpeech()
  const browser = window as SpeechWindow
  const Native = browser.SpeechRecognition ?? browser.webkitSpeechRecognition
  let engine: Recognition | undefined
  let timer: number
  let ended = false
  let closed = false
  let phase: SpeechState['phase'] = 'starting'
  let text = ''
  let finalText = ''
  let insertOnEnd = false

  function close(result?: string, error?: string) {
    if (closed) return
    closed = true
    owner = undefined
    window.clearTimeout(timer)
    window.removeEventListener('pagehide', cancel)
    window.removeEventListener('offline', offline)
    document.removeEventListener('visibilitychange', visibility)
    if (engine) {
      engine.onstart = engine.onend = engine.onerror = engine.onresult = null
      if (!ended) {
        try { engine.abort() } catch { /* already stopped */ }
      }
    }
    finish(result, error)
  }
  function cancel() { close() }
  function visibility() { if (document.hidden) cancel() }
  function fail(message: string) { close(undefined, message + ' Type or use keyboard dictation.') }
  function offline() { fail('You’re offline.') }
  function timeout(ms: number) {
    window.clearTimeout(timer)
    timer = window.setTimeout(() => fail('Dictation timed out.'), ms)
  }
  function stop(insert = false) {
    if (closed || phase === 'processing' || phase === 'starting') return
    if (ended) {
      if (insert) close(text)
      return
    }
    phase = 'processing'
    insertOnEnd = insert
    update({ phase, text })
    timeout(8000)
    try { engine?.stop() } catch { fail('Dictation interrupted.') }
  }

  if (!Native) return fail('Browser dictation unavailable.')
  if (navigator.onLine === false) return offline()
  if (document.hidden) return cancel()
  owner = cancel
  window.addEventListener('pagehide', cancel)
  window.addEventListener('offline', offline)
  document.addEventListener('visibilitychange', visibility)
  update({ phase, text })
  timeout(30000)
  try {
    engine = new Native()
    engine.interimResults = true
    engine.onstart = () => {
      if (closed || phase !== 'starting') return
      phase = 'listening'
      timeout(90000)
      update({ phase, text })
    }
    engine.onresult = ({ results }) => {
      if (closed || ended) return
      // Each event contains the whole current list. Interim portions change.
      const items = Array.from(results)
      text = items.map(r => r[0].transcript).join('').trim()
      finalText = items.filter(r => r.isFinal).map(r => r[0].transcript).join('').trim()
      update({ phase, text })
    }
    engine.onerror = e => { if (!closed && !ended) fail(errors[e.error] ?? 'Dictation failed.') }
    engine.onend = () => {
      if (closed || ended) return
      ended = true
      window.clearTimeout(timer)
      text = finalText || text
      if (!text) return fail('No speech detected.')
      if (insertOnEnd) return close(text)
      phase = 'ready'
      update({ phase, text })
    }
    engine.start()
    return { cancel, stop }
  } catch (error) {
    fail(error instanceof Error && error.name === 'NotAllowedError' ? errors['not-allowed'] : 'Couldn’t start dictation.')
  }
}

export function insertSpeech(draft: string, start: number, end: number, text: string) {
  const left = draft.slice(0, start)
  const right = draft.slice(end)
  const prefix = left + (/\S$/.test(left) && !/^[.,!?]/.test(text) ? ' ' : '') + text
  return { value: prefix + (/^[^\s.,!?]/.test(right) ? ' ' : '') + right, caret: prefix.length }
}
