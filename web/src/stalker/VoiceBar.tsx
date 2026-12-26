import { ArrowUp, LoaderCircle, Square, X } from 'lucide-react'
import type { SpeechState } from './speech'

interface Props {
  state: SpeechState
  cancel: () => void
  stop: (insert: boolean) => void
}
const labels = {
  starting: 'Waiting for microphone…',
  listening: 'Listening…',
  processing: 'Finishing…',
  ready: 'Ready to insert'
}
export function VoiceBar({ state: { phase, text }, cancel, stop }: Props) {
  return (
    <div className="stalker-voice" onPointerDown={e => e.preventDefault()}
      onMouseDown={e => e.preventDefault()}>
      <button type="button" aria-label="Cancel voice input" onClick={cancel}><X size={19}/></button>
      <div className="stalker-voice-lane" data-phase={phase}>
        <span role="status">{labels[phase]}</span>
        {text && <span className="stalker-transcript" title={text}>{text}</span>}
      </div>
      <button type="button" aria-label="Stop listening" disabled={phase !== 'listening'} onClick={() => stop(false)}>
        {phase === 'processing' ? <LoaderCircle size={17}/> : <Square size={13} fill="currentColor"/>}
      </button>
      <button type="button" aria-label="Insert dictation" disabled={phase === 'starting' || phase === 'processing'}
        onClick={() => stop(true)}><ArrowUp size={20} strokeWidth={2.4}/></button>
    </div>
  )
}
