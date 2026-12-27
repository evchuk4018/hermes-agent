// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ActivityLayer } from './StalkerActivity'
import { agentNotices, realTask } from './live-activity'
import { current } from './activity'

afterEach(()=>vi.restoreAllMocks())
describe('live Activity',()=>{
  it('keeps unknown receipts and the scheduler status authoritative',()=>{
    const job = realTask({id:'one',title:'Reminder',status:'queued',events:[{
      status:'unknown',id:'unknown',at:'2027-01-02T00:00:00Z'
    }]})
    expect(job.events[0].text).toBe('Interrupted; outcome unknown')
    expect(current(job).status).toBe('queued')
  })
  it('renders no fixture or false success when the scoped service is unavailable', async ()=>{
    const div=document.createElement('div')
    document.body.append(div)
    const root=createRoot(div)
    const fetch=vi.spyOn(globalThis,'fetch').mockResolvedValue(new Response('{}',{status:503}))
    try {
      await act(async()=>root.render(<ActivityLayer active liveSession="agent123"><p>Agent feed</p></ActivityLayer>))
      const trigger=div.querySelector<HTMLButtonElement>('button[aria-label="Open Activity"]')!
      expect(trigger).toBeTruthy()
      await act(async()=>trigger.click())
      expect(fetch.mock.calls[0][0]).toBe('/api/stalker/sessions/agent123/activities')
      expect(div.textContent).toContain('Activity unavailable')
      expect(div.textContent).not.toContain('Update the workshop agenda')
      expect(div.textContent).not.toContain('Demo')
    } finally {
      await act(async()=>root.unmount())
      div.remove()
    }
  })
  it('keeps stable cursor and notice IDs',async()=>{
    const fetch=vi.spyOn(globalThis,'fetch').mockResolvedValue(new Response(JSON.stringify({messages:[{id:12,activity:'abc',at:'2027-01-02T00:00:00Z',text:'Water plants'}]})))
    const p=await agentNotices('agent123',undefined,9)
    expect(fetch.mock.calls[0][0]).toContain('/inbox?after=9')
    expect(p.next).toBe(12)
    expect(p.messages[0]).toMatchObject({id:'stalker-notice-12',role:'assistant',taskId:'abc',content:'Water plants'})
  })
})

it('resolves a notification deep link only with an authenticated Agent session', async()=>{
  const div=document.createElement('div')
  document.body.append(div)
  const root=createRoot(div)
  const id='aa'.repeat(32)
  const original=window.location.href
  window.history.replaceState(null,'','/?activity='+id+'#agent')
  const fetch=vi.spyOn(globalThis,'fetch').mockImplementation(async input=>new Response(JSON.stringify(
    String(input).endsWith('/'+id) ? {id,title:'Old reminder',status:'completed',changed:'2027-01-02T00:00:00Z',events:[]} : {tasks:[]}
  )))
  try {
    await act(async()=>root.render(<ActivityLayer active liveSession=""><p>Agent</p></ActivityLayer>))
    expect(fetch).not.toHaveBeenCalled()
    await act(async()=>root.render(<ActivityLayer active liveSession="agent123"><p>Agent</p></ActivityLayer>))
    expect(fetch.mock.calls.some(([url])=>String(url).endsWith('/activities/'+id))).toBe(true)
    expect(div.querySelector('.activity-detail h2')?.textContent).toBe('Old reminder')
    expect(window.location.search).toBe('')
  } finally {
    await act(async()=>root.unmount())
    window.history.replaceState(null,'',original)
    div.remove()
  }
})
