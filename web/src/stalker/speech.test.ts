// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { insertSpeech, interruptSpeech, startSpeech } from './speech'

class TestSpeech {
  static current: TestSpeech
  constructor() { TestSpeech.current = this }
  start = vi.fn()
  abort = vi.fn()
  stop = vi.fn()
  onstart = vi.fn()
  onresult = vi.fn()
  onend = vi.fn()
  onerror = vi.fn()
}
function setup() {
  vi.stubGlobal('webkitSpeechRecognition', TestSpeech)
  const update = vi.fn()
  const finish = vi.fn()
  const session = startSpeech({ update, finish })!
  return { session, update, finish, engine: TestSpeech.current }
}
afterEach(() => {
  interruptSpeech()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

it('replaces interim results, waits for end and inserts only on request', () => {
  const { session, update, finish, engine } = setup()
  expect(update).toHaveBeenLastCalledWith({ phase: 'starting', text: '' })
  engine.onstart()
  engine.onresult({ results: [{ 0: { transcript: 'good' }, isFinal: false }] })
  session.stop()
  session.stop()
  expect(engine.stop).toHaveBeenCalledTimes(1)
  engine.onresult({ results: [{ 0: { transcript: 'good morning' }, isFinal: true }] })
  engine.onend()
  expect(update).toHaveBeenLastCalledWith({ phase: 'ready', text: 'good morning' })
  expect(finish).not.toHaveBeenCalled()
  session.stop(true)
  expect(finish).toHaveBeenCalledWith('good morning', undefined)
  expect(insertSpeech('Dear friend', 5, 5, 'new')).toEqual({ value: 'Dear new friend', caret: 8 })
})

it('waits for final text after direct insert, with no automatic submit', () => {
  const { session, finish, engine } = setup()
  engine.onstart()
  session.stop(true)
  expect(finish).not.toHaveBeenCalled()
  engine.onresult({ results: [{ 0: { transcript: 'hello' }, isFinal: true }] })
  engine.onend()
  expect(finish).toHaveBeenCalledWith('hello', undefined)
})

it('cancels pending permission and ignores stale events after switching owners', () => {
  const first = setup()
  const late = first.engine.onstart
  const second = setup()
  late()
  expect(first.engine.abort).toHaveBeenCalledOnce()
  expect(first.update).toHaveBeenCalledOnce()
  second.engine.onstart()
  second.session.stop(true)
  second.session.cancel()
  second.session.cancel()
  expect(second.finish).toHaveBeenCalledExactlyOnceWith(undefined, undefined)
  expect(second.engine.abort).toHaveBeenCalledOnce()
})

it.each(['not-allowed', 'no-speech', 'network', 'audio-capture', 'aborted'])('offers keyboard fallback for %s', error => {
  const { engine, finish } = setup()
  engine.onerror({ error })
  expect(finish).toHaveBeenCalledWith(undefined, expect.stringContaining('keyboard'))
  expect(engine.abort).toHaveBeenCalledOnce()
})

it('handles unavailable, offline, empty and interrupted sessions', () => {
  const finish = vi.fn()
  startSpeech({ update: vi.fn(), finish })
  expect(finish).toHaveBeenCalledWith(undefined, expect.stringContaining('unavailable'))
  const empty = setup()
  empty.engine.onend()
  expect(empty.finish).toHaveBeenCalledWith(undefined, expect.stringContaining('No speech'))
  const pending = setup()
  window.dispatchEvent(new Event('pagehide'))
  expect(pending.engine.abort).toHaveBeenCalledOnce()
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
  startSpeech({ update: vi.fn(), finish })
  expect(finish).toHaveBeenLastCalledWith(undefined, expect.stringContaining('offline'))
})

it('aborts a stalled stop even when the browser never sends end', () => {
  vi.useFakeTimers()
  const { engine, session, finish } = setup()
  engine.onstart()
  session.stop()
  vi.advanceTimersByTime(8100)
  expect(engine.abort).toHaveBeenCalledOnce()
  expect(finish).toHaveBeenCalledWith(undefined, expect.stringContaining('timed out'))
})
