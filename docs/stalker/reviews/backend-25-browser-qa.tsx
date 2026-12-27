import {createRoot} from 'react-dom/client'
import {useEffect,useState} from 'react'
import {ActivityLayer} from '../../../web/src/stalker/StalkerActivity'
import {agentNotices} from '../../../web/src/stalker/live-activity'
import type {StalkerMessage} from '../../../web/src/stalker/types'
import '../../../web/src/stalker/stalker-preview.css'

// Isolated browser QA fixture: exercise the real Activity UI and the
// notification read-model without running a provider. Not a production entry.
const sid = new URLSearchParams(location.search).get('sid')!
function Harness(){
  const [messages,setMessages]=useState<StalkerMessage[]>([])
  useEffect(()=>{
    const ctl=new AbortController()
    void agentNotices(sid,ctl.signal).then(p=>setMessages(p.messages))
    return ()=>ctl.abort()
  },[])
  return <main className="stalker-preview">
    <ActivityLayer active liveSession={sid}>
      <div className="stalker-panel">{messages.map(m=><p key={m.id} data-message-id={m.id}>{m.content}</p>)}</div>
    </ActivityLayer>
  </main>
}
createRoot(document.getElementById('root')!).render(<Harness />)
