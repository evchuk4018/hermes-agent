import {useCallback,useEffect,useLayoutEffect,useRef,useState} from 'react'
import {StalkerLiveFiles,useSessionFiles} from './StalkerLiveFiles'
import type {SelectedQuote} from './RecallSettings'
import {LiveRunApprovals} from './LiveRunApprovals'
import {agentNotices} from './live-activity'
import {ConnectionNotice,useConnection} from './connection'
import {StalkerComposer} from './StalkerComposer'
import {confirmedDefaultRoute} from './provider-settings'
import {StalkerMessageFeed} from './StalkerMessageFeed'
import {accept,activeRun,api,history,project,readLocal,writeLocal,type Snapshot,type Thread} from './live-sessions'
import type {StalkerMessage,StalkerModelOption} from './types'

interface Props {thread:Thread;quote?:SelectedQuote;clearQuote?:()=>void; onFocus:(focus:boolean)=>void; onActivity:()=>void; selectedRoute?:string; models?:StalkerModelOption[]; onModelSelect?:(id:string)=>void; onRouteAccepted?:()=>void}
export function StalkerSessionPanel({thread,quote,clearQuote,onFocus,onActivity,selectedRoute,models,onModelSelect,onRouteAccepted}:Props){
  const connection=useConnection()
  const {id:sid,mode}=thread
  const store=useSessionFiles(sid)
  const [notices,setNotices]=useState<StalkerMessage[]>([])
  useEffect(()=>{
    if(mode!=='agent')return
    const abort=new AbortController();let cursor=0,fetching=false
    const load=async()=>{
      if(fetching||document.hidden)return
      fetching=true
      try{const page=await agentNotices(sid,abort.signal,cursor)
        if(!abort.signal.aborted&&page.messages.length){cursor=page.next
          setNotices(prev=>{const ids=new Set(prev.map(m=>m.id));return [...prev,...page.messages.filter(m=>!ids.has(m.id))]})}
      }catch{/* Activity itself exposes availability when opened. */}
      finally{fetching=false}
    }
    void load();const timer=window.setInterval(load,5000)
    window.addEventListener('focus',load)
    return()=>{abort.abort();clearInterval(timer);window.removeEventListener('focus',load)}
  },[sid,mode])
  const [messages,setMessages]=useState<StalkerMessage[]>([])
  const [run,setRun]=useState<Snapshot>()
  const [draft,setDraft]=useState(()=>readLocal(sid+':draft'))
  const [error,setError]=useState(''),[sending,setSending]=useState(false)
  const [ready,setReady]=useState(false),[generation,setGeneration]=useState(0)
  const node=useRef<HTMLDivElement>(null),alive=useRef(true),issued=useRef(false),scrollRestored=useRef(false)
  const follow=useRef(!readLocal(sid+':scroll')),active=useRef<Snapshot|undefined>(undefined)
  const refreshSeq=useRef(0)
  const assign=useCallback((r:Snapshot|undefined)=>{active.current=r;setRun(r)},[])
  const value=(text:string)=>{setDraft(text);writeLocal(sid+':draft',text)}
  const refresh=useCallback(async(signal?:AbortSignal)=>{
    const seq=++refreshSeq.current
    const data=await history(sid,signal)
    if(!alive.current||signal?.aborted||seq!==refreshSeq.current)return
    setMessages(data.messages);setReady(true);setError('')
    const latest=data.latest
    if(latest){
      if(!active.current||active.current.id!==latest.id)assign(latest)
      else assign(accept(active.current,latest,sid))
      // An uncertain POST may have been accepted while this browser was offline.
      if(readLocal(sid+':receipt')===latest.requestId){
        writeLocal(sid+':receipt','');writeLocal(sid+':pending-text','');writeLocal(sid+':pending-route','');writeLocal(sid+':pending-quote','');onRouteAccepted?.()
        if(readLocal(sid+':draft')===latest.prompt){setDraft('');writeLocal(sid+':draft','')}
      }
    }
  },[sid,assign,onRouteAccepted])
  useEffect(()=>{
    alive.current=true
    const abort=new AbortController()
    const reload=()=>{if(!document.hidden&&!issued.current)void refresh(abort.signal).catch(()=>{if(alive.current&&!abort.signal.aborted)setError('Couldn’t refresh this conversation.')})}
    reload()
    const timer=window.setInterval(()=>{if(!active.current||!activeRun(active.current))reload()},6000)
    window.addEventListener('online',reload);window.addEventListener('focus',reload);document.addEventListener('visibilitychange',reload)
    return()=>{alive.current=false;abort.abort();clearInterval(timer);window.removeEventListener('online',reload);window.removeEventListener('focus',reload);document.removeEventListener('visibilitychange',reload)}
  },[refresh,generation])
  useEffect(()=>{if(connection?.recovery)setGeneration(n=>n+1)},[connection?.recovery])
  const watch=!!run&&activeRun(run), rid=run?.id
  useEffect(()=>{
    if(!watch||!rid)return
    const events=new EventSource('/api/stalker/runs/'+encodeURIComponent(rid)+'/events')
    events.onmessage=(event)=>{
      let data:Snapshot;try{data=JSON.parse(event.data)}catch{return}
      if(active.current?.id!==rid||data.id!==rid)return
      const next=accept(active.current,data,sid)
      if(next===active.current)return
      assign(next);setError('')
      if(next&&!activeRun(next)){
        events.close()
        void refresh().then(onActivity).catch(()=>{if(alive.current)setError('Couldn’t refresh this conversation.')})
      }
    }
    events.onerror=()=>{if(alive.current)setError('Connection interrupted. Reconnecting…')}
    return()=>events.close()
  },[rid,watch,sid,assign,refresh,onActivity])
  useLayoutEffect(()=>{
    const el=node.current
    if(!el||!ready)return
    if(!scrollRestored.current){const pos=readLocal(sid+':scroll')
      const anchor=thread.readId?el.querySelector<HTMLElement>('[data-message-id="'+String(thread.readId)+'"]'):null
      if(pos)el.scrollTop=Number(pos);else if(anchor){el.scrollTop+=anchor.getBoundingClientRect().top-el.getBoundingClientRect().top;follow.current=false}
      else el.scrollTop=el.scrollHeight;scrollRestored.current=true}
    if(follow.current)el.scrollTop=el.scrollHeight
  },[messages,run,ready,sid,thread.readId])
  const readAt=useRef(thread.readId??0)
  useEffect(()=>{
    const root=node.current;if(!root||!ready||!window.IntersectionObserver)return
    let max=readAt.current,timer=0
    const observer=new IntersectionObserver(entries=>{
      if(document.hidden)return
      for(const entry of entries){const id=(entry.target as HTMLElement).dataset.messageId
        if(entry.isIntersecting&&id&&/^\d+$/.test(id))max=Math.max(max,Number(id))}
      if(max>readAt.current&&!timer){timer=window.setTimeout(()=>{
        timer=0;const cursor=max
        void api('/sessions/'+sid+'/read','PATCH',{messageId:cursor}).then(()=>{readAt.current=Math.max(readAt.current,cursor)},()=>{})
      },300)}
    },{root,threshold:.25})
    for(const e of root.querySelectorAll('[data-message-id]'))observer.observe(e)
    return()=>{observer.disconnect();clearTimeout(timer)}
  },[ready,sid,messages,run?.status])
  async function send(text:string){
    if(connection?.state==='disconnected'||issued.current||!ready||!text.trim()||(active.current&&(activeRun(active.current)||active.current.status==='uncertain')))return
    if(text.length>8192){setError('Use 8,192 characters or fewer.');return}
    // Reuse this ID after ambiguous transport failure; never blindly POST on mount/reconnect.
    const prior=readLocal(sid+':receipt'),priorText=readLocal(sid+':pending-text')
    if(prior&&priorText!==text){setError('Check the previous send before changing it.');return}
    const recall=quote&&mode==='agent'&&quote.agentId===sid?{query:quote.query,quotes:[{session_id:quote.session_id,...(quote.file_id?{file_id:quote.file_id}:{message_id:quote.message_id}),
      revision:quote.revision,text:quote.text}]}:undefined
    const quoteKey=quote?JSON.stringify([quote.session_id,quote.file_id??quote.message_id,quote.revision,quote.query]):''
    if(prior&&readLocal(sid+':pending-quote')!==quoteKey){setError('Check the prior send before changing its quote.');return}
    const requestId=prior||crypto.randomUUID()
    try{
      issued.current=true;setSending(true);setError('')
      const routeId=prior?readLocal(sid+':pending-route'):selectedRoute||await confirmedDefaultRoute(mode)
      if(!routeId)throw Error('Choose an available model in Settings.')
      if(!alive.current)return
      writeLocal(sid+':receipt',requestId);writeLocal(sid+':pending-text',text);writeLocal(sid+':pending-route',routeId)
      writeLocal(sid+':pending-quote',quoteKey)
      const next=await api<Snapshot>('/sessions/'+sid+'/runs','POST',{requestId,text,...(routeId?{routeId}:{}),...(recall?{recall}:{})})
      writeLocal(sid+':receipt','');writeLocal(sid+':pending-text','');writeLocal(sid+':pending-route','');writeLocal(sid+':pending-quote','');writeLocal(sid+':draft','')
      if(alive.current)onRouteAccepted?.()
      if(alive.current){++refreshSeq.current;setDraft('');assign(next);if(recall)clearQuote?.();follow.current=true;onActivity()}
    }catch(e){if(alive.current)setError(e instanceof Error?e.message:'No verified receipt.')}
    finally{issued.current=false;if(alive.current)setSending(false)}
  }
  async function stop(){
    const r=active.current;if(!r)return
    try{const next=await api<Snapshot>('/runs/'+r.id+'/stop','POST')
      if(alive.current&&active.current?.id===r.id)assign(accept(active.current,next,sid))}
    catch{if(alive.current)setError('Stop not confirmed. Check status before retrying.')}
  }
  const readError=error==='Couldn’t refresh this conversation.'||error==='Connection interrupted. Reconnecting…'
  const notice=(connection?.state==='disconnected'&&readError?'':error)||store.error||(run?.status==='uncertain'?'Delivery unconfirmed. Check this conversation before retrying.':
    run?.status==='interrupted'?'Run interrupted. Check the saved reply before retrying.':run?.status==='failed'?'Reply failed.':'')
  return <section className="stalker-panel" id={'stalker-panel-'+mode} role="tabpanel" aria-labelledby={'stalker-tab-'+mode}
    data-stalker-panel data-tab={mode} data-active>
    <div className="stalker-panel-scroll-region"><div className="stalker-panel-scroll" ref={node} onScroll={()=>{
      const el=node.current;if(el){follow.current=el.scrollHeight-el.scrollTop-el.clientHeight<20;writeLocal(sid+':scroll',String(el.scrollTop))}
    }}><div className="stalker-panel-content"><StalkerMessageFeed messages={[...project(messages,run),...notices]} threadId={sid} label={mode==='chat'?'Chat':'Agent'}/>
      {run?.status==='running'&&<LiveRunApprovals key={run.id} runId={run.id}/>}
      {run?.status==='completed' && run.usage && <small className="stalker-run-usage" aria-label="Last run usage">
        {[run.usage.provider,run.usage.model].filter(Boolean).join(' · ')}
        {run.usage.total_tokens !== null && ' · '+run.usage.total_tokens.toLocaleString()+' tokens'}
        {' · '}{run.usage.cost_status==='included'?'Included':
          run.usage.cost_usd!==null && (run.usage.cost_status==='actual'||run.usage.cost_status==='estimated')
            ?(run.usage.cost_status==='estimated'?'Est. $':'$')+run.usage.cost_usd:'Cost unknown'}
      </small>}
      <StalkerLiveFiles files={store.files} disabled={store.busy||!!watch} onSummarize={store.summarize} onRemove={store.remove}/>
    </div></div></div>
    {notice&&<div className="stalker-error" role="alert">{notice} <button className="stalker-text-button" onClick={()=>setGeneration(n=>n+1)}>Refresh</button></div>}
    {quote&&mode==='agent'&&<div className="stalker-attachments" aria-label="Quoted for next Agent message">
      <span className="stalker-attachment-chip"><q>{quote.text}</q> <small>{quote.title} · {quote.file_id?quote.source_name:quote.message_id}</small> <button type="button" onClick={clearQuote} aria-label="Remove quote">×</button></span>
    </div>}
    <ConnectionNotice/>
    {ready&&<StalkerComposer sendDisabled={connection?.state==='disconnected'} onAttach={store.attach} active value={draft} onValueChange={value} placeholder={'Message '+(mode==='chat'?'Chat':'Agent')}
      onFocus={()=>onFocus(true)} onBlur={()=>onFocus(false)} status={watch?'generating':sending?'sending':'idle'}
      models={models} selectedModelId={selectedRoute} onModelSelect={onModelSelect} onStop={stop} onSend={({text})=>void send(text)} />}
  </section>
}
