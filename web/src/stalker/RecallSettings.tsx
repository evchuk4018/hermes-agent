import {useEffect,useRef,useState} from 'react'
import type {Thread} from './live-sessions'

type Source = {source_title?:string;session_id:string;revision:string;text:string} &
  ({message_id:number;file_id?:never;source_name?:never}|{file_id:string;source_name:string;message_id?:never})
export type SelectedQuote=Source&{agentId:string;query:string;title:string}
interface Pin {name:string;messageId:number;text?:string;title?:string}
interface Controls {shared?:boolean;choices?:{messageId:number;text:string}[];pins:Pin[];files?:{fileId:string;name:string;shared:boolean}[]}

async function call<T>(sid:string,op:string,method='GET',body?:unknown):Promise<T>{
  const r=await fetch('/api/stalker/sessions/'+encodeURIComponent(sid)+'/'+op,{credentials:'same-origin',cache:'no-store',redirect:'error',method,
    ...(body===undefined?{}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})})
  if(!r.ok)throw new Error(r.status===404?'This source is no longer shared.':'Couldn’t save or load this setting.')
  return (r.status===204?undefined:await r.json()) as T
}

export function RecallSettings({thread,onQuote}:{thread:Thread;onQuote:(q:SelectedQuote)=>void}){
  const [open,setOpen]=useState(false),[controls,setControls]=useState<Controls>(),[error,setError]=useState('')
  const [mid,setMid]=useState(''),[name,setName]=useState(''),[query,setQuery]=useState(''),[hits,setHits]=useState<Source[]>([])
  const [searched,setSearched]=useState(false),[busy,setBusy]=useState(false),[supported,setSupported]=useState<boolean>()
  const alive=useRef(true),issued=useRef(false)
  useEffect(()=>{alive.current=true;return()=>{alive.current=false}},[])
  const {id,mode}=thread
  useEffect(()=>{
    let valid=true
    // Read only capability flags until the user opens Agent memory.
    void call<{recall:boolean;shareWithAgent:boolean}>(id,'context-capabilities').then(v=>{
      if(valid)setSupported(mode==='chat'?v.shareWithAgent:v.recall)
    },()=>{if(valid)setSupported(false)})
    return()=>{valid=false}
  },[id,mode])
  useEffect(()=>{
    let valid=true
    if(open)void call<Controls>(id,'recall-settings').then(v=>{if(valid){setControls(v);setError('')}},e=>{if(valid)setError(e.message)})
    return()=>{valid=false}
  },[id,open])
  async function doAction(action:()=>Promise<void>){
    if(issued.current)return
    issued.current=true;setBusy(true);setError('')
    try{await action();const fresh=await call<Controls>(id,'recall-settings');if(alive.current)setControls(fresh)}
    catch(e){if(alive.current)setError(e instanceof Error?e.message:'Change not confirmed.')}
    finally{issued.current=false;if(alive.current)setBusy(false)}
  }
  async function search(){
    if(!query.trim())return
    await doAction(async()=>{
      const data=await call<{quotes:Source[]}>(id,'recall','POST',{query})
      if(alive.current){setHits(data.quotes);setSearched(true)}
    })
  }
  if(!supported)return null
  return <details className="stalker-install stalker-recall" onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>Agent memory</summary>
    {open&&controls&&mode==='chat'&&<>
      <label className="stalker-provider-row">Share this chat with Agent
        <input type="checkbox" checked={controls.shared===true} disabled={busy} onChange={e=>{
          const enabled=e.target.checked
          void doAction(async()=>{await call(id,'share-with-agent','PUT',{enabled});setMid('');setName('')})
        }}/></label>
      {controls.shared&&<small>Sent quotes stay in Agent history.{!!controls.pins.length&&' Turning off sharing also removes '+controls.pins.length+' saved '+(controls.pins.length===1?'preference.':'preferences.')}</small>}
      {controls.shared&&controls.files?.map(file=><label key={file.fileId} className="stalker-provider-row">Share {file.name} with Agent
        <input type="checkbox" checked={file.shared} disabled={busy} onChange={e=>{
          const enabled=e.target.checked
          void doAction(async()=>{await call(id,'files/'+encodeURIComponent(file.fileId)+'/share-with-agent','PUT',{enabled})})
        }}/></label>)}
      {controls.shared&&!!controls.choices?.length&&<form onSubmit={e=>{e.preventDefault();void doAction(async()=>{
        await call(id,'preference/'+encodeURIComponent(name),'PUT',{messageId:Number(mid)});setName('');setMid('')
      })}}>
        <label className="stalker-provider-row">Source message <select aria-label="Source message" value={mid} onChange={e=>setMid(e.target.value)}>
          <option value="">Choose a message</option>{controls.choices.map(m=><option value={m.messageId} key={m.messageId}>{m.text.slice(0,90)}</option>)}</select></label>
        <label className="stalker-provider-row">Preference name <input required pattern="[a-z][a-z0-9_\-]{0,47}" aria-label="Preference name" placeholder="training-style"
          value={name} maxLength={48} onChange={e=>setName(e.target.value)}/></label>
        <button disabled={busy||!mid||!/^[a-z][a-z0-9_-]{0,47}$/.test(name)}>
          {controls.pins.some(p=>p.name===name)?'Update preference':'Save preference'}</button></form>}
    </>}
    {open&&controls&&mode==='agent'&&<>
      {controls.pins.map(p=><div className="stalker-provider-row" key={p.name}><p><strong>{p.name}</strong>: {p.text} <small>({p.title})</small></p>
        <button disabled={busy} aria-label={'Forget '+p.name} onClick={()=>void doAction(async()=>{await call(id,'preference/'+encodeURIComponent(p.name),'DELETE')})}>Forget</button></div>)}
      <form onSubmit={e=>{e.preventDefault();void search()}}><label className="stalker-provider-row">Shared chats
        <input aria-label="Search shared chats" placeholder="Find a quote" value={query} maxLength={96} onChange={e=>{setQuery(e.target.value);setSearched(false);setHits([])}}/></label>
        <button disabled={busy||!query.trim()}>Search</button></form>
      {searched&&!hits.length&&<small>No matching shared quotes.</small>}
      {hits.map(hit=><div key={hit.session_id+':'+(hit.file_id??hit.message_id)}><q>{hit.text}</q> <small>{hit.source_title||'Shared chat'} · {hit.file_id?hit.source_name:'message '+hit.message_id}</small>{hit.revision&&<button
        onClick={()=>onQuote({...hit,agentId:id,query,title:hit.source_title||'Shared chat'})} disabled={busy}>Quote in next message</button>}</div>)}
    </>}
    {error&&<small role="alert">{error}</small>}
  </details>
}
