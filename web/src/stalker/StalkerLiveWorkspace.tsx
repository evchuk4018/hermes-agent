import {useCallback,useEffect,useRef,useState,type ComponentProps} from 'react'
import {ConnectionNotice,useConnection} from './connection'
import type {SelectedQuote} from './RecallSettings'
import {ActivityLayer} from './StalkerActivity'
import {StalkerBottomNav} from './StalkerBottomNav'
import {StalkerChatDrawer} from './StalkerChatDrawer'
import {useRouteSelection} from './provider-settings'
import {StalkerSessionPanel} from './StalkerSessionPanel'
import {api,readLocal,writeLocal,type Thread} from './live-sessions'
import type {StalkerTab} from './types'

function RoutedSessionPanel(props: ComponentProps<typeof StalkerSessionPanel>) {
  const { clearOverride, ...selection } = useRouteSelection(props.thread.mode)
  return <StalkerSessionPanel {...props} {...selection} onRouteAccepted={clearOverride}/>
}

interface Props {activeTab:StalkerTab;onTab:(tab:StalkerTab)=>void;onFocus:(tab:StalkerTab,focus:boolean)=>void;onSettings:(thread?:Thread)=>void;suppressed:boolean;quote?:SelectedQuote;clearQuote?:()=>void}
export function StalkerLiveWorkspace({activeTab,onTab,onFocus,onSettings,suppressed,quote,clearQuote}:Props){
  const connection=useConnection()
  const [agent,setAgent]=useState<Thread>(),[rows,setRows]=useState<Thread[]>([]),[query,setQuery]=useState('')
  const [chat,setChat]=useState<Thread>(),[error,setError]=useState(''),[refresh,setRefresh]=useState(0)
  const selected=useRef(readLocal('selection')),createInFlight=useRef(false)
  const reload=useCallback(()=>setRefresh(n=>n+1),[])
  const select=useCallback((row:Thread)=>{
    selected.current=row.id;writeLocal('selection',row.id);setChat(row)
  },[])
  async function newChat(){
    if(createInFlight.current)return
    createInFlight.current=true
    try{const row=await api<Thread>('/chats','POST');select(row);setQuery('');setError('');reload();onTab('chat')}
    catch{setError('Couldn’t create the chat.')}finally{createInFlight.current=false}
  }
  useEffect(()=>{
    const ac=new AbortController()
    void api<Thread>('/agent','POST',undefined,ac.signal).then(setAgent)
      .catch(()=>{if(!ac.signal.aborted)setError('Couldn’t open Agent.')})
    return()=>ac.abort()
  },[refresh])
  useEffect(()=>{
    const ac=new AbortController()
    const timer=setTimeout(async()=>{
      try{
        const all:Thread[]=[]
        let next:[string,string]|null=null,found=true
        do{
          const params=new URLSearchParams({q:query,limit:'100'})
          if(next)params.set('before',JSON.stringify(next))
          const page:{chats:Thread[],next:[string,string]|null}=await api('/chats?'+params,'GET',undefined,ac.signal)
          all.push(...page.chats);found=JSON.stringify(page.next)!==JSON.stringify(next);next=page.next
        }while(next&&found)
        if(ac.signal.aborted)return
        setRows(all);setError('')
        if(!query){
          const pick=all.find(x=>x.id===selected.current)??all[0]
          if(pick)select(pick)
          else {setChat(undefined);selected.current='';writeLocal('selection','')}
        }
      }catch{if(!ac.signal.aborted)setError('Couldn’t load chats.')}
    },query?140:0)
    return()=>{clearTimeout(timer);ac.abort()}
  },[query,refresh,select])
  useEffect(()=>{window.addEventListener('focus',reload);window.addEventListener('online',reload)
    return()=>{window.removeEventListener('focus',reload);window.removeEventListener('online',reload)}},[reload])
  useEffect(()=>{if(connection?.recovery)reload()},[connection?.recovery,reload])
  const shown=activeTab==='agent'?agent:chat
  return <ActivityLayer key={agent?.id??'unbound'} active={activeTab==='agent'} liveSession={agent?.id??''}><StalkerChatDrawer enabled activeTab={activeTab} onSelectTab={onTab} onSettings={dismiss=>{dismiss();onSettings(shown)}}
    threads={rows.map(r=>({id:r.id,title:r.title,preview:'',searchable:'',pinned:false}))}
    selected={chat?.id??''} onQuery={setQuery}
    onSelect={id=>{const r=rows.find(x=>x.id===id);if(r){select(r);onTab('chat')}}}
    onNew={newChat}
    onRename={(id,title)=>{void api('/chats/'+id,'PATCH',{title}).then(reload,()=>setError('Couldn’t rename the chat.'))}}
    onDelete={id=>{void api('/chats/'+id,'DELETE',{confirm:id}).then(reload,()=>setError('Couldn’t delete the chat.'))}}>
    <div className="stalker-preview-panels">
      {shown?<RoutedSessionPanel key={shown.id} thread={shown} quote={shown.mode==='agent'&&quote?.agentId===shown.id?quote:undefined} clearQuote={clearQuote} onActivity={reload} onFocus={focused=>onFocus(activeTab,focused)}/>:
        <section className="stalker-panel" role="tabpanel" aria-label={activeTab} data-active>
          <div className="stalker-panel-scroll-region"/>
          <ConnectionNotice/>
          {connection?.state!=='disconnected'&&activeTab==='chat'&&!error&&<button className="stalker-text-button" onClick={newChat}>New chat</button>}
        </section>}
      {error&&connection?.state!=='disconnected'&&<div className="stalker-error" role="alert">{error} <button className="stalker-text-button" onClick={reload}>Reconnect</button></div>}
    </div>
    <StalkerBottomNav activeTab={activeTab} onSelect={onTab} suppressed={suppressed}/>
  </StalkerChatDrawer></ActivityLayer>
}
