import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ProviderRoutesRoot } from './provider-settings'
import { StalkerComposerPreview } from './StalkerComposerPreview'
import './pwa.css'

const live = document.querySelector('meta[name="stalker-mode"]')?.getAttribute('content') === 'live'

function Connectivity() {
  const [status, setStatus] = useState(navigator.onLine ? '' : 'Offline')
  useEffect(() => {
    let timer: number
    function offline() {
      clearTimeout(timer)
      setStatus('Offline')
    }
    function online() {
      setStatus('')
      timer = window.setTimeout(() => setStatus(''), 3500)
    }
    window.addEventListener('offline', offline)
    window.addEventListener('online', online)
    return () => {
      clearTimeout(timer)
      window.removeEventListener('offline', offline)
      window.removeEventListener('online', online)
    }
  }, [])
  return <span role="status" className="stalker-network">{status}</span>
}

async function registerShell() {
  if (!window.isSecureContext || !('serviceWorker' in navigator)) return false
  const scope = new URL('./', location.href).href
  const script = new URL('sw.js', scope).href
  const existing = await navigator.serviceWorker.getRegistration(scope)
  if (existing && [existing.active, existing.waiting, existing.installing].some(w => w && w.scriptURL !== script)) {
    return false
  }
  const registration = await navigator.serviceWorker.register(script, { scope, updateViaCache: 'none' })
  if (registration.active) return true
  const worker = registration.installing ?? registration.waiting
  if (!worker) return false
  return new Promise<boolean>(resolve => {
    function check() {
      if (worker!.state === 'activated' || worker!.state === 'redundant') {
        worker!.removeEventListener('statechange', check)
        resolve(worker!.state === 'activated')
      }
    }
    worker.addEventListener('statechange', check)
    check()
  })
}

function AppInfo() {
  const [ready, setReady] = useState<boolean>()
  const [standalone, setStandalone] = useState(false)
  useEffect(() => {
    const mode = matchMedia('(display-mode: standalone)')
    const sync = () => setStandalone(mode.matches || ('standalone' in navigator && navigator.standalone === true))
    sync()
    mode.addEventListener('change', sync)
    if (!live) registerShell().then(setReady, () => setReady(false))
    return () => mode.removeEventListener('change', sync)
  }, [])

  return <details className="stalker-install">
    <summary>Stalker · {standalone ? 'Standalone' : 'Install help'}</summary>
    {!standalone && <p>On iPhone, open in Safari and choose Share → Add to Home Screen.
      In Android Chrome, choose Install app or Add to Home screen if offered.</p>}
    <p>{live ? 'Live messages need a connection.' : ready === undefined ? 'Checking offline support…' : ready ? 'Offline shell ready.' : 'Offline shell unavailable.'}
      {' '}Close all Stalker windows to apply pending updates.</p>
    <p>{!live && 'Local demo only. '}{'Notification' in window ? 'Push delivery is not connected.' : 'Notifications unavailable in this browser.'}</p>
  </details>
}

createRoot(document.getElementById('root')!).render(
  <>
    {live ? <ProviderRoutesRoot><StalkerComposerPreview live><AppInfo /></StalkerComposerPreview></ProviderRoutesRoot>
      : <StalkerComposerPreview><AppInfo /></StalkerComposerPreview>}
    <Connectivity />
  </>
)
