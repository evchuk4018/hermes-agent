// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, expect, it, vi } from 'vitest'
import { LiveApprovalCard } from './LiveApprovalCard'

afterEach(() => vi.unstubAllGlobals())

it('reuses the question card and marks a decision only after the server confirms', async () => {
  let confirm!: (value: Response) => void
  const fetcher = vi.fn(() => new Promise<Response>(resolve => { confirm = resolve }))
  vi.stubGlobal('fetch', fetcher)
  const node = document.createElement('div')
  document.body.append(node)
  const root = createRoot(node)
  try {
    await act(async () => root.render(<LiveApprovalCard runId="owned-run" approval={{
      request_id: 'native-call', tool: 'todo', description: 'Read task list',
      destination: 'This conversation', choices: ['once', 'deny'],
    }} />))
    const approve = node.querySelector('button')!
    await act(async () => { approve.click(); approve.click() })
    expect(fetcher).toHaveBeenCalledTimes(1)
    expect(fetcher).toHaveBeenCalledWith('/api/stalker/runs/owned-run/approvals/native-call',
      expect.objectContaining({ body: '{"choice":"once"}' }))
    expect(approve.getAttribute('aria-pressed')).toBeNull()
    await act(async () => confirm(new Response('{"accepted":true}', {status: 200})))
    expect(approve.getAttribute('aria-pressed')).toBe('true')
    expect(node.textContent).toContain('Approval recorded')
  } finally {
    await act(async () => root.unmount())
    node.remove()
  }
})

it('never depicts failed decisions as selected', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', {status: 409})))
  const node = document.createElement('div')
  document.body.append(node)
  const root = createRoot(node)
  try {
    await act(async () => root.render(<LiveApprovalCard runId="run" approval={{
      request_id: 'expired', tool: 'todo', description: 'Read task list',
      destination: 'This conversation', choices: ['once', 'deny'],
    }} />))
    const approve = node.querySelector('button')!
    await act(async () => approve.click())
    expect(approve.getAttribute('aria-pressed')).toBeNull()
    expect(node.textContent).toContain('Decision unconfirmed')
  } finally {
    await act(async () => root.unmount())
    node.remove()
  }
})
