import { useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { insertSpeech, startSpeech, type SpeechState } from './speech'

export function useDictation(
  input: RefObject<HTMLTextAreaElement | null>,
  active: boolean,
  change: (value: string) => void
) {
  const [state, setState] = useState<SpeechState>()
  const [error, setError] = useState('')
  const session = useRef<ReturnType<typeof startSpeech>>(undefined)
  // The inset arrow shares the Send hit area during the return animation.
  const ignoreTapUntil = useRef(0)
  const selection = useRef<number | undefined>(undefined)
  const latest = useRef(change)
  useLayoutEffect(() => {
    latest.current = change
    if (selection.current === undefined || !active) return
    const el = input.current
    el?.focus({ preventScroll: true })
    el?.setSelectionRange(selection.current, selection.current)
    selection.current = undefined
  })
  useLayoutEffect(() => {
    if (!active) setError('')
    return () => session.current?.cancel()
  }, [active])

  function start() {
    const el = input.current
    if (!el || !active || session.current) return
    const draft = el.value
    const [start, end] = document.activeElement === el
      ? [el.selectionStart, el.selectionEnd] : [draft.length, draft.length]
    setError('')
    session.current = startSpeech({
      update: setState,
      finish(text, message) {
        ignoreTapUntil.current = performance.now() + 350
        session.current = undefined
        setState(undefined)
        if (message) setError(message)
        if (!text || el.value !== draft) return
        const next = insertSpeech(draft, start, end, text)
        selection.current = next.caret
        latest.current(next.value)
      }
    })
  }
  function cancel() {
    session.current?.cancel()
    input.current?.focus({ preventScroll: true })
  }
  return { state, start, cancel, ignoreTap: () => performance.now() < ignoreTapUntil.current, stop: (insert: boolean) => session.current?.stop(insert),
    error, dismiss: () => setError('') }
}
