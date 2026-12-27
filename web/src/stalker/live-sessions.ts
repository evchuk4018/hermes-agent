import type {StalkerMessage} from './types'

export interface Thread { id:string; title:string; mode:'agent'|'chat'; readId?:number }
export interface RunUsage {provider:string|null;model:string|null;input_tokens:number|null;output_tokens:number|null;
  total_tokens:number|null;cost_status:'actual'|'estimated'|'unknown'|'included';cost_usd:string|null}
export interface Snapshot { id:string; sessionId:string; requestId:string; prompt:string; afterMessageId:string; revision:number; usage?:RunUsage|null;
  status:'accepted'|'running'|'stopping'|'uncertain'|'completed'|'failed'|'cancelled'|'interrupted'; text:string }
export const activeRun=(s:Snapshot)=>['accepted','running','stopping'].includes(s.status)
export async function api<T>(path:string, method='GET', data?:unknown, signal?:AbortSignal):Promise<T>{
  const res=await fetch('/api/stalker'+path,{method,signal,credentials:'same-origin',cache:'no-store',redirect:'error',
    ...(data===undefined?{}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})})
  if(!res.ok) throw new Error(res.status===401?'Sign in to reconnect.':res.status===409?'This chat changed. Refresh before retrying.':
    res.status===403?'This action isn’t available in this chat.':res.status===400?'That request wasn’t accepted.':'Couldn’t reach Stalker.')
  return await res.json() as T
}
export async function history(sid:string,signal?:AbortSignal) {
  const messages:StalkerMessage[]=[]; let offset:number|null=0; let latest:Snapshot|undefined
  do {
    const page:{messages:StalkerMessage[],nextOffset:number|null,latestRun?:Snapshot}=await api(
      '/sessions/'+encodeURIComponent(sid)+'/messages?limit=100&offset='+offset,'GET',undefined,signal)
    const next=page.nextOffset
    if(next!==null&&next<=offset) throw new Error('Invalid history page.')
    const byId=new Set(messages.map(m=>m.id))
    messages.push(...page.messages.filter(m=>!byId.has(m.id))); latest=page.latestRun; offset=next
  } while(offset!==null)
  return {messages,latest}
}
export function accept(current:Snapshot|undefined,incoming:Snapshot,sid:string){
  if(incoming.sessionId!==sid || (current && (incoming.id!==current.id || incoming.revision<=current.revision))) return current
  return incoming
}
export function project(messages:StalkerMessage[],run?:Snapshot):StalkerMessage[]{
  if(!run)return messages
  const after=messages.filter(m=>BigInt(m.id)>BigInt(run.afterMessageId))
  // Never decide identity from text. Equal prompts/finals on different turns
  // are legitimate, while a reconnect must replace this turn's draft.
  const base=messages.filter(m=>BigInt(m.id)<=BigInt(run.afterMessageId))
  if(run.status==='completed'&&after.some(m=>m.role==='assistant'))return messages
  const prompt=after.find(m=>m.role==='user')??{id:run.id+'-user',role:'user' as const,content:run.prompt,status:'completed' as const}
  const status:StalkerMessage['status']=activeRun(run)?'generating':run.status==='completed'?'completed':
    run.status==='cancelled'?'stopped':'error'
  return [...base,prompt,{id:run.id+'-response',role:'assistant',content:run.text,status,streamed:activeRun(run)}]
}
export function readLocal(key:string){try{return sessionStorage.getItem('stalker-live-v1:'+key)??''}catch{return ''}}
export function writeLocal(key:string,value:string){
  try{if(value)sessionStorage.setItem('stalker-live-v1:'+key,value);else sessionStorage.removeItem('stalker-live-v1:'+key)}catch{/* private mode */}
}
