/** Offline-testable policy for eventual live Web Push. No subscription,
 * registration, permission prompt, or transmission is performed here. */
export type PushReceipt = Readonly<{ version: 1; activity: string; notice: number }>

export function receipt(value: unknown): PushReceipt | undefined {
  if (typeof value !== 'object' || !value || Array.isArray(value)) return
  const row = value as Record<string, unknown>
  if (Object.keys(row).sort().join(',') !== 'activity,notice,version'
    || row.version !== 1 || typeof row.activity !== 'string' || !/^[0-9a-f]{64}$/.test(row.activity)
    || typeof row.notice !== 'number' || !Number.isSafeInteger(row.notice) || row.notice < 1) return
  return Object.freeze({version:1,activity:row.activity,notice:row.notice})
}

export interface Capability {
  secure: boolean
  hasPushManager: boolean
  hasServiceWorker: boolean
  hasNotifications: boolean
  ios: boolean
  standalone: boolean
  userGesture: boolean
  permission: NotificationPermission
  backendReady: boolean
}

export function enrollment(c: Capability) {
  if (!c.secure || !c.hasPushManager || !c.hasServiceWorker || !c.hasNotifications) return 'unsupported'
  if (c.ios && !c.standalone) return 'install_required'
  if (!c.backendReady) return 'not_configured'
  if (!c.userGesture) return 'explicit_opt_in_required'
  if (c.permission === 'denied') return 'permission_denied'
  return c.permission === 'granted' ? 'ready_to_subscribe' : 'may_request_permission'
}

/** Visible lock-screen text is fixed and reveals neither content nor titles. */
export async function showPrivatePush(value: unknown, sink: {
  showNotification(title: string, options: NotificationOptions): Promise<void>
}) {
  const data = receipt(value)
  if (!data) return false
  await sink.showNotification('Stalker', {
    body: 'You have an update.',
    tag: 'stalker-notice-' + data.activity + '-' + data.notice,
    data
  })
  return true
}

export function notificationTarget(value: unknown, registeredScope: string): string | undefined {
  const data = receipt(value)
  if (!data) return
  const target = new URL(registeredScope)
  if (target.protocol !== 'https:' && !(target.protocol === 'http:' && ['localhost','127.0.0.1','[::1]'].includes(target.hostname))) return
  if (target.username || target.password || !target.pathname.endsWith('/')) return
  target.search = ''
  target.hash = 'agent'
  target.searchParams.set('activity',data.activity)
  // The native-looking Activity sheet will resolve this ID only after the
  // normal owner session check. Never let push data choose an external URL.
  return target.href
}

/** Do not navigate an existing unrelated tab or discard an unsent draft. */
export async function openPrivatePush(value: unknown, scope: string, clients:{
  matchAll(): Promise<Array<{url:string; focus():Promise<unknown>}>>
  openWindow(url:string): Promise<unknown>
}) {
  const target = notificationTarget(value,scope)
  if (!target) return false
  const existing = (await clients.matchAll()).find(c => c.url === target)
  if (existing) await existing.focus()
  else await clients.openWindow(target)
  return true
}
