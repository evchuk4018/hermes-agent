import {describe,expect,it,vi} from 'vitest'
import {installPushHandlers,type PushSurface} from './live-push-handlers'

describe('live push service-worker event contract (synthetic only)',()=>{
  it('validates push data, shows fixed preview and opens the same-origin Activity target',async()=>{
    const activity='ef'.repeat(32)
    const data={version:1,activity,notice:5}
    const events:Record<string,(event:never)=>void>={}
    const showNotification=vi.fn(async()=>{})
    const openWindow=vi.fn(async()=>{})
    const registered:PushSurface={
      registration:{scope:'https://stalker.test.invalid/',showNotification},
      clients:{matchAll:async()=>[],openWindow},
      addEventListener:(name,listener)=>{events[name]=listener}
    }
    installPushHandlers(registered)
    expect(Object.keys(events).sort()).toEqual(['notificationclick','push'])
    let waiting:Promise<unknown>|undefined
    const waitUntil=(promise:Promise<unknown>)=>{waiting=promise}
    events.push({data:{json:()=>({...data,body:'private text'})},waitUntil} as never)
    await waiting
    expect(showNotification).not.toHaveBeenCalled()
    events.push({data:{json:()=>data},waitUntil} as never)
    await waiting
    expect(showNotification).toHaveBeenCalledWith('Stalker',expect.objectContaining({
      body:'You have an update.',data,tag:'stalker-notice-'+activity+'-5'
    }))
    const close=vi.fn()
    events.notificationclick({notification:{tag:'unrelated',data,close},waitUntil} as never)
    expect(close).not.toHaveBeenCalled()
    events.notificationclick({notification:{tag:'stalker-notice-'+activity+'-5',data,close},waitUntil} as never)
    await waiting
    expect(close).toHaveBeenCalledTimes(1)
    expect(openWindow).toHaveBeenCalledWith('https://stalker.test.invalid/?activity='+activity+'#agent')
  })
})
