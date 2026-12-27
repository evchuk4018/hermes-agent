import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ConnectionRoot } from './connection'
import { ProviderRoutesRoot } from './provider-settings'
import { StalkerComposerPreview } from './StalkerComposerPreview'
import './pwa.css'

const live = document.querySelector('meta[name="stalker-mode"]')?.getAttribute('content') === 'live'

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
    <p>{!live && (ready === undefined ? 'Checking offline support…' : ready ? 'Offline shell ready.' : 'Offline shell unavailable.')}
      {' '}Close all Stalker windows to apply pending updates.</p>
    {!live && <p>Local demo.</p>}
  </details>
}

createRoot(document.getElementById('root')!).render(
  <>
    {live ? <ConnectionRoot><ProviderRoutesRoot><StalkerComposerPreview live><AppInfo /></StalkerComposerPreview></ProviderRoutesRoot></ConnectionRoot>
      : <StalkerComposerPreview><AppInfo /></StalkerComposerPreview>}
  </>
)
