import {openPrivatePush,receipt,showPrivatePush} from './push-policy'

type Wait = {waitUntil(promise:Promise<unknown>):void}
type PushEvent = Wait & {data?:{json():unknown}|null}
type ClickEvent = Wait & {notification:{tag:string;data:unknown;close():void}}
export type PushSurface = {
  registration:{scope:string;showNotification(title:string,options:NotificationOptions):Promise<void>}
  clients:{
    matchAll(options:{type:'window';includeUncontrolled:true}): Promise<Array<{url:string;focus():Promise<unknown>}>>
    openWindow(url:string):Promise<unknown>
  }
  addEventListener(name:'push',listener:(event:PushEvent)=>void):void
  addEventListener(name:'notificationclick',listener:(event:ClickEvent)=>void):void
}

/** Deliberately no cache/fetch handler, push subscription or permission call. */
export function installPushHandlers(surface:PushSurface) {
  surface.addEventListener('push',event=>{
    event.waitUntil((async()=>{
      let value:unknown
      try { value=event.data?.json() } catch { return }
      await showPrivatePush(value,surface.registration)
    })())
  })
  surface.addEventListener('notificationclick',event=>{
    const data=receipt(event.notification.data)
    if (!data || event.notification.tag!==`stalker-notice-${data.activity}-${data.notice}`) return
    event.notification.close()
    event.waitUntil(openPrivatePush(data,surface.registration.scope,{
      matchAll:()=>surface.clients.matchAll({type:'window',includeUncontrolled:true}),
      openWindow:url=>surface.clients.openWindow(url)
    }))
  })
}
