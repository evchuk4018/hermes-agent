import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { RefreshCw, WifiOff } from 'lucide-react'

type State = 'checking' | 'connected' | 'disconnected'
interface Connection {
  state: State
  retrying: boolean
  recovery: number
  retry: () => void
}
const Context = createContext<Connection | null>(null)
export const useConnection = () => useContext(Context)

export function ConnectionRoot({children}: {children: ReactNode}) {
  const [state, setState] = useState<State>(navigator.onLine ? 'checking' : 'disconnected')
  const [retrying, setRetrying] = useState(false)
  const [recovery, setRecovery] = useState(0)
  const actual = useRef(state)
  const current = useRef<AbortController | null>(null)
  const previousFailure = useRef(!navigator.onLine)

  const update = (value: State) => { actual.current = value; setState(value) }
  const retry = useCallback(() => {
    // LAN, VPN and loopback services can work while the OS reports no Internet.
    // Only an authenticated response proves this particular service is ready.
    if (current.current) return
    const controller = new AbortController()
    current.current = controller
    if (actual.current === 'disconnected') setRetrying(true)
    const deadline = window.setTimeout(() => controller.abort(), 8000)
    void (async () => {
      try {
        const response = await fetch('/api/stalker/status', {
          credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal: controller.signal,
        })
        const data = await response.json()
        if (!response.ok || data?.ready !== true) throw Error('Unavailable')
        if (current.current !== controller || controller.signal.aborted) return
        update('connected')
        if (previousFailure.current) {previousFailure.current = false; setRecovery(n => n + 1)}
      } catch {
        if (current.current !== controller) return
        previousFailure.current = true; update('disconnected')
      } finally {
        clearTimeout(deadline)
        if (current.current === controller) {current.current = null; setRetrying(false)}
      }
    })()
  }, [])
  useEffect(() => {
    const offline = () => {
      current.current?.abort(); current.current = null
      previousFailure.current = true; update('disconnected'); setRetrying(false)
    }
    const checkVisible = () => {if (!document.hidden) retry()}
    retry()
    window.addEventListener('offline', offline)
    window.addEventListener('online', retry)
    window.addEventListener('focus', checkVisible)
    document.addEventListener('visibilitychange', checkVisible)
    const timer = window.setInterval(checkVisible, 15000)
    return () => {
      current.current?.abort(); current.current = null
      clearInterval(timer)
      window.removeEventListener('offline', offline)
      window.removeEventListener('online', retry)
      window.removeEventListener('focus', checkVisible)
      document.removeEventListener('visibilitychange', checkVisible)
    }
  }, [retry])

  return <Context.Provider value={{state, retrying, recovery, retry}}>{children}</Context.Provider>
}

export function ConnectionNotice() {
  const connection = useConnection()
  if (connection?.state !== 'disconnected') return null
  return <div className="stalker-error stalker-disconnected" role="status" aria-live="polite">
    <span><WifiOff size={17} aria-hidden="true"/>Disconnected</span>
    <button className="stalker-text-button" type="button" disabled={connection.retrying}
      onClick={connection.retry} aria-label="Retry connection">
      <RefreshCw size={16} aria-hidden="true" className={connection.retrying ? 'stalker-retrying' : undefined}/>
      Retry
    </button>
  </div>
}
