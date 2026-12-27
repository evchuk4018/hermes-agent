// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, expect, it, vi } from 'vitest'
import { confirmedDefaultRoute, ProviderRoutesRoot, ProviderSettings, useRouteSelection } from './provider-settings'

afterEach(() => vi.unstubAllGlobals())

it('renders configured server defaults, disables unavailable routes, and separates one-turn overrides', async () => {
  const catalog = {
    defaults: {agent: 'desk', chat: 'paid', coding: 'desk'},
    routes: [
      {id:'desk', provider:'custom:desk', model:'local-model', status:'configured', capabilities:[]},
      {id:'paid', provider:'openai-api', model:'remote-model', status:'configured', capabilities:[]},
      {id:'missing', provider:'anthropic', model:'third', status:'credentials_unavailable', capabilities:[]},
    ]
  }
  const fetch = vi.fn(async (_path: string, init: RequestInit) => {
    if (init.method === 'POST') {
      const data = JSON.parse(init.body as string)
      catalog.defaults[data.mode as 'agent'] = data.routeId
    }
    return {ok:true, json: async () => structuredClone(catalog)}
  })
  vi.stubGlobal('fetch', fetch)
  function ComposerProbe() {
    const agent = useRouteSelection('agent')
    const chat = useRouteSelection('chat')
    return <>
      <output>{agent.selectedRoute}/{chat.selectedRoute}</output>
      <button onClick={() => agent.onModelSelect('paid')}>Override</button>
      <button onClick={agent.clearOverride}>Next turn</button>
    </>
  }
  const container = document.createElement('div')
  document.body.append(container)
  const root = createRoot(container)
  try {
    await act(async () => root.render(<ProviderRoutesRoot><ProviderSettings/><ComposerProbe/></ProviderRoutesRoot>))
    expect(container.querySelector('output')?.textContent).toBe('desk/paid')
    expect(container.querySelector<HTMLOptionElement>('option[value=missing]')?.disabled).toBe(true)
    const buttons = [...container.querySelectorAll('button')]
    await act(async () => buttons.find(b => b.textContent === 'Override')!.click())
    expect(container.querySelector('output')?.textContent).toBe('paid/paid')
    expect(fetch.mock.calls.filter(([,init]) => init.method === 'POST')).toHaveLength(0)
    await act(async () => buttons.find(b => b.textContent === 'Next turn')!.click())
    expect(container.querySelector('output')?.textContent).toBe('desk/paid')
    const select = container.querySelector<HTMLSelectElement>('select[aria-label="Chat model"]')!
    await act(async () => {select.value = 'desk'; select.dispatchEvent(new Event('change', {bubbles:true}))})
    expect(container.querySelector('output')?.textContent).toBe('desk/desk')
    expect(fetch.mock.calls.filter(([,init]) => init.method === 'POST')[0][1].body)
      .toBe(JSON.stringify({mode:'chat', routeId:'desk'}))
  } finally { await act(async () => root.unmount()); container.remove() }
})


it('a fast first send may use only the confirmed configured default of its own mode', async () => {
  const catalog = {defaults:{agent:'local',chat:'gone'},routes:[
    {id:'local',status:'configured'},{id:'gone',status:'credentials_unavailable'}]}
  const fetch=vi.fn(async()=>({ok:true,json:async()=>catalog}))
  vi.stubGlobal('fetch',fetch)
  await expect(confirmedDefaultRoute('agent')).resolves.toBe('local')
  await expect(confirmedDefaultRoute('chat')).rejects.toThrow('Choose an available model')
  await expect(confirmedDefaultRoute('coding')).rejects.toThrow('Choose an available model')
  expect(fetch.mock.calls).toHaveLength(3)
})
