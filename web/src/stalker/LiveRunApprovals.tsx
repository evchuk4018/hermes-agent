import {useEffect,useState,type ComponentProps} from 'react'
import {LiveApprovalCard} from './LiveApprovalCard'

type Ticket=ComponentProps<typeof LiveApprovalCard>['approval']

// A model message can never summon an approval card. Only a native pending
// snapshot for the exact active server-bound run can do so.
export function LiveRunApprovals({runId}:{runId:string}){
  const [tickets,setTickets]=useState<Ticket[]>([])
  useEffect(()=>{
    const abort=new AbortController()
    let pending=false,unavailable=false
    async function load(){
      if(pending||unavailable||document.hidden)return
      pending=true
      try{
        const res=await fetch('/api/stalker/runs/'+encodeURIComponent(runId)+'/approvals',{
          credentials:'same-origin',cache:'no-store',redirect:'error',signal:abort.signal})
        if(!res.ok){
          if(!abort.signal.aborted)setTickets([])
          unavailable=[401,403,404,409,503].includes(res.status)
          return
        }
        const data=await res.json()
        if(!abort.signal.aborted)setTickets(Array.isArray(data.approvals)?data.approvals.filter((a:Ticket)=>
          a&&a.tool==='todo'&&/^[0-9a-f]{32}$/.test(a.request_id)&&a.choices?.length===2&&a.choices[0]==='once'&&a.choices[1]==='deny'):[])
      }catch{if(!abort.signal.aborted)setTickets([])}
      finally{pending=false}
    }
    const resume=()=>{unavailable=false;void load()}
    void load();const timer=window.setInterval(load,1200)
    window.addEventListener('online',resume);document.addEventListener('visibilitychange',resume)
    return()=>{abort.abort();clearInterval(timer);window.removeEventListener('online',resume);document.removeEventListener('visibilitychange',resume)}
  },[runId])
  return <>{tickets.map(a=><LiveApprovalCard key={a.request_id} runId={runId} approval={a}/>)}</>
}
