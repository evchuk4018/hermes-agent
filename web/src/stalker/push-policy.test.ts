import {describe,expect,it,vi} from 'vitest'
import {enrollment,notificationTarget,openPrivatePush,receipt,showPrivatePush,type Capability} from './push-policy'

const activity='ab'.repeat(32)
const data={version:1,activity,notice:9}
const capability:Capability={
  secure:true,hasPushManager:true,hasServiceWorker:true,hasNotifications:true,ios:true,standalone:true,
  userGesture:true,permission:'default',backendReady:true
}
describe('private push prerequisites (no live subscription)',()=>{
  it('requires an explicitly consenting, supported installed client and ready backend',()=>{
    expect(enrollment(capability)).toBe('may_request_permission')
    expect(enrollment({...capability,userGesture:false})).toBe('explicit_opt_in_required')
    expect(enrollment({...capability,permission:'denied'})).toBe('permission_denied')
    expect(enrollment({...capability,standalone:false})).toBe('install_required')
    expect(enrollment({...capability,backendReady:false})).toBe('not_configured')
    expect(enrollment({...capability,secure:false})).toBe('unsupported')
    expect(enrollment({...capability,permission:'granted',ios:false,standalone:false})).toBe('ready_to_subscribe')
  })
  it('only renders a generic preview and gives repeat delivery a stable browser tag',async()=>{
    const showNotification=vi.fn(async()=>{})
    expect(await showPrivatePush(data,{showNotification})).toBe(true)
    expect(await showPrivatePush(data,{showNotification})).toBe(true)
    expect(showNotification.mock.calls[0]).toEqual(showNotification.mock.calls[1])
    const [title,options]=showNotification.mock.calls[0] as unknown as [string,NotificationOptions]
    expect(title).toBe('Stalker')
    expect(options.body).toBe('You have an update.')
    expect(options.tag).toContain(activity)
    for(const invalid of [{...data,text:'private message'},{...data,link:'https://outside.invalid'},{...data,notice:-1},{...data,activity:'../../etc'},{...data,version:2}]) {
      expect(receipt(invalid)).toBeUndefined()
      expect(await showPrivatePush(invalid,{showNotification})).toBe(false)
    }
    expect(showNotification).toHaveBeenCalledTimes(2)
  })
  it('opens only the known same-origin scoped Activity target without replacing an unsent draft',async()=>{
    const target='https://ai.example.invalid/?activity='+activity+'#agent'
    const focus=vi.fn(async()=>{})
    const openWindow=vi.fn(async()=>{})
    const matchAll=vi.fn(async()=>[{url:target,focus}])
    expect(notificationTarget(data,'https://ai.example.invalid/')).toBe(target)
    expect(notificationTarget(data,'http://ai.example.invalid/')).toBeUndefined()
    expect(await openPrivatePush(data,'https://ai.example.invalid/',{openWindow,matchAll})).toBe(true)
    expect(focus).toHaveBeenCalledTimes(1)
    expect(openWindow).not.toHaveBeenCalled()
    expect(await openPrivatePush(data,'https://ai.example.invalid/',{
      openWindow,matchAll:async()=>[{url:'https://ai.example.invalid/#chat',focus}]
    })).toBe(true)
    expect(openWindow).toHaveBeenCalledWith(target)
    expect(await openPrivatePush({...data,activity:'external'},'https://ai.example.invalid/',{openWindow,matchAll})).toBe(false)
  })
})
