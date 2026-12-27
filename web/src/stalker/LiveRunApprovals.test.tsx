// @vitest-environment jsdom
import {act} from 'react'
import {createRoot} from 'react-dom/client'
import {afterEach,expect,it,vi} from 'vitest'
import {LiveRunApprovals} from './LiveRunApprovals'

afterEach(()=>vi.unstubAllGlobals())
it('renders only gateway-issued read-only todo proposals; no fixture card shows for a different action',async()=>{
  const row={request_id:'a'.repeat(32),tool:'todo',description:"Read this run's in-memory Hermes task list.",destination:'This conversation',choices:['once','deny']}
  const fetched=vi.fn(async()=>new Response(JSON.stringify({approvals:[row,{...row,request_id:'0'.repeat(32),tool:'unknown',description:'not allowed'}]})))
  vi.stubGlobal('fetch',fetched)
  const el=document.createElement('div');document.body.append(el);const root=createRoot(el)
  try{
    await act(async()=>root.render(<LiveRunApprovals runId="active-run"/>))
    expect(fetched.mock.calls.length).toBe(1)
    expect(el.textContent).toContain('Approve once')
    expect(el.textContent).not.toContain('not allowed')
    expect(el.querySelectorAll('button')).toHaveLength(2)
  }finally{await act(async()=>root.unmount());el.remove()}
})
