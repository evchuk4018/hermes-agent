import {useConnection} from './connection'
import type { StalkerModelOption } from './types'
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'

export type RouteMode = 'agent' | 'chat' | 'coding'
export interface ProviderRoute {
  id: string
  provider: string
  model: string
  status: string
  capabilities: string[]
}
export interface RouteCatalog {
  routes: ProviderRoute[]
  defaults: Partial<Record<RouteMode, string>>
}

async function request(path = '', data?: object): Promise<RouteCatalog> {
  const response = await fetch('/api/stalker/providers' + path, {
    method: data ? 'POST' : 'GET', credentials: 'same-origin', redirect: 'error',
    cache: 'no-store', ...(data ? {
      body: JSON.stringify(data), headers: {'Content-Type': 'application/json'}
    } : {}),
  })
  if (!response.ok) throw Error('Model settings unavailable.')
  const result = await response.json()
  if (!Array.isArray(result?.routes) || !result?.defaults) throw Error('Model settings unavailable.')
  return result
}

/** A first tap may precede the initial catalog. Use only its explicit mode default. */
export async function confirmedDefaultRoute(mode: RouteMode): Promise<string> {
  const catalog = await request()
  const chosen = catalog.defaults[mode]
  if (!chosen || !catalog.routes.some(r => r.id === chosen && r.status === 'configured')) {
    throw Error('Choose an available model in Settings.')
  }
  return chosen
}

const Context = createContext<{
  catalog: RouteCatalog | null
  saving: boolean
  error: string
  save: (mode: RouteMode, routeId: string) => Promise<void>
  refresh: () => Promise<void>
} | null>(null)

export const useProviderRoutes = () => useContext(Context)

export function ProviderRoutesRoot({children}: {children: ReactNode}) {
  const connection=useConnection()
  const [catalog, setCatalog] = useState<RouteCatalog | null>(null)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  async function refresh() {
    try { setCatalog(await request()); setError('') }
    catch { setCatalog(null); setError('Models unavailable.') }
  }
  async function save(mode: RouteMode, routeId: string) {
    setSaving(true)
    try { setCatalog(await request('/default', {mode, routeId})); setError('') }
    catch { await refresh(); setError('Model choice was not confirmed.') }
    finally { setSaving(false) }
  }
  useEffect(() => { void refresh() }, [connection?.recovery])
  return <Context.Provider value={{catalog, error, saving, save, refresh}}>{children}</Context.Provider>
}

const modeLabels: Record<RouteMode, string> = {agent: 'Agent', chat: 'Chat', coding: 'Coding'}
const statusLabels: Record<string, string> = {
  credentials_unavailable: 'No credentials', credentials_rejected: 'Credentials rejected',
  unsupported_model: 'Unsupported', endpoint_unavailable: 'Unavailable',
  provider_unavailable: 'Unavailable', route_unavailable: 'Unavailable',
}

export function ProviderSettings() {
  const provider = useProviderRoutes()
  if (!provider) return null
  const {catalog, saving, error, save, refresh} = provider
  return <>
    <div className="stalker-provider-heading"><strong>Models</strong>
      {(!catalog || error) && <button onClick={() => void refresh()} disabled={saving}>Retry</button>}
    </div>
    {catalog && (Object.keys(modeLabels) as RouteMode[]).map(mode => (
      <label className="stalker-provider-row" key={mode}>
        {modeLabels[mode]}
        <select aria-label={modeLabels[mode] + ' model'} disabled={saving}
          value={catalog.defaults[mode] ?? ''}
          onChange={event => void save(mode, event.currentTarget.value)}>
          <option value="" disabled>Choose model</option>
          {catalog.routes.map(route => <option key={route.id} value={route.id}
            disabled={route.status !== 'configured'}>{route.provider} · {route.model}
            {route.status !== 'configured' && ' · ' + (statusLabels[route.status] ?? 'Unavailable')}</option>)}
        </select>
      </label>
    ))}
    {error && <small role="alert">{error}</small>}
  </>
}

export function useRouteSelection(mode: RouteMode) {
  const provider = useProviderRoutes()
  const [override, setOverride] = useState<string>()
  const clearOverride = useCallback(() => setOverride(undefined), [])
  const catalog = provider?.catalog
  const defaultRoute = catalog?.defaults[mode] ?? ''
  const selectedRoute = override ?? defaultRoute
  const models: StalkerModelOption[] = [
    ...(!defaultRoute ? [{id: '', label: 'Choose model'}] : []),
    ...(catalog?.routes ?? []).filter(route => route.status === 'configured' || route.id === selectedRoute)
      .map(route => ({id: route.id, label: route.model + (route.status === 'configured' ? '' : ' · Unavailable'), provider: route.provider})),
  ]
  if (selectedRoute && !models.some(route => route.id === selectedRoute)) {
    models.unshift({id: selectedRoute, label: 'Unavailable'})
  }
  return {
    selectedRoute,
    models,
    onModelSelect: setOverride,
    clearOverride,
  }
}
