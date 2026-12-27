import { useCallback, useContext, useEffect, useRef, useState } from 'react'
import { StalkerComposer } from './StalkerComposer'
import { StalkerMessageFeed } from './StalkerMessageFeed'
import { checkBridge, sendText } from './live-transport'
import { Pulse } from './preferences'
import type { StalkerMessage } from './types'

export function StalkerLive({active, onFocus}: {active: boolean; onFocus: (focus: boolean) => void}) {
  const [messages, setMessages] = useState<StalkerMessage[]>([])
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [availability, setAvailability] = useState('')
  const issued = useRef(false)
  const current = useRef<{id: string; text: string} | null>(null)
  const scroll = useRef<HTMLDivElement>(null)
  const feedback = useContext(Pulse)
  const check = useCallback(() => checkBridge().then(() => setAvailability(''), e => setAvailability(e.message)), [])
  useEffect(() => {
    void check()
    window.addEventListener('online', check)
    return () => window.removeEventListener('online', check)
  }, [check])
  useEffect(() => { if (scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight }, [messages])
  async function send(text: string) {
    if (issued.current || !text.trim()) return
    if (text.trim().length > 8192) { setError('Use 8,192 characters or fewer.'); return }
    const turn = current.current?.text === text ? current.current : {id: crypto.randomUUID(), text}
    if (current.current !== turn)
      setMessages(old => [...old, {id: turn.id, role: 'user', content: text, status: 'completed'}])
    current.current = turn
    issued.current = true
    feedback?.()
    setBusy(true); setError(''); setValue('')
    try {
      const reply = await sendText(text, turn.id)
      setMessages(old => [...old, {id: turn.id + '-reply', role: 'assistant', content: reply, status: 'completed'}])
      current.current = null
      setAvailability('')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No verified reply.')
      setValue(old => old || text)
    } finally { issued.current = false; setBusy(false) }
  }
  return <section className="stalker-panel" id="stalker-panel-agent" role="tabpanel" aria-labelledby="stalker-tab-agent"
    inert={!active} aria-hidden={!active} data-stalker-panel data-tab="agent" data-active={active}>
    <div className="stalker-panel-scroll-region"><div className="stalker-panel-scroll" ref={scroll}>
      <div className="stalker-panel-content"><StalkerMessageFeed messages={messages} threadId="live-agent" label="Agent"/></div>
    </div></div>
    {availability && !error && <div className="stalker-error" role="alert">{availability}
      <button className="stalker-text-button" onClick={check}>Reconnect</button></div>}
    <StalkerComposer textOnly active={active} value={value} onValueChange={setValue} placeholder="Message Agent"
      onFocus={() => onFocus(true)} onBlur={() => onFocus(false)}
      status={busy ? 'sending' : error ? 'error' : 'idle'} errorMessage={error}
      onSend={({text}) => void send(text)} />
  </section>
}
