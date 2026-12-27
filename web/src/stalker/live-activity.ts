import { type Status, type Task, labels } from './activity'
import type { StalkerMessage } from './types'

type Summary = { id: string; title: string; status: string; changed?: string }
type Receipt = { id: string; status: string; at: string }
type Detail = Summary & { events: Receipt[] }
type Notice = { id: number; activity: string; text: string; at: string }
export type Reminder = {
  request_id: string
  text: string
  zone: string
  when?: string
  daily?: string
  count?: number
  quiet_start?: string
  quiet_end?: string
}

function route(sid: string, suffix: string) {
  if (!sid) throw new Error('No Agent session')
  return '/api/stalker/sessions/' + encodeURIComponent(sid) + suffix
}

async function request<T>(sid: string, suffix: string, signal?: AbortSignal, body?: unknown): Promise<T> {
  const response = await fetch(route(sid, suffix), {
    signal, cache: 'no-store', credentials: 'same-origin',
    ...(body === undefined ? {} : {
      method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body)
    })
  })
  if (!response.ok) throw new Error(response.status === 400 ? 'Invalid reminder or limit reached' : 'Activity unavailable')
  return response.json()
}
function nativeStatus(value: string): Status {
  if (value === 'unknown' || value === 'registration_failed') return 'failed'
  if (value === 'registering' || value === 'claimed') return 'queued'
  if (Object.hasOwn(labels,value)) return value as Status
  return 'failed'
}

export function realTask(row: Detail): Task {
  const status = nativeStatus(row.status)
  const events = row.events.map(entry => ({
    text: entry.status === 'unknown' ? 'Interrupted; outcome unknown' : labels[nativeStatus(entry.status)],
    date: Date.parse(entry.at), status: nativeStatus(entry.status)
  }))
  // The backend owns status, even when a repeating task's last successful
  // occurrence differs from the current schedule state.
  const date = Date.parse(row.changed ?? row.events.at(-1)?.at ?? '')
  if (events.at(-1)?.status !== status) events.push({
    text: labels[status], date: Number.isFinite(date) ? date : 0, status
  })
  return {id: row.id, title: row.title, evidence: '', events}
}

export async function liveTasks(sid: string, selected?: string, signal?: AbortSignal): Promise<Task[]> {
  const result = await request<{tasks: Summary[]}>(sid,'/activities',signal)
  const tasks = await Promise.all(result.tasks.map(async row =>
    row.id === selected
      ? realTask({...await request<Detail>(sid,'/activities/'+encodeURIComponent(row.id),signal),changed:row.changed})
      : realTask({...row,events:[]})
  ))
  // A notification may link to an older completed task beyond the list page.
  // The exact detail read remains authenticated and scoped server-side.
  if (selected && !tasks.some(task=>task.id===selected)) {
    tasks.push(realTask(await request<Detail>(sid,'/activities/'+encodeURIComponent(selected),signal)))
  }
  return tasks
}
export async function controlTask(sid: string, id: string, action: string): Promise<Task> {
  return realTask(await request<Detail>(sid,'/activities/'+encodeURIComponent(id)+'/control',undefined,{action:action.toLowerCase()}))
}
export async function scheduleReminder(sid: string, spec: Reminder): Promise<Task> {
  return realTask(await request<Detail>(sid,'/activities',undefined,spec))
}

export async function agentNotices(sid: string, signal?: AbortSignal, after=0): Promise<{messages:StalkerMessage[]; next:number}> {
  const data = await request<{messages: Notice[]}>(sid,'/inbox?after='+after, signal)
  return {next:data.messages.at(-1)?.id ?? after,messages:data.messages.map(n=> ({
    id:'stalker-notice-'+n.id,role:'assistant',status:'completed',content:n.text, taskId:n.activity
  }))}
}
